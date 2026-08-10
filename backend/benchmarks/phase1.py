"""Phase-1 qualification tools for the AMD/ROCm TTS baseline.

The module keeps quality analysis and voice-switch measurements outside the
frontend and packaged backend:

* ``asr-quality`` transcribes saved Phase-0 WAVs with one fixed Whisper model,
  computes WER/CER, and creates a randomized blind-listening set.
* ``voice-switch`` measures two reference voices in one resident Qwen process,
  separating first global conditioning from warm same-voice and new-voice
  conditioning.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import csv
import difflib
import hashlib
import itertools
import json
import os
import random
import re
import shutil
import statistics
import time
import unicodedata
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import torch

from backend.benchmarks.phase0 import (
    DEFAULT_CORPUS,
    REPO_ROOT,
    _audio_quality,
    _generate,
    _load_adapter,
    _load_corpus,
    _memory_snapshot,
    _model_dtype,
    _percentile,
    _prepare_voice,
    _sync,
    collect_runtime,
)

DEFAULT_RESULTS_ROOT = REPO_ROOT / "backend" / "tests" / "results" / "phase1"
WHISPER_REPOS = {
    "tiny": "openai/whisper-tiny",
    "base": "openai/whisper-base",
    "small": "openai/whisper-small",
    "medium": "openai/whisper-medium",
    "large": "openai/whisper-large-v3",
}


def _metric_dispersion(group: list[dict[str, Any]], field: str) -> dict[str, float | int | None]:
    """Summarize one quality metric with the benchmark percentile convention."""

    values = [float(item[field]) for item in group if item.get(field) is not None]
    if not values:
        return {"n": 0, "median": None, "q1": None, "q3": None, "iqr": None}
    q1 = _percentile(values, 0.25)
    q3 = _percentile(values, 0.75)
    return {
        "n": len(values),
        "median": statistics.median(values),
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
    }


def _quality_dispersion(group: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "wer": _metric_dispersion(group, "word_error_rate"),
        "cer": _metric_dispersion(group, "character_error_rate"),
    }


def _paired_quality_comparisons(
    groups: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Pair labels by exact text/seed/reference identity and report deltas."""

    def identity(item: dict[str, Any]) -> tuple[Any, ...]:
        return (item.get("text_id"), item.get("seed"), item.get("reference_sha256"))

    comparisons: list[dict[str, Any]] = []
    for baseline_label, candidate_label in itertools.combinations(groups, 2):
        baseline = {identity(item): item for item in groups[baseline_label]}
        candidate = {identity(item): item for item in groups[candidate_label]}
        pairs = [(baseline[key], candidate[key]) for key in baseline.keys() & candidate.keys()]
        if not pairs:
            continue

        def metric(field: str, selected: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
            deltas = [float(after[field]) - float(before[field]) for before, after in selected]
            q1 = _percentile(deltas, 0.25)
            q3 = _percentile(deltas, 0.75)
            return {
                "n": len(deltas),
                "worse": sum(delta > 0 for delta in deltas),
                "better": sum(delta < 0 for delta in deltas),
                "equal": sum(delta == 0 for delta in deltas),
                "median_delta": statistics.median(deltas),
                "q1_delta": q1,
                "q3_delta": q3,
                "iqr_delta": q3 - q1,
            }

        buckets = sorted(
            {
                before.get("production_bucket")
                for before, _ in pairs
                if before.get("production_bucket")
            }
        )
        comparisons.append(
            {
                "baseline": baseline_label,
                "candidate": candidate_label,
                "matched": len(pairs),
                "wer": metric("word_error_rate", pairs),
                "cer": metric("character_error_rate", pairs),
                "by_bucket": {
                    bucket: {
                        "wer": metric(
                            "word_error_rate",
                            [pair for pair in pairs if pair[0].get("production_bucket") == bucket],
                        ),
                        "cer": metric(
                            "character_error_rate",
                            [pair for pair in pairs if pair[0].get("production_bucket") == bucket],
                        ),
                    }
                    for bucket in buckets
                },
            }
        )
    return comparisons


def _normalized_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = "".join(character if character.isalnum() or character.isspace() else " " for character in normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for reference_index, reference_item in enumerate(reference, start=1):
        current = [reference_index]
        for hypothesis_index, hypothesis_item in enumerate(hypothesis, start=1):
            substitution = previous[hypothesis_index - 1] + (reference_item != hypothesis_item)
            current.append(
                min(
                    previous[hypothesis_index] + 1,
                    current[hypothesis_index - 1] + 1,
                    substitution,
                )
            )
        previous = current
    return previous[-1]


def _error_rate(reference: str, hypothesis: str, *, characters: bool = False) -> float | None:
    normalized_reference = _normalized_text(reference)
    normalized_hypothesis = _normalized_text(hypothesis)
    if characters:
        reference_items = list(normalized_reference.replace(" ", ""))
        hypothesis_items = list(normalized_hypothesis.replace(" ", ""))
    else:
        reference_items = normalized_reference.split()
        hypothesis_items = normalized_hypothesis.split()
    if not reference_items:
        return None
    return _edit_distance(reference_items, hypothesis_items) / len(reference_items)


def _pause_distribution(
    audio: np.ndarray,
    sample_rate: int,
    *,
    frame_ms: int = 20,
    silence_threshold_db: float = -40.0,
) -> dict[str, Any]:
    """Return leading, internal, and trailing pause runs from fixed RMS frames."""

    frame_samples = max(1, int(sample_rate * frame_ms / 1000))
    frame_count = len(audio) // frame_samples
    if frame_count == 0:
        return {"frame_ms": frame_ms, "silence_threshold_db": silence_threshold_db, "pauses": []}
    framed = np.asarray(audio[: frame_count * frame_samples], dtype=np.float32).reshape(frame_count, frame_samples)
    rms = np.sqrt(np.mean(framed * framed, axis=1))
    silent = rms < 10 ** (silence_threshold_db / 20)
    pauses: list[dict[str, Any]] = []
    start: int | None = None
    for index, is_silent in enumerate([*silent.tolist(), False]):
        if is_silent and start is None:
            start = index
        elif not is_silent and start is not None:
            end = index
            if start == 0:
                kind = "leading"
            elif end == frame_count:
                kind = "trailing"
            else:
                kind = "internal"
            pauses.append(
                {
                    "kind": kind,
                    "start_seconds": start * frame_ms / 1000,
                    "end_seconds": end * frame_ms / 1000,
                    "duration_seconds": (end - start) * frame_ms / 1000,
                }
            )
            start = None
    return {
        "frame_ms": frame_ms,
        "silence_threshold_db": silence_threshold_db,
        "pauses": pauses,
        "internal_pause_count": sum(item["kind"] == "internal" for item in pauses),
        "longest_internal_pause_seconds": max(
            (item["duration_seconds"] for item in pauses if item["kind"] == "internal"),
            default=0.0,
        ),
    }


def _sequence_diagnostics(expected: str, hypothesis: str) -> dict[str, Any]:
    expected_words = _normalized_text(expected).split()
    hypothesis_words = _normalized_text(hypothesis).split()
    matcher = difflib.SequenceMatcher(a=expected_words, b=hypothesis_words, autojunk=False)
    matching_blocks = [block for block in matcher.get_matching_blocks() if block.size]
    last_expected_match = max((block.a + block.size for block in matching_blocks), default=0)
    tail_size = min(8, len(expected_words))
    expected_tail = expected_words[-tail_size:]
    hypothesis_tail_window = hypothesis_words[-max(tail_size * 3, tail_size) :]
    tail_coverage = (
        sum(word in hypothesis_tail_window for word in expected_tail) / tail_size if tail_size else None
    )

    repeated_ngram_fractions: dict[str, float] = {}
    for width in (3, 4, 5):
        ngrams = [tuple(hypothesis_words[index : index + width]) for index in range(len(hypothesis_words) - width + 1)]
        repeated_ngram_fractions[str(width)] = (
            1 - len(set(ngrams)) / len(ngrams) if ngrams else 0.0
        )
    final_ngram = tuple(hypothesis_words[-5:])
    final_ngram_occurrences = (
        sum(
            tuple(hypothesis_words[index : index + 5]) == final_ngram
            for index in range(len(hypothesis_words) - 4)
        )
        if final_ngram
        else 0
    )
    return {
        "expected_words": len(expected_words),
        "transcribed_words": len(hypothesis_words),
        "transcribed_to_expected_word_ratio": (
            len(hypothesis_words) / len(expected_words) if expected_words else None
        ),
        "estimated_dropped_final_words": max(0, len(expected_words) - last_expected_match),
        "expected_final_words": " ".join(expected_tail),
        "transcript_final_words": " ".join(hypothesis_words[-tail_size:]),
        "final_word_coverage": tail_coverage,
        "repeated_ngram_fraction": repeated_ngram_fractions,
        "final_five_word_ngram_occurrences": final_ngram_occurrences,
        "looping_suspected": repeated_ngram_fractions["4"] >= 0.15 or final_ngram_occurrences > 1,
        "dropped_final_segment_suspected": bool(tail_size and tail_coverage is not None and tail_coverage < 0.6),
    }


async def _transcribe_segmented(
    adapter: Any,
    audio_path: Path,
    *,
    language: str | None,
    segment_seconds: float = 28.0,
) -> tuple[str, list[dict[str, Any]]]:
    """Run the fixed Whisper model over non-overlapping sub-30-second windows."""

    from backend.utils.audio import load_audio

    await adapter.load_model_async(adapter.model_size)

    def _run() -> tuple[str, list[dict[str, Any]]]:
        audio, sample_rate = load_audio(str(audio_path), sample_rate=16000)
        segment_samples = int(segment_seconds * sample_rate)
        forced_decoder_ids = None
        if language:
            forced_decoder_ids = adapter.processor.get_decoder_prompt_ids(
                language=language,
                task="transcribe",
            )
        segments: list[dict[str, Any]] = []
        for start in range(0, len(audio), segment_samples):
            waveform = audio[start : start + segment_samples]
            inputs = adapter.processor(waveform, sampling_rate=sample_rate, return_tensors="pt").to(adapter.device)
            generate_kwargs = {"forced_decoder_ids": forced_decoder_ids} if forced_decoder_ids is not None else {}
            with torch.no_grad():
                predicted_ids = adapter.model.generate(inputs["input_features"], **generate_kwargs)
            transcript = adapter.processor.batch_decode(predicted_ids, skip_special_tokens=True)[0].strip()
            segments.append(
                {
                    "start_seconds": start / sample_rate,
                    "end_seconds": min(len(audio), start + segment_samples) / sample_rate,
                    "transcript": transcript,
                }
            )
        return " ".join(segment["transcript"] for segment in segments).strip(), segments

    return await asyncio.to_thread(_run)


def _write_pause_plot(analyses: list[dict[str, Any]], output_path: Path) -> None:
    """Write a dependency-free SVG histogram of internal pause lengths."""

    bins = (0.0, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, float("inf"))
    labels = ("<0.1", "0.1-0.25", "0.25-0.5", "0.5-1", "1-2", "2-5", ">=5")
    groups: dict[str, list[float]] = defaultdict(list)
    for analysis in analyses:
        key = f"{analysis['source_label']} / {analysis.get('production_bucket') or analysis['text_id']}"
        groups[key].extend(
            pause["duration_seconds"]
            for pause in analysis["pause_distribution"]["pauses"]
            if pause["kind"] == "internal"
        )
    counts = {
        key: [
            sum(lower <= value < upper for value in values)
            for lower, upper in itertools.pairwise(bins)
        ]
        for key, values in groups.items()
    }
    width = 1100
    row_height = 28
    height = 120 + max(1, len(counts)) * row_height
    max_count = max((max(values, default=0) for values in counts.values()), default=1) or 1
    chart_left = 330
    chart_width = width - chart_left - 30
    cell_width = chart_width / len(labels)
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="20" y="28" font-family="sans-serif" font-size="20">Internal pause-length distribution</text>',
        '<text x="20" y="50" font-family="sans-serif" font-size="12">20 ms RMS frames, silence below -40 dBFS</text>',
    ]
    for index, label in enumerate(labels):
        x = chart_left + index * cell_width + cell_width / 2
        lines.append(f'<text x="{x:.1f}" y="78" text-anchor="middle" font-family="sans-serif" font-size="11">{label}s</text>')
    for row, (key, values) in enumerate(sorted(counts.items())):
        y = 92 + row * row_height
        escaped = key.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append(f'<text x="20" y="{y + 14}" font-family="sans-serif" font-size="11">{escaped}</text>')
        for column, count in enumerate(values):
            x = chart_left + column * cell_width + 3
            bar_height = 18 * count / max_count
            lines.append(f'<rect x="{x:.1f}" y="{y + 18 - bar_height:.1f}" width="{cell_width - 6:.1f}" height="{bar_height:.1f}" fill="#4c78a8"/>')
            lines.append(f'<text x="{x + (cell_width - 6) / 2:.1f}" y="{y + 14}" text-anchor="middle" font-family="sans-serif" font-size="10" fill="black">{count}</text>')
    lines.append("</svg>")
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_records(result_dir: Path) -> list[dict[str, Any]]:
    records_path = result_dir / "records.jsonl"
    if not records_path.is_file():
        raise ValueError(f"Missing Phase-0 records: {records_path}")
    records = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for record in records:
        relative_audio = record.get("artifacts", {}).get("audio_file")
        if not relative_audio or not (result_dir / relative_audio).is_file():
            raise ValueError(
                f"{result_dir} has no saved audio for "
                f"{record.get('input', {}).get('text_id', 'unknown')}; rerun with --save-audio."
            )
    return records


def _snapshot_revision(repo_id: str, cache_root: Path) -> str | None:
    repo_dir = cache_root / f"models--{repo_id.replace('/', '--')}" / "snapshots"
    if not repo_dir.is_dir():
        return None
    snapshots = sorted(path.name for path in repo_dir.iterdir() if path.is_dir())
    return snapshots[-1] if snapshots else None


async def _run_asr_quality(args: argparse.Namespace) -> int:
    result_dirs = [path.resolve() for path in args.results_dir]
    corpus_payload = json.loads(args.corpus.read_text(encoding="utf-8"))
    corpus = {item["id"]: item for item in corpus_payload["texts"]}
    output_dir = args.output_dir or (DEFAULT_RESULTS_ROOT / f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}")
    output_dir.mkdir(parents=True, exist_ok=True)

    from backend.backends.pytorch_backend import PyTorchSTTBackend

    runtime = collect_runtime()
    adapter = PyTorchSTTBackend(args.asr_model)
    analyses: list[dict[str, Any]] = []
    blind_candidates: list[dict[str, Any]] = []
    try:
        await adapter.load_model_async(args.asr_model)
        for result_dir in result_dirs:
            source_runtime = json.loads((result_dir / "runtime.json").read_text(encoding="utf-8"))
            for record in _read_records(result_dir):
                text_id = record["input"]["text_id"]
                expected = corpus[text_id]["text"]
                relative_audio = record["artifacts"]["audio_file"]
                audio_path = result_dir / relative_audio
                transcript, transcript_segments = await _transcribe_segmented(
                    adapter,
                    audio_path,
                    language=record["input"]["language"],
                )
                from backend.utils.audio import load_audio

                waveform, waveform_sample_rate = load_audio(str(audio_path), sample_rate=24000)
                analysis = {
                    "source_result_dir": str(result_dir),
                    "source_label": record["label"],
                    "source_runtime": {
                        "pytorch": source_runtime["torch"]["version"],
                        "rocm": source_runtime["torch"]["hip"],
                    },
                    "text_id": text_id,
                    "run": record["run"],
                    "voice_id": record["input"]["voice_id"],
                    "reference_sha256": record["input"].get("reference_sha256"),
                    "seed": record.get("configuration", {}).get("seed"),
                    "production_bucket": record["input"].get("production_bucket"),
                    "audio_file": str(audio_path),
                    "audio_sha256": record["artifacts"]["audio_sha256"],
                    "expected_text": expected,
                    "transcript": transcript,
                    "transcript_segments": transcript_segments,
                    "word_error_rate": _error_rate(expected, transcript),
                    "character_error_rate": _error_rate(
                        expected,
                        transcript,
                        characters=True,
                    ),
                    "audio_seconds": len(waveform) / waveform_sample_rate,
                    "generated_acoustic_frames": record.get("performance", {}).get("acoustic_frames"),
                    "milliseconds_per_acoustic_frame": record.get("performance", {}).get(
                        "milliseconds_per_acoustic_frame"
                    ),
                    "pause_distribution": _pause_distribution(waveform, waveform_sample_rate),
                    "sequence_diagnostics": _sequence_diagnostics(expected, transcript),
                }
                analyses.append(analysis)
                blind_candidates.append(analysis)
                print(
                    f"ASR {record['label']} {text_id} run={record['run']} WER={analysis['word_error_rate']:.3f}",
                    flush=True,
                )
    finally:
        adapter.unload_model()

    calibration_candidates = [
        analysis["audio_seconds"] / analysis["sequence_diagnostics"]["expected_words"]
        for analysis in analyses
        if analysis.get("production_bucket") != "900-1500"
        and analysis["word_error_rate"] is not None
        and analysis["word_error_rate"] <= args.calibration_max_wer
        and analysis["sequence_diagnostics"]["expected_words"]
    ]
    seconds_per_word = statistics.median(calibration_candidates) if calibration_candidates else None
    for analysis in analyses:
        expected_words = analysis["sequence_diagnostics"]["expected_words"]
        expected_seconds = seconds_per_word * expected_words if seconds_per_word is not None else None
        generated_frames = analysis["generated_acoustic_frames"]
        analysis["expected_speech"] = {
            "method": (
                "Median generated seconds per expected word from <=400-900-bucket clips "
                f"with WER <= {args.calibration_max_wer:.3f}; fixed ASR model."
            ),
            "calibration_clips": len(calibration_candidates),
            "seconds_per_word": seconds_per_word,
            "expected_duration_seconds": expected_seconds,
            "actual_to_expected_duration_ratio": (
                analysis["audio_seconds"] / expected_seconds if expected_seconds else None
            ),
            "expected_12hz_frames": expected_seconds * 12 if expected_seconds else None,
            "generated_to_expected_12hz_frame_ratio": (
                generated_frames / (expected_seconds * 12)
                if generated_frames is not None and expected_seconds
                else None
            ),
        }

    random.Random(args.blind_seed).shuffle(blind_candidates)
    blind_dir = output_dir / "blind"
    blind_dir.mkdir(parents=True, exist_ok=True)
    blind_key: list[dict[str, Any]] = []
    for index, candidate in enumerate(blind_candidates, start=1):
        blind_name = f"clip-{index:03d}.wav"
        shutil.copy2(candidate["audio_file"], blind_dir / blind_name)
        blind_key.append(
            {
                "clip": blind_name,
                "source_label": candidate["source_label"],
                "source_runtime": candidate["source_runtime"],
                "text_id": candidate["text_id"],
                "run": candidate["run"],
                "audio_sha256": candidate["audio_sha256"],
            }
        )

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for analysis in analyses:
        groups[analysis["source_label"]].append(analysis)
    summary = {
        label: {
            "files": len(group),
            "median_wer": statistics.median(item["word_error_rate"] for item in group),
            "worst_wer": max(item["word_error_rate"] for item in group),
            "median_cer": statistics.median(item["character_error_rate"] for item in group),
            "dispersion": _quality_dispersion(group),
            "by_bucket": {
                bucket: _quality_dispersion(
                    [item for item in group if item.get("production_bucket") == bucket]
                )
                for bucket in sorted(
                    {
                        item["production_bucket"]
                        for item in group
                        if item.get("production_bucket") is not None
                    }
                )
            },
            "median_generated_frames": statistics.median(
                item["generated_acoustic_frames"] for item in group if item["generated_acoustic_frames"] is not None
            ),
            "median_actual_to_expected_duration_ratio": statistics.median(
                item["expected_speech"]["actual_to_expected_duration_ratio"]
                for item in group
                if item["expected_speech"]["actual_to_expected_duration_ratio"] is not None
            )
            if any(item["expected_speech"]["actual_to_expected_duration_ratio"] is not None for item in group)
            else None,
            "looping_suspected_files": sum(item["sequence_diagnostics"]["looping_suspected"] for item in group),
            "dropped_final_segment_suspected_files": sum(
                item["sequence_diagnostics"]["dropped_final_segment_suspected"] for item in group
            ),
            "longest_internal_pause_seconds": max(
                item["pause_distribution"]["longest_internal_pause_seconds"] for item in group
            ),
        }
        for label, group in groups.items()
    }
    paired_comparisons = _paired_quality_comparisons(groups)
    asr_repo = WHISPER_REPOS[args.asr_model]
    payload = {
        "schema_version": 2,
        "created": datetime.now().astimezone().isoformat(),
        "asr": {
            "repo": asr_repo,
            "revision": _snapshot_revision(asr_repo, args.model_cache),
            "model_size": args.asr_model,
            "runtime": runtime,
        },
        "normalization": "Unicode NFKC, casefold, punctuation removed, whitespace collapsed",
        "segmentation": {
            "seconds": 28.0,
            "overlap_seconds": 0.0,
            "reason": (
                "Whisper feature extraction is limited to a 30-second window; long WAVs are split so the "
                "fixed-model WER does not silently discard the tail."
            ),
        },
        "expected_duration_calibration": {
            "clips": len(calibration_candidates),
            "seconds_per_word": seconds_per_word,
            "maximum_calibration_wer": args.calibration_max_wer,
        },
        "analyses": analyses,
        "summary": summary,
        "paired_comparisons": paired_comparisons,
        "blind_seed": args.blind_seed,
    }
    (output_dir / "asr-quality.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "blind-key.json").write_text(
        json.dumps(blind_key, indent=2) + "\n",
        encoding="utf-8",
    )
    with (output_dir / "pause-lengths.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=(
                "source_label",
                "text_id",
                "production_bucket",
                "run",
                "kind",
                "start_seconds",
                "end_seconds",
                "duration_seconds",
            ),
        )
        writer.writeheader()
        for analysis in analyses:
            for pause in analysis["pause_distribution"]["pauses"]:
                writer.writerow(
                    {
                        "source_label": analysis["source_label"],
                        "text_id": analysis["text_id"],
                        "production_bucket": analysis["production_bucket"],
                        "run": analysis["run"],
                        **pause,
                    }
                )
    _write_pause_plot(analyses, output_dir / "pause-length-distribution.svg")

    report = [
        "# Phase-1 fixed-model ASR and blind set",
        "",
        f"- Whisper: `{asr_repo}` revision `{payload['asr']['revision']}`",
        f"- Blind seed: `{args.blind_seed}`",
        "- `blind-key.json` must stay hidden from listeners until scoring is complete.",
        "",
        "| Source | Files | Median WER | Worst WER | Median CER | Median frames | Loop flags | Tail-drop flags | Longest internal pause |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, group in summary.items():
        report.append(
            f"| {label} | {group['files']} | {group['median_wer']:.3f} | "
            f"{group['worst_wer']:.3f} | {group['median_cer']:.3f} | "
            f"{group['median_generated_frames']:.1f} | {group['looping_suspected_files']} | "
            f"{group['dropped_final_segment_suspected_files']} | "
            f"{group['longest_internal_pause_seconds']:.3f}s |"
        )
    report.extend(
        [
            "",
            "## WER/CER dispersion by production bucket",
            "",
            "| Source | Bucket | N | WER median | WER Q1 | WER Q3 | WER IQR | CER median | CER Q1 | CER Q3 | CER IQR |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for label, group in summary.items():
        for bucket, dispersion in group["by_bucket"].items():
            wer = dispersion["wer"]
            cer = dispersion["cer"]
            report.append(
                f"| {label} | {bucket} | {wer['n']} | {wer['median']:.4f} | "
                f"{wer['q1']:.4f} | {wer['q3']:.4f} | {wer['iqr']:.4f} | "
                f"{cer['median']:.4f} | {cer['q1']:.4f} | {cer['q3']:.4f} | "
                f"{cer['iqr']:.4f} |"
            )
    report.extend(
        [
            "",
            "## Matched per-clip outcomes",
            "",
            "| Baseline | Candidate | Matched | Metric | Worse | Better | Equal | Median delta | Delta IQR |",
            "|---|---|---:|---|---:|---:|---:|---:|---:|",
        ]
    )
    for comparison in paired_comparisons:
        for metric_name in ("wer", "cer"):
            metric = comparison[metric_name]
            report.append(
                f"| {comparison['baseline']} | {comparison['candidate']} | {comparison['matched']} | "
                f"{metric_name.upper()} | {metric['worse']} | {metric['better']} | {metric['equal']} | "
                f"{metric['median_delta']:+.4f} | {metric['iqr_delta']:.4f} |"
            )
    report.extend(
        [
            "",
            "## Listener rubric",
            "",
            "Score each clip without opening `blind-key.json`: voice similarity, "
            "naturalness, pronunciation, emotional consistency, artifacts, and preference.",
        ]
    )
    (output_dir / "report.md").write_text(
        "\n".join(report) + "\n",
        encoding="utf-8",
    )
    print(f"Results: {output_dir.resolve()}")
    return 0


async def _prepare_reference(
    args: argparse.Namespace,
    adapter: Any,
    recorder: Any,
    *,
    audio: Path,
    transcript: Path,
    voice_id: str,
    provenance: str,
    event: str,
) -> tuple[Any, dict[str, Any]]:
    reference_args = copy.copy(args)
    reference_text = transcript.read_text(encoding="utf-8").strip()
    memory_before = _memory_snapshot()
    prompt, seconds, stages = await _prepare_voice(
        reference_args,
        adapter,
        recorder,
        {
            "id": voice_id,
            "audio_path": audio,
            "reference_text": reference_text,
            "transcript_provenance": provenance,
        },
    )
    memory_after = _memory_snapshot()
    return prompt, {
        "event": event,
        "voice_id": voice_id,
        "reference_file": audio.name,
        "reference_sha256": hashlib.sha256(audio.read_bytes()).hexdigest(),
        "reference_text_provenance": provenance,
        "seconds": seconds,
        "stages": stages,
        "memory_before": memory_before,
        "memory_after": memory_after,
    }


def _switch_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[record["transition"]].append(record)
    return {
        transition: {
            "runs": len(group),
            "median_wall_seconds": statistics.median(item["timings"]["total_seconds"] for item in group),
            "median_rtf": statistics.median(item["performance"]["rtf"] for item in group),
            "median_code_predictor_seconds": statistics.median(
                item["stages"].get("code_predictor_gpu_seconds", 0.0) for item in group
            ),
        }
        for transition, group in groups.items()
    }


async def _run_voice_switch(args: argparse.Namespace) -> int:
    for path in (
        args.primary_reference_audio,
        args.primary_reference_text_file,
        args.secondary_reference_audio,
        args.secondary_reference_text_file,
    ):
        if not path.is_file():
            raise ValueError(f"Missing local reference file: {path}")

    output_dir = args.output_dir or (DEFAULT_RESULTS_ROOT / f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}")
    audio_dir = output_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    text = _load_corpus(args.corpus, [args.text_id])[0]
    runtime = collect_runtime()
    adapter = recorder = model = None
    conditioning: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    try:
        adapter, model, recorder, model_load_seconds = await _load_adapter(args)
        _cold_prompt, cold_event = await _prepare_reference(
            args,
            adapter,
            recorder,
            audio=args.primary_reference_audio,
            transcript=args.primary_reference_text_file,
            voice_id=args.primary_voice_id,
            provenance=args.primary_provenance,
            event="primary-cold-global-plus-voice",
        )
        conditioning.append(cold_event)
        primary_prompt, primary_event = await _prepare_reference(
            args,
            adapter,
            recorder,
            audio=args.primary_reference_audio,
            transcript=args.primary_reference_text_file,
            voice_id=args.primary_voice_id,
            provenance=args.primary_provenance,
            event="primary-warm-same-voice",
        )
        conditioning.append(primary_event)
        secondary_prompt, secondary_event = await _prepare_reference(
            args,
            adapter,
            recorder,
            audio=args.secondary_reference_audio,
            transcript=args.secondary_reference_text_file,
            voice_id=args.secondary_voice_id,
            provenance=args.secondary_provenance,
            event="secondary-warm-new-voice",
        )
        conditioning.append(secondary_event)

        prompts = {
            args.primary_voice_id: primary_prompt,
            args.secondary_voice_id: secondary_prompt,
        }
        sequence = (
            args.primary_voice_id,
            args.secondary_voice_id,
            args.primary_voice_id,
        )
        for warmup_index in range(args.warmup_runs):
            for voice_id in sequence:
                recorder.reset()
                await _generate(adapter, args, text, prompts[voice_id])
                _sync()
            print(f"voice-switch warmup {warmup_index + 1}/{args.warmup_runs}", flush=True)

        from backend.services.tts import audio_to_wav_bytes
        from backend.utils.audio import normalize_audio

        for run_index in range(args.runs):
            previous = "cycle-start"
            for step_index, voice_id in enumerate(sequence, start=1):
                recorder.reset()
                if torch.cuda.is_available():
                    torch.cuda.reset_peak_memory_stats()
                memory_before = _memory_snapshot()
                _sync()
                started = time.perf_counter()
                audio, sample_rate = await _generate(
                    adapter,
                    args,
                    text,
                    prompts[voice_id],
                )
                _sync()
                inference_seconds = time.perf_counter() - started
                stages = recorder.snapshot()
                processed = normalize_audio(np.asarray(audio))
                wav_bytes = audio_to_wav_bytes(processed, sample_rate)
                total_seconds = time.perf_counter() - started
                memory_after = _memory_snapshot()
                relative_audio = Path("audio") / f"cycle-{run_index + 1:03d}-step-{step_index}-{voice_id}.wav"
                (output_dir / relative_audio).write_bytes(wav_bytes)
                audio_seconds = len(processed) / sample_rate
                transition = f"{previous}->{voice_id}"
                record = {
                    "schema_version": 1,
                    "cycle": run_index + 1,
                    "step": step_index,
                    "transition": transition,
                    "voice_id": voice_id,
                    "text_id": text["id"],
                    "timings": {
                        "model_load_seconds": model_load_seconds,
                        "inference_seconds": inference_seconds,
                        "total_seconds": total_seconds,
                    },
                    "performance": {
                        "audio_seconds": audio_seconds,
                        "rtf": total_seconds / audio_seconds,
                        "acoustic_frames": stages.get("acoustic_frames"),
                    },
                    "stages": stages,
                    "memory": {
                        "before": memory_before,
                        "after": memory_after,
                    },
                    "quality": _audio_quality(processed, sample_rate),
                    "artifacts": {
                        "audio_file": relative_audio.as_posix(),
                        "audio_sha256": hashlib.sha256(wav_bytes).hexdigest(),
                    },
                }
                records.append(record)
                previous = voice_id
                print(
                    f"cycle={run_index + 1} {transition} wall={total_seconds:.3f}s "
                    f"RTF={record['performance']['rtf']:.3f}",
                    flush=True,
                )
        runtime["engine"] = {
            "dtype": _model_dtype(model),
            "attention": getattr(adapter, "attention_implementation", None),
            "code_predictor": getattr(adapter, "code_predictor_implementation", None),
            "code_predictor_status": getattr(adapter, "code_predictor_status", None),
        }
    finally:
        if recorder is not None:
            recorder.restore()
        if adapter is not None:
            adapter.unload_model()

    summary = _switch_summary(records)
    payload = {
        "schema_version": 1,
        "runtime": runtime,
        "conditioning": conditioning,
        "records": records,
        "summary": summary,
        "semantics": {
            "cold_conditioning": "first global MIOpen/new-shape cost plus primary voice",
            "warm_same_voice": "same primary reference recomputed without the Voicebox prompt cache",
            "warm_new_voice": "secondary reference computed after global initialization",
            "sequence": [
                args.primary_voice_id,
                args.secondary_voice_id,
                args.primary_voice_id,
            ],
        },
    }
    (output_dir / "results.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    report = [
        "# Phase-1 in-process Qwen voice switch",
        "",
        f"- Model load: {model_load_seconds:.3f}s",
        f"- CodePredictor: `{runtime['engine']['code_predictor']}`",
        "",
        "| Conditioning event | Voice | Wall |",
        "|---|---|---:|",
    ]
    for event in conditioning:
        report.append(f"| {event['event']} | {event['voice_id']} | {event['seconds']:.3f}s |")
    report.extend(
        [
            "",
            "| Transition | Runs | Median wall | Median RTF | Median CodePredictor |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for transition, group in summary.items():
        report.append(
            f"| {transition} | {group['runs']} | {group['median_wall_seconds']:.3f}s | "
            f"{group['median_rtf']:.3f} | {group['median_code_predictor_seconds']:.3f}s |"
        )
    (output_dir / "summary.md").write_text(
        "\n".join(report) + "\n",
        encoding="utf-8",
    )
    print(f"Results: {output_dir.resolve()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    asr = subparsers.add_parser("asr-quality")
    asr.add_argument("--results-dir", type=Path, action="append", required=True)
    asr.add_argument(
        "--asr-model",
        choices=tuple(WHISPER_REPOS),
        default="small",
    )
    asr.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    asr.add_argument("--blind-seed", type=int, default=42)
    asr.add_argument("--calibration-max-wer", type=float, default=0.2)
    asr.add_argument("--label", default="asr-quality")
    asr.add_argument("--output-dir", type=Path)
    asr.add_argument(
        "--model-cache",
        type=Path,
        default=REPO_ROOT / "data" / "models",
    )

    switch = subparsers.add_parser("voice-switch")
    switch.add_argument("--model-size", choices=("0.6B", "1.7B"), default="1.7B")
    switch.add_argument("--primary-reference-audio", type=Path, required=True)
    switch.add_argument("--primary-reference-text-file", type=Path, required=True)
    switch.add_argument("--primary-voice-id", default="primary")
    switch.add_argument("--primary-provenance", default="user-verified")
    switch.add_argument("--secondary-reference-audio", type=Path, required=True)
    switch.add_argument("--secondary-reference-text-file", type=Path, required=True)
    switch.add_argument("--secondary-voice-id", default="secondary")
    switch.add_argument("--secondary-provenance", default="user-verified")
    switch.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    switch.add_argument("--text-id", default="tiny-en-01")
    switch.add_argument("--seed", type=int, default=42)
    switch.add_argument("--warmup-runs", type=int, default=1)
    switch.add_argument("--runs", type=int, default=3)
    switch.add_argument("--label", default="qwen-voice-switch")
    switch.add_argument("--output-dir", type=Path)
    switch.add_argument(
        "--model-cache",
        type=Path,
        default=REPO_ROOT / "data" / "models",
    )
    switch.add_argument(
        "--attention",
        choices=("auto", "sdpa", "eager", "flash_attention_2"),
        default="auto",
    )
    switch.add_argument(
        "--code-predictor",
        choices=("upstream", "fast"),
        default="upstream",
    )
    switch.set_defaults(
        engine="qwen",
        voice_mode="icl",
        conditioning_mode="repeated",
        keep_model_loaded=False,
        reference_cache="cold",
        stage_timing="deferred",
        workload="stable",
        vary_seed=False,
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    args.model_cache = args.model_cache.resolve()
    os.environ.setdefault("HF_HUB_CACHE", str(args.model_cache))
    os.environ.setdefault("VOICEBOX_MODELS_DIR", str(args.model_cache))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    if args.command == "voice-switch":
        os.environ["VOICEBOX_QWEN_ATTENTION"] = args.attention
        os.environ["VOICEBOX_QWEN_CODE_PREDICTOR"] = args.code_predictor
        runner = _run_voice_switch(args)
    else:
        runner = _run_asr_quality(args)
    raise SystemExit(asyncio.run(runner))


if __name__ == "__main__":
    main()
