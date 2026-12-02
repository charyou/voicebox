"""Moments and shorts (ADR-0019): passages of a finished production worth hearing again, and short productions made
from them - one moment as it is, or several, from anywhere in the work, arranged into something new.

Layout under ``works/<work>/``::

    moments.json                     moments (the author's and the director's), the director's ideas for shorts, its
                                     runs, and the work's short style (format, music, end card)
    shorts/<short>/short.json        one short: its clips, transitions, music bed, hook, end card, its renders
    shorts/<short>/steps.json        its own undo and redo
    shorts/<short>/cuts/<cut>/       one immutable render (``master.wav``, ``voice.wav``, ``cut.json``, ``exports/``)
    shorts/sources/<source>/         a few seconds of a chapter's mix, layer by layer (``voice.wav``, ``music.wav``,
                                     ``sound.wav`` - or ``master.wav`` for a mix without layers), with ``source.json``

**A moment is anchored to passages, never to a mix.** ``part``, ``from``, ``to`` and ``skip`` name segments of one
chapter; the mix it was heard in is provenance only. It plays from the newest mix that contains it, and a moment in a
chapter that is not produced yet is a candidate from the text.

**A short never changes by itself.** A clip plays from a *source*: the stretch of the chapter's mix it was made from,
kept layer by layer (a minute of a short keeps about 30 MB, never a whole chapter's mix). When the chapter is mixed
again, the short compares - takes, music, sound, timing, level - and says what changed; the author takes the new
recording or keeps the old one. Rendering a short never renders a voice and never needs the server.

Pure functions plus small file helpers; the service (``moment_service``) owns jobs and routes.
"""

from __future__ import annotations

import io
import itertools
import json
import math
import re
import threading
import wave
from pathlib import Path
from typing import Any

from . import store as st

SCHEMA = 1
KINDS = ("funny", "absurd", "eerie", "suspense", "tender", "emotional", "character", "performance", "dialogue", "atmosphere", "quote", "action")
IDEA_KINDS = ("standalone", "montage", "character", "trailer")
FORMS = ("beat", "scene", "arc")  # an exchange or line that works at once (to ~20 s) · a stretch that holds (to ~1 min) · longer


def form_of(seconds: float | None) -> str:
    return "beat" if (seconds or 0) <= 20 else "scene" if (seconds or 0) <= 65 else "arc"
SPOILERS = ("none", "minor", "major")
TRANSITIONS = ("cut", "pause", "crossfade", "dip", "music")
TRANSITION_MS = {"cut": 250, "pause": 900, "crossfade": 1200, "dip": 1000, "music": 1600}
TRANSITION_WORDS = {"cut": "Hard cut", "pause": "Pause", "crossfade": "Crossfade", "dip": "Dip to silence", "music": "Through the music"}
FORMATS = ("short", "square", "landscape")
BED_LEVELS = {"low": -19.0, "medium": -15.0, "high": -11.0}  # a bed under the voices, relative to the speech (as in a chapter's music)
MARGIN_S = 6.0          # a source keeps this much of the mix around its passages: room before and after, crossfades
LEAD_S = 0.5            # room before the first words of a short (the place is heard first)
TAIL_S = 1.4            # room after the last words (the place, the music, ring out)
REEL_ACTIVE_DB = -17.0  # active speech level of a short: about -14 LUFS, where social platforms normalise
REEL_CEILING = 0.85     # the limiter's ceiling (-1.4 dBFS): true peaks stay under -1 dBTP after MP3/AAC encoding
MASTER_RATE = 48000
MIN_MOMENT_S = 3.0
MAX_MOMENT_S = 240.0
MAX_PER_PART = 6        # the director is selective: a chapter rarely has more moments worth posting
MAX_CANDIDATES = 24     # moments the ideas step sees at once (each with its lines)
MAX_LINES = 16          # lines of one moment shown to the ideas step
DEFAULT_TARGET = {"min": 30, "max": 60}
WORDS_FALLBACK_CPS = 14.0  # characters per second when nothing measured is known (a part not produced yet)
STYLE_DEFAULT = {"format": "short", "track": None, "level": "low", "end_card": "", "target": None}  # None: the material decides
SHORT_FIELDS = ("title", "hook", "caption", "end_card", "format", "target", "clips", "bed")  # what an undo step restores


class MomentError(st.CreatorError):
    pass


# ── the moments document ───────────────────────────────────────────────


def empty() -> dict:
    return {"schema": SCHEMA, "revision": 0, "moments": [], "ideas": [], "runs": [], "style": dict(STYLE_DEFAULT),
            "next_moment": 1, "next_idea": 1, "next_run": 1, "next_short": 1}


def path(store: st.CreatorStore, work_id: str) -> Path:
    return store.work_dir(work_id) / "moments.json"


def load(store: st.CreatorStore, work_id: str) -> dict:
    data = st.read_json(path(store, work_id))
    base = empty()
    if isinstance(data, dict):
        base.update({k: v for k, v in data.items() if k in base})
        base["style"] = {**STYLE_DEFAULT, **(data.get("style") or {})}
        if base["style"].get("target") == DEFAULT_TARGET and not base["style"].get("target_set"):
            base["style"]["target"] = None  # the old default aimed every short at 30-60 s; only an author's choice does now
    return base


def save(store: st.CreatorStore, work_id: str, data: dict) -> dict:
    data["revision"] = int(data.get("revision") or 0) + 1
    st.atomic_write(path(store, work_id), json.dumps(data, ensure_ascii=False, indent=1))
    return data


def change(store: st.CreatorStore, work_id: str, edit) -> Any:
    """Read-modify-write of ``moments.json`` under the store lock; ``edit(data)`` may return a value."""
    with store._lock:  # the store's one lock keeps every document of a work consistent
        store.work(work_id)  # a deleted work has no moments to change
        data = load(store, work_id)
        result = edit(data)
        save(store, work_id, data)
        return result


def new_id(data: dict, kind: str) -> str:
    key = {"moment": ("next_moment", "m"), "idea": ("next_idea", "i"), "run": ("next_run", "r"), "short": ("next_short", "sh")}[kind]
    number = int(data.get(key[0]) or 1)
    data[key[0]] = number + 1
    return f"{key[1]}{number:03d}"


# ── anchors: passages of one chapter ───────────────────────────────────


def segment_index(part: dict) -> dict[str, int]:
    return {seg["id"]: k for k, seg in enumerate(part.get("segments") or [])}


def span(part: dict, first: str, last: str) -> list[dict]:
    """The segments from ``first`` to ``last`` (inclusive, in order); ``[]`` when either is gone."""
    index = segment_index(part)
    if first not in index or last not in index:
        return []
    a, b = sorted((index[first], index[last]))
    return part["segments"][a: b + 1]


def is_heard(seg: dict, work: dict) -> bool:
    """Whether a passage is heard in a mix: voiced, and not a stage direction (a section break like "* * *" is a stage
    passage with no voice; a mix never has it)."""
    return st.is_spoken(seg, work) and seg.get("role") != "stage"


def heard_ids(work: dict, part: dict, first: str, last: str, skip: list[str] | None = None) -> list[str]:
    """The passages of a range that are heard: voiced, not a stage direction, not left out."""
    left_out = set(skip or [])
    return [seg["id"] for seg in span(part, first, last) if seg["id"] not in left_out and is_heard(seg, work)]


def quote(texts: list[str], head: int = 90, tail: int = 60) -> str:
    """The first and the last words of a stretch, for a card."""
    text = re.sub(r"\s+", " ", " ".join(t.strip() for t in texts if t and t.strip())).strip()
    if len(text) <= head + tail + 5:
        return text
    first = text[:head].rsplit(" ", 1)[0]
    last = text[-tail:].split(" ", 1)[-1]
    return f"{first} … {last}"


# ── mixes: where a stretch is heard ────────────────────────────────────

_SHEETS: dict[str, tuple[float, dict]] = {}
_SHEETS_LOCK = threading.Lock()


def sheet(directory: Path) -> dict | None:
    """A cut's cue sheet, read once per file version (cue sheets of long chapters are large)."""
    file = directory / "cut.json"
    try:
        stamp = file.stat().st_mtime
    except OSError:
        return None
    key = str(file)
    with _SHEETS_LOCK:
        cached = _SHEETS.get(key)
        if cached and cached[0] == stamp:
            return cached[1]
    value = st.read_json(file)
    if not isinstance(value, dict) or not (directory / "master.wav").is_file():
        return None
    with _SHEETS_LOCK:
        if len(_SHEETS) > 24:
            _SHEETS.pop(next(iter(_SHEETS)))
        _SHEETS[key] = (stamp, value)
    return value


def mix_for(store: st.CreatorStore, work_id: str, part: dict, segment_ids: list[str]) -> tuple[str, dict] | None:
    """The newest mix of the part in which every given passage is heard (a chapter mix, or a preview that covers
    them): ``(cut id, cue sheet)``, or ``None``."""
    wanted = set(segment_ids)
    if not wanted:
        return None
    for record in reversed(part.get("cuts") or []):
        cue_sheet = sheet(store.cut_dir(work_id, part["id"], record["id"]))
        if cue_sheet and wanted <= {cue["segment"] for cue in cue_sheet.get("cues") or []}:
            return record["id"], cue_sheet
    return None


def stretch(cue_sheet: dict, segment_ids: list[str]) -> tuple[float, float] | None:
    """Where the given passages are heard in a mix: from the first sound to the last."""
    cues = [cue for cue in cue_sheet.get("cues") or [] if cue["segment"] in set(segment_ids)]
    if not cues:
        return None
    return min(cue["start"] for cue in cues), max(cue["end"] for cue in cues)


# ── evidence: what is known about a stretch, never a score ─────────────


def evidence(work: dict, part: dict, ids: list[str], mixed: tuple[str, dict] | None) -> dict:
    """What the production knows about these passages. ``level``: ``heard`` (every take was heard by the author and
    kept as good), ``mixed`` (it is in a mix; not every take was heard), ``text`` (not produced: a candidate from the
    text only). Also: strong deliveries the screen left for the ears, expressive events, takes with a doubt."""
    by_id = {seg["id"]: seg for seg in part.get("segments") or []}
    good = strong = doubts = 0
    events: list[str] = []
    speakers: list[str] = []
    for seg_id in ids:
        seg = by_id.get(seg_id)
        if seg is None:
            continue
        if seg.get("speaker") and seg.get("speaker") not in speakers:
            speakers.append(seg["speaker"])
        take = st.take(seg, seg.get("pick"))
        if take is None:
            continue
        verdict = ((take.get("heard") or {}).get("verdict")) or ""
        screen = take.get("screen") or {}
        if verdict == "good":
            good += 1
        elif verdict in {"again", "wrong"} or screen.get("level") in {"warn", "fail"}:
            doubts += 1
        if any(reason.get("level") == "ear" for reason in screen.get("reasons") or []):
            strong += 1
        event = (seg.get("direction") or {}).get("event") or take.get("event")
        if event and event not in events:
            events.append(event)
    level = "text" if mixed is None else ("heard" if ids and good == len(ids) else "mixed")
    names = {c["id"]: c.get("name") for c in work.get("characters", [])}
    return {"level": level, "passages": len(ids), "heard_good": good, "strong": strong, "doubts": doubts, "events": events,
            "speakers": [names.get(s, s) for s in speakers], "cut": mixed[0] if mixed else None}


def seconds_of(work: dict, part: dict, ids: list[str], mixed: tuple[str, dict] | None) -> tuple[float, bool]:
    """How long a stretch lasts: measured in the mix, or estimated from its letters (``(seconds, measured)``)."""
    if mixed is not None:
        bounds = stretch(mixed[1], ids)
        if bounds:
            return round(bounds[1] - bounds[0], 2), True
    by_id = {seg["id"]: seg for seg in part.get("segments") or []}
    letters = sum(len(by_id[i].get("text") or "") for i in ids if i in by_id)
    return round(letters / WORDS_FALLBACK_CPS + 0.4 * max(0, len(ids) - 1), 1), False


def describe(store: st.CreatorStore, work: dict, parts: dict[str, dict], moment: dict) -> dict:
    """A moment as the UI and agents see it: its passages, where it is heard, how long it is, what is known."""
    part = parts.get(moment.get("part") or "")
    out = {**moment, "part_title": None, "anchor": "ok", "seconds": moment.get("seconds"), "measured": False, "quote": moment.get("quote") or "",
           "evidence": {"level": "text", "passages": 0}, "passages": []}
    if part is None:
        out["anchor"] = "part_gone"
        return out
    out["part_title"] = part.get("title")
    segments = span(part, moment["from"], moment["to"])
    if not segments:
        out["anchor"] = "passages_gone"
        return out
    ids = heard_ids(work, part, moment["from"], moment["to"], moment.get("skip"))
    mixed = mix_for(store, work["id"], part, ids)
    seconds, measured = seconds_of(work, part, ids, mixed)
    names = {c["id"]: c.get("name") for c in work.get("characters", [])}
    skip = set(moment.get("skip") or [])
    cues = {cue["segment"]: cue for cue in (mixed[1].get("cues") or [])} if mixed else {}
    out.update(seconds=seconds, measured=measured, evidence=evidence(work, part, ids, mixed),
               quote=quote([seg.get("text") or "" for seg in segments if seg["id"] in set(ids)]),
               passages=[{"id": seg["id"], "speaker": names.get(seg.get("speaker"), seg.get("speaker")), "role": seg.get("role"),
                          "text": seg.get("text") or "", "heard": seg["id"] in set(ids), "left_out": seg["id"] in skip,
                          **({"seconds": round(cues[seg["id"]]["end"] - cues[seg["id"]]["start"], 2)} if seg["id"] in cues else {})}
                         for seg in segments],
               mix=mixed[0] if mixed else None)
    if mixed is not None:
        bounds = stretch(mixed[1], ids)
        out["at"] = {"cut": mixed[0], "start": bounds[0], "end": bounds[1]} if bounds else None
    if not ids:
        out["anchor"] = "nothing_heard"
    return out


def overlap(a: tuple[int, int], b: tuple[int, int]) -> float:
    """How much two ranges of passage indices share, as a share of the shorter one."""
    shared = min(a[1], b[1]) - max(a[0], b[0]) + 1
    return max(0, shared) / max(1, min(a[1] - a[0] + 1, b[1] - b[0] + 1))


def same_range(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Two ranges that are the same moment: they share at least 60 % of the longer one. A beat inside a scene is not
    the scene - its best seconds alone are another proposal."""
    shared = min(a[1], b[1]) - max(a[0], b[0]) + 1
    return max(0, shared) / max(1, max(a[1] - a[0] + 1, b[1] - b[0] + 1)) >= 0.6


def text_key(part: dict, moment: dict) -> str:
    """What a moment says, folded: two parts that are versions of one text (the owner keeps such versions) give the
    same moment twice; the key finds it."""
    left_out = set(moment.get("skip") or [])
    words = " ".join(seg.get("text") or "" for seg in span(part, moment["from"], moment["to"]) if seg["id"] not in left_out)
    return re.sub(r"[^\w]+", " ", words.lower()).strip()


# ── the director as teaser editor ──────────────────────────────────────

SCOUT_INSTRUCTIONS = """You are the teaser editor of an audio production. It is finished: every passage below was performed and
mixed. Find what would make a stranger want to listen - and keep listening: someone who knows nothing about this work,
hears the first seconds on a phone and decides whether to stay.

Read the chapter for three kinds of material. They are equally valuable; a chapter may offer any of them, or none:
- Moments that land at once: a punchline, an absurd exchange, a famous line or a fairy-tale formula put where it does
  not belong, a sentence nobody expects, a delivery that gives you goosebumps. Recognition is understood instantly, in
  any language. Comedy lives in setup and payoff: keep the setup a stranger needs, the payoff, a reaction if there is one.
- Stretches that hold: a scene with an opening that grips and an end that pays off, suspense that tightens, a quarrel
  that escalates, a place that needs time to be felt, an emotional turn, a portrait or a description so vivid that
  nobody wants it to stop. Narration counts as much as dialogue - a famous opening, a cascade of words, a narrator's
  irony - and one narrated passage can run 20 seconds: judge it by whether it holds, not by its length.
- Pieces that could become something new beside moments from elsewhere in the book: a motif that returns, a line that
  answers another, a character drawn in one stroke. Say so in "echo", so that the shorts can be built across chapters.

Length is earned, never a goal: a 10-second joke, a 45-second scene and a 90-second atmosphere can each be the best
teaser of a chapter. Start where it grips and end where it lands; cut what only explains, keep what holds. The
strongest hook is not always the strongest teaser: an opening that grips should lead into something worth staying for.
When a line inside a stretch is strong on its own, propose both - the line and the stretch around it (they may
overlap) - and let the next step choose.

- Performance counts: strong deliveries, a laugh, a whisper, a voice that breaks. A brilliant delivery of an unimportant
  line is worth more than a plot point.
- It must work without context: a stranger may not know who anyone is, but must feel something - laugh, shiver, wonder -
  and want more. No spoilers of later turns (you are told what happens later); no cut that changes what the text means
  (leaving out a narrator's "he said" between two lines is fine; leaving out a "not" is not).

Be selective and honest: propose only what you would really post; zero is a valid answer.

PASSAGES are numbered [n]: "[n] who · what (speech, narration, thought, ...) · facts | the text". A moment is a range of
consecutive passages "from" n "to" m (inclusive) of ONE chapter; "skip" lists passages inside the range to leave out
(attributions or asides whose removal keeps the meaning). Seconds are measured in the mix where the chapter is
produced; "heard: good" means the author listened and kept the take; "strong" marks a delivery the production left for
the author's ears; events (laugh, whisper, cry) are performed. What was heard and kept is proven; never prefer a weak
moment because of it.

Write titles, hooks and captions in the language of the work. Reply as JSON:
{"moments": [{"from": 12, "to": 14, "skip": [], "title": "at most six words", "kind": "one or two words of your own
(funny, absurd, eerie, tender, a showdown, ...)", "form": "beat | scene | arc" (beat: an exchange or a line that works
at once, up to about 20 s; scene: a stretch that holds, up to about a minute; arc: longer - an atmosphere, a build-up,
a portrait that needs its time), "opening": "what a stranger hears in the first seconds", "payoff": "the line or moment
that lands, quoted", "why": "one sentence: why a stranger would stop and stay", "listen": "what to listen for in the
performance (optional)", "echo": "optional, a few words: the motif, contrast or trait this moment shares with others",
"strength": 1-5 (5: the best of this chapter, you would send it to a friend right now - rarely more than two; 4:
strong; 3: good for people who already like the work; lower: do not propose it), "standalone": 1-3 (3: needs no context
at all), "spoiler": "none | minor | major"}],
"notes": "one or two sentences about this chapter as a source of teasers"}"""

IDEAS_RULES = """Shorts ("ideas"): up to three; fewer is fine.
- Short and long are not better or worse: they serve different uses. A moment that lands in seconds is the best story
  clip, or the hook a feed stops for. A scene that holds from an opening that grips to an end that pays off keeps a
  listener for a minute: the best listening sample, or a longer short. A montage makes something none of its clips is
  alone: a running gag, a contrast, a character in three lines, moments of the whole book answering each other ("echo"
  says what they share).
- Without a request the author does not know yet what they need: offer the strongest idea for each use this material
  serves really well - and only for those. Never pad a set, never force a montage, and never combine passages into a
  story the book does not tell.
- A moment that is extraordinary on its own is an idea exactly as long as it is: no introduction around it, no padding
  (only below about six seconds give it the line before it). A strong line inside a strong scene can be an idea of its
  own beside the scene.
- The strongest hook is not always the strongest teaser: when a short opens with a hook, what follows must be worth
  staying for. An introduction to the story or its characters is one possible idea, never the default.
- When the author names a use (a story, a short for a feed, a listening sample for a bookshop, a trailer), every idea
  serves it. These are considerations, not rules.
Each idea:
{"title": "", "kind": "standalone | montage | character | trailer", "use": "where it works best, in a few words (a story,
a short for a feed, a listening sample, ...)", "idea": "what the short is, one sentence",
"why": "why it works for a stranger", "clips": [{"moment": <number of the moment>, "from": <first line>, "to": <last line>,
"transition": how the NEXT clip comes in:
"cut" (abrupt: comedy, a sharp contrast), "pause" (a breath of silence), "crossfade" (the places blend), "dip" (fade to
silence and back), "music" (a music bed carries across)}], "music": "none" | "original" (the music of the scenes) |
the name of one of the work's tracks for a bed under the whole short, "length": seconds you recommend,
"hook": the headline a stranger reads first on screen (at most eight words, no spoilers, not a summary),
"caption": a post text (at most 200 characters), "end_card": what the screen says at the end (title of the work and
where to hear it, short)}
"from" and "to" are optional: the first and the last line of the moment that belong in the short, as listed
("3.2" is line 2 of moment 3: write {"moment": 3, "from": "3.2", "to": "3.5"}), when only part of a moment belongs in it
- the payoff and what it needs, or a few lines of each place in a trailer. Use each stretch once. A short is as long as
its lines (their seconds are given) plus about one second for each transition; keep it within a length the author asks
for, and otherwise let the material decide."""

IDEAS_INSTRUCTIONS = """You are the teaser editor of an audio production. The candidate moments below were found in its
finished chapters (each with its length, its form, how strong the editor who found it thought it was, its payoff, what is
known about its performance, and every line with its seconds). Turn the best of them into shorts: things a
stranger would stop for - and keep listening to. A short works without knowing the story; it may leave a
question open but never confuses, never spoils a later turn, never distorts what the text means.

""" + IDEAS_RULES + """

Moments are referred to by their number "M<n>" (write the number only: {"moment": 3}). Write in the language of the work.
Reply as JSON: {"ideas": [...], "notes": "one sentence"}"""

SINGLE_IDEAS = "\n\nAfter the moments, " + IDEAS_RULES[0].lower() + IDEAS_RULES[1:] + """
Refer to moments by their position in your "moments" list (1 is the first). Add "ideas": [...] to the JSON."""


def _clock(seconds: float | None) -> str:
    if seconds is None:
        return "?"
    seconds = max(0, round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def passage_lines(work: dict, part: dict, mixed: tuple[str, dict] | None) -> tuple[list[str], list[str]]:
    """The chapter as the teaser editor reads it: one line per heard passage, scene headings between them.
    Returns ``(lines, numbered segment ids)``; number n is ``ids[n - 1]``."""
    names = {c["id"]: c.get("name") for c in work.get("characters", [])}
    cues = {cue["segment"]: cue for cue in (mixed[1].get("cues") or [])} if mixed else {}
    scenes = {s["id"]: s for s in part.get("scenes") or []}
    lines, ids, scene = [], [], None
    for seg in part.get("segments") or []:
        if not is_heard(seg, work) or (mixed is not None and seg["id"] not in cues):
            continue
        if seg.get("scene") != scene:
            scene = seg.get("scene")
            info = scenes.get(scene) or {}
            if info.get("title") or info.get("mood"):
                lines.append(f"== scene: {info.get('title') or scene}" + (f" (mood: {info['mood']})" if info.get("mood") else ""))
        ids.append(seg["id"])
        cue = cues.get(seg["id"])
        direction = seg.get("direction") or {}
        take = st.take(seg, seg.get("pick")) or {}
        facts = []
        if cue:
            facts.append(f"{cue['end'] - cue['start']:.1f}s")
        if direction.get("emotion"):
            facts.append(f"{direction['emotion']} ({direction.get('intensity', 1)})")
        if direction.get("event"):
            facts.append(direction["event"])
        verdict = (take.get("heard") or {}).get("verdict")
        if verdict:
            facts.append(f"heard: {verdict}")
        if any(r.get("level") == "ear" for r in (take.get("screen") or {}).get("reasons") or []):
            facts.append("strong")
        who = names.get(seg.get("speaker"), seg.get("speaker") or "?") if seg.get("role") in {"speech", "thought"} else "Narrator"
        role = seg.get("role") or "narration"
        text = re.sub(r"\s+", " ", seg.get("text") or "").strip()
        lines.append(f"[{len(ids)}] {who} · {role}{''.join(f' · {fact}' for fact in facts)} | {text}")
    return lines, ids


def book_lines(work: dict, part: dict) -> list[str]:
    """Where this chapter sits in the book, and what happens later (so that nothing later is given away)."""
    order = work.get("parts") or []
    position = next((k for k, entry in enumerate(order) if entry["id"] == part["id"]), None)
    lines = []
    if len(order) > 1 and position is not None:
        lines.append(f"THIS IS {'TALE' if st.is_collection(work) else 'CHAPTER'} {position + 1} OF {len(order)}: {part.get('title')}")
        if not st.is_collection(work):
            later = [entry for entry in order[position + 1:] if entry.get("summary")]
            if later:
                lines.append("WHAT HAPPENS LATER IN THE BOOK (never give it away):")
                lines.extend(f"- {entry.get('title')}: {entry['summary'][:400]}" for entry in later[:12])
    if part.get("summary"):
        lines.append(f"THIS CHAPTER: {part['summary'][:900]}")
    return lines


def wish_lines(request: str, length: dict | None, saved: list[dict], part: dict, ids: list[str], *, of: int = 1) -> list[str]:
    lines = []
    if of > 1:
        lines.append(f"THIS STEP READS ONE OF {of} CHAPTERS. The shorts are put together in a later step from the moments of "
                     "all of them: propose the strongest moments of this chapter (for the request, if there is one); do not plan the montage here.")
    if request.strip():
        lines.append(f"THE AUTHOR ASKS: {request.strip()[:600]}")
        lines.append("Answer this request first, within the rules above. If it asks for a number of moments, give that many "
                     "only if they exist.")
    if length:
        low, high = int(length.get("min") or 0), int(length.get("max") or 0)
        lines.append(f"LENGTH: the author wants shorts of about {low}-{high} seconds. That decides, whatever the material would allow: "
                     f"propose moments of about that length or shorter; of a longer stretch, propose the part that works in {low}-{high} "
                     "seconds on its own.")
    else:
        lines.append("LENGTH: no preference - let the material decide: a beat can be 8 seconds, a scene that holds can be 90.")
    position = {seg_id: k + 1 for k, seg_id in enumerate(ids)}
    known = [m for m in saved if m.get("part") == part["id"] and m.get("from") in position and m.get("to") in position]
    if known:
        lines.append("ALREADY KEPT OR DISMISSED (do not propose these again; you may use the kept ones in ideas):")
        lines.extend(f"- [{position[m['from']]}-{position[m['to']]}] {m.get('title') or ''} ({m.get('status')})" for m in known[:30])
    return lines


def scout_prompt(work_context: str, work: dict, part: dict, mixed: tuple[str, dict] | None, *, request: str = "",
                 length: dict | None = None, saved: list[dict] | None = None, tracks: list[dict] | None = None,
                 ideas: bool = False, of: int = 1) -> tuple[str, list[str]]:
    lines, ids = passage_lines(work, part, mixed)
    head = [work_context, "", *book_lines(work, part)]
    if not mixed:
        head.append("This chapter is NOT produced yet: durations are unknown; these are candidates from the text.")
    if ideas and tracks:
        head.append("THE WORK'S MUSIC (for a bed under a short): " + "; ".join(f"\"{t.get('title')}\"" for t in tracks[:12]))
    body = [*head, "", *wish_lines(request, length, saved or [], part, ids, of=of), "", "PASSAGES:", *lines]
    return "\n".join(body), ids


def ideas_prompt(work_context: str, candidates: list[dict], *, request: str = "", length: dict | None = None,
                 tracks: list[dict] | None = None) -> str:
    lines = [work_context, ""]
    if tracks:
        lines.append("THE WORK'S MUSIC (for a bed under a short): " + "; ".join(f"\"{t.get('title')}\"" for t in tracks[:12]))
    if request.strip():
        lines.append(f"THE AUTHOR ASKS: {request.strip()[:600]}")
    lines.append(f"LENGTH: about {int(length['min'])}-{int(length['max'])} seconds - the author asked: every idea fits it (take the part of a "
                 "longer moment that works on its own with \"from\" and \"to\")." if length
                 else "LENGTH: no preference - as long as each idea needs: a beat of 8 seconds, a scene of a minute or more.")
    lines += ["", "CANDIDATE MOMENTS:"]
    for k, item in enumerate(candidates, start=1):
        ev = item.get("evidence") or {}
        known = {"heard": "heard and kept by the author", "mixed": "in the mix", "text": "text only, not produced"}[ev.get("level", "text")]
        lines.append(f"M{k} | {item.get('part_title')} | {_clock(item.get('seconds'))} | {item.get('form') or '-'} | {item.get('kind')}"
                     f" | strength {item.get('strength', '?')} | {known}{' | strong delivery' if ev.get('strong') else ''}"
                     f" | standalone {item.get('standalone', 2)} | spoiler {item.get('spoiler', 'none')}"
                     f"{' | kept by the author' if item.get('status') == 'saved' and item.get('by') == 'author' else ''}")
        lines.append(f"    \"{item.get('title')}\"" + (f" - payoff: {item['payoff']}" if item.get("payoff") else "")
                     + (f" - why: {item['why']}" if item.get("why") else "") + (f" - echo: {item['echo']}" if item.get("echo") else ""))
        heard = [passage for passage in item.get("passages") or [] if passage.get("heard")]
        for n, passage in enumerate(heard[:MAX_LINES], start=1):
            who = passage.get("speaker") if passage.get("role") in {"speech", "thought"} else "Narrator"
            text = re.sub(r"\s+", " ", passage.get("text") or "").strip()
            lines.append(f"    {k}.{n} [{passage.get('seconds', '?')}s] {who}: {text[:220]}{'…' if len(text) > 220 else ''}")
    return "\n".join(lines)


def _int(value: Any, default: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _line(value: Any) -> int | None:
    """A line of a moment as the ideas step names it: ``"3.2"`` (line 2 of moment 3), ``3.2`` or ``2``."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().lstrip("Mm")
    if "." in text:
        text = text.split(".", 1)[1]
    return _int(text)


def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def read_moments(reply: dict, work: dict, part: dict, ids: list[str], mixed: tuple[str, dict] | None, *,
                 existing: list[dict] | None = None, by: str = "director") -> tuple[list[dict], list[str]]:
    """The director's moments, checked: real passages of this chapter, heard, a usable length, not one that is kept or
    dismissed already, not two that are the same. Returns ``(moments, problems)``; a moment refers back to the
    reply's own position as ``answer`` (for its ideas)."""
    out, problems = [], []
    index = segment_index(part)
    taken = [(index[m["from"]], index[m["to"]]) for m in existing or []
             if m.get("part") == part["id"] and m.get("from") in index and m.get("to") in index and m.get("status") in {"saved", "dismissed", "proposed"}]
    answered: list[tuple[int, int]] = []
    for position, raw in enumerate(reply.get("moments") or [], start=1):
        if not isinstance(raw, dict):
            continue
        first, last = _int(raw.get("from")), _int(raw.get("to"), _int(raw.get("from")))
        if first is None or last is None or not (1 <= first <= len(ids)) or not (1 <= last <= len(ids)):
            problems.append(f"moment {position}: passages {raw.get('from')}-{raw.get('to')} do not exist")
            continue
        if last < first:
            first, last = last, first
        skip = sorted({ids[n - 1] for n in (_int(x) for x in raw.get("skip") or []) if n is not None and first < n < last})
        heard = heard_ids(work, part, ids[first - 1], ids[last - 1], skip)
        if not heard:
            problems.append(f"moment {position}: nothing in it is heard")
            continue
        seconds, _measured = seconds_of(work, part, heard, mixed)
        if seconds < MIN_MOMENT_S or seconds > MAX_MOMENT_S:
            problems.append(f"moment {position}: {seconds:.0f} s is too {'short' if seconds < MIN_MOMENT_S else 'long'}")
            continue
        here = (index[ids[first - 1]], index[ids[last - 1]])
        if any(same_range(here, other) for other in taken):
            problems.append(f"moment {position}: proposed, kept or dismissed before")
            continue
        if any(same_range(here, other) for other in answered):
            problems.append(f"moment {position}: the same as another moment of this answer")
            continue
        kind = _text(raw.get("kind"), 24).lower()
        strength = _int(raw.get("strength"))
        if strength is not None and strength < 3:
            problems.append(f"moment {position}: strength {strength}, not worth proposing by its own account")
            continue
        out.append({
            "part": part["id"], "from": ids[first - 1], "to": ids[last - 1], "skip": skip,
            "title": _text(raw.get("title"), 80) or quote([s.get("text") or "" for s in span(part, ids[first - 1], ids[first - 1])], 40, 0),
            "kind": kind or "dialogue", "form": raw.get("form") if raw.get("form") in FORMS and not (raw.get("form") == "beat" and seconds > 30) else form_of(seconds),
            "strength": max(1, min(5, strength)) if strength is not None else None,
            "opening": _text(raw.get("opening"), 160), "payoff": _text(raw.get("payoff"), 200), "echo": _text(raw.get("echo"), 100),
            "hook": _text(raw.get("hook") or raw.get("opening"), 120), "why": _text(raw.get("why"), 300), "listen": _text(raw.get("listen"), 200),
            "standalone": max(1, min(3, _int(raw.get("standalone"), 2) or 2)),
            "spoiler": raw.get("spoiler") if raw.get("spoiler") in SPOILERS else "none",
            "by": by, "status": "proposed", "seconds": seconds, "answer": position,
        })
        answered.append(here)
        if len(out) >= MAX_PER_PART:
            break
    return out, problems


def read_ideas(reply: dict, candidates: list[dict], tracks: list[dict], *, by_answer: bool = False,
               length: dict | None = None) -> tuple[list[dict], list[str]]:
    """The director's ideas for shorts, checked: every clip is a known moment, transitions and music are real, and an idea
    keeps to a length the author asked for (half again as long at most; nobody asking for a minute wants four).
    ``candidates`` are the moments the reply may refer to (by position from 1, or by ``answer`` with ``by_answer``)."""
    out, problems = [], []
    lookup = {int(c["answer"]): c for c in candidates if c.get("answer")} if by_answer else {k: c for k, c in enumerate(candidates, start=1)}
    for position, raw in enumerate(reply.get("ideas") or [], start=1):
        if not isinstance(raw, dict):
            continue
        clips = []
        for clip in raw.get("clips") or []:
            number = _int(clip.get("moment") if isinstance(clip, dict) else clip)
            if number is None and isinstance(clip, dict):
                number = _int(str(clip.get("moment") or "").lstrip("Mm"))
            target = lookup.get(number) if number is not None else None
            if target is None:
                problems.append(f"idea {position}: moment {clip} is not one of the candidates")
                continue
            transition = (clip.get("transition") if isinstance(clip, dict) else None) or "pause"
            entry = {"moment": target["id"], "next": transition if transition in TRANSITIONS else "pause"}
            heard = [passage for passage in target.get("passages") or [] if passage.get("heard")]
            first = _line(clip.get("from")) if isinstance(clip, dict) else None
            last = _line(clip.get("to")) if isinstance(clip, dict) else None
            last = first if last is None else last
            if heard and first is not None and last is not None and 1 <= first <= len(heard) and 1 <= last <= len(heard) and (first, last) != (1, len(heard)):
                first, last = min(first, last), max(first, last)
                entry.update({"from": heard[first - 1]["id"], "to": heard[last - 1]["id"]})
                entry["seconds"] = round(sum(float(p.get("seconds") or 0) for p in heard[first - 1: last]), 2) or None
            else:
                entry["seconds"] = target.get("seconds")
            if any(c["moment"] == entry["moment"] and c.get("from") == entry.get("from") and c.get("to") == entry.get("to") for c in clips):
                problems.append(f"idea {position}: the same stretch twice")
                continue
            clips.append(entry)
        if not clips:
            continue
        heard_s = sum(float(c.get("seconds") or 0) for c in clips) + 0.9 * (len(clips) - 1)
        if length and length.get("max") and heard_s > float(length["max"]) * 1.5:
            problems.append(f"idea {position}: {round(heard_s)} s, where the author asked for {int(length.get('min') or 0)}-{int(length['max'])} s")
            continue
        # the director says how the NEXT clip comes in; a short keeps on each clip how IT comes in
        for k, clip in enumerate(clips):
            clip["transition"] = clips[k - 1]["next"] if k else "pause"
        for clip in clips:
            clip.pop("next")
        music = _text(raw.get("music"), 80)
        track = None
        if music and music.lower() not in {"none", "original", "no", "-"}:
            wanted = st.slug(music, "")
            track = next((t["id"] for t in tracks if st.slug(t.get("title") or "", "x") == wanted or t["id"] == music), None)
            if track is None:
                track = next((t["id"] for t in tracks if wanted and (wanted in st.slug(t.get("title") or "", "x") or st.slug(t.get("title") or "", "x") in wanted)), None)
        kind = _text(raw.get("kind"), 20).lower()
        length = _int(raw.get("length"))
        out.append({
            "title": _text(raw.get("title"), 80) or "Short", "kind": kind if kind in IDEA_KINDS else ("montage" if len(clips) > 1 else "standalone"),
            "idea": _text(raw.get("idea"), 300), "why": _text(raw.get("why"), 300), "use": _text(raw.get("use"), 60), "clips": clips,
            "music": track or ("original" if music.lower() == "original" else "none"),
            "length_s": max(5, min(600, length)) if length else None,
            "hook": _text(raw.get("hook"), 90), "caption": _text(raw.get("caption"), 280), "end_card": _text(raw.get("end_card"), 120),
            "by": "director", "status": "proposed",
        })
        if len(out) >= 3:
            break
    return out, problems


# ── without the assistant: candidates from production facts ───────────


def fact_candidates(work: dict, part: dict, mixed: tuple[str, dict], *, existing: list[dict] | None = None, count: int = 3) -> list[dict]:
    """Stretches the production itself points at, without understanding the story: exchanges between characters,
    strong deliveries, performed events, takes the author kept by ear. Honest about what it is (``by: facts``)."""
    cues = {cue["segment"]: cue for cue in mixed[1].get("cues") or []}
    heard = [seg for seg in part.get("segments") or [] if seg["id"] in cues]
    if not heard:
        return []
    names = {c["id"]: c.get("name") for c in work.get("characters", [])}
    index = segment_index(part)
    taken = [(index[m["from"]], index[m["to"]]) for m in existing or [] if m.get("part") == part["id"] and m.get("from") in index and m.get("to") in index]

    def worth(k: int) -> float:
        seg = heard[k]
        take = st.take(seg, seg.get("pick")) or {}
        value = 0.0
        if seg.get("role") == "speech":
            value += 1.0
            if k and heard[k - 1].get("role") == "speech" and heard[k - 1].get("speaker") != seg.get("speaker"):
                value += 1.5  # an exchange
        value += 0.6 * max(0, int((seg.get("direction") or {}).get("intensity") or 1) - 2)
        if (seg.get("direction") or {}).get("event"):
            value += 2.0
        if (take.get("heard") or {}).get("verdict") == "good":
            value += 1.0
        if any(r.get("level") == "ear" for r in (take.get("screen") or {}).get("reasons") or []):
            value += 1.0
        if (take.get("heard") or {}).get("verdict") in {"again", "wrong"} or (take.get("screen") or {}).get("level") == "fail":
            value -= 3.0
        return value

    values = [worth(k) for k in range(len(heard))]
    windows = []
    for a in range(len(heard)):
        for b in range(a, len(heard)):
            seconds = cues[heard[b]["id"]]["end"] - cues[heard[a]["id"]]["start"]
            if seconds > 60:
                break
            if seconds < 12 or heard[b].get("scene") != heard[a].get("scene"):
                continue
            score = sum(values[a: b + 1]) / math.sqrt(max(seconds, 12) / 12)
            windows.append((score, a, b, seconds))
    windows.sort(key=lambda w: -w[0])
    out = []
    # a beat: a question answered short by another voice - setup and payoff in a few seconds, the one comic shape that
    # production facts can see without understanding a word
    beats = []
    for k in range(1, len(heard)):
        ask, answer = heard[k - 1], heard[k]
        if ask.get("role") != "speech" or answer.get("role") != "speech" or ask.get("speaker") == answer.get("speaker"):
            continue
        reply = cues[answer["id"]]["end"] - cues[answer["id"]]["start"]
        seconds = cues[answer["id"]]["end"] - cues[ask["id"]]["start"]
        if (ask.get("text") or "").rstrip(" '\"»«“”‚‘’").endswith("?") and reply <= 3.5 and 3.0 <= seconds <= 20.0:
            beats.append((values[k - 1] + values[k] + 2.0 - seconds / 10, k - 1, k, seconds))
    for score, a, b, seconds in sorted(beats, key=lambda w: -w[0])[:1]:
        here = (index[heard[a]["id"]], index[heard[b]["id"]])
        if any(overlap(here, other) > 0 for other in taken):
            continue
        out.append({"part": part["id"], "from": heard[a]["id"], "to": heard[b]["id"], "skip": [],
                    "title": quote([heard[b].get("text") or ""], 46, 0).strip("«»\"'„“ "), "kind": "exchange", "form": "beat",
                    "payoff": heard[b].get("text") or "", "why": f"Found by production facts, not by understanding the story: a question "
                    f"answered short by another voice - setup and payoff in {seconds:.0f} seconds.", "hook": "", "listen": "", "standalone": 2,
                    "spoiler": "none", "by": "facts", "status": "proposed", "seconds": round(seconds, 2)})
        taken.append(here)
    for score, a, b, seconds in windows:
        here = (index[heard[a]["id"]], index[heard[b]["id"]])
        if score <= 1.0 or any(overlap(here, other) > 0 for other in taken):
            continue
        stretch_segments = heard[a: b + 1]
        speakers = list(dict.fromkeys(names.get(s.get("speaker"), "?") for s in stretch_segments if s.get("role") in {"speech", "thought"}))
        turns = sum(1 for x, y in itertools.pairwise(stretch_segments) if x.get("role") == y.get("role") == "speech" and x.get("speaker") != y.get("speaker"))
        strong = sum(1 for s in stretch_segments if any(r.get("level") == "ear" for r in ((st.take(s, s.get("pick")) or {}).get("screen") or {}).get("reasons") or []))
        good = sum(1 for s in stretch_segments if ((st.take(s, s.get("pick")) or {}).get("heard") or {}).get("verdict") == "good")
        reasons = [f"{turns} turn{'s' if turns != 1 else ''} between {' and '.join(speakers[:3])}" if turns else "",
                   f"{strong} strong deliver{'ies' if strong != 1 else 'y'}" if strong else "",
                   f"{good} take{'s' if good != 1 else ''} you kept by ear" if good else ""]
        first_line = next((s for s in stretch_segments if s.get("role") == "speech"), stretch_segments[0])
        out.append({"part": part["id"], "from": heard[a]["id"], "to": heard[b]["id"], "skip": [],
                    "title": quote([first_line.get("text") or ""], 46, 0).strip("«»\"'„“ "), "kind": "dialogue" if turns else "performance",
                    "why": "Found by production facts, not by understanding the story: " + (", ".join(r for r in reasons if r) or "voices and direction") + ".",
                    "hook": "", "listen": "", "standalone": 2, "spoiler": "none", "by": "facts", "status": "proposed", "seconds": round(seconds, 2)})
        taken.append(here)
        if len(out) >= count:
            break
    return out


# ── shorts: documents ──────────────────────────────────────────────────


def short_dir(store: st.CreatorStore, work_id: str, short_id: str) -> Path:
    return store.work_dir(work_id) / "shorts" / st.check_id(short_id, "short id")


def sources_dir(store: st.CreatorStore, work_id: str) -> Path:
    return store.work_dir(work_id) / "shorts" / "sources"


def list_shorts(store: st.CreatorStore, work_id: str) -> list[dict]:
    folder = store.work_dir(work_id) / "shorts"
    out = []
    for file in sorted(folder.glob("sh*/short.json")) if folder.is_dir() else []:
        value = st.read_json(file)
        if isinstance(value, dict) and not value.get("deleted_at"):
            out.append(value)
    return sorted(out, key=lambda s: s.get("updated_at") or "", reverse=True)


def read_short(store: st.CreatorStore, work_id: str, short_id: str) -> dict:
    value = st.read_json(short_dir(store, work_id, short_id) / "short.json")
    if not isinstance(value, dict) or value.get("deleted_at"):
        raise MomentError("This short does not exist.", 404, "not_found")
    return value


def write_short(store: st.CreatorStore, work_id: str, short: dict) -> dict:
    short["revision"] = int(short.get("revision") or 0) + 1
    short["updated_at"] = st.now()
    st.atomic_write(short_dir(store, work_id, short["id"]) / "short.json", json.dumps(short, ensure_ascii=False, indent=1))
    return short


def default_transition(previous: dict | None, clip: dict, parts: dict[str, dict], bed: bool) -> dict:
    """How a clip comes in after the one before when nobody said: continuous passages of one scene follow on; a jump
    elsewhere is a breath of silence, or the music carries it when there is a bed."""
    if previous is not None and previous.get("part") == clip.get("part"):
        part = parts.get(clip["part"]) or {}
        index = segment_index(part)
        if previous.get("to") in index and clip.get("from") in index and index[clip["from"]] - index[previous["to"]] in (1, 2):
            return {"kind": "cut", "ms": TRANSITION_MS["cut"]}
    kind = "music" if bed else "pause"
    return {"kind": kind, "ms": TRANSITION_MS[kind]}


def new_clip(moment: dict, number: int) -> dict:
    return {"id": f"k{number}", "part": moment["part"], "from": moment["from"], "to": moment["to"], "skip": list(moment.get("skip") or []),
            "moment": moment.get("id"), "start_word": 0, "end_word": None, "keep_music": True, "keep_sound": True, "layers_db": 0.0,
            "gain_db": 0.0, "transition": None, "source": None}


def normalise_short(short: dict, parts: dict[str, dict], work: dict) -> dict:
    """Bring a short into shape after an edit: ids, known fields, numbers in range, transitions where missing."""
    tracks = {t["id"] for t in work.get("music") or []}
    bed = dict(short.get("bed") or {})
    bed = {"track": bed.get("track") if bed.get("track") in tracks else None, "level": bed.get("level") if bed.get("level") in BED_LEVELS else "low",
           "intro_s": round(max(0.0, min(8.0, float(bed.get("intro_s", 1.2) or 0.0))), 2),
           "outro_s": round(max(0.0, min(10.0, float(bed.get("outro_s", 2.5) or 0.0))), 2),
           "offset_s": round(max(0.0, float(bed.get("offset_s") or 0.0)), 2)}
    clips, used = [], set()
    for k, raw in enumerate(short.get("clips") or []):
        if not isinstance(raw, dict) or not raw.get("part") or not raw.get("from"):
            continue
        clip = {**new_clip({"part": raw["part"], "from": raw["from"], "to": raw.get("to") or raw["from"]}, k + 1), **raw}
        clip_id = str(clip.get("id") or f"k{k + 1}")
        number = k + 1
        while clip_id in used:
            number += 1
            clip_id = f"k{number}"
        used.add(clip_id)
        clip["id"] = clip_id
        clip["skip"] = [str(s) for s in clip.get("skip") or []]
        clip["start_word"] = max(0, _int(clip.get("start_word"), 0) or 0)
        clip["end_word"] = _int(clip.get("end_word"))
        fade = float(clip.get("end_fade") or 0.0) if clip["end_word"] is not None else 0.0
        if fade > 0:  # fade out from the last word instead of stopping there (only where a clip ends inside a line)
            clip["end_fade"] = round(max(0.5, min(6.0, fade)), 1)
        else:
            clip.pop("end_fade", None)
        for key, low, high in (("gain_db", -12.0, 12.0), ("layers_db", -24.0, 9.0)):
            clip[key] = round(max(low, min(high, float(clip.get(key) or 0.0))), 1)
        for key in ("lead_s", "tail_s"):
            if clip.get(key) is not None:
                clip[key] = round(max(0.0, min(MARGIN_S - 0.2, float(clip[key]))), 2)
        clip["keep_music"] = bool(clip.get("keep_music", True))
        clip["keep_sound"] = bool(clip.get("keep_sound", True))
        transition = clip.get("transition") if isinstance(clip.get("transition"), dict) else None
        if transition is None or transition.get("kind") not in TRANSITIONS:
            transition = default_transition(clips[-1] if clips else None, clip, parts, bool(bed["track"]))
        transition = {"kind": transition["kind"], "ms": int(max(0, min(6000, _int(transition.get("ms"), TRANSITION_MS[transition["kind"]]) or 0)))}
        clip["transition"] = transition  # how THIS clip comes in after the one before (ignored for the first)
        clips.append(clip)
    fmt = short.get("format") if short.get("format") in FORMATS else "short"
    target = short.get("target") if isinstance(short.get("target"), dict) else None
    if target:
        low, high = max(5, _int(target.get("min"), 30) or 30), max(5, _int(target.get("max"), 60) or 60)
        target = {"min": min(low, high), "max": max(low, high)}
    return {**short, "clips": clips, "bed": bed, "format": fmt, "target": target,
            **{key: _text(short.get(key), limit) for key, limit in (("title", 120), ("hook", 120), ("caption", 600), ("end_card", 160))}}


def editable(short: dict) -> dict:
    return {key: json.loads(json.dumps(short.get(key))) for key in SHORT_FIELDS}


def signature(short: dict, sources: dict[str, dict], work: dict) -> str:
    """What a render of this short is made from: its decisions, the recordings of its clips, the bed's file."""
    tracks = {t["id"]: t.get("sha") for t in work.get("music") or []}
    clips = [{**{k: v for k, v in clip.items() if k not in {"moment", "acknowledged"}},
              "recording": (sources.get(clip.get("source") or "") or {}).get("id")} for clip in short.get("clips") or []]
    # raise "reel" when the montage changes what the same short sounds like; "words" when only a cut inside a line does
    # (a short without one keeps its render)
    inside = any(clip.get("start_word") or clip.get("end_word") is not None for clip in clips)
    return st.fingerprint(clips, short.get("bed"), tracks.get((short.get("bed") or {}).get("track") or ""), short.get("hook"),
                          short.get("end_card"), short.get("title"), "reel", 3, *(("words", 2) if inside else ()))


# ── sources: the stretch of a mix a clip plays from ────────────────────


def read_range(file: Path, start_s: float, end_s: float):
    """``(samples, rate)`` of a PCM WAV between two times; mono ``(n,)`` or stereo ``(n, 2)``; zeros past the end."""
    import numpy as np

    with wave.open(str(file), "rb") as handle:
        rate, channels, total = handle.getframerate(), handle.getnchannels(), handle.getnframes()
        first = max(0, round(start_s * rate))
        frames = max(0, round(end_s * rate) - first)
        if first < total:
            handle.setpos(first)
            raw = handle.readframes(min(frames, total - first))
        else:
            raw = b""
    data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    data = data.reshape(-1, channels) if channels > 1 else data
    if len(data) < frames:
        pad = np.zeros((frames - len(data), channels) if channels > 1 else frames - len(data), dtype=np.float32)
        data = np.concatenate([data, pad])
    return (data[:, :2] if channels > 2 else data), rate


def wav_bytes(samples, rate: int) -> bytes:
    import numpy as np

    data = np.asarray(samples, dtype=np.float32)
    channels = 1 if data.ndim == 1 else data.shape[1]
    pcm = (np.clip(data, -1.0, 1.0) * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


def mix_layers(store: st.CreatorStore, work_id: str, part_id: str, cut_id: str, cue_sheet: dict) -> dict[str, Path]:
    """The layer files of a mix: ``voice``, ``music``, ``sound`` - or the master as the voice of a mix without layers."""
    cut = store.cut_dir(work_id, part_id, cut_id)
    stems = cue_sheet.get("stems") or {}
    layers = {name: cut / file for name, file in stems.items() if name in {"voice", "music", "sound"} and (cut / file).is_file()}
    return layers if "voice" in layers else {"voice": cut / "master.wav"}


def from_mix(part: dict, cut_id: str, cue_sheet: dict, segment_ids: list[str], margin_s: float = MARGIN_S) -> dict:
    """A source as it would be kept: the stretch of a mix around these passages, its lines, what lies under it."""
    bounds = stretch(cue_sheet, segment_ids)
    if bounds is None:
        raise MomentError("These passages are not in that mix.", 409, "not_in_mix")
    duration = float(cue_sheet.get("duration") or bounds[1])
    start, end = max(0.0, bounds[0] - margin_s), min(duration, bounds[1] + margin_s)
    wanted = set(segment_ids)
    cues_in = [cue for cue in cue_sheet.get("cues") or [] if cue["end"] > start and cue["start"] < end]
    keep = ("segment", "scene", "speaker", "role", "start", "end", "text", "spoken", "source_span", "direction", "gap_ms", "gain_db", "entry",
            "speech_start", "speech_end", "take")
    relative = []
    for cue in cues_in:
        item = {k: cue[k] for k in keep if k in cue}
        for key in ("start", "end", "speech_start", "speech_end"):
            if item.get(key) is not None:
                item[key] = round(item[key] - start, 3)
        item["inside"] = cue["segment"] in wanted
        relative.append(item)
    record = next((c for c in part.get("cuts") or [] if c["id"] == cut_id), {})
    assets = {item.get("asset") for item in cue_sheet.get("sound") or [] if item.get("end", 0) > start and item.get("start", 0) < end}
    layers = sorted({"voice", *(name for name in (cue_sheet.get("stems") or {}) if name in {"music", "sound"})})
    return {
        "id": "src-" + st.fingerprint(part["id"], cut_id, round(start, 3), round(end, 3)), "part": part["id"], "part_title": part.get("title"),
        "cut": cut_id, "signature": record.get("signature"),
        "preview": bool(record.get("preview")), "start": round(start, 3), "end": round(end, 3), "layers": layers,
        "timing": cue_sheet.get("timing") or "classic", "cues": relative, "speakers": cue_sheet.get("speakers") or {},
        "scenes": [s for s in cue_sheet.get("scenes") or [] if s.get("id") in {c.get("scene") for c in relative}],
        "music": [{k: v for k, v in item.items() if k in {"title", "track", "start", "end", "level_db"}} | {"start": round(max(0.0, item["start"] - start), 3), "end": round(min(end, item["end"]) - start, 3)}
                  for item in cue_sheet.get("music") or [] if item.get("end", 0) > start and item.get("start", 0) < end],
        "sound": [{k: v for k, v in item.items() if k in {"kind", "name", "asset", "title", "level_db", "segment"}} | {"start": round(max(0.0, item["start"] - start), 3), "end": round(min(end, item["end"]) - start, 3)}
                  for item in cue_sheet.get("sound") or [] if item.get("end", 0) > start and item.get("start", 0) < end],
        "credits": [c for c in cue_sheet.get("credits") or [] if c.get("asset") in assets],
        "created_at": st.now(),
    }


def excerpt(store: st.CreatorStore, work_id: str, part: dict, cut_id: str, cue_sheet: dict, segment_ids: list[str],
            margin_s: float = MARGIN_S) -> dict:
    """Keep the stretch of a mix that holds these passages (with room around them), layer by layer, as a source.
    The same stretch of the same mix is one source for every short that uses it."""
    source = from_mix(part, cut_id, cue_sheet, segment_ids, margin_s)
    folder = sources_dir(store, work_id) / source["id"]
    existing = st.read_json(folder / "source.json")
    if isinstance(existing, dict) and existing.get("id") == source["id"]:
        return existing
    temporary = folder.with_name(f".{source['id']}.tmp")
    temporary.mkdir(parents=True, exist_ok=True)
    rates = {}
    for name, file in mix_layers(store, work_id, part["id"], cut_id, cue_sheet).items():
        samples, rate = read_range(file, source["start"], source["end"])
        rates[name] = rate
        st.atomic_write_bytes(temporary / f"{name}.wav", wav_bytes(samples, rate))
    source["rates"] = rates
    source["layers"] = sorted(rates)
    st.atomic_write(temporary / "source.json", json.dumps(source, ensure_ascii=False, indent=1))
    try:
        temporary.rename(folder)
    except OSError:  # made by another request in the meantime: theirs is the same stretch
        import shutil

        shutil.rmtree(temporary, ignore_errors=True)
        made = st.read_json(folder / "source.json")
        if isinstance(made, dict):
            return made
        raise
    return source


def source_files(store: st.CreatorStore, work_id: str, source: dict) -> tuple[dict[str, Path], float]:
    """Where a source's layers are read from, and from which time: its own files, or (a moment heard before any short
    keeps it) the mix itself."""
    if source.get("rates"):
        folder = sources_dir(store, work_id) / source["id"]
        return {name: folder / f"{name}.wav" for name in source.get("layers") or []}, 0.0
    cue_sheet = sheet(store.cut_dir(work_id, source["part"], source["cut"])) or {}
    return mix_layers(store, work_id, source["part"], source["cut"], cue_sheet), float(source["start"])


def read_source(store: st.CreatorStore, work_id: str, source_id: str | None) -> dict | None:
    if not source_id:
        return None
    value = st.read_json(sources_dir(store, work_id) / st.check_id(source_id, "source id") / "source.json")
    return value if isinstance(value, dict) else None


def source_covers(source: dict | None, ids: list[str]) -> bool:
    return bool(source) and set(ids) <= {cue["segment"] for cue in source.get("cues") or []}


def clip_ids(work: dict, part: dict | None, clip: dict) -> list[str]:
    return heard_ids(work, part, clip["from"], clip["to"], clip.get("skip")) if part else []


def source_state(store: st.CreatorStore, work: dict, part: dict | None, clip: dict, source: dict | None) -> dict:
    """Whether a clip still matches its chapter, and what differs when it does not.

    ``state``: ``current`` (it plays from the chapter's newest mix that has it), ``same`` (the chapter was mixed again;
    nothing about this stretch changed), ``changed`` (``reasons`` say what: a passage has another take, the music or
    the sound under it, the timing between its lines, its level), ``pending`` (the chapter has changes here that are
    not produced yet), ``gone`` (a passage of the clip is no longer in the chapter: the short keeps its recording),
    ``unmixed`` (nothing to play yet)."""
    if part is None:
        return {"state": "gone", "reasons": ["The chapter was removed. The short keeps the recording it was made with."]}
    if not span(part, clip["from"], clip["to"]):
        return {"state": "gone", "reasons": ["A passage of this clip is no longer in the chapter (its text was changed or split). The short keeps the recording it was made with."]}
    ids = clip_ids(work, part, clip)
    by_id = {seg["id"]: seg for seg in part.get("segments") or []}
    from . import document as doc

    pending = [i for i in ids if doc.state(work, by_id[i], part.get("paths")).get("state") in {"stale", "missing", "pending"}]
    newest = mix_for(store, work["id"], part, ids)
    if newest is None:
        return {"state": "unmixed" if source is None else ("pending" if pending else "gone"),
                "reasons": ["This stretch is not in a mix yet."] if source is None else ["The chapter has no mix with this stretch any more."]}
    if source is None:
        return {"state": "unmixed", "reasons": [], "cut": newest[0]}
    if newest[0] == source.get("cut"):
        return {"state": "pending" if pending else "current", "reasons": [f"{len(pending)} passage{'s' if len(pending) != 1 else ''} changed in the chapter, not produced yet."] if pending else [], "cut": newest[0]}
    then = {cue["segment"]: cue for cue in source.get("cues") or []}
    now = {cue["segment"]: cue for cue in newest[1].get("cues") or []}
    reasons = []
    retaken = [i for i in ids if i in then and i in now and (then[i].get("take") or {}).get("id") != (now[i].get("take") or {}).get("id")]
    if retaken:
        words = [f"“{quote([by_id[i].get('text') or ''], 36, 0)}”" for i in retaken[:2]]
        reasons.append(f"{len(retaken)} passage{'s have' if len(retaken) != 1 else ' has'} a new take ({', '.join(words)}{'…' if len(retaken) > 2 else ''}).")
    if [i for i in ids if i not in then]:
        reasons.append("The clip has passages its recording does not have.")
    gaps = [i for i in ids[1:] if i in then and i in now and abs(int(then[i].get("gap_ms") or 0) - int(now[i].get("gap_ms") or 0)) > 60]
    if gaps:
        reasons.append(f"The timing between its lines changed ({len(gaps)} pause{'s' if len(gaps) != 1 else ''}).")
    levels = [i for i in ids if i in then and i in now and abs(float(then[i].get("gain_db") or 0) - float(now[i].get("gain_db") or 0)) > 1.0
              and i not in retaken]
    if levels:
        reasons.append("The level of its voices changed.")
    bounds = stretch(newest[1], ids)
    if bounds:
        start, end = bounds

        def under(items: list[dict], offset: float) -> list[tuple]:
            return sorted((item.get("track") or item.get("asset") or item.get("title"), round(float(item.get("level_db") or 0), 1))
                          for item in items if item.get("end", 0) + offset > start and item.get("start", 0) + offset < end)

        if under(newest[1].get("music") or [], 0.0) != under(source.get("music") or [], float(source.get("start") or 0)):
            reasons.append("The music under it changed.")
        if under(newest[1].get("sound") or [], 0.0) != under(source.get("sound") or [], float(source.get("start") or 0)):
            reasons.append("The sound under it changed.")
    if pending:
        reasons.append(f"{len(pending)} passage{'s' if len(pending) != 1 else ''} changed in the chapter, not produced yet.")
    if not reasons:
        return {"state": "same", "reasons": [], "cut": newest[0]}
    return {"state": "changed" if any(not r.endswith("not produced yet.") for r in reasons) else "pending", "reasons": reasons, "cut": newest[0]}


# ── words: where a clip may start and end inside a passage ─────────────


def cue_words(cue: dict, doc: dict | None) -> list[dict]:
    """A cue's shown words with times (seconds of the cue's own timeline), measured where the take is aligned,
    otherwise shared out by letters over the heard speech and marked ``estimated``."""
    from . import words as wd

    words = wd.cue_words(cue, doc) if doc is not None else None
    if words:
        return words
    shown = (cue.get("text") or "").split()
    start = float(cue.get("speech_start") if cue.get("speech_start") is not None else cue["start"])
    end = float(cue.get("speech_end") if cue.get("speech_end") is not None else cue["end"])
    weights = [len(w) + 1 for w in shown]
    total = sum(weights) or 1
    out, cursor = [], start
    for word, weight in zip(shown, weights, strict=True):
        step = (end - start) * weight / total
        out.append({"text": word, "start": round(cursor, 3), "end": round(cursor + step, 3), "estimated": True})
        cursor += step
    return out


# ── the montage of a short ─────────────────────────────────────────────


def _ramp(n: int, up: bool):
    import numpy as np

    if n <= 0:
        return np.ones(0, dtype=np.float32)
    curve = np.sin(np.linspace(0.0, np.pi / 2, n, dtype=np.float32)) ** 2
    return curve if up else curve[::-1]


def _stereo(samples):
    import numpy as np

    return samples if samples.ndim == 2 else np.repeat(samples[:, None], 2, axis=1)


class Layers:
    """A source's layers at the master rate, loaded once per render. ``files``: layer name -> WAV, read from ``offset``
    seconds (0 for a kept source; the stretch's start when it is read from the mix itself)."""

    def __init__(self, files: dict[str, Path], source: dict, offset: float = 0.0) -> None:
        from . import music as mu

        self.source = source
        self.data = {}
        for name, file in files.items():
            if not Path(file).is_file():
                continue
            samples, rate = read_range(Path(file), offset, offset + float(source["end"]) - float(source["start"]))
            if samples.ndim == 1:
                samples = mu.upsample(samples, rate, MASTER_RATE) if rate != MASTER_RATE else samples
            elif rate != MASTER_RATE:
                import numpy as np

                samples = np.stack([mu.upsample(samples[:, c], rate, MASTER_RATE) for c in range(2)], axis=1)
            self.data[name] = samples

    def piece(self, name: str, a: float, b: float):
        """``name`` between two source times (zeros where the source has nothing)."""
        import numpy as np

        layer = self.data.get(name)
        frames = max(0, round((b - a) * MASTER_RATE))
        stereo = name != "voice"
        out = np.zeros((frames, 2) if stereo else frames, dtype=np.float32)
        if layer is None or frames == 0:
            return out
        first = round(a * MASTER_RATE)
        lo, hi = max(0, first), min(len(layer), first + frames)
        if hi > lo:
            out[lo - first: hi - first] = _stereo(layer[lo:hi]) if stereo else (layer[lo:hi] if layer.ndim == 1 else layer[lo:hi].mean(axis=1))
        return out


END_FADES = (1.5, 3.0)   # "fade out from here": how long the voice takes to fade after the chosen word (seconds)


def word_cut(words: list[dict], k: int, side: str, quiet=None) -> tuple[float, float]:
    """Where a line is cut inside, next to word ``k``: ``(time, ramp seconds)``. ``side`` ``end`` keeps word ``k`` and
    loses the next; ``start`` keeps word ``k`` and loses the one before.

    Connected speech leaves little between two words (80 ms between "hätte" and "gerne"), and a fixed margin after a
    word lets the next one begin. The cut goes where the voice is quietest between the two words (``quiet(a, b)``
    measures it in the recording and returns the latest of the quietest moments: the silence before the next word's
    burst rather than the closure inside the kept word's last consonant), else to the middle of the gap the word
    times show; the ramp fits into the gap, so the kept word stays whole. Estimated word times are searched more
    widely."""
    word = words[k]
    wide = 0.12 if word.get("estimated") else 0.0
    if side == "end":
        nxt = words[k + 1]
        end, start_next = float(word["end"]), float(nxt["start"])
        fallback = min(end + 0.14, max(end + 0.02, (end + start_next) / 2))
        lo, hi = end - 0.02 - wide, min(max(start_next, end) + 0.04 + wide, end + 0.22 + wide)
        at = quiet(lo, hi) if quiet and hi - lo >= 0.02 else None
        at = fallback if at is None else at
        return at, max(0.012, min(0.05, at - end))
    prev = words[k - 1]
    start, end_prev = float(word["start"]), float(prev["end"])
    fallback = max(start - 0.06, min(start - 0.01, (start + end_prev) / 2))
    lo, hi = max(min(end_prev, start) - 0.04 - wide, start - 0.22 - wide), start + 0.02 + wide
    at = quiet(lo, hi) if quiet and hi - lo >= 0.02 else None
    at = fallback if at is None else at
    return at, max(0.008, min(0.03, start - at))


def clip_plan(clip: dict, source: dict, words_of, quiet=None) -> dict:
    """Where a clip's voice and its room lie in its source, which stretches are left out, and its lines.

    ``words_of(cue) -> words`` gives a cue's words in source time (for cutting inside a passage); ``quiet(a, b, lean)``
    the quietest moment of the voice between two source times (``word_cut``). A clip that ends inside a line may fade
    out from its last word (``end_fade`` seconds) instead of stopping there."""
    cues = [cue for cue in source.get("cues") or []]
    order = [cue["segment"] for cue in cues]
    if clip["from"] not in order or clip["to"] not in order:
        raise MomentError("The clip's passages are not in its recording.", 409, "not_in_source")
    a, b = sorted((order.index(clip["from"]), order.index(clip["to"])))
    left_out = set(clip.get("skip") or [])
    kept = [cue for cue in cues[a: b + 1] if cue["segment"] not in left_out]
    if not kept:
        raise MomentError("Every passage of this clip is left out.", 400, "empty_clip")
    lines = [{"cue": cue, "start": float(cue["start"]), "end": float(cue["end"]), "words": None, "first": 0, "last": None} for cue in kept]
    estimated = False
    first, last = lines[0], lines[-1]
    if clip.get("start_word"):
        words = words_of(first["cue"])
        k = min(int(clip["start_word"]), max(0, len(words) - 1))
        if words and k > 0:
            at, ramp = word_cut(words, k, "start", quiet)
            first["start"] = max(first["start"], at)
            first["ramp_in"] = ramp
            first["first"] = k
            estimated = estimated or bool(words[k].get("estimated"))
    if clip.get("end_word") is not None:
        words = words_of(last["cue"])
        k = int(clip["end_word"])
        if words and k < len(words) - 1 and (len(lines) > 1 or k >= first["first"]):
            fade = float(clip.get("end_fade") or 0.0)
            if fade > 0:  # the voice goes on and fades away after the chosen word, never past the end of its line
                word_end = float(words[k]["end"])
                last["end"] = min(last["end"], word_end + fade)
                last["ramp_out"], last["fade"] = max(0.012, last["end"] - word_end), True
            else:
                at, ramp = word_cut(words, k, "end", quiet)
                last["end"] = min(last["end"], at)
                last["ramp_out"] = ramp
            last["last"] = k
            estimated = estimated or bool(words[k].get("estimated"))
    # what is left out inside the clip: cut from halfway into the pause before it to halfway into the pause after it
    holes = []
    for k in range(1, len(lines)):
        before, after = lines[k - 1], lines[k]
        between = [cue for cue in cues if before["cue"]["end"] <= cue["start"] < after["cue"]["start"] and cue["segment"] in left_out]
        if not between:
            continue
        heard_end = float(before["cue"].get("speech_end") or before["end"])
        heard_start = float(after["cue"].get("speech_start") or after["start"])
        first_gap = max(0.0, float(between[0].get("speech_start") or between[0]["start"]) - heard_end)
        last_gap = max(0.0, heard_start - float(between[-1].get("speech_end") or between[-1]["end"]))
        pause = max(0.25, min(0.9, (first_gap + last_gap) / 2))
        x = min(before["end"], heard_end + pause / 2)
        y = max(after["start"], heard_start - pause / 2)
        if y > x:
            holes.append((x, y))
    voice_start = lines[0]["start"]
    voice_end = lines[-1]["end"]
    return {"lines": lines, "holes": holes, "voice_start": voice_start, "voice_end": voice_end, "estimated": estimated,
            "available": (0.0, float(source["end"]) - float(source["start"]))}


def quiet_finder(audio: Layers | None):
    """``quiet(a, b)``: the latest moment between two source times where the voice is within 4 dB of its quietest
    there (5 ms frames, smoothed over 15 ms), or ``None`` without a voice layer."""
    import numpy as np

    if audio is None or audio.data.get("voice") is None:
        return None
    hop = int(0.005 * MASTER_RATE)

    def quiet(a: float, b: float) -> float | None:
        voice = audio.piece("voice", a, b)
        frames = len(voice) // hop
        if frames < 3:
            return None
        energy = (voice[: frames * hop].reshape(frames, hop).astype(np.float64) ** 2).mean(axis=1)
        smooth = np.convolve(energy, np.ones(3) / 3, mode="same")
        level = 10 * np.log10(smooth + 1e-12)
        candidates = np.where(level <= level.min() + 4.0)[0]
        return a + (int(candidates[-1]) + 0.5) * hop / MASTER_RATE

    return quiet


def _ranges(start: float, end: float, holes: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out, cursor = [], start
    for a, b in holes:
        if a > cursor:
            out.append((cursor, a))
        cursor = max(cursor, b)
    if end > cursor:
        out.append((cursor, end))
    return out


def edges(transition: dict | None) -> tuple[float, float, float]:
    """For a transition into a clip: room the clip before keeps after its last words, room this clip has before its
    first words, and how long the two overlap. All in seconds; the silence between the voices is ``ms``."""
    kind = (transition or {}).get("kind") or "pause"
    gap = max(0.0, float((transition or {}).get("ms", TRANSITION_MS.get(kind, 900))) / 1000)
    if kind == "cut":
        return gap / 2, gap / 2, 0.0
    if kind == "crossfade":
        return gap, gap, gap
    if kind == "dip":
        return gap / 2, gap / 2, 0.0
    if kind == "music":
        return min(0.35, gap / 2), min(0.35, gap / 2), 0.0
    return min(0.3, gap / 2), min(0.2, gap / 2), 0.0  # pause


def render(short: dict, sources: dict[str, dict], readers: dict[str, Layers], *, words_of=None, tracks: dict | None = None,
           load_track=None, speakers: dict | None = None) -> dict:
    """The montage of a short: ``{"master", "voice", "rate", "cues", "clips", "duration", "credits", "bed"}``.

    Each clip plays from its source: the voice of its kept passages only (a neighbour's last word never leaks in),
    the place and the music under it as they were mixed (when kept), its room shaped by the transitions. The
    silence between two clips' voices is the transition's ``ms``. A bed from the work's music lies under everything,
    ducked under the voices. One gain brings the speech to ``REEL_ACTIVE_DB``; the layers keep their balance."""
    import numpy as np

    from . import mix as mx
    from . import music as mu

    clips = [clip for clip in short.get("clips") or [] if clip.get("source") in sources]
    if not clips:
        raise MomentError("This short has no clip with a recording yet.", 400, "empty_short")
    words_of = words_of or (lambda cue: cue_words(cue, None))
    bed = short.get("bed") or {}
    has_bed = bool(bed.get("track") and tracks and bed["track"] in tracks)
    loaded = readers
    plans = [clip_plan(clip, sources[clip["source"]], words_of, quiet_finder(loaded.get(clip["source"]))) for clip in clips]
    rate = MASTER_RATE

    # where each clip's window lies in its source, and where its voice starts in the short
    windows = []
    for k, (clip, plan) in enumerate(zip(clips, plans, strict=True)):
        lo, hi = plan["available"]
        before = edges(clip.get("transition"))[1] if k else float(clip.get("lead_s") if clip.get("lead_s") is not None else LEAD_S)
        after = edges(clips[k + 1].get("transition"))[0] if k + 1 < len(clips) else float(clip.get("tail_s") if clip.get("tail_s") is not None else TAIL_S)
        start = max(lo, plan["voice_start"] - before)
        end = min(hi, plan["voice_end"] + after)
        windows.append((start, end, plan["voice_start"] - start, end - plan["voice_end"]))
    intro = float(bed.get("intro_s") or 0.0) if has_bed else 0.0
    placed, cursor_voice_end = [], 0.0
    for k, (clip, plan, window) in enumerate(zip(clips, plans, windows, strict=True)):
        start, end, _before, _after = window
        ranges = _ranges(start, end, plan["holes"])
        length = sum(b - a for a, b in ranges)
        voice_offset = _to_window(plan["voice_start"], ranges)
        if k == 0:
            at = intro if intro else 0.1  # the music alone first, then the place, then the voice
        else:
            gap = float((clip.get("transition") or {}).get("ms", TRANSITION_MS["pause"])) / 1000
            at = cursor_voice_end + gap - voice_offset
        placed.append({"clip": clip, "plan": plan, "ranges": ranges, "at": at, "length": length})
        cursor_voice_end = at + _to_window(plan["voice_end"], ranges)
    outro = float(bed.get("outro_s") or 0.0) if has_bed else 0.0
    total = max(p["at"] + p["length"] for p in placed) + outro + 0.25
    frames = math.ceil(total * rate)
    voice = np.zeros(frames, dtype=np.float32)
    layers = np.zeros((frames, 2), dtype=np.float32)
    cues, clip_rows, credits = [], [], {}
    for k, item in enumerate(placed):
        clip, plan, ranges, at = item["clip"], item["plan"], item["ranges"], item["at"]
        source = sources[clip["source"]]
        audio = loaded[clip["source"]]
        transition_in = clip.get("transition") if k else None
        transition_out = clips[k + 1].get("transition") if k + 1 < len(clips) else None
        fade_in = _fade_for(transition_in, first=k == 0, intro=intro)
        fade_out = _fade_for(transition_out, last=k + 1 == len(clips))
        gain = 10 ** (float(clip.get("gain_db") or 0.0) / 20)
        layer_gain = gain * 10 ** (float(clip.get("layers_db") or 0.0) / 20)
        mask_lines = plan["lines"]
        pieces_voice, pieces_layers = [], []
        for a, b in ranges:
            v = audio.piece("voice", a, b) * _voice_mask(mask_lines, a, b)
            lay = np.zeros((len(v), 2), dtype=np.float32)
            if clip.get("keep_music", True):
                lay += audio.piece("music", a, b)
            if clip.get("keep_sound", True):
                lay += audio.piece("sound", a, b)
            pieces_voice.append(v)
            pieces_layers.append(lay)
        v = np.concatenate(pieces_voice) if pieces_voice else np.zeros(0, np.float32)
        lay = np.concatenate(pieces_layers) if pieces_layers else np.zeros((0, 2), np.float32)
        joins = np.cumsum([round((b - a) * rate) for a, b in ranges])[:-1]
        for join in joins:  # a passage left out: the place continues, crossfaded over 40 ms instead of a click
            n = min(int(0.02 * rate), join, len(lay) - join)
            if n > 0:
                lay[join - n: join] *= _ramp(n, False)[:, None]
                lay[join: join + n] *= _ramp(n, True)[:, None]
        n_in, n_out = min(len(lay), int(fade_in * rate)), min(len(lay), int(fade_out * rate))
        if n_in:
            lay[:n_in] *= _ramp(n_in, True)[:, None]
        if n_out:
            lay[len(lay) - n_out:] *= _ramp(n_out, False)[:, None]
        first = round(at * rate)
        end = min(frames, first + len(v))
        if end > first:
            voice[first:end] += v[: end - first] * gain
            layers[first:end] += lay[: end - first] * layer_gain
        # the lines of this clip on the short's timeline
        for line in plan["lines"]:
            cue = line["cue"]
            reel_start = at + _to_window(line["start"], ranges)
            reel_end = at + _to_window(line["end"], ranges)
            shown = (cue.get("text") or "").split()
            if line["first"] or line["last"] is not None:
                shown = shown[line["first"]: (line["last"] + 1) if line["last"] is not None else None]
            if line.get("fade") and shown:  # what fades away is heard, not read: the words stop where the fade begins
                shown[-1] = shown[-1].rstrip(",;:") + " …"
            take = dict(cue.get("take") or {})
            take["offset_s"] = round(float(take.get("offset_s") or 0.0) + (line["start"] - float(cue["start"])), 3)
            segment = f"{source['part']}/{cue['segment']}"
            if any(existing["segment"] == segment for existing in cues):
                segment = f"{segment}#{k + 1}"
            cues.append({**{key: cue.get(key) for key in ("scene", "speaker", "role", "spoken", "source_span", "direction", "gap_ms", "gain_db") if key in cue},
                         "segment": segment, "start": round(reel_start, 3), "end": round(reel_end, 3), "text": " ".join(shown),
                         "take": take, "clip": clip["id"], "part": source["part"], "passage": cue["segment"],
                         **({"words_from": line["first"]} if line["first"] else {}),
                         **({"words_to": line["last"]} if line["last"] is not None else {})})
        for credit in source.get("credits") or []:
            if clip.get("keep_sound", True):
                credits[credit.get("asset") or credit.get("title")] = credit
        clip_rows.append({"id": clip["id"], "part": source["part"], "part_title": source.get("part_title"), "cut": source["cut"], "source": source["id"],
                          "from": clip["from"], "to": clip["to"], "start": round(at, 3), "end": round(at + item["length"], 3),
                          "voice_start": round(at + _to_window(plan["voice_start"], ranges), 3), "voice_end": round(at + _to_window(plan["voice_end"], ranges), 3),
                          "transition": (clip.get("transition") if k else None), "estimated_cut": plan["estimated"],
                          "music": bool(clip.get("keep_music", True)) and "music" in audio.data, "sound": bool(clip.get("keep_sound", True)) and "sound" in audio.data})
    # one gain for the whole short: the speech at the target, the layers in the balance they were mixed with
    speech_level = mx.active_db(voice, rate) if np.any(voice) else REEL_ACTIVE_DB
    bed_record = None
    if has_bed:
        track = tracks[bed["track"]]
        speech = [(c["start"], c["end"]) for c in cues]
        fade_out = max(1.0, min(outro or 2.0, 4.0))
        item = {"track": bed["track"], "start": 0.0, "end": max(0.5, total - 0.25 - fade_out), "offset_s": float(bed.get("offset_s") or 0.0),
                "level_db": BED_LEVELS.get(bed.get("level") or "low", BED_LEVELS["low"]), "duck": True, "speech": speech,
                "fade_in_s": max(0.4, min(intro or 1.0, 2.5)), "fade_out_s": fade_out, "swell_db": 6.0}
        music_bed = mu.render_bed([item], tracks, load_track, total, rate, speech_level_db=speech_level)
        layers[: len(music_bed)] += music_bed[: len(layers)]
        bed_record = {"track": bed["track"], "title": track.get("title"), "level": bed.get("level"), "start": 0.0, "end": round(total, 3)}
    master_gain = float(min(max(10 ** ((REEL_ACTIVE_DB - speech_level) / 20), 0.25), 4.0))
    stereo = mx.limit((_stereo(voice) + layers) * master_gain, ceiling=REEL_CEILING)
    voice_out = mx.limit(voice * master_gain, ceiling=REEL_CEILING)
    peak = mx.true_peak_db(stereo, rate)
    if peak is not None and peak > QA_TRUE_PEAK_DB - 0.1:
        # the limiter holds the samples; between them a wave can still rise (bright voices, sound design): lower the
        # whole short by what it rises above -1.1 dBTP - a fraction of a dB - instead of shipping an over
        trim = 10 ** ((QA_TRUE_PEAK_DB - 0.1 - peak) / 20)
        stereo, voice_out, master_gain = stereo * trim, voice_out * trim, master_gain * trim
        peak = round(peak + 20 * math.log10(trim), 2)
    return {"master": stereo, "voice": voice_out, "rate": rate, "cues": cues, "clips": clip_rows,
            "duration": round(frames / rate, 3), "credits": list(credits.values()), "bed": bed_record,
            "gain_db": round(20 * math.log10(master_gain), 1), "estimated": any(p["estimated"] for p in plans), "speakers": speakers or {},
            "qa": check(stereo, voice_out, rate, cues, clip_rows, peak=peak)}


QA_LEAK_DB = -60.0         # voice heard outside the kept lines above this is a leak
QA_LUFS = (-16.5, -12.5)   # around -14 LUFS, where social platforms normalise
QA_TRUE_PEAK_DB = -1.0
SPEECH_FLOOR_DB = -45.0    # what counts as voice when the silence between two clips is measured


def check(master, voice, rate: int, cues: list[dict], clips: list[dict], *, peak: float | None = None) -> dict:
    """What a render measures, independently of how it was made: voice outside the kept lines (a neighbour's word
    that leaked in), the silence heard between two clips against the one asked for, integrated loudness, true peak,
    clipped samples. ``problems`` says in words what is off; nothing here judges whether the short is good."""
    import numpy as np

    from . import mix as mx

    hop = max(1, int(rate * 0.01))
    n = len(voice) // hop
    level = 20 * np.log10(np.sqrt(np.mean(np.asarray(voice[: n * hop], dtype=np.float64).reshape(n, hop) ** 2, axis=1)) + 1e-12)
    inside = np.zeros(n, dtype=bool)
    for cue in cues:
        inside[max(0, int(cue["start"] * 100) - 3): min(n, int(cue["end"] * 100) + 4)] = True
    leak = float(level[~inside].max()) if (~inside).any() else -120.0
    silences = []
    speaking = level > SPEECH_FLOOR_DB
    for before, after in itertools.pairwise(clips):
        middle = int((before["voice_end"] + after["voice_start"]) / 2 * 100)
        left = np.where(speaking[max(0, int(before["voice_start"] * 100)): middle])[0]
        right = np.where(speaking[middle: min(n, int(after["voice_end"] * 100) + 1)])[0]
        if left.size and right.size:
            heard = (middle + int(right[0])) - (max(0, int(before["voice_start"] * 100)) + int(left[-1]) + 1)
            asked = int(((after.get("transition") or {}).get("ms")) or 0)
            silences.append({"clip": after["id"], "asked_ms": asked, "heard_ms": heard * 10})
    lufs = mx.loudness_lufs(master, rate)
    peak = mx.true_peak_db(master, rate) if peak is None else peak
    clipped = int(np.sum(np.abs(master) >= 0.999))
    problems = []
    if leak > QA_LEAK_DB:
        problems.append(f"A voice is heard outside the kept lines ({leak:.0f} dBFS).")
    for item in silences:
        if item["heard_ms"] < min(item["asked_ms"], 150) - 60 or item["heard_ms"] > item["asked_ms"] + 700:
            problems.append(f"The silence before clip {item['clip']} is {item['heard_ms']} ms (asked {item['asked_ms']} ms).")
    if lufs is not None and not QA_LUFS[0] <= lufs <= QA_LUFS[1]:
        problems.append(f"{lufs:.1f} LUFS: {'quieter' if lufs < QA_LUFS[0] else 'louder'} than social audio (about -14).")
    if peak is not None and peak > QA_TRUE_PEAK_DB:
        problems.append(f"True peak {peak:.1f} dBTP (above -1).")
    if clipped:
        problems.append(f"{clipped} clipped samples.")
    return {"ok": not problems, "problems": problems, "lufs": lufs, "true_peak_db": peak, "leak_db": round(leak, 1), "clipped": clipped,
            "silences": silences}


def _to_window(t: float, ranges: list[tuple[float, float]]) -> float:
    """A source time inside a clip's window, as seconds from the window's start (holes removed)."""
    offset = 0.0
    for a, b in ranges:
        if t <= b:
            return offset + max(0.0, t - a)
        offset += b - a
    return offset


def _voice_mask(lines: list[dict], a: float, b: float):
    """1 where a kept line is heard (from its start to its end), 0 elsewhere; 12 ms ramps at a line's own edges; where
    a line is cut inside, the ramp that fits into the gap between two words (``word_cut``); a fade from a word falls
    away quickly, then slowly to silence."""
    import numpy as np

    frames = max(0, round((b - a) * MASTER_RATE))
    mask = np.zeros(frames, dtype=np.float32)
    for line in lines:
        lo, hi = max(a, line["start"]), min(b, line["end"])
        if hi <= lo:
            continue
        x, y = round((lo - a) * MASTER_RATE), round((hi - a) * MASTER_RATE)
        mask[x:y] = 1.0
        up = int((line.get("ramp_in") or (0.03 if line["first"] else 0.012)) * MASTER_RATE)
        down = int((line.get("ramp_out") or (0.06 if line["last"] is not None else 0.012)) * MASTER_RATE)
        if lo == line["start"] and up:
            n = min(up, y - x)
            mask[x: x + n] *= _ramp(n, True)
        if hi == line["end"] and down:
            n = min(down, y - x)
            if line.get("fade"):
                mask[y - n: y] *= (1.0 - np.linspace(0.0, 1.0, n, dtype=np.float32)) ** 2
            else:
                mask[y - n: y] *= _ramp(n, False)
    return mask


def _fade_for(transition: dict | None, *, first: bool = False, last: bool = False, intro: float = 0.0) -> float:
    """How long a clip's place and music fade in (or out) at an edge."""
    if transition is None:
        return 0.9 if last else (min(1.2, max(0.3, intro)) if first else 0.3)
    kind = transition.get("kind")
    gap = float(transition.get("ms", TRANSITION_MS.get(kind, 900))) / 1000
    if kind == "cut":
        return 0.012
    if kind == "crossfade":
        return max(0.05, gap)
    if kind == "dip":
        return max(0.05, gap / 2)
    if kind == "music":
        return min(0.35, max(0.05, gap / 2))
    return min(0.25, max(0.05, gap / 2))
