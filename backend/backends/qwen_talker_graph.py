"""Qwen3-TTS Talker single-token legacy CUDA/HIP graph execution.

The fixed-cache design follows the MIT-licensed TalkerGraph strategy in
``andimarafioti/faster-qwen3-tts`` commit ``a70afc0``: prefill remains eager,
its dynamic KV state is copied into a bounded ``StaticCache``, and one
position-independent single-token backbone graph is replayed for decode.
"""

from __future__ import annotations

from typing import Any

import torch


class QwenTalkerGraph:
    """Capture and replay the Talker transformer backbone for one token."""

    def __init__(
        self,
        talker: Any,
        *,
        max_sequence_length: int,
        model_forward: Any | None = None,
    ) -> None:
        from transformers import StaticCache
        from transformers.masking_utils import (
            create_causal_mask,
            create_sliding_window_causal_mask,
        )

        parameter = next(talker.parameters(), None)
        if parameter is None or parameter.device.type != "cuda":
            raise RuntimeError(
                "Legacy Qwen Talker graph capture requires a loaded model in "
                "the PyTorch cuda device namespace (CUDA or ROCm)."
            )
        if max_sequence_length <= 1:
            raise ValueError("Talker graph max sequence length must exceed one token.")

        self.talker = talker
        self.model = talker.model
        self.model_forward = model_forward or self.model.forward
        self.config = talker.config
        self.device = parameter.device
        self.device_index = self.device.index
        if self.device_index is None:
            self.device_index = torch.cuda.current_device()
        self.dtype = parameter.dtype
        self.max_sequence_length = max_sequence_length
        self.hidden_size = int(self.config.hidden_size)
        self.static_cache = StaticCache(
            config=self.model.config,
            max_cache_len=max_sequence_length,
        )
        self.input_buffer = torch.zeros(
            (1, 1, self.hidden_size),
            dtype=self.dtype,
            device=self.device,
        )
        self.output_buffer = torch.zeros_like(self.input_buffer)
        self.cache_position = torch.zeros(1, dtype=torch.long, device=self.device)
        self.rope_delta = torch.zeros((1, 1), dtype=torch.float32, device=self.device)
        self.position_ids = torch.zeros(
            (3, 1, 1),
            dtype=torch.float32,
            device=self.device,
        )
        self.attention_mask: torch.Tensor | None = None
        self._attention_masks: list[torch.Tensor | None] = []
        self._mask_key: tuple[int, ...] | None = None
        self._create_causal_mask = create_causal_mask
        self._create_sliding_window_causal_mask = create_sliding_window_causal_mask
        self.graph: torch.cuda.CUDAGraph | None = None
        self.last_prefill_length: int | None = None
        self.max_decode_position: int | None = None

    def _initialize_cache(self) -> None:
        config = self.model.config
        kv_heads = getattr(config, "num_key_value_heads", config.num_attention_heads)
        head_dim = getattr(
            config,
            "head_dim",
            config.hidden_size // config.num_attention_heads,
        )
        dummy = torch.zeros(
            (1, kv_heads, 1, head_dim),
            dtype=self.dtype,
            device=self.device,
        )
        for layer in self.static_cache.layers:
            if not layer.is_initialized:
                layer.lazy_initialization(dummy)

    def _mask_for_position(
        self,
        position: int,
        full_attention_mask: torch.Tensor | None,
    ) -> torch.Tensor | None:
        dummy = torch.zeros_like(self.input_buffer)
        cache_position = torch.tensor([position], dtype=torch.long, device=self.device)
        mask_function = (
            self._create_causal_mask
            if self.model.config.sliding_window is None
            else self._create_sliding_window_causal_mask
        )
        return mask_function(
            config=self.model.config,
            input_embeds=dummy,
            attention_mask=full_attention_mask,
            cache_position=cache_position,
            past_key_values=self.static_cache,
        )

    def _build_attention_masks(self, prompt_attention_mask: torch.Tensor | None) -> None:
        full_attention_mask = None
        mask_key: tuple[int, ...] = ()
        if prompt_attention_mask is not None:
            pad_counts = (prompt_attention_mask == 0).sum(dim=-1)
            mask_key = tuple(int(value) for value in pad_counts.reshape(-1).tolist())
            full_attention_mask = torch.ones(
                (prompt_attention_mask.shape[0], self.max_sequence_length),
                dtype=prompt_attention_mask.dtype,
                device=prompt_attention_mask.device,
            )
            for batch_index, pads in enumerate(mask_key):
                if pads:
                    full_attention_mask[batch_index, :pads] = 0
        if self._attention_masks and mask_key == self._mask_key:
            return

        self._attention_masks = [
            self._mask_for_position(position, full_attention_mask)
            for position in range(self.max_sequence_length)
        ]
        first_mask = self._attention_masks[0]
        if first_mask is None:
            self.attention_mask = None
        elif self.attention_mask is None:
            self.attention_mask = first_mask.clone()
        else:
            self.attention_mask.copy_(first_mask)
        self._mask_key = mask_key

    def _set_attention_mask(self, position: int) -> None:
        source = self._attention_masks[position]
        if source is None:
            if self.attention_mask is not None:
                raise RuntimeError("Talker attention-mask class changed after capture.")
            return
        if self.attention_mask is None:
            raise RuntimeError("Talker attention-mask class changed after capture.")
        self.attention_mask.copy_(source)

    def _decode_step(self) -> None:
        output = self.model_forward(
            input_ids=None,
            inputs_embeds=self.input_buffer,
            attention_mask=self.attention_mask,
            past_key_values=self.static_cache,
            cache_position=self.cache_position,
            position_ids=self.position_ids,
            use_cache=True,
            output_hidden_states=False,
        )
        self.output_buffer.copy_(output.last_hidden_state)

    @torch.inference_mode()
    def capture(
        self,
        *,
        position: int,
        prompt_attention_mask: torch.Tensor | None,
        warmup_runs: int = 3,
    ) -> None:
        self._initialize_cache()
        self._build_attention_masks(prompt_attention_mask)
        self.cache_position[0] = position
        self._set_attention_mask(position)
        for _ in range(warmup_runs):
            self._decode_step()
        torch.cuda.synchronize(self.device)

        capture_stream = torch.cuda.Stream(device=self.device)
        capture_stream.wait_stream(torch.cuda.current_stream(self.device))
        with torch.cuda.stream(capture_stream):
            self._decode_step()
            capture_stream.synchronize()
            self.graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(self.graph):
                self._decode_step()
        torch.cuda.current_stream(self.device).wait_stream(capture_stream)
        torch.cuda.synchronize(self.device)

    @torch.inference_mode()
    def load_prefill(
        self,
        past_key_values: Any,
        prompt_attention_mask: torch.Tensor | None,
        rope_delta: torch.Tensor | None,
    ) -> int:
        self.static_cache.reset()
        sequence_length = 0
        for layer_index, (key, value) in enumerate(past_key_values):
            sequence_length = int(key.shape[2])
            if sequence_length >= self.max_sequence_length:
                raise RuntimeError(
                    "Talker prefill exceeds the fixed graph cache "
                    f"({sequence_length} >= {self.max_sequence_length})."
                )
            positions = torch.arange(sequence_length, device=self.device)
            self.static_cache.update(
                key,
                value,
                layer_index,
                {"cache_position": positions},
            )
        self._build_attention_masks(prompt_attention_mask)
        if rope_delta is None:
            self.rope_delta.zero_()
        else:
            value = rope_delta
            if value.ndim == 1:
                value = value.unsqueeze(1)
            self.rope_delta.copy_(value.to(self.device, dtype=self.rope_delta.dtype))
        self.last_prefill_length = sequence_length
        return sequence_length

    @torch.inference_mode()
    def run(self, input_embeds: torch.Tensor, *, position: int) -> torch.Tensor:
        if self.graph is None:
            raise RuntimeError("Talker graph has not been captured.")
        if position >= self.max_sequence_length:
            raise RuntimeError(
                f"Talker decode position {position} exceeds graph capacity "
                f"{self.max_sequence_length}."
            )
        if input_embeds.shape != self.input_buffer.shape:
            raise RuntimeError(
                f"Talker graph expects {tuple(self.input_buffer.shape)}, got "
                f"{tuple(input_embeds.shape)}."
            )
        self.input_buffer.copy_(input_embeds)
        self.cache_position[0] = position
        self._set_attention_mask(position)
        position_value = self.rope_delta + self.cache_position[0].to(self.rope_delta.dtype)
        self.position_ids.copy_(position_value.unsqueeze(0).expand(3, -1, -1))
        self.graph.replay()
        if self.max_decode_position is None or position > self.max_decode_position:
            self.max_decode_position = position
        return self.output_buffer
