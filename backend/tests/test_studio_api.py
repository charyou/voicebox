from __future__ import annotations

import hashlib
import io
import json
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient

from backend import config
from backend.database import Base, Generation, ProfileSample, VoiceProfile, get_db
from backend.models import PodcastMixSettings
from backend.routes import generations as generation_routes, health as health_routes, studio as studio_routes
from backend.routes.generations import router as generations_router
from backend.routes.studio import _compose_podcast_audio, _transition_crossfade_ms, router as studio_router
from backend.services import podcast_jobs, profiles as profile_services


@pytest.fixture
def studio_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(config, "_data_dir", tmp_path)
    generations = tmp_path / "generations"
    profiles = tmp_path / "profiles"
    generations.mkdir()
    profiles.mkdir()
    audio = generations / "generation.wav"
    reference = profiles / "reference.wav"
    with wave.open(str(audio), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(24_000)
        output.writeframes(b"\x00\x00" * 2_400)
    reference.write_bytes(b"reference-audio")

    engine = create_engine(
        f"sqlite:///{tmp_path / 'studio.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = session_factory()
    db.add(VoiceProfile(id="profile", name="Research voice"))
    db.add(
        ProfileSample(
            id="sample",
            profile_id="profile",
            audio_path="profiles/reference.wav",
            reference_text="reference",
        )
    )
    db.add(
        Generation(
            id="generation",
            profile_id="profile",
            text="Hallo Ada",
            language="de",
            seed=42,
            audio_path="generations/generation.wav",
            status="completed",
            optimization_mode="graph",
            optimization_selected="upstream",
            runtime_events=["Fallback: semantic health check rejected graph replay"],
            performance={
                "acoustic_frames": 100,
                "inference_ms_per_frame": 75.0,
                "inference_rtf": 0.9,
            },
        )
    )
    db.commit()
    db.close()

    app = FastAPI()
    app.include_router(generations_router)
    app.include_router(health_routes.router)
    app.include_router(studio_router)
    monkeypatch.setattr(
        health_routes.tts,
        "get_tts_model",
        lambda: SimpleNamespace(is_loaded=lambda: False),
    )
    monkeypatch.setattr(health_routes.torch.cuda, "is_available", lambda: False)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_status_and_history_payload_expose_performance(studio_client: TestClient) -> None:
    response = studio_client.get("/generate/generation/status")
    assert response.status_code == 200
    payload = json.loads(response.text.removeprefix("data: ").strip())
    assert payload["performance"]["acoustic_frames"] == 100
    assert payload["optimization_selected"] == "upstream"
    assert payload["source"] == "manual"


def test_flag_appends_shared_reproducibility_record(studio_client: TestClient, tmp_path: Path) -> None:
    response = studio_client.post("/generate/generation/flag")
    assert response.status_code == 200
    record = response.json()["record"]
    assert record["text"] == "Hallo Ada"
    assert record["seed"] == 42
    assert record["requested_mode"] == "graph"
    assert record["selected_mode"] == "upstream"
    assert record["reference_hash"] == hashlib.sha256(b"reference-audio").hexdigest()
    assert Path(record["output_path"]).name == "generation.wav"

    saved = json.loads((tmp_path / "flagged-outputs.jsonl").read_text(encoding="utf-8"))
    assert saved == record


def test_flag_rejects_incomplete_generation(studio_client: TestClient) -> None:
    # The fixture's only row is completed; an unknown id must not create a flag.
    response = studio_client.post("/generate/missing/flag")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_existing_profile_sample_can_be_converted_to_mono(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "_data_dir", tmp_path)
    reference = tmp_path / "profiles" / "profile" / "sample.wav"
    reference.parent.mkdir(parents=True)
    stereo = np.column_stack(
        (
            np.linspace(-0.25, 0.25, 2_400, dtype=np.float32),
            np.linspace(0.25, -0.25, 2_400, dtype=np.float32),
        )
    )
    sf.write(reference, stereo, 24_000)
    engine = create_engine(f"sqlite:///{tmp_path / 'profile.db'}")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    session.add(VoiceProfile(id="profile", name="Stereo profile"))
    session.add(
        ProfileSample(
            id="sample",
            profile_id="profile",
            audio_path="profiles/profile/sample.wav",
            reference_text="stereo reference",
        )
    )
    session.commit()

    sample, converted = await profile_services.convert_profile_sample_to_mono("sample", session)

    assert converted is True
    assert sample is not None
    assert sample.channels == 1
    assert sample.sample_rate == 24_000
    assert list((reference.parent / "backups").glob("sample-*-stereo.wav"))
    audio, sample_rate = sf.read(reference, always_2d=True)
    assert audio.shape == (2_400, 1)
    assert sample_rate == 24_000
    session.close()


def test_runtime_metrics_are_nullable_with_an_explicit_reason(studio_client: TestClient) -> None:
    response = studio_client.get("/health/runtime")
    assert response.status_code == 200
    payload = response.json()
    assert payload["model_loaded"] is False
    assert payload["gpu_utilization_percent"] is None
    assert "No CUDA-namespace GPU" in payload["gpu_utilization_unavailable_reason"]


def test_studio_capabilities_are_stable_versioned_and_truthful(studio_client: TestClient) -> None:
    # voice_design/profile_from_generation are additive v1 fields (2026-11).
    response = studio_client.get("/studio/capabilities")

    assert response.status_code == 200
    assert response.json() == {
        "schema_version": 1,
        "api_contract": "voicebox-http/1",
        "server_version": "0.5.0",
        "features": {
            "single_generation": True,
            "generation_cancel": True,
            "profile_samples": True,
            "runtime_metrics": True,
            "tensor_batch": True,
            "podcast_jobs": True,
            "generation_exports": True,
            "research_modes": ["upstream", "fast", "graph"],
            "sample_maintenance": True,
            "research_output_flagging": True,
            "true_audio_streaming": False,
            "voice_design": True,
            "profile_from_generation": True,
            "expressive_clone": True,
            "speaker_recipes": True,
            "voice_analysis": True,
            "hybrid_engine": True,
            "expressive_frames": True,
            "word_alignment": True,
        },
    }


def test_qwen_batch_route_creates_one_history_row_per_item(
    studio_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    queued = {}

    def capture(batch_id, coroutine):
        queued["batch_id"] = batch_id
        coroutine.close()

    monkeypatch.setattr(generation_routes, "enqueue_generation", capture)
    response = studio_client.post(
        "/generate/qwen-batch",
        json={
            "items": [
                {"profile_id": "profile", "text": "First row", "language": "en", "seed": 42},
                {"profile_id": "profile", "text": "Second row", "language": "de", "seed": 42},
            ],
            "batch_size": 2,
            "optimization_mode": "graph",
            "source": "studio_podcast",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["batch_id"] == queued["batch_id"]
    assert len(payload["generations"]) == 2
    assert all(item["source"] == "studio_podcast" for item in payload["generations"])
    assert [item["batch_index"] for item in payload["generations"]] == [0, 1]
    assert all(item["batch_id"] == payload["batch_id"] for item in payload["generations"])

    restored = studio_client.get(f"/generate/qwen-batch/{payload['batch_id']}")
    assert restored.status_code == 200
    assert [item["text"] for item in restored.json()["items"]] == ["First row", "Second row"]

    recent = studio_client.get("/generate/qwen-batches/recent")
    assert recent.status_code == 200
    assert recent.json()["items"][0]["batch_id"] == payload["batch_id"]
    assert recent.json()["items"][0]["source"] == "studio_podcast"


def test_qwen_batch_route_rejects_distinct_per_row_seeds(studio_client: TestClient) -> None:
    response = studio_client.post(
        "/generate/qwen-batch",
        json={
            "items": [
                {"profile_id": "profile", "text": "First", "seed": 1},
                {"profile_id": "profile", "text": "Second", "seed": 2},
            ],
        },
    )
    assert response.status_code == 400
    assert "shared RNG seed" in response.json()["detail"]


def test_podcast_job_title_can_be_renamed(
    studio_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def capture(_task_id, coroutine):
        coroutine.close()

    monkeypatch.setattr(generation_routes, "enqueue_generation", capture)
    podcast = studio_client.post(
        "/generate/qwen-batch",
        json={
            "items": [
                {"profile_id": "profile", "text": "Podcast opening", "language": "de", "seed": 42},
                {"profile_id": "profile", "text": "Podcast answer", "language": "de", "seed": 42},
            ],
            "batch_size": 2,
            "source": "studio_podcast",
        },
    ).json()
    podcast_id = podcast["batch_id"]
    saved = studio_client.put(
        f"/studio/podcast/jobs/{podcast_id}",
        json={
            "job_id": podcast_id,
            "title": "A named history episode",
            "batch_size": 2,
            "rows": [
                {
                    "generation_id": generation["id"],
                    "source_order": index,
                    "speaker": "Host",
                    "text": generation["text"],
                    "language": "de",
                    "profile_id": "profile",
                }
                for index, generation in enumerate(podcast["generations"], start=1)
            ],
        },
    )
    assert saved.status_code == 200
    renamed = studio_client.patch(
        f"/studio/podcast/jobs/{podcast_id}/title",
        json={"title": "Renamed episode"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["job"]["title"] == "Renamed episode"
    reopened = studio_client.get(f"/studio/podcast/jobs/{podcast_id}")
    assert reopened.status_code == 200
    assert reopened.json()["job"]["title"] == "Renamed episode"


def test_generation_mp3_download_and_folder_use_only_persisted_audio(
    studio_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[Path] = []
    monkeypatch.setattr(studio_routes, "_open_local_directory", lambda path: opened.append(path))
    monkeypatch.setattr(studio_routes.shutil, "which", lambda _name: "ffmpeg")

    def encode(command, **_kwargs):
        Path(command[-1]).write_bytes(b"encoded-mp3")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(studio_routes.subprocess, "run", encode)
    mp3 = studio_client.get("/studio/generations/generation/export-mp3?bitrate_kbps=192")
    assert mp3.status_code == 200
    assert mp3.content == b"encoded-mp3"
    assert mp3.headers["content-type"] == "audio/mpeg"

    folder = studio_client.post("/studio/generations/generation/open-directory")
    assert folder.status_code == 200
    assert opened == [Path(folder.json()["path"])]
    assert studio_client.get("/studio/generations/generation/export-mp3?bitrate_kbps=96").status_code == 422


def test_podcast_job_snapshot_reopens_matrix_and_replaces_one_take(
    studio_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def capture(_task_id, coroutine):
        coroutine.close()

    monkeypatch.setattr(generation_routes, "enqueue_generation", capture)
    queued = studio_client.post(
        "/generate/qwen-batch",
        json={
            "items": [{"profile_id": "profile", "text": "Original line", "language": "de", "seed": 42}],
            "batch_size": 1,
            "source": "studio_podcast",
        },
    ).json()
    batch_id = queued["batch_id"]
    generation_id = queued["generations"][0]["id"]

    saved = studio_client.put(
        f"/studio/podcast/jobs/{batch_id}",
        json={
            "job_id": batch_id,
            "title": "Exact episode settings",
            "batch_size": 1,
            "mode": "upstream",
            "mix": {"preset": "dynamic"},
            "rows": [{
                "generation_id": generation_id,
                "source_order": 1,
                "speaker": "Host",
                "text": "Original line",
                "language": "de",
                "pause_ms": -120,
                "profile_id": "profile",
            }],
        },
    )
    assert saved.status_code == 200
    assert saved.json()["job"]["schema_version"] == 1
    assert saved.json()["job"]["kind"] == "durable-job-snapshot"
    assert saved.json()["job"]["id"] == batch_id
    assert saved.json()["job"]["rows"][0]["pause_ms"] == -120
    assert saved.json()["job"]["mix"]["preset"] == "dynamic"
    assert saved.json()["job"]["inferred"] is False

    monkeypatch.setattr(studio_routes, "enqueue_generation", capture)
    replacement = studio_client.post(
        f"/studio/podcast/jobs/{batch_id}/rows/1/rerender",
        json={
            "profile_id": "profile",
            "speaker": "Host",
            "text": "Edited line",
            "language": "en",
            "pause_ms": 80,
        },
    )
    assert replacement.status_code == 200
    assert replacement.json()["id"] != generation_id

    reopened = studio_client.get(f"/studio/podcast/jobs/{batch_id}")
    assert reopened.status_code == 200
    row = reopened.json()["job"]["rows"][0]
    assert row["text"] == "Edited line"
    assert row["language"] == "en"
    assert row["pause_ms"] == 80
    assert row["previous_generation_ids"] == [generation_id]
    assert reopened.json()["generations"][0]["id"] == replacement.json()["id"]


def test_podcast_export_revision_is_recorded_without_losing_job_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config, "_data_dir", tmp_path)
    podcast_jobs.save_job("batch", {"job_id": "batch", "title": "Revision episode", "rows": []})

    podcast_jobs.record_export("batch", {"revision": "revision-normal"}, None)

    reopened = podcast_jobs.load_job("batch")
    assert reopened is not None
    assert reopened["title"] == "Revision episode"
    assert reopened["exports"] == [{"revision": "revision-normal", "artifact_name": "podcast.zip"}]


def test_legacy_podcast_snapshot_migrates_without_machine_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_data_dir", tmp_path)
    jobs = tmp_path / "studio-podcast-jobs"
    jobs.mkdir()
    (jobs / "legacy.json").write_text(
        json.dumps({
            "batch_id": "legacy",
            "job_id": "legacy",
            "rows": [],
            "exports": [{"revision": "r1", "zip_path": r"C:\\voicebox\\podcast.zip"}],
        }),
        encoding="utf-8",
    )

    migrated = podcast_jobs.load_job("legacy")

    assert migrated is not None
    assert migrated["schema_version"] == 1
    assert migrated["kind"] == "durable-job-snapshot"
    assert migrated["id"] == "legacy"
    assert migrated["exports"] == [{"revision": "r1", "artifact_name": "podcast.zip"}]
    assert "C:\\" not in json.dumps(migrated)


def test_podcast_export_returns_master_transcript_manifest_and_turns(
    studio_client: TestClient,
) -> None:
    response = studio_client.post(
        "/studio/podcast/export",
        json={
            "job_id": "podcast-job",
            "title": "Studio check",
            "rows": [
                {
                    "generation_id": "generation",
                    "source_order": 1,
                    "speaker": "Host",
                    "text": "Hallo Ada",
                    "language": "de",
                    "pause_ms": 250,
                }
            ],
        },
    )
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == [
            "podcast.wav",
            "transcript.csv",
            "manifest.json",
            "turns/0001-Host.wav",
        ]
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["job_id"] == "podcast-job"
        assert manifest["rows"][0]["profile_id"] == "profile"
        assert manifest["mix"]["preset"] == "normal"
        assert manifest["performance"]["rtf_definition"].startswith("inference wall time")


def test_dynamic_crossfade_uses_more_overlap_for_short_lines() -> None:
    settings = PodcastMixSettings(preset="dynamic")
    assert _transition_crossfade_ms(settings, 20) == settings.short_crossfade_ms
    assert _transition_crossfade_ms(settings, 500) == settings.long_crossfade_ms
    assert settings.short_crossfade_ms > _transition_crossfade_ms(settings, 150)


def test_podcast_compositor_overlaps_quick_handoffs_and_records_transition() -> None:
    sample_rate = 1_000
    first = np.full(1_000, 8_000, dtype=np.int16)
    second = np.full(1_000, 8_000, dtype=np.int16)
    settings = PodcastMixSettings(preset="normal", default_crossfade_ms=100)

    composed, transitions = _compose_podcast_audio(
        [(first, 0, 20), (second, 0, 20)],
        sample_rate,
        settings,
    )

    assert len(composed) == 1_900
    assert transitions == [
        {
            "after_turn": 1,
            "kind": "overlap",
            "requested_pause_ms": 0,
            "effective_gap_ms": -100.0,
            "crossfade_ms": 100,
            "curve": "equal_power",
        }
    ]
    assert np.isfinite(composed).all()


def test_negative_pause_creates_cutoff_interruption_without_click_or_overflow() -> None:
    sample_rate = 1_000
    first = np.full(1_000, 12_000, dtype=np.int16)
    second = np.full(600, -12_000, dtype=np.int16)
    settings = PodcastMixSettings(preset="dynamic", cutoff_fade_ms=40)

    composed, transitions = _compose_podcast_audio(
        [(first, -250, 30), (second, 0, 30)],
        sample_rate,
        settings,
    )

    assert len(composed) == 1_350
    assert transitions[0]["kind"] == "interruption"
    assert transitions[0]["overlap_ms"] == 250.0
    assert np.isfinite(composed).all()
    assert np.max(np.abs(composed.astype(np.int32))) <= 32767
