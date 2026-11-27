"""
Pydantic models for request/response validation.
"""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .utils.capture_chords import (
    default_push_to_talk_chord,
    default_toggle_to_talk_chord,
)


# VoiceDesign descriptions and delivery directions. 872-char VoiceDesign
# descriptions rendered cleanly and slightly more consistently than short ones
# (LEARNINGS L-2026-11-10), so the former 500-char cap was not technical.
INSTRUCT_MAX_CHARS = 2000


def _public_conditioning(value):
    """API responses never carry the raw stored speaker vector."""
    if value is None:
        return None
    from .services.speaker_space import public_conditioning

    return public_conditioning(value)


class SpeakerRecipeSource(BaseModel):
    """One weighted source of a voice recipe: a take, a saved voice or a built-in speaker."""

    generation_id: Optional[str] = None
    profile_id: Optional[str] = None
    preset: Optional[str] = Field(None, max_length=40, description="CustomVoice built-in speaker, e.g. 'ryan'.")
    weight: float = Field(default=1.0, ge=0, le=100)
    via: Literal["auto", "audio", "conditioning"] = Field(
        default="auto",
        description=(
            "Takes only: 'conditioning' reuses the take's stored recipe vector (exact), 'audio' re-encodes "
            "its audio (the voice as heard). 'auto' prefers the stored vector for vector-faithful engines."
        ),
    )


class SpeakerRecipeSample(BaseModel):
    """Draw a new voice from the learned speaker space (H12)."""

    seed: int = Field(..., ge=0)
    spread: float = Field(default=1.0, ge=0.1, le=3.0, description="Standard deviations; 1 = typical, 2 = unusual.")
    gender: Optional[Literal["f", "m"]] = None
    around: Optional["SpeakerRecipeSource"] = Field(
        None, description="Sample a relative of this voice instead of anywhere in the space (spread 1.0-2.0; below ~0.9 it renders like the source)."
    )


class SpeakerRecipeMoves(BaseModel):
    """Steps along learned axes; 1.0 = one typical group difference."""

    age: float = Field(default=0.0, ge=-3, le=3)
    gender: float = Field(default=0.0, ge=-3, le=3)


class SpeakerRecipe(BaseModel):
    """Declarative speaker identity for vector-conditioned takes (ADR-0007).

    Either blend 1-4 ``sources`` or ``sample`` a new voice, then optionally
    ``moves`` along learned axes. The server stores the resolved vector with
    the generation, so the take stays reproducible.
    """

    sources: list[SpeakerRecipeSource] = Field(default_factory=list, max_length=4)
    sample: Optional[SpeakerRecipeSample] = None
    moves: Optional[SpeakerRecipeMoves] = None
    label: Optional[str] = Field(None, max_length=200, description="Human label, e.g. 'older', 'blend A+B'.")

    def as_dict(self) -> dict:
        data = self.model_dump(exclude_none=True)
        if "moves" in data:
            data["moves"] = {key: value for key, value in data["moves"].items() if value}
            if not data["moves"]:
                data.pop("moves")
        data["sources"] = [
            {key: value for key, value in source.items() if not (key == "via" and value == "auto")}
            for source in data.get("sources", [])
        ]
        if not data["sources"]:
            data.pop("sources")
        return data


class VoiceProfileCreate(BaseModel):
    """Request model for creating a voice profile."""

    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    language: str = Field(
        default="en", pattern="^(zh|en|ja|ko|de|fr|ru|pt|es|it|he|ar|da|el|fi|hi|ms|nl|no|pl|sv|sw|tr)$"
    )
    voice_type: Optional[str] = Field(default="cloned", pattern="^(cloned|preset|designed)$")
    preset_engine: Optional[str] = Field(None, max_length=50)
    preset_voice_id: Optional[str] = Field(None, max_length=100)
    design_prompt: Optional[str] = Field(None, max_length=2000)
    default_engine: Optional[str] = Field(None, max_length=50)
    personality: Optional[str] = Field(None, max_length=2000)


class VoiceProfileResponse(BaseModel):
    """Response model for voice profile."""

    id: str
    name: str
    description: Optional[str]
    language: str
    avatar_path: Optional[str] = None
    effects_chain: Optional[List["EffectConfig"]] = None
    voice_type: str = "cloned"
    preset_engine: Optional[str] = None
    preset_voice_id: Optional[str] = None
    design_prompt: Optional[str] = None
    default_engine: Optional[str] = None
    personality: Optional[str] = None
    origin: dict | None = Field(
        None,
        description="Provenance of a profile created from an existing generation "
        "(for example a VoiceDesign take promoted to a cloned voice).",
    )
    generation_count: int = 0
    sample_count: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProfileFromGenerationRequest(BaseModel):
    """Promote one completed generation to a reusable cloned voice profile.

    The generation audio becomes the profile's reference sample and its exact
    synthesized text becomes the sample transcript, so no ASR is involved.
    """

    generation_id: str
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    language: Optional[str] = Field(
        None, pattern="^(zh|en|ja|ko|de|fr|ru|pt|es|it|he|ar|da|el|fi|hi|ms|nl|no|pl|sv|sw|tr)$"
    )
    reference_text: Optional[str] = Field(
        None,
        min_length=1,
        max_length=1000,
        description="Override only if the audio does not match the generation text exactly.",
    )


class ProfileSampleCreate(BaseModel):
    """Request model for adding a sample to a profile."""

    reference_text: str = Field(..., min_length=1, max_length=1000)


class ProfileSampleUpdate(BaseModel):
    """Request model for updating a profile sample."""

    reference_text: str = Field(..., min_length=1, max_length=1000)


class ProfileSampleResponse(BaseModel):
    """Response model for profile sample."""

    id: str
    profile_id: str
    audio_path: str
    reference_text: str
    sample_rate: int | None = None
    channels: int | None = None
    duration_seconds: float | None = None

    class Config:
        from_attributes = True


class GenerationRequest(BaseModel):
    """Request model for voice generation."""

    profile_id: str
    text: str = Field(..., min_length=1, max_length=50000)
    language: str = Field(default="en", pattern="^(zh|en|ja|ko|de|fr|ru|pt|es|it|he|ar|da|el|fi|hi|ms|nl|no|pl|sv|sw|tr)$")
    seed: Optional[int] = Field(None, ge=0)
    model_size: Optional[str] = Field(default="1.7B", pattern="^(1\\.7B|0\\.6B|1B|3B)$")
    instruct: Optional[str] = Field(None, max_length=INSTRUCT_MAX_CHARS)
    engine: Optional[str] = Field(default="qwen", pattern="^(qwen|qwen_custom_voice|qwen_voice_design|qwen_hybrid|luxtts|chatterbox|chatterbox_turbo|tada|kokoro)$")
    optimization_mode: Optional[str] = Field(
        default=None,
        pattern="^(upstream|fast|graph)$",
        description="Qwen CodePredictor implementation for this request.",
    )
    personality: bool = Field(
        default=False,
        description="When true and the profile has a personality prompt, the input text is rewritten in-character before TTS.",
    )
    max_chunk_chars: int = Field(
        default=800, ge=100, le=5000, description="Max characters per chunk for long text splitting"
    )
    crossfade_ms: int = Field(
        default=50, ge=0, le=500, description="Crossfade duration in ms between chunks (0 for hard cut)"
    )
    normalize: bool = Field(default=True, description="Normalize output audio volume")
    effects_chain: Optional[List["EffectConfig"]] = Field(
        None, description="Effects chain to apply after generation (overrides profile default)"
    )


class GenerationResponse(BaseModel):
    """Response model for voice generation."""

    id: str
    profile_id: str
    text: str
    language: str
    audio_path: Optional[str] = None
    duration: Optional[float] = None
    seed: Optional[int] = None
    instruct: Optional[str] = None
    engine: Optional[str] = "qwen"
    model_size: Optional[str] = None
    optimization_mode: Optional[str] = None
    optimization_selected: Optional[str] = None
    runtime_events: List[str] = Field(default_factory=list)
    performance: Optional[dict] = None
    conditioning: Optional[dict] = None
    batch_id: Optional[str] = None
    batch_index: Optional[int] = None
    status: str = "completed"
    error: Optional[str] = None
    is_favorited: bool = False
    source: str = "manual"
    created_at: datetime
    versions: Optional[List["GenerationVersionResponse"]] = None
    active_version_id: Optional[str] = None

    _strip_vector = field_validator("conditioning", mode="before")(staticmethod(_public_conditioning))

    class Config:
        from_attributes = True


class ExpressionSpec(BaseModel):
    """Forced frames for one batch row (experimental, ADR-0010).

    ``replay`` + 2 codebooks: the source take's performance in this row's voice (the row's text must be the
    source's text). ``prefix`` + 16 codebooks: an event (a laugh, a sob) replayed at the start, then the row speaks.
    """

    generation_id: Optional[str] = Field(None, description="A take rendered with keep_codes.")
    asset: Optional[str] = Field(None, description="An expression asset id (GET /expression/assets).")
    books: int = Field(2, ge=1, le=16, description="Codebooks replayed per frame: 16 = the audio itself, 2 = the performance in the row's own voice.")
    mode: Literal["replay", "prefix"] = "replay"
    max_frames: Optional[int] = Field(None, ge=2, le=1500)

    @model_validator(mode="after")
    def _one_source(self):
        if bool(self.generation_id) == bool(self.asset):
            raise ValueError("An expression needs exactly one source: generation_id or asset")
        return self


class QwenBatchItem(BaseModel):
    """One independently persisted row inside a real Qwen tensor batch."""

    profile_id: str
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = Field(
        default="en",
        pattern="^(zh|en|ja|ko|de|fr|ru|pt|es|it|he|ar|da|el|fi|hi|ms|nl|no|pl|sv|sw|tr)$",
    )
    seed: int | None = Field(None, ge=0)
    instruct: Optional[str] = Field(
        None,
        max_length=INSTRUCT_MAX_CHARS,
        description=(
            "VoiceDesign: the voice description for this row (defaults to the designed profile's brief). "
            "CustomVoice: the delivery direction (emotion, pace, style). Ignored by Base."
        ),
    )
    speaker: Optional[SpeakerRecipe] = Field(
        None,
        description=(
            "Vector-conditioned identity (voice recipe). CustomVoice/Hybrid: the speaker; VoiceDesign: an "
            "identity anchor the description acts on (experimental). Requires a designed or cloned row profile."
        ),
    )
    expression: Optional[ExpressionSpec] = Field(
        None,
        description=(
            "Experimental (ADR-0010): forced frames - a performance transferred from another take, or an event "
            "prefix. CustomVoice and Hybrid rows with a speaker vector only; needs optimization_mode 'upstream'."
        ),
    )


class QwenBatchRequest(BaseModel):
    """Bounded model-level Qwen batch for batch jobs, podcast turns and VoiceDesign candidates."""

    items: list[QwenBatchItem] = Field(..., min_length=1, max_length=500)
    engine: Literal["qwen", "qwen_voice_design", "qwen_custom_voice", "qwen_hybrid"] = "qwen"
    batch_size: Literal[1, 2, 4, 6, 8] = 2
    model_size: Literal["1.7B", "0.6B"] = "1.7B"
    # full-graph is scalar-only research: never stacked onto tensor batches.
    optimization_mode: Literal["upstream", "fast", "graph"] = "upstream"
    normalize: bool = True
    sort_by_length: bool = True
    keep_codes: bool = Field(
        False,
        description="Keep each row's acoustic codes so the take can serve as a performance for another voice (CustomVoice, Hybrid).",
    )
    source: Literal[
        "qwen_batch", "studio_batch", "studio_podcast", "studio_research", "studio_voice_design", "studio_voice_lab",
        "studio_creator",
    ] = "qwen_batch"


class QwenBatchResponse(BaseModel):
    """Queued batch identifier plus the history row created for every item."""

    batch_id: str
    batch_size: int
    generations: list[GenerationResponse]


class QwenBatchCancelRequest(BaseModel):
    """History rows belonging to a queued Qwen batch job."""

    generation_ids: list[str] = Field(..., min_length=1, max_length=500)


class VoiceboxServerFeatureSet(BaseModel):
    """Versioned feature flags consumed by the standalone Studio client."""

    single_generation: bool
    generation_cancel: bool
    profile_samples: bool
    runtime_metrics: bool
    tensor_batch: bool
    podcast_jobs: bool
    generation_exports: bool = False
    research_modes: list[Literal["upstream", "fast", "graph"]]
    sample_maintenance: bool
    research_output_flagging: bool
    true_audio_streaming: bool = False
    # The server can render designed profiles with a voice-design engine. Model
    # installation/residency is reported separately by /models/status.
    voice_design: bool = False
    # POST /profiles/from-generation promotes a take to a cloned voice.
    profile_from_generation: bool = False
    # Cloned profiles render with qwen_custom_voice: their reference audio
    # becomes the speaker vector and ``instruct`` directs delivery.
    expressive_clone: bool = False
    # Batch rows accept ``speaker`` voice recipes; /voices/space and
    # /voices/analysis exist (ADR-0007). Experimental capabilities.
    speaker_recipes: bool = False
    voice_analysis: bool = False
    # The experimental merged CustomVoice/VoiceDesign engine ``qwen_hybrid``
    # is registered (installation state: /models/status).
    hybrid_engine: bool = False
    expressive_frames: bool = False
    # POST /align: word-level forced alignment of a known text (MMS_FA).
    word_alignment: bool = False


class SpeakerSimilarityRequest(BaseModel):
    """Two voices to compare by speaker vector (automated estimate)."""

    a: SpeakerRecipeSource
    b: SpeakerRecipeSource


class VoiceboxServerCapabilities(BaseModel):
    """Stable read-only Studio negotiation document."""

    schema_version: Literal[1] = 1
    api_contract: Literal["voicebox-http/1"] = "voicebox-http/1"
    server_version: str
    features: VoiceboxServerFeatureSet


class PodcastExportRow(BaseModel):
    """One ordered, already-generated turn in a Studio podcast export."""

    generation_id: str
    speaker: str = Field(..., min_length=1, max_length=120)
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = Field(default="en", max_length=12)
    # Negative values deliberately start the next speaker before this turn
    # finishes. The Studio compositor applies a short cutoff fade to avoid a
    # click while retaining the interrupted-conversation effect.
    pause_ms: int = Field(default=350, ge=-5000, le=5000)
    source_order: int = Field(..., ge=1)


class PodcastMixSettings(BaseModel):
    """Deterministic transition settings for Studio podcast composition."""

    preset: Literal["off", "normal", "dynamic", "advanced"] = "normal"
    curve: Literal["equal_power", "linear", "s_curve"] = "equal_power"
    default_crossfade_ms: int = Field(default=70, ge=0, le=1000)
    short_line_chars: int = Field(default=70, ge=1, le=800)
    short_crossfade_ms: int = Field(default=180, ge=0, le=1000)
    long_line_chars: int = Field(default=260, ge=1, le=2000)
    long_crossfade_ms: int = Field(default=35, ge=0, le=1000)
    cutoff_fade_ms: int = Field(default=45, ge=2, le=500)


class PodcastExportRequest(BaseModel):
    """Compose a resumable Studio podcast from completed history rows."""

    job_id: str = Field(..., min_length=1, max_length=120)
    batch_id: Optional[str] = Field(default=None, max_length=120)
    title: str = Field(default="Voicebox Podcast", min_length=1, max_length=160)
    rows: list[PodcastExportRow] = Field(..., min_length=1, max_length=1000)
    mix: PodcastMixSettings = Field(default_factory=PodcastMixSettings)
    include_mp3: bool = False
    mp3_bitrate_kbps: Literal[128, 192, 256, 320] = 192


class PodcastJobRow(BaseModel):
    """One editable row in a durable Studio Podcast job."""

    generation_id: str
    source_order: int = Field(..., ge=1)
    speaker: str = Field(..., min_length=1, max_length=120)
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = Field(default="en", max_length=12)
    pause_ms: int = Field(default=350, ge=-5000, le=5000)
    profile_id: str
    previous_generation_ids: list[str] = Field(default_factory=list)


class PodcastJobUpsert(BaseModel):
    """Exact production settings saved immediately after a Podcast is queued."""

    schema_version: Literal[1] = 1
    job_id: str = Field(..., min_length=1, max_length=120)
    title: str = Field(default="Voicebox Podcast", min_length=1, max_length=160)
    batch_size: Literal[1, 2, 4, 6, 8] = 2
    mode: Literal["upstream", "graph"] = "upstream"
    mix: PodcastMixSettings = Field(default_factory=PodcastMixSettings)
    include_mp3: bool = False
    mp3_bitrate_kbps: Literal[128, 192, 256, 320] = 192
    rows: list[PodcastJobRow] = Field(..., min_length=1, max_length=1000)


class PodcastJobRename(BaseModel):
    """A user-facing title update for one durable Podcast job."""

    title: str = Field(..., min_length=1, max_length=160)


class PodcastJobRerenderRequest(BaseModel):
    """Editable production fields for a replacement take of one Podcast row."""

    profile_id: str
    speaker: str = Field(..., min_length=1, max_length=120)
    text: str = Field(..., min_length=1, max_length=5000)
    language: str = Field(default="en", max_length=12)
    pause_ms: int = Field(default=350, ge=-5000, le=5000)


class HistoryQuery(BaseModel):
    """Query model for generation history."""

    profile_id: Optional[str] = None
    search: Optional[str] = None
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class HistoryResponse(BaseModel):
    """Response model for history entry (includes profile name)."""

    id: str
    profile_id: str
    profile_name: str
    text: str
    language: str
    audio_path: Optional[str] = None
    duration: Optional[float] = None
    seed: Optional[int] = None
    instruct: Optional[str] = None
    engine: Optional[str] = "qwen"
    model_size: Optional[str] = None
    optimization_mode: Optional[str] = None
    optimization_selected: Optional[str] = None
    runtime_events: List[str] = Field(default_factory=list)
    performance: Optional[dict] = None
    conditioning: Optional[dict] = None
    batch_id: Optional[str] = None
    batch_index: Optional[int] = None
    source: str = "manual"
    status: str = "completed"
    error: Optional[str] = None
    is_favorited: bool = False
    created_at: datetime
    versions: Optional[List["GenerationVersionResponse"]] = None
    active_version_id: Optional[str] = None

    _strip_vector = field_validator("conditioning", mode="before")(staticmethod(_public_conditioning))

    class Config:
        from_attributes = True


class HistoryListResponse(BaseModel):
    """Response model for history list."""

    items: List[HistoryResponse]
    total: int


class TranscriptionRequest(BaseModel):
    """Request model for audio transcription."""

    language: Optional[str] = Field(None, pattern="^(en|zh|ja|ko|de|fr|ru|pt|es|it)$")
    model: Optional[str] = Field(None, pattern="^(base|small|medium|large|turbo)$")


class TranscriptionResponse(BaseModel):
    """Response model for transcription."""

    text: str
    duration: float


class AlignedWord(BaseModel):
    """One word of the given text; times are ``None`` when it has no letters the aligner can read."""

    text: str
    span: list[int]
    start: float | None = None
    end: float | None = None
    score: float | None = None
    reliable: bool = False


class AlignmentResponse(BaseModel):
    """Word-level forced alignment of a known text against its audio."""

    model: str
    duration: float
    words: list[AlignedWord]


class RefinementFlagsModel(BaseModel):
    """Boolean toggles that drive the refinement prompt builder."""

    smart_cleanup: bool = True
    self_correction: bool = True
    preserve_technical: bool = True


class CaptureResponse(BaseModel):
    """Response model for a capture."""

    id: str
    audio_path: str
    source: str
    language: Optional[str] = None
    duration_ms: Optional[int] = None
    transcript_raw: str
    transcript_refined: Optional[str] = None
    stt_model: Optional[str] = None
    llm_model: Optional[str] = None
    refinement_flags: Optional[RefinementFlagsModel] = None
    created_at: datetime

    class Config:
        from_attributes = True


class CaptureListResponse(BaseModel):
    """Response model for paginated capture list."""

    items: List[CaptureResponse]
    total: int


class CaptureCreateResponse(CaptureResponse):
    """
    Response model for ``POST /captures``.

    Adds ``auto_refine`` and ``allow_auto_paste`` — the server-side settings
    captured at the moment the capture was created. The client reads these to
    decide whether to chain a refinement request and whether to fire the
    synthetic-paste pipeline, so it doesn't need a synced local copy of the
    capture_settings table across sibling Tauri webviews.
    """

    auto_refine: bool
    allow_auto_paste: bool


class CaptureRefineRequest(BaseModel):
    """Request to refine a capture's transcript via the LLM."""

    flags: Optional[RefinementFlagsModel] = None
    model_size: Optional[str] = Field(default=None, pattern="^(0\\.6B|1\\.7B|4B)$")


class CaptureRetranscribeRequest(BaseModel):
    """Request to re-run STT on a capture's audio with a different model."""

    model: Optional[str] = Field(None, pattern="^(base|small|medium|large|turbo)$")
    language: Optional[str] = Field(None, pattern="^(en|zh|ja|ko|de|fr|ru|pt|es|it)$")


class CaptureSettingsResponse(BaseModel):
    """Server-persisted defaults for the capture / refine flow."""

    stt_model: str = Field(default="turbo", pattern="^(base|small|medium|large|turbo)$")
    language: str = Field(default="auto")
    auto_refine: bool = True
    llm_model: str = Field(default="0.6B", pattern="^(0\\.6B|1\\.7B|4B)$")
    smart_cleanup: bool = True
    self_correction: bool = True
    preserve_technical: bool = True
    allow_auto_paste: bool = True
    default_playback_voice_id: Optional[str] = None
    hotkey_enabled: bool = False
    chord_push_to_talk_keys: List[str] = Field(
        default_factory=default_push_to_talk_chord
    )
    chord_toggle_to_talk_keys: List[str] = Field(
        default_factory=default_toggle_to_talk_chord
    )

    class Config:
        from_attributes = True


class CaptureSettingsUpdate(BaseModel):
    """Partial update for capture settings — every field is optional."""

    stt_model: Optional[str] = Field(default=None, pattern="^(base|small|medium|large|turbo)$")
    language: Optional[str] = None
    auto_refine: Optional[bool] = None
    llm_model: Optional[str] = Field(default=None, pattern="^(0\\.6B|1\\.7B|4B)$")
    smart_cleanup: Optional[bool] = None
    self_correction: Optional[bool] = None
    preserve_technical: Optional[bool] = None
    allow_auto_paste: Optional[bool] = None
    default_playback_voice_id: Optional[str] = None
    hotkey_enabled: Optional[bool] = None
    chord_push_to_talk_keys: Optional[List[str]] = Field(default=None, min_length=1, max_length=6)
    chord_toggle_to_talk_keys: Optional[List[str]] = Field(default=None, min_length=1, max_length=6)


class GenerationSettingsResponse(BaseModel):
    """Server-persisted defaults for the generation flow."""

    max_chunk_chars: int = Field(default=800, ge=100, le=5000)
    crossfade_ms: int = Field(default=50, ge=0, le=500)
    normalize_audio: bool = True
    autoplay_on_generate: bool = True

    class Config:
        from_attributes = True


class GenerationSettingsUpdate(BaseModel):
    """Partial update for generation settings — every field is optional."""

    max_chunk_chars: Optional[int] = Field(default=None, ge=100, le=5000)
    crossfade_ms: Optional[int] = Field(default=None, ge=0, le=500)
    normalize_audio: Optional[bool] = None
    autoplay_on_generate: Optional[bool] = None


class MCPClientBindingResponse(BaseModel):
    """Per-MCP-client voice binding — what voice / engine the server should
    use when a given client_id calls voicebox.speak without args, plus an
    opt-in personality-rewrite default."""

    client_id: str
    label: Optional[str] = None
    profile_id: Optional[str] = None
    default_engine: Optional[str] = Field(
        None,
        pattern="^(qwen|qwen_custom_voice|qwen_voice_design|luxtts|chatterbox|chatterbox_turbo|tada|kokoro)$",
    )
    default_personality: bool = False
    last_seen_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class MCPClientBindingUpsert(BaseModel):
    """Create or update a binding. Matched by ``client_id``."""

    client_id: str = Field(..., min_length=1, max_length=64)
    label: Optional[str] = Field(None, max_length=128)
    profile_id: Optional[str] = None
    default_engine: Optional[str] = Field(
        None,
        pattern="^(qwen|qwen_custom_voice|qwen_voice_design|luxtts|chatterbox|chatterbox_turbo|tada|kokoro)$",
    )
    default_personality: bool = False


class MCPClientBindingListResponse(BaseModel):
    items: List[MCPClientBindingResponse]


class SpeakRequest(BaseModel):
    """Body for POST /speak — non-MCP REST surface that mirrors voicebox.speak."""

    text: str = Field(..., min_length=1, max_length=10000)
    profile: Optional[str] = Field(
        None,
        description="Voice profile name or id. Falls back to per-client binding, then default.",
    )
    engine: Optional[str] = Field(
        None,
        pattern="^(qwen|qwen_custom_voice|qwen_voice_design|luxtts|chatterbox|chatterbox_turbo|tada|kokoro)$",
    )
    personality: Optional[bool] = Field(
        None,
        description="When true and the profile has a personality prompt, the input text is rewritten in-character before TTS. When null, the per-client binding's default_personality flag decides.",
    )
    language: Optional[str] = Field(
        None,
        pattern="^(zh|en|ja|ko|de|fr|ru|pt|es|it|he|ar|da|el|fi|hi|ms|nl|no|pl|sv|sw|tr)$",
    )


class LLMGenerateRequest(BaseModel):
    """Request model for LLM text generation."""

    prompt: str = Field(..., min_length=1, max_length=50000)
    system: Optional[str] = Field(None, max_length=4000)
    model_size: Optional[str] = Field(default="0.6B", pattern="^(0\\.6B|1\\.7B|4B)$")
    max_tokens: int = Field(default=512, ge=1, le=4096)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    # Few-shot (user, assistant) pairs prepended as real chat turns.
    # Used by the refinement service to pin tricky rules (imperatives
    # staying imperatives, technical-term punctuation) that small models
    # lose when the examples live inline in the system prompt.
    examples: Optional[List[List[str]]] = Field(default=None, max_length=8)


class LLMGenerateResponse(BaseModel):
    """Response model for LLM text generation."""

    text: str
    model_size: str


# ── Profile personality endpoint ──────────────────────────────────────
# The sole standalone personality endpoint is ``/profiles/{id}/compose``,
# which produces a fresh in-character utterance the UI drops into the
# generate textarea. Rewrite is now reached via ``/generate`` with
# ``personality=true``.


class PersonalityTextResponse(BaseModel):
    """Response returned by the ``/profiles/{id}/compose`` endpoint."""

    text: str
    model_size: str


class ModelReadiness(BaseModel):
    """Per-model entry in the dictation readiness checklist.

    ``model_name`` is the canonical id used by ``POST /models/download`` so the
    frontend can wire a one-click "Download" button without a second lookup.
    ``size`` is the user's chosen variant (e.g. "turbo", "0.6B"); ``display_name``
    is what the checklist row should show ("Whisper Turbo").
    """

    ready: bool
    model_name: str
    display_name: str
    size: str
    size_mb: Optional[int] = None


class CaptureReadinessResponse(BaseModel):
    """Backend gates that must be green before the global hotkey will fire.

    The frontend combines this with its own TCC permission checks (input
    monitoring, accessibility) into the full dictation readiness checklist.
    Hotkey-enabled is the user's intent toggle and lives outside this struct.
    """

    stt: ModelReadiness
    llm: ModelReadiness


class HealthResponse(BaseModel):
    """Response model for health check."""

    status: str
    model_loaded: bool
    model_downloaded: Optional[bool] = None  # Whether model is cached/downloaded
    model_size: Optional[str] = None  # Current model size if loaded
    gpu_available: bool
    gpu_type: Optional[str] = None  # GPU type (CUDA, MPS, or None)
    vram_used_mb: Optional[float] = None
    backend_type: Optional[str] = None  # Backend type (mlx or pytorch)
    backend_variant: Optional[str] = None  # Binary variant (cpu, cuda, or rocm)
    supports_rocm: bool = False  # AMD GPU on Windows — the ROCm backend is applicable
    gpu_compatibility_warning: Optional[str] = None  # Warning if GPU arch unsupported


class RuntimeMetricsResponse(BaseModel):
    """Lightweight live metrics for local generation monitoring."""

    backend_variant: str
    model_loaded: bool
    model_size: Optional[str] = None
    device: Optional[str] = None
    model_device: Optional[str] = None
    process_id: Optional[int] = None
    torch_version: Optional[str] = None
    hip_version: Optional[str] = None
    gpu_utilization_percent: Optional[float] = None
    gpu_utilization_unavailable_reason: Optional[str] = None
    vram_allocated_mb: Optional[float] = None
    vram_reserved_mb: Optional[float] = None
    vram_total_mb: Optional[float] = None


class DirectoryCheck(BaseModel):
    """Health status for a single directory."""

    path: str
    exists: bool
    writable: bool
    error: Optional[str] = None


class FilesystemHealthResponse(BaseModel):
    """Response model for filesystem health check."""

    healthy: bool
    disk_free_mb: Optional[float] = None
    disk_total_mb: Optional[float] = None
    directories: List[DirectoryCheck]


class ModelStatus(BaseModel):
    """Response model for model status."""

    model_name: str
    display_name: str
    hf_repo_id: Optional[str] = None  # HuggingFace repository ID
    downloaded: bool
    downloading: bool = False  # True if download is in progress
    size_mb: Optional[float] = None
    loaded: bool = False


class ModelStatusListResponse(BaseModel):
    """Response model for model status list."""

    models: List[ModelStatus]


class ModelDownloadRequest(BaseModel):
    """Request model for triggering model download."""

    model_name: str


class ModelMigrateRequest(BaseModel):
    """Request model for migrating models to a new directory."""

    destination: str


class ActiveDownloadTask(BaseModel):
    """Response model for active download task."""

    model_name: str
    status: str
    started_at: datetime
    error: Optional[str] = None
    progress: Optional[float] = None  # 0-100 percentage
    current: Optional[int] = None  # bytes downloaded
    total: Optional[int] = None  # total bytes
    filename: Optional[str] = None  # current file being downloaded


class ActiveGenerationTask(BaseModel):
    """Response model for active generation task."""

    task_id: str
    profile_id: str
    text_preview: str
    started_at: datetime


class ActiveTasksResponse(BaseModel):
    """Response model for active tasks."""

    downloads: List[ActiveDownloadTask]
    generations: List[ActiveGenerationTask]


class AudioChannelCreate(BaseModel):
    """Request model for creating an audio channel."""

    name: str = Field(..., min_length=1, max_length=100)
    device_ids: List[str] = Field(default_factory=list)


class AudioChannelUpdate(BaseModel):
    """Request model for updating an audio channel."""

    name: Optional[str] = Field(None, min_length=1, max_length=100)
    device_ids: Optional[List[str]] = None


class AudioChannelResponse(BaseModel):
    """Response model for audio channel."""

    id: str
    name: str
    is_default: bool
    device_ids: List[str]
    created_at: datetime

    class Config:
        from_attributes = True


class ChannelVoiceAssignment(BaseModel):
    """Request model for assigning voices to a channel."""

    profile_ids: List[str]


class ProfileChannelAssignment(BaseModel):
    """Request model for assigning channels to a profile."""

    channel_ids: List[str]


class StoryCreate(BaseModel):
    """Request model for creating a story."""

    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)


class StoryResponse(BaseModel):
    """Response model for story (list view)."""

    id: str
    name: str
    description: Optional[str]
    created_at: datetime
    updated_at: datetime
    item_count: int = 0

    class Config:
        from_attributes = True


class StoryItemDetail(BaseModel):
    """Detail model for story item with generation info."""

    id: str
    story_id: str
    generation_id: str
    version_id: Optional[str] = None
    start_time_ms: int
    track: int = 0
    trim_start_ms: int = 0
    trim_end_ms: int = 0
    created_at: datetime
    # Generation details
    profile_id: str
    profile_name: str
    text: str
    language: str
    audio_path: str
    duration: float
    seed: Optional[int]
    instruct: Optional[str]
    engine: Optional[str] = None
    volume: float = 1.0
    generation_created_at: datetime
    # Versions available for this generation
    versions: Optional[List["GenerationVersionResponse"]] = None
    active_version_id: Optional[str] = None

    class Config:
        from_attributes = True


class StoryDetailResponse(BaseModel):
    """Response model for story with items."""

    id: str
    name: str
    description: Optional[str]
    created_at: datetime
    updated_at: datetime
    items: List[StoryItemDetail] = []

    class Config:
        from_attributes = True


class StoryItemCreate(BaseModel):
    """Request model for adding a generation to a story."""

    generation_id: str
    start_time_ms: Optional[int] = None  # If not provided, will be calculated automatically
    track: Optional[int] = 0  # Track number (0 = main track)


class StoryItemUpdateTime(BaseModel):
    """Request model for updating a story item's timecode."""

    generation_id: str
    start_time_ms: int = Field(..., ge=0)


class StoryItemBatchUpdate(BaseModel):
    """Request model for batch updating story item timecodes."""

    updates: List[StoryItemUpdateTime]


class StoryItemReorder(BaseModel):
    """Request model for reordering story items."""

    generation_ids: List[str] = Field(..., min_length=1)


class StoryItemMove(BaseModel):
    """Request model for moving a story item (position and/or track)."""

    start_time_ms: int = Field(..., ge=0)
    track: int = 0


class StoryItemTrim(BaseModel):
    """Request model for trimming a story item."""

    trim_start_ms: int = Field(..., ge=0)
    trim_end_ms: int = Field(..., ge=0)


class StoryItemSplit(BaseModel):
    """Request model for splitting a story item."""

    split_time_ms: int = Field(..., ge=0)  # Time within the clip to split at (relative to clip start)


class StoryItemVersionUpdate(BaseModel):
    """Request model for setting a story item's pinned version."""

    version_id: Optional[str] = None  # null = use generation default


class StoryItemVolumeUpdate(BaseModel):
    """Request model for adjusting a story item's playback volume.

    Linear gain. ``1.0`` is the original level, ``0.0`` is silent. Capped
    above 1.0 so a too-aggressive boost can't blow out the mix or clip
    the export.
    """

    volume: float = Field(..., ge=0.0, le=2.0)


class EffectConfig(BaseModel):
    """A single effect in an effects chain."""

    type: str
    enabled: bool = True
    params: dict = Field(default_factory=dict)


class EffectsChain(BaseModel):
    """An ordered list of effects to apply."""

    effects: List[EffectConfig] = Field(default_factory=list)


class EffectPresetCreate(BaseModel):
    """Request model for creating an effect preset."""

    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    effects_chain: List[EffectConfig]


class EffectPresetUpdate(BaseModel):
    """Request model for updating an effect preset."""

    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    effects_chain: Optional[List[EffectConfig]] = None


class EffectPresetResponse(BaseModel):
    """Response model for effect preset."""

    id: str
    name: str
    description: Optional[str] = None
    effects_chain: List[EffectConfig]
    is_builtin: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class GenerationVersionResponse(BaseModel):
    """Response model for a generation version."""

    id: str
    generation_id: str
    label: str
    audio_path: str
    effects_chain: Optional[List[EffectConfig]] = None
    source_version_id: Optional[str] = None
    is_default: bool
    created_at: datetime

    class Config:
        from_attributes = True


class ApplyEffectsRequest(BaseModel):
    """Request to apply effects to an existing generation."""

    effects_chain: List[EffectConfig]
    source_version_id: Optional[str] = Field(
        None, description="Version to use as source audio (defaults to clean/original)"
    )
    label: Optional[str] = Field(None, max_length=100, description="Label for this version (auto-generated if omitted)")
    set_as_default: bool = Field(default=True, description="Set this version as the default")


class ProfileEffectsUpdate(BaseModel):
    """Request to update the default effects chain on a profile."""

    effects_chain: Optional[List[EffectConfig]] = Field(None, description="Effects chain (null to remove)")


class AvailableEffectParam(BaseModel):
    """Description of a single effect parameter."""

    default: float
    min: float
    max: float
    step: float
    description: str


class AvailableEffect(BaseModel):
    """Description of an available effect type."""

    type: str
    label: str
    description: str
    params: dict  # param_name -> AvailableEffectParam


class AvailableEffectsResponse(BaseModel):
    """Response listing all available effect types."""

    effects: List[AvailableEffect]


# ─── Cloud (backup & sync) ──────────────────────────────────────────────


class CloudLoginStartResponse(BaseModel):
    """Returned when the desktop kicks off browser login. The backend has
    already opened the browser; the URL is included for fallback/debugging."""

    authorize_url: str


class CloudStatusResponse(BaseModel):
    """Current link between this device and a Voicebox Cloud account."""

    connected: bool
    device_name: Optional[str] = None
    account_user_id: Optional[str] = None
    key_prefix: Optional[str] = None
    connected_at: Optional[datetime] = None
    dashboard_url: str
