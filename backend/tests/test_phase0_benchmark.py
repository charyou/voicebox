import json
from argparse import Namespace
from pathlib import Path

import numpy as np
import pytest
import torch

from backend.backends.pytorch_backend import _get_qwen_torch_dtype
from backend.benchmarks.phase0 import (
    _append_request_attempt,
    _audio_quality,
    _load_corpus,
    _load_production_corpus,
    _load_reference_manifest,
    _percentile,
    _pipeline_stages,
    _qwen_loop_report,
    _reference_text,
    _windows_device_events,
    _write_record_checkpoint,
    summarize,
)


def _record(run: int, wall: float, rtf: float) -> dict:
    return {
        "run": run,
        "configuration": {"engine": "qwen", "tokenizer_variant": "12hz"},
        "input": {"text_id": "short-en-01", "voice_id": "test-voice"},
        "timings": {
            "total_seconds": wall,
            "postprocess_seconds": 0.1,
            "file_encoding_seconds": 0.05,
        },
        "performance": {
            "rtf": rtf,
            "acoustic_frames": 100 + run,
            "milliseconds_per_acoustic_frame": wall * 1000 / (100 + run),
        },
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


def test_qwen_dtype_override_is_opt_in_and_cpu_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VOICEBOX_QWEN_DTYPE", raising=False)
    assert _get_qwen_torch_dtype("cuda") is torch.bfloat16
    monkeypatch.setenv("VOICEBOX_QWEN_DTYPE", "fp16")
    assert _get_qwen_torch_dtype("cuda") is torch.float16
    assert _get_qwen_torch_dtype("cpu") is torch.float32


def test_summary_reports_stability_and_non_overlapping_contributors() -> None:
    records = [_record(index, 10.0 + index * 0.01, 1.0 + index * 0.001) for index in range(10)]

    result = summarize(records)["groups"][0]

    assert result["runs"] == 10
    assert result["comparison_contract_met"] is True
    assert result["milliseconds_per_acoustic_frame"]["iqr"] > 0
    assert result["acoustic_frames"]["median"] == pytest.approx(104.5)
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
    corpus_path = __import__("pathlib").Path(__file__).parents[1] / "benchmarks" / "phase0_corpus.json"
    payload = json.loads(corpus_path.read_text(encoding="utf-8"))
    classes = {item["class"] for item in payload["texts"]}
    languages = {item["language"] for item in payload["texts"]}

    assert classes == {"tiny", "short", "medium", "long"}
    assert languages == {"en", "de"}
    assert _load_corpus(corpus_path, ["tiny-en-01"])[0]["class"] == "tiny"


def test_production_corpus_uses_exact_buckets_and_rotates_shapes() -> None:
    corpus_path = Path(__file__).parents[1] / "benchmarks" / "phase0_corpus.json"

    corpus = _load_production_corpus(corpus_path, [])

    assert {item["production_bucket"] for item in corpus} == {
        "100-400",
        "400-900",
        "900-1500",
    }
    assert [item["production_bucket"] for item in corpus[:3]] == [
        "100-400",
        "400-900",
        "900-1500",
    ]
    assert all(100 <= len(item["text"]) <= 1500 for item in corpus)
    assert len({item["text"] for item in corpus}) == len(corpus)

    long_only = _load_production_corpus(corpus_path, [], ["900-1500"])
    assert {item["production_bucket"] for item in long_only} == {"900-1500"}


def test_reference_manifest_requires_varying_mp3_transcript_pairs(tmp_path: Path) -> None:
    for stem in ("short", "long"):
        (tmp_path / f"{stem}.mp3").write_bytes(b"ID3")
        (tmp_path / f"{stem}.txt").write_text(f"Transcript for {stem}.", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "voices": [
                    {
                        "id": "short",
                        "audio": "short.mp3",
                        "transcript": "short.txt",
                        "duration_seconds": 3.0,
                    },
                    {
                        "id": "long",
                        "audio": "long.mp3",
                        "transcript": "long.txt",
                        "duration_seconds": 12.0,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    references = _load_reference_manifest(manifest)

    assert [reference["id"] for reference in references] == ["short", "long"]
    assert all(reference["reference_text"] for reference in references)


def test_pipeline_stages_report_wall_share_rtf_and_truthful_ttfb() -> None:
    stages = {
        "instrumentation_mode": "synchronized_wall_boundaries",
        "text_tokenization_call_wall_seconds": 0.2,
        "talker_prefill_inclusive_call_wall_seconds": 0.5,
        "talker_decode_inclusive_call_wall_seconds": 6.0,
        "codec_decode_call_wall_seconds": 1.0,
    }

    report = _pipeline_stages(
        engine="qwen",
        stages=stages,
        total_seconds=10.0,
        audio_seconds=20.0,
        reference_seconds=0.5,
        cold_start_seconds=30.0,
    )

    decode = report["e_ar_backbone_decode_including_mtp"]
    assert decode["seconds"] == 6.0
    assert decode["share_of_request_total"] == pytest.approx(0.6)
    assert decode["rtf"] == pytest.approx(0.3)
    assert decode["ttfb_seconds"] is None
    assert report["a_cold_start_rocm_warmup"]["share_of_request_total"] is None


def test_qwen_loop_report_separates_first_and_residual_codebooks() -> None:
    stages = {
        "acoustic_frames": 10,
        "residual_codebooks": 2,
        "talker_ar_loop_call_wall_seconds": 4.0,
        "talker_ar_loop_gpu_seconds": 3.0,
        "talker_decode_inclusive_gpu_seconds": 2.5,
        "code_predictor_calls": 10,
        "code_predictor_call_wall_seconds": 3.0,
        "code_predictor_gpu_seconds": 2.0,
        "code_predictor_layer_01_calls": 10,
        "code_predictor_layer_01_gpu_seconds": 0.9,
        "code_predictor_layer_02_calls": 10,
        "code_predictor_layer_02_gpu_seconds": 1.1,
        "talker_host_completion_poll_calls": 11,
        "code_predictor_host_completion_poll_calls": 30,
    }

    report = _qwen_loop_report(stages)

    assert report["ar_loop"]["gpu_event_span_to_wall"] == pytest.approx(0.75)
    assert report["code_predictor"]["wall_outside_event_span_seconds"] == pytest.approx(1.0)
    assert report["code_predictor"]["residual_layer_event_coverage_fraction"] == pytest.approx(2 / 3)
    assert [item["codebook"] for item in report["codebook_timings"]] == [0, 1, 2]
    assert report["host_completion_polls"]["code_predictor"] == 30


def test_reference_text_reads_local_file() -> None:
    transcript = __import__("pathlib").Path(__file__).parents[1] / "benchmarks" / "phase0_corpus.json"
    args = Namespace(reference_text_file=transcript, reference_text=None)

    assert _reference_text(args).startswith("{")


def test_record_checkpoint_is_valid_after_each_completed_request(tmp_path: Path) -> None:
    records = [{"run": 1}, {"run": 2}]

    _write_record_checkpoint(tmp_path, records)

    restored = [json.loads(line) for line in (tmp_path / "records.jsonl").read_text().splitlines()]
    assert restored == records


def test_request_attempt_checkpoint_keeps_start_and_completion(tmp_path: Path) -> None:
    _append_request_attempt(tmp_path, {"event": "started", "request": 1})
    _append_request_attempt(tmp_path, {"event": "completed", "request": 1})

    restored = [
        json.loads(line)
        for line in (tmp_path / "request-attempts.jsonl").read_text().splitlines()
    ]
    assert [item["event"] for item in restored] == ["started", "completed"]


def test_windows_device_event_parser_handles_empty_and_single_event(monkeypatch) -> None:
    from datetime import datetime

    monkeypatch.setattr("backend.benchmarks.phase0.platform.system", lambda: "Windows")
    monkeypatch.setattr(
        "backend.benchmarks.phase0._run_text",
        lambda *_args, **_kwargs: '{"events":[]}',
    )
    checked = _windows_device_events(datetime.now().astimezone(), datetime.now().astimezone())
    assert checked == {"checked": True, "events": [], "reason": None}

    monkeypatch.setattr(
        "backend.benchmarks.phase0._run_text",
        lambda *_args, **_kwargs: '{"events":{"id":1001,"provider":"WER"}}',
    )
    checked = _windows_device_events(datetime.now().astimezone(), datetime.now().astimezone())
    assert checked["checked"] is True
    assert checked["events"] == [{"id": 1001, "provider": "WER"}]


def test_windows_device_event_parser_ignores_old_dump_rereport(monkeypatch) -> None:
    from datetime import datetime

    monkeypatch.setattr("backend.benchmarks.phase0.platform.system", lambda: "Windows")
    monkeypatch.setattr(
        "backend.benchmarks.phase0._run_text",
        lambda *_args, **_kwargs: json.dumps(
            {
                "events": {
                    "id": 1001,
                    "provider": "Windows Error Reporting",
                    "message": r"LiveKernelEvent C:\WATCHDOG-20260810-1103.dmp",
                }
            }
        ),
    )
    start = datetime.fromisoformat("2026-08-10T18:00:40+02:00")
    checked = _windows_device_events(start, datetime.fromisoformat("2026-08-10T18:01:00+02:00"))
    assert checked["events"] == []
    assert checked["ignored_re_reports"][0]["dump_times"] == ["2026-08-10T11:03:00+02:00"]
