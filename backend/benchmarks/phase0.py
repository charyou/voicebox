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
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CORPUS = Path(__file__).with_name("phase0_corpus.json")
DEFAULT_RESULTS_ROOT = REPO_ROOT / "backend" / "tests" / "results" / "phase0"
PRODUCTION_BUCKETS = ("100-400", "400-900", "900-1500")
PIPELINE_STAGE_NAMES = (
    "a_cold_start_rocm_warmup",
    "b_text_prep_tokenization",
    "c_reference_decode_codec_encode",
    "d_ar_backbone_prefill",
    "e_ar_backbone_decode_including_mtp",
    "f_waveform_reconstruction",
    "g_postprocess_io_framework",
)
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


def _windows_device_events(started_at: datetime, ended_at: datetime) -> dict[str, Any]:
    """Check Windows event logs for device resets overlapping one request."""

    if platform.system() != "Windows":
        return {
            "checked": False,
            "events": [],
            "reason": "Windows event logs are unavailable on this platform.",
        }

    start = started_at.isoformat()
    end = ended_at.isoformat()
    script = rf"""
$ErrorActionPreference = 'Stop'
$start = [DateTimeOffset]::Parse('{start}').LocalDateTime
$end = [DateTimeOffset]::Parse('{end}').LocalDateTime
$found = @()
$application = Get-WinEvent -FilterHashtable @{{LogName='Application'; StartTime=$start; EndTime=$end}} -ErrorAction SilentlyContinue
foreach ($event in $application) {{
  if ($event.Id -eq 1001 -and $event.Message -match 'LiveKernelEvent|WATCHDOG|AMD_WATCHDOG') {{
    $found += [pscustomobject]@{{time=$event.TimeCreated.ToString('o'); id=$event.Id; provider=$event.ProviderName; level=$event.LevelDisplayName; message=($event.Message -replace '[\r\n]+',' ')}}
  }}
}}
$system = Get-WinEvent -FilterHashtable @{{LogName='System'; StartTime=$start; EndTime=$end}} -ErrorAction SilentlyContinue
foreach ($event in $system) {{
  if (($event.ProviderName -match 'Display|AMD|WHEA|Microsoft-Windows-HAL') -and ($event.Level -le 3 -or $event.Message -match 'reset|driver|device|IOMMU')) {{
    $found += [pscustomobject]@{{time=$event.TimeCreated.ToString('o'); id=$event.Id; provider=$event.ProviderName; level=$event.LevelDisplayName; message=($event.Message -replace '[\r\n]+',' ')}}
  }}
}}
[pscustomobject]@{{events=@($found)}} | ConvertTo-Json -Depth 5 -Compress
"""
    output = _run_text(
        [
            str(
                Path(os.environ.get("WINDIR", r"C:\Windows"))
                / "System32"
                / "WindowsPowerShell"
                / "v1.0"
                / "powershell.exe"
            ),
            "-NoProfile",
            "-Command",
            script,
        ]
    )
    if not output:
        return {
            "checked": False,
            "events": [],
            "reason": "Windows event-log query failed or returned no output.",
        }
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as error:
        return {
            "checked": False,
            "events": [],
            "reason": f"Windows event-log JSON was invalid: {error}.",
        }
    events = payload.get("events", []) if isinstance(payload, dict) else []
    if isinstance(events, dict):
        events = [events]
    actual_events: list[dict[str, Any]] = []
    ignored_re_reports: list[dict[str, Any]] = []
    local_tz = started_at.astimezone().tzinfo
    tolerance = timedelta(minutes=2)
    for event in events:
        message = str(event.get("message", ""))
        dump_stamps = re.findall(
            r"(?:AMD_)?WATCHDOG-(\d{8})-(\d{4})\.dmp",
            message,
            flags=re.IGNORECASE,
        )
        if event.get("provider") == "Windows Error Reporting" and dump_stamps:
            dump_times = [
                datetime.strptime(f"{day}{minute}", "%Y%m%d%H%M").replace(tzinfo=local_tz)
                for day, minute in dump_stamps
            ]
            overlaps = any(
                started_at - tolerance <= dump_time <= ended_at + tolerance
                for dump_time in dump_times
            )
            event = {**event, "dump_times": [item.isoformat() for item in dump_times]}
            if not overlaps:
                ignored_re_reports.append(event)
                continue
        actual_events.append(event)
    result: dict[str, Any] = {"checked": True, "events": actual_events, "reason": None}
    if ignored_re_reports:
        result["ignored_re_reports"] = ignored_re_reports
    return result


def _append_request_attempt(output_dir: Path, payload: dict[str, Any]) -> None:
    """Checkpoint request starts as well as completions for crash forensics."""

    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "request-attempts.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, sort_keys=True) + "\n")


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
        Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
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
        dynamo is not None and (dynamo_file is None or "NoopDynamo" in dynamo_type or "_NoopDynamo" in dynamo_type)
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
                "VOICEBOX_QWEN_DTYPE",
                "VOICEBOX_QWEN_CODE_PREDICTOR",
                "VOICEBOX_QWEN_TALKER_GRAPH_MAX_SEQUENCE",
                "VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES",
                "VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES",
                "HF_HUB_OFFLINE",
                "HF_HUB_CACHE",
            )
        },
        "git": _git_metadata(),
    }


class StageRecorder:
    """Collect nested wall/GPU timings, optionally synchronizing every boundary."""

    def __init__(self, *, synchronize_boundaries: bool = False) -> None:
        self.synchronize_boundaries = synchronize_boundaries
        self._restores: list[tuple[Any, str, Any]] = []
        self.reset()

    def reset(self) -> None:
        self._cpu_seconds: dict[str, list[float]] = defaultdict(list)
        self._events: dict[str, list[tuple[Any, Any]]] = defaultdict(list)
        self._calls: dict[str, int] = defaultdict(int)
        self.counts: dict[str, int] = {}
        self.boundary_synchronizations = 0

    def wrap(
        self,
        target: Any,
        attribute: str,
        label: str | Callable[[], str],
        result_callback: Callable[[Any], None] | None = None,
        *,
        record_gpu: bool = True,
    ) -> None:
        original = getattr(target, attribute)
        self._restores.append((target, attribute, original))

        @functools.wraps(original)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            resolved_label = label() if callable(label) else label
            self._calls[resolved_label] += 1
            start_event = end_event = None
            if self.synchronize_boundaries:
                _sync()
                self.boundary_synchronizations += int(torch.cuda.is_available())
            if record_gpu and torch.cuda.is_available():
                start_event = torch.cuda.Event(enable_timing=True)
                end_event = torch.cuda.Event(enable_timing=True)
                start_event.record()
            started = time.perf_counter()
            try:
                result = original(*args, **kwargs)
            finally:
                if self.synchronize_boundaries:
                    _sync()
                    self.boundary_synchronizations += int(torch.cuda.is_available())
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
            result[f"{label}_call_wall_median_ms"] = statistics.median(values) * 1000
            result[f"{label}_call_wall_q1_ms"] = _percentile(values, 0.25) * 1000
            result[f"{label}_call_wall_q3_ms"] = _percentile(values, 0.75) * 1000
        for label, events in self._events.items():
            elapsed_ms = [start.elapsed_time(end) for start, end in events]
            result[f"{label}_gpu_seconds"] = sum(elapsed_ms) / 1000
            result[f"{label}_gpu_median_ms"] = statistics.median(elapsed_ms)
            result[f"{label}_gpu_q1_ms"] = _percentile(elapsed_ms, 0.25)
            result[f"{label}_gpu_q3_ms"] = _percentile(elapsed_ms, 0.75)
        result.update(self.counts)
        result["instrumentation_mode"] = (
            "synchronized_wall_boundaries" if self.synchronize_boundaries else "deferred_gpu_events"
        )
        result["boundary_synchronizations"] = self.boundary_synchronizations
        return result

    def restore(self) -> None:
        for target, attribute, original in reversed(self._restores):
            setattr(target, attribute, original)
        self._restores.clear()


def _qwen_recorder(
    model: Any,
    *,
    synchronize_boundaries: bool = False,
    loop_diagnostics: bool = False,
) -> StageRecorder:
    recorder = StageRecorder(synchronize_boundaries=synchronize_boundaries)
    internal = model.model
    talker = internal.talker
    predictor = talker.code_predictor
    forward_index = {"value": 0}
    predictor_forward_index = {"value": 0}
    residual_codebooks = max(0, int(getattr(predictor.config, "num_code_groups", 0)) - 1)

    def talker_label() -> str:
        label = "talker_prefill_inclusive" if forward_index["value"] == 0 else "talker_decode_inclusive"
        forward_index["value"] += 1
        return label

    original_reset = recorder.reset

    def reset_with_forward_index() -> None:
        forward_index["value"] = 0
        predictor_forward_index["value"] = 0
        original_reset()
        if loop_diagnostics:
            recorder.counts["residual_codebooks"] = residual_codebooks

    recorder.reset = reset_with_forward_index  # type: ignore[method-assign]
    recorder.wrap(talker, "generate", "talker_ar_loop")
    recorder.wrap(talker, "forward", talker_label)
    recorder.wrap(predictor, "generate", "code_predictor")
    if loop_diagnostics:
        def predictor_layer_label() -> str:
            if residual_codebooks <= 0:
                return "code_predictor_layer_unknown"
            layer = predictor_forward_index["value"] % residual_codebooks
            predictor_forward_index["value"] += 1
            return f"code_predictor_layer_{layer + 1:02d}"

        recorder.wrap(predictor, "forward", predictor_layer_label)
        recorder.wrap(
            predictor,
            "_has_unfinished_sequences",
            "code_predictor_host_completion_poll",
            record_gpu=False,
        )
        recorder.wrap(
            talker,
            "_has_unfinished_sequences",
            "talker_host_completion_poll",
            record_gpu=False,
        )
    recorder.wrap(internal.speech_tokenizer, "encode", "voice_code_encode")
    recorder.wrap(internal.speech_tokenizer, "decode", "codec_decode")
    recorder.wrap(internal, "extract_speaker_embedding", "speaker_embedding")
    recorder.wrap(model, "_tokenize_texts", "text_tokenization")

    def capture_codes(result: Any) -> None:
        try:
            codes = result[0]
            recorder.counts["acoustic_frames"] = recorder.counts.get("acoustic_frames", 0) + int(
                sum(item.shape[0] for item in codes)
            )
        except (IndexError, TypeError, AttributeError):
            recorder.counts.setdefault("acoustic_frames", 0)

    recorder.wrap(internal, "generate", "qwen_core_generation", capture_codes)
    recorder.reset()
    return recorder


def _chatterbox_recorder(model: Any, *, synchronize_boundaries: bool = False) -> StageRecorder:
    recorder = StageRecorder(synchronize_boundaries=synchronize_boundaries)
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


def _numeric_field(record: dict[str, Any], path: tuple[str, ...]) -> float | None:
    value: Any = record
    for part in path:
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return float(value) if isinstance(value, int | float) else None


def _distribution(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    q1 = _percentile(values, 0.25)
    q3 = _percentile(values, 0.75)
    return {
        "median": statistics.median(values),
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
    }


def _qwen_loop_report(stages: dict[str, Any]) -> dict[str, Any]:
    """Summarize opt-in HIP-event and host-poll loop diagnostics.

    HIP event spans are timestamps on one stream. They are useful for comparing
    the event-covered device timeline with host call wall time, but they are not
    a kernel trace and can include idle gaps between queued kernels.
    """

    ar_wall = _numeric_field({"stages": stages}, ("stages", "talker_ar_loop_call_wall_seconds"))
    ar_gpu = _numeric_field({"stages": stages}, ("stages", "talker_ar_loop_gpu_seconds"))
    predictor_wall = _numeric_field(
        {"stages": stages},
        ("stages", "code_predictor_call_wall_seconds"),
    )
    predictor_gpu = _numeric_field({"stages": stages}, ("stages", "code_predictor_gpu_seconds"))
    generated_frames = int(stages.get("acoustic_frames", 0))
    predictor_calls = int(stages.get("code_predictor_calls", 0))
    residual_codebooks = int(stages.get("residual_codebooks", 0))

    codebooks: list[dict[str, Any]] = []
    residual_layer_gpu_seconds = 0.0
    talker_decode_gpu = float(stages.get("talker_decode_inclusive_gpu_seconds", 0.0))
    if generated_frames:
        codebooks.append(
            {
                "codebook": 0,
                "owner": "Talker first-codebook backbone excluding nested CodePredictor",
                "gpu_event_ms_per_generated_frame": max(0.0, talker_decode_gpu - (predictor_gpu or 0.0))
                * 1000
                / generated_frames,
            }
        )
    for layer in range(1, residual_codebooks + 1):
        prefix = f"code_predictor_layer_{layer:02d}"
        calls = int(stages.get(f"{prefix}_calls", 0))
        seconds = float(stages.get(f"{prefix}_gpu_seconds", 0.0))
        residual_layer_gpu_seconds += seconds
        codebooks.append(
            {
                "codebook": layer,
                "owner": "CodePredictor residual codebook",
                "calls": calls,
                "gpu_event_ms_per_call": seconds * 1000 / calls if calls else None,
                "gpu_event_median_ms": stages.get(f"{prefix}_gpu_median_ms"),
                "gpu_event_q1_ms": stages.get(f"{prefix}_gpu_q1_ms"),
                "gpu_event_q3_ms": stages.get(f"{prefix}_gpu_q3_ms"),
            }
        )

    return {
        "enabled": residual_codebooks > 0,
        "generated_acoustic_frames": generated_frames or None,
        "code_predictor_calls": predictor_calls,
        "architecture": (
            "One first codebook is sampled by Talker; CodePredictor serially samples "
            f"{residual_codebooks} residual codebooks in Python through Transformers GenerationMixin."
            if residual_codebooks
            else None
        ),
        "ar_loop": {
            "wall_seconds": ar_wall,
            "gpu_event_span_seconds": ar_gpu,
            "gpu_event_span_to_wall": ar_gpu / ar_wall if ar_gpu is not None and ar_wall else None,
            "wall_outside_event_span_seconds": (
                max(0.0, ar_wall - ar_gpu) if ar_gpu is not None and ar_wall else None
            ),
        },
        "code_predictor": {
            "wall_seconds": predictor_wall,
            "gpu_event_span_seconds": predictor_gpu,
            "gpu_event_span_to_wall": (
                predictor_gpu / predictor_wall if predictor_gpu is not None and predictor_wall else None
            ),
            "wall_outside_event_span_seconds": (
                max(0.0, predictor_wall - predictor_gpu)
                if predictor_gpu is not None and predictor_wall
                else None
            ),
            "wall_ms_per_call": predictor_wall * 1000 / predictor_calls if predictor_wall and predictor_calls else None,
            "gpu_event_ms_per_call": predictor_gpu * 1000 / predictor_calls if predictor_gpu and predictor_calls else None,
            "summed_residual_layer_gpu_event_seconds": residual_layer_gpu_seconds,
            "residual_layer_event_coverage_fraction": (
                residual_layer_gpu_seconds / predictor_wall if predictor_wall else None
            ),
            "wall_outside_residual_layer_events_seconds": (
                max(0.0, predictor_wall - residual_layer_gpu_seconds) if predictor_wall else None
            ),
            "wall_outside_residual_layer_events_ms_per_call": (
                max(0.0, predictor_wall - residual_layer_gpu_seconds) * 1000 / predictor_calls
                if predictor_wall and predictor_calls
                else None
            ),
        },
        "host_completion_polls": {
            "talker": int(stages.get("talker_host_completion_poll_calls", 0)),
            "code_predictor": int(stages.get("code_predictor_host_completion_poll_calls", 0)),
            "reason": (
                "Transformers checks a device-resident unfinished-sequence scalar at loop boundaries; "
                "these opt-in wrappers count the Python completion-poll calls."
            ),
        },
        "codebook_timings": codebooks,
        "kernel_launches": None,
        "kernel_launch_reason": (
            "HIP event pairs expose elapsed device-stream spans, not exact kernel counts. "
            "PyTorch profiler exposes no GPU activities on this native Windows HIP stack."
        ),
        "method_limitations": (
            "A HIP event span can include device idle time between kernels. The wall-minus-event gap is host time "
            "outside the event-covered stream interval, not a pure kernel-launch-overhead measurement."
        ),
    }


def _top_contributors(records: list[dict[str, Any]], engine: str) -> list[dict[str, float]]:
    candidates: dict[str, float] = {}
    if engine == "qwen":
        core = _median_field(records, ("stages", "qwen_core_generation_gpu_seconds"))
        talker_prefill = _median_field(records, ("stages", "talker_prefill_inclusive_gpu_seconds"))
        talker_decode = _median_field(records, ("stages", "talker_decode_inclusive_gpu_seconds"))
        talker_loop = _median_field(records, ("stages", "talker_ar_loop_gpu_seconds"))
        predictor = _median_field(records, ("stages", "code_predictor_gpu_seconds"))
        codec = _median_field(records, ("stages", "codec_decode_gpu_seconds"))
        talker_total = (
            (talker_prefill or 0.0) + talker_decode
            if talker_decode is not None
            else (talker_loop or talker_prefill or 0.0)
        )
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


def _raw_stage_seconds(stages: dict[str, Any], label: str) -> float | None:
    mode = stages.get("instrumentation_mode")
    suffix = "call_wall_seconds" if mode == "synchronized_wall_boundaries" else "gpu_seconds"
    value = stages.get(f"{label}_{suffix}")
    return float(value) if isinstance(value, int | float) else None


def _pipeline_stage(
    seconds: float | None,
    *,
    total_seconds: float,
    audio_seconds: float,
    reason: str | None = None,
    request_scoped: bool = True,
) -> dict[str, Any]:
    return {
        "seconds": seconds,
        "share_of_request_total": (
            seconds / total_seconds if seconds is not None and total_seconds and request_scoped else None
        ),
        "rtf": seconds / audio_seconds if seconds is not None and audio_seconds else None,
        "ttfb_seconds": None,
        "ttfb_reason": "The current engines return a completed waveform, not the first streamed byte.",
        "scope": "request" if request_scoped else "process",
        "reason": reason,
    }


def _pipeline_stages(
    *,
    engine: str,
    stages: dict[str, Any],
    total_seconds: float,
    audio_seconds: float,
    reference_seconds: float,
    cold_start_seconds: float,
) -> dict[str, dict[str, Any]]:
    text_seconds = _raw_stage_seconds(stages, "text_tokenization")
    if engine == "qwen":
        reference_stage_seconds = reference_seconds
        prefill_seconds = _raw_stage_seconds(stages, "talker_prefill_inclusive")
        decode_seconds = _raw_stage_seconds(stages, "talker_decode_inclusive")
        if decode_seconds is None:
            talker_loop_seconds = _raw_stage_seconds(stages, "talker_ar_loop")
            if talker_loop_seconds is not None:
                decode_seconds = max(0.0, talker_loop_seconds - (prefill_seconds or 0.0))
        waveform_seconds = _raw_stage_seconds(stages, "codec_decode")
        text_reason = None if text_seconds is not None else "Qwen tokenizer hook did not fire."
        prefill_reason = None if prefill_seconds is not None else "Qwen prefill hook did not fire."
    else:
        repeated_conditioning = _raw_stage_seconds(stages, "voice_conditioning") or 0.0
        reference_stage_seconds = reference_seconds + repeated_conditioning
        prefill_seconds = None
        decode_seconds = _raw_stage_seconds(stages, "t3_autoregressive")
        waveform_seconds = _raw_stage_seconds(stages, "s3gen_decode")
        text_reason = "Chatterbox does not expose tokenization as a separable public stage."
        prefill_reason = "Chatterbox T3 exposes prefill and decode through one inference_turbo call."

    partitioned = sum(
        value
        for value in (
            text_seconds,
            reference_stage_seconds,
            prefill_seconds,
            decode_seconds,
            waveform_seconds,
        )
        if value is not None
    )
    framework_seconds = max(0.0, total_seconds - partitioned)
    return {
        "a_cold_start_rocm_warmup": _pipeline_stage(
            cold_start_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
            reason="Process-scoped model load plus the first full warmup; excluded from request shares.",
            request_scoped=False,
        ),
        "b_text_prep_tokenization": _pipeline_stage(
            text_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
            reason=text_reason,
        ),
        "c_reference_decode_codec_encode": _pipeline_stage(
            reference_stage_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
        ),
        "d_ar_backbone_prefill": _pipeline_stage(
            prefill_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
            reason=prefill_reason,
        ),
        "e_ar_backbone_decode_including_mtp": _pipeline_stage(
            decode_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
            reason=(None if decode_seconds is not None else "Autoregressive decode hook did not expose a duration."),
        ),
        "f_waveform_reconstruction": _pipeline_stage(
            waveform_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
            reason=(
                None if waveform_seconds is not None else "Waveform reconstruction hook did not expose a duration."
            ),
        ),
        "g_postprocess_io_framework": _pipeline_stage(
            framework_seconds,
            total_seconds=total_seconds,
            audio_seconds=audio_seconds,
            reason="Residual wall time after non-overlapping observable request stages.",
        ),
    }


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        bucket = record["input"].get("production_bucket") or record["input"]["text_id"]
        groups[
            (
                record["configuration"]["engine"],
                record["configuration"].get("tokenizer_variant", "unknown"),
                bucket,
            )
        ].append(record)

    summaries = []
    for (engine, tokenizer_variant, bucket), group in groups.items():
        wall = [float(record["timings"]["total_seconds"]) for record in group]
        rtfs = [float(record["performance"]["rtf"]) for record in group]
        frames = [
            value
            for record in group
            if (value := _numeric_field(record, ("performance", "acoustic_frames"))) is not None
        ]
        milliseconds_per_frame = [
            value
            for record in group
            if (value := _numeric_field(record, ("performance", "milliseconds_per_acoustic_frame"))) is not None
        ]
        median_wall = statistics.median(wall)
        deviations = [abs(value - median_wall) / median_wall for value in wall] if median_wall else []
        stage_medians: dict[str, dict[str, Any]] = {}
        stage_names = group[0].get("pipeline_stages", {})
        for stage_name in stage_names:
            stage_medians[stage_name] = {
                field: _median_field(group, ("pipeline_stages", stage_name, field))
                for field in ("seconds", "share_of_request_total", "rtf", "ttfb_seconds")
            }
        loop_diagnostic_distributions = {
            name: _distribution(
                [
                    value
                    for record in group
                    if (
                        value := _numeric_field(
                            record,
                            ("qwen_loop_diagnostics", section, field),
                        )
                    )
                    is not None
                ]
            )
            for name, section, field in (
                ("ar_gpu_event_span_to_wall", "ar_loop", "gpu_event_span_to_wall"),
                (
                    "code_predictor_outer_gpu_event_span_to_wall",
                    "code_predictor",
                    "gpu_event_span_to_wall",
                ),
                (
                    "code_predictor_residual_layer_event_coverage",
                    "code_predictor",
                    "residual_layer_event_coverage_fraction",
                ),
                (
                    "code_predictor_wall_outside_layer_events_ms_per_call",
                    "code_predictor",
                    "wall_outside_residual_layer_events_ms_per_call",
                ),
            )
        }
        summaries.append(
            {
                "engine": engine,
                "tokenizer_variant": tokenizer_variant,
                "bucket": bucket,
                "text_ids": sorted({record["input"]["text_id"] for record in group}),
                "voice_ids": sorted({record["input"]["voice_id"] for record in group}),
                "runs": len(group),
                "comparison_contract_met": (
                    len(group) >= 10
                    and len(frames) == len(group)
                    and len(milliseconds_per_frame) == len(group)
                ),
                "primary_metric": "inference milliseconds per generated acoustic frame",
                "milliseconds_per_acoustic_frame": _distribution(milliseconds_per_frame),
                "acoustic_frames": _distribution(frames),
                "wall_median_seconds": median_wall,
                "wall_iqr_seconds": _distribution(wall)["iqr"],
                "wall_p90_seconds": _percentile(wall, 0.9),
                "wall_worst_seconds": max(wall),
                "rtf_median": statistics.median(rtfs),
                "rtf_p90": _percentile(rtfs, 0.9),
                "rtf_worst": max(rtfs),
                "max_relative_deviation_from_wall_median": max(deviations, default=0.0),
                "stability_evaluable": len(group) >= 10,
                "stable_within_10_percent": len(group) >= 10 and max(deviations, default=0.0) <= 0.1,
                "top_contributors": _top_contributors(group, engine),
                "stage_medians": stage_medians,
                "qwen_loop_diagnostics": loop_diagnostic_distributions,
            }
        )
    return {
        "schema_version": 3,
        "measurement_contract": {
            "primary_metric": "inference milliseconds per generated acoustic frame",
            "minimum_observations_per_compared_bucket": 10,
            "required_summary": "median, Q1, Q3, and IQR",
            "wall_clock_and_rtf": "secondary",
        },
        "groups": summaries,
    }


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
        "tokenizer_variant",
        "workload",
        "voice_id",
        "text_id",
        "text_class",
        "production_bucket",
        "text_chars",
        "language",
        "run",
        "seed",
        "request_started_at",
        "request_ended_at",
        "device_event_check_completed",
        "device_event_count",
        "audio_seconds",
        "acoustic_frames",
        "milliseconds_per_acoustic_frame",
        "total_seconds",
        "rtf",
        "peak_vram_mb",
        "code_predictor_fallbacks_this_run",
        "code_predictor_last_fallback_reason",
        "quality_status",
        *(f"{stage}_seconds" for stage in PIPELINE_STAGE_NAMES),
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
                    "tokenizer_variant": record["configuration"].get("tokenizer_variant"),
                    "workload": record["configuration"].get("workload"),
                    "voice_id": record["input"]["voice_id"],
                    "text_id": record["input"]["text_id"],
                    "text_class": record["input"]["text_class"],
                    "production_bucket": record["input"].get("production_bucket"),
                    "text_chars": record["input"].get("text_chars"),
                    "language": record["input"]["language"],
                    "run": record["run"],
                    "seed": record["configuration"]["seed"],
                    "request_started_at": record.get("request_window", {}).get("started_at"),
                    "request_ended_at": record.get("request_window", {}).get("ended_at"),
                    "device_event_check_completed": record.get("device_event_check", {}).get(
                        "checked"
                    ),
                    "device_event_count": len(
                        record.get("device_event_check", {}).get("events", [])
                    ),
                    "audio_seconds": record["performance"]["audio_seconds"],
                    "acoustic_frames": record["performance"]["acoustic_frames"],
                    "milliseconds_per_acoustic_frame": record["performance"][
                        "milliseconds_per_acoustic_frame"
                    ],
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
                    **{
                        f"{stage}_seconds": record.get("pipeline_stages", {}).get(stage, {}).get("seconds")
                        for stage in PIPELINE_STAGE_NAMES
                    },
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
        (
            "- Windows device-event checks: "
            f"{sum(bool(record.get('device_event_check', {}).get('checked')) for record in records)}/"
            f"{len(records)} requests checked; "
            f"{sum(len(record.get('device_event_check', {}).get('events', [])) for record in records)} "
            "overlapping events"
        ),
        "",
        "Primary metric: inference milliseconds per generated acoustic frame. Wall time and RTF are secondary.",
        "",
        "| Engine | Tokenizer | Bucket/input | Runs | Median ms/frame | IQR | Median frames | Frame IQR | Median wall | Median RTF | Contract |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for group in summary["groups"]:
        lines.append(
            f"| {group['engine']} | {group['tokenizer_variant']} | {group['bucket']} | {group['runs']} | "
            f"{group['milliseconds_per_acoustic_frame']['median']:.3f} | "
            f"{group['milliseconds_per_acoustic_frame']['iqr']:.3f} | "
            f"{group['acoustic_frames']['median']:.1f} | {group['acoustic_frames']['iqr']:.1f} | "
            f"{group['wall_median_seconds']:.3f}s | {group['rtf_median']:.3f} | "
            f"{'yes' if group['comparison_contract_met'] else 'no'} |"
        )
        lines.extend(["", f"Top contributors for `{group['bucket']}`:"])
        for contributor in group["top_contributors"]:
            lines.append(f"- {contributor['stage']}: {contributor['median_seconds']:.3f}s median")
        lines.extend(
            [
                "",
                "| Required pipeline stage | Median wall | Share | RTF | TTFB |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for stage, metrics in group["stage_medians"].items():
            seconds = metrics["seconds"]
            share = metrics["share_of_request_total"]
            stage_rtf = metrics["rtf"]
            ttfb = metrics["ttfb_seconds"]
            lines.append(
                " | ".join(
                    (
                        f"| {stage}",
                        f"{seconds:.3f}s" if seconds is not None else "n/a",
                        f"{share:.1%}" if share is not None else "n/a",
                        f"{stage_rtf:.3f}" if stage_rtf is not None else "n/a",
                        f"{ttfb:.3f}s |" if ttfb is not None else "unavailable |",
                    )
                )
            )
        lines.append("")
    (output_dir / "summary.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _write_record_checkpoint(output_dir: Path, records: list[dict[str, Any]]) -> None:
    """Persist completed requests so a later runaway/timeout cannot erase them."""

    output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = output_dir / "records.jsonl"
    with checkpoint.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _load_corpus(path: Path, selected_ids: list[str]) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    texts = payload.get("texts", [])
    by_id = {item["id"]: item for item in texts}
    missing = [text_id for text_id in selected_ids if text_id not in by_id]
    if missing:
        raise ValueError(f"Unknown text IDs: {', '.join(missing)}")
    return [by_id[text_id] for text_id in selected_ids]


def _load_production_corpus(
    path: Path,
    selected_ids: list[str],
    selected_buckets: list[str] | None = None,
) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    candidates = [item for item in payload.get("texts", []) if item.get("production_bucket")]
    if selected_ids:
        selected = set(selected_ids)
        candidates = [item for item in candidates if item["id"] in selected]
        missing = selected - {item["id"] for item in candidates}
        if missing:
            raise ValueError(f"Unknown production text IDs: {', '.join(sorted(missing))}")
    required_buckets = tuple(selected_buckets or PRODUCTION_BUCKETS)
    candidates = [item for item in candidates if item.get("production_bucket") in required_buckets]

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in candidates:
        chars = len(item["text"])
        bucket = item["production_bucket"]
        valid = (
            (bucket == "100-400" and 100 <= chars < 400)
            or (bucket == "400-900" and 400 <= chars < 900)
            or (bucket == "900-1500" and 900 <= chars <= 1500)
        )
        if bucket not in PRODUCTION_BUCKETS or not valid:
            raise ValueError(f"Production text {item['id']} has invalid bucket {bucket!r} for {chars} chars")
        grouped[bucket].append(item)
    missing_buckets = [bucket for bucket in required_buckets if not grouped[bucket]]
    if missing_buckets:
        raise ValueError(f"Production corpus has no inputs for: {', '.join(missing_buckets)}")

    ordered: list[dict[str, Any]] = []
    for index in range(max(len(items) for items in grouped.values())):
        for bucket in required_buckets:
            if index < len(grouped[bucket]):
                ordered.append(grouped[bucket][index])
    return ordered


def _load_reference_manifest(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    references = []
    for voice in payload.get("voices", []):
        audio_path = (path.parent / voice["audio"]).resolve()
        transcript_path = (path.parent / voice["transcript"]).resolve()
        if audio_path.suffix.lower() != ".mp3" or not audio_path.is_file():
            raise ValueError(f"Reference {voice.get('id')} must point to a readable MP3 file")
        if not transcript_path.is_file():
            raise ValueError(f"Reference {voice.get('id')} has no readable transcript file")
        transcript = transcript_path.read_text(encoding="utf-8").strip()
        if not transcript:
            raise ValueError(f"Reference {voice.get('id')} has an empty transcript")
        references.append(
            {
                **voice,
                "audio_path": audio_path,
                "transcript_path": transcript_path,
                "reference_text": transcript,
            }
        )
    if len(references) < 2:
        raise ValueError("Production workload requires at least two MP3+transcript references")
    durations = {float(reference.get("duration_seconds", 0.0)) for reference in references}
    if len(durations) < 2:
        raise ValueError("Production references must contain varying recorded durations")
    return references


def _reference_text(args: argparse.Namespace) -> str:
    if args.reference_text_file:
        return args.reference_text_file.read_text(encoding="utf-8").strip()
    return (args.reference_text or "").strip()


def _single_reference(args: argparse.Namespace) -> dict[str, Any]:
    if args.reference_audio is None or not args.reference_audio.is_file():
        raise ValueError("--reference-audio must point to a readable local file")
    return {
        "id": args.voice_id,
        "audio_path": args.reference_audio.resolve(),
        "reference_text": _reference_text(args),
        "transcript_provenance": args.reference_text_provenance,
        "duration_seconds": None,
        "sample_rate": None,
        "quality_class": None,
    }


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
        recorder = _qwen_recorder(
            adapter.model,
            synchronize_boundaries=args.stage_timing == "synchronized",
            loop_diagnostics=getattr(args, "qwen_loop_diagnostics", False),
        )
    else:
        from backend.backends.chatterbox_turbo_backend import ChatterboxTurboTTSBackend

        adapter = ChatterboxTurboTTSBackend()
        await adapter.load_model()
        recorder = _chatterbox_recorder(
            adapter.model,
            synchronize_boundaries=args.stage_timing == "synchronized",
        )
    _sync()
    return adapter, adapter.model, recorder, time.perf_counter() - started


async def _prepare_voice(
    args: argparse.Namespace,
    adapter: Any,
    recorder: StageRecorder,
    reference: dict[str, Any],
) -> tuple[Any, float, dict[str, Any]]:
    recorder.reset()
    _sync()
    started = time.perf_counter()
    reference_audio = reference["audio_path"]
    reference_text = reference["reference_text"]
    if args.engine == "qwen":
        if args.voice_mode == "xvector":
            prompt = await asyncio.to_thread(
                adapter.model.create_voice_clone_prompt,
                ref_audio=str(reference_audio),
                ref_text=None,
                x_vector_only_mode=True,
            )
        else:
            prompt, _was_cached = await adapter.create_voice_prompt(
                str(reference_audio),
                reference_text,
                use_cache=args.reference_cache == "reuse",
            )
    else:
        prompt = {"ref_audio": str(reference_audio), "ref_text": reference_text}
        if args.conditioning_mode == "prepared":
            await asyncio.to_thread(adapter.model.prepare_conditionals, str(reference_audio))
            prompt["ref_audio"] = None
    _sync()
    elapsed = time.perf_counter() - started
    return prompt, elapsed, recorder.snapshot()


async def _generate(
    adapter: Any,
    args: argparse.Namespace,
    text: dict[str, Any],
    prompt: Any,
    *,
    seed: int | None = None,
) -> tuple[np.ndarray, int]:
    chunk_mode = getattr(args, "chunk_mode", "single")
    if chunk_mode == "serial":
        from backend.utils.chunked_tts import generate_chunked

        return await generate_chunked(
            adapter,
            text["text"],
            prompt,
            language=text["language"],
            seed=args.seed if seed is None else seed,
            max_chunk_chars=args.max_chunk_chars,
            crossfade_ms=args.crossfade_ms,
        )
    if chunk_mode == "batch":
        if args.engine != "qwen":
            raise ValueError("Batched chunk generation is currently diagnostic-only for Qwen")
        from backend.backends import LANGUAGE_CODE_TO_NAME
        from backend.backends.base import manual_seed
        from backend.backends.qwen_optimizations import execute_with_qwen_code_predictor_fallback
        from backend.utils.chunked_tts import concatenate_audio_chunks, split_text_into_chunks

        chunks = split_text_into_chunks(text["text"], args.max_chunk_chars)
        if len(chunks) <= 1:
            return await adapter.generate(
                text["text"],
                prompt,
                language=text["language"],
                seed=args.seed if seed is None else seed,
            )

        def _generate_batch_sync() -> tuple[np.ndarray, int]:
            effective_seed = args.seed if seed is None else seed
            manual_seed(effective_seed, adapter.device)

            def _request() -> Any:
                return adapter.model.generate_voice_clone(
                    text=chunks,
                    voice_clone_prompt=prompt,
                    language=[LANGUAGE_CODE_TO_NAME.get(text["language"], "auto")] * len(chunks),
                )

            wavs, sample_rate = execute_with_qwen_code_predictor_fallback(
                adapter.model,
                adapter.device,
                _request,
            )
            return (
                concatenate_audio_chunks(
                    [np.asarray(wav, dtype=np.float32) for wav in wavs],
                    sample_rate,
                    crossfade_ms=args.crossfade_ms,
                ),
                sample_rate,
            )

        return await asyncio.to_thread(_generate_batch_sync)
    return await adapter.generate(
        text["text"],
        prompt,
        language=text["language"],
        seed=args.seed if seed is None else seed,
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

    if args.workload == "production":
        if args.reference_manifest is None:
            raise ValueError("Production workload requires --reference-manifest")
        references = _load_reference_manifest(args.reference_manifest)
        corpus = _load_production_corpus(
            args.corpus,
            args.text_id,
            args.production_bucket,
        )
    else:
        references = [_single_reference(args)]
        corpus = _load_corpus(args.corpus, args.text_id)
    if (
        args.engine == "qwen"
        and args.voice_mode == "icl"
        and any(not reference["reference_text"] for reference in references)
    ):
        raise ValueError("Qwen ICL requires a transcript for every reference")
    if args.comparison_run:
        if args.workload == "production":
            planned = [corpus[index % len(corpus)]["production_bucket"] for index in range(args.runs)]
            counts = {bucket: planned.count(bucket) for bucket in sorted(set(planned))}
            underpowered = {bucket: count for bucket, count in counts.items() if count < 10}
            if underpowered:
                rendered = ", ".join(f"{bucket}={count}" for bucket, count in underpowered.items())
                raise ValueError(
                    "Comparison runs require at least 10 observations per selected production bucket; "
                    f"planned counts: {rendered}"
                )
        elif args.runs < 10:
            raise ValueError("Comparison runs require --runs >= 10 for every selected stable input")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = args.output_dir or (DEFAULT_RESULTS_ROOT / f"{stamp}-{args.label}")
    audio_dir = output_dir / "audio"
    if args.save_audio:
        audio_dir.mkdir(parents=True, exist_ok=True)
    adapter = model = recorder = None
    records: list[dict[str, Any]] = []
    profile_sample = None
    stable_prompt = None
    initial_conditioning_seconds = 0.0
    initial_conditioning_stages: dict[str, Any] = {}
    first_warmup_seconds = 0.0
    try:
        adapter, model, recorder, model_load_seconds = await _load_adapter(args)
        from backend.backends.qwen_optimizations import (
            qwen_code_predictor_runtime_status,
        )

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
            "tokenizer_variant": "12hz" if args.engine == "qwen" else "not-applicable",
            "stage_timing": args.stage_timing,
            "workload": args.workload,
            "comparison_run": args.comparison_run,
            "qwen_loop_diagnostics": args.qwen_loop_diagnostics,
            "chunk_mode": args.chunk_mode,
            "max_chunk_chars": args.max_chunk_chars,
            "crossfade_ms": args.crossfade_ms,
        }

        if args.workload == "stable":
            stable_prompt, initial_conditioning_seconds, initial_conditioning_stages = await _prepare_voice(
                args, adapter, recorder, references[0]
            )

        for warmup_index in range(args.warmup_runs):
            text = corpus[warmup_index % len(corpus)]
            reference = references[warmup_index % len(references)]
            _sync()
            warmup_started = time.perf_counter()
            if args.workload == "production":
                prompt, _, _ = await _prepare_voice(args, adapter, recorder, reference)
            else:
                prompt = stable_prompt
            recorder.reset()
            await _generate(
                adapter,
                args,
                text,
                prompt,
                seed=args.seed + warmup_index if args.vary_seed else args.seed,
            )
            _sync()
            warmup_seconds = time.perf_counter() - warmup_started
            if warmup_index == 0:
                first_warmup_seconds = warmup_seconds
            print(
                f"warmup {warmup_index + 1}/{args.warmup_runs} "
                f"engine={args.engine} text={text['id']} voice={reference['id']}",
                flush=True,
            )

        cold_start_seconds = model_load_seconds + initial_conditioning_seconds + first_warmup_seconds
        request_plan: list[tuple[int, dict[str, Any], dict[str, Any]]] = []
        if args.workload == "production":
            for run_index in range(args.runs):
                request_plan.append(
                    (run_index, corpus[run_index % len(corpus)], references[run_index % len(references)])
                )
        else:
            for text in corpus:
                for run_index in range(args.runs):
                    request_plan.append((run_index, text, references[0]))

        for request_index, (run_index, text, reference) in enumerate(request_plan):
            request_started_at = datetime.now().astimezone()
            attempt_identity = {
                "request": request_index + 1,
                "run": run_index + 1,
                "voice_id": reference["id"],
                "text_id": text["id"],
                "seed": args.seed + request_index if args.vary_seed else args.seed,
            }
            _append_request_attempt(
                output_dir,
                {
                    "event": "started",
                    "timestamp": request_started_at.isoformat(),
                    **attempt_identity,
                },
            )
            reference_seconds = 0.0
            conditioning_stages: dict[str, Any] = {}
            prompt = stable_prompt
            recorder.reset()
            predictor_runtime_before = qwen_code_predictor_runtime_status(model)
            if torch.cuda.is_available():
                torch.cuda.reset_peak_memory_stats()
            memory_before = _memory_snapshot()
            _sync()
            total_started = time.perf_counter()
            if args.workload == "production":
                prompt, reference_seconds, conditioning_stages = await _prepare_voice(
                    args,
                    adapter,
                    recorder,
                    reference,
                )
                recorder.reset()
            effective_seed = args.seed + request_index if args.vary_seed else args.seed
            _sync()
            inference_started = time.perf_counter()
            audio, sample_rate = await _generate(
                adapter,
                args,
                text,
                prompt,
                seed=effective_seed,
            )
            _sync()
            inference_seconds = time.perf_counter() - inference_started
            stages = recorder.snapshot()

            from backend.services.tts import audio_to_wav_bytes
            from backend.utils.audio import normalize_audio

            _sync()
            postprocess_started = time.perf_counter()
            processed_audio = normalize_audio(np.asarray(audio))
            _sync()
            postprocess_seconds = time.perf_counter() - postprocess_started
            _sync()
            encoding_started = time.perf_counter()
            wav_bytes = audio_to_wav_bytes(processed_audio, sample_rate)
            _sync()
            encoding_seconds = time.perf_counter() - encoding_started
            _sync()
            total_seconds = time.perf_counter() - total_started
            memory_after = _memory_snapshot()
            audio_file = None
            audio_sha256 = None
            if args.save_audio:
                audio_file = Path("audio") / (f"{request_index + 1:03d}-{reference['id']}-{text['id']}.wav")
                (output_dir / audio_file).write_bytes(wav_bytes)
                audio_sha256 = hashlib.sha256(wav_bytes).hexdigest()

            audio_seconds = len(processed_audio) / sample_rate
            acoustic_frames = int(stages.get("acoustic_frames", 0))
            if args.chunk_mode == "single":
                chunk_count = 1
            else:
                from backend.utils.chunked_tts import split_text_into_chunks

                chunk_count = len(split_text_into_chunks(text["text"], args.max_chunk_chars))
            quality = _audio_quality(processed_audio, sample_rate)
            predictor_runtime_after = qwen_code_predictor_runtime_status(model)
            reference_hash = reference.get("sha256") or hashlib.sha256(reference["audio_path"].read_bytes()).hexdigest()
            request_ended_at = datetime.now().astimezone()
            device_event_check = _windows_device_events(request_started_at, request_ended_at)
            pipeline_stages = _pipeline_stages(
                engine=args.engine,
                stages=stages,
                total_seconds=total_seconds,
                audio_seconds=audio_seconds,
                reference_seconds=reference_seconds,
                cold_start_seconds=cold_start_seconds,
            )
            record = {
                "schema_version": 3,
                "timestamp": request_ended_at.isoformat(),
                "request_window": {
                    "started_at": request_started_at.isoformat(),
                    "ended_at": request_ended_at.isoformat(),
                },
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
                    "graph": runtime["engine"]["code_predictor"] in {"graph", "full-graph"},
                    "voice_mode": args.voice_mode if args.engine == "qwen" else args.conditioning_mode,
                    "tokenizer_variant": runtime["engine"]["tokenizer_variant"],
                    "workload": args.workload,
                    "stage_timing": args.stage_timing,
                    "reference_cache": args.reference_cache,
                    "comparison_run": args.comparison_run,
                    "qwen_loop_diagnostics": args.qwen_loop_diagnostics,
                    "chunk_mode": args.chunk_mode,
                    "max_chunk_chars": args.max_chunk_chars,
                    "crossfade_ms": args.crossfade_ms,
                    "seed": effective_seed,
                },
                "input": {
                    "voice_id": reference["id"],
                    "reference_file": reference["audio_path"].name,
                    "reference_sha256": reference_hash,
                    "reference_text_provenance": reference.get("transcript_provenance"),
                    "reference_duration_seconds": reference.get("duration_seconds"),
                    "reference_sample_rate": reference.get("sample_rate"),
                    "reference_quality_class": reference.get("quality_class"),
                    "text_id": text["id"],
                    "text_class": text["class"],
                    "production_bucket": text.get("production_bucket"),
                    "language": text["language"],
                    "text_chars": len(text["text"]),
                    "text_words": len(text["text"].split()),
                    "chunks": chunk_count,
                },
                "timings": {
                    "model_load_seconds": model_load_seconds,
                    "cold_start_rocm_warmup_seconds": cold_start_seconds,
                    "initial_voice_conditioning_seconds": initial_conditioning_seconds,
                    "reference_conditioning_seconds": reference_seconds,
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
                    "milliseconds_per_acoustic_frame": (
                        inference_seconds * 1000 / acoustic_frames if acoustic_frames else None
                    ),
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
                        predictor_runtime_after["fallback_count"] - predictor_runtime_before["fallback_count"]
                    ),
                    "talker_fallbacks_this_run": (
                        predictor_runtime_after["talker_graph_fallback_count"]
                        - predictor_runtime_before["talker_graph_fallback_count"]
                    ),
                },
                "device_event_check": device_event_check,
                "stages": stages,
                "qwen_loop_diagnostics": (
                    _qwen_loop_report(stages)
                    if args.engine == "qwen" and args.qwen_loop_diagnostics
                    else {"enabled": False}
                ),
                "conditioning_stages": conditioning_stages,
                "initial_conditioning_stages": initial_conditioning_stages,
                "pipeline_stages": pipeline_stages,
                "profiler": {
                    "kernel_launches": None,
                    "explicit_synchronizations": None,
                    "reason": "No low-overhead cross-platform kernel profiler was enabled for measured runs.",
                    "benchmark_boundary_synchronizations": 10 if torch.cuda.is_available() else 0,
                    "instrumented_stage_boundary_synchronizations": int(stages.get("boundary_synchronizations", 0))
                    + int(conditioning_stages.get("boundary_synchronizations", 0)),
                },
                "metric_limitations": {
                    "time_to_first_audio_seconds": (
                        "The existing engine returns complete audio; completed_response_proxy_seconds is not real TTFA."
                    ),
                    "transfer_to_cpu_seconds": (
                        "The upstream codec/model method performs device-to-host conversion internally."
                    ),
                    "nested_stage_timing": (
                        "Talker decode includes the nested MTP/CodePredictor work and must not be summed with it."
                    ),
                    "stage_instrumentation_overhead": (
                        "Synchronized mode deliberately blocks at every observable stage boundary; "
                        "use deferred mode only for throughput comparisons."
                        if args.stage_timing == "synchronized"
                        else "Deferred GPU events minimize perturbation but are not synchronized wall timestamps."
                    ),
                },
                "quality": quality,
                "artifacts": {
                    "audio_file": audio_file.as_posix() if audio_file is not None else None,
                    "audio_sha256": audio_sha256,
                },
            }
            records.append(record)
            _write_record_checkpoint(output_dir, records)
            _append_request_attempt(
                output_dir,
                {
                    "event": "completed",
                    "timestamp": request_ended_at.isoformat(),
                    "device_event_count": len(device_event_check["events"]),
                    "device_event_check_completed": device_event_check["checked"],
                    **attempt_identity,
                },
            )
            print(
                f"run {request_index + 1}/{len(request_plan)} engine={args.engine} "
                f"voice={reference['id']} text={text['id']} "
                f"frames={acoustic_frames} ms/frame="
                f"{record['performance']['milliseconds_per_acoustic_frame']:.3f} "
                f"wall={total_seconds:.3f}s audio={audio_seconds:.3f}s "
                f"RTF={record['performance']['rtf']:.3f}",
                flush=True,
            )
            if device_event_check["events"]:
                print(
                    f"WARNING: request {request_index + 1} overlapped "
                    f"{len(device_event_check['events'])} Windows device event(s).",
                    flush=True,
                )
        if args.profile_kernels:
            recorder.reset()
            profile_sample = await _profile_sample(
                adapter,
                args,
                corpus[0],
                stable_prompt or (await _prepare_voice(args, adapter, recorder, references[0]))[0],
            )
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
    parser.add_argument(
        "--workload",
        choices=("stable", "production"),
        default="stable",
        help="Stable repeats one shape; production rotates texts, seeds, and MP3+transcript references.",
    )
    parser.add_argument(
        "--production-bucket",
        action="append",
        choices=PRODUCTION_BUCKETS,
        default=[],
        help="Restrict production measurement to one or more exact buckets.",
    )
    parser.add_argument("--reference-audio", type=Path)
    parser.add_argument("--reference-manifest", type=Path)
    text_group = parser.add_mutually_exclusive_group()
    text_group.add_argument("--reference-text")
    text_group.add_argument("--reference-text-file", type=Path)
    parser.add_argument("--reference-text-provenance", default="user-verified")
    parser.add_argument("--voice-id", default="local-reference")
    parser.add_argument("--reference-cache", choices=("cold", "reuse"), default="cold")
    parser.add_argument("--voice-mode", choices=("icl", "xvector"), default="icl")
    parser.add_argument("--conditioning-mode", choices=("repeated", "prepared"), default="repeated")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--text-id", action="append", default=[])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--vary-seed", action="store_true")
    parser.add_argument("--warmup-runs", type=int, default=3)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument(
        "--comparison-run",
        action="store_true",
        help="Enforce at least ten measured observations in every compared bucket/input.",
    )
    parser.add_argument("--label", default="phase0")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--model-cache", type=Path, default=REPO_ROOT / "data" / "models")
    parser.add_argument("--online", action="store_true", help="Allow model downloads and metadata requests.")
    parser.add_argument("--attention", choices=("auto", "sdpa", "eager", "flash_attention_2"), default="auto")
    parser.add_argument("--dtype", choices=("auto", "bf16", "fp16"), default="auto")
    parser.add_argument(
        "--stage-timing",
        choices=("synchronized", "deferred"),
        default="synchronized",
        help="Synchronized blocks the device at every observable timestamp; deferred is throughput-only.",
    )
    parser.add_argument(
        "--code-predictor",
        choices=("upstream", "fast", "graph", "full-graph"),
        default="upstream",
        help=(
            "Qwen decode implementation: graph captures CodePredictor only; "
            "full-graph also captures scalar Talker decode."
        ),
    )
    parser.add_argument(
        "--qwen-loop-diagnostics",
        action="store_true",
        help=(
            "Add per-residual-codebook HIP events and host completion-poll hooks. "
            "This is diagnostic instrumentation and must not be compared with ordinary throughput runs."
        ),
    )
    parser.add_argument(
        "--chunk-mode",
        choices=("single", "serial", "batch"),
        default="single",
        help=(
            "single calls the engine once; serial uses Voicebox sentence chunks; "
            "batch submits all chunks to qwen-tts in one padded AR batch."
        ),
    )
    parser.add_argument("--max-chunk-chars", type=int, default=800)
    parser.add_argument("--crossfade-ms", type=int, default=50)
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
    if not args.text_id and args.workload == "stable":
        args.text_id = ["short-en-01"]
    if args.workload == "production":
        args.vary_seed = True
    if args.reference_audio is not None:
        args.reference_audio = args.reference_audio.resolve()
    if args.reference_manifest is not None:
        args.reference_manifest = args.reference_manifest.resolve()
    args.model_cache = args.model_cache.resolve()
    os.environ.setdefault("HF_HUB_CACHE", str(args.model_cache))
    os.environ.setdefault("VOICEBOX_MODELS_DIR", str(args.model_cache))
    os.environ["VOICEBOX_QWEN_ATTENTION"] = args.attention
    os.environ["VOICEBOX_QWEN_DTYPE"] = args.dtype
    os.environ["VOICEBOX_QWEN_CODE_PREDICTOR"] = args.code_predictor
    if not args.online:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
