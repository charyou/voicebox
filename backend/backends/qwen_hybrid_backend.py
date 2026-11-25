"""Experimental Qwen3-TTS "hybrid": CustomVoice merged toward VoiceDesign.

Research basis (harvest §11 H10B, LEARNINGS L-2026-11-23): CustomVoice and
VoiceDesign are correlated full fine-tunes of Base that share one speaker space
and codec. Interpolating the CustomVoice weights toward VoiceDesign
(``w = (1 - t) * w_cv + t * w_vd``, CustomVoice speaker table kept) produced
*one* model that

* designs a new voice from a description alone (VoiceDesign behaviour), and
* follows delivery directions on an injected speaker vector while keeping much
  of its identity (CustomVoice behaviour).

At t = 0.3 text-only design already worked (female brief → female voice, WER 0)
and a cloned vector kept centred identity 0.63 (pure CustomVoice 0.83). Listening
and a 30-request comparison against pure VoiceDesign/CustomVoice are still open,
so this engine is **experimental** and opt-in (Studio Voice Lab "Hybrid").

Implementation: load the CustomVoice checkpoint through the shared optimized
core (:class:`QwenCustomVoiceBackend`), then lerp every parameter whose name and
shape exist in the VoiceDesign safetensors toward it, in place, on the device
(seconds). The talker ``codec_embedding`` (CustomVoice's built-in speaker rows)
is kept. ``VOICEBOX_HYBRID_MIX`` overrides t (0 < t < 1, default 0.3).

Rows: ``designed`` prompts → design from the description (no speaker vector);
speaker-embedding prompts (cloned profiles, voice recipes) → vector + direction;
presets → the native speaker row.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, ClassVar

import torch

from .qwen_custom_voice_backend import QWEN_CV_HF_REPOS, QwenCustomVoiceBackend

logger = logging.getLogger(__name__)

QWEN_HYBRID_VD_REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign"
QWEN_HYBRID_DEFAULT_MIX = 0.3
QWEN_HYBRID_MIX_ENV = "VOICEBOX_HYBRID_MIX"
_KEEP_SUFFIXES = ("talker.model.codec_embedding.weight",)


def hybrid_mix() -> float:
    raw = os.environ.get(QWEN_HYBRID_MIX_ENV, "").strip()
    if not raw:
        return QWEN_HYBRID_DEFAULT_MIX
    value = float(raw)
    if not 0.0 < value < 1.0:
        raise ValueError(f"{QWEN_HYBRID_MIX_ENV} must be between 0 and 1 (exclusive); got {value}")
    return value


def merge_toward(model: torch.nn.Module, safetensor_files: list[Path], t: float) -> int:
    """Lerp matching parameters of ``model`` toward the tensors in ``safetensor_files``."""
    from safetensors import safe_open

    params = dict(model.named_parameters())
    changed = 0
    with torch.no_grad():
        for path in safetensor_files:
            with safe_open(str(path), framework="pt") as handle:
                for key in handle.keys():  # noqa: SIM118 - safe_open is not a dict
                    if key.endswith(_KEEP_SUFFIXES) or key not in params:
                        continue
                    target = params[key]
                    if tuple(target.shape) != tuple(handle.get_slice(key).get_shape()):
                        continue
                    target.lerp_(handle.get_tensor(key).to(target.device, target.dtype), t)
                    changed += 1
    return changed


def is_design_prompt(voice_prompt: Any) -> bool:
    return isinstance(voice_prompt, dict) and voice_prompt.get("voice_type") == "designed"


class QwenHybridBackend(QwenCustomVoiceBackend):
    """CustomVoice + VoiceDesign in one merged 1.7B model (experimental)."""

    MODEL_REPOS: ClassVar[dict[str, str]] = {"1.7B": QWEN_CV_HF_REPOS["1.7B"]}
    MODEL_NAME_PREFIX = "qwen-hybrid"

    def __init__(self, model_size: str = "1.7B"):
        super().__init__(model_size=model_size)
        self.merge_t: float | None = None
        self.merged_tensors = 0

    async def load_model_async(self, model_size: str | None = None):
        await super().load_model_async("1.7B")

    load_model = load_model_async

    def _load_model_sync(self, model_size: str):
        from .qwen_speaker import resolve_checkpoint_dir

        vd_dir = resolve_checkpoint_dir(QWEN_HYBRID_VD_REPO)
        if vd_dir is None:
            raise ValueError(
                "The Hybrid engine merges CustomVoice with VoiceDesign. Download 'qwen-voice-design-1.7B' "
                "(and 'qwen-custom-voice-1.7B') first."
            )
        t = hybrid_mix()
        super()._load_model_sync("1.7B")
        files = sorted(Path(vd_dir).glob("*.safetensors"))
        changed = merge_toward(self.model.model, files, t)
        if changed < 100:
            self.unload_model()
            raise RuntimeError(f"Hybrid merge matched only {changed} tensors; checkpoints look incompatible")
        self.merge_t, self.merged_tensors = t, changed
        logger.info("Hybrid engine: merged %d tensors toward VoiceDesign at t=%.2f (speaker table kept)", changed, t)

    def _design_rows(self, texts: list[str], instructs: list[str], languages: list[str]):
        wrapper = self.model
        wrapper._validate_languages(list(languages))
        input_ids = wrapper._tokenize_texts([wrapper._build_assistant_text(text) for text in texts])
        instruct_ids = [wrapper._tokenize_texts([wrapper._build_instruct_text(instruct)])[0] for instruct in instructs]
        codes, _ = wrapper.model.generate(
            input_ids=input_ids,
            instruct_ids=instruct_ids,
            languages=list(languages),
            non_streaming_mode=True,
            **wrapper._merge_generate_kwargs(**self._generation_kwargs()),
        )
        self._design_codes = [code.detach().to("cpu") for code in codes]
        return wrapper.model.speech_tokenizer.decode([{"audio_codes": c} for c in codes])

    def _synthesize_batch(
        self,
        texts: list[str],
        prompt_items: list[Any],
        language_names: list[str],
        instructs: list[str | None],
    ):
        from .qwen_voice_design_backend import resolve_design_instruct

        design = [i for i, prompt in enumerate(prompt_items) if is_design_prompt(prompt)]
        if not design:
            return super()._synthesize_batch(texts, prompt_items, language_names, instructs)
        rest = [i for i in range(len(texts)) if i not in design]
        outputs: dict[int, Any] = {}
        captured: dict[int, Any] = {}
        wavs, sample_rate = self._design_rows(
            [texts[i] for i in design],
            [resolve_design_instruct(prompt_items[i], instructs[i]) for i in design],
            [language_names[i] for i in design],
        )
        outputs.update(zip(design, wavs, strict=True))
        if getattr(self, "capture_codes", False):
            captured.update(zip(design, getattr(self, "_design_codes", []), strict=False))
        if rest:
            wavs, sample_rate = super()._synthesize_batch(
                [texts[i] for i in rest],
                [prompt_items[i] for i in rest],
                [language_names[i] for i in rest],
                [instructs[i] for i in rest],
            )
            outputs.update(zip(rest, wavs, strict=True))
            for local, codes in (getattr(self, "captured_codes", None) or {}).items():
                captured[rest[local]] = codes
        self.captured_codes = captured or None
        return [outputs[i] for i in range(len(texts))], sample_rate


__all__ = ["QWEN_HYBRID_DEFAULT_MIX", "QwenHybridBackend", "hybrid_mix", "is_design_prompt", "merge_toward"]
