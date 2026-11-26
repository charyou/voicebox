"""Intake: an untidy imported text -> a clean text, without changing a word.

Text copied from a PDF, an e-book or a word processor arrives with lines broken mid-sentence, words hyphenated at
the line end, page numbers and running heads between the paragraphs, invisible characters, and speakers written in
a dozen ways ("ANNA" on its own line, "Anna - Hallo", "[Anna] Hallo"). ``text.atomize`` reads tidy text well; this
module makes the text tidy first.

The cleaning is a **recipe**: a short list of deterministic operations, each configured with patterns. The assistant
may write the recipe (it sees a diagnosis and samples and can write its own regular expressions for an unusual
format); without the assistant a default recipe is built from the diagnosis. Either way the recipe is executed here,
and every operation is checked against the one rule that matters:

* **the words do not change.** Operations that only touch layout (``unwrap``, ``speaker_lines``, ``replace``,
  ``clean_characters``) must leave the sequence of words exactly as it was (compared after Unicode compatibility
  normalisation); an operation that would change a word is rejected as a whole and the rejection is reported.
* ``join_hyphenated`` joins a word that a line break split ("Sil-/ben" -> "Silben"); the letters stay the same, and
  where the text gives no evidence that the joined word is right, the join is listed for review.
* ``drop_lines`` removes whole lines that are not part of the text (page numbers, running heads). It is bounded,
  every removed line is listed, and lines that contain words are listed for review.

Every change that is not certain is an *item* with a stable key; the author can keep the original for any item, and
the recipe is run again with that exception. The raw text is kept (``part["source"]``), so tidying can always be
redone or undone. Pure standard library.
"""

from __future__ import annotations

import collections
import hashlib
import itertools
import re
import unicodedata
from typing import Any

from . import text as tx

OPS = ("clean_characters", "drop_lines", "join_hyphenated", "speaker_lines", "replace", "unwrap")
MAX_DROP_SHARE = 0.04       # at most this share of the letters may be removed as page furniture
MAX_DROPPED_LINE = 120      # a removed line is short: a page number, a running head
MAX_PATTERN = 400
MAX_OPS = 12
_LINE_END = ".!?…:;\"'”’»«)]"
_INVISIBLE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
_PAGE_NUMBER = r"^\s*(?:[-–—]\s*)?(?:(?:Seite|Page|S\.|p\.)\s*)?\d{1,4}(?:\s*(?:/|von|of)\s*\d{1,4})?(?:\s*[-–—])?\s*$"
_HYPHEN_END = re.compile(r"(\w+)-$")
_BLOCK_LABEL = (r"^\s*(?P<name>[A-ZÄÖÜÀ-Þ][A-ZÄÖÜÀ-Þ0-9.'\- ]{0,30}[A-ZÄÖÜÀ-Þ0-9.])\s*(?:\((?P<aside>[^)]{1,80})\))?\s*:?\s*$")
_INLINE_SHAPES = {
    # a speaker followed by a dash instead of a colon: "Anna – Hallo", "ANNA - Hallo"
    "dash": r"^\s*(?P<name>[A-ZÄÖÜÀ-Þ][\wÀ-ɏ'.]{1,20}(?: [A-ZÄÖÜÀ-Þ][\wÀ-ɏ'.]{1,20})?)\s*(?:\((?P<aside>[^)]{1,80})\))?\s+[–—-]\s+(?=\S)",
    # a speaker in brackets without a colon: "[Anna] Hallo"
    "bracket": r"^\s*\[(?P<name>[^\]\[]{1,30})\]\s*(?:\((?P<aside>[^)]{1,80})\))?\s+(?=\S)",
    # a speaker in capitals followed by a full stop, as in printed plays: "ANNA. Hallo"
    "caps_stop": r"^\s*(?P<name>[A-ZÄÖÜÀ-Þ]{2,}(?: [A-ZÄÖÜÀ-Þ]{2,})?)\s*(?:\((?P<aside>[^)]{1,80})\))?\.\s+(?=\S)",
}


class RecipeError(ValueError):
    pass


# ── comparison ───────────────────────────────────────────────────────────


def _norm(text: str) -> str:
    """What two texts are compared by: compatibility forms unified (ligatures, wide forms), format characters gone."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def words(text: str) -> list[str]:
    return re.findall(r"\w+", _norm(text))


def letters(text: str) -> str:
    return "".join(words(text))


def _key(op: str, before: str, context: str) -> str:
    return f"{op}:{hashlib.sha1(f'{before}|{context}'.encode()).hexdigest()[:10]}"


def _ends_sentence(line: str) -> bool:
    return bool(line) and line.rstrip()[-1:] in _LINE_END


# ── diagnosis ────────────────────────────────────────────────────────────


def diagnose(raw: str) -> dict:
    """What is untidy about a text. ``issues`` is empty for a text that ``text.atomize`` reads well as it is."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    body = [line for line in lines if line.strip()]
    issues: list[dict] = []

    def issue(code: str, count: int, examples: list[str], **extra: Any) -> None:
        if count:
            issues.append({"code": code, "count": count, "examples": [e[:140] for e in examples[:6]], **extra})

    invisible = _INVISIBLE.findall(text) + [ch for ch in text if ch in _LIGATURES]
    issue("characters", len(invisible), [repr(ch) for ch in dict.fromkeys(invisible)])

    page = [line for line in body if re.match(_PAGE_NUMBER, line)]
    issue("page_numbers", len(page), page)

    # running heads and feet: the same short line on every page, often with the page number in it
    shapes = collections.Counter(re.sub(r"\d+", "#", line.strip()) for line in body if 3 <= len(line.strip()) <= 80)
    running = [shape for shape, n in shapes.items() if n >= 3 and n >= len(body) / 60 and not re.match(_PAGE_NUMBER, shape.replace("#", "1"))
               and not re.match(r"^\s*\S{1,40}\s*:\s*$", shape) and re.search(r"[^\W\d_]", shape) and not tx._SCRIPT_LINE.match(shape)]
    issue("running_lines", sum(shapes[shape] for shape in running), running, lines=running[:12])

    hyphenated = [(a, b) for a, b in itertools.pairwise(lines) if _HYPHEN_END.search(a.rstrip()) and b.strip()[:1].isalpha()]
    issue("hyphenation", len(hyphenated), [f"{a.strip()[-30:]} / {b.strip()[:20]}" for a, b in hyphenated])

    if len(body) >= 6:
        unfinished = sum(1 for line in body[:-1] if not _ends_sentence(line)) / (len(body) - 1)
        blank_between = sum(1 for k in range(1, len(lines) - 1) if not lines[k].strip() and lines[k - 1].strip()
                            and not _ends_sentence(lines[k - 1]) and lines[k + 1].strip()[:1].islower())
        if blank_between >= 3:
            issue("blank_line_wraps", blank_between, [line for line in body if not _ends_sentence(line)][:3])
        elif "\n\n" not in text.strip() and unfinished >= 0.25 or ("\n\n" in text and _wrapped_inside_paragraphs(text)):
            issue("hard_wraps", sum(1 for line in body[:-1] if not _ends_sentence(line)), [line for line in body if not _ends_sentence(line)][:3])

    speakers = find_speaker_shape(text)
    if speakers:
        issue("speaker_format", speakers["count"], speakers["examples"], shape=speakers["shape"], names=speakers["names"],
              pattern=speakers["pattern"], layout=speakers["layout"])
    return {"lines": len(lines), "chars": len(text), "issues": issues,
            "script": tx.looks_like_script(tx.normalise(text)), "language": tx.detect_language(text)}


def _wrapped_inside_paragraphs(text: str) -> bool:
    """Paragraphs separated by blank lines whose inner lines are broken mid-sentence (most of them)."""
    inner = [line for block in text.split("\n\n") for line in block.split("\n")[:-1] if line.strip()]
    return len(inner) >= 6 and sum(1 for line in inner if not _ends_sentence(line)) / len(inner) >= 0.6


def find_speaker_shape(text: str) -> dict | None:
    """A way of writing speakers that ``text.atomize`` does not read (it reads ``NAME: words``)."""
    lines = text.split("\n")
    body = [line for line in lines if line.strip()]
    if len(body) < 4 or tx.looks_like_script(tx.normalise(text)):
        return None
    best = None
    block = re.compile(_BLOCK_LABEL)
    labels = [k for k, line in enumerate(lines) if block.match(line) and not tx._HEADING.match(line)
              and k + 1 < len(lines) and lines[k + 1].strip() and not block.match(lines[k + 1])]
    names = collections.Counter(block.match(lines[k]).group("name").strip() for k in labels)
    if len(labels) >= 3 and sum(1 for n in names.values() if n >= 2) >= 2:
        best = {"shape": "block", "layout": "block", "pattern": _BLOCK_LABEL, "count": len(labels), "names": [n for n, _ in names.most_common(8)],
                "examples": [f"{lines[k].strip()} / {lines[k + 1].strip()[:40]}" for k in labels[:4]]}
    for shape, pattern in _INLINE_SHAPES.items():
        compiled = re.compile(pattern)
        hits = [m for m in (compiled.match(line) for line in body) if m]
        found = collections.Counter(m.group("name").strip() for m in hits)
        if len(hits) >= 3 and len(hits) >= 0.3 * len(body) and sum(1 for n in found.values() if n >= 2) >= 2 and len(found) <= 12 \
                and (best is None or len(hits) > best["count"]):
            best = {"shape": shape, "layout": "inline", "pattern": pattern, "count": len(hits), "names": [n for n, _ in found.most_common(8)],
                    "examples": [m.string.strip()[:60] for m in hits[:4]]}
    return best


def default_recipe(diagnosis: dict) -> list[dict]:
    """The recipe for what the diagnosis found, when no assistant writes one."""
    codes = {i["code"]: i for i in diagnosis.get("issues", [])}
    ops: list[dict] = []
    if "characters" in codes:
        ops.append({"op": "clean_characters"})
    if "page_numbers" in codes:
        ops.append({"op": "drop_lines", "pattern": _PAGE_NUMBER, "why": "page numbers"})
    if "running_lines" in codes:
        exact = "|".join(re.escape(line).replace("\\#", "#").replace("#", r"\d+") for line in codes["running_lines"].get("lines", [])[:12])
        if exact:
            ops.append({"op": "drop_lines", "pattern": rf"^\s*(?:{exact})\s*$", "why": "lines repeated on every page"})
    if "hyphenation" in codes:
        ops.append({"op": "join_hyphenated"})
    if "speaker_format" in codes:
        found = codes["speaker_format"]
        ops.append({"op": "speaker_lines", "pattern": found["pattern"], "layout": found["layout"]})
    if "blank_line_wraps" in codes or "hard_wraps" in codes:
        ops.append({"op": "unwrap", "blank_lines": "wrap" if "blank_line_wraps" in codes else "paragraph"})
    return ops


# ── the recipe ───────────────────────────────────────────────────────────


def normalise_recipe(raw: Any) -> tuple[list[dict], list[str]]:
    """A recipe from the assistant (or the author): known operations, compiled patterns, bounded. Returns the
    operations and the problems with the ones that were dropped."""
    ops, problems = [], []
    for entry in (raw if isinstance(raw, list) else [])[:MAX_OPS]:
        if not isinstance(entry, dict) or entry.get("op") not in OPS:
            problems.append(f"unknown operation {entry.get('op') if isinstance(entry, dict) else entry!r}")
            continue
        op = {"op": entry["op"]}
        if entry["op"] in {"drop_lines", "speaker_lines", "replace"}:
            pattern = str(entry.get("pattern") or "")
            if not pattern or len(pattern) > MAX_PATTERN:
                problems.append(f"{entry['op']}: a pattern of 1-{MAX_PATTERN} characters is needed")
                continue
            try:
                compiled = re.compile(pattern, re.MULTILINE)
            except re.error as error:
                problems.append(f"{entry['op']}: the pattern does not compile ({error})")
                continue
            if entry["op"] == "speaker_lines" and "name" not in compiled.groupindex:
                problems.append("speaker_lines: the pattern needs a named group (?P<name>...)")
                continue
            op["pattern"] = pattern
        if entry["op"] == "speaker_lines":
            op["layout"] = "block" if entry.get("layout") == "block" else "inline"
        if entry["op"] == "replace":
            op["with"] = str(entry.get("with") or "")[:200]
        if entry["op"] == "unwrap":
            op["blank_lines"] = "wrap" if entry.get("blank_lines") == "wrap" else "paragraph"
        if entry.get("why"):
            op["why"] = str(entry["why"])[:160]
        ops.append(op)
    order = {name: k for k, name in enumerate(OPS)}
    return sorted(ops, key=lambda op: order[op["op"]]), problems  # layout operations last: they see the clean lines


def run(raw: str, recipe: list[dict], keep: list[str] | tuple = ()) -> dict:
    """Execute a recipe on the raw text. ``keep``: keys of items whose original stays.

    Returns ``{"text", "items", "applied", "rejected", "summary", "words_ok"}``; ``items`` are the changes that are
    not certain or that remove words (each with ``key``, ``op``, ``before``, ``after``, ``context``, ``sure``, ``kept``).
    """
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    keep = set(keep)
    items: list[dict] = []
    applied: list[dict] = []
    rejected: list[dict] = []
    summary: collections.Counter = collections.Counter()
    source_letters = len(letters(text))
    for op in recipe:
        try:
            after, found, count = _OPERATIONS[op["op"]](text, op, keep)
        except RecipeError as error:
            rejected.append({**op, "reason": str(error)})
            continue
        if op["op"] in {"clean_characters", "speaker_lines", "replace", "unwrap"} and words(after) != words(text):
            rejected.append({**op, "reason": _word_change(text, after)})
            continue
        if op["op"] == "join_hyphenated" and letters(after) != letters(text):
            rejected.append({**op, "reason": "the letters would change"})
            continue
        if op["op"] == "drop_lines":
            removed = len(letters(text)) - len(letters(after))
            if removed > max(MAX_DROP_SHARE * source_letters, min(400, 0.25 * source_letters)):
                rejected.append({**op, "reason": f"it would remove {removed} letters - far more than page furniture"})
                continue
        text = after
        items.extend(found)
        if count:
            applied.append({**op, "count": count})
            summary[op["op"]] += count
    final = tx.normalise(text)
    return {"text": final, "items": items, "applied": applied, "rejected": rejected, "summary": dict(summary)}


def _word_change(before: str, after: str) -> str:
    a, b = words(before), words(after)
    for k, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return f"it would change the words: '{' '.join(a[max(0, k - 2): k + 3])}' -> '{' '.join(b[max(0, k - 2): k + 3])}'"
    return f"it would change the number of words ({len(a)} -> {len(b)})"


def _clean_characters(text: str, op: dict, keep: set) -> tuple[str, list, int]:
    count = len(_INVISIBLE.findall(text)) + sum(text.count(ch) for ch in _LIGATURES)
    text = _INVISIBLE.sub("", text)
    for ligature, plain in _LIGATURES.items():
        text = text.replace(ligature, plain)
    return text.replace(" ", " "), [], count


def _drop_lines(text: str, op: dict, keep: set) -> tuple[str, list, int]:
    pattern = re.compile(op["pattern"])
    out, items, count = [], [], 0
    lines = text.split("\n")
    for k, line in enumerate(lines):
        if line.strip() and pattern.search(line):
            if len(line.strip()) > MAX_DROPPED_LINE:
                raise RecipeError(f"the pattern matches a long line of text: '{line.strip()[:60]}...'")
            context = f"{lines[k - 1].strip()[-30:] if k else ''} | {lines[k + 1].strip()[:30] if k + 1 < len(lines) else ''}"
            key = _key("drop", line.strip(), context + str(k))
            has_words = bool(re.search(r"[^\W\d_]{2,}", line))
            if key in keep:
                items.append({"key": key, "op": "drop_lines", "before": line.strip(), "after": "", "context": context, "sure": False, "kept": True,
                              "why": op.get("why", "")})
                out.append(line)
                continue
            if has_words:
                items.append({"key": key, "op": "drop_lines", "before": line.strip(), "after": "", "context": context, "sure": False, "kept": False,
                              "why": op.get("why", "")})
            count += 1
            continue
        out.append(line)
    return "\n".join(out), items, count


def _join_hyphenated(text: str, op: dict, keep: set) -> tuple[str, list, int]:
    """Join a word split at a line end. Evidence from the text itself decides whether the hyphen goes."""
    vocabulary = collections.Counter(w.lower() for w in re.findall(r"\w+", text))
    hyphenated_forms = collections.Counter(m.lower() for m in re.findall(r"\b\w+-\w+\b", text))
    lines = text.split("\n")
    out: list[str] = []
    items, count = [], 0
    k = 0
    while k < len(lines):
        line = lines[k]
        match = _HYPHEN_END.search(line.rstrip())
        nxt = lines[k + 1] if k + 1 < len(lines) else ""
        if match and nxt.strip()[:1].isalpha() and not _starts_speech(nxt):
            head = match.group(1)
            first = re.match(r"\s*(\w+(?:-\w+)*)(.*)$", nxt)  # "Nord-" + "Süd-Verkehr"
            tail, rest = (first.group(1), first.group(2)) if first else ("", nxt)
            joined, keep_form = f"{head}{tail}", f"{head}-{tail}"
            capital = tail[:1].isupper()
            if capital:
                result, sure = keep_form, True  # "Max-/Planck", "Nord-/Süd": a real hyphen
            elif hyphenated_forms[keep_form.lower()] and not vocabulary[joined.lower()]:
                result, sure = keep_form, True  # the text writes it with a hyphen elsewhere
            else:
                result, sure = joined, bool(vocabulary[joined.lower()])  # evidence: the joined word occurs elsewhere
            context = f"{line.strip()[-40:]} / {nxt.strip()[:30]}"
            key = _key("hyphen", f"{head}-{tail}", context)
            alternative = keep_form if result == joined else joined
            if key in keep:  # the author chose the other form
                result, alternative = alternative, result
            if not sure or key in keep:
                items.append({"key": key, "op": "join_hyphenated", "before": f"{head}-⏎{tail}", "after": result, "context": context, "sure": sure,
                              "kept": key in keep, "alternative": alternative})
            prefix = line.rstrip()[: match.start()]
            # the word moves up, the rest of the next line stays where it was: line lengths still tell where
            # paragraphs end (unwrap), and the next line may end in a split word of its own
            short_tail = not re.search(r"\w", rest) and len(rest.strip()) <= 3
            out.append(f"{prefix}{result}{rest.strip() if short_tail else ''}")
            if short_tail:
                k += 2
            else:
                lines[k + 1] = rest.strip()
                k += 1
            count += 1
            continue
        out.append(line)
        k += 1
    return "\n".join(out), items, count


def _starts_speech(line: str) -> bool:
    """A line that opens a new speech or a heading: a hyphen before it is an interruption, not a split word."""
    match = tx._SCRIPT_LINE.match(line)
    return bool((match and tx._plausible_name(match.group("name"))) or re.match(_BLOCK_LABEL, line) or tx._HEADING.match(line))


def _speaker_lines(text: str, op: dict, keep: set) -> tuple[str, list, int]:
    """Rewrite speakers into the form the reader knows (``Name: words``, ``Name (aside): words``)."""
    pattern = re.compile(op["pattern"])
    lines = text.split("\n")
    out, count, k = [], 0, 0
    while k < len(lines):
        line = lines[k]
        match = pattern.match(line)
        if match and op["layout"] == "block" and not tx._HEADING.match(line):
            body, j = [], k + 1
            while j < len(lines) and lines[j].strip() and not pattern.match(lines[j]):
                body.append(lines[j].strip())
                j += 1
            if body:
                out.append(f"{_label(match)}: {' '.join(body)}")
                count += 1
                k = j
                continue
        elif match and op["layout"] == "inline":
            rest = line[match.end():].lstrip(" :–—-")
            if rest.strip():
                out.append(f"{_label(match)}: {rest.strip()}")
                count += 1
                k += 1
                continue
        out.append(line)
        k += 1
    result = "\n".join(out)
    if count:
        # a script reads one line per speech: keep a blank line only where the source had a break in the scene
        result = re.sub(r"\n{3,}", "\n\n", result)
    return result, [], count


def _label(match: re.Match) -> str:
    name = match.group("name").strip().strip("[]").strip()
    aside = (match.groupdict().get("aside") or "").strip()
    return f"{name} ({aside})" if aside else name


def _replace(text: str, op: dict, keep: set) -> tuple[str, list, int]:
    pattern = re.compile(op["pattern"], re.MULTILINE)
    count = len(pattern.findall(text))
    return pattern.sub(op.get("with", ""), text), [], count


def _unwrap(text: str, op: dict, keep: set) -> tuple[str, list, int]:
    """Lines broken mid-sentence are joined into paragraphs; paragraphs are separated by one blank line. Verse and
    script lines keep their line breaks."""
    lines = text.split("\n")
    if op.get("blank_lines") == "wrap":
        # a PDF that put a blank line after every printed line: a blank line inside a sentence is not a paragraph
        kept = []
        for k, line in enumerate(lines):
            if not line.strip() and kept and kept[-1].strip() and not _ends_sentence(kept[-1]) \
                    and k + 1 < len(lines) and lines[k + 1].strip()[:1].islower():
                continue
            kept.append(line)
        lines = kept
    text = "\n".join(lines)
    blocks = [block for block in re.split(r"\n\s*\n", text) if block.strip()]
    out, count = [], 0
    for block in blocks:
        rows = [row.strip() for row in block.split("\n") if row.strip()]
        script = sum(1 for row in rows if tx._SCRIPT_LINE.match(row)) >= max(1, len(rows) // 2)
        verse = len(rows) >= 3 and sorted(len(row) for row in rows)[len(rows) // 2] < 46 and all(_ends_sentence(row) or row[:1].isupper() for row in rows[1:])
        if script or verse or len(rows) == 1:
            out.append("\n".join(rows))
            continue
        width = sorted(len(row) for row in rows)[int(0.75 * (len(rows) - 1))]
        paragraph = [rows[0]]
        for previous, row in itertools.pairwise(rows):
            if _paragraph_break(previous, row, width):
                out.append(" ".join(paragraph))
                paragraph = [row]
            else:
                paragraph.append(row)
                count += 1
        out.append(" ".join(paragraph))
    return "\n\n".join(out), [], count


def _paragraph_break(previous: str, row: str, width: int) -> bool:
    """Whether a line break between two printed lines ends a paragraph (or a title) rather than wrapping a sentence."""
    if tx._HEADING.match(row) or tx._HEADING.match(previous):
        return True
    opens = row[:1].isupper() or row[:1] in "\"„“‚‘»«'(–—"
    if not opens:
        return False  # a sentence that runs on in lower case
    first_word = len(row.split(" ", 1)[0])
    if _ends_sentence(previous) and len(previous) + 1 + first_word <= width:
        return True  # the classic unwrap test: the next word would still have fitted, so the break was meant
    # a short line without a sentence end: a title, or the last line of a paragraph
    return len(previous) < 0.65 * width and previous.rstrip()[-1:] not in ",;:-–—"


_OPERATIONS = {"clean_characters": _clean_characters, "drop_lines": _drop_lines, "join_hyphenated": _join_hyphenated,
               "speaker_lines": _speaker_lines, "replace": _replace, "unwrap": _unwrap}


# ── the assistant's part ─────────────────────────────────────────────────

TIDY_INSTRUCTIONS = """You prepare an imported text for an audio production. The text was pasted from a PDF, an e-book or a document
and its layout may be broken. You do NOT edit the text: you write a recipe of layout operations that a program
executes. The program rejects every operation that would change a single word, so be precise rather than bold.

Operations (applied in this order, whatever order you list them in):
- {"op": "clean_characters"} - remove soft hyphens and invisible characters, resolve typographic ligatures.
- {"op": "drop_lines", "pattern": "<regex>", "why": "..."} - remove whole lines that are not part of the text: page
  numbers, running heads and feet repeated on every page, "Seite 3 von 12". The regex is matched per line. Never use it
  for headings, chapter titles or anything that belongs to the story. At most a few per cent of the text may go.
- {"op": "join_hyphenated"} - join words split by a hyphen at a line end ("Sil-" + "ben" -> "Silben"); real compounds
  keep their hyphen. The program decides each case from evidence in the text.
- {"op": "speaker_lines", "pattern": "<regex with (?P<name>...) and optionally (?P<aside>...)>", "layout": "inline" | "block"}
  - make speakers readable as "Name: words". "inline": the pattern matches the speaker at the start of the line and the
  words follow on the same line ("Anna - Hallo", "[ANNA] Hallo", "ANNA. Hallo"); everything after the match is the speech.
  "block": the pattern matches a line that holds only the speaker (screenplays: "ANNA" on its own line, the speech on the
  next lines). Use it only when the text really is a script or a dialogue with written speakers.
- {"op": "replace", "pattern": "<regex>", "with": "<replacement>", "why": "..."} - any other layout fix that leaves every
  word as it is (bullets, stray markup, a separator). Matched on the whole text, multiline.
- {"op": "unwrap", "blank_lines": "paragraph" | "wrap"} - join lines that were broken in the middle of a sentence into
  paragraphs. "wrap" when the source put a blank line after every printed line, so that a blank line is not a paragraph.
  Verse and script lines keep their line breaks.

Regular expressions are Python re syntax. Prefer specific patterns anchored with ^ and $. You see a diagnosis made by the
program (what it found and a proposed recipe) and samples of the text with line numbers; lines are shown as they are.
Keep what works in the proposal, fix what is wrong, add what it missed. If the text is fine, return an empty recipe.
If the author wrote a note, follow it.

Return a JSON object:
{"recipe": [operations], "shape": "script" | "prose" | "auto", "notes": "one or two sentences to the author: what you found and fixed"}"""


def tidy_prompt(raw: str, diagnosis: dict, proposal: list[dict], note: str = "", problems: list[str] | None = None) -> str:
    lines = raw.replace("\r\n", "\n").split("\n")
    shown: set[int] = set(range(min(60, len(lines))))
    middle = len(lines) // 2
    shown |= set(range(max(0, middle - 15), min(len(lines), middle + 15)))
    shown |= set(range(max(0, len(lines) - 12), len(lines)))
    for issue in diagnosis.get("issues", []):
        for example in issue.get("examples", [])[:3]:
            probe = example.split(" / ")[0].strip()[:30]
            for k, line in enumerate(lines):
                if probe and probe in line:
                    shown |= {k - 1, k, k + 1}
                    break
    sample, last = [], -2
    for k in sorted(n for n in shown if 0 <= n < len(lines)):
        if k != last + 1:
            sample.append("   ...")
        sample.append(f"{k + 1:5} | {lines[k][:220]}")
        last = k
    shape = "script" if diagnosis.get("script") else "prose text"
    blocks = [f"DIAGNOSIS ({diagnosis.get('lines')} lines, {diagnosis.get('chars')} characters, read as a {shape} today):"]
    for issue in diagnosis.get("issues", []) or [{"code": "nothing found", "count": 0, "examples": []}]:
        blocks.append(f"- {issue['code']}: {issue['count']}" + (f" e.g. {issue['examples'][:3]}" if issue.get("examples") else "")
                      + (f" names {issue['names']}" if issue.get("names") else ""))
    blocks.append("PROPOSED RECIPE: " + repr(proposal))
    if problems:
        blocks.append("YOUR LAST RECIPE HAD PROBLEMS - fix them:\n" + "\n".join(f"- {p}" for p in problems))
    if note.strip():
        blocks.append(f"THE AUTHOR'S NOTE: {note.strip()}")
    blocks.append("TEXT SAMPLES:\n" + "\n".join(sample))
    return "\n".join(blocks)


def needs_tidying(diagnosis: dict) -> bool:
    return bool(diagnosis.get("issues"))


def tidy(raw: str, *, assistant=None, note: str = "", keep: list[str] | tuple = (), recipe: list[dict] | None = None,
         shape: str = "auto", ask: bool = False) -> dict:
    """Diagnose, get a recipe (given, from the assistant, or the default) and run it. Returns the record kept on the
    part: ``{"recipe", "shape", "notes", "diagnosis", "result": run(...) without the text, "by"}`` plus ``text``."""
    diagnosis = diagnose(raw)
    by = "author" if recipe is not None else "default"
    notes = ""
    problems: list[str] = []
    if recipe is None:
        recipe = default_recipe(diagnosis)
        if assistant is not None and (needs_tidying(diagnosis) or ask):
            try:
                reply = assistant.json("tidy", TIDY_INSTRUCTIONS, tidy_prompt(raw, diagnosis, recipe, note), ("recipe",))
                proposed, problems = normalise_recipe(reply.get("recipe"))
                result = run(raw, proposed, keep)
                failures = problems + [f"{r['op']}: {r['reason']}" for r in result["rejected"]]
                if failures:  # one repair round with the program's own words
                    reply = assistant.json("tidy", TIDY_INSTRUCTIONS, tidy_prompt(raw, diagnosis, proposed, note, failures), ("recipe",))
                    proposed, problems = normalise_recipe(reply.get("recipe"))
                recipe, by = proposed, "assistant"
                notes = str(reply.get("notes") or "")[:400]
                shape = reply.get("shape") if reply.get("shape") in {"script", "prose", "auto"} else shape
            except Exception as error:  # noqa: BLE001 - the default recipe still tidies the text
                notes = f"The assistant could not be asked ({str(error)[:120]}); the built-in recipe was used."
    else:
        recipe, problems = normalise_recipe(recipe)
    result = run(raw, recipe, keep)
    if any(op["op"] == "speaker_lines" for op in result["applied"]) and shape == "auto":
        shape = "script"
    text = result.pop("text")
    return {"text": text, "recipe": recipe, "shape": shape, "notes": notes, "by": by, "keep": sorted(set(keep)),
            "diagnosis": {k: v for k, v in diagnosis.items() if k != "chars"}, "problems": problems, **result}
