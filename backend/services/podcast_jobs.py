"""Durable Studio Podcast job snapshots layered over generation history."""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from .. import config
from ..database import Generation, VoiceProfile

_job_lock = threading.Lock()
PODCAST_JOB_SCHEMA_VERSION = 1


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _safe_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", value):
        raise ValueError("Invalid Podcast job id")
    return value


def _job_path(batch_id: str) -> Path:
    return config.get_data_dir() / "studio-podcast-jobs" / f"{_safe_id(batch_id)}.json"


def migrate_job_snapshot(record: dict) -> dict:
    """Migrate persisted snapshots to the portable v1 contract on read."""
    version = int(record.get("schema_version", 0))
    if version not in {0, PODCAST_JOB_SCHEMA_VERSION}:
        raise ValueError(f"Unsupported Podcast job schema version {version}")
    migrated = {**record}
    migrated["schema_version"] = PODCAST_JOB_SCHEMA_VERSION
    migrated["kind"] = "durable-job-snapshot"
    migrated["id"] = migrated.get("id") or migrated.get("job_id") or migrated.get("batch_id")
    migrated["exports"] = [
        {
            **{key: value for key, value in export.items() if key != "zip_path"},
            "artifact_name": export.get("artifact_name") or Path(export.get("zip_path", "podcast.zip")).name,
        }
        for export in migrated.get("exports", [])
    ]
    return migrated


def load_job(batch_id: str) -> dict | None:
    path = _job_path(batch_id)
    if not path.is_file():
        return None
    with _job_lock:
        return migrate_job_snapshot(json.loads(path.read_text(encoding="utf-8")))


def save_job(batch_id: str, payload: dict) -> dict:
    path = _job_path(batch_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_job(batch_id) or {}
    now = _now()
    record = {
        **existing,
        **payload,
        "batch_id": batch_id,
        "job_id": payload.get("job_id") or existing.get("job_id") or batch_id,
        "created_at": existing.get("created_at") or payload.get("created_at") or now,
        "updated_at": now,
        "inferred": payload.get("inferred", existing.get("inferred", False)),
        "exports": payload.get("exports", existing.get("exports", [])),
    }
    record = migrate_job_snapshot(record)
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    with _job_lock:
        temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    return record


def infer_job(batch_id: str, db: Session) -> dict | None:
    rows = (
        db.query(Generation, VoiceProfile.name.label("profile_name"))
        .join(VoiceProfile, Generation.profile_id == VoiceProfile.id)
        .filter(Generation.batch_id == batch_id)
        .order_by(Generation.batch_index, Generation.created_at)
        .all()
    )
    if not rows:
        return None
    first = rows[0][0]
    requested_size = next(
        (
            int((row.performance or {}).get("batch_requested_size"))
            for row, _ in rows
            if (row.performance or {}).get("batch_requested_size")
        ),
        1,
    )
    return {
        "schema_version": PODCAST_JOB_SCHEMA_VERSION,
        "kind": "durable-job-snapshot",
        "id": batch_id,
        "batch_id": batch_id,
        "job_id": batch_id,
        "title": f"Podcast {first.created_at:%Y-%m-%d %H:%M}",
        "batch_size": requested_size,
        "mode": first.optimization_mode or "upstream",
        "mix": {
            "preset": "normal",
            "curve": "equal_power",
            "default_crossfade_ms": 70,
            "short_line_chars": 70,
            "short_crossfade_ms": 180,
            "long_line_chars": 260,
            "long_crossfade_ms": 35,
            "cutoff_fade_ms": 45,
            "include_mp3": False,
            "mp3_bitrate_kbps": 192,
        },
        "rows": [
            {
                "generation_id": row.id,
                "source_order": (row.batch_index or 0) + 1,
                "speaker": profile_name,
                "text": row.text,
                "language": row.language,
                "pause_ms": 350,
                "profile_id": row.profile_id,
                "previous_generation_ids": [],
            }
            for row, profile_name in rows
        ],
        "created_at": first.created_at.replace(tzinfo=UTC).isoformat(),
        "updated_at": _now(),
        "inferred": True,
        "exports": [],
    }


def load_or_infer_job(batch_id: str, db: Session) -> dict | None:
    return load_job(batch_id) or infer_job(batch_id, db)


def update_row(batch_id: str, source_order: int, patch: dict, db: Session) -> dict:
    job = load_or_infer_job(batch_id, db)
    if job is None:
        raise KeyError(batch_id)
    rows = job.get("rows", [])
    for index, row in enumerate(rows):
        if int(row["source_order"]) == source_order:
            previous = list(row.get("previous_generation_ids", []))
            if row.get("generation_id") and row["generation_id"] != patch.get("generation_id"):
                previous.append(row["generation_id"])
            rows[index] = {**row, **patch, "previous_generation_ids": previous}
            break
    else:
        raise KeyError(f"row {source_order}")
    job["rows"] = rows
    return save_job(batch_id, job)


def record_export(batch_id: str, export: dict, db: Session | None) -> dict | None:
    job = load_job(batch_id)
    if job is None and db is not None:
        job = infer_job(batch_id, db)
    if job is None:
        return None
    job["exports"] = [*job.get("exports", []), export]
    return save_job(batch_id, job)
