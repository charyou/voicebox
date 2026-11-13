"""Capability-gated Qwen3-TTS inference optimizations.

The CodePredictor graph is the supported default on compatible CUDA-namespace
devices. Unsupported devices and call shapes retain the upstream path. New
experimental paths must still be benchmarked against the same seed, prompt,
corpus entry, and runtime before promotion.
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
_GRAPH_CAPTURE_COUNT_ATTR = "_voicebox_code_predictor_graph_capture_count"
_GRAPH_REPLAY_COUNT_ATTR = "_voicebox_code_predictor_graph_replay_count"
_GRAPH_INSTANCE_ATTR = "_voicebox_code_predictor_graph_instance"
_GRAPH_HEALTH_FAILURE_COUNT_ATTR = "_voicebox_graph_health_failure_count"
_GRAPH_SEMANTIC_FALLBACK_COUNT_ATTR = "_voicebox_graph_semantic_fallback_count"
_GRAPH_SEMANTIC_FALLBACK_REASON_ATTR = "_voicebox_graph_semantic_fallback_reason"
_REQUEST_FORCE_UPSTREAM_ATTR = "_voicebox_code_predictor_request_force_upstream"
_RUNTIME_DISABLED_ATTR = "_voicebox_code_predictor_runtime_disabled_reason"
_TALKER_CAPTURE_COUNT_ATTR = "_voicebox_talker_graph_capture_count"
_TALKER_REPLAY_COUNT_ATTR = "_voicebox_talker_graph_replay_count"
_TALKER_FALLBACK_COUNT_ATTR = "_voicebox_talker_graph_fallback_count"
_TALKER_FALLBACK_REASON_ATTR = "_voicebox_talker_graph_last_fallback_reason"
_TALKER_DISABLED_ATTR = "_voicebox_talker_graph_runtime_disabled_reason"
_TALKER_PREFILL_LENGTH_ATTR = "_voicebox_talker_graph_last_prefill_length"
_TALKER_MAX_POSITION_ATTR = "_voicebox_talker_graph_max_decode_position"
_TALKER_GRAPH_INSTANCE_ATTR = "_voicebox_talker_graph_instance"
_REQUEST_EPOCH_ATTR = "_voicebox_graph_request_epoch"


class QwenCodePredictorRuntimeFallbackError(RuntimeError):
    """Signal that the full synthesis request must restart through upstream."""


class QwenSemanticHealthError(QwenCodePredictorRuntimeFallbackError):
    """Signal that a valid graph replay produced implausible request output."""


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
    talker = getattr(getattr(model, "model", None), "talker", None)
    return {
        "fallback_count": int(getattr(predictor, _FALLBACK_COUNT_ATTR, 0)),
        "last_fallback_reason": getattr(predictor, _FALLBACK_REASON_ATTR, None),
        "runtime_disabled": bool(getattr(predictor, _RUNTIME_DISABLED_ATTR, None)),
        "runtime_disabled_reason": getattr(predictor, _RUNTIME_DISABLED_ATTR, None),
        "graph_capture_count": int(getattr(predictor, _GRAPH_CAPTURE_COUNT_ATTR, 0)),
        "graph_replay_count": int(getattr(predictor, _GRAPH_REPLAY_COUNT_ATTR, 0)),
        "graph_health_failure_count": int(
            getattr(predictor, _GRAPH_HEALTH_FAILURE_COUNT_ATTR, 0)
        ),
        "graph_semantic_fallback_count": int(
            getattr(predictor, _GRAPH_SEMANTIC_FALLBACK_COUNT_ATTR, 0)
        ),
        "graph_semantic_fallback_reason": getattr(
            predictor,
            _GRAPH_SEMANTIC_FALLBACK_REASON_ATTR,
            None,
        ),
        "talker_graph_capture_count": int(getattr(talker, _TALKER_CAPTURE_COUNT_ATTR, 0)),
        "talker_graph_replay_count": int(getattr(talker, _TALKER_REPLAY_COUNT_ATTR, 0)),
        "talker_graph_fallback_count": int(getattr(talker, _TALKER_FALLBACK_COUNT_ATTR, 0)),
        "talker_graph_last_fallback_reason": getattr(talker, _TALKER_FALLBACK_REASON_ATTR, None),
        "talker_graph_runtime_disabled": bool(getattr(talker, _TALKER_DISABLED_ATTR, None)),
        "talker_graph_runtime_disabled_reason": getattr(talker, _TALKER_DISABLED_ATTR, None),
        "talker_graph_last_prefill_length": getattr(talker, _TALKER_PREFILL_LENGTH_ATTR, None),
        "talker_graph_max_decode_position": getattr(talker, _TALKER_MAX_POSITION_ATTR, None),
    }


def _graph_instances(model: Any) -> tuple[Any | None, Any | None, Any | None]:
    talker = getattr(getattr(model, "model", None), "talker", None)
    predictor = getattr(talker, "code_predictor", None)
    return (
        predictor,
        getattr(predictor, _GRAPH_INSTANCE_ATTR, None),
        getattr(talker, _TALKER_GRAPH_INSTANCE_ATTR, None),
    )


def _disable_graph_health_failure(model: Any, error: Exception) -> None:
    predictor, _predictor_graph, talker_graph = _graph_instances(model)
    talker = getattr(getattr(model, "model", None), "talker", None)
    reason = f"Graph device/context health failure ({type(error).__name__}: {error})."
    _record_fallback(predictor, reason)
    setattr(predictor, _RUNTIME_DISABLED_ATTR, reason)
    setattr(
        predictor,
        _GRAPH_HEALTH_FAILURE_COUNT_ATTR,
        int(getattr(predictor, _GRAPH_HEALTH_FAILURE_COUNT_ATTR, 0)) + 1,
    )
    if talker_graph is not None:
        _record_talker_fallback(talker, reason)
        setattr(talker, _TALKER_DISABLED_ATTR, reason)
    logger.exception("Qwen graph health check failed; full request must retry: %s", reason)
    raise QwenCodePredictorRuntimeFallbackError(reason) from error


def _begin_graph_request(model: Any) -> None:
    predictor, predictor_graph, talker_graph = _graph_instances(model)
    talker = getattr(getattr(model, "model", None), "talker", None)
    if predictor_graph is None and talker_graph is None:
        if getattr(predictor, _FAST_CONFIGURED_ATTR, False):
            setattr(talker, _REQUEST_EPOCH_ATTR, int(getattr(talker, _REQUEST_EPOCH_ATTR, 0)) + 1)
        return
    try:
        setattr(talker, _REQUEST_EPOCH_ATTR, int(getattr(talker, _REQUEST_EPOCH_ATTR, 0)) + 1)
        if predictor_graph is not None:
            predictor_graph.begin_request()
        if talker_graph is not None:
            talker_graph.begin_request()
    except Exception as error:
        _disable_graph_health_failure(model, error)


def _validate_graph_request(model: Any) -> None:
    _predictor, predictor_graph, talker_graph = _graph_instances(model)
    try:
        if predictor_graph is not None:
            predictor_graph.validate_request()
        if talker_graph is not None:
            talker_graph.validate_request()
    except Exception as error:
        _disable_graph_health_failure(model, error)


def _record_fallback(predictor: Any, reason: str) -> None:
    setattr(
        predictor,
        _FALLBACK_COUNT_ATTR,
        int(getattr(predictor, _FALLBACK_COUNT_ATTR, 0)) + 1,
    )
    setattr(predictor, _FALLBACK_REASON_ATTR, reason)


def _record_talker_fallback(talker: Any, reason: str) -> None:
    setattr(
        talker,
        _TALKER_FALLBACK_COUNT_ATTR,
        int(getattr(talker, _TALKER_FALLBACK_COUNT_ATTR, 0)) + 1,
    )
    setattr(talker, _TALKER_FALLBACK_REASON_ATTR, reason)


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
    *,
    result_validator: Callable[[Result], str | None] | None = None,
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
        _begin_graph_request(model)
        result = operation()
        _validate_graph_request(model)
        if result_validator is not None:
            reason = result_validator(result)
            if reason:
                _record_fallback(predictor, reason)
                setattr(
                    predictor,
                    _GRAPH_SEMANTIC_FALLBACK_COUNT_ATTR,
                    int(getattr(predictor, _GRAPH_SEMANTIC_FALLBACK_COUNT_ATTR, 0)) + 1,
                )
                setattr(predictor, _GRAPH_SEMANTIC_FALLBACK_REASON_ATTR, reason)
                raise QwenSemanticHealthError(reason)
        return result
    except QwenCodePredictorRuntimeFallbackError as error:
        _restore_rng_state(rng_state)
        logger.warning(
            "Qwen experimental CodePredictor restored request RNG state; retrying upstream (%s).",
            error,
        )
        setattr(predictor, _REQUEST_FORCE_UPSTREAM_ATTR, True)
        try:
            return operation()
        finally:
            setattr(predictor, _REQUEST_FORCE_UPSTREAM_ATTR, False)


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


def _configure_qwen_talker_graph(model: Any) -> tuple[bool, str]:
    """Patch the installed Talker transformer decode forward with a graph path."""

    import os

    talker = getattr(getattr(model, "model", None), "talker", None)
    predictor = getattr(talker, "code_predictor", None)
    required = (
        "generate",
        "forward",
        "model",
        "codec_head",
        "get_input_embeddings",
        "config",
    )
    missing = [name for name in required if not hasattr(talker, name)]
    if missing:
        return False, f"Installed qwen-tts Talker lacks: {', '.join(missing)}."
    if predictor is None or not getattr(predictor, _FAST_CONFIGURED_ATTR, False):
        return False, "Talker graph requires the configured CodePredictor graph path."

    parameter = next(talker.parameters(), None)
    graph_api = getattr(getattr(torch, "cuda", None), "CUDAGraph", None)
    if (
        parameter is None
        or parameter.device.type != "cuda"
        or not torch.cuda.is_available()
        or graph_api is None
    ):
        return False, (
            "Talker graph requires a loaded CUDA-namespace model and legacy "
            "torch.cuda.CUDAGraph support."
        )

    # Keep the experimental static allocation bounded. Requests that exhaust
    # it disable full-graph for the model instance and retry wholly upstream.
    raw_max_sequence = os.environ.get("VOICEBOX_QWEN_TALKER_GRAPH_MAX_SEQUENCE", "2048")
    try:
        max_sequence_length = int(raw_max_sequence)
    except ValueError:
        return False, (
            "VOICEBOX_QWEN_TALKER_GRAPH_MAX_SEQUENCE must be an integer, got "
            f"{raw_max_sequence!r}."
        )
    if max_sequence_length < 256:
        return False, "Talker graph sequence capacity must be at least 256 tokens."

    talker_model = talker.model
    upstream_model_forward = talker_model.forward
    graph_holder: dict[str, Any] = {}
    setattr(talker, _TALKER_CAPTURE_COUNT_ATTR, 0)
    setattr(talker, _TALKER_REPLAY_COUNT_ATTR, 0)
    setattr(talker, _TALKER_FALLBACK_COUNT_ATTR, 0)
    setattr(talker, _TALKER_FALLBACK_REASON_ATTR, None)
    setattr(talker, _TALKER_DISABLED_ATTR, None)
    setattr(talker, _TALKER_PREFILL_LENGTH_ATTR, None)
    setattr(talker, _TALKER_MAX_POSITION_ATTR, None)
    setattr(talker, _TALKER_GRAPH_INSTANCE_ATTR, None)
    setattr(talker, _REQUEST_EPOCH_ATTR, 0)

    def model_forward_graph(*args: Any, **kwargs: Any) -> Any:
        if getattr(talker, _TALKER_DISABLED_ATTR, None):
            return upstream_model_forward(*args, **kwargs)
        inputs_embeds = kwargs.get("inputs_embeds")
        past_key_values = kwargs.get("past_key_values")
        use_cache = kwargs.get("use_cache", True)
        output_attentions = kwargs.get("output_attentions", False)
        if (
            args
            or inputs_embeds is None
            or inputs_embeds.ndim != 3
            or inputs_embeds.shape[0] != 1
            or inputs_embeds.shape[1] != 1
            or past_key_values is None
            or not use_cache
            or output_attentions
        ):
            return upstream_model_forward(*args, **kwargs)

        try:
            from transformers.modeling_outputs import BaseModelOutputWithPast

            from .qwen_talker_graph import QwenTalkerGraph

            graph = graph_holder.get("graph")
            if graph is None:
                graph = QwenTalkerGraph(
                    talker,
                    max_sequence_length=max_sequence_length,
                    model_forward=upstream_model_forward,
                )
                graph_holder["graph"] = graph
                setattr(talker, _TALKER_GRAPH_INSTANCE_ATTR, graph)
            cache_position = kwargs.get("cache_position")
            if cache_position is None or cache_position.numel() != 1:
                raise RuntimeError("Talker graph decode requires one cache position.")
            position = int(cache_position.item())
            attention_mask = kwargs.get("attention_mask")
            if past_key_values is not graph.static_cache:
                prefill_length = graph.load_prefill(
                    past_key_values,
                    attention_mask,
                    getattr(talker, "rope_deltas", None),
                    int(getattr(talker, _REQUEST_EPOCH_ATTR, 0)),
                )
                if position != prefill_length:
                    raise RuntimeError(
                        "Talker graph cache position does not match eager prefill "
                        f"({position} != {prefill_length})."
                    )
            if graph.graph is None:
                graph.capture(position=position, prompt_attention_mask=attention_mask)
                setattr(talker, _TALKER_CAPTURE_COUNT_ATTR, 1)
                logger.info(
                    "Captured Qwen Talker legacy graph (max_sequence_length=%d).",
                    max_sequence_length,
                )
            hidden = graph.run(
                inputs_embeds,
                position=position,
                request_epoch=int(getattr(talker, _REQUEST_EPOCH_ATTR, 0)),
            ).clone()
            setattr(
                talker,
                _TALKER_REPLAY_COUNT_ATTR,
                int(getattr(talker, _TALKER_REPLAY_COUNT_ATTR, 0)) + 1,
            )
            setattr(talker, _TALKER_PREFILL_LENGTH_ATTR, graph.last_prefill_length)
            setattr(talker, _TALKER_MAX_POSITION_ATTR, graph.max_decode_position)
            return BaseModelOutputWithPast(
                last_hidden_state=hidden,
                past_key_values=graph.static_cache,
                hidden_states=(hidden,),
                attentions=None,
            )
        except Exception as error:
            reason = f"Talker graph runtime failure ({type(error).__name__}: {error})."
            _record_talker_fallback(talker, reason)
            setattr(talker, _TALKER_DISABLED_ATTR, reason)
            setattr(predictor, _RUNTIME_DISABLED_ATTR, reason)
            talker_model.forward = upstream_model_forward
            logger.exception(
                "Qwen Talker graph disabled; full request must retry: %s",
                reason,
            )
            raise QwenCodePredictorRuntimeFallbackError(reason) from error

    talker_model.forward = model_forward_graph
    return True, (
        "Talker eager prefill plus fixed StaticCache single-token CUDAGraph selected "
        f"inside the upstream sampling loop (capacity={max_sequence_length}); "
        "full-request fallback is enabled."
    )


def configure_qwen_code_predictor(model: Any, requested: str) -> QwenOptimizationStatus:
    """Select the upstream, direct, or graph CodePredictor implementation.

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
    if normalized not in {"fast", "graph", "full-graph"}:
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
            requested=normalized,
            selected="upstream",
            available=False,
            reason=f"Installed qwen-tts CodePredictor lacks: {', '.join(missing)}.",
            source="qwen-tts",
        )

    expected_steps = int(getattr(predictor.config, "num_code_groups", 0)) - 1
    if expected_steps <= 0 or len(predictor.lm_head) != expected_steps:
        return QwenOptimizationStatus(
            requested=normalized,
            selected="upstream",
            available=False,
            reason=(
                "CodePredictor code-group layout is incompatible with the "
                f"direct loop (groups={expected_steps + 1}, heads={len(predictor.lm_head)})."
            ),
            source="qwen-tts",
        )

    if normalized in {"graph", "full-graph"}:
        parameter = next(predictor.parameters(), None)
        graph_api = getattr(getattr(torch, "cuda", None), "CUDAGraph", None)
        if (
            parameter is None
            or parameter.device.type != "cuda"
            or not torch.cuda.is_available()
            or graph_api is None
        ):
            return QwenOptimizationStatus(
                requested="graph",
                selected="upstream",
                available=False,
                reason=(
                    "CodePredictor graph requires a loaded CUDA-namespace model and "
                    "legacy torch.cuda.CUDAGraph support."
                ),
                source="qwen-tts",
            )

    upstream_generate = predictor.generate
    setattr(predictor, _FALLBACK_COUNT_ATTR, 0)
    setattr(predictor, _FALLBACK_REASON_ATTR, None)
    setattr(predictor, _FAST_CONFIGURED_ATTR, True)
    setattr(predictor, _RUNTIME_DISABLED_ATTR, None)
    setattr(predictor, _GRAPH_CAPTURE_COUNT_ATTR, 0)
    setattr(predictor, _GRAPH_REPLAY_COUNT_ATTR, 0)
    setattr(predictor, _GRAPH_INSTANCE_ATTR, None)
    setattr(predictor, _GRAPH_HEALTH_FAILURE_COUNT_ATTR, 0)
    setattr(predictor, _GRAPH_SEMANTIC_FALLBACK_COUNT_ATTR, 0)
    setattr(predictor, _GRAPH_SEMANTIC_FALLBACK_REASON_ATTR, None)
    setattr(predictor, _REQUEST_FORCE_UPSTREAM_ATTR, False)
    talker = getattr(getattr(model, "model", None), "talker", None)
    setattr(talker, _REQUEST_EPOCH_ATTR, 0)

    if normalized in {"graph", "full-graph"}:
        import os

        graph_holder: dict[Any, Any] = {}
        try:
            # One key per batch shape. Design rounds use 2-4 rows and Base uses
            # B1/B2/B4, so 2 keys silently pushed the third shape to upstream.
            max_graph_keys = max(1, int(os.environ.get("VOICEBOX_QWEN_GRAPH_MAX_KEYS", "4")))
        except ValueError:
            max_graph_keys = 2

        def generate_graph(*args: Any, **kwargs: Any) -> Any:
            if getattr(predictor, _RUNTIME_DISABLED_ATTR, None) or getattr(
                predictor,
                _REQUEST_FORCE_UPSTREAM_ATTR,
                False,
            ):
                return upstream_generate(*args, **kwargs)
            if args or "max_new_tokens" not in kwargs or "inputs_embeds" not in kwargs:
                reason = "Graph CodePredictor requires keyword-only generate inputs."
                _record_fallback(predictor, reason)
                logger.info("Qwen graph CodePredictor fell back before capture: %s", reason)
                return upstream_generate(*args, **kwargs)

            original_kwargs = dict(kwargs)
            max_new_tokens = int(kwargs.pop("max_new_tokens"))
            inputs_embeds = kwargs.pop("inputs_embeds")
            do_sample = bool(kwargs.pop("do_sample", False))
            top_p = kwargs.pop("top_p", None)
            top_k = kwargs.pop("top_k", None)
            temperature = kwargs.pop("temperature", None)
            kwargs.pop("output_hidden_states", None)
            kwargs.pop("return_dict_in_generate", None)
            unsupported = sorted(key for key, value in kwargs.items() if value is not None)
            if (
                max_new_tokens != expected_steps
                or inputs_embeds.ndim != 3
                or inputs_embeds.shape[0] < 1
                or unsupported
            ):
                reason = (
                    f"Incompatible graph call shape (steps={max_new_tokens}, "
                    f"shape={tuple(inputs_embeds.shape)}, unsupported={unsupported})."
                )
                _record_fallback(predictor, reason)
                logger.info("Qwen graph CodePredictor fell back before capture: %s", reason)
                return upstream_generate(**original_kwargs)

            try:
                from .qwen_predictor_graph import (
                    PredictorGraphKey,
                    QwenCodePredictorGraph,
                )

                requested_key = PredictorGraphKey(
                    batch_size=inputs_embeds.shape[0],
                    dtype=inputs_embeds.dtype,
                    do_sample=do_sample,
                    temperature=temperature,
                    top_k=top_k,
                    top_p=top_p,
                )
                graph = graph_holder.get(requested_key)
                if graph is None:
                    if len(graph_holder) >= max_graph_keys:
                        reason = (
                            "CodePredictor graph-key budget exhausted "
                            f"({len(graph_holder)}/{max_graph_keys}); requested {requested_key}."
                        )
                        _record_fallback(predictor, reason)
                        logger.info("Qwen graph CodePredictor fell back: %s", reason)
                        return upstream_generate(**original_kwargs)
                    graph = QwenCodePredictorGraph(
                        predictor,
                        inputs_embeds,
                        max_new_tokens=max_new_tokens,
                        do_sample=do_sample,
                        temperature=temperature,
                        top_k=top_k,
                        top_p=top_p,
                    )
                    graph.capture()
                    graph_holder[requested_key] = graph
                    setattr(predictor, _GRAPH_INSTANCE_ATTR, graph)
                    setattr(
                        predictor,
                        _GRAPH_CAPTURE_COUNT_ATTR,
                        int(getattr(predictor, _GRAPH_CAPTURE_COUNT_ATTR, 0)) + 1,
                    )
                    logger.info(
                        "Captured Qwen CodePredictor legacy graph (key=%s).",
                        requested_key,
                    )
                # A request can alternate between scalar and batched graph keys.
                # Make the selected instance active before replay so the shared
                # request-boundary health validation inspects the graph that
                # actually produced this result.
                if getattr(predictor, _GRAPH_INSTANCE_ATTR, None) is not graph:
                    graph.begin_request()
                setattr(predictor, _GRAPH_INSTANCE_ATTR, graph)
                sequences = graph.run(inputs_embeds)
                setattr(
                    predictor,
                    _GRAPH_REPLAY_COUNT_ATTR,
                    int(getattr(predictor, _GRAPH_REPLAY_COUNT_ATTR, 0)) + 1,
                )
                return SimpleNamespace(sequences=sequences)
            except Exception as error:
                reason = f"Graph runtime failure ({type(error).__name__}: {error})."
                _record_fallback(predictor, reason)
                setattr(predictor, _RUNTIME_DISABLED_ATTR, reason)
                logger.exception(
                    "Qwen graph CodePredictor disabled; full request must retry: %s",
                    reason,
                )
                raise QwenCodePredictorRuntimeFallbackError(reason) from error

        predictor.generate = generate_graph
        selected = "graph"
        talker_reason = ""
        if normalized == "full-graph":
            talker_available, talker_reason = _configure_qwen_talker_graph(model)
            if talker_available:
                selected = "full-graph"
            else:
                logger.warning(
                    "Qwen full graph requested but Talker graph is unavailable: %s",
                    talker_reason,
                )
        return QwenOptimizationStatus(
            requested=normalized,
            selected=selected,
            available=True,
            reason=(
                "CodePredictor-only StaticCache + legacy CUDAGraph selected; "
                "capture is lazy and the full request retries upstream on failure."
                + (f" {talker_reason}" if talker_reason else "")
            ),
            source="voicebox-experimental",
        )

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
