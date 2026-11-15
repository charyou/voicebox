"""Voicebox MCP tool implementations.

Thin wrappers over existing services/routes. Tools are registered with dotted
names (``voicebox.speak`` etc.) so they look natural in agent logs —
the Python function name stays snake_case.
"""

from __future__ import annotations

import asyncio
import base64 as b64
import logging
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastmcp import FastMCP

from .. import models
from ..database import get_db
from ..services import captures as captures_service, profiles as profiles_service
from . import events as mcp_events
from .context import current_client_id, request_is_loopback
from .resolve import resolve_profile

logger = logging.getLogger(__name__)

# Absolute-path transcribes are bounded to keep a bad client from
# asking us to ingest a 20 GB file.
MAX_TRANSCRIBE_BYTES = 200 * 1024 * 1024  # 200 MB


def register_tools(mcp: FastMCP) -> None:
    """Attach all Voicebox tools to the given FastMCP instance."""

    @mcp.tool(
        name="voicebox.speak",
        description=(
            "Speak text in a Voicebox voice profile. Returns a generation id "
            "the caller can poll at /generate/{id}/status. Audio plays on the "
            "user's speakers and is saved to the Captures / History tab."
        ),
    )
    async def voicebox_speak(
        text: str,
        profile: str | None = None,
        engine: str | None = None,
        personality: bool | None = None,
        language: str | None = None,
        model_size: Literal["1.7B", "0.6B", "1B", "3B"] | None = None,
        instruct: str | None = None,
    ) -> dict[str, Any]:
        """Speak ``text`` in a voice profile.

        ``instruct`` is a delivery direction ("Speak in a sad, quiet voice,
        close to tears."). It needs an instruction-following engine: pass
        ``engine="qwen_custom_voice"``, which also works for cloned voices
        ("directed clone": the reference audio becomes the speaker vector).
        Read ``voicebox.voice_guide(purpose="delivery")`` for what works.

        ``profile`` accepts a voice profile name (e.g. "Morgan") or id. If
        omitted, the server looks up the per-client binding for the calling
        MCP client, then falls back to the global default voice.

        ``personality`` only matters for profiles that have a personality
        prompt — when true, the text is first rewritten in character by the
        LLM before TTS. When omitted, the per-client binding's
        ``default_personality`` flag decides; when that is unset, the
        default is plain TTS.

        ``model_size`` selects a model variant for engines that ship more
        than one — ``qwen`` and ``qwen_custom_voice`` accept "1.7B" (default)
        or "0.6B"; ``tada`` accepts "1B" or "3B". Other engines ignore it.
        Omit to use the engine default. Requesting a smaller variant (e.g.
        "0.6B") is faster and avoids reloading a heavier model between calls.
        """
        from ..database.models import MCPClientBinding

        db = next(get_db())
        try:
            client_id = current_client_id.get()
            vp = resolve_profile(profile, client_id, db)
            if vp is None:
                raise ValueError(
                    "No voice profile resolved. Pass `profile=` with a "
                    "voice profile name or id, or set a default voice in "
                    "Voicebox → Settings → MCP."
                )

            binding = None
            if client_id:
                binding = (
                    db.query(MCPClientBinding)
                    .filter(MCPClientBinding.client_id == client_id)
                    .first()
                )

            resolved_personality = personality
            if resolved_personality is None and binding is not None:
                resolved_personality = bool(binding.default_personality)

            resolved_engine = engine
            if resolved_engine is None and binding is not None:
                resolved_engine = binding.default_engine

            use_persona = bool(resolved_personality) and bool(vp.personality)
            return await _speak(
                profile_id=vp.id,
                profile_name=vp.name,
                text=text,
                engine=resolved_engine,
                language=language,
                personality=use_persona,
                model_size=model_size,
                instruct=instruct,
                db=db,
            )
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.voice_guide",
        description=(
            "Model knowledge for writing voice descriptions (purpose='voice_design'), "
            "delivery directions (purpose='delivery') or clone references "
            "(purpose='cloning'). Read it before voicebox.design_voices or "
            "voicebox.speak with an instruct."
        ),
    )
    async def voicebox_voice_guide(
        purpose: Literal["voice_design", "delivery", "cloning"] | None = None,
        engine: str | None = None,
    ) -> dict[str, Any]:
        from ..services import engine_guides

        guides = engine_guides.list_guides(engine=engine, purpose=purpose)
        return {"guides": [{**guide.summary(), "body": guide.body} for guide in guides]}

    @mcp.tool(
        name="voicebox.design_voices",
        description=(
            "Design new voices from descriptions with Qwen VoiceDesign. Renders "
            "1-4 takes as one GPU batch; every take is a different speaker and may "
            "have its own description and script. Returns generation ids; poll "
            "voicebox.generation_status, then keep the best with voicebox.keep_voice."
        ),
    )
    async def voicebox_design_voices(
        takes: list[dict[str, str]],
        language: str = "de",
        seed: int | None = None,
        accelerated: bool = True,
    ) -> dict[str, Any]:
        """``takes``: up to 4 objects ``{"instruct": "...", "text": "..."}``.

        ``instruct`` describes the voice (see voicebox.voice_guide). ``text`` is
        the audition line in ``language``; keep it 20-30 seconds when the take
        may become a saved voice.
        """
        db = next(get_db())
        try:
            return await _design_voices(takes=takes, language=language, seed=seed, accelerated=accelerated, db=db)
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.lab_takes",
        description=(
            "Voice Lab (experimental): render 1-4 takes whose speaker is a voice recipe - blend takes/voices, "
            "sample a new voice from the learned speaker space, or move a voice along age/gender axes - with "
            "CustomVoice (identity + delivery), VoiceDesign (recipe = identity anchor, description acts on it) "
            "or the Hybrid engine. Returns generation ids; poll voicebox.generation_status, check "
            "voicebox.voice_analysis, keep with voicebox.keep_voice."
        ),
    )
    async def voicebox_lab_takes(
        takes: list[dict[str, Any]],
        language: str = "de",
        engine: Literal["qwen_custom_voice", "qwen_voice_design", "qwen_hybrid"] = "qwen_custom_voice",
        brief: str | None = None,
        draft_profile_id: str | None = None,
        seed: int | None = None,
    ) -> dict[str, Any]:
        """``takes``: up to 4 objects ``{"text": str, "instruct": str?, "speaker": recipe?}``.

        A recipe is ``{"sources": [{"generation_id"|"profile_id"|"preset": ..., "weight": 1}],
        "moves": {"age": 0.0, "gender": 0.0}}`` or ``{"sample": {"seed": 7, "spread": 1.0,
        "gender": "f"|"m"}, "moves": {...}}``. ``instruct``: delivery direction (CustomVoice/Hybrid) or
        voice description (VoiceDesign; Hybrid without a recipe designs from it). Takes are stored
        under a designed draft profile (``draft_profile_id`` or a new one from ``brief``).
        """
        db = next(get_db())
        try:
            return await _lab_takes(
                takes=takes, language=language, engine=engine, brief=brief,
                draft_profile_id=draft_profile_id, seed=seed, db=db,
            )
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.voice_analysis",
        description=(
            "Automated estimates for a take (not a listening judgement): gender-axis side vs its description "
            "(flip warning) and mean-centred identity similarity to its recipe sources."
        ),
    )
    async def voicebox_voice_analysis(generation_id: str) -> dict[str, Any]:
        from ..services.speaker_space import get_speaker_space

        db = next(get_db())
        try:
            return await asyncio.to_thread(get_speaker_space().analyze_generation, generation_id, db)
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.speaker_space",
        description=(
            "Status of the learned speaker space (vectors, axes, labelled counts). rebuild=true relearns it "
            "from this installation's design takes and saved voices (CPU, seconds)."
        ),
    )
    async def voicebox_speaker_space(rebuild: bool = False) -> dict[str, Any]:
        from ..services.speaker_space import get_speaker_space

        service = get_speaker_space()
        if not rebuild:
            return await asyncio.to_thread(service.status)
        db = next(get_db())
        try:
            return await asyncio.to_thread(service.rebuild, db)
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.keep_voice",
        description=(
            "Save a completed take (typically a VoiceDesign take) as a reusable "
            "cloned voice: its exact audio and text become the reference sample."
        ),
    )
    async def voicebox_keep_voice(
        generation_id: str,
        name: str,
        description: str | None = None,
    ) -> dict[str, Any]:
        db = next(get_db())
        try:
            profile = await profiles_service.create_profile_from_generation(
                models.ProfileFromGenerationRequest(generation_id=generation_id, name=name, description=description),
                db,
            )
            return {"profile_id": profile.id, "name": profile.name, "language": profile.language, "origin": profile.origin}
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.generation_status",
        description="Status, duration, text and instruct of one generation (take).",
    )
    async def voicebox_generation_status(generation_id: str) -> dict[str, Any]:
        from ..database import Generation as DBGeneration

        db = next(get_db())
        try:
            row = db.query(DBGeneration).filter_by(id=generation_id).first()
            if row is None:
                raise ValueError(f"Generation {generation_id} not found")
            return {
                "generation_id": row.id,
                "status": row.status,
                "error": row.error,
                "duration": row.duration,
                "text": row.text,
                "instruct": row.instruct,
                "engine": row.engine,
                "profile_id": row.profile_id,
                "audio_url": f"/audio/{row.id}" if row.status == "completed" else None,
            }
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.transcribe",
        description=(
            "Transcribe an audio clip to text using Voicebox's local Whisper. "
            "Pass exactly one of `audio_base64` (bytes as base64) or "
            "`audio_path` (absolute local file path — loopback callers only)."
        ),
    )
    async def voicebox_transcribe(
        audio_base64: str | None = None,
        audio_path: str | None = None,
        language: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        if bool(audio_base64) == bool(audio_path):
            raise ValueError(
                "Pass exactly one of `audio_base64` or `audio_path`."
            )

        # Absolute-path mode: validate and transcribe in place. Restricted
        # to loopback callers so a Voicebox bound on 0.0.0.0 doesn't double
        # as an unauthenticated arbitrary-local-file read primitive.
        if audio_path is not None:
            if not request_is_loopback():
                raise ValueError(
                    "`audio_path` is only available to loopback callers — "
                    "remote callers must use `audio_base64`."
                )
            path = Path(audio_path)
            if not path.is_absolute():
                raise ValueError("`audio_path` must be absolute.")
            if not path.is_file():
                raise ValueError(f"File not found: {audio_path}")
            if path.stat().st_size > MAX_TRANSCRIBE_BYTES:
                raise ValueError(
                    f"File exceeds {MAX_TRANSCRIBE_BYTES // (1024 * 1024)} MB limit."
                )
            return await _transcribe_file(path, language, model)

        # Base64 mode: decode into a temp file, transcribe, clean up.
        try:
            raw = b64.b64decode(audio_base64, validate=True)
        except Exception as exc:
            raise ValueError(f"Invalid audio_base64: {exc}") from exc
        if len(raw) > MAX_TRANSCRIBE_BYTES:
            raise ValueError(
                f"Audio exceeds {MAX_TRANSCRIBE_BYTES // (1024 * 1024)} MB limit."
            )
        with tempfile.NamedTemporaryFile(
            suffix=".wav", delete=False
        ) as tmp:
            tmp.write(raw)
            tmp_path = Path(tmp.name)
        try:
            return await _transcribe_file(tmp_path, language, model)
        finally:
            tmp_path.unlink(missing_ok=True)

    @mcp.tool(
        name="voicebox.list_captures",
        description=(
            "List recent voice captures (dictations, recordings, uploads) "
            "with their transcripts. Most-recent first."
        ),
    )
    async def voicebox_list_captures(
        limit: int = 20, offset: int = 0
    ) -> dict[str, Any]:
        if not (1 <= limit <= 200):
            raise ValueError("`limit` must be between 1 and 200.")
        if offset < 0:
            raise ValueError("`offset` must be >= 0.")
        db = next(get_db())
        try:
            items, total = captures_service.list_captures(
                db, limit=limit, offset=offset
            )
            return {
                "captures": [
                    item.model_dump(mode="json") for item in items
                ],
                "total": total,
            }
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.list_profiles",
        description=(
            "List available voice profiles (both cloned voices and presets). "
            "Use the returned `name` with voicebox.speak(profile=...)."
        ),
    )
    async def voicebox_list_profiles() -> dict[str, Any]:
        db = next(get_db())
        try:
            profiles = await profiles_service.list_profiles(db)
            return {
                "profiles": [
                    {
                        "id": p.id,
                        "name": p.name,
                        "voice_type": p.voice_type,
                        "language": p.language,
                        "has_personality": bool(getattr(p, "personality", None)),
                    }
                    for p in profiles
                ]
            }
        finally:
            db.close()


# ─── Speak helper ──────────────────────────────────────────────────────────


async def _speak(
    *,
    profile_id: str,
    profile_name: str,
    text: str,
    engine: str | None,
    language: str | None,
    personality: bool,
    model_size: str | None = None,
    instruct: str | None = None,
    db,
) -> dict[str, Any]:
    """Delegate to POST /generate — the route handles personality-rewrite
    internally when ``personality=true`` and the profile has a prompt."""
    from ..routes.generations import generate_speech

    # model_size=None is intentional: generate_speech normalizes it to the
    # engine default (see routes/generations.py), so an omitted size behaves
    # exactly like the REST /generate endpoint with no model_size in the body.
    req = models.GenerationRequest(
        profile_id=profile_id,
        text=text,
        language=language or "en",
        engine=engine,
        personality=personality,
        model_size=model_size,
        instruct=instruct,
    )
    generation = await generate_speech(req, db)
    return _speak_response(generation, profile_name, source="mcp")


def _speak_response(
    generation, profile_name: str, *, source: str
) -> dict[str, Any]:
    """Normalize a GenerationResponse into the MCP tool's return shape.

    Also fires a speak-start event so the DictateWindow pill surfaces
    the agent's speech. Speak-end is fired from run_generation's
    completion hook.
    """
    payload = generation.model_dump(mode="json") if hasattr(
        generation, "model_dump"
    ) else dict(generation)
    generation_id = payload.get("id")
    mcp_events.publish(
        "speak-start",
        {
            "generation_id": generation_id,
            "profile_name": profile_name,
            "source": source,
            "client_id": current_client_id.get(),
        },
    )
    return {
        "generation_id": generation_id,
        "status": payload.get("status"),
        "profile": profile_name,
        "source": source,
        "poll_url": f"/generate/{generation_id}/status"
        if generation_id
        else None,
    }


# ─── Voice design helper ───────────────────────────────────────────────────


async def _design_voices(*, takes: list[dict[str, str]], language: str, seed: int | None, accelerated: bool, db) -> dict[str, Any]:
    """Queue VoiceDesign takes through the same route Studio uses."""
    import random

    from ..routes.generations import generate_qwen_batch

    if not 1 <= len(takes) <= 4:
        raise ValueError("Pass 1 to 4 takes.")
    rows = []
    for index, take in enumerate(takes):
        instruct = str(take.get("instruct") or "").strip()
        text = str(take.get("text") or "").strip()
        if not instruct or not text:
            raise ValueError(f"Take {index + 1} needs both 'instruct' and 'text'.")
        rows.append((instruct, text))
    draft = await profiles_service.create_profile(
        models.VoiceProfileCreate(
            name=f"Design · agent · {rows[0][0][:40]} · {random.randint(1000, 9999)}",
            language=language,
            voice_type="designed",
            design_prompt=rows[0][0][:2000],
        ),
        db,
    )
    shared_seed = seed if seed is not None else random.randint(0, 2_000_000_000)
    response = await generate_qwen_batch(
        models.QwenBatchRequest(
            engine="qwen_voice_design",
            batch_size=4,
            optimization_mode="graph" if accelerated else "upstream",
            source="studio_voice_design",
            items=[
                models.QwenBatchItem(profile_id=draft.id, text=text, language=language, seed=shared_seed, instruct=instruct)
                for instruct, text in rows
            ],
        ),
        db,
    )
    return {
        "draft_profile_id": draft.id,
        "batch_id": response.batch_id,
        "generation_ids": [generation.id for generation in response.generations],
        "next": "Poll voicebox.generation_status; keep a take with voicebox.keep_voice.",
    }


async def _lab_takes(
    *,
    takes: list[dict[str, Any]],
    language: str,
    engine: str,
    brief: str | None,
    draft_profile_id: str | None,
    seed: int | None,
    db,
) -> dict[str, Any]:
    """Queue recipe-conditioned takes through the same batch route Studio's Voice Lab uses."""
    import random

    from ..routes.generations import generate_qwen_batch

    if not 1 <= len(takes) <= 4:
        raise ValueError("Pass 1 to 4 takes.")
    if draft_profile_id is None:
        if not (brief or "").strip():
            raise ValueError("Pass draft_profile_id or a brief for a new Voice Lab draft.")
        draft = await profiles_service.create_profile(
            models.VoiceProfileCreate(
                name=f"Voice Lab · agent · {brief.strip()[:40]} · {random.randint(1000, 9999)}",
                language=language,
                voice_type="designed",
                design_prompt=brief.strip()[:2000],
                description="Voice Lab session (agent).",
            ),
            db,
        )
        draft_profile_id = draft.id
    shared_seed = seed if seed is not None else random.randint(0, 2_000_000_000)
    items = []
    for index, take in enumerate(takes):
        text = str(take.get("text") or "").strip()
        if not text:
            raise ValueError(f"Take {index + 1} needs 'text'.")
        speaker = take.get("speaker")
        items.append(models.QwenBatchItem(
            profile_id=draft_profile_id, text=text, language=language, seed=shared_seed,
            instruct=(str(take.get("instruct") or "").strip() or None),
            speaker=models.SpeakerRecipe(**speaker) if speaker else None,
        ))
    response = await generate_qwen_batch(
        models.QwenBatchRequest(
            engine=engine, batch_size=1 if len(items) == 1 else 2 if len(items) == 2 else 4,
            optimization_mode="upstream", source="studio_voice_lab", sort_by_length=False, items=items,
        ),
        db,
    )
    return {
        "draft_profile_id": draft_profile_id,
        "batch_id": response.batch_id,
        "generation_ids": [generation.id for generation in response.generations],
        "next": "Poll voicebox.generation_status; voicebox.voice_analysis for estimates; keep with voicebox.keep_voice.",
    }


# ─── Transcribe helper ─────────────────────────────────────────────────────


async def _transcribe_file(
    path: Path, language: str | None, model: str | None
) -> dict[str, Any]:
    from ..backends import WHISPER_HF_REPOS
    from ..services import transcribe as transcribe_service
    from ..utils.audio import load_audio

    whisper = transcribe_service.get_whisper_model()
    model_size = model or whisper.model_size
    valid = list(WHISPER_HF_REPOS.keys())
    if model_size not in valid:
        raise ValueError(
            f"Invalid STT model '{model_size}'. Must be one of: {', '.join(valid)}"
        )

    # load_audio is sync; keep the event loop responsive.
    audio, sr = await asyncio.to_thread(load_audio, str(path))
    duration = len(audio) / sr

    if (
        not whisper.is_loaded() or whisper.model_size != model_size
    ) and not whisper._is_model_cached(model_size):
        raise ValueError(
            f"Whisper model '{model_size}' is not yet downloaded. Open "
            "Voicebox → Settings → Models to download it first."
        )

    text = await whisper.transcribe(str(path), language, model_size)
    return {
        "text": text,
        "duration": duration,
        "language": language,
        "model": model_size,
    }
