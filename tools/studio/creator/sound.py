"""Sound direction: the sound world of a work, the soundscape of a part, and sound in a cut (ADR-0016).

Three things, kept apart the way a character, a voice and a line are kept apart:

* The **sound world** belongs to the work (``work["sounds"]``): the places and things that have a sound - "the old
  castle corridor", "the kitchen door". An entry says what it should sound like (``description``), how to look for
  it (``query``) and which asset of the library it is (``asset``). A place that returns in chapter nine names the
  same entry and therefore sounds the same.
* The **soundscape** belongs to a part (``part["soundscape"]``): *ambiences* (consecutive stretches of passages and
  the place that is heard there - or deliberately nothing) and *events* (one sound at a passage: before it, under
  it, after it). Everything is anchored to passages, never to seconds, and every event names the words of the text
  it comes from. Each item has a ``tier``: 1 carries the story, 2 adds atmosphere, 3 is ornament.
* The **stance** says how much of the plan is heard: ``off``, ``subtle``, ``atmospheric``, ``cinematic``. The director
  plans once and proposes a stance; the author's choice (``work.settings.sound``) is a filter over the same plan, so
  turning the sound down or off needs no assistant, no search and no voice - only a new mix.

The mix happens when a cut is made (``production.cut``), after the speech and beside the music: ambience beds
(looped, faded, a little lower under speech) and events (placed in the pause they are given room in, or under the
line). A cut with sound keeps ``sound.wav`` beside ``voice.wav`` and ``music.wav``.

numpy only (imported lazily).
"""

from __future__ import annotations

import re
from typing import Any

from . import mix as mx
from . import music as mu

STANCES = ("off", "subtle", "atmospheric", "cinematic")
# What a stance lets through: ambiences at all, events up to which tier, and how it shifts the two levels.
STANCE = {
    "off": {"ambience": False, "tier": 0, "ambience_db": 0.0, "events_db": 0.0},
    "subtle": {"ambience": True, "tier": 1, "ambience_db": -3.0, "events_db": -2.0},
    "atmospheric": {"ambience": True, "tier": 2, "ambience_db": 0.0, "events_db": 0.0},
    "cinematic": {"ambience": True, "tier": 3, "ambience_db": 3.0, "events_db": 1.5},
}
STANCE_WORDS = {"off": "Voices only", "subtle": "Subtle", "atmospheric": "Atmospheric", "cinematic": "Cinematic"}
KINDS = ("ambience", "event")
WHERE = ("before", "under", "after")
LEVELS = {"quieter": -4.0, "normal": 0.0, "louder": 4.0}
# Levels relative to the speech (its active level), like the music's. Not proven by listening: the first real mixes
# (2026-11-29) had the places 31 dB under the voices - "subtle", "quieter" and a cautious default stacked - which
# measures as inaudible; these are one step up and are what the owner's verdict will correct.
DEFAULT_MIX = {"ambience_db": -20.0, "events_db": -7.0, "duck": True}
UNDER_DB = -4.0             # an event under a voice sits lower than one heard in the clear
EVENT_DEFAULT_S = 3.0       # how long an event is heard when nobody said (the director says it per sound: ``seconds``)
AMBIENCE_SWELL_DB = 3.0     # how much an ambience rises where nobody speaks (music: 7)
AMBIENCE_FADE_IN_S, AMBIENCE_FADE_OUT_S = 1.5, 2.5
EVENT_MAX_S = 8.0           # longer sounds are faded out here
EVENT_ROOM_S = 2.2          # the most a pause is widened for one event; a longer sound carries on under the line
EVENT_GAP_S = 0.15          # between the end of an event's room and the first word
EVENT_AFTER_S = 0.25        # between the last word and an event placed after it
EVENT_PEAK_DB = -1.0        # an event's peaks relative to its level: at the default level they stay near -8 dBFS, under the voices' own
MAX_AMBIENCES, MAX_EVENTS, MAX_SOUNDS = 24, 60, 120

SOUND_INSTRUCTIONS = """You are the sound director of an audio production: a narrated story, an audio play, an audiobook chapter or a podcast episode. The
voices are recorded and the music is planned separately (you see where it plays). Decide what else should be heard - and how much.

Think like a director, not like a sound library:
- Sound serves the words. Ask of every sound: would the scene lose something without it? An audio play or a fairy tale can carry a world
  of sound; a factual audiobook, an essay, a report or a conversational podcast usually carries none, or one quiet room. If this part is
  better with voices alone, say so: stance "off", empty lists, and the reason.
- Silence is a tool. A stretch may be deliberately dry ("sound": null): a narrator's frame, an inner monologue, the moment before a
  reveal. An ambience that stops is an event.
- Never illustrate. Do not give every verb a noise. No sounds for metaphors, for things only talked about ("he said he had heard a
  shot"), for memories told in passing, or for what a voice performs itself (laughing, sighing, shouting, crying belong to the actor).

What you plan:
1. "stance": how much sound this part should have. Decide it from what the text is, not from caution:
   - "off" (voices only): factual and argumentative texts, essays, news, lessons, most conversational podcasts.
   - "subtle" (the places, quietly, and only the sounds the story needs): prose that a narrator carries alone - an audiobook chapter,
     a first-person account, spoken word, a literary text whose rhythm is its music.
   - "atmospheric" (places and the sounds that add atmosphere): stories told with life - fairy tales, fables, children's stories,
     adventure, mystery - and any part where places and weather are part of the telling.
   - "cinematic" (a fully staged scene): audio plays and script scenes that are played rather than told, with action between the lines.
   A telling of "lively" or "performed" leans one step fuller than "calm" or "natural". "stance_why": one sentence.
   Plan the full design in any case and give every item a "tier"; the stance decides how much of it is heard, and the author can turn
   the amount up or down without asking you again. So when you recommend "subtle", still list the tier-2 and tier-3 sounds a fuller
   staging of this text would use - only where the text really offers them; a text that offers none gets none.
2. "ambiences": the part cut into consecutive stretches by place, time and weather. Each begins at a passage ("from") and lasts until the
   next begins. "sound": the sound of the place, or null where it should be dry - and "why" says what it does there or why there is
   nothing. One place, one ambience: when the place stays, the ambience stays; do not change it for mood alone. "lead_in_s": seconds the
   place is heard alone before the first words of the stretch (0-4, use sparingly: an opening, an arrival). "tail_s": seconds it rings
   after the last words (0-4).
3. "events": single sounds. Each belongs to a passage ("at") and comes "before" it (heard in the pause before the line: the knock before
   "Who is there?"), "under" it (begins with the line and lies under the voice: steps while the narrator walks on) or "after" it (in the
   pause after the line: the door falling shut after the last word). Stage directions are passages too: "(a door slams)" is the best
   place for the slam. "quote": the exact words of that passage (or its neighbour) that name or imply the sound - an event without words
   in the text does not exist, unless the author's note asks for it (then "quote" is ""). "why": what it does for the scene.
4. "tier" of every ambience and event: 1 = the story needs it (it would be missed), 2 = adds atmosphere, 3 = ornament. Be strict: most
   parts have very few tier-1 sounds.
5. "sounds": the places and things your plan uses. Reuse the ids from SOUNDS OF THIS WORK for the same place or thing - a recurring place
   must sound the same in every chapter; never define a second entry for it. Define new ones with a "key". "name" in the language of the
   work ("Schlosskorridor", "Küchentür"). "description": one sentence on how it should sound in the style of this work. "query": two to
   five plain English words as a recordist would title the file in a sound library ("wooden door creak slow", "forest night crickets",
   "footsteps gravel walking") - the thing and its material or place, no moods, no story words. For an event also "seconds": how long it
   should be heard (0.2-8): a click 0.3, a knock 1, one ring of a telephone 2, a door opening and closing 3, a car driving off 6.
6. "style": one or two sentences on the acoustic identity of the whole work (realistic and close, or stylised and storybook; dense or
   sparse) - only when SOUND STYLE says "not decided yet"; otherwise "".
7. "idea": two or three sentences on the acoustic dramaturgy of this part: what the sound does over time, where it stops, how it works
   with the music. Only about what is heard beside the voices: you do not edit the text, cast or direct the voices here.
8. "level" is "normal" unless there is a reason in the scene (a place heard from far away: "quieter"; a sound that must cut through:
   "louder"). The stance already makes the whole design quieter or fuller.

With music: where music plays, sound stays sparse and does not double what the music already does; where the music is silent on
purpose, do not fill the gap by reflex.

When there is a CURRENT SOUND DESIGN and a note from the author: change what the note asks for and keep everything else - repeat
unchanged items with their "id". "on": false silences one item and "on": true brings a silenced one back (leave "on" out otherwise);
"level" makes an item quieter or louder. To change
what a place or thing sounds like, repeat its sound with "change": true and a new "description" and "query". If the note is about the
music, answer in "music": {"level": "quieter" | "louder" | "same", "sections": [{"id": "section id", "music": true | false,
"level": "quieter" | "normal" | "louder"}]}; otherwise leave "music" out.

Write "name", "description", "why", "idea", "style" and "stance_why" in the language of the work; "query" in English.

Return a JSON object:
{"stance": "off" | "subtle" | "atmospheric" | "cinematic", "stance_why": "...", "idea": "...", "style": "...",
 "sounds": [{"key": "A", "id": "an existing id, or null", "kind": "ambience" | "event", "name": "...", "description": "...", "query": "...", "seconds": 1.5, "change": false}],
 "ambiences": [{"id": "only when repeated", "from": "passage id", "sound": "key, id or null", "why": "...", "tier": 1 | 2, "level": "quieter" | "normal" | "louder", "lead_in_s": 0, "tail_s": 0}],
 "events": [{"id": "only when repeated", "at": "passage id", "where": "before" | "under" | "after", "sound": "key or id", "quote": "...", "why": "...", "tier": 1 | 2 | 3, "level": "quieter" | "normal" | "louder"}],
 "remove": ["ids of current items to take out - only when WHAT TO DO says so"]}"""


# ── the documents ────────────────────────────────────────────────────────


def _clip(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _number(value: Any, low: float, high: float, default: float) -> float:
    try:
        return round(min(high, max(low, float(value))), 2)
    except (TypeError, ValueError):
        return default


def _order(part: dict) -> list[str]:
    return [s["id"] for s in part.get("segments", [])]


def _spoken(part: dict) -> list[str]:
    return [s["id"] for s in part.get("segments", []) if (s.get("text") or "").strip() and not s.get("silent") and s.get("role") != "stage"]


def palette(work: dict) -> dict[str, dict]:
    return {e["id"]: e for e in work.get("sounds") or [] if isinstance(e, dict) and e.get("id")}


def new_sound(sounds: list[dict], kind: str, name: str, description: str = "", query: str = "", by: str = "author") -> dict:
    """A new entry of the sound world (not yet in ``sounds``)."""
    taken = {e["id"] for e in sounds}
    sound_id = next(f"fx{n:02d}" for n in range(1, 1000) if f"fx{n:02d}" not in taken)
    return {"id": sound_id, "kind": kind if kind in KINDS else "event", "name": _clip(name, 60) or "Sound", "description": _clip(description, 300),
            "query": _clip(query, 120), "asset": None, "asset_info": None, "level": "normal", "by": by}


def event_window(info: dict, seconds: float | None) -> tuple[float, float, bool]:
    """The stretch of a recording an event is played from: ``(start, length, cut)``. A recording is rarely as long as
    the moment it is for - a telephone rings four times, somebody handles a thing for five seconds. It is played
    from where its sound begins and stops at a natural gap near the wanted length (``parts``: the stretches of sound
    in the file); only when there is no gap is it faded out (``cut``)."""
    span = info.get("span") or [0.0, float(info.get("duration_s") or 0.0)]
    parts = [p for p in info.get("parts") or [] if isinstance(p, list) and len(p) == 2] or [span]
    start = float(parts[0][0])
    limit = min(EVENT_MAX_S, float(seconds or EVENT_DEFAULT_S) * 1.6 + 0.3)
    end = float(parts[0][1])
    for part in parts[1:]:
        if float(part[1]) - start > limit:
            break
        end = float(part[1])
    cut = end - start > limit
    return start, max(0.05, min(end - start, limit)), cut


def stance_of(work: dict, soundscape: dict | None) -> str:
    """The stance that is heard: the author's when they chose one, else the director's proposal, else none."""
    chosen = (work.get("settings") or {}).get("sound")
    if chosen in STANCES:
        return chosen
    proposed = (soundscape or {}).get("stance")
    return proposed if proposed in STANCES else "off"


def normalise(raw: dict | None, part: dict, sounds: dict[str, dict]) -> dict:
    """A soundscape as stored: ambiences that start at passages, sorted, covering the part from its first passage;
    events at passages, naming sounds of the work; one mix setting."""
    raw = raw if isinstance(raw, dict) else {}
    order = _order(part)
    index = {sid: k for k, sid in enumerate(order)}

    def on(value: Any) -> bool | None:
        return value if isinstance(value, bool) else None

    ambiences, starts = [], set()
    for entry in sorted((a for a in raw.get("ambiences") or [] if isinstance(a, dict) and a.get("from") in index), key=lambda a: index[a["from"]])[:MAX_AMBIENCES]:
        if entry["from"] in starts:
            continue
        starts.add(entry["from"])
        sound = entry.get("sound") if (sounds.get(entry.get("sound")) or {}).get("kind") == "ambience" else None
        ambiences.append({"id": str(entry.get("id") or "")[:12], "from": entry["from"], "sound": sound, "why": _clip(entry.get("why"), 300),
                          "tier": 2 if str(entry.get("tier")) == "2" else 1, "level": entry.get("level") if entry.get("level") in LEVELS else "normal",
                          "on": on(entry.get("on")), "lead_in_s": _number(entry.get("lead_in_s"), 0.0, 8.0, 0.0), "tail_s": _number(entry.get("tail_s"), 0.0, 8.0, 0.0)})
    if ambiences and order and ambiences[0]["from"] != order[0]:
        ambiences.insert(0, {"id": "", "from": order[0], "sound": None, "why": "", "tier": 1, "level": "normal", "on": None, "lead_in_s": 0.0, "tail_s": 0.0})
    events = []
    for entry in (raw.get("events") or [])[: MAX_EVENTS * 2]:
        if not isinstance(entry, dict) or entry.get("at") not in index or (sounds.get(entry.get("sound")) or {}).get("kind") != "event":
            continue
        try:
            tier = min(3, max(1, int(entry.get("tier") or 2)))
        except (TypeError, ValueError):
            tier = 2
        events.append({"id": str(entry.get("id") or "")[:12], "at": entry["at"], "where": entry.get("where") if entry.get("where") in WHERE else "before",
                       "sound": entry["sound"], "quote": _clip(entry.get("quote"), 200), "why": _clip(entry.get("why"), 300), "tier": tier,
                       "level": entry.get("level") if entry.get("level") in LEVELS else "normal", "on": on(entry.get("on")),
                       "offset_ms": int(_number(entry.get("offset_ms"), 0, 8000, 0))})
    events = sorted(events, key=lambda e: (index[e["at"]], WHERE.index(e["where"])))[:MAX_EVENTS]
    for items, prefix in ((ambiences, "m"), (events, "e")):
        taken = {item["id"] for item in items if item["id"]}
        seen: set[str] = set()
        number = 1
        for item in items:
            if not item["id"] or item["id"] in seen:
                while f"{prefix}{number:02d}" in taken:
                    number += 1
                item["id"] = f"{prefix}{number:02d}"
                taken.add(item["id"])
            seen.add(item["id"])
    mix = raw.get("mix") if isinstance(raw.get("mix"), dict) else {}
    out = {"idea": _clip(raw.get("idea"), 800), "stance": raw.get("stance") if raw.get("stance") in STANCES else None,
           "stance_why": _clip(raw.get("stance_why"), 300), "ambiences": ambiences, "events": events,
           "mix": {"ambience_db": _number(mix.get("ambience_db"), -40.0, -8.0, DEFAULT_MIX["ambience_db"]),
                   "events_db": _number(mix.get("events_db"), -26.0, 3.0, DEFAULT_MIX["events_db"]), "duck": mix.get("duck", True) is not False},
           "by": raw.get("by") if raw.get("by") in {"assistant", "author"} else "author"}
    return out


SOUND_MODES = ("revise", "add", "scenes", "anew")
MODE_PROMPTS = {
    "revise": "WHAT TO DO: revise the current design by the note. Items you do not repeat are KEPT as they are; to take one out, list "
              "its id in \"remove\". Repeat an item with its id only when you change it.",
    "add": "WHAT TO DO: the current design stays exactly as it is. Only ADD what the note asks for (new ambiences or events); do not "
           "repeat, change or remove existing items.",
    "scenes": "WHAT TO DO: revise only the scenes {scenes}. Everything outside them stays exactly as it is and is not yours to change. "
              "Inside them, list the complete design you want (repeat what stays with its id; what you leave out there is removed).",
    "anew": "WHAT TO DO: design the sound of this part anew from the text. The current design is shown only for reference; you may "
            "keep what was good, but nothing is kept unless you list it.",
}


def merge(previous: dict | None, proposed: dict, part: dict, mode: str, *, repeated: set[str], scenes: list[str] | None = None,
          remove: list[str] | None = None) -> dict:
    """The design after an iteration, decided in code and not left to the director's memory (ADR-0018): ``revise``
    keeps every item the answer does not mention (an item goes only when its id is in ``remove``), ``add`` keeps the
    whole design and only adds, ``scenes`` replaces the design inside the given scenes and keeps the rest verbatim,
    ``anew`` takes the answer as it is. ``repeated``: the ids the answer repeated (anything else in it is new and gets
    an id of its own). The stance and the mix stay unless the mode is ``anew`` or ``revise``."""
    if mode not in SOUND_MODES or mode == "anew" or empty(previous):
        return proposed
    previous = previous or {}
    scene_of = {s["id"]: s.get("scene") for s in part.get("segments", [])}
    wanted = set(scenes or [])
    gone = set(remove or [])

    def inside(item: dict) -> bool:
        return scene_of.get(item.get("at") or item.get("from")) in wanted

    out = dict(proposed)
    for group, prefix in (("ambiences", "m"), ("events", "e")):
        old = [dict(i) for i in previous.get(group) or []]
        old_ids = {i["id"] for i in old}
        new = [dict(i) for i in proposed.get(group) or []]
        taken = set(old_ids)
        kept_outside = {o["id"] for o in old if not inside(o)} if mode == "scenes" else set()
        for item in new:  # a new item never takes the id of an old one (nor of one kept outside the scenes)
            if item["id"] not in repeated or item["id"] in kept_outside:
                number = 1
                while f"{prefix}{number:02d}" in taken:
                    number += 1
                item["id"] = f"{prefix}{number:02d}"
            taken.add(item["id"])
        by_id = {i["id"]: i for i in new}
        if mode == "add":
            merged = old + [i for i in new if i["id"] not in old_ids]
        elif mode == "scenes":
            merged = [o for o in old if not inside(o)] + [n for n in new if inside(n)]
        else:  # revise
            merged = [by_id.get(o["id"], o) for o in old if o["id"] not in gone] + [n for n in new if n["id"] not in old_ids]
        out[group] = merged
    if mode in {"add", "scenes"}:
        out["stance"], out["stance_why"] = previous.get("stance"), previous.get("stance_why", "")
        out["idea"] = previous.get("idea") or out.get("idea", "")
    out["mix"] = previous.get("mix") or out.get("mix")
    return out


def empty(soundscape: dict | None) -> bool:
    return not soundscape or not (any(a.get("sound") for a in soundscape.get("ambiences") or []) or soundscape.get("events"))


def ambience_spans(soundscape: dict, part: dict) -> list[tuple[dict, str, str]]:
    """Every ambience with its first and last passage (it lasts until the next one begins)."""
    order = _order(part)
    ambiences = soundscape.get("ambiences") or []
    out = []
    for k, ambience in enumerate(ambiences):
        start = order.index(ambience["from"])
        end = order.index(ambiences[k + 1]["from"]) - 1 if k + 1 < len(ambiences) else len(order) - 1
        out.append((ambience, order[start], order[max(start, end)]))
    return out


# ── the director ─────────────────────────────────────────────────────────


def sound_prompt(work_context: str, work: dict, part: dict, note: str = "", mode: str = "", scenes: list[str] | None = None) -> str:
    lines = [work_context, "", f"PART: {part.get('title')}", f"Summary: {part.get('summary') or '-'}", f"Arc: {part.get('arc') or '-'}"]
    if part.get("telling"):
        lines.append(f"Telling: {part['telling']}")
    lines.append(f"SOUND STYLE: {((work.get('bible') or {}).get('sound') or '').strip() or 'not decided yet'}")
    chosen = (work.get("settings") or {}).get("sound")
    if chosen in STANCES:
        lines.append(f"The author set the amount of sound to \"{chosen}\". Plan the full design with tiers all the same.")
    lines.append("\nSCENES (id | title | mood | staging):")
    for scene in part.get("scenes", []):
        lines.append(f"- {scene['id']} | {scene.get('title') or '-'} | {scene.get('mood') or '-'} | {scene.get('direction') or '-'}")
    # a passage the author muted is not in the production: nothing is planned for it
    segments = [s for s in part.get("segments", []) if (s.get("text") or "").strip() and not s.get("silent")]
    width = 420 if len(segments) <= 120 else (220 if len(segments) <= 300 else 110)
    names = {c["id"]: c.get("name") for c in work.get("characters", [])}
    lines.append("\nPASSAGES (id | scene | who | text):")
    for seg in segments:
        who = "stage direction" if seg.get("role") == "stage" else (names.get(seg.get("speaker")) or seg.get("speaker") or "-")
        text = " ".join((seg.get("text") or "").split())
        lines.append(f"{seg['id']} | {seg.get('scene')} | {who} | {text[:width]}{'…' if len(text) > width else ''}")
    lines.append("\nSOUNDS OF THIS WORK (id | kind | name | how it sounds | has a recording):")
    sounds = work.get("sounds") or []
    for entry in sounds:
        lines.append(f"- {entry['id']} | {entry['kind']} | {entry.get('name')} | {entry.get('description') or '-'} | {'yes' if entry.get('asset') else 'no'}")
    if not sounds:
        lines.append("(none yet)")
    score = part.get("score") or {}
    if score.get("sections"):
        lines.append("\nMUSIC OF THIS PART (section id | from passage | what it does):")
        themes = {t["id"]: t.get("name") for t in score.get("themes", [])}
        for section in score["sections"]:
            what = f"music: {themes.get(section.get('theme'), '-')}" if section.get("music") else "no music"
            lines.append(f"- {section.get('id')} | {section.get('from')} | {section.get('title') or '-'} | {what} | {section.get('function') or '-'}")
    else:
        lines.append("\nMUSIC OF THIS PART: none.")
    current = part.get("soundscape") or {}
    if current.get("ambiences") or current.get("events"):
        lines.append(f"\nCURRENT SOUND DESIGN (stance proposed: {current.get('stance') or '-'}):")
        for ambience in current.get("ambiences") or []:
            lines.append(f"- ambience {ambience['id']} | from {ambience['from']} | sound {ambience.get('sound') or 'none (dry)'} | tier {ambience.get('tier')} | "
                         f"{ambience.get('level')}{' | switched off by the author' if ambience.get('on') is False else ''}")
        for event in current.get("events") or []:
            lines.append(f"- event {event['id']} | {event['where']} {event['at']} | sound {event['sound']} | tier {event.get('tier')} | {event.get('level')}"
                         f"{' | switched off by the author' if event.get('on') is False else ''}{' | switched on by the author' if event.get('on') is True else ''}")
    if mode in MODE_PROMPTS and not empty(current):
        lines.append("\n" + MODE_PROMPTS[mode].replace("{scenes}", ", ".join(scenes or []) or "the selected ones"))
    if note.strip():
        lines.append(f"\nTHE AUTHOR'S NOTE: {note.strip()}")
    return "\n".join(lines)


def _norm_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", str(value or "").lower()).strip()


def _evidence(quote: str, part: dict, at: str) -> bool:
    """Whether the quoted words stand in the passage or in one of its neighbours."""
    words = _norm_name(quote)
    if len(words) < 3:
        return False
    order = _order(part)
    k = order.index(at)
    near = " ".join(_norm_name(s.get("text")) for s in part.get("segments", [])[max(0, k - 2): k + 3])
    return words in near


def from_assistant(reply: dict, work: dict, part: dict, note: str = "") -> dict:
    """The director's answer as documents. Returns ``{"soundscape", "sounds" (the work's whole sound world after it),
    "style", "music" (changes the note asked for), "changed" (ids whose recording has to be found again),
    "dropped" (events without words in the text)}``."""
    sounds = [dict(e) for e in work.get("sounds") or []]
    by_id = {e["id"]: e for e in sounds}
    by_name = {(e["kind"], _norm_name(e.get("name"))): e for e in sounds}
    keys: dict[str, str] = {e["id"]: e["id"] for e in sounds}  # a sound of the work is named by its id, repeated or not
    changed: list[str] = []
    for raw in (reply.get("sounds") or [])[:MAX_SOUNDS]:
        if not isinstance(raw, dict):
            continue
        kind = raw.get("kind") if raw.get("kind") in KINDS else "event"
        existing = by_id.get(str(raw.get("id") or "")) or by_name.get((kind, _norm_name(raw.get("name"))))
        if existing is None and len(sounds) < MAX_SOUNDS:
            existing = new_sound(sounds, kind, raw.get("name"), raw.get("description"), raw.get("query"), by="assistant")
            if kind == "event" and raw.get("seconds") is not None:
                existing["seconds"] = _number(raw.get("seconds"), 0.2, EVENT_MAX_S, EVENT_DEFAULT_S)
            sounds.append(existing)
            by_id[existing["id"]] = existing
            by_name[(kind, _norm_name(existing["name"]))] = existing
        elif existing is not None and raw.get("change") is True and (raw.get("description") or raw.get("query")):
            # the author asked for another character of this place or thing: a new recording is looked for
            existing["description"] = _clip(raw.get("description"), 300) or existing.get("description", "")
            existing["query"] = _clip(raw.get("query"), 120) or existing.get("query", "")
            if kind == "event" and raw.get("seconds") is not None:
                existing["seconds"] = _number(raw.get("seconds"), 0.2, EVENT_MAX_S, EVENT_DEFAULT_S)
            if existing.get("asset") and existing.get("asset_info"):
                # another character means another recording: the one it had is not found again, but stays a click away
                existing["was"] = {"asset": existing["asset"], **existing["asset_info"]}
                existing["rejected"] = [*(existing.get("rejected") or []), existing["asset"]][-20:]
            existing["asset"], existing["asset_info"] = None, None
            existing.pop("alternatives", None)
            existing.pop("locked", None)
            changed.append(existing["id"])
        if existing is not None:
            for key in (raw.get("key"), raw.get("id"), existing["id"]):
                if key:
                    keys[str(key)] = existing["id"]
    current = {item["id"]: item for group in ("ambiences", "events") for item in (part.get("soundscape") or {}).get(group) or []}

    def carried(raw: dict) -> dict:
        """What the author set on an item stays unless the answer says otherwise."""
        before = current.get(str(raw.get("id") or "")) or {}
        # "on": false silences an item; "on": true only means something for an item that was silenced
        switch = False if raw.get("on") is False else (True if raw.get("on") is True and before.get("on") is False else before.get("on"))
        return {**raw, "on": switch,
                "level": raw.get("level") if raw.get("level") in LEVELS else before.get("level"),
                "offset_ms": raw.get("offset_ms", before.get("offset_ms"))}

    ambiences = [{**carried(a), "sound": keys.get(str(a.get("sound")))} for a in reply.get("ambiences") or [] if isinstance(a, dict)]
    events, dropped = [], []
    order = set(_order(part))
    for raw in reply.get("events") or []:
        if not isinstance(raw, dict) or raw.get("at") not in order:
            continue
        known = str(raw.get("id") or "") in current
        if not known and not (note.strip() and not str(raw.get("quote") or "").strip()) and not _evidence(str(raw.get("quote") or ""), part, raw["at"]):
            dropped.append({"at": raw["at"], "sound": keys.get(str(raw.get("sound"))), "quote": _clip(raw.get("quote"), 120)})
            continue
        events.append({**carried(raw), "sound": keys.get(str(raw.get("sound")))})
    mix = (part.get("soundscape") or {}).get("mix")
    soundscape = normalise({"idea": reply.get("idea"), "stance": reply.get("stance"), "stance_why": reply.get("stance_why"), "ambiences": ambiences,
                            "events": events, "mix": mix, "by": "assistant"}, part, {e["id"]: e for e in sounds})
    used = {a["sound"] for a in soundscape["ambiences"] if a["sound"]} | {e["sound"] for e in soundscape["events"]}
    before = set(palette(work))
    sounds = [e for e in sounds if e["id"] in before or e["id"] in used]  # a sound nobody uses is not added to the world
    music = reply.get("music") if isinstance(reply.get("music"), dict) else None
    return {"soundscape": soundscape, "sounds": sounds, "style": _clip(reply.get("style"), 400), "music": music, "changed": changed, "dropped": dropped}


# ── what plays ───────────────────────────────────────────────────────────


def plan(work: dict, part: dict, available: set[str] | None = None) -> dict:
    """What is heard, by passages: ``{"stance", "beds": [...], "events": [...]}``. The stance filters the plan; an
    item the author switched on or off follows the author; a sound without a recording plays nothing. ``available``
    limits the plan to assets whose files exist."""
    sounds = palette(work)
    scape = normalise(part.get("soundscape"), part, sounds)
    stance = stance_of(work, scape)
    rule = STANCE[stance]
    out: dict[str, Any] = {"stance": stance, "beds": [], "events": []}
    if stance == "off":
        return out

    def recording(sound_id: str | None) -> tuple[dict, dict] | None:
        entry = sounds.get(sound_id or "")
        info = (entry or {}).get("asset_info")
        if not entry or not entry.get("asset") or not isinstance(info, dict) or (available is not None and entry["asset"] not in available):
            return None
        return entry, info

    mix = scape["mix"]
    muted = {s["id"] for s in part.get("segments", []) if s.get("silent")}
    bed = None
    for ambience, first, last in ambience_spans(scape, part):
        found = recording(ambience["sound"]) if ambience.get("on") is not False else None
        if bed is not None and (found is None or bed["sound"] != ambience["sound"]):
            bed = None
        if found is None:
            continue
        entry, info = found
        offset = LEVELS.get(ambience.get("level") or "normal", 0.0)
        if bed is not None:  # the place stays: one continuous bed, no restart
            bed["to"], bed["tail_s"] = last, ambience["tail_s"]
            bed["levels"].append([first, last, offset])
            bed["items"].append(ambience["id"])
            continue
        bed = {"id": f"b{len(out['beds']) + 1:02d}", "sound": ambience["sound"], "name": entry.get("name"), "asset": entry["asset"],
               "from": first, "to": last, "lead_in_s": ambience["lead_in_s"], "tail_s": ambience["tail_s"],
               "level_db": round(mix["ambience_db"] + rule["ambience_db"] + LEVELS.get(entry.get("level") or "normal", 0.0), 1),
               "duck": mix["duck"], "offset_s": float((info.get("span") or [0.0])[0] or 0.0), "active_db": info.get("active_db"),
               "levels": [[first, last, offset]], "items": [ambience["id"]]}
        out["beds"].append(bed)
    for event in scape["events"]:
        if event.get("on") is False or (event.get("on") is not True and event["tier"] > rule["tier"]) or event["at"] in muted:
            continue  # a sound belongs to its passage: when that is muted, the sound is not moved to another one
        found = recording(event["sound"])
        if found is None:
            continue
        entry, info = found
        begin, length, cut = event_window(info, entry.get("seconds"))
        out["events"].append({"id": event["id"], "at": event["at"], "where": event["where"], "sound": event["sound"], "name": entry.get("name"),
                              "asset": entry["asset"], "from_s": round(begin, 3), "length_s": round(length, 3), "cut": cut, "offset_ms": event["offset_ms"],
                              "level_db": round(mix["events_db"] + rule["events_db"] + LEVELS.get(event.get("level") or "normal", 0.0)
                                                + LEVELS.get(entry.get("level") or "normal", 0.0) + (UNDER_DB if event["where"] == "under" else 0.0), 1)})
    return out


def signature(work: dict, part: dict) -> list:
    """What the sound adds to a mix; empty when nothing plays (a part without sound keeps its mix signature)."""
    if not part.get("soundscape"):
        return []
    planned = plan(work, part)
    if not planned["beds"] and not planned["events"]:
        return []
    return [[(b["sound"], b["asset"], b["from"], b["to"], b["lead_in_s"], b["tail_s"], b["level_db"], b["duck"], b["offset_s"], b["levels"]) for b in planned["beds"]],
            [(e["id"], e["asset"], e["at"], e["where"], e["from_s"], e["length_s"], e["offset_ms"], e["level_db"]) for e in planned["events"]]]


def needed(work: dict, part: dict) -> set[str]:
    """The sounds of the work this part would play at the current stance, whether they have a recording or not:
    what a search has to find. A plan made for a fuller stance does not fetch what nobody will hear."""
    sounds = palette(work)
    scape = normalise(part.get("soundscape"), part, sounds)
    rule = STANCE[stance_of(work, scape)]
    if not rule["ambience"]:
        return set()
    muted = {s["id"] for s in part.get("segments", []) if s.get("silent")}
    out = {a["sound"] for a in scape["ambiences"] if a["sound"] and a.get("on") is not False}
    return out | {e["sound"] for e in scape["events"] if e["at"] not in muted and (e.get("on") is True or (e.get("on") is None and e["tier"] <= rule["tier"]))}


def _targets(planned: dict, part: dict) -> list[tuple[dict, str, str, str | None]]:
    """Each event with the spoken passage it is timed against: ``(event, mode, passage, after)``. ``mode`` is
    ``before`` (in the pause before ``passage``; ``after`` names the passage it follows, when it was anchored to
    one), ``under`` (with it) or ``end`` (after the last words of the part)."""
    order = _order(part)
    index = {sid: k for k, sid in enumerate(order)}
    spoken = _spoken(part)
    positions = [index[sid] for sid in spoken]
    out = []
    for event in planned["events"]:
        k = index.get(event["at"])
        if k is None:
            continue
        following = next((sid for sid, pos in zip(spoken, positions, strict=True) if pos > k), None)
        if event["at"] in set(spoken):
            if event["where"] == "under":
                out.append((event, "under", event["at"], None))
            elif event["where"] == "before":
                out.append((event, "before", event["at"], None))
            elif following is not None:
                out.append((event, "before", following, event["at"]))
            else:
                out.append((event, "end", event["at"], None))
        elif following is not None:  # a stage direction: in the pause before the next spoken passage
            out.append((event, "before", following, None))
        else:
            previous = next((sid for sid, pos in reversed(list(zip(spoken, positions, strict=True))) if pos < k), None)
            if previous is not None:
                out.append((event, "end", previous, None))
    return out


def pauses(planned: dict, part: dict) -> tuple[dict[str, int], float, float]:
    """Room the sound asks for in the speech: ``({passage id: extra ms before it}, seconds at the start, at the
    end)``. A place heard alone before a stretch begins; a pause wide enough for a sound to be heard in the clear."""
    extra: dict[str, int] = {}
    spoken = _spoken(part)
    index = {sid: k for k, sid in enumerate(_order(part))}
    head, tail = 0.0, 0.0
    for bed in planned["beds"]:
        anchor = next((sid for sid in spoken if index[sid] >= index[bed["from"]]), None)
        if bed["lead_in_s"] and anchor:
            if anchor == spoken[0]:
                head = max(head, bed["lead_in_s"])
            else:
                extra[anchor] = extra.get(anchor, 0) + int(bed["lead_in_s"] * 1000)
        if bed["tail_s"]:
            following = next((sid for sid in spoken if index[sid] > index[bed["to"]]), None)
            if following:
                extra[following] = extra.get(following, 0) + int(bed["tail_s"] * 1000)
            else:
                tail = max(tail, bed["tail_s"])
    for event, mode, passage, _after in _targets(planned, part):
        room = min(event["length_s"], EVENT_ROOM_S) + EVENT_GAP_S
        if mode == "before":
            extra[passage] = extra.get(passage, 0) + int(room * 1000)
        elif mode == "end":
            tail = max(tail, min(event["length_s"], EVENT_MAX_S) + EVENT_AFTER_S + 0.2)
    return extra, head, tail


def placements(planned: dict, part: dict, cues: list[dict]) -> dict:
    """Where everything sits in the cut, in seconds, from the speech it is anchored to: ``{"beds", "events"}``."""
    timed = {c["id"]: c for c in cues}
    order = _order(part)
    speech = [(c["start"], c["end"]) for c in cues]
    first_cue = min((c["start"] for c in cues), default=0.0)

    def span_time(first: str, last: str) -> tuple[float, float] | None:
        inside = [timed[sid] for sid in order[order.index(first): order.index(last) + 1] if sid in timed]
        return (min(c["start"] for c in inside), max(c["end"] for c in inside)) if inside else None

    beds = []
    for bed in planned["beds"]:
        span = span_time(bed["from"], bed["to"])
        if span is None:
            continue
        opens = span[0] <= first_cue  # the bed the piece opens with is there from the start
        start = 0.0 if opens else max(0.0, span[0] - bed["lead_in_s"] - (0.0 if bed["lead_in_s"] else AMBIENCE_FADE_IN_S * 0.6))
        levels = []
        for first, last, offset in bed["levels"]:
            inner = span_time(first, last)
            if inner is not None and offset:
                levels.append((inner[0], inner[1], offset))
        beds.append({"cue": bed["id"], "kind": "ambience", "sound": bed["sound"], "name": bed["name"], "track": bed["asset"], "items": bed["items"],
                     "start": round(start, 3), "end": round(span[1] + bed["tail_s"], 3),
                     "fade_in_s": min(AMBIENCE_FADE_IN_S, max(0.4, 0.5 * bed["lead_in_s"])) if bed["lead_in_s"] else AMBIENCE_FADE_IN_S,
                     "fade_out_s": AMBIENCE_FADE_OUT_S, "level_db": bed["level_db"], "duck": bed["duck"], "swell_db": AMBIENCE_SWELL_DB,
                     "offset_s": bed["offset_s"], "levels": levels, "speech": speech})
    events = []
    waiting: dict[str, float] = {}  # per passage: where the next sound before it has to end
    for event, mode, passage, after in reversed(_targets(planned, part)):
        cue = timed.get(passage)
        if cue is None:
            continue
        length = event["length_s"]
        duck_at = None
        if mode == "under":
            start = cue["start"] + event["offset_ms"] / 1000.0
        elif mode == "end":
            start = cue["end"] + EVENT_AFTER_S
        else:
            room = min(length, EVENT_ROOM_S)
            limit = waiting.get(passage, cue["start"] - EVENT_GAP_S)
            start = limit - room
            if after is not None and after in timed:
                start = max(timed[after]["end"] + EVENT_AFTER_S, 0.0) if limit - timed[after]["end"] >= room + EVENT_AFTER_S else start
            waiting[passage] = start - 0.05
            if length > room:
                duck_at = cue["start"]  # the sound is longer than its room: it carries on, lower, under the line
        start = max(0.0, start)
        events.append({"id": event["id"], "kind": "event", "sound": event["sound"], "name": event["name"], "asset": event["asset"],
                       "segment": event["at"], "where": event["where"], "start": round(start, 3), "end": round(start + length, 3),
                       "from_s": event["from_s"], "length_s": length, "level_db": event["level_db"], **({"cut": True} if event.get("cut") else {}),
                       **({"duck_at": round(duck_at, 3)} if duck_at is not None else {})})
    events.reverse()
    return {"beds": beds, "events": events}


def render(placed: dict, assets: dict[str, dict], load, duration_s: float, rate: int = mu.MASTER_RATE, speech_level_db: float = mx.PIECE_ACTIVE_DB):
    """The sound of a cut: ``(frames, 2)`` float32. ``load(asset) -> samples`` decodes an asset of the library."""
    import numpy as np

    cache: dict[str, Any] = {}

    def audio(asset_id: str):
        if asset_id not in cache:
            cache[asset_id] = load(assets[asset_id])
        return cache[asset_id]

    out = mu.render_bed(placed["beds"], assets, lambda asset: audio(asset["id"]), duration_s, rate, speech_level_db)
    total = len(out)
    for event in placed["events"]:
        source = audio(event["asset"])
        begin = int(event["from_s"] * rate)
        piece = source[begin: begin + int(event["length_s"] * rate)].astype(np.float32).copy()
        start = int(event["start"] * rate)
        frames = min(len(piece), total - start)
        if frames <= 0:
            continue
        piece = piece[:frames]
        mono = piece.mean(axis=1)
        gain = 10 ** ((speech_level_db + event["level_db"] - mx.active_db(mono, rate)) / 20)
        peak = float(np.max(np.abs(piece))) or 1.0
        # A sparse, clicking sound (a dog lapping, a latch) has little level and high peaks: levelled by its level alone
        # it peaked above the voices (measured on a real mix: 0.70 against about 0.5). Its peaks are held under theirs.
        gain = min(gain, min(0.8, 10 ** ((event["level_db"] + EVENT_PEAK_DB) / 20)) / peak)
        envelope = np.full(frames, gain, dtype=np.float32)
        fade_in = min(int(0.005 * rate), frames)
        if fade_in:
            envelope[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        fade_out = min(int((0.45 if event.get("cut") else 0.06) * rate), frames)  # stopped in mid-sound, or at a natural gap
        if fade_out:
            envelope[frames - fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
        if event.get("duck_at") is not None:
            at = int((event["duck_at"] - event["start"]) * rate)
            ramp = int(0.3 * rate)
            curve = np.clip((np.arange(frames) - (at - ramp)) / ramp, 0.0, 1.0)
            envelope *= (10 ** (UNDER_DB * curve / 20)).astype(np.float32)
        out[start: start + frames] += piece * envelope[:, None]
    return out


def record(placed: dict, sounds: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """What the cue sheet says about the sound: every bed and event with its place in the piece, and the credits
    the licences of the recordings ask for (one per recording)."""
    from . import soundlib as sl

    rows, credits, seen = [], [], set()
    for item in [*placed["beds"], *placed["events"]]:
        entry = sounds.get(item["sound"]) or {}
        info = entry.get("asset_info") or {}
        asset = item.get("asset") or item.get("track")
        rows.append({"kind": item["kind"], "id": item.get("id") or item.get("cue"), "sound": item["sound"], "name": item.get("name"), "asset": asset,
                     "title": info.get("title"), "start": item["start"], "end": item["end"], "level_db": item["level_db"],
                     **({"segment": item["segment"], "where": item["where"]} if item["kind"] == "event" else {"items": item.get("items")}),
                     "license": info.get("license"), "source": info.get("page")})
        if asset not in seen:
            seen.add(asset)
            credits.append({"asset": asset, "title": info.get("title"), "creator": info.get("creator"), "license": info.get("license"),
                            "source": info.get("page"), "credit": sl.credit_line(info)})
    return sorted(rows, key=lambda r: r["start"]), credits


# ── the view ─────────────────────────────────────────────────────────────


def annotate(work: dict, part: dict, sheet: dict | None = None) -> dict:
    """The soundscape as the UI shows it: every item with whether it is heard at the current stance and, if not,
    why; each ambience's last passage; where things sit in the newest mix."""
    sounds = palette(work)
    scape = normalise(part.get("soundscape"), part, sounds)
    stance = stance_of(work, scape)
    rule = STANCE[stance]
    planned = plan(work, part)
    heard_beds = {item for bed in planned["beds"] for item in bed["items"]}
    heard_events = {e["id"] for e in planned["events"]}
    at = {row["id"]: row["start"] for row in (sheet or {}).get("sound") or [] if row.get("kind") == "event"}

    muted = {s["id"] for s in part.get("segments", []) if s.get("silent")}

    def silent(item: dict, kind: str) -> str | None:
        if stance == "off":
            return "off"
        if kind == "event" and item["at"] in muted:
            return "passage"
        if item.get("on") is False:
            return "muted"
        if kind == "event" and item.get("on") is not True and item["tier"] > rule["tier"]:
            return "stance"
        if not item.get("sound"):
            return "dry"
        if not (sounds.get(item["sound"]) or {}).get("asset"):
            return "waiting"
        return None

    out = {**scape, "ambiences": [], "events": [], "effective_stance": stance,
           "stance_by": "author" if (work.get("settings") or {}).get("sound") in STANCES else "director"}
    for ambience, _first, last in ambience_spans(scape, part):
        out["ambiences"].append({**ambience, "to": last, "plays": ambience["id"] in heard_beds, "why_not": None if ambience["id"] in heard_beds else silent(ambience, "ambience")})
    for event in scape["events"]:
        plays = event["id"] in heard_events
        out["events"].append({**event, "plays": plays, "why_not": None if plays else silent(event, "event"), **({"at_s": at[event["id"]]} if event["id"] in at else {})})
    return out
