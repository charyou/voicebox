"""Creator books (ADR-0018): a whole book from a file - structure, roles, novel or collection, repairs - then reading
the book as a whole, preparing and previewing one chapter, cast approval, chapters that know the book, a cast per
story in a collection, corrections that name what is heard, accents, and sound that is iterated without loss. End to
end against fakes (no GPU, no network).
"""

from __future__ import annotations

import importlib
import io
import re
import zipfile

import pytest

from . import test_studio_creator as base

C = base.C
st, doc, director = C["store"], C["document"], C["director"]
bk = importlib.import_module("voicebox_studio_creator.books")
bw = importlib.import_module("voicebox_studio_creator.bookwork")
sd = importlib.import_module("voicebox_studio_creator.sound")
wait_for = base.wait_for

GIF = b"GIF89a\x01\x00\x01\x00\x00\x00\x00;"


def epub(chapters: list[tuple[str, str]], *, title: str = "The Tea Book", creator: str = "A. Writer", language: str = "en",
         front: list[tuple[str, str]] = (), back: list[tuple[str, str]] = (), toc: bool = True) -> bytes:
    """A small EPUB 3: ``(title, xhtml body)`` documents; front and back matter are listed in the table of contents too."""
    documents = [*front, *chapters, *back]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
        archive.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
                         '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        items = "".join(f'<item id="d{k}" href="text/doc{k}.xhtml" media-type="application/xhtml+xml"/>' for k in range(len(documents)))
        spine = "".join(f'<itemref idref="d{k}"/>' for k in range(len(documents)))
        archive.writestr("OEBPS/content.opf", f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata '
                         f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title><dc:creator>{creator}</dc:creator>'
                         f'<dc:language>{language}</dc:language></metadata><manifest><item id="nav" href="nav.xhtml" properties="nav" '
                         f'media-type="application/xhtml+xml"/><item id="cap" href="images/cap.gif" media-type="image/gif"/>{items}</manifest>'
                         f'<spine>{spine}</spine></package>')
        links = "".join(f'<li><a href="text/doc{k}.xhtml">{name}</a></li>' for k, (name, _body) in enumerate(documents)) if toc else ""
        archive.writestr("OEBPS/nav.xhtml", f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
                         f'<nav epub:type="toc"><ol>{links}</ol></nav></body></html>')
        archive.writestr("OEBPS/images/cap.gif", GIF)
        for k, (name, body) in enumerate(documents):
            archive.writestr(f"OEBPS/text/doc{k}.xhtml", f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" '
                             f'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>{name}</title></head><body>{body}</body></html>')
    return buffer.getvalue()


CHAPTER_ONE = ("<h1>The Table</h1><p><img src=\"../images/cap.gif\" alt=\"\"/>t was a long table, and the Hatter sat at one end of it "
               "with the March Hare. Alice walked up to them.<a epub:type=\"noteref\" href=\"#n1\">1</a></p>"
               "<p>'No room! No room!' they cried out when they saw Alice coming.</p>"
               "<p>'There's PLENTY of room!' said Alice indignantly, and she sat down in a large arm-chair at one end of the table.</p>"
               "<p>'Your hair wants cutting,' said the Hatter.</p><p>He had been looking at Alice for some time with great curiosity.</p>"
               "<p>'You should learn not to make personal remarks,' Alice said with some severity; 'it's very rude.'</p>"
               "<aside epub:type=\"footnote\" id=\"n1\"><p>A note about the table.</p></aside>")
CHAPTER_TWO = ("<h1>The Wine</h1><p><img src=\"../images/cap.gif\" alt=\"\"/>t was quiet for a while. The March Hare looked at "
               "the tea-pot and then at Alice.</p>"
               "<p>'Have some wine,' the March Hare said in an encouraging tone.</p>"
               "<p>Alice looked all round the table, but there was nothing on it but tea. 'I don't see any wine,' she remarked.</p>"
               "<p>The sign on the door said 'Closed' and nobody minded it at all. It was late.</p>")
IMPRINT = ("Imprint", "<h1>Imprint</h1><p>Copyright notice. This e-book was produced for testing.</p>")
CONTENTS = ("Contents", "<h1>Contents</h1><p>The Table</p><p>The Wine</p><p>Imprint</p><p>Contents</p>")


class BookAssistant(base.FakeAssistant):
    """The fake assistant, also reading books chapter by chapter."""

    def json(self, task, instructions, prompt, required=()):
        if task == "read" and "You read ONE chapter" in instructions:
            self.calls.append((task, prompt))
            people = [{"name": "Alice", "speaks": True, "gender": "f", "age": "child", "who": "a curious girl", "now": "polite"}]
            if "Hatter" in prompt:
                people.append({"name": "Hatter", "speaks": True, "gender": "m", "age": "adult", "who": "the host", "now": "rude"})
            if "Have some wine" in prompt:
                people.append({"name": "March Hare", "speaks": True, "gender": "m", "age": "adult", "who": "a hare", "now": "teasing",
                               "accent": "a broad Cockney accent"})
            return {"summary": "Alice at the tea table.", "mood": "odd", "people": people, "places": ["the table"], "motifs": ["the tea-pot"]}
        if task == "read":
            self.calls.append((task, prompt))
            chapters = re.findall(r"^CHAPTER (p\d{3}):", prompt, flags=re.M)
            return {"form": "novel", "form_why": "one story", "premise": "A girl at a mad tea party.", "style": "Dry whimsy.",
                    "narration": "A wry storyteller.", "telling": "lively", "telling_why": "a story for children",
                    "people": [
                        {"name": "Alice", "gender": "f", "age": "child", "description": "A curious girl.", "delivery": "Clear and indignant.",
                         "voice_brief": "A girl of ten.", "first": chapters[0], "chapters": chapters,
                         "arc": [{"chapter": chapters[0], "note": "polite, then prickly"}, {"chapter": chapters[1], "note": "dry and unimpressed"}]},
                        {"name": "Hatter", "gender": "m", "age": "adult", "description": "The host.", "delivery": "Rude.", "voice_brief": "A man.",
                         "first": chapters[0], "chapters": [chapters[0]], "arc": []},
                        {"name": "March Hare", "gender": "m", "age": "adult", "description": "A hare.", "delivery": "Teasing.", "voice_brief": "A man.",
                         "accent": "a broad Cockney accent", "first": chapters[1], "chapters": [chapters[1]], "arc": []}],
                    "places": [{"name": "the table", "chapters": chapters}], "motifs": [{"name": "tea", "what": "endless tea", "chapters": chapters}],
                    "visions": [{"key": "A", "name": "Dry nonsense", "idea": "Deadpan and quick.", "narrator": "A dry don.", "telling": "natural", "sound": "subtle"},
                                {"key": "B", "name": "A warm romp", "idea": "Warm, funny, never cosy about the rudeness.", "narrator": "A twinkling grandfather.",
                                 "telling": "lively", "sound": "atmospheric"}],
                    "recommended": "A"}
        if task == "revise" and "standing rules" in prompt.rsplit("THE AUTHOR'S NOTE:", 1)[-1]:
            self.calls.append((task, prompt))
            cited = re.search(r"^[> ] (s\d{4}) \| [^|]+ \| speech[^|]*\|[^|]*\|[^|]*\| 'Closed'", prompt, flags=re.M)
            return {"understanding": "A quoted sign is narration.", "changes": [{"id": cited.group(1), "role": "narration"}] if cited else []}
        if task == "revise" and "Mrs. Hatter" in prompt.rsplit("THE AUTHOR'S NOTE:", 1)[-1]:
            self.calls.append((task, prompt))
            line = re.search(r"^[> ] (s\d{4}) \| [^|]+ \| speech[^|]*\|[^|]*\|[^|]*\| 'You should learn", prompt, flags=re.M).group(1)
            tag = re.search(r"^[> ] (s\d{4}) \| [^|]+ \| tag", prompt, flags=re.M)
            return {"understanding": "Mrs. Hatter speaks that line.", "new_characters": [{"name": "Mrs. Hatter", "gender": "f", "description": "The Hatter's wife."}],
                    "changes": [{"id": line, "speaker": "new:Mrs. Hatter"}, *([{"id": tag.group(1), "speak": True}] if tag else [])],
                    "rule": "Mrs. Hatter is not the Hatter.",
                    "characters": [{"id": "hatter", "accent": "Received Pronunciation"}]}
        return super().json(task, instructions, prompt, required)


@pytest.fixture
def creator(tmp_path):
    return C["service"].Creator(st.CreatorStore(tmp_path / "creator"), BookAssistant(), base.FakeVoicebox())


# ── structure ────────────────────────────────────────────────────────────


def test_a_book_is_cut_into_its_pieces_and_front_and_back_matter_is_named():
    data = epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)], front=[CONTENTS], back=[IMPRINT])
    book = bk.structure(bk.read_file(data, "tea.epub"))
    roles = [(e["title"], e["role"], e["include"]) for e in book["entries"]]
    assert roles == [("Contents", "toc", False), ("The Table", "body", True), ("The Wine", "body", True), ("Imprint", "colophon", False)]
    assert book["form"] == "novel"
    assert book["meta"]["creators"] == ["A. Writer"]
    assert book["meta"]["language"] == "en"
    table = book["entries"][1]["text"]
    assert table.startswith("# The Table\n\nIt was a long table")  # the drop cap was a picture: its letter is found again
    assert "1" not in table.split("\n\n")[1]
    assert "A note about the table" not in table  # a note reference and its note are not read
    assert book["items"][0]["kind"] == "initial"
    assert book["items"][0]["letter"] == "I"
    assert book["notes"] == ["A note about the table."]
    # every repair is listed with examples, so it can be checked
    assert book["items"][0]["examples"][0].startswith("It was")


def test_many_independent_tales_are_a_collection():
    tales = [(f"The {name} and the Fox", f"<h1>The {name} and the Fox</h1><p>Once upon a time there was a {name.lower()}. "
              f"'Good day,' said the fox.</p>") for name in
             ("Wolf", "Bear", "Hen", "Goat", "Miller", "King", "Tailor", "Cat", "Dog", "Mouse", "Frog", "Owl")]
    book = bk.structure(bk.read_file(epub(tales), "tales.epub"))
    assert book["form"] == "collection"
    assert "open like a tale of their own" in book["form_why"]
    numbered = [(f"Chapter {k}", f"<h1>Chapter {k}</h1><p>Scrooge went on. 'Bah,' he said.</p>") for k in range(1, 13)]
    assert bk.structure(bk.read_file(epub(numbered), "novel.epub"))["form"] == "novel"


def test_plain_text_and_html_books_share_the_same_structure():
    text = "# Prologue\n\nIt began.\n\nChapter 1\n\nAnna came home.\n\nChapter 2\n\nShe left."
    book = bk.structure(bk.read_file(text.encode("utf-8"), "story.md"))
    assert [e["title"] for e in book["entries"]] == ["Prologue", "Chapter 1", "Chapter 2"]
    html = "<html><head><title>Two</title></head><body><h2>One</h2><p>First.</p><h2>Two</h2><p>Second.</p></body></html>"
    assert [e["title"] for e in bk.structure(bk.read_file(html.encode(), "two.html"))["entries"]] == ["One", "Two"]


# ── import, reading, preparing ───────────────────────────────────────────


def test_a_book_is_imported_read_and_prepared_one_chapter_at_a_time(creator):
    data = epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)], front=[CONTENTS], back=[IMPRINT])
    imported = creator.import_book(data, "tea.epub")
    work_id = imported["work_id"]
    work = imported["work"]
    assert work["kind"] == "book"
    assert work["book"]["form"] == "novel"
    assert work["settings"]["cast_review"] == "ask"
    chapters = imported["book"]["chapters"]
    assert [c["title"] for c in chapters] == ["The Table", "The Wine"]
    assert all(c["stage"] == "imported" for c in chapters)
    assert creator.assistant.calls == []  # importing costs nothing: no assistant, no voice, no audio
    first, second = chapters[0]["part"], chapters[1]["part"]
    assert st.read_json(creator.store.book_dir(work_id) / "entries.json")  # the pieces left out keep their text
    assert (creator.store.book_dir(work_id) / "source.epub").read_bytes() == data

    # reading the book: one call per chapter, one to bring them together
    wait_for(creator, creator.read_book(work_id)["job"])
    work = creator.store.work(work_id)
    names = {c["name"]: c for c in work["characters"]}
    assert set(names) == {"Alice", "Hatter", "March Hare"}
    assert names["March Hare"]["first_part"] == second
    assert names["March Hare"]["accent"] == "a broad Cockney accent"
    assert names["Alice"]["arc"][1] == {"part": second, "note": "dry and unimpressed"}
    assert creator.store.part(work_id, first)["summary"] == "Alice at the tea table."
    assert work["bible"]["premise"] == "A girl at a mad tea party."
    assert work["book"]["reading"]["motifs"][0]["name"] == "tea"
    # every later prompt of a chapter knows where each person stands in the book
    context = director.work_context(work, creator.store.part(work_id, second))
    assert "in this part: dry and unimpressed" in context
    assert "so far in the book: polite, then prickly" in context

    # preparing chapter one: its people are cast, the March Hare (chapter two) is not designed yet; a preview is made
    job = wait_for(creator, creator.prepare(work_id, first)["job"])
    work = creator.store.work(work_id)
    voices = {c["name"]: (c.get("voice") or {}) for c in work["characters"]}
    assert voices["Alice"]["profile_id"] == "v-girl"
    assert voices["Hatter"]["profile_id"]
    assert not voices["March Hare"].get("profile_id")
    assert voices["Alice"]["status"] == "proposed"
    part = creator.store.part(work_id, first)
    assert part["status"] == "previewed"
    assert part["cuts"][-1]["preview"]["by"] == "director"
    assert part["preview"]["cut"] == part["cuts"][-1]["id"]
    assert any("proposed voice" in line["message"] for line in job["log"])
    view = doc.view(work, part)
    assert not view["cut_current"]
    assert not view["complete"]  # a preview never makes the chapter look produced
    state = creator.book(work_id)["book"]["chapters"][0]
    assert state["stage"] == "previewed"
    assert set(state["proposed"]) >= {"alice", "hatter"}

    # the author approves the cast of the chapter; the chapter is produced from the preview's takes and approved
    approved = creator.approve_cast(work_id, {"part": first})
    assert "Alice" in approved["confirmed"]
    rendered = sum(len(b["items"]) for b in creator.vb.batches)
    wait_for(creator, creator.produce(work_id, first, {})["job"])
    part = creator.store.part(work_id, first)
    assert not part["cuts"][-1].get("preview")
    assert doc.view(creator.store.work(work_id), part)["complete"]
    assert sum(len(b["items"]) for b in creator.vb.batches) - rendered < len([s for s in part["segments"] if st.is_spoken(s, creator.store.work(work_id))])
    creator.approve_part(work_id, first, {})
    assert creator.book(work_id)["book"]["chapters"][0]["stage"] == "approved"

    # chapter two meets the cast of chapter one again: nobody is cast twice, only the newcomer is
    wait_for(creator, creator.prepare(work_id, second, {"preview": False})["job"])
    work = creator.store.work(work_id)
    assert next(c for c in work["characters"] if c["name"] == "Alice")["voice"]["profile_id"] == "v-girl"
    assert next(c for c in work["characters"] if c["name"] == "March Hare")["voice"]["profile_id"]
    assert sum(1 for c in work["characters"] if c["name"] == "Alice") == 1


def test_leaving_a_piece_out_and_bringing_it_back(creator):
    imported = creator.import_book(epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)], back=[IMPRINT]), "tea.epub")
    work_id = imported["work_id"]
    imprint = next(e for e in imported["book"]["entries"] if e["role"] == "colophon")
    book = creator.update_entry(work_id, imprint["id"], {"include": True})["book"]
    assert [c["title"] for c in book["chapters"]] == ["The Table", "The Wine", "Imprint"]
    book = creator.update_entry(work_id, imprint["id"], {"include": False})["book"]
    assert [c["title"] for c in book["chapters"]] == ["The Table", "The Wine"]
    table = book["entries"][0]
    book = creator.update_entry(work_id, table["id"], {"merge_next": True})["book"]
    assert len(book["chapters"]) == 1
    assert "Have some wine" in creator.store.part(work_id, book["chapters"][0]["part"])["text"]


def test_a_wrong_initial_letter_is_corrected_for_the_whole_book(creator):
    imported = creator.import_book(epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)]), "tea.epub")
    work_id = imported["work_id"]
    result = creator.fix_initials(work_id, {"initials": {"cap.gif": "A"}})
    assert len(result["changed"]) == 2
    assert creator.store.part(work_id, result["book"]["chapters"][0]["part"])["text"].startswith("# The Table\n\nAt was")


# ── collections: a cast per story, an ensemble of voices ─────────────────


def test_each_tale_of_a_collection_has_its_own_cast_and_may_reuse_the_ensemble(creator):
    tale = "<h1>{0}</h1><p>Once upon a time there was a girl. 'There's PLENTY of room!' she said to the {1}.</p>"
    tales = [(f"The {a}", tale.format(f"The {a}", a.lower())) for a in ("Wolf", "Bear", "Hen", "Goat", "Owl", "Cat", "Dog", "Mouse", "Frog", "Fox", "Ox", "Ant")]
    imported = creator.import_book(epub(tales, title="Tales"), "tales.epub")
    work_id = imported["work_id"]
    assert imported["work"]["book"]["form"] == "collection"
    with pytest.raises(st.CreatorError):
        creator.read_book(work_id)  # a collection is read tale by tale
    first, second = imported["book"]["chapters"][0]["part"], imported["book"]["chapters"][1]["part"]
    wait_for(creator, creator.prepare(work_id, first, {"preview": False})["job"])
    wait_for(creator, creator.prepare(work_id, second, {"preview": False})["job"])
    work = creator.store.work(work_id)
    girls = [c for c in work["characters"] if c["name"] == "Alice"]
    assert len(girls) == 2
    assert {c["story"] for c in girls} == {first, second}  # the girl of one tale is not the girl of another
    assert work["bible"]["premise"] == ""  # one tale is not what the collection is about
    narrators = [c for c in work["characters"] if c["role"] == "narrator"]
    assert len(narrators) == 1
    assert not narrators[0].get("story")  # one storyteller for the whole collection
    cast_prompts = [p for t, p in creator.assistant.calls if t == "cast"]
    assert "ENSEMBLE" in cast_prompts[-1]  # the voices of the first tale are offered to the second
    understand = [p for t, p in creator.assistant.calls if t == "understand"][-1]
    assert "COLLECTION of independent stories" in understand
    assert "EARLIER PARTS" not in understand


# ── what is heard, and corrections ───────────────────────────────────────


def test_a_note_adds_a_missing_character_and_an_exception_to_a_rule(creator):
    imported = creator.import_book(epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)]), "tea.epub")
    work_id, first = imported["work_id"], imported["book"]["chapters"][0]["part"]
    wait_for(creator, creator.prepare(work_id, first, {"preview": False})["job"])
    creator.update_work(work_id, {"settings": {"speaker_tags": "skip"}})
    part = creator.part(work_id, first)["part"]
    tag = next(s for s in part["segments"] if s["role"] == "tag")
    assert tag["state"] == {"state": "silent", "why": "tag-rule"}
    assert part["counts"]["tag_rule"] >= 1
    job = wait_for(creator, creator.revise(work_id, first, {"note": "Mrs. Hatter was not recognised: she says the line about remarks."})["job"])
    plan = job["result"]["plan"]
    assert plan["new_characters"][0]["name"] == "Mrs. Hatter"
    assert plan["rule"] == "Mrs. Hatter is not the Hatter."
    creator.apply_revision(work_id, first, {"plan": plan, "produce": False})
    work, part = creator.store.work(work_id), creator.store.part(work_id, first)
    mrs = next(c for c in work["characters"] if c["name"] == "Mrs. Hatter")
    line = next(s for s in part["segments"] if s["text"].startswith("'You should learn"))
    assert line["speaker"] == mrs["id"]
    assert "speaker" in line["locked"]
    assert any(s["role"] == "tag" and s.get("speak") and st.is_spoken(s, work) for s in part["segments"])  # heard as an exception
    assert work["rules"][0]["text"] == "Mrs. Hatter is not the Hatter."
    assert work["rules"][0]["by"] == "director"
    assert next(c for c in work["characters"] if c["id"] == "hatter")["accent"] == "Received Pronunciation"
    assert "STANDING RULES FROM THE AUTHOR" in director.work_context(work, part)


def test_thoughts_are_the_characters_own_inner_voice_unless_the_narrator_takes_them():
    work = {"language": "en", "settings": {}, "characters": [
        {"id": "narrator", "name": "Narrator", "role": "narrator", "voice": {"profile_id": "v-n", "kind": "designed"}},
        {"id": "anna", "name": "Anna", "role": "character", "voice": {"profile_id": "v-a", "kind": "designed"}}]}
    seg = {"id": "s0001", "role": "thought", "speaker": "anna", "text": "Now the house will be mine.", "kind": "prose", "direction": {"intensity": 1}}
    plan = doc.route(work, seg, {"anna": "mixed"})
    assert plan["profile_id"] == "v-a"
    assert plan["instruct"].startswith(doc.THOUGHT_INSTRUCT)
    work["settings"]["thoughts"] = "narrator"
    plan = doc.route(work, seg, {"narrator": "identity"})
    assert plan["profile_id"] == "v-n"
    assert plan["engine"] == doc.FAITHFUL_ENGINE
    seg["thought_voice"] = "character"  # one thought the author gives back to the character
    assert doc.route(work, seg, {"anna": "mixed"})["profile_id"] == "v-a"


def test_an_accent_is_reminded_only_where_the_voice_does_not_carry_it():
    work = {"language": "en", "settings": {}, "characters": [
        {"id": "maud", "name": "Maud", "role": "character", "accent": "British English, Received Pronunciation",
         "voice": {"profile_id": "v-m", "kind": "designed"}}]}
    calm = {"id": "s1", "role": "speech", "speaker": "maud", "text": "Good morning.", "kind": "quote", "direction": {"intensity": 1, "instruct": ""}}
    angry = {"id": "s2", "role": "speech", "speaker": "maud", "text": "Get out!", "kind": "quote",
             "direction": {"intensity": 4, "instruct": "Furious and loud."}}
    assert doc.route(work, calm, {"maud": "mixed"})["engine"] == doc.FAITHFUL_ENGINE  # the reference recording carries the accent
    assert doc.route(work, calm, {"maud": "mixed"})["instruct"] == ""
    directed = doc.route(work, angry, {"maud": "mixed"})
    assert directed["instruct"] == "Furious and loud. Keep the British English, Received Pronunciation accent throughout."
    imitation = {**angry, "direction": {**angry["direction"], "accent": "a put-on American drawl"}}
    assert "American drawl" in doc.route(work, imitation, {"maud": "mixed"})["instruct"]
    work["settings"]["accent_hold"] = "off"
    assert doc.route(work, angry, {"maud": "mixed"})["instruct"] == "Furious and loud."


def test_a_word_the_narrator_only_quotes_stays_in_the_narration(creator):
    imported = creator.import_book(epub([("The Wine", CHAPTER_TWO)]), "wine.epub")
    work_id, part_id = imported["work_id"], imported["book"]["chapters"][0]["part"]
    original = creator.assistant._interpret

    def cited(prompt, understand):
        reply = original(prompt, understand)
        for line in reply["lines"]:
            if "Closed" in prompt and re.search(rf"^\[{line['i']}\|Q\] 'Closed'", prompt.split("TEXT IN ATOMS")[-1], flags=re.M):
                line.update(r="narration", s="narrator")
        return reply

    creator.assistant._interpret = cited
    wait_for(creator, creator.interpret(work_id, part_id, {})["job"])
    sign = [s for s in creator.store.part(work_id, part_id)["segments"] if "Closed" in s["text"]]
    assert len(sign) == 1
    assert sign[0]["role"] == "narration"
    assert sign[0]["text"].startswith("The sign on the door")


# ── preview choice and sound iteration ───────────────────────────────────


def test_the_preview_is_a_stretch_with_the_narrator_and_an_exchange():
    work = {"characters": [{"id": "narrator", "role": "narrator", "name": "N"}, {"id": "a", "name": "Anna", "role": "character"},
                           {"id": "b", "name": "Ben", "role": "character"}], "settings": {}}
    segments = [{"id": f"s{k:04d}", "role": "narration", "speaker": "narrator", "text": "x" * 120, "kind": "prose"} for k in range(12)]
    segments += [{"id": f"s{k:04d}", "role": "speech", "speaker": "a" if k % 2 else "b", "text": "y" * 90, "kind": "quote",
                  "direction": {"intensity": 3}} for k in range(12, 20)]
    segments += [{"id": f"s{k:04d}", "role": "narration", "speaker": "narrator", "text": "z" * 120, "kind": "prose"} for k in range(20, 30)]
    chosen = bw.choose_preview(work, {"segments": segments})
    assert "s0012" in chosen["segments"]
    assert "s0019" in chosen["segments"]
    assert 700 <= chosen["chars"] <= 1400
    assert "Anna" in chosen["why"]
    assert "Ben" in chosen["why"]


def test_sound_iterations_keep_what_they_are_not_about():
    part = {"segments": [{"id": "s1", "scene": "sc01"}, {"id": "s2", "scene": "sc01"}, {"id": "s3", "scene": "sc02"}]}
    before = {"stance": "subtle", "stance_why": "prose", "idea": "quiet", "mix": {"ambience_db": -20},
              "ambiences": [{"id": "m01", "from": "s1", "sound": "fx01"}, {"id": "m02", "from": "s3", "sound": "fx02"}],
              "events": [{"id": "e01", "at": "s2", "sound": "fx03"}]}
    answer = {"stance": "cinematic", "idea": "loud", "ambiences": [{"id": "m01", "from": "s1", "sound": "fx04"}], "events": [{"id": "e01", "at": "s3", "sound": "fx05"}]}
    # revise: what the answer does not repeat stays; its new event gets an id of its own
    merged = sd.merge(before, answer, part, "revise", repeated={"m01"})
    assert [a["sound"] for a in merged["ambiences"]] == ["fx04", "fx02"]
    assert {e["id"] for e in merged["events"]} == {"e01", "e02"}
    assert [e["sound"] for e in sd.merge(before, answer, part, "revise", repeated={"m01"}, remove=["e01"])["events"]] == ["fx05"]
    # add: nothing existing changes, the stance stays
    added = sd.merge(before, answer, part, "add", repeated={"m01"})
    assert added["ambiences"][0]["sound"] == "fx01"
    assert added["stance"] == "subtle"
    assert len(added["events"]) == 2
    # scenes: only scene two is the answer's
    scenes = sd.merge(before, answer, part, "scenes", repeated={"m01", "e01"}, scenes=["sc02"])
    assert [a["sound"] for a in scenes["ambiences"]] == ["fx01"]
    assert [e["at"] for e in scenes["events"]] == ["s2", "s3"]
    assert len({e["id"] for e in scenes["events"]}) == 2  # the event of scene one stays; the answer's new one has its own id
    assert sd.merge(before, answer, part, "anew", repeated=set()) is answer


def test_a_form_of_address_keeps_two_people_of_one_family_apart():
    cast = [{"id": "mr_dursley", "name": "Mr. Dursley", "aliases": ["Vernon"], "gender": "m"}, {"id": "hatter", "name": "the Hatter"}]
    assert director.match_character(cast, "Mrs. Dursley") is None  # she is a character of her own, not him
    assert director.match_character(cast, "Mr Dursley")["id"] == "mr_dursley"
    assert director.match_character(cast, "Vernon")["id"] == "mr_dursley"
    assert director.match_character(cast, "Hatter")["id"] == "hatter"
    assert director.match_character([{"id": "dursley", "name": "Dursley", "gender": "m"}], "Mrs. Dursley") is None
    work = {"characters": [dict(c) for c in cast], "settings": {}}
    created = doc.add_characters(work, {"id": "p001"}, [{"name": "Mrs. Dursley", "gender": "f"}])
    assert created
    assert work["characters"][-1]["name"] == "Mrs. Dursley"


def test_reading_keeps_everyone_the_chapters_have_speaking():
    digests = {"p001": {"people": [{"name": "Scrooge", "speaks": True}, {"name": "Marley", "speaks": True, "who": "his late partner"},
                                   {"name": "Bob", "speaks": True}]},
               "p002": {"people": [{"name": "Scrooge", "speaks": True}, {"name": "Tiny Tim", "speaks": True, "who": "a small boy"}]}}
    reply = {"people": [{"name": "Ebenezer Scrooge", "aliases": ["Scrooge", "Marley"], "first": "p001", "chapters": ["p001"], "accent": "Native standard German"},
                        {"name": "Bob Cratchit", "aliases": ["Bob"], "chapters": ["p001"]}]}
    result = bw.normalise_together(reply, ["p001", "p002"], digests)
    people = {p["name"]: p for p in result["people"]}
    assert people["Ebenezer Scrooge"]["aliases"] == ["Scrooge"]  # "answers to both names" does not make Marley an alias
    assert people["Ebenezer Scrooge"]["chapters"] == ["p001", "p002"]
    assert people["Ebenezer Scrooge"]["accent"] == ""  # a standard accent is no accent to remind a voice of
    assert people["Marley"]["from_notes"]
    assert people["Tiny Tim"]["first"] == "p002"
    work = {"characters": [], "bible": {}}
    bw.apply_reading(work, result, digests)
    assert {c["name"] for c in work["characters"]} == {"Ebenezer Scrooge", "Bob Cratchit", "Marley", "Tiny Tim"}
    bw.apply_reading(work, result, digests)  # reading again replaces what a reading alone made: no duplicates
    assert len(work["characters"]) == 4


def test_a_new_person_the_director_names_is_new_even_when_the_name_overlaps():
    work = {"settings": {}, "characters": [{"id": "collector", "name": "Der Spendensammler", "role": "character", "aliases": []},
                                          {"id": "marley", "name": "Jacob Marley", "role": "character", "aliases": []}]}
    part = {"id": "p001", "segments": [{"id": "s1", "role": "speech", "speaker": "collector", "text": "»Allerdings«"},
                                       {"id": "s2", "role": "speech", "speaker": "marley", "text": "»Ich trage die Kette.«"}]}
    reply = {"new_characters": [{"name": "Der zweite Spendensammler", "gender": "m"}],
             "changes": [{"id": "s1", "speaker": "new:Der zweite Spendensammler"}, {"id": "s2", "retake": True}],
             "characters": [{"id": "marley", "accent": "a light Scottish accent"}]}
    plan = director.normalise_revision(reply, work, part)
    assert [n["name"] for n in plan["new_characters"]] == ["Der zweite Spendensammler"]
    assert [c["id"] for c in plan["changes"]] == ["s1"]  # the accent re-records what it changes; no blanket retake
    doc.apply_plan(work, part, plan)
    second = next(c for c in work["characters"] if c["name"] == "Der zweite Spendensammler")
    assert part["segments"][0]["speaker"] == second["id"]


def test_a_slow_answer_from_the_server_does_not_end_a_production(monkeypatch):
    vb_module = importlib.import_module("voicebox_studio_creator.voicebox")
    client = vb_module.Voicebox("http://127.0.0.1:1")
    answers = iter([vb_module.VoiceboxError("busy", 503), vb_module.VoiceboxError("busy", 503), {"id": "g1", "status": "completed"}])

    def generation(_generation_id):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(client, "generation", generation)
    monkeypatch.setattr(vb_module.time, "sleep", lambda _seconds: None)
    assert client.wait(["g1"], poll=0.01)["g1"]["status"] == "completed"


def test_standing_rules_bring_earlier_chapters_up_to_date(creator):
    imported = creator.import_book(epub([("The Wine", CHAPTER_TWO)]), "wine.epub")
    work_id, part_id = imported["work_id"], imported["book"]["chapters"][0]["part"]
    wait_for(creator, creator.interpret(work_id, part_id, {})["job"])
    sign = next(s for s in creator.store.part(work_id, part_id)["segments"] if s["text"] == "'Closed'")
    assert sign["role"] == "speech"  # the interpretation took the quoted sign for a line
    creator.add_rule(work_id, {"text": "A single quoted word inside narration is not dialogue."})
    job = wait_for(creator, creator.apply_rules(work_id)["job"])
    assert job["result"]["changed"] == 1
    sign = next(s for s in creator.store.part(work_id, part_id)["segments"] if s["id"] == sign["id"])
    assert sign["role"] == "narration"
    assert sign["speaker"] == "narrator"
    assert "STANDING RULES FROM THE AUTHOR" in next(p for t, p in creator.assistant.calls if t == "revise")


def test_waiting_for_a_chapter_asks_once_per_batch_not_once_per_take(monkeypatch):
    vb_module = importlib.import_module("voicebox_studio_creator.voicebox")
    client = vb_module.Voicebox("http://127.0.0.1:1")
    ids = [f"g{k}" for k in range(300)]
    monkeypatch.setattr(client, "_json", lambda method, path, body=None, timeout=60: {"batch_id": "b1", "generations": [{"id": g} for g in ids]})
    client.batch([{"profile_id": "v", "text": "x"}] * 300, "qwen")
    rounds = {"n": 0}

    def batch_status(batch_id):
        rounds["n"] += 1
        return [{"id": g, "status": "completed" if rounds["n"] > 1 else "generating"} for g in ids]

    monkeypatch.setattr(client, "batch_status", batch_status)
    monkeypatch.setattr(client, "generation", lambda _g: (_ for _ in ()).throw(AssertionError("asked per take")))
    monkeypatch.setattr(vb_module.time, "sleep", lambda _seconds: None)
    assert len(client.wait(ids, poll=0.01)) == 300
    assert rounds["n"] == 2  # two requests for 300 takes


def test_understanding_a_book_and_staging_it_are_two_decisions(creator):
    imported = creator.import_book(epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)]), "tea.epub")
    work_id, first = imported["work_id"], imported["book"]["chapters"][0]["part"]
    wait_for(creator, creator.read_book(work_id)["job"])
    work = creator.store.work(work_id)
    assert [v["key"] for v in work["vision"]["options"]] == ["A", "B"]
    assert work["vision"]["chosen"]["name"] == "Dry nonsense"
    assert work["vision"]["by"] == "director"
    assert "STAGING VISION (proposed by the director): Dry nonsense" in director.work_context(work, creator.store.part(work_id, first))
    # the author prefers the other staging: one click, and it guides telling, casting and every later interpretation
    creator.update_book(work_id, {"vision": {"choose": "B"}})
    work = creator.store.work(work_id)
    assert work["vision"]["chosen"]["name"] == "A warm romp"
    assert work["bible"]["telling"] == "lively"
    prompt = director.interpret_prompt(work, creator.store.part(work_id, first), [], 0, None)
    assert "A twinkling grandfather" in prompt
    assert "THE TELLING THE STAGING VISION ASKS FOR: lively" in prompt
    wait_for(creator, creator.read_book(work_id)["job"])  # a later reading never replaces the author's choice
    assert creator.store.work(work_id)["vision"]["chosen"]["key"] == "B"
    # an intention of the author's own: it is the staging, and the next reading starts from it
    wait_for(creator, creator.read_book(work_id, {"intention": "A warm, humorous Christmas tale with a charming elderly narrator."})["job"])
    work = creator.store.work(work_id)
    assert work["vision"]["chosen"]["idea"].startswith("A warm, humorous")
    assert "THE AUTHOR'S INTENTION FOR THIS PRODUCTION: A warm" in [p for t, p in creator.assistant.calls if t == "read"][-1]


def test_a_reading_never_gives_a_cast_character_an_accent_and_a_standard_is_no_accent():
    for phrase in ("Unmarkiertes Standarddeutsch", "Standarddeutsch mit leicht umgangssprachlicher Färbung", "Hochdeutsch", "ohne Akzent", "neutral"):
        assert director.real_accent(phrase) == "", phrase
    assert director.real_accent("leichter schottischer Akzent") == "leichter schottischer Akzent"
    work = {"bible": {}, "characters": [{"id": "scrooge", "name": "Scrooge", "aliases": [], "voice": {"profile_id": "v1"}}]}
    result = {"people": [{"name": "Scrooge", "aliases": [], "accent": "a Yorkshire accent", "chapters": [], "arc": []}], "places": [], "motifs": []}
    bw.apply_reading(work, result, {})
    assert not work["characters"][0].get("accent")  # an accent would re-record his takes: that is the author's decision


def test_each_staging_can_be_heard_as_its_narrator_speaking_the_same_words(creator):
    imported = creator.import_book(epub([("The Table", CHAPTER_ONE), ("The Wine", CHAPTER_TWO)]), "tea.epub")
    work_id, first = imported["work_id"], imported["book"]["chapters"][0]["part"]
    wait_for(creator, creator.read_book(work_id)["job"])
    wait_for(creator, creator.prepare(work_id, first, {"preview": False})["job"])
    narrator_voice = next(c for c in creator.store.work(work_id)["characters"] if c["role"] == "narrator")["voice"]["profile_id"]
    wait_for(creator, creator.audition_stagings(work_id)["job"])
    work = creator.store.work(work_id)
    auditions = work["vision"]["auditions"]
    assert set(auditions) == {"A", "B"}
    narrator = next(c for c in work["characters"] if c["role"] == "narrator")
    assert narrator["voice"]["profile_id"] == narrator_voice  # hearing changes nothing; keeping a candidate would
    texts = {creator.vb.generations[a["generation"]]["text"] for a in auditions.values()}
    assert len(texts) == 1  # every staging speaks the same words
    assert {c.get("staging") for c in narrator["voice"]["candidates"] if c["id"] in {a["generation"] for a in auditions.values()}} == {"A", "B"}


def test_a_production_moves_to_another_store_whole_and_verified(creator, tmp_path):
    tr = importlib.import_module("voicebox_studio_creator.transfer")
    sl = importlib.import_module("voicebox_studio_creator.soundlib")
    imported = creator.import_book(epub([("The Table", CHAPTER_ONE)]), "tea.epub")
    work_id, part_id = imported["work_id"], imported["book"]["chapters"][0]["part"]
    wait_for(creator, creator.prepare(work_id, part_id, {"preview": True})["job"])
    asset = sl.Library(creator.store).add(base.speech("rain on a window pane"), "rain.wav", kind="ambience", title="Rain")
    creator.store.update_work(work_id, lambda w: w.setdefault("sounds", []).append({"id": "fx01", "kind": "ambience", "name": "Rain", "asset": asset["id"]}))
    source_files = sorted(p.relative_to(creator.store.work_dir(work_id)) for p in creator.store.work_dir(work_id).rglob("*") if p.is_file())
    target = tmp_path / "permanent"
    report = tr.copy_work(creator.store.root, target, work_id)
    assert report["target_check"]["problems"] == []
    assert report["target_check"]["takes"] == report["source_check"]["takes"] > 0
    assert report["sounds_new"] == [asset["id"]]
    copied = st.CreatorStore(target)
    assert sl.Library(copied).get(asset["id"])["title"] == "Rain"
    assert sorted(p.relative_to(copied.work_dir(work_id)) for p in copied.work_dir(work_id).rglob("*") if p.is_file() and p.name != "events.jsonl") \
        == [p for p in source_files if p.name != "events.jsonl"]
    with pytest.raises(st.CreatorError):
        tr.copy_work(creator.store.root, target, work_id)  # never over a work that is already there
    assert not any(p.name.startswith(".incoming-") for p in (target / "works").iterdir())
