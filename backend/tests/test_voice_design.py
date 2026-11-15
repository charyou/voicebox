"""Contract tests for the Qwen VoiceDesign engine and design-then-clone flow.

No model is loaded: the backend is exercised with a fake qwen-tts object, and
the HTTP routes run against a temporary SQLite database and data directory.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import torch
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient

import backend.app  # noqa: F401  # resolve routes <-> app import cycle like the real server
from backend import config
from backend.backends import (
    DESIGN_ENGINES,
    TTS_ENGINES,
    get_model_config,
    get_tts_backend_for_engine,
    get_tts_model_configs,
)
from backend.backends.qwen_voice_design_backend import QwenVoiceDesignBackend, resolve_design_instruct
from backend.database import Base, Generation, ProfileSample, VoiceProfile, get_db
from backend.models import VoiceProfileCreate
from backend.routes import generations as generation_routes
from backend.routes.generations import router as generations_router
from backend.routes.profiles import router as profiles_router
from backend.routes.studio import router as studio_router
from backend.services import profiles as profile_services

SAMPLE_RATE = 24_000


def _write_tone(path: Path, seconds: float) -> None:
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    sf.write(str(path), (0.2 * np.sin(2 * np.pi * 180 * t)).astype("float32"), SAMPLE_RATE)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "_data_dir", tmp_path)
    (tmp_path / "generations").mkdir()
    (tmp_path / "profiles").mkdir()
    _write_tone(tmp_path / "generations" / "take-a.wav", 6.0)
    _write_tone(tmp_path / "generations" / "take-short.wav", 0.5)

    engine = create_engine(f"sqlite:///{tmp_path / 'vd.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = session_factory()
    db.add(
        VoiceProfile(
            id="draft",
            name="Draft · curious narrator",
            language="de",
            voice_type="designed",
            design_prompt="Warm, curious German narrator in his forties",
            default_engine="qwen_voice_design",
        )
    )
    for gid, audio in (("take-a", "take-a.wav"), ("take-short", "take-short.wav")):
        db.add(
            Generation(
                id=gid,
                profile_id="draft",
                text="Guten Tag. Heute erkunden wir gemeinsam eine neue Stimme.",
                language="de",
                seed=1234,
                instruct="Warm, curious German narrator in his forties",
                engine="qwen_voice_design",
                model_size=None,
                audio_path=f"generations/{audio}",
                duration=6.0,
                status="completed",
            )
        )
    db.add(Generation(id="pending", profile_id="draft", text="x", language="de", audio_path="", status="generating"))
    db.commit()
    db.close()

    app = FastAPI()
    app.include_router(generations_router)
    app.include_router(profiles_router)
    app.include_router(studio_router)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    queued: list = []

    def fake_enqueue(generation_id, coroutine):
        queued.append(generation_id)
        coroutine.close()

    monkeypatch.setattr(generation_routes, "enqueue_generation", fake_enqueue)
    test_client = TestClient(app)
    test_client.session_factory = session_factory  # type: ignore[attr-defined]
    test_client.queued = queued  # type: ignore[attr-defined]
    return test_client


# ── registry ────────────────────────────────────────────────────────────


def test_voice_design_engine_is_registered_without_loading_a_model() -> None:
    assert "qwen_voice_design" in TTS_ENGINES
    assert {"qwen_voice_design"} == DESIGN_ENGINES
    cfg = get_model_config("qwen-voice-design-1.7B")
    assert cfg is not None
    assert cfg.hf_repo_id == "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    assert cfg.supports_instruct
    assert "de" in cfg.languages
    assert [c.model_name for c in get_tts_model_configs() if c.engine == "qwen_voice_design"] == [
        "qwen-voice-design-1.7B"
    ]
    backend = get_tts_backend_for_engine("qwen_voice_design")
    assert isinstance(backend, QwenVoiceDesignBackend)
    assert not backend.is_loaded()


def test_design_instruct_prefers_request_then_profile_brief() -> None:
    prompt = {"voice_type": "designed", "design_prompt": "Profile brief"}
    assert resolve_design_instruct(prompt, "  Request brief ") == "Request brief"
    assert resolve_design_instruct(prompt, None) == "Profile brief"
    with pytest.raises(ValueError, match="description"):
        resolve_design_instruct({"design_prompt": "  "}, "")


class _FakeInternal:
    def generate(self, *args, **kwargs):
        return ([torch.zeros(37, 16), torch.zeros(5, 16)], None)


class _FakeVoiceDesignModel:
    def __init__(self):
        self.model = _FakeInternal()
        self.calls: list[dict] = []

    def generate_voice_design(self, *, text, instruct, language, **kwargs):
        self.calls.append({"text": text, "instruct": instruct, "language": language, **kwargs})
        self.model.generate()
        rows = len(text) if isinstance(text, list) else 1
        return [np.zeros(2_400, dtype="float32") for _ in range(rows)], SAMPLE_RATE


def _fake_backend() -> tuple[QwenVoiceDesignBackend, _FakeVoiceDesignModel]:
    backend = QwenVoiceDesignBackend()
    backend.device = "cpu"
    backend.model = _FakeVoiceDesignModel()
    backend._current_model_size = "1.7B"
    backend._serving_runtime_logged = True
    return backend, backend.model


def test_voice_design_inherits_the_optimized_qwen_path() -> None:
    from backend.backends import QWEN_OPTIMIZED_ENGINES
    from backend.backends.pytorch_backend import PyTorchTTSBackend

    assert issubclass(QwenVoiceDesignBackend, PyTorchTTSBackend)
    assert {"qwen", "qwen_voice_design", "qwen_custom_voice", "qwen_hybrid"} == QWEN_OPTIMIZED_ENGINES
    backend = QwenVoiceDesignBackend()
    assert backend._get_model_path("1.7B") == "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
    assert backend.OWNS_VOICE_PROMPT_CACHE is False
    with pytest.raises(ValueError, match=r"Unknown (VoiceDesign )?model size"):
        backend._get_model_path("0.6B")


@pytest.mark.asyncio
async def test_backend_passes_description_language_and_counts_real_frames() -> None:
    backend, model = _fake_backend()
    audio, sr = await backend.generate("Hallo", {"design_prompt": "Brief"}, language="de", seed=7)
    assert sr == SAMPLE_RATE
    assert audio.shape == (2_400,)
    assert model.calls == [{"text": "Hallo", "instruct": "Brief", "language": "german", "max_new_tokens": 141}], (
        "runaway guard: (5 chars / 4 cps + 10 s) * 12.5 Hz"
    )
    assert backend.request_acoustic_frames == 42
    with pytest.raises(ValueError, match="reference audio"):
        await backend.create_voice_prompt("ref.wav", "text")


@pytest.mark.asyncio
async def test_candidates_run_as_one_tensor_batch_with_per_row_briefs() -> None:
    backend, model = _fake_backend()
    prompt = {"voice_type": "designed", "design_prompt": "Profile brief"}
    wavs, sr = await backend.generate_batch(
        ["Hallo A", "Hallo B", "Hallo C"],
        [prompt, prompt, prompt],
        ["de", "de", "de"],
        seed=11,
        instructs=["Row brief", None, ""],
    )
    assert len(wavs) == 3
    assert sr == SAMPLE_RATE
    assert len(model.calls) == 1, "one batched model call, not three scalar calls"
    assert model.calls[0]["instruct"] == ["Row brief", "Profile brief", "Profile brief"]
    assert model.calls[0]["language"] == ["german", "german", "german"]


def test_unloading_voice_design_keeps_prepared_clone_prompts(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.backends import pytorch_backend

    cleared: list[bool] = []
    monkeypatch.setattr(pytorch_backend, "clear_memory_voice_prompt_cache", lambda *a, **k: cleared.append(True))
    monkeypatch.setattr(pytorch_backend, "empty_device_cache", lambda device: None)
    backend, _ = _fake_backend()
    backend.unload_model()
    assert cleared == []
    assert not backend.is_loaded()


# ── profile/engine validation ───────────────────────────────────────────


def test_designed_profiles_only_accept_design_engines() -> None:
    designed = SimpleNamespace(id="d", voice_type="designed", design_prompt="brief")
    cloned = SimpleNamespace(id="c", voice_type="cloned")
    profile_services.validate_profile_engine(designed, "qwen_voice_design")
    with pytest.raises(ValueError, match="voice-design engine"):
        profile_services.validate_profile_engine(designed, "qwen")
    with pytest.raises(ValueError, match="designed profile"):
        profile_services.validate_profile_engine(cloned, "qwen_voice_design")
    profile_services.validate_profile_engine(cloned, "qwen")


@pytest.mark.asyncio
async def test_designed_profile_defaults_to_voice_design_engine(client: TestClient) -> None:
    db = client.session_factory()
    try:
        created = await profile_services.create_profile(
            VoiceProfileCreate(name="Brief", language="de", voice_type="designed", design_prompt="Calm"), db
        )
        assert created.default_engine == "qwen_voice_design"
        with pytest.raises(ValueError, match="default engine"):
            await profile_services.create_profile(
                VoiceProfileCreate(
                    name="Bad", language="de", voice_type="designed", design_prompt="Calm", default_engine="qwen"
                ),
                db,
            )
    finally:
        db.close()


# ── /generate ────────────────────────────────────────────────────────────


def test_generate_records_the_exact_brief_and_engine(client: TestClient) -> None:
    response = client.post(
        "/generate",
        json={"profile_id": "draft", "text": "Hallo Welt, ich bin neu.", "language": "de", "seed": 5, "engine": "qwen_voice_design"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["engine"] == "qwen_voice_design"
    assert body["instruct"] == "Warm, curious German narrator in his forties"
    assert body["model_size"] is None
    assert client.queued == [body["id"]]

    explicit = client.post(
        "/generate",
        json={"profile_id": "draft", "text": "Hallo", "language": "de", "engine": "qwen_voice_design", "instruct": "Older, raspy"},
    )
    assert explicit.json()["instruct"] == "Older, raspy"


def test_voice_design_candidates_queue_as_one_tensor_batch(client: TestClient) -> None:
    response = client.post(
        "/generate/qwen-batch",
        json={
            "engine": "qwen_voice_design",
            "batch_size": 4,
            "optimization_mode": "upstream",
            "source": "studio_voice_design",
            "items": [
                {"profile_id": "draft", "text": "Hallo zusammen.", "language": "de", "seed": 99}
                for _ in range(3)
            ],
        },
    )
    assert response.status_code == 200, response.text
    rows = response.json()["generations"]
    assert [row["engine"] for row in rows] == ["qwen_voice_design"] * 3
    assert {row["instruct"] for row in rows} == {"Warm, curious German narrator in his forties"}
    assert {row["model_size"] for row in rows} == {"1.7B"}

    clone_row = client.post(
        "/generate/qwen-batch",
        json={"engine": "qwen", "items": [{"profile_id": "draft", "text": "x", "language": "de"}]},
    )
    assert clone_row.status_code == 400


def test_generate_rejects_wrong_engine_and_overlong_design_text(client: TestClient) -> None:
    wrong = client.post("/generate", json={"profile_id": "draft", "text": "Hallo", "language": "de", "engine": "qwen"})
    assert wrong.status_code == 400
    too_long = client.post(
        "/generate",
        json={"profile_id": "draft", "text": "a" * 1001, "language": "de", "engine": "qwen_voice_design"},
    )
    assert too_long.status_code == 400
    assert "cannot be chunked" in too_long.json()["detail"]


# ── /profiles/from-generation ───────────────────────────────────────────


def test_take_becomes_a_cloned_voice_with_exact_transcript_and_origin(client: TestClient, tmp_path: Path) -> None:
    response = client.post(
        "/profiles/from-generation",
        json={"generation_id": "take-a", "name": "Neugieriger Erzähler", "description": "Warm, curious"},
    )
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["voice_type"] == "cloned"
    assert profile["default_engine"] == "qwen"
    assert profile["language"] == "de"
    assert profile["sample_count"] == 1
    origin = profile["origin"]
    assert origin["kind"] == "voice_design"
    assert origin["source_generation_id"] == "take-a"
    assert origin["instruct"] == "Warm, curious German narrator in his forties"
    assert origin["seed"] == 1234
    assert origin["engine"] == "qwen_voice_design"
    assert (tmp_path / origin["original_audio"]).is_file()

    db = client.session_factory()
    try:
        samples = db.query(ProfileSample).filter_by(profile_id=profile["id"]).all()
        assert len(samples) == 1
        assert samples[0].reference_text == "Guten Tag. Heute erkunden wir gemeinsam eine neue Stimme."
        assert samples[0].id == origin["sample_id"]
        stored = json.loads(db.query(VoiceProfile).filter_by(id=profile["id"]).one().origin)
        assert stored == origin
    finally:
        db.close()

    listed = client.get("/profiles").json()
    assert any(item["id"] == profile["id"] and item["origin"]["kind"] == "voice_design" for item in listed)


def test_invalid_take_leaves_no_partial_profile(client: TestClient, tmp_path: Path) -> None:
    short = client.post("/profiles/from-generation", json={"generation_id": "take-short", "name": "Too short"})
    assert short.status_code == 400
    assert "too short" in short.json()["detail"].lower()
    pending = client.post("/profiles/from-generation", json={"generation_id": "pending", "name": "Pending"})
    assert pending.status_code == 400
    missing = client.post("/profiles/from-generation", json={"generation_id": "nope", "name": "Missing"})
    assert missing.status_code == 404
    duplicate = client.post("/profiles/from-generation", json={"generation_id": "take-a", "name": "Draft · curious narrator"})
    assert duplicate.status_code == 400

    db = client.session_factory()
    try:
        names = {row.name for row in db.query(VoiceProfile).all()}
        assert names == {"Draft · curious narrator"}
        assert db.query(ProfileSample).count() == 0
    finally:
        db.close()
    leftover = [p for p in (tmp_path / "profiles").iterdir()]
    assert leftover == []


def test_capabilities_advertise_design_routes(client: TestClient) -> None:
    features = client.get("/studio/capabilities").json()["features"]
    assert features["voice_design"] is True
    assert features["profile_from_generation"] is True


def test_voice_design_and_base_may_share_the_gpu_only_with_headroom(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend import backends

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.cuda, "memory_reserved", lambda: 0)
    monkeypatch.setattr(torch.cuda, "memory_allocated", lambda: 0)
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda: (8 * 1024**3, 16 * 1024**3))
    assert backends._may_stay_coresident("qwen_voice_design", "qwen")
    assert backends._may_stay_coresident("qwen", "qwen_voice_design")
    assert not backends._may_stay_coresident("chatterbox", "qwen"), "other engines keep single residency"
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda: (2 * 1024**3, 16 * 1024**3))
    assert not backends._may_stay_coresident("qwen_voice_design", "qwen"), "no headroom -> unload as before"
    monkeypatch.setattr(torch.cuda, "mem_get_info", lambda: (8 * 1024**3, 16 * 1024**3))
    monkeypatch.setenv("VOICEBOX_TTS_CORESIDENCY", "0")
    assert not backends._may_stay_coresident("qwen_voice_design", "qwen")


def test_long_voice_descriptions_are_accepted_up_to_the_measured_limit(client: TestClient) -> None:
    """872-char descriptions rendered fine on ROCm; the old 500-char cap was a product choice."""
    long_brief = ("A warm, slightly husky woman in her thirties, calm and observant. " * 30)[:1500]
    ok = client.post(
        "/generate/qwen-batch",
        json={"engine": "qwen_voice_design", "batch_size": 1, "items": [{"profile_id": "draft", "text": "Hallo.", "language": "de", "instruct": long_brief}]},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["generations"][0]["instruct"] == long_brief.strip()
    too_long = client.post(
        "/generate/qwen-batch",
        json={"engine": "qwen_voice_design", "batch_size": 1, "items": [{"profile_id": "draft", "text": "Hallo.", "language": "de", "instruct": "x" * 2001}]},
    )
    assert too_long.status_code == 422
