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
import hashlib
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


def _normalized_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    normalized = "".join(
        character if character.isalnum() or character.isspace() else " "
        for character in normalized
    )
    return re.sub(r"\s+", " ", normalized).strip()


def _edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for reference_index, reference_item in enumerate(reference, start=1):
        current = [reference_index]
        for hypothesis_index, hypothesis_item in enumerate(hypothesis, start=1):
            substitution = previous[hypothesis_index - 1] + (
                reference_item != hypothesis_item
            )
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


def _read_records(result_dir: Path) -> list[dict[str, Any]]:
    records_path = result_dir / "records.jsonl"
    if not records_path.is_file():
        raise ValueError(f"Missing Phase-0 records: {records_path}")
    records = [
        json.loads(line)
        for line in records_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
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
    output_dir = args.output_dir or (
        DEFAULT_RESULTS_ROOT / f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}"
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    from backend.backends.pytorch_backend import PyTorchSTTBackend

    runtime = collect_runtime()
    adapter = PyTorchSTTBackend(args.asr_model)
    analyses: list[dict[str, Any]] = []
    blind_candidates: list[dict[str, Any]] = []
    try:
        await adapter.load_model_async(args.asr_model)
        for result_dir in result_dirs:
            source_runtime = json.loads(
                (result_dir / "runtime.json").read_text(encoding="utf-8")
            )
            for record in _read_records(result_dir):
                text_id = record["input"]["text_id"]
                expected = corpus[text_id]["text"]
                relative_audio = record["artifacts"]["audio_file"]
                audio_path = result_dir / relative_audio
                transcript = await adapter.transcribe(
                    str(audio_path),
                    language=record["input"]["language"],
                    model_size=args.asr_model,
                )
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
                    "audio_file": str(audio_path),
                    "audio_sha256": record["artifacts"]["audio_sha256"],
                    "expected_text": expected,
                    "transcript": transcript,
                    "word_error_rate": _error_rate(expected, transcript),
                    "character_error_rate": _error_rate(
                        expected,
                        transcript,
                        characters=True,
                    ),
                }
                analyses.append(analysis)
                blind_candidates.append(analysis)
                print(
                    f"ASR {record['label']} {text_id} run={record['run']} "
                    f"WER={analysis['word_error_rate']:.3f}",
                    flush=True,
                )
    finally:
        adapter.unload_model()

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
        }
        for label, group in groups.items()
    }
    asr_repo = WHISPER_REPOS[args.asr_model]
    payload = {
        "schema_version": 1,
        "created": datetime.now().astimezone().isoformat(),
        "asr": {
            "repo": asr_repo,
            "revision": _snapshot_revision(asr_repo, args.model_cache),
            "model_size": args.asr_model,
            "runtime": runtime,
        },
        "normalization": "Unicode NFKC, casefold, punctuation removed, whitespace collapsed",
        "analyses": analyses,
        "summary": summary,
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

    report = [
        "# Phase-1 fixed-model ASR and blind set",
        "",
        f"- Whisper: `{asr_repo}` revision `{payload['asr']['revision']}`",
        f"- Blind seed: `{args.blind_seed}`",
        "- `blind-key.json` must stay hidden from listeners until scoring is complete.",
        "",
        "| Source | Files | Median WER | Worst WER | Median CER |",
        "|---|---:|---:|---:|---:|",
    ]
    for label, group in summary.items():
        report.append(
            f"| {label} | {group['files']} | {group['median_wer']:.3f} | "
            f"{group['worst_wer']:.3f} | {group['median_cer']:.3f} |"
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
    reference_args.reference_audio = audio
    reference_args.voice_id = voice_id
    reference_args.reference_text_provenance = provenance
    reference_text = transcript.read_text(encoding="utf-8").strip()
    memory_before = _memory_snapshot()
    prompt, seconds, stages = await _prepare_voice(
        reference_args,
        adapter,
        recorder,
        reference_text,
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
            "median_wall_seconds": statistics.median(
                item["timings"]["total_seconds"] for item in group
            ),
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

    output_dir = args.output_dir or (
        DEFAULT_RESULTS_ROOT / f"{datetime.now():%Y%m%d-%H%M%S}-{args.label}"
    )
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
                relative_audio = (
                    Path("audio")
                    / f"cycle-{run_index + 1:03d}-step-{step_index}-{voice_id}.wav"
                )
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
        report.append(
            f"| {event['event']} | {event['voice_id']} | {event['seconds']:.3f}s |"
        )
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
