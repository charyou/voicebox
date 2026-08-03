from pathlib import Path

import torch

from backend.backends.pytorch_backend import PyTorchTTSBackend
from backend.utils import cache


def _reset_cache(monkeypatch, tmp_path: Path, *, entries: int = 8, byte_limit: int = 1024) -> None:
    monkeypatch.setattr(cache, "_get_cache_dir", lambda: tmp_path)
    monkeypatch.setenv(cache.VOICE_PROMPT_CACHE_MAX_ENTRIES_ENV, str(entries))
    monkeypatch.setenv(cache.VOICE_PROMPT_CACHE_MAX_BYTES_ENV, str(byte_limit))
    cache.clear_voice_prompt_cache()


def test_cache_key_memo_avoids_rehashing_unchanged_audio(monkeypatch, tmp_path: Path) -> None:
    _reset_cache(monkeypatch, tmp_path)
    audio = tmp_path / "reference.wav"
    audio.write_bytes(b"unchanged reference")
    original_open = Path.open
    reads = 0

    def counting_open(path: Path, *args, **kwargs):
        nonlocal reads
        if path == audio.resolve():
            reads += 1
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counting_open)

    first = cache.get_cache_key(str(audio), "same transcript")
    second = cache.get_cache_key(str(audio), "same transcript")

    assert first == second
    assert reads == 1


def test_cache_key_changes_when_reference_changes(monkeypatch, tmp_path: Path) -> None:
    _reset_cache(monkeypatch, tmp_path)
    audio = tmp_path / "reference.wav"
    audio.write_bytes(b"first")
    first = cache.get_cache_key(str(audio), "transcript")

    audio.write_bytes(b"second-version")

    assert cache.get_cache_key(str(audio), "transcript") != first


def test_memory_cache_is_lru_bounded_and_counts_tensor_bytes(monkeypatch, tmp_path: Path) -> None:
    _reset_cache(monkeypatch, tmp_path, entries=2, byte_limit=32)
    cache.cache_voice_prompt("first", {"code": torch.zeros(4, dtype=torch.float32)})
    cache.cache_voice_prompt("second", {"code": torch.zeros(4, dtype=torch.float32)})
    assert cache.get_cached_voice_prompt("first") is not None

    cache.cache_voice_prompt("third", {"code": torch.zeros(4, dtype=torch.float32)})

    assert list(cache._memory_cache) == ["first", "third"]
    assert cache.get_voice_prompt_cache_stats() == {
        "entries": 2,
        "tensor_bytes": 32,
        "max_entries": 2,
        "max_tensor_bytes": 32,
    }


def test_oversized_prompt_uses_disk_without_retaining_memory(monkeypatch, tmp_path: Path) -> None:
    _reset_cache(monkeypatch, tmp_path, entries=2, byte_limit=8)
    prompt = {"code": torch.zeros(4, dtype=torch.float32)}

    cache.cache_voice_prompt("large", prompt)

    assert cache.get_voice_prompt_cache_stats()["entries"] == 0
    assert (tmp_path / "large.prompt").is_file()


async def test_qwen_backend_accepts_cached_prompt_item_lists(monkeypatch) -> None:
    backend = PyTorchTTSBackend()
    prompt_items = [object()]

    async def loaded(_model_size):
        return None

    monkeypatch.setattr(backend, "load_model_async", loaded)
    monkeypatch.setattr(
        "backend.backends.pytorch_backend.get_cache_key",
        lambda _audio, _text: "key",
    )
    monkeypatch.setattr(
        "backend.backends.pytorch_backend.get_cached_voice_prompt",
        lambda _key: prompt_items,
    )

    prompt, was_cached = await backend.create_voice_prompt("unused.wav", "reference")

    assert prompt is prompt_items
    assert was_cached is True
