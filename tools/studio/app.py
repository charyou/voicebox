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
import wave
import zipfile
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import gradio as gr
import httpx
import numpy as np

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
:root { --studio-accent: #7c5cff; --studio-cyan: #42d3c8; }
.gradio-container { max-width: 1440px !important; margin: 0 auto !important; padding: 24px !important; }
.studio-hero { padding: 28px 30px; border: 1px solid rgba(124,92,255,.3); border-radius: 24px;
  background: radial-gradient(circle at 85% 0%, rgba(66,211,200,.2), transparent 34%),
    linear-gradient(135deg, rgba(124,92,255,.2), rgba(25,28,45,.1)); box-shadow: 0 18px 55px rgba(20,20,35,.12); }
.studio-section { border: 1px solid var(--border-color-primary); border-radius: 18px; padding: 18px !important;
  background: color-mix(in srgb, var(--block-background-fill) 94%, var(--studio-accent) 6%); }
.studio-runtime { border: 1px solid rgba(66,211,200,.34); border-radius: 16px; padding: 12px 16px !important;
  background: rgba(66,211,200,.06); }
.speaker-card { border-top: 3px solid var(--studio-accent) !important; border-radius: 16px !important; }
.mode-guide { min-height: 158px; }
.danger-note { border-left: 4px solid #dc3545; padding-left: 14px; }
.muted-copy { opacity: .82; }
.podcast-output audio { min-height: 56px; }
button.primary { box-shadow: 0 8px 24px rgba(124,92,255,.25); }
"""
TERMINAL_STATUSES = {"completed", "failed"}
POLL_SECONDS = 0.75
PODCAST_MAX_SECONDS = 20 * 60
_BATCHES: dict[str, dict[str, Any]] = {}
_BATCHES_LOCK = threading.Lock()
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_LOCK = threading.RLock()
_BACKEND_PROCESS: subprocess.Popen[bytes] | None = None
_BACKEND_LOG: Any = None
_BACKEND_DESCRIPTION = ""
_BACKEND_LAST_MESSAGE = "Backend has not been checked yet."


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
            [str(executable), "-c", "import fastapi, torch, uvicorn"],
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


def _python_bridge_environment(venv: Path) -> dict[str, str]:
    """Build the Windows import/DLL search path for a compatible detached venv."""
    site_packages = venv / "Lib" / "site-packages"
    python_paths = [site_packages]
    for candidate in (site_packages / "win32", site_packages / "win32" / "lib"):
        if candidate.is_dir():
            python_paths.append(candidate)

    binary_paths = [venv / "Scripts"]
    for candidate in (site_packages / "pywin32_system32", site_packages / "torch" / "lib"):
        if candidate.is_dir():
            binary_paths.append(candidate)

    environment = os.environ.copy()
    environment["VIRTUAL_ENV"] = str(venv)
    environment["PATH"] = os.pathsep.join(str(path) for path in binary_paths) + os.pathsep + environment.get("PATH", "")
    environment["PYTHONPATH"] = os.pathsep.join(str(path) for path in python_paths)
    environment["VOICEBOX_BACKEND_VARIANT"] = "rocm"
    return environment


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
        environment = _python_bridge_environment(venv)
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
    global _BACKEND_DESCRIPTION, _BACKEND_LOG, _BACKEND_PROCESS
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
    _BACKEND_PROCESS = None
    _BACKEND_DESCRIPTION = ""


atexit.register(_stop_started_backend)


def ensure_backend(base_url: str) -> str:
    """Start a missing loopback backend as a separate process."""
    global _BACKEND_DESCRIPTION, _BACKEND_LAST_MESSAGE, _BACKEND_LOG, _BACKEND_PROCESS
    if _backend_healthy(base_url):
        _BACKEND_LAST_MESSAGE = "Backend is already running."
        return _BACKEND_LAST_MESSAGE
    target = _local_backend_target(base_url)
    if target is None:
        _BACKEND_LAST_MESSAGE = "Remote/non-loopback backends are never started by Studio."
        return _BACKEND_LAST_MESSAGE

    with _BACKEND_LOCK:
        if _backend_healthy(base_url):
            _BACKEND_LAST_MESSAGE = "Backend is already running."
            return _BACKEND_LAST_MESSAGE
        if _BACKEND_PROCESS is None or _BACKEND_PROCESS.poll() is not None:
            launch = _discover_backend_launch(*target)
            if launch is None:
                _BACKEND_LAST_MESSAGE = (
                    "No usable backend launcher was found. Install the backend environment "
                    "or set VOICEBOX_BACKEND_COMMAND."
                )
                return _BACKEND_LAST_MESSAGE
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
                _BACKEND_LAST_MESSAGE = f"Backend start failed: {error}"
                return _BACKEND_LAST_MESSAGE
            _BACKEND_DESCRIPTION = launch.description
            if launch.warning:
                _BACKEND_DESCRIPTION += f". Warning: {launch.warning}"

        deadline = time.monotonic() + float(os.environ.get("VOICEBOX_BACKEND_START_TIMEOUT", "60"))
        while time.monotonic() < deadline:
            if _backend_healthy(base_url):
                _BACKEND_LAST_MESSAGE = f"Started {_BACKEND_DESCRIPTION} in a separate process."
                return _BACKEND_LAST_MESSAGE
            if _BACKEND_PROCESS.poll() is not None:
                _BACKEND_LAST_MESSAGE = (
                    f"Backend process exited with code {_BACKEND_PROCESS.returncode}. "
                    f"See {_BACKEND_LOG.name}."
                )
                return _BACKEND_LAST_MESSAGE
            time.sleep(0.5)
        _BACKEND_LAST_MESSAGE = f"Backend startup timed out. It may still be loading; see {_BACKEND_LOG.name}."
        return _BACKEND_LAST_MESSAGE


def backend_control_status(base_url: str) -> dict[str, Any]:
    process = _BACKEND_PROCESS
    return {
        "healthy": _backend_healthy(base_url),
        "managed": process is not None,
        "process_running": process is not None and process.poll() is None,
        "description": _BACKEND_DESCRIPTION or None,
        "message": _BACKEND_LAST_MESSAGE,
        "log_path": str(_BACKEND_LOG.name) if _BACKEND_LOG is not None else None,
    }


def restart_backend(base_url: str) -> str:
    """Gracefully stop the loopback API, then relaunch the preferred ROCm backend."""
    global _BACKEND_LAST_MESSAGE
    if _local_backend_target(base_url) is None:
        _BACKEND_LAST_MESSAGE = "Remote/non-loopback backends are never restarted by Studio."
        return _BACKEND_LAST_MESSAGE

    with _BACKEND_LOCK:
        if _backend_healthy(base_url):
            try:
                httpx.post(f"{base_url.rstrip('/')}/shutdown", timeout=3.0).raise_for_status()
            except httpx.HTTPError as error:
                _BACKEND_LAST_MESSAGE = f"Backend restart could not request a graceful shutdown: {error}"
                return _BACKEND_LAST_MESSAGE

            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline and _backend_healthy(base_url):
                time.sleep(0.25)
            if _backend_healthy(base_url):
                _BACKEND_LAST_MESSAGE = "Backend restart timed out while waiting for shutdown."
                return _BACKEND_LAST_MESSAGE

        _stop_started_backend()
        message = ensure_backend(base_url)
        if message.startswith("Started "):
            _BACKEND_LAST_MESSAGE = f"Restarted {message.removeprefix('Started ')}"
            return _BACKEND_LAST_MESSAGE
        if message == "Backend is already running.":
            _BACKEND_LAST_MESSAGE = "Restart completed; backend is healthy."
            return _BACKEND_LAST_MESSAGE
        return message


_ASSIST_MODULE: Any = None


def _assist_module() -> Any:
    """Load the dependency-free assistant module beside this launcher."""
    global _ASSIST_MODULE
    if _ASSIST_MODULE is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("voicebox_studio_assist", Path(__file__).with_name("assist.py"))
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _ASSIST_MODULE = module
    return _ASSIST_MODULE


_LAB_MODULE: Any = None


def _lab_module() -> Any:
    """Load the dependency-free Lab store module beside this launcher."""
    global _LAB_MODULE
    if _LAB_MODULE is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("voicebox_studio_lab_store", Path(__file__).with_name("lab_store.py"))
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _LAB_MODULE = module
    return _LAB_MODULE


_CREATOR_PACKAGE: Any = None


def _creator_package() -> Any:
    """Load the Creator package beside this launcher (``tools/studio/creator``, ADR-0009)."""
    global _CREATOR_PACKAGE
    if _CREATOR_PACKAGE is None:
        import importlib
        import importlib.util

        directory = Path(__file__).with_name("creator")
        spec = importlib.util.spec_from_file_location(
            "voicebox_studio_creator", directory / "__init__.py", submodule_search_locations=[str(directory)]
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        module.service = importlib.import_module("voicebox_studio_creator.service")
        _CREATOR_PACKAGE = module
    return _CREATOR_PACKAGE


def _fetch_generation_audio(base_url: str, generation_id: str) -> bytes:
    try:
        response = httpx.get(f"{base_url.rstrip('/')}/audio/{generation_id}", timeout=30)
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise RuntimeError(f"Voicebox audio {generation_id} unavailable: {error}") from error
    return response.content


def _backend_control_handler(
    base_url: str, token: str, assistant: Any = None, lab_store: Any = None, creator: Any = None
) -> type[BaseHTTPRequestHandler]:
    assist = _assist_module()
    assistant = assistant or assist.StudioAssistant(base_url)
    lab = _lab_module()
    store = lab_store or lab.LabStore()
    creator_holder: dict[str, Any] = {"service": creator}

    def creator_service() -> Any:
        # built on first use: the Creator needs numpy for audio, the supervisor must start without it
        if creator_holder["service"] is None:
            creator_holder["service"] = _creator_package().service.build(assistant, assist, base_url)
        return creator_holder["service"]

    class BackendControlHandler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            if self.headers.get("X-Voicebox-Studio-Token") == token:
                return True
            self._send(403, {"detail": "Invalid Studio supervisor token"})
            return False

        def _assist(self, operation) -> None:
            try:
                self._send(200, operation())
            except assist.AssistError as error:
                self._send(error.status, {"detail": str(error), "code": error.code})

        def _send_bytes(self, status: int, body: bytes, content_type: str, filename: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def _lab(self, method: str) -> bool:
            """Lab store routes (/lab/*); returns False when the path is not a Lab route."""
            from urllib.parse import parse_qs, unquote

            parsed = urlparse(self.path)
            parts = [unquote(part) for part in parsed.path.strip("/").split("/")]
            if not parts or parts[0] != "lab":
                return False
            parts = parts[1:]
            query = parse_qs(parsed.query)
            try:
                if method == "GET" and parts == ["version"]:
                    self._send(200, {"lab_store": lab.SCHEMA_VERSION, "features": list(lab.FEATURES), "root": str(store.root)})
                elif method == "GET" and parts == ["overview"]:
                    self._send(200, store.overview())
                elif method == "GET" and parts == ["evidence"]:
                    self._send(200, {"methods": store.evidence()})
                elif method == "GET" and parts == ["feedback"]:
                    self._send(200, {"events": store.all_feedback((query.get("since") or [None])[0])})
                elif method == "GET" and parts == ["sessions"]:
                    self._send(200, {"sessions": store.list_sessions()})
                elif len(parts) == 2 and parts[0] == "sessions":
                    if method == "GET":
                        self._send(200, store.session(parts[1]))
                    elif method == "PUT":
                        self._send(200, store.save_session(parts[1], self._json_body(limit=2_500_000)))
                    elif method == "DELETE":
                        store.delete_session(parts[1])
                        self._send(200, {"deleted": parts[1]})
                    else:
                        self._send(405, {"detail": "Method not allowed"})
                elif method == "POST" and parts == ["experiments"]:
                    self._send(200, store.create_experiment(self._json_body(limit=2_500_000)))
                elif len(parts) == 2 and parts[0] == "experiments":
                    if method == "GET":
                        self._send(200, store.experiment(parts[1]))
                    elif method == "PATCH":
                        self._send(200, store.update_experiment(parts[1], self._json_body(limit=2_500_000)))
                    else:
                        self._send(405, {"detail": "Method not allowed"})
                elif len(parts) == 3 and parts[0] == "experiments" and parts[2] == "feedback" and method == "POST":
                    body = self._json_body()
                    events = body.get("events") if isinstance(body.get("events"), list) else [body]
                    self._send(200, {"events": store.add_feedback(parts[1], events)})
                elif len(parts) == 3 and parts[0] == "experiments" and parts[2] == "report" and method == "GET":
                    name, payload = store.export_report(parts[1], lambda gid: _fetch_generation_audio(base_url, gid))
                    self._send_bytes(200, payload, "application/zip", name)
                elif len(parts) == 4 and parts[0] == "experiments" and parts[2] == "audio" and method == "GET":
                    path = store.take_audio(parts[1], parts[3])
                    # with HTTP Range, so a player can seek (a plain 200 makes Chromium jump back to the start)
                    self._send_file(path, mimetypes.guess_type(path.name)[0] or "audio/wav")
                else:
                    self._send(404, {"detail": "Not found"})
            except assist.AssistError as error:
                self._send(error.status, {"detail": str(error), "code": error.code})
            except Exception as error:  # noqa: BLE001 - every Lab failure must answer, never drop the socket
                status = getattr(error, "status", None)
                self._send(status if isinstance(status, int) else 500, {"detail": str(error) or type(error).__name__})
            return True

        def _send_file(self, path: Path, content_type: str, filename: str | None = None) -> None:
            """A file with HTTP Range support, so the browser can seek in long audio."""
            size = path.stat().st_size
            start, end = 0, size - 1
            header = self.headers.get("Range") or ""
            partial = False
            if header.startswith("bytes=") and "," not in header:
                first, _, last = header[6:].partition("-")
                try:
                    if first:
                        start = int(first)
                        end = min(int(last), size - 1) if last else size - 1
                    elif last:
                        start = max(0, size - int(last))
                    partial = True
                except ValueError:
                    partial = False
                if partial and (start > end or start >= size):
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            length = end - start + 1
            self.send_response(206 if partial else 200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            with path.open("rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = handle.read(min(262_144, remaining))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionError):
                        return  # the player moved on
                    remaining -= len(chunk)

        def _creator(self, method: str) -> bool:
            """Creator routes (/creator/*); returns False when the path is not a Creator route."""
            from urllib.parse import parse_qs, unquote

            parsed = urlparse(self.path)
            parts = [unquote(part) for part in parsed.path.strip("/").split("/")]
            if not parts or parts[0] != "creator":
                return False
            parts = parts[1:]
            query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            body = (lambda: self._json_body(limit=6_000_000)) if method in {"POST", "PATCH", "PUT"} else dict
            try:
                service = creator_service()
                count = len(parts)
                if method == "GET" and parts == ["version"]:
                    self._send(200, service.version())
                elif method == "GET" and parts == ["overview"]:
                    self._send(200, service.overview())
                elif parts == ["assistant"] and method in {"GET", "POST"}:
                    self._send(200, service.assistant_status() if method == "GET" else service.configure_assistant(body()))
                elif method == "GET" and parts == ["voices"]:
                    self._send(200, service.voices())
                elif parts == ["settings"] and method in {"GET", "PATCH"}:
                    self._send(200, service.settings() if method == "GET" else service.update_settings(body()))
                elif method == "POST" and parts == ["create"]:
                    self._send(200, service.create(body()))
                elif method == "PUT" and parts == ["books"]:
                    # a whole book as the raw body (EPUB, HTML, Markdown, text); ``name`` says what kind of file it is
                    length = int(self.headers.get("Content-Length") or 0)
                    if length > 80_000_000:
                        raise assist.AssistError("invalid_request", "This file is too large for a book (80 MB at most).", 413)
                    data = self.rfile.read(length) if length else b""
                    self._send(200, service.import_book(data, query.get("name", ""), {k: query[k] for k in ("title", "form", "language") if query.get(k)}))
                elif method == "GET" and parts == ["sounds"]:
                    self._send(200, service.sound_library())
                elif count == 3 and parts[0] == "sounds" and parts[2] == "audio" and method == "GET":
                    path = service.library_sound_path(parts[1])
                    self._send_file(path, mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                elif count == 2 and parts[0] == "sounds" and method == "DELETE":
                    self._send(200, service.delete_library_sound(parts[1]))
                elif method == "GET" and parts == ["jobs"]:
                    self._send(200, service.job_list(query.get("work")))
                elif count == 2 and parts[0] == "jobs" and method == "GET":
                    self._send(200, service.job(parts[1]))
                elif count == 3 and parts[0] == "jobs" and parts[2] == "cancel" and method == "POST":
                    self._send(200, service.cancel_job(parts[1]))
                elif count >= 2 and parts[0] == "works":
                    self._creator_work(service, method, parts[1], parts[2:], body, query)
                else:
                    self._send(404, {"detail": "Not found"})
            except assist.AssistError as error:
                self._send(error.status, {"detail": str(error), "code": error.code})
            except Exception as error:  # noqa: BLE001 - every Creator failure must answer, never drop the socket
                status = getattr(error, "status", None)
                self._send(status if isinstance(status, int) and 400 <= status < 600 else 500,
                           {"detail": str(error) or type(error).__name__, "code": getattr(error, "code", "error")})
            return True

        def _creator_work(self, service: Any, method: str, work: str, rest: list[str], body, query: dict[str, str]) -> None:
            count = len(rest)
            download = (lambda path: path.name) if query.get("download") else (lambda path: None)
            if count == 0:
                if method == "GET":
                    self._send(200, service.work(work))
                elif method == "PATCH":
                    self._send(200, service.update_work(work, body()))
                elif method == "DELETE":
                    self._send(200, service.delete_work(work, query))
                else:
                    self._send(405, {"detail": "Method not allowed"})
            elif rest and rest[0] == "history":
                self._creator_history(service, method, work, rest[1:], body)
            elif rest and rest[0] in {"moments", "shorts"}:
                self._creator_moments(service, method, work, rest, body, query)
            elif method == "GET" and rest == ["inventory"]:
                self._send(200, service.inventory(work, query.get("part") or None))
            elif method == "POST" and rest == ["duplicate"]:
                self._send(200, service.duplicate_work(work, body()))
            elif method == "POST" and rest == ["parts"]:
                self._send(200, service.add_part(work, body()))
            elif method == "POST" and rest == ["cast"]:
                self._send(200, service.cast(work, body()))
            elif rest == ["book"] and method in {"GET", "PATCH"}:
                self._send(200, service.book(work) if method == "GET" else service.update_book(work, body()))
            elif method == "POST" and rest == ["book", "read"]:
                self._send(200, service.read_book(work, body()))
            elif method == "POST" and rest == ["book", "auditions"]:
                self._send(200, service.audition_stagings(work, body()))
            elif method == "POST" and rest == ["book", "initials"]:
                self._send(200, service.fix_initials(work, body()))
            elif count == 3 and rest[:2] == ["book", "entries"] and method == "PATCH":
                self._send(200, service.update_entry(work, rest[2], body()))
            elif method == "POST" and rest == ["cast", "approve"]:
                self._send(200, service.approve_cast(work, body()))
            elif method == "POST" and rest == ["rules"]:
                self._send(200, service.add_rule(work, body()))
            elif method == "POST" and rest == ["rules", "apply"]:
                self._send(200, service.apply_rules(work, body()))
            elif count == 2 and rest[0] == "rules" and method in {"PATCH", "DELETE"}:
                self._send(200, service.update_rule(work, rest[1], body()) if method == "PATCH" else service.delete_rule(work, rest[1]))
            elif method == "POST" and rest == ["open"]:
                self._send(200, service.open_folder(work))
            elif rest == ["music"] and method == "PUT":
                # a music file as the raw body (the JSON body limit is for documents, not audio)
                length = int(self.headers.get("Content-Length") or 0)
                if length > 300_000_000:
                    raise assist.AssistError("invalid_request", "This file is too large (300 MB at most).", 413)
                data = self.rfile.read(length) if length else b""
                self._send(200, service.import_music(work, data, query.get("name", ""), query.get("title", ""), query.get("theme") or query.get("cue", ""), query.get("part", "")))
            elif rest == ["sounds"] and method == "PUT":
                # a sound file as the raw body, for the library and (with ``sound``) as that sound's recording
                length = int(self.headers.get("Content-Length") or 0)
                if length > 120_000_000:
                    raise assist.AssistError("invalid_request", "This file is too large for a sound (120 MB at most).", 413)
                data = self.rfile.read(length) if length else b""
                self._send(200, service.import_sound(work, data, query.get("name", ""), query.get("sound", ""), query.get("kind", ""), query.get("title", "")))
            elif rest == ["sounds", "find"] and method == "POST":
                self._send(200, service.find_sounds(work, body()))
            elif count == 2 and rest[0] == "sounds" and method in {"PATCH", "DELETE"}:
                self._send(200, service.update_sound(work, rest[1], body()) if method == "PATCH" else service.delete_sound(work, rest[1]))
            elif count == 3 and rest[0] == "sounds" and rest[2] == "use" and method == "POST":
                self._send(200, service.use_sound(work, rest[1], body()))
            elif count == 2 and rest[0] == "music" and method in {"PATCH", "DELETE"}:
                self._send(200, service.update_music(work, rest[1], body()) if method == "PATCH" else service.delete_music(work, rest[1]))
            elif count == 3 and rest[0] == "music" and rest[2] == "audio" and method == "GET":
                path = service.music_path(work, rest[1])
                self._send_file(path, mimetypes.guess_type(path.name)[0] or "application/octet-stream")
            elif method == "GET" and rest == ["heard"]:
                self._send(200, service.heard_summary(work))
            elif method == "POST" and rest == ["characters"]:
                self._send(200, service.add_character(work, body()))
            elif count == 2 and rest[0] == "characters":
                if method == "PATCH":
                    self._send(200, service.update_character(work, rest[1], body()))
                elif method == "DELETE":
                    self._send(200, service.delete_character(work, rest[1]))
                else:
                    self._send(405, {"detail": "Method not allowed"})
            elif count == 3 and rest[0] == "characters" and method == "POST" and rest[2] == "merge":
                self._send(200, service.merge_characters(work, rest[1], str(body().get("into") or "")))
            elif count == 3 and rest[0] == "characters" and method == "POST" and rest[2] == "candidates":
                self._send(200, service.more_voice_candidates(work, rest[1], body()))
            elif count == 5 and rest[0] == "characters" and rest[2] == "candidates" and rest[4] == "keep" and method == "POST":
                self._send(200, service.keep_voice_candidate(work, rest[1], rest[3]))
            elif count == 2 and rest[0] == "takes" and method == "GET":
                self._send_file(service.audition_path(work, rest[1].removesuffix(".wav")), "audio/wav")
            elif count >= 2 and rest[0] == "parts":
                part, tail = rest[1], rest[2:]
                if not tail:
                    if method == "GET":
                        self._send(200, service.part(work, part))
                    elif method == "PATCH":
                        self._send(200, service.update_part(work, part, body()))
                    elif method == "DELETE":
                        self._send(200, service.delete_part(work, part, query))
                    else:
                        self._send(405, {"detail": "Method not allowed"})
                elif len(tail) == 1 and method == "POST":
                    actions = {
                        "interpret": lambda: service.interpret(work, part, body()),
                        "tidy": lambda: service.tidy(work, part, body()),
                        "score": lambda: service.update_score(work, part, body()),
                        "sound": lambda: service.update_soundscape(work, part, body()),
                        "rewrite": lambda: service.rewrite(work, part, body()),
                        "produce": lambda: service.produce(work, part, body()),
                        "cut": lambda: service.recut(work, part),
                        "revise": lambda: service.revise(work, part, body()),
                        "apply": lambda: service.apply_revision(work, part, body()),
                        "export": lambda: service.export(work, part, body()),
                        "video": lambda: service.export_video(work, part, body()),
                        "segments": lambda: service.update_segments(work, part, body()),
                        "brackets": lambda: service.brackets(work, part, body()),
                        "heard": lambda: service.heard(work, part, body()),
                        "open": lambda: service.open_folder(work, part),
                        "prepare": lambda: service.prepare(work, part, body()),
                        "preview": lambda: service.preview(work, part, body()),
                        "approve": lambda: service.approve_part(work, part, body()),
                    }
                    action = actions.get(tail[0])
                    if action is None:
                        self._send(404, {"detail": "Not found"})
                    else:
                        self._send(200, action())
                elif tail == ["score", "idea"] and method == "POST":
                    self._send(200, service.score_idea(work, part, body()))
                elif tail == ["sound", "idea"] and method == "POST":
                    self._send(200, service.sound_idea(work, part, body()))
                elif len(tail) == 3 and tail[0] == "segments" and method == "POST" and tail[2] in {"split", "merge"}:
                    self._send(200, service.split_segment(work, part, tail[1], body()) if tail[2] == "split" else service.merge_segment(work, part, tail[1]))
                elif tail == ["cuts"] and method == "GET":
                    self._send(200, service.cuts(work, part))
                elif len(tail) == 2 and tail[0] == "cuts" and method == "GET":
                    self._send(200, service.cut(work, part, tail[1]))
                elif len(tail) == 4 and tail[0] == "cuts" and tail[2] == "files" and method == "GET":
                    path = service.cut_file(work, part, tail[1], tail[3])
                    self._send_file(path, mimetypes.guess_type(path.name)[0] or "application/octet-stream", download(path))
                elif len(tail) == 4 and tail[0] == "cuts" and tail[2] == "files" and method == "DELETE":
                    self._send(200, service.delete_export(work, part, tail[1], tail[3]))
                else:
                    self._send(404, {"detail": "Not found"})
            else:
                self._send(404, {"detail": "Not found"})

        def _creator_moments(self, service: Any, method: str, work: str, rest: list[str], body, query: dict[str, str]) -> None:
            """Moments and shorts of a work (ADR-0019)."""
            count = len(rest)
            download = (lambda path: path.name) if query.get("download") else (lambda path: None)
            if rest == ["moments"] and method == "GET":
                self._send(200, service.moments_view(work, query.get("part") or None) if not query.get("marks") else service.moment_marks(work, query["marks"]))
            elif rest == ["moments"] and method == "POST":
                self._send(200, service.add_moment(work, body()))
            elif rest == ["moments", "find"] and method == "POST":
                self._send(200, service.find_moments(work, body()))
            elif rest == ["moments", "style"] and method == "PATCH":
                self._send(200, service.update_style(work, body()))
            elif count == 3 and rest[:2] == ["moments", "ideas"] and method == "PATCH":
                self._send(200, service.update_idea(work, rest[2], body()))
            elif count == 2 and rest[0] == "moments" and method in {"PATCH", "DELETE"}:
                self._send(200, service.update_moment(work, rest[1], body()) if method == "PATCH" else service.delete_moment(work, rest[1]))
            elif count == 3 and rest[0] == "moments" and rest[2] == "audio" and method == "GET":
                self._send_file(service.moment_audio(work, rest[1]), "audio/wav")
            elif rest == ["shorts"] and method == "POST":
                self._send(200, service.create_short(work, body()))
            elif count == 2 and rest[0] == "shorts":
                if method == "GET":
                    self._send(200, service.short_view(work, rest[1]))
                elif method == "PATCH":
                    self._send(200, service.update_short(work, rest[1], body()))
                elif method == "DELETE":
                    self._send(200, service.delete_short(work, rest[1]))
                else:
                    self._send(405, {"detail": "Method not allowed"})
            elif count == 3 and rest[0] == "shorts" and method == "POST":
                actions = {
                    "render": lambda: service.render_view(work, rest[1], body()),
                    "undo": lambda: service.undo_short(work, rest[1], "undo"),
                    "redo": lambda: service.undo_short(work, rest[1], "redo"),
                    "refresh": lambda: service.refresh_short(work, rest[1], body()),
                    "keep": lambda: service.keep_short_recordings(work, rest[1], body()),
                    "duplicate": lambda: service.duplicate_short(work, rest[1], body()),
                    "export": lambda: service.export_short(work, rest[1], body()),
                    "video": lambda: service.short_video(work, rest[1], body()),
                }
                action = actions.get(rest[2])
                if action is None:
                    self._send(404, {"detail": "Not found"})
                else:
                    self._send(200, action())
            elif count == 5 and rest[0] == "shorts" and rest[2] == "clips" and rest[4] == "words" and method == "GET":
                self._send(200, service.clip_words(work, rest[1], rest[3]))
            elif count == 6 and rest[0] == "shorts" and rest[2] == "cuts" and rest[4] == "files" and method == "GET":
                path = service.short_file(work, rest[1], rest[3], rest[5])
                self._send_file(path, mimetypes.guess_type(path.name)[0] or "application/octet-stream", download(path))
            else:
                self._send(404, {"detail": "Not found"})

        def _creator_history(self, service: Any, method: str, work: str, rest: list[str], body) -> None:
            """Versions, undo/redo and selective restore of a work (ADR-0014)."""
            if method == "GET" and not rest:
                self._send(200, service.history_view(work))
            elif method == "GET" and rest == ["voices"]:
                self._send(200, service.earlier_voices(work))
            elif method == "POST" and rest == ["versions"]:
                self._send(200, service.save_version(work, body()))
            elif len(rest) == 2 and rest[0] == "versions" and method in {"PATCH", "DELETE"}:
                self._send(200, service.update_version(work, rest[1], body()) if method == "PATCH" else service.delete_version(work, rest[1]))
            elif len(rest) == 3 and rest[0] == "versions" and rest[2] == "diff" and method == "GET":
                self._send(200, service.version_diff(work, rest[1]))
            elif method == "POST" and rest == ["restore"]:
                self._send(200, service.restore(work, body()))
            elif method == "POST" and rest in (["undo"], ["redo"]):
                self._send(200, service.undo(work, rest[0]))
            else:
                self._send(404, {"detail": "Not found"})

        def _json_body(self, limit: int = 256_000) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length > limit:
                raise assist.AssistError("invalid_request", "Request body too large.", 413)
            try:
                value = json.loads(self.rfile.read(length) or b"{}")
            except ValueError as error:
                raise assist.AssistError("invalid_request", "Request body must be JSON.") from error
            return value if isinstance(value, dict) else {}

        def do_GET(self) -> None:
            if not self._authorized():
                return
            if self._lab("GET") or self._creator("GET"):
                return
            path = self.path.rstrip("/")
            if path == "/assist/status":
                self._assist(assistant.status)
                return
            if path != "/status":
                self._send(404, {"detail": "Not found"})
                return
            self._send(200, backend_control_status(base_url))

        def do_PUT(self) -> None:
            if self._authorized() and not self._lab("PUT") and not self._creator("PUT"):
                self._send(404, {"detail": "Not found"})

        def do_PATCH(self) -> None:
            if self._authorized() and not self._lab("PATCH") and not self._creator("PATCH"):
                self._send(404, {"detail": "Not found"})

        def do_DELETE(self) -> None:
            if self._authorized() and not self._lab("DELETE") and not self._creator("DELETE"):
                self._send(404, {"detail": "Not found"})

        def do_POST(self) -> None:
            if not self._authorized():
                return
            if self._lab("POST") or self._creator("POST"):
                return
            action = self.path.rstrip("/")
            if action.startswith("/assist/"):
                routes = {
                    "/assist/chatgpt/sign-in": lambda: assistant.chatgpt.begin_sign_in(),
                    "/assist/chatgpt/sign-out": lambda: (assistant.chatgpt.sign_out(), assistant.status())[1],
                    "/assist/chatgpt/model": lambda: (assistant.chatgpt.set_model(self._json_body().get("model")), assistant.status())[1],
                    "/assist/complete": lambda: assistant.complete(self._json_body()),
                }
                operation = routes.get(action)
                if operation is None:
                    self._send(404, {"detail": "Not found"})
                    return
                self._assist(operation)
                return
            if action == "/start":
                message = ensure_backend(base_url)
            elif action == "/restart":
                message = restart_backend(base_url)
            else:
                self._send(404, {"detail": "Not found"})
                return
            self._send(200, {**backend_control_status(base_url), "message": message})

        def log_message(self, _format: str, *_args: Any) -> None:
            return

    return BackendControlHandler


def start_backend_control_server(base_url: str, token: str) -> ThreadingHTTPServer:
    """Start the token-protected loopback supervisor used by the React Studio."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _backend_control_handler(base_url, token))
    threading.Thread(target=server.serve_forever, name="voicebox-studio-supervisor", daemon=True).start()
    return server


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

    def generate_qwen_batch(
        self,
        *,
        rows: list[dict[str, Any]],
        batch_size: int,
        mode: str,
        seed: int,
    ) -> dict[str, Any]:
        return self._json(
            "POST",
            "/generate/qwen-batch",
            json={
                "items": [
                    {
                        "profile_id": row["profile_id"],
                        "text": row["text"],
                        "language": row["language"],
                        "seed": seed,
                    }
                    for row in rows
                ],
                "batch_size": int(batch_size),
                "model_size": "1.7B",
                "optimization_mode": mode,
                "normalize": True,
                "sort_by_length": True,
            },
        )

    def cancel_qwen_batch(self, batch_id: str, generation_ids: list[str]) -> dict[str, Any]:
        return self._json(
            "POST",
            f"/generate/qwen-batch/{batch_id}/cancel",
            json={"generation_ids": generation_ids},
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
        (
            f"**Serving process:** PID {runtime.get('process_id') or 'unavailable'} · model tensor "
            f"`{runtime.get('model_device') or 'not loaded'}` · HIP "
            f"`{runtime.get('hip_version') or 'none'}`"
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
        "**Batching state:** bounded Qwen tensor batching **ON** · length sorting **ON**",
        "Rows share one prepared voice and are restored to their original order for export.",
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


def _run_rows(
    client: VoiceboxClient,
    batch_id: str,
    rows: list[dict[str, Any]],
    profile_id: str,
    mode: str,
    seed: int,
    language: str,
    batch_size: int,
):
    payload = [dict(row, profile_id=profile_id, language=language) for row in rows]
    try:
        queued = client.generate_qwen_batch(
            rows=payload,
            batch_size=batch_size,
            mode=mode,
            seed=seed,
        )
        with _BATCHES_LOCK:
            if batch_id in _BATCHES:
                _BATCHES[batch_id]["backend_batch_id"] = queued["batch_id"]
        for row, generation in zip(rows, queued["generations"], strict=True):
            row.update(
                status=generation.get("status", "queued"),
                generation_id=generation["id"],
                error=None,
                health="pending",
            )
    except (RuntimeError, httpx.HTTPError) as error:
        for row in rows:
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
            with _BATCHES_LOCK:
                backend_batch_id = _BATCHES.get(batch_id, {}).get("backend_batch_id")
            if backend_batch_id:
                try:
                    client.cancel_qwen_batch(backend_batch_id, list(pending))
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


def run_batch(
    base_url: str,
    rows: list[dict[str, Any]],
    profile_id: str,
    mode: str,
    seed: float,
    language: str,
    batch_size: float,
):
    if not rows:
        raise gr.Error("Preview a batch first.")
    if not profile_id:
        raise gr.Error("Choose a profile.")
    rows = [dict(row) for row in rows]
    batch_id = _register_batch(rows)
    client = VoiceboxClient(base_url)
    try:
        expectation = _estimate(client, profile_id, mode, rows)
        for current in _run_rows(
            client,
            batch_id,
            rows,
            profile_id,
            mode,
            int(seed),
            language,
            int(batch_size),
        ):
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
        backend_batch_id = batch.get("backend_batch_id")
    client = VoiceboxClient(base_url)
    try:
        if backend_batch_id:
            client.cancel_qwen_batch(backend_batch_id, list(filter(None, ids)))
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


def refresh_runtime_panel(base_url: str) -> str:
    """Independent poller so ROCm telemetry remains visible during inference."""
    client = VoiceboxClient(base_url)
    try:
        runtime = _safe_runtime_metrics(client)
        return "### Live ROCm runtime\n\n" + "\n\n".join(_runtime_lines(runtime))
    finally:
        client.close()


def refresh_podcast_profiles(base_url: str):
    try:
        choices, first = _profile_choices(base_url)
        updates = [gr.update(choices=choices, value=first)]
        updates.extend(gr.update(choices=choices, value=None) for _ in range(3))
        return (*updates, f"{len(choices)} cloned voice profile(s) available for speakers.")
    except (RuntimeError, httpx.HTTPError) as error:
        empty = tuple(gr.update(choices=[], value=None) for _ in range(4))
        return (*empty, f"Could not load podcast voices: {error}")


def podcast_source_visibility(source_type: str):
    return (
        gr.update(visible=source_type == "Paste transcript"),
        gr.update(visible=source_type == "CSV upload"),
    )


def _split_podcast_turn(text: str, max_chars: int = 800) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return [cleaned]
    sentences = [part.strip() for part in re.split(r"(?<=[.!?…])\s+", cleaned) if part.strip()]
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.extend(
                sentence[start : start + max_chars].strip()
                for start in range(0, len(sentence), max_chars)
            )
        elif not current:
            current = sentence
        elif len(current) + 1 + len(sentence) <= max_chars:
            current += " " + sentence
        else:
            chunks.append(current)
            current = sentence
    if current:
        chunks.append(current)
    return chunks


def _podcast_speakers(
    names: list[str],
    roles: list[str],
    voices: list[str | None],
    host_slot: str,
) -> list[dict[str, Any]]:
    speakers = []
    for index, (name, role, voice) in enumerate(zip(names, roles, voices, strict=True), start=1):
        name = name.strip()
        if not name:
            continue
        if not voice:
            raise ValueError(f"Choose a Voicebox voice for speaker {index} ({name}).")
        speakers.append(
            {
                "slot": f"S{index}",
                "name": name,
                "role": role.strip() or "Guest",
                "profile_id": voice,
                "host": host_slot == f"Speaker {index}",
            }
        )
    if not speakers:
        raise ValueError("Configure at least one speaker.")
    if len({speaker["name"].casefold() for speaker in speakers}) != len(speakers):
        raise ValueError("Speaker names must be unique.")
    if not any(speaker["host"] for speaker in speakers):
        raise ValueError("The selected host slot must contain a configured speaker.")
    return speakers


def _podcast_source_rows(
    source_type: str,
    pasted: str,
    csv_path: str | None,
) -> list[dict[str, str]]:
    if source_type == "CSV upload":
        rows = _rows_from_csv(csv_path)
        required = {"speaker", "text"}
        missing = required - set(rows[0] if rows else {})
        if missing:
            raise ValueError("Podcast CSV is missing column(s): " + ", ".join(sorted(missing)))
        return rows

    rows = []
    for line_number, line in enumerate(pasted.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        match = re.match(r"^(?:\[([^\]]+)\]|([^:|]+))\s*[:|]\s*(.+)$", line)
        if not match:
            raise ValueError(
                f"Line {line_number} must look like '[Speaker]: text' or 'Speaker | text'."
            )
        rows.append(
            {
                "order": str(len(rows) + 1),
                "speaker": (match.group(1) or match.group(2)).strip(),
                "text": match.group(3).strip(),
                "pause_ms": "350",
                "language": "",
            }
        )
    return rows


def build_podcast_prompt(
    base_url: str,
    topic: str,
    target_length: str,
    tone: str,
    host_slot: str,
    *speaker_fields: str | None,
) -> str:
    names = [str(value or "") for value in speaker_fields[:4]]
    roles = [str(value or "") for value in speaker_fields[4:8]]
    voices = list(speaker_fields[8:12])
    speakers = _podcast_speakers(names, roles, voices, host_slot)
    client = VoiceboxClient(base_url)
    try:
        profile_names = {item["id"]: item["name"] for item in client.profiles()}
    finally:
        client.close()
    setup = "\n".join(
        f"- {speaker['slot']} / {speaker['name']}: role={speaker['role']}; "
        f"host={'yes' if speaker['host'] else 'no'}; "
        f"Voicebox voice={profile_names.get(speaker['profile_id'], speaker['profile_id'])}"
        for speaker in speakers
    )
    names_text = ", ".join(speaker["name"] for speaker in speakers)
    return f"""Create a complete podcast transcript for direct Voicebox/Qwen3-TTS rendering.

Topic: {topic.strip() or 'Define a focused topic from the conversation context.'}
Target length: {target_length.strip() or '10 minutes'}
Tone and format: {tone.strip() or 'Modern, natural, concise, with clear handoffs.'}

Speaker setup:
{setup}

Output only UTF-8 CSV inside one code block. Use exactly these columns:
order,speaker,text,pause_ms,language

Rules:
- speaker must be one of: {names_text}
- one row is one natural speaking turn; keep each turn below 800 characters
- language must be a Voicebox code such as de or en
- pause_ms should normally be 200-650; use larger pauses only for section transitions
- preserve a coherent arc: cold open, introduction, substantive sections, recap, closing
- let the host guide transitions and give every configured speaker a role-appropriate voice
- write spoken text only: no markdown, stage directions, or sound-effect notation in text cells
- quote and escape CSV fields correctly, especially commas and line breaks
"""


def prepare_podcast(
    base_url: str,
    source_type: str,
    pasted: str,
    csv_path: str | None,
    topic: str,
    target_length: str,
    tone: str,
    default_language: str,
    host_slot: str,
    *speaker_fields: str | None,
):
    try:
        names = [str(value or "") for value in speaker_fields[:4]]
        roles = [str(value or "") for value in speaker_fields[4:8]]
        voices = list(speaker_fields[8:12])
        speakers = _podcast_speakers(names, roles, voices, host_slot)
        aliases = {}
        for speaker in speakers:
            aliases[speaker["slot"].casefold()] = speaker
            aliases[speaker["name"].casefold()] = speaker
        source_rows = _podcast_source_rows(source_type, pasted, csv_path)
        if not source_rows:
            raise ValueError("Add at least one podcast turn.")
        source_rows.sort(key=lambda row: int(row.get("order") or 0))
        prepared = []
        for source_index, source in enumerate(source_rows, start=1):
            speaker_key = str(source.get("speaker") or "").strip().casefold()
            speaker = aliases.get(speaker_key)
            if speaker is None:
                raise ValueError(f"Unknown speaker in row {source_index}: {source.get('speaker')}")
            try:
                pause_ms = min(3000, max(0, int(source.get("pause_ms") or 350)))
            except ValueError as error:
                raise ValueError(f"Invalid pause_ms in row {source_index}.") from error
            chunks = _split_podcast_turn(str(source.get("text") or ""))
            if not chunks or not chunks[0]:
                raise ValueError(f"Podcast row {source_index} has no spoken text.")
            for chunk_index, chunk in enumerate(chunks):
                prepared.append(
                    {
                        "order": len(prepared) + 1,
                        "source_order": source_index,
                        "speaker": speaker["name"],
                        "role": speaker["role"],
                        "host": speaker["host"],
                        "profile_id": speaker["profile_id"],
                        "text": chunk,
                        "language": str(source.get("language") or default_language).strip().lower(),
                        "pause_ms": pause_ms if chunk_index == len(chunks) - 1 else 120,
                        "status": "ready",
                        "generation_id": None,
                    }
                )
        prompt = build_podcast_prompt(
            base_url,
            topic,
            target_length,
            tone,
            host_slot,
            *speaker_fields,
        )
        table = [
            [row["order"], row["speaker"], row["text"], row["language"], row["pause_ms"], row["status"]]
            for row in prepared
        ]
        summary = (
            f"**Ready:** {len(prepared)} render chunks from {len(source_rows)} turns · "
            f"{len(speakers)} speaker(s) · sentence-aware cap 800 chars · order preserved after batching."
        )
        return table, summary, prepared, prompt
    except (ValueError, RuntimeError, OSError, csv.Error, httpx.HTTPError) as error:
        return [], f"Podcast validation failed: {error}", [], ""


def _stitch_podcast(
    client: VoiceboxClient,
    rows: list[dict[str, Any]],
) -> tuple[str, str]:
    output_dir = Path(tempfile.mkdtemp(prefix="voicebox-studio-podcast-"))
    audio_dir = output_dir / "turns"
    audio_dir.mkdir(parents=True, exist_ok=True)
    segments: list[tuple[np.ndarray, int]] = []
    sample_rate: int | None = None
    for row in sorted(rows, key=lambda item: int(item["order"])):
        path = client.download_audio(
            row["generation_id"],
            audio_dir / f"turn-{int(row['order']):04d}-{row['speaker']}.wav",
        )
        with wave.open(str(path), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2:
                raise ValueError("Podcast stitching currently requires mono 16-bit Voicebox WAV output.")
            current_rate = source.getframerate()
            if sample_rate is None:
                sample_rate = current_rate
            elif current_rate != sample_rate:
                raise ValueError("Podcast turns have mismatched sample rates.")
            audio = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").copy()
        fade = min(len(audio) // 2, int(current_rate * 0.008))
        if fade:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            audio[:fade] = (audio[:fade].astype(np.float32) * ramp).astype(np.int16)
            audio[-fade:] = (audio[-fade:].astype(np.float32) * ramp[::-1]).astype(np.int16)
        segments.append((audio, int(row["pause_ms"])))
    if sample_rate is None:
        raise ValueError("No completed podcast audio was available to stitch.")
    joined: list[np.ndarray] = []
    for index, (audio, pause_ms) in enumerate(segments):
        joined.append(audio)
        if index + 1 < len(segments) and pause_ms:
            joined.append(np.zeros(round(sample_rate * pause_ms / 1000), dtype=np.int16))
    podcast = np.concatenate(joined)
    podcast_path = output_dir / "podcast.wav"
    with wave.open(str(podcast_path), "wb") as destination:
        destination.setnchannels(1)
        destination.setsampwidth(2)
        destination.setframerate(sample_rate)
        destination.writeframes(podcast.astype("<i2", copy=False).tobytes())

    transcript_path = output_dir / "transcript.csv"
    with transcript_path.open("w", encoding="utf-8-sig", newline="") as destination:
        writer = csv.DictWriter(
            destination,
            fieldnames=["order", "speaker", "role", "host", "text", "pause_ms", "language", "generation_id"],
        )
        writer.writeheader()
        writer.writerows({key: row.get(key) for key in writer.fieldnames} for row in rows)
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    zip_path = output_dir / "voicebox-podcast.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(podcast_path, "podcast.wav")
        archive.write(transcript_path, "transcript.csv")
        archive.write(manifest_path, "manifest.json")
        for path in sorted(audio_dir.glob("*.wav")):
            archive.write(path, f"turns/{path.name}")
    return str(podcast_path), str(zip_path)


def run_podcast(
    base_url: str,
    rows: list[dict[str, Any]],
    batch_size: float,
    mode: str,
    seed: float,
):
    if not rows:
        raise gr.Error("Validate a podcast transcript first.")
    rows = [dict(row) for row in rows]
    client = VoiceboxClient(base_url)
    started = time.monotonic()
    try:
        queued = client.generate_qwen_batch(
            rows=rows,
            batch_size=int(batch_size),
            mode=mode,
            seed=int(seed),
        )
        for row, generation in zip(rows, queued["generations"], strict=True):
            row["generation_id"] = generation["id"]
            row["status"] = generation.get("status", "queued")
        batch_state = {
            "batch_id": queued["batch_id"],
            "generation_ids": [row["generation_id"] for row in rows],
        }
        while True:
            terminal = 0
            for row in rows:
                current = client.generation(row["generation_id"])
                row["status"] = current.get("status", "unknown")
                row["error"] = current.get("error")
                row["runtime_events"] = current.get("runtime_events") or []
                row["performance"] = current.get("performance")
                terminal += row["status"] in TERMINAL_STATUSES
            table = [
                [row["order"], row["speaker"], row["text"], row["language"], row["pause_ms"], row["status"]]
                for row in rows
            ]
            elapsed = time.monotonic() - started
            status = (
                f"### Rendering podcast · {terminal}/{len(rows)} terminal\n\n"
                f"Real Qwen tensor batches: **B{int(batch_size)}** · mode **{mode}** · "
                f"elapsed **{elapsed / 60:.1f} min** · hard limit **20 min**\n\n"
                + "\n\n".join(_runtime_lines(_safe_runtime_metrics(client)))
            )
            yield None, None, table, status, rows, batch_state
            if terminal == len(rows):
                break
            if elapsed >= PODCAST_MAX_SECONDS:
                cancellation = client.cancel_qwen_batch(
                    batch_state["batch_id"],
                    batch_state["generation_ids"],
                )
                status += (
                    "\n\n**Stopped at the 20-minute limit.** "
                    f"{cancellation.get('message', 'Cancellation requested.')} The serial GPU slot remains "
                    "held until any in-flight tensor call returns."
                )
                yield None, None, table, status, rows, batch_state
                return
            time.sleep(POLL_SECONDS)
        failed = [row for row in rows if row["status"] != "completed"]
        if failed:
            status += f"\n\n**Stopped:** {len(failed)} turn(s) failed; no incomplete master WAV was assembled."
            yield None, None, table, status, rows, batch_state
            return
        podcast_path, zip_path = _stitch_podcast(client, rows)
        status += "\n\n**Complete:** ordered master WAV, source turns, transcript CSV, and manifest are ready."
        yield podcast_path, zip_path, table, status, rows, batch_state
    finally:
        client.close()


def cancel_podcast(base_url: str, batch_state: dict[str, Any] | None) -> str:
    if not batch_state:
        return "No active podcast batch."
    client = VoiceboxClient(base_url)
    try:
        response = client.cancel_qwen_batch(
            batch_state["batch_id"],
            batch_state["generation_ids"],
        )
        return response.get("message", "Podcast cancellation requested.")
    except (RuntimeError, httpx.HTTPError) as error:
        return f"Cancellation failed: {error}"
    finally:
        client.close()


def build_app() -> gr.Blocks:
    with gr.Blocks(title="Voicebox Studio") as demo:
        gr.Markdown(
            "# Voicebox Studio · AMD Lab\n"
            "Create multi-speaker podcasts, render true Qwen batches, compare execution modes, and inspect "
            "the active ROCm runtime—without loading a second model or creating a second voice store.",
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

        live_runtime = gr.Markdown(
            "### Live ROCm runtime\n\nConnecting …",
            elem_classes=["studio-runtime"],
        )
        runtime_timer = gr.Timer(value=1.5, active=True)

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

        with gr.Tab("Podcast studio"):
            gr.Markdown(
                "## Multi-speaker podcast\n"
                "Map up to four roles to cloned voices, paste a transcript or upload CSV, then render "
                "length-bucketed B1/B2/B4 tensors. The master WAV is rebuilt in script order with per-turn pauses."
            )
            with gr.Group(elem_classes=["studio-section"]):
                with gr.Row():
                    podcast_topic = gr.Textbox(
                        label="Topic",
                        placeholder="What should the episode explore?",
                        scale=3,
                    )
                    podcast_length = gr.Textbox(label="Target length", value="10–15 minutes", scale=1)
                podcast_tone = gr.Textbox(
                    label="Tone & format",
                    value="Natural expert conversation, clear structure, short cold open, practical conclusion.",
                    lines=2,
                )
                podcast_host = gr.Radio(
                    ["Speaker 1", "Speaker 2", "Speaker 3", "Speaker 4"],
                    value="Speaker 1",
                    label="Host",
                )

            speaker_names = []
            speaker_roles = []
            speaker_voices = []
            speaker_defaults = [
                ("Maya", "Host · guides sections and transitions"),
                ("Jonas", "Guest · subject-matter expert"),
                ("", "Guest or co-host"),
                ("", "Guest or correspondent"),
            ]
            for row_start in range(0, len(speaker_defaults), 2):
                with gr.Row(equal_height=True):
                    for offset, defaults in enumerate(speaker_defaults[row_start : row_start + 2]):
                        index = row_start + offset + 1
                        with gr.Column(elem_classes=["studio-section", "speaker-card"]):
                            gr.Markdown(f"### Speaker {index}")
                            speaker_names.append(
                                gr.Textbox(label="Name", value=defaults[0], placeholder=f"Speaker {index}")
                            )
                            speaker_roles.append(gr.Textbox(label="Role", value=defaults[1], lines=2))
                            speaker_voices.append(
                                gr.Dropdown(label="Cloned Voicebox voice", choices=[], interactive=True)
                            )
            podcast_voice_status = gr.Markdown()

            with gr.Group(elem_classes=["studio-section"]):
                with gr.Row():
                    make_prompt = gr.Button("Build LLM transcript prompt")
                    copy_prompt = gr.Button("Copy prompt to clipboard", variant="primary")
                podcast_prompt = gr.Textbox(
                    label="LLM-ready prompt · topic, length, roles, host, and selected voices",
                    lines=12,
                )

            with gr.Group(elem_classes=["studio-section"]):
                gr.Markdown(
                    "### Transcript input\n"
                    "Recommended CSV: `order,speaker,text,pause_ms,language`. For quick tests, paste one turn per "
                    "line as `[Maya]: text`. Turns above 800 characters are sentence-chunked automatically."
                )
                podcast_source = gr.Radio(
                    ["Paste transcript", "CSV upload"],
                    value="Paste transcript",
                    label="Input format",
                )
                podcast_paste = gr.Textbox(
                    label="Speaker-labelled transcript",
                    value=(
                        "[Maya]: Willkommen bei Voicebox Studio. Heute testen wir einen echten Mehrsprecher-Podcast.\n"
                        "[Jonas]: Entscheidend ist, dass die Stimmen warm bleiben und die Reihenfolge nach dem Batch wieder stimmt.\n"
                        "[Maya]: Genau. Danach hören wir uns den automatisch zusammengesetzten Master an."
                    ),
                    lines=8,
                )
                podcast_csv = gr.File(
                    label="UTF-8 CSV",
                    file_types=[".csv"],
                    type="filepath",
                    visible=False,
                )
                with gr.Row():
                    podcast_language = gr.Dropdown(LANGUAGES, value="de", label="Default language")
                    podcast_batch_size = gr.Radio([1, 2, 4], value=2, label="Tensor batch size")
                    podcast_mode = gr.Radio(
                        [("Safe · Upstream", "upstream"), ("Fast research · Graph + guard", "graph")],
                        value="upstream",
                        label="Qwen mode",
                    )
                    podcast_seed = gr.Number(value=42, precision=0, label="Shared batch seed")
                prepare_podcast_button = gr.Button("Validate & preview render plan", variant="primary")
                podcast_summary = gr.Markdown(
                    "Upstream is the safe default. Graph remains research-only: the duration guard catches "
                    "runaways, but it cannot detect the two known normal-duration semantic omissions."
                )
                podcast_table = gr.Dataframe(
                    headers=["Order", "Speaker", "Text", "Language", "Pause ms", "Status"],
                    datatype=["number", "str", "str", "str", "number", "str"],
                    interactive=False,
                )
                podcast_rows = gr.State([])
                podcast_batch_state = gr.State(None)
                with gr.Row():
                    render_podcast = gr.Button("Render & auto-stitch podcast", variant="primary", size="lg")
                    stop_podcast = gr.Button("Stop batch")
                podcast_status = gr.Markdown(elem_classes=["studio-runtime"])
                podcast_audio = gr.Audio(
                    label="Ordered podcast master",
                    type="filepath",
                    elem_classes=["podcast-output"],
                )
                podcast_export = gr.File(label="ZIP · master WAV, turns, CSV, and manifest")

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
                "Create many texts from one template and one prepared voice. Rows are length-bucketed and sent "
                "through real bounded Qwen tensor batches in the shared GPU queue."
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
                template_batch_size = gr.Radio([1, 2, 4], value=2, label="Tensor batch size")
                run = gr.Button("Queue all rows", variant="primary")
                cancel = gr.Button("Cancel remaining rows")
                retry = gr.Button("Retry failed rows only")
            batch_status = gr.Markdown()
            export = gr.File(label="ZIP with successful WAV files and all-row manifest")

        connect.click(refresh_profiles, [api_url], [profile, connection])
        refresh_voices.click(refresh_profiles, [api_url], [profile, connection])
        startup = demo.load(refresh_profiles, [api_url], [profile, connection])
        connect.click(
            refresh_podcast_profiles,
            [api_url],
            [*speaker_voices, podcast_voice_status],
        )
        refresh_voices.click(
            refresh_podcast_profiles,
            [api_url],
            [*speaker_voices, podcast_voice_status],
        )
        startup.then(
            refresh_podcast_profiles,
            [api_url],
            [*speaker_voices, podcast_voice_status],
        )
        demo.load(refresh_runtime_panel, [api_url], [live_runtime])
        runtime_timer.tick(refresh_runtime_panel, [api_url], [live_runtime], queue=False)
        podcast_source.change(
            podcast_source_visibility,
            [podcast_source],
            [podcast_paste, podcast_csv],
            queue=False,
        )
        prompt_inputs = [
            api_url,
            podcast_topic,
            podcast_length,
            podcast_tone,
            podcast_host,
            *speaker_names,
            *speaker_roles,
            *speaker_voices,
        ]
        make_prompt.click(build_podcast_prompt, prompt_inputs, [podcast_prompt])
        copy_prompt.click(build_podcast_prompt, prompt_inputs, [podcast_prompt]).then(
            None,
            [podcast_prompt],
            None,
            js="(text) => { navigator.clipboard.writeText(text); }",
        )
        prepare_podcast_button.click(
            prepare_podcast,
            [
                api_url,
                podcast_source,
                podcast_paste,
                podcast_csv,
                podcast_topic,
                podcast_length,
                podcast_tone,
                podcast_language,
                podcast_host,
                *speaker_names,
                *speaker_roles,
                *speaker_voices,
            ],
            [podcast_table, podcast_summary, podcast_rows, podcast_prompt],
        )
        render_podcast.click(
            run_podcast,
            [api_url, podcast_rows, podcast_batch_size, podcast_mode, podcast_seed],
            [
                podcast_audio,
                podcast_export,
                podcast_table,
                podcast_status,
                podcast_rows,
                podcast_batch_state,
            ],
        )
        stop_podcast.click(
            cancel_podcast,
            [api_url, podcast_batch_state],
            [podcast_status],
            queue=False,
        )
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
            [api_url, batch_rows, profile, mode, seed, language, template_batch_size],
            [batch_table, batch_status, export, batch_id, batch_rows],
        )
        cancel.click(cancel_batch, [api_url, batch_id], [batch_status], queue=False)
        retry.click(retry_failed, [api_url, batch_rows], [batch_table, batch_status, export, batch_rows])
    return demo


def launch_react_studio() -> int:
    """Run the professional React Studio while preserving the Python entrypoint."""
    global _BACKEND_LAST_MESSAGE

    import webbrowser

    host = os.environ.get("VOICEBOX_STUDIO_HOST", "127.0.0.1")
    port = int(os.environ.get("VOICEBOX_STUDIO_PORT", "7860"))
    control_token = uuid.uuid4().hex
    control_server = start_backend_control_server(DEFAULT_API_URL, control_token)
    _BACKEND_LAST_MESSAGE = "Starting the preferred local ROCm backend…"

    def start_initial_backend() -> None:
        print(ensure_backend(DEFAULT_API_URL), flush=True)

    threading.Thread(
        target=start_initial_backend,
        name="voicebox-studio-backend-start",
        daemon=True,
    ).start()
    vite = _REPO_ROOT / "app" / "node_modules" / ".bin" / "vite.exe"
    if not vite.is_file():
        raise RuntimeError(
            "The React Studio runtime is missing. Run `bun install` in the repository, "
            "then start Studio again."
        )
    environment = os.environ.copy()
    environment["VOICEBOX_API_URL"] = DEFAULT_API_URL
    environment["VOICEBOX_STUDIO_MODE"] = "1"
    environment["VOICEBOX_STUDIO_CONTROL_URL"] = f"http://127.0.0.1:{control_server.server_port}"
    environment["VOICEBOX_STUDIO_CONTROL_TOKEN"] = control_token
    url = f"http://{host}:{port}/studio.html"
    command = [
        str(vite),
        "--host", host,
        "--port", str(port),
        "--strictPort",
    ]
    process = subprocess.Popen(command, cwd=_REPO_ROOT / "app", env=environment)
    print(f"Voicebox Studio: {url}")
    if os.environ.get("VOICEBOX_STUDIO_INBROWSER", "1") == "1":
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=5)
        return 130
    finally:
        control_server.shutdown()
        control_server.server_close()


if __name__ == "__main__":
    if os.environ.get("VOICEBOX_STUDIO_LEGACY_GRADIO") == "1":
        build_app().queue(default_concurrency_limit=4).launch(
            server_name=os.environ.get("VOICEBOX_STUDIO_HOST", "127.0.0.1"),
            server_port=int(os.environ.get("VOICEBOX_STUDIO_PORT", "7860")),
            inbrowser=os.environ.get("VOICEBOX_STUDIO_INBROWSER", "1") == "1",
            theme=gr.themes.Soft(primary_hue="indigo", neutral_hue="slate"),
            css=STUDIO_CSS,
        )
    else:
        raise SystemExit(launch_react_studio())
