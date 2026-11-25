"""Verbatim text -> atoms.

The user's words are never retyped by a language model. This module cuts a text into numbered *atoms* (a quote, a
stretch of narration, a script line, a heading, a stage direction); the model only annotates atoms by number, and
every character of the source is in exactly one atom. That is what guarantees coverage without omissions or
duplicates for a whole book (``check_coverage``).

Two shapes of text are recognised:

* **script** - most lines are ``NAME: words`` (also ``[NAME]: words``, ``**NAME:** words``). The name is a
  speaker hint, parentheses on their own line are stage directions, ``# headings`` open scenes.
* **prose** - paragraphs with quotations. Quotes are cut out with a tolerant scanner; a wrong cut is harmless
  because neighbouring atoms of one speaker are joined again after annotation.

Pure standard library.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

MAX_ATOM_CHARS = 380  # about 25 s of speech: one model call, one ASR window, one comfortable retake unit
MIN_SPLIT_CHARS = 120

# Quotation marks are scanned by family, not by exact pair: pasted and scanned texts mix straight and
# typographic marks freely ("Hagrid,”), and what opens or closes is decided by where a mark stands.
DOUBLE_MARKS = set('"“”„‟«»')
SINGLE_MARKS = set("'‘’‚‹›")
_OPEN_BEFORE = set(" \t\n([{—–-/")
_CLOSE_AFTER = set(" \t\n.,;:!?)]}—–-…/")
_SCRIPT_LINE = re.compile(
    r"^\s*(?:\*\*|__)?\[?(?P<name>[A-Za-zÀ-ɏ][\wÀ-ɏ .'\-]{0,38}?)\]?"
    r"(?:\s*\((?P<aside>[^)]{1,80})\))?\s*(?:\*\*|__)?\s*[:|]\s*(?:\*\*|__)?\s*(?P<text>\S.*)$"
)
_HEADING = re.compile(r"^\s*(?:#{1,6}\s+(?P<a>.+?)\s*#*|(?P<b>(?:CHAPTER|Chapter|KAPITEL|Kapitel|SCENE|Scene|SZENE|Szene|EPISODE|Episode|Teil|TEIL|Part|PART)\b.{0,80}))\s*$")
_DIRECTION_LINE = re.compile(r"^\s*(?:\((?P<a>[^()]{1,300})\)|\[(?P<b>[^\[\]]{1,300})\]|\*(?P<c>[^*]{1,300})\*)\s*$")
_SENTENCE_END = re.compile(r"(?<=[.!?…;:])[\"'”’«»)]*\s+(?=[\"'“‘„»«(]*[A-ZÀ-Þ0-9])")
_SOFT_BREAK = re.compile(r"(?<=[,—–])\s+")
_NOT_A_NAME = {"http", "https", "note", "notes", "source", "quelle", "hinweis", "warning", "todo", "re", "ps", "p.s"}


@dataclass
class Atom:
    """One cut of the source. ``start``/``end`` index the normalised part text (``normalise``)."""

    index: int
    kind: str  # quote | prose | line | direction | heading
    text: str
    start: int
    end: int
    paragraph: int
    speaker_hint: str = ""
    aside: str = ""  # a parenthetical that followed a script name: "ANNA (whispering): ..."

    def as_dict(self) -> dict:
        return asdict(self)


def normalise(text: str) -> str:
    """The canonical form of a part's text: unix newlines, no trailing spaces, at most one blank line in a row."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("﻿", "").replace(" ", " ")
    lines = [line.rstrip() for line in text.split("\n")]
    out: list[str] = []
    for line in lines:
        if not line and (not out or not out[-1]):
            continue
        out.append(line)
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


_LINE_END = ".!?…:;\"'”’»«)]"


def _paragraphs(text: str) -> list[tuple[int, int]]:
    """Spans of paragraphs.

    Blank lines separate paragraphs (single line breaks inside one are soft wraps). A text without blank lines is
    either one paragraph per line (every line ends a sentence) or **hard-wrapped** - copied from a PDF or an e-book,
    lines broken mid-sentence at a fixed width. Hard-wrapped lines are joined; a new paragraph then starts after a
    line that ends a sentence although the next word would still have fitted on it, or before a heading.
    """
    if "\n\n" in text:
        spans: list[tuple[int, int]] = []
        position = 0
        for block in re.split(r"(\n\n)", text):
            if block and block.strip():
                lead = len(block) - len(block.lstrip())
                spans.append((position + lead, position + len(block.rstrip())))
            position += len(block)
        return spans
    lines: list[tuple[int, int]] = []
    position = 0
    for line in text.split("\n"):
        if line.strip():
            lead = len(line) - len(line.lstrip())
            lines.append((position + lead, position + len(line.rstrip())))
        position += len(line) + 1
    if len(lines) < 3:
        return lines
    body = [text[a:b] for a, b in lines]
    unfinished = sum(1 for line in body[:-1] if line[-1] not in _LINE_END) / (len(body) - 1)
    if unfinished < 0.25:
        return lines  # one paragraph (or one verse, one script line) per line
    width = sorted(len(line) for line in body)[int(0.95 * (len(body) - 1))]
    spans = []
    first = 0
    for k in range(1, len(lines) + 1):
        last_line = body[k - 1]
        # the classic unwrap test: a break is meant when the next line's first word would still have fitted
        fits = k < len(lines) and len(last_line) + 1 + len(body[k].split(" ", 1)[0]) <= width
        ends_paragraph = k == len(lines) or (
            last_line[-1] in _LINE_END and (fits or bool(_HEADING.match(body[k])))
        ) or (k - 1 == first and bool(_HEADING.match(last_line)) and len(last_line) <= 120)
        if ends_paragraph:
            spans.append((lines[first][0], lines[k - 1][1]))
            first = k
    return spans


def looks_like_script(text: str) -> bool:
    lines = [line for line in text.split("\n") if line.strip()]
    if len(lines) < 2:
        return False
    named = [m for m in (_SCRIPT_LINE.match(line) for line in lines) if m and _plausible_name(m.group("name"))]
    names = {m.group("name").strip().lower() for m in named}
    repeated = len(named) - len(names) >= 1 or len(lines) <= 4
    return len(named) >= max(2, 0.5 * len(lines)) and repeated


def _plausible_name(name: str) -> bool:
    name = name.strip()
    if not name or name.lower() in _NOT_A_NAME or len(name.split()) > 4:
        return False
    return not name.endswith((".", ","))


def primary_quote_style(text: str) -> str | None:
    """The family of marks a prose text uses for speech: ``double`` or ``single`` (the one that more often opens at
    a word start), or ``None`` when it has no quotations."""
    double = len(re.findall(r"(?:^|(?<=[\s(—–]))[\"“”„‟«»](?=\S)", text, flags=re.MULTILINE))
    single = len(re.findall(r"(?:^|(?<=[\s(—–]))['‘‚](?=[A-Za-zÀ-ɏ])", text, flags=re.MULTILINE))
    if not double and not single:
        return None
    return "single" if single > double else "double"


def _quote_spans(paragraph: str, style: str) -> list[tuple[int, int]]:
    """``(start, end)`` of quotations inside one paragraph, quote marks included."""
    marks = SINGLE_MARKS if style == "single" else DOUBLE_MARKS
    spans: list[tuple[int, int]] = []
    inside_from: int | None = None
    n = len(paragraph)
    for k, char in enumerate(paragraph):
        if char not in marks:
            continue
        before = paragraph[k - 1] if k else " "
        after = paragraph[k + 1] if k + 1 < n else " "
        if style == "single" and before.isalnum() and after.isalnum():
            continue  # an apostrophe inside a word: don't, it's
        if inside_from is None:
            if (before in _OPEN_BEFORE or k == 0) and not after.isspace():
                inside_from = k
            continue
        if not before.isspace() and (after in _CLOSE_AFTER or k + 1 == n):
            spans.append((inside_from, k + 1))
            inside_from = None
    if inside_from is not None:  # a quotation that runs on into the next paragraph has no closing mark
        spans.append((inside_from, n))
    return spans


def _split_long(text: str, limit: int = MAX_ATOM_CHARS) -> list[tuple[int, int]]:
    """Cut an overlong stretch at sentence ends (then at commas) into pieces of at most ``limit`` characters."""
    if len(text) <= limit:
        return [(0, len(text))]
    cuts = [m.end() for m in _SENTENCE_END.finditer(text)]
    pieces: list[tuple[int, int]] = []
    start = 0
    while len(text) - start > limit:
        window = [c for c in cuts if start + MIN_SPLIT_CHARS <= c <= start + limit]
        if not window:
            soft = [m.end() for m in _SOFT_BREAK.finditer(text, start + MIN_SPLIT_CHARS, start + limit)]
            space = text.rfind(" ", start + MIN_SPLIT_CHARS, start + limit)
            window = soft or ([space + 1] if space > 0 else [start + limit])
        # prefer a cut that leaves two balanced halves over the latest possible one
        remaining = len(text) - start
        target = start + (remaining // 2 if remaining <= 2 * limit else limit)
        cut = min(window, key=lambda c: abs(c - target)) if remaining <= 2 * limit else window[-1]
        pieces.append((start, cut))
        start = cut
    pieces.append((start, len(text)))
    return [(a, b) for a, b in pieces if text[a:b].strip()]


def atomize(text: str, mode: str = "auto") -> tuple[str, list[Atom]]:
    """Cut ``text`` into atoms. Returns the normalised text and the atoms (their spans index that text).

    ``mode``: ``auto`` | ``script`` | ``prose``.
    """
    text = normalise(text)
    script = looks_like_script(text) if mode == "auto" else mode == "script"
    style = None if script else primary_quote_style(text)
    atoms: list[Atom] = []

    def add(kind: str, start: int, end: int, paragraph: int, hint: str = "", aside: str = "") -> None:
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start >= end:
            return
        spoken = kind in {"quote", "prose", "line"}
        for a, b in (_split_long(text[start:end]) if spoken else [(0, end - start)]):
            piece_start, piece_end = start + a, start + b
            while piece_end > piece_start and text[piece_end - 1].isspace():
                piece_end -= 1
            atoms.append(Atom(len(atoms), kind, text[piece_start:piece_end], piece_start, piece_end, paragraph, hint, aside))

    last_speaker = ""
    for number, (p_start, p_end) in enumerate(_paragraphs(text)):
        paragraph = text[p_start:p_end]
        heading = _HEADING.match(paragraph) if "\n" not in paragraph else None
        if heading and len(paragraph) <= 120:
            add("heading", p_start, p_end, number)
            last_speaker = ""
            continue
        if script:
            offset = p_start
            for line in paragraph.split("\n"):
                line_start, line_end = offset, offset + len(line)
                offset = line_end + 1
                if not line.strip():
                    continue
                if _HEADING.match(line) and len(line) <= 120:
                    add("heading", line_start, line_end, number)
                    last_speaker = ""
                    continue
                if _DIRECTION_LINE.match(line):
                    add("direction", line_start, line_end, number)
                    continue
                match = _SCRIPT_LINE.match(line)
                if match and _plausible_name(match.group("name")):
                    last_speaker = match.group("name").strip()
                    add("line", line_start + match.start("text"), line_end, number, last_speaker, (match.group("aside") or "").strip())
                else:
                    add("line" if last_speaker else "prose", line_start, line_end, number, last_speaker)
            continue
        if style is None:
            add("prose", p_start, p_end, number)
            continue
        cursor = 0
        for q_start, q_end in _quote_spans(paragraph, style):
            add("prose", p_start + cursor, p_start + q_start, number)
            add("quote", p_start + q_start, p_start + q_end, number)
            cursor = q_end
        add("prose", p_start + cursor, p_end, number)
    return text, atoms


def check_coverage(text: str, spans: list[tuple[int, int]]) -> dict:
    """Every non-space character of ``text`` in exactly one span, in order. Returns ``{"ok", "missing", "overlap"}``."""
    missing: list[str] = []
    overlap = 0
    cursor = 0
    for start, end in sorted(spans):
        if start < cursor:
            overlap += cursor - start
            start = cursor
        gap = text[cursor:start]
        if gap.strip() and not _only_script_scaffold(gap):
            missing.append(gap.strip()[:80])
        cursor = max(cursor, end)
    tail = text[cursor:]
    if tail.strip() and not _only_script_scaffold(tail):
        missing.append(tail.strip()[:80])
    return {"ok": not missing and overlap == 0, "missing": missing, "overlap": overlap}


def _only_script_scaffold(gap: str) -> bool:
    """A gap that holds nothing but a script's speaker label ("ANNA (leise):") is not missing text."""
    return all(_SCRIPT_LABEL_ONLY.match(line) for line in gap.split("\n") if line.strip())


_SCRIPT_LABEL_ONLY = re.compile(r"^\s*(?:\*\*|__)?\[?[A-Za-zÀ-ɏ][\wÀ-ɏ .'\-]{0,38}\]?(?:\s*\([^)]{1,80}\))?\s*(?:\*\*|__)?\s*[:|]\s*(?:\*\*|__)?\s*$")

# ── what is spoken ───────────────────────────────────────────────────────

_EDGE_QUOTES = "\"'“”„‘’«»"
_CAPS_WORD = re.compile(r"\b[A-ZÀ-Þ]{2,}(?:'[A-Z]+)?\b")
_KEEP_CAPS = {"TV", "OK", "USA", "UK", "EU", "AI", "KI", "DJ", "FBI", "CIA", "NASA", "UFO", "DNA", "CEO", "PC", "ID", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII"}


def emphasised_words(text: str) -> list[str]:
    """Words a writer set in capitals for stress ("There's PLENTY of room")."""
    return [w for w in _CAPS_WORD.findall(text) if w not in _KEEP_CAPS]


def _unwrap(text: str) -> str:
    """Line breaks inside a passage: a wrapped prose line simply runs on; a verse line (short, no punctuation at its
    end) gets the small pause its line break stands for."""
    if "\n" not in text:
        return text
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    # verse: at least three short lines that each begin with a capital; a fragment of wrapped prose rarely does
    verse = (len(lines) >= 3 and sorted(len(line) for line in lines)[len(lines) // 2] < 46
             and all(line[:1].isupper() or not line[:1].isalpha() for line in lines[1:]))
    out = lines[0]
    for line in lines[1:]:
        joiner = ", " if verse and out[-1:].isalnum() else " "
        out = f"{out}{joiner}{line}"
    return out


def spoken_text(text: str, kind: str = "prose") -> str:
    """What the speech model is given for a segment.

    The source stays verbatim in the document; this is its reading form: surrounding quote marks dropped, capitals
    used for stress lowered (the stress goes into the direction instead - a speech model spells capitals out or
    shouts them), dashes turned into pauses, inline stage directions removed.
    """
    out = text.strip()
    if kind == "heading":
        out = re.sub(r"^#{1,6}\s*|\s*#+$", "", out)
        if out.upper() == out:  # a title set in capitals is still a title, not a shout
            out = re.sub(r"[A-Za-zÀ-ɏ']+", lambda m: m.group(0) if m.group(0) in _KEEP_CAPS else m.group(0).capitalize(), out)
        return out.strip()
    if kind == "direction":
        return ""
    out = _unwrap(out)
    if kind == "quote":
        out = out.strip(_EDGE_QUOTES + " ")
    out = re.sub(r"[\"“”„‟«»]", "", out)  # quotation marks carry no sound (nested or stray)
    out = re.sub(r"\s*\((?:[^()]{1,120})\)\s*", " ", out) if kind == "line" else out
    out = re.sub(r"\[(?:[^\[\]]{1,80})\]", " ", out)
    out = re.sub(r"(?<!\w)[*_]{1,2}(\S(?:.*?\S)?)[*_]{1,2}(?!\w)", r"\1", out)

    def lower(match: re.Match) -> str:
        word = match.group(0)
        if word in _KEEP_CAPS:
            return word
        start = match.start()
        sentence_start = start == 0 or out[:start].rstrip()[-1:] in ".!?…"
        return word.capitalize() if sentence_start or word == "I" else word.lower()

    out = _CAPS_WORD.sub(lower, out)
    out = re.sub(r"(?<=\w)–(?=\w)", "-", out)  # "arm–chair": a typographic hyphen, not a pause
    out = re.sub(r"\s*—\s*|\s+–\s+", " – ", out)  # a dash between words reads as a pause
    out = re.sub(r"(?<=\w)-{2,}(?=\w)", " – ", out)
    out = re.sub(r"^\s*–\s*|\s*–\s*$", "", out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    if kind == "quote":
        out = out.strip("'‘’ ")
        if out.endswith((",", ";", ":")):  # "Have some wine," - the tag follows as its own take, the line itself ends
            out = out[:-1] + "."
    return out


def detect_language(text: str) -> str:
    """A coarse ``de`` / ``en`` guess from function words (enough to choose voices and the speech language)."""
    words = re.findall(r"[a-zäöüß]+", text.lower()[:6000])
    german = sum(w in _GERMAN for w in words) + 2 * sum(1 for w in words if any(c in w for c in "äöüß"))
    english = sum(w in _ENGLISH for w in words)
    return "de" if german > english else "en"


_GERMAN = {"der", "die", "das", "und", "ist", "nicht", "ich", "du", "er", "sie", "es", "wir", "ihr", "ein", "eine", "einen", "dem", "den", "des", "mit", "auf", "für", "von", "zu", "im", "am", "auch", "aber", "wie", "was", "wenn", "dann", "noch", "nur", "schon", "sehr", "hat", "war", "sind", "wird", "kann", "doch", "mal", "hier", "mir", "dir", "mich", "dich", "sich", "als", "bei", "nach", "aus", "um", "oder", "weil", "dass", "sein", "mein", "kein"}
_ENGLISH = {"the", "and", "is", "not", "you", "he", "she", "it", "we", "they", "a", "an", "of", "to", "in", "on", "for", "with", "that", "this", "was", "were", "are", "be", "have", "has", "had", "but", "or", "as", "at", "by", "from", "what", "when", "then", "just", "very", "can", "will", "would", "there", "their", "my", "your", "me", "him", "her", "his", "our", "if", "so", "no", "do", "did", "said"}
