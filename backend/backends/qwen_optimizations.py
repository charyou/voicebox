"""Capability-gated experimental Qwen3-TTS inference optimizations.

The shipped default remains the upstream implementation. Experimental paths
must be explicitly requested and are expected to be benchmarked against the
same seed, prompt, corpus entry, and runtime before they are considered for a
default.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from types import SimpleNamespace
from typing import Any

import torch

logger = logging.getLogger(__name__)

_FALLBACK_COUNT_ATTR = "_voicebox_code_predictor_fallback_count"
_FALLBACK_REASON_ATTR = "_voicebox_code_predictor_last_fallback_reason"
_FAST_CONFIGURED_ATTR = "_voicebox_code_predictor_fast_configured"
_RUNTIME_DISABLED_ATTR = "_voicebox_code_predictor_runtime_disabled_reason"


class QwenCodePredictorRuntimeFallbackError(RuntimeError):
    """Signal that the full synthesis request must restart through upstream."""


@dataclass(frozen=True)
class QwenOptimizationStatus:
    requested: str
    selected: str
    available: bool
    reason: str
    source: str = "voicebox"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def qwen_code_predictor_runtime_status(model: Any) -> dict[str, Any]:
    """Return cumulative fallback telemetry for machine-readable run records."""

    predictor = getattr(
        getattr(getattr(model, "model", None), "talker", None),
        "code_predictor",
        None,
    )
    return {
        "fallback_count": int(getattr(predictor, _FALLBACK_COUNT_ATTR, 0)),
        "last_fallback_reason": getattr(predictor, _FALLBACK_REASON_ATTR, None),
        "runtime_disabled": bool(getattr(predictor, _RUNTIME_DISABLED_ATTR, None)),
        "runtime_disabled_reason": getattr(predictor, _RUNTIME_DISABLED_ATTR, None),
    }


def _record_fallback(predictor: Any, reason: str) -> None:
    setattr(
        predictor,
        _FALLBACK_COUNT_ATTR,
        int(getattr(predictor, _FALLBACK_COUNT_ATTR, 0)) + 1,
    )
    setattr(predictor, _FALLBACK_REASON_ATTR, reason)


def _capture_rng_state(device_value: torch.Tensor | torch.device | str) -> tuple[Any, Any, Any | None]:
    """Clone CPU and active-device generators without synchronizing the GPU."""

    cpu_state = torch.default_generator.clone_state()
    device = (
        device_value.device
        if isinstance(device_value, torch.Tensor)
        else torch.device(device_value)
    )
    if device.type == "cpu":
        return cpu_state, device, None

    device_module = getattr(torch, device.type, None)
    default_generators = getattr(device_module, "default_generators", ())
    device_index = device.index
    if device_index is None and device_module is not None:
        current_device = getattr(device_module, "current_device", None)
        device_index = current_device() if current_device is not None else None
    if device_index is None or device_index >= len(default_generators):
        raise RuntimeError(
            f"Generator cloning is unavailable for device type {device.type!r}.",
        )
    device_state = default_generators[device_index].clone_state()
    return cpu_state, device, device_state


def _restore_rng_state(state: tuple[Any, Any, Any | None]) -> None:
    """Restore a state captured by `_capture_rng_state`."""

    cpu_state, device, device_state = state
    torch.default_generator.set_state(cpu_state.get_state())
    if device_state is None:
        return

    device_module = getattr(torch, device.type)
    device_index = device.index
    if device_index is None:
        device_index = device_module.current_device()
    device_module.default_generators[device_index].graphsafe_set_state(device_state)


def execute_with_qwen_code_predictor_fallback[Result](
    model: Any,
    device: torch.device | str,
    operation: Callable[[], Result],
) -> Result:
    """Execute one full request with deterministic upstream retry on fast failure.

    RNG generators are cloned once at the request boundary. This avoids the
    synchronization/dispatch cost of snapshotting every acoustic-frame
    CodePredictor call.
    """

    predictor = getattr(
        getattr(getattr(model, "model", None), "talker", None),
        "code_predictor",
        None,
    )
    if not getattr(predictor, _FAST_CONFIGURED_ATTR, False) or getattr(
        predictor,
        _RUNTIME_DISABLED_ATTR,
        None,
    ):
        return operation()

    try:
        rng_state = _capture_rng_state(device)
    except Exception as error:
        reason = f"Request RNG state capture failed ({type(error).__name__}: {error})."
        _record_fallback(predictor, reason)
        setattr(predictor, _RUNTIME_DISABLED_ATTR, reason)
        logger.warning("Qwen fast CodePredictor disabled before request: %s", reason)
        return operation()

    try:
        return operation()
    except QwenCodePredictorRuntimeFallbackError:
        _restore_rng_state(rng_state)
        logger.warning(
            "Qwen fast CodePredictor restored request RNG state; retrying upstream.",
        )
        return operation()


def _sample_token(
    logits: torch.Tensor,
    *,
    do_sample: bool,
    temperature: float | None,
    top_k: int | None,
    top_p: float | None,
) -> torch.Tensor:
    """Match the upstream Transformers sampling order without GenerationMixin."""

    # GenerationMixin._sample clones and promotes next-token logits to float32
    # before applying processors. Sampling BF16 logits changes the fixed-seed
    # token path even when all warper parameters are identical.
    scores = logits.to(copy=True, dtype=torch.float32, device=logits.device)
    if not do_sample:
        return torch.argmax(scores, dim=-1, keepdim=True)

    from transformers.generation.logits_process import (
        TemperatureLogitsWarper,
        TopKLogitsWarper,
        TopPLogitsWarper,
    )

    if temperature is not None and temperature != 1.0:
        scores = TemperatureLogitsWarper(float(temperature))(None, scores)
    if top_k is not None and int(top_k) > 0:
        scores = TopKLogitsWarper(int(top_k))(None, scores)
    if top_p is not None and float(top_p) < 1.0:
        scores = TopPLogitsWarper(float(top_p))(None, scores)
    probabilities = torch.nn.functional.softmax(scores, dim=-1)
    return torch.multinomial(probabilities, num_samples=1)


def _fast_generate(
    predictor: Any,
    *,
    inputs_embeds: torch.Tensor,
    max_new_tokens: int,
    do_sample: bool,
    temperature: float | None,
    top_k: int | None,
    top_p: float | None,
) -> Any:
    """Run the fixed 31-step residual-codebook loop without HF generate()."""

    projected = predictor.small_to_mtp_projection(inputs_embeds)
    outputs = predictor.model(
        input_ids=None,
        inputs_embeds=projected,
        use_cache=True,
        output_hidden_states=False,
    )
    hidden_states = outputs.last_hidden_state
    past_key_values = outputs.past_key_values
    tokens: list[torch.Tensor] = []

    for step in range(max_new_tokens):
        logits = predictor.lm_head[step](hidden_states[:, -1, :])
        next_token = _sample_token(
            logits,
            do_sample=do_sample,
            temperature=temperature,
            top_k=top_k,
            top_p=top_p,
        )
        tokens.append(next_token)
        if step + 1 == max_new_tokens:
            break

        next_embedding = predictor.model.get_input_embeddings()[step](next_token)
        next_embedding = predictor.small_to_mtp_projection(next_embedding)
        outputs = predictor.model(
            input_ids=None,
            inputs_embeds=next_embedding,
            past_key_values=past_key_values,
            use_cache=True,
            output_hidden_states=False,
        )
        hidden_states = outputs.last_hidden_state
        past_key_values = outputs.past_key_values

    return SimpleNamespace(sequences=torch.cat(tokens, dim=-1))


def configure_qwen_code_predictor(model: Any, requested: str) -> QwenOptimizationStatus:
    """Select the upstream or experimental direct CodePredictor loop.

    Unknown model layouts and call signatures retain the upstream method.
    Runtime failures restore CPU and active-device RNG state before retrying
    through the original upstream method.
    """

    normalized = requested.strip().lower()
    if normalized in {"", "upstream", "default", "dynamic"}:
        return QwenOptimizationStatus(
            requested=normalized or "upstream",
            selected="upstream",
            available=True,
            reason="Upstream Transformers GenerationMixin path selected.",
            source="qwen-tts",
        )
    if normalized != "fast":
        return QwenOptimizationStatus(
            requested=normalized,
            selected="upstream",
            available=False,
            reason=f"Unknown CodePredictor implementation: {requested!r}.",
            source="qwen-tts",
        )

    predictor = getattr(getattr(getattr(model, "model", None), "talker", None), "code_predictor", None)
    required = ("generate", "model", "lm_head", "small_to_mtp_projection", "config")
    missing = [name for name in required if not hasattr(predictor, name)]
    if missing:
        return QwenOptimizationStatus(
            requested="fast",
            selected="upstream",
            available=False,
            reason=f"Installed qwen-tts CodePredictor lacks: {', '.join(missing)}.",
            source="qwen-tts",
        )

    expected_steps = int(getattr(predictor.config, "num_code_groups", 0)) - 1
    if expected_steps <= 0 or len(predictor.lm_head) != expected_steps:
        return QwenOptimizationStatus(
            requested="fast",
            selected="upstream",
            available=False,
            reason=(
                "CodePredictor code-group layout is incompatible with the "
                f"direct loop (groups={expected_steps + 1}, heads={len(predictor.lm_head)})."
            ),
            source="qwen-tts",
        )

    upstream_generate = predictor.generate
    setattr(predictor, _FALLBACK_COUNT_ATTR, 0)
    setattr(predictor, _FALLBACK_REASON_ATTR, None)
    setattr(predictor, _FAST_CONFIGURED_ATTR, True)
    setattr(predictor, _RUNTIME_DISABLED_ATTR, None)

    def generate_fast(*args: Any, **kwargs: Any) -> Any:
        if getattr(predictor, _RUNTIME_DISABLED_ATTR, None):
            return upstream_generate(*args, **kwargs)
        if args:
            reason = "Fast CodePredictor requires keyword-only generate inputs."
            _record_fallback(predictor, reason)
            logger.info("Qwen fast CodePredictor fell back before sampling: %s", reason)
            return upstream_generate(*args, **kwargs)
        original_kwargs = dict(kwargs)
        if "max_new_tokens" not in kwargs or "inputs_embeds" not in kwargs:
            reason = "Required max_new_tokens or inputs_embeds argument is missing."
            _record_fallback(predictor, reason)
            logger.info("Qwen fast CodePredictor fell back before sampling: %s", reason)
            return upstream_generate(**original_kwargs)

        max_new_tokens = int(kwargs.pop("max_new_tokens"))
        inputs_embeds = kwargs.pop("inputs_embeds")
        do_sample = bool(kwargs.pop("do_sample", False))
        top_p = kwargs.pop("top_p", None)
        top_k = kwargs.pop("top_k", None)
        temperature = kwargs.pop("temperature", None)
        kwargs.pop("output_hidden_states", None)
        kwargs.pop("return_dict_in_generate", None)
        unsupported = sorted(key for key, value in kwargs.items() if value is not None)
        if max_new_tokens != expected_steps or unsupported:
            reason = (
                f"Incompatible call shape (steps={max_new_tokens}, "
                f"unsupported={unsupported})."
            )
            _record_fallback(predictor, reason)
            logger.info(
                "Qwen fast CodePredictor fell back before sampling: %s",
                reason,
            )
            return upstream_generate(**original_kwargs)

        try:
            return _fast_generate(
                predictor,
                inputs_embeds=inputs_embeds,
                max_new_tokens=max_new_tokens,
                do_sample=do_sample,
                temperature=temperature,
                top_k=top_k,
                top_p=top_p,
            )
        except Exception as error:
            reason = f"Runtime failure ({type(error).__name__}: {error})."
            _record_fallback(predictor, reason)
            setattr(predictor, _RUNTIME_DISABLED_ATTR, reason)
            logger.exception(
                "Qwen fast CodePredictor disabled; full request must retry: %s",
                reason,
            )
            raise QwenCodePredictorRuntimeFallbackError(reason) from error

    predictor.generate = generate_fast
    return QwenOptimizationStatus(
        requested="fast",
        selected="fast",
        available=True,
        reason=(
            "Direct fixed-length residual-codebook loop selected; "
            "Transformers GenerationMixin remains the explicit fallback."
        ),
        source="voicebox-experimental",
    )
