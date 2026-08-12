"""Qwen3-TTS CodePredictor-only legacy CUDA/HIP graph execution.

This is deliberately Qwen-scoped.  It adapts the StaticCache + CUDAGraph
pattern demonstrated by faster-qwen3-tts to the installed qwen-tts model while
leaving the shape-growing Talker on its upstream eager path.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import torch


@dataclass(frozen=True)
class PredictorGraphKey:
    batch_size: int
    dtype: torch.dtype
    do_sample: bool
    temperature: float | None
    top_k: int | None
    top_p: float | None


class QwenCodePredictorGraph:
    """Capture and replay one complete residual-codebook loop."""

    def __init__(
        self,
        predictor: Any,
        input_example: torch.Tensor,
        *,
        max_new_tokens: int,
        do_sample: bool,
        temperature: float | None,
        top_k: int | None,
        top_p: float | None,
        capture_diagnostics: bool = False,
    ) -> None:
        from transformers import StaticCache
        from transformers.masking_utils import (
            create_causal_mask,
            create_sliding_window_causal_mask,
        )

        if input_example.device.type != "cuda":
            raise RuntimeError(
                "Legacy Qwen CodePredictor graph capture requires the PyTorch "
                "cuda device namespace (CUDA or ROCm)."
            )
        if input_example.ndim != 3 or input_example.shape[1] != 2:
            raise RuntimeError(
                f"Expected CodePredictor input shape [batch, 2, hidden], got {tuple(input_example.shape)}."
            )

        self.predictor = predictor
        self.model = predictor.model
        self.max_new_tokens = max_new_tokens
        self.do_sample = do_sample
        self.temperature = temperature
        self.top_k = top_k
        self.top_p = top_p
        self.capture_diagnostics = capture_diagnostics
        self.device = input_example.device
        self.device_index = self.device.index
        if self.device_index is None:
            self.device_index = torch.cuda.current_device()
        self.dtype = input_example.dtype
        self.input_buffer = torch.empty_like(input_example)
        self.output_tokens = torch.empty(
            (input_example.shape[0], max_new_tokens),
            dtype=torch.long,
            device=self.device,
        )
        self.diagnostic_logits: list[torch.Tensor] = []
        if capture_diagnostics:
            self.diagnostic_logits = [
                torch.empty(
                    input_example.shape[0],
                    head.out_features,
                    dtype=input_example.dtype,
                    device=self.device,
                )
                for head in predictor.lm_head
            ]
        self.cache_positions = [
            torch.arange(2, device=self.device),
            *[
                torch.tensor([2 + step], device=self.device)
                for step in range(max_new_tokens - 1)
            ],
        ]
        self.static_cache = StaticCache(
            config=self.model.config,
            max_cache_len=2 + max_new_tokens,
        )
        self._create_causal_mask = create_causal_mask
        self._create_sliding_window_causal_mask = create_sliding_window_causal_mask
        self._attention_masks: list[dict[str, torch.Tensor | None]] = []
        self.graph: torch.cuda.CUDAGraph | None = None
        self._cache_data_ptrs: tuple[tuple[int, int], ...] | None = None
        self._device_sentinel_value = 0x51505244
        self._device_sentinel = torch.full(
            (),
            self._device_sentinel_value,
            dtype=torch.int64,
            device=self.device,
        )
        self._device_sentinel_data_ptr = self._device_sentinel.data_ptr()
        self._replay_canary_input = torch.zeros((), dtype=torch.int64, device=self.device)
        self._replay_canary_output = torch.full((), -1, dtype=torch.int64, device=self.device)
        self._replay_epoch = 0
        self._request_replayed = False

    @property
    def key(self) -> PredictorGraphKey:
        return PredictorGraphKey(
            batch_size=self.input_buffer.shape[0],
            dtype=self.dtype,
            do_sample=self.do_sample,
            temperature=self.temperature,
            top_k=self.top_k,
            top_p=self.top_p,
        )

    def _initialize_cache(self) -> None:
        config = self.model.config
        kv_heads = getattr(config, "num_key_value_heads", config.num_attention_heads)
        head_dim = getattr(
            config,
            "head_dim",
            config.hidden_size // config.num_attention_heads,
        )
        dummy = torch.zeros(
            self.input_buffer.shape[0],
            kv_heads,
            1,
            head_dim,
            dtype=self.dtype,
            device=self.device,
        )
        for layer in self.static_cache.layers:
            if not layer.is_initialized:
                layer.lazy_initialization(dummy)

    def _cache_pointer_signature(self) -> tuple[tuple[int, int], ...]:
        return tuple(
            (layer.keys.data_ptr(), layer.values.data_ptr())
            for layer in self.static_cache.layers
            if layer.is_initialized
        )

    def _assert_cache_identity(self) -> None:
        if self._cache_data_ptrs is None:
            return
        if self._cache_pointer_signature() != self._cache_data_ptrs:
            raise RuntimeError(
                "CodePredictor StaticCache tensor identity changed after graph capture."
            )

    def _assert_runtime_context(self) -> None:
        if not torch.cuda.is_available() or self.device_index >= torch.cuda.device_count():
            raise RuntimeError("CodePredictor graph CUDA/HIP device context is unavailable.")
        if self._device_sentinel.data_ptr() != self._device_sentinel_data_ptr:
            raise RuntimeError("CodePredictor graph device sentinel address changed.")

    def begin_request(self) -> None:
        self._assert_runtime_context()
        self._assert_cache_identity()
        self._request_replayed = False
        self._replay_canary_output.fill_(-1)

    def validate_request(self) -> None:
        self._assert_runtime_context()
        self._assert_cache_identity()
        torch.cuda.synchronize(self.device)
        if int(self._device_sentinel.item()) != self._device_sentinel_value:
            raise RuntimeError("CodePredictor graph device sentinel was corrupted.")
        if self._request_replayed and int(self._replay_canary_output.item()) != int(
            self._replay_canary_input.item()
        ):
            raise RuntimeError("CodePredictor graph replay canary did not complete.")

    def _attention_mask(
        self,
        input_embeds: torch.Tensor,
        cache_position: torch.Tensor,
    ) -> dict[str, torch.Tensor | None]:
        full = self._create_causal_mask(
            config=self.model.config,
            input_embeds=input_embeds,
            attention_mask=None,
            cache_position=cache_position,
            past_key_values=self.static_cache,
        )
        masks: dict[str, torch.Tensor | None] = {"full_attention": full}
        layer_types = getattr(self.model.config, "layer_types", ())
        if "sliding_attention" in layer_types:
            masks["sliding_attention"] = self._create_sliding_window_causal_mask(
                config=self.model.config,
                input_embeds=input_embeds,
                attention_mask=None,
                cache_position=cache_position,
                past_key_values=self.static_cache,
            )
        return masks

    def _build_attention_masks(self) -> None:
        projected_size = self.model.config.hidden_size
        batch_size = self.input_buffer.shape[0]
        self._attention_masks = []
        for index, cache_position in enumerate(self.cache_positions):
            sequence_length = 2 if index == 0 else 1
            dummy = torch.zeros(
                batch_size,
                sequence_length,
                projected_size,
                dtype=self.dtype,
                device=self.device,
            )
            self._attention_masks.append(self._attention_mask(dummy, cache_position))

    def _sample(self, logits: torch.Tensor) -> torch.Tensor:
        # Imported lazily to avoid a module cycle during backend discovery.
        from .qwen_optimizations import _sample_token

        return _sample_token(
            logits,
            do_sample=self.do_sample,
            temperature=self.temperature,
            top_k=self.top_k,
            top_p=self.top_p,
        )

    def _full_loop(self) -> None:
        # Resetting inside capture prevents ten host-launched cache-zero kernels
        # from preceding every replay.
        self.static_cache.reset()
        hidden = self.predictor.small_to_mtp_projection(self.input_buffer)
        output = self.model(
            input_ids=None,
            inputs_embeds=hidden,
            attention_mask=self._attention_masks[0],
            past_key_values=self.static_cache,
            cache_position=self.cache_positions[0],
            use_cache=True,
            output_hidden_states=False,
        )
        hidden = output.last_hidden_state

        for step in range(self.max_new_tokens):
            logits = self.predictor.lm_head[step](hidden[:, -1, :])
            if self.capture_diagnostics:
                self.diagnostic_logits[step].copy_(logits)
            token = self._sample(logits)
            self.output_tokens[:, step : step + 1].copy_(token)
            if step + 1 == self.max_new_tokens:
                break

            embedding = self.model.get_input_embeddings()[step](token)
            embedding = self.predictor.small_to_mtp_projection(embedding)
            output = self.model(
                input_ids=None,
                inputs_embeds=embedding,
                attention_mask=self._attention_masks[step + 1],
                past_key_values=self.static_cache,
                cache_position=self.cache_positions[step + 1],
                use_cache=True,
                output_hidden_states=False,
            )
            hidden = output.last_hidden_state
        self._replay_canary_output.copy_(self._replay_canary_input)

    @torch.inference_mode()
    def capture(self, *, warmup_runs: int = 3) -> None:
        self._initialize_cache()
        self._cache_data_ptrs = self._cache_pointer_signature()
        self._build_attention_masks()
        self.input_buffer.copy_(torch.zeros_like(self.input_buffer))
        for _ in range(warmup_runs):
            self._full_loop()
        torch.cuda.synchronize(self.device)

        capture_stream = torch.cuda.Stream(device=self.device)
        capture_stream.wait_stream(torch.cuda.current_stream(self.device))
        with torch.cuda.stream(capture_stream):
            self._full_loop()
            capture_stream.synchronize()
            self.graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(self.graph):
                self._full_loop()
        torch.cuda.current_stream(self.device).wait_stream(capture_stream)
        torch.cuda.synchronize(self.device)
        self._assert_cache_identity()

    @torch.inference_mode()
    def run(self, inputs_embeds: torch.Tensor) -> torch.Tensor:
        if self.graph is None:
            raise RuntimeError("CodePredictor graph has not been captured.")
        self._assert_runtime_context()
        self._assert_cache_identity()
        if tuple(inputs_embeds.shape) != tuple(self.input_buffer.shape):
            raise RuntimeError(
                f"Captured input shape {tuple(self.input_buffer.shape)} does not match "
                f"request shape {tuple(inputs_embeds.shape)}."
            )
        if inputs_embeds.dtype != self.dtype or inputs_embeds.device != self.device:
            raise RuntimeError(
                "CodePredictor graph input dtype/device changed after capture "
                f"({inputs_embeds.dtype}/{inputs_embeds.device} versus {self.dtype}/{self.device})."
            )
        self.input_buffer.copy_(inputs_embeds)
        self._replay_epoch += 1
        self._replay_canary_input.fill_(self._replay_epoch)
        self._replay_canary_output.fill_(-1)
        self.graph.replay()
        self._request_replayed = True
        return self.output_tokens.clone()

    @torch.inference_mode()
    def run_eager(
        self,
        inputs_embeds: torch.Tensor,
    ) -> tuple[torch.Tensor, list[torch.Tensor]]:
        """Diagnostic host-launched twin using the graph's exact static buffers."""
        if not self.capture_diagnostics:
            raise RuntimeError("Eager parity tracing requires capture_diagnostics=True.")
        self.input_buffer.copy_(inputs_embeds)
        self._full_loop()
        torch.cuda.synchronize(self.device)
        return self.output_tokens.clone(), [value.clone() for value in self.diagnostic_logits]
