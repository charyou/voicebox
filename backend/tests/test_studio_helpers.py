from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def studio_module():
    # Gradio is intentionally a tools/studio dependency, not a backend runtime
    # dependency. Pure helper tests can load the module with a minimal stub.
    previous = sys.modules.get("gradio")
    gradio_stub = types.ModuleType("gradio")
    gradio_stub.Error = type("GradioError", (Exception,), {})
    gradio_stub.update = lambda **kwargs: kwargs
    sys.modules["gradio"] = gradio_stub
    path = Path(__file__).parents[2] / "tools" / "studio" / "app.py"
    spec = importlib.util.spec_from_file_location("voicebox_studio_app", path)
    module = importlib.util.module_from_spec(spec)
    assert spec is not None
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop(spec.name, None)
    if previous is None:
        sys.modules.pop("gradio", None)
    else:
        sys.modules["gradio"] = previous


def test_expand_template_from_manual_rows(studio_module) -> None:
    rows = studio_module.expand_template(
        "Hallo {name}, willkommen bei {firma}.",
        "Manual rows",
        "",
        None,
        [["name", "firma"], ["Ada", "Acme"], ["Lin", "Beispiel"]],
    )
    assert [row["text"] for row in rows] == [
        "Hallo Ada, willkommen bei Acme.",
        "Hallo Lin, willkommen bei Beispiel.",
    ]


def test_pasted_list_requires_one_placeholder(studio_module) -> None:
    with pytest.raises(ValueError, match="exactly one placeholder"):
        studio_module.expand_template(
            "Hallo {name} von {firma}",
            "Pasted list",
            "Ada",
            None,
            None,
        )


def test_telemetry_distinguishes_health_fallback_and_device(studio_module) -> None:
    record = {
            "status": "completed",
            "optimization_mode": "graph",
            "optimization_selected": "upstream",
            "performance": {
                "acoustic_frames": 120,
                "inference_ms_per_frame": 70.5,
                "inference_rtf": 0.8,
                "total_rtf": 0.9,
            },
            "runtime_events": [
                "Fallback: semantic health check rejected replay",
                "Device event: HIPError: device lost",
            ],
        }
    markdown = studio_module.telemetry_markdown(record)
    assert "Semantic/health rejection" in markdown
    assert "Eager fallback" in markdown
    assert "Device event" in markdown
    assert "70.500 ms/frame" in markdown

    blind = studio_module.blind_telemetry_markdown("Sample A", record)
    assert "graph" not in blind
    assert "upstream" not in blind
    assert "semantic health check rejected replay" not in blind
    assert "eager fallback" in blind


def test_backend_autostart_is_limited_to_loopback(studio_module) -> None:
    assert studio_module._local_backend_target("http://127.0.0.1:17493") == ("127.0.0.1", 17493)
    assert studio_module._local_backend_target("http://localhost:9000") == ("127.0.0.1", 9000)
    assert studio_module._local_backend_target("https://example.com:17493") is None
    assert studio_module._local_backend_target("http://192.168.1.4:17493") is None


def test_running_backend_is_never_restarted(studio_module, monkeypatch) -> None:
    monkeypatch.setattr(studio_module, "_backend_healthy", lambda _url: True)
    monkeypatch.setattr(
        studio_module,
        "_discover_backend_launch",
        lambda *_args: pytest.fail("launcher discovery must not run"),
    )
    assert studio_module.ensure_backend("http://127.0.0.1:17493") == "Backend is already running."


def test_compatible_python_bridge_includes_windows_runtime_paths(studio_module, tmp_path) -> None:
    venv = tmp_path / "venv-rocm714"
    site_packages = venv / "Lib" / "site-packages"
    for relative in ("win32", "win32/lib", "pywin32_system32", "torch/lib"):
        (site_packages / relative).mkdir(parents=True, exist_ok=True)
    (venv / "Scripts").mkdir(parents=True)

    environment = studio_module._python_bridge_environment(venv)

    python_paths = environment["PYTHONPATH"].split(studio_module.os.pathsep)
    binary_paths = environment["PATH"].split(studio_module.os.pathsep)
    assert str(site_packages) in python_paths
    assert str(site_packages / "win32") in python_paths
    assert str(site_packages / "win32" / "lib") in python_paths
    assert str(site_packages / "pywin32_system32") in binary_paths
    assert str(site_packages / "torch" / "lib") in binary_paths


def test_backend_supervisor_requires_token_and_exposes_start(studio_module, monkeypatch) -> None:
    monkeypatch.setattr(studio_module, "ensure_backend", lambda _url: "Started ROCm backend.")
    monkeypatch.setattr(
        studio_module,
        "backend_control_status",
        lambda _url: {
            "healthy": True,
            "managed": True,
            "process_running": True,
            "description": "ROCm 7.14 Python backend",
            "message": "Started ROCm backend.",
            "log_path": None,
        },
    )
    server = studio_module.start_backend_control_server("http://127.0.0.1:17493", "secret")
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        assert studio_module.httpx.get(f"{base_url}/status").status_code == 403
        response = studio_module.httpx.post(
            f"{base_url}/start",
            headers={"X-Voicebox-Studio-Token": "secret"},
        )
        assert response.status_code == 200
        assert response.json()["healthy"] is True
        assert response.json()["description"] == "ROCm 7.14 Python backend"
    finally:
        server.shutdown()
        server.server_close()


def test_restart_backend_requests_graceful_shutdown_before_relaunch(studio_module, monkeypatch) -> None:
    health = iter([True, False, False])
    shutdown_requested = []
    monkeypatch.setattr(studio_module, "_backend_healthy", lambda _url: next(health))
    monkeypatch.setattr(
        studio_module.httpx,
        "post",
        lambda url, timeout: shutdown_requested.append((url, timeout)) or types.SimpleNamespace(
            raise_for_status=lambda: None,
        ),
    )
    monkeypatch.setattr(studio_module, "_stop_started_backend", lambda: None)
    monkeypatch.setattr(studio_module, "ensure_backend", lambda _url: "Started preferred ROCm backend.")

    message = studio_module.restart_backend("http://127.0.0.1:17493")

    assert shutdown_requested == [("http://127.0.0.1:17493/shutdown", 3.0)]
    assert message == "Restarted preferred ROCm backend."


def test_remote_backend_is_never_started(studio_module, monkeypatch) -> None:
    monkeypatch.setattr(studio_module, "_backend_healthy", lambda _url: False)
    monkeypatch.setattr(
        studio_module,
        "_discover_backend_launch",
        lambda *_args: pytest.fail("launcher discovery must not run"),
    )
    message = studio_module.ensure_backend("http://example.com:17493")
    assert "never started" in message


def test_packaged_backend_is_an_explicit_cpu_fallback(studio_module, monkeypatch, tmp_path) -> None:
    binary = tmp_path / "backend" / "dist" / "voicebox-server.exe"
    binary.parent.mkdir(parents=True)
    binary.touch()
    monkeypatch.setattr(studio_module, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(studio_module, "_python_can_start_backend", lambda _path: False)
    monkeypatch.delenv("VOICEBOX_BACKEND_COMMAND", raising=False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)

    launch = studio_module._discover_backend_launch("127.0.0.1", 17493)

    assert launch is not None
    assert launch.description == "bundled CPU backend"
    assert "ROCm backend was not found" in launch.warning
    assert launch.command[0] == str(binary)


def test_mode_guidance_states_speed_and_quality_risk(studio_module) -> None:
    assert "quality-safe default" in studio_module.mode_guidance("upstream")
    assert "7.9% faster" in studio_module.mode_guidance("fast")
    graph = studio_module.mode_guidance("graph")
    assert "faster than Upstream" in graph
    assert "severe spoken-text omissions" in graph


def test_live_progress_distinguishes_estimate_runtime_and_batching(studio_module) -> None:
    markdown = studio_module.generation_progress_markdown(
        {"status": "generating"},
        elapsed_seconds=12.5,
        expectation="hardware reference 76.7 ms/frame",
        runtime={
            "backend_variant": "rocm",
            "device": "RX 9070 XT",
            "model_loaded": True,
            "vram_allocated_mb": 5120,
            "vram_reserved_mb": 6144,
            "vram_total_mb": 16384,
            "gpu_utilization_percent": None,
            "gpu_utilization_unavailable_reason": "amdsmi is unavailable",
        },
    )
    assert "Running speech inference" in markdown
    assert "Expected before this run" in markdown
    assert "5.00 GiB allocated" in markdown
    assert "amdsmi is unavailable" in markdown
    assert "backend model batching **OFF**" in markdown


def test_batch_source_only_shows_the_selected_input(studio_module) -> None:
    pasted, csv_upload, manual = studio_module.batch_source_visibility("CSV upload")
    assert pasted == {"visible": False}
    assert csv_upload == {"visible": True}
    assert manual == {"visible": False}


def test_create_voice_uploads_audio_and_exact_transcript(studio_module, monkeypatch, tmp_path) -> None:
    audio = tmp_path / "reference.wav"
    audio.write_bytes(b"wav")

    class FakeClient:
        def __init__(self) -> None:
            self.sample = None

        def create_profile(self, **kwargs):
            assert kwargs == {"name": "My Voice", "language": "de"}
            return {"id": "voice-id"}

        def add_profile_sample(self, **kwargs):
            self.sample = kwargs
            return {"id": "sample-id"}

        def profiles(self):
            return [{"id": "voice-id", "name": "My Voice", "sample_count": 1}]

        def delete_profile(self, _profile_id):
            pytest.fail("successful upload must not roll back the profile")

        def close(self):
            pass

    client = FakeClient()
    monkeypatch.setattr(studio_module, "VoiceboxClient", lambda _url: client)

    update, message = studio_module.create_voice_profile(
        "http://127.0.0.1:17493",
        " My Voice ",
        "de",
        str(audio),
        " Genau gesprochener Text. ",
    )

    assert update["value"] == "voice-id"
    assert client.sample["audio_path"] == str(audio)
    assert client.sample["transcript"] == "Genau gesprochener Text."
    assert "now selected" in message


def test_podcast_parser_accepts_labelled_text_and_chunks_long_turns(studio_module) -> None:
    source = studio_module._podcast_source_rows(
        "Paste transcript",
        "[Maya]: Willkommen.\nJonas | Das ist ein Test.",
        None,
    )
    assert [row["speaker"] for row in source] == ["Maya", "Jonas"]
    assert source[1]["text"] == "Das ist ein Test."

    chunks = studio_module._split_podcast_turn("Ein kurzer Satz. " * 100, max_chars=120)
    assert len(chunks) > 1
    assert all(len(chunk) <= 120 for chunk in chunks)


def test_podcast_speaker_contract_requires_one_configured_host(studio_module) -> None:
    speakers = studio_module._podcast_speakers(
        ["Maya", "Jonas", "", ""],
        ["Host", "Guest", "", ""],
        ["voice-a", "voice-b", None, None],
        "Speaker 1",
    )
    assert speakers[0]["host"] is True
    assert speakers[1]["profile_id"] == "voice-b"

    with pytest.raises(ValueError, match="host slot"):
        studio_module._podcast_speakers(
            ["Maya", "", "", ""],
            ["Host", "", "", ""],
            ["voice-a", None, None, None],
            "Speaker 2",
        )
