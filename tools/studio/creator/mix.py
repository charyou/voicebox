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

# Natural timing (ADR-0017): every pause is the silence that is *heard* - from the end of the audible speech of one
# take to the start of the audible speech of the next - and how long it is follows from what happens there.
#
# Why (L-2026-11-70, measured on an 18-minute production, the same 452 takes mixed three ways): the classic mix
# timed file edges, so its pauses were what it asked for plus about 130 ms of the takes' own soft edges (an ordinary
# turn 360 ms of silence, a "latch" 153 ms). The first word-anchored mix ("played", ADR-0015) asked for the classic
# numbers from word to word - but a word's aligned end lies some 60 ms before the voice is gone and its start some
# 30 ms after the voice is there, and the edges were gone too: an ordinary turn kept 174 ms of silence, 38 % of all
# turns touched or overlapped audibly, three numbers covered 82 % of the turns, and the narration around them kept
# its 680 ms. Precise on a measure nobody hears, and rushed for the ear. Hence here:
#   - anchors are acoustic (``speech_span``), found in the take itself: no aligner, no server, the same on every
#     machine; word times are needed only where a line is cut inside its words (a run-on take);
#   - one table for every transition, in heard milliseconds, set where the listening verdicts were: the classic
#     mix's medians for narration and ordinary conversation, the repaired played mix for quarrels, held moments and
#     interruptions (L-2026-11-67);
#   - a turn is shaped by its context - the tempo of the exchange, the weight of the line before, a short reply, a
#     quiet or a loud line, how fast both lines were actually spoken - so pauses vary with the scene, not with a
#     take's padding and not by rote;
#   - a latch is quick relative to the exchange it is in: almost touching in a quarrel, a prompt answer elsewhere.
# None of the numbers is proven by ear yet; ``natural_pause`` returns its reasons so every pause can be explained.
SPEECH_DROP_DB = 30.0          # heard speech: within this many dB of the take's loud level (its 95th percentile)
NATURAL_MS = {"scene": 1400, "heading": 1050, "paragraph": 680, "after_tag": 600, "own_paragraph": 520, "turn": 500,
              "inline": 420, "carries_on": 380, "tag_inline": 350, "tag": 260}
NATURAL_TEMPO = {"relaxed": 1.25, "natural": 1.0, "": 1.0, "brisk": 0.85, "heated": 0.36}
NATURAL_CALM_TEMPO = 0.7       # a line directed as quiet inside a quick exchange: not at its tempo, not out of it
NATURAL_TURN_FLOOR_MS = 120    # an ordinary turn never leaves less silence than this (a latch is asked for)
NATURAL_ENTRY_MS = {"overlap": 380, "interrupt": 220, "together": 0, "beat": 820}
NATURAL_LATCH_SHARE, NATURAL_LATCH_MS = 0.35, (40, 200)  # a latch: this share of the ordinary pause at that spot
NATURAL_TAG_LATCH_SHARE, NATURAL_TAG_LATCH_MS = 0.5, (60, 250)  # right on a narrator's tag: the tag must be over
# A speaker who was just cut off and is the next to speak: the director decides whether he fires back (latch) or
# collects himself (beat); such a beat is this short (heard and chosen by the owner, L-2026-11-67).
NATURAL_RECOVER_MS = 420
CALM_REGISTERS = frozenset({"soft", "sad", "whisper"})
ENTRIES = frozenset({"latch", "overlap", "interrupt", "together", "beat"})
REACHING = frozenset({"overlap", "interrupt", "together"})  # entries that come in while the line before is heard
RATE_MIN_LETTERS, RATE_MIN_LINES = 15, 3   # how fast a line was spoken counts only with enough of it, and of its voice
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


def speech_span(samples, rate: int) -> tuple[int, int]:
    """Where the heard speech begins and ends in a take, in samples: the first and the last stretch within
    ``SPEECH_DROP_DB`` of the take's loud level. A single loud frame is a click, not speech. Against the forced
    alignment of 442 real takes the end found here lies 61 ms (median; quartiles 31 and 97) after the end of the last
    word and the start 31 ms before the first word: the voice's own onset and decay, which a listener hears."""
    import numpy as np

    hop = max(1, int(rate * 0.005))
    n = len(samples) // hop
    if n < 8:
        return 0, len(samples)
    level = 20 * np.log10(np.sqrt(np.mean(np.asarray(samples[: n * hop], dtype=np.float32).reshape(n, hop) ** 2, axis=1)) + 1e-9)
    loud = level > np.percentile(level, 95) - SPEECH_DROP_DB
    pairs = np.where(loud[:-1] & loud[1:])[0]
    if not pairs.size:
        return 0, len(samples)
    return int(pairs[0]) * hop, min(len(samples), (int(pairs[-1]) + 2) * hop)


def natural_pause(previous: dict | None, current: dict, pace: float = 1.0) -> tuple[int, list[str]]:
    """The silence heard before ``current`` in natural timing and why: ``(ms, reasons)``.

    Items carry what ``gap_ms`` reads, plus ``tempo`` (of the exchange the line is in), ``register`` and, when the
    takes allow it, ``rel_rate`` (how fast the line was spoken against its voice's own median: 1.0 is usual). The
    structure of the text sets the base; only a turn between two characters is shaped by its context. A pause the
    user set is taken as it is.
    """
    if current.get("gap_ms") is not None:
        return max(0, int(current["gap_ms"])), ["set"]
    if previous is None:
        return 0, []
    turn = is_turn(previous, current)
    speech = previous.get("role") == "speech" and current.get("role") == "speech"
    if current.get("scene") != previous.get("scene"):
        basis = "scene"
    elif previous.get("role") == "heading" or current.get("role") == "heading":
        basis = "heading"
    elif turn:
        basis = "turn"
    elif current.get("paragraph") == previous.get("paragraph"):
        basis = ("carries_on" if current.get("speaker") == previous.get("speaker") else "tag" if current.get("role") == "tag"
                 else "tag_inline" if previous.get("role") == "tag" else "inline")
    else:
        basis = "own_paragraph" if speech else "after_tag" if (previous.get("role") == "tag" and current.get("role") == "speech") else "paragraph"
    pause, why = float(NATURAL_MS[basis]), [basis]
    if turn:
        tempo = current.get("tempo") or ""
        factor = NATURAL_TEMPO.get(tempo, 1.0)
        calm = current.get("register") in CALM_REGISTERS
        if factor != 1.0:
            why.append(tempo)
        pause *= max(factor, NATURAL_CALM_TEMPO) if calm else factor  # a quiet line does not rush into a quarrel
        # the weight of the line before: a quick remark is answered sooner than a long statement
        pause *= 0.88 + 0.24 * min(1.0, max(0.0, (len(previous.get("text") or "") - 20) / 140))
        if len((current.get("text") or "").split()) <= 2:
            pause *= 0.88
            why.append("short reply")
        if calm:
            pause *= 1.12
            why.append("quiet line")
        elif current.get("register") in {"loud", "shout"}:
            pause *= 0.85
            why.append("loud line")
    if basis not in {"scene", "heading"}:
        rates = [float(item["rel_rate"]) for item in (previous, current) if item.get("rel_rate")]
        if rates:
            # pauses follow the performance: lines spoken slowly are given room, quick ones are answered quickly
            mean = 1.0
            for value in rates:
                mean *= value
            follow = min(1.15, max(0.88, (mean ** (1 / len(rates))) ** -0.6))
            pause *= follow
            if abs(follow - 1.0) >= 0.04:
                why.append("spoken slowly" if follow > 1.0 else "spoken quickly")
    if turn:
        pause = max(pause, NATURAL_TURN_FLOOR_MS)
    tail = (previous.get("text") or "").rstrip("\"'”’»« ")
    if tail.endswith(("—", "–", "-")) and previous.get("role") == "speech":
        pause = min(pause, 90)  # cut off mid-sentence: the next voice comes in at once
        why.append("cut off")
    elif tail.endswith(("…", "...")):
        pause += 250  # a line that trails off is left hanging for a moment
        why.append("trails off")
    stage = int(current.get("stage_pause_ms") or 0)
    if stage:
        why.append("stage direction")
    return int(pause * pace) + stage, why


def gap_ms(previous: dict | None, current: dict, pace: float = 1.0) -> int:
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
        gap = int(gap * TEMPO_FACTOR.get(current.get("tempo") or "", 1.0))  # a heated scene does not wait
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


def _rel_rates(prepared: list[dict], rate: int) -> None:
    """How fast each line was spoken against its voice's own median (letters per second of heard speech): ``rel_rate``
    on the item, only for lines long enough to say and voices with enough of them."""
    import numpy as np

    by_speaker: dict = {}
    for entry in prepared:
        letters = sum(ch.isalnum() for ch in entry["item"].get("text") or "")
        seconds = (entry["speech_end"] - entry["lead"]) / rate
        if letters >= RATE_MIN_LETTERS and seconds > 0.3:
            entry["cps"] = letters / seconds
            by_speaker.setdefault(entry["item"].get("speaker"), []).append(entry["cps"])
    for entry in prepared:
        values = by_speaker.get(entry["item"].get("speaker")) or []
        if entry.get("cps") and len(values) >= RATE_MIN_LINES:
            entry["item"] = {**entry["item"], "rel_rate": round(entry["cps"] / float(np.median(values)), 3)}


def _another_voice(mark: dict, item: dict) -> bool:
    """Whether a placed piece is a line of another character in the same scene: what a line can come in over."""
    return mark["role"] == "speech" and mark["speaker"] != item.get("speaker") and mark["scene"] == item.get("scene")


def _assemble_natural(items: list[dict], rate: int, pace: float, level: bool, head_s: float):
    """Natural timing (ADR-0017): ``(pieces, cues)``. Every piece is placed by its heard speech: the pause before a
    line is the silence between the last audible speech so far and the line's own first sound."""
    import numpy as np

    prepared = []
    for item in items:
        samples = np.asarray(item["samples"], dtype=np.float32)
        if item["rate"] != rate:
            samples = _resample(samples, item["rate"], rate)
        cut_start = int(float(item.get("trim_start_s") or 0.0) * rate)
        cut_end = len(samples) - int(float(item.get("trim_end_s") or 0.0) * rate)
        trimmed, offset = trim(samples[max(0, cut_start): max(cut_start, cut_end)], rate)
        if not len(trimmed):
            continue
        gain = 10 ** ((target_db(item) - active_db(trimmed, rate)) / 20) if level else 1.0
        gain = float(min(gain, 10 ** (18 / 20)))  # never lift a near-silent take by more than 18 dB
        gained = trimmed * gain
        n = len(gained)
        lead, speech_end = speech_span(gained, rate)
        if item.get("speech_end_s") is not None:
            # a run-on take: the end of its written words is known from its word times; the rest is never the piece
            speech_end = min(n, max(lead, round((float(item["speech_end_s"]) - cut_start / rate - offset) * rate)))
        prepared.append({"item": item, "gained": gained, "gain": gain, "lead": lead, "speech_end": speech_end,
                         "shift": cut_start / rate + offset})
    _rel_rates(prepared, rate)

    origin = int((LEAD_IN_S + head_s) * rate)
    pieces, cues, marks = [], [], []
    previous = None
    for entry in prepared:
        item, gained, lead, speech_end = entry["item"], entry["gained"], entry["lead"], entry["speech_end"]
        n = len(gained)
        mark = {"lead": lead, "speech_end": speech_end, "placed": gained, "full": None, "stops": [], "speaker": item.get("speaker"),
                "role": item.get("role"), "scene": item.get("scene")}
        runon = item.get("runon")
        if runon is not None:
            # the continuation is not part of the piece: by default the take ends right after the last word of its text
            safe = int(RUNON_SAFE_FADE_S * rate)
            mark["placed"] = faded(gained[: min(n, speech_end + safe)], safe)
            if not runon.get("unsure"):
                stops = sorted(min(n, max(0, round((float(t) - entry["shift"]) * rate))) for t in runon.get("stops") or [])
                mark.update(full=gained, stops=stops, hold=runon.get("hold"))
        how = item.get("entry") if (pieces and item.get("entry") in ENTRIES) else None
        extra_ms = int(item.get("music_pause_ms") or 0)
        target = len(pieces) - 1  # the line an entry that reaches back refers to
        if how in REACHING and not _another_voice(marks[target], item):
            # nobody talks over the narrator or over himself. "No," James says. "Yes," I say at the same time: the entry
            # means the line the tag belongs to; where there is no such line, the entry is a quick one
            if how == "together" and marks[target]["role"] == "tag" and target >= 1 and _another_voice(marks[target - 1], item):
                target -= 1
            else:
                how = "latch"
        if not pieces:
            start, heard, why = origin, 0, []
        else:
            prev_start, prev = pieces[target][0], marks[target]
            prev_speech_start, prev_speech_end = prev_start + prev["lead"], prev_start + prev["speech_end"]
            # the last audible speech so far (a short reaction over a long line does not end the long line)
            heard_end = max(s + m.get("audible_end", min(m["speech_end"], len(x))) for (s, x), m in zip(pieces, marks, strict=True))
            ordinary, why = natural_pause(previous, {**item, "gap_ms": None} if how else item, pace)
            given = item.get("entry_ms")
            after = heard_end
            if how is None:
                speech_at = heard_end + int((ordinary + extra_ms) / 1000 * rate)
            elif how == "latch":
                on_speech = previous.get("role") == "speech"
                share, (low, high) = (NATURAL_LATCH_SHARE, NATURAL_LATCH_MS) if on_speech else (NATURAL_TAG_LATCH_SHARE, NATURAL_TAG_LATCH_MS)
                asked = max(0, int(given)) if given is not None else int(min(high, max(low, share * ordinary)))
                speech_at, why = heard_end + int(asked / 1000 * rate), ["latch", *why[1:]]
            elif how == "beat":
                just_cut_off = (len(cues) >= 2 and cues[-2].get("cut_off") and cues[-1].get("entry") == "interrupt"
                                and marks[-2]["speaker"] == item.get("speaker"))
                recovers = just_cut_off and given is None  # collecting oneself after being cut off: a short moment
                asked = max(0, int(given)) if given is not None else (NATURAL_RECOVER_MS if recovers else NATURAL_ENTRY_MS["beat"])
                speech_at, why = heard_end + int((asked + extra_ms) / 1000 * rate), ["recovers" if recovers else "beat"]
            else:
                reach = int((NATURAL_ENTRY_MS[how] if given is None else max(0, int(given))) / 1000 * rate)
                after = prev_speech_end
                if how == "together":
                    speech_at = prev_speech_start + reach
                else:  # overlap, interrupt: into the end of the line before, never into its first words
                    speech_at = max(prev_speech_end - reach, prev_speech_start + int(0.15 * (prev_speech_end - prev_speech_start)))
                why = [how]
            start = max(0, speech_at - lead)
            speech_at = start + lead
            if how == "interrupt":
                _give_way(pieces, cues, marks, speech_at, rate)
            heard = round((speech_at - after) / rate * 1000)  # what the mix asks for is what is heard
        pieces.append((start, mark["placed"]))
        marks.append(mark)
        placed_end = start + len(mark["placed"])
        cues.append({"id": item["id"], "start": round(start / rate, 3), "end": round(placed_end / rate, 3), "gap_ms": heard,
                     "gain_db": round(20 * float(np.log10(entry["gain"] + 1e-9)), 1), "take_offset_s": round(entry["shift"], 3),
                     **({"entry": how} if how else {}),
                     "speech_start": round((start + lead) / rate, 3), "speech_end": round(min(start + speech_end, placed_end) / rate, 3),
                     **({"heard_gap_ms": heard, "pause_why": why} if len(pieces) > 1 else {})})
        previous = item
    return pieces, cues


def _give_way(pieces: list, cues: list, marks: list, speech_at: int, rate: int) -> None:
    """An interruption in natural timing: the voice before stops shortly after the other one has started to speak.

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
    prev["audible_end"] = len(kept)  # where the interrupted voice is really gone: what follows is timed from there
    cues[-1]["end"] = round((prev_start + len(kept)) / rate, 3)
    cues[-1]["speech_end"] = min(cues[-1]["speech_end"], cues[-1]["end"])
    cues[-1]["cut_off"] = True


def assemble(items: list[dict], *, rate: int | None = None, pace: float = 1.0, level: bool = True, head_s: float = 0.0, tail_s: float = 0.0,
             timing: str = "classic"):
    """Montage of ``items`` in order.

    Each item: ``{"id", "samples", "rate", "speaker", "role", "paragraph", "scene", "text", "register"?, "gap_ms"?,
    "trim_start_s"?, "trim_end_s"?, "entry"?, "entry_ms"?, "tempo"?, "music_pause_ms"?}``. ``head_s``/``tail_s``: room
    for music before the first and after the last words. Returns ``(samples, rate, cues)``; a cue is
    ``{"id", "start", "end", "gap_ms", "gain_db", "take_offset_s", "entry"?, "cut_off"?}`` in seconds of the piece.

    ``timing="natural"`` (ADR-0017): every line is placed by its heard speech, and the pause before it follows from
    its context (``natural_pause``); the entries ``latch``, ``beat``, ``overlap``, ``interrupt`` and ``together`` are
    honoured from speech to speech. An item may carry ``runon`` (``{"stops": [seconds of the take where a word of the
    unheard continuation ends]}``) with ``speech_end_s`` (seconds of the take: the end of the last word of its
    *text*); such a take is never heard past ``RUNON_MAX_S`` after that point, whoever follows it. Cues gain
    ``speech_start``, ``speech_end``, ``heard_gap_ms`` (the silence before the line; negative when it starts while the
    other still speaks; ``gap_ms`` is the same number) and ``pause_why``. ``timing="classic"`` (the earlier way: pauses
    between file edges) places every item as it always did.
    """
    import numpy as np

    rate = rate or (items[0]["rate"] if items else 24000)
    pieces, cues = [], []
    if timing == "natural":
        pieces, cues = _assemble_natural(items, rate, pace, level, head_s)
        items = []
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


# ── what a finished piece measures: loudness and true peak (checks, never part of a mix) ──


def _k_weighting(rate: int):
    """The two biquads of ITU-R BS.1770 (a high shelf of +4 dB above ~1.5 kHz and the RLB high-pass at ~38 Hz),
    designed for any sample rate as in the cookbook formulas pyloudnorm uses (within about 0.1 dB of the standard)."""
    import numpy as np

    def biquad(kind: str, fc: float, q: float, gain_db: float = 0.0):
        a_lin = 10 ** (gain_db / 40)
        w0 = 2 * np.pi * fc / rate
        alpha, cos = np.sin(w0) / (2 * q), np.cos(w0)
        if kind == "shelf":
            root = 2 * np.sqrt(a_lin) * alpha
            b = [a_lin * ((a_lin + 1) + (a_lin - 1) * cos + root), -2 * a_lin * ((a_lin - 1) + (a_lin + 1) * cos),
                 a_lin * ((a_lin + 1) + (a_lin - 1) * cos - root)]
            a = [(a_lin + 1) - (a_lin - 1) * cos + root, 2 * ((a_lin - 1) - (a_lin + 1) * cos), (a_lin + 1) - (a_lin - 1) * cos - root]
        else:
            b = [(1 + cos) / 2, -(1 + cos), (1 + cos) / 2]
            a = [1 + alpha, -2 * cos, 1 - alpha]
        return np.array(b) / a[0], np.array(a) / a[0]

    return biquad("shelf", 1500.0, 1 / np.sqrt(2), 4.0), biquad("highpass", 38.0, 0.5)


def loudness_lufs(samples, rate: int) -> float | None:
    """Integrated loudness in LUFS (BS.1770-4: K-weighting, 400 ms blocks every 100 ms, absolute gate -70 LUFS,
    relative gate -10 LU). ``None`` without scipy or for silence."""
    import numpy as np

    try:
        from scipy.signal import lfilter
    except ImportError:
        return None
    x = np.asarray(samples, dtype=np.float64)
    x = x[:, None] if x.ndim == 1 else x
    (b1, a1), (b2, a2) = _k_weighting(rate)
    y = lfilter(b2, a2, lfilter(b1, a1, x, axis=0), axis=0)
    block, step = int(0.4 * rate), int(0.1 * rate)
    if len(y) < block:
        return None
    power = np.cumsum(np.concatenate([np.zeros((1, y.shape[1])), y ** 2]), axis=0)
    starts = np.arange(0, len(y) - block + 1, step)
    z = (power[starts + block] - power[starts]) / block  # mean square per block and channel
    energy = z.sum(axis=1)
    loud = -0.691 + 10 * np.log10(energy + 1e-20)
    gated = energy[loud > -70.0]
    if not gated.size:
        return None
    relative = -0.691 + 10 * np.log10(gated.mean()) - 10.0
    final = energy[(loud > -70.0) & (loud > relative)]
    return round(float(-0.691 + 10 * np.log10(final.mean())), 2) if final.size else None


def true_peak_db(samples, rate: int, chunk_s: float = 30.0) -> float | None:
    """The highest peak between the samples too (4x oversampling, as BS.1770 measures true peak), in dBTP.
    Chunked, so a whole chapter is measured without holding four times its samples. ``None`` without scipy."""
    import numpy as np

    try:
        from scipy.signal import resample_poly
    except ImportError:
        return None
    x = np.asarray(samples, dtype=np.float32)
    x = x[:, None] if x.ndim == 1 else x
    size, overlap, peak = int(chunk_s * rate), 64, 0.0
    for start in range(0, len(x), size):
        piece = x[max(0, start - overlap): start + size + overlap]
        if len(piece) > 8:
            peak = max(peak, float(np.max(np.abs(resample_poly(piece, 4, 1, axis=0)))))
    return round(20 * float(np.log10(peak + 1e-12)), 2)
