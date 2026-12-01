"""A book as a production: reading the whole book, a representative preview, where each chapter stands (ADR-0018).

Layered understanding: importing a book costs nothing (``books.structure``); *reading* it is one bounded assistant
call per chapter plus one call that brings the chapters together - the people of the book with how they develop,
its places and motifs, the premise and the telling. The line-by-line interpretation of a chapter (``director``)
comes only when that chapter is prepared, and it is given what the reading found for exactly that chapter. A
collection of independent stories is not read as a whole: each story is understood when it is prepared.

Pure functions: prompts, validation of the replies, the choice of a preview passage, the state of a chapter.
"""

from __future__ import annotations

import itertools
import re
from typing import Any

from . import director
from . import store as st
from . import text as tx

READ_LIMIT = 90_000  # characters of one chapter sent in full; a longer one is thinned to the beginnings of its paragraphs

READ_CHAPTER_INSTRUCTIONS = """You prepare the audiobook production of a whole book. You read ONE chapter now; the other chapters are read
separately and everything is brought together afterwards. Note what the production needs to know across the book - facts from
this chapter only, nothing invented.

Return a JSON object:
{"summary": "3-5 sentences: what happens in this chapter",
 "mood": "two or three words for its atmosphere",
 "people": [{"name": "the name the text uses most", "aliases": ["other names, titles or forms of address used for them"],
             "speaks": true if they say or think anything in this chapter, else false,
             "gender": "f" | "m" | "n", "age": "child" | "teen" | "young adult" | "adult" | "middle-aged" | "elderly" | "ageless",
             "who": "who they are, one sentence", "now": "their state of mind and situation in this chapter, one sentence",
             "accent": "an accent or dialect the text gives them, else \\"\\"",
             "evidence": "an exact short quote from this chapter that shows them"}],
 "places": ["the places where the chapter plays, a few words each"],
 "motifs": ["recurring sounds, songs, objects or phrases worth carrying through the book (a bell, a song, a catchphrase)"]}
List every person who speaks, also minor ones (a boy in the street who answers once), and ghosts, animals or things that talk. Two
people with the same family name are two entries (Mr. and Mrs. Cratchit). An alias is only a name used for THIS person; when the text
says someone answers to another person's name, that name is not an alias. A narrator who tells the story is not a person of this list."""

BRING_TOGETHER_INSTRUCTIONS = """You prepare the audiobook production of a whole book. Each chapter was read separately; here are the notes.
Bring them together into what the production keeps for the whole book: who the people are and how each of them develops from chapter
to chapter, so that every chapter can later be directed in the knowledge of the whole story and the voices fit the whole book.

""" + director.SPEECH_MODEL_NOTES + """

Rules:
- One entry per person, even when chapters use different names for them; keep apart people who only share a name.
- "first": the chapter id where they first speak. "chapters": every chapter id where they speak.
- "arc": per chapter where something changes for them, one short sentence a voice director can use (their state, what they want,
  how they sound now) - the development, not the plot. Chapters where nothing changes are left out.
- "voice_brief": 40-80 English words for a voice designer: gender, age in words and a number, native language or accent, pitch
  and how much it moves, timbre and texture, typical pace and energy, personality. A voice that can carry the whole arc (someone who
  turns from bitter to joyful needs a voice that can do both). Describe the voice, not the plot.
- "telling" and "narration": how the book should be told, from its genre and audience (see the telling modes below).
- List EVERY person the notes have speaking, also the minor ones, also ghosts, animals and things that talk. For someone who speaks
  in only one chapter, keep it short: name, aliases, gender, age, description and chapters (no voice_brief, no arc). Leave out
  people who are only mentioned.
- An alias is only a name used for that same person. Two entries of one chapter's notes are two people; never make one the alias of
  the other (a man who "answers to both names" of a firm does not become his late partner).
- Understanding the book is not yet staging it. In "visions", propose two or three clearly different, legitimate ways to stage
  THIS book as an audio production - what the listener should feel, the balance of warmth, humour, suspense and darkness, who tells
  it and how (the narrator as a persona: age, temperament, how present they are), the telling and how much sound. Each must stay
  true to the text: a warm staging does not soften what is uncanny or tragic, a dark one does not lose the humour the text has.
  Name for each what it gains and what it risks. "recommended": the key of the one you would choose for this book and its likely
  audience. When THE AUTHOR'S INTENTION is given, the first vision realises it as well as the text allows, and it is recommended.

Telling modes: calm = """ + director.TELLINGS["calm"] + """ natural = """ + director.TELLINGS["natural"] + """ lively = """ + director.TELLINGS["lively"] + """

Return a JSON object:
{"form": "novel" | "collection", "form_why": "one sentence",
 "premise": "what the book is about, 2-3 sentences", "style": "tone and narrative style, one or two sentences",
 "narration": "who narrates and how the narration should sound", "telling": "calm" | "natural" | "lively" | "performed", "telling_why": "...",
 "people": [{"name": "...", "aliases": [...], "gender": "f" | "m" | "n", "age": "...", "description": "who they are across the book, one or two sentences",
             "delivery": "how they typically speak, one English sentence", "voice_brief": "...", "range": 0.3-1.0, "accent": "... or \\"\\"",
             "first": "chapter id", "chapters": ["chapter ids"], "arc": [{"chapter": "chapter id", "note": "..."}],
             "relations": "the people who matter to them, one sentence"}],
 "places": [{"name": "...", "chapters": ["chapter ids"]}],
 "motifs": [{"name": "...", "what": "one sentence: what recurs and why it matters", "chapters": ["chapter ids"]}],
 "visions": [{"key": "A", "name": "a short title in the language of the book", "idea": "2-3 sentences: the experience and its balance",
              "narrator": "the narrator as a persona, one or two sentences", "telling": "calm" | "natural" | "lively" | "performed",
              "sound": "off" | "subtle" | "atmospheric" | "cinematic", "gains": "...", "risks": "..."}],
 "recommended": "the key of the recommended vision"}
Write "name", "idea", "narrator", "gains" and "risks" in the language of the book."""


def _clip(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def chapter_prompt(work: dict, part: dict, position: int, total: int) -> str:
    text = part.get("text") or ""
    if len(text) > READ_LIMIT:
        paragraphs = [p for p in text.split("\n\n") if p.strip()]
        budget, kept = READ_LIMIT, []
        for paragraph in paragraphs:
            piece = paragraph[:400]
            budget -= len(piece) + 2
            if budget < 0:
                break
            kept.append(piece)
        text = "\n\n".join(kept) + "\n\n[... the chapter is longer; its paragraphs were shortened ...]"
    meta = (work.get("book") or {}).get("meta") or {}
    by = ", ".join(meta.get("creators") or [])
    return (f"BOOK: {work.get('title')}{' by ' + by if by else ''} (language {work.get('language')})\n"
            f"CHAPTER {position} of {total} (id {part['id']}): {part.get('title')}\n\n{text}")


def normalise_chapter(reply: dict, text: str) -> dict:
    people = []
    seen: set[str] = set()
    for raw in reply.get("people") or []:
        if not isinstance(raw, dict) or not _clip(raw.get("name"), 80):
            continue
        key = st.slug(_clip(raw.get("name"), 80))
        if key in seen:
            continue
        seen.add(key)
        evidence = _clip(raw.get("evidence"), 200)
        people.append({
            "name": _clip(raw.get("name"), 80), "aliases": [_clip(a, 60) for a in raw.get("aliases") or [] if _clip(a, 60)][:6],
            "speaks": bool(raw.get("speaks", True)), "gender": raw.get("gender") if raw.get("gender") in {"f", "m", "n"} else "",
            "age": _clip(raw.get("age"), 30), "who": _clip(raw.get("who"), 300), "now": _clip(raw.get("now"), 300),
            "accent": director.real_accent(raw.get("accent")), "evidence": evidence if director._quote_occurs(evidence, text) else "",
        })
    return {"summary": _clip(reply.get("summary"), 900), "mood": _clip(reply.get("mood"), 60), "people": people,
            "places": [_clip(p, 80) for p in reply.get("places") or [] if _clip(p, 80)][:12],
            "motifs": [_clip(m, 120) for m in reply.get("motifs") or [] if _clip(m, 120)][:12]}


def together_prompt(work: dict, digests: list[tuple[dict, dict]]) -> str:
    meta = (work.get("book") or {}).get("meta") or {}
    lines = [f"BOOK: {work.get('title')}" + (f" by {', '.join(meta['creators'])}" if meta.get("creators") else "")
             + f" (language {work.get('language')}; {len(digests)} chapters)"]
    intention = ((work.get("vision") or {}).get("intention") or "").strip()
    if intention:
        lines.append(f"THE AUTHOR'S INTENTION FOR THIS PRODUCTION: {intention}")
    bible = work.get("bible") or {}
    if (bible.get("notes") or "").strip():
        lines.append(f"THE AUTHOR'S NOTES: {bible['notes'].strip()}")
    for part, digest in digests:
        lines.append(f"\nCHAPTER {part['id']}: {part.get('title')}")
        lines.append(f"Summary: {digest.get('summary') or '-'} (mood: {digest.get('mood') or '-'})")
        for person in digest.get("people", []):
            also = f" (also: {', '.join(person['aliases'])})" if person.get("aliases") else ""
            accent = f" | accent: {person['accent']}" if person.get("accent") else ""
            lines.append(f"- {person['name']}{also} | {'speaks' if person.get('speaks') else 'mentioned'} | {person.get('gender') or '?'} | "
                         f"{person.get('age') or '?'} | {person.get('who') or '-'} | now: {person.get('now') or '-'}{accent}")
        if digest.get("places"):
            lines.append("Places: " + "; ".join(digest["places"]))
        if digest.get("motifs"):
            lines.append("Motifs: " + "; ".join(digest["motifs"]))
    return "\n".join(lines)


_DESCRIPTIVE = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "einen", "sein", "seine", "ihr", "ihre", "mein", "meine", "unser", "unsere",
                "the", "a", "an", "his", "her", "my", "our", "their", "this", "that", "dieser", "diese", "jener", "lieber", "liebe", "dear"}


def _as_character(person: dict) -> dict:
    return {"id": st.slug(person["name"], "x").replace("-", "_"), "name": person["name"], "aliases": person.get("aliases") or [], "gender": person.get("gender", "")}


def reconcile(people: list[dict], digests: dict[str, dict], chapter_ids: list[str]) -> list[dict]:
    """Make the people of the book agree with the notes of its chapters, which are more reliable than one long answer
    about all of them (a real reading lost Jacob Marley into Scrooge, who "answered to both names", and gave Scrooge
    one chapter instead of five):

    * an alias goes when a chapter's notes list it as a person of their own beside this one;
    * the chapters where someone speaks are every chapter whose notes have them speaking, plus what the answer said;
    * nobody the notes have speaking is lost: a person no entry covers is added from the notes (a minor part)."""
    order = {c: k for k, c in enumerate(chapter_ids)}
    for person in people:
        for chapter, digest in digests.items():
            names = [q["name"] for q in digest.get("people", [])]
            if not any(director.match_character([_as_character({**person, "aliases": []})], n) for n in names):
                continue
            person["aliases"] = [a for a in person.get("aliases") or [] if not any(
                st.slug(a, "") == st.slug(n, "") and not director.match_character([_as_character({**person, "aliases": []})], n) for n in names)]
    # which chapters someone speaks in is read from the notes by their name, or by an alias that is a name: unique to
    # them and not a description ("the gentleman", "Vater", "der Junge" belong to somebody else in another chapter)
    alias_owners: dict[str, int] = {}
    for person in people:
        for alias in {st.slug(a, "") for a in person.get("aliases") or []}:
            alias_owners[alias] = alias_owners.get(alias, 0) + 1

    def names_of(person: dict) -> set[str]:
        own = {st.slug(person["name"], "")}
        for alias in person.get("aliases") or []:
            key = st.slug(alias, "")
            first = alias.strip().split(" ", 1)[0].lower()
            if key and alias_owners.get(key) == 1 and first not in _DESCRIPTIVE and alias.strip()[:1].isupper() and len(alias.split()) <= 3:
                own.add(key)
        return own - {""}

    for person in people:
        found = set(person.get("chapters") or [])
        own = names_of(person)
        by_name = _as_character({**person, "aliases": []})
        for chapter, digest in digests.items():
            if chapter in order and any(q.get("speaks") and (st.slug(q["name"], "") in own or director.match_character([by_name], q["name"]))
                                        for q in digest.get("people", [])):
                found.add(chapter)
        person["chapters"] = sorted(found, key=order.get)
        if person["chapters"] and (not person.get("first") or order.get(person["first"], 10**6) > order[person["chapters"][0]]):
            person["first"] = person["chapters"][0]
    for chapter in sorted(digests, key=lambda c: order.get(c, 10**6)):
        for q in digests[chapter].get("people", []):
            if not q.get("speaks") or chapter not in order:
                continue
            key = st.slug(q["name"], "")
            if any(director.match_character([_as_character(p)], q["name"]) or key in {st.slug(n, "") for n in (p["name"], *(p.get("aliases") or []))}
                   for p in people):
                continue  # somebody covers them, if only by a description: a reading never doubles a person
            people.append({"name": q["name"], "aliases": q.get("aliases") or [], "role": "character", "gender": q.get("gender", ""), "age": q.get("age", ""),
                           "description": q.get("who", ""), "delivery": "", "voice_brief": "", "range": 1.0, "accent": director.real_accent(q.get("accent")),
                           "first": chapter, "chapters": [chapter], "arc": [], "relations": "", "from_notes": True})
    return people


def normalise_together(reply: dict, chapter_ids: list[str], digests: dict[str, dict] | None = None) -> dict:
    known = set(chapter_ids)
    people = []
    seen: set[str] = set()
    for raw in reply.get("people") or []:
        if not isinstance(raw, dict) or not _clip(raw.get("name"), 80):
            continue
        key = st.slug(_clip(raw.get("name"), 80))
        if key in seen:
            continue
        seen.add(key)
        chapters = [c for c in raw.get("chapters") or [] if c in known]
        first = raw.get("first") if raw.get("first") in known else (chapters[0] if chapters else None)
        if first and first not in chapters:
            chapters.insert(0, first)
        try:
            span = min(1.0, max(0.2, float(raw.get("range", 1.0))))
        except (TypeError, ValueError):
            span = 1.0
        arc = [{"part": a.get("chapter"), "note": _clip(a.get("note"), 300)} for a in raw.get("arc") or []
               if isinstance(a, dict) and a.get("chapter") in known and _clip(a.get("note"), 300)]
        people.append({
            "name": _clip(raw.get("name"), 80), "aliases": [_clip(a, 60) for a in raw.get("aliases") or [] if _clip(a, 60)][:8],
            "role": "character", "gender": raw.get("gender") if raw.get("gender") in {"f", "m", "n"} else "", "age": _clip(raw.get("age"), 30),
            "description": _clip(raw.get("description"), 400), "delivery": _clip(raw.get("delivery"), 240),
            "voice_brief": _clip(raw.get("voice_brief"), 900), "range": span, "accent": director.real_accent(raw.get("accent")),
            "first": first, "chapters": sorted(set(chapters), key=chapter_ids.index), "arc": sorted(arc, key=lambda a: chapter_ids.index(a["part"])),
            "relations": _clip(raw.get("relations"), 300),
        })
    places = [{"name": _clip(p.get("name"), 80), "parts": [c for c in p.get("chapters") or [] if c in known]}
              for p in reply.get("places") or [] if isinstance(p, dict) and _clip(p.get("name"), 80)][:30]
    motifs = [{"name": _clip(m.get("name"), 80), "what": _clip(m.get("what"), 240), "parts": [c for c in m.get("chapters") or [] if c in known]}
              for m in reply.get("motifs") or [] if isinstance(m, dict) and _clip(m.get("name"), 80)][:20]
    return {
        "form": reply.get("form") if reply.get("form") in {"novel", "collection"} else "", "form_why": _clip(reply.get("form_why"), 240),
        "premise": _clip(reply.get("premise"), 500), "style": _clip(reply.get("style"), 400), "narration": _clip(reply.get("narration"), 400),
        "telling": reply.get("telling") if reply.get("telling") in director.TELLINGS else "", "telling_why": _clip(reply.get("telling_why"), 240),
        "people": reconcile(people, digests, chapter_ids) if digests else people, "places": places, "motifs": motifs,
        **normalise_visions(reply),
    }


def normalise_visions(reply: dict) -> dict:
    """``{"visions": [...], "recommended": key}`` - ways to stage the book, each with what it gains and risks."""
    visions, keys = [], set()
    for k, raw in enumerate(reply.get("visions") or []):
        if not isinstance(raw, dict) or not _clip(raw.get("idea"), 600):
            continue
        key = _clip(raw.get("key"), 12) or chr(65 + k)
        if key in keys:
            key = f"{key}{k}"
        keys.add(key)
        visions.append({"key": key, "name": _clip(raw.get("name"), 80) or f"Vision {key}", "idea": _clip(raw.get("idea"), 600),
                        "narrator": _clip(raw.get("narrator"), 300), "telling": raw.get("telling") if raw.get("telling") in director.TELLINGS else "",
                        "sound": raw.get("sound") if raw.get("sound") in {"off", "subtle", "atmospheric", "cinematic"} else "",
                        "gains": _clip(raw.get("gains"), 240), "risks": _clip(raw.get("risks"), 240)})
    recommended = str(reply.get("recommended") or "")
    if visions and recommended not in {v["key"] for v in visions}:
        recommended = visions[0]["key"]
    return {"visions": visions[:4], "recommended": recommended}


def choose_vision(work: dict, key: str, by: str = "author") -> dict | None:
    """Make one of the proposed visions the staging of the work (``work.vision.chosen``). Its telling becomes the
    book's telling; the author's own intention, when there is one, stays beside it."""
    vision = work.setdefault("vision", {})
    chosen = next((v for v in vision.get("options") or [] if v["key"] == key), None)
    if chosen is None:
        return None
    vision.update(chosen=dict(chosen), by=by, at=st.now())
    if chosen.get("telling"):
        work.setdefault("bible", {})["telling"] = chosen["telling"]
    return chosen


def apply_reading(work: dict, result: dict, digests: dict[str, dict], speaking: set[str] | frozenset = frozenset()) -> dict:
    """Write what reading the book found into the work: the people (new ones with what the reading knows; known ones
    keep everything the author or an interpretation decided and only gain their arc and chapters), the book's memory,
    the premise. Reading again replaces what an earlier reading alone made (a person without a voice, a line or
    anything the author set); people of one reading are never merged with each other. Returns counts."""
    work["characters"] = [c for c in work.get("characters", []) if not (
        c.get("by") == "reading" and not (c.get("voice") or {}).get("profile_id") and not c.get("locked") and c["id"] not in speaking)]
    before = list(work["characters"])
    added, updated = [], []
    for person in result["people"]:
        existing = director.match_character(before, person["name"])
        if existing is None:
            for alias in person["aliases"]:
                existing = director.match_character(before, alias)
                if existing is not None:
                    break
        if existing is None:
            existing = st.new_character(work, person["name"])
            for key in ("aliases", "gender", "age", "description", "delivery", "voice_brief", "range", "accent"):
                if person.get(key) not in (None, "", []):
                    existing[key] = person[key]
            existing["first_part"] = person.get("first") or ""
            existing["by"] = "reading"
            added.append(existing["id"])
        else:
            locked = set(existing.get("locked") or [])
            for key in ("aliases", "gender", "age", "accent", "voice_brief", "description", "delivery"):
                if key == "accent" and (existing.get("voice") or {}).get("profile_id"):
                    continue  # an accent changes recorded takes: for a cast character it is the author's decision, never a reading's
                if key not in locked and person.get(key) and not existing.get(key):
                    existing[key] = person[key]
            updated.append(existing["id"])
        existing["chapters"] = person.get("chapters") or []
        existing["arc"] = person.get("arc") or []
        if person.get("relations"):
            existing["relations"] = person["relations"]
    bible = work.setdefault("bible", {})
    locked = set(bible.get("locked") or [])
    for key in ("premise", "style", "narration"):
        if result.get(key) and key not in locked and not (bible.get(key) or "").strip():
            bible[key] = result[key]
    if result.get("telling") and not bible.get("telling"):
        bible["telling"] = result["telling"]
    # the staging is a decision of its own: the proposals are kept, the recommended one is used until the author
    # chooses (a choice of the author is never replaced by a later reading)
    if result.get("visions"):
        vision = work.setdefault("vision", {})
        vision["options"] = result["visions"]
        vision["recommended"] = result.get("recommended")
        if vision.get("by") != "author":
            choose_vision(work, result.get("recommended") or result["visions"][0]["key"], by="director")
    book = work.setdefault("book", {})
    book["reading"] = {"at": st.now(), "chapters": digests, "places": result["places"], "motifs": result["motifs"],
                       "telling": result.get("telling"), "telling_why": result.get("telling_why"), "people": len(result["people"]),
                       "form": result.get("form"), "form_why": result.get("form_why")}
    return {"added": added, "updated": updated}


# ── a preview: one representative stretch ────────────────────────────────

PREVIEW_CHARS = (700, 1400)  # about 60-90 s of speech


def choose_preview(work: dict, part: dict) -> dict | None:
    """The stretch of a prepared chapter that shows the most of the production in about a minute: the narrator and
    at least two characters, some feeling, an exchange - preferably not the first sentences. A window of consecutive
    heard passages, scored; ``{"segments", "why", "chars"}`` or ``None`` when the chapter has nothing to hear."""
    voiced = [s for s in part.get("segments", []) if st.is_spoken(s, work)]
    if not voiced:
        return None
    best: tuple[float, int, int] | None = None
    for start in range(len(voiced)):
        chars = 0
        for end in range(start, len(voiced)):
            chars += len(voiced[end].get("text") or "")
            if chars > PREVIEW_CHARS[1]:
                break
            if chars < PREVIEW_CHARS[0] and end + 1 < len(voiced):
                continue
            window = voiced[start: end + 1]
            score = _preview_score(work, window, start / max(1, len(voiced)))
            following = voiced[end + 1] if end + 1 < len(voiced) else None
            if following is None or following.get("role") not in {"speech", "thought"}:
                score += 1.0  # an exchange heard to its end, not cut off in the middle
            if best is None or score > best[0]:
                best = (score, start, end)
    if best is None:  # a very short chapter: all of it
        best = (0.0, 0, len(voiced) - 1)
    window = voiced[best[1]: best[2] + 1]
    return {"segments": [s["id"] for s in window], "why": _preview_why(work, window), "chars": sum(len(s.get("text") or "") for s in window)}


def _preview_score(work: dict, window: list[dict], position: float) -> float:
    speakers = {s.get("speaker") for s in window if s.get("role") in {"speech", "thought"} and s.get("speaker")}
    narrated = any(s.get("role") in {"narration", "tag"} for s in window)
    turns = sum(1 for a, b in itertools.pairwise(window) if a.get("role") == b.get("role") == "speech" and a.get("speaker") != b.get("speaker"))
    feeling = sum(min(3, int((s.get("direction") or {}).get("intensity") or 1)) - 1 for s in window)
    voiced_characters = sum(1 for c in speakers if ((st.character(work, c) or {}).get("voice") or {}).get("profile_id"))
    score = 2.0 * min(3, len(speakers)) + 1.5 * narrated + 0.8 * min(6, turns) + 0.4 * min(8, feeling) + 0.3 * voiced_characters
    score -= 1.5 if position < 0.03 else 0.0  # the very first sentences are rarely the most telling
    return score


def _preview_why(work: dict, window: list[dict]) -> str:
    names = []
    for seg in window:
        character = st.character(work, seg.get("speaker"))
        if character and character.get("role") != "narrator" and character["name"] not in names:
            names.append(character["name"])
    narrated = any(s.get("role") in {"narration", "tag"} for s in window)
    who = ", ".join(names[:3]) if names else ""
    return (f"{'The narrator with ' if narrated else ''}{who or 'the narrator'}"
            f"{' in an exchange' if len(names) >= 2 else ''}; about {round(sum(len(s.get('text') or '') for s in window) / 15)} seconds.")


# ── where a chapter stands ───────────────────────────────────────────────

STAGES = ("imported", "prepared", "previewed", "produced", "approved")


def chapter_state(work: dict, part_view: dict, running: list[dict]) -> dict:
    """Where a chapter of a book stands, from what is there (never a stored flag except the author's approval):
    ``stage`` (imported · prepared · previewed · produced · approved), what is open (voices to cast, voices proposed
    and not yet confirmed, passages to record, speakers to check) and whether an approved chapter changed since."""
    counts = part_view.get("counts") or {}
    segments = part_view.get("segments") or []
    speakers = {doc_owner for doc_owner in (s.get("speaker") for s in segments if s.get("state", {}).get("state") != "silent") if doc_owner}
    cast = [c for c in work.get("characters", []) if c["id"] in speakers]
    unvoiced = [c["id"] for c in cast if not (c.get("voice") or {}).get("profile_id")]
    proposed = [c["id"] for c in cast if (c.get("voice") or {}).get("status") == "proposed"]
    cuts = part_view.get("cuts") or []
    last = cuts[-1] if cuts else None
    approved = part_view.get("approved") or None
    if not segments:
        stage = "imported"
    elif approved and last and approved.get("cut") == last.get("id"):
        stage = "approved"
    elif part_view.get("complete") and part_view.get("cut_current"):
        stage = "produced"
    elif last and (last.get("preview") or counts.get("ok")):
        stage = "previewed" if last.get("preview") else "prepared"
    else:
        stage = "prepared"
    return {
        "stage": stage, "unvoiced": unvoiced, "proposed": proposed, "speakers": len(cast),
        "to_record": int(counts.get("missing", 0)) + int(counts.get("stale", 0)), "recorded": int(counts.get("ok", 0)),
        "spoken": int(counts.get("spoken", 0)), "uncertain": int(counts.get("uncertain", 0)), "flagged": int(counts.get("flagged", 0)),
        "changed_since_approval": bool(approved and last and approved.get("cut") != last.get("id")),
        "running": [j.get("title") for j in running if j.get("part_id") == part_view.get("id")],
        "duration": last.get("duration") if last and not last.get("preview") else None,
        "preview": (part_view.get("preview") or None),
        "words": len((part_view.get("text") or "").split()),
    }


def estimate_minutes(text: str) -> float:
    """Spoken length of a text: about 150 words a minute in English, 130 in German (longer words)."""
    words = len(text.split())
    rate = 130 if tx.detect_language(text[:3000]) == "de" else 150
    return round(words / rate, 1)
