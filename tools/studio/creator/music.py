"""Music: the tracks of a work, the score of a part, and the music in a cut (ADR-0011).

* A **track** belongs to the work (``work["music"]``, files under ``works/<work>/music``) so a show keeps its theme
  from episode to episode. Tracks are imported (a file the author made with an external generator, or their own).
* A **score** belongs to a part (``part["score"]``): a musical idea and a few **cues**. A cue is anchored to passages
  (``from`` / ``to`` segment ids, usually the first and last passage of scenes), never to seconds, so it follows the
  speech when takes, pauses or timing change. A cue without a track is a slot that waits for one; it carries the
  prompt the author can paste into a music generator.
* The **mix** happens when a cut is made (``production.cut``): the speech montage as before, then every cue becomes
  a music bed - looped if the track is shorter than its span, faded in and out, ducked under speech and lifted in the
  gaps. Changing a track or a fade makes a new cut from the same takes in seconds; no voice is rendered again. A cut
  with music is 48 kHz stereo and keeps the voice and the music as separate files beside the master.

numpy only (imported lazily); decoding uses ffmpeg when it is installed, plain PCM WAV otherwise.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

from . import mix as mx

MASTER_RATE = 48000
MIX_LEVELS = {"low": -19.0, "medium": -15.0, "high": -11.0}  # active level of a bed under speech, relative to the speech
# (owner 2026-11-27: -15 dB is the usual hand setting; -17 sat too low. A stored score keeps its own level_db.)
LEVELS = MIX_LEVELS
SECTION_LEVELS = {"quieter": -4.0, "normal": 0.0, "louder": 4.0}  # a section relative to the part's level
MAX_SECTIONS = 24
DEFAULTS = {"level_db": -15.0, "fade_in_s": 2.5, "fade_out_s": 3.5, "lead_in_s": 0.0, "tail_s": 0.0, "offset_s": 0.0, "duck": True}
SWELL_DB = 7.0           # how much a ducked bed rises where nobody speaks
SWELL_MIN_GAP_S = 1.2    # shorter gaps stay ducked: no pumping between sentences
LOOP_CROSSFADE_S = 2.0
MAX_CUES = 8
MAX_TRACK_S = 20 * 60
AUDIO_TYPES = (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".webm")

# What a music generator needs to make a usable underscore (Studio-owned model knowledge, checked 2026-11-26 against
# Google's Lyria 3 / Gemini app prompting tips: genre, mood, tempo, instruments, "instrumental", structure; tracks are
# about 30 s (Lyria 3) up to about 3 min (Lyria 3 Pro and later) - the Creator loops a bed that is shorter than its span).
GENERATOR_GUIDE = """How to write a prompt for a text-to-music generator (Gemini / Lyria and similar), for music under a voice:
- English, 40-90 words, one paragraph, no lyrics.
- Start with the genre or style and its era or setting, then the mood, then the tempo in BPM and the feel.
- Name 2-4 instruments and how they play (soft felt piano, pizzicato strings, warm analog pad, brushed drums).
- Always say "instrumental, no vocals". Under narration ask for a sparse, steady arrangement that leaves room for a
  voice: no lead melody in the voice's range, no sudden hits or drops, a consistent texture.
- Describe the shape: a soft beginning, how it develops, and an ending (a gentle fade or a resolved final chord).
  For a bed longer than about two minutes ask for an even, loopable texture.
- For a sting or transition: 5-15 seconds, one clear gesture (a swell, a chime, a resolving chord).
- Never ask for the style of a named living artist or a copyrighted piece."""

SCORE_INSTRUCTIONS = """You are the music supervisor of an audio production: a narrated story, an audio play or a podcast episode. Develop the
music for this part in three layers, from the interpretation of the text:

1. "idea": the musical dramaturgy of the whole part - what the music does over time and why.
2. "sections": the part cut into consecutive musical sections that cover it completely, from the first passage to the
   last. A section begins at a passage ("from") and lasts until the next section begins. For each section say what the
   music does there and why ("function") - and where the story is better without music, make that a section with
   "music": false and say why (a punchline that must land dry, an intimate confession, dense dialogue). Cut where the
   story asks for it, not only at scene borders: music may stop right before a reveal.
3. "themes": the pieces of music the author will generate or import. A theme can serve several sections (a motif
   that returns, one bed under a whole chapter). Decide deliberately: one theme throughout (it loops), a theme that
   returns, related themes that develop (then write their prompts as a family: same instruments and key, the energy
   changing), or contrasting pieces. Say in each theme's "concept" why it fits and how it relates to the others.
   Reuse a track of the work where it fits ("track"): a recurring show keeps its opening theme.

Principles:
- Music serves the words. Most stories need two to five sections and one to three themes. Very short pieces may need
  one section. A part may also be better entirely without music.
- An opening section may let the music play alone for a few seconds before the first words ("lead_in_s"); the last
  section may let it ring after the last words ("tail_s"). Use them where the story breathes; elsewhere 0.
- "level" of a section relative to the part: "quieter" under delicate or dense speech, "louder" in sparse moments,
  otherwise "normal". A theme may also have a "level" when it should sit lower or higher than the others. "mix": whether the music is lowered while someone speaks ("duck", normally true for stories and
  podcasts) and its overall level under the voices ("low" for dense speech, "medium" by default).
- Write "title", "function", "concept" and "idea" in the language of the work; prompts in English.

""" + GENERATOR_GUIDE + """

Return a JSON object:
{"idea": "two or three sentences",
 "sections": [{"from": "passage id", "title": "two to four words", "function": "one sentence: what the music does here, or why there is none",
               "mood": "three or four words", "music": true | false, "theme": "theme key or null", "level": "quieter" | "normal" | "louder",
               "lead_in_s": 0-8, "tail_s": 0-8}],
 "themes": [{"key": "A", "name": "two or three words", "concept": "one or two sentences", "prompt": "the prompt for the music generator",
             "track": "id of an existing track to reuse, or null"}],
 "mix": {"duck": true | false, "level": "low" | "medium" | "high"}}"""


# ── tracks ───────────────────────────────────────────────────────────────


def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def decode(path: Path, rate: int = MASTER_RATE):
    """``(frames, 2)`` float32 at ``rate``. ffmpeg reads any common format; without it only PCM WAV is read."""
    import numpy as np

    tool = ffmpeg()
    if tool:
        result = subprocess.run([tool, "-hide_banner", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(rate), "-"],
                                capture_output=True, timeout=300, check=False)
        if result.returncode != 0 or not result.stdout:
            raise ValueError((result.stderr or b"").decode("utf-8", "replace").strip()[:200] or "the file could not be decoded")
        return np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 2).copy()
    if path.suffix.lower() != ".wav":
        raise ValueError("Reading this format needs ffmpeg on this computer; WAV files work without it.")
    with wave.open(str(path), "rb") as handle:
        channels, width, source_rate, frames = handle.getnchannels(), handle.getsampwidth(), handle.getframerate(), handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2:
        raise ValueError("Without ffmpeg only 16-bit WAV files can be read.")
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32).reshape(-1, channels) / 32768.0
    samples = samples[:, :2] if channels >= 2 else np.repeat(samples, 2, axis=1)
    if source_rate != rate:
        samples = np.stack([mx._resample(samples[:, c], source_rate, rate) for c in range(2)], axis=1)
    return samples.astype(np.float32)


def analyse(samples, rate: int = MASTER_RATE) -> dict:
    import numpy as np

    mono = samples.mean(axis=1) if samples.ndim == 2 else samples
    return {"duration_s": round(len(mono) / rate, 2), "active_db": round(mx.active_db(mono, rate), 1),
            "peak": round(float(np.max(np.abs(samples))) if len(samples) else 0.0, 3)}


def sha(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:16]


def safe_title(name: str) -> str:
    stem = Path(name or "track").stem
    return re.sub(r"[_]+", " ", stem).strip()[:80] or "Track"


# ── score: sections, themes, mix ─────────────────────────────────────────


def _number(value: Any, low: float, high: float, default: float) -> float:
    try:
        return round(min(high, max(low, float(value))), 2)
    except (TypeError, ValueError):
        return default


def _order(part: dict) -> list[str]:
    return [s["id"] for s in part.get("segments", [])]


def section_spans(score: dict, part: dict) -> list[tuple[dict, str, str]]:
    """Every section with its first and last passage (a section lasts until the next one begins)."""
    order = _order(part)
    sections = score.get("sections") or []
    out = []
    for k, section in enumerate(sections):
        start = order.index(section["from"])
        end = order.index(sections[k + 1]["from"]) - 1 if k + 1 < len(sections) else len(order) - 1
        out.append((section, order[start], order[max(start, end)]))
    return out


def _legacy(raw: dict, part: dict) -> dict:
    """A score of the first day (cues with their own track, prompt and level) as sections and themes."""
    order = _order(part)
    sections, themes = [], []
    cues = sorted((c for c in raw.get("cues") or [] if isinstance(c, dict) and c.get("from") in order), key=lambda c: order.index(c["from"]))
    cursor = 0
    for number, cue in enumerate(cues, start=1):
        start = order.index(cue["from"])
        end = order.index(cue["to"]) if cue.get("to") in order else len(order) - 1
        if start < cursor:
            continue
        if start > cursor:
            sections.append({"from": order[cursor], "music": False, "title": ""})
        key = f"t{number:02d}"
        themes.append({"id": key, "name": cue.get("mood") or cue.get("role") or f"Theme {number}", "prompt": cue.get("prompt", ""),
                       "track": cue.get("track"), "offset_s": cue.get("offset_s", 0), "concept": ""})
        sections.append({"from": cue["from"], "music": True, "theme": key, "title": (cue.get("role") or "").capitalize(), "mood": cue.get("mood", ""),
                         "lead_in_s": cue.get("lead_in_s", 0), "tail_s": cue.get("tail_s", 0), "fade_s": cue.get("fade_in_s", DEFAULTS["fade_in_s"])})
        cursor = end + 1
    if cursor < len(order) and sections:
        sections.append({"from": order[cursor], "music": False, "title": ""})
    level = next((c.get("level_db") for c in cues if c.get("level_db") is not None), DEFAULTS["level_db"])
    duck = all(c.get("duck", True) is not False for c in cues)
    return {"idea": raw.get("idea", ""), "sections": sections, "themes": themes, "mix": {"duck": duck, "level_db": level}, "by": raw.get("by", "author")}


def normalise_score(raw: dict, part: dict, tracks: dict[str, dict]) -> dict:
    """A score as stored: sections that start at passages, sorted and covering the part from its first passage; themes
    with a known track or none; one mix setting. Accepts the cue format of the first version."""
    if raw.get("cues") and not raw.get("sections"):
        raw = _legacy(raw, part)
    order = _order(part)
    themes, theme_ids = [], set()
    for number, entry in enumerate((raw.get("themes") or [])[:MAX_CUES], start=1):
        if not isinstance(entry, dict):
            continue
        theme_id = str(entry.get("id") or f"t{number:02d}")[:12]
        while theme_id in theme_ids:
            theme_id = f"{theme_id}b"
        theme_ids.add(theme_id)
        themes.append({"id": theme_id, "name": str(entry.get("name") or f"Theme {number}")[:60], "concept": str(entry.get("concept") or "")[:500],
                       "prompt": str(entry.get("prompt") or "")[:900], "track": entry.get("track") if entry.get("track") in tracks else None,
                       "offset_s": _number(entry.get("offset_s"), 0.0, MAX_TRACK_S, 0.0),
                       "level": entry.get("level") if entry.get("level") in SECTION_LEVELS else "normal"})
    sections, starts = [], set()
    for entry in sorted((s for s in raw.get("sections") or [] if isinstance(s, dict) and s.get("from") in order),
                        key=lambda s: order.index(s["from"]))[:MAX_SECTIONS]:
        if entry["from"] in starts:
            continue
        starts.add(entry["from"])
        theme = entry.get("theme") if entry.get("theme") in theme_ids else None
        sections.append({"id": str(entry.get("id") or "")[:12], "from": entry["from"], "title": str(entry.get("title") or "")[:60],
                         "function": str(entry.get("function") or "")[:300], "mood": str(entry.get("mood") or "")[:60],
                         "music": bool(entry.get("music", True)) and theme is not None, "theme": theme,
                         "level": entry.get("level") if entry.get("level") in SECTION_LEVELS else "normal",
                         "lead_in_s": _number(entry.get("lead_in_s"), 0.0, 20.0, 0.0), "tail_s": _number(entry.get("tail_s"), 0.0, 20.0, 0.0),
                         "fade_s": _number(entry.get("fade_s"), 0.0, 15.0, DEFAULTS["fade_in_s"])})
    if sections and order and sections[0]["from"] != order[0]:
        sections.insert(0, {"id": "", "from": order[0], "title": "", "function": "", "mood": "", "music": False, "theme": None, "level": "normal",
                            "lead_in_s": 0.0, "tail_s": 0.0, "fade_s": DEFAULTS["fade_in_s"]})
    taken = {s["id"] for s in sections if s["id"]}
    seen: set[str] = set()
    number = 1
    for section in sections:
        if not section["id"] or section["id"] in seen:
            while f"a{number:02d}" in taken:
                number += 1
            section["id"] = f"a{number:02d}"
            taken.add(section["id"])
        seen.add(section["id"])
    mix = raw.get("mix") if isinstance(raw.get("mix"), dict) else {}
    level = MIX_LEVELS[mix["level"]] if mix.get("level") in MIX_LEVELS else _number(mix.get("level_db"), -36.0, -4.0, DEFAULTS["level_db"])
    score = {"idea": str(raw.get("idea") or "")[:800], "sections": sections, "themes": themes,
             "mix": {"duck": mix.get("duck", True) is not False, "level_db": level, "swell_db": _number(mix.get("swell_db"), 0.0, 15.0, SWELL_DB)},
             "by": raw.get("by") if raw.get("by") in {"assistant", "author"} else "author"}
    if isinstance(raw.get("proposed"), dict):
        score["proposed"] = {k: v for k, v in raw["proposed"].items() if isinstance(v, dict)}
    return score


def from_assistant(reply: dict, part: dict, tracks: dict[str, dict]) -> dict:
    """The director's answer: theme keys become theme ids; what it proposed is kept, so the author can go back to it."""
    keys = {}
    themes = []
    for number, entry in enumerate(reply.get("themes") or [], start=1):
        if isinstance(entry, dict):
            keys[str(entry.get("key") or entry.get("id") or number)] = f"t{number:02d}"
            themes.append({**entry, "id": f"t{number:02d}"})
    sections = [{**s, "theme": keys.get(str(s.get("theme")))} for s in reply.get("sections") or [] if isinstance(s, dict)]
    score = normalise_score({"idea": reply.get("idea"), "sections": sections, "themes": themes, "mix": reply.get("mix"), "by": "assistant"},
                            part, tracks)
    score["proposed"] = {s["id"]: {"music": s["music"], "theme": s["theme"]} for s in score["sections"]}
    return score


def quick(score: dict, how: str) -> dict:
    """Try another way of laying music over the same structure: ``one`` theme throughout, a theme ``each`` section,
    back to the ``proposed`` assignment, or ``none``. Sections, their functions and the themes stay."""
    sections, themes = score["sections"], score["themes"]
    if how == "none":
        for section in sections:
            section["music"] = False
    elif how == "proposed":
        for section in sections:
            proposal = (score.get("proposed") or {}).get(section["id"])
            if proposal is not None:
                section["music"], section["theme"] = bool(proposal.get("music")), proposal.get("theme")
    elif how == "one":
        if not themes:
            themes.append({"id": "t01", "name": "Theme", "concept": "", "prompt": "", "track": None, "offset_s": 0.0})
        main = next((t for t in themes if t.get("track")), themes[0])
        playing = [s for s in sections if s["music"]] or sections
        for section in playing:
            section["music"], section["theme"] = True, main["id"]
    elif how == "each":
        used: set[str] = set()
        for section in sections:
            if not section["music"]:
                continue
            theme = next((t for t in themes if t["id"] == section.get("theme")), None)
            if theme is None or theme["id"] in used:
                copy_from = theme or {"name": "Theme", "concept": "", "prompt": ""}
                new_id = next(f"t{n:02d}" for n in range(1, 99) if f"t{n:02d}" not in {t["id"] for t in themes})
                theme = {"id": new_id, "name": f"{copy_from['name']} · {section.get('title') or len(themes) + 1}"[:60], "concept": copy_from.get("concept", ""),
                         "prompt": copy_from.get("prompt", ""), "track": None, "offset_s": 0.0}
                themes.append(theme)
            section["theme"] = theme["id"]
            used.add(theme["id"])
    return score


def adjust(score: dict, changes: dict) -> list[str]:
    """Changes to an existing score asked for in a note about the whole sound ("the music is too dominant here",
    "this scene without music"): the level under the voices and single sections. Returns what was done, in words."""
    done = []
    step = {"quieter": -4.0, "louder": 3.0}.get(str(changes.get("level") or ""))
    if step:
        score["mix"]["level_db"] = min(-4.0, max(-36.0, float(score["mix"].get("level_db", DEFAULTS["level_db"])) + step))
        done.append(f"Music {'lower' if step < 0 else 'higher'} under the voices ({score['mix']['level_db']:+g} dB).")
    sections = {s["id"]: s for s in score.get("sections", [])}
    for entry in changes.get("sections") or []:
        section = sections.get(str(entry.get("id") or "")) if isinstance(entry, dict) else None
        if section is None:
            continue
        name = section.get("title") or section["id"]
        if isinstance(entry.get("music"), bool) and entry["music"] != section["music"] and (section.get("theme") or not entry["music"]):
            section["music"] = entry["music"]
            done.append(f"“{name}”: {'with' if entry['music'] else 'without'} music.")
        if entry.get("level") in SECTION_LEVELS and entry["level"] != section.get("level"):
            section["level"] = entry["level"]
            done.append(f"“{name}”: music {entry['level']}.")
    return done


def estimate_seconds(part: dict, span: dict, sheet: dict | None) -> float:
    """How long the music of a span (``from``, ``to``) has to run: from the cut when there is one, else from the text
    (about 14 characters a second); lead-in and tail included."""
    order = _order(part)
    first = order.index(span["from"]) if span.get("from") in order else 0
    last = order.index(span["to"]) if span.get("to") in order else len(order) - 1
    span_ids = set(order[first: last + 1])
    timed = [c for c in (sheet or {}).get("cues", []) if c.get("segment") in span_ids]
    if timed:
        speech = max(c["end"] for c in timed) - min(c["start"] for c in timed)
    else:
        speech = sum(len(s.get("text") or "") for s in part.get("segments", []) if s["id"] in span_ids) / 14.0
    return round(speech + span.get("lead_in_s", 0) + span.get("tail_s", 0), 1)


def annotate(score: dict, part: dict, sheet: dict | None) -> dict:
    """The score as the UI shows it: each section's last passage and length, each theme's sections and how long its
    music has to run (the length to ask a generator for)."""
    out = {**score, "sections": [], "themes": []}
    seconds: dict[str, float] = {}
    for section, first, last in section_spans(score, part):
        length = estimate_seconds(part, {"from": first, "to": last, "lead_in_s": section["lead_in_s"], "tail_s": section["tail_s"]}, sheet)
        out["sections"].append({**section, "to": last, "seconds": length})
        if section["music"] and section["theme"]:
            seconds[section["theme"]] = seconds.get(section["theme"], 0.0) + length
    for theme in score.get("themes", []):
        used = [s["id"] for s in out["sections"] if s["music"] and s["theme"] == theme["id"]]
        out["themes"].append({**theme, "sections": used, "seconds": round(seconds.get(theme["id"], 0.0), 1)})
    return out


def score_prompt(work_context: str, part: dict, tracks: list[dict], sheet: dict | None, note: str = "") -> str:
    lines = [work_context, "", f"PART: {part.get('title')}", f"Summary: {part.get('summary') or '-'}", f"Arc: {part.get('arc') or '-'}"]
    if part.get("telling"):
        lines.append(f"Telling: {part['telling']}")
    lines.append("\nSCENES (id | title | mood | staging):")
    for scene in part.get("scenes", []):
        lines.append(f"- {scene['id']} | {scene.get('title') or '-'} | {scene.get('mood') or '-'} | {scene.get('direction') or '-'}")
    total = estimate_seconds(part, {}, sheet)
    segments = part.get("segments", [])
    width = 70 if len(segments) <= 250 else 36
    lines.append(f"\nPASSAGES (id | scene | who | beginning), about {int(total // 60)}:{int(total % 60):02d} in all:")
    for seg in segments:
        if (seg.get("text") or "").strip() and seg.get("role") != "stage":
            lines.append(f"{seg['id']} | {seg.get('scene')} | {seg.get('speaker') or '-'} | {' '.join((seg.get('text') or '').split())[:width]}")
    lines.append("\nTRACKS OF THIS WORK (id | title | length | made as | concept):")
    for track in tracks:
        lines.append(f"- {track['id']} | {track.get('title')} | {track.get('duration_s', 0):.0f} s | {track.get('theme_name') or '-'} | "
                     f"{(track.get('concept') or track.get('prompt') or '-')[:140]}")
    if not tracks:
        lines.append("(none yet)")
    current = part.get("score") or {}
    if current.get("sections"):
        lines.append("\nTHE CURRENT SCORE (the author may have chosen tracks; keep what works):")
        names = {t["id"]: f"{t['name']} (track {t.get('track') or 'none'})" for t in current.get("themes", [])}
        for section, first, _last in section_spans(current, part):
            lines.append(f"- from {first}: {section.get('title') or '-'} | {'music: ' + names.get(section.get('theme'), '-') if section['music'] else 'no music'}")
    if note.strip():
        lines.append(f"\nTHE AUTHOR'S NOTE: {note.strip()}")
    return "\n".join(lines)


# ── the mix ──────────────────────────────────────────────────────────────


def beds(score: dict | None, part: dict, tracks: dict[str, dict]) -> list[dict]:
    """What actually plays: consecutive sections with music and the same theme (with a track) are one continuous bed,
    so a theme does not restart at a section border; a change of theme crossfades."""
    if not score or not score.get("sections"):
        return []
    themes = {t["id"]: t for t in score.get("themes", [])}
    mix = score.get("mix") or {}
    spans = section_spans(score, part)
    out: list[dict] = []
    for k, (section, first, last) in enumerate(spans):
        theme = themes.get(section.get("theme") or "")
        playing = section["music"] and theme is not None and theme.get("track") in tracks
        previous = out[-1] if out and out[-1]["_open"] else None
        if previous is not None and (not playing or previous["theme"] != theme["id"]):
            previous["_open"] = False
            previous["fade_out_s"] = section.get("fade_s", DEFAULTS["fade_out_s"]) if playing else DEFAULTS["fade_out_s"]
            previous = None
        if not playing:
            continue
        offset = SECTION_LEVELS.get(section.get("level") or "normal", 0.0)
        if previous is not None:
            previous["to"], previous["tail_s"] = last, section["tail_s"]
            previous["levels"].append((first, last, offset))
            continue
        out.append({"id": f"b{len(out) + 1:02d}", "_open": True, "theme": theme["id"], "name": theme.get("name"), "track": theme["track"],
                    "from": first, "to": last, "lead_in_s": section["lead_in_s"], "tail_s": section["tail_s"],
                    # music alone before the first words should be heard, not spent fading in
                    "fade_in_s": min(section.get("fade_s", DEFAULTS["fade_in_s"]), max(0.5, 0.4 * section["lead_in_s"])) if section["lead_in_s"]
                    else section.get("fade_s", DEFAULTS["fade_in_s"]), "fade_out_s": DEFAULTS["fade_out_s"],
                    # the part's level, then the theme's own (a generated track may be more present than its level says)
                    "level_db": float(mix.get("level_db", DEFAULTS["level_db"])) + SECTION_LEVELS.get(theme.get("level") or "normal", 0.0),
                    "duck": mix.get("duck", True) is not False,
                    "swell_db": float(mix.get("swell_db", SWELL_DB)), "offset_s": float(theme.get("offset_s") or 0.0),
                    "levels": [(first, last, offset)], "sections": [section["id"]]})
        if k + 1 == len(spans):
            out[-1]["_open"] = False
    for bed in out:
        bed.pop("_open", None)
    return out


def pauses(score: dict | None, part: dict, tracks: dict[str, dict]) -> tuple[dict[str, int], float, float]:
    """Room the music asks for in the speech: ``({segment id: extra ms before it}, extra seconds at the start, at the
    end)``. Music alone before a section's first words; a tail before the next passage."""
    extra: dict[str, int] = {}
    spoken = [s["id"] for s in part.get("segments", []) if (s.get("text") or "").strip() and not s.get("silent") and s.get("role") != "stage"]
    head, tail = 0.0, 0.0
    for bed in beds(score, part, tracks):
        if bed.get("lead_in_s"):
            anchor = next((sid for sid in spoken if _index(part, sid) >= _index(part, bed["from"])), None)
            if anchor == (spoken[0] if spoken else None):
                head = max(head, bed["lead_in_s"])
            elif anchor:
                extra[anchor] = extra.get(anchor, 0) + int(bed["lead_in_s"] * 1000)
        if bed.get("tail_s"):
            following = next((sid for sid in spoken if _index(part, sid) > _index(part, bed["to"])), None)
            if following:
                extra[following] = extra.get(following, 0) + int(bed["tail_s"] * 1000)
            else:
                tail = max(tail, bed["tail_s"])
    return extra, head, tail


def _index(part: dict, segment_id: str | None) -> int:
    for k, seg in enumerate(part.get("segments", [])):
        if seg["id"] == segment_id:
            return k
    return -1


def placements(score: dict | None, part: dict, tracks: dict[str, dict], cues: list[dict]) -> list[dict]:
    """Where each bed sits in the cut: seconds, from the speech it is anchored to."""
    timed = {c["id"]: c for c in cues}
    order = _order(part)

    def span_time(first: str, last: str) -> tuple[float, float] | None:
        inside = [timed[sid] for sid in order[order.index(first): order.index(last) + 1] if sid in timed]
        return (min(c["start"] for c in inside), max(c["end"] for c in inside)) if inside else None

    out = []
    for bed in beds(score, part, tracks):
        span = span_time(bed["from"], bed["to"])
        if span is None:
            continue
        start = max(0.0, span[0] - bed["lead_in_s"] - (0.0 if bed["lead_in_s"] else bed["fade_in_s"] * 0.5))
        end = span[1] + bed["tail_s"]
        levels = []
        for first, last, offset in bed["levels"]:
            inner = span_time(first, last)
            if inner is not None and offset:
                levels.append((inner[0], inner[1], offset))
        out.append({"cue": bed["id"], "theme": bed["theme"], "title": bed.get("name"), "track": bed["track"], "sections": bed["sections"],
                    "start": round(start, 3), "end": round(end, 3), "fade_in_s": bed["fade_in_s"], "fade_out_s": bed["fade_out_s"],
                    "level_db": bed["level_db"], "duck": bed["duck"], "swell_db": bed["swell_db"], "offset_s": bed["offset_s"],
                    "levels": levels, "speech": [(c["start"], c["end"]) for c in cues]})
    return out


def _looped(track, frames: int, offset: int, rate: int):
    """``frames`` of a track from ``offset``, looped with a crossfade where it is shorter."""
    import numpy as np

    body = track[min(offset, max(0, len(track) - 1)):]
    if len(body) >= frames:
        return body[:frames].copy()
    fade = min(int(LOOP_CROSSFADE_S * rate), len(track) // 4)
    out = body.copy()
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None] if fade else None
    while len(out) < frames:
        piece = track.copy()
        if fade:
            out[-fade:] = out[-fade:] * (1 - ramp) + piece[:fade] * ramp
            out = np.concatenate([out, piece[fade:]])
        else:
            out = np.concatenate([out, piece])
    return out[:frames]


def _duck_envelope(start: float, frames: int, rate: int, speech: list[tuple[float, float]], swell_db: float = SWELL_DB):
    """Gain in dB over the bed: 0 under speech, +SWELL_DB in gaps of at least SWELL_MIN_GAP_S; smooth ramps."""
    import numpy as np

    control = 100  # Hz
    n = int(frames / rate * control) + 2
    times = start + np.arange(n) / control
    busy = np.zeros(n, dtype=bool)
    merged: list[list[float]] = []
    for a, b in sorted(speech):
        if merged and a - merged[-1][1] < SWELL_MIN_GAP_S:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in merged:
        busy |= (times >= a - 0.25) & (times <= b + 0.35)  # duck a little before the voice, release a little after
    target = np.where(busy, 0.0, swell_db)
    smooth = np.empty(n)
    level = target[0]
    down, up = 1 - np.exp(-1 / (0.18 * control)), 1 - np.exp(-1 / (0.9 * control))
    for k in range(n):
        level += (target[k] - level) * (down if target[k] < level else up)
        smooth[k] = level
    gain = 10 ** (smooth / 20)
    return np.interp(np.arange(frames) / rate * control, np.arange(n), gain).astype(np.float32)


def render_bed(items: list[dict], tracks: dict[str, dict], load, duration_s: float, rate: int = MASTER_RATE,
               speech_level_db: float = mx.PIECE_ACTIVE_DB):
    """The music of a cut: ``(frames, 2)`` float32. ``load(track) -> samples`` decodes a track."""
    import numpy as np

    total = int(duration_s * rate)
    bed = np.zeros((total, 2), dtype=np.float32)
    cache: dict[str, Any] = {}
    for item in items:
        track = tracks[item["track"]]
        if item["track"] not in cache:
            cache[item["track"]] = load(track)
        audio = cache[item["track"]]
        start = int(item["start"] * rate)
        frames = min(total - start, int((item["end"] - item["start"] + item["fade_out_s"]) * rate))
        if frames <= 0 or not len(audio):
            continue
        piece = _looped(audio, frames, int(item["offset_s"] * rate), rate)
        base = speech_level_db + item["level_db"] - float(track.get("active_db") or -20.0)
        gain = np.full(frames, 10 ** (base / 20), dtype=np.float32)
        if item["duck"]:
            gain *= _duck_envelope(item["start"], frames, rate, item["speech"], item.get("swell_db", SWELL_DB))
        for first, last, offset in item.get("levels") or []:
            # a section that is quieter or louder than the part: a step with one-second ramps
            a, b = int((first - item["start"]) * rate), int((last - item["start"]) * rate)
            ramp = int(rate)
            curve = np.zeros(frames, dtype=np.float32)
            lo, hi = max(0, a - ramp), min(frames, b + ramp)
            if hi <= lo:
                continue
            t = np.arange(lo, hi)
            curve[lo:hi] = np.clip(np.minimum((t - (a - ramp)) / ramp, ((b + ramp) - t) / ramp), 0.0, 1.0)
            gain *= (10 ** (offset * curve / 20)).astype(np.float32)
        fade_in = min(int(item["fade_in_s"] * rate), frames)
        if fade_in:
            gain[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32) ** 2
        fade_out = min(int(item["fade_out_s"] * rate), frames)
        if fade_out:
            gain[frames - fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32) ** 2
        bed[start: start + frames] += piece * gain[:, None]
    return bed


def upsample(samples, source: int, target: int = MASTER_RATE):
    """Speech at the master rate. Twice the rate (the usual 24 kHz -> 48 kHz) with a windowed-sinc filter; anything
    else linearly."""
    import numpy as np

    if source == target:
        return samples.astype(np.float32)
    if target != 2 * source:
        return mx._resample(samples, source, target)
    taps = np.arange(-48, 49)
    kernel = np.sinc(taps / 2) * np.blackman(len(taps))
    kernel *= 2 / kernel.sum()
    stuffed = np.zeros(len(samples) * 2, dtype=np.float32)
    stuffed[::2] = samples
    return np.convolve(stuffed, kernel, mode="same").astype(np.float32)


def master(speech, speech_rate: int, bed):
    """Speech (mono) and music (stereo) -> the stereo master at MASTER_RATE, peaks rounded by the limiter."""
    import numpy as np

    voice = upsample(speech, speech_rate)
    frames = max(len(voice), len(bed))
    out = np.zeros((frames, 2), dtype=np.float32)
    out[: len(voice)] += voice[:, None]
    out[: len(bed)] += bed
    return mx.limit(out), voice


def wav_bytes(samples, rate: int) -> bytes:
    """16-bit WAV of mono ``(n,)`` or stereo ``(n, 2)`` samples."""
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
