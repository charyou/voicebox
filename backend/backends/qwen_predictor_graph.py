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

    @torch.inference_mode()
    def capture(self, *, warmup_runs: int = 3) -> None:
        self._initialize_cache()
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

    @torch.inference_mode()
    def run(self, inputs_embeds: torch.Tensor) -> torch.Tensor:
        if self.graph is None:
            raise RuntimeError("CodePredictor graph has not been captured.")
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
        self.graph.replay()
        return self.output_tokens.clone()
