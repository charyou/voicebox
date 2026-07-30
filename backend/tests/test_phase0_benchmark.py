import json
from argparse import Namespace

import numpy as np
import pytest

from backend.benchmarks.phase0 import (
    _audio_quality,
    _load_corpus,
    _percentile,
    _reference_text,
    summarize,
)


def _record(run: int, wall: float, rtf: float) -> dict:
    return {
        "run": run,
        "configuration": {"engine": "qwen"},
        "input": {"text_id": "short-en-01"},
        "timings": {
            "total_seconds": wall,
            "postprocess_seconds": 0.1,
            "file_encoding_seconds": 0.05,
        },
        "performance": {"rtf": rtf},
        "stages": {
            "qwen_core_generation_gpu_seconds": 8.0,
            "talker_prefill_inclusive_gpu_seconds": 1.0,
            "talker_decode_inclusive_gpu_seconds": 6.0,
            "code_predictor_gpu_seconds": 2.0,
            "codec_decode_gpu_seconds": 1.5,
        },
    }


def test_percentile_interpolates() -> None:
    assert _percentile([1.0, 2.0, 3.0], 0.9) == pytest.approx(2.8)


def test_summary_reports_stability_and_non_overlapping_contributors() -> None:
    records = [_record(index, 10.0 + index * 0.01, 1.0 + index * 0.001) for index in range(10)]

    result = summarize(records)["groups"][0]

    assert result["runs"] == 10
    assert result["stable_within_10_percent"] is True
    assert [item["stage"] for item in result["top_contributors"]] == [
        "Talker backbone excluding CodePredictor",
        "CodePredictor",
        "Speech-tokenizer codec decode",
    ]


def test_summary_rejects_unstable_series() -> None:
    records = [_record(index, 10.0, 1.0) for index in range(9)]
    records.append(_record(10, 15.0, 1.5))

    assert summarize(records)["groups"][0]["stable_within_10_percent"] is False


def test_audio_quality_rejects_silence_and_accepts_finite_signal() -> None:
    assert _audio_quality(np.zeros(24000, dtype=np.float32), 24000)["status"] == "fail"
    signal = np.sin(np.linspace(0, 20, 24000, dtype=np.float32)) * 0.2
    assert _audio_quality(signal, 24000)["status"] == "pass"


def test_corpus_has_required_classes_and_languages() -> None:
    corpus_path = (
        __import__("pathlib").Path(__file__).parents[1] / "benchmarks" / "phase0_corpus.json"
    )
    payload = json.loads(corpus_path.read_text(encoding="utf-8"))
    classes = {item["class"] for item in payload["texts"]}
    languages = {item["language"] for item in payload["texts"]}

    assert classes == {"tiny", "short", "medium", "long"}
    assert languages == {"en", "de"}
    assert _load_corpus(corpus_path, ["tiny-en-01"])[0]["class"] == "tiny"


def test_reference_text_reads_local_file() -> None:
    transcript = __import__("pathlib").Path(__file__).parents[1] / "benchmarks" / "phase0_corpus.json"
    args = Namespace(reference_text_file=transcript, reference_text=None)

    assert _reference_text(args).startswith("{")
