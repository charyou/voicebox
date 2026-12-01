"""A book from a file: its pieces in reading order, what each piece is, and what kind of book it is.

Formats only differ in how text and structure are extracted (``read_epub``, ``read_html``, ``read_text``); everything
after that is shared (``structure``): which pieces belong to the story and which are front or back matter, whether
the book is one continuous story (a *novel*) or a *collection* of independent ones, and the repairs an e-book needs
before anybody reads it aloud. Every decision carries a reason, nothing is dropped - an excluded piece keeps its
text and can be included later - and every repair of the text is listed so it can be checked (ADR-0018).

What is repaired: drop caps that an e-book set as images (``<img/>s war einmal`` - the letter is only in the
picture). The missing letter is found from the book itself: each image is one letter, and the letter that turns
the most fragments behind that image into words the book uses elsewhere wins. Footnote references and footnotes
are not read aloud; they are kept as notes.

Pure standard library.
"""

from __future__ import annotations

import collections
import io
import itertools
import math
import posixpath
import re
import zipfile
from html.parser import HTMLParser
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from . import text as tx

ROLES = ("body", "title", "toc", "dedication", "preface", "afterword", "notes", "about", "colophon")
ROLE_WORDS = {
    "body": "Story", "title": "Title page", "toc": "Contents", "dedication": "Dedication", "preface": "Preface",
    "afterword": "Afterword", "notes": "Notes", "about": "About the author", "colophon": "Imprint and licence",
}
FORMS = ("novel", "collection")
MAX_BOOK_BYTES = 80 * 1024 * 1024
_BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "dt", "dd", "td", "th", "tr",
           "section", "article", "header", "footer", "aside", "figure", "figcaption", "table", "ul", "ol", "dl", "hr", "body"}
_SKIP = {"script", "style", "svg", "math", "nav"}
_VOID = {"br", "img", "hr", "meta", "link", "input", "col", "area", "base", "wbr", "source"}
_NOTE_TYPES = {"footnote", "endnote", "rearnote", "note", "footnotes", "endnotes", "rearnotes"}

# title words for pieces that are not the story itself (German and English; anything else is a story piece)
_ROLE_PATTERNS = (
    ("toc", r"^(inhalt|inhaltsverzeichnis|inhaltsübersicht|contents|table of contents|toc)\b"),
    ("colophon", r"(impressum|imprint|verlagsinformation|about the publisher|copyright|colophon|kolophon|lizenz|license|licence|project gutenberg|über dieses e-?book|about this e-?book|rechtliche hinweise)"),
    ("title", r"^(titel|titelseite|titelblatt|title|title page|cover|umschlag|halbtitel|frontispiz|frontispiece)$"),
    ("dedication", r"^(widmung|zueignung|dedication)\b"),
    ("preface", r"^(vorwort|vorrede|geleitwort|einleitung|einführung|zur einführung|preface|foreword|introduction|editor'?s note)\b"),
    ("afterword", r"^(nachwort|nachbemerkung|afterword|postscript|anhang|appendix)\b"),
    ("notes", r"^(anmerkungen|fußnoten|fussnoten|endnoten|erläuterungen|worterklärungen|glossar|register|index|bibliographie|bibliografie|literatur|literaturverzeichnis|quellen|quellenverzeichnis|notes|endnotes|footnotes|glossary|bibliography|sources)\b"),
    ("about", r"^(über (den|die) autor|zum autor|zur autorin|zur person|about the author|biographie|biografie|biography|lebenslauf)"),
)
_WHY = {
    "toc": "a table of contents is not read aloud; the chapters are the structure",
    "colophon": "imprint, licence or e-book notes are not part of the story",
    "title": "a title page; the title is announced from the book's data",
    "dedication": "a short dedication by the author is usually read",
    "preface": "a preface is often by an editor or translator - include it if the author wrote it",
    "afterword": "an afterword or appendix is often by an editor - include it if it belongs to the work",
    "notes": "notes, glossaries and indexes are for reading, not for listening",
    "about": "information about the author is not part of the story",
    "body": "part of the story",
}
_NUMBERED = re.compile(
    r"^(?:(?:kapitel|chapter|teil|part|buch|book|strophe|akt|act|szene|scene|abschnitt|section|stave|canto|episode|folge)\b"
    r"|(?:[ivxlcdm]+|\d+)[.):]?(?:\s|$)"
    r"|(?:erste[rs]?|zweite[rs]?|dritte[rs]?|vierte[rs]?|fünfte[rs]?|sechste[rs]?|siebente[rs]?|siebte[rs]?|achte[rs]?|neunte[rs]?|zehnte[rs]?"
    r"|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+\w+)", re.IGNORECASE)
_OPENINGS = re.compile(r"^\W*(es war einmal|es war ein|es waren einmal|es lebte|vor (langen |alten )?zeiten|in alten zeiten|"
                       r"once upon a time|there was once|there once (was|lived)|long ago|in olden times)", re.IGNORECASE)


class BookError(ValueError):
    """The file cannot be read as a book."""


# ── HTML to blocks ───────────────────────────────────────────────────────


class _Blocks(HTMLParser):
    """Block-level text of one (X)HTML document. A block is ``{"tag", "text", "anchors", "lead_image", "classes"}``;
    ``<br>`` is a line break inside a block (verse keeps its lines), footnotes and note references are kept apart."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.notes: list[str] = []
        self.title = ""
        self._text: list[str] = []
        self._tag = "p"
        self._classes = ""
        self._anchors: list[str] = []
        self._lead: str | None = None
        self._lead_alt = ""
        self._skip = 0
        self._note_depth = 0
        self._note_text: list[str] = []
        self._ref = 0
        self._in_title = False
        self._stack: list[str] = []

    def _flush(self) -> None:
        raw = "".join(self._text)
        lines = [" ".join(line.split()) for line in raw.split("\n")]
        text = "\n".join(line for line in lines if line).strip()
        if text or self._anchors:
            self.blocks.append({"tag": self._tag, "text": text, "anchors": self._anchors, "lead_image": self._lead if text else None,
                                "lead_alt": self._lead_alt, "classes": self._classes})
        self._text, self._anchors, self._lead, self._lead_alt = [], [], None, ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = {k: (v or "") for k, v in attrs}
        kind = (values.get("epub:type") or values.get("role") or "").lower().replace("doc-", "")
        if tag == "title":
            self._in_title = True
            return
        if self._skip:
            self._skip += 0 if tag in _VOID else 1
            return
        if tag in _SKIP:
            self._skip = 1
            return
        if self._note_depth:
            self._note_depth += 0 if tag in _VOID else 1
            return
        if kind in _NOTE_TYPES or (tag == "aside" and "note" in values.get("class", "").lower()):
            self._flush()
            self._note_depth = 1
            self._note_text = []
            return
        if tag == "a" and (kind == "noteref" or "noteref" in values.get("class", "").lower()):
            self._ref = 1
            return
        if self._ref:
            self._ref += 0 if tag in {"br", "img"} else 1
            return
        identifier = values.get("id") or (values.get("name") if tag == "a" else "")
        if tag in _BLOCKS:
            self._flush()
            self._tag = tag if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} else "p"
            self._classes = values.get("class", "")
        if identifier:
            self._anchors.append(identifier)
        if tag == "br":
            self._text.append("\n")
        elif tag == "img" and not "".join(self._text).strip():
            self._lead = values.get("src", "")
            self._lead_alt = values.get("alt", "")
        if tag not in _VOID:
            self._stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in _VOID and tag != "title":
            self.handle_endtag(tag)
        elif tag == "title":
            self._in_title = False

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
            return
        if self._skip:
            if tag not in _VOID:
                self._skip -= 1
            return
        if self._note_depth:
            self._note_depth -= 1
            if self._note_depth == 0:
                note = " ".join("".join(self._note_text).split())
                if note:
                    self.notes.append(note)
            return
        if self._ref:
            self._ref -= 1
            return
        if tag in _BLOCKS:
            self._flush()
            self._tag, self._classes = "p", ""
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._skip or self._ref:
            return
        elif self._note_depth:
            self._note_text.append(data)
        else:
            self._text.append(data.replace("\n", " "))

    def close(self) -> None:
        super().close()
        self._flush()


def html_blocks(markup: str) -> tuple[list[dict], str, list[str]]:
    """``(blocks, <title>, notes)`` of one (X)HTML document."""
    parser = _Blocks()
    parser.feed(markup)
    parser.close()
    return parser.blocks, " ".join(parser.title.split()), parser.notes


# ── EPUB ─────────────────────────────────────────────────────────────────

_DC = "{http://purl.org/dc/elements/1.1/}"
_OPF = "{http://www.idpf.org/2007/opf}"


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def read_epub(data: bytes) -> dict:
    """An EPUB 2 or 3 file -> ``{"meta", "pieces", "notes", "format": "epub"}``. A *piece* is one entry of the table of
    contents (or one document of the reading order where the table of contents does not reach): ``{"title", "level",
    "blocks", "group"}``."""
    if len(data) > MAX_BOOK_BYTES:
        raise BookError("This file is too large for a book.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise BookError("This is not an EPUB file (it is not a ZIP archive).") from error
    names = set(archive.namelist())

    def read(path: str) -> bytes:
        if path not in names:
            raise BookError(f"The EPUB is incomplete: {path} is missing.")
        return archive.read(path)

    try:
        container = ET.fromstring(read("META-INF/container.xml"))
        rootfile = next(el.get("full-path") for el in container.iter() if _local(el.tag) == "rootfile")
        opf = ET.fromstring(read(rootfile))
    except (ET.ParseError, StopIteration) as error:
        raise BookError("The EPUB's package file cannot be read.") from error
    base = posixpath.dirname(rootfile)
    meta = _epub_meta(opf)
    manifest: dict[str, dict] = {}
    for item in opf.iter():
        if _local(item.tag) == "item":
            href = posixpath.normpath(posixpath.join(base, unquote(item.get("href") or "")))
            manifest[item.get("id") or href] = {"href": href, "type": item.get("media-type") or "", "props": item.get("properties") or ""}
    spine = []
    for item in opf.iter():
        if _local(item.tag) == "itemref" and item.get("idref") in manifest:
            entry = manifest[item.get("idref")]
            if "html" in entry["type"] or entry["href"].endswith((".xhtml", ".html", ".htm")):
                spine.append({"href": entry["href"], "linear": (item.get("linear") or "yes") != "no"})
    if not spine:
        raise BookError("The EPUB has no readable documents.")
    toc = _epub_toc(archive, names, manifest, opf, base)
    documents: dict[str, dict] = {}
    notes: list[str] = []
    for doc in spine:
        blocks, title, found = html_blocks(_decode(read(doc["href"])))
        documents[doc["href"]] = {"blocks": blocks, "title": title, "linear": doc["linear"]}
        notes.extend(found)
    pieces = _pieces(spine, documents, toc)
    return {"format": "epub", "meta": meta, "pieces": pieces, "notes": notes}


def _epub_meta(opf: ET.Element) -> dict:
    meta: dict = {"title": "", "creators": [], "translators": [], "language": "", "publisher": "", "identifier": "", "date": "",
                  "rights": "", "source": "", "description": "", "subjects": []}
    refines: dict[str, str] = {}
    for el in opf.iter():
        if _local(el.tag) == "meta" and el.get("property") == "role" and el.get("refines"):
            refines[el.get("refines").lstrip("#")] = (el.text or "").strip()
    for el in opf.iter():
        tag, value = el.tag, " ".join((el.text or "").split())
        if not value or not tag.startswith(_DC):
            continue
        name = tag[len(_DC):]
        if name in {"creator", "contributor"}:
            role = el.get(f"{_OPF}role") or refines.get(el.get("id") or "", "")
            if role == "trl":
                meta["translators"].append(value)
            elif name == "creator" and role in {"", "aut"}:
                meta["creators"].append(value)
        elif name == "subject":
            meta["subjects"].append(value)
        elif name in meta and not meta[name]:
            meta[name] = value[:2000]
    meta["language"] = meta["language"][:2].lower()
    return meta


def _epub_toc(archive: zipfile.ZipFile, names: set, manifest: dict, opf: ET.Element, base: str) -> list[dict]:
    """The table of contents, flattened in order: ``[{"title", "href", "fragment", "level"}]`` (EPUB 3 nav first,
    then the EPUB 2 NCX)."""
    nav = next((m for m in manifest.values() if "nav" in m["props"].split()), None)
    if nav and nav["href"] in names:
        try:
            out = _nav_toc(_decode(archive.read(nav["href"])), posixpath.dirname(nav["href"]))
            if out:
                return out
        except ET.ParseError:
            pass
    ncx = next((m for m in manifest.values() if m["type"] == "application/x-dtbncx+xml"), None)
    if ncx and ncx["href"] in names:
        try:
            root = ET.fromstring(archive.read(ncx["href"]))
        except ET.ParseError:
            return []
        out: list[dict] = []

        def walk(node: ET.Element, level: int) -> None:
            for point in node:
                if _local(point.tag) != "navPoint":
                    continue
                label = next((" ".join("".join(t.itertext()).split()) for t in point.iter() if _local(t.tag) == "navLabel"), "")
                content = next((t.get("src") for t in point if _local(t.tag) == "content"), "") or ""
                href, _, fragment = content.partition("#")
                out.append({"title": label, "href": posixpath.normpath(posixpath.join(posixpath.dirname(ncx["href"]), unquote(href))),
                            "fragment": unquote(fragment), "level": level})
                walk(point, level + 1)

        nav_map = next((el for el in root.iter() if _local(el.tag) == "navMap"), None)
        if nav_map is not None:
            walk(nav_map, 1)
        return out
    return []


class _Nav(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[dict] = []
        self.depth = 0
        self.in_toc = False
        self.toc_depth = 0
        self.link: dict | None = None
        self.done = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = {k: (v or "") for k, v in attrs}
        if tag == "nav" and not self.done and ("toc" in values.get("epub:type", "") or values.get("id") == "toc" or "toc" in values.get("role", "")):
            self.in_toc, self.toc_depth = True, 0
        if not self.in_toc:
            return
        if tag == "ol" or tag == "ul":
            self.depth += 1
        elif tag == "a":
            href, _, fragment = values.get("href", "").partition("#")
            self.link = {"title": "", "href": unquote(href), "fragment": unquote(fragment), "level": max(1, self.depth)}

    def handle_endtag(self, tag: str) -> None:
        if not self.in_toc:
            return
        if tag in {"ol", "ul"}:
            self.depth -= 1
        elif tag == "a" and self.link is not None:
            self.link["title"] = " ".join(self.link["title"].split())
            self.out.append(self.link)
            self.link = None
        elif tag == "nav":
            self.in_toc, self.done = False, True

    def handle_data(self, data: str) -> None:
        if self.link is not None:
            self.link["title"] += data


def _nav_toc(markup: str, folder: str) -> list[dict]:
    parser = _Nav()
    parser.feed(markup)
    for entry in parser.out:
        entry["href"] = posixpath.normpath(posixpath.join(folder, entry["href"])) if entry["href"] else ""
    return [e for e in parser.out if e["href"]]


def _pieces(spine: list[dict], documents: dict[str, dict], toc: list[dict]) -> list[dict]:
    """Cut the reading order into pieces at the targets of the table of contents. Documents before the first target
    (a cover, a title page that the table of contents does not list) become pieces of their own; a target that
    points into a document (``#fragment``) cuts it there - several chapters in one file are common."""
    flat: list[dict] = []  # every block in reading order, with the document it came from
    for doc in spine:
        for k, block in enumerate(documents[doc["href"]]["blocks"]):
            flat.append({**block, "href": doc["href"], "first": k == 0, "linear": doc["linear"]})
    starts: dict[int, dict] = {}
    for entry in toc:
        position = None
        for index, block in enumerate(flat):
            if block["href"] != entry["href"]:
                continue
            if not entry["fragment"] and block["first"]:
                position = index
                break
            if entry["fragment"] and entry["fragment"] in block["anchors"]:
                position = index
                break
        if position is None:
            # an anchor on an element without text (a <section id>) lands on the next block of the document
            position = next((i for i, b in enumerate(flat) if b["href"] == entry["href"]), None)
        if position is not None and position not in starts:
            starts[position] = entry
    if not starts:  # no table of contents: one piece per document
        for index, block in enumerate(flat):
            if block["first"]:
                starts[index] = {"title": documents[block["href"]]["title"], "level": 1}
    # A document the table of contents does not reach: before the first target it is a piece of its own (a cover, a
    # title page); later it continues the piece before it (a chapter split into two files) unless it opens with a
    # heading of its own (an imprint or a licence at the end).
    covered: set[str] = {flat[i]["href"] for i in starts}
    first_target = min(starts) if starts else 0
    for index, block in enumerate(flat):
        if not block["first"] or block["href"] in covered:
            continue
        opening = next((b for b in flat[index:] if b["href"] == block["href"] and b["text"]), None)
        if index < first_target or (opening is not None and opening["tag"].startswith("h")):
            starts[index] = {"title": documents[block["href"]]["title"], "level": 1}
        covered.add(block["href"])
    pieces = []
    order = sorted(starts)
    for k, index in enumerate(order):
        end = order[k + 1] if k + 1 < len(order) else len(flat)
        blocks = [b for b in flat[index:end] if b["text"]]
        entry = starts[index]
        title = entry.get("title") or next((b["text"] for b in blocks if b["tag"].startswith("h")), "") or documents[flat[index]["href"]]["title"]
        pieces.append({"title": " ".join(title.split())[:200], "level": int(entry.get("level") or 1), "blocks": blocks,
                       "linear": flat[index]["linear"], "origin": flat[index]["href"] + (f"#{entry['fragment']}" if entry.get("fragment") else "")})
    return pieces


# ── other formats ────────────────────────────────────────────────────────


def read_html(markup: str) -> dict:
    """One HTML document (a saved web page, a Gutenberg HTML book): pieces start at the top headings."""
    blocks, title, notes = html_blocks(markup)
    levels = sorted({int(b["tag"][1]) for b in blocks if b["tag"].startswith("h")})
    cut = next((level for level in levels if sum(1 for b in blocks if b["tag"] == f"h{level}") >= 2), levels[0] if levels else None)
    pieces: list[dict] = []
    current: dict | None = None
    for block in blocks:
        if not block["text"]:
            continue
        if cut is not None and block["tag"] == f"h{cut}" or current is None:
            current = {"title": block["text"] if block["tag"].startswith("h") else title, "level": 1, "blocks": [], "linear": True, "origin": ""}
            pieces.append(current)
        current["blocks"].append(block)
    return {"format": "html", "meta": {"title": title}, "pieces": pieces, "notes": notes}


_TEXT_HEADING = re.compile(
    r"^\s*(?:#{1,3}\s+.+|(?:kapitel|chapter|teil|part|buch|book|stave|strophe)\s+[\w.]+.{0,80}|[IVXLC]{1,6}\.?(?:\s+.{0,80})?|\d{1,3}\.?\s*)\s*$",
    re.IGNORECASE)


def read_text(raw: str, name: str = "") -> dict:
    """Plain text or Markdown: pieces start at chapter headings (``# Title``, ``Kapitel 3``, ``CHAPTER IV``, a lone
    roman numeral) that stand alone between blank lines."""
    text = tx.normalise(raw)
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    pieces: list[dict] = []
    current: dict | None = None
    for paragraph in paragraphs:
        single = "\n" not in paragraph.strip() and len(paragraph) <= 100
        heading = single and bool(_TEXT_HEADING.match(paragraph))
        if heading or current is None:
            title = re.sub(r"^#+\s*", "", paragraph.strip()) if heading else (name or "Text")
            current = {"title": title[:200], "level": 1, "blocks": [], "linear": True, "origin": ""}
            pieces.append(current)
        tag = "h1" if heading else "p"
        current["blocks"].append({"tag": tag, "text": re.sub(r"^#+\s*", "", paragraph.strip()) if heading else paragraph.strip(),
                                  "anchors": [], "lead_image": None, "lead_alt": "", "classes": ""})
    return {"format": "text", "meta": {"title": name}, "pieces": pieces, "notes": []}


def read_file(data: bytes, filename: str) -> dict:
    """Any supported file by its name: ``.epub``, ``.html``/``.htm``/``.xhtml``, ``.txt``/``.md``."""
    lower = filename.lower()
    if lower.endswith(".epub") or data[:2] == b"PK":
        return read_epub(data)
    if lower.endswith((".html", ".htm", ".xhtml")):
        return read_html(_decode(data))
    if lower.endswith((".txt", ".md", ".markdown", ".text")) or not lower:
        return read_text(_decode(data), re.sub(r"\.[^.]+$", "", filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]))
    raise BookError("Books can be imported from EPUB, HTML, Markdown or plain text.")


# ── shared: repairs, roles, form ─────────────────────────────────────────

_WORD = re.compile(r"[A-Za-zÀ-ɏ]+")
_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ"


def restore_initials(pieces: list[dict], fixed: dict[str, str] | None = None) -> list[dict]:
    """Drop caps set as pictures: a block that begins with an image and goes on in the middle of a word. Every
    image stands for one letter; the letter is the one that makes the most of its fragments into words this book
    uses elsewhere. Changes the blocks in place; returns one review item per image."""
    frequency: collections.Counter = collections.Counter()
    pairs: collections.Counter = collections.Counter()  # two words in a row: "es war", "it was" - the context of a guess
    for piece in pieces:
        for block in piece["blocks"]:
            words = [w.lower() for w in _WORD.findall(block["text"])]
            frequency.update(words)
            pairs.update(itertools.pairwise(words))
    by_image: dict[str, list[dict]] = collections.defaultdict(list)
    for piece in pieces:
        for block in piece["blocks"]:
            text = block["text"].lstrip()
            if block.get("lead_image") and text[:1].isalpha() and text[:1].islower():
                by_image[block["lead_image"]].append(block)
    def first_word(block: dict) -> str:
        match = _WORD.match(block["text"].lstrip())
        return match.group(0) if match else ""

    def known(letter: str, block: dict) -> bool:
        return frequency.get((letter + first_word(block)).lower(), 0) > 0

    def pair(letter: str, block: dict) -> int:
        words = _WORD.findall(block["text"].lstrip())
        return pairs.get(((letter + words[0]).lower(), words[1].lower()), 0) if len(words) > 1 else 0

    # each picture is one letter, and two pictures are two letters: the images with the most evidence choose first
    chosen: dict[str, tuple[str, bool]] = {}
    used: set[str] = set()
    for image, blocks in sorted(by_image.items(), key=lambda kv: len(kv[1]), reverse=True):
        alt = (blocks[0].get("lead_alt") or "").strip()
        given = (fixed or {}).get(image.rsplit("/", 1)[-1])
        if given:  # the author (or the director) said which letter it is
            chosen[image] = (given[:1].upper(), True)
            used.add(given[:1].upper())
            continue
        if len(alt) == 1 and alt.isalpha():
            chosen[image] = (alt.upper(), True)
            used.add(alt.upper())
            continue
        scores = {}
        for candidate in _LETTERS:
            support = sum(known(candidate, b) for b in blocks) / len(blocks)
            weight = sum(math.log1p(frequency.get((candidate + first_word(b)).lower(), 0)) + 2 * math.log1p(pair(candidate, b)) for b in blocks)
            scores[candidate] = (support, weight)
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        free = [kv for kv in ranked if kv[0] not in used and kv[1][0] > 0] or [kv for kv in ranked if kv[1][0] > 0]
        if not free:
            continue
        letter, (support, weight) = free[0]
        rival = next((kv[1] for kv in ranked if kv[0] != letter), (0.0, 0.0))
        sure = support >= 0.8 and len(blocks) >= 2 and (support > rival[0] or weight >= 1.5 * max(rival[1], 0.1))
        chosen[image] = (letter, sure)
        used.add(letter)
    items = []
    for image, blocks in by_image.items():
        if image not in chosen:
            continue
        letter, sure = chosen[image]
        for block in blocks:
            block["text"] = letter + block["text"].lstrip()
            block["restored"] = letter
        examples = [b["text"][:40] for b in blocks[:3]]
        items.append({"kind": "initial", "image": image.rsplit("/", 1)[-1], "letter": letter, "count": len(blocks), "sure": sure,
                      "examples": examples})
    return items


def piece_text(piece: dict) -> str:
    """The text of a piece as the Creator reads it: headings as ``# Title`` lines, paragraphs separated by blank
    lines, verse keeping its lines."""
    out = []
    for block in piece["blocks"]:
        text = block["text"].strip()
        if not text:
            continue
        if block["tag"].startswith("h"):
            out.append("# " + " ".join(text.split()))
        else:
            out.append(text)
    return tx.normalise("\n\n".join(out))


def classify(title: str, text: str, position: float, others: list[str]) -> tuple[str, str]:
    """``(role, why)`` of one piece from its title, its text and where it stands (0 = first, 1 = last)."""
    name = " ".join(title.lower().split())
    for role, pattern in _ROLE_PATTERNS:
        if re.search(pattern, name):
            return role, _WHY[role]
    head = text[:600].lower()
    if "project gutenberg" in head or "this ebook is for the use of anyone" in head:
        return "colophon", _WHY["colophon"]
    lines = [line.strip("# ").lower() for line in text.split("\n") if line.strip()]
    titles = {o.lower() for o in others if o}
    if len(lines) >= 4 and sum(1 for line in lines if line in titles) >= 0.5 * len(lines):
        return "toc", "it lists the titles of the other pieces"
    words = len(text.split())
    if words < 60 and position < 0.15 and not _NUMBERED.match(name):
        return "title", "a short page before the story"
    return "body", _WHY["body"]


def guess_form(entries: list[dict]) -> tuple[str, str]:
    """``novel`` (one continuous story in chapters) or ``collection`` (independent stories), with the reason. A
    guess from the pieces' titles, number and openings; reading the book (or the author) can change it."""
    body = [e for e in entries if e["role"] == "body"]
    if len(body) < 8:
        return "novel", f"{len(body)} pieces that read as chapters of one story"
    numbered = sum(1 for e in body if _NUMBERED.match(e["title"].lower())) / len(body)
    if numbered >= 0.5:
        return "novel", "the chapters are numbered"
    openings = sum(1 for e in body if _OPENINGS.match(re.sub(r"^#.*\n+", "", e.get("text_head", "")).strip())) / len(body)
    if openings >= 0.25:
        return "collection", f"{len(body)} titled pieces, {round(openings * 100)} % of them open like a tale of their own"
    if len(body) >= 12 and numbered < 0.3:
        return "collection", f"{len(body)} pieces with their own titles and no chapter numbers"
    return "novel", "chapters of one story"


def structure(raw: dict, fixed: dict | None = None) -> dict:
    """The shared second half of every import: pieces -> entries with roles, inclusion, form and repairs.

    Returns ``{"meta", "format", "form", "form_why", "entries": [{"id", "title", "level", "group", "role", "include",
    "why", "text", "chars", "words", "origin"}], "items", "notes"}``."""
    pieces = [p for p in raw["pieces"] if any(b["text"] for b in p["blocks"])]
    items = restore_initials(pieces, (fixed or {}).get("initials"))
    meta = dict(raw.get("meta") or {})
    titles = [p["title"] for p in pieces]
    entries: list[dict] = []
    group = ""
    for k, piece in enumerate(pieces):
        text = piece_text(piece)
        body_text = re.sub(r"^(# .*\n*)+", "", text).strip()
        # a level-1 piece that only carries a heading (a "part" around chapters) becomes the group of what follows
        if piece["level"] == 1 and len(body_text) < 300 and k + 1 < len(pieces) and pieces[k + 1]["level"] > 1:
            group = piece["title"]
            entries.append({"title": piece["title"], "level": 1, "group": "", "role": "body", "divider": True, "text": text,
                            "origin": piece.get("origin", ""), "linear": piece.get("linear", True)})
            continue
        if piece["level"] == 1:
            group = ""
        entries.append({"title": piece["title"] or f"Piece {k + 1}", "level": piece["level"], "group": group if piece["level"] > 1 else "",
                        "text": text, "origin": piece.get("origin", ""), "linear": piece.get("linear", True)})
    for k, entry in enumerate(entries):
        entry["id"] = f"e{k + 1:03d}"
        if entry.get("divider"):
            entry.update(role="body", include=False, why="a heading that groups the chapters after it; it is read with the first of them")
        else:
            role, why = classify(entry["title"], entry["text"], k / max(1, len(entries) - 1), titles)
            if not entry.get("linear", True) and role == "body":
                role, why = "notes", "outside the reading order of the e-book"
            entry.update(role=role, why=why, include=role in {"body", "dedication"})
        entry["chars"] = len(entry["text"])
        entry["words"] = len(entry["text"].split())
        entry["text_head"] = entry["text"][:400]
    # the heading of a group is read with the first chapter of the group
    for k, entry in enumerate(entries):
        if entry.get("divider") and k + 1 < len(entries):
            heading = "\n\n".join(line for line in entry["text"].split("\n") if line.strip())
            entries[k + 1]["text"] = tx.normalise(f"{heading}\n\n{entries[k + 1]['text']}")
            entries[k + 1]["chars"] = len(entries[k + 1]["text"])
    form, why = guess_form(entries)
    language = meta.get("language") or tx.detect_language(" ".join(e["text"][:2000] for e in entries[:5]))
    meta["language"] = language
    if not meta.get("title"):
        meta["title"] = entries[0]["title"] if entries else "Book"
    for entry in entries:
        entry.pop("text_head", None)
        entry.pop("linear", None)
    return {"format": raw.get("format"), "meta": meta, "form": form, "form_why": why, "entries": entries, "items": items,
            "notes": raw.get("notes") or []}


def display_title(meta: dict) -> str:
    """A work title from the book's data: "Weihnachtslied" rather than "Charles Dickens: Weihnachtslied"."""
    title = " ".join(str(meta.get("title") or "").split())
    for creator in meta.get("creators") or []:
        for separator in (": ", " - ", " – "):
            prefix = f"{creator}{separator}"
            if title.lower().startswith(prefix.lower()):
                title = title[len(prefix):]
    return title[:160] or "Book"
