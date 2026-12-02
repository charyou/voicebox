"""Round brackets in running text, read aloud: a listener cannot hear a bracket.

A bracket does one of five jobs, and each is read differently - only in the reading form (``seg["spoken"]``); the
text, the subtitles and the exports keep every bracket as written (ADR-0011: the text is never retyped):

- ``gloss``: explains or translates the word before it ("die Itsche (Kröte)") - read as an apposition, the way a
  narrator says it ("die Itsche, eine Kröte,"); an article or "also"/"that is" may be added, nothing else;
- ``aside``: a remark of the narrator inside the sentence ("Haferschleim (Scrooge hatte den Schnupfen) auf dem
  Feuer") - its words kept, set off by pauses ("Haferschleim – Scrooge hatte den Schnupfen – auf dem Feuer");
- ``quote``: a word quoted in brackets ("a new word (‘Shan’t!’)") - read as part of the sentence, set off by a pause;
- ``direction``: how something is said or done ("(lacht)", "(a pause)") - never read aloud;
- ``omit``: an editor's note a listener does not need (a reference, a gloss inside a character's own dialect line whose
  meaning the context makes clear) - left out.

Rules find every bracket; the assistant says what each one is and how the passage is read (text only, the passages
with brackets and nothing else); ``check`` lets a reading through only when it changes exactly what its kinds allow.
Without the assistant, or when its reading does not pass, ``render`` reads the brackets by rule: every kept bracket
between pauses, directions left out. Passages that already have takes are never changed by this module: their reading
is proposed and the author takes it (``Creator.brackets``), because a new reading form needs a new take.
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from . import store as st
from . import text as tx

KINDS = ("gloss", "aside", "quote", "direction", "omit")
KIND_WORDS = {"gloss": "explains a word", "aside": "an aside", "quote": "a quoted word", "direction": "a direction, not read",
              "omit": "left out"}
_BRACKET = re.compile(r"\(([^()\n]{1,400})\)")
_QUOTES = "\"'‘’“”„‟«»‹›"
_DIRECTION = re.compile(r"^(?:lacht|lachend|seufzt|seufzend|flüstert|flüsternd|leise|laut|räuspert sich|hustet|pause|kurze pause|lange pause|"
                        r"laughs|laughing|sighs|sighing|whispers|whispering|softly|loudly|pause|a pause|beat|clears (?:his|her|their) throat)\.?$", re.IGNORECASE)
# what a gloss may add to be said naturally ("die Itsche, eine Kröte"; "the toad, that is a frog")
FUNCTION_WORDS = frozenset(["der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "eines", "also", "nämlich", "heißt", "oder", "sprich", "a", "an", "the", "that", "is", "i", "e", "ie", "namely", "or", "meaning"])
MAX_ADDED = 3     # words a gloss may add
BATCH = 40        # passages per assistant call


def find(text: str) -> list[dict]:
    """The round brackets of a passage: ``{start, end, inner}`` (the whole "(...)" spans start-end)."""
    return [{"start": m.start(), "end": m.end(), "inner": m.group(1).strip()} for m in _BRACKET.finditer(text or "") if m.group(1).strip()]


def source(seg: dict) -> str:
    """What a passage's brackets are read from: its own reading form when it has one ("Ess Bahn"), else its text."""
    return seg.get("spoken") or seg.get("text") or ""


def has_brackets(seg: dict, work: dict | None = None) -> bool:
    """A heard passage that would read round brackets as written. Script lines never do (their brackets are stage
    directions and already left out), nor stage directions, headings or muted passages."""
    return (seg.get("kind") != "line" and seg.get("role") not in {"stage", "heading"} and bool(find(source(seg)))
            and st.is_spoken(seg, work))


def guess(text: str, bracket: dict) -> str:
    """The kind of a bracket by rule (used without the assistant): a quoted word, a known direction, a short gloss
    right after a word, otherwise an aside."""
    inner = bracket["inner"]
    if inner[:1] in _QUOTES:
        return "quote"
    if _DIRECTION.match(inner):
        return "direction"
    before = text[: bracket["start"]].rstrip()
    if len(inner.split()) <= 3 and not re.search(r"[.!?;:,]", inner) and before[-1:].isalpha():
        return "gloss"
    return "aside"


def render(text: str, kinds: list[str]) -> str:
    """The passage read by rule: a kept bracket between pauses (dashes, which the reading form turns into pauses), a
    direction or an omitted note left out."""
    out, cursor = [], 0
    for bracket, kind in zip(find(text), kinds, strict=False):
        out.append(text[cursor: bracket["start"]])
        out.append(" " if kind in {"direction", "omit"} else f" – {bracket['inner']} – ")
        cursor = bracket["end"]
    out.append(text[cursor:])
    reading = "".join(out)
    reading = re.sub(r"\s*–\s*([,.;:!?])", r"\1", reading)  # "Minister – , keiner" -> "Minister, keiner"
    reading = re.sub(r"([.!?])[.,;:]", r"\1", reading)
    reading = re.sub(r"\(\s*\)", "", reading)
    reading = re.sub(r"\s+([,.;:!?])", r"\1", reading)
    return re.sub(r"\s{2,}", " ", reading).strip()


def _tokens(text: str) -> list[str]:
    return [w.strip("'’‘") for w in re.findall(r"[\w'’‘]+", text.lower()) if w.strip("'’‘")]


def check(text: str, reading: str, kinds: list[str]) -> bool:
    """Whether a reading changes exactly what its kinds allow: every word outside the brackets as written and in order;
    a gloss, an aside and a quote keep their words (a gloss may add up to three small words: an article, "also", "that
    is"); a direction and an omitted note are gone. Numbers may be spelled out; nothing else may change."""
    brackets = find(text)
    if len(kinds) != len(brackets) or any(k not in KINDS for k in kinds) or not reading.strip():
        return False
    expected, cursor = [], 0
    for bracket, kind in zip(brackets, kinds, strict=True):
        expected.extend(_tokens(text[cursor: bracket["start"]]))
        if kind not in {"direction", "omit"}:
            expected.extend(_tokens(bracket["inner"]))
        cursor = bracket["end"]
    expected.extend(_tokens(text[cursor:]))
    said = _tokens(reading)
    added, allowed = 0, MAX_ADDED * kinds.count("gloss")
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, expected, said, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag == "delete":
            return False
        if tag == "replace" and all(any(ch.isdigit() for ch in token) for token in expected[i1:i2]):
            continue  # "15:12" read as "fünfzehn Uhr zwölf"
        if tag == "replace":
            return False
        new = said[j1:j2]
        if any(token not in FUNCTION_WORDS for token in new):
            return False
        added += len(new)
    return added <= allowed and "(" not in reading and ")" not in reading


def reading_form(text: str, kind: str, reading: str) -> str:
    """What the speech model is given: the reading, cleaned the way every text is (quote marks, capitals, dashes)."""
    return tx.spoken_text(reading, kind or "prose")[:1200]


INSTRUCTIONS = """You prepare passages of a book for an audio production. A listener cannot hear a round bracket, so
for every bracket decide what it is and write how the whole passage is read aloud.

Kinds:
- "gloss": it explains or translates the word right before it (an old or dialect word: "Itsche (Kröte)"). Read it as
  an apposition, the way a narrator would say it: "die Itsche, eine Kröte,". You may add an article or "also" /
  "that is" (at most three small words), nothing else.
- "aside": a remark of the narrator or the author inside the sentence ("Haferschleim (Scrooge hatte den Schnupfen) auf
  dem Feuer"). Keep its words exactly; set it off with dashes so it is heard as an aside: "Haferschleim – Scrooge hatte
  den Schnupfen – auf dem Feuer".
- "quote": a word or phrase quoted in brackets. Read it as part of the sentence, set off with a dash or comma.
- "direction": how something is said or done ("(lacht)", "(a pause)"). Never read aloud: leave it out.
- "omit": an editor's note a listener does not need (a reference, a year an editor added). Inside a character's own
  speech a gloss is the editor's word, not the character's: read it as an aside, or omit it where the context makes
  the word clear.

Rules: every word outside the brackets stays exactly as written and in the same order - do not improve, shorten,
modernise or translate anything. Keep the punctuation natural. No brackets in your reading.
Reply as JSON: {"passages": [{"n": <number>, "brackets": [<one kind per bracket, in order>], "say": "the whole passage
as it is read aloud"}]}"""


def prompt(work: dict, items: list[dict]) -> str:
    language = work.get("language") or "en"
    lines = [f"WORK: {work.get('title') or ''} (language: {language})", "PASSAGES:"]
    for n, item in enumerate(items, start=1):
        who = "narration" if item["role"] not in {"speech", "thought"} else f"{item['role']} of {item.get('speaker') or 'a character'}"
        lines.append(f"[{n}] {who} | {' '.join((item['text'] or '').split())}")
    return "\n".join(lines)


def propose(assistant: Any, work: dict, items: list[dict], *, log=lambda message: None) -> dict[str, dict]:
    """A reading for each passage ``{id, text, kind, role, speaker}``: ``{id: {kinds, reading, spoken, by}}``. The
    assistant's when it is ready and its answer passes ``check``; the rules' otherwise."""
    out: dict[str, dict] = {}
    asked: dict[str, dict] = {}
    if assistant is not None and items:
        try:
            ready = bool(assistant.status().get("ready"))
        except Exception:  # noqa: BLE001 - no assistant: the rules read the brackets
            ready = False
        for k in range(0, len(items), BATCH) if ready else ():
            batch = items[k: k + BATCH]
            try:
                reply = assistant.json("brackets", INSTRUCTIONS, prompt(work, batch), ("passages",))
            except Exception as error:  # noqa: BLE001 - the rules take over
                log(f"The assistant could not read the brackets ({error}); the rules read them.")
                break
            passages = reply.get("passages") if isinstance(reply, dict) else None
            for raw in passages if isinstance(passages, list) else []:
                if not isinstance(raw, dict):
                    continue
                try:
                    n = int(raw.get("n")) - 1
                except (TypeError, ValueError):
                    continue
                if 0 <= n < len(batch):
                    asked[batch[n]["id"]] = raw
    for entry in items:
        text, found = entry["text"] or "", find(entry["text"] or "")
        raw = asked.get(entry["id"]) or {}
        kinds = [str(k) for k in raw["brackets"]] if isinstance(raw.get("brackets"), list) else []
        if len(kinds) != len(found) or any(k not in KINDS for k in kinds):
            kinds = [guess(text, b) for b in found]  # the assistant's kinds are kept when they fit, even if its reading does not
        say = re.sub(r"\s+", " ", str(raw.get("say") or "")).strip()
        by = "assistant" if say and check(text, say, kinds) else "rules"
        if by == "rules":
            say = render(text, kinds)
        out[entry["id"]] = {"kinds": kinds, "reading": say, "spoken": reading_form(text, entry.get("kind") or "prose", say), "by": by}
    return out


def item(seg: dict, work: dict) -> dict:
    speaker = st.character(work, seg.get("speaker")) if seg.get("speaker") else None
    return {"id": seg["id"], "text": source(seg), "kind": seg.get("kind") or "prose", "role": seg.get("role") or "narration",
            "speaker": (speaker or {}).get("name")}


def apply(seg: dict, reading: dict) -> None:
    """A passage reads its brackets as proposed: its reading form, what each bracket is and who decided."""
    seg["spoken"] = reading["spoken"] or None
    seg["brackets"] = {"kinds": reading["kinds"], "by": reading["by"], "of": seg.get("text") or ""}


def kept(seg: dict, text: str) -> bool:
    """Whether a passage's bracket reading still belongs to its words (a new interpretation keeps it then: its takes
    were made from it)."""
    return bool(seg.get("brackets")) and seg["brackets"].get("of") == text and bool(seg.get("spoken"))
