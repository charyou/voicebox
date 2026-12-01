"""The assistant as author, interpreter and director: prompts and the validation of what comes back.

Five jobs, each one bounded call (or a few in parallel for a long chapter):

* ``interpret``  understand a part in the context of its work and direct every atom (speaker, role, delivery)
* ``cast``       choose a saved voice or write a voice-design brief for characters that have no voice yet
* ``write``      develop a story, chapter or script from a premise in the work's context
* ``revise``     turn a natural-language note on a passage into the smallest set of changes that serves it
* ``remember``   (part of ``interpret``) propose what a part adds to the work's memory - only with evidence

The model never retypes the user's text: it annotates numbered atoms. Everything it returns is validated here
against the document (ids exist, quotes it cites as evidence really occur, reading forms stay close to the source);
what does not validate is dropped, never guessed. The functions that build prompts and normalise replies are pure.
"""

from __future__ import annotations

import concurrent.futures
import difflib
import re
from typing import Any

from . import store as st
from . import text as tx

SINGLE_CALL_ATOMS = 24
WINDOW_ATOMS = 24
WINDOW_OVERLAP = 6
PARALLEL_CALLS = 4
INSTRUCT_MAX = 240
EVENTS = ("whisper", "laugh", "cry")  # performed by the experimental expressive method (server ADR-0010)

SPEECH_MODEL_NOTES = """How the speech models behave (write directions for them, not for a human actor):
- A direction is English, one or two short sentences, even when the text is in another language.
- It can set emotion and its strength, pace, loudness, pitch movement, pauses, breathiness, and a role or style
  ("dry deadpan", "like a bedtime story"). An arc inside one line works ("starts calm, becomes urgent").
- It cannot change who speaks (age, gender, accent belong to the voice), and it cannot add sounds: no laughing,
  sighing, crying or other non-verbal events on demand, no inline tags. Whispering often fails on cloned voices.
- The words carry as much as the direction: a direction that contradicts its line gives a weak, mixed result.
- Strong directions pull a cloned voice away from sounding like itself; ask for exactly as much as the moment needs.
- Lines without a direction are rendered faithfully in the voice's natural tone - the right choice for calm
  narration and neutral lines. Give a direction only where the delivery should audibly differ from that.
- Three events are the exception to "no sounds": a real WHISPER (the whole line voiceless), a LAUGH (a laugh,
  then the line spoken while still amused) and CRYING (the line spoken through sobs). They are performed by a
  separate experimental method and are requested with the event field, never by describing them in a direction.
  Use an event only where the text itself calls for it ("she whispered", "(laughing)", "he sobbed") or the author
  asks; it is slower to produce and less reliable than a direction."""

INTENSITY = "Intensity n: 1 neutral, 2 light colour, 3 clearly emotional, 4 strong, 5 extreme (rare)."

# How a part is told (L-2026-11-57): the same narrator voice sounded monotone without a note and "really good" with
# "tell it lively" - the difference was whether narration was directed at all, not the voice. The telling is decided
# once per part from genre and audience, shown to the user, and shapes how narration is directed and rendered.
TELLINGS = {
    "calm": ("A quiet, intimate telling: a story meant to calm or send to sleep, a meditation, a sombre or very literary text. "
             "The narrator's own voice carries the narration; direct a narration atom only where the story clearly turns."),
    "natural": ("A natural reading: the narrator tells the story attentively in their own voice. Direct narration where the "
                "storytelling shifts audibly (intensity 3 or more): a hush before a reveal, a rush of action, a change of scene."),
    "lively": ("A storyteller performing for listeners, as fairy tales, children's stories, fables, adventures and humour are read "
               "aloud. The narration moves with the story: direct every narration atom whose content changes the energy - suspense "
               "slows and hushes, action quickens, a joke gets a smile in the voice, wonder opens up, a character's feeling colours the "
               "sentence that reports it (intensity 2-3, 4 at the climax). Leave plain connecting narration and short factual "
               "sentences undirected. Neighbouring passages should differ in pace and energy so the telling never settles into one "
               "tone. Direct attitude, tempo and energy, not melody: pitch shapes ('a downward finish', 'lilting', 'rising at the "
               "end') come out as odd stress (L-2026-11-60)."),
    "performed": ("A theatrical telling: the narrator acts the story out, as in a radio play for children or broad comedy. Nearly every "
                  "narration atom is directed, with wide contrasts in pace, loudness and colour (intensity 2-4)."),
}
TEMPOS = ("relaxed", "natural", "brisk", "heated")
# How a line comes in after the one before, where it is not an ordinary turn (the mix times those by itself:
# mix.natural_pause, ADR-0017). "beat" - a held moment before the line - is unknown to the classic mix, which
# treats it as an ordinary turn.
ENTRIES = ("latch", "overlap", "interrupt", "together", "beat")


# ── context blocks ───────────────────────────────────────────────────────


def work_context(work: dict, part: dict | None = None, *, earlier: int = 6) -> str:
    """What the assistant knows about the work: bible, cast, earlier parts. Voice profile ids are never included."""
    lines = [f"WORK: {work.get('title')} ({work.get('kind')}, language {work.get('language')})"]
    bible = work.get("bible") or {}
    for key, label in (("premise", "Premise"), ("style", "Tone and style"), ("narration", "Narration"), ("format", "Format"), ("notes", "Notes from the author")):
        if (bible.get(key) or "").strip():
            lines.append(f"{label}: {bible[key].strip()}")
    if (bible.get("sound") or "").strip():
        lines.append(f"Sound world: {bible['sound'].strip()}")
    # understanding a work and staging it are two decisions (ADR-0018): the staging vision says how this production
    # performs what the text is - it never changes what the text says
    vision = work.get("vision") or {}
    if (vision.get("intention") or "").strip():
        lines.append(f"THE AUTHOR'S INTENTION FOR THIS PRODUCTION: {vision['intention'].strip()}")
    chosen_vision = vision.get("chosen") or {}
    if chosen_vision.get("idea"):
        who = "chosen by the author" if vision.get("by") == "author" else "proposed by the director"
        narrator = f" Narrator: {chosen_vision['narrator']}" if chosen_vision.get("narrator") else ""
        lines.append(f"STAGING VISION ({who}): {chosen_vision.get('name')}. {chosen_vision['idea']}{narrator} "
                     "Understand every line as the text means it; perform it in this staging.")
    telling = (part or {}).get("telling") or bible.get("telling")
    if telling in TELLINGS:
        lines.append(f"Telling: {telling}")
    book = work.get("book") or {}
    if book.get("form") == "collection":
        lines.append("This work is a COLLECTION of independent stories: characters, events and developments of other stories do not exist in this one.")
    elif book:
        lines.append("This work is a BOOK in chapters: one continuous story, one cast for all chapters.")
    rules = [r for r in work.get("rules") or [] if (r.get("text") or "").strip() and r.get("on", True)]
    if rules:
        lines.append("STANDING RULES FROM THE AUTHOR (apply them everywhere in this work):")
        lines.extend(f"- {r['text'].strip()}" for r in rules[:20])
    cast = st.visible_cast(work, part)
    order = [p["id"] for p in work.get("parts", [])]
    here = order.index(part["id"]) if part is not None and part["id"] in order else None
    if cast:
        lines.append("CAST SO FAR (id | name | role | who they are | how they speak):")
        for c in cast:
            extra = f" (also: {', '.join(c['aliases'])})" if c.get("aliases") else ""
            span = "" if float(c.get("range") or 1.0) >= 0.8 else " | narrow expressive range: stays flat even in strong moments"
            accent = f" | speaks with {c['accent']}" if c.get("accent") else ""
            lines.append(f"- {c['id']} | {c.get('name')}{extra} | {c.get('role')} | {c.get('description') or '-'} | {c.get('delivery') or '-'}{span}{accent}")
            for note in (c.get("history") or [])[-3:]:
                lines.append(f"    since {note.get('part')}: {note.get('note')}")
            # the book's arc of this character (from reading the whole book): where they stand in this part
            arc = [a for a in c.get("arc") or [] if a.get("part") in order]
            if here is not None and arc:
                now = [a for a in arc if a["part"] == order[here]]
                before = [a for a in arc if order.index(a["part"]) < here]
                if before:
                    lines.append(f"    so far in the book: {before[-1].get('note')}")
                if now:
                    lines.append(f"    in this part: {now[0].get('note')}")
    else:
        lines.append("CAST SO FAR: none yet.")
    summaries = [p for p in work.get("parts", []) if p.get("summary") and (part is None or p["id"] != part["id"])]
    if st.is_collection(work):
        summaries = []  # another tale of a collection is not "what happened so far"
    if part is not None:
        order = [p["id"] for p in work.get("parts", [])]
        if part["id"] in order:
            before = set(order[: order.index(part["id"])])
            summaries = [p for p in summaries if p["id"] in before]
    if summaries:
        lines.append("EARLIER PARTS:")
        for p in summaries[-earlier:]:
            lines.append(f"- {p.get('title')}: {p['summary']}")
    return "\n".join(lines)


def atoms_block(atoms: list[dict], first: int = 0, last: int | None = None) -> str:
    """Numbered atoms for a prompt. ``Q`` quotation, ``N`` narration, ``L`` script line, ``H`` heading, ``D`` stage direction."""
    codes = {"quote": "Q", "prose": "N", "line": "L", "heading": "H", "direction": "D"}
    out: list[str] = []
    paragraph = None
    for atom in atoms[first:last]:
        if paragraph is not None and atom["paragraph"] != paragraph:
            out.append("")
        paragraph = atom["paragraph"]
        hint = f" <{atom['speaker_hint']}{' / ' + atom['aside'] if atom.get('aside') else ''}>" if atom.get("speaker_hint") else ""
        out.append(f"[{atom['index']}|{codes.get(atom['kind'], 'N')}]{hint} {atom['text']}")
    return "\n".join(out)


# ── interpret ────────────────────────────────────────────────────────────

_UNDERSTAND_SHAPE = """"title": a short title for this part if it has none in the text, else "",
"summary": 2-4 sentences: what happens (facts from the text only),
"arc": 1-2 sentences: how mood and tension move through the part,
"telling": {"mode": "calm" | "natural" | "lively" | "performed", "why": "one short sentence"},
"work": {"premise": "...", "style": "tone and narrative style in one or two sentences", "narration": "who narrates and how the narration should sound"},
"characters": [{"name": "...", "known_id": the id from CAST SO FAR if this is that character, else null,
   "aliases": ["other names used for them"], "role": "narrator" | "character" | "host" | "guest",
   "gender": "f" | "m" | "n", "age": "child" | "teen" | "young adult" | "adult" | "middle-aged" | "elderly" | "ageless",
   "description": "who they are and their temperament, in one or two sentences, grounded in the text",
   "delivery": "how they typically speak: one English sentence a voice director would give",
   "voice_brief": "a voice for a voice designer, 40-80 English words: gender, age in words and a number, native language or accent, pitch and how much it moves, timbre and texture, typical pace and energy, personality. Describe the voice, not the plot. Only a character who is flat by nature gets a flat voice.",
   "range": 1.0 for a normally expressive person, down to 0.3 for a deliberately flat one (an android, a bored clerk),
   "accent": "an accent or dialect the text gives them, in English words (\"a broad Scottish accent\", \"Viennese German\"), else \"\"",
   "evidence": "an exact short quote from the text that shows them"}],
"updates": [{"id": a known cast id, "note": "what this part adds or changes about them (a fact or a development)", "evidence": "an exact short quote from this part"}],
"scenes": [{"start": the number of the first atom of the scene, "title": "...", "mood": "two or three words", "direction": "one sentence of staging: energy, tempo, what the scene should feel like",
   "tempo": "relaxed" | "natural" | "brisk" | "heated" (how quickly people answer each other in this scene)}]"""

_LINES_SHAPE = """"lines": [{"i": atom number, "s": speaker (a cast id from CAST SO FAR, or the exact "name" of a character from your own list; "narrator" for narration),
   "r": "speech" | "thought" | "narration" | "tag" | "heading" | "stage",
   "e": "one or two words for the emotion or attitude", "n": intensity 1-5,
   "d": "the direction for the speech model" (omit for neutral lines),
   "x": "whisper" | "laugh" | "cry" (an event, only where the text calls for one; omit otherwise),
   "t": how this line comes in after the line before, only when it is not an ordinary turn:
        "latch" (right on the last word, no pause), "overlap" (starts over the last words of the other speaker, who
        finishes), "interrupt" (cuts the other speaker off; they stop), "together" (both speak at the same time),
        "beat" (a held moment of silence before the line: the speaker is struck, hurt, caught out, needs to find the
        words - or what was just said should stand in the room for a moment) - omit otherwise,
   "p": "relaxed" | "natural" | "brisk" | "heated" - only on the first line of a stretch where the exchange changes its
        tempo inside a scene; it holds until the next "p" or the end of the scene - omit otherwise,
   "c": your confidence in the speaker, 0-1 (omit when certain), "alt": "second most likely speaker" (only when c < 0.7),
   "say": "reading form" (only when the written form would be read aloud wrongly)}]"""

_COMMON_RULES = """- Work only from the text and the context given. Do not invent facts, traits or events. If the text does not say, leave a field short or empty."""

_UNDERSTAND_RULES = """- Reuse the ids of CAST SO FAR for characters that are already known; never rename or redescribe them - put new information in "updates". List in "characters" only people who speak in this part and are not in the cast yet (plus a narrator if the text has narration and the cast has none).
- Name characters as the text names them, in the language of the text ("der König", not "the King"). Write "title", "summary",
  "arc", "description" and the scenes' "title", "mood" and "direction" in the language of the text too; "delivery" and
  "voice_brief" stay English (they are read by voice models).
- Every "evidence" must be an exact, short quote copied from this part's text.
- A scene changes when place, time, or the dramatic situation changes. A short text is one scene.
- "telling" decides how the part is told, from its genre, its audience and the author's notes:
  calm = """ + TELLINGS["calm"] + """
  natural = """ + TELLINGS["natural"] + """
  lively = """ + TELLINGS["lively"] + """
  performed = """ + TELLINGS["performed"] + """
  Fairy tales, fables, children's stories, adventures and humorous stories are lively unless the author or the text asks for
  quiet. A dry or deadpan style is still told with life: the dryness is in the timing, not in a flat voice. When you hesitate
  between natural and lively for a story, choose lively. An author's note about the telling always wins.
- "tempo" of a scene: how fast people answer each other in most of it - relaxed (they take their time: a talk by the fire,
  a hesitant confession, grief), natural (ordinary conversation; when unsure, natural), brisk (a lively back-and-forth,
  banter, eagerness), heated (an argument, a panic: people do not wait for each other). Judge the conversation, not the
  plot: an exciting chapter in which people talk normally is natural.
- Be brief: this is a working note for a director, not an essay."""

_LINE_RULES = """- Speakers: quotations (Q) and script lines (L) are spoken by a character; narration (N) by the narrator. A thought in quotation marks belongs to the thinking character. In a script the name in <angle brackets> is the speaker. Name a speaker by a cast id, or by the character's name exactly as listed.
- Roles: "speech" only for words a character says aloud. "thought" for what a character thinks, silently - in quotation marks or not ("Now I shall have the house, he thought", "dachte er: Nun kann dir's nicht fehlen"); its "s" is the thinking character. Words the narrator reports or quotes without anybody saying them now are "narration": a single quoted word or name inside a sentence (a sign, a title, a word being talked about: the shop was called »Fezziwig«), a reported saying, a letter that is described rather than read out. "tag" for narration that only attributes speech or thought ("said Alice.", "he asked.", "dachte er"); narration that also tells something is "narration". "heading" for titles. "stage" for stage directions and anything that must not be read aloud - use what they say for the directions of the lines around them.
- Directions: interpret each line in its context - the work's tone, the scene's dramaturgy, who the character is and what they feel right now. A reserved character can still shout when the moment demands it; a flat character stays flat. Use the narration around a line ("said Alice indignantly", "meekly replied") as direction for that line. Keep neighbouring lines of a scene coherent in energy, and let a scene build.
- Write a direction the way the speech model can use it: the emotion or attitude first, then the overall prosody (pace, loudness, pitch, energy), at most about 18 words - "Indignant and firm, a quick sharp retort." or "Drowsy and soft, slow, barely any pitch movement." Do not give word-by-word acting notes ("land on 'three'", "a beat after 'only'"); the model cannot place them. The one exception: a word the text sets in CAPITALS for stress may be named once ("Stress 'plenty'.").
- Narration ("N") follows the part's TELLING (given above, or the one you decide): it says how much the narrator performs. Without a telling,
  narration gets a direction only where the storytelling shifts clearly (n 3 or more).
- Say what a delivery IS, not only what it avoids: "level pitch", "no emphasis", "matter-of-fact" alone give a flat take.
  Understatement is a choice for a character who is understated, not a default for everybody.
- Timing ("t"): the mix times every ordinary turn by itself - from the tempo of the exchange, the weight of the line
  before, a short reply, a quiet or a loud line, and how the lines were actually spoken. Ordinary conversation needs
  nothing from you: omit "t" on most lines, also on prompt, eager or cheerful answers (the tempo makes them quick).
  Mark only what a listener would miss:
  "interrupt" where a line breaks off with a dash and someone else goes on, or the text says someone cuts in;
  "latch" where a reply snaps in with no pause at all: a rapid-fire exchange, a retort that was waiting, someone
  finishing the sentence of another. In an argument or in banter several lines may latch; elsewhere a latch is an
  exception;
  "overlap" for short reactions over the end of a line ("Yes!", "Mhm", "Exactly") and for impatient speakers;
  "together" only when the text says two speak at once;
  "beat" where silence is the reaction - the line after a blow, a confession, a question nobody wants to answer, the
  moment a quarrel tips into something quiet - and where the line before should stand in the room before anyone
  answers: a weighty statement, a memory, a remark that lands. A quick, easy answer (an agreement, a joke returned)
  gets no beat. A beat is rare - a few in a scene - and never follows a beat.
  When someone has just been cut off and is the next to speak, decide by character and moment: a person who fights
  for the floor fires straight back ("latch"); a hesitant, polite or thrown person collects themselves first
  ("beat" - it is short there). In a real exchange of blows nobody collects themselves.
- Tempo inside a scene ("p"): a scene has one tempo, but an exchange can change gear - small talk that turns into a
  quarrel, a quarrel that collapses into something quiet, a hurry that is over. Put "p" on the first line of the new
  stretch. Do not repeat the tempo of the scene and do not mark single lines: one line that is quieter or sharper than
  its surroundings is a matter of its direction, and the mix already gives a quiet line more room.
- "say" is a reading form, not an edit: the same words, written so they are read aloud correctly (a roman numeral as a number word, an abbreviation spelled out). Never use it to improve the text.
- Give every atom exactly one entry in "lines", in order. Do not skip atoms."""


def interpret_instructions(with_lines: bool, with_understanding: bool) -> str:
    shape, rules = [], [_COMMON_RULES]
    if with_understanding:
        shape.append(_UNDERSTAND_SHAPE)
        rules.append(_UNDERSTAND_RULES)
    if with_lines:
        shape.append(_LINES_SHAPE)
        rules.append(_LINE_RULES)
    task = ("Understand the part, then direct every atom for a voiced production." if with_lines and with_understanding
            else "Direct every atom for a voiced production." if with_lines
            else "Understand the part: what happens, who is new, how it should feel. Do not annotate individual atoms.")
    return (
        "You are the dramaturg and voice director of an audio production studio. You receive a part of a work (a chapter, "
        "an episode, a short text) cut into numbered atoms, plus what is already known about the work. " + task + "\n\n"
        + SPEECH_MODEL_NOTES + ("\n" + INTENSITY if with_lines else "") + "\n\nRules:\n" + "\n".join(rules)
        + "\n\nReturn a JSON object with these keys:\n{" + ",\n".join(shape) + "}"
    )


def interpret_prompt(work: dict, part: dict, atoms: list[dict], first: int = 0, last: int | None = None,
                     understanding: dict | None = None, author_note: str = "") -> str:
    blocks = [work_context(work, part)]
    if author_note.strip():
        blocks.append(f"THE AUTHOR'S NOTE FOR THIS PART: {author_note.strip()}")
    chosen = part.get("telling") if part.get("telling_locked") else None
    if chosen in TELLINGS:
        blocks.append(f"THE TELLING OF THIS PART (chosen by the author, keep it): {chosen} - {TELLINGS[chosen]}")
    else:
        staged = ((work.get("vision") or {}).get("chosen") or {}).get("telling")
        if staged in TELLINGS:
            blocks.append(f"THE TELLING THE STAGING VISION ASKS FOR: {staged} - {TELLINGS[staged]} Keep it unless this part clearly needs another.")
    if understanding:
        blocks.append("YOUR UNDERSTANDING OF THIS PART:")
        blocks.append(f"Summary: {understanding.get('summary', '')}\nArc: {understanding.get('arc', '')}")
        telling = chosen or understanding.get("telling")
        if telling in TELLINGS and not chosen:
            blocks.append(f"Telling: {telling} - {TELLINGS[telling]}")
        if understanding.get("characters"):
            blocks.append("New characters in this part (name | who | how they speak):\n" + "\n".join(
                f"- {c.get('name')} | {c.get('description', '')} | {c.get('delivery', '')}" for c in understanding["characters"]))
        if understanding.get("scenes"):
            blocks.append("Scenes:\n" + "\n".join(
                f"- from atom {s.get('start')}: {s.get('title', '')} ({s.get('mood', '')}{', ' + s['tempo'] + ' tempo' if s.get('tempo') else ''}) - {s.get('direction', '')}"
                for s in understanding["scenes"]))
    context_from = max(0, first - WINDOW_OVERLAP)
    if first > 0:
        blocks.append("THE ATOMS JUST BEFORE (context only, do not annotate):\n" + atoms_block(atoms, context_from, first))
        blocks.append(f"ATOMS TO ANNOTATE ({first}-{(last or len(atoms)) - 1}):\n" + atoms_block(atoms, first, last))
    else:
        title = f"PART: {part.get('title')}\n" if part.get("title") else ""
        blocks.append(f"{title}TEXT IN ATOMS:\n" + atoms_block(atoms, first, last))
    return "\n\n".join(blocks)


def _clip(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _quote_occurs(quote: str, source: str) -> bool:
    """Whether a quote the model cites as evidence is really in the text (whitespace and quote marks forgiven)."""
    def squash(value: str) -> str:
        return re.sub(r"[\s\"'‘’“”„«»]+", " ", value).strip().lower()

    needle = squash(quote).strip(" .,;:!?…")
    return len(needle) >= 4 and needle in squash(source)


def close_reading(original: str, reading: str) -> bool:
    """A reading form may respell, it may not rewrite: it has to stay close to the source."""
    a, b = tx.spoken_text(original).lower(), reading.lower()
    if not b.strip() or len(b) > 2 * len(a) + 40:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.55


def normalise_understanding(reply: dict, work: dict, source: str) -> dict:
    """Validated understanding: known characters matched, evidence checked, sizes bounded."""
    known = {c["id"] for c in work.get("characters", [])}
    characters, updates = [], []
    seen: set[str] = set()
    for raw in reply.get("characters") or []:
        if not isinstance(raw, dict) or not _clip(raw.get("name"), 80):
            continue
        name = _clip(raw.get("name"), 80)
        existing = st.character(work, raw.get("known_id")) if raw.get("known_id") in known else st.find_character(work, name)
        if existing is not None:
            continue  # known characters are never redescribed by a later part
        key = st.slug(name)
        if key in seen:
            continue
        seen.add(key)
        evidence = _clip(raw.get("evidence"), 200)
        role = raw.get("role") if raw.get("role") in {"narrator", "character", "host", "guest"} else "character"
        try:
            span = min(1.0, max(0.2, float(raw.get("range", 1.0))))
        except (TypeError, ValueError):
            span = 1.0
        characters.append({
            "name": name, "aliases": [_clip(a, 60) for a in (raw.get("aliases") or []) if _clip(a, 60)][:6], "role": role,
            "gender": raw.get("gender") if raw.get("gender") in {"f", "m", "n"} else "", "age": _clip(raw.get("age"), 30),
            "description": _clip(raw.get("description"), 400), "delivery": _clip(raw.get("delivery"), 240),
            "voice_brief": _clip(raw.get("voice_brief"), 900), "range": span, "accent": real_accent(raw.get("accent")),
            "evidence": evidence if _quote_occurs(evidence, source) else "",
        })
    for raw in reply.get("updates") or []:
        if not isinstance(raw, dict) or raw.get("id") not in known:
            continue
        evidence = _clip(raw.get("evidence"), 200)
        if _clip(raw.get("note"), 300) and _quote_occurs(evidence, source):  # no evidence, no memory
            updates.append({"id": raw["id"], "note": _clip(raw.get("note"), 300), "evidence": evidence})
    scenes = []
    for raw in reply.get("scenes") or []:
        if not isinstance(raw, dict):
            continue
        try:
            start = int(raw.get("start", 0))
        except (TypeError, ValueError):
            continue
        scenes.append({"start": max(0, start), "title": _clip(raw.get("title"), 80), "mood": _clip(raw.get("mood"), 60),
                       "direction": _clip(raw.get("direction"), 300),
                       **({"tempo": raw["tempo"]} if raw.get("tempo") in TEMPOS else {})})
    scenes.sort(key=lambda s: s["start"])
    if not scenes:
        scenes = [{"start": 0, "title": "", "mood": "", "direction": ""}]
    scenes[0]["start"] = 0  # the first scene always opens the part
    proposal = reply.get("work") if isinstance(reply.get("work"), dict) else {}
    raw_telling = reply.get("telling") if isinstance(reply.get("telling"), dict) else {"mode": reply.get("telling")}
    telling = raw_telling.get("mode") if raw_telling.get("mode") in TELLINGS else ""
    return {
        "title": _clip(reply.get("title"), 120), "summary": _clip(reply.get("summary"), 700), "arc": _clip(reply.get("arc"), 400),
        "telling": telling, "telling_why": _clip(raw_telling.get("why"), 240) if telling else "",
        "work": {key: _clip(proposal.get(key), 400) for key in ("premise", "style", "narration")},
        "characters": characters, "updates": updates, "scenes": scenes,
    }


def normalise_lines(reply: dict, atoms: list[dict], resolve) -> dict[int, dict]:
    """``{atom index: annotation}``. ``resolve(name)`` maps a speaker string to a cast id (or ``None``)."""
    by_index = {atom["index"]: atom for atom in atoms}
    out: dict[int, dict] = {}
    for raw in reply.get("lines") or []:
        if not isinstance(raw, dict):
            continue
        try:
            index = int(raw.get("i"))
        except (TypeError, ValueError):
            continue
        atom = by_index.get(index)
        if atom is None or index in out:
            continue
        role = raw.get("r") if raw.get("r") in {"speech", "thought", "narration", "tag", "heading", "stage"} else None
        if atom["kind"] == "heading":
            role = "heading"
        elif atom["kind"] == "direction":
            role = "stage"
        elif role is None or role == "heading":
            role = "speech" if atom["kind"] in {"quote", "line"} else "narration"
        speaker = resolve(str(raw.get("s") or "")) if role in {"speech", "thought"} else None
        if role == "thought" and speaker in {None, st.NARRATOR_ID}:
            role = "narration" if atom["kind"] == "prose" else "speech"  # a thought nobody thinks is not one
        try:
            intensity = min(5, max(1, int(raw.get("n", 1))))
        except (TypeError, ValueError):
            intensity = 1
        try:
            confidence = min(1.0, max(0.0, float(raw.get("c", 1.0))))
        except (TypeError, ValueError):
            confidence = 1.0
        annotation = {"role": role, "speaker": speaker, "emotion": _clip(raw.get("e"), 40).lower(), "intensity": intensity,
                      "instruct": _clip(raw.get("d"), INSTRUCT_MAX), "confidence": confidence if speaker else 1.0,
                      "alt": resolve(str(raw.get("alt") or "")) if raw.get("alt") else None}
        if role in {"speech", "thought"} and speaker is None:
            annotation["confidence"] = 0.0
        if raw.get("x") in EVENTS and role == "speech":
            annotation["event"] = raw["x"]
        if raw.get("t") in ENTRIES and role == "speech":
            annotation["entry"] = raw["t"]
        if raw.get("p") in TEMPOS and role == "speech":
            annotation["tempo"] = raw["p"]
        say = _clip(raw.get("say"), 600)
        if say and close_reading(atom["text"], say):
            annotation["say"] = say
        out[index] = annotation
    return out


def understand(assistant, work: dict, part: dict, atoms: list[dict], *, author_note: str = "", progress=lambda message: None) -> dict:
    """Understand a part: summary, arc, new characters, memory updates, scenes.

    A short part is understood and directed in one call; the reply is kept under ``_reply`` so ``direct`` does not
    ask again. A longer part only gets its understanding here - short to write, so the cast is known early and the
    voices can be cast while the lines are being directed.
    """
    source = part["text"]
    if len(atoms) <= SINGLE_CALL_ATOMS:
        progress("Reading the text and directing every line")
        reply = assistant.json("understand", interpret_instructions(True, True), interpret_prompt(work, part, atoms, author_note=author_note), ("lines",))
        return {**normalise_understanding(reply, work, source), "_reply": reply}
    progress("Reading the whole part")
    reply = assistant.json("understand", interpret_instructions(False, True), _digest_prompt(work, part, atoms, author_note), ("summary",))
    return normalise_understanding(reply, work, source)


def direct(assistant, work: dict, part: dict, atoms: list[dict], understanding: dict, *, author_note: str = "", progress=lambda message: None) -> dict[int, dict]:
    """Direct every atom: speaker, role, delivery. Long parts are directed in parallel windows."""
    if understanding.get("_reply") is not None:
        replies = [understanding["_reply"]]
    else:
        windows = [(a, min(a + WINDOW_ATOMS, len(atoms))) for a in range(0, len(atoms), WINDOW_ATOMS)]
        progress(f"Directing {len(atoms)} passages")

        def one(window: tuple[int, int]) -> dict:
            return assistant.json("direct", interpret_instructions(True, False),
                                  interpret_prompt(work, part, atoms, window[0], window[1], understanding, author_note), ("lines",))

        with concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL_CALLS) as pool:
            replies = list(pool.map(one, windows))
    proposals = understanding.get("characters", [])

    def resolve(value: str) -> str | None:
        value = value.strip()
        if not value:
            return None
        if value.lower() in {"narrator", "narration", "erzähler", "erzaehler"}:
            return st.NARRATOR_ID
        existing = st.character(work, value) or match_character(work.get("characters", []), value)
        if existing is not None:
            return existing["id"]
        proposed = match_character(proposals, value)
        return f"new:{proposed['name'] if proposed else value[:80]}"  # a speaker named only in the lines is still a character

    annotations: dict[int, dict] = {}
    for reply in replies:
        annotations.update(normalise_lines(reply, atoms, resolve))
    return annotations


# ── interrupted lines, performed in full flow (ADR-0015) ─────────────────

RUNON_INSTRUCTIONS = """You help record an audio play. Some lines are cut off by the next speaker. A voice that is told to "break off"
sounds as if it had planned to stop; a real person is interrupted in full flow. So each such line is recorded a little
longer than written, and the recording is cut where the other voice comes in. Your words are never part of the play:
they only let the voice keep going.

For every line listed, write what this character would have said next if nobody had cut in:
- 5 to 9 words that continue the sentence grammatically from its last written word, in the language and register of
  the line and in this character's manner. The written words stay exactly as they are; do not repeat them.
- Plain speech only: no stage directions, no quotation marks, no dash, no ellipsis. End without punctuation.
- Nothing remarkable: no new fact, no name that has not been spoken, no joke, no turn of the plot. The most ordinary
  way the sentence could have gone on is the right one.
- Start with a word that flows on from the last written word without a pause (not a new sentence).

Return a JSON object: {"lines": [{"id": the line's id, "more": "the continuation"}]}"""

RUNON_WORDS = (3, 12)


def continuation_prompt(work: dict, part: dict, segment_ids: list[str]) -> str:
    """The interrupted lines with the lines around them (the line before, the line that cuts in)."""
    spoken = [s for s in part.get("segments", []) if st.is_spoken(s, work)]
    names = {c["id"]: c.get("name") for c in work.get("characters", [])}
    blocks = [f"WORK: {work.get('title')} (language {work.get('language')})"]
    for index, seg in enumerate(spoken):
        if seg["id"] not in segment_ids:
            continue
        lines = [f"LINE {seg['id']}:"]
        for other in spoken[max(0, index - 2): index]:
            lines.append(f"  before | {names.get(other.get('speaker')) or other.get('speaker') or '-'}: {other['text']}")
        lines.append(f"  CUT OFF | {names.get(seg.get('speaker')) or seg.get('speaker') or '-'}: {seg['text']}")
        if index + 1 < len(spoken):
            other = spoken[index + 1]
            lines.append(f"  cuts in | {names.get(other.get('speaker')) or other.get('speaker') or '-'}: {other['text']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def normalise_continuations(reply: dict, segment_ids: list[str]) -> dict[str, str]:
    """``{segment id: continuation}``: plain words only, bounded; anything else is dropped (the line is then
    performed as broken off, as before)."""
    out: dict[str, str] = {}
    for raw in reply.get("lines") or []:
        if not isinstance(raw, dict) or raw.get("id") not in segment_ids or raw["id"] in out:
            continue
        more = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(raw.get("more") or ""))
        more = re.sub(r"[\"“”„«»*_—–…]+", " ", more)
        more = re.sub(r"\s+", " ", more).strip(" -,.;:!?")
        words = more.split()
        if RUNON_WORDS[0] <= len(words) <= RUNON_WORDS[1] and all(any(ch.isalpha() for ch in word) for word in words):
            out[raw["id"]] = more + "."
    return out


def continuations(assistant, work: dict, part: dict, segment_ids: list[str]) -> dict[str, str]:
    """What each interrupted line would have gone on to say (never heard as a sentence; see ``mix.RUNON_MAX_S``)."""
    if not segment_ids:
        return {}
    reply = assistant.json("quick", RUNON_INSTRUCTIONS, continuation_prompt(work, part, segment_ids), ("lines",))
    return normalise_continuations(reply, segment_ids)


_ARTICLES = {"the", "a", "an", "der", "die", "das", "den", "dem", "des", "ein", "eine"}
# A form of address is not part of a name, but it says who is meant: Mrs. Dursley is not Mr. Dursley (a production
# lost a character to exactly this when the forms of address were dropped like articles).
_ADDRESS = {
    **dict.fromkeys(("mr", "mister", "herr", "sir", "lord", "monsieur", "signor", "senor", "don", "master"), "m"),
    **dict.fromkeys(("mrs", "missus", "frau", "lady", "madame", "mme", "signora", "senora", "dame", "dona"), "f"),
    **dict.fromkeys(("miss", "ms", "fraeulein", "frl", "mademoiselle", "mlle", "signorina"), "f-young"),
}


def _name_tokens(value: str) -> tuple[tuple[str, ...], str]:
    """The words of a name without articles and forms of address, and the kind of address it carried (or "")."""
    words = [t for t in st.slug(value, "").split("-") if t and t not in _ARTICLES]
    address = next((_ADDRESS[t] for t in words if t in _ADDRESS), "")
    return tuple(t for t in words if t not in _ADDRESS), address


_NO_ACCENT = re.compile(
    r"^(?:none|-|n/?a|neutral|standard|unmarked|plain|hochdeutsch|standarddeutsch"
    r"|(?:native )?(?:standard|neutral|unmarked|general|plain|clear) (?:german|english|deutsch|accent)(?: accent| pronunciation)?"
    r"|native (?:german|english|deutsch)(?: speaker)?)\.?$", re.IGNORECASE)


def real_accent(value: Any) -> str:
    """An accent worth reminding a voice of, or "": "Native standard German" or "no strong regional markers" is the
    absence of an accent (an assistant fills the field anyway), not one to keep."""
    text = _clip(value, 80)
    if not text or _NO_ACCENT.match(text) or re.search(r"no (?:strong |particular |notable |regional )*(?:accent|regional markers|dialect)", text, re.IGNORECASE):
        return ""
    # the same in other words and other languages: "Unmarkiertes Standarddeutsch", "Hochdeutsch", "ohne Akzent",
    # "neutral", "unmarked" - a standard is the absence of an accent, whatever else the phrase says about register
    if re.search(r"standard|hochdeutsch|unmarkiert|unmarked|neutral|ohne (?:erkennbaren |besonderen |regionalen )*(?:akzent|dialekt)|kein(?:en)? (?:akzent|dialekt)",
                 text, re.IGNORECASE):
        return ""
    return text


def match_character(characters: list[dict], name: str, *, strict: bool = False) -> dict | None:
    """A character by id, name or alias; then without articles ("the Hatter"); then by a unique word overlap
    ("Mad Hatter" for "Hatter"). A form of address must agree: "Mrs. Dursley" never matches "Mr. Dursley", and "Miss
    Price" never "Mrs. Price". ``strict``: no word overlap - for a person the author or the director says is new ("the
    second collector" is not "the collector"). ``None`` when nothing or more than one entry fits."""
    wanted, address = _name_tokens(name)
    if not wanted:
        return None
    names = []
    for c in characters:
        forms = [_name_tokens(n) for n in (c.get("id", "").replace("_", " "), c.get("name", ""), *c.get("aliases", []))]
        addresses = {a for _f, a in forms if a}
        if address and addresses and address not in addresses:
            continue  # another person of the same family
        if address and not addresses and c.get("gender") in {"m", "f"} and c["gender"] != address[0]:
            continue  # "Mrs. Dursley" is not the man who was entered only as "Dursley"
        names.append((c, [f for f, _a in forms]))
    for candidate, forms in names:
        if wanted in forms:
            return candidate
    if strict:
        return None
    loose = [candidate for candidate, forms in names if any(form and (set(form) <= set(wanted) or set(wanted) <= set(form)) for form in forms)]
    return loose[0] if len(loose) == 1 else None


def _digest_prompt(work: dict, part: dict, atoms: list[dict], author_note: str) -> str:
    """The whole part for the understanding pass; a very long part is thinned to its beginnings of paragraphs."""
    block = atoms_block(atoms)
    if len(block) > 80_000:
        kept, budget = [], 80_000
        for atom in atoms:
            piece = f"[{atom['index']}] {atom['text'][:160]}"
            budget -= len(piece)
            if budget < 0:
                break
            kept.append(piece)
        block = "\n".join(kept)
    note = f"\n\nTHE AUTHOR'S NOTE FOR THIS PART: {author_note.strip()}" if author_note.strip() else ""
    return f"{work_context(work, part)}{note}\n\nPART: {part.get('title') or ''}\nTEXT IN ATOMS:\n{block}"


# ── casting ──────────────────────────────────────────────────────────────

CAST_INSTRUCTIONS = """You cast voices for an audio production. For every character that needs a voice, either choose one of the
saved voices or ask for a new voice to be designed.

Rules:
- A saved voice must fit the character's gender, age and temperament and must speak the production's language natively.
  Judge by the voice's name and description; if nothing fits well, design a new voice - a wrong voice is worse than a new one.
- Every character gets a different voice. Never give two characters the same saved voice, and never reuse a voice that is
  marked as already cast.
- Voices named after a real person or a known fictional character are cast only for that person or character, or when
  the author asked for them. Never use them as a generic voice. When the author names a saved voice for a character
  (in their wishes or their notes), use exactly that voice.
- A design brief is 40-90 English words: who speaks (gender, age in words and a number, native language or accent),
  then pitch, timbre and texture in concrete physical words, then typical pace, rhythm and energy, then personality.
  Describe a voice, not a plot. Make the voices of one ensemble clearly distinct from each other in pitch, texture and pace.
  Do not ask for an imitation of a real person. A character listed with an accent gets exactly that accent in the brief: the
  audition becomes the voice's reference, and its accent is what the voice keeps.
- How much a voice moves is part of the voice and cannot be added later by direction. Describe the expressive range:
  a storyteller of a lively tale, a child, an excitable or warm character gets a mobile pitch range and lively, varied
  energy. "Narrow pitch range", "level pitch", "steady volume", "contained energy" belong only to characters who are flat
  by nature (range below 0.6). Quiet, dry or reserved people still have a living voice: describe their restraint as
  timing and warmth, not as a flat pitch.
- The narrator's voice follows the STAGING VISION when there is one (its narrator persona: age, temperament, warmth). Otherwise it fits the work's telling: an engaging, animated storyteller with a warm, mobile voice for a lively
  telling; a clear, attentive voice for a natural one; a calm, soft voice only for a calm telling.
- An audition is what the new voice says when it is created, in the production's language: 250-320 characters of
  natural, characterful speech in the character's typical register (not their most extreme moment), written for the ear,
  no stage directions, numbers written out. It becomes the voice's reference recording and the voice keeps its melody, so
  give it natural life: a narrator tells a few sentences of a story with a small turn in them (a moment of suspense, a
  smile); a character says something they care about. Never a flat list of facts.

Return a JSON object:
{"cast": [{"character": character id,
           "use": number of the saved voice, or null,
           "alternatives": [numbers of up to two other saved voices that would also fit],
           "design": {"brief": "...", "audition": "..."} or null,
           "why": "one short sentence"}]}
Give exactly one entry per character that needs a voice; each entry has either "use" or "design"."""


def cast_prompt(work: dict, wanted: list[dict], voices: list[dict], taken: set[str], author_note: str = "", ensemble: set[str] | None = None) -> str:
    lines = [work_context(work), ""]
    if author_note.strip():
        lines.append(f"THE AUTHOR'S CASTING WISHES: {author_note.strip()}\n")
    if ensemble:
        lines.append("THIS IS A COLLECTION OF INDEPENDENT TALES with a recurring ensemble: a voice marked ENSEMBLE may be given to a "
                     "character of this tale when it fits well (listeners enjoy a company of storytellers); design a new voice only "
                     "when no ensemble voice fits.\n")
    lines.append("CHARACTERS THAT NEED A VOICE (id | name | role | gender | age | who | how they speak | voice idea | expressive range | accent):")
    for c in wanted:
        lines.append(f"- {c['id']} | {c.get('name')} | {c.get('role')} | {c.get('gender') or '?'} | {c.get('age') or '?'} | "
                     f"{c.get('description') or '-'} | {c.get('delivery') or '-'} | {c.get('voice_brief') or '-'} | {float(c.get('range') or 1.0):.1f} | "
                     f"{c.get('accent') or '-'}")
        if c.get("arc"):
            lines.append("    across the book: " + " / ".join(a.get("note", "") for a in c["arc"][:4]))
    lines.append("")
    lines.append(f"SAVED VOICES (number | name | language | kind | description). Production language: {work.get('language')}.")
    for number, voice in enumerate(voices, start=1):
        mark = " | ALREADY CAST" if voice["id"] in taken else (" | ENSEMBLE: plays in another tale of this collection" if voice["id"] in (ensemble or set()) else "")
        lines.append(f"{number} | {voice.get('name')} | {voice.get('language')} | {voice.get('kind')} | {voice.get('description') or '-'}{mark}")
    if not voices:
        lines.append("(none)")
    return "\n".join(lines)


def normalise_cast(reply: dict, wanted: list[dict], voices: list[dict], taken: set[str]) -> dict[str, dict]:
    ids = {c["id"] for c in wanted}
    used = set(taken)
    out: dict[str, dict] = {}
    for raw in reply.get("cast") or []:
        if not isinstance(raw, dict) or raw.get("character") not in ids or raw["character"] in out:
            continue

        def voice_at(number: Any) -> dict | None:
            try:
                index = int(number) - 1
            except (TypeError, ValueError):
                return None
            return voices[index] if 0 <= index < len(voices) else None

        chosen = voice_at(raw.get("use"))
        design = raw.get("design") if isinstance(raw.get("design"), dict) else None
        entry: dict = {"why": _clip(raw.get("why"), 240), "alternatives": []}
        if chosen is not None and chosen["id"] not in used:
            entry["profile_id"] = chosen["id"]
            used.add(chosen["id"])
        elif design and _clip(design.get("brief"), 1200):
            entry["design"] = {"brief": _clip(design.get("brief"), 1200), "audition": _clip(design.get("audition"), 420)}
        else:
            continue
        for number in raw.get("alternatives") or []:
            alternative = voice_at(number)
            if alternative is not None and alternative["id"] != entry.get("profile_id") and alternative["id"] not in entry["alternatives"]:
                entry["alternatives"].append(alternative["id"])
        out[raw["character"]] = entry
    return out


def default_audition(character: dict, language: str) -> str:
    """An audition line when the assistant gave none (neutral, about 20 s)."""
    if language == "de":
        return ("Weißt du, ich habe lange darüber nachgedacht, wie ich das am besten erzähle. Am Ende ist es ganz einfach: "
                "Man fängt vorne an, lässt nichts Wichtiges aus und hört auf, wenn alles gesagt ist. Also, hör gut zu, "
                "denn ich sage das nur ein einziges Mal, und danach reden wir nie wieder davon.")
    return ("You know, I have thought for a long time about the best way to tell this. In the end it is simple: you start at the "
            "beginning, you leave out nothing that matters, and you stop when everything has been said. So listen closely, "
            "because I will only say this once, and after that we never speak of it again.")


def fallback_brief(character: dict, language: str) -> str:
    """A design brief from a character's own notes when no assistant is connected."""
    gender = {"f": "A woman", "m": "A man", "n": "A person"}.get(character.get("gender") or "", "A person")
    native = {"de": "native German speaker", "en": "native English speaker"}.get(language, f"native speaker of {language}")
    parts = [f"{gender}, {character.get('age') or 'adult'}, {native}."]
    if character.get("voice_brief"):
        parts.append(character["voice_brief"])
    elif character.get("delivery"):
        parts.append(character["delivery"])
    else:
        parts.append("Clear, natural voice with a medium pitch, relaxed pace and warm, conversational energy.")
    return " ".join(parts)[:1200]


# ── writing ──────────────────────────────────────────────────────────────

WRITE_INSTRUCTIONS = """You are a writer for audio. You develop a story, a chapter, a podcast episode or an audio play from the author's
premise, in the context of their work, to be performed by synthetic voices.

Write for the ear:
- Emotion and attitude live in the words and the punctuation. Short sentences for tension, an ellipsis for hesitation,
  a dash for an interruption. Lines should already sound the way they are meant.
- Every speaker has a recognisable way of talking. Keep established characters in character and in continuity with the
  earlier parts; do not contradict what is known.
- No sound effects or music cues the production depends on, no laughter or sighs written as words ("haha", "*sighs*"):
  the voices cannot perform them reliably. A reaction is a line of speech. A whisper, a laugh or crying can be asked
  for where the scene truly turns on it, as a parenthetical after the name - MIRA (whispering): ... / BEN (laughing): ...
  / ANNA (crying): ... - at most two or three times in a piece.
- Numbers, dates and abbreviations written out as they are spoken.
- Aim for the requested length. Spoken audio runs at roughly 150 words per minute.
- Introduce a new character only when the premise asks for one or the piece needs one, and give them a clear name.

Format of "text":
- For a podcast, a conversation or an audio play: one line per speech as NAME: words. Use the exact names of the cast.
  A stage direction that helps the director (who a line is aimed at, a change of mood) goes on its own line in
  parentheses. A new scene starts with a line "# Scene title". No narrator unless the format has one.
- For a story or a book chapter: prose in paragraphs separated by blank lines, dialogue in double quotation marks with
  natural attributions.

Return a JSON object:
{"title": "a title for this part", "kind": "podcast" | "drama" | "story" | "book",
 "text": "the complete piece in the format above",
 "notes": "one or two sentences to the author: what you decided and anything they may want to change"}"""


def write_prompt(work: dict | None, premise: str, *, kind: str = "", minutes: float = 3.0, language: str = "en",
                 existing: str = "", note: str = "", revising: bool = False) -> str:
    blocks = []
    if work is not None:
        blocks.append(work_context(work))
    blocks.append(f"WHAT TO WRITE: {kind or 'decide from the premise'}; language: {language}; target length: about {minutes:g} minutes "
                  f"({int(minutes * 150)} words).")
    blocks.append(f"THE AUTHOR'S PREMISE:\n{premise.strip()}")
    if revising and existing.strip():
        blocks.append(f"THE CURRENT DRAFT (revise it according to the note, keep what works):\n{existing.strip()}")
    if note.strip():
        blocks.append(f"THE AUTHOR'S NOTE{' ON THE DRAFT' if revising else ''}: {note.strip()}")
    return "\n\n".join(blocks)


def normalise_written(reply: dict) -> dict:
    body = str(reply.get("text") or "").strip()
    if len(body) < 40:
        raise ValueError("the assistant returned no text")
    kind = reply.get("kind") if reply.get("kind") in st.WORK_KINDS else ""
    return {"title": _clip(reply.get("title"), 120), "kind": kind, "text": tx.normalise(body), "notes": _clip(reply.get("notes"), 400)}


# ── revise ───────────────────────────────────────────────────────────────

REVISE_INSTRUCTIONS = """You are the voice director of an audio production that already exists as recorded takes. The author gives you a
note about a passage. Turn it into the smallest set of changes that fully serves the note.

""" + SPEECH_MODEL_NOTES + "\n" + INTENSITY + """

What you can change:
- "speaker": who speaks a line (a cast id, or "new:<name>" for a character you add in "new_characters") - when the author says the
  attribution is wrong. When the note is about a character (someone missing, two people mixed up), go through ALL listed lines and
  change every line that belongs to them, not only the selected ones.
- "role": "speech" (said aloud by a character) | "thought" (a character thinks it; give "speaker") | "narration" (the narrator's,
  also a word the narrator only quotes) | "tag" (narration that only attributes: "said she") - when the author says a line is not
  dialogue, is a thought, or belongs to the narrator.
- "speak": true - the line is heard although it is muted or a rule of the work skips it (an exception: "read this attribution
  anyway"); false - the line is not heard.
- "thought_voice": "character" | "narrator" - who voices this thought (the work decides when nobody chose).
- "new_characters" (top level): [{"name", "gender": "f"|"m"|"n", "age", "description", "delivery", "voice_brief", "accent"}] - people
  the interpretation missed. Ground them in the text. Do not add someone who is already in the cast under another name.
- "direction": {"emotion": "...", "intensity": 1-5, "instruct": "..."} - how a line is delivered. Write "instruct" the way
  the speech model can use it: the emotion or attitude first, then the overall prosody (pace, loudness, pitch,
  energy), at most about 18 words - "Disappointed and a little hurt, quiet and slow, sinking at the end." No
  word-by-word acting notes. An empty "instruct" returns the line to the voice's natural, undirected delivery.
  Add "event": "whisper" | "laugh" | "cry" inside a direction when the author wants the line really whispered,
  laughed or cried ("event": "none" removes one); the direction then describes the rest of the delivery.
- "beats": split one line into consecutive beats, each with its own direction, when the delivery has to develop inside
  the line (anger that collapses into tears, a calm start before a shout). Give each beat's "start": the first words of
  the beat copied exactly from the line; the first beat starts at the line's first word. Two or three beats at most.
- "retake": true - record the line again without changing anything (the author just wants another take). Never for a
  change of a character (accent, voice): the studio re-records exactly the lines such a change affects.
- "gap_ms": the silence before a line in milliseconds (100-3000), for timing notes. An ordinary turn in a conversation
  is 350-550, a quick one 150-300, a moment that should stand 700-1200.
- "entry": how a line comes in after the line before - "latch" (no pause), "overlap" (over the other's last words, who
  finishes), "interrupt" (cuts the other off: they stop), "together" (both at once), "beat" (a held moment of silence
  before the line), "normal" (back to an ordinary turn, timed by the mix).
- "tempo": "relaxed" | "natural" | "brisk" | "heated" on the first line of a stretch - from this line on (until the next
  such mark or the end of the scene) people answer each other at this tempo; "scene" removes the mark. For notes like
  "this whole exchange is too hasty" or "from here on they should fall over each other": one mark, not a pause per line.
  Add "entry_ms" (50-2500) for how far a line reaches into the one before (for "latch" and "beat": how long the pause
  is). For "interrupt" the interrupted line usually
  needs a direction that it breaks off (e.g. "...then breaks off abruptly mid-sentence, no falling cadence"), and if
  the author wants it cut off earlier than the text does, give it a "say" that stops where it is cut off.
- "telling": "calm" | "natural" | "lively" | "performed" when the note is about how the whole part is narrated
  ("tell it more lively"); the narration lines that need it then get directions in "changes".
- "say": a reading form when a word is mispronounced (same words, respelled for the ear).
- "text": new wording - ONLY if the passage is marked "text may be edited" and the author asks for different words.
- "scene": {"mood": "...", "direction": "..."} when the note is about the whole scene.
- "characters": [{"id": cast id, "delivery": "...", "description": "...", "accent": "...", "voice": {...}}] when the note is
  about how a character is in general, not only here. "accent": the accent or dialect the character always speaks with
  ("British English, Received Pronunciation"; "" removes it). "voice": {"use": "the exact name of a SAVED VOICE"} to give the
  character another existing voice, or {"design": "how the new voice should sound, in English"} when the author dislikes the voice
  and wants another one designed.
- "rule": one sentence for the work's STANDING RULES when the note is meant generally ("always", "throughout the book", "also in
  the other chapters", the same mistake again) - phrased so that it guides the interpretation of every chapter.

Rules:
- Change every line the note is about, and only neighbouring lines whose delivery would no longer fit (a reaction that
  must follow a new outburst, a build-up that now needs to start earlier). Say in "understanding" which lines you
  touched for continuity - name them by speaker or by their words, never by id. Lines you do not list stay exactly as they are - their takes are kept.
- A note about one sentence changes one line. A note about a scene changes the scene's lines that need it.
- When the author asks for a development across several lines, shape an arc: adjust intensity step by step.
- Do not change wording unless allowed and asked. Do not invent facts.
- If the note is ambiguous in a way that matters (it could mean two different things), return a "question" instead
  of guessing; otherwise act.

Return a JSON object:
{"understanding": "one or two sentences: what you understood and what you will change",
 "changes": [{"id": line id, ...only the fields that change...}],
 "scene": {...} (optional), "characters": [...] (optional), "new_characters": [...] (optional), "rule": "..." (optional),
 "telling": "..." (optional), "question": "..." (optional)}"""


def revise_prompt(work: dict, part: dict, note: str, selected: list[str], scope: str, heard: dict | None = None,
                  voices: list[str] | None = None) -> str:
    """``heard``: ``{segment id: {"asked_ms", "heard_ms"}}`` from the latest mix (``words.heard_timing``): what the
    recording actually does, so a timing note ("this reaction comes too late") is answered with a number."""
    segments = part["segments"]
    order = {s["id"]: k for k, s in enumerate(segments)}
    picked = sorted(order[i] for i in selected if i in order)
    if scope == "part" or not picked:
        first, last = 0, len(segments) - 1
    else:
        first, last = picked[0], picked[-1]
        if scope == "scene":
            scene = segments[first].get("scene")
            while first > 0 and segments[first - 1].get("scene") == scene:
                first -= 1
            while last < len(segments) - 1 and segments[last + 1].get("scene") == scene:
                last += 1
    window_first, window_last = max(0, first - 4), min(len(segments) - 1, last + 4)
    scenes = {s["id"]: s for s in part.get("scenes", [])}
    lines = [work_context(work, part), "", f"PART: {part.get('title')}. {part.get('summary', '')}"]
    scene_ids = []
    for k in range(window_first, window_last + 1):
        if segments[k].get("scene") not in scene_ids:
            scene_ids.append(segments[k].get("scene"))
    for scene_id in scene_ids:
        scene = scenes.get(scene_id)
        if scene:
            lines.append(f"SCENE {scene_id}: {scene.get('title', '')} | mood: {scene.get('mood', '')} | staging: {scene.get('direction', '')}")
    editable = "text may be edited" if not part.get("text_locked") else "the wording is the author's and must not change"
    lines.append(f"\nPASSAGE ({editable}). Lines marked > are the ones the author selected; the others are context you may also change if continuity needs it.")
    if part.get("telling") in TELLINGS:
        lines.append(f"TELLING OF THE PART: {part['telling']}")
    silent = {"muted": "NOT HEARD (muted)", "tag-rule": "NOT HEARD (the work skips attributions)", "stage": "NOT HEARD (stage direction)"}
    lines.append("id | speaker | role | current direction (emotion, intensity) | comes in | text")
    for k in range(window_first, window_last + 1):
        seg = segments[k]
        direction = seg.get("direction") or {}
        mark = ">" if (first <= k <= last) else " "
        current = f"{direction.get('instruct') or 'undirected'} ({direction.get('emotion') or 'neutral'}, {direction.get('intensity') or 1})"
        entry = (seg.get("entry") or "normal") + (f", tempo from here: {seg['tempo']}" if seg.get("tempo") in TEMPOS else "")
        measured = (heard or {}).get(seg["id"])
        if measured and measured.get("heard_ms") is not None:
            entry += f", heard {measured['heard_ms']} ms after the line before" + (
                f" (pause asked: {measured['asked_ms']} ms)" if measured.get("asked_ms") is not None else "")
        role = seg.get("role") or "-"
        if role == "thought":
            role += f" (voiced by the {seg.get('thought_voice') or (work.get('settings') or {}).get('thoughts') or 'character'})"
        why = silent.get(st.silence(seg, work), "")
        role += f", {why}" if why else (", heard as an exception to the rule" if seg.get("speak") and seg.get("role") == "tag" else "")
        lines.append(f"{mark} {seg['id']} | {seg.get('speaker') or '-'} | {role} | {current} | {entry} | {seg['text']}")
    if heard:
        lines.append("\"heard\" is measured in the current mix: the silence between the last sound of the line before and the first sound "
                     "of this line (negative: it starts while the other still speaks). For a timing note, change \"entry\"/\"entry_ms\", "
                     "\"gap_ms\" or - for a whole stretch - \"tempo\" by the difference you want to hear.")
    if voices:
        lines.append("\nSAVED VOICES (exact names, for \"voice\": {\"use\": ...}): " + "; ".join(voices[:60]))
    lines.append(f"\nTHE AUTHOR'S NOTE: {note.strip()}")
    return "\n".join(lines)


def normalise_revision(reply: dict, work: dict, part: dict) -> dict:
    """Validated plan: unknown ids dropped, fields bounded, text edits only where the part allows them."""
    cast = {c["id"] for c in st.visible_cast(work, part)}
    by_id = {s["id"]: s for s in part["segments"]}
    new_characters = []
    for raw in reply.get("new_characters") or []:
        name = _clip(raw.get("name"), 80) if isinstance(raw, dict) else ""
        if not name or match_character(st.visible_cast(work, part), name, strict=True) is not None or any(st.slug(n["name"]) == st.slug(name) for n in new_characters):
            continue
        new_characters.append({"name": name, "role": "character", "gender": raw.get("gender") if raw.get("gender") in {"f", "m", "n"} else "",
                               "age": _clip(raw.get("age"), 30), "description": _clip(raw.get("description"), 400),
                               "delivery": _clip(raw.get("delivery"), 240), "voice_brief": _clip(raw.get("voice_brief"), 900),
                               "accent": real_accent(raw.get("accent"))})
    changes = []
    for raw in reply.get("changes") or []:
        if not isinstance(raw, dict) or raw.get("id") not in by_id:
            continue
        seg = by_id[raw["id"]]
        change: dict = {"id": raw["id"]}
        speaker = str(raw.get("speaker") or "")
        if speaker and speaker not in cast and not speaker.startswith("new:") and match_character(new_characters, speaker) is not None:
            speaker = f"new:{speaker}"
        if speaker.startswith("new:"):
            found = match_character(new_characters, speaker[4:])
            if found is not None:
                change["speaker"] = f"new:{found['name']}"
        elif speaker in cast and speaker != seg.get("speaker"):
            change["speaker"] = speaker
        if raw.get("role") in {"speech", "thought", "narration", "tag"} and (raw["role"] != seg.get("role") or "speaker" in change):
            change["role"] = raw["role"]
        if isinstance(raw.get("speak"), bool):
            heard_now = not seg.get("silent") and st.silence(seg, work) == ""
            if raw["speak"] != heard_now or (raw["speak"] and seg.get("role") == "tag"):
                change["speak"] = raw["speak"]
        if raw.get("thought_voice") in {"character", "narrator"} and raw["thought_voice"] != seg.get("thought_voice"):
            change["thought_voice"] = raw["thought_voice"]
        direction = _direction(raw.get("direction"))
        if direction is not None:
            change["direction"] = direction
        beats = []
        for beat in raw.get("beats") or []:
            if isinstance(beat, dict) and _direction(beat.get("direction")) is not None:
                beats.append({"start": _clip(beat.get("start"), 80), "direction": _direction(beat.get("direction"))})
        if len(beats) >= 2 and split_points(seg["text"], [b["start"] for b in beats]) is not None:
            change["beats"] = beats[:4]
            change.pop("direction", None)
        if raw.get("retake"):
            change["retake"] = True
        if raw.get("entry") in (*ENTRIES, "normal"):
            change["entry"] = None if raw["entry"] == "normal" else raw["entry"]
            try:
                change["entry_ms"] = min(2500, max(0, int(raw["entry_ms"]))) if raw.get("entry_ms") is not None else None
            except (TypeError, ValueError):
                change["entry_ms"] = None
        if raw.get("gap_ms") is not None:
            try:
                change["gap_ms"] = min(4000, max(0, int(raw["gap_ms"])))
            except (TypeError, ValueError):
                pass
        if raw.get("tempo") in (*TEMPOS, "scene") and seg.get("role") == "speech":
            change["tempo"] = None if raw["tempo"] == "scene" else raw["tempo"]
        say = _clip(raw.get("say"), 600)
        if say and close_reading(seg["text"], say):
            change["say"] = say
        new_text = str(raw.get("text") or "").strip()
        if new_text and not part.get("text_locked") and new_text != seg["text"]:
            change["text"] = new_text[:1200]
        if len(change) > 1:
            changes.append(change)
    scene = reply.get("scene") if isinstance(reply.get("scene"), dict) else None
    characters = []
    for raw in reply.get("characters") or []:
        if isinstance(raw, dict) and raw.get("id") in cast:
            entry = {"id": raw["id"]}
            for key, limit in (("delivery", 240), ("description", 400)):
                if _clip(raw.get(key), limit):
                    entry[key] = _clip(raw.get(key), limit)
            if isinstance(raw.get("accent"), str):
                entry["accent"] = _clip(raw["accent"], 80)
            voice = raw.get("voice") if isinstance(raw.get("voice"), dict) else {}
            if _clip(voice.get("use"), 120):
                entry["voice"] = {"use": _clip(voice["use"], 120)}
            elif _clip(voice.get("design"), 600):
                entry["voice"] = {"design": _clip(voice["design"], 600)}
            if len(entry) > 1:
                characters.append(entry)
    # a change of a character (an accent, a voice) re-records exactly the lines it affects by itself: a "retake" of
    # their lines on top would record faithful takes again that do not change
    recast = {c["id"] for c in characters if "accent" in c or c.get("voice")}
    changes = [c for c in changes if not (set(c) == {"id", "retake"} and by_id[c["id"]].get("speaker") in recast)]
    return {
        "understanding": _clip(reply.get("understanding"), 500), "changes": changes,
        "scene": {"mood": _clip(scene.get("mood"), 60), "direction": _clip(scene.get("direction"), 300)} if scene else None,
        "characters": characters, "question": _clip(reply.get("question"), 300),
        "new_characters": [n for n in new_characters if any(c.get("speaker") == f"new:{n['name']}" for c in changes)],
        "rule": _clip(reply.get("rule"), 300),
        "telling": reply.get("telling") if reply.get("telling") in TELLINGS else "",
    }


def _direction(raw: Any) -> dict | None:
    if not isinstance(raw, dict):
        return None
    try:
        intensity = min(5, max(1, int(raw.get("intensity", 2))))
    except (TypeError, ValueError):
        intensity = 2
    direction = {"emotion": _clip(raw.get("emotion"), 40).lower(), "intensity": intensity, "instruct": _clip(raw.get("instruct"), INSTRUCT_MAX)}
    if raw.get("event") in EVENTS:
        direction["event"] = raw["event"]
    elif raw.get("event") in {"none", ""} and "event" in raw:
        direction["event"] = None
    return direction


def split_points(text: str, starts: list[str]) -> list[int] | None:
    """Character offsets where beats begin (the first is 0). ``None`` when a beat's first words are not in the line."""
    points = [0]
    cursor = 0
    for start in starts[1:]:
        needle = start.strip().strip("\"'‘’“”")
        if len(needle) < 2:
            return None
        found = text.find(needle, cursor + 1)
        if found < 0:
            found = text.lower().find(needle.lower(), cursor + 1)
        if found <= cursor:
            return None
        while found > 0 and text[found - 1] in "\"'‘“(":  # keep an opening quote mark with its beat
            found -= 1
        points.append(found)
        cursor = found
    return points
