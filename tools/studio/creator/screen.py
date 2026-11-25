"""Take screening with reasons: what an automatic production checks before a person listens.

Graduated from the North-Star production's ``backend/benchmarks/take_screen.py`` (harvest 2026-11-25, idea B) and
extended to the dimensions a production needs: words, technical defects, runaways and truncation, pace, and - as a
hint only - the speaker. The harvest's lessons are built in:

* a screen removes failures, it does not find the best take; strong deliveries stay "for your ears";
* a pause is not a defect (only a long hole is); a check is never a hard gate for very short lines;
* the speaker measure orders takes within one register and is meaningless for whispers, so it only ever warns.

``judge`` returns ``{"level": "ok" | "warn" | "fail", "reasons": [...], "measures": {...}}`` - reasons a user can
read, never a bare score. numpy is imported lazily; everything else is standard library.
"""

from __future__ import annotations

import io
import re
import wave

MAX_GAP_S = 2.0
SPEAKER_FLOOR = 0.45  # centred similarity to the cast voice; a rendered take normally re-encodes at 0.6-0.9
SPEAKER_MIN_SPEECH_S = 2.5  # below this the speaker encoder reads 0.3-0.4 for takes of voices that read 0.6-0.7 on longer lines
FRAME_HZ = 12.5
_PUNCT = re.compile(r"[^\w\s'À-ɏ]|_")
_INTERJECTION = re.compile(r"(h[aeiouä]+)+h?|[aeoiuä]+h+|hm+|mhm+|u+h+m*|e+r+m*|ach|oh|puh|pff+|mm+")
NUMBERS = {
    "de": {"0": ["null"], "1": ["eins", "ein", "eine", "einen", "einer", "einem"], "2": ["zwei"], "3": ["drei"], "4": ["vier"], "5": ["fünf"],
           "6": ["sechs"], "7": ["sieben"], "8": ["acht"], "9": ["neun"], "10": ["zehn"], "11": ["elf"], "12": ["zwölf"], "20": ["zwanzig"],
           "30": ["dreißig"], "100": ["hundert", "einhundert"], "1000": ["tausend", "eintausend"]},
    "en": {"0": ["zero", "oh"], "1": ["one"], "2": ["two"], "3": ["three"], "4": ["four"], "5": ["five"], "6": ["six"], "7": ["seven"],
           "8": ["eight"], "9": ["nine"], "10": ["ten"], "11": ["eleven"], "12": ["twelve"], "13": ["thirteen"], "20": ["twenty"],
           "30": ["thirty"], "40": ["forty"], "50": ["fifty"], "100": ["hundred"], "1000": ["thousand"],
           "1st": ["first"], "2nd": ["second"], "3rd": ["third"], "4th": ["fourth"], "5th": ["fifth"]},
}
_SPELLING = [(re.compile(r"ou(?=r\b)"), "o"), (re.compile(r"is(?=e[sd]?\b|ing\b|ation)"), "iz"), (re.compile(r"(?<=[a-z])re\b"), "er"), (re.compile(r"ll(?=ed\b|ing\b)"), "l")]


def read_wav(data: bytes):
    """Mono float32 samples and the sample rate of a PCM WAV (the server writes 16-bit mono)."""
    import numpy as np

    try:
        with wave.open(io.BytesIO(data), "rb") as handle:
            channels, width, rate, frames = handle.getnchannels(), handle.getsampwidth(), handle.getframerate(), handle.getnframes()
            raw = handle.readframes(frames)
        if width == 2:
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        elif width == 4:
            samples = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
        elif width == 1:
            samples = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        else:
            raise wave.Error("unsupported sample width")
    except (wave.Error, EOFError):
        import soundfile as sf  # float WAVs and other containers; only present in the full environment

        samples, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=False)
        channels = 1 if samples.ndim == 1 else samples.shape[1]
        samples = samples.reshape(-1)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return samples, int(rate)


# ── words ────────────────────────────────────────────────────────────────


def _fold(word: str) -> str:
    for pattern, replacement in _SPELLING:
        word = pattern.sub(replacement, word)
    return word


def words(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("‘", "'").replace("-", " ").replace("–", " ").replace("—", " ")
    return [_fold(w.strip("'")) for w in _PUNCT.sub(" ", text).split() if w.strip("'")]


def _distance(a: list, b: list) -> int:
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, start=1):
        current = [i] + [0] * len(b)
        for j, y in enumerate(b, start=1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y))
        previous = current
    return previous[-1]


def _numbers_as_words(hypothesis: str, reference: str, language: str) -> str:
    known = set(words(reference))
    table = NUMBERS.get(language, NUMBERS["en"])

    def word(match: re.Match) -> str:
        forms = table.get(match.group(0).lower())
        if not forms:
            return match.group(0)
        return next((form for form in forms if form in known), forms[0])

    return re.sub(r"\d+(?:st|nd|rd|th)?", word, hypothesis)


def text_error(reference: str, hypothesis: str, language: str = "en") -> dict:
    """How far a transcript is from the text that was to be spoken.

    ``wer`` counts words; ``cer`` counts letters with spaces removed, which forgives what is not an error at all:
    "arm-chair" heard as "armchair", a numeral written as digits. ``added_sounds`` counts laughs, sighs and
    fillers the recogniser heard that the text does not contain - the Creator never asks for one, so a take that has
    one grew it by itself (they are left out of ``wer``/``cer`` and reported on their own).
    """
    hypothesis = _numbers_as_words(hypothesis, reference, language)
    ref = words(reference)
    known = set(ref)
    heard = words(hypothesis)
    hyp = [w for w in heard if w in known or not _INTERJECTION.fullmatch(w)]
    added = len(heard) - len(hyp)
    if not ref:
        return {"wer": 0.0 if not hyp else 1.0, "cer": 0.0 if not hyp else 1.0, "ref_words": 0, "hyp_words": len(hyp), "added_sounds": added}
    wer = _distance(ref, hyp) / len(ref)
    ref_letters, hyp_letters = "".join(ref), "".join(hyp)
    cer = _distance(list(ref_letters), list(hyp_letters)) / max(1, len(ref_letters)) if len(ref_letters) * len(hyp_letters) < 4_000_000 else wer
    return {"wer": round(wer, 3), "cer": round(cer, 3), "ref_words": len(ref), "hyp_words": len(hyp), "added_sounds": added}


# ── signal ───────────────────────────────────────────────────────────────


def measure(samples, rate: int) -> dict:
    """Signal measures of one take: duration, where speech starts and ends, the longest hole, level, clipping."""
    import numpy as np

    y = np.asarray(samples, dtype=np.float32)
    duration = len(y) / rate if rate else 0.0
    out = {"duration_s": round(duration, 2), "speech_s": 0.0, "lead_s": 0.0, "tail_s": 0.0, "max_gap_s": 0.0,
           "active_db": -90.0, "peak": 0.0, "clipped": 0.0, "finite": bool(np.isfinite(y).all())}
    if not len(y) or not out["finite"]:
        return out
    hop = int(rate / FRAME_HZ)
    n = len(y) // hop
    out["peak"] = round(float(np.max(np.abs(y))), 3)
    out["clipped"] = round(float(np.mean(np.abs(y) >= max(0.84, 0.985 * out["peak"])) if out["peak"] >= 0.84 else 0.0), 4)
    if n < 4:
        out["speech_s"] = round(duration, 2)
        return out
    level = 20 * np.log10(np.sqrt(np.mean(y[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    relative = level - np.percentile(level, 95)
    loud = np.flatnonzero(relative > -25)
    if not loud.size or float(np.percentile(level, 95)) < -60:
        out["lead_s"] = round(duration, 2)
        return out
    start, stop = int(loud[0]), int(loud[-1]) + 1
    quiet = relative < -30
    gap = longest = 0
    for k in range(start, stop):
        gap = gap + 1 if quiet[k] else 0
        longest = max(longest, gap)
    active = level[start:stop][relative[start:stop] > -30]
    out.update({
        "lead_s": round(start / FRAME_HZ, 2), "tail_s": round(max(0.0, duration - stop / FRAME_HZ), 2),
        "speech_s": round((stop - start) / FRAME_HZ, 2), "max_gap_s": round(longest / FRAME_HZ, 2),
        "active_db": round(float(10 * np.log10(np.mean(10 ** (active / 10)) + 1e-12)), 1) if active.size else -90.0,
    })
    return out


def voiced_ratio(samples, rate: int) -> float:
    """Share of the active speech that is voiced (has a pitch). A real whisper is voiceless: about 0.0-0.3; ordinary
    speech 0.5-0.8. Normalised autocorrelation per 40 ms frame, pitch range 70-400 Hz."""
    import numpy as np

    y = np.asarray(samples, dtype=np.float32)
    size, hop = int(rate * 0.04), int(rate * 0.02)
    if len(y) < size * 3:
        return 0.0
    count = 1 + (len(y) - size) // hop
    frames = np.stack([y[k * hop: k * hop + size] for k in range(count)])
    frames = frames - frames.mean(axis=1, keepdims=True)
    energy = np.sqrt((frames ** 2).mean(axis=1))
    active = energy > max(1e-4, 0.1 * float(np.percentile(energy, 95)))
    if not active.any():
        return 0.0
    frames = frames[active] * np.hanning(size)
    spectrum = np.fft.rfft(frames, n=2 * size, axis=1)
    auto = np.fft.irfft(np.abs(spectrum) ** 2, axis=1)[:, :size]
    auto = auto / (auto[:, :1] + 1e-9)
    low, high = int(rate / 400), int(rate / 70)
    peak = auto[:, low:high].max(axis=1)
    return round(float((peak > 0.45).mean()), 3)


# ── verdict ──────────────────────────────────────────────────────────────


def judge(measures: dict, text: str, transcript: str | None, language: str = "en", *, similarity: float | None = None,
          strong: bool = False, quiet: bool = False, truncated: bool = False, strict_words: bool = False,
          event: str = "", extra_s: float = 0.0, voiced: float | None = None) -> dict:
    """The verdict on one take.

    ``strong``: an intense delivery was asked for (no measure can tell whether it landed: flagged for the ear).
    ``quiet``: whispered or very soft (the speaker measure is meaningless there).
    ``truncated``: the server's runaway guard cut the take.
    ``strict_words``: the take comes from the fast render mode, which can drop words: a doubtful word is a failure.
    ``event``: the take was asked to whisper, laugh or cry (experimental expressive method); ``extra_s`` is the
    length of a forced event before the words; ``voiced`` the voiced share of the speech (for whispers).
    """
    reasons: list[dict] = []

    def add(level: str, code: str, message: str) -> None:
        reasons.append({"level": level, "code": code, "message": message})

    letters = len(re.sub(r"[^\w]", "", text))
    spoken = measures.get("speech_s") or 0.0
    if not measures.get("finite", True) or spoken <= 0.05:
        add("fail", "silent", "The take is silent or damaged.")
    else:
        pace = letters / spoken if spoken else 0.0
        measures = {**measures, "pace_cps": round(pace, 1)}
        if truncated:
            add("fail", "truncated", "The model ran on and the take was cut off.")
        if letters >= 12 and pace > 30:
            add("fail", "too_fast", "Far too short for this text: words are probably missing.")
        elif letters >= 4 and spoken > letters / 4.0 + 6.0 + extra_s:
            add("fail", "runaway", "Far too long for this text: the model added sounds or words.")
        elif letters >= 40 and pace < 6.5:
            add("warn", "slow", "Very slow for this text.")
        if (measures.get("max_gap_s") or 0.0) > MAX_GAP_S:
            add("fail", "hole", f"A {measures['max_gap_s']:.1f} s hole inside the take.")
        if (measures.get("clipped") or 0.0) > 0.02:
            add("warn", "clipping", "The take is clipping.")
    if transcript is not None and not any(r["code"] == "silent" for r in reasons):
        error = text_error(text, transcript, language)
        measures = {**measures, **{k: error[k] for k in ("wer", "cer")}}
        short = error["ref_words"] <= 4
        worst = min(error["wer"], error["cer"] * 2)
        extra = error["hyp_words"] - error["ref_words"]
        if error["added_sounds"] and event not in {"laugh", "cry"}:  # a laugh that was asked for is not an added sound
            add("fail", "added_sound", "The voice added a sound that is not in the text (a laugh, a sigh or a filler).")
        if not transcript.strip():
            add("fail" if not short else "warn", "no_words", "No words were recognised in the take.")
        elif extra > max(3, error["ref_words"]):
            add("fail", "extra_words", "The take contains words that are not in the text.")
        elif short:
            if worst > 0.5:
                add("warn", "words", "The words may be off (a short line; the recogniser is unreliable here).")
        elif worst > 0.3:
            add("fail", "words", "Words are missing or wrong.")
        elif worst > 0.12:
            add("fail" if strict_words else "warn", "words", "A word may be off.")
    if similarity is not None:
        measures = {**measures, "speaker": similarity}
        if similarity < SPEAKER_FLOOR and not quiet and (measures.get("speech_s") or 0.0) >= SPEAKER_MIN_SPEECH_S:
            add("warn", "speaker", "May not sound like the cast voice.")
    if event == "whisper" and voiced is not None:
        measures = {**measures, "voiced": voiced}
        if voiced > 0.4:
            add("warn", "not_whispered", "Sounds voiced rather than whispered.")
    level = "fail" if any(r["level"] == "fail" for r in reasons) else ("warn" if reasons else "ok")
    if event and level != "fail":
        add("ear", "expressive", {"whisper": "A whisper", "laugh": "A laugh", "cry": "Crying"}.get(event, "An expressive take")
            + " by the experimental expressive method: listen before you keep it.")
    elif strong and level != "fail":
        add("ear", "delivery", "A strong delivery: only your ears can tell whether it landed.")
    return {"level": level, "reasons": reasons, "measures": measures}


def rank(candidates: list[dict]) -> list[dict]:
    """Order takes of one line for the automatic pick: failures last, then fewer warnings, then closer words,
    then closer to the cast voice. It removes failures; it does not claim to find the best performance."""
    order = {"ok": 0, "warn": 1, "fail": 2}

    def key(take: dict):
        verdict = take.get("screen") or {}
        measures = verdict.get("measures") or {}
        warnings = sum(1 for r in verdict.get("reasons", []) if r["level"] == "warn")
        return (order.get(verdict.get("level"), 1), warnings, measures.get("wer", 0.0) or 0.0, -(measures.get("speaker") or 0.0))

    return sorted(candidates, key=key)
