"""Word-level forced alignment: a known text and its audio -> when each word is spoken (fork extension).

The model is Meta's MMS forced aligner as shipped by torchaudio (``torchaudio.pipelines.MMS_FA``: a multilingual
wav2vec2 CTC model trained on romanised text, 1100+ languages, 20 ms frames). The text is not recognised but
*aligned*: every word of the given text gets a start and an end, plus the model's mean confidence over its
characters. Words that cannot be aligned (no letters after romanisation: "3", a dash) come back without times.

What a low score means: the audio around that word does not sound like the word (left out, said differently,
swallowed). Forced alignment still places it somewhere, so callers must treat ``reliable: false`` words as
estimates, never as measured times.

Runs inside the server's single inference slot (callers hold ``generation_slot``) on the GPU when there is one,
so it never competes with a TTS render for the device or for CPU threads. The model is about 1.2 GB.
"""

from __future__ import annotations

import logging
import re
import threading
import unicodedata

logger = logging.getLogger(__name__)

MODEL_ID = "mms_fa"
SAMPLE_RATE = 16000
MAX_SECONDS = 120.0  # self-attention memory grows with the square of the length: takes, not whole productions
RELIABLE_SCORE = 0.25  # mean character probability below which a word is an estimate (L-2026-11-63)
# longer than this and a word has swallowed speech that is not in the text (as spoken: p95 0.07 s per character;
# a left-out sentence made a two-letter word 2.1 s long)
MAX_WORD_BASE_S, MAX_WORD_PER_CHAR_S = 0.45, 0.12
_SPECIAL = {"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "đ": "d", "ł": "l", "þ": "th", "ð": "d"}

_lock = threading.Lock()
_model = None
_dictionary: dict[str, int] | None = None
_device = None


def romanise(word: str) -> str:
    """What the aligner can read of a word: lower-case latin letters and apostrophes (uroman-like for latin script)."""
    word = "".join(_SPECIAL.get(char, char) for char in word.lower())
    word = unicodedata.normalize("NFKD", word)
    word = word.replace(chr(0x2019), "'").replace(chr(0x2018), "'")  # typographic apostrophes
    return re.sub(r"[^a-z']", "", word).strip("'")


def split_words(text: str) -> list[dict]:
    """The text's words as they are written, with their character spans (what a caption shows)."""
    return [{"text": match.group(0), "span": [match.start(), match.end()]} for match in re.finditer(r"\S+", text)]


def _load():
    global _model, _dictionary, _device
    if _model is None:
        import torch
        from torchaudio.pipelines import MMS_FA

        _device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        model = MMS_FA.get_model(with_star=True).to(_device).eval()
        _dictionary = MMS_FA.get_dict(star="*")
        _model = model
        logger.info("Alignment model %s loaded on %s", MODEL_ID, _device)
    return _model, _dictionary, _device


def unload() -> None:
    """Free the aligner (reference cycles collected before the device cache is released)."""
    global _model
    with _lock:
        if _model is None:
            return
        _model = None
        import gc

        gc.collect()
        from ..backends.base import empty_device_cache

        empty_device_cache(str(_device.type) if _device is not None else "cpu")


def is_loaded() -> bool:
    return _model is not None


def align(audio, sample_rate: int, text: str) -> dict:
    """``audio``: mono float samples. Returns ``{"model", "duration", "words": [{text, span, start, end, score,
    reliable}]}``; times in seconds of the given audio, ``None`` for words without letters."""
    import numpy as np
    import torch
    from torchaudio import functional as taf

    samples = np.asarray(audio, dtype=np.float32)
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    duration = len(samples) / sample_rate
    if duration > MAX_SECONDS:
        raise ValueError(f"Audio longer than {MAX_SECONDS:.0f} s: align takes, not whole productions.")
    words = split_words(text)
    keys = [romanise(word["text"]) for word in words]
    alignable = [index for index, key in enumerate(keys) if key]
    result = {"model": MODEL_ID, "duration": round(duration, 3), "words": []}
    for word in words:
        result["words"].append({**word, "start": None, "end": None, "score": None, "reliable": False})
    if not alignable or duration < 0.1:
        return result
    with _lock:
        model, dictionary, device = _load()
        wave = torch.from_numpy(samples).unsqueeze(0)
        if sample_rate != SAMPLE_RATE:
            wave = taf.resample(wave, sample_rate, SAMPLE_RATE)
        with torch.inference_mode():
            emission, _ = model(wave.to(device))
        emission = emission.float().cpu()
    star = dictionary["*"]
    # a star before and after the words absorbs what is not text: a breath, a laugh in front of a line, a tail
    targets = [star] + [dictionary[char] for index in alignable for char in keys[index]] + [star]
    if len(targets) > emission.shape[1]:
        logger.warning("Alignment: more characters than frames (%d > %d)", len(targets), emission.shape[1])
        return result
    labels, scores = taf.forced_align(emission, torch.tensor([targets], dtype=torch.int32), blank=0)
    spans = taf.merge_tokens(labels[0], scores[0].exp())
    spans = [span for span in spans if span.token != star]
    seconds_per_frame = wave.shape[1] / emission.shape[1] / SAMPLE_RATE
    cursor = 0
    for index in alignable:
        count = len(keys[index])
        mine = spans[cursor: cursor + count]
        cursor += count
        if len(mine) != count:  # should not happen; never invent a time
            continue
        score = float(sum(span.score * (span.end - span.start) for span in mine) / max(1, sum(span.end - span.start for span in mine)))
        entry = result["words"][index]
        entry["start"] = round(mine[0].start * seconds_per_frame, 3)
        entry["end"] = round(mine[-1].end * seconds_per_frame, 3)
        entry["score"] = round(score, 3)
        # speech that is not in the text is absorbed by a neighbouring word (it gets long, not unlikely)
        stretched = entry["end"] - entry["start"] > MAX_WORD_BASE_S + MAX_WORD_PER_CHAR_S * count
        entry["reliable"] = score >= RELIABLE_SCORE and not stretched
    return result
