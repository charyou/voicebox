"""Standalone Phase-0 TTS baseline for Voicebox engines.

The harness runs the existing engine adapters without the Voicebox frontend,
database, HTTP server, or PyInstaller. It emits one JSON record per measured
generation plus JSON, CSV, and Markdown summaries.

Examples:
    python -m backend.benchmarks.phase0 --probe-only

    python -m backend.benchmarks.phase0 \
        --engine qwen --model-size 1.7B \
        --reference-audio "test data/sample1.mp3" \
        --reference-text-file "test data/sample1.txt" \
        --text-id short-en-01 --warmup-runs 3 --runs 10 \
        --label rocm721-qwen17b-sdpa
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import functools
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = Path(__file__).with_name("phase0_corpus.json")
DEFAULT_RESULTS_ROOT = REPO_ROOT / "backend" / "tests" / "results" / "phase0"
PACKAGE_NAMES = (
    "torch",
    "torchaudio",
    "torchvision",
    "transformers",
    "qwen-tts",
    "chatterbox-tts",
    "numpy",
    "fastapi",
    "rocm",
    "rocm-sdk-core",
    "rocm-sdk-libraries",
)


def _run_text(command: list[str], cwd: Path | None = None) -> str | None:
    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _package_versions() -> dict[str, str | None]:
    installed = {
        distribution.metadata["Name"].lower(): distribution.version
        for distribution in importlib.metadata.distributions()
        if distribution.metadata.get("Name")
    }
    return {name: installed.get(name.lower()) for name in PACKAGE_NAMES}


def _git_metadata() -> dict[str, Any]:
    commit = _run_text(["git", "rev-parse", "HEAD"], REPO_ROOT)
    branch = _run_text(["git", "branch", "--show-current"], REPO_ROOT)
    status = _run_text(["git", "status", "--porcelain"], REPO_ROOT)
    return {
        "commit": commit,
        "branch": branch,
        "dirty": bool(status) if status is not None else None,
    }


def _windows_driver() -> dict[str, Any] | None:
    if platform.system() != "Windows":
        return None
    powershell = (
        Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        / "System32"
        / "WindowsPowerShell"
        / "v1.0"
        / "powershell.exe"
    )
    script = (
        "Get-CimInstance Win32_VideoController | "
        "Where-Object { $_.Name -match 'AMD|Radeon' } | "
        "Select-Object -First 1 Name,DriverVersion,DriverDate | "
        "ConvertTo-Json -Compress"
    )
    rendered = _run_text([str(powershell), "-NoProfile", "-Command", script])
    if not rendered:
        return None
    with suppress(json.JSONDecodeError):
        return json.loads(rendered)
    return None


def _hip_architecture() -> str | None:
    candidate = Path(sys.executable).with_name("hipInfo.exe")
    executable = str(candidate) if candidate.exists() else "hipInfo"
    rendered = _run_text([executable])
    if not rendered:
        return None
    for line in rendered.splitlines():
        if "gcnArchName:" in line:
            return line.split(":", 1)[1].strip()
    return None


def collect_runtime() -> dict[str, Any]:
    cuda_available = torch.cuda.is_available()
    dynamo = None
    dynamo_error = None
    try:
        import torch._dynamo as dynamo
    except Exception as error:  # pragma: no cover - depends on packaged runtime
        dynamo_error = f"{type(error).__name__}: {error}"

    dynamo_file = getattr(dynamo, "__file__", None) if dynamo is not None else None
    dynamo_type = type(dynamo).__name__ if dynamo is not None else None
    dynamo_is_stub = bool(
        dynamo is not None
        and (dynamo_file is None or "NoopDynamo" in dynamo_type or "_NoopDynamo" in dynamo_type)
    )

    return {
        "timestamp": datetime.now().astimezone().isoformat(),
        "os": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "python_executable": str(Path(sys.executable).resolve()),
        "packages": _package_versions(),
        "torch": {
            "version": torch.__version__,
            "hip": torch.version.hip,
            "cuda_available": cuda_available,
            "device_count": torch.cuda.device_count() if cuda_available else 0,
            "device_name": torch.cuda.get_device_name(0) if cuda_available else None,
            "device_capability": list(torch.cuda.get_device_capability(0)) if cuda_available else None,
            "gfx": _hip_architecture() if torch.version.hip else None,
        },
        "dynamo": {
            "module_file": dynamo_file,
            "module_type": dynamo_type,
            "is_stub": dynamo_is_stub,
            "import_error": dynamo_error,
            "torch_compile_module": getattr(torch.compile, "__module__", None),
        },
        "driver": _windows_driver(),
        "environment": {
            name: os.environ.get(name)
            for name in (
                "HIP_VISIBLE_DEVICES",
                "CUDA_VISIBLE_DEVICES",
                "HIP_LAUNCH_BLOCKING",
                "AMD_SERIALIZE_KERNEL",
                "MIOPEN_FIND_MODE",
                "PYTORCH_CUDA_ALLOC_CONF",
                "PYTORCH_ALLOC_CONF",
                "VOICEBOX_QWEN_ATTENTION",
                "VOICEBOX_QWEN_CODE_PREDICTOR",
                "VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES",
                "VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES",
                "HF_HUB_OFFLINE",
                "HF_HUB_CACHE",
            )
        },
        "git": _git_metadata(),
    }


class StageRecorder:
    """Collect nested CPU-call and GPU-event timings without per-token syncs."""

    def __init__(self) -> None:
        self._restores: list[tuple[Any, str, Any]] = []
        self.reset()

    def reset(self) -> None:
        self._cpu_seconds: dict[str, list[float]] = defaultdict(list)
        self._events: dict[str, list[tuple[Any, Any]]] = defaultdict(list)
        self._calls: dict[str, int] = defaultdict(int)
        self.counts: dict[str, int] = {}

    def wrap(
        self,
        target: Any,
        attribute: str,
        label: str | Callable[[], str],
        result_callback: Callable[[Any], None] | None = None,
    ) -> None:
        original = getattr(target, attribute)
        self._restores.append((target, attribute, original))

        @functools.wraps(original)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            resolved_label = label() if callable(label) else label
            self._calls[resolved_label] += 1
            start_event = end_event = None
            if torch.cuda.is_available():
                start_event = torch.cuda.Event(enable_timing=True)
                end_event = torch.cuda.Event(enable_timing=True)
                start_event.record()
            started = time.perf_counter()
            try:
                result = original(*args, **kwargs)
            finally:
                self._cpu_seconds[resolved_label].append(time.perf_counter() - started)
                if end_event is not None:
                    end_event.record()
                    self._events[resolved_label].append((start_event, end_event))
            if result_callback is not None:
                result_callback(result)
            return result

        setattr(target, attribute, wrapped)

    def next_label(self, counter: str, first: str, later: str) -> str:
        index = self._calls[counter]
        self._calls[counter] += 1
        return first if index == 0 else later

    def snapshot(self) -> dict[str, Any]:
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        result: dict[str, Any] = {}
        for label, values in self._cpu_seconds.items():
            result[f"{label}_call_wall_seconds"] = sum(values)
            result[f"{label}_calls"] = len(values)
        for label, events in self._events.items():
            result[f"{label}_gpu_seconds"] = sum(start.elapsed_time(end) for start, end in events) / 1000
        result.update(self.counts)
        return result

    def restore(self) -> None:
        for target, attribute, original in reversed(self._restores):
            setattr(target, attribute, original)
        self._restores.clear()


def _qwen_recorder(model: Any) -> StageRecorder:
    recorder = StageRecorder()
    internal = model.model
    talker = internal.talker
    forward_index = {"value": 0}

    def talker_label() -> str:
        label = "talker_prefill_inclusive" if forward_index["value"] == 0 else "talker_decode_inclusive"
        forward_index["value"] += 1
        return label

    original_reset = recorder.reset

    def reset_with_forward_index() -> None:
        forward_index["value"] = 0
        original_reset()

    recorder.reset = reset_with_forward_index  # type: ignore[method-assign]
    recorder.wrap(talker, "forward", talker_label)
    recorder.wrap(talker.code_predictor, "generate", "code_predictor")
    recorder.wrap(internal.speech_tokenizer, "encode", "voice_code_encode")
    recorder.wrap(internal.speech_tokenizer, "decode", "codec_decode")
    recorder.wrap(internal, "extract_speaker_embedding", "speaker_embedding")
    recorder.wrap(model, "_tokenize_texts", "text_tokenization")

    def capture_codes(result: Any) -> None:
        try:
            codes = result[0]
            recorder.counts["acoustic_frames"] = int(sum(item.shape[0] for item in codes))
        except (IndexError, TypeError, AttributeError):
            recorder.counts["acoustic_frames"] = 0

    recorder.wrap(internal, "generate", "qwen_core_generation", capture_codes)
    recorder.reset()
    return recorder


def _chatterbox_recorder(model: Any) -> StageRecorder:
    recorder = StageRecorder()
    recorder.wrap(model, "prepare_conditionals", "voice_conditioning")

    def capture_tokens(result: Any) -> None:
        try:
            recorder.counts["acoustic_frames"] = int(result.numel())
        except AttributeError:
            recorder.counts["acoustic_frames"] = 0

    recorder.wrap(model.t3, "inference_turbo", "t3_autoregressive", capture_tokens)
    recorder.wrap(model.s3gen, "inference", "s3gen_decode")
    recorder.wrap(model.watermarker, "apply_watermark", "watermark")
    return recorder


def _sync() -> None:
    if torch.cuda.is_available():
        torch.cuda.synchronize()


def _memory_snapshot() -> dict[str, int | None]:
    if not torch.cuda.is_available():
        return {
            "allocated_bytes": None,
            "reserved_bytes": None,
            "peak_allocated_bytes": None,
            "peak_reserved_bytes": None,
        }
    return {
        "allocated_bytes": int(torch.cuda.memory_allocated()),
        "reserved_bytes": int(torch.cuda.memory_reserved()),
        "peak_allocated_bytes": int(torch.cuda.max_memory_allocated()),
        "peak_reserved_bytes": int(torch.cuda.max_memory_reserved()),
    }


def _audio_quality(audio: np.ndarray, sample_rate: int) -> dict[str, Any]:
    flattened = np.asarray(audio, dtype=np.float32).reshape(-1)
    finite = bool(np.isfinite(flattened).all())
    duration = len(flattened) / sample_rate if sample_rate else 0.0
    if len(flattened) == 0 or not finite:
        return {
            "status": "fail",
            "finite": finite,
            "duration_seconds": duration,
            "reason": "empty or non-finite output",
        }
    absolute = np.abs(flattened)
    peak = float(absolute.max())
    rms = float(np.sqrt(np.mean(flattened**2)))
    rms_dbfs = 20 * math.log10(max(rms, 1e-12))
    clipping_fraction = float(np.mean(absolute >= 0.999))
    status = "pass" if duration > 0.1 and rms_dbfs > -60 and peak <= 1.01 else "fail"
    return {
        "status": status,
        "finite": finite,
        "duration_seconds": duration,
        "peak": peak,
        "rms_dbfs": rms_dbfs,
        "clipping_fraction": clipping_fraction,
        "sample_rate": sample_rate,
    }


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _median_field(records: list[dict[str, Any]], path: tuple[str, ...]) -> float | None:
    values: list[float] = []
    for record in records:
        value: Any = record
        for part in path:
            if not isinstance(value, dict):
                value = None
                break
            value = value.get(part)
        if isinstance(value, int | float):
            values.append(float(value))
    return statistics.median(values) if values else None


def _top_contributors(records: list[dict[str, Any]], engine: str) -> list[dict[str, float]]:
    candidates: dict[str, float] = {}
    if engine == "qwen":
        core = _median_field(records, ("stages", "qwen_core_generation_gpu_seconds"))
        talker_prefill = _median_field(records, ("stages", "talker_prefill_inclusive_gpu_seconds"))
        talker_decode = _median_field(records, ("stages", "talker_decode_inclusive_gpu_seconds"))
        predictor = _median_field(records, ("stages", "code_predictor_gpu_seconds"))
        codec = _median_field(records, ("stages", "codec_decode_gpu_seconds"))
        talker_total = (talker_prefill or 0.0) + (talker_decode or 0.0)
        if core is not None:
            candidates["Qwen setup outside Talker"] = max(0.0, core - talker_total)
        if predictor is not None:
            candidates["CodePredictor"] = predictor
            candidates["Talker backbone excluding CodePredictor"] = max(0.0, talker_total - predictor)
        elif talker_total:
            candidates["Talker inclusive"] = talker_total
        if codec is not None:
            candidates["Speech-tokenizer codec decode"] = codec
    else:
        for label, field in (
            ("Repeated voice conditioning", "voice_conditioning_gpu_seconds"),
            ("T3 autoregressive generation", "t3_autoregressive_gpu_seconds"),
            ("S3Gen decode", "s3gen_decode_gpu_seconds"),
            ("Watermark", "watermark_call_wall_seconds"),
        ):
            value = _median_field(records, ("stages", field))
            if value is not None:
                candidates[label] = value

    for label, path in (
        ("Post-processing", ("timings", "postprocess_seconds")),
        ("WAV encoding", ("timings", "file_encoding_seconds")),
    ):
        value = _median_field(records, path)
        if value is not None:
            candidates[label] = value

    ranked = sorted(candidates.items(), key=lambda item: item[1], reverse=True)
    return [{"stage": label, "median_seconds": seconds} for label, seconds in ranked[:3]]


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups[(record["configuration"]["engine"], record["input"]["text_id"])].append(record)

    summaries = []
    for (engine, text_id), group in groups.items():
        wall = [float(record["timings"]["total_seconds"]) for record in group]
        rtfs = [float(record["performance"]["rtf"]) for record in group]
        median_wall = statistics.median(wall)
        deviations = [abs(value - median_wall) / median_wall for value in wall] if median_wall else []
        summaries.append(
            {
                "engine": engine,
                "text_id": text_id,
                "runs": len(group),
                "wall_median_seconds": median_wall,
                "wall_p90_seconds": _percentile(wall, 0.9),
                "wall_worst_seconds": max(wall),
                "rtf_median": statistics.median(rtfs),
                "rtf_p90": _percentile(rtfs, 0.9),
                "rtf_worst": max(rtfs),
                "max_relative_deviation_from_wall_median": max(deviations, default=0.0),
                "stable_within_10_percent": bool(deviations) and max(deviations) <= 0.1,
                "top_contributors": _top_contributors(group, engine),
            }
        )
    return {"schema_version": 1, "groups": summaries}


def _write_outputs(
    output_dir: Path,
    runtime: dict[str, Any],
    records: list[dict[str, Any]],
    summary: dict[str, Any],
    profile_sample: dict[str, Any] | None = None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "runtime.json").write_text(json.dumps(runtime, indent=2) + "\n", encoding="utf-8")
    with (output_dir / "records.jsonl").open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    (output_dir / "results.json").write_text(
        json.dumps(
            {
                "runtime": runtime,
                "records": records,
                "summary": summary,
                "profile_sample": profile_sample,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    if profile_sample is not None:
        (output_dir / "profile.json").write_text(
            json.dumps(profile_sample, indent=2) + "\n",
            encoding="utf-8",
        )

    columns = (
        "label",
        "engine",
        "model",
        "text_id",
        "text_class",
        "language",
        "run",
        "seed",
        "audio_seconds",
        "total_seconds",
        "rtf",
        "peak_vram_mb",
        "code_predictor_fallbacks_this_run",
        "code_predictor_last_fallback_reason",
        "quality_status",
    )
    with (output_dir / "records.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for record in records:
            writer.writerow(
                {
                    "label": record["label"],
                    "engine": record["configuration"]["engine"],
                    "model": record["configuration"]["model"],
                    "text_id": record["input"]["text_id"],
                    "text_class": record["input"]["text_class"],
                    "language": record["input"]["language"],
                    "run": record["run"],
                    "seed": record["configuration"]["seed"],
                    "audio_seconds": record["performance"]["audio_seconds"],
                    "total_seconds": record["timings"]["total_seconds"],
                    "rtf": record["performance"]["rtf"],
                    "peak_vram_mb": record["memory"]["peak_allocated_bytes"] / (1024 * 1024)
                    if record["memory"]["peak_allocated_bytes"] is not None
                    else None,
                    "code_predictor_fallbacks_this_run": record.get(
                        "code_predictor_runtime",
                        {},
                    ).get("fallbacks_this_run"),
                    "code_predictor_last_fallback_reason": record.get(
                        "code_predictor_runtime",
                        {},
                    ).get("last_fallback_reason"),
                    "quality_status": record["quality"]["status"],
                }
            )

    lines = [
        "# Voicebox Phase-0 Benchmark",
        "",
        f"- Generated: {datetime.now().astimezone().isoformat()}",
        f"- Torch: {runtime['torch']['version']}",
        f"- HIP: {runtime['torch']['hip']}",
        f"- GPU: {runtime['torch']['device_name']} ({runtime['torch']['gfx']})",
        f"- Git: {runtime['git']['commit']} (dirty={runtime['git']['dirty']})",
        "",
        "| Engine | Text | Runs | Median wall | p90 | Worst | Median RTF | Max deviation | Stable ≤10% |",
        "|---|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for group in summary["groups"]:
        lines.append(
            f"| {group['engine']} | {group['text_id']} | {group['runs']} | "
            f"{group['wall_median_seconds']:.3f}s | {group['wall_p90_seconds']:.3f}s | "
            f"{group['wall_worst_seconds']:.3f}s | {group['rtf_median']:.3f} | "
            f"{group['max_relative_deviation_from_wall_median']:.1%} | "
            f"{'yes' if group['stable_within_10_percent'] else 'no'} |"
        )
        lines.extend(["", f"Top contributors for `{group['text_id']}`:"])
        for contributor in group["top_contributors"]:
            lines.append(f"- {contributor['stage']}: {contributor['median_seconds']:.3f}s median")
        lines.append("")
    (output_dir / "summary.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _load_corpus(path: Path, selected_ids: list[str]) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    texts = payload.get("texts", [])
    by_id = {item["id"]: item for item in texts}
    missing = [text_id for text_id in selected_ids if text_id not in by_id]
    if missing:
        raise ValueError(f"Unknown text IDs: {', '.join(missing)}")
    return [by_id[text_id] for text_id in selected_ids]


def _reference_text(args: argparse.Namespace) -> str:
    if args.reference_text_file:
        return args.reference_text_file.read_text(encoding="utf-8").strip()
    return (args.reference_text or "").strip()


def _model_dtype(model: Any) -> str | None:
    with suppress(StopIteration, AttributeError):
        return str(next(model.model.parameters()).dtype).replace("torch.", "")
    return None


async def _load_adapter(args: argparse.Namespace) -> tuple[Any, Any, StageRecorder, float]:
    started = time.perf_counter()
    if args.engine == "qwen":
        from backend.backends.pytorch_backend import PyTorchTTSBackend

        adapter = PyTorchTTSBackend(args.model_size)
        await adapter.load_model_async(args.model_size)
        recorder = _qwen_recorder(adapter.model)
    else:
        from backend.backends.chatterbox_turbo_backend import ChatterboxTurboTTSBackend

        adapter = ChatterboxTurboTTSBackend()
        await adapter.load_model()
        recorder = _chatterbox_recorder(adapter.model)
    _sync()
    return adapter, adapter.model, recorder, time.perf_counter() - started


async def _prepare_voice(
    args: argparse.Namespace,
    adapter: Any,
    recorder: StageRecorder,
    reference_text: str,
) -> tuple[Any, float, dict[str, Any]]:
    recorder.reset()
    _sync()
    started = time.perf_counter()
    if args.engine == "qwen":
        if args.voice_mode == "xvector":
            prompt = await asyncio.to_thread(
                adapter.model.create_voice_clone_prompt,
                ref_audio=str(args.reference_audio),
                ref_text=None,
                x_vector_only_mode=True,
            )
        else:
            prompt, _was_cached = await adapter.create_voice_prompt(
                str(args.reference_audio),
                reference_text,
                use_cache=False,
            )
    else:
        prompt = {"ref_audio": str(args.reference_audio), "ref_text": reference_text}
        if args.conditioning_mode == "prepared":
            await asyncio.to_thread(adapter.model.prepare_conditionals, str(args.reference_audio))
            prompt["ref_audio"] = None
    _sync()
    elapsed = time.perf_counter() - started
    return prompt, elapsed, recorder.snapshot()


async def _generate(adapter: Any, args: argparse.Namespace, text: dict[str, Any], prompt: Any) -> tuple[np.ndarray, int]:
    return await adapter.generate(
        text["text"],
        prompt,
        language=text["language"],
        seed=args.seed,
    )


async def _profile_sample(
    adapter: Any,
    args: argparse.Namespace,
    text: dict[str, Any],
    prompt: Any,
) -> dict[str, Any]:
    try:
        from torch.profiler import ProfilerActivity, profile

        activities = [ProfilerActivity.CPU]
        if torch.cuda.is_available():
            activities.append(ProfilerActivity.CUDA)
        _sync()
        with profile(
            activities=activities,
            record_shapes=False,
            profile_memory=False,
            acc_events=True,
        ) as profiler:
            await _generate(adapter, args, text, prompt)
            _sync()

        events = list(profiler.events())
        gpu_events = [
            event
            for event in events
            if "cuda" in str(getattr(event, "device_type", "")).lower()
            or "privateuse" in str(getattr(event, "device_type", "")).lower()
        ]
        kernel_events = [
            event
            for event in gpu_events
            if not any(term in event.name.lower() for term in ("memcpy", "memset", "synchronize"))
        ]
        synchronization_events = [
            event
            for event in events
            if any(term in event.name.lower() for term in ("synchronize", "devicesync", "streamsynchronize"))
        ]
        if torch.cuda.is_available() and not gpu_events:
            return {
                "available": False,
                "comparable_to_measured_runs": False,
                "reason": (
                    "torch.profiler completed but exposed no ROCm GPU activities in this runtime; "
                    "use ROCprofiler on a supported platform for kernel/synchronization counts."
                ),
                "text_id": text["id"],
                "cpu_activity_events": len(events),
            }
        return {
            "available": True,
            "comparable_to_measured_runs": False,
            "reason": "Profiler adds overhead; counts come from one extra post-measurement generation.",
            "text_id": text["id"],
            "gpu_activity_events": len(gpu_events),
            "estimated_kernel_events": len(kernel_events),
            "explicit_synchronization_events": len(synchronization_events),
            "synchronization_event_names": sorted({event.name for event in synchronization_events}),
        }
    except Exception as error:  # pragma: no cover - profiler support varies by runtime
        return {
            "available": False,
            "comparable_to_measured_runs": False,
            "reason": f"{type(error).__name__}: {error}",
            "text_id": text["id"],
        }


async def _run(args: argparse.Namespace) -> int:
    runtime = collect_runtime()
    if args.probe_only:
        print(json.dumps(runtime, indent=2))
        return 0

    if args.reference_audio is None or not args.reference_audio.is_file():
        raise ValueError("--reference-audio must point to a readable local file")
    reference_text = _reference_text(args)
    if args.engine == "qwen" and args.voice_mode == "icl" and not reference_text:
        raise ValueError("Qwen ICL requires --reference-text or --reference-text-file")

    corpus = _load_corpus(args.corpus, args.text_id)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = args.output_dir or (DEFAULT_RESULTS_ROOT / f"{stamp}-{args.label}")
    audio_dir = output_dir / "audio"
    if args.save_audio:
        audio_dir.mkdir(parents=True, exist_ok=True)
    adapter = model = recorder = None
    records: list[dict[str, Any]] = []
    profile_sample = None
    try:
        adapter, model, recorder, model_load_seconds = await _load_adapter(args)
        from backend.backends.qwen_optimizations import (
            qwen_code_predictor_runtime_status,
        )

        prompt, conditioning_seconds, conditioning_stages = await _prepare_voice(
            args,
            adapter,
            recorder,
            reference_text,
        )
        reference_hash = hashlib.sha256(args.reference_audio.read_bytes()).hexdigest()
        runtime["engine"] = {
            "dtype": _model_dtype(model),
            "attention": getattr(adapter, "attention_implementation", None),
            "code_predictor": getattr(adapter, "code_predictor_implementation", None),
            "code_predictor_status": getattr(adapter, "code_predictor_status", None),
            "cache_implementation": getattr(
                getattr(getattr(model, "model", None), "generation_config", None),
                "cache_implementation",
                None,
            ),
        }

        for text in corpus:
            for warmup_index in range(args.warmup_runs):
                recorder.reset()
                await _generate(adapter, args, text, prompt)
                _sync()
                print(
                    f"warmup {warmup_index + 1}/{args.warmup_runs} "
                    f"engine={args.engine} text={text['id']}",
                    flush=True,
                )

            for run_index in range(args.runs):
                recorder.reset()
                predictor_runtime_before = qwen_code_predictor_runtime_status(model)
                if torch.cuda.is_available():
                    torch.cuda.reset_peak_memory_stats()
                memory_before = _memory_snapshot()
                _sync()
                total_started = time.perf_counter()
                inference_started = time.perf_counter()
                audio, sample_rate = await _generate(adapter, args, text, prompt)
                _sync()
                inference_seconds = time.perf_counter() - inference_started
                stages = recorder.snapshot()

                from backend.services.tts import audio_to_wav_bytes
                from backend.utils.audio import normalize_audio

                postprocess_started = time.perf_counter()
                processed_audio = normalize_audio(np.asarray(audio))
                postprocess_seconds = time.perf_counter() - postprocess_started
                encoding_started = time.perf_counter()
                wav_bytes = audio_to_wav_bytes(processed_audio, sample_rate)
                encoding_seconds = time.perf_counter() - encoding_started
                total_seconds = time.perf_counter() - total_started
                memory_after = _memory_snapshot()
                audio_file = None
                audio_sha256 = None
                if args.save_audio:
                    audio_file = Path("audio") / f"{text['id']}-run{run_index + 1:03d}.wav"
                    (output_dir / audio_file).write_bytes(wav_bytes)
                    audio_sha256 = hashlib.sha256(wav_bytes).hexdigest()

                audio_seconds = len(processed_audio) / sample_rate
                acoustic_frames = int(stages.get("acoustic_frames", 0))
                quality = _audio_quality(processed_audio, sample_rate)
                predictor_runtime_after = qwen_code_predictor_runtime_status(model)
                record = {
                    "schema_version": 1,
                    "timestamp": datetime.now().astimezone().isoformat(),
                    "label": args.label,
                    "run": run_index + 1,
                    "runtime_id": {
                        "git_commit": runtime["git"]["commit"],
                        "os": runtime["platform"],
                        "gpu": runtime["torch"]["device_name"],
                        "gfx": runtime["torch"]["gfx"],
                        "rocm": runtime["torch"]["hip"],
                        "pytorch": runtime["torch"]["version"],
                    },
                    "configuration": {
                        "engine": args.engine,
                        "model": args.model_size if args.engine == "qwen" else "turbo",
                        "dtype": runtime["engine"]["dtype"],
                        "attention": runtime["engine"]["attention"],
                        "cache": runtime["engine"]["cache_implementation"] or "upstream-default/dynamic",
                        "code_predictor": runtime["engine"]["code_predictor"],
                        "graph": False,
                        "voice_mode": args.voice_mode if args.engine == "qwen" else args.conditioning_mode,
                        "seed": args.seed,
                    },
                    "input": {
                        "voice_id": args.voice_id,
                        "reference_file": args.reference_audio.name,
                        "reference_sha256": reference_hash,
                        "reference_text_provenance": args.reference_text_provenance,
                        "text_id": text["id"],
                        "text_class": text["class"],
                        "language": text["language"],
                        "text_chars": len(text["text"]),
                        "text_words": len(text["text"].split()),
                    },
                    "timings": {
                        "model_load_seconds": model_load_seconds,
                        "initial_voice_conditioning_seconds": conditioning_seconds,
                        "inference_seconds": inference_seconds,
                        "postprocess_seconds": postprocess_seconds,
                        "file_encoding_seconds": encoding_seconds,
                        "total_seconds": total_seconds,
                        "time_to_first_audio_seconds": None,
                        "completed_response_proxy_seconds": total_seconds,
                        "transfer_to_cpu_seconds": None,
                    },
                    "performance": {
                        "audio_seconds": audio_seconds,
                        "rtf": total_seconds / audio_seconds if audio_seconds else None,
                        "inference_rtf": inference_seconds / audio_seconds if audio_seconds else None,
                        "acoustic_frames": acoustic_frames or None,
                        "acoustic_frames_per_second": acoustic_frames / inference_seconds
                        if acoustic_frames and inference_seconds
                        else None,
                        "wav_bytes": len(wav_bytes),
                    },
                    "memory": {
                        "before": memory_before,
                        "after": memory_after,
                        "peak_allocated_bytes": memory_after["peak_allocated_bytes"],
                        "peak_reserved_bytes": memory_after["peak_reserved_bytes"],
                    },
                    "code_predictor_runtime": {
                        **predictor_runtime_after,
                        "fallbacks_this_run": (
                            predictor_runtime_after["fallback_count"]
                            - predictor_runtime_before["fallback_count"]
                        ),
                    },
                    "stages": stages,
                    "initial_conditioning_stages": conditioning_stages,
                    "profiler": {
                        "kernel_launches": None,
                        "explicit_synchronizations": None,
                        "reason": "No low-overhead cross-platform kernel profiler was enabled for measured runs.",
                        "benchmark_boundary_synchronizations": 2 if torch.cuda.is_available() else 0,
                    },
                    "metric_limitations": {
                        "time_to_first_audio_seconds": (
                            "The existing engine returns complete audio; completed_response_proxy_seconds is not real TTFA."
                        ),
                        "transfer_to_cpu_seconds": (
                            "The upstream codec/model method performs device-to-host conversion internally."
                        ),
                        "nested_stage_timing": (
                            "Talker timings are inclusive GPU events; CodePredictor is a measured nested subset."
                        ),
                    },
                    "quality": quality,
                    "artifacts": {
                        "audio_file": audio_file.as_posix() if audio_file is not None else None,
                        "audio_sha256": audio_sha256,
                    },
                }
                records.append(record)
                print(
                    f"run {run_index + 1}/{args.runs} engine={args.engine} text={text['id']} "
                    f"wall={total_seconds:.3f}s audio={audio_seconds:.3f}s "
                    f"RTF={record['performance']['rtf']:.3f}",
                    flush=True,
                )
        if args.profile_kernels:
            recorder.reset()
            profile_sample = await _profile_sample(adapter, args, corpus[0], prompt)
            print(f"profile sample: {json.dumps(profile_sample)}", flush=True)
    finally:
        if recorder is not None:
            recorder.restore()
        if adapter is not None and not args.keep_model_loaded:
            adapter.unload_model()

    summary = summarize(records)
    _write_outputs(output_dir, runtime, records, summary, profile_sample)
    print(json.dumps(summary, indent=2))
    print(f"Results: {output_dir.resolve()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-only", action="store_true", help="Print runtime/capability JSON and exit.")
    parser.add_argument("--engine", choices=("qwen", "chatterbox-turbo"), default="qwen")
    parser.add_argument("--model-size", choices=("0.6B", "1.7B"), default="1.7B")
    parser.add_argument("--reference-audio", type=Path)
    text_group = parser.add_mutually_exclusive_group()
    text_group.add_argument("--reference-text")
    text_group.add_argument("--reference-text-file", type=Path)
    parser.add_argument("--reference-text-provenance", default="user-verified")
    parser.add_argument("--voice-id", default="local-reference")
    parser.add_argument("--voice-mode", choices=("icl", "xvector"), default="icl")
    parser.add_argument("--conditioning-mode", choices=("repeated", "prepared"), default="repeated")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--text-id", action="append", default=[])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--warmup-runs", type=int, default=3)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--label", default="phase0")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--model-cache", type=Path, default=REPO_ROOT / "data" / "models")
    parser.add_argument("--online", action="store_true", help="Allow model downloads and metadata requests.")
    parser.add_argument("--attention", choices=("auto", "sdpa", "eager", "flash_attention_2"), default="auto")
    parser.add_argument(
        "--code-predictor",
        choices=("upstream", "fast"),
        default="upstream",
        help="Qwen CodePredictor implementation; fast is experimental and never selected implicitly.",
    )
    parser.add_argument(
        "--save-audio",
        action="store_true",
        help="Save each measured WAV beneath the ignored result directory for quality checks.",
    )
    parser.add_argument("--keep-model-loaded", action="store_true")
    parser.add_argument(
        "--profile-kernels",
        action="store_true",
        help="Run one extra, non-comparable torch.profiler generation after measurements.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if not args.text_id:
        args.text_id = ["short-en-01"]
    args.model_cache = args.model_cache.resolve()
    os.environ.setdefault("HF_HUB_CACHE", str(args.model_cache))
    os.environ.setdefault("VOICEBOX_MODELS_DIR", str(args.model_cache))
    os.environ["VOICEBOX_QWEN_ATTENTION"] = args.attention
    os.environ["VOICEBOX_QWEN_CODE_PREDICTOR"] = args.code_predictor
    if not args.online:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
