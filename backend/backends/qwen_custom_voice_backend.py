"""
Qwen3-TTS CustomVoice on the shared optimized Qwen core.

CustomVoice is the instruction-following Qwen3-TTS checkpoint: ``instruct``
steers emotion, pace and style ("Speak in a sad, quiet voice …"). Upstream it
only speaks with nine built-in speakers. The Talker, however, conditions on one
speaker *vector* in the codec prefill; the built-in speakers are rows of the
codec embedding table and the Base checkpoint's ECAPA speaker encoder produces
vectors in a compatible space. Voicebox therefore renders two voice kinds:

* ``preset`` profiles  -> the native speaker (upstream ``generate_custom_voice``,
  including the Chinese dialect tags for Dylan/Eric);
* ``cloned`` profiles  -> the profile's reference audio is embedded with the
  standalone Base speaker encoder (``qwen_speaker.QwenSpeakerEncoder``; no full
  Base model is loaded) and injected as the speaker vector. This is the
  "expressive clone" delivery path: the same saved identity gets CustomVoice's
  instruction control. Base ICL remains the reference-faithful default.

Runtime: subclass of :class:`PyTorchTTSBackend` (ADR-0003), so CustomVoice
inherits BF16/SDPA selection, the CodePredictor modes with eager fallback and
semantic health check, frame telemetry, cancellation-safe GPU work and padded
tensor batching. Only the synthesis hooks and voice preparation differ.
Batches may mix native and cloned rows: native rows become their table vector
unless a dialect tag applies, in which case the batch is split.

Languages: zh, en, ja, ko, de, fr, ru, pt, es, it. Instruction control is
published for 1.7B only; 0.6B ignores ``instruct``.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import torch

from .pytorch_backend import PyTorchTTSBackend, _to_thread_without_orphaning_gpu_work

logger = logging.getLogger(__name__)

QWEN_CUSTOM_VOICES = [
    ("Vivian", "Vivian", "female", "zh", "Bright, slightly edgy young female voice"),
    ("Serena", "Serena", "female", "zh", "Warm, gentle young female voice"),
    ("Uncle_Fu", "Uncle Fu", "male", "zh", "Seasoned male voice with a low, mellow timbre"),
    ("Dylan", "Dylan", "male", "zh", "Youthful Beijing male voice with a clear, natural timbre"),
    ("Eric", "Eric", "male", "zh", "Lively Chengdu male voice with a slightly husky brightness"),
    ("Ryan", "Ryan", "male", "en", "Dynamic male voice with strong rhythmic drive"),
    ("Aiden", "Aiden", "male", "en", "Sunny American male voice with a clear midrange"),
    ("Ono_Anna", "Ono Anna", "female", "ja", "Playful Japanese female voice with a light, nimble timbre"),
    ("Sohee", "Sohee", "female", "ko", "Warm Korean female voice with rich emotion"),
]

QWEN_CV_DEFAULT_SPEAKER = "Ryan"

QWEN_CV_HF_REPOS = {
    "1.7B": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "0.6B": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
}
# The speaker encoder must come from the Base checkpoint of the same size:
# its output dimension equals that size's Talker hidden size.
QWEN_BASE_HF_REPOS = {
    "1.7B": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    "0.6B": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
}

SPEAKER_EMBEDDING_CACHE_ENTRIES = 64
EXPRESSIVE_CLONE_PROMPT_KIND = "speaker_embedding"


def is_speaker_embedding_prompt(voice_prompt: Any) -> bool:
    return isinstance(voice_prompt, dict) and voice_prompt.get("voice_type") == EXPRESSIVE_CLONE_PROMPT_KIND


EXPRESSION_KEY = "expression"  # a qwen_expression.RowExpression attached to a row's prompt (experimental, ADR-0010)


def row_expression(voice_prompt: Any) -> Any:
    return voice_prompt.get(EXPRESSION_KEY) if isinstance(voice_prompt, dict) else None


def _preset_speaker(voice_prompt: Any) -> str:
    if isinstance(voice_prompt, dict):
        return str(voice_prompt.get("preset_voice_id") or QWEN_CV_DEFAULT_SPEAKER)
    return QWEN_CV_DEFAULT_SPEAKER


class QwenCustomVoiceBackend(PyTorchTTSBackend):
    """Qwen3-TTS CustomVoice: native speakers and expressive clones."""

    MODEL_REPOS = QWEN_CV_HF_REPOS
    MODEL_NAME_PREFIX = "qwen-custom-voice"
    OWNS_VOICE_PROMPT_CACHE = False

    def __init__(self, model_size: str = "1.7B"):
        super().__init__(model_size=model_size)
        self.request_acoustic_frames = 0
        self._embedding_cache: OrderedDict[str, torch.Tensor] = OrderedDict()
        self._embedding_lock = threading.Lock()

    async def load_model_async(self, model_size: str | None = None):
        if model_size in (None, "default"):
            model_size = self.model_size or "1.7B"
        await super().load_model_async(model_size)

    load_model = load_model_async

    def unload_model(self):
        super().unload_model()
        # Embeddings are tiny and checkpoint-keyed; keep them across reloads.

    # ── voice preparation ──────────────────────────────────────────────

    def _speaker_encoder_device(self) -> str:
        return "cuda" if torch.cuda.is_available() and self.device == "cuda" else "cpu"

    def _base_checkpoint_dir(self, model_size: str) -> Path:
        from .qwen_speaker import resolve_checkpoint_dir

        repo = QWEN_BASE_HF_REPOS.get(model_size)
        directory = resolve_checkpoint_dir(repo) if repo else None
        if directory is None:
            raise ValueError(
                f"Expressive cloned voices need the Qwen Base {model_size} model's speaker encoder. "
                f"Download 'qwen-tts-{model_size}' once, then retry."
            )
        return directory

    def _embedding_key(self, audio_path: str, model_size: str) -> str:
        path = Path(audio_path).resolve()
        stat = path.stat()
        digest = hashlib.sha256()
        digest.update(str(path).encode())
        digest.update(f"{stat.st_size}:{stat.st_mtime_ns}:{model_size}".encode())
        return digest.hexdigest()

    def compute_speaker_embedding(self, audio_path: str, model_size: str | None = None) -> tuple[torch.Tensor, bool]:
        """Embed reference audio with the Base speaker encoder (cached)."""
        from .qwen_speaker import get_speaker_encoder

        size = model_size or self._current_model_size or self.model_size or "1.7B"
        key = self._embedding_key(audio_path, size)
        with self._embedding_lock:
            cached = self._embedding_cache.get(key)
            if cached is not None:
                self._embedding_cache.move_to_end(key)
                return cached, True
        encoder = get_speaker_encoder(self._base_checkpoint_dir(size), device=self._speaker_encoder_device())
        vector = encoder.embed(audio_path)
        with self._embedding_lock:
            self._embedding_cache[key] = vector
            while len(self._embedding_cache) > SPEAKER_EMBEDDING_CACHE_ENTRIES:
                self._embedding_cache.popitem(last=False)
        return vector, False

    async def create_voice_prompt(
        self,
        audio_path: str,
        reference_text: str,
        use_cache: bool = True,
    ) -> tuple[dict, bool]:
        """Prepare a cloned profile for CustomVoice: one speaker vector.

        The reference transcript is not needed (x-vector conditioning). Multi-
        sample profiles arrive here as one combined clip.
        """
        if not use_cache:
            with self._embedding_lock:
                self._embedding_cache.pop(self._embedding_key(audio_path, self.model_size or "1.7B"), None)
        vector, cached = await _to_thread_without_orphaning_gpu_work(
            self.compute_speaker_embedding, str(audio_path), None
        )
        return {
            "voice_type": EXPRESSIVE_CLONE_PROMPT_KIND,
            "speaker_embedding": vector,
            "embedding_source": "qwen3-tts-base-speaker-encoder",
        }, cached

    # ── synthesis hooks ────────────────────────────────────────────────

    def _row_vector(self, prompt: Any) -> torch.Tensor:
        from .qwen_speaker import native_speaker_embedding

        if is_speaker_embedding_prompt(prompt):
            return prompt["speaker_embedding"]
        return native_speaker_embedding(self.model, _preset_speaker(prompt))

    def _uses_dialect_tag(self, prompt: Any, language_name: str) -> bool:
        if is_speaker_embedding_prompt(prompt):
            return False
        dialects = getattr(self.model.model.config.talker_config, "spk_is_dialect", {}) or {}
        return bool(dialects.get(_preset_speaker(prompt).lower())) and language_name.lower() in {"chinese", "auto"}

    def _synthesize(self, text: str, voice_prompt: Any, language_name: str, instruct: str | None):
        return self._synthesize_batch([text], [voice_prompt], [language_name], [instruct])

    def _synthesize_batch(
        self,
        texts: list[str],
        prompt_items: list[Any],
        language_names: list[str],
        instructs: list[str | None],
    ):
        from .qwen_speaker import generate_with_speaker_embeddings

        rows = list(range(len(texts)))
        expressions = [row_expression(p) for p in prompt_items]
        capture = bool(getattr(self, "capture_codes", False))
        self.captured_codes = None
        special = capture or any(e is not None for e in expressions)
        if not special and not any(is_speaker_embedding_prompt(p) for p in prompt_items):
            # Pure native batch: the upstream call (keeps dialect handling).
            return self.model.generate_custom_voice(
                text=texts,
                speaker=[_preset_speaker(p) for p in prompt_items],
                language=language_names,
                instruct=[i or "" for i in instructs],
                **self._generation_kwargs(),
            )
        # Rows with forced frames or kept codes always take the vector path (a dialect tag is a preset-only detail).
        dialect_rows = [] if special else [i for i in rows if self._uses_dialect_tag(prompt_items[i], language_names[i])]
        vector_rows = [i for i in rows if i not in dialect_rows]
        outputs: dict[int, Any] = {}
        sample_rate = None
        if vector_rows:
            wavs, sample_rate = generate_with_speaker_embeddings(
                self.model,
                [texts[i] for i in vector_rows],
                [self._row_vector(prompt_items[i]) for i in vector_rows],
                [language_names[i] for i in vector_rows],
                [instructs[i] for i in vector_rows],
                expressions=[expressions[i] for i in vector_rows] if special else None,
                codes_out=(sink := []) if special else None,
                **self._generation_kwargs(),
            )
            outputs.update(zip(vector_rows, wavs, strict=True))
            if special:
                self.captured_codes = dict(zip(vector_rows, sink, strict=True))
        if dialect_rows:
            wavs, sample_rate = self.model.generate_custom_voice(
                text=[texts[i] for i in dialect_rows],
                speaker=[_preset_speaker(prompt_items[i]) for i in dialect_rows],
                language=[language_names[i] for i in dialect_rows],
                instruct=[instructs[i] or "" for i in dialect_rows],
                **self._generation_kwargs(),
            )
            outputs.update(zip(dialect_rows, wavs, strict=True))
        return [outputs[i] for i in rows], sample_rate


__all__ = [
    "EXPRESSIVE_CLONE_PROMPT_KIND",
    "QWEN_BASE_HF_REPOS",
    "QWEN_CUSTOM_VOICES",
    "QWEN_CV_DEFAULT_SPEAKER",
    "QWEN_CV_HF_REPOS",
    "QwenCustomVoiceBackend",
    "is_speaker_embedding_prompt",
]
