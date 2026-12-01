"""The book operations of the Creator (ADR-0018): import a whole book, see how it was understood, correct its
structure, read it once as a whole, prepare and preview a chapter, approve cast and chapters, keep standing rules.

A mixin of ``service.Creator``: the same object the routes, the UI and agents call. Everything that calls the
assistant or renders audio is a job; quick edits answer directly and are one undo step each.
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import uuid
from typing import Any

from . import books as bk
from . import bookwork as bw
from . import director
from . import document as doc
from . import store as st
from .production import Job
from .steps import recorded

READ_PARALLEL = 4
BOOK_SETTINGS = {"cast_review": ("ask", "auto"), "thoughts": doc.THOUGHTS, "accent_hold": ("on", "off")}


def _entry_label(_self, _work_id: str, entry_id: str, patch: dict) -> str:
    if "include" in patch:
        return "Included in the production" if patch["include"] else "Left out of the production"
    return "Book structure"


class BookOps:
    """Book operations; ``self`` is the Creator (store, flows, jobs, history, assistant)."""

    # ── import ───────────────────────────────────────────────────────────
    def import_book(self, data: bytes, filename: str, options: dict | None = None) -> dict:
        """A whole book from a file (EPUB, HTML, Markdown, text): its structure, what each piece is, a chapter (or a
        story) for every piece of the story. Nothing is interpreted, cast or rendered: the author sees first how the
        book was understood. ``options``: ``title``, ``form`` (novel | collection), ``language``."""
        options = options or {}
        if not data:
            raise st.CreatorError("The file is empty.", 400)
        try:
            book = bk.structure(bk.read_file(data, filename))
        except bk.BookError as error:
            raise st.CreatorError(str(error), 400, "not_a_book") from error
        if not any(e["include"] for e in book["entries"]):
            raise st.CreatorError("No text of a story was found in this file.", 400, "not_a_book")
        meta = book["meta"]
        language = str(options.get("language") or meta.get("language") or "en")[:2].lower()
        form = options.get("form") if options.get("form") in bk.FORMS else book["form"]
        title = str(options.get("title") or "").strip() or bk.display_title(meta)
        work = self.store.create_work(title, "book", language)
        work_id = work["id"]
        folder = self.store.book_dir(work_id)
        extension = (re.search(r"\.([A-Za-z0-9]{1,8})$", filename or "") or [None, "bin"])[1].lower()
        st.atomic_write_bytes(folder / f"source.{extension}", data)
        st.atomic_write(folder / "entries.json", json.dumps({e["id"]: e["text"] for e in book["entries"]}, ensure_ascii=False))
        entries = [{k: v for k, v in e.items() if k != "text"} for e in book["entries"]]
        record = {
            "format": book["format"], "file": f"source.{extension}", "filename": (filename or "")[-200:], "imported_at": st.now(),
            "meta": {**{k: meta.get(k) for k in ("title", "creators", "translators", "publisher", "identifier", "date", "rights", "source",
                                                 "description") if meta.get(k)}, "language": language},
            "form": form, "form_why": book["form_why"] if form == book["form"] else "chosen at import", "form_by": "import" if form == book["form"] else "author",
            "entries": entries, "items": book["items"], "notes": len(book["notes"]),
        }

        def setup(target: dict) -> None:
            target["book"] = record
            target.setdefault("settings", {}).update({"cast_review": "ask"})
            if form == "collection":
                target["bible"]["format"] = "A collection of independent stories, told by one narrator."

        self.store.update_work(work_id, setup)
        kind = "story" if form == "collection" else "chapter"
        texts = {e["id"]: e["text"] for e in book["entries"]}
        created = self.store.create_parts(work_id, [
            {"title": e["title"], "text": texts[e["id"]], "kind": kind, "entry": e["id"], "source": texts[e["id"]],
             **({"group": e["group"]} if e.get("group") else {})}
            for e in entries if e["include"]])
        parts = {p["entry"]: p["id"] for p in created}
        self.store.update_work(work_id, lambda w: [e.update({"part": parts.get(e["id"])}) for e in w["book"]["entries"]] and None)
        self.store.log(work_id, "book.imported", {"format": book["format"], "entries": len(entries), "parts": len(created), "form": form,
                                                  "repairs": len(book["items"])})
        self.history.add_version(work_id, kind="initial", label=f"Imported “{title}”", dedupe=False)
        return {"work_id": work_id, **self.book(work_id)}

    def _book(self, work: dict) -> dict:
        book = work.get("book")
        if not book:
            raise st.CreatorError("This work was not imported as a book.", 409, "not_a_book")
        return book

    def _entry_texts(self, work_id: str) -> dict[str, str]:
        value = st.read_json(self.store.book_dir(work_id) / "entries.json")
        return value if isinstance(value, dict) else {}

    # ── the book as the author sees it ───────────────────────────────────
    def book(self, work_id: str) -> dict:
        """The book with every piece, what it is and where its chapter stands; the people the reading found."""
        work = self.store.work(work_id)
        book = self._book(work)
        running = self.jobs.active(work_id)
        by_part = {p["id"]: p for p in work.get("parts", [])}
        speakers_by_part: dict[str, int] = {}
        for character in work.get("characters", []):
            for part_id in character.get("chapters") or []:
                speakers_by_part[part_id] = speakers_by_part.get(part_id, 0) + 1
        chapters = []
        for entry in book.get("entries", []):
            if not entry.get("part") or entry["part"] not in by_part:
                continue
            index = by_part[entry["part"]]
            if not index.get("segments") and index.get("status") == "draft":
                # not prepared yet: everything needed is in the work's own index - a book of 200 tales opens at once
                part_id = entry["part"]
                state = {"stage": "imported", "words": int(entry.get("words") or 0), "running": [j.get("title") for j in running if j.get("part_id") == part_id],
                         "unvoiced": [], "proposed": [], "speakers": speakers_by_part.get(part_id, 0)}
                summary = index.get("summary", "")
            else:
                view = doc.view(work, self.store.part(work_id, entry["part"]))
                state = bw.chapter_state(work, view, running)
                summary = view.get("summary", "")
            chapters.append({"entry": entry["id"], "part": entry["part"], "title": index.get("title") or entry["title"], "group": entry.get("group", ""),
                             "summary": summary, "minutes": round(state.get("words", 0) / (130 if work.get("language") == "de" else 150), 1), **state})
        people = []
        for character in work.get("characters", []):
            people.append({"id": character["id"], "name": character.get("name"), "role": character.get("role"), "story": character.get("story"),
                           "first_part": character.get("first_part"), "chapters": character.get("chapters") or [], "arc": character.get("arc") or [],
                           "accent": character.get("accent", ""), "voice": (character.get("voice") or {}).get("profile_name"),
                           "status": (character.get("voice") or {}).get("status"), "description": character.get("description", "")})
        return {"work": work, "book": {**book, "chapters": chapters, "people": people, "rules": work.get("rules") or []}, "jobs": running,
                "history": self.history_brief(work_id)}

    @recorded("Book details", scope="work")
    def update_book(self, work_id: str, patch: dict) -> dict:
        """``form`` (novel | collection), ``meta`` (title, creators, translators, publisher, date, rights, source, edition,
        notes - for a later publication; nothing here is checked against rights), ``settings`` (``cast_review``: ask | auto,
        ``thoughts``: character | narrator, ``accent_hold``: on | off)."""
        def change(work: dict) -> None:
            book = self._book(work)
            if patch.get("form") in bk.FORMS and patch["form"] != book.get("form"):
                if patch["form"] == "novel" and any(c.get("story") for c in work.get("characters", [])):
                    raise st.CreatorError("The stories already have casts of their own. Make a copy to treat them as one novel.", 409)
                book.update(form=patch["form"], form_why="chosen by the author", form_by="author")
            if isinstance(patch.get("meta"), dict):
                meta = book.setdefault("meta", {})
                for key in ("title", "publisher", "date", "rights", "source", "edition", "notes", "description"):
                    if isinstance(patch["meta"].get(key), str):
                        meta[key] = patch["meta"][key].strip()[:2000]
                for key in ("creators", "translators"):
                    if isinstance(patch["meta"].get(key), list):
                        meta[key] = [str(v).strip()[:120] for v in patch["meta"][key] if str(v).strip()][:8]
            if isinstance(patch.get("vision"), dict):
                self._stage(work, patch["vision"])
            if isinstance(patch.get("settings"), dict):
                settings = work.setdefault("settings", {})
                for key, allowed in BOOK_SETTINGS.items():
                    if patch["settings"].get(key) in allowed:
                        settings[key] = patch["settings"][key]

        self.store.update_work(work_id, change)
        return self.book(work_id)

    @staticmethod
    def _stage(work: dict, wish: dict) -> None:
        """The staging of the work: ``{"choose": key}`` one of the proposed visions, ``{"intention": text}`` the
        author's own idea (it becomes the vision itself and guides the next reading), ``{"intention": ""}`` back to the
        director's proposal."""
        vision = work.setdefault("vision", {})
        if isinstance(wish.get("choose"), str) and bw.choose_vision(work, wish["choose"], by="author") is None:
            raise st.CreatorError("This staging was not proposed.", 404)
        if isinstance(wish.get("intention"), str):
            text = " ".join(wish["intention"].split())[:800]
            vision["intention"] = text
            if text:
                vision.update(chosen={"key": "author", "name": "Your intention", "idea": text, "narrator": "", "telling": "", "sound": ""},
                              by="author", at=st.now())
            elif vision.get("options"):
                bw.choose_vision(work, vision.get("recommended") or vision["options"][0]["key"], by="director")
            else:
                vision.pop("chosen", None)
                vision["by"] = "director"

    @recorded(_entry_label, scope="all")
    def update_entry(self, work_id: str, entry_id: str, patch: dict) -> dict:
        """One piece of the book: ``include`` (a chapter is made for it, or - when nothing was produced from it yet - taken
        out again), ``role``, ``title``, ``merge_next`` (it and the next piece are one chapter)."""
        work = self.store.work(work_id)
        book = self._book(work)
        entries = book["entries"]
        index = next((k for k, e in enumerate(entries) if e["id"] == entry_id), None)
        if index is None:
            raise st.CreatorError("This piece of the book does not exist.", 404, "not_found")
        entry = entries[index]
        texts = self._entry_texts(work_id)
        if patch.get("merge_next"):
            if index + 1 >= len(entries):
                raise st.CreatorError("There is no piece after this one.", 400)
            following = entries[index + 1]
            for other in (entry, following):
                if other.get("part") and self.store.part(work_id, other["part"]).get("segments"):
                    raise st.CreatorError("A chapter that was already prepared cannot be joined. Remove its preparation first.", 409)
            texts[entry_id] = st_text = f"{texts.get(entry_id, '')}\n\n{texts.get(following['id'], '')}".strip()
            st.atomic_write(self.store.book_dir(work_id) / "entries.json", json.dumps(texts, ensure_ascii=False))
            if following.get("part"):
                self.store.delete_part(work_id, following["part"])

            def join(target: dict) -> None:
                target_entries = target["book"]["entries"]
                first = next(e for e in target_entries if e["id"] == entry_id)
                first.update(chars=len(st_text), words=len(st_text.split()))
                target["book"]["entries"] = [e for e in target_entries if e["id"] != following["id"]]

            self.store.update_work(work_id, join)
            if entry.get("part"):
                self.store.update_part(work_id, entry["part"], lambda p: p.update({"text": st_text, "source": st_text}) and None)
            self.store.log(work_id, "book.merged", {"entry": entry_id, "with": following["id"]})
            return self.book(work_id)
        if isinstance(patch.get("title"), str) and patch["title"].strip():
            title = patch["title"].strip()[:200]
            self.store.update_work(work_id, lambda w: next(e for e in w["book"]["entries"] if e["id"] == entry_id).update({"title": title}) and None)
            if entry.get("part"):
                self.store.update_part(work_id, entry["part"], lambda p: p.update({"title": title}) and None)
        if patch.get("role") in bk.ROLES:
            self.store.update_work(work_id, lambda w: next(e for e in w["book"]["entries"] if e["id"] == entry_id).update(
                {"role": patch["role"], "why": "set by the author"}) and None)
        if "include" in patch:
            self._include(work_id, entry_id, bool(patch["include"]), texts)
        return self.book(work_id)

    def _include(self, work_id: str, entry_id: str, include: bool, texts: dict[str, str]) -> None:
        work = self.store.work(work_id)
        entry = next(e for e in work["book"]["entries"] if e["id"] == entry_id)
        if include and not entry.get("part"):
            kind = "story" if st.is_collection(work) else "chapter"
            text = texts.get(entry_id, "")
            part = self.store.create_parts(work_id, [{"title": entry["title"], "text": text, "source": text, "kind": kind, "entry": entry_id}])[0]

            def place(target: dict) -> None:
                order = [e["id"] for e in target["book"]["entries"]]
                for e in target["book"]["entries"]:
                    if e["id"] == entry_id:
                        e.update(part=part["id"], include=True)
                position = {e.get("part"): order.index(e["id"]) for e in target["book"]["entries"] if e.get("part")}
                # chapters stay in the order of the book; parts that are not from the book keep their place at the end
                target["parts"].sort(key=lambda p: position.get(p["id"], len(order)))

            self.store.update_work(work_id, place)
        elif not include and entry.get("part"):
            part = self.store.part(work_id, entry["part"])
            if part.get("segments"):
                raise st.CreatorError("This chapter was already prepared. Remove it in the chapter itself (⋯ → Remove) to leave it out.", 409)
            self.store.delete_part(work_id, entry["part"])
            self.store.update_work(work_id, lambda w: next(e for e in w["book"]["entries"] if e["id"] == entry_id).update(
                {"part": None, "include": False}) and None)
        else:
            self.store.update_work(work_id, lambda w: next(e for e in w["book"]["entries"] if e["id"] == entry_id).update({"include": include}) and None)

    @recorded("Initial letters", scope="all")
    def fix_initials(self, work_id: str, payload: dict) -> dict:
        """``{"initials": {"<image file>": "S"}}``: the letter behind a drop-cap picture, when the import guessed it
        wrong or was unsure. Chapters that were not prepared yet get the corrected text; a prepared one is marked for
        interpretation."""
        work = self.store.work(work_id)
        book = self._book(work)
        wanted = {str(k).rsplit("/", 1)[-1]: str(v)[:1].upper() for k, v in (payload.get("initials") or {}).items() if str(v)[:1].isalpha()}
        if not wanted:
            raise st.CreatorError("Say which picture stands for which letter.", 400)
        fixed = {**((book.get("fixed") or {}).get("initials") or {}), **wanted}
        data = (self.store.book_dir(work_id) / book["file"]).read_bytes()
        again = bk.structure(bk.read_file(data, book.get("filename") or book["file"]), {"initials": fixed})
        texts = self._entry_texts(work_id)
        current = {e["id"] for e in book["entries"]}
        changed = []
        for entry in again["entries"]:  # ids are positions in the book; a joined piece is longer and is left alone
            old = texts.get(entry["id"])
            if entry["id"] in current and old is not None and old != entry["text"] and abs(len(old) - len(entry["text"])) <= 3:
                texts[entry["id"]] = entry["text"]
                changed.append(entry["id"])
        st.atomic_write(self.store.book_dir(work_id) / "entries.json", json.dumps(texts, ensure_ascii=False))

        def remember(target: dict) -> None:
            target["book"].setdefault("fixed", {})["initials"] = fixed
            target["book"]["items"] = again["items"]

        self.store.update_work(work_id, remember)
        by_entry = {e["id"]: e.get("part") for e in book["entries"]}
        for entry_id in changed:
            part_id = by_entry.get(entry_id)
            if not part_id:
                continue

            def update(part: dict, text=texts[entry_id]) -> None:
                if part.get("segments"):
                    part["needs_interpretation"] = True
                part["text"] = text if not part.get("segments") else part["text"]
                part["source"] = text

            self.store.update_part(work_id, part_id, update)
        return {**self.book(work_id), "changed": changed}

    # ── reading the whole book ───────────────────────────────────────────
    def read_book(self, work_id: str, payload: dict | None = None) -> dict:
        """Read the book as a whole before any chapter is produced (a job): one call per chapter, then one that brings
        them together - the people with their development from chapter to chapter, places, motifs, premise and
        telling. A collection is not read as a whole; each story is understood when it is prepared."""
        payload = payload or {}
        work = self.store.work(work_id)
        book = self._book(work)
        if book.get("form") == "collection" and not payload.get("force"):
            raise st.CreatorError("A collection is read story by story: prepare the story you want to produce.", 409, "collection")
        if not self.assistant.status()["ready"]:
            raise st.CreatorError("Reading the book needs the assistant. You can still prepare a chapter without it.", 401, "assistant_required")
        wanted = payload.get("parts") if isinstance(payload.get("parts"), list) else None
        if isinstance(payload.get("intention"), str) and payload["intention"].strip():
            self.store.update_work(work_id, lambda w: self._stage(w, {"intention": payload["intention"]}))
        return {"job": self.jobs.start("read", "Read the book", lambda job: self._read_flow(job, work_id, wanted), work_id=work_id)}

    def _read_flow(self, job: Job, work_id: str, wanted: list[str] | None) -> None:
        work = self.store.work(work_id)
        order = [e["part"] for e in work["book"]["entries"] if e.get("part")]
        part_ids = [p for p in order if wanted is None or p in wanted]
        digests: dict[str, dict] = {}
        known = {p: (self.store.part(work_id, p).get("reading") or None) for p in part_ids}
        todo = [p for p in part_ids if not known[p]]
        digests.update({p: d for p, d in known.items() if d})
        job.progress("read", f"Reading {len(todo)} chapter{'s' if len(todo) != 1 else ''}", 0, len(todo) + 1)
        done = {"n": 0}

        def one(part_id: str) -> tuple[str, dict]:
            part = self.store.part(work_id, part_id)
            reply = self.assistant.json("read", bw.READ_CHAPTER_INSTRUCTIONS, bw.chapter_prompt(work, part, order.index(part_id) + 1, len(order)),
                                        ("summary",))
            return part_id, bw.normalise_chapter(reply, part.get("text") or "")

        with concurrent.futures.ThreadPoolExecutor(max_workers=READ_PARALLEL) as pool:
            for part_id, digest in pool.map(one, todo):
                job.check()
                digests[part_id] = digest

                def keep(part: dict, digest=digest) -> None:
                    part["reading"] = digest
                    if not part.get("summary"):
                        part["summary"] = digest["summary"]

                self.store.update_part(work_id, part_id, keep)
                done["n"] += 1
                job.progress(done=done["n"], message=f"Read “{self.store.part(work_id, part_id).get('title')}”")
        job.check()
        job.progress(message="Bringing the chapters together: the people, their development, places and motifs")
        pairs = [(self.store.part(work_id, p), digests[p]) for p in order if p in digests]
        reply = self.assistant.json("read", bw.BRING_TOGETHER_INSTRUCTIONS, bw.together_prompt(self.store.work(work_id), pairs), ("people",))
        result = bw.normalise_together(reply, [p for p in order if p in digests], digests)
        counts: dict = {}
        speaking = {s.get("speaker") for p in order for s in self.store.part(work_id, p).get("segments", []) if s.get("speaker")}
        self.store.update_work(work_id, lambda w: counts.update(bw.apply_reading(w, result, digests, speaking)) or None)
        job.progress(done=done["n"] + 1)
        self.store.log(work_id, "book.read", {"chapters": len(pairs), "people": len(result["people"]), "added": len(counts.get("added", []))}, by="assistant")
        names = [c.get("name") for c in self.store.work(work_id)["characters"] if c["id"] in counts.get("added", [])]
        job.log(f"Read {len(pairs)} chapter{'s' if len(pairs) != 1 else ''}: {len(result['people'])} people who speak"
                + (f" ({', '.join(names[:12])}{'…' if len(names) > 12 else ''})" if names else "") + ".")
        if result.get("telling"):
            job.log(f"Telling: {result['telling']}. {result.get('telling_why') or ''}".strip())
        vision = self.store.work(work_id).get("vision") or {}
        if result.get("visions"):
            names = " · ".join(v["name"] for v in result["visions"])
            chosen = (vision.get("chosen") or {}).get("name")
            job.log(f"Staging: {len(result['visions'])} ways proposed ({names}); "
                    + ("your intention stays the staging." if vision.get("by") == "author" else f"using “{chosen}” until you choose."))
        if result.get("form") and result["form"] != work["book"].get("form"):
            job.log(f"The reading takes this book for a {result['form']} ({result.get('form_why')}); the book stays a {work['book'].get('form')} until you change it.")
        job.result(people=len(result["people"]), added=counts.get("added", []), chapters=len(pairs))

    # ── hearing the stagings: the narrator each one asks for ─────────────
    def audition_stagings(self, work_id: str, payload: dict | None = None) -> dict:
        """Hear the proposed stagings before choosing one (a job): for every staging, the narrator it describes is
        designed once and speaks the same passage of the book - three short clips that differ only in what the
        staging asks of the voice that carries most of the book. They are candidates of the narrator, nothing more:
        the narrator's voice changes only when the author keeps one (``…/characters/<narrator>/candidates/<gen>/keep``)."""
        payload = payload or {}
        work = self.store.work(work_id)
        options = (work.get("vision") or {}).get("options") or []
        if not options:
            raise st.CreatorError("There are no stagings to hear yet: read the book first.", 409)
        narrator = next((c for c in work.get("characters", []) if c.get("role") == "narrator"), None)
        if narrator is None:
            raise st.CreatorError("The book has no narrator yet: prepare its first chapter.", 409)
        wanted = [o for o in options if not payload.get("keys") or o["key"] in payload["keys"]]
        passage = self._audition_passage(work_id, work)

        def flow(job: Job) -> None:
            job.progress("design", f"Designing the narrator of {len(wanted)} staging{'s' if len(wanted) != 1 else ''}", 0, len(wanted))
            for k, option in enumerate(wanted):
                job.check()
                current = self.store.work(work_id)
                person = dict(st.character(current, narrator["id"]) or narrator)
                brief = ""
                if self.assistant.status()["ready"]:
                    wish = (f"Design the narrator for this staging of the book: {option['name']} - {option['idea']} "
                            f"The narrator: {option.get('narrator') or '-'}. Describe that narrator's voice only. A voice "
                            "design needs one concrete voice: where the staging leaves the narrator's gender open, decide "
                            "it as this staging would cast it - never 'unspecified' or 'gender-neutral'.")
                    reply = self.assistant.json("cast", director.CAST_INSTRUCTIONS, director.cast_prompt(current, [person], [], set(), wish), ("cast",))
                    brief = ((director.normalise_cast(reply, [person], [], set()).get(person["id"]) or {}).get("design") or {}).get("brief", "")
                brief = brief or director.fallback_brief({**person, "voice_brief": option.get("narrator") or person.get("voice_brief", "")}, current.get("language") or "en")
                before = {c["id"] for c in ((person.get("voice") or {}).get("candidates") or [])}
                self.flows._design_voices(job, work_id, [(person, brief, passage, option["name"])], keep=False, count=1)
                after = (st.character(self.store.work(work_id), person["id"]) or {}).get("voice") or {}
                new = [c for c in after.get("candidates") or [] if c["id"] not in before and c.get("status") == "ok"]
                if new:
                    generation = new[-1]["id"]

                    def remember(target: dict, key=option["key"], generation=generation, brief=brief) -> None:
                        target.setdefault("vision", {}).setdefault("auditions", {})[key] = {"generation": generation, "brief": brief, "at": st.now()}
                        for candidate in (st.character(target, narrator["id"]) or {}).get("voice", {}).get("candidates") or []:
                            if candidate["id"] == generation:
                                candidate["staging"] = key

                    self.store.update_work(work_id, remember)
                job.progress(done=k + 1)
            job.log("Every staging has its narrator to hear. Keep one as the narrator's voice in its card, or leave the voice as it is.")

        return {"job": self.jobs.start("design", "Hear the stagings", flow, work_id=work_id)}

    def _audition_passage(self, work_id: str, work: dict) -> str:
        """The same words for every staging: a narrated passage of 180-330 characters, from the first prepared
        chapter (its preview first), else the opening of the book."""
        for entry in work.get("parts", []):
            part = self.store.part(work_id, entry["id"])
            if not part.get("segments"):
                continue
            preview = set((part.get("preview") or {}).get("segments") or [])
            narration = [s for s in part["segments"] if s.get("role") == "narration" and 180 <= len(doc.spoken(s)) <= 330]
            narration.sort(key=lambda s: (s["id"] not in preview, -len(doc.spoken(s))))
            if narration:
                return doc.spoken(narration[0])
        texts = self._entry_texts(work_id)
        for entry in (work.get("book") or {}).get("entries") or []:
            body = " ".join(line for line in texts.get(entry["id"], "").split("\n") if line and not line.startswith("#"))
            if len(body) > 120:
                return body[:320].rsplit(" ", 1)[0]
        raise st.CreatorError("There is no narrated passage to hear the stagings with.", 409)

    # ── a chapter: prepare, preview, approve ─────────────────────────────
    def prepare(self, work_id: str, part_id: str, payload: dict | None = None) -> dict:
        """Prepare a chapter (a job): tidy, interpret in the knowledge of the book, cast the people who speak in it
        (proposed, for the author's ears), optionally plan its sound, optionally record a preview. ``auto``: produce
        the whole chapter right after, without waiting for approval."""
        payload = payload or {}
        note = str(payload.get("note") or "")
        with_preview = payload.get("preview", True) is not False
        with_sound = bool(payload.get("sound"))
        auto = bool(payload.get("auto"))

        def flow(job: Job) -> None:
            if self.store.part(work_id, part_id).get("origin") == "imported":
                self.flows.tidy(job, work_id, part_id)
                job.check()
            self.flows.interpret(job, work_id, part_id, note=note, cast=True)
            job.check()
            if with_sound and self.assistant.status()["ready"] and self.store.part(work_id, part_id).get("segments"):
                self.flows.sound_direction(job, work_id, part_id)
                job.check()
                self.flows.source_sounds(job, work_id, part_id=part_id)
                job.check()
            if auto:
                self.flows.produce(job, work_id, part_id, reason="first")
                return
            if with_preview and self.vb.healthy():
                try:
                    self.flows.preview(job, work_id, part_id)
                except st.CreatorError as error:
                    job.log(f"No preview: {error}")
            work = self.store.work(work_id)
            proposed = [c["name"] for c in st.visible_cast(work, self.store.part(work_id, part_id)) if (c.get("voice") or {}).get("status") == "proposed"]
            job.log("Ready for your ears: " + (f"{len(proposed)} proposed voice{'s' if len(proposed) != 1 else ''} to hear and approve, then produce the chapter."
                                               if proposed else "produce the chapter when you are happy with the preview."))

        title = "Prepare and produce" if auto else "Prepare the chapter"
        return {"job": self.jobs.start("pipeline", title, flow, work_id=work_id, part_id=part_id)}

    def preview(self, work_id: str, part_id: str, payload: dict | None = None) -> dict:
        """Record and mix a representative stretch of about a minute (``segments``: the author's own choice)."""
        payload = payload or {}
        ids = [str(i) for i in payload.get("segments") or []] if isinstance(payload.get("segments"), list) else None
        return {"job": self.jobs.start("produce", "Preview", lambda job: self.flows.preview(job, work_id, part_id, ids or None),
                                       work_id=work_id, part_id=part_id)}

    @recorded("Cast approved", scope="work")
    def approve_cast(self, work_id: str, payload: dict | None = None) -> dict:
        """Confirm the proposed voices - of the people of one chapter (``part``) or of the whole work. A confirmed voice
        is kept for every later chapter; nothing is designed again for it."""
        payload = payload or {}
        part_id = payload.get("part") if isinstance(payload.get("part"), str) else None
        speakers: set[str] | None = None
        if part_id:
            work = self.store.work(work_id)
            part = self.store.part(work_id, part_id)
            speakers = {(doc.voice_owner(work, s) or {}).get("id") for s in part.get("segments", []) if st.is_spoken(s, work)}
        confirmed: list[str] = []

        def change(work: dict) -> None:
            for character in work.get("characters", []):
                voice = character.get("voice") or {}
                if voice.get("status") == "proposed" and voice.get("profile_id") and (speakers is None or character["id"] in speakers):
                    voice["status"] = "confirmed"
                    confirmed.append(character["name"])

        self.store.update_work(work_id, change)
        if confirmed:
            self.store.log(work_id, "cast.approved", {"part": part_id, "characters": confirmed[:40]})
        return {**self.work(work_id), "confirmed": confirmed}

    @recorded("Chapter approved")
    def approve_part(self, work_id: str, part_id: str, payload: dict | None = None) -> dict:
        """The author approves a chapter as it sounds now (its newest mix); ``approved: false`` withdraws it. An
        approved chapter that changes afterwards shows it ("changed since approval") - the approval is never moved."""
        payload = payload or {}
        approve = payload.get("approved", True) is not False

        def change(part: dict) -> None:
            if not approve:
                part.pop("approved", None)
                return
            cuts = [c for c in part.get("cuts") or [] if not c.get("preview")]
            if not cuts:
                raise st.CreatorError("Produce the chapter first: an approval is for what you heard.", 409)
            part["approved"] = {"at": st.now(), "cut": cuts[-1]["id"]}

        self.store.update_part(work_id, part_id, change)
        self.store.log(work_id, "part.approved" if approve else "part.approval_withdrawn", {"part": part_id})
        return self.part(work_id, part_id)

    # ── standing rules: corrections that hold for the whole work ─────────
    @recorded("Standing rule", scope="work")
    def add_rule(self, work_id: str, payload: dict) -> dict:
        """A rule the director applies in every chapter ("single quoted words in narration are not dialogue", "Petunia is
        Mrs. Dursley"). It guides every later interpretation and every note; ``apply_rules`` brings chapters that were
        interpreted before up to date."""
        text = " ".join(str(payload.get("text") or "").split())[:300]
        if not text:
            raise st.CreatorError("Write the rule first.", 400)
        rule = {"id": f"r{uuid.uuid4().hex[:6]}", "text": text, "by": payload.get("by") if payload.get("by") in {"author", "director"} else "author",
                "at": st.now(), "on": True, **({"from_note": str(payload.get("note"))[:300]} if payload.get("note") else {})}
        self.store.update_work(work_id, lambda w: w.setdefault("rules", []).append(rule))
        self.store.log(work_id, "rule.added", {"rule": rule["id"], "text": text, "by": rule["by"]})
        return {**self.work(work_id), "rule": rule}

    @recorded("Standing rule", scope="work")
    def update_rule(self, work_id: str, rule_id: str, patch: dict) -> dict:
        def change(work: dict) -> None:
            rule = next((r for r in work.get("rules") or [] if r["id"] == rule_id), None)
            if rule is None:
                raise st.CreatorError("This rule does not exist.", 404)
            if isinstance(patch.get("text"), str) and patch["text"].strip():
                rule["text"] = " ".join(patch["text"].split())[:300]
            if isinstance(patch.get("on"), bool):
                rule["on"] = patch["on"]

        self.store.update_work(work_id, change)
        return self.work(work_id)

    @recorded("Standing rule removed", scope="work")
    def delete_rule(self, work_id: str, rule_id: str) -> dict:
        self.store.update_work(work_id, lambda w: w.update({"rules": [r for r in w.get("rules") or [] if r["id"] != rule_id]}))
        return self.work(work_id)

    def apply_rules(self, work_id: str, payload: dict | None = None) -> dict:
        """Bring chapters that were interpreted before a rule existed up to date (a job): the director reads each of them
        with the standing rules as its note and applies the smallest set of changes - speakers, roles, what is heard.
        Nothing is recorded: the changed passages are simply marked for the next *Produce*."""
        payload = payload or {}
        work = self.store.work(work_id)
        rules = [r["text"] for r in work.get("rules") or [] if r.get("on", True)]
        if not rules:
            raise st.CreatorError("There are no standing rules to apply.", 400)
        if not self.assistant.status()["ready"]:
            raise st.CreatorError("Applying rules needs the assistant.", 401, "assistant_required")
        wanted = payload.get("parts") if isinstance(payload.get("parts"), list) else None
        targets = [p["id"] for p in work.get("parts", []) if (wanted is None or p["id"] in wanted) and p.get("segments")]
        note = "Apply the work's standing rules to this chapter; change only what they concern: " + " / ".join(rules)

        def flow(job: Job) -> None:
            job.progress("revise", f"Checking {len(targets)} chapter{'s' if len(targets) != 1 else ''}", 0, len(targets))
            total = 0
            for k, part_id in enumerate(targets):
                job.check()
                work_now, part = self.store.work(work_id), self.store.part(work_id, part_id)
                reply = self.assistant.json("revise", director.REVISE_INSTRUCTIONS,
                                            director.revise_prompt(st.scoped(work_now, part), part, note, [], "part"), ("changes",))
                plan = director.normalise_revision(reply, work_now, part)
                plan["note"], plan["rule"] = note, ""
                plan["characters"] = [c for c in plan.get("characters") or [] if not c.get("voice")]
                if plan["changes"]:
                    touched = self._apply(work_id, part_id, plan)
                    total += len(plan["changes"])
                    job.log(f"{part.get('title')}: {len(plan['changes'])} passage{'s' if len(plan['changes']) != 1 else ''} changed"
                            + (f", {len(touched)} to record again." if touched else "."))
                job.progress(done=k + 1)
            job.result(changed=total)

        return {"job": self.jobs.start("revise", "Apply the standing rules", flow, work_id=work_id)}

    # ── voices asked for in a note ───────────────────────────────────────
    def _voice_requests(self, work_id: str, plan: dict) -> list[tuple[str, str]]:
        """Apply ``{"use": name}`` voice requests of a plan at once; return the ``design`` requests (character, note),
        which need a job."""
        designs: list[tuple[str, str]] = []
        uses = [(c["id"], c["voice"]["use"]) for c in plan.get("characters") or [] if (c.get("voice") or {}).get("use")]
        if uses:
            voices = {v["name"].lower(): v for v in self.flows.voices()}
            for character_id, name in uses:
                voice = voices.get(name.lower())
                if voice is not None:
                    self.flows._assign(work_id, character_id, {"profile_id": voice["id"], "profile_name": voice["name"], "kind": voice["kind"],
                                                               "source": "manual", "status": "confirmed", "why": plan.get("note", "")[:200]}, by="assistant")
        for update in plan.get("characters") or []:
            if (update.get("voice") or {}).get("design"):
                designs.append((update["id"], update["voice"]["design"]))
        return designs

    def _remember_rule(self, work_id: str, plan: dict) -> None:
        if plan.get("rule"):
            rule = {"id": f"r{uuid.uuid4().hex[:6]}", "text": plan["rule"], "by": "director", "at": st.now(), "on": True,
                    "from_note": str(plan.get("note") or "")[:300]}
            self.store.update_work(work_id, lambda w: w.setdefault("rules", []).append(rule))
            self.store.log(work_id, "rule.added", {"rule": rule["id"], "text": rule["text"], "by": "director"})


def voice_names(voices: list[dict], language: str) -> list[str]:
    """Saved voices a note may name, in the work's language first."""
    own = [v["name"] for v in voices if v.get("language") == language]
    return own + [v["name"] for v in voices if v.get("language") != language][: max(0, 60 - len(own))]


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []
