"""Montage: picked takes -> one piece, deterministically.

The cut of the North-Star production as a function (harvest 2026-11-25, 1.1 "the montage" and idea I3): trim the
silence around every take, level each take by its *active speech* towards a target for its register (raw take
levels span 28 dB), place it after a gap that follows the text's structure, bring the whole piece to a loudness
target and catch peaks with a soft-knee limiter instead of rescaling. Returns the audio and a cue sheet: the single
source every export (manifest, subtitles, stems, video) is derived from, so they cannot disagree with the audio.

numpy only (imported lazily); WAV files are written with the standard library.
"""

from __future__ import annotations

import io
import re
import wave

TARGET_DB = {"narration": -23.0, "speech": -22.5, "tag": -24.0, "heading": -22.5}
REGISTER_DB = {"whisper": -6.5, "soft": -2.0, "sad": -1.0, "loud": 2.5, "shout": 3.5}
PIECE_ACTIVE_DB = -19.0  # active-speech level of the finished piece (about -16 LUFS for mono speech)
LEAD_IN_S = 0.25
LEAD_OUT_S = 0.6
TEMPO_FACTOR = {"relaxed": 1.3, "natural": 1.0, "brisk": 0.7, "heated": 0.45}
# How a line comes in after the one before (director.ENTRIES). The number is the default ``entry_ms``:
# latch - the pause; overlap and interrupt - how far the line reaches back into the end of the one before;
# together - the delay after the other line starts.
ENTRY_MS = {"latch": 40, "overlap": 380, "interrupt": 220, "together": 0}
INTERRUPT_HOLD_S = 0.14  # an interrupted voice runs on this long under the one that cuts in, then stops
INTERRUPT_FADE_S = 0.06

# Played dialogue (ADR-0015, experimental): turns are timed from word to word, not from file edge to file edge.
# Measured on a real production (L-2026-11-67): a "latch" asked for 40 ms and was heard after 273 ms (121-1001),
# an ordinary turn asked for 230-300 ms and was heard after 506 ms, because a take carries a soft start and a
# tail the listener does not hear as speech. ``beat`` exists only here: a held moment before a line.
# Heard by the owner on 2026-11-29: better in the quarrel and at the turn of the scene, but some turns too fast, a
# calm opening a little rushed, the interrupted voice talking on too long and too softly. Hence: a latch that is
# still a latch but not a collision, a tempo table of its own with a floor (a turn of 135 ms from word to word was
# too fast; the classic mix was heard at about 250 ms more than it asked for, and part of that room was wanted), and
# a short, firm run-on. None of these numbers is proven; they are what the next listening comparison tests.
PLAYED_ENTRY_MS = {**ENTRY_MS, "latch": 80, "beat": 900}
PLAYED_TEMPO_FACTOR = {"relaxed": 1.5, "natural": 1.2, "": 1.2, "brisk": 0.8, "heated": 0.6}
PLAYED_TURN_FLOOR_MS = 200   # an ordinary turn is never quicker than this from word to word (a latch is asked for)
# Heard twice on 2026-11-29: after the "Nein." that cut him off, the interrupted speaker answered too quickly - "he
# would collect himself first". That is true of a hesitant character and wrong for a real exchange of blows, so
# the mix has no standing rule: the director decides (a ``beat`` on the line, or a latch when the character fires
# back). The mix only knows how long such a moment is: a beat of a speaker who was just cut off is this short.
PLAYED_RECOVER_MS = 500
EDGE_LEAD_S, EDGE_TAIL_S = 0.05, 0.10  # where the speech sits in a trimmed take whose words are not known (trim's padding)
# A line that is interrupted and was rendered with a continuation nobody is meant to hear (a "run-on" take): the
# voice is in full flow at the last word of the text, runs on under the voice that cuts in and gives way.
RUNON_AFTER_ENTRY_S = 0.30   # it keeps talking at least this long after the other voice has started ...
RUNON_PAST_TEXT_S = 0.08     # ... and at least this far past the last word of the text: then it stops (the default).
RUNON_MAX_S = 0.65           # Never further than this past the text, whatever is asked: never heard as a sentence
RUNON_FADE_S = 0.05
RUNON_YIELD = 0.35           # giving way: down to -9 dB while it runs on
# ``runon.hold == "word"``: a voice that holds the floor runs on to the end of the next word (within RUNON_MAX_S) -
# the first version's behaviour, heard as "sometimes almost better" for a heated debate and too long as a rule.
RUNON_SAFE_FADE_S = 0.03     # a run-on take nobody interrupts ends right after the last word of the text


def active_db(samples, rate: int) -> float:
    import numpy as np

    frame = max(1, int(rate * 0.02))
    n = len(samples) // frame
    if n < 2:
        return -60.0
    rms = np.sqrt(np.mean(samples[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    active = rms[rms > max(1e-4, 0.1 * float(np.median(rms)))]
    return float(20 * np.log10(np.sqrt(np.mean(active ** 2)) + 1e-9)) if active.size else -60.0


def trim(samples, rate: int, pad_s: float = 0.05):
    """Cut silence at both ends (38 dB below the loud parts, so breaths and soft endings stay); 8 ms edge fades."""
    import numpy as np

    hop = max(1, int(rate * 0.01))
    n = len(samples) // hop
    if n < 10:
        return samples, 0.0
    level = 20 * np.log10(np.sqrt(np.mean(samples[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    loud = np.where(level > np.percentile(level, 95) - 38.0)[0]
    if loud.size == 0:
        return samples, 0.0
    start = max(int(loud[0]) * hop - int(pad_s * rate), 0)
    stop = min((int(loud[-1]) + 1) * hop + int(pad_s * 2 * rate), len(samples))
    out = samples[start:stop].copy()
    fade = min(int(0.008 * rate), len(out) // 4)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        out[:fade] *= ramp
        out[-fade:] *= ramp[::-1]
    return out, start / rate


def played_turn_ms(previous: dict | None, current: dict, pace: float = 1.0) -> int:
    """The pause of an ordinary turn in played timing, from the last word to the first word: the classic table read
    with the played tempo factors, never below the floor. A pause the user set is taken as it is; a line directed as
    quiet, soft or sad does not rush in, however quick the scene is around it."""
    if current.get("gap_ms") is not None:
        return gap_ms(previous, current, pace)
    quick = PLAYED_TEMPO_FACTOR.get(current.get("tempo") or "", 1.0) < 1.0
    calm = quick and current.get("register") in {"soft", "sad", "whisper"}
    turn = gap_ms(previous, {**current, "tempo": "natural"} if calm else current, pace, PLAYED_TEMPO_FACTOR)
    return max(turn, PLAYED_TURN_FLOOR_MS + int(current.get("stage_pause_ms") or 0))


def gap_ms(previous: dict | None, current: dict, pace: float = 1.0, tempo_factor: dict | None = None) -> int:
    """The pause before ``current``. Items carry ``paragraph``, ``scene``, ``speaker``, ``role``, ``kind``, ``text``."""
    if current.get("gap_ms") is not None:
        return max(0, int(current["gap_ms"]))
    if previous is None:
        return 0
    if current.get("scene") != previous.get("scene"):
        gap = 1300
    elif previous.get("role") == "heading" or current.get("role") == "heading":
        gap = 950
    elif current.get("paragraph") == previous.get("paragraph"):
        if current.get("speaker") == previous.get("speaker"):
            gap = 260  # one voice carrying on: a beat, not a turn
        elif current.get("role") == "tag":
            gap = 150  # "...," said Alice: the tag belongs to the line
        elif previous.get("role") == "tag":
            gap = 230
        else:
            gap = 300
    else:
        short = len(previous.get("text") or "") < 60 and len(current.get("text") or "") < 60
        both_speech = previous.get("role") == "speech" and current.get("role") == "speech"
        gap = 330 if (short and both_speech) else (430 if both_speech else 560)
    if current.get("speaker") != previous.get("speaker") and current.get("scene") == previous.get("scene") \
            and current.get("role") == "speech" and previous.get("role") == "speech":
        gap = int(gap * (tempo_factor or TEMPO_FACTOR).get(current.get("tempo") or "", 1.0))  # a heated scene does not wait
    tail = (previous.get("text") or "").rstrip("\"'”’»« ")
    if tail.endswith(("—", "–", "-")) and previous.get("role") == "speech":
        gap = min(gap, 120)  # cut off mid-sentence: the next voice comes in at once
    elif tail.endswith(("…", "...")):
        gap += 220
    elif tail.endswith("?") and current.get("speaker") != previous.get("speaker"):
        gap += 60
    return int(gap * pace) + int(current.get("stage_pause_ms") or 0)


_PAUSE_WORDS = re.compile(r"\b(pause|pauses|silence|silent|beat|waits?|stille|schweig\w*|z\u00f6gert|wartet)\b", re.IGNORECASE)
_LONG_WORDS = re.compile(r"\b(long|longer|lange|l\u00e4ngere|uncomfortable|endless)\b", re.IGNORECASE)


_BEAT_WORDS = re.compile(r"\b(settles?|hesitat\w*|moment|catches|considers?|thinks?|looks? (?:around|away|up|down)|sighs?|z\u00f6gernd|\u00fcberlegt|moment)\b", re.IGNORECASE)


def stage_pause_ms(text: str) -> int:
    """Extra silence a stage direction asks for: \"(A pause.)\" is a pause, \"(A longer pause.)\" a longer one."""
    if not _PAUSE_WORDS.search(text):
        return 600 if _BEAT_WORDS.search(text) else 0
    return 1700 if _LONG_WORDS.search(text) else 1000


def target_db(item: dict) -> float:
    base = TARGET_DB.get(item.get("role") or "speech", -22.5)
    return base + REGISTER_DB.get(item.get("register") or "", 0.0)


def register_of(direction: dict | None) -> str:
    """A coarse loudness register from a direction (for levelling only; the delivery itself is the model's)."""
    if not direction:
        return ""
    if direction.get("event") == "whisper":
        return "whisper"
    words = f"{direction.get('emotion', '')} {direction.get('instruct', '')}".lower()
    words = _NEGATED.sub(" ", words)  # "rather than a shout" is not a shout
    if any(w in words for w in ("whisper", "under her breath", "under his breath", "hushed", "barely audible")):
        return "whisper"
    if any(w in words for w in ("scream", "shout", "yell", "bellow", "roar", "top of")):
        return "shout"
    if int(direction.get("intensity") or 0) >= 4 and any(w in words for w in ("angry", "furious", "loud", "outrage", "indignant", "excited", "triumphant", "panic")):
        return "loud"
    if any(w in words for w in ("soft", "gentle", "quiet", "murmur", "mutter", "sleepy", "drowsy", "tender")):
        return "soft"
    if any(w in words for w in ("sad", "mournful", "tearful", "sob", "grief", "weary")):
        return "sad"
    return ""


_NEGATED = re.compile(r"\b(?:rather than|instead of|not|never|without|no|nor|less than|short of|stopping short of)\s+(?:(?:a|an|the|any|quite|really|to)\s+)*[\w-]+")


def limit(samples, knee: float = 0.7, ceiling: float = 0.89):
    """Soft-knee limiter: speech keeps its absolute level, only peaks are rounded (ceiling about -1 dBFS)."""
    import numpy as np

    out = samples.copy()
    over = np.abs(out) > knee
    out[over] = np.sign(out[over]) * (knee + (ceiling - knee) * np.tanh((np.abs(out[over]) - knee) / (ceiling - knee)))
    return out


def is_turn(previous: dict | None, current: dict) -> bool:
    """One character answering another inside a scene: the transitions played dialogue times from word to word."""
    return (previous is not None and previous.get("role") == "speech" and current.get("role") == "speech"
            and previous.get("speaker") != current.get("speaker") and previous.get("scene") == current.get("scene"))


def faded(samples, fade: int):
    import numpy as np

    out = samples.copy()
    ramp = min(fade, len(out))
    if ramp > 0:
        out[len(out) - ramp:] *= np.linspace(1.0, 0.0, ramp, dtype=np.float32)
    return out


def _place_played(item: dict, previous: dict | None, gained, cut_start: int, offset: float, rate: int, pace: float, cursor: int,
                  pieces: list, cues: list, marks: list):
    """Where a piece goes in played timing: ``(start, file gap in ms, entry, mark, extra cue fields)``.

    A turn between two characters and every entry are placed from word to word; anything else (narration, tags, one
    voice carrying on) keeps the classic placement after the end of the piece before.
    """
    n = len(gained)

    def inside(seconds) -> int:  # a time of the take -> a sample of the trimmed piece
        return min(n, max(0, round((float(seconds) - cut_start / rate - offset) * rate)))

    lead = inside(item["speech_start_s"]) if item.get("speech_start_s") is not None else min(n, int(EDGE_LEAD_S * rate))
    speech_end = inside(item["speech_end_s"]) if item.get("speech_end_s") is not None else n - int(EDGE_TAIL_S * rate)
    speech_end = min(n, max(speech_end, lead))
    mark = {"lead": lead, "speech_end": speech_end, "placed": gained, "full": None, "stops": [], "speaker": item.get("speaker")}
    runon = item.get("runon")
    if runon is not None:
        # the continuation is not part of the piece: by default the take ends right after the last word of its text
        safe = int(RUNON_SAFE_FADE_S * rate)
        mark["placed"] = faded(gained[: min(n, speech_end + safe)], safe)
        if not runon.get("unsure"):
            mark.update(full=gained, stops=sorted(inside(t) for t in runon.get("stops") or []), hold=runon.get("hold"))
    entry = item.get("entry") if (pieces and item.get("entry") in PLAYED_ENTRY_MS) else None
    if not pieces or (entry is None and not is_turn(previous, item)):
        gap = gap_ms(previous, item, pace) + int(item.get("music_pause_ms") or 0)
        return cursor + int(gap / 1000 * rate), gap, None, mark, {}
    prev_start, prev = pieces[-1][0], marks[-1]
    prev_end = prev_start + len(pieces[-1][1])
    prev_speech_start, prev_speech_end = prev_start + prev["lead"], prev_start + prev["speech_end"]
    if entry is None:
        speech_at = prev_speech_end + int((played_turn_ms(previous, item, pace) + int(item.get("music_pause_ms") or 0)) / 1000 * rate)
    else:
        ms = PLAYED_ENTRY_MS[entry] if item.get("entry_ms") is None else max(0, int(item["entry_ms"]))
        just_cut_off = len(cues) >= 2 and cues[-2].get("cut_off") and cues[-1].get("entry") == "interrupt" and marks[-2]["speaker"] == item.get("speaker")
        if entry == "beat" and item.get("entry_ms") is None and just_cut_off:
            ms = PLAYED_RECOVER_MS  # collecting oneself after being cut off: a short moment, not a dramatic silence
        reach = int(ms / 1000 * rate)
        if entry == "latch" and previous.get("role") != "speech":
            # right on a narrator's tag (", she asked."): as close as the classic mix puts it - the reply answers
            # the question before the tag, and from word to word it would trip over the narrator
            speech_at = prev_end + reach + lead
        elif entry in ("latch", "beat"):
            speech_at = prev_speech_end + reach
        elif entry == "together":
            speech_at = prev_speech_start + reach
        else:  # overlap, interrupt: into the end of the line before, never into its first words
            speech_at = max(prev_speech_end - reach, prev_speech_start + int(0.15 * (prev_speech_end - prev_speech_start)))
    start = max(0, speech_at - lead)
    speech_at = start + lead
    if entry == "interrupt":
        _give_way(pieces, cues, marks, speech_at, rate)
    return start, round((start - prev_end) / rate * 1000), entry, mark, {"heard_gap_ms": round((speech_at - prev_speech_end) / rate * 1000)}


def _give_way(pieces: list, cues: list, marks: list, speech_at: int, rate: int) -> None:
    """An interruption in played timing: the voice before stops shortly after the other one has started to speak.

    A run-on take keeps talking into its unheard continuation for a moment while it gives way in level (to the end
    of the next word only when it holds the floor); any other take is cut ``INTERRUPT_HOLD_S`` after the entry, as in
    the classic timing.
    """
    import numpy as np

    prev_start, placed = pieces[-1]
    prev = marks[-1]
    boundary = prev_start + prev["speech_end"]
    if prev["full"] is not None:
        full = prev["full"]
        latest = boundary + int(RUNON_MAX_S * rate)
        earliest = min(latest, max(boundary + int(RUNON_PAST_TEXT_S * rate), speech_at + int(RUNON_AFTER_ENTRY_S * rate)))
        holds = prev.get("hold") == "word"  # a voice that holds the floor: to the end of the next word
        word_ends = [prev_start + s + int(0.03 * rate) for s in prev["stops"] if holds and earliest <= prev_start + s + int(0.03 * rate) <= latest]
        stop = min(word_ends[0] if word_ends else earliest, prev_start + len(full))
        kept = full[: stop - prev_start].copy()
        begin = min(len(kept), max(0, speech_at - prev_start))
        if len(kept) > begin:
            kept[begin:] *= np.linspace(1.0, RUNON_YIELD, len(kept) - begin, dtype=np.float32)
        kept = faded(kept, int(RUNON_FADE_S * rate))
        cues[-1]["runon_s"] = round(max(0, stop - boundary) / rate, 3)
    else:
        stop = speech_at + int(INTERRUPT_HOLD_S * rate)
        if stop >= prev_start + len(placed):
            return
        kept = faded(placed[: max(0, stop - prev_start)], max(1, int(INTERRUPT_FADE_S * rate)))
    pieces[-1] = (prev_start, kept)
    prev["placed"] = kept
    cues[-1]["end"] = round((prev_start + len(kept)) / rate, 3)
    cues[-1]["cut_off"] = True


def assemble(items: list[dict], *, rate: int | None = None, pace: float = 1.0, level: bool = True, head_s: float = 0.0, tail_s: float = 0.0,
             timing: str = "classic"):
    """Montage of ``items`` in order.

    Each item: ``{"id", "samples", "rate", "speaker", "role", "paragraph", "scene", "text", "register"?, "gap_ms"?,
    "trim_start_s"?, "trim_end_s"?, "entry"?, "entry_ms"?, "tempo"?, "music_pause_ms"?}``. ``head_s``/``tail_s``: room
    for music before the first and after the last words. Returns ``(samples, rate, cues)``; a cue is
    ``{"id", "start", "end", "gap_ms", "gain_db", "take_offset_s", "entry"?, "cut_off"?}`` in seconds of the piece.

    ``timing="played"`` (experimental, ADR-0015): turns between characters and every entry are placed from the last
    word of one line to the first word of the next. Items may then carry ``speech_start_s`` / ``speech_end_s`` (seconds
    of the take: its first word and the last word of its *text*) and ``runon`` (``{"stops": [seconds of the take
    where a word of the unheard continuation ends]}``); a take with ``runon`` is never heard past ``RUNON_MAX_S``
    after ``speech_end_s``, whoever follows it. Cues gain ``speech_start``, ``speech_end`` and, on a turn,
    ``heard_gap_ms``. Everything else, and every item in the default ``classic`` timing, is placed as before.
    """
    import numpy as np

    rate = rate or (items[0]["rate"] if items else 24000)
    played = timing == "played"
    pieces, cues = [], []
    marks: list[dict] = []  # played timing: where the speech sits in each placed piece
    cursor = int((LEAD_IN_S + head_s) * rate)
    previous = None
    fade = max(1, int(INTERRUPT_FADE_S * rate))
    for item in items:
        samples = np.asarray(item["samples"], dtype=np.float32)
        if item["rate"] != rate:
            samples = _resample(samples, item["rate"], rate)
        cut_start = int(float(item.get("trim_start_s") or 0.0) * rate)
        cut_end = len(samples) - int(float(item.get("trim_end_s") or 0.0) * rate)
        samples = samples[max(0, cut_start): max(cut_start, cut_end)]
        trimmed, offset = trim(samples, rate)
        if not len(trimmed):
            continue
        gain = 10 ** ((target_db(item) - active_db(trimmed, rate)) / 20) if level else 1.0
        gain = float(min(gain, 10 ** (18 / 20)))  # never lift a near-silent take by more than 18 dB
        if played:
            start, gap, entry, mark, extra = _place_played(item, previous, trimmed * gain, cut_start, offset, rate, pace, cursor, pieces, cues, marks)
            pieces.append((start, mark["placed"]))
            marks.append(mark)
            cues.append({"id": item["id"], "start": round(start / rate, 3), "end": round((start + len(mark["placed"])) / rate, 3),
                         "gap_ms": gap, "gain_db": round(20 * float(np.log10(gain + 1e-9)), 1),
                         "take_offset_s": round(cut_start / rate + offset, 3), **({"entry": entry} if entry else {}),
                         "speech_start": round((start + mark["lead"]) / rate, 3), "speech_end": round((start + mark["speech_end"]) / rate, 3), **extra})
            cursor = max(int((LEAD_IN_S + head_s) * rate), *(s + len(x) for s, x in pieces))
            previous = item
            continue
        entry = item.get("entry") if (pieces and item.get("entry") in ENTRY_MS) else None
        if entry is None:
            gap = gap_ms(previous, item, pace) + int(item.get("music_pause_ms") or 0)
            start = cursor + int(gap / 1000 * rate)
        else:
            # a line that comes in on, over or into the one before (dialogue dynamics, ADR-0011)
            ms = ENTRY_MS[entry] if item.get("entry_ms") is None else max(0, int(item["entry_ms"]))
            prev_start, prev_samples = pieces[-1]
            prev_end = prev_start + len(prev_samples)
            if entry == "latch":
                start = prev_end + int(ms / 1000 * rate)
            elif entry == "together":
                start = prev_start + int(ms / 1000 * rate)
            else:
                start = prev_end - min(int(ms / 1000 * rate), int(0.85 * len(prev_samples)))
                stop = start + int(INTERRUPT_HOLD_S * rate)
                if entry == "interrupt" and stop < prev_end:
                    # the interrupted voice stops shortly after the other cuts in, with a short fade, never a click
                    kept = prev_samples[: stop - prev_start].copy()
                    ramp = min(fade, len(kept))
                    kept[len(kept) - ramp:] *= np.linspace(1.0, 0.0, ramp, dtype=np.float32)
                    pieces[-1] = (prev_start, kept)
                    cues[-1]["end"] = round(stop / rate, 3)
                    cues[-1]["cut_off"] = True
                    cursor = max(int((LEAD_IN_S + head_s) * rate), *(s + len(x) for s, x in pieces))
            gap = round((start - prev_end) / rate * 1000)
        pieces.append((start, trimmed * gain))
        cues.append({"id": item["id"], "start": round(start / rate, 3), "end": round((start + len(trimmed)) / rate, 3),
                     "gap_ms": gap, "gain_db": round(20 * float(np.log10(gain + 1e-9)), 1),
                     "take_offset_s": round(cut_start / rate + offset, 3), **({"entry": entry} if entry else {})})
        cursor = max(cursor, start + len(trimmed))
        previous = item
    cursor = max([cursor, *(s + len(x) for s, x in pieces)])
    total = cursor + int((LEAD_OUT_S + tail_s) * rate)
    out = np.zeros(total, dtype=np.float32)
    for start, samples in pieces:
        out[start: start + len(samples)] += samples
    if level and pieces:
        master = 10 ** ((PIECE_ACTIVE_DB - active_db(out, rate)) / 20)
        out *= float(min(max(master, 0.25), 4.0))
        for cue in cues:
            cue["gain_db"] = round(cue["gain_db"] + 20 * float(np.log10(min(max(master, 0.25), 4.0))), 1)
    return limit(out), rate, cues


def _resample(samples, source: int, target: int):
    import numpy as np

    if source == target or not len(samples):
        return samples
    positions = np.arange(0, len(samples), source / target)
    return np.interp(positions, np.arange(len(samples)), samples).astype(np.float32)


def wav_bytes(samples, rate: int) -> bytes:
    import numpy as np

    pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


def envelope(samples, rate: int, points: int = 600) -> list[float]:
    """A coarse peak envelope (0..1) for drawing the piece."""
    import numpy as np

    if not len(samples):
        return []
    size = max(1, len(samples) // points)
    n = len(samples) // size
    peaks = np.max(np.abs(samples[: n * size].reshape(n, size)), axis=1)
    return [round(float(v), 3) for v in peaks / (float(peaks.max()) + 1e-9)]
