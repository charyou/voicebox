"""TTS generation endpoints."""

import asyncio
import hashlib
import json
import logging
import threading
import time
import uuid
from contextlib import suppress
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import config, models
from ..database import (
    Generation as DBGeneration,
    ProfileSample as DBProfileSample,
    VoiceProfile as DBVoiceProfile,
    get_db,
)
from ..services import history, personality, profiles, tts
from ..services.generation import run_generation, run_qwen_batch_generation
from ..services.task_queue import (
    cancel_generation as cancel_generation_job,
    enqueue_generation,
    generation_slot,
)
from ..utils.audio import load_audio
from ..utils.tasks import get_task_manager

logger = logging.getLogger(__name__)

_flagged_output_lock = threading.Lock()

router = APIRouter()

IMPORTED_AUDIO_PROFILE_NAME = "Imported Audio"
IMPORT_AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".webm"}
IMPORT_AUDIO_MAX_BYTES = 200 * 1024 * 1024  # 200 MB


def _get_or_create_import_profile(db: Session) -> DBVoiceProfile:
    """Singleton profile every imported audio clip points at — keeps the
    Generation FK happy without making profile_id nullable across the schema."""
    row = db.query(DBVoiceProfile).filter(DBVoiceProfile.name == IMPORTED_AUDIO_PROFILE_NAME).first()
    if row is not None:
        return row
    row = DBVoiceProfile(
        id=str(uuid.uuid4()),
        name=IMPORTED_AUDIO_PROFILE_NAME,
        description="External audio imported into a story timeline.",
        language="en",
        voice_type="import",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _validate_recipe_references(recipe: dict, db: Session) -> None:
    """Fail fast on malformed recipes and missing source takes/voices (ADR-0007)."""
    from ..services.speaker_space import recipe_sources, validate_recipe

    validate_recipe(recipe)
    around = (recipe.get("sample") or {}).get("around")
    for source in recipe_sources(recipe) + (recipe_sources({"sources": [around]}) if around else []):
        if source.kind == "generation":
            row = db.query(DBGeneration).filter_by(id=source.ref).first()
            if row is None:
                raise ValueError(f"Source take {source.ref} not found")
            stored = isinstance(getattr(row, "conditioning", None), dict) and bool(row.conditioning.get("vector"))
            finished = (row.status or "completed") == "completed" and bool(row.audio_path)
            if source.via == "conditioning" and not stored:
                raise ValueError(f"Source take {source.ref} has no stored speaker vector")
            if not finished and not stored:
                raise ValueError(f"Source take {source.ref} has no finished audio yet")
        elif source.kind == "profile" and db.query(DBVoiceProfile).filter_by(id=source.ref).first() is None:
            raise ValueError(f"Source voice {source.ref} not found")


def _resolve_generation_engine(data: models.GenerationRequest, profile) -> str:
    return data.engine or getattr(profile, "default_engine", None) or getattr(profile, "preset_engine", None) or "qwen"


@router.post("/generate", response_model=models.GenerationResponse)
async def generate_speech(
    data: models.GenerationRequest,
    db: Session = Depends(get_db),
):
    """Generate speech from text using a voice profile."""
    task_manager = get_task_manager()
    generation_id = str(uuid.uuid4())

    profile = await profiles.get_profile(data.profile_id, db)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    from ..backends import QWEN_OPTIMIZED_ENGINES, engine_has_model_sizes

    engine = _resolve_generation_engine(data, profile)
    if data.optimization_mode is not None and engine not in QWEN_OPTIMIZED_ENGINES:
        raise HTTPException(
            status_code=400,
            detail="optimization_mode is supported only by the optimized Qwen engines (Base, VoiceDesign, CustomVoice)",
        )
    try:
        profiles.validate_profile_engine(profile, engine)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    model_size = (data.model_size or "1.7B") if engine_has_model_sizes(engine) else None

    text = data.text
    source = "manual"
    if data.personality and getattr(profile, "personality", None):
        try:
            llm_result = await personality.rewrite_as_profile(profile.personality, data.text)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        text = llm_result.text.strip()
        if not text:
            raise HTTPException(status_code=500, detail="LLM produced empty output; nothing to speak.")
        source = "personality_speak"

    from ..backends import DESIGN_ENGINES, VOICE_DESIGN_MAX_TEXT_CHARS

    instruct = data.instruct
    if engine in DESIGN_ENGINES:
        if len(text) > VOICE_DESIGN_MAX_TEXT_CHARS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"VoiceDesign text is limited to {VOICE_DESIGN_MAX_TEXT_CHARS} characters "
                    "because it cannot be chunked without changing the speaker."
                ),
            )
        # Record the exact description used, so every take stays traceable
        # even after the designed profile's brief is edited.
        instruct = (data.instruct or "").strip() or (getattr(profile, "design_prompt", None) or "").strip()

    generation = await history.create_generation(
        profile_id=data.profile_id,
        text=text,
        language=data.language,
        audio_path="",
        duration=0,
        seed=data.seed,
        db=db,
        instruct=instruct,
        generation_id=generation_id,
        status="generating",
        engine=engine,
        model_size=model_size if engine_has_model_sizes(engine) else None,
        source=source,
        optimization_mode=data.optimization_mode,
    )

    task_manager.start_generation(
        task_id=generation_id,
        profile_id=data.profile_id,
        text=text,
    )

    effects_chain_config = None
    if data.effects_chain is not None:
        effects_chain_config = [e.model_dump() for e in data.effects_chain]
    else:
        import json as _json

        profile_obj = db.query(DBVoiceProfile).filter_by(id=data.profile_id).first()
        if profile_obj and profile_obj.effects_chain:
            with suppress(Exception):
                effects_chain_config = _json.loads(profile_obj.effects_chain)

    enqueue_generation(
        generation_id,
        run_generation(
            generation_id=generation_id,
            profile_id=data.profile_id,
            text=text,
            language=data.language,
            engine=engine,
            model_size=model_size,
            seed=data.seed,
            normalize=data.normalize,
            effects_chain=effects_chain_config,
            instruct=instruct,
            mode="generate",
            max_chunk_chars=data.max_chunk_chars,
            crossfade_ms=data.crossfade_ms,
            optimization_mode=data.optimization_mode,
        ),
    )

    return generation


@router.post("/generate/qwen-batch", response_model=models.QwenBatchResponse)
async def generate_qwen_batch(
    data: models.QwenBatchRequest,
    db: Session = Depends(get_db),
):
    """Queue one bounded, length-bucketed Qwen tensor-batch job."""
    batch_id = str(uuid.uuid4())
    generations: list[models.GenerationResponse] = []
    rows: list[dict] = []
    total_characters = sum(len(item.text) for item in data.items)
    if total_characters > 100_000:
        raise HTTPException(status_code=400, detail="Batch text is limited to 100,000 characters")
    distinct_seeds = {item.seed for item in data.items if item.seed is not None}
    if len(distinct_seeds) > 1:
        raise HTTPException(
            status_code=400,
            detail="A tensor batch uses one shared RNG seed; all explicit row seeds must match",
        )

    from ..backends import DESIGN_ENGINES, HYBRID_ENGINES, INSTRUCT_ENGINES, VOICE_DESIGN_MAX_TEXT_CHARS

    engine = data.engine
    is_design = engine in DESIGN_ENGINES
    model_size = "1.7B" if is_design or engine in HYBRID_ENGINES else data.model_size
    row_instructs: list[str | None] = []
    row_recipes: list[dict | None] = []
    expressive = any(item.expression is not None for item in data.items)
    if expressive or data.keep_codes:
        from ..backends import EXPRESSION_ENGINES

        if engine not in EXPRESSION_ENGINES:
            raise HTTPException(status_code=400, detail="Expressions and kept codes need the engine qwen_custom_voice or qwen_hybrid")
        if expressive and data.optimization_mode != "upstream":
            raise HTTPException(status_code=400, detail="Forced frames need optimization_mode 'upstream'")
    for index, item in enumerate(data.items):
        profile = await profiles.get_profile(item.profile_id, db)
        if not profile:
            raise HTTPException(
                status_code=404,
                detail=f"Profile not found for batch row {index + 1}: {item.profile_id}",
            )
        recipe = item.speaker.as_dict() if item.speaker is not None else None
        try:
            profiles.validate_profile_engine(profile, engine, has_recipe=recipe is not None)
            if recipe is not None:
                _validate_recipe_references(recipe, db)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=f"Row {index + 1}: {error}") from error
        row_recipes.append(recipe)
        hybrid_design = (
            engine in HYBRID_ENGINES and recipe is None and (getattr(profile, "voice_type", None) or "") == "designed"
        )
        if item.expression is not None:
            from ..services import expression as expression_service

            if hybrid_design:
                raise HTTPException(status_code=400, detail=f"Row {index + 1}: a design row has no speaker to force frames on")
            try:
                expression_service.check_sources(item.expression.model_dump())
            except expression_service.ExpressionError as error:
                raise HTTPException(status_code=error.status, detail=f"Row {index + 1}: {error}") from error
        if is_design or hybrid_design:
            if len(item.text) > VOICE_DESIGN_MAX_TEXT_CHARS:
                raise HTTPException(
                    status_code=400,
                    detail=f"VoiceDesign row {index + 1} exceeds {VOICE_DESIGN_MAX_TEXT_CHARS} characters",
                )
            row_instructs.append(
                (item.instruct or "").strip() or (getattr(profile, "design_prompt", None) or "").strip()
            )
        elif engine in INSTRUCT_ENGINES:
            row_instructs.append((item.instruct or "").strip() or None)
        else:
            row_instructs.append(None)

    for index, item in enumerate(data.items):
        generation_id = str(uuid.uuid4())
        generation = await history.create_generation(
            profile_id=item.profile_id,
            text=item.text,
            language=item.language,
            audio_path="",
            duration=0,
            seed=item.seed,
            db=db,
            instruct=row_instructs[index],
            generation_id=generation_id,
            status="generating",
            engine=engine,
            model_size=model_size,
            source=data.source,
            optimization_mode=data.optimization_mode,
            batch_id=batch_id,
            batch_index=index,
            conditioning=(
                {"schema_version": 1, "kind": "speaker_recipe", "engine": engine, "recipe": row_recipes[index],
                 "status": "pending"}
                if row_recipes[index] is not None
                else None
            ),
        )
        generations.append(generation)
        rows.append(
            {
                "index": index,
                "generation_id": generation_id,
                "profile_id": item.profile_id,
                "text": item.text,
                "language": item.language,
                "seed": item.seed,
                "instruct": row_instructs[index],
                "speaker": row_recipes[index],
                "expression": item.expression.model_dump() if item.expression is not None else None,
            }
        )

    enqueue_generation(
        batch_id,
        run_qwen_batch_generation(
            batch_id=batch_id,
            rows=rows,
            batch_size=data.batch_size,
            engine=engine,
            model_size=model_size,
            optimization_mode=data.optimization_mode,
            normalize=data.normalize,
            sort_by_length=data.sort_by_length,
            keep_codes=data.keep_codes,
        ),
    )
    return models.QwenBatchResponse(
        batch_id=batch_id,
        batch_size=data.batch_size,
        generations=generations,
    )


@router.get("/generate/qwen-batch/{batch_id}")
async def get_qwen_batch(batch_id: str, db: Session = Depends(get_db)):
    """Restore every persisted row for a batch after a Studio reload."""
    rows = (
        db.query(DBGeneration, DBVoiceProfile.name.label("profile_name"))
        .join(DBVoiceProfile, DBGeneration.profile_id == DBVoiceProfile.id)
        .filter(DBGeneration.batch_id == batch_id)
        .order_by(DBGeneration.batch_index, DBGeneration.created_at)
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Batch not found")
    return {
        "batch_id": batch_id,
        "items": [
            models.HistoryResponse(
                id=row.id,
                profile_id=row.profile_id,
                profile_name=profile_name,
                text=row.text,
                language=row.language,
                audio_path=row.audio_path,
                duration=row.duration,
                seed=row.seed,
                instruct=row.instruct,
                engine=row.engine or "qwen",
                model_size=row.model_size,
                optimization_mode=row.optimization_mode,
                optimization_selected=row.optimization_selected,
                runtime_events=row.runtime_events or [],
                performance=row.performance,
                conditioning=getattr(row, "conditioning", None),
                batch_id=row.batch_id,
                batch_index=row.batch_index,
                source=row.source or "manual",
                status=row.status or "completed",
                error=row.error,
                is_favorited=bool(row.is_favorited),
                created_at=row.created_at,
            )
            for row, profile_name in rows
        ],
    }


@router.get("/generate/qwen-batches/recent")
async def recent_qwen_batches(limit: int = 12, db: Session = Depends(get_db)):
    """Return compact persisted batch summaries for Studio's resume menu."""
    limit = min(50, max(1, limit))
    rows = (
        db.query(DBGeneration)
        .filter(DBGeneration.batch_id.isnot(None))
        .order_by(DBGeneration.created_at.desc())
        .all()
    )
    grouped: dict[str, dict] = {}
    for row in rows:
        if row.batch_id not in grouped:
            if len(grouped) >= limit:
                continue
            grouped[row.batch_id] = {
                "batch_id": row.batch_id,
                "source": row.source,
                "created_at": row.created_at,
                "total": 0,
                "completed": 0,
                "failed": 0,
                "active": 0,
                "preview": None,
                "total_audio_duration_seconds": 0.0,
                "inference_seconds": 0.0,
                "inference_rtf": None,
                "optimization_modes": set(),
                "profile_ids": set(),
                "_performance_groups": {},
            }
        summary = grouped.get(row.batch_id)
        if summary is None:
            continue
        summary["total"] += 1
        if row.batch_index == 0:
            summary["preview"] = row.text
        summary["profile_ids"].add(row.profile_id)
        if row.optimization_selected or row.optimization_mode:
            summary["optimization_modes"].add(row.optimization_selected or row.optimization_mode)
        status = row.status or "completed"
        if status == "completed":
            summary["completed"] += 1
            summary["total_audio_duration_seconds"] += float(row.duration or 0.0)
            performance = row.performance or {}
            group_index = performance.get("batch_group_index")
            batch_seconds = performance.get("batch_inference_seconds")
            if group_index is not None and batch_seconds is not None:
                summary["_performance_groups"][int(group_index)] = float(batch_seconds)
            elif performance.get("inference_seconds") is not None:
                summary["inference_seconds"] += float(performance["inference_seconds"])
        elif status == "failed":
            summary["failed"] += 1
        else:
            summary["active"] += 1
    items = []
    for summary in grouped.values():
        summary["inference_seconds"] += sum(summary.pop("_performance_groups").values())
        duration = summary["total_audio_duration_seconds"]
        summary["inference_rtf"] = summary["inference_seconds"] / duration if duration else None
        summary["optimization_modes"] = sorted(summary["optimization_modes"])
        summary["profile_ids"] = sorted(summary["profile_ids"])
        items.append(summary)
    return {"items": items}


@router.post("/generate/qwen-batch/{batch_id}/cancel")
async def cancel_qwen_batch(
    batch_id: str,
    data: models.QwenBatchCancelRequest,
    db: Session = Depends(get_db),
):
    """Cancel one queued/running batch and close all non-terminal history rows."""
    cancellation_state = cancel_generation_job(batch_id)
    for generation_id in data.generation_ids:
        generation = db.query(DBGeneration).filter_by(id=generation_id).first()
        if generation and (generation.status or "completed") in {"loading_model", "generating"}:
            await history.update_generation_status(
                generation_id,
                "failed",
                db,
                error="Batch generation cancelled",
            )
    if cancellation_state is None:
        return {"message": "Batch was no longer active; remaining rows were closed"}
    return {"message": f"Batch cancellation requested ({cancellation_state})"}


@router.post("/generate/{generation_id}/retry", response_model=models.GenerationResponse)
async def retry_generation(generation_id: str, db: Session = Depends(get_db)):
    """Retry a failed generation using the same parameters."""
    gen = db.query(DBGeneration).filter_by(id=generation_id).first()
    if not gen:
        raise HTTPException(status_code=404, detail="Generation not found")

    if (gen.status or "completed") != "failed":
        raise HTTPException(status_code=400, detail="Only failed generations can be retried")

    gen.status = "generating"
    gen.error = None
    gen.audio_path = ""
    gen.duration = 0
    db.commit()
    db.refresh(gen)

    task_manager = get_task_manager()
    task_manager.start_generation(
        task_id=generation_id,
        profile_id=gen.profile_id,
        text=gen.text,
    )

    enqueue_generation(
        generation_id,
        run_generation(
            generation_id=generation_id,
            profile_id=gen.profile_id,
            text=gen.text,
            language=gen.language,
            engine=gen.engine or "qwen",
            model_size=gen.model_size or "1.7B",
            seed=gen.seed,
            instruct=gen.instruct,
            mode="retry",
            optimization_mode=gen.optimization_mode,
        ),
    )

    return models.GenerationResponse.model_validate(gen)


@router.post("/generate/{generation_id}/flag")
async def flag_generation(generation_id: str, db: Session = Depends(get_db)):
    """Append a reproducible generation reference to the shared flag file."""
    generation = db.query(DBGeneration).filter_by(id=generation_id).first()
    if not generation:
        raise HTTPException(status_code=404, detail="Generation not found")
    if (generation.status or "completed") != "completed" or not generation.audio_path:
        raise HTTPException(status_code=400, detail="Only completed generations can be flagged")

    audio_path = config.resolve_storage_path(generation.audio_path)
    if audio_path is None or not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Generation audio file not found")

    samples = (
        db.query(DBProfileSample)
        .filter_by(profile_id=generation.profile_id)
        .order_by(DBProfileSample.id)
        .all()
    )
    reference_hasher = hashlib.sha256()
    hashed_samples = 0
    for sample in samples:
        sample_path = config.resolve_storage_path(sample.audio_path)
        if sample_path is None or not sample_path.is_file():
            continue
        reference_hasher.update(sample_path.read_bytes())
        hashed_samples += 1
    reference_hash = reference_hasher.hexdigest() if hashed_samples else None

    record = {
        "flagged_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "generation_id": generation.id,
        "text": generation.text,
        "seed": generation.seed,
        "reference_hash": reference_hash,
        "requested_mode": generation.optimization_mode,
        "selected_mode": generation.optimization_selected,
        "output_path": str(audio_path),
    }
    flagged_path = config.get_data_dir() / "flagged-outputs.jsonl"
    with _flagged_output_lock, flagged_path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"message": "Output flagged", "record": record}


@router.post(
    "/generate/{generation_id}/regenerate",
    response_model=models.GenerationResponse,
)
async def regenerate_generation(generation_id: str, db: Session = Depends(get_db)):
    """Re-run TTS with the same parameters and save the result as a new version."""
    gen = db.query(DBGeneration).filter_by(id=generation_id).first()
    if not gen:
        raise HTTPException(status_code=404, detail="Generation not found")
    if (gen.status or "completed") != "completed":
        raise HTTPException(status_code=400, detail="Generation must be completed to regenerate")

    gen.status = "generating"
    gen.error = None
    db.commit()
    db.refresh(gen)

    task_manager = get_task_manager()
    task_manager.start_generation(
        task_id=generation_id,
        profile_id=gen.profile_id,
        text=gen.text,
    )

    version_id = str(uuid.uuid4())

    enqueue_generation(
        generation_id,
        run_generation(
            generation_id=generation_id,
            profile_id=gen.profile_id,
            text=gen.text,
            language=gen.language,
            engine=gen.engine or "qwen",
            model_size=gen.model_size or "1.7B",
            seed=gen.seed,
            instruct=gen.instruct,
            mode="regenerate",
            version_id=version_id,
            optimization_mode=gen.optimization_mode,
        ),
    )

    return models.GenerationResponse.model_validate(gen)


@router.post("/generate/{generation_id}/cancel")
async def cancel_generation(generation_id: str, db: Session = Depends(get_db)):
    """Cancel a queued or running generation."""
    gen = db.query(DBGeneration).filter_by(id=generation_id).first()
    if not gen:
        raise HTTPException(status_code=404, detail="Generation not found")

    if (gen.status or "completed") not in ("loading_model", "generating"):
        raise HTTPException(status_code=400, detail="Only active generations can be cancelled")

    cancellation_state = cancel_generation_job(generation_id)
    if cancellation_state is None:
        # Row says active but the worker is no longer tracking it — the gen
        # coroutine exited without writing a terminal status (most often a
        # SQLite lock racing with the failed-status write inside the worker's
        # exception handler). Fail the row here so the user can move on.
        task_manager = get_task_manager()
        task_manager.complete_generation(generation_id)
        await history.update_generation_status(
            generation_id=generation_id,
            status="failed",
            db=db,
            error="Generation orphaned by worker",
        )
        return {"message": "Orphaned generation cleared"}

    if cancellation_state == "queued":
        task_manager = get_task_manager()
        task_manager.complete_generation(generation_id)
        await history.update_generation_status(
            generation_id=generation_id,
            status="failed",
            db=db,
            error="Generation cancelled",
        )
        return {"message": "Queued generation cancelled"}

    return {"message": "Generation cancellation requested"}


@router.get("/generate/{generation_id}/status")
async def get_generation_status(generation_id: str, db: Session = Depends(get_db)):
    """SSE endpoint that streams generation status updates."""
    import json

    async def event_stream():
        try:
            while True:
                db.expire_all()
                gen = db.query(DBGeneration).filter_by(id=generation_id).first()
                if not gen:
                    yield f"data: {json.dumps({'status': 'not_found', 'id': generation_id})}\n\n"
                    return

                payload = {
                    "id": gen.id,
                    "status": gen.status or "completed",
                    "duration": gen.duration,
                    "error": gen.error,
                    # Agent-originated sources ("mcp", "rest") skip main-window
                    # autoplay — the floating pill plays those directly.
                    "source": gen.source,
                    "optimization_mode": gen.optimization_mode,
                    "optimization_selected": gen.optimization_selected,
                    "runtime_events": gen.runtime_events or [],
                    "performance": gen.performance,
                }
                yield f"data: {json.dumps(payload)}\n\n"

                if (gen.status or "completed") in ("completed", "failed"):
                    return

                await asyncio.sleep(1)
        except (BrokenPipeError, ConnectionResetError, asyncio.CancelledError):
            logger.debug("SSE client disconnected for generation %s", generation_id)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/generate/stream")
async def stream_speech(
    data: models.GenerationRequest,
    db: Session = Depends(get_db),
):
    """Generate speech and stream the WAV audio directly without saving to disk."""
    from ..backends import (
        engine_needs_trim,
        engine_retries_runaway,
        ensure_model_cached_or_raise,
        get_tts_backend_for_engine,
        load_engine_model,
    )

    profile = await profiles.get_profile(data.profile_id, db)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    engine = _resolve_generation_engine(data, profile)
    try:
        profiles.validate_profile_engine(profile, engine)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    tts_model = get_tts_backend_for_engine(engine)
    model_size = data.model_size or "1.7B"

    from ..utils.chunked_tts import generate_chunked

    pipeline_started = time.perf_counter()
    async with generation_slot(f"stream:{data.profile_id}"):
        await ensure_model_cached_or_raise(engine, model_size)

        stage_started = time.perf_counter()
        await load_engine_model(engine, model_size)
        load_seconds = time.perf_counter() - stage_started

        stage_started = time.perf_counter()
        voice_prompt = await profiles.create_voice_prompt_for_profile(
            data.profile_id,
            db,
            engine=engine,
        )
        prompt_seconds = time.perf_counter() - stage_started

        trim_fn = None
        runaway_detector = None
        if engine_needs_trim(engine):
            from ..utils.audio import trim_tts_output

            trim_fn = trim_tts_output
        if engine_retries_runaway(engine):
            from ..utils.audio import has_tts_runaway

            runaway_detector = has_tts_runaway

        stage_started = time.perf_counter()
        audio, sample_rate = await generate_chunked(
            tts_model,
            data.text,
            voice_prompt,
            language=data.language,
            seed=data.seed,
            instruct=data.instruct,
            # VoiceDesign samples a new speaker per call: never split a take.
            max_chunk_chars=(
                max(len(data.text) + 1, 5000) if engine == "qwen_voice_design" else data.max_chunk_chars
            ),
            crossfade_ms=data.crossfade_ms,
            trim_fn=trim_fn,
            runaway_detector=runaway_detector,
        )
        inference_seconds = time.perf_counter() - stage_started

    postprocess_started = time.perf_counter()
    effects_chain_config = None
    if data.effects_chain is not None:
        effects_chain_config = [e.model_dump() for e in data.effects_chain]
    elif profile.effects_chain:
        import json as _json

        try:
            effects_chain_config = _json.loads(profile.effects_chain)
        except Exception:
            effects_chain_config = None

    if effects_chain_config:
        from ..utils.effects import apply_effects

        audio = apply_effects(audio, sample_rate, effects_chain_config)

    if data.normalize:
        from ..utils.audio import normalize_audio

        audio = normalize_audio(audio)

    wav_bytes = tts.audio_to_wav_bytes(audio, sample_rate)
    postprocess_seconds = time.perf_counter() - postprocess_started
    audio_duration = len(audio) / sample_rate
    total_seconds = time.perf_counter() - pipeline_started
    inference_rtf = inference_seconds / audio_duration if audio_duration else 0.0
    total_rtf = total_seconds / audio_duration if audio_duration else 0.0
    logger.info(
        "TTS metrics: request_id=stream:%s engine=%s model=%s text_chars=%d audio_s=%.3f "
        "load_s=%.3f prompt_s=%.3f inference_s=%.3f postprocess_s=%.3f total_s=%.3f "
        "inference_rtf=%.3f total_rtf=%.3f",
        data.profile_id,
        engine,
        model_size,
        len(data.text),
        audio_duration,
        load_seconds,
        prompt_seconds,
        inference_seconds,
        postprocess_seconds,
        total_seconds,
        inference_rtf,
        total_rtf,
    )

    async def _wav_stream():
        try:
            chunk_size = 64 * 1024
            for i in range(0, len(wav_bytes), chunk_size):
                yield wav_bytes[i : i + chunk_size]
        except (BrokenPipeError, ConnectionResetError, asyncio.CancelledError):
            logger.debug("Client disconnected during audio stream")

    return StreamingResponse(
        _wav_stream(),
        media_type="audio/wav",
        headers={"Content-Disposition": 'attachment; filename="speech.wav"'},
    )


@router.post("/generate/import", response_model=models.GenerationResponse)
async def import_audio(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Register an external audio file as a generation row.

    Designed for the story timeline so users can drop in music or other
    non-TTS audio. The row points at a singleton "Imported Audio" profile
    so the existing generation/story plumbing keeps working unchanged."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in IMPORT_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio format '{suffix}'. Allowed: {sorted(IMPORT_AUDIO_EXTENSIONS)}",
        )

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > IMPORT_AUDIO_MAX_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds {IMPORT_AUDIO_MAX_BYTES // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)
    audio_bytes = b"".join(chunks)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file.")

    generation_id = str(uuid.uuid4())
    target = config.get_generations_dir() / f"{generation_id}{suffix}"
    target.write_bytes(audio_bytes)

    try:
        audio, sr = load_audio(str(target))
        duration = float(len(audio) / sr) if sr else 0.0
    except Exception as decode_err:
        with suppress(OSError):
            target.unlink()
        raise HTTPException(
            status_code=400,
            detail=f"Could not decode audio: {decode_err}",
        ) from decode_err

    profile = _get_or_create_import_profile(db)
    display_name = Path(file.filename or "Imported audio").stem or "Imported audio"

    return await history.create_generation(
        profile_id=profile.id,
        text=display_name,
        language="en",
        audio_path=config.to_storage_path(target),
        duration=duration,
        seed=None,
        db=db,
        generation_id=generation_id,
        status="completed",
        engine="import",
        model_size=None,
        source="import",
    )
