"""Standalone Gradio research and templated-batch client for Voicebox.

Run with ``python tools/studio/app.py``. For a local API URL, the studio starts
the existing FastAPI backend in a separate process when necessary. This
process is deliberately an HTTP client; it never imports backend or engine
modules and never owns model state.
"""

from __future__ import annotations

import atexit
import csv
import json
import mimetypes
import os
import random
import re
import shlex
import statistics
import string
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import gradio as gr
import httpx

DEFAULT_API_URL = os.environ.get("VOICEBOX_API_URL", "http://127.0.0.1:17493")
MODES = ("upstream", "fast", "graph")
MODE_CHOICES = (
    ("Safe reference · Upstream", "upstream"),
    ("Experimental · Fast", "fast"),
    ("Research only · Graph", "graph"),
)
LANGUAGES = ("de", "en", "zh", "ja", "ko", "fr", "es", "it", "pt", "ru")
MODE_GUIDANCE = {
    "upstream": (
        "### Safe reference · Upstream\n"
        "The original Qwen CodePredictor path. This is the **quality-safe default** and the baseline "
        "for every comparison. Measured median: **156–166 ms per acoustic frame** across the three "
        "production text buckets. Lower is better."
    ),
    "fast": (
        "### Experimental · Fast\n"
        "A direct 15-step CodePredictor implementation that removes Python/framework overhead while "
        "keeping eager execution. It measured **7.9% faster in one stable short-text series**, but is "
        "not qualified across the full production workload. It falls back to Upstream when unsupported."
    ),
    "graph": (
        "### Research only · Graph\n"
        "Replays the 15-step CodePredictor with a fixed CUDA/HIP graph to reduce launch overhead. "
        "Measured median: **72–77 ms/frame (2.0–2.3× faster than Upstream)**. However, a 100-request "
        "quality soak reproduced severe spoken-text omissions. Use only for controlled A/B research; "
        "**do not treat its output as production-safe**."
    ),
}
SPEED_REFERENCE = """
### What speed should I expect?

These are measured warm-request medians on this machine (RX 9070 XT, ROCm 7.14, Qwen3-TTS 1.7B,
BF16 + SDPA). They are a comparison reference, not a promise for every sentence.

| Mode | 100–400 chars | 400–900 chars | 900–1500 chars | Quality status |
|---|---:|---:|---:|---|
| **Upstream** | 156.1 ms/frame | 156.9 ms/frame | 166.4 ms/frame | Safe baseline |
| **Fast** | ~7.9% faster in one short series | Not qualified | Not qualified | Experimental |
| **Graph** | 76.7 ms/frame · 2.04× | 73.7 ms/frame · 2.13× | 72.1 ms/frame · 2.31× | Known semantic failures |

**How to read telemetry:** lower ms/frame is better. RTF is processing time ÷ generated audio duration;
RTF below 1.0 is faster than real time. The first request can be much slower because it may load the
model and prepare the voice. “Requested → selected” tells you whether the backend fell back to a safer mode.
"""
STUDIO_CSS = """
.gradio-container { max-width: 1280px !important; margin: 0 auto !important; }
.studio-hero { padding: 12px 16px; border: 1px solid var(--border-color-primary); border-radius: 16px;
  background: linear-gradient(135deg, rgba(76, 110, 245, .13), rgba(151, 71, 255, .08)); }
.studio-section { border: 1px solid var(--border-color-primary); border-radius: 14px; padding: 16px !important;
  background: var(--block-background-fill); }
.mode-guide { min-height: 158px; }
.danger-note { border-left: 4px solid #dc3545; padding-left: 14px; }
.muted-copy { opacity: .82; }
"""
TERMINAL_STATUSES = {"completed", "failed"}
POLL_SECONDS = 0.75
_BATCHES: dict[str, dict[str, Any]] = {}
_BATCHES_LOCK = threading.Lock()
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_LOCK = threading.Lock()
_BACKEND_PROCESS: subprocess.Popen[bytes] | None = None
_BACKEND_LOG: Any = None
_BACKEND_DESCRIPTION = ""


@dataclass(frozen=True)
class BackendLaunch:
    command: list[str]
    cwd: Path
    description: str
    warning: str | None = None
    environment: dict[str, str] | None = None


def _local_backend_target(base_url: str) -> tuple[str, int] | None:
    try:
        parsed = urlparse(base_url.strip())
        port = parsed.port or (80 if parsed.scheme == "http" else 443)
    except ValueError:
        return None
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return None
    return "127.0.0.1", port


def _backend_healthy(base_url: str) -> bool:
    try:
        response = httpx.get(f"{base_url.rstrip('/')}/health", timeout=1.5)
        return response.is_success
    except httpx.HTTPError:
        return False


def _voicebox_data_dir() -> Path:
    configured = os.environ.get("VOICEBOX_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    appdata = os.environ.get("APPDATA")
    desktop_data = Path(appdata) / "sh.voicebox.app" if appdata else None
    if desktop_data and desktop_data.exists():
        return desktop_data
    return _REPO_ROOT / "data"


def _hidden_process_flags() -> int:
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _python_can_start_backend(executable: Path, environment: dict[str, str] | None = None) -> bool:
    if not executable.is_file():
        return False
    try:
        result = subprocess.run(
            [str(executable), "-c", "import fastapi, uvicorn"],
            cwd=_REPO_ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
            creationflags=_hidden_process_flags(),
            env=environment,
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _discover_backend_launch(host: str, port: int) -> BackendLaunch | None:
    data_dir = _voicebox_data_dir()
    custom = os.environ.get("VOICEBOX_BACKEND_COMMAND")
    if custom:
        command = [part.strip('"') for part in shlex.split(custom, posix=False)]
        return BackendLaunch(command, _REPO_ROOT, "configured backend command")

    appdata = os.environ.get("APPDATA")
    if appdata:
        rocm_binary = Path(appdata) / "sh.voicebox.app" / "backends" / "rocm" / "voicebox-server-rocm.exe"
        if rocm_binary.is_file():
            return BackendLaunch(
                [
                    str(rocm_binary), "--host", host, "--port", str(port),
                    "--data-dir", str(data_dir), "--parent-pid", str(os.getpid()),
                ],
                rocm_binary.parent,
                "installed ROCm backend",
            )

    venv_candidates = [
        (_REPO_ROOT / "backend" / "venv-rocm714", "ROCm 7.14 Python backend"),
        (_REPO_ROOT / "backend" / "venv", "ROCm Python backend"),
    ]
    for venv, description in venv_candidates:
        executable = venv / "Scripts" / "python.exe"
        if _python_can_start_backend(executable):
            return BackendLaunch(
                [
                    str(executable), "-m", "backend.main", "--host", host,
                    "--port", str(port), "--data-dir", str(data_dir),
                ],
                _REPO_ROOT,
                description,
            )

        config = venv / "pyvenv.cfg"
        site_packages = venv / "Lib" / "site-packages"
        if not config.is_file() or not site_packages.is_dir():
            continue
        version_match = re.search(r"^version\s*=\s*(\d+)\.(\d+)", config.read_text(), re.MULTILINE)
        compatible = version_match and tuple(map(int, version_match.groups())) == sys.version_info[:2]
        if not compatible:
            continue
        environment = os.environ.copy()
        environment["VIRTUAL_ENV"] = str(venv)
        environment["PATH"] = f"{venv / 'Scripts'}{os.pathsep}{environment.get('PATH', '')}"
        environment["PYTHONPATH"] = str(site_packages)
        environment["VOICEBOX_BACKEND_VARIANT"] = "rocm"
        current_python = Path(sys.executable)
        if _python_can_start_backend(current_python, environment):
            bootstrap = (
                "import runpy,site;"
                f"site.addsitedir({str(site_packages)!r});"
                "runpy.run_module('backend.main',run_name='__main__',alter_sys=True)"
            )
            return BackendLaunch(
                [
                    str(current_python), "-c", bootstrap, "--host", host,
                    "--port", str(port), "--data-dir", str(data_dir),
                ],
                _REPO_ROOT,
                f"{description} (compatible Python bridge)",
                environment=environment,
            )

    current_python = Path(sys.executable)
    if _python_can_start_backend(current_python):
        return BackendLaunch(
            [
                str(current_python), "-m", "backend.main", "--host", host,
                "--port", str(port), "--data-dir", str(data_dir),
            ],
            _REPO_ROOT,
            f"Python backend ({current_python.parent.parent.name})",
        )

    packaged_candidates = [
        _REPO_ROOT / "backend" / "dist" / "voicebox-server.exe",
        _REPO_ROOT / "tauri" / "src-tauri" / "binaries" / "voicebox-server-x86_64-pc-windows-msvc.exe",
    ]
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        packaged_candidates.append(Path(local_appdata) / "Voicebox" / "voicebox-server.exe")
    for binary in packaged_candidates:
        if binary.is_file():
            return BackendLaunch(
                [
                    str(binary), "--host", host, "--port", str(port),
                    "--data-dir", str(data_dir), "--parent-pid", str(os.getpid()),
                ],
                binary.parent,
                "bundled CPU backend",
                "The ROCm backend was not found; graph/fast requests may fall back to upstream CPU execution.",
            )
    return None


def _stop_started_backend() -> None:
    global _BACKEND_LOG
    process = _BACKEND_PROCESS
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
    if _BACKEND_LOG is not None:
        _BACKEND_LOG.close()
        _BACKEND_LOG = None


atexit.register(_stop_started_backend)


def ensure_backend(base_url: str) -> str:
    """Start a missing loopback backend as a separate process."""
    global _BACKEND_DESCRIPTION, _BACKEND_LOG, _BACKEND_PROCESS
    if _backend_healthy(base_url):
        return "Backend is already running."
    target = _local_backend_target(base_url)
    if target is None:
        return "Remote/non-loopback backends are never started by Studio."

    with _BACKEND_LOCK:
        if _backend_healthy(base_url):
            return "Backend is already running."
        if _BACKEND_PROCESS is None or _BACKEND_PROCESS.poll() is not None:
            launch = _discover_backend_launch(*target)
            if launch is None:
                return (
                    "No usable backend launcher was found. Install the backend environment "
                    "or set VOICEBOX_BACKEND_COMMAND."
                )
            log_path = Path(tempfile.gettempdir()) / f"voicebox-studio-backend-{os.getpid()}.log"
            _BACKEND_LOG = log_path.open("ab")
            try:
                _BACKEND_PROCESS = subprocess.Popen(
                    launch.command,
                    cwd=launch.cwd,
                    stdout=_BACKEND_LOG,
                    stderr=subprocess.STDOUT,
                    creationflags=_hidden_process_flags(),
                    env=launch.environment,
                )
            except OSError as error:
                _BACKEND_LOG.close()
                _BACKEND_LOG = None
                return f"Backend start failed: {error}"
            _BACKEND_DESCRIPTION = launch.description
            if launch.warning:
                _BACKEND_DESCRIPTION += f". Warning: {launch.warning}"

        deadline = time.monotonic() + float(os.environ.get("VOICEBOX_BACKEND_START_TIMEOUT", "60"))
        while time.monotonic() < deadline:
            if _backend_healthy(base_url):
                return f"Started {_BACKEND_DESCRIPTION} in a separate process."
            if _BACKEND_PROCESS.poll() is not None:
                return (
                    f"Backend process exited with code {_BACKEND_PROCESS.returncode}. "
                    f"See {_BACKEND_LOG.name}."
                )
            time.sleep(0.5)
        return f"Backend startup timed out. It may still be loading; see {_BACKEND_LOG.name}."


class VoiceboxClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.http = httpx.Client(timeout=httpx.Timeout(30.0, read=30.0))

    def close(self) -> None:
        self.http.close()

    def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.http.request(method, f"{self.base_url}{path}", **kwargs)
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            try:
                detail = response.json().get("detail")
            except (ValueError, TypeError, AttributeError):
                detail = response.text
            raise RuntimeError(f"Voicebox API {response.status_code}: {detail}") from error
        return response.json()

    def profiles(self) -> list[dict[str, Any]]:
        return self._json("GET", "/profiles")

    def create_profile(self, *, name: str, language: str) -> dict[str, Any]:
        return self._json(
            "POST",
            "/profiles",
            json={
                "name": name,
                "language": language,
                "voice_type": "cloned",
                "default_engine": "qwen",
                "description": "Created in Voicebox Studio from user-provided reference audio.",
            },
        )

    def delete_profile(self, profile_id: str) -> None:
        self._json("DELETE", f"/profiles/{profile_id}")

    def add_profile_sample(
        self,
        *,
        profile_id: str,
        audio_path: str,
        transcript: str,
    ) -> dict[str, Any]:
        path = Path(audio_path)
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        with path.open("rb") as audio_file:
            return self._json(
                "POST",
                f"/profiles/{profile_id}/samples",
                files={"file": (path.name, audio_file, content_type)},
                data={"reference_text": transcript},
            )

    def history(self, profile_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": 100}
        if profile_id:
            params["profile_id"] = profile_id
        return self._json("GET", "/history", params=params)["items"]

    def runtime_metrics(self) -> dict[str, Any]:
        return self._json("GET", "/health/runtime")

    def generate(self, *, profile_id: str, text: str, language: str, seed: int, mode: str) -> dict[str, Any]:
        return self._json(
            "POST",
            "/generate",
            json={
                "profile_id": profile_id,
                "text": text,
                "language": language,
                "seed": int(seed),
                "engine": "qwen",
                "model_size": "1.7B",
                "optimization_mode": mode,
            },
        )

    def generation(self, generation_id: str) -> dict[str, Any]:
        return self._json("GET", f"/history/{generation_id}")

    def cancel(self, generation_id: str) -> None:
        self._json("POST", f"/generate/{generation_id}/cancel")

    def retry(self, generation_id: str) -> dict[str, Any]:
        return self._json("POST", f"/generate/{generation_id}/retry")

    def flag(self, generation_id: str) -> dict[str, Any]:
        return self._json("POST", f"/generate/{generation_id}/flag")

    def download_audio(self, generation_id: str, destination: Path) -> Path:
        response = self.http.get(f"{self.base_url}/audio/{generation_id}")
        response.raise_for_status()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(response.content)
        return destination


def _profile_choices(base_url: str) -> tuple[list[tuple[str, str]], str | None]:
    client = VoiceboxClient(base_url)
    try:
        profiles = [item for item in client.profiles() if item.get("voice_type", "cloned") == "cloned"]
    finally:
        client.close()
    choices = [(f"{item['name']} ({item.get('sample_count', 0)} samples)", item["id"]) for item in profiles]
    return choices, choices[0][1] if choices else None


def refresh_profiles(base_url: str):
    startup = ensure_backend(base_url)
    try:
        choices, value = _profile_choices(base_url)
        return (
            gr.update(choices=choices, value=value),
            f"{startup}\n\nConnected: {len(choices)} cloned profile(s).",
        )
    except (RuntimeError, httpx.HTTPError) as error:
        return gr.update(choices=[], value=None), f"{startup}\n\nConnection failed: {error}"


def mode_guidance(mode: str) -> str:
    return MODE_GUIDANCE.get(mode, MODE_GUIDANCE["upstream"])


def batch_source_visibility(source_type: str):
    return (
        gr.update(visible=source_type == "Pasted list"),
        gr.update(visible=source_type == "CSV upload"),
        gr.update(visible=source_type == "Manual rows"),
    )


def _validate_voice_sample(audio_path: str | None, transcript: str) -> tuple[str, str]:
    if not audio_path:
        raise gr.Error("Upload or record a voice sample first.")
    cleaned_transcript = transcript.strip()
    if not cleaned_transcript:
        raise gr.Error("Enter the exact words spoken in the sample.")
    if len(cleaned_transcript) > 1000:
        raise gr.Error("The sample transcript must be 1,000 characters or fewer.")
    return str(audio_path), cleaned_transcript


def create_voice_profile(
    base_url: str,
    name: str,
    language: str,
    audio_path: str | None,
    transcript: str,
):
    cleaned_name = name.strip()
    if not cleaned_name:
        raise gr.Error("Give the new voice a name.")
    audio_path, transcript = _validate_voice_sample(audio_path, transcript)
    client = VoiceboxClient(base_url)
    profile_id: str | None = None
    try:
        created = client.create_profile(name=cleaned_name, language=language)
        profile_id = created["id"]
        try:
            client.add_profile_sample(
                profile_id=profile_id,
                audio_path=audio_path,
                transcript=transcript,
            )
        except Exception:
            client.delete_profile(profile_id)
            raise
        choices, _ = _profile_choices(base_url)
        return (
            gr.update(choices=choices, value=profile_id),
            f"Voice **{cleaned_name}** was created with one reference sample and is now selected.",
        )
    except (RuntimeError, httpx.HTTPError, OSError) as error:
        raise gr.Error(f"Could not create voice: {error}") from error
    finally:
        client.close()


def add_voice_sample(
    base_url: str,
    profile_id: str,
    audio_path: str | None,
    transcript: str,
):
    if not profile_id:
        raise gr.Error("Select the voice that should receive this sample.")
    audio_path, transcript = _validate_voice_sample(audio_path, transcript)
    client = VoiceboxClient(base_url)
    try:
        client.add_profile_sample(
            profile_id=profile_id,
            audio_path=audio_path,
            transcript=transcript,
        )
        choices, _ = _profile_choices(base_url)
        return (
            gr.update(choices=choices, value=profile_id),
            "Reference sample added to the selected voice. The transcript is stored with that sample.",
        )
    except (RuntimeError, httpx.HTTPError, OSError) as error:
        raise gr.Error(f"Could not add sample: {error}") from error
    finally:
        client.close()


def _event_categories(events: list[str]) -> tuple[list[str], list[str], list[str]]:
    semantic: list[str] = []
    fallbacks: list[str] = []
    devices: list[str] = []
    for event in events:
        lowered = event.lower()
        if any(marker in lowered for marker in ("health", "canary", "finite", "semantic")):
            semantic.append(event)
        if "fallback" in lowered:
            fallbacks.append(event)
        if "device event" in lowered or "device lost" in lowered or "device reset" in lowered:
            devices.append(event)
    return semantic, fallbacks, devices


def telemetry_markdown(record: dict[str, Any]) -> str:
    performance = record.get("performance") or {}
    events = record.get("runtime_events") or []
    semantic, fallbacks, devices = _event_categories(events)

    def number(key: str, suffix: str = "", digits: int = 3) -> str:
        value = performance.get(key)
        return "unavailable" if value is None else f"{float(value):.{digits}f}{suffix}"

    lines = [
        f"**Status:** {record.get('status', 'unknown')}",
        (
            f"**Mode:** requested `{record.get('optimization_mode') or 'upstream'}` → selected "
            f"`{record.get('optimization_selected') or 'unavailable'}`"
        ),
        f"**Frames:** {performance.get('acoustic_frames') or 'unavailable'}",
        (
            f"**Inference:** {number('inference_ms_per_frame', ' ms/frame')} · "
            f"RTF {number('inference_rtf')} · total RTF {number('total_rtf')}"
        ),
    ]
    lines.append(
        f"**Timing:** inference {number('inference_seconds', ' s', 2)} · "
        f"total {number('total_seconds', ' s', 2)} · "
        f"audio {number('audio_duration_seconds', ' s', 2)}"
    )
    if semantic:
        lines.append("**Semantic/health rejection:** " + " ".join(semantic))
    if fallbacks:
        lines.append("**Eager fallback:** " + " ".join(fallbacks))
    if devices:
        lines.append("**Device event:** " + " ".join(devices))
    if record.get("error"):
        lines.append(f"**Error:** {record['error']}")
    if events and not (semantic or fallbacks or devices):
        lines.append("**Runtime events:** " + " ".join(events))
    return "\n\n".join(lines)


def blind_telemetry_markdown(label: str, record: dict[str, Any]) -> str:
    """Show useful evidence without leaking mode names or event details."""
    performance = record.get("performance") or {}
    semantic, fallbacks, devices = _event_categories(record.get("runtime_events") or [])
    frames = performance.get("acoustic_frames") or "unavailable"
    ms_per_frame = performance.get("inference_ms_per_frame")
    rtf = performance.get("inference_rtf")
    metrics = (
        f"{float(ms_per_frame):.3f} ms/frame · RTF {float(rtf):.3f}"
        if ms_per_frame is not None and rtf is not None
        else "telemetry unavailable"
    )
    notices = []
    if semantic:
        notices.append("semantic/health rejection")
    if fallbacks:
        notices.append("eager fallback")
    if devices:
        notices.append("device event")
    notice = f" · **Warning:** {', '.join(notices)}" if notices else ""
    error = f" · **Failed:** {record['error']}" if record.get("error") else ""
    return f"### {label}\n\n{record.get('status', 'unknown')} · {frames} frames · {metrics}{notice}{error}"


def _wait_for(client: VoiceboxClient, generation_id: str) -> Iterator[dict[str, Any]]:
    last: dict[str, Any] = {"id": generation_id, "status": "queued"}
    while last.get("status") not in TERMINAL_STATUSES:
        last = client.generation(generation_id)
        yield last
        if last.get("status") not in TERMINAL_STATUSES:
            time.sleep(POLL_SECONDS)


def _reference_ms_per_frame(mode: str, text_length: int) -> float | None:
    bucket = 0 if text_length <= 400 else 1 if text_length <= 900 else 2
    references = {
        "upstream": (156.140, 156.882, 166.393),
        "graph": (76.663, 73.742, 72.081),
    }
    values = references.get(mode)
    return values[bucket] if values else None


def _request_expectation(client: VoiceboxClient, profile_id: str, mode: str, text: str) -> str:
    evidence = []
    for item in client.history(profile_id):
        performance = item.get("performance") or {}
        frames = performance.get("acoustic_frames")
        ms_per_frame = performance.get("inference_ms_per_frame")
        chars = len(item.get("text") or "")
        selected = item.get("optimization_selected") or item.get("optimization_mode")
        if frames and ms_per_frame and chars and selected == mode:
            evidence.append((float(ms_per_frame), float(frames) / chars))

    reference = _reference_ms_per_frame(mode, len(text))
    parts = []
    if reference is not None:
        parts.append(f"hardware reference **{reference:.1f} ms/frame** for this text-length bucket")
    elif mode == "fast":
        parts.append("hardware reference **about 7.9% faster than Upstream in one short-text series**")
    if evidence:
        median_ms = statistics.median(item[0] for item in evidence)
        frames_per_char = statistics.median(item[1] for item in evidence)
        estimated_seconds = len(text) * frames_per_char * median_ms / 1000
        parts.append(
            f"profile-history projection **{estimated_seconds:.1f} s inference** "
            f"({median_ms:.1f} ms/frame, {len(evidence)} prior request(s))"
        )
    else:
        parts.append("total-time projection unavailable until this profile has measured history")
    return "; ".join(parts)


def _safe_runtime_metrics(client: VoiceboxClient) -> dict[str, Any]:
    try:
        return client.runtime_metrics()
    except (RuntimeError, httpx.HTTPError):
        return {}


def _runtime_lines(runtime: dict[str, Any]) -> list[str]:
    if not runtime:
        return ["**Runtime monitor:** unavailable (restart the backend after updating Studio)"]
    allocated = runtime.get("vram_allocated_mb")
    reserved = runtime.get("vram_reserved_mb")
    total = runtime.get("vram_total_mb")
    memory = "unavailable"
    if allocated is not None:
        memory = f"{allocated / 1024:.2f} GiB allocated"
        if reserved is not None:
            memory += f", {reserved / 1024:.2f} GiB reserved"
        if total is not None:
            memory += f" of {total / 1024:.1f} GiB"
    utilization = runtime.get("gpu_utilization_percent")
    if utilization is None:
        utilization_text = "unavailable"
        reason = runtime.get("gpu_utilization_unavailable_reason")
        if reason:
            utilization_text += f" — {reason}"
    else:
        utilization_text = f"{float(utilization):.0f}% GPU busy"
    return [
        (
            f"**Device:** {runtime.get('backend_variant', 'unknown').upper()} · "
            f"{runtime.get('device') or 'CPU'} · model "
            f"{'loaded' if runtime.get('model_loaded') else 'not loaded'}"
        ),
        f"**VRAM:** {memory}",
        f"**Compute utilization:** {utilization_text}",
    ]


def generation_progress_markdown(
    record: dict[str, Any],
    *,
    elapsed_seconds: float,
    expectation: str,
    runtime: dict[str, Any],
) -> str:
    status = record.get("status", "queued")
    stages = {
        "queued": ("1/4", "Waiting for the serial GPU slot or preparing the voice prompt"),
        "loading_model": ("2/4", "Loading Qwen into memory — cold starts can take much longer"),
        "generating": ("3/4", "Running speech inference on the selected device"),
        "completed": ("4/4", "Generation completed; audio and measured telemetry are ready"),
        "failed": ("Stopped", "Generation failed; inspect the error and runtime events below"),
    }
    step, description = stages.get(status, ("…", status.replace("_", " ").title()))
    return "\n\n".join(
        [
            f"### {step} · {description}",
            f"**Elapsed wall time:** {elapsed_seconds:.1f} s",
            f"**Expected before this run:** {expectation}",
            "**Execution shape:** one scalar request · backend model batching **OFF**",
            *_runtime_lines(runtime),
        ]
    )


def generate_one(base_url: str, text: str, profile_id: str, mode: str, seed: float, language: str):
    if not text.strip() or not profile_id:
        raise gr.Error("Choose a profile and enter text.")
    client = VoiceboxClient(base_url)
    work_dir = Path(tempfile.mkdtemp(prefix="voicebox-studio-single-"))
    started = time.monotonic()
    try:
        expectation = _request_expectation(client, profile_id, mode, text.strip())
        queued = client.generate(
            profile_id=profile_id,
            text=text.strip(),
            language=language,
            seed=int(seed),
            mode=mode,
        )
        yield (
            None,
            generation_progress_markdown(
                queued,
                elapsed_seconds=time.monotonic() - started,
                expectation=expectation,
                runtime=_safe_runtime_metrics(client),
            ),
            "Final measured telemetry will appear after inference completes.",
            queued["id"],
        )
        final = queued
        for current in _wait_for(client, queued["id"]):
            final = current
            yield (
                None,
                generation_progress_markdown(
                    current,
                    elapsed_seconds=time.monotonic() - started,
                    expectation=expectation,
                    runtime=_safe_runtime_metrics(client),
                ),
                telemetry_markdown(current),
                queued["id"],
            )
        if final.get("status") == "completed":
            audio = client.download_audio(queued["id"], work_dir / f"{queued['id']}.wav")
            yield (
                str(audio),
                generation_progress_markdown(
                    final,
                    elapsed_seconds=time.monotonic() - started,
                    expectation=expectation,
                    runtime=_safe_runtime_metrics(client),
                ),
                telemetry_markdown(final),
                queued["id"],
            )
    finally:
        client.close()


def flag_output(base_url: str, generation_id: str) -> str:
    if not generation_id:
        return "Nothing to flag yet."
    client = VoiceboxClient(base_url)
    try:
        result = client.flag(generation_id)
        record = result["record"]
        return f"Flagged `{generation_id}` with reference `{record.get('reference_hash') or 'unavailable'}`."
    except (RuntimeError, httpx.HTTPError) as error:
        return f"Flag failed: {error}"
    finally:
        client.close()


def generate_blind_pair(
    base_url: str,
    text: str,
    profile_id: str,
    mode_one: str,
    mode_two: str,
    seed: float,
    language: str,
):
    if not profile_id or not text.strip():
        raise gr.Error("Choose a profile and enter text.")
    if mode_one == mode_two:
        raise gr.Error("Choose two different modes.")

    client = VoiceboxClient(base_url)
    work_dir = Path(tempfile.mkdtemp(prefix="voicebox-studio-ab-"))
    pair_seed = int(seed)
    execution = [mode_one, mode_two]
    random.SystemRandom().shuffle(execution)
    try:
        queued = [
            client.generate(
                profile_id=profile_id,
                text=text.strip(),
                language=language,
                seed=pair_seed,
                mode=mode,
            )
            for mode in execution
        ]
        by_id = {item["id"]: mode for item, mode in zip(queued, execution, strict=True)}
        playback = list(queued)
        random.SystemRandom().shuffle(playback)
        finals: dict[str, dict[str, Any]] = {}
        for item in queued:
            final = item
            for final in _wait_for(client, item["id"]):
                pass
            finals[item["id"]] = final

        audio_paths: list[str | None] = []
        summaries: list[str] = []
        for label, item in zip(("Sample A", "Sample B"), playback, strict=True):
            final = finals[item["id"]]
            if final.get("status") == "completed":
                path = client.download_audio(item["id"], work_dir / f"{label[-1]}.wav")
                audio_paths.append(str(path))
            else:
                audio_paths.append(None)
            summaries.append(blind_telemetry_markdown(label, final))
        key = {
            "Sample A": {
                "mode": by_id[playback[0]["id"]],
                "generation_id": playback[0]["id"],
                "record": finals[playback[0]["id"]],
            },
            "Sample B": {
                "mode": by_id[playback[1]["id"]],
                "generation_id": playback[1]["id"],
                "record": finals[playback[1]["id"]],
            },
        }
        yield audio_paths[0], audio_paths[1], "\n\n".join(summaries), key, "Modes hidden. Listen before revealing."
    finally:
        client.close()


def reveal_blind(key: dict[str, Any] | None) -> str:
    if not key:
        return "Generate a pair first."
    sections = []
    for label, value in key.items():
        sections.append(
            f"## {label}: `{value['mode']}`\n\n{telemetry_markdown(value['record'])}"
        )
    return "\n\n".join(sections)


def _template_fields(template: str) -> list[str]:
    fields: list[str] = []
    for _literal, name, format_spec, conversion in string.Formatter().parse(template):
        if name is None:
            continue
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError(f"Placeholder {{{name}}} must be a simple name.")
        if format_spec or conversion:
            raise ValueError("Format specifications and conversions are not supported.")
        if name not in fields:
            fields.append(name)
    if not fields:
        raise ValueError("Template must contain at least one named placeholder.")
    return fields


def _rows_from_csv(path: str | None) -> list[dict[str, str]]:
    if not path:
        raise ValueError("Upload a CSV file first.")
    with Path(path).open("r", encoding="utf-8-sig", newline="") as source:
        return [{str(key): str(value or "") for key, value in row.items()} for row in csv.DictReader(source)]


def _rows_from_manual(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []
    if hasattr(value, "values"):
        matrix = value.fillna("").values.tolist()
    else:
        matrix = value
    matrix = [[str(cell or "").strip() for cell in row] for row in matrix if any(str(cell or "").strip() for cell in row)]
    if len(matrix) < 2:
        raise ValueError("Manual rows need a header row followed by at least one data row.")
    headers = matrix[0]
    if len(set(headers)) != len(headers) or any(not header for header in headers):
        raise ValueError("Manual row headers must be unique and non-empty.")
    return [dict(zip(headers, row, strict=False)) for row in matrix[1:]]


def expand_template(
    template: str,
    source_type: str,
    pasted_values: str,
    csv_file: str | None,
    manual_rows: Any,
) -> list[dict[str, Any]]:
    fields = _template_fields(template)
    if source_type == "Pasted list":
        if len(fields) != 1:
            raise ValueError("Pasted list supports templates with exactly one placeholder.")
        rows = [{fields[0]: line.strip()} for line in pasted_values.splitlines() if line.strip()]
    elif source_type == "CSV upload":
        rows = _rows_from_csv(csv_file)
    else:
        rows = _rows_from_manual(manual_rows)
    if not rows:
        raise ValueError("No variable rows were supplied.")
    missing = [field for field in fields if any(field not in row for row in rows)]
    if missing:
        raise ValueError("Missing source column(s): " + ", ".join(sorted(set(missing))))
    expanded = []
    for index, variables in enumerate(rows, start=1):
        expanded.append(
            {
                "row": index,
                "variables": {field: variables.get(field, "") for field in fields},
                "text": template.format_map(variables),
                "status": "preview",
                "generation_id": None,
                "output_file": None,
                "health": "not run",
                "error": None,
            }
        )
    return expanded


def _estimate(client: VoiceboxClient, profile_id: str, mode: str, rows: list[dict[str, Any]]) -> str:
    evidence = []
    for item in client.history(profile_id):
        perf = item.get("performance") or {}
        frames = perf.get("acoustic_frames")
        ms_per_frame = perf.get("inference_ms_per_frame")
        chars = len(item.get("text") or "")
        selected = item.get("optimization_selected") or item.get("optimization_mode")
        if frames and ms_per_frame and chars and selected == mode:
            evidence.append((float(ms_per_frame), float(frames) / chars))
    if not evidence:
        return f"**{len(rows)} variants.** Estimated time unavailable: no measured `{mode}` frame telemetry for this profile."
    median_ms_frame = statistics.median(item[0] for item in evidence)
    median_frames_char = statistics.median(item[1] for item in evidence)
    estimated_frames = sum(len(row["text"]) * median_frames_char for row in rows)
    seconds = median_ms_frame * estimated_frames / 1000
    return (
        f"**{len(rows)} variants · estimated inference {seconds / 60:.1f} min.** "
        f"Basis: median {median_ms_frame:.1f} measured ms/frame and "
        f"{median_frames_char:.3f} measured frames/character across {len(evidence)} prior request(s). "
        "Queue wait, model reload, prompt preparation, and encoding are excluded."
    )


def _batch_table(rows: list[dict[str, Any]]) -> list[list[Any]]:
    return [
        [row["row"], row["text"], row["status"], row["health"], row.get("error") or ""]
        for row in rows
    ]


def batch_progress_markdown(
    rows: list[dict[str, Any]],
    *,
    expectation: str,
    runtime: dict[str, Any],
) -> str:
    counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("status", "unknown"))
        counts[status] = counts.get(status, 0) + 1
    completed = counts.get("completed", 0)
    failed = counts.get("failed", 0)
    active = counts.get("generating", 0) + counts.get("loading_model", 0)
    queued = counts.get("queued", 0)
    lines = [
        f"### Batch progress · {completed}/{len(rows)} completed · {failed} failed",
        (
            f"**Current queue:** {active} active/loading · {queued} queued · "
            f"{len(rows) - completed - failed - active - queued} not submitted"
        ),
        "**Batching state:** Studio scalar orchestration **ON** · backend cross-request model batching **OFF**",
        "Every row is a separate request in the existing serial GPU queue. No rows share a tensor batch.",
        f"**Estimate prepared at start:** {expectation}",
        *_runtime_lines(runtime),
    ]
    return "\n\n".join(lines)


def preview_batch(base_url: str, template: str, source_type: str, pasted: str, csv_file: str | None, manual: Any, profile_id: str, mode: str):
    try:
        rows = expand_template(template, source_type, pasted, csv_file, manual)
        client = VoiceboxClient(base_url)
        try:
            estimate = _estimate(client, profile_id, mode, rows)
        finally:
            client.close()
        return _batch_table(rows), estimate, rows
    except (ValueError, RuntimeError, OSError, csv.Error, httpx.HTTPError) as error:
        return [], f"Preview failed: {error}", []


def _classify_health(record: dict[str, Any]) -> str:
    semantic, fallbacks, devices = _event_categories(record.get("runtime_events") or [])
    if record.get("status") == "failed":
        return "failed"
    if semantic:
        return "health rejected"
    if devices:
        return "device event + eager fallback" if fallbacks else "device event"
    if fallbacks:
        return "eager fallback"
    return "pass"


def _register_batch(rows: list[dict[str, Any]]) -> str:
    batch_id = str(uuid.uuid4())
    with _BATCHES_LOCK:
        _BATCHES[batch_id] = {"cancelled": False, "rows": rows}
    return batch_id


def _run_rows(client: VoiceboxClient, batch_id: str, rows: list[dict[str, Any]], profile_id: str, mode: str, seed: int, language: str):
    for offset, row in enumerate(rows):
        try:
            queued = client.generate(
                profile_id=profile_id,
                text=row["text"],
                language=language,
                seed=seed + offset,
                mode=mode,
            )
            row.update(status="queued", generation_id=queued["id"], error=None, health="pending")
        except (RuntimeError, httpx.HTTPError) as error:
            row.update(status="failed", error=str(error), health="failed")
        yield rows

    pending = {
        row["generation_id"]: row
        for row in rows
        if row.get("generation_id") and row.get("status") not in TERMINAL_STATUSES
    }
    while pending:
        with _BATCHES_LOCK:
            cancelled = bool(_BATCHES.get(batch_id, {}).get("cancelled"))
        for generation_id, row in list(pending.items()):
            current = client.generation(generation_id)
            row["status"] = current.get("status", "unknown")
            row["error"] = current.get("error")
            row["health"] = _classify_health(current)
            row["requested_mode"] = current.get("optimization_mode")
            row["selected_mode"] = current.get("optimization_selected")
            row["performance"] = current.get("performance")
            row["runtime_events"] = current.get("runtime_events") or []
            if row["status"] in TERMINAL_STATUSES:
                pending.pop(generation_id)
        yield rows
        if cancelled:
            for generation_id in list(pending):
                try:
                    client.cancel(generation_id)
                except (RuntimeError, httpx.HTTPError):
                    pass
            break
        if pending:
            time.sleep(POLL_SECONDS)


def _build_export(client: VoiceboxClient, rows: list[dict[str, Any]]) -> str:
    output_dir = Path(tempfile.mkdtemp(prefix="voicebox-studio-batch-"))
    audio_dir = output_dir / "audio"
    manifest_rows = []
    for row in rows:
        output_name = None
        if row.get("status") == "completed":
            output_name = f"row-{int(row['row']):04d}.wav"
            client.download_audio(row["generation_id"], audio_dir / output_name)
            row["output_file"] = f"audio/{output_name}"
        manifest_rows.append({key: value for key, value in row.items() if key != "variables"} | {"variables": row["variables"]})
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"rows": manifest_rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    zip_path = output_dir / "voicebox-batch.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(manifest_path, "manifest.json")
        for audio in sorted(audio_dir.glob("*.wav")) if audio_dir.exists() else []:
            archive.write(audio, f"audio/{audio.name}")
    return str(zip_path)


def run_batch(base_url: str, rows: list[dict[str, Any]], profile_id: str, mode: str, seed: float, language: str):
    if not rows:
        raise gr.Error("Preview a batch first.")
    if not profile_id:
        raise gr.Error("Choose a profile.")
    rows = [dict(row) for row in rows]
    batch_id = _register_batch(rows)
    client = VoiceboxClient(base_url)
    try:
        expectation = _estimate(client, profile_id, mode, rows)
        for current in _run_rows(client, batch_id, rows, profile_id, mode, int(seed), language):
            yield (
                _batch_table(current),
                batch_progress_markdown(
                    current,
                    expectation=expectation,
                    runtime=_safe_runtime_metrics(client),
                ),
                None,
                batch_id,
                current,
            )
        zip_path = _build_export(client, rows)
        failed = sum(row["status"] != "completed" for row in rows)
        final_status = batch_progress_markdown(
            rows,
            expectation=expectation,
            runtime=_safe_runtime_metrics(client),
        )
        final_status += f"\n\n**Finished:** {len(rows) - failed} completed, {failed} failed/cancelled."
        yield _batch_table(rows), final_status, zip_path, batch_id, rows
    finally:
        client.close()


def cancel_batch(base_url: str, batch_id: str) -> str:
    if not batch_id:
        return "No active batch."
    with _BATCHES_LOCK:
        batch = _BATCHES.get(batch_id)
        if not batch:
            return "Batch is no longer active."
        batch["cancelled"] = True
        ids = [row.get("generation_id") for row in batch["rows"] if row.get("status") not in TERMINAL_STATUSES]
    client = VoiceboxClient(base_url)
    try:
        for generation_id in filter(None, ids):
            try:
                client.cancel(generation_id)
            except (RuntimeError, httpx.HTTPError):
                pass
        return "Cancellation requested for queued and running rows."
    finally:
        client.close()


def retry_failed(base_url: str, rows: list[dict[str, Any]]):
    failed = [row for row in rows if row.get("status") == "failed" and row.get("generation_id")]
    if not failed:
        return _batch_table(rows), "No failed rows to retry.", None, rows
    client = VoiceboxClient(base_url)
    try:
        for row in failed:
            response = client.retry(row["generation_id"])
            row.update(status=response.get("status", "queued"), error=None, health="pending")
        pending = {row["generation_id"]: row for row in failed}
        while pending:
            for generation_id, row in list(pending.items()):
                current = client.generation(generation_id)
                row["status"] = current.get("status")
                row["error"] = current.get("error")
                row["health"] = _classify_health(current)
                row["performance"] = current.get("performance")
                row["runtime_events"] = current.get("runtime_events") or []
                if row["status"] in TERMINAL_STATUSES:
                    pending.pop(generation_id)
            if pending:
                time.sleep(POLL_SECONDS)
        zip_path = _build_export(client, rows)
        return _batch_table(rows), f"Retried {len(failed)} failed row(s).", zip_path, rows
    finally:
        client.close()


def build_app() -> gr.Blocks:
    with gr.Blocks(title="Voicebox Studio") as demo:
        gr.Markdown(
            "# Voicebox Studio\n"
            "Compare Qwen execution modes, inspect real request telemetry, and generate repeatable voice batches. "
            "Everything here uses the same Voicebox profiles, database, model process, and serial GPU queue.",
            elem_classes=["studio-hero"],
        )

        with gr.Accordion("Backend connection", open=False):
            gr.Markdown(
                "For normal local use, no separate command is needed. Studio starts the FastAPI backend "
                "when it is absent and reports whether ROCm or the CPU fallback was selected."
            )
            with gr.Row():
                api_url = gr.Textbox(label="Backend URL", value=DEFAULT_API_URL, scale=3)
                connect = gr.Button("Start / reconnect", scale=1)
            connection = gr.Markdown("Checking the local backend …")

        gr.Markdown("## 1 · Choose or create a voice")
        with gr.Group(elem_classes=["studio-section"]):
            with gr.Row():
                profile = gr.Dropdown(
                    label="Voice used for generation",
                    choices=[],
                    interactive=True,
                    scale=3,
                )
                refresh_voices = gr.Button(
                    "Refresh voices",
                    scale=1,
                )

            with gr.Accordion("Create a voice or add another reference sample", open=False):
                gr.Markdown(
                    "Use clean speech with little background noise. The transcript must match the recording "
                    "word for word—including hesitations or repeated words. Voicebox stores the audio and "
                    "transcript in the selected shared profile; Studio does not create a second store."
                )
                with gr.Row():
                    voice_name = gr.Textbox(
                        label="New voice name",
                        placeholder="e.g. My German reference voice",
                        scale=2,
                    )
                    sample_language = gr.Dropdown(
                        LANGUAGES,
                        value="de",
                        label="Spoken language",
                        scale=1,
                    )
                sample_audio = gr.Audio(
                    label="Reference recording",
                    sources=["upload", "microphone"],
                    type="filepath",
                )
                sample_transcript = gr.Textbox(
                    label="Exact transcript of the recording",
                    placeholder="Write exactly what is audible in the sample.",
                    lines=3,
                    max_lines=6,
                )
                with gr.Row():
                    create_voice = gr.Button("Create new voice + sample", variant="primary")
                    add_sample = gr.Button("Add sample to selected voice")
                sample_status = gr.Markdown()

        with gr.Tab("Research harness"):
            gr.Markdown("## 2 · Choose how Qwen runs")
            with gr.Row(equal_height=True):
                with gr.Column(scale=2, elem_classes=["studio-section"]):
                    mode = gr.Radio(
                        MODE_CHOICES,
                        value="upstream",
                        label="Execution mode",
                        info="This changes CodePredictor execution, not the voice or model.",
                    )
                with gr.Column(scale=3, elem_classes=["studio-section", "mode-guide"]):
                    mode_help = gr.Markdown(MODE_GUIDANCE["upstream"])

            with gr.Accordion("Measured speed reference and metric definitions", open=False):
                gr.Markdown(SPEED_REFERENCE)

            gr.Markdown("## 3 · Generate and inspect")
            with gr.Group(elem_classes=["studio-section"]):
                text = gr.Textbox(
                    label="Text to speak",
                    placeholder="Enter the exact text the selected voice should speak.",
                    lines=3,
                )
                with gr.Row():
                    language = gr.Dropdown(LANGUAGES, value="de", label="Text language")
                    seed = gr.Number(
                        value=42,
                        precision=0,
                        label="Seed",
                        info="Keep this fixed for matched mode comparisons.",
                    )
                generate = gr.Button("Generate speech", variant="primary", size="lg")
                live_status = gr.Markdown(
                    "The live run monitor will show queue state, cold model loading, inference, VRAM, "
                    "utilization availability, and the estimate used before generation starts.",
                    elem_classes=["studio-section"],
                )
                audio = gr.Audio(label="Generated output", type="filepath")
                telemetry = gr.Markdown(
                    "After generation, this panel shows actual ms/frame, RTF, selected mode, fallbacks, "
                    "health rejections, and device events.",
                    elem_classes=["muted-copy"],
                )
                generation_id = gr.State("")
                with gr.Row():
                    flag = gr.Button("Flag this output for investigation")
                    flag_status = gr.Markdown()

            with gr.Accordion("Blind A/B listening test", open=False):
                gr.Markdown(
                    "Uses the same text, voice, and seed for both modes. Execution order and playback labels "
                    "are randomized independently. Listen before revealing which sample used which mode."
                )
                with gr.Row():
                    mode_one = gr.Dropdown(MODE_CHOICES, value="upstream", label="Comparison mode 1")
                    mode_two = gr.Dropdown(MODE_CHOICES, value="graph", label="Comparison mode 2")
                    ab_generate = gr.Button("Generate randomized pair", variant="primary")
                with gr.Row():
                    audio_a = gr.Audio(label="Sample A", type="filepath")
                    audio_b = gr.Audio(label="Sample B", type="filepath")
                ab_telemetry = gr.Markdown()
                blind_key = gr.State(None)
                with gr.Row():
                    reveal = gr.Button("Reveal modes")
                    reveal_result = gr.Markdown()

        with gr.Tab("Templated batch"):
            gr.Markdown(
                "## Templated batch generation\n"
                "Create many texts from one template and one prepared voice. Studio currently submits scalar "
                "requests to the shared serial GPU queue; this is orchestration, not model-level batching yet."
            )
            with gr.Group(elem_classes=["studio-section"]):
                gr.Markdown("### 1 · Define the template")
                template = gr.Textbox(
                    label="Text template",
                    value="Hallo {name}, willkommen bei {firma}.",
                    info="Placeholder names in braces must match the column headers below.",
                    lines=4,
                )
                gr.Markdown("### 2 · Supply one row of values per output")
                source_type = gr.Radio(
                    ["Pasted list", "CSV upload", "Manual rows"],
                    value="Manual rows",
                    label="Variable source",
                )
                pasted = gr.Textbox(
                    label="Pasted values",
                    info="One value per line. Available only for templates with one placeholder.",
                    lines=5,
                    visible=False,
                )
                csv_file = gr.File(
                    label="CSV with matching column headers",
                    file_types=[".csv"],
                    type="filepath",
                    visible=False,
                )
                manual = gr.Dataframe(
                    value=[["name", "firma"], ["Ada", "Acme"], ["Lin", "Beispiel GmbH"]],
                    headers=None,
                    datatype="str",
                    row_count=(3, "dynamic"),
                    column_count=(2, "dynamic"),
                    label="Manual values · first row contains placeholder names",
                )
                preview = gr.Button("Preview expanded texts", variant="primary")
            gr.Markdown("### 3 · Review, run, and export")
            batch_table = gr.Dataframe(
                headers=["Row", "Expanded text", "Status", "Health", "Error"],
                datatype=["number", "str", "str", "str", "str"],
                interactive=False,
                label="Every expanded output and its health status",
            )
            estimate = gr.Markdown("Preview first to calculate row count and an evidence-based time estimate.")
            batch_rows = gr.State([])
            batch_id = gr.State("")
            with gr.Row():
                run = gr.Button("Queue all rows", variant="primary")
                cancel = gr.Button("Cancel remaining rows")
                retry = gr.Button("Retry failed rows only")
            batch_status = gr.Markdown()
            export = gr.File(label="ZIP with successful WAV files and all-row manifest")

        connect.click(refresh_profiles, [api_url], [profile, connection])
        refresh_voices.click(refresh_profiles, [api_url], [profile, connection])
        demo.load(refresh_profiles, [api_url], [profile, connection])
        mode.change(mode_guidance, [mode], [mode_help], queue=False)
        source_type.change(
            batch_source_visibility,
            [source_type],
            [pasted, csv_file, manual],
            queue=False,
        )
        create_voice.click(
            create_voice_profile,
            [api_url, voice_name, sample_language, sample_audio, sample_transcript],
            [profile, sample_status],
        )
        add_sample.click(
            add_voice_sample,
            [api_url, profile, sample_audio, sample_transcript],
            [profile, sample_status],
        )
        generate.click(
            generate_one,
            [api_url, text, profile, mode, seed, language],
            [audio, live_status, telemetry, generation_id],
        )
        flag.click(flag_output, [api_url, generation_id], [flag_status])
        ab_generate.click(
            generate_blind_pair,
            [api_url, text, profile, mode_one, mode_two, seed, language],
            [audio_a, audio_b, ab_telemetry, blind_key, reveal_result],
        )
        reveal.click(reveal_blind, [blind_key], [reveal_result])
        preview.click(
            preview_batch,
            [api_url, template, source_type, pasted, csv_file, manual, profile, mode],
            [batch_table, estimate, batch_rows],
        )
        run.click(
            run_batch,
            [api_url, batch_rows, profile, mode, seed, language],
            [batch_table, batch_status, export, batch_id, batch_rows],
        )
        cancel.click(cancel_batch, [api_url, batch_id], [batch_status], queue=False)
        retry.click(retry_failed, [api_url, batch_rows], [batch_table, batch_status, export, batch_rows])
    return demo


if __name__ == "__main__":
    build_app().queue(default_concurrency_limit=4).launch(
        server_name=os.environ.get("VOICEBOX_STUDIO_HOST", "127.0.0.1"),
        server_port=int(os.environ.get("VOICEBOX_STUDIO_PORT", "7860")),
        inbrowser=os.environ.get("VOICEBOX_STUDIO_INBROWSER", "1") == "1",
        theme=gr.themes.Soft(primary_hue="indigo", neutral_hue="slate"),
        css=STUDIO_CSS,
    )
