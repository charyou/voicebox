"""Document logic of a part: from annotated atoms to segments, routes, states and edits. Pure functions.

A *segment* is the unit of production: one voice, one delivery, one take. It keeps every take ever rendered for
it and a ``pick``. Whether a pick is still valid is never stored as a flag; it is derived by comparing what the
pick was rendered from with what the document asks for now (``route`` -> fingerprint). That is what makes a
recast or a changed direction re-render exactly the affected segments and nothing else.
"""

from __future__ import annotations

import itertools

from . import brackets as br
from . import director
from . import mix as mx
from . import store as st
from . import text as tx

MERGE_LIMIT = tx.MAX_ATOM_CHARS
VOICED_BY_CHARACTER = ("speech", "thought")  # roles whose speaker is a character; narration, tags and headings are the narrator's
THOUGHTS = ("character", "narrator")  # who voices a character's thoughts (``settings.thoughts``, a passage's ``thought_voice``)
THOUGHT_INSTRUCT = "Thinking to themselves: inward, quiet and close, not addressed to anyone."
DIRECTED_ENGINE = "qwen_custom_voice"
FAITHFUL_ENGINE = "qwen"
EXPRESSIVE_ENGINE = "qwen_hybrid"  # donor and transfer run in one merged model, as in the research (server ADR-0010)
ENGINES = (FAITHFUL_ENGINE, DIRECTED_ENGINE, EXPRESSIVE_ENGINE)


# ── cast helpers ─────────────────────────────────────────────────────────


def ensure_narrator(work: dict) -> dict:
    narrator = st.character(work, st.NARRATOR_ID) or next((c for c in work.get("characters", []) if c.get("role") == "narrator"), None)
    if narrator is None:
        narrator = st.new_character(work, "Erzähler" if work.get("language") == "de" else "Narrator", "narrator")
        narrator["description"] = "The narrating voice of the work."
    return narrator


def narrator_id(work: dict) -> str:
    return ensure_narrator(work)["id"]


def add_characters(work: dict, part: dict, proposals: list[dict], *, strict: bool = False) -> list[str]:
    """Add proposed characters that are not in the cast yet. Known characters are never touched. Returns new ids.
    ``strict``: the proposals are people somebody said are new - only an exact name counts as known."""
    created: list[str] = []
    for proposal in proposals:
        name = (proposal.get("name") or "").strip()
        # in a collection the king of one tale is not the king of another: names are matched within the story
        if not name or director.match_character(st.visible_cast(work, part), name, strict=strict) is not None:
            continue
        role = proposal.get("role") or "character"
        if role == "narrator" and (st.character(work, st.NARRATOR_ID) is not None or any(c.get("role") == "narrator" for c in work["characters"])):
            continue  # one narrating voice per work; a second narrator is a decision for the author
        entry = st.new_character(work, name[:1].upper() + name[1:] if name.islower() else name, role)
        for key in ("aliases", "gender", "age", "description", "delivery", "voice_brief", "range", "evidence", "accent"):
            if proposal.get(key) not in (None, ""):
                entry[key] = proposal[key]
        entry["first_part"] = part["id"]
        if st.is_collection(work) and role != "narrator":
            entry["story"] = st.story_of(part)
        created.append(entry["id"])
    if created:
        part["new_characters"] = list(dict.fromkeys([*part.get("new_characters", []), *created]))
    return created


# ── interpretation -> segments ───────────────────────────────────────────


def apply_interpretation(work: dict, part: dict, atoms: list[dict], understanding: dict, annotations: dict[int, dict]) -> dict:
    """Write an interpretation into the work and the part. Returns counts for the job log.

    Existing segments with the same span keep their id, takes, pick and every field the user locked; characters
    that already exist are never redescribed (their new facts arrive as dated notes with evidence).
    """
    source = part["text"]
    stats = {"new_characters": add_characters(work, part, understanding.get("characters", [])), "updates": 0, "uncertain": 0}
    proposals = understanding.get("characters", [])

    def cast_id(reference: str | None) -> str | None:
        if not reference:
            return None
        if not reference.startswith("new:"):
            return reference
        name = reference[4:]
        existing = director.match_character(st.visible_cast(work, part), name)
        if existing is None:
            proposal = director.match_character(proposals, name) or {"name": name, "role": "character"}
            created = add_characters(work, part, [proposal])
            stats["new_characters"].extend(created)
            existing = st.character(work, created[0]) if created else director.match_character(st.visible_cast(work, part), name)
        return existing["id"] if existing else None

    # scenes
    starts = understanding.get("scenes") or [{"start": 0, "title": "", "mood": "", "direction": ""}]
    scenes = [{"id": f"sc{k + 1:02d}", "title": s.get("title", ""), "mood": s.get("mood", ""), "direction": s.get("direction", ""), "start_atom": s["start"],
               **({"tempo": s["tempo"]} if s.get("tempo") else {})}
              for k, s in enumerate(starts)]

    def scene_of(atom_index: int) -> str:
        current = scenes[0]["id"]
        for scene in scenes:
            if scene["start_atom"] <= atom_index:
                current = scene["id"]
        return current

    # atoms -> raw segments (neighbours of one voice inside a paragraph are joined again)
    is_script = any(atom["kind"] == "line" for atom in atoms)
    raw: list[dict] = []
    for atom in atoms:
        note = annotations.get(atom["index"]) or {}
        role = note.get("role") or ("heading" if atom["kind"] == "heading" else "stage" if atom["kind"] == "direction"
                                    else "speech" if atom["kind"] in {"quote", "line"} else "narration")
        speaker = cast_id(note.get("speaker")) if role in VOICED_BY_CHARACTER else None
        scene_title = role == "heading" and is_script  # "# Cold open" structures a script; nobody reads it out
        if role in {"narration", "tag", "heading"} and not scene_title:
            speaker = narrator_id(work)
        entry = {
            "kind": atom["kind"], "role": role, "start": atom["start"], "end": atom["end"], "paragraph": atom["paragraph"],
            "scene": scene_of(atom["index"]), "speaker": speaker, "alt": cast_id(note.get("alt")) if role in VOICED_BY_CHARACTER else None,
            "confidence": float(note.get("confidence", 1.0 if speaker else 0.0)),
            "direction": {"emotion": note.get("emotion", ""), "intensity": int(note.get("intensity", 1)), "instruct": note.get("instruct", ""),
                          **({"event": note["event"]} if note.get("event") else {})},
            "say": note.get("say", ""), "atoms": 1, "silent": scene_title, "entry": note.get("entry") if role == "speech" else None,
            "tempo": note.get("tempo") if role == "speech" else None,
        }
        last = raw[-1] if raw else None
        same = last is not None and last["paragraph"] == entry["paragraph"] and last["speaker"] == entry["speaker"] and last["scene"] == entry["scene"] \
            and entry["end"] - last["start"] <= MERGE_LIMIT and not entry["say"] and not last["say"]
        joinable = same and (
            last["role"] == entry["role"] in VOICED_BY_CHARACTER
            # a word the narrator only quotes ("the sign said »Closed«") is narration: one passage, not three
            or (last["role"] == entry["role"] == "narration" and (last.get("cited") or atom["kind"] == "quote"))
        )
        if atom["kind"] == "quote" and role == "narration":
            entry["cited"] = True
        if joinable:
            last["end"] = entry["end"]
            last["atoms"] += 1
            last["cited"] = last.get("cited") or entry.get("cited")
            if entry["direction"]["intensity"] > last["direction"]["intensity"] or not last["direction"]["instruct"]:
                last["direction"] = entry["direction"] if entry["direction"]["instruct"] else last["direction"]
            last["confidence"] = min(last["confidence"], entry["confidence"])
        else:
            raw.append(entry)

    # keep what exists
    previous = {(s["start"], s["end"]): s for s in part.get("segments", []) if not s.get("edited")}
    # a tidied or edited text moves the spans: a passage whose words are unchanged is still the same passage
    by_text: dict[str, list[dict]] = {}
    for s in part.get("segments", []):
        if not s.get("edited") and s.get("takes"):
            by_text.setdefault(" ".join((s.get("text") or "").split()), []).append(s)
    used: set[str] = set()
    segments: list[dict] = []
    for entry in raw:
        old = previous.get((entry["start"], entry["end"]))
        if old is None or old["id"] in used:
            candidates = [s for s in by_text.get(" ".join(source[entry["start"]: entry["end"]].split()), []) if s["id"] not in used]
            old = candidates[0] if candidates else None
        if old is not None:
            used.add(old["id"])
        if old is not None:
            seg = old
            locked = set(seg.get("locked") or [])
        else:
            seg = {"id": f"s{part['next_segment']:04d}", "takes": [], "pick": None, "locked": [], "silent": entry["silent"]}
            part["next_segment"] += 1
            locked = set()
        seg.update({"kind": entry["kind"], "start": entry["start"], "end": entry["end"], "paragraph": entry["paragraph"],
                    "text": source[entry["start"]: entry["end"]]})
        if "scene" not in locked:
            seg["scene"] = entry["scene"]
        if "speaker" not in locked:
            seg.update({"role": entry["role"], "speaker": entry["speaker"], "alt_speaker": entry["alt"], "confidence": round(entry["confidence"], 2)})
        if "direction" not in locked:
            seg["direction"] = entry["direction"]
        if "spoken" not in locked and not br.kept(seg, seg["text"]):  # a bracket reading of the same words stays: its takes were made from it
            seg["spoken"] = entry["say"] or None
            seg.pop("brackets", None)
        if "entry" not in locked:
            seg["entry"] = entry["entry"]
            seg.pop("entry_ms", None)
        if "tempo" not in locked:
            # the exchange changes its tempo from this line on (until the next mark or the end of the scene)
            seg.pop("tempo", None)
            if entry["tempo"]:
                seg["tempo"] = entry["tempo"]
        seg.setdefault("silent", False)
        seg.setdefault("gap_ms", None)
        if seg["role"] == "speech" and (seg["speaker"] is None or seg["confidence"] < 0.7):
            stats["uncertain"] += 1
        segments.append(seg)
    part["segments"] = segments
    infer_interruptions(work, part)
    part["timing"] = 1  # this part's lines carry entries: interrupted lines are performed as broken off (sync_timing)
    sync_timing(work, part)
    if not part.get("telling_locked"):
        part["telling"] = understanding.get("telling") or part.get("telling") or ""
        part["telling_why"] = understanding.get("telling_why") or ""
    part["scenes"] = [{k: v for k, v in scene.items() if k != "start_atom"} for scene in scenes]
    used_scenes = {s["scene"] for s in segments}
    part["scenes"] = [scene for scene in part["scenes"] if scene["id"] in used_scenes] or part["scenes"][:1]

    # part and work memory
    if understanding.get("summary"):
        part["summary"] = understanding["summary"]
    if understanding.get("arc"):
        part["arc"] = understanding["arc"]
    if understanding.get("title") and (not part.get("title") or part["title"].lower().startswith(("part ", "untitled", "new "))):
        part["title"] = understanding["title"]
    bible = work.setdefault("bible", {})
    for key in ("premise", "style", "narration"):
        if key == "premise" and st.is_collection(work):
            continue  # one tale is not what a collection is about
        if not (bible.get(key) or "").strip() and key not in (bible.get("locked") or []) and understanding.get("work", {}).get(key):
            bible[key] = understanding["work"][key]
    for update in understanding.get("updates", []):
        target = st.character(work, update["id"])
        if target is not None and not any(h.get("part") == part["id"] and h.get("note") == update["note"] for h in target.get("history", [])):
            target.setdefault("history", []).append({"part": part["id"], "part_title": part.get("title", ""), "note": update["note"],
                                                    "evidence": update["evidence"], "at": st.now()})
            stats["updates"] += 1

    # characters the model listed but that never speak are not part of the cast
    speaking = {s["speaker"] for s in segments if s.get("speaker")} | {s.get("alt_speaker") for s in segments if s.get("alt_speaker")}
    for character_id in list(part.get("new_characters", [])):
        entry = st.character(work, character_id)
        if entry is not None and character_id not in speaking and entry.get("first_part") == part["id"] and not entry.get("locked"):
            work["characters"] = [c for c in work["characters"] if c["id"] != character_id]
            part["new_characters"].remove(character_id)
    stats["new_characters"] = list(part.get("new_characters", []))
    part["paths"] = voice_paths(work, part, part.get("paths"))
    part["coverage"] = tx.check_coverage(source, [(s["start"], s["end"]) for s in segments])
    part["status"] = "analysed" if part.get("status") in {"draft", "analysed"} else part["status"]
    return stats


# ── routes and states ────────────────────────────────────────────────────


def spoken(seg: dict) -> str:
    return (seg.get("spoken") or tx.spoken_text(seg.get("text") or "", seg.get("kind") or "prose")).strip()


BROKEN_OFF = "Breaks off abruptly at the end, as if cut off mid-sentence: no falling cadence, no final pause."
BROKEN_OFF_ONLY = "Natural, then breaks off abruptly at the end, as if cut off mid-sentence: no falling cadence."


DIALOGUE_TIMINGS = ("natural", "classic")


def dialogue_timing(work: dict) -> str:
    """How a work's mix is timed: ``natural`` (ADR-0017: every pause is heard silence and follows from its context;
    interrupted lines are performed in full flow) or ``classic`` (the earlier way: pauses between file edges). A work
    that never chose - one made before natural timing existed - stays classic until its author switches it; the
    experimental ``played`` of ADR-0015 was the first step towards natural timing and is read as it."""
    return "natural" if (work.get("settings") or {}).get("dialogue") in {"natural", "played"} else "classic"


def runon_more(work: dict, seg: dict) -> str:
    """The unheard continuation of an interrupted line, when it is to be performed in full flow: only in natural
    timing, only for a line someone interrupts, only while the continuation was written for these very words."""
    more = seg.get("runon") or {}
    if dialogue_timing(work) == "classic" or not seg.get("broken_off") or (seg.get("direction") or {}).get("event"):
        return ""
    return str(more.get("text") or "").strip() if more.get("for") == st.fingerprint(spoken(seg)) else ""


def compiled_instruct(work: dict, seg: dict, broken_off: bool | None = None) -> str:
    """The direction as it is sent to the speech model: the line's direction, shaped by the character's range; a
    line that someone interrupts is performed as broken off (unless it is rendered with a continuation: then the
    voice simply keeps talking and the mix does the interrupting)."""
    direction = seg.get("direction") or {}
    instruct = (direction.get("instruct") or "").strip()
    character = st.character(work, seg.get("speaker"))
    if broken_off is None:
        broken_off = bool(seg.get("broken_off"))
    if broken_off and "break" not in instruct.lower() and "cut off" not in instruct.lower():
        instruct = f"{instruct.rstrip('.')}, then breaks off abruptly at the end as if cut off: no falling cadence." if instruct else BROKEN_OFF_ONLY
    if inner_voice(work, seg) and "think" not in instruct.lower():
        # a thought performed by the character: the same voice, turned inward
        instruct = f"{THOUGHT_INSTRUCT} {instruct}".strip()
    if not instruct:
        return ""
    if character is not None and float(character.get("range") or 1.0) < 0.6:
        return f"Flat, restrained affect with very little emotional variation. {instruct}"[: director.INSTRUCT_MAX + 80]
    emphasis = tx.emphasised_words(seg.get("text") or "")
    if emphasis and "stress" not in instruct.lower() and "emphas" not in instruct.lower():
        instruct = f"{instruct.rstrip('.')}. Stress '{emphasis[0].lower()}'."
    return instruct


NEUTRAL_INSTRUCT = "Natural and conversational, in the character's normal tone."


def voice_paths(work: dict, part: dict, previous: dict | None = None) -> dict[str, str]:
    """One rendering path per voice and part (harvest 1.2.4: a character that changes paths between lines changes
    a little with every change). A decision once made for a speaker is kept (``previous``), so a later edit of one
    line never re-renders the speaker's other lines; only a recast is decided anew.

    * ``directed``  most of the character's lines carry a direction: every line is rendered on the directed path
                    (neutral lines with a neutral direction). For designed voices and built-in speakers.
    * ``mixed``     mostly neutral: neutral lines are rendered faithfully, only directed lines leave that path.
    * ``identity``  a clone of a real recording, and every narrator: faithful from the reference - the path that
                    keeps the speaker best (harvest 2.1) - and directed only where the moment is strong
                    (intensity 3 or more) or the user wrote the direction.
    * ``storyteller`` a designed or built-in narrator of a lively or performed telling: faithful where undirected,
                    directed from intensity 2 - the narration has to move with the story (L-2026-11-57).
    """
    counts: dict[str, list[int]] = {}
    for seg in part.get("segments", []):
        if seg.get("speaker") and st.is_spoken(seg, work):
            total = counts.setdefault(seg["speaker"], [0, 0])
            total[0] += 1
            total[1] += bool((seg.get("direction") or {}).get("instruct"))
    paths = {}
    for speaker, (total, directed) in counts.items():
        character = st.character(work, speaker) or {}
        voice = character.get("voice") or {}
        keeps_identity = character.get("role") == "narrator" or voice.get("kind") == "cloned"
        earlier = (previous or {}).get(speaker)
        if character.get("role") == "narrator" and voice.get("kind") != "cloned" and part.get("telling") in {"lively", "performed"}:
            paths[speaker] = "storyteller"
        elif keeps_identity:
            paths[speaker] = "identity"
        elif earlier in {"directed", "mixed"}:
            paths[speaker] = earlier
        else:
            paths[speaker] = "directed" if directed * 2 >= total else "mixed"
    return paths


def thought_voice(work: dict, seg: dict) -> str:
    """Who voices a thought: the passage's own choice, else the work's (``settings.thoughts``), else the character."""
    chosen = seg.get("thought_voice") or (work.get("settings") or {}).get("thoughts")
    return chosen if chosen in THOUGHTS else "character"


def inner_voice(work: dict, seg: dict) -> bool:
    """A character's thought performed by the character (not handed to the narrator)."""
    return seg.get("role") == "thought" and thought_voice(work, seg) == "character" \
        and (st.character(work, seg.get("speaker")) or {}).get("role") != "narrator"


def voice_owner(work: dict, seg: dict) -> dict | None:
    """The character whose voice renders a passage: its speaker, or the narrator for a thought the work (or the
    passage) gives to the narrator."""
    if seg.get("role") == "thought" and thought_voice(work, seg) == "narrator":
        return st.character(work, st.NARRATOR_ID) or next((c for c in work.get("characters", []) if c.get("role") == "narrator"), None)
    return st.character(work, seg.get("speaker"))


def accent_of(work: dict, seg: dict, character: dict | None) -> str:
    """The accent a directed take is reminded of (ADR-0018): a passage's own (``direction.accent``; "" for none, or
    another accent for an imitation) wins over the character's; ``settings.accent_hold: off`` switches it off. A
    faithful take needs no reminder: it carries the accent of its reference recording (L-2026-11-41/42)."""
    if (work.get("settings") or {}).get("accent_hold") == "off":
        return ""
    direction = seg.get("direction") or {}
    if "accent" in direction:
        return str(direction.get("accent") or "").strip()[:80]
    return str((character or {}).get("accent") or "").strip()[:80]


def route(work: dict, seg: dict, paths: dict | None = None) -> dict | None:
    """How a segment is rendered now: voice, engine, text, direction. ``None`` when it has no voice (or is silent)."""
    if not st.is_spoken(seg, work):
        return None
    character = voice_owner(work, seg)
    voice = (character or {}).get("voice") or {}
    if not voice.get("profile_id"):
        return None
    text = spoken(seg)
    if not text:
        return None
    more = runon_more(work, seg)
    broken_off = bool(seg.get("broken_off")) and not more
    instruct = compiled_instruct(work, seg, broken_off)
    path = (paths or {}).get((character or {}).get("id") or "", "identity" if (character or {}).get("role") == "narrator" else "mixed")
    threshold = 2 if path == "storyteller" else 3
    if path in {"identity", "narration", "storyteller"} and instruct and "direction" not in (seg.get("locked") or []) \
            and int((seg.get("direction") or {}).get("intensity") or 1) < threshold and not broken_off and not inner_voice(work, seg):
        instruct = ""  # light colour is not worth leaving the voice's own, most faithful rendering
    if path == "directed" and not instruct:
        instruct = NEUTRAL_INSTRUCT
    preset = voice.get("kind") == "preset"
    event = event_of(work, seg)
    if event and not preset:
        # an event is a performance by a donor, transferred to this voice; the direction describes the rest
        return {"profile_id": voice["profile_id"], "engine": EXPRESSIVE_ENGINE, "text": text, "instruct": compiled_instruct(work, seg),
                "event": event, "language": work.get("language") or "en"}
    engine = DIRECTED_ENGINE if (instruct or preset) else FAITHFUL_ENGINE
    accent = accent_of(work, seg, character) if engine == DIRECTED_ENGINE else ""
    if accent and "accent" not in instruct.lower():
        # the directed engine knows the voice only as a speaker vector, and an accent is not in the vector: say it
        instruct = f"{(instruct or NEUTRAL_INSTRUCT).rstrip('.')}. Keep the {accent} accent throughout."
    plan = {"profile_id": voice["profile_id"], "engine": engine, "text": text, "instruct": instruct if engine == DIRECTED_ENGINE else "",
            "language": work.get("language") or "en"}
    if more:
        # performed in full flow: the text, then words nobody is meant to hear. ``runon.words`` says how many words
        # belong to the text; the mix never lets the take run past them by more than a breath (mix.RUNON_MAX_S).
        said = text.rstrip(RUNON_STRIP)
        if said.split():
            plan.update(text=f"{said} {more}", runon={"words": len(said.split())})
    return plan


def event_of(work: dict, seg: dict) -> str:
    """The expressive event a segment asks for (whisper, laugh, cry), unless the work switched the method off."""
    if (work.get("settings") or {}).get("expressive") == "off":
        return ""
    event = (seg.get("direction") or {}).get("event") or ""
    return event if event in director.EVENTS and seg.get("role") == "speech" else ""


_DASH_END = ("—", "–", "-", "--")
RUNON_STRIP = " \t-–—…,.;:!?\"'”’»«)]"  # what a broken-off line may end with before its continuation is joined on


def _spoken_neighbours(work: dict, part: dict) -> list[tuple[dict, dict]]:
    """Consecutive pairs of voiced passages (silent ones and stage directions are skipped)."""
    voiced = [s for s in part.get("segments", []) if st.is_spoken(s, work)]
    return list(itertools.pairwise(voiced))


def infer_interruptions(work: dict, part: dict) -> int:
    """A line that the text breaks off with a dash, followed by someone else's line, is an interruption: the second
    line cuts in. Only fills entries nobody decided (the director's "t", the user's choice). Returns how many."""
    count = 0
    for previous, current in _spoken_neighbours(work, part):
        tail = (previous.get("text") or "").rstrip("\"'”’»«)] ")
        if (current.get("entry") is None and "entry" not in (current.get("locked") or []) and previous.get("role") == "speech"
                and current.get("role") == "speech" and previous.get("speaker") != current.get("speaker") and tail.endswith(_DASH_END)):
            current["entry"] = "interrupt"
            count += 1
    return count


def sync_timing(work: dict, part: dict) -> None:
    """Derived from the entries: a passage that the next one interrupts is performed as broken off. Only parts that
    were interpreted with timing (``part["timing"]``) or where the user set an entry carry it, so older productions keep
    their takes."""
    if not part.get("timing"):
        return
    for seg in part.get("segments", []):
        seg.pop("broken_off", None)
    for previous, current in _spoken_neighbours(work, part):
        if current.get("entry") == "interrupt" and previous.get("role") == "speech" and previous.get("speaker") != current.get("speaker"):
            previous["broken_off"] = True


def route_fingerprint(plan: dict) -> str:
    if plan.get("event"):
        return st.fingerprint(plan["text"], plan["profile_id"], plan["engine"], plan["instruct"], plan["event"])
    return st.fingerprint(plan["text"], plan["profile_id"], plan["engine"], plan["instruct"])


def state(work: dict, seg: dict, paths: dict | None = None) -> dict:
    """``silent`` | ``unvoiced`` (no speaker or no voice) | ``missing`` | ``pending`` | ``stale`` | ``ok``."""
    why = st.silence(seg, work)
    if why:
        return {"state": "silent", "why": why}
    plan = route(work, seg, paths)
    if plan is None:
        return {"state": "unvoiced"}
    wanted = route_fingerprint(plan)
    info = {"engine": plan["engine"], "directed": plan["engine"] != FAITHFUL_ENGINE, "fingerprint": wanted, "event": plan.get("event") or ""}
    pick = st.take(seg, seg.get("pick"))
    if pick is None:
        pending = any(t.get("status") == "pending" for t in seg.get("takes", []))
        return {**info, "state": "pending" if pending else "missing"}
    if seg.get("retake"):
        return {**info, "state": "stale", "why": "retake"}
    if pick.get("fingerprint") != wanted and seg.get("accepted") != wanted:
        why = _why_stale(pick, plan)
        if why == "text" and seg.get("spoken") and not seg.get("edited"):
            why = "reading"  # the words are the same; how they are read changed (a reading form, brackets read aloud)
        return {**info, "state": "stale", "why": why}
    level = (pick.get("screen") or {}).get("level", "ok")
    heard = heard_verdict(pick)
    if heard == "good":
        level = "ok"  # the user's ears outrank the screen
    elif heard:
        level = "warn"  # heard and not accepted: still to do, whatever the screen said
    return {**info, "state": "ok", "level": level, **({"heard": heard} if heard else {})}


HEARD = ("good", "again", "wrong")


def heard_verdict(take: dict | None) -> str:
    """What the user said after listening to a take: ``good``, ``again``, ``wrong`` (the feeling is wrong) or ``""``."""
    verdict = ((take or {}).get("heard") or {}).get("verdict")
    return verdict if verdict in HEARD else ""


def rejected(take: dict | None) -> bool:
    """A take the user heard and did not want is never proposed again by itself."""
    return heard_verdict(take) in {"again", "wrong"}


def _why_stale(take: dict, plan: dict) -> str:
    if take.get("profile_id") != plan["profile_id"]:
        return "voice"
    if bool(take.get("runon")) != bool(plan.get("runon")):
        return "interruption"  # performed as broken off <-> performed in full flow
    if (take.get("text") or "") != plan["text"]:
        return "text"
    return "direction"


def hard(seg: dict) -> bool:
    """Lines an automatic first pass renders twice: strong deliveries and very short lines (harvest 2.2.7, 4.2)."""
    direction = seg.get("direction") or {}
    letters = sum(ch.isalnum() for ch in seg.get("text") or "")
    if direction.get("event"):
        return False  # an event is produced by its own method, with its own candidates
    return int(direction.get("intensity") or 1) >= 4 or mx.register_of(direction) in {"whisper", "shout"} or (0 < letters < 14 and seg.get("role") == "speech")


# ── edits ────────────────────────────────────────────────────────────────


def split_segment(part: dict, segment_id: str, offsets: list[int]) -> list[dict]:
    """Split a segment's text at character ``offsets`` (relative to its text). The first piece keeps the id."""
    index = next((k for k, s in enumerate(part["segments"]) if s["id"] == segment_id), None)
    if index is None:
        raise st.CreatorError("This passage no longer exists.", 404)
    seg = part["segments"][index]
    text = seg["text"]
    cuts = sorted({o for o in offsets if 0 < o < len(text)})
    if not cuts:
        return [seg]
    bounds = [0, *cuts, len(text)]
    pieces = []
    for k in range(len(bounds) - 1):
        piece = text[bounds[k]: bounds[k + 1]]
        lead = len(piece) - len(piece.lstrip())
        body = piece.strip()
        if not body:
            continue
        pieces.append((bounds[k] + lead, body))
    if len(pieces) < 2:
        return [seg]
    created = []
    for k, (offset, body) in enumerate(pieces):
        if k == 0:
            target = seg
        else:
            target = {**{key: value for key, value in seg.items() if key not in {"takes", "pick", "previous_pick", "accepted", "retake", "spoken", "gap_ms"}},
                      "id": f"s{part['next_segment']:04d}", "takes": [], "pick": None, "spoken": None, "gap_ms": None,
                      "direction": dict(seg.get("direction") or {}), "locked": list(seg.get("locked") or [])}
            part["next_segment"] += 1
        target["text"] = body
        if not seg.get("edited"):
            target["start"], target["end"] = seg["start"] + offset, seg["start"] + offset + len(body)
        if k == 0:
            target["spoken"] = None
        target["beat"] = k if len(pieces) > 1 else None
        created.append(target)
    part["segments"][index: index + 1] = created
    return created


def merge_with_next(part: dict, segment_id: str) -> dict:
    index = next((k for k, s in enumerate(part["segments"]) if s["id"] == segment_id), None)
    if index is None or index + 1 >= len(part["segments"]):
        raise st.CreatorError("There is no following passage to join.", 400)
    first, second = part["segments"][index], part["segments"][index + 1]
    if first.get("edited") or second.get("edited") or first["end"] > second["start"]:
        first["text"] = f"{first['text']} {second['text']}"
        first["edited"] = True
    else:
        first["text"] = part["text"][first["start"]: second["end"]]
        first["end"] = second["end"]
    first["spoken"] = None
    first["beat"] = None
    del part["segments"][index + 1]
    return first


def apply_plan(work: dict, part: dict, plan: dict) -> list[str]:
    """Apply a validated revision plan. Returns the ids of the segments whose audio has to be produced again."""
    touched: list[str] = []
    if plan.get("new_characters"):
        # someone the interpretation missed ("Mrs. Dursley is not Mr. Dursley"): a character of this part's cast
        add_characters(work, part, plan["new_characters"], strict=True)

    def resolve(reference: str | None) -> str | None:
        if not reference:
            return None
        if reference.startswith("new:"):
            found = director.match_character(st.visible_cast(work, part), reference[4:], strict=True)
            return found["id"] if found else None
        return reference if st.character(work, reference) is not None else None

    for change in plan.get("changes", []):
        seg = st.segment(part, change["id"])
        if seg is None:
            continue
        if change.get("role") or change.get("speaker"):
            # who speaks and what it is (speech, a thought, narration, an attribution) are one decision
            speaker = resolve(change.get("speaker")) if change.get("speaker") else None
            role = change.get("role") or ""
            if change.get("speaker") and speaker is None:
                role = ""  # a name that cannot be resolved changes nothing
            if role in {"narration", "tag"}:
                speaker = narrator_id(work)
            elif speaker and not role:
                narrating = (st.character(work, speaker) or {}).get("role") == "narrator"
                role = "narration" if narrating and seg.get("kind") != "line" else (seg.get("role") if seg.get("role") in VOICED_BY_CHARACTER else "speech")
            if role:
                seg["role"] = role
                if speaker:
                    seg["speaker"] = speaker
                seg["confidence"], seg["alt_speaker"] = 1.0, None
                _lock(seg, "speaker")
            change = {k: v for k, v in change.items() if k not in {"speaker", "role"}}
        if "speak" in change:
            if change["speak"]:
                seg["silent"], seg["speak"] = False, True  # heard, also against the work's rule for attributions
            else:
                seg["silent"] = True
                seg.pop("speak", None)
        if change.get("thought_voice") in THOUGHTS:
            seg["thought_voice"] = change["thought_voice"]
        targets = [seg]
        if change.get("beats"):
            points = director.split_points(seg["text"], [beat["start"] for beat in change["beats"]])
            if points is not None:
                targets = split_segment(part, seg["id"], points[1:])
                for target, beat in zip(targets, change["beats"]):
                    target["direction"] = {k: v for k, v in beat["direction"].items() if not (k == "event" and not v)}
                    _lock(target, "direction")
        if change.get("text") and not part.get("text_locked"):
            seg["text"], seg["edited"], seg["spoken"] = change["text"], True, None
        if change.get("speaker"):
            for target in targets:
                target["speaker"], target["role"], target["confidence"], target["alt_speaker"] = change["speaker"], "speech", 1.0, None
                _lock(target, "speaker")
        if change.get("direction") and not change.get("beats"):
            direction = dict(change["direction"])
            if "event" not in direction and (seg.get("direction") or {}).get("event"):
                direction["event"] = seg["direction"]["event"]  # a note about the delivery keeps the event
            seg["direction"] = {k: v for k, v in direction.items() if not (k == "event" and not v)}
            _lock(seg, "direction")
        if change.get("say"):
            seg["spoken"] = change["say"]
            _lock(seg, "spoken")
        if change.get("gap_ms") is not None:
            seg["gap_ms"] = change["gap_ms"]
        if "entry" in change:
            seg["entry"] = change["entry"]
            seg["entry_ms"] = change.get("entry_ms")
            _lock(seg, "entry")
            part["timing"] = 1
        if "tempo" in change:
            seg.pop("tempo", None)
            if change["tempo"]:
                seg["tempo"] = change["tempo"]
            _lock(seg, "tempo")
        if change.get("retake"):
            seg["retake"] = True
        touched.extend(target["id"] for target in targets)
    if plan.get("telling") in director.TELLINGS:
        part["telling"], part["telling_locked"] = plan["telling"], True
        part["paths"] = voice_paths(work, part, part.get("paths"))
    sync_timing(work, part)
    # a line that is now interrupted is performed again as broken off
    touched.extend(s["id"] for s in part["segments"] if s.get("broken_off") and state(work, s, part.get("paths")).get("state") == "stale")
    if plan.get("scene") and plan.get("scene_id"):
        scene = next((s for s in part["scenes"] if s["id"] == plan["scene_id"]), None)
        if scene is not None:
            scene.update({k: v for k, v in plan["scene"].items() if v})
    for update in plan.get("characters", []):
        target = st.character(work, update["id"])
        if target is not None:
            for key in ("delivery", "description"):
                if update.get(key):
                    target[key] = update[key]
                    _lock(target, key)
            if "accent" in update:  # "" removes it; directed lines of the character are then recorded again
                target["accent"] = update["accent"]
                _lock(target, "accent")
                # only lines that were recorded before: what was never recorded waits for the chapter's production
                touched.extend(s["id"] for s in part["segments"] if s.get("pick") and (voice_owner(work, s) or {}).get("id") == target["id"])
    return [segment_id for segment_id in dict.fromkeys(touched)
            if state(work, st.segment(part, segment_id) or {}, part.get("paths")).get("state") in {"stale", "missing"}]


def _lock(target: dict, field: str) -> None:
    locked = target.setdefault("locked", [])
    if field not in locked:
        locked.append(field)


# ── views ────────────────────────────────────────────────────────────────


def cut_signature(work: dict, part: dict) -> str:
    """What the current picks, pauses and trims would produce: a cut made from another signature is out of date."""
    rows = []
    for s in part["segments"]:
        if st.is_spoken(s, work) and s.get("pick"):
            row = (s["id"], s.get("pick"), s.get("gap_ms"), s.get("trim_start_s"), s.get("trim_end_s"))
            if s.get("entry") or s.get("entry_ms") is not None:  # only what is new: older cuts stay current
                row = (*row, s.get("entry"), s.get("entry_ms"))
            rows.append(row)
    extra = [(s["id"], s["tempo"]) for s in part.get("scenes", []) if s.get("tempo")]
    if dialogue_timing(work) == "natural":
        # another way of timing is another mix; so is another generation of it (raise the number when the montage
        # changes what the same document sounds like, and every mix made before shows as out of date)
        extra.append(("timing", "natural", 1))
        extra.extend((s["id"], "tempo", s["tempo"]) for s in part["segments"] if s.get("tempo"))
    music = music_signature(work, part)  # only cues that have a track change the mix
    sound = sound_signature(work, part)  # only what is heard at the current stance (ADR-0016)
    if sound:
        return st.fingerprint(rows, (work.get("settings") or {}).get("pace", 1.0), extra, music, sound)
    if extra or music:
        return st.fingerprint(rows, (work.get("settings") or {}).get("pace", 1.0), extra, music)
    return st.fingerprint(rows, (work.get("settings") or {}).get("pace", 1.0))


def music_signature(work: dict, part: dict) -> list:
    """What the score adds to a mix: the beds that play and the files they use (a replaced track makes the mix
    outdated). Sections without music and themes without a track change nothing."""
    from . import music as mu

    if not (part.get("score") or {}):
        return []
    tracks = {t["id"]: t for t in work.get("music", [])}
    score = mu.normalise_score(part["score"], part, tracks)
    return [(b["theme"], b["track"], tracks[b["track"]].get("sha"), b["from"], b["to"], b["level_db"], b["fade_in_s"], b["fade_out_s"],
             b["lead_in_s"], b["tail_s"], b["offset_s"], b["duck"], b["swell_db"], [list(level) for level in b["levels"]])
            for b in mu.beds(score, part, tracks)]


def sound_signature(work: dict, part: dict) -> list:
    """What the soundscape adds to a mix: the ambiences and events that are heard at the current stance, and the
    recordings they use. A part without sound, or with the sound switched off, keeps the signature it had."""
    from . import sound as sd

    return sd.signature(work, part)


def view(work: dict, part: dict) -> dict:
    """The part as the UI and agents see it: every segment with its derived state, plus production totals."""
    counts = {"spoken": 0, "ok": 0, "missing": 0, "stale": 0, "unvoiced": 0, "pending": 0, "flagged": 0, "uncertain": 0,
              "heard": 0, "follow_up": 0, "muted": 0, "tag_rule": 0, "exceptions": 0, "thoughts": 0, "brackets": 0}
    segments = []
    skipping = (work.get("settings") or {}).get("speaker_tags") == "skip"
    for seg in part["segments"]:
        info = state(work, seg, part.get("paths"))
        # what is not heard, and why: muted by hand, skipped by the work's rule, or an exception to it (ADR-0018)
        if info.get("why") == "muted":
            counts["muted"] += 1
        elif info.get("why") == "tag-rule":
            counts["tag_rule"] += 1
        if skipping and seg.get("role") == "tag" and seg.get("speak") and not seg.get("silent"):
            counts["exceptions"] += 1
        if seg.get("role") == "thought":
            counts["thoughts"] += 1
        if info["state"] != "silent":
            counts["spoken"] += 1
            counts[info["state"]] = counts.get(info["state"], 0) + 1
            if info["state"] == "ok" and info.get("level") in {"warn", "fail"}:
                counts["flagged"] += 1
            if info["state"] == "ok" and info.get("heard"):
                counts["heard"] += 1
                counts["follow_up"] += info["heard"] != "good"
            if seg.get("role") == "speech" and (seg.get("speaker") is None or float(seg.get("confidence") or 1.0) < 0.7) and "speaker" not in (seg.get("locked") or []):
                counts["uncertain"] += 1
            if br.has_brackets(seg, work):
                counts["brackets"] += 1  # still read as written: a listener hears no bracket (Script -> Brackets)
        segments.append({**seg, "state": info, "spoken_text": spoken(seg) if info["state"] != "silent" else ""})
    last_cut = part["cuts"][-1] if part.get("cuts") else None
    return {**part, "segments": segments, "counts": counts,
            "cut_current": bool(last_cut and last_cut.get("signature") == cut_signature(work, part)),
            "complete": counts["spoken"] > 0 and counts["ok"] == counts["spoken"]}
