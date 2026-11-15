"""Speaker space, voice recipes and the Hybrid engine (ADR-0007).

No model is loaded: the math runs on synthetic vectors, the VoiceDesign anchor
split uses a fake qwen-tts object, and the batch route runs against a temporary
SQLite database with the job coroutine discarded.
"""

from __future__ import annotations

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
from backend import config, models
from backend.backends import HYBRID_ENGINES, QWEN_OPTIMIZED_ENGINES, VECTOR_ENGINES, get_model_config
from backend.backends.qwen_voice_design_backend import QwenVoiceDesignBackend
from backend.database import Base, Generation, VoiceProfile, get_db
from backend.routes import generations as generation_routes
from backend.routes.generations import router as generations_router
from backend.routes.studio import router as studio_router
from backend.services import profiles as profile_services
from backend.services.speaker_space import (
    SourceRef,
    SpaceModel,
    decode_vector,
    described_age,
    described_gender,
    encode_vector,
    fit_space,
    public_conditioning,
    resolve_recipe,
    validate_recipe,
)

DIM = 32


def _synthetic_space(seed: int = 0) -> tuple[SpaceModel, torch.Tensor, torch.Tensor]:
    """Two clusters (female/male) with an age direction, unit-ish norms."""
    gen = torch.Generator().manual_seed(seed)
    female_dir = torch.zeros(DIM)
    female_dir[0] = 3.0
    age_dir = torch.zeros(DIM)
    age_dir[1] = 2.0
    vectors, genders, ages = [], [], []
    for index in range(60):
        female = index % 2 == 0
        old = index % 3 == 0
        vector = torch.randn(DIM, generator=gen) * 0.3 + torch.full((DIM,), 1.0)
        vector = vector + (female_dir if female else -female_dir) + (age_dir if old else -age_dir)
        vectors.append(vector)
        genders.append("f" if female else "m")
        ages.append(75.0 if old else 25.0)
    return fit_space(vectors, genders, ages, sources={"synthetic": 60}), female_dir, age_dir


# ── labels ──────────────────────────────────────────────────────────────


def test_gender_labels_use_whole_words() -> None:
    assert described_gender("A warm female narrator in her fifties") == "f"
    assert described_gender("A calm man, native German speaker") == "m"
    assert described_gender("A deep male voice") == "m", "'female' must not match inside 'male' and vice versa"
    assert described_gender("The narrator speaks slowly") is None, "'he' inside 'the' is not a male cue"
    assert described_gender("Ein älterer Erzähler aus Bayern") == "m"
    assert described_gender("Eine Erzählerin") == "f"
    assert described_gender("A man and a woman") is None


def test_age_labels_from_numbers_decades_and_words() -> None:
    assert described_age("about 68 years old") == 68
    assert described_age("in his late sixties") == 68
    assert described_age("early twenties") == 22
    assert described_age("an elderly storyteller") == 75
    assert described_age("a young barista") == 24
    assert described_age("calm and warm") is None


# ── space math ────────────────────────────────────────────────────────────


def test_fit_space_learns_axes_and_samples_reproducibly() -> None:
    space, female_dir, _age = _synthetic_space()
    assert set(space.axes) == {"age", "gender"}
    assert space.counts["female_labelled"] == 30 and space.counts["male_labelled"] == 30
    first, again = space.sample(7), space.sample(7)
    assert torch.allclose(first, again), "same seed, same voice"
    assert abs(float(first.norm()) - space.target_norm) < 1e-3, "samples sit at the typical norm"
    female = space.sample(11, gender="f")
    male = space.sample(11, gender="m")
    assert space.gender_score(female) > 0 > space.gender_score(male)


def test_axis_moves_keep_the_norm_and_move_the_score() -> None:
    space, _female, _age = _synthetic_space()
    male = space.sample(3, gender="m")
    moved = space.move(male, "gender", 1.0)
    assert abs(float(moved.norm()) - float(male.norm())) < 1e-4
    assert space.gender_score(moved) > space.gender_score(male)
    with pytest.raises(ValueError, match="no 'pitch' axis"):
        space.move(male, "pitch", 1.0)


def test_space_state_round_trips(tmp_path: Path) -> None:
    space, _f, _a = _synthetic_space()
    torch.save(space.to_state(), tmp_path / "space.pt")
    loaded = SpaceModel.from_state(torch.load(tmp_path / "space.pt", weights_only=False))
    assert torch.allclose(loaded.sample(5), space.sample(5))
    assert loaded.fingerprint == space.fingerprint


def test_space_refuses_too_few_voices() -> None:
    with pytest.raises(ValueError, match="at least"):
        fit_space([torch.ones(DIM)] * 5, [None] * 5, [None] * 5)


def test_vectors_serialise_compactly_and_stay_server_side() -> None:
    vector = torch.linspace(-1, 1, 2048)
    payload = encode_vector(vector)
    assert payload["dim"] == 2048 and payload["dtype"] == "float16"
    assert torch.allclose(decode_vector(payload), vector, atol=1e-3)
    public = public_conditioning({"recipe": {}, "vector": payload})
    assert "b64" not in public["vector"] and public["vector"]["sha1"] == payload["sha1"]


# ── recipes ─────────────────────────────────────────────────────────────────


def test_recipe_validation() -> None:
    validate_recipe({"sources": [{"generation_id": "a"}]})
    validate_recipe({"sample": {"seed": 1}, "moves": {"age": 1.5}})
    for bad, message in (
        ({}, "at least one source or a sample"),
        ({"sources": [{"generation_id": "a"}], "sample": {"seed": 1}}, "either sources or a sample"),
        ({"sources": [{"generation_id": "a", "weight": 0}]}, "must not all be zero"),
        ({"sample": {"seed": 1}, "moves": {"pitch": 1}}, "Unknown axis"),
        ({"sample": {"seed": 1}, "moves": {"age": 5}}, "limited"),
    ):
        with pytest.raises(ValueError, match=message):
            validate_recipe(bad)


def test_resolve_blends_sources_and_records_a_trace() -> None:
    space, _f, _a = _synthetic_space()
    vectors = {"a": space.sample(1, gender="f"), "b": space.sample(2, gender="m")}

    def lookup(source: SourceRef):
        return vectors[source.ref], "audio"

    blended, trace = resolve_recipe(
        {"sources": [{"generation_id": "a", "weight": 1}, {"generation_id": "b", "weight": 1}], "moves": {"age": 1}},
        lookup,
        space,
    )
    assert [s["ref"] for s in trace["sources"]] == ["a", "b"]
    assert trace["moves"] == {"age": 1.0}
    assert trace["space"]["fingerprint"] == space.fingerprint
    assert "gender_score" in trace
    assert blended.shape == (DIM,)
    sampled, sample_trace = resolve_recipe({"sample": {"seed": 9, "gender": "f"}}, lookup, space)
    assert sample_trace["sample"]["seed"] == 9 and space.gender_score(sampled) > 0
    with pytest.raises(ValueError, match="learned speaker space"):
        resolve_recipe({"sample": {"seed": 9}}, lookup, None)


def test_recipe_model_serialises_minimal_dicts() -> None:
    recipe = models.SpeakerRecipe(sources=[{"generation_id": "g"}], moves={"age": 0.0, "gender": 0.5})
    assert recipe.as_dict() == {"sources": [{"generation_id": "g", "weight": 1.0}], "moves": {"gender": 0.5}}
    assert models.SpeakerRecipe(sample={"seed": 3}).as_dict() == {"sample": {"seed": 3, "spread": 1.0}}


# ── engines ───────────────────────────────────────────────────────────────


def test_engine_sets_include_the_experimental_hybrid() -> None:
    assert "qwen_hybrid" in QWEN_OPTIMIZED_ENGINES and "qwen_hybrid" in HYBRID_ENGINES
    assert VECTOR_ENGINES == {"qwen_custom_voice", "qwen_voice_design", "qwen_hybrid"}
    config_ = get_model_config("qwen-hybrid-1.7B")
    assert config_ is not None and config_.engine == "qwen_hybrid"


def test_profile_engine_rules_with_recipes() -> None:
    draft = SimpleNamespace(id="d", voice_type="designed", design_prompt="A calm narrator")
    clone = SimpleNamespace(id="c", voice_type="cloned")
    preset = SimpleNamespace(id="p", voice_type="preset", preset_engine="qwen_custom_voice", preset_voice_id="ryan")
    profile_services.validate_profile_engine(draft, "qwen_custom_voice", has_recipe=True)
    profile_services.validate_profile_engine(draft, "qwen_voice_design", has_recipe=True)
    profile_services.validate_profile_engine(clone, "qwen_custom_voice", has_recipe=True)
    profile_services.validate_profile_engine(draft, "qwen_hybrid")  # design from the brief
    profile_services.validate_profile_engine(clone, "qwen_hybrid")  # directed clone
    with pytest.raises(ValueError, match="vector-capable"):
        profile_services.validate_profile_engine(draft, "qwen", has_recipe=True)
    with pytest.raises(ValueError, match="designed or cloned"):
        profile_services.validate_profile_engine(preset, "qwen_custom_voice", has_recipe=True)
    with pytest.raises(ValueError, match="designed draft"):
        profile_services.validate_profile_engine(clone, "qwen_voice_design", has_recipe=True)
    with pytest.raises(ValueError):
        profile_services.validate_profile_engine(draft, "qwen_custom_voice")  # no recipe: still design-only


class _FakeInternal:
    def __init__(self):
        self.calls: list[dict] = []
        self.speech_tokenizer = SimpleNamespace(
            decode=lambda items: ([np.zeros(1200, dtype="float32") for _ in items], 24_000)
        )
        self.talker = SimpleNamespace(get_input_embeddings=lambda: SimpleNamespace(weight=torch.zeros(10, DIM)))

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        rows = len(kwargs.get("input_ids") or [1])
        return ([torch.zeros(20, 16) for _ in range(rows)], None)


class _FakeVoiceDesignModel:
    def __init__(self):
        self.model = _FakeInternal()
        self.model.tts_model_size = "1b7"
        self.design_calls: list[dict] = []

    def generate_voice_design(self, *, text, instruct, language, **kwargs):
        self.design_calls.append({"text": text, "instruct": instruct})
        self.model.generate(input_ids=list(text))
        return [np.zeros(2400, dtype="float32") for _ in text], 24_000

    def _validate_languages(self, languages):
        return None

    def _tokenize_texts(self, texts):
        return [torch.zeros(3, dtype=torch.long) for _ in texts]

    def _build_assistant_text(self, text):
        return text

    def _build_instruct_text(self, text):
        return text

    def _merge_generate_kwargs(self, **kwargs):
        return kwargs


@pytest.mark.asyncio
async def test_voice_design_renders_anchored_rows_with_the_vector_and_plain_rows_upstream() -> None:
    backend = QwenVoiceDesignBackend()
    backend.device = "cpu"
    backend.model = _FakeVoiceDesignModel()
    backend._current_model_size = "1.7B"
    backend._serving_runtime_logged = True
    anchored = {"voice_type": "speaker_embedding", "speaker_embedding": torch.ones(DIM), "design_prompt": "Brief"}
    plain = {"voice_type": "designed", "design_prompt": "Brief"}
    wavs, _sr = await backend.generate_batch(
        ["A", "B", "C"], [anchored, plain, anchored], ["de", "de", "de"], seed=1,
        instructs=["The same voice, but older", None, "The same voice, as a woman"],
    )
    assert len(wavs) == 3
    vector_calls = [call for call in backend.model.model.calls if "voice_clone_prompt" in call]
    assert len(vector_calls) == 1 and len(vector_calls[0]["voice_clone_prompt"]["ref_spk_embedding"]) == 2
    assert backend.model.design_calls == [{"text": ["B"], "instruct": ["Brief"]}]
    assert backend.request_acoustic_frames == 60, "frames of both model calls are summed"


# ── route ─────────────────────────────────────────────────────────────────


def _tone(path: Path, seconds: float = 4.0) -> None:
    t = np.arange(int(24_000 * seconds)) / 24_000
    sf.write(str(path), (0.2 * np.sin(2 * np.pi * 160 * t)).astype("float32"), 24_000)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "_data_dir", tmp_path)
    (tmp_path / "generations").mkdir()
    _tone(tmp_path / "generations" / "take.wav")
    engine = create_engine(f"sqlite:///{tmp_path / 'lab.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = session_factory()
    db.add(VoiceProfile(id="draft", name="Lab · narrator", language="de", voice_type="designed",
                        design_prompt="An older Bavarian science narrator", default_engine="qwen_voice_design"))
    db.add(Generation(id="take", profile_id="draft", text="Servus.", language="de", engine="qwen_voice_design",
                      instruct="An older Bavarian science narrator", audio_path="generations/take.wav",
                      duration=4.0, status="completed"))
    db.add(Generation(id="busy", profile_id="draft", text="x", language="de", audio_path="", status="generating"))
    db.commit()
    db.close()
    app = FastAPI()
    app.include_router(generations_router)
    app.include_router(studio_router)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    queued: list = []

    def fake_enqueue(job_id, coroutine):
        queued.append(job_id)
        coroutine.close()

    monkeypatch.setattr(generation_routes, "enqueue_generation", fake_enqueue)
    test_client = TestClient(app)
    test_client.queued = queued  # type: ignore[attr-defined]
    return test_client


def _lab_batch(engine: str, items: list[dict]) -> dict:
    return {"engine": engine, "batch_size": 4, "source": "studio_voice_lab", "sort_by_length": False, "items": items}


def test_recipe_rows_queue_under_a_draft_and_record_the_pending_recipe(client: TestClient) -> None:
    response = client.post("/generate/qwen-batch", json=_lab_batch("qwen_custom_voice", [
        {"profile_id": "draft", "text": "Servus miteinander.", "language": "de", "seed": 5,
         "instruct": "Speak with dry humour.", "speaker": {"sources": [{"generation_id": "take"}]}},
        {"profile_id": "draft", "text": "Servus miteinander.", "language": "de", "seed": 5,
         "speaker": {"sources": [{"generation_id": "take"}], "moves": {"age": -0.8}, "label": "younger"}},
    ]))
    assert response.status_code == 200, response.text
    rows = response.json()["generations"]
    assert [row["engine"] for row in rows] == ["qwen_custom_voice"] * 2
    assert rows[0]["instruct"] == "Speak with dry humour."
    assert rows[0]["conditioning"]["status"] == "pending"
    assert rows[1]["conditioning"]["recipe"] == {
        "sources": [{"generation_id": "take", "weight": 1.0}], "moves": {"age": -0.8}, "label": "younger",
    }
    assert len(client.queued) == 1


def test_anchored_design_rows_default_to_the_draft_brief(client: TestClient) -> None:
    response = client.post("/generate/qwen-batch", json=_lab_batch("qwen_voice_design", [
        {"profile_id": "draft", "text": "Servus.", "language": "de", "speaker": {"sources": [{"generation_id": "take"}]}},
    ]))
    assert response.status_code == 200, response.text
    assert response.json()["generations"][0]["instruct"] == "An older Bavarian science narrator"


def test_hybrid_designs_from_the_brief_without_a_recipe(client: TestClient) -> None:
    response = client.post("/generate/qwen-batch", json=_lab_batch("qwen_hybrid", [
        {"profile_id": "draft", "text": "Servus.", "language": "de"},
    ]))
    assert response.status_code == 200, response.text
    row = response.json()["generations"][0]
    assert row["instruct"] == "An older Bavarian science narrator" and row["model_size"] == "1.7B"


def test_recipe_rows_fail_fast_on_missing_or_unfinished_sources(client: TestClient) -> None:
    for speaker, message in (
        ({"sources": [{"generation_id": "nope"}]}, "not found"),
        ({"sources": [{"generation_id": "busy"}]}, "no finished audio"),
        ({"sources": [{"generation_id": "take", "via": "conditioning"}]}, "no stored speaker vector"),
    ):
        response = client.post("/generate/qwen-batch", json=_lab_batch("qwen_custom_voice", [
            {"profile_id": "draft", "text": "x", "language": "de", "speaker": speaker},
        ]))
        assert response.status_code == 400 and message in response.json()["detail"], response.text
    plain_base = client.post("/generate/qwen-batch", json=_lab_batch("qwen", [
        {"profile_id": "draft", "text": "x", "language": "de", "speaker": {"sources": [{"generation_id": "take"}]}},
    ]))
    assert plain_base.status_code == 400


def test_capabilities_advertise_the_voice_lab_foundations(client: TestClient) -> None:
    features = client.get("/studio/capabilities").json()["features"]
    assert features["speaker_recipes"] and features["voice_analysis"] and features["hybrid_engine"]


def test_siblings_stay_near_their_center_and_keep_its_norm() -> None:
    space, _f, _a = _synthetic_space()
    center = space.sample(21, gender="m")

    def lookup(source: SourceRef):
        return center, "conditioning"

    near, trace = resolve_recipe({"sample": {"seed": 4, "spread": 0.3, "around": {"generation_id": "c"}}}, lookup, space)
    far = space.sample(99)
    assert abs(float(near.norm()) - float(center.norm())) < 1e-4
    assert space.centred_similarity(near, center) > space.centred_similarity(far, center)
    assert trace["sample"]["around"]["ref"] == "c" and trace["sources"][0]["role"] == "center"
    again, _ = resolve_recipe({"sample": {"seed": 4, "spread": 0.3, "around": {"generation_id": "c"}}}, lookup, space)
    assert torch.allclose(near, again), "siblings are reproducible"
