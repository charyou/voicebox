"""
PyTorch backend implementation for TTS and STT.
"""

import asyncio
import logging
import math
import os
import re
from typing import Any, ClassVar

import numpy as np
import torch

from ..utils.audio import load_audio
from ..utils.cache import (
    cache_voice_prompt,
    clear_memory_voice_prompt_cache,
    get_cache_key,
    get_cached_voice_prompt,
)
from . import LANGUAGE_CODE_TO_NAME, WHISPER_HF_REPOS
from .base import (
    combine_voice_prompts as _combine_voice_prompts,
    empty_device_cache,
    get_qwen_attention_implementation,
    get_torch_device,
    is_model_cached,
    manual_seed,
    model_load_progress,
)

logger = logging.getLogger(__name__)

_SEMANTIC_HEALTH_LANGUAGES = {"de", "en"}

# Runaway guard. Qwen checkpoints ship max_new_tokens=8192 (~11 min at 12.5 Hz);
# one runaway row then holds a whole tensor batch for many minutes. Bound the
# Talker by the longest row's text at a pace far below any observed speech
# (history p5: ~5-10 chars/s for Latin scripts) plus a fixed margin.
QWEN_FRAME_RATE_HZ = 12.5
QWEN_FRAME_CAP_MIN_CPS = 4.0
QWEN_FRAME_CAP_MIN_CPS_CJK = 1.5
QWEN_FRAME_CAP_MARGIN_SECONDS = 10.0
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def qwen_frame_budget(texts: list[str]) -> int | None:
    """Upper bound on generated acoustic frames for one (batched) request."""
    if os.environ.get("VOICEBOX_QWEN_FRAME_CAP", "1").strip().lower() in {"0", "false", "off", "no"}:
        return None
    seconds = 0.0
    for text in texts:
        cps = QWEN_FRAME_CAP_MIN_CPS_CJK if _CJK.search(text) else QWEN_FRAME_CAP_MIN_CPS
        seconds = max(seconds, len(text.strip()) / cps)
    return max(64, math.ceil((seconds + QWEN_FRAME_CAP_MARGIN_SECONDS) * QWEN_FRAME_RATE_HZ))
_SEMANTIC_SECONDS_PER_WORD = {"en": 0.416, "de": 0.425}


async def _to_thread_without_orphaning_gpu_work(function, /, *args):
    """Keep the serial inference slot until cancelled blocking work exits.

    Cancelling ``asyncio.to_thread`` does not stop its worker thread. Shielding
    the worker and awaiting it before re-raising prevents a cancelled request
    from releasing the queue slot while ROCm kernels are still being launched.
    """
    worker = asyncio.create_task(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(worker)
    except asyncio.CancelledError:
        await worker
        raise


def _qwen_semantic_health_reason(
    result: tuple[list[np.ndarray], int],
    texts: list[str],
    languages: list[str],
    metadata: str = "",
) -> str | None:
    """Reject catastrophic graph truncation/runaway before it reaches a user.

    This deliberately wide duration envelope is not a quality score. It catches
    clear truncation/runaway classes, but not N+4's two normal-duration semantic
    omissions; those still require audio/ASR qualification.
    """
    enabled = os.environ.get("VOICEBOX_QWEN_SEMANTIC_HEALTH_CHECK", "1").strip().lower()
    if enabled in {"0", "false", "no", "off"}:
        return None

    wavs, sample_rate = result
    if sample_rate <= 0 or len(wavs) != len(texts):
        return (
            "Semantic health fallback: invalid batch result "
            f"(audio={len(wavs)}, text={len(texts)}, sample_rate={sample_rate})."
        )

    try:
        minimum_ratio = float(os.environ.get("VOICEBOX_QWEN_SEMANTIC_MIN_RATIO", "0.5"))
        maximum_ratio = float(os.environ.get("VOICEBOX_QWEN_SEMANTIC_MAX_RATIO", "2.0"))
    except ValueError:
        minimum_ratio, maximum_ratio = 0.5, 2.0

    for index, (wav, text, language) in enumerate(zip(wavs, texts, languages, strict=True)):
        if language not in _SEMANTIC_HEALTH_LANGUAGES:
            continue
        word_count = len(re.findall(r"\b\w+\b", text, flags=re.UNICODE))
        if word_count < 4:
            continue
        samples = int(np.asarray(wav).size)
        actual_seconds = samples / sample_rate
        expected_seconds = _SEMANTIC_SECONDS_PER_WORD[language] * word_count
        ratio = actual_seconds / expected_seconds
        if not np.isfinite(ratio) or ratio < minimum_ratio or ratio > maximum_ratio:
            reason = (
                "Semantic health fallback: implausible graph duration "
                f"(row={index}, language={language}, words={word_count}, "
                f"actual={actual_seconds:.3f}s, expected={expected_seconds:.3f}s, "
                f"ratio={ratio:.3f}, allowed={minimum_ratio:.3f}-{maximum_ratio:.3f})."
            )
            return f"{reason} {metadata}".rstrip()
    return None


def _qwen_batch_prompt_items(voice_prompts: list[Any]) -> list[Any]:
    """Flatten one cached Qwen prompt item per requested batch row."""
    items: list[Any] = []
    for index, prompt in enumerate(voice_prompts):
        if isinstance(prompt, (list, tuple)):
            if len(prompt) != 1:
                raise ValueError(
                    "Batched Qwen synthesis requires exactly one prepared voice "
                    f"prompt item per row (row {index} has {len(prompt)})."
                )
            items.append(prompt[0])
        else:
            items.append(prompt)
    return items


def _get_qwen_torch_dtype(device: str) -> torch.dtype:
    """Resolve the opt-in Qwen inference dtype without changing shipped defaults."""
    requested = os.environ.get("VOICEBOX_QWEN_DTYPE", "auto").strip().lower()
    aliases = {
        "auto": torch.bfloat16,
        "bf16": torch.bfloat16,
        "bfloat16": torch.bfloat16,
        "fp16": torch.float16,
        "float16": torch.float16,
        "fp32": torch.float32,
        "float32": torch.float32,
    }
    selected = aliases.get(requested)
    if selected is None:
        logger.warning(
            "Unsupported VOICEBOX_QWEN_DTYPE=%r; falling back to the upstream BF16 default",
            requested,
        )
        selected = torch.bfloat16
    if device == "cpu" and selected is not torch.float32:
        logger.info(
            "Qwen dtype %s is not enabled for the CPU backend; falling back to float32",
            selected,
        )
        return torch.float32
    return selected


class PyTorchTTSBackend:
    """PyTorch-based TTS backend using Qwen3-TTS.

    Subclasses for other Qwen3-TTS checkpoints that share the Talker +
    CodePredictor architecture (for example VoiceDesign) override the class
    attributes and the ``_synthesize``/``_synthesize_batch`` hooks. They then
    inherit loading, dtype/attention selection, CodePredictor modes with their
    eager fallback, semantic health checks, telemetry and tensor batching.
    """

    MODEL_REPOS: ClassVar[dict[str, str]] = {
        "1.7B": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        "0.6B": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
    }
    MODEL_NAME_PREFIX = "qwen-tts"
    # Only the reference-cloning checkpoint owns entries in the global
    # prepared-voice cache; other checkpoints must not clear it on unload.
    OWNS_VOICE_PROMPT_CACHE = True

    def __init__(self, model_size: str = "1.7B"):
        self.model = None
        self.model_size = model_size
        self.device = self._get_device()
        self._current_model_size = None
        self.attention_implementation: str | None = None
        self.code_predictor_implementation: str = "upstream"
        self.code_predictor_status: dict | None = None
        self._voice_prompt_reference_hashes: dict[int, str] = {}
        self._serving_runtime_logged = False
        self.frame_cap_hits = 0
        self._frame_budget: int | None = None

    def _get_device(self) -> str:
        """Get the best available device."""
        return get_torch_device(allow_xpu=True, allow_directml=True)

    def is_loaded(self) -> bool:
        """Check if model is loaded."""
        return self.model is not None

    def _get_model_path(self, model_size: str) -> str:
        """
        Get the HuggingFace Hub model ID.

        Args:
            model_size: Model size (1.7B or 0.6B)

        Returns:
            HuggingFace Hub model ID
        """
        if model_size not in self.MODEL_REPOS:
            raise ValueError(f"Unknown model size: {model_size}")

        return self.MODEL_REPOS[model_size]

    def _is_model_cached(self, model_size: str) -> bool:
        return is_model_cached(self._get_model_path(model_size))

    async def load_model_async(self, model_size: str | None = None):
        """
        Lazy load the TTS model with automatic downloading from HuggingFace Hub.

        Args:
            model_size: Model size to load (1.7B or 0.6B)
        """
        if model_size is None:
            model_size = self.model_size

        # If already loaded with correct size, return
        if self.model is not None and self._current_model_size == model_size:
            return

        # Unload existing model if different size requested
        if self.model is not None and self._current_model_size != model_size:
            self.unload_model()

        # Run blocking load in thread pool
        await _to_thread_without_orphaning_gpu_work(self._load_model_sync, model_size)

    # Alias for compatibility
    load_model = load_model_async

    def _load_model_sync(self, model_size: str):
        """Synchronous model loading."""
        model_name = f"{self.MODEL_NAME_PREFIX}-{model_size}"
        is_cached = self._is_model_cached(model_size)

        with model_load_progress(model_name, is_cached):
            from qwen_tts import Qwen3TTSModel

            model_path = self._get_model_path(model_size)
            logger.info("Loading TTS model %s on %s...", model_name, self.device)

            # Route both HF Hub and Transformers through a single cache root.
            # On Windows local setups, model assets can otherwise split between
            # .hf-cache/hub and .hf-cache/transformers, causing speech_tokenizer
            # and preprocessor_config.json to fail to resolve during load.
            from huggingface_hub import constants as hf_constants

            tts_cache_dir = hf_constants.HF_HUB_CACHE
            attention_implementation = get_qwen_attention_implementation(self.device)

            if self.device == "cpu":
                load_kwargs = {
                    "cache_dir": tts_cache_dir,
                    "torch_dtype": _get_qwen_torch_dtype(self.device),
                    "low_cpu_mem_usage": False,
                }
            else:
                load_kwargs = {
                    "cache_dir": tts_cache_dir,
                    "device_map": self.device,
                    "torch_dtype": _get_qwen_torch_dtype(self.device),
                }
            if attention_implementation is not None:
                load_kwargs["attn_implementation"] = attention_implementation

            self.model = Qwen3TTSModel.from_pretrained(model_path, **load_kwargs)

        from .qwen_optimizations import configure_qwen_code_predictor

        code_predictor_status = configure_qwen_code_predictor(
            self.model,
            os.environ.get("VOICEBOX_QWEN_CODE_PREDICTOR", "upstream"),
        )
        self._current_model_size = model_size
        self.model_size = model_size
        self.attention_implementation = attention_implementation or "upstream-default"
        self.code_predictor_implementation = code_predictor_status.selected
        self.code_predictor_status = code_predictor_status.as_dict()
        logger.info(
            "TTS model %s loaded successfully (device=%s, dtype=%s, attention=%s, code_predictor=%s, reason=%s)",
            f"{self.MODEL_NAME_PREFIX}-{model_size}",
            self.device,
            load_kwargs["torch_dtype"],
            self.attention_implementation,
            self.code_predictor_implementation,
            code_predictor_status.reason,
        )

    def unload_model(self):
        """Unload the model to free memory."""
        if self.model is not None:
            del self.model
            self.model = None
            self._current_model_size = None
            self.attention_implementation = None
            self.code_predictor_implementation = "upstream"
            self.code_predictor_status = None
            self._voice_prompt_reference_hashes.clear()
            self._serving_runtime_logged = False
            if self.OWNS_VOICE_PROMPT_CACHE:
                clear_memory_voice_prompt_cache()

            empty_device_cache(self.device)

            logger.info("TTS model unloaded")

    async def create_voice_prompt(
        self,
        audio_path: str,
        reference_text: str,
        use_cache: bool = True,
    ) -> tuple[Any, bool]:
        """
        Create voice prompt from reference audio.

        Args:
            audio_path: Path to reference audio file
            reference_text: Transcript of reference audio
            use_cache: Whether to use cached prompt if available

        Returns:
            Tuple of (voice_prompt_dict, was_cached)
        """
        await self.load_model_async(None)

        # Check cache if enabled
        if use_cache:
            cache_key = get_cache_key(audio_path, reference_text)
            cached_prompt = get_cached_voice_prompt(cache_key)
            if cached_prompt is not None:
                self._voice_prompt_reference_hashes[id(cached_prompt)] = cache_key
                if isinstance(cached_prompt, torch.Tensor):
                    # Legacy cache format - convert to dict
                    # This shouldn't happen in practice, but handle it
                    return {"prompt": cached_prompt}, True
                # qwen-tts 0.1.1 returns list[VoiceClonePromptItem]. Keep the
                # object unchanged: generate_voice_clone accepts that form and
                # uses its reference text for full-ICL tokenization.
                return cached_prompt, True

        def _create_prompt_sync():
            """Run synchronous voice prompt creation in thread pool."""
            # Inference runs with the process's default HF_HUB_OFFLINE
            # state. Forcing offline here (issue #462) regressed online
            # users whose libraries issue legitimate metadata lookups
            # during voice-prompt creation.
            return self.model.create_voice_clone_prompt(
                ref_audio=str(audio_path),
                ref_text=reference_text,
                x_vector_only_mode=False,
            )

        # Run blocking operation in thread pool
        voice_prompt_items = await _to_thread_without_orphaning_gpu_work(_create_prompt_sync)

        # Cache if enabled
        if use_cache:
            cache_key = get_cache_key(audio_path, reference_text)
            cache_voice_prompt(cache_key, voice_prompt_items)
            self._voice_prompt_reference_hashes[id(voice_prompt_items)] = cache_key

        return voice_prompt_items, False

    async def combine_voice_prompts(
        self,
        audio_paths: list[str],
        reference_texts: list[str],
    ) -> tuple[np.ndarray, str]:
        return await _combine_voice_prompts(audio_paths, reference_texts)

    async def generate(
        self,
        text: str,
        voice_prompt: dict,
        language: str = "en",
        seed: int | None = None,
        instruct: str | None = None,
    ) -> tuple[np.ndarray, int]:
        """
        Generate audio from text using voice prompt.

        Args:
            text: Text to synthesize
            voice_prompt: Voice prompt dictionary from create_voice_prompt
            language: Language code (en or zh)
            seed: Random seed for reproducibility
            instruct: Natural language instruction for speech delivery control

        Returns:
            Tuple of (audio_array, sample_rate)
        """
        # Load model
        await self.load_model_async(None)

        self._log_serving_runtime()

        def _generate_sync():
            """Run synchronous generation in thread pool."""
            # Set seed if provided
            if seed is not None:
                manual_seed(seed, self.device)

            captured_frames = {"value": None}

            def _generate_request():
                # See _create_prompt_sync comment — inference runs with the
                # process's default HF_HUB_OFFLINE state (issue #462).
                internal = getattr(self.model, "model", None)
                original_generate = getattr(internal, "generate", None)
                if original_generate is not None:
                    def measured_generate(*args, **kwargs):
                        result = original_generate(*args, **kwargs)
                        try:
                            codes = result[0]
                            captured_frames["value"] = int(
                                sum(item.shape[0] for item in codes)
                            )
                            self._note_frame_cap(max(item.shape[0] for item in codes))
                        except (IndexError, TypeError, AttributeError, ValueError):
                            captured_frames["value"] = None
                        return result

                    internal.generate = measured_generate
                self._frame_budget = qwen_frame_budget([text])
                try:
                    return self._synthesize(
                        text,
                        voice_prompt,
                        LANGUAGE_CODE_TO_NAME.get(language, "auto"),
                        instruct,
                    )
                finally:
                    if original_generate is not None:
                        internal.generate = original_generate

            from .qwen_optimizations import (
                execute_with_qwen_code_predictor_fallback,
            )

            def validate_result(result: tuple[list[np.ndarray], int]) -> str | None:
                reference_hash = getattr(self, "_voice_prompt_reference_hashes", {}).get(
                    id(voice_prompt),
                    "unavailable",
                )
                return _qwen_semantic_health_reason(
                    result,
                    [text],
                    [language],
                    metadata=(
                        f"mode={self.code_predictor_implementation}, seed={seed}, "
                        f"text_chars={len(text)}, reference_hash={reference_hash}."
                    ),
                )

            validator = None
            if getattr(self, "code_predictor_implementation", "upstream") in {
                "graph",
                "full-graph",
            }:
                validator = validate_result

            wavs, sample_rate = execute_with_qwen_code_predictor_fallback(
                self.model,
                self.device,
                _generate_request,
                result_validator=validator,
            )
            frames = captured_frames["value"]
            if frames is not None:
                current = getattr(self, "request_acoustic_frames", 0)
                self.request_acoustic_frames = int(current) + frames
            return wavs[0], sample_rate

        # Run blocking inference in thread pool to avoid blocking event loop
        audio, sample_rate = await _to_thread_without_orphaning_gpu_work(_generate_sync)

        return audio, sample_rate

    async def generate_batch(
        self,
        texts: list[str],
        voice_prompts: list[Any],
        languages: list[str] | None = None,
        seed: int | None = None,
        instructs: list[str | None] | None = None,
    ) -> tuple[list[np.ndarray], int]:
        """Generate a bounded Qwen batch, including mixed prepared voices.

        ``instructs`` is per row; checkpoints that ignore instructions (Base)
        do not forward it.
        """
        if not texts:
            raise ValueError("Batched Qwen synthesis requires at least one text.")
        if len(texts) != len(voice_prompts):
            raise ValueError("Batched Qwen text and voice-prompt counts must match.")
        if languages is None:
            languages = ["en"] * len(texts)
        if len(texts) != len(languages):
            raise ValueError("Batched Qwen text and language counts must match.")

        await self.load_model_async(None)
        self._log_serving_runtime()
        prompt_items = _qwen_batch_prompt_items(voice_prompts)
        language_names = [LANGUAGE_CODE_TO_NAME.get(value, "auto") for value in languages]
        row_instructs = list(instructs) if instructs is not None else [None] * len(texts)
        if len(row_instructs) != len(texts):
            raise ValueError("Batched Qwen text and instruct counts must match.")

        def _generate_sync() -> tuple[list[np.ndarray], int]:
            if seed is not None:
                manual_seed(seed, self.device)

            captured_frames = {"value": None}

            def _generate_request() -> tuple[list[np.ndarray], int]:
                internal = getattr(self.model, "model", None)
                original_generate = getattr(internal, "generate", None)
                if original_generate is not None:
                    def measured_generate(*args, **kwargs):
                        result = original_generate(*args, **kwargs)
                        try:
                            codes = result[0]
                            # Checkpoint hooks may split one batch into several
                            # model calls (dialect rows, identity anchors): sum them.
                            captured_frames["value"] = (captured_frames["value"] or 0) + int(
                                sum(item.shape[0] for item in codes)
                            )
                            self._note_frame_cap(max(item.shape[0] for item in codes))
                        except (IndexError, TypeError, AttributeError, ValueError):
                            captured_frames["value"] = None
                        return result

                    internal.generate = measured_generate
                self._frame_budget = qwen_frame_budget(texts)
                try:
                    return self._synthesize_batch(texts, prompt_items, language_names, row_instructs)
                finally:
                    if original_generate is not None:
                        internal.generate = original_generate

            from .qwen_optimizations import execute_with_qwen_code_predictor_fallback

            def validate_result(result: tuple[list[np.ndarray], int]) -> str | None:
                hashes = [
                    getattr(self, "_voice_prompt_reference_hashes", {}).get(
                        id(prompt),
                        "unavailable",
                    )
                    for prompt in voice_prompts
                ]
                return _qwen_semantic_health_reason(
                    result,
                    texts,
                    languages,
                    metadata=(
                        f"mode={self.code_predictor_implementation}, seed={seed}, "
                        f"text_chars={[len(text) for text in texts]}, reference_hashes={hashes}."
                    ),
                )

            validator = None
            if getattr(self, "code_predictor_implementation", "upstream") in {
                "graph",
                "full-graph",
            }:
                validator = validate_result
            wavs, sample_rate = execute_with_qwen_code_predictor_fallback(
                self.model,
                self.device,
                _generate_request,
                result_validator=validator,
            )
            frames = captured_frames["value"]
            if frames is not None:
                current = getattr(self, "request_acoustic_frames", 0)
                self.request_acoustic_frames = int(current) + frames
            return wavs, sample_rate

        return await _to_thread_without_orphaning_gpu_work(_generate_sync)

    def _generation_kwargs(self) -> dict[str, Any]:
        """Per-request generate kwargs shared by every checkpoint hook."""
        budget = getattr(self, "_frame_budget", None)
        return {"max_new_tokens": budget} if budget else {}

    def _note_frame_cap(self, longest_row_frames: int) -> None:
        budget = getattr(self, "_frame_budget", None)
        if budget and longest_row_frames >= budget:
            self.frame_cap_hits = int(getattr(self, "frame_cap_hits", 0)) + 1
            logger.warning(
                "Qwen runaway guard: a row reached the %d-frame cap (%.0f s); output is truncated",
                budget,
                budget / QWEN_FRAME_RATE_HZ,
            )

    def _synthesize(self, text: str, voice_prompt: Any, language_name: str, instruct: str | None):
        """One checkpoint-specific qwen-tts call (Base: reference cloning)."""
        return self.model.generate_voice_clone(
            text=text,
            voice_clone_prompt=voice_prompt,
            language=language_name,
            instruct=instruct,
            **self._generation_kwargs(),
        )

    def _synthesize_batch(
        self,
        texts: list[str],
        prompt_items: list[Any],
        language_names: list[str],
        instructs: list[str | None],
    ):
        """One checkpoint-specific batched qwen-tts call (Base ignores instruct)."""
        return self.model.generate_voice_clone(
            text=texts,
            voice_clone_prompt=prompt_items,
            language=language_names,
            **self._generation_kwargs(),
        )

    def _log_serving_runtime(self) -> None:
        """Record actual serving placement once per resident model."""
        if getattr(self, "_serving_runtime_logged", False):
            return
        wrapper = getattr(self, "model", None)
        parameter_root = getattr(wrapper, "model", wrapper)
        try:
            model_device = str(next(parameter_root.parameters()).device)
        except (AttributeError, StopIteration, TypeError):
            model_device = "unavailable"
        memory_allocated = None
        device_name = None
        if torch.cuda.is_available():
            memory_allocated = int(torch.cuda.memory_allocated())
            device_name = torch.cuda.get_device_name(0)
        logger.info(
            "Qwen serving runtime: pid=%d model_device=%s configured_device=%s "
            "memory_allocated_bytes=%s hip=%s torch=%s gpu=%s",
            os.getpid(),
            model_device,
            self.device,
            memory_allocated,
            getattr(torch.version, "hip", None),
            torch.__version__,
            device_name,
        )
        self._serving_runtime_logged = True


class PyTorchSTTBackend:
    """PyTorch-based STT backend using Whisper."""

    def __init__(self, model_size: str = "base"):
        self.model = None
        self.processor = None
        self.model_size = model_size
        self.device = self._get_device()

    def _get_device(self) -> str:
        """Get the best available device."""
        return get_torch_device(allow_xpu=True, allow_directml=True)

    def is_loaded(self) -> bool:
        """Check if model is loaded."""
        return self.model is not None

    def _is_model_cached(self, model_size: str) -> bool:
        hf_repo = WHISPER_HF_REPOS.get(model_size, f"openai/whisper-{model_size}")
        return is_model_cached(hf_repo)

    async def load_model_async(self, model_size: str | None = None):
        """
        Lazy load the Whisper model.

        Args:
            model_size: Model size (tiny, base, small, medium, large)
        """
        if model_size is None:
            model_size = self.model_size

        if self.model is not None and self.model_size == model_size:
            return

        await asyncio.to_thread(self._load_model_sync, model_size)

    # Alias for compatibility
    load_model = load_model_async

    def _load_model_sync(self, model_size: str):
        """Synchronous model loading."""
        progress_model_name = f"whisper-{model_size}"
        is_cached = self._is_model_cached(model_size)

        with model_load_progress(progress_model_name, is_cached):
            from transformers import WhisperForConditionalGeneration, WhisperProcessor

            model_name = WHISPER_HF_REPOS.get(model_size, f"openai/whisper-{model_size}")
            logger.info("Loading Whisper model %s on %s...", model_size, self.device)

            self.processor = WhisperProcessor.from_pretrained(model_name)
            self.model = WhisperForConditionalGeneration.from_pretrained(model_name)

        self.model.to(self.device)
        self.model_size = model_size
        logger.info("Whisper model %s loaded successfully", model_size)

    def unload_model(self):
        """Unload the model to free memory."""
        if self.model is not None:
            del self.model
            del self.processor
            self.model = None
            self.processor = None

            empty_device_cache(self.device)

            logger.info("Whisper model unloaded")

    async def transcribe(
        self,
        audio_path: str,
        language: str | None = None,
        model_size: str | None = None,
    ) -> str:
        """
        Transcribe audio to text.

        Args:
            audio_path: Path to audio file
            language: Optional language hint
            model_size: Optional model size override

        Returns:
            Transcribed text
        """
        await self.load_model_async(model_size)

        def _transcribe_sync():
            """Run synchronous transcription in thread pool."""
            # Load audio
            audio, _sr = load_audio(audio_path, sample_rate=16000)

            # Inference runs with the process's default HF_HUB_OFFLINE
            # state — forcing offline here (issue #462) broke online users
            # whose `get_decoder_prompt_ids` / tokenizer calls issue
            # legitimate metadata lookups.
            # Process audio
            inputs = self.processor(
                audio,
                sampling_rate=16000,
                return_tensors="pt",
            )
            inputs = inputs.to(self.device)

            # Generate transcription
            # If language is provided, force it; otherwise let Whisper auto-detect
            generate_kwargs = {}
            if language:
                forced_decoder_ids = self.processor.get_decoder_prompt_ids(
                    language=language,
                    task="transcribe",
                )
                generate_kwargs["forced_decoder_ids"] = forced_decoder_ids

            with torch.no_grad():
                predicted_ids = self.model.generate(
                    inputs["input_features"],
                    **generate_kwargs,
                )

            # Decode
            transcription = self.processor.batch_decode(
                predicted_ids,
                skip_special_tokens=True,
            )[0]

            return transcription.strip()

        # Run blocking transcription in thread pool
        return await asyncio.to_thread(_transcribe_sync)
