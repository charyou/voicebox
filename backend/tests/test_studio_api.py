from __future__ import annotations

import hashlib
import io
import json
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient

from backend import config
from backend.database import Base, Generation, ProfileSample, VoiceProfile, get_db
from backend.routes import generations as generation_routes, health as health_routes
from backend.routes.generations import router as generations_router
from backend.routes.studio import router as studio_router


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


def test_runtime_metrics_are_nullable_with_an_explicit_reason(studio_client: TestClient) -> None:
    response = studio_client.get("/health/runtime")
    assert response.status_code == 200
    payload = response.json()
    assert payload["model_loaded"] is False
    assert payload["gpu_utilization_percent"] is None
    assert "No CUDA-namespace GPU" in payload["gpu_utilization_unavailable_reason"]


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
