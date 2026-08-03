"""Voice prompt caching utilities."""

import hashlib
import logging
import os
import pickle
import threading
from collections import OrderedDict
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

import torch

from .. import config

logger = logging.getLogger(__name__)


def _get_cache_dir() -> Path:
    """Get cache directory from config."""
    return config.get_cache_dir()


VOICE_PROMPT_CACHE_MAX_ENTRIES_ENV = "VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES"
VOICE_PROMPT_CACHE_MAX_BYTES_ENV = "VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES"
DEFAULT_VOICE_PROMPT_CACHE_MAX_ENTRIES = 8
DEFAULT_VOICE_PROMPT_CACHE_MAX_BYTES = 512 * 1024 * 1024
_CACHE_KEY_MEMO_MAX_ENTRIES = 256

# Prompt objects may contain GPU tensors. Keep this cache bounded and account
# for live tensor bytes so switching through many profiles cannot retain VRAM
# indefinitely. The persistent disk cache remains the fallback after eviction.
_memory_cache: OrderedDict[str, Any] = OrderedDict()
_memory_cache_sizes: dict[str, int] = {}
_memory_cache_total_bytes = 0
_cache_key_memo: OrderedDict[tuple[Any, ...], str] = OrderedDict()
_cache_lock = threading.RLock()


def _non_negative_env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return max(0, int(raw))
    except ValueError:
        logger.warning("Ignoring invalid %s=%r; using %d", name, raw, default)
        return default


def _memory_cache_limits() -> tuple[int, int]:
    return (
        _non_negative_env_int(
            VOICE_PROMPT_CACHE_MAX_ENTRIES_ENV,
            DEFAULT_VOICE_PROMPT_CACHE_MAX_ENTRIES,
        ),
        _non_negative_env_int(
            VOICE_PROMPT_CACHE_MAX_BYTES_ENV,
            DEFAULT_VOICE_PROMPT_CACHE_MAX_BYTES,
        ),
    )


def _tensor_bytes(value: Any, seen: set[int] | None = None) -> int:
    """Estimate tensor storage retained by a nested prompt object."""
    if seen is None:
        seen = set()
    identity = id(value)
    if identity in seen:
        return 0
    seen.add(identity)

    if isinstance(value, torch.Tensor):
        return value.numel() * value.element_size()
    if isinstance(value, dict):
        return sum(_tensor_bytes(item, seen) for item in value.values())
    if isinstance(value, (list, tuple, set)):
        return sum(_tensor_bytes(item, seen) for item in value)
    if is_dataclass(value) and not isinstance(value, type):
        return sum(_tensor_bytes(getattr(value, item.name), seen) for item in fields(value))
    return 0


def _remember_prompt(cache_key: str, voice_prompt: Any) -> bool:
    """Insert a prompt into the bounded in-memory LRU.

    Returns ``False`` when in-memory caching is disabled or the single prompt
    exceeds the byte budget. The caller may still persist it to disk.
    """
    global _memory_cache_total_bytes

    max_entries, max_bytes = _memory_cache_limits()
    prompt_bytes = _tensor_bytes(voice_prompt)
    with _cache_lock:
        if cache_key in _memory_cache:
            _memory_cache.pop(cache_key)
            _memory_cache_total_bytes -= _memory_cache_sizes.pop(cache_key)

        if max_entries == 0 or max_bytes == 0 or prompt_bytes > max_bytes:
            return False

        _memory_cache[cache_key] = voice_prompt
        _memory_cache_sizes[cache_key] = prompt_bytes
        _memory_cache_total_bytes += prompt_bytes

        while len(_memory_cache) > max_entries or _memory_cache_total_bytes > max_bytes:
            evicted_key, _ = _memory_cache.popitem(last=False)
            _memory_cache_total_bytes -= _memory_cache_sizes.pop(evicted_key)
            logger.debug("Evicted voice prompt %s from the in-memory LRU", evicted_key)
    return True


def _load_prompt_file(cache_file: Path) -> Any:
    """Load a prompt with weights-only safety and a narrow Qwen allowlist."""
    try:
        return torch.load(cache_file, weights_only=True)
    except pickle.UnpicklingError as error:
        if "VoiceClonePromptItem" not in str(error):
            raise

        # qwen-tts 0.1.1 persists its public prompt dataclass. Allow exactly
        # that installed type instead of falling back to weights_only=False,
        # which could execute arbitrary pickle payloads from the cache folder.
        from qwen_tts.inference.qwen3_tts_model import VoiceClonePromptItem

        safe_globals = getattr(torch.serialization, "safe_globals", None)
        if safe_globals is None:  # pragma: no cover - old Torch fallback
            raise
        with safe_globals([VoiceClonePromptItem]):
            return torch.load(cache_file, weights_only=True)


def get_cache_key(audio_path: str, reference_text: str) -> str:
    """
    Generate cache key from audio file and reference text.

    Args:
        audio_path: Path to audio file
        reference_text: Reference text

    Returns:
        Cache key (MD5 hash)
    """
    path = Path(audio_path).resolve()
    stat = path.stat()
    memo_key = (
        str(path),
        stat.st_size,
        stat.st_mtime_ns,
        stat.st_ctime_ns,
        reference_text,
    )
    with _cache_lock:
        cached_key = _cache_key_memo.get(memo_key)
        if cached_key is not None:
            _cache_key_memo.move_to_end(memo_key)
            return cached_key

    # Preserve the existing on-disk key format while avoiding another full
    # read for an unchanged reference during this process lifetime.
    with path.open("rb") as file:
        audio_bytes = file.read()

    # Combine audio bytes and text
    combined = audio_bytes + reference_text.encode("utf-8")

    # Generate hash
    cache_key = hashlib.md5(combined).hexdigest()
    with _cache_lock:
        _cache_key_memo[memo_key] = cache_key
        _cache_key_memo.move_to_end(memo_key)
        while len(_cache_key_memo) > _CACHE_KEY_MEMO_MAX_ENTRIES:
            _cache_key_memo.popitem(last=False)
    return cache_key


def get_cached_voice_prompt(cache_key: str) -> Any | None:
    """
    Get cached voice prompt if available.

    Args:
        cache_key: Cache key

    Returns:
        Cached voice prompt (dict or tensor) or None
    """
    # Check in-memory cache
    with _cache_lock:
        prompt = _memory_cache.get(cache_key)
        if prompt is not None:
            _memory_cache.move_to_end(cache_key)
            return prompt

    # Check disk cache
    cache_file = _get_cache_dir() / f"{cache_key}.prompt"
    if cache_file.exists():
        try:
            prompt = _load_prompt_file(cache_file)
            _remember_prompt(cache_key, prompt)
            return prompt
        except Exception:
            # Cache file corrupted, delete it
            cache_file.unlink()

    return None


def cache_voice_prompt(cache_key: str, voice_prompt: Any) -> None:
    """
    Cache voice prompt to memory and disk.

    Args:
        cache_key: Cache key
        voice_prompt: Voice prompt (dict or tensor)
    """
    # Store in memory
    _remember_prompt(cache_key, voice_prompt)

    # Store on disk (torch.save can handle both dicts and tensors)
    cache_file = _get_cache_dir() / f"{cache_key}.prompt"
    torch.save(voice_prompt, cache_file)


def clear_voice_prompt_cache() -> int:
    """
    Clear all voice prompt caches (memory and disk).

    Returns:
        Number of cache files deleted
    """
    # Clear memory cache
    clear_memory_voice_prompt_cache(clear_key_memo=True)

    # Clear disk cache
    cache_dir = _get_cache_dir()
    deleted_count = 0

    if cache_dir.exists():
        # Delete prompt cache files
        for cache_file in cache_dir.glob("*.prompt"):
            try:
                cache_file.unlink()
                deleted_count += 1
            except Exception as e:
                logger.warning("Failed to delete cache file %s: %s", cache_file, e)

        # Delete combined audio files
        for audio_file in cache_dir.glob("combined_*.wav"):
            try:
                audio_file.unlink()
                deleted_count += 1
            except Exception as e:
                logger.warning("Failed to delete combined audio file %s: %s", audio_file, e)

    return deleted_count


def clear_memory_voice_prompt_cache(*, clear_key_memo: bool = False) -> None:
    """Drop live prompt objects without deleting the persistent disk cache."""
    global _memory_cache_total_bytes

    with _cache_lock:
        _memory_cache.clear()
        _memory_cache_sizes.clear()
        _memory_cache_total_bytes = 0
        if clear_key_memo:
            _cache_key_memo.clear()


def get_voice_prompt_cache_stats() -> dict[str, int]:
    """Return bounded-memory cache accounting for diagnostics and tests."""
    max_entries, max_bytes = _memory_cache_limits()
    with _cache_lock:
        return {
            "entries": len(_memory_cache),
            "tensor_bytes": _memory_cache_total_bytes,
            "max_entries": max_entries,
            "max_tensor_bytes": max_bytes,
        }


def clear_profile_cache(profile_id: str) -> int:
    """
    Clear cache files for a specific profile.

    Args:
        profile_id: Profile ID

    Returns:
        Number of cache files deleted
    """
    cache_dir = _get_cache_dir()
    deleted_count = 0

    if cache_dir.exists():
        # Delete combined audio files for this profile
        pattern = f"combined_{profile_id}_*.wav"
        for audio_file in cache_dir.glob(pattern):
            try:
                audio_file.unlink()
                deleted_count += 1
            except Exception as e:
                logger.warning("Failed to delete combined audio file %s: %s", audio_file, e)

    return deleted_count
