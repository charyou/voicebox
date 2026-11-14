"""
Qwen3-TTS VoiceDesign backend.

VoiceDesign creates a *new* voice from a natural-language description
(``instruct``) while speaking ``text``. It takes no reference audio and has no
preset speakers. Voicebox exposes it for ``designed`` profiles, whose
``design_prompt`` is the default description.

Identity note: every VoiceDesign call samples a fresh voice. The same
description with a different seed or text yields a different speaker, so a
designed profile is a *brief*, not a stable identity. The durable identity path
is Qwen's documented "Voice Design then Clone" workflow: keep one designed take
and promote it to a cloned (Qwen Base ICL) profile with its exact text, via
``POST /profiles/from-generation``.

Runtime: the VoiceDesign checkpoint shares the Qwen3-TTS Talker +
CodePredictor architecture with Base, so this engine inherits the complete
optimized PyTorch/ROCm path from :class:`PyTorchTTSBackend` — dtype and
attention selection, the shared HF cache root, cancellation-safe GPU worker,
CodePredictor modes (``upstream`` default; ``fast``/``graph``/``full-graph``
remain explicit research modes with their eager fallback and semantic health
check), real acoustic-frame telemetry, and padded tensor batching. Only the
synthesis call differs. There is no reusable reference prompt, so the
prepared-voice cache does not apply and is left untouched on unload.

Only a 1.7B checkpoint is published upstream.
"""

from __future__ import annotations

from typing import Any

from .pytorch_backend import PyTorchTTSBackend

QWEN_VD_HF_REPOS = {
    "1.7B": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
}
QWEN_VD_DEFAULT_SIZE = "1.7B"


def resolve_design_instruct(voice_prompt: Any, instruct: str | None) -> str:
    """Return the description that drives one VoiceDesign request.

    An explicit request ``instruct`` wins so each generation can record the
    exact brief it used; otherwise the designed profile's ``design_prompt``.
    """
    profile_brief = voice_prompt.get("design_prompt") if isinstance(voice_prompt, dict) else None
    candidate = (instruct or "").strip() or str(profile_brief or "").strip()
    if not candidate:
        raise ValueError("VoiceDesign requires a voice description (instruct or design_prompt).")
    return candidate


class QwenVoiceDesignBackend(PyTorchTTSBackend):
    """Qwen3-TTS VoiceDesign on the shared optimized Qwen PyTorch path."""

    MODEL_REPOS = QWEN_VD_HF_REPOS
    MODEL_NAME_PREFIX = "qwen-voice-design"
    OWNS_VOICE_PROMPT_CACHE = False

    def __init__(self, model_size: str = QWEN_VD_DEFAULT_SIZE):
        super().__init__(model_size=model_size)
        self.request_acoustic_frames = 0

    async def load_model_async(self, model_size: str | None = None):
        # The registry passes "default"/None for single-size engines.
        if model_size in (None, "default"):
            model_size = QWEN_VD_DEFAULT_SIZE
        await super().load_model_async(model_size)

    load_model = load_model_async

    async def create_voice_prompt(
        self,
        audio_path: str,
        reference_text: str,
        use_cache: bool = True,
    ) -> tuple[Any, bool]:
        raise ValueError(
            "VoiceDesign does not use reference audio. Use a designed profile, or save a "
            "designed take as a cloned voice and generate it with the Qwen Base engine."
        )

    def _synthesize(self, text: str, voice_prompt: Any, language_name: str, instruct: str | None):
        return self.model.generate_voice_design(
            text=text,
            instruct=resolve_design_instruct(voice_prompt, instruct),
            language=language_name,
            **self._generation_kwargs(),
        )

    def _synthesize_batch(
        self,
        texts: list[str],
        prompt_items: list[Any],
        language_names: list[str],
        instructs: list[str | None],
    ):
        return self.model.generate_voice_design(
            text=texts,
            instruct=[
                resolve_design_instruct(prompt, instruct)
                for prompt, instruct in zip(prompt_items, instructs, strict=True)
            ],
            language=language_names,
            **self._generation_kwargs(),
        )


__all__ = ["QWEN_VD_HF_REPOS", "QwenVoiceDesignBackend", "resolve_design_instruct"]
