"""Expressive material for forced-frame rendering (experimental, ADR-0010).

Two kinds of stored acoustic codes, both ``(frames, 16)`` int16 arrays next to the user's other data:

* **kept codes** of a generation (``generations/<id>.codes.npy``), written when a batch asks for ``keep_codes``:
  a take that can be used as a performance for another voice;
* **assets** (``expression-assets/<id>.npy`` + ``<id>.json``): short named events (a laugh, a sob) or example
  performances with their provenance, cut from a kept take or imported from the research runs.

An ``expression`` on a batch row names one of the two as its source. This module resolves it to codes; the engine
(``backends/qwen_expression``) forces them. numpy only - no model is touched here.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from .. import config

CODEBOOKS = 16
FRAME_HZ = 12.5
MAX_FRAMES = 1500  # two minutes: far beyond any line
REGISTERS = ("laugh", "sob", "whisper", "shout", "sigh", "other")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


class ExpressionError(ValueError):
    """A request that cannot be served (unknown source, wrong shape); becomes HTTP 400/404."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def _check_id(value: str, what: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise ExpressionError(f"Invalid {what}.")
    return value


def _validate(codes: Any) -> np.ndarray:
    array = np.asarray(codes)
    if array.ndim != 2 or array.shape[1] != CODEBOOKS or not 1 <= array.shape[0] <= MAX_FRAMES:
        raise ExpressionError(f"Expression codes must have shape (1..{MAX_FRAMES}, {CODEBOOKS}); got {tuple(array.shape)}.")
    if array.min() < 0 or array.max() > 32767:
        raise ExpressionError("Expression codes are out of range.")
    return array.astype(np.int16)


# ── kept codes of a generation ───────────────────────────────────────────


def codes_path(generation_id: str) -> Path:
    return config.get_generations_dir() / f"{_check_id(generation_id, 'generation id')}.codes.npy"


def save_codes(generation_id: str, codes: Any) -> Path:
    path = codes_path(generation_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    with temporary.open("wb") as handle:
        np.save(handle, _validate(codes))
    temporary.replace(path)
    return path


def has_codes(generation_id: str) -> bool:
    return codes_path(generation_id).is_file()


def load_codes(generation_id: str) -> np.ndarray:
    path = codes_path(generation_id)
    if not path.is_file():
        raise ExpressionError(
            f"Take {generation_id} has no kept codes (render it with keep_codes to use it as a performance).", 404
        )
    return _validate(np.load(path))


def delete_codes(generation_id: str) -> None:
    codes_path(generation_id).unlink(missing_ok=True)


# ── assets ───────────────────────────────────────────────────────────────


def assets_dir() -> Path:
    return config.get_data_dir() / "expression-assets"


def _asset_paths(asset_id: str) -> tuple[Path, Path]:
    directory = assets_dir()
    asset_id = _check_id(asset_id, "asset id")
    return directory / f"{asset_id}.npy", directory / f"{asset_id}.json"


def list_assets() -> list[dict[str, Any]]:
    directory = assets_dir()
    if not directory.is_dir():
        return []
    out = []
    for path in sorted(directory.glob("*.json")):
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and path.with_suffix(".npy").is_file():
            out.append(meta)
    return out


def get_asset(asset_id: str) -> dict[str, Any]:
    codes_file, meta_file = _asset_paths(asset_id)
    if not codes_file.is_file() or not meta_file.is_file():
        raise ExpressionError(f"Expression asset {asset_id} does not exist.", 404)
    return json.loads(meta_file.read_text(encoding="utf-8"))


def load_asset(asset_id: str) -> np.ndarray:
    codes_file, _meta = _asset_paths(asset_id)
    if not codes_file.is_file():
        raise ExpressionError(f"Expression asset {asset_id} does not exist.", 404)
    return _validate(np.load(codes_file))


def save_asset(codes: Any, *, register: str, label: str = "", kind: str = "event", text: str = "", language: str = "",
               gender: str = "", voice_profile_id: str | None = None, voice_name: str = "", source: dict | None = None,
               heard: str = "", asset_id: str | None = None) -> dict[str, Any]:
    """Store an asset. ``kind``: ``event`` (a short prefix) or ``performance`` (a whole line)."""
    array = _validate(codes)
    if register not in REGISTERS:
        raise ExpressionError(f"Unknown register {register!r}; use one of {', '.join(REGISTERS)}.")
    if kind not in {"event", "performance"}:
        raise ExpressionError("An asset is an 'event' or a 'performance'.")
    asset_id = _check_id(asset_id, "asset id") if asset_id else f"{register}-{uuid.uuid4().hex[:10]}"
    codes_file, meta_file = _asset_paths(asset_id)
    codes_file.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "schema_version": 1, "id": asset_id, "kind": kind, "register": register, "label": label[:120] or asset_id,
        "frames": int(array.shape[0]), "seconds": round(array.shape[0] / FRAME_HZ, 2), "text": text[:400], "language": language[:8],
        "gender": gender if gender in {"f", "m"} else "", "voice_profile_id": voice_profile_id, "voice_name": voice_name[:120],
        "source": source or {}, "heard": heard[:200], "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with codes_file.open("wb") as handle:
        np.save(handle, array)
    meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


def asset_from_generation(generation_id: str, *, register: str, start_s: float = 0.0, end_s: float | None = None, **meta: Any) -> dict[str, Any]:
    """Cut an asset out of a take's kept codes (seconds are rounded to codec frames of 80 ms)."""
    codes = load_codes(generation_id)
    first = max(0, round(float(start_s) * FRAME_HZ))
    last = codes.shape[0] if end_s is None else min(codes.shape[0], round(float(end_s) * FRAME_HZ))
    if last - first < 2:
        raise ExpressionError("The selected span is shorter than two frames (160 ms).")
    source = {"generation_id": generation_id, "start_frame": first, "end_frame": last, "method": "cut from a kept take"}
    return save_asset(codes[first:last], register=register, source=source, **meta)


def delete_asset(asset_id: str) -> None:
    for path in _asset_paths(asset_id):
        path.unlink(missing_ok=True)


# ── request -> codes ─────────────────────────────────────────────────────


def resolve(spec: dict[str, Any]) -> tuple[np.ndarray, dict[str, Any]]:
    """Codes and a provenance note for a row's ``expression``.

    ``spec``: ``{"generation_id" | "asset", "books": 1..16, "mode": "replay" | "prefix", "max_frames"?}``.
    """
    if spec.get("asset"):
        codes = load_asset(str(spec["asset"]))
        origin = {"asset": str(spec["asset"])}
    elif spec.get("generation_id"):
        codes = load_codes(str(spec["generation_id"]))
        origin = {"generation_id": str(spec["generation_id"])}
    else:
        raise ExpressionError("An expression needs a source: 'generation_id' or 'asset'.")
    limit = spec.get("max_frames")
    if limit:
        codes = codes[: max(2, int(limit))]
    books = int(spec.get("books") or 2)
    mode = str(spec.get("mode") or "replay")
    if mode not in {"replay", "prefix"}:
        raise ExpressionError("Expression mode is 'replay' or 'prefix'.")
    if not 1 <= books <= CODEBOOKS:
        raise ExpressionError(f"Expression books must be between 1 and {CODEBOOKS}.")
    return codes, {**origin, "books": books, "mode": mode, "frames": int(codes.shape[0])}


def check_sources(spec: dict[str, Any]) -> None:
    """Fail fast at request time when a source does not exist."""
    if spec.get("asset"):
        get_asset(str(spec["asset"]))
    elif spec.get("generation_id"):
        if not has_codes(str(spec["generation_id"])):
            raise ExpressionError(
                f"Take {spec['generation_id']} has no kept codes (render it with keep_codes to use it as a performance).", 404
            )
    else:
        raise ExpressionError("An expression needs a source: 'generation_id' or 'asset'.")
