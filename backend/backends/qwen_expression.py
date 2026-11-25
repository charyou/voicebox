"""Forced acoustic frames for Qwen3-TTS: event prefixes and performance transfer (experimental, ADR-0010).

A Qwen3-TTS frame is 16 codes: the Talker samples codebook 0, the CodePredictor samples the 15 residual
codebooks. Research sessions 24-25 (LEARNINGS L-2026-11-44..48) found that

* replaying *all 16* codebooks of a few frames at the start of a row reproduces that audio exactly and sets the
  delivery of what follows (an own-voice laugh or a sob as an **event prefix**), and
* replaying only the *first two* codebooks of a whole take and letting the CodePredictor sample the rest for the
  row's own speaker gives the same performance in another voice (**performance transfer**, "acting by
  demonstration").

This module is that mechanism for the served vector path (CustomVoice and the Hybrid). It is the served
counterpart of ``backend/benchmarks/research_lab.Control`` (prefix part only) and uses private qwen-tts 0.1.1
internals: ``talker.generate`` (a ``LogitsProcessor`` forces codebook 0) and ``talker.code_predictor.generate``
(replaced for the duration of one call). It is only ever active for rows that carry an ``expression``; every other
request runs the unmodified path. Forced frames need the eager ("upstream") CodePredictor.
"""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import torch

logger = logging.getLogger(__name__)

CODEBOOKS = 16
TRANSFER_BOOKS = 2  # the performance without the speaker (the speaker sits in residual codebooks 2-7)


@dataclass
class RowExpression:
    """Forced frames of one row.

    ``codes``: ``(frames, 16)`` integer codes. ``books``: how many codebooks of each frame are replayed (16 = the
    audio itself, 2 = the performance in the row's own voice). ``replay``: the forced frames *are* the row - the
    output is cut to their length (performance transfer); otherwise they are a prefix and the row speaks on.
    """

    codes: torch.Tensor
    books: int = TRANSFER_BOOKS
    replay: bool = True

    def __post_init__(self) -> None:
        codes = torch.as_tensor(self.codes).long()
        if codes.ndim != 2 or codes.shape[1] != CODEBOOKS or codes.shape[0] < 1:
            raise ValueError(f"expression codes must have shape (frames, {CODEBOOKS}); got {tuple(codes.shape)}")
        if not 1 <= int(self.books) <= CODEBOOKS:
            raise ValueError(f"expression books must be between 1 and {CODEBOOKS}")
        self.codes = codes
        self.books = int(self.books)

    @property
    def frames(self) -> int:
        return int(self.codes.shape[0])


class ForcedFrames:
    """Per-row forcing state for one ``generate`` call (rows without an expression pass ``None``)."""

    def __init__(self, rows: list[RowExpression | None]) -> None:
        self.rows = rows
        self.logit_step = 0
        self.residual_step = 0
        self.predictor_calls = 0

    def reset(self) -> None:
        self.logit_step = self.residual_step = self.predictor_calls = 0

    def _inside(self, row: int, step: int) -> bool:
        return row < len(self.rows) and self.rows[row] is not None and step < self.rows[row].frames

    def logits(self, scores: torch.Tensor) -> torch.Tensor:
        """Talker: force codebook 0 of every row that is still inside its forced frames."""
        step = self.logit_step
        self.logit_step += 1
        for row in range(scores.shape[0]):
            if self._inside(row, step):
                token = int(self.rows[row].codes[step, 0])
                scores[row] = float("-inf")
                scores[row, token] = 0.0
        return scores

    def all_exact(self, step: int, batch: int) -> bool:
        """Every row replays all 16 codebooks at this frame: the CodePredictor can be skipped."""
        return len(self.rows) == batch and all(self._inside(row, step) and self.rows[row].books == CODEBOOKS for row in range(batch))

    def exact_residuals(self, step: int, device: Any) -> torch.Tensor:
        return torch.stack([row.codes[step, 1:] for row in self.rows]).to(device)

    def partial(self, step: int) -> bool:
        """Some row replays a few residual codebooks: they must be forced *while* the CodePredictor runs, because
        every later codebook is sampled given the earlier ones."""
        return any(self._inside(row, step) and 1 < self.rows[row].books < CODEBOOKS for row in range(len(self.rows)))

    def residual_logits(self, step: int, position: int, scores: torch.Tensor) -> torch.Tensor:
        """Inside the CodePredictor: force residual codebook ``position + 1`` where a row replays it."""
        for row in range(min(scores.shape[0], len(self.rows))):
            if self._inside(row, step) and position < self.rows[row].books - 1:
                token = int(self.rows[row].codes[step, position + 1])
                scores[row] = float("-inf")
                scores[row, token] = 0.0
        return scores

    def residuals(self, step: int, sequences: torch.Tensor) -> torch.Tensor:
        """After the CodePredictor: write the replayed residual codebooks of rows that replay all sixteen while
        another row of the batch did not (the predictor ran for the batch)."""
        for row in range(min(sequences.shape[0], len(self.rows))):
            if self._inside(row, step):
                keep = self.rows[row].books - 1
                if keep > 0:
                    sequences[row, :keep] = self.rows[row].codes[step, 1 : 1 + keep].to(sequences.device)
        return sequences


@contextlib.contextmanager
def forced_frames(model_wrapper: Any, control: ForcedFrames | None):
    """Install ``control`` on a ``Qwen3TTSModel`` for the duration of one ``generate`` call."""
    if control is None or not any(row is not None for row in control.rows):
        yield
        return
    from transformers import LogitsProcessor, LogitsProcessorList

    talker = model_wrapper.model.talker
    predictor = talker.code_predictor
    original_talker_generate, original_predictor_generate = talker.generate, predictor.generate

    class TalkerProcessor(LogitsProcessor):
        def __call__(self, input_ids, scores):  # the HF signature
            return control.logits(scores)

    def talker_generate(*args, **kwargs):
        control.reset()
        processors = LogitsProcessorList([*(kwargs.pop("logits_processor", None) or []), TalkerProcessor()])
        return original_talker_generate(*args, logits_processor=processors, **kwargs)

    def predictor_generate(*args, **kwargs):
        step = control.residual_step
        control.residual_step += 1
        embeds = kwargs["inputs_embeds"]
        if control.all_exact(step, embeds.shape[0]):
            return SimpleNamespace(sequences=control.exact_residuals(step, embeds.device))
        control.predictor_calls += 1
        if control.partial(step):

            class ResidualProcessor(LogitsProcessor):  # the signature must be exactly (input_ids, scores)
                def __init__(self, frame: int) -> None:
                    self.frame, self.position = frame, 0

                def __call__(self, input_ids, scores):
                    scores = control.residual_logits(self.frame, self.position, scores)
                    self.position += 1
                    return scores

            kwargs = {**kwargs, "logits_processor": LogitsProcessorList([ResidualProcessor(step)])}
        result = original_predictor_generate(*args, **kwargs)
        result.sequences = control.residuals(step, result.sequences)
        return result

    talker.generate, predictor.generate = talker_generate, predictor_generate
    try:
        yield
    finally:
        talker.generate, predictor.generate = original_talker_generate, original_predictor_generate


def frame_budget(expressions: list[RowExpression | None], text_budget: int | None) -> int | None:
    """``max_new_tokens`` for a batch with forced frames.

    A batch in which every row is a replay stops when the longest performance ends (the harness rule: the cap is
    the donor's length). A prefix needs room for its frames on top of the text budget.
    """
    present = [e for e in expressions if e is not None]
    if not present:
        return text_budget
    if len(present) == len(expressions) and all(e.replay for e in present):
        return max(e.frames for e in present)
    longest = max(e.frames for e in present)
    return (text_budget + longest) if text_budget else None


def cut_replays(codes: list[torch.Tensor], expressions: list[RowExpression | None]) -> list[torch.Tensor]:
    """A replayed row ends where its performance ends, whatever the model went on to say."""
    out = []
    for row_codes, expression in zip(codes, expressions, strict=True):
        if expression is not None and expression.replay:
            row_codes = row_codes[: expression.frames]
        out.append(row_codes)
    return out


def supported(model_wrapper: Any) -> str | None:
    """``None`` when forced frames can run on this wrapper, else the reason they cannot."""
    from .qwen_speaker import SUPPORTED_QWEN_TTS_VERSIONS, qwen_tts_version

    version = qwen_tts_version()
    if version is not None and version not in SUPPORTED_QWEN_TTS_VERSIONS:
        return f"forced frames are verified on qwen-tts {', '.join(SUPPORTED_QWEN_TTS_VERSIONS)}; found {version}"
    talker = getattr(getattr(model_wrapper, "model", None), "talker", None)
    predictor = getattr(talker, "code_predictor", None)
    if talker is None or predictor is None or not callable(getattr(predictor, "generate", None)):
        return "this checkpoint has no Talker/CodePredictor pair to force"
    return None


__all__ = ["CODEBOOKS", "TRANSFER_BOOKS", "ForcedFrames", "RowExpression", "cut_replays", "forced_frames", "frame_budget", "supported"]
