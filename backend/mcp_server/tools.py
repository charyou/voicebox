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
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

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
MAX_STATUS_WAIT_SECONDS = 120

# What each engine is for, as agents need it (id, purpose, maturity). The
# model catalogue and installation state stay in /models/status.
ENGINE_ROLES = [
    {"engine": "qwen", "model": "qwen-tts-1.7B", "use": "faithful rendering of a saved (cloned) voice; ignores instruct",
     "maturity": "stable"},
    {"engine": "qwen_custom_voice", "model": "qwen-custom-voice-1.7B",
     "use": "saved voice or built-in speaker with a delivery direction (instruct); voice recipes (blend, sample, age/gender moves)",
     "maturity": "beta"},
    {"engine": "qwen_voice_design", "model": "qwen-voice-design-1.7B",
     "use": "new speaker from an English description; with a recipe: identity-anchored redesign (experimental)", "maturity": "stable"},
    {"engine": "qwen_hybrid", "model": "qwen-hybrid-1.7B",
     "use": "one merged model: designs from a description (no recipe) and directs recipe voices (with recipe)", "maturity": "experimental"},
]
WORKFLOWS = [
    {"goal": "design a voice and keep it", "tools": ["voice_guide", "design_voices", "generation_status", "voice_analysis", "keep_voice"]},
    {"goal": "speak with a saved voice, faithfully or with a direction", "tools": ["list_profiles", "speak"]},
    {"goal": "transform or combine voices (older, blend, relative, new sampled speaker, same person but ...)", "tools": ["lab_takes"]},
    {"goal": "design and direct with one engine (experimental)", "tools": ["lab_takes engine=qwen_hybrid"]},
    {"goal": "verify a take without ears", "tools": ["generation_status", "transcribe generation_id=", "voice_analysis"]},
    {"goal": "clone a voice from an audio file", "tools": ["clone_voice"]},
]
STUDIO_ONLY = ["podcast production (multi-speaker jobs, mixing, export)", "listening experiments and feedback",
               "short previews and audio streaming (research, not a served route)"]


class DesignTake(BaseModel):
    """One VoiceDesign candidate."""

    model_config = ConfigDict(populate_by_name=True)

    instruct: str = Field(..., validation_alias=AliasChoices("instruct", "description"),
                          description="Voice description in English (who speaks: age, gender, timbre, pace, accent). "
                                      "'description' is accepted as an alias.")
    text: str = Field(..., description="Audition script in the target language; 20-25 s if the take may be kept.")


class LabTake(BaseModel):
    """One Voice Lab take."""

    text: str = Field(..., description="Spoken text in the target language.")
    instruct: str | None = Field(None, description=(
        "English. With a speaker recipe: delivery direction ('Angry and loud.') or, on qwen_voice_design/qwen_hybrid, "
        "'The same voice, but ...'. Without a recipe (qwen_voice_design, qwen_hybrid): the voice description."))
    speaker: models.SpeakerRecipe | None = Field(None, description=(
        "Voice recipe. Blend: {'sources':[{'profile_id':'A','weight':1},{'profile_id':'B','weight':1}]}. "
        "Older: {'sources':[{'generation_id':'<take>'}],'moves':{'age':1.0}}. "
        "Relative: {'sample':{'seed':7,'spread':1.5,'around':{'profile_id':'<id>'}}}. "
        "New speaker: {'sample':{'seed':7,'spread':1.0,'gender':'f'}}."))


def _as_dict(item: Any) -> dict[str, Any]:
    return item.model_dump(exclude_none=True) if isinstance(item, BaseModel) else dict(item)


def register_tools(mcp: FastMCP) -> None:
    """Attach all Voicebox tools to the given FastMCP instance."""
    register_clone_tool(mcp)

    @mcp.tool(
        name="voicebox.speak",
        description=(
            "Speak text in a saved voice (name or id from voicebox.list_profiles). Plays on the user's "
            "speakers and is saved to History; returns a generation_id - poll voicebox.generation_status. "
            "Default: faithful rendering (engine 'qwen'). For a delivery direction pass "
            "engine='qwen_custom_voice' and instruct='Angry and loud, sharp and fast.' (English, also for "
            "German text). Other engines: 'qwen_hybrid' (experimental), 'kokoro', 'chatterbox', "
            "'chatterbox_turbo', 'luxtts', 'tada' when installed (see voicebox.capabilities). "
            "language: 'de', 'en', ... personality=true rewrites the text in the profile's persona first."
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
            "Read this first. purpose='workflows': the agent playbook - end-to-end examples for designing, "
            "keeping, directing, transforming (recipes), verifying and cloning voices, incl. the experimental "
            "Hybrid engine. purpose='voice_design': how to write voice descriptions. purpose='delivery': "
            "delivery directions. purpose='cloning': clone references. Optional engine filter: 'voicebox', "
            "'qwen', 'qwen_custom_voice', 'qwen_voice_design', 'qwen_hybrid'."
        ),
    )
    async def voicebox_voice_guide(
        purpose: Literal["workflows", "voice_design", "delivery", "cloning"] | None = None,
        engine: str | None = None,
    ) -> dict[str, Any]:
        from ..services import engine_guides

        guides = engine_guides.list_guides(engine=engine, purpose=purpose)
        return {"guides": [{**guide.summary(), "body": guide.body} for guide in guides]}

    @mcp.tool(
        name="voicebox.capabilities",
        description=(
            "What this Voicebox can do right now: engines with their purpose, maturity and installed/loaded "
            "state, server feature flags, limits, the workflow index (which tools serve which goal) and what "
            "is Studio-only. Cheap; call it once before planning."
        ),
    )
    async def voicebox_capabilities() -> dict[str, Any]:
        return await _capabilities()

    @mcp.tool(
        name="voicebox.design_voices",
        description=(
            "Design new voices from descriptions with Qwen VoiceDesign. takes: 1-4 objects "
            "{'instruct': '<English voice description>', 'text': '<audition script in `language`, 20-25 s>'}, "
            "rendered as one GPU batch; every take is a different speaker (also for identical descriptions). "
            "Example take: {'instruct': 'A man of about 70, native German speaker. Aged voice: thin, slightly "
            "rough, slow, warm.', 'text': 'Guten Abend, schön, dass Sie da sind ...'}. Returns generation_ids; "
            "poll voicebox.generation_status (wait_seconds), check voicebox.voice_analysis, keep the best "
            "with voicebox.keep_voice. Returns {draft_profile_id, batch_id, generation_ids[]}. accelerated=true uses the faster graph mode (about 1 % of takes may "
            "drop words - verify with voicebox.transcribe before keeping). Same seed + same inputs reproduces a batch."
        ),
    )
    async def voicebox_design_voices(
        takes: list[DesignTake],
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
            return await _design_voices(takes=[_as_dict(take) for take in takes], language=language, seed=seed,
                                        accelerated=accelerated, db=db)
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.lab_takes",
        description=(
            "Voice Lab: render 1-4 takes {'text', 'instruct'?, 'speaker'?} whose speaker is a voice recipe. "
            "Recipes: same voice {'sources':[{'profile_id':'<id>'}]} | older {'sources':[{'generation_id':'<take>'}],"
            "'moves':{'age':1.0}} (steps of one typical group difference, -3..3; gender: positive = female side) | "
            "blend {'sources':[{'profile_id':'A','weight':1},{'profile_id':'B','weight':1}]} | relative "
            "{'sample':{'seed':7,'spread':1.5,'around':{'profile_id':'<id>'}}} (spread in standard deviations, "
            "1.0-2.0 = distinct relatives) | new speaker {'sample':{'seed':7,'spread':1.0,'gender':'f'}}. "
            "Sources may also be {'preset':'ryan'}. engine: 'qwen_custom_voice' (recipe voice + delivery "
            "direction in instruct), 'qwen_voice_design' (recipe = identity anchor, instruct = 'The same voice, "
            "but ...'; experimental) or 'qwen_hybrid' (experimental single engine: without speaker the instruct is "
            "a voice description = new speaker, with speaker it directs that voice). Pass brief (name of a new "
            "draft that collects the takes) or draft_profile_id (from an earlier call; one of the two is "
            "required). Returns {draft_profile_id, batch_id, generation_ids[]}; "
            "poll voicebox.generation_status, check voicebox.voice_analysis, keep with voicebox.keep_voice. "
            "Examples: voicebox.voice_guide(purpose='workflows')."
        ),
    )
    async def voicebox_lab_takes(
        takes: list[LabTake],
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
                takes=[_as_dict(take) for take in takes], language=language, engine=engine, brief=brief,
                draft_profile_id=draft_profile_id, seed=seed, db=db,
            )
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.voice_analysis",
        description=(
            "Automated estimates for a completed take (not a listening judgement): gender.side ('f'/'m' as heard), "
            "gender.flip_suspected (heard side contradicts the description - reject such design takes) and "
            "identity[] = mean-centred similarity to its recipe vector and source takes (0.6-0.8 is normal for a "
            "directed take; below ~0.4 the voice has drifted). Returns {generation_id, gender{score, side, "
            "described, confidence, flip_suspected}, identity[{to, label, similarity}], space{...}}. There is no "
            "automated age, accent or whisper estimate: those need the user's ears."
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
        name="voicebox.list_takes",
        description=(
            "List recent takes (generations), newest first: id, status, engine, duration, text, instruct, "
            "profile_id and whether the take carries a voice recipe. Filter with profile (name or id of a saved "
            "voice or of a design/Voice Lab draft, e.g. the draft_profile_id a render call returned). Use the "
            "ids with generation_status, voice_analysis, transcribe, keep_voice or as recipe sources."
        ),
    )
    async def voicebox_list_takes(profile: str | None = None, limit: int = 20) -> dict[str, Any]:
        from ..database import Generation as DBGeneration

        if not 1 <= limit <= 100:
            raise ValueError("`limit` must be between 1 and 100.")
        db = next(get_db())
        try:
            query = db.query(DBGeneration)
            if profile:
                row = profiles_service.get_profile_orm_by_name_or_id(profile, db)
                if row is None:
                    raise ValueError(f"No profile named or with id '{profile}'.")
                query = query.filter(DBGeneration.profile_id == row.id)
            rows = query.order_by(DBGeneration.created_at.desc()).limit(limit).all()
            return {"takes": [{
                "generation_id": r.id, "status": r.status, "engine": r.engine, "duration": r.duration,
                "text": (r.text or "")[:200], "instruct": (r.instruct or None) and r.instruct[:200], "profile_id": r.profile_id,
                "has_recipe": bool(getattr(r, "conditioning", None)),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            } for r in rows]}
        finally:
            db.close()

    @mcp.tool(
        name="voicebox.keep_voice",
        description=(
            "Save a completed take (design, Lab or Hybrid take) as a reusable saved voice: its exact audio "
            "and text become the reference sample. Returns profile_id; use the name with voicebox.speak or "
            "the id in recipes. Takes of 15-30 s make the best references. Returns {profile_id, name, "
            "language, origin}. Verify the take's words first (voicebox.transcribe generation_id=...)."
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
        description=(
            "Status of one generation (take): status is 'generating' | 'completed' | 'failed' | 'cancelled'; plus error, "
            "duration (seconds of audio), text, instruct, engine, profile_id, audio_url (HTTP path) and, for "
            "loopback callers, audio_path (local file). wait_seconds (0-120) blocks until the take finishes "
            "or the time is up, so one call usually replaces a polling loop. Takes of one render call are one "
            "GPU batch and finish together: wait on the last id, then read the others. A 4-take batch of ~20 s takes "
            "typically needs 20-60 s, plus 10-30 s when a model must be loaded."
        ),
    )
    async def voicebox_generation_status(generation_id: str, wait_seconds: float = 0) -> dict[str, Any]:
        from .. import config
        from ..database import Generation as DBGeneration

        deadline = asyncio.get_running_loop().time() + max(0.0, min(float(wait_seconds), MAX_STATUS_WAIT_SECONDS))
        while True:
            db = next(get_db())
            try:
                row = db.query(DBGeneration).filter_by(id=generation_id).first()
                if row is None:
                    raise ValueError(f"Generation {generation_id} not found")
                pending = row.status not in {"completed", "failed", "cancelled"}
            finally:
                db.close()
            if not pending or asyncio.get_running_loop().time() >= deadline:
                break
            await asyncio.sleep(1.0)
        db = next(get_db())
        try:
            row = db.query(DBGeneration).filter_by(id=generation_id).first()
            if row is None:
                raise ValueError(f"Generation {generation_id} not found")
            audio_path = None
            if row.status == "completed" and row.audio_path and request_is_loopback():
                resolved = config.resolve_storage_path(row.audio_path)
                audio_path = str(resolved) if resolved else None
            return {
                "audio_path": audio_path,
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
            "Transcribe audio to text with Voicebox's local Whisper. Pass exactly one of `generation_id` "
            "(a completed take - the way to verify what a render actually says), `audio_base64` (bytes as "
            "base64) or `audio_path` (absolute local file path - loopback callers only). language e.g. 'de'. "
            "Returns {text, duration, language, model} plus intended_text for a generation_id (compare the two; "
            "dialect scripts are normalised to standard German by Whisper)."
        ),
    )
    async def voicebox_transcribe(
        audio_base64: str | None = None,
        audio_path: str | None = None,
        language: str | None = None,
        model: str | None = None,
        generation_id: str | None = None,
    ) -> dict[str, Any]:
        if sum(bool(value) for value in (audio_base64, audio_path, generation_id)) != 1:
            raise ValueError(
                "Pass exactly one of `generation_id`, `audio_base64` or `audio_path`."
            )

        if generation_id is not None:
            path, text, row_language = _generation_audio(generation_id)
            result = await _transcribe_file(path, language or row_language, model)
            return {**result, "generation_id": generation_id, "intended_text": text}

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
            "List voice profiles. voice_type: 'cloned' = saved voice (speak with it; use its id in recipes), "
            "'preset' = built-in speaker of one engine, 'designed' = design/Voice Lab draft (a container of "
            "takes, not a voice - keep a take with voicebox.keep_voice to get a saved voice). kind='saved' "
            "hides drafts, kind='drafts' shows only them. Use `name` with voicebox.speak(profile=...)."
        ),
    )
    async def voicebox_list_profiles(kind: Literal["all", "saved", "drafts"] = "all") -> dict[str, Any]:
        db = next(get_db())
        try:
            profiles = await profiles_service.list_profiles(db)
            if kind == "saved":
                profiles = [p for p in profiles if (p.voice_type or "cloned") != "designed"]
            elif kind == "drafts":
                profiles = [p for p in profiles if p.voice_type == "designed"]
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


def register_clone_tool(mcp: FastMCP) -> None:
    @mcp.tool(
        name="voicebox.clone_voice",
        description=(
            "Create a saved voice from an audio file on this machine (loopback callers only): 10-30 s of clean, "
            "dry speech of one speaker plus its exact transcript (reference_text). Returns profile_id; use the "
            "name with voicebox.speak. Only clone voices the user has the right to use. "
            "voicebox.transcribe(audio_path=...) can draft the transcript."
        ),
    )
    async def voicebox_clone_voice(
        name: str,
        audio_path: str,
        reference_text: str,
        language: str = "de",
        description: str | None = None,
    ) -> dict[str, Any]:
        if not request_is_loopback():
            raise ValueError("`voicebox.clone_voice` reads a local file and is only available to loopback callers.")
        path = Path(audio_path)
        if not path.is_absolute() or not path.is_file():
            raise ValueError(f"`audio_path` must be an existing absolute file path: {audio_path}")
        if path.stat().st_size > MAX_TRANSCRIBE_BYTES:
            raise ValueError(f"File exceeds {MAX_TRANSCRIBE_BYTES // (1024 * 1024)} MB limit.")
        if not reference_text.strip():
            raise ValueError("`reference_text` (the exact transcript of the clip) is required.")
        db = next(get_db())
        try:
            profile = await profiles_service.create_profile(
                models.VoiceProfileCreate(name=name, language=language, description=description, voice_type="cloned"), db)
            try:
                sample = await profiles_service.add_profile_sample(profile.id, str(path), reference_text.strip(), db)
            except Exception:
                await profiles_service.delete_profile(profile.id, db)
                raise
            return {"profile_id": profile.id, "name": profile.name, "language": profile.language, "sample_id": sample.id}
        finally:
            db.close()


def _generation_audio(generation_id: str) -> tuple[Path, str, str | None]:
    """Local audio file, intended text and language of a completed take."""
    from .. import config
    from ..database import Generation as DBGeneration

    db = next(get_db())
    try:
        row = db.query(DBGeneration).filter_by(id=generation_id).first()
        if row is None:
            raise ValueError(f"Generation {generation_id} not found")
        if row.status != "completed" or not row.audio_path:
            raise ValueError(f"Generation {generation_id} is '{row.status}'; wait for 'completed' (voicebox.generation_status).")
        path = config.resolve_storage_path(row.audio_path)
        if path is None or not Path(path).is_file():
            raise ValueError(f"Audio of generation {generation_id} is no longer on disk.")
        return Path(path), row.text, getattr(row, "language", None)
    finally:
        db.close()


async def _capabilities() -> dict[str, Any]:
    """Agent-facing capability summary built from the server's own capability document and model status."""
    from ..routes.models import get_model_status
    from ..routes.studio import studio_capabilities

    document = await studio_capabilities()
    try:
        status = await get_model_status()
        installed = {m.model_name: {"downloaded": bool(m.downloaded), "loaded": bool(m.loaded)} for m in status.models}
    except Exception as error:  # status probing must never break discovery
        logger.warning("capabilities: model status unavailable: %s", error)
        installed = {}
    return {
        "api_contract": document.api_contract,
        "server_version": document.server_version,
        "server_features": document.features.model_dump(),
        "server_features_note": "HTTP contract flags of the whole server (Studio uses them); only the tools of this MCP "
                                "server are reachable for you - see workflows and studio_only.",
        "tool_names": "Tools are registered as voicebox.<name>; some clients show them as voicebox_<name>.",
        "engines": [{**role, **installed.get(role["model"], {"downloaded": None, "loaded": None})} for role in ENGINE_ROLES],
        "limits": {"takes_per_call": 4, "instruct_language": "English", "status_wait_seconds_max": MAX_STATUS_WAIT_SECONDS,
                   "audition_seconds_for_a_kept_voice": "20-25"},
        "workflows": WORKFLOWS,
        "studio_only": STUDIO_ONLY,
        "start_here": "voicebox.voice_guide(purpose='workflows')",
    }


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
