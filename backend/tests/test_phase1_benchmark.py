from pathlib import Path
from types import SimpleNamespace

import pytest
import torch

from backend.backends import qwen_optimizations
from backend.backends.qwen_optimizations import (
    _sample_token,
    configure_qwen_code_predictor,
    execute_with_qwen_code_predictor_fallback,
    qwen_code_predictor_runtime_status,
)
from backend.benchmarks.phase1 import (
    _edit_distance,
    _error_rate,
    _normalized_text,
    _read_records,
    _switch_summary,
)


def test_text_normalization_and_error_rates_are_language_safe() -> None:
    assert _normalized_text("Grüße, WELT!") == "grüsse welt"
    assert _edit_distance(["eins", "zwei"], ["eins", "drei"]) == 1
    assert _error_rate("Eins, zwei.", "eins drei") == pytest.approx(0.5)
    assert _error_rate("Äpfel", "äpfel", characters=True) == 0.0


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
