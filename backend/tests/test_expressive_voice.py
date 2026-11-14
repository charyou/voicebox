"""Contract tests for expressive cloned voices (CustomVoice + speaker vectors).

No model is loaded: qwen-tts is replaced by small fakes that record calls.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf
import torch

from backend.backends import INSTRUCT_ENGINES, QWEN_OPTIMIZED_ENGINES, TTS_CORESIDENT_GROUPS
from backend.backends.pytorch_backend import PyTorchTTSBackend
from backend.backends.qwen_custom_voice_backend import (
    EXPRESSIVE_CLONE_PROMPT_KIND,
    QwenCustomVoiceBackend,
    is_speaker_embedding_prompt,
)
from backend.backends.qwen_speaker import (
    blend_speaker_embeddings,
    generate_with_speaker_embeddings,
    native_speaker_embedding,
    speaker_similarity,
)
from backend.services import profiles as profile_services

DIM = 8
SR = 24_000


# ── fakes ────────────────────────────────────────────────────────────────


class _Embedding(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.weight = torch.nn.Parameter(torch.arange(40 * DIM, dtype=torch.float32).reshape(40, DIM))


class _FakeInner:
    def __init__(self, size: str = "1b7"):
        self.tts_model_size = size
        self.config = SimpleNamespace(
            talker_config=SimpleNamespace(
                spk_id={"ryan": 3, "dylan": 5},
                spk_is_dialect={"ryan": False, "dylan": "beijing_dialect"},
            )
        )
        embedding = _Embedding()
        self.talker = SimpleNamespace(get_input_embeddings=lambda: embedding)
        self.speech_tokenizer = SimpleNamespace(
            decode=lambda items: ([np.full(SR // 10, float(i), dtype="float32") for i, _ in enumerate(items)], SR)
        )
        self.generate_calls: list[dict] = []

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        return [torch.zeros(7, 16) for _ in kwargs["input_ids"]], None


class _FakeWrapper:
    def __init__(self, size: str = "1b7"):
        self.model = _FakeInner(size)
        self.custom_calls: list[dict] = []

    def _validate_languages(self, languages):
        if any(lang not in {"german", "english", "chinese", "auto"} for lang in languages):
            raise ValueError("bad language")

    def _build_assistant_text(self, text):
        return f"A:{text}"

    def _build_instruct_text(self, instruct):
        return f"I:{instruct}"

    def _tokenize_texts(self, texts):
        return [torch.tensor([[len(t)]]) for t in texts]

    def _merge_generate_kwargs(self, **kwargs):
        return {"temperature": 0.9, **kwargs}

    def generate_custom_voice(self, *, text, speaker, language, instruct):
        self.custom_calls.append({"text": text, "speaker": speaker, "language": language, "instruct": instruct})
        return [np.zeros(SR // 10, dtype="float32") for _ in text], SR


# ── speaker vectors ──────────────────────────────────────────────────────


def test_blend_preserves_weighted_norm_and_interpolates_direction() -> None:
    a = torch.tensor([3.0, 0.0])
    b = torch.tensor([0.0, 1.0])
    mixed = blend_speaker_embeddings([a, b], [1, 1])
    assert float(mixed.norm()) == pytest.approx(2.0)  # mean of 3 and 1
    assert speaker_similarity(mixed, a) > 0.9  # direction leans toward the larger vector
    assert torch.allclose(blend_speaker_embeddings([a, b], [1, 0]), a)
    with pytest.raises(ValueError, match="one weight per vector"):
        blend_speaker_embeddings([a, b], [1])
    with pytest.raises(ValueError, match="non-negative"):
        blend_speaker_embeddings([a, b], [0, 0])
    with pytest.raises(ValueError, match="non-negative"):
        blend_speaker_embeddings([a, b], [-1, 2])


def test_native_speaker_embedding_is_the_codec_table_row() -> None:
    wrapper = _FakeWrapper()
    row = native_speaker_embedding(wrapper, "Ryan")
    assert torch.equal(row, wrapper.model.talker.get_input_embeddings().weight[3])
    with pytest.raises(ValueError, match="Unknown CustomVoice speaker"):
        native_speaker_embedding(wrapper, "nobody")


def test_generate_with_speaker_embeddings_uses_the_x_vector_prompt_slot() -> None:
    wrapper = _FakeWrapper()
    vectors = [torch.ones(DIM), torch.zeros(DIM)]
    wavs, sr = generate_with_speaker_embeddings(
        wrapper, ["Hallo", "Welt"], vectors, ["german", "german"], ["Sprich traurig.", None]
    )
    assert sr == SR
    assert len(wavs) == 2
    call = wrapper.model.generate_calls[-1]
    prompt = call["voice_clone_prompt"]
    assert prompt["x_vector_only_mode"] == [True, True]
    assert prompt["icl_mode"] == [False, False]
    assert prompt["ref_code"] == [None, None]
    assert torch.equal(prompt["ref_spk_embedding"][0], vectors[0])
    assert call["instruct_ids"][1] is None
    assert call["instruct_ids"][0] is not None
    assert call["non_streaming_mode"] is True
    assert "speakers" not in call, "speaker names must not override the vector"


def test_generate_with_speaker_embeddings_rejects_mismatched_dimensions() -> None:
    with pytest.raises(ValueError, match="sizes must match"):
        generate_with_speaker_embeddings(_FakeWrapper(), ["x"], [torch.ones(DIM + 1)], ["german"])


def test_small_custom_voice_drops_instructions() -> None:
    wrapper = _FakeWrapper(size="0b6")
    generate_with_speaker_embeddings(wrapper, ["x"], [torch.ones(DIM)], ["german"], ["angry"])
    assert wrapper.model.generate_calls[-1]["instruct_ids"] == [None]


# ── backend ──────────────────────────────────────────────────────────────


def _backend() -> QwenCustomVoiceBackend:
    backend = QwenCustomVoiceBackend()
    backend.device = "cpu"
    backend.model = _FakeWrapper()
    backend._current_model_size = "1.7B"
    backend._serving_runtime_logged = True
    return backend


def test_custom_voice_is_on_the_shared_optimized_core() -> None:
    assert issubclass(QwenCustomVoiceBackend, PyTorchTTSBackend)
    assert "qwen_custom_voice" in QWEN_OPTIMIZED_ENGINES
    assert "qwen_custom_voice" in INSTRUCT_ENGINES
    assert any({"qwen", "qwen_custom_voice"} <= group for group in TTS_CORESIDENT_GROUPS)
    backend = QwenCustomVoiceBackend()
    assert backend._get_model_path("1.7B") == "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
    assert backend.OWNS_VOICE_PROMPT_CACHE is False


def test_native_only_batches_keep_the_upstream_call() -> None:
    backend = _backend()
    presets = [{"voice_type": "preset", "preset_voice_id": "Ryan"}, {"voice_type": "preset", "preset_voice_id": "Dylan"}]
    wavs, _ = backend._synthesize_batch(["a", "b"], presets, ["german", "chinese"], ["happy", None])
    assert len(wavs) == 2
    assert backend.model.custom_calls[-1]["speaker"] == ["Ryan", "Dylan"]
    assert backend.model.custom_calls[-1]["instruct"] == ["happy", ""]
    assert backend.model.model.generate_calls == []


def test_mixed_batches_convert_presets_to_table_vectors_and_split_dialects() -> None:
    backend = _backend()
    clone = {"voice_type": EXPRESSIVE_CLONE_PROMPT_KIND, "speaker_embedding": torch.full((DIM,), 7.0)}
    prompts = [clone, {"preset_voice_id": "Ryan"}, {"preset_voice_id": "Dylan"}]
    wavs, sr = backend._synthesize_batch(
        ["eins", "zwei", "drei"], prompts, ["german", "german", "chinese"], ["calm", None, None]
    )
    assert sr == SR
    assert len(wavs) == 3
    vector_call = backend.model.model.generate_calls[-1]
    embeds = vector_call["voice_clone_prompt"]["ref_spk_embedding"]
    assert len(embeds) == 2  # clone + Ryan; Dylan+Chinese keeps its dialect tag upstream
    assert torch.equal(embeds[0], clone["speaker_embedding"])
    assert torch.equal(embeds[1], backend.model.model.talker.get_input_embeddings().weight[3])
    assert backend.model.custom_calls[-1]["speaker"] == ["Dylan"]


def test_cloned_profile_prompt_is_a_cached_speaker_vector(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio = tmp_path / "ref.wav"
    sf.write(str(audio), np.zeros(SR, dtype="float32"), SR)
    backend = _backend()
    calls: list[str] = []

    class _Encoder:
        def embed(self, path):
            calls.append(str(path))
            return torch.ones(DIM)

    monkeypatch.setattr(backend, "_base_checkpoint_dir", lambda size: tmp_path)
    monkeypatch.setattr("backend.backends.qwen_speaker.get_speaker_encoder", lambda *a, **k: _Encoder())
    import asyncio

    prompt, cached = asyncio.run(backend.create_voice_prompt(str(audio), "ignored transcript"))
    assert is_speaker_embedding_prompt(prompt)
    assert not cached
    prompt2, cached2 = asyncio.run(backend.create_voice_prompt(str(audio), "ignored transcript"))
    assert cached2
    assert torch.equal(prompt2["speaker_embedding"], prompt["speaker_embedding"])
    assert len(calls) == 1


def test_missing_base_checkpoint_explains_the_download(monkeypatch: pytest.MonkeyPatch) -> None:
    backend = _backend()
    monkeypatch.setattr("backend.backends.qwen_speaker.resolve_checkpoint_dir", lambda repo: None)
    with pytest.raises(ValueError, match=r"Download 'qwen-tts-1\.7B'"):
        backend._base_checkpoint_dir("1.7B")


def test_cloned_profiles_may_use_custom_voice_but_presets_stay_on_their_engine() -> None:
    cloned = SimpleNamespace(id="c", voice_type="cloned")
    profile_services.validate_profile_engine(cloned, "qwen_custom_voice")
    preset = SimpleNamespace(id="p", voice_type="preset", preset_engine="kokoro", preset_voice_id="am_adam")
    with pytest.raises(ValueError, match="only supports engine"):
        profile_services.validate_profile_engine(preset, "qwen_custom_voice")


# ── runaway guard ────────────────────────────────────────────────────────


def test_frame_budget_scales_with_the_longest_row(monkeypatch: pytest.MonkeyPatch) -> None:
    from backend.backends.pytorch_backend import qwen_frame_budget

    short = qwen_frame_budget(["Hallo."])
    long = qwen_frame_budget(["a" * 400, "kurz"])
    assert short == 64 or short < 200
    assert long == int(np.ceil((400 / 4.0 + 10) * 12.5))
    assert qwen_frame_budget(["你好世界" * 10]) > qwen_frame_budget(["abcd" * 10]), "CJK is slower per character"
    assert long < 8192, "far below the checkpoint default"
    monkeypatch.setenv("VOICEBOX_QWEN_FRAME_CAP", "0")
    assert qwen_frame_budget(["x"]) is None


def test_frame_cap_hits_are_counted_and_forwarded() -> None:
    backend = _backend()
    backend._frame_budget = 100
    assert backend._generation_kwargs() == {"max_new_tokens": 100}
    backend._note_frame_cap(99)
    assert backend.frame_cap_hits == 0
    backend._note_frame_cap(100)
    assert backend.frame_cap_hits == 1
    backend._frame_budget = None
    assert backend._generation_kwargs() == {}
