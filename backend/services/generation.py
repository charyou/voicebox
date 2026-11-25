"""
Unified TTS generation orchestration.

Replaces the three near-identical closures (_run_generation, _run_retry,
_run_regenerate) that lived in main.py with a single ``run_generation()``
function parameterized by *mode*.

Mode differences:
  - "generate"   : full pipeline -- save clean version, optionally apply
                    effects and create a processed version.
  - "retry"      : re-runs a failed generation with the same seed.
                    No effects, no version creation.
  - "regenerate" : re-runs with seed=None for variation.  Creates a new
                    version with an auto-incremented "take-N" label.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Literal

from .. import config
from ..database import get_db
from ..utils.tasks import get_task_manager
from . import history, profiles

logger = logging.getLogger(__name__)


async def run_qwen_batch_generation(
    *,
    batch_id: str,
    rows: list[dict[str, Any]],
    batch_size: int,
    model_size: str,
    optimization_mode: str,
    normalize: bool,
    sort_by_length: bool,
    engine: str = "qwen",
    keep_codes: bool = False,
) -> None:
    """Generate and persist scalar rows through bounded Qwen tensor batches.

    ``engine`` is any optimized Qwen engine: Base (cloned profiles),
    VoiceDesign (designed profiles; each row carries its voice brief) or
    CustomVoice (preset or cloned profiles; each row may carry a delivery
    ``instruct``).
    """
    from ..backends import get_tts_backend_for_engine, load_engine_model
    from ..utils.audio import normalize_audio, save_audio

    bg_db = next(get_db())
    tts_model = get_tts_backend_for_engine(engine)
    generation_ids = [str(row["generation_id"]) for row in rows]
    selected_optimization: str | None = None
    try:
        _prepare_qwen_optimization_mode(tts_model, optimization_mode)
        for generation_id in generation_ids:
            await history.update_generation_status(generation_id, "loading_model", bg_db)
        await load_engine_model(engine, model_size)
        selected_optimization = getattr(
            tts_model,
            "code_predictor_implementation",
            "upstream",
        )

        prompt_by_profile: dict[str, Any] = {}
        for profile_id in dict.fromkeys(str(row["profile_id"]) for row in rows if not row.get("speaker")):
            prompt_by_profile[profile_id] = await profiles.create_voice_prompt_for_profile(
                profile_id,
                bg_db,
                use_cache=True,
                engine=engine,
            )
        # Voice recipes (ADR-0007): resolve each row's speaker vector on the CPU
        # and persist it before rendering, so the take is reproducible.
        prompt_by_generation = await _resolve_recipe_prompts(rows, engine, bg_db)

        def row_prompt(row: dict[str, Any]) -> Any:
            return prompt_by_generation.get(str(row["generation_id"])) or prompt_by_profile[str(row["profile_id"])]

        scheduled = list(rows)
        if sort_by_length:
            scheduled.sort(key=lambda item: len(str(item["text"])), reverse=True)

        for offset in range(0, len(scheduled), batch_size):
            group = scheduled[offset : offset + batch_size]
            group_index = offset // batch_size
            for row in group:
                await history.update_generation_status(
                    str(row["generation_id"]),
                    "generating",
                    bg_db,
                    optimization_selected=selected_optimization,
                )

            telemetry_before = _qwen_runtime_snapshot(tts_model)
            frames_before = int(getattr(tts_model, "request_acoustic_frames", 0))
            # Forced frames and kept codes (experimental, ADR-0010): only groups that ask for them leave the
            # ordinary path; the expression rides on a copy of the row's prompt.
            group_prompts = [row_prompt(row) for row in group]
            expression_notes: dict[str, dict[str, Any]] = {}
            special = keep_codes or any(row.get("expression") for row in group)
            if special:
                group_prompts, expression_notes = _attach_expressions(group, group_prompts)
                tts_model.capture_codes = True
            started = time.perf_counter()
            try:
                wavs, sample_rate = await tts_model.generate_batch(
                    [str(row["text"]) for row in group],
                    group_prompts,
                    [str(row["language"]) for row in group],
                    seed=next((row["seed"] for row in group if row.get("seed") is not None), None),
                    instructs=[row.get("instruct") for row in group],
                )
            finally:
                if special:
                    tts_model.capture_codes = False
            inference_seconds = time.perf_counter() - started
            if special:
                _keep_group_codes(group, getattr(tts_model, "captured_codes", None), keep_codes)
                tts_model.captured_codes = None
            frames_after = int(getattr(tts_model, "request_acoustic_frames", 0))
            batch_frames = frames_after - frames_before
            runtime_events = _qwen_runtime_events(
                telemetry_before,
                _qwen_runtime_snapshot(tts_model),
            )
            if selected_optimization != optimization_mode:
                runtime_events.insert(
                    0,
                    f"Fallback: requested {optimization_mode}, selected {selected_optimization}.",
                )

            for row_index, (row, audio) in enumerate(zip(group, wavs, strict=True)):
                if normalize:
                    audio = normalize_audio(audio)
                duration = len(audio) / sample_rate
                generation_id = str(row["generation_id"])
                note = expression_notes.get(generation_id)
                row_events = runtime_events
                if note:
                    row_events = [*runtime_events, (
                        f"Expression (experimental): {note['mode']} of {note.get('asset') or note.get('generation_id')} "
                        f"with {note['books']} codebooks, {note['frames']} frames."
                    )]
                final_path = _save_generate(
                    generation_id=generation_id,
                    audio=audio,
                    sample_rate=sample_rate,
                    effects_chain=None,
                    save_audio=save_audio,
                    db=bg_db,
                )
                performance = {
                    "acoustic_frames": None,
                    "acoustic_frames_reason": (
                        "Qwen exposes only the measured aggregate frame count for a tensor batch."
                    ),
                    "batch_acoustic_frames": batch_frames or None,
                    "batch_inference_ms_per_frame": (
                        inference_seconds * 1000 / batch_frames if batch_frames else None
                    ),
                    "batch_inference_seconds": inference_seconds,
                    "batch_rows": len(group),
                    "batch_group_index": group_index,
                    "batch_requested_size": batch_size,
                    "batch_scheduled_offset": offset,
                    "batch_row_index": row_index,
                    "batch_id": batch_id,
                    "audio_duration_seconds": duration,
                }
                await history.update_generation_status(
                    generation_id,
                    "completed",
                    bg_db,
                    audio_path=final_path,
                    duration=duration,
                    optimization_selected=selected_optimization,
                    runtime_events=row_events,
                    performance=performance,
                )
    except asyncio.CancelledError:
        for generation_id in generation_ids:
            await history.update_generation_status(
                generation_id,
                "failed",
                bg_db,
                error="Batch generation cancelled",
                optimization_selected=selected_optimization,
            )
    except Exception as error:
        logger.exception("Qwen batch generation failed: batch_id=%s", batch_id)
        for generation_id in generation_ids:
            current = await history.get_generation(generation_id, bg_db)
            if current and current.status not in {"completed", "failed"}:
                await history.update_generation_status(
                    generation_id,
                    "failed",
                    bg_db,
                    error=str(error),
                    optimization_selected=selected_optimization,
                )
    finally:
        for generation_id in generation_ids:
            get_task_manager().complete_generation(generation_id)
        bg_db.close()


def _attach_expressions(group: list[dict[str, Any]], prompts: list[Any]) -> tuple[list[Any], dict[str, dict[str, Any]]]:
    """Copies of the group's prompts with each row's forced frames attached; plus a provenance note per take."""
    import torch

    from ..backends.qwen_custom_voice_backend import EXPRESSION_KEY
    from ..backends.qwen_expression import RowExpression
    from . import expression as expression_service

    out: list[Any] = []
    notes: dict[str, dict[str, Any]] = {}
    for row, prompt in zip(group, prompts, strict=True):
        spec = row.get("expression")
        if not spec:
            out.append(prompt)
            continue
        if not isinstance(prompt, dict):
            raise ValueError("Forced frames need a speaker-vector row (a cloned voice, a recipe or a built-in speaker)")
        codes, note = expression_service.resolve(spec)
        out.append({**prompt, EXPRESSION_KEY: RowExpression(torch.from_numpy(codes.astype("int64")), books=note["books"], replay=note["mode"] == "replay")})
        notes[str(row["generation_id"])] = note
    return out, notes


def _keep_group_codes(group: list[dict[str, Any]], captured: dict[int, Any] | None, keep: bool) -> None:
    """Store the acoustic codes of a group's rows next to their audio when the request asked for it."""
    if not keep or not captured:
        return
    from . import expression as expression_service

    for index, row in enumerate(group):
        codes = captured.get(index)
        if codes is not None and len(codes):
            expression_service.save_codes(str(row["generation_id"]), codes.numpy() if hasattr(codes, "numpy") else codes)


async def _resolve_recipe_prompts(rows: list[dict[str, Any]], engine: str, db) -> dict[str, Any]:
    """Speaker-embedding prompts for rows that carry a voice recipe."""
    recipe_rows = [row for row in rows if row.get("speaker")]
    if not recipe_rows:
        return {}
    from ..database import VoiceProfile as DBVoiceProfile
    from ..services.speaker_space import build_conditioning, get_speaker_space

    service = get_speaker_space()

    def resolve_all() -> list[tuple[Any, dict[str, Any]]]:
        thread_db = next(get_db())
        try:
            return [service.resolve(row["speaker"], thread_db) for row in recipe_rows]
        finally:
            thread_db.close()

    resolved = await asyncio.to_thread(resolve_all)
    prompts: dict[str, Any] = {}
    for row, (vector, trace) in zip(recipe_rows, resolved, strict=True):
        profile = db.query(DBVoiceProfile).filter_by(id=str(row["profile_id"])).first()
        prompts[str(row["generation_id"])] = {
            "voice_type": "speaker_embedding",
            "speaker_embedding": vector,
            "embedding_source": "voice_recipe",
            "design_prompt": getattr(profile, "design_prompt", None),
        }
        await history.set_generation_conditioning(
            str(row["generation_id"]), build_conditioning(row["speaker"], vector, trace, engine), db
        )
    return prompts


async def run_generation(
    *,
    generation_id: str,
    profile_id: str,
    text: str,
    language: str,
    engine: str,
    model_size: str,
    seed: int | None,
    normalize: bool = False,
    effects_chain: list | None = None,
    instruct: str | None = None,
    mode: Literal["generate", "retry", "regenerate"],
    max_chunk_chars: int | None = None,
    crossfade_ms: int | None = None,
    version_id: str | None = None,
    optimization_mode: str | None = None,
) -> None:
    """Execute TTS inference and persist the result.

    This is the single entry point for all background generation work.
    It is designed to be enqueued via ``services.task_queue.enqueue_generation``.
    """
    from ..backends import (
        QWEN_OPTIMIZED_ENGINES,
        engine_needs_trim,
        engine_retries_runaway,
        get_tts_backend_for_engine,
        load_engine_model,
    )
    from ..utils.audio import has_tts_runaway, normalize_audio, save_audio, trim_tts_output
    from ..utils.chunked_tts import generate_chunked

    task_manager = get_task_manager()
    bg_db = next(get_db())
    pipeline_started = time.perf_counter()
    runtime_events: list[str] = []
    selected_optimization: str | None = None
    telemetry_before: dict | None = None

    try:
        tts_model = get_tts_backend_for_engine(engine)
        if engine in QWEN_OPTIMIZED_ENGINES:
            requested_optimization = optimization_mode or "upstream"
            _prepare_qwen_optimization_mode(tts_model, requested_optimization)

        if not tts_model.is_loaded():
            await history.update_generation_status(generation_id, "loading_model", bg_db)

        stage_started = time.perf_counter()
        await load_engine_model(engine, model_size)
        load_seconds = time.perf_counter() - stage_started
        if engine in QWEN_OPTIMIZED_ENGINES:
            selected_optimization = getattr(
                tts_model,
                "code_predictor_implementation",
                "upstream",
            )
            if selected_optimization != requested_optimization:
                selection_reason = (getattr(tts_model, "code_predictor_status", None) or {}).get(
                    "reason", "reason unavailable"
                )
                runtime_events.append(
                    f"Fallback: requested {requested_optimization}, selected "
                    f"{selected_optimization}: {selection_reason}"
                )
            telemetry_before = _qwen_runtime_snapshot(tts_model)

        stage_started = time.perf_counter()
        voice_prompt = await profiles.create_voice_prompt_for_profile(
            profile_id,
            bg_db,
            use_cache=True,
            engine=engine,
        )
        prompt_seconds = time.perf_counter() - stage_started

        await history.update_generation_status(
            generation_id,
            "generating",
            bg_db,
            optimization_selected=selected_optimization,
            runtime_events=runtime_events,
        )
        trim_fn = trim_tts_output if engine_needs_trim(engine) else None
        runaway_detector = has_tts_runaway if engine_retries_runaway(engine) else None

        gen_kwargs: dict = dict(
            language=language,
            seed=seed if mode != "regenerate" else None,
            instruct=instruct,
            trim_fn=trim_fn,
            runaway_detector=runaway_detector,
        )
        if max_chunk_chars is not None:
            gen_kwargs["max_chunk_chars"] = max_chunk_chars
        if crossfade_ms is not None:
            gen_kwargs["crossfade_ms"] = crossfade_ms
        from ..backends import DESIGN_ENGINES

        if engine in DESIGN_ENGINES:
            # Each VoiceDesign call samples a new speaker: never split a take.
            gen_kwargs["max_chunk_chars"] = max(len(text) + 1, 5000)

        tts_model.request_acoustic_frames = 0
        stage_started = time.perf_counter()
        audio, sample_rate = await generate_chunked(tts_model, text, voice_prompt, **gen_kwargs)
        inference_seconds = time.perf_counter() - stage_started
        if engine in QWEN_OPTIMIZED_ENGINES:
            runtime_events.extend(_qwen_runtime_events(telemetry_before, _qwen_runtime_snapshot(tts_model)))
        postprocess_started = time.perf_counter()

        # --- Normalize (generate and regenerate always; retry skips) -----
        if normalize or mode == "regenerate":
            audio = normalize_audio(audio)

        duration = len(audio) / sample_rate

        # --- Persist audio and update status -----------------------------
        if mode == "generate":
            final_path = _save_generate(
                generation_id=generation_id,
                audio=audio,
                sample_rate=sample_rate,
                effects_chain=effects_chain,
                save_audio=save_audio,
                db=bg_db,
            )
        elif mode == "retry":
            final_path = _save_retry(
                generation_id=generation_id,
                audio=audio,
                sample_rate=sample_rate,
                save_audio=save_audio,
            )
        elif mode == "regenerate":
            final_path = _save_regenerate(
                generation_id=generation_id,
                version_id=version_id,
                audio=audio,
                sample_rate=sample_rate,
                save_audio=save_audio,
                db=bg_db,
            )

        postprocess_seconds = time.perf_counter() - postprocess_started
        total_seconds = time.perf_counter() - pipeline_started
        acoustic_frames = int(getattr(tts_model, "request_acoustic_frames", 0)) or None
        performance = {
            "acoustic_frames": acoustic_frames,
            "inference_ms_per_frame": (
                inference_seconds * 1000 / acoustic_frames if acoustic_frames else None
            ),
            "inference_rtf": inference_seconds / duration if duration else None,
            "total_rtf": total_seconds / duration if duration else None,
            "inference_seconds": inference_seconds,
            "total_seconds": total_seconds,
            "audio_duration_seconds": duration,
        }
        await history.update_generation_status(
            generation_id=generation_id,
            status="completed",
            db=bg_db,
            audio_path=final_path,
            duration=duration,
            optimization_selected=selected_optimization,
            runtime_events=runtime_events,
            performance=performance,
        )
        _log_generation_metrics(
            request_id=generation_id,
            engine=engine,
            model_size=model_size,
            text_length=len(text),
            audio_duration=duration,
            load_seconds=load_seconds,
            prompt_seconds=prompt_seconds,
            inference_seconds=inference_seconds,
            postprocess_seconds=postprocess_seconds,
            total_seconds=total_seconds,
        )

    except asyncio.CancelledError:
        await history.update_generation_status(
            generation_id=generation_id,
            status="failed",
            db=bg_db,
            error="Generation cancelled",
        )
        _notify_speak_end(generation_id, status="cancelled")
    except Exception as e:
        logger.exception("TTS generation failed: generation_id=%s", generation_id)
        if engine in QWEN_OPTIMIZED_ENGINES and "tts_model" in locals():
            runtime_events.extend(_qwen_runtime_events(telemetry_before, _qwen_runtime_snapshot(tts_model)))
        if _looks_like_device_event(e):
            runtime_events.append(f"Device event: {type(e).__name__}: {e}")
        await history.update_generation_status(
            generation_id=generation_id,
            status="failed",
            db=bg_db,
            error=str(e),
            optimization_selected=selected_optimization,
            runtime_events=_deduplicate(runtime_events),
        )
        _notify_speak_end(generation_id, status="failed")
    else:
        _notify_speak_end(generation_id, status="completed")
    finally:
        task_manager.complete_generation(generation_id)
        bg_db.close()


def _prepare_qwen_optimization_mode(tts_model, requested: str) -> None:
    """Select a request-scoped Qwen mode while the serial inference slot is held.

    qwen-tts installs the selected CodePredictor implementation while loading.
    Switching modes therefore requires a model reload; repeated requests using
    the same requested mode keep the resident model and its captured graph.
    """

    current_status = getattr(tts_model, "code_predictor_status", None) or {}
    current_requested = current_status.get("requested")
    if tts_model.is_loaded() and current_requested != requested:
        logger.info(
            "Reloading Qwen model to switch optimization mode: %s -> %s",
            current_requested,
            requested,
        )
        tts_model.unload_model()
    os.environ["VOICEBOX_QWEN_CODE_PREDICTOR"] = requested


def _qwen_runtime_snapshot(tts_model) -> dict | None:
    model = getattr(tts_model, "model", None)
    if model is None:
        return None
    try:
        from ..backends.qwen_optimizations import qwen_code_predictor_runtime_status

        status = dict(qwen_code_predictor_runtime_status(model) or {})
        status["frame_cap_hits"] = int(getattr(tts_model, "frame_cap_hits", 0) or 0)
        return status
    except Exception:
        logger.debug("Could not collect Qwen runtime telemetry", exc_info=True)
        return None


def _qwen_runtime_events(before: dict | None, after: dict | None) -> list[str]:
    if after is None:
        return []
    before = before or {}
    events: list[str] = []
    fallback_fields = (
        ("fallback_count", "last_fallback_reason", "CodePredictor"),
        ("talker_graph_fallback_count", "talker_graph_last_fallback_reason", "Talker"),
    )
    for count_key, reason_key, label in fallback_fields:
        delta = int(after.get(count_key, 0)) - int(before.get(count_key, 0))
        if delta > 0:
            reason = after.get(reason_key) or "reason unavailable"
            events.append(f"Fallback: {label} fell back {delta} time(s): {reason}")
    disabled_fields = (
        ("runtime_disabled", "runtime_disabled_reason", "CodePredictor"),
        ("talker_graph_runtime_disabled", "talker_graph_runtime_disabled_reason", "Talker"),
    )
    for flag_key, reason_key, label in disabled_fields:
        if after.get(flag_key) and not before.get(flag_key):
            reason = after.get(reason_key) or "reason unavailable"
            prefix = "Device event" if _looks_like_device_event(reason) else "Runtime event"
            events.append(f"{prefix}: {label} optimization disabled: {reason}")
    cap_hits = int(after.get("frame_cap_hits", 0)) - int(before.get("frame_cap_hits", 0))
    if cap_hits > 0:
        events.append(
            f"Runaway guard: {cap_hits} request(s) reached the text-length frame cap; output was truncated"
        )
    return _deduplicate(events)


def _looks_like_device_event(error: object) -> bool:
    message = str(error).lower()
    markers = (
        "device lost",
        "device reset",
        "device/context",
        "context lost",
        "invalid device context",
        "hiperror",
        "torch_hip",
        "canary",
    )
    return any(marker in message for marker in markers)


def _deduplicate(events: list[str]) -> list[str]:
    return list(dict.fromkeys(events))


def _log_generation_metrics(
    *,
    request_id: str,
    engine: str,
    model_size: str,
    text_length: int,
    audio_duration: float,
    load_seconds: float,
    prompt_seconds: float,
    inference_seconds: float,
    postprocess_seconds: float,
    total_seconds: float,
) -> None:
    """Emit one parseable summary for a completed TTS pipeline."""
    inference_rtf = inference_seconds / audio_duration if audio_duration else 0.0
    total_rtf = total_seconds / audio_duration if audio_duration else 0.0
    logger.info(
        "TTS metrics: request_id=%s engine=%s model=%s text_chars=%d audio_s=%.3f "
        "load_s=%.3f prompt_s=%.3f inference_s=%.3f postprocess_s=%.3f total_s=%.3f "
        "inference_rtf=%.3f total_rtf=%.3f",
        request_id,
        engine,
        model_size,
        text_length,
        audio_duration,
        load_seconds,
        prompt_seconds,
        inference_seconds,
        postprocess_seconds,
        total_seconds,
        inference_rtf,
        total_rtf,
    )


def _notify_speak_end(generation_id: str, *, status: str) -> None:
    """Publish a speak-end event; the frontend ignores unknown ids."""
    try:
        from ..mcp_server import events as mcp_events

        mcp_events.publish(
            "speak-end",
            {"generation_id": generation_id, "status": status},
        )
    except Exception:
        # Never let event pub/sub break generation completion.
        pass


def _save_generate(
    *,
    generation_id: str,
    audio,
    sample_rate: int,
    effects_chain: list | None,
    save_audio,
    db,
) -> str:
    """Save clean version and optionally an effects-processed version.

    Returns the final audio path (processed if effects were applied,
    otherwise clean).
    """
    from . import versions as versions_mod

    clean_audio_path = config.get_generations_dir() / f"{generation_id}.wav"
    save_audio(audio, str(clean_audio_path), sample_rate)

    has_effects = effects_chain and any(e.get("enabled", True) for e in effects_chain)

    versions_mod.create_version(
        generation_id=generation_id,
        label="original",
        audio_path=config.to_storage_path(clean_audio_path),
        db=db,
        effects_chain=None,
        is_default=not has_effects,
    )

    final_audio_path = str(clean_audio_path)

    if has_effects:
        from ..utils.effects import apply_effects, validate_effects_chain

        assert effects_chain is not None

        error_msg = validate_effects_chain(effects_chain)
        if error_msg:
            import logging

            logging.getLogger(__name__).warning("invalid effects chain, skipping: %s", error_msg)
            versions_mod.set_default_version(versions_mod.list_versions(generation_id, db)[0].id, db)
        else:
            processed_audio = apply_effects(audio, sample_rate, effects_chain)
            processed_path = config.get_generations_dir() / f"{generation_id}_processed.wav"
            save_audio(processed_audio, str(processed_path), sample_rate)
            final_audio_path = str(processed_path)
            versions_mod.create_version(
                generation_id=generation_id,
                label="version-2",
                audio_path=config.to_storage_path(processed_path),
                db=db,
                effects_chain=effects_chain,
                is_default=True,
            )

    return config.to_storage_path(final_audio_path)


def _save_retry(
    *,
    generation_id: str,
    audio,
    sample_rate: int,
    save_audio,
) -> str:
    """Save retry output -- single file, no versions.

    Returns the audio path.
    """
    audio_path = config.get_generations_dir() / f"{generation_id}.wav"
    save_audio(audio, str(audio_path), sample_rate)
    return config.to_storage_path(audio_path)


async def generate_audio_sync(
    *,
    profile_id: str,
    text: str,
    language: str,
    engine: str,
    model_size: str,
    seed: int | None = None,
    instruct: str | None = None,
    normalize: bool = True,
    max_chunk_chars: int | None = None,
    crossfade_ms: int | None = None,
) -> bytes:
    """Run a TTS generation synchronously and return the resulting wav bytes.

    Unlike :func:`run_generation`, this path does not touch the
    ``generations`` table, enqueue work, or write anything to the
    generations directory. It's used by ``POST /profiles/{id}/speak``
    when the caller passes ``persist=false`` — they just want the audio
    back in the HTTP response without polluting their history.

    Loads the engine model on demand, runs ``generate_chunked``, optional
    normalize, then encodes in-memory via :func:`tts.audio_to_wav_bytes`
    (same helper ``/generate/stream`` uses).
    """
    from ..backends import (
        engine_needs_trim,
        engine_retries_runaway,
        get_tts_backend_for_engine,
        load_engine_model,
    )
    from ..utils.audio import has_tts_runaway, normalize_audio, trim_tts_output
    from ..utils.chunked_tts import generate_chunked
    from . import tts

    bg_db = next(get_db())
    from .task_queue import generation_slot

    pipeline_started = time.perf_counter()
    try:
        async with generation_slot(f"sync:{profile_id}"):
            tts_model = get_tts_backend_for_engine(engine)

            stage_started = time.perf_counter()
            await load_engine_model(engine, model_size)
            load_seconds = time.perf_counter() - stage_started

            stage_started = time.perf_counter()
            voice_prompt = await profiles.create_voice_prompt_for_profile(
                profile_id,
                bg_db,
                use_cache=True,
                engine=engine,
            )
            prompt_seconds = time.perf_counter() - stage_started

            trim_fn = trim_tts_output if engine_needs_trim(engine) else None
            runaway_detector = has_tts_runaway if engine_retries_runaway(engine) else None

            gen_kwargs: dict = dict(
                language=language,
                seed=seed,
                instruct=instruct,
                trim_fn=trim_fn,
                runaway_detector=runaway_detector,
            )
            if max_chunk_chars is not None:
                gen_kwargs["max_chunk_chars"] = max_chunk_chars
            if crossfade_ms is not None:
                gen_kwargs["crossfade_ms"] = crossfade_ms
            from ..backends import DESIGN_ENGINES

            if engine in DESIGN_ENGINES:
                gen_kwargs["max_chunk_chars"] = max(len(text) + 1, 5000)

            stage_started = time.perf_counter()
            audio, sample_rate = await generate_chunked(tts_model, text, voice_prompt, **gen_kwargs)
            inference_seconds = time.perf_counter() - stage_started
    finally:
        bg_db.close()

    postprocess_started = time.perf_counter()
    if normalize:
        audio = normalize_audio(audio)
    wav_bytes = tts.audio_to_wav_bytes(audio, sample_rate)
    postprocess_seconds = time.perf_counter() - postprocess_started

    audio_duration = len(audio) / sample_rate
    total_seconds = time.perf_counter() - pipeline_started
    _log_generation_metrics(
        request_id=f"sync:{profile_id}",
        engine=engine,
        model_size=model_size,
        text_length=len(text),
        audio_duration=audio_duration,
        load_seconds=load_seconds,
        prompt_seconds=prompt_seconds,
        inference_seconds=inference_seconds,
        postprocess_seconds=postprocess_seconds,
        total_seconds=total_seconds,
    )
    return wav_bytes


def _save_regenerate(
    *,
    generation_id: str,
    version_id: str | None,
    audio,
    sample_rate: int,
    save_audio,
    db,
) -> str:
    """Save regeneration output as a new version with auto-label.

    Returns the audio path.
    """
    import uuid as _uuid

    from . import versions as versions_mod

    suffix = _uuid.uuid4().hex[:8]
    audio_path = config.get_generations_dir() / f"{generation_id}_{suffix}.wav"
    save_audio(audio, str(audio_path), sample_rate)

    # Count via DB query rather than list length to avoid TOCTOU race
    from ..database import GenerationVersion as DBGenerationVersion

    count = db.query(DBGenerationVersion).filter_by(generation_id=generation_id).count()
    label = f"take-{count + 1}"

    versions_mod.create_version(
        generation_id=generation_id,
        label=label,
        audio_path=config.to_storage_path(audio_path),
        db=db,
        effects_chain=None,
        is_default=True,
    )

    return config.to_storage_path(audio_path)
