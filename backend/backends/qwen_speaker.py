"""Qwen3-TTS speaker embeddings: extraction, native rows, blending, synthesis.

Qwen3-TTS 12 Hz conditions its Talker on one speaker vector inserted into the
codec prefill (after the think/language tags, before ``codec_pad``/``codec_bos``):

* Base computes it from reference audio with an ECAPA-TDNN speaker encoder
  (``ref_spk_embedding``, 2,048 dims for 1.7B).
* CustomVoice looks a row up in the Talker codec embedding table
  (``talker_config.spk_id``), e.g. ``ryan -> 3061``.
* VoiceDesign inserts no speaker vector (the instruct creates the speaker).

Both CustomVoice and Base accept an externally supplied vector through
``voice_clone_prompt`` with ``x_vector_only_mode=True`` (``modeling_qwen3_tts``
``generate``). That makes a cloned identity usable with CustomVoice's
instruction-following delivery control (idea and first evidence: A. Ronacher,
"Qwen3 custom voices", 2026-10-29; implemented independently here against the
installed qwen-tts 0.1.1).

This module is model-library work (no Voicebox imports) so a benchmark, the
server backend or an external engine can share it:

* :class:`QwenSpeakerEncoder` loads only the ``speaker_encoder.*`` tensors of a
  Base checkpoint (~tens of MB) instead of the full 1.7B Base model.
* :func:`native_speaker_embedding` reads a CustomVoice speaker row.
* :func:`blend_speaker_embeddings` mixes vectors (norm-preserving linear).
* :func:`generate_with_speaker_embeddings` mirrors
  ``Qwen3TTSModel.generate_custom_voice`` but takes vectors instead of names.

Private qwen-tts helpers are used deliberately and version-guarded by
:data:`SUPPORTED_QWEN_TTS_VERSIONS`; see ``COMPATIBILITY-LEDGER.md``.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import torch

logger = logging.getLogger(__name__)

SPEAKER_ENCODER_SAMPLE_RATE = 24_000
SUPPORTED_QWEN_TTS_VERSIONS = ("0.1.1",)


def qwen_tts_version() -> str | None:
    try:
        from importlib.metadata import version

        return version("qwen-tts")
    except Exception:  # pragma: no cover - metadata missing in frozen builds
        return None


def _load_mono_24k(audio: str | Path | tuple[np.ndarray, int]) -> np.ndarray:
    if isinstance(audio, tuple):
        wav, sr = audio
        wav = np.asarray(wav, dtype=np.float32)
    else:
        import librosa

        wav, sr = librosa.load(str(audio), sr=None, mono=True)
    if wav.ndim > 1:
        wav = wav.mean(axis=-1 if wav.shape[-1] <= 8 else 0)
    if int(sr) != SPEAKER_ENCODER_SAMPLE_RATE:
        import librosa

        wav = librosa.resample(
            y=wav.astype(np.float32),
            orig_sr=int(sr),
            target_sr=SPEAKER_ENCODER_SAMPLE_RATE,
        )
    peak = float(np.max(np.abs(wav))) if wav.size else 0.0
    if peak > 1.0:
        wav = wav / peak
    return wav.astype(np.float32)


class QwenSpeakerEncoder:
    """Standalone Qwen3-TTS Base speaker encoder (no Talker, no codec).

    Produces the same vector as ``Qwen3TTSModel.create_voice_clone_prompt(...)
    [0].ref_spk_embedding`` for the same checkpoint, device and dtype.
    """

    def __init__(self, checkpoint_dir: str | Path, device: str = "cpu", dtype: torch.dtype | None = None):
        from qwen_tts.core.models.configuration_qwen3_tts import Qwen3TTSSpeakerEncoderConfig
        from qwen_tts.core.models.modeling_qwen3_tts import Qwen3TTSSpeakerEncoder
        from safetensors import safe_open

        checkpoint_dir = Path(checkpoint_dir)
        config = json.loads((checkpoint_dir / "config.json").read_text(encoding="utf-8"))
        encoder_config = config.get("speaker_encoder_config")
        if not encoder_config:
            raise ValueError(f"{checkpoint_dir} has no speaker_encoder_config (not a Base checkpoint)")
        self.checkpoint_dir = checkpoint_dir
        self.model_size = config.get("tts_model_size")
        self.device = device
        self.dtype = dtype or (torch.bfloat16 if device != "cpu" else torch.float32)
        module = Qwen3TTSSpeakerEncoder(Qwen3TTSSpeakerEncoderConfig(**encoder_config))
        state: dict[str, torch.Tensor] = {}
        prefix = "speaker_encoder."
        for weights in sorted(checkpoint_dir.glob("*.safetensors")):
            with safe_open(str(weights), framework="pt") as handle:
                for key in handle.keys():  # noqa: SIM118 - safe_open is not a dict
                    if key.startswith(prefix):
                        state[key[len(prefix) :]] = handle.get_tensor(key)
        if not state:
            raise ValueError(f"No speaker_encoder.* tensors found under {checkpoint_dir}")
        module.load_state_dict(state, strict=True)
        self.module = module.to(device=device, dtype=self.dtype).eval()
        self.dim = int(encoder_config.get("enc_dim", 0)) or None
        self.parameter_bytes = sum(p.numel() * p.element_size() for p in self.module.parameters())

    @torch.inference_mode()
    def embed(self, audio: str | Path | tuple[np.ndarray, int]) -> torch.Tensor:
        """Return a float32 CPU vector ``(D,)`` for one reference clip."""
        from qwen_tts.core.models.modeling_qwen3_tts import mel_spectrogram

        wav = _load_mono_24k(audio)
        mels = mel_spectrogram(
            torch.from_numpy(wav).unsqueeze(0),
            n_fft=1024,
            num_mels=128,
            sampling_rate=SPEAKER_ENCODER_SAMPLE_RATE,
            hop_size=256,
            win_size=1024,
            fmin=0,
            fmax=12000,
        ).transpose(1, 2)
        vector = self.module(mels.to(self.device).to(self.dtype))[0]
        return vector.detach().float().cpu()


_encoder_lock = threading.Lock()
_encoders: dict[tuple[str, str], QwenSpeakerEncoder] = {}


def get_speaker_encoder(checkpoint_dir: str | Path, device: str = "cpu") -> QwenSpeakerEncoder:
    """Process-wide cached encoder per (checkpoint, device)."""
    key = (str(Path(checkpoint_dir).resolve()), device)
    with _encoder_lock:
        encoder = _encoders.get(key)
        if encoder is None:
            encoder = QwenSpeakerEncoder(checkpoint_dir, device=device)
            _encoders[key] = encoder
            logger.info(
                "Loaded standalone Qwen speaker encoder (%s, %.1f MB, device=%s)",
                key[0],
                encoder.parameter_bytes / 1e6,
                device,
            )
        return encoder


def release_speaker_encoders() -> None:
    with _encoder_lock:
        _encoders.clear()


def speaker_table(model_wrapper: Any) -> dict[str, int]:
    """CustomVoice ``speaker name -> codec row`` (empty for Base/VoiceDesign)."""
    inner = getattr(model_wrapper, "model", model_wrapper)
    return dict(getattr(inner.config.talker_config, "spk_id", {}) or {})


def native_speaker_embedding(model_wrapper: Any, speaker: str) -> torch.Tensor:
    """The exact vector CustomVoice inserts for a built-in speaker."""
    inner = getattr(model_wrapper, "model", model_wrapper)
    table = speaker_table(model_wrapper)
    row = table.get(speaker.lower())
    if row is None:
        raise ValueError(f"Unknown CustomVoice speaker {speaker!r}; supported: {sorted(table)}")
    weight = inner.talker.get_input_embeddings().weight
    return weight[row].detach().float().cpu()


def blend_speaker_embeddings(vectors: Sequence[torch.Tensor], weights: Sequence[float]) -> torch.Tensor:
    """Weighted linear mix rescaled to the weighted mean norm.

    Plain averaging shrinks the norm of dissimilar vectors (the mix moves toward
    the origin, which the Talker never saw during training). Rescaling keeps the
    magnitude in the trained range while the direction interpolates.
    """
    if not vectors or len(vectors) != len(weights):
        raise ValueError("blend needs one weight per vector")
    w = torch.tensor([float(x) for x in weights], dtype=torch.float32)
    if torch.any(w < 0) or float(w.sum()) <= 0:
        raise ValueError("blend weights must be non-negative and not all zero")
    w = w / w.sum()
    stack = torch.stack([v.float().flatten() for v in vectors])
    if len({tuple(v.shape) for v in stack}) != 1:
        raise ValueError("all speaker vectors must have the same dimension")
    mixed = (w[:, None] * stack).sum(0)
    target_norm = float((w * stack.norm(dim=1)).sum())
    norm = float(mixed.norm())
    if norm > 0:
        mixed = mixed * (target_norm / norm)
    return mixed


def native_speaker_vector_from_checkpoint(checkpoint_dir: str | Path, speaker: str) -> torch.Tensor:
    """A CustomVoice built-in speaker vector read straight from the safetensors.

    Same values as :func:`native_speaker_embedding` but without loading the
    1.7B model: only one row of ``talker.model.codec_embedding.weight`` is read.
    """
    from safetensors import safe_open

    checkpoint_dir = Path(checkpoint_dir)
    config = json.loads((checkpoint_dir / "config.json").read_text(encoding="utf-8"))
    table = dict((config.get("talker_config") or {}).get("spk_id") or {})
    row = table.get(speaker.lower())
    if row is None:
        raise ValueError(f"Unknown CustomVoice speaker {speaker!r}; supported: {sorted(table)}")
    key = "talker.model.codec_embedding.weight"
    for weights in sorted(checkpoint_dir.glob("*.safetensors")):
        with safe_open(str(weights), framework="pt") as handle:
            if key in handle.keys():  # noqa: SIM118 - safe_open is not a dict
                return handle.get_slice(key)[row : row + 1][0].float().cpu()
    raise ValueError(f"{checkpoint_dir} has no {key}")


def speaker_similarity(a: torch.Tensor, b: torch.Tensor) -> float:
    return float(torch.nn.functional.cosine_similarity(a.float().flatten(), b.float().flatten(), dim=0))


def _check_version() -> None:
    version = qwen_tts_version()
    if version is not None and version not in SUPPORTED_QWEN_TTS_VERSIONS:
        logger.warning(
            "Speaker-embedding synthesis uses private qwen-tts helpers verified on %s; found %s",
            ", ".join(SUPPORTED_QWEN_TTS_VERSIONS),
            version,
        )


def generate_with_speaker_embeddings(
    model_wrapper: Any,
    texts: Sequence[str],
    speaker_embeddings: Sequence[torch.Tensor],
    languages: Sequence[str],
    instructs: Sequence[str | None] | None = None,
    non_streaming_mode: bool = True,
    expressions: Sequence[Any] | None = None,
    codes_out: list | None = None,
    **generate_kwargs: Any,
) -> tuple[list[np.ndarray], int]:
    """Batched CustomVoice-style synthesis from explicit speaker vectors.

    ``expressions`` (experimental, ADR-0010): one ``qwen_expression.RowExpression`` or ``None`` per row - forced
    frames for an event prefix or a performance transfer. ``codes_out``: a list that receives the generated codes
    of every row (after cutting replays), for takes that are kept as a performance.

    ``model_wrapper`` is a ``qwen_tts.Qwen3TTSModel``. Works for CustomVoice
    (instruction control) and Base (no instruction training). Every row uses
    its own vector, so cloned, native and blended voices can share one batch.
    """
    _check_version()
    count = len(texts)
    if not (count == len(speaker_embeddings) == len(languages)):
        raise ValueError("texts, speaker_embeddings and languages must have equal length")
    row_instructs = list(instructs) if instructs is not None else [None] * count
    if len(row_instructs) != count:
        raise ValueError("instructs must match texts")
    if getattr(model_wrapper.model, "tts_model_size", "") in "0b6":
        row_instructs = [None] * count  # 0.6B CustomVoice has no instruction control

    inner = model_wrapper.model
    dim = inner.talker.get_input_embeddings().weight.shape[-1]
    for index, vector in enumerate(speaker_embeddings):
        if vector.numel() != dim:
            raise ValueError(
                f"speaker vector {index} has {vector.numel()} dims; this checkpoint expects {dim} "
                "(Base and CustomVoice sizes must match)"
            )

    model_wrapper._validate_languages(list(languages))
    input_ids = model_wrapper._tokenize_texts([model_wrapper._build_assistant_text(t) for t in texts])
    instruct_ids: list[torch.Tensor | None] = []
    for instruct in row_instructs:
        if instruct:
            instruct_ids.append(model_wrapper._tokenize_texts([model_wrapper._build_instruct_text(instruct)])[0])
        else:
            instruct_ids.append(None)

    voice_clone_prompt = {
        "ref_code": [None] * count,
        "ref_spk_embedding": [v.flatten() for v in speaker_embeddings],
        "x_vector_only_mode": [True] * count,
        "icl_mode": [False] * count,
    }
    row_expressions = list(expressions) if expressions is not None else [None] * count
    if len(row_expressions) != count:
        raise ValueError("expressions must match texts")
    control = None
    if any(expression is not None for expression in row_expressions):
        from .qwen_expression import ForcedFrames, frame_budget, supported

        reason = supported(model_wrapper)
        if reason:
            raise ValueError(f"Expressive rendering is not available: {reason}")
        control = ForcedFrames(row_expressions)
        budget = frame_budget(row_expressions, generate_kwargs.get("max_new_tokens"))
        if budget:
            generate_kwargs = {**generate_kwargs, "max_new_tokens": budget}
    gen_kwargs = model_wrapper._merge_generate_kwargs(**generate_kwargs)
    if control is None:
        codes, _ = inner.generate(
            input_ids=input_ids,
            instruct_ids=instruct_ids,
            voice_clone_prompt=voice_clone_prompt,
            languages=list(languages),
            non_streaming_mode=non_streaming_mode,
            **gen_kwargs,
        )
    else:
        from .qwen_expression import cut_replays, forced_frames

        with forced_frames(model_wrapper, control):
            codes, _ = inner.generate(
                input_ids=input_ids,
                instruct_ids=instruct_ids,
                voice_clone_prompt=voice_clone_prompt,
                languages=list(languages),
                non_streaming_mode=non_streaming_mode,
                **gen_kwargs,
            )
        codes = cut_replays(list(codes), row_expressions)
    if codes_out is not None:
        codes_out.extend(code.detach().to("cpu") for code in codes)
    wavs, sample_rate = inner.speech_tokenizer.decode([{"audio_codes": c} for c in codes])
    return wavs, sample_rate


def resolve_checkpoint_dir(repo_id: str) -> Path | None:
    """Local snapshot directory of a cached Hugging Face repo, if present."""
    try:
        from huggingface_hub import snapshot_download

        return Path(snapshot_download(repo_id, local_files_only=True))
    except Exception:
        return None


__all__ = [
    "SPEAKER_ENCODER_SAMPLE_RATE",
    "QwenSpeakerEncoder",
    "blend_speaker_embeddings",
    "generate_with_speaker_embeddings",
    "get_speaker_encoder",
    "native_speaker_embedding",
    "native_speaker_vector_from_checkpoint",
    "qwen_tts_version",
    "release_speaker_encoders",
    "resolve_checkpoint_dir",
    "speaker_similarity",
    "speaker_table",
]
