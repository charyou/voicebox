"""Local Studio composition endpoints built on persisted Voicebox history."""

from __future__ import annotations

import csv
import json
import re
import wave
import zipfile
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import config, models
from ..database import Generation as DBGeneration, get_db

router = APIRouter()


def _safe_name(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w .-]+", "", value, flags=re.UNICODE).strip(" .")
    return (cleaned or fallback)[:80]


@router.post("/studio/podcast/export")
async def export_podcast(data: models.PodcastExportRequest, db: Session = Depends(get_db)):
    """Stitch completed turns and return a reproducible podcast bundle."""
    export_root = config.get_data_dir() / "studio-exports" / _safe_name(data.job_id, "podcast")
    turns_dir = export_root / "turns"
    turns_dir.mkdir(parents=True, exist_ok=True)

    segments: list[tuple[np.ndarray, int]] = []
    turn_paths: list[Path] = []
    sample_rate: int | None = None
    manifest_rows: list[dict] = []
    for position, item in enumerate(sorted(data.rows, key=lambda row: row.source_order), start=1):
        generation = db.query(DBGeneration).filter_by(id=item.generation_id).first()
        if generation is None:
            raise HTTPException(status_code=404, detail=f"Generation not found: {item.generation_id}")
        if (generation.status or "completed") != "completed" or not generation.audio_path:
            raise HTTPException(
                status_code=409,
                detail=f"Turn {item.source_order} is not completed ({generation.status})",
            )
        source_path = config.resolve_storage_path(generation.audio_path)
        if source_path is None or not source_path.is_file():
            raise HTTPException(status_code=404, detail=f"Audio missing for turn {item.source_order}")

        speaker_name = _safe_name(item.speaker, f"speaker-{position}")
        turn_path = turns_dir / f"{position:04d}-{speaker_name}.wav"
        turn_path.write_bytes(source_path.read_bytes())
        turn_paths.append(turn_path)
        try:
            with wave.open(str(turn_path), "rb") as source:
                if source.getnchannels() != 1 or source.getsampwidth() != 2:
                    raise HTTPException(
                        status_code=409,
                        detail="Podcast composition requires mono 16-bit PCM WAV turns",
                    )
                current_rate = source.getframerate()
                if sample_rate is None:
                    sample_rate = current_rate
                elif current_rate != sample_rate:
                    raise HTTPException(status_code=409, detail="Podcast turns use different sample rates")
                audio = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").copy()
        except wave.Error as error:
            raise HTTPException(status_code=409, detail=f"Invalid WAV for turn {item.source_order}") from error

        fade = min(len(audio) // 2, int(current_rate * 0.008))
        if fade:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            audio[:fade] = (audio[:fade].astype(np.float32) * ramp).astype(np.int16)
            audio[-fade:] = (audio[-fade:].astype(np.float32) * ramp[::-1]).astype(np.int16)
        segments.append((audio, item.pause_ms))
        manifest_rows.append(
            {
                **item.model_dump(),
                "profile_id": generation.profile_id,
                "duration_seconds": generation.duration,
                "optimization_mode": generation.optimization_mode,
                "optimization_selected": generation.optimization_selected,
                "performance": generation.performance,
                "turn_file": f"turns/{turn_path.name}",
            }
        )

    if sample_rate is None:
        raise HTTPException(status_code=409, detail="No completed audio was available")
    joined: list[np.ndarray] = []
    for index, (audio, pause_ms) in enumerate(segments):
        joined.append(audio)
        if index + 1 < len(segments) and pause_ms:
            joined.append(np.zeros(round(sample_rate * pause_ms / 1000), dtype=np.int16))
    podcast = np.concatenate(joined)
    master_path = export_root / "podcast.wav"
    with wave.open(str(master_path), "wb") as destination:
        destination.setnchannels(1)
        destination.setsampwidth(2)
        destination.setframerate(sample_rate)
        destination.writeframes(podcast.astype("<i2", copy=False).tobytes())

    transcript_path = export_root / "transcript.csv"
    with transcript_path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(
            output,
            fieldnames=["source_order", "speaker", "text", "language", "pause_ms", "generation_id"],
        )
        writer.writeheader()
        writer.writerows({key: row.get(key) for key in writer.fieldnames} for row in manifest_rows)
    manifest_path = export_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "job_id": data.job_id,
                "title": data.title,
                "sample_rate": sample_rate,
                "duration_seconds": len(podcast) / sample_rate,
                "rows": manifest_rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    zip_path = export_root / f"{_safe_name(data.title, 'voicebox-podcast')}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(master_path, "podcast.wav")
        archive.write(transcript_path, "transcript.csv")
        archive.write(manifest_path, "manifest.json")
        for turn_path in turn_paths:
            archive.write(turn_path, f"turns/{turn_path.name}")
    return FileResponse(zip_path, media_type="application/zip", filename=zip_path.name)
