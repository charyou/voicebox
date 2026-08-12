from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from backend.backends import qwen_optimizations
from backend.backends.qwen_optimizations import (
    _sample_token,
    configure_qwen_code_predictor,
    execute_with_qwen_code_predictor_fallback,
    qwen_code_predictor_runtime_status,
)
from backend.backends.qwen_predictor_graph import QwenCodePredictorGraph
from backend.backends.qwen_talker_graph import QwenTalkerGraph
from backend.benchmarks.phase1 import (
    _edit_distance,
    _error_rate,
    _normalized_text,
    _paired_quality_comparisons,
    _pause_distribution,
    _quality_dispersion,
    _read_records,
    _sequence_diagnostics,
    _switch_summary,
)


def test_paired_quality_comparisons_match_exact_request_identity() -> None:
    common = {"text_id": "short", "seed": 42, "reference_sha256": "abc", "production_bucket": "100-400"}
    comparisons = _paired_quality_comparisons(
        {
            "baseline": [{**common, "word_error_rate": 0.1, "character_error_rate": 0.05}],
            "candidate": [{**common, "word_error_rate": 0.3, "character_error_rate": 0.02}],
        }
    )
    assert comparisons[0]["matched"] == 1
    assert comparisons[0]["wer"]["worse"] == 1
    assert comparisons[0]["cer"]["better"] == 1


def test_text_normalization_and_error_rates_are_language_safe() -> None:
    assert _normalized_text("Grüße, WELT!") == "grüsse welt"
    assert _edit_distance(["eins", "zwei"], ["eins", "drei"]) == 1
    assert _error_rate("Eins, zwei.", "eins drei") == pytest.approx(0.5)
    assert _error_rate("Äpfel", "äpfel", characters=True) == 0.0


def test_quality_dispersion_reports_linear_quartiles() -> None:
    analyses = [
        {"word_error_rate": value, "character_error_rate": value / 2}
        for value in (0.0, 0.1, 0.2, 0.3)
    ]

    summary = _quality_dispersion(analyses)

    assert summary["wer"]["n"] == 4
    assert summary["wer"]["median"] == pytest.approx(0.15)
    assert summary["wer"]["q1"] == pytest.approx(0.075)
    assert summary["wer"]["q3"] == pytest.approx(0.225)
    assert summary["wer"]["iqr"] == pytest.approx(0.15)
    assert summary["cer"]["median"] == pytest.approx(0.075)


def test_switch_summary_keeps_transitions_separate() -> None:
    records = [
        {
            "transition": "a->b",
            "timings": {"total_seconds": value},
            "performance": {"rtf": value / 2},
            "stages": {"code_predictor_gpu_seconds": value / 4},
        }
        for value in (2.0, 4.0, 3.0)
    ]

    summary = _switch_summary(records)["a->b"]

    assert summary["runs"] == 3
    assert summary["median_wall_seconds"] == 3.0
    assert summary["median_rtf"] == 1.5


def test_read_records_requires_saved_audio(tmp_path: Path) -> None:
    (tmp_path / "records.jsonl").write_text(
        '{"input":{"text_id":"tiny-en-01"},"artifacts":{"audio_file":null}}\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="rerun with --save-audio"):
        _read_records(tmp_path)


def test_pause_distribution_separates_internal_and_trailing_silence() -> None:
    sample_rate = 1000
    speech = torch.full((sample_rate,), 0.2).numpy()
    audio = np.concatenate([speech, np.zeros(500), speech, np.zeros(300)])

    result = _pause_distribution(audio, sample_rate, frame_ms=20)

    assert [pause["kind"] for pause in result["pauses"]] == ["internal", "trailing"]
    assert result["longest_internal_pause_seconds"] == pytest.approx(0.5)


def test_sequence_diagnostics_flags_repeated_or_missing_tail() -> None:
    expected = "one two three four five six seven eight nine ten eleven twelve"
    repeated = "one two three four five six seven eight five six seven eight five six seven eight"

    result = _sequence_diagnostics(expected, repeated)

    assert result["looping_suspected"] is True
    assert result["dropped_final_segment_suspected"] is True
    assert result["estimated_dropped_final_words"] >= 4


def test_greedy_fast_sampler_matches_argmax() -> None:
    logits = torch.tensor([[0.1, 2.0, 0.5]], dtype=torch.bfloat16)

    assert _sample_token(
        logits,
        do_sample=False,
        temperature=None,
        top_k=None,
        top_p=None,
    ).item() == 1


def test_unknown_code_predictor_mode_falls_back() -> None:
    status = configure_qwen_code_predictor(object(), "mystery")

    assert status.selected == "upstream"
    assert status.available is False
    assert "Unknown" in status.reason


def test_graph_code_predictor_stays_upstream_without_cuda_model() -> None:
    class CpuPredictor(torch.nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.weight = torch.nn.Parameter(torch.zeros(1))
            self.config = SimpleNamespace(num_code_groups=2)
            self.lm_head = [object()]
            self.model = object()
            self.small_to_mtp_projection = object()

        def generate(self, **_kwargs):
            return SimpleNamespace(sequences=torch.zeros((1, 1)))

    status = configure_qwen_code_predictor(
        _model_with_predictor(CpuPredictor()),
        "graph",
    )

    assert status.selected == "upstream"
    assert status.available is False
    assert "CUDA-namespace" in status.reason


class _FailingFastPredictor:
    def __init__(self) -> None:
        self.config = SimpleNamespace(num_code_groups=2)
        self.lm_head = [object()]
        self.model = object()
        self.small_to_mtp_projection = object()

    def generate(self, **_kwargs):
        return SimpleNamespace(sequences=torch.rand((1, 1)))


def _model_with_predictor(predictor):
    return SimpleNamespace(
        model=SimpleNamespace(
            talker=SimpleNamespace(code_predictor=predictor),
        )
    )


def test_runtime_failure_restores_rng_before_upstream_fallback(monkeypatch) -> None:
    predictor = _FailingFastPredictor()
    model = _model_with_predictor(predictor)
    status = configure_qwen_code_predictor(model, "fast")

    def fail_after_sampling(*_args, **_kwargs):
        torch.rand((1, 1))
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(qwen_optimizations, "_fast_generate", fail_after_sampling)
    torch.manual_seed(314)
    expected = torch.rand((1, 1))
    torch.manual_seed(314)

    result = execute_with_qwen_code_predictor_fallback(
        model,
        "cpu",
        lambda: predictor.generate(
            inputs_embeds=torch.zeros((1, 1, 1)),
            max_new_tokens=1,
            do_sample=True,
        ),
    )
    runtime = qwen_code_predictor_runtime_status(model)

    assert status.selected == "fast"
    assert torch.equal(result.sequences, expected)
    assert runtime["fallback_count"] == 1
    assert runtime["runtime_disabled"] is True
    assert "synthetic failure" in runtime["last_fallback_reason"]


def test_incompatible_call_shape_records_pre_sampling_fallback() -> None:
    predictor = _FailingFastPredictor()
    model = _model_with_predictor(predictor)
    configure_qwen_code_predictor(model, "fast")

    predictor.generate(
        inputs_embeds=torch.zeros((1, 1, 1)),
        max_new_tokens=2,
        do_sample=True,
    )
    runtime = qwen_code_predictor_runtime_status(model)

    assert runtime["fallback_count"] == 1
    assert "Incompatible call shape" in runtime["last_fallback_reason"]


def test_graph_health_failure_restores_rng_and_retries_upstream() -> None:
    class FailingHealthCheck:
        def begin_request(self) -> None:
            pass

        def validate_request(self) -> None:
            raise RuntimeError("synthetic device reset")

    predictor = _FailingFastPredictor()
    model = _model_with_predictor(predictor)
    configure_qwen_code_predictor(model, "fast")
    setattr(predictor, qwen_optimizations._GRAPH_INSTANCE_ATTR, FailingHealthCheck())
    torch.manual_seed(2718)
    expected = torch.rand((1, 1))
    torch.manual_seed(2718)

    result = execute_with_qwen_code_predictor_fallback(
        model,
        "cpu",
        lambda: SimpleNamespace(sequences=torch.rand((1, 1))),
    )
    runtime = qwen_code_predictor_runtime_status(model)

    assert torch.equal(result.sequences, expected)
    assert runtime["fallback_count"] == 1
    assert runtime["graph_health_failure_count"] == 1
    assert runtime["runtime_disabled"] is True
    assert "synthetic device reset" in runtime["last_fallback_reason"]


def test_semantic_health_failure_restores_rng_and_retries_upstream() -> None:
    predictor = _FailingFastPredictor()
    model = _model_with_predictor(predictor)
    configure_qwen_code_predictor(model, "fast")
    calls = 0

    def operation():
        nonlocal calls
        calls += 1
        return SimpleNamespace(sequences=torch.rand((1, 1)))

    torch.manual_seed(1618)
    expected = torch.rand((1, 1))
    torch.manual_seed(1618)
    result = execute_with_qwen_code_predictor_fallback(
        model,
        "cpu",
        operation,
        result_validator=lambda _result: "Semantic health fallback: truncated output.",
    )
    runtime = qwen_code_predictor_runtime_status(model)

    assert calls == 2
    assert torch.equal(result.sequences, expected)
    assert runtime["graph_semantic_fallback_count"] == 1
    assert "truncated output" in runtime["graph_semantic_fallback_reason"]


def test_static_cache_reset_preserves_tensor_identity_and_zeros_tail() -> None:
    from transformers import Qwen2Config, StaticCache

    config = Qwen2Config(
        hidden_size=8,
        num_attention_heads=2,
        num_key_value_heads=1,
        num_hidden_layers=2,
    )
    cache = StaticCache(config=config, max_cache_len=32)
    keys = torch.ones((1, 1, 3, 4))
    positions = torch.arange(3)
    for layer_index in range(2):
        cache.update(keys, keys, layer_index, {"cache_position": positions})
    pointers = [(layer.keys.data_ptr(), layer.values.data_ptr()) for layer in cache.layers]

    cache.reset()

    assert [(layer.keys.data_ptr(), layer.values.data_ptr()) for layer in cache.layers] == pointers
    assert all(layer.keys[0, 0, 13, 0].item() == 0 for layer in cache.layers)
    assert all(layer.values[0, 0, 13, 0].item() == 0 for layer in cache.layers)


def test_code_predictor_cache_identity_assertion_rejects_reallocation() -> None:
    graph = QwenCodePredictorGraph.__new__(QwenCodePredictorGraph)
    layer = SimpleNamespace(
        is_initialized=True,
        keys=torch.zeros(1),
        values=torch.zeros(1),
    )
    graph.static_cache = SimpleNamespace(layers=[layer])
    graph._cache_data_ptrs = graph._cache_pointer_signature()
    layer.keys = torch.zeros(2)

    with pytest.raises(RuntimeError, match="tensor identity changed"):
        graph._assert_cache_identity()


def test_talker_mask_key_includes_prefill_sequence_length() -> None:
    graph = QwenTalkerGraph.__new__(QwenTalkerGraph)
    graph.max_sequence_length = 2
    graph._attention_masks = []
    graph._mask_key = None
    graph.attention_mask = None
    graph._mask_for_position = lambda _position, _mask: None

    graph._build_attention_masks(None, 3)
    first_key = graph._mask_key
    graph._build_attention_masks(None, 4)

    assert first_key == (3, ())
    assert graph._mask_key == (4, ())
