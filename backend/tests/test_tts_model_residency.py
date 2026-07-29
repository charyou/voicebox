import pytest

from backend import backends


class FakeBackend:
    def __init__(self, *, loaded: bool):
        self.loaded = loaded
        self.unload_count = 0
        self.loaded_size = None

    def is_loaded(self) -> bool:
        return self.loaded

    def unload_model(self) -> None:
        self.loaded = False
        self.unload_count += 1

    async def load_model_async(self, model_size: str) -> None:
        self.loaded = True
        self.loaded_size = model_size


@pytest.fixture(autouse=True)
def restore_backend_registry():
    original = backends._tts_backends
    backends._tts_backends = {}
    yield
    backends._tts_backends = original


@pytest.mark.asyncio
async def test_single_residency_unloads_other_tts_engine(monkeypatch):
    monkeypatch.delenv(backends.TTS_MODEL_RESIDENCY_ENV, raising=False)
    qwen = FakeBackend(loaded=False)
    tada = FakeBackend(loaded=True)
    backends._tts_backends = {"qwen": qwen, "tada": tada}

    await backends.load_engine_model("qwen", "1.7B")

    assert tada.unload_count == 1
    assert qwen.loaded_size == "1.7B"


@pytest.mark.asyncio
async def test_multi_residency_keeps_other_tts_engine(monkeypatch):
    monkeypatch.setenv(backends.TTS_MODEL_RESIDENCY_ENV, "multi")
    qwen = FakeBackend(loaded=False)
    tada = FakeBackend(loaded=True)
    backends._tts_backends = {"qwen": qwen, "tada": tada}

    await backends.load_engine_model("qwen", "1.7B")

    assert tada.unload_count == 0
    assert qwen.loaded_size == "1.7B"


@pytest.mark.asyncio
async def test_unknown_residency_mode_is_rejected(monkeypatch):
    monkeypatch.setenv(backends.TTS_MODEL_RESIDENCY_ENV, "forever")

    with pytest.raises(ValueError, match=backends.TTS_MODEL_RESIDENCY_ENV):
        await backends.load_engine_model("qwen", "1.7B")
