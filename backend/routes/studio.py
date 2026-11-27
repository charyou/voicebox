"""Local Studio composition endpoints built on persisted Voicebox history."""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
import wave
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import config, models
from ..database import Generation as DBGeneration, VoiceProfile as DBVoiceProfile, get_db
from ..services import history, podcast_jobs, profiles
from ..services.generation import run_generation
from ..services.task_queue import enqueue_generation
from ..utils.platform_detect import get_backend_type
from ..utils.tasks import get_task_manager

router = APIRouter()


@router.get("/studio/capabilities", response_model=models.VoiceboxServerCapabilities)
async def studio_capabilities() -> models.VoiceboxServerCapabilities:
    """Advertise fork extensions without probing or initializing a TTS engine."""
    from .. import __version__

    return models.VoiceboxServerCapabilities(
        server_version=__version__,
        features=models.VoiceboxServerFeatureSet(
            single_generation=True,
            generation_cancel=True,
            profile_samples=True,
            runtime_metrics=True,
            tensor_batch=True,
            podcast_jobs=True,
            generation_exports=True,
            research_modes=["upstream", "fast", "graph"],
            sample_maintenance=True,
            research_output_flagging=True,
            # /generate/stream chunks an already completed WAV response.
            true_audio_streaming=False,
            # The VoiceDesign engine uses the PyTorch qwen-tts package; MLX
            # builds do not ship it. Installation state lives in /models/status.
            voice_design=get_backend_type() != "mlx",
            profile_from_generation=True,
            expressive_clone=get_backend_type() != "mlx",
            speaker_recipes=get_backend_type() != "mlx",
            voice_analysis=get_backend_type() != "mlx",
            hybrid_engine=get_backend_type() != "mlx",
            expressive_frames=get_backend_type() != "mlx",
            word_alignment=get_backend_type() != "mlx",
        ),
    )


def _history_payload(generation: DBGeneration, profile_name: str | None = None) -> dict:
    return models.HistoryResponse(
        id=generation.id,
        profile_id=generation.profile_id,
        profile_name=profile_name or generation.profile_id,
        text=generation.text,
        language=generation.language,
        audio_path=generation.audio_path,
        duration=generation.duration,
        seed=generation.seed,
        instruct=generation.instruct,
        engine=generation.engine or "qwen",
        model_size=generation.model_size,
        optimization_mode=generation.optimization_mode,
        optimization_selected=generation.optimization_selected,
        runtime_events=generation.runtime_events or [],
        performance=generation.performance,
        conditioning=getattr(generation, "conditioning", None),
        batch_id=generation.batch_id,
        batch_index=generation.batch_index,
        source=generation.source or "manual",
        status=generation.status or "completed",
        error=generation.error,
        is_favorited=bool(generation.is_favorited),
        created_at=generation.created_at,
    ).model_dump(mode="json")


def _podcast_job_detail(batch_id: str, db: Session) -> dict:
    job = podcast_jobs.load_or_infer_job(batch_id, db)
    if job is None:
        raise HTTPException(status_code=404, detail="Podcast job not found")
    generation_ids = [row["generation_id"] for row in job.get("rows", [])]
    generations = (
        db.query(DBGeneration, DBVoiceProfile.name.label("profile_name"))
        .join(DBVoiceProfile, DBGeneration.profile_id == DBVoiceProfile.id)
        .filter(DBGeneration.id.in_(generation_ids))
        .all()
    ) if generation_ids else []
    by_id = {generation.id: _history_payload(generation, name) for generation, name in generations}
    ordered = [by_id[row["generation_id"]] for row in job.get("rows", []) if row["generation_id"] in by_id]
    export_root = config.get_data_dir() / "studio-exports" / _safe_name(job["job_id"], "podcast")
    return {
        "job": job,
        "generations": ordered,
        "has_exports": export_root.is_dir() and any(export_root.iterdir()),
        "export_directory": str(export_root),
    }


@router.put("/studio/podcast/jobs/{batch_id}")
async def save_podcast_job(
    batch_id: str,
    data: models.PodcastJobUpsert,
    db: Session = Depends(get_db),
):
    """Persist the exact script/cast/mix matrix for a queued Podcast job."""
    batch_rows = db.query(DBGeneration).filter(DBGeneration.batch_id == batch_id).all()
    if not batch_rows:
        raise HTTPException(status_code=404, detail="Podcast batch not found")
    batch_generation_ids = {row.id for row in batch_rows}
    if any(row.generation_id not in batch_generation_ids for row in data.rows):
        raise HTTPException(status_code=400, detail="Podcast job rows do not match this batch")
    payload = data.model_dump()
    payload["inferred"] = False
    payload["mix"] = {
        **payload["mix"],
        "include_mp3": payload.pop("include_mp3"),
        "mp3_bitrate_kbps": payload.pop("mp3_bitrate_kbps"),
    }
    podcast_jobs.save_job(batch_id, payload)
    return _podcast_job_detail(batch_id, db)


@router.get("/studio/podcast/jobs/{batch_id}")
async def get_podcast_job(batch_id: str, db: Session = Depends(get_db)):
    """Open a current or historic Podcast as an editable production matrix."""
    return _podcast_job_detail(batch_id, db)


@router.patch("/studio/podcast/jobs/{batch_id}/title")
async def rename_podcast_job(
    batch_id: str,
    data: models.PodcastJobRename,
    db: Session = Depends(get_db),
):
    """Rename a durable Podcast without changing its script or production matrix."""
    job = podcast_jobs.load_or_infer_job(batch_id, db)
    if job is None:
        raise HTTPException(status_code=404, detail="Podcast job not found")
    title = data.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Podcast title cannot be empty")
    job["title"] = title
    podcast_jobs.save_job(batch_id, job)
    return _podcast_job_detail(batch_id, db)


@router.post("/studio/podcast/jobs/{batch_id}/rows/{source_order}/rerender")
async def rerender_podcast_row(
    batch_id: str,
    source_order: int,
    data: models.PodcastJobRerenderRequest,
    db: Session = Depends(get_db),
):
    """Queue a replacement take while retaining the previous generation id."""
    job = podcast_jobs.load_or_infer_job(batch_id, db)
    if job is None:
        raise HTTPException(status_code=404, detail="Podcast job not found")
    if not any(int(row["source_order"]) == source_order for row in job.get("rows", [])):
        raise HTTPException(status_code=404, detail="Podcast row not found")
    profile = await profiles.get_profile(data.profile_id, db)
    if not profile:
        raise HTTPException(status_code=404, detail="Voice profile not found")
    try:
        profiles.validate_profile_engine(profile, "qwen")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    generation_id = str(uuid.uuid4())
    generation = await history.create_generation(
        profile_id=data.profile_id,
        text=data.text,
        language=data.language,
        audio_path="",
        duration=0,
        seed=42,
        db=db,
        generation_id=generation_id,
        status="generating",
        engine="qwen",
        model_size="1.7B",
        source="studio_podcast",
        optimization_mode=job.get("mode", "upstream"),
    )
    get_task_manager().start_generation(generation_id, data.profile_id, data.text)
    enqueue_generation(
        generation_id,
        run_generation(
            generation_id=generation_id,
            profile_id=data.profile_id,
            text=data.text,
            language=data.language,
            engine="qwen",
            model_size="1.7B",
            seed=42,
            normalize=True,
            mode="generate",
            optimization_mode=job.get("mode", "upstream"),
        ),
    )
    try:
        podcast_jobs.update_row(
            batch_id,
            source_order,
            {**data.model_dump(), "generation_id": generation_id},
            db,
        )
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Podcast row not found") from error
    return generation


@router.post("/studio/podcast/jobs/{batch_id}/open-directory")
async def open_podcast_directory(batch_id: str, db: Session = Depends(get_db)):
    """Open the known export directory without accepting an arbitrary path."""
    job = podcast_jobs.load_or_infer_job(batch_id, db)
    if job is None:
        raise HTTPException(status_code=404, detail="Podcast job not found")
    export_root = config.get_data_dir() / "studio-exports" / _safe_name(job["job_id"], "podcast")
    if not export_root.is_dir():
        raise HTTPException(status_code=409, detail="Export this Podcast once before opening its folder")
    _open_local_directory(export_root)
    return {"path": str(export_root)}


def _open_local_directory(directory: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(directory))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(directory)])
    else:
        subprocess.Popen(["xdg-open", str(directory)])


@router.post("/studio/generations/{generation_id}/open-directory")
async def open_generation_directory(generation_id: str, db: Session = Depends(get_db)):
    """Open the persisted output directory for one known generation."""
    generation = db.query(DBGeneration).filter_by(id=generation_id).first()
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")
    audio_path = config.resolve_storage_path(generation.audio_path)
    if audio_path is None or not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Generation audio is missing")
    _open_local_directory(audio_path.parent)
    return {"path": str(audio_path.parent)}


@router.get("/studio/generations/{generation_id}/export-mp3")
async def export_generation_mp3(
    generation_id: str,
    bitrate_kbps: int = Query(default=192),
    db: Session = Depends(get_db),
):
    """Create a convenient MP3 derivative while preserving the archival WAV."""
    if bitrate_kbps not in {128, 192, 256, 320}:
        raise HTTPException(status_code=422, detail="MP3 bitrate must be 128, 192, 256, or 320 kbps")
    generation = db.query(DBGeneration).filter_by(id=generation_id).first()
    if generation is None:
        raise HTTPException(status_code=404, detail="Generation not found")
    source_path = config.resolve_storage_path(generation.audio_path)
    if source_path is None or not source_path.is_file():
        raise HTTPException(status_code=404, detail="Generation audio is missing")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise HTTPException(
            status_code=409,
            detail="MP3 download requires ffmpeg on the backend PATH; WAV remains available",
        )
    export_root = config.get_data_dir() / "studio-downloads"
    export_root.mkdir(parents=True, exist_ok=True)
    safe_generation_id = _safe_name(generation_id, "generation")
    mp3_path = export_root / f"{safe_generation_id}-{bitrate_kbps}k.mp3"
    if not mp3_path.is_file() or mp3_path.stat().st_size == 0:
        completed = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(source_path),
                "-codec:a",
                "libmp3lame",
                "-b:a",
                f"{bitrate_kbps}k",
                str(mp3_path),
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if completed.returncode != 0 or not mp3_path.is_file() or mp3_path.stat().st_size == 0:
            mp3_path.unlink(missing_ok=True)
            raise HTTPException(
                status_code=500,
                detail=f"ffmpeg MP3 export failed: {completed.stderr.strip()[-500:]}",
            )
    return FileResponse(mp3_path, media_type="audio/mpeg", filename=f"voicebox-{safe_generation_id}.mp3")


def _safe_name(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w .-]+", "", value, flags=re.UNICODE).strip(" .")
    return (cleaned or fallback)[:80]


def _transition_crossfade_ms(
    settings: models.PodcastMixSettings,
    outgoing_text_length: int,
) -> int:
    if settings.preset == "off":
        return 0
    if settings.preset == "normal":
        return settings.default_crossfade_ms
    if outgoing_text_length <= settings.short_line_chars:
        return settings.short_crossfade_ms
    if outgoing_text_length >= settings.long_line_chars:
        return settings.long_crossfade_ms
    span = max(1, settings.long_line_chars - settings.short_line_chars)
    position = (outgoing_text_length - settings.short_line_chars) / span
    return round(
        settings.short_crossfade_ms
        + position * (settings.long_crossfade_ms - settings.short_crossfade_ms)
    )


def _fade_weights(length: int, curve: str) -> tuple[np.ndarray, np.ndarray]:
    if length <= 0:
        empty = np.empty(0, dtype=np.float32)
        return empty, empty
    progress = np.linspace(0.0, 1.0, length, dtype=np.float32)
    if curve == "equal_power":
        fade_in = np.sin(progress * np.pi / 2)
        fade_out = np.cos(progress * np.pi / 2)
    elif curve == "s_curve":
        fade_in = progress * progress * (3.0 - 2.0 * progress)
        fade_out = 1.0 - fade_in
    else:
        fade_in = progress
        fade_out = 1.0 - progress
    return fade_out.astype(np.float32), fade_in.astype(np.float32)


def _compose_podcast_audio(
    segments: list[tuple[np.ndarray, int, int]],
    sample_rate: int,
    settings: models.PodcastMixSettings,
) -> tuple[np.ndarray, list[dict]]:
    """Compose turns with pause-aware fades and deliberate interruptions.

    A non-negative pause is reduced by the selected crossfade. When the fade
    is longer than the requested pause, adjacent turns overlap. A negative
    pause always starts the next speaker early and quickly fades the outgoing
    speaker, producing a controlled interruption instead of a hard edit.
    """
    if not segments:
        return np.empty(0, dtype=np.int16), []
    master = segments[0][0].astype(np.float32) / 32768.0
    transitions: list[dict] = []
    for index in range(1, len(segments)):
        outgoing_pause_ms = int(segments[index - 1][1])
        outgoing_text_length = int(segments[index - 1][2])
        incoming = segments[index][0].astype(np.float32) / 32768.0
        crossfade_ms = _transition_crossfade_ms(settings, outgoing_text_length)

        if outgoing_pause_ms < 0:
            overlap = min(
                len(master),
                len(incoming),
                round(sample_rate * abs(outgoing_pause_ms) / 1000),
            )
            if overlap <= 0:
                master = np.concatenate([master, incoming])
                continue
            start = len(master) - overlap
            cutoff = min(overlap, round(sample_rate * settings.cutoff_fade_ms / 1000))
            if cutoff:
                cutoff_out, _ = _fade_weights(cutoff, settings.curve)
                master[start : start + cutoff] *= cutoff_out
            if start + cutoff < len(master):
                master[start + cutoff :] = 0.0
            fade_in_length = min(overlap, max(1, round(sample_rate * min(crossfade_ms, 30) / 1000)))
            if fade_in_length:
                _, incoming_fade = _fade_weights(fade_in_length, settings.curve)
                incoming[:fade_in_length] *= incoming_fade
            required = start + len(incoming)
            if required > len(master):
                master = np.pad(master, (0, required - len(master)))
            master[start:required] += incoming
            transitions.append(
                {
                    "after_turn": index,
                    "kind": "interruption",
                    "requested_pause_ms": outgoing_pause_ms,
                    "overlap_ms": round(overlap * 1000 / sample_rate, 3),
                    "crossfade_ms": crossfade_ms,
                    "curve": settings.curve,
                }
            )
            continue

        transition_offset_ms = outgoing_pause_ms - crossfade_ms
        if transition_offset_ms < 0:
            overlap = min(
                len(master),
                len(incoming),
                round(sample_rate * abs(transition_offset_ms) / 1000),
            )
            fade_out, fade_in = _fade_weights(overlap, settings.curve)
            if overlap:
                master[-overlap:] = master[-overlap:] * fade_out + incoming[:overlap] * fade_in
            master = np.concatenate([master, incoming[overlap:]])
            kind = "overlap"
            effective_gap_ms = -round(overlap * 1000 / sample_rate, 3)
        else:
            fade_samples = min(
                len(master),
                len(incoming),
                round(sample_rate * crossfade_ms / 1000),
            )
            fade_out, fade_in = _fade_weights(fade_samples, settings.curve)
            if fade_samples:
                master[-fade_samples:] *= fade_out
                incoming[:fade_samples] *= fade_in
            gap_samples = round(sample_rate * transition_offset_ms / 1000)
            if gap_samples:
                master = np.concatenate([master, np.zeros(gap_samples, dtype=np.float32)])
            master = np.concatenate([master, incoming])
            kind = "gap" if gap_samples else "handoff"
            effective_gap_ms = round(gap_samples * 1000 / sample_rate, 3)
        transitions.append(
            {
                "after_turn": index,
                "kind": kind,
                "requested_pause_ms": outgoing_pause_ms,
                "effective_gap_ms": effective_gap_ms,
                "crossfade_ms": crossfade_ms,
                "curve": settings.curve,
            }
        )
    return (np.clip(master, -1.0, 1.0) * 32767.0).astype(np.int16), transitions


def _aggregate_podcast_performance(manifest_rows: list[dict]) -> dict:
    total_audio = sum(float(row.get("duration_seconds") or 0.0) for row in manifest_rows)
    unique_groups: dict[tuple[str, int], float] = {}
    scalar_inference = 0.0
    for row in manifest_rows:
        performance = row.get("performance") or {}
        batch_id = performance.get("batch_id")
        group_index = performance.get("batch_group_index")
        batch_seconds = performance.get("batch_inference_seconds")
        if batch_id is not None and group_index is not None and batch_seconds is not None:
            unique_groups[(str(batch_id), int(group_index))] = float(batch_seconds)
        elif performance.get("inference_seconds") is not None:
            scalar_inference += float(performance["inference_seconds"])
    inference_seconds = scalar_inference + sum(unique_groups.values())
    return {
        "turns": len(manifest_rows),
        "generated_audio_seconds": total_audio,
        "inference_wall_seconds": inference_seconds,
        "inference_rtf": inference_seconds / total_audio if total_audio else None,
        "rtf_definition": "inference wall time / sum of generated turn durations",
        "batch_groups": len(unique_groups),
    }


@router.post("/studio/podcast/export")
async def export_podcast(data: models.PodcastExportRequest, db: Session = Depends(get_db)):
    """Stitch completed turns and return a reproducible podcast bundle."""
    if data.batch_id:
        job = podcast_jobs.load_or_infer_job(data.batch_id, db)
        if job is None:
            raise HTTPException(status_code=404, detail="Podcast job not found")
        current_ids = {row["generation_id"] for row in job.get("rows", [])}
        if any(row.generation_id not in current_ids for row in data.rows):
            raise HTTPException(status_code=400, detail="Podcast export rows do not match the current job takes")
    job_root = config.get_data_dir() / "studio-exports" / _safe_name(data.job_id, "podcast")
    revision = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + f"-{uuid.uuid4().hex[:6]}-{data.mix.preset}"
    export_root = job_root / revision
    turns_dir = export_root / "turns"
    turns_dir.mkdir(parents=True, exist_ok=True)

    segments: list[tuple[np.ndarray, int, int]] = []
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
        segments.append((audio, item.pause_ms, len(item.text)))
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
    podcast, transitions = _compose_podcast_audio(segments, sample_rate, data.mix)
    master_path = export_root / "podcast.wav"
    with wave.open(str(master_path), "wb") as destination:
        destination.setnchannels(1)
        destination.setsampwidth(2)
        destination.setframerate(sample_rate)
        destination.writeframes(podcast.astype("<i2", copy=False).tobytes())

    mp3_path: Path | None = None
    if data.include_mp3:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise HTTPException(
                status_code=409,
                detail="MP3 export requires ffmpeg on the backend PATH; WAV export remains available",
            )
        mp3_path = export_root / "podcast.mp3"
        completed = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(master_path),
                "-codec:a",
                "libmp3lame",
                "-b:a",
                f"{data.mp3_bitrate_kbps}k",
                str(mp3_path),
            ],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        if completed.returncode != 0 or not mp3_path.is_file():
            raise HTTPException(
                status_code=500,
                detail=f"ffmpeg MP3 export failed: {completed.stderr.strip()[-500:]}",
            )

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
                "mix": data.mix.model_dump(),
                "transitions": transitions,
                "performance": _aggregate_podcast_performance(manifest_rows),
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
        if mp3_path is not None:
            archive.write(mp3_path, "podcast.mp3")
        archive.write(transcript_path, "transcript.csv")
        archive.write(manifest_path, "manifest.json")
        for turn_path in turn_paths:
            archive.write(turn_path, f"turns/{turn_path.name}")
    podcast_jobs.record_export(
        data.batch_id or data.job_id,
        {
            "created_at": datetime.now(UTC).isoformat(),
            "revision": revision,
            "mix": data.mix.model_dump(),
            "include_mp3": data.include_mp3,
            "artifact_name": zip_path.name,
        },
        db,
    )
    return FileResponse(zip_path, media_type="application/zip", filename=zip_path.name)
