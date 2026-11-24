"""Take screening: what an automatic take selection has to check before a person listens.

Extracted from the North-Star showcase production (``showcase_northstar``, LEARNINGS L-2026-11-46/47), where each
of these checks exists because a take without it reached the owner's ears:

* ``defects``     a forced event (laugh or sob prefix) after which speech does not start - the take heard as
                  "technically broken" had 4.8 s of noise there - and a long hole inside a take.
* ``spoken_wer``  a word-error rate that does not count what is not a word error: numerals the recogniser writes
                  as digits ("9 Sekunden"), and a laugh or sob it transcribes as "Haha" or "Oh".

Pure numpy and standard library: usable from a probe, a test, or later from a product-side gate. Two lessons are
built in. A pause is not a defect - a take heard as "super" pauses 1.5 s - so only a long hole is reported as one.
And the delay rule is for forced events only: a line that opens with "Moment." or "Äh." starts late by design.
"""

from __future__ import annotations

import re

FRAME_HZ = 12.5
MAX_SPEECH_DELAY_S = 0.9  # after a forced event; 16 of 96 prefix takes of the showcase failed this
MAX_GAP_S = 2.0
# digits a recogniser writes -> the words a script uses; the first form that occurs in the reference wins
GERMAN_NUMBERS = {
    "0": ["null"], "1": ["eine", "ein", "eins", "einen", "einer", "einem"], "2": ["zwei"], "3": ["drei"], "4": ["vier"], "5": ["fünf"],
    "6": ["sechs"], "7": ["sieben"], "8": ["acht"], "9": ["neun"], "10": ["zehn"], "11": ["elf"], "12": ["zwölf"], "13": ["dreizehn"],
    "14": ["vierzehn"], "15": ["fünfzehn"], "16": ["sechzehn"], "17": ["siebzehn"], "18": ["achtzehn"], "19": ["neunzehn"],
    "20": ["zwanzig"], "30": ["dreißig"], "40": ["vierzig"], "50": ["fünfzig"], "60": ["sechzig"], "70": ["siebzig"],
    "80": ["achtzig"], "90": ["neunzig"], "100": ["hundert", "einhundert"], "1000": ["tausend", "eintausend"],
}
_INTERJECTION = re.compile(r"(h[aeiouä]+)+h?|[aeoiuä]+h+|hm+|mhm+|ach|oh|puh|pff+")
_STRIP = ".,!?:;…-"


def _words(text: str) -> set[str]:
    return {word.strip(_STRIP).lower() for word in text.split()}


def numbers_as_words(hypothesis: str, reference: str = "") -> str:
    """Digits in a transcript as the number words the reference uses ("9 Sekunden" -> "neun Sekunden")."""
    known = _words(reference)

    def word(match: re.Match) -> str:
        forms = GERMAN_NUMBERS.get(match.group(0))
        if not forms:
            return match.group(0)
        return next((form for form in forms if form in known), forms[0])

    return re.sub(r"\d+", word, hypothesis)


def without_interjections(hypothesis: str, reference: str) -> str:
    """Drop transcribed laughs, sobs and hesitations that the reference does not contain ("Haha, ich …" -> "ich …")."""
    known = _words(reference)
    keep = []
    for word in hypothesis.split():
        bare = word.strip(_STRIP).lower()
        if bare not in known and _INTERJECTION.fullmatch(bare):
            continue
        keep.append(word)
    return " ".join(keep)


def spoken_wer(reference: str, hypothesis: str, script: str | None = None, wer=None) -> float:
    """Word-error rate of a take against what was to be said.

    ``reference`` is the rendered text; ``script`` is the line without written-out events when the rendered text spells
    a laugh ("Hahaha! …"). The smallest of the plausible readings counts: neither a numeral nor a transcribed or
    spelled laugh is a word error. ``wer(reference, hypothesis)`` defaults to the harness's word-error rate.
    """
    if wer is None:
        from backend.benchmarks.voice_design_http import word_error_rate as wer
    script = script or reference
    spoken = numbers_as_words(hypothesis, script)
    return round(min(wer(reference, spoken), wer(script, spoken), wer(script, without_interjections(spoken, script))), 3)


def defects(wav, sr: int, prefix_frames: int = 0, frame_hz: float = FRAME_HZ) -> dict:
    """``speech_delay_s``: time from the end of a forced prefix (``prefix_frames`` codec frames; 0 = the start of the
    take) to sustained speech. ``max_gap_s``: the longest hole between the start of speech and its end.

    Levels per 80 ms relative to the loud parts of the take (95th percentile): speech is sustained when five of six
    consecutive frames are within 15 dB, a hole is a run of frames more than 30 dB below.
    """
    import numpy as np

    y = np.asarray(wav, dtype=np.float32)
    if y.ndim > 1:
        y = y.mean(axis=1)
    hop = int(sr / frame_hz)
    n = len(y) // hop
    if n < 8:
        return {"speech_delay_s": 0.0, "max_gap_s": 0.0}
    level = 20 * np.log10(np.sqrt(np.mean(y[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    level -= np.percentile(level, 95)
    loud = level > -15
    start = next((k for k in range(prefix_frames, n - 6) if loud[k : k + 6].sum() >= 5), n)
    quiet = level < -30
    gap = longest = 0
    last = max(k for k in range(n) if level[k] > -25) if (level > -25).any() else n
    for k in range(min(start, n), last):
        gap = gap + 1 if quiet[k] else 0
        longest = max(longest, gap)
    return {"speech_delay_s": round((start - prefix_frames) / frame_hz, 2), "max_gap_s": round(longest / frame_hz, 2)}


def passes(measures: dict, forced_event: bool) -> bool:
    """The gate both checks feed: no long hole, and - after a forced event only - speech that starts."""
    if (measures.get("max_gap_s") or 0.0) > MAX_GAP_S:
        return False
    return not forced_event or (measures.get("speech_delay_s") or 0.0) <= MAX_SPEECH_DELAY_S
