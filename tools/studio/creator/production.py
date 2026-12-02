"""Background jobs and the flows they run: interpret, cast, render with screening and retakes, cut.

Jobs run in daemon threads of the companion and persist their state (``jobs/<id>.json``), so a reloaded page shows
them and an interrupted production continues where it stopped: pending takes are written into the part before the
wait, and "produce" only ever renders what the document still needs.

Quality policy of a render (harvest 2026-11-25, sections 4 and 5):
candidates only where they pay (strong or very short lines get two), every take is screened with reasons, a take
that *fails* is retaken automatically (new sample, up to two rounds), a take that only *warns* or is a strong
delivery is kept and marked for the user's ears. The screen removes failures; it never claims the best take.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
import zlib
from typing import Any

from . import bookwork as bw
from . import brackets as br
from . import director
from . import document as doc
from . import history as hs
from . import intake as ik
from . import mix as mx
from . import music as mu
from . import screen as sc
from . import sound as sd
from . import soundlib as sl
from . import store as st
from . import text as tx
from . import words as wd
from .llm import LLMError
from .voicebox import VoiceboxError

MAX_ROWS_PER_REQUEST = 24
RETAKE_ROUNDS = 2
MIN_FREE_BYTES = 1_500_000_000
DESIGN_CANDIDATES = 2


# ── jobs ─────────────────────────────────────────────────────────────────


class Cancelled(Exception):
    pass


class Job:
    """The handle a flow reports through."""

    def __init__(self, runner: Jobs, data: dict) -> None:
        self._runner = runner
        self.data = data
        self._saved = 0.0
        self._cancel = threading.Event()

    @property
    def id(self) -> str:
        return self.data["id"]

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    def progress(self, phase: str | None = None, message: str | None = None, done: int | None = None, total: int | None = None) -> None:
        if phase is not None and phase != self.data.get("phase"):
            self.data["phase"] = phase
            self.data["done"], self.data["total"] = 0, 0
        if message is not None:
            self.data["message"] = message
        if done is not None:
            self.data["done"] = done
        if total is not None:
            self.data["total"] = total
        self.save()

    def log(self, message: str) -> None:
        self.data.setdefault("log", []).append({"at": time.strftime("%H:%M:%S"), "message": message})
        del self.data["log"][:-80]
        self.data["message"] = message
        self.save(force=True)

    def result(self, **values: Any) -> None:
        self.data.setdefault("result", {}).update(values)
        self.save(force=True)

    def save(self, force: bool = False) -> None:
        if force or time.time() - self._saved > 0.4:
            self._saved = time.time()
            self._runner.store.save_job(self.data)


class Jobs:
    def __init__(self, store: st.CreatorStore) -> None:
        self.store = store
        self.around = None  # ``around(data, flow) -> flow``: the Creator wraps flows to keep their history (ADR-0014)
        self._live: dict[str, Job] = {}
        self._lock = threading.RLock()
        self.render_lock = threading.Lock()  # one render flow at a time: the server has one GPU slot anyway
        self._recover()

    def _recover(self) -> None:
        for job in self.store.jobs(limit=50):
            if job.get("status") == "running":
                job.update({"status": "interrupted", "message": "Studio was closed while this was running. Start it again to continue.",
                            "finished_at": st.now()})
                self.store.save_job(job)

    def start(self, kind: str, title: str, flow, *, work_id: str | None = None, part_id: str | None = None, cut: str | None = None) -> dict:
        data = {"id": f"j{time.strftime('%y%m%d%H%M%S')}{uuid.uuid4().hex[:6]}", "kind": kind, "title": title, "work_id": work_id, "part_id": part_id,
                "status": "running", "phase": "", "message": "Starting", "done": 0, "total": 0, "log": [], "result": {}, "error": None,
                "started_at": st.now(), "finished_at": None, **({"cut": cut} if cut else {})}
        if self.around is not None:
            flow = self.around(data, flow)
        job = Job(self, data)
        with self._lock:
            self._live[job.id] = job
        self.store.save_job(data)

        def run() -> None:
            try:
                flow(job)
                data["status"] = "done"
                if not data.get("message") or data["message"] == "Starting":
                    data["message"] = "Done"
            except Cancelled:
                data.update({"status": "cancelled", "message": "Stopped."})
            except Exception as error:  # noqa: BLE001 - a job must always end in a state the user can read
                data.update({"status": "failed", "error": str(error) or type(error).__name__, "code": getattr(error, "code", "failed"),
                             "message": str(error) or type(error).__name__})
            finally:
                data["finished_at"] = st.now()
                self.store.save_job(data)
                with self._lock:
                    self._live.pop(job.id, None)

        threading.Thread(target=run, name=f"creator-{kind}", daemon=True).start()
        return data

    def get(self, job_id: str) -> dict:
        with self._lock:
            live = self._live.get(job_id)
        if live is not None:
            return live.data
        job = self.store.job(job_id)
        if job is None:
            raise st.CreatorError("This job does not exist.", 404)
        return job

    def cancel(self, job_id: str) -> dict:
        with self._lock:
            live = self._live.get(job_id)
        if live is not None:
            live._cancel.set()
            live.data["message"] = "Stopping…"
        return self.get(job_id)

    def active(self, work_id: str | None = None) -> list[dict]:
        with self._lock:
            return [job.data for job in self._live.values() if work_id is None or job.data.get("work_id") == work_id]


# ── flows ────────────────────────────────────────────────────────────────


class Flows:
    """The long-running operations. ``assistant`` is ``llm.Assistant``; ``voicebox`` is ``voicebox.Voicebox``."""

    def __init__(self, store: st.CreatorStore, assistant, voicebox, jobs: Jobs) -> None:
        self.store = store
        self.assistant = assistant
        self.vb = voicebox
        self.jobs = jobs
        self.history: hs.History | None = None  # set by the Creator: mixes record their state and keep what versions name
        self._asr_model: str | None = None
        self.library = sl.Library(store)       # every sound ever found or imported, shared by all works (ADR-0016)
        self.sources: list = [sl.Openverse()]  # where sounds are looked for; each has ``search`` and ``fetch``

    # ── write ────────────────────────────────────────────────────────────
    def write(self, job: Job, work_id: str, part_id: str, premise: str, *, kind: str = "", minutes: float = 3.0, note: str = "") -> None:
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        job.progress("write", "Writing the script")
        reply = self.assistant.json("write", director.WRITE_INSTRUCTIONS,
                                    director.write_prompt(work, premise, kind=kind or work.get("kind", ""), minutes=minutes,
                                                          language=work.get("language", "en"), existing=part.get("text", "") if note else "", note=note,
                                                          revising=bool(note and part.get("text"))),
                                    ("text",))
        written = director.normalise_written(reply)
        job.check()

        def change(target: dict) -> None:
            target.update({"text": written["text"], "origin": "written", "text_locked": False, "brief": premise, "status": "draft",
                           "segments": [], "scenes": [], "writer_notes": written["notes"]})
            if written["title"]:
                target["title"] = written["title"]

        self.store.update_part(work_id, part_id, change)
        if written["kind"] and work.get("kind") == "other":
            self.store.update_work(work_id, lambda w: w.update({"kind": written["kind"]}))
        self.store.log(work_id, "part.written", {"part": part_id, "chars": len(written["text"])}, by="assistant")
        job.log(f"Script written: {len(written['text'].split())} words.")
        job.result(writer_notes=written["notes"])

    # ── intake ───────────────────────────────────────────────────────────
    def tidy(self, job: Job, work_id: str, part_id: str, *, note: str = "", keep: list[str] | None = None, recipe: list[dict] | None = None,
             always: bool = False) -> dict:
        """Tidy an imported text (``intake``): page furniture, split words, broken lines, other ways of writing speakers.
        The words never change; what is not certain is listed for review. The raw text stays in ``part["source"]``.
        Without ``always`` a text the diagnosis finds tidy is left alone and nobody is asked."""
        part = self.store.part(work_id, part_id)
        source = part.get("source") or part.get("text") or ""
        if not source.strip():
            return {}
        previous = part.get("intake") or {}
        if keep is None:
            keep = list(previous.get("keep") or [])
        if recipe is None and keep and previous.get("recipe") is not None and not note.strip():
            recipe = previous["recipe"]  # a reverted item: the same recipe, one exception more
        diagnosis = ik.diagnose(source)
        if not always and not ik.needs_tidying(diagnosis) and recipe is None:
            return {}
        job.progress("tidy", "Tidying the imported text")
        assistant = self.assistant if self.assistant.status()["ready"] else None
        record = ik.tidy(source, assistant=assistant, note=note, keep=keep, recipe=recipe,
                         shape=previous.get("shape") or "auto", ask=bool(note.strip()))
        cleaned = record.pop("text")
        changed = {"n": False}

        def change(target: dict) -> None:
            target.setdefault("source", source)
            if cleaned != target.get("text"):
                changed["n"] = True
                target["text"] = cleaned
                if target.get("segments"):
                    target["needs_interpretation"] = True
            target["intake"] = {**record, "at": st.now(), "note": note.strip()[:300]}

        self.store.update_part(work_id, part_id, change)
        summary = record.get("summary") or {}
        words = {"drop_lines": "lines removed", "join_hyphenated": "split words joined", "unwrap": "line breaks joined",
                 "speaker_lines": "speakers recognised", "clean_characters": "invisible characters removed", "replace": "layout fixes"}
        done = ", ".join(f"{n} {words.get(op, op)}" for op, n in summary.items())
        review = sum(1 for item in record.get("items", []) if not item.get("sure"))
        job.log(f"Text tidied: {done or 'nothing to change'}" + (f"; {review} to check" if review else "") + "."
                + (f" {len(record['rejected'])} rule{'s' if len(record['rejected']) != 1 else ''} rejected because it would change words." if record.get("rejected") else ""))
        self.store.log(work_id, "part.tidied", {"part": part_id, "by": record.get("by"), "summary": summary, "review": review,
                                                "rejected": len(record.get("rejected") or [])}, by="assistant" if record.get("by") == "assistant" else "system")
        return {"changed": changed["n"], "summary": summary, "review": review}

    # ── interpret ────────────────────────────────────────────────────────
    def understand(self, job: Job, work_id: str, part_id: str, note: str = "") -> tuple[list[dict], dict]:
        """Phase 1: read the part, add its new characters to the cast. Returns the atoms and the understanding."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if not (part.get("text") or "").strip():
            raise st.CreatorError("There is no text to interpret yet.", 400)
        shape = (part.get("intake") or {}).get("shape")
        normalised, atoms = tx.atomize(part["text"], shape if shape in {"script", "prose"} else "auto")
        atom_dicts = [atom.as_dict() for atom in atoms]
        part["text"] = normalised
        job.progress("interpret", f"Understanding {len(atom_dicts)} passages")
        if not self.assistant.status()["ready"]:
            understanding, annotations = _plain_interpretation(atom_dicts)
            understanding["_annotations"] = annotations
            job.log("No assistant connected: speakers come from the script's names only, without directions.")
        else:
            understanding = director.understand(self.assistant, st.scoped(work, part), part, atom_dicts, author_note=note or part.get("brief", ""),
                                                progress=lambda message: job.progress(message=message))
        job.check()
        created: list[str] = []

        def change(target_work: dict, target_part: dict) -> None:
            target_part["text"] = normalised
            target_part["new_characters"] = []
            created.extend(doc.add_characters(target_work, target_part, understanding.get("characters", [])))
            # the telling is known before the voices are cast: a lively tale needs a storyteller who can move
            if understanding.get("telling") and not target_part.get("telling_locked"):
                target_part["telling"], target_part["telling_why"] = understanding["telling"], understanding.get("telling_why", "")
            bible = target_work.setdefault("bible", {})
            if understanding.get("telling") and not bible.get("telling"):
                bible["telling"] = target_part.get("telling") or understanding["telling"]

        self.store.update_both(work_id, part_id, change)
        if created:
            names = [st.character(self.store.work(work_id), c)["name"] for c in created]
            job.log("New in this part: " + ", ".join(names) + ".")
        if understanding.get("telling"):
            job.log(f"Told {understanding['telling']}" + (f": {understanding['telling_why']}" if understanding.get("telling_why") else "."))
        return atom_dicts, understanding

    def direct(self, job: Job, work_id: str, part_id: str, atom_dicts: list[dict], understanding: dict, note: str = "") -> None:
        """Phase 2: speaker and delivery for every passage, then write the interpretation into the documents."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if "_annotations" in understanding:
            annotations = understanding["_annotations"]
        else:
            annotations = director.direct(self.assistant, st.scoped(work, part), part, atom_dicts, understanding, author_note=note or part.get("brief", ""),
                                          progress=lambda message: job.progress(message=message))
        job.check()
        stats: dict = {}

        def change(target_work: dict, target_part: dict) -> None:
            # cast and segments change under one lock so they can never disagree
            stats.update(doc.apply_interpretation(target_work, target_part, atom_dicts, understanding, annotations))
            target_part.pop("needs_interpretation", None)

        self.store.update_both(work_id, part_id, change)
        self.store.log(work_id, "part.interpreted", {"part": part_id, **{k: v for k, v in stats.items()}}, by="assistant")
        self.read_brackets(job, work_id, part_id)
        new = stats.get("new_characters", [])
        job.log(f"Interpreted: {len(self.store.part(work_id, part_id)['segments'])} passages, "
                f"{len(new)} new character{'s' if len(new) != 1 else ''}"
                + (f", {stats['uncertain']} speaker{'s' if stats['uncertain'] != 1 else ''} to check" if stats.get("uncertain") else "") + ".")
        job.result(new_characters=new, uncertain=stats.get("uncertain", 0), memory_updates=stats.get("updates", 0))

    def read_brackets(self, job: Job, work_id: str, part_id: str) -> int:
        """Round brackets are read the way a narrator would (``brackets``): a gloss as an apposition, an aside between
        pauses, a direction left out - in the reading form only. Passages that already have takes keep theirs: their
        reading is proposed in the script instead (``Creator.brackets``). Returns how many passages it set."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        wanted = [s for s in part.get("segments", []) if br.has_brackets(s, work) and not s.get("takes") and "spoken" not in (s.get("locked") or [])]
        if not wanted:
            return 0
        read_from = {s["id"]: br.source(s) for s in wanted}
        readings = br.propose(self.assistant, st.scoped(work, part), [br.item(s, work) for s in wanted], log=job.log)
        done: list[str] = []

        def change(target: dict) -> None:
            for seg in target.get("segments", []):
                reading = readings.get(seg["id"])
                # unchanged since it was read: the same words, still no take, still no reading of the author's
                if reading and br.source(seg) == read_from.get(seg["id"]) and not seg.get("takes") and "spoken" not in (seg.get("locked") or []):
                    br.apply(seg, reading)
                    done.append(seg["id"])

        self.store.update_part(work_id, part_id, change)
        if done:
            kinds = [k for s in done for k in readings[s]["kinds"]]
            summary = ", ".join(f"{kinds.count(k)} {br.KIND_WORDS[k]}" for k in br.KINDS if kinds.count(k))
            by = "the assistant" if any(readings[s]["by"] == "assistant" for s in done) else "rules"
            job.log(f"Brackets read aloud in {len(done)} passage{'s' if len(done) != 1 else ''} ({summary}; by {by}).")
            self.store.log(work_id, "brackets.read", {"part": part_id, "ids": done[:40], "kinds": summary}, by="assistant" if by != "rules" else "system")
        return len(done)

    def interpret(self, job: Job, work_id: str, part_id: str, note: str = "", cast: bool = False) -> None:
        """Understand, then direct. With ``cast`` the voices are cast while the lines are being directed."""
        atoms, understanding = self.understand(job, work_id, part_id, note)
        caster, failure = None, []
        early = self.cast_scope(work_id, part_id)  # a book casts who speaks in this chapter, not the whole book at once
        if cast and any(not (c.get("voice") or {}).get("profile_id") for c in self.store.work(work_id)["characters"]
                        if early is None or c["id"] in early):
            def run() -> None:
                try:
                    self.cast(job, work_id, early, note=note, part_id=part_id)
                except Exception as error:  # noqa: BLE001 - re-raised on the job's own thread below
                    failure.append(error)

            caster = threading.Thread(target=run, name="creator-cast", daemon=True)
            caster.start()
        try:
            self.direct(job, work_id, part_id, atoms, understanding, note)
        finally:
            if caster is not None:
                caster.join()
        if failure:
            raise failure[0]
        if cast:
            later = self.cast_scope(work_id, part_id, speaking=True)
            if later is None or later:
                self.cast(job, work_id, later, note=note, part_id=part_id)  # anyone who only turned up in the lines

    # ── cast ─────────────────────────────────────────────────────────────
    def voices(self) -> list[dict]:
        """Saved voices a production can use (drafts are not voices)."""
        out = []
        for profile in self.vb.profiles():
            if profile.get("voice_type") not in {"cloned", "preset"}:
                continue
            if profile.get("voice_type") == "preset" and profile.get("preset_engine") != "qwen_custom_voice":
                continue  # a built-in speaker of another engine cannot be rendered on the Creator's paths
            origin = profile.get("origin") or {}
            out.append({"id": profile["id"], "name": profile.get("name", ""), "language": profile.get("language", ""),
                        "kind": "preset" if profile.get("voice_type") == "preset" else ("designed" if origin.get("kind") == "voice_design" else "cloned"),
                        "description": (profile.get("description") or origin.get("instruct") or "")[:300]})
        return out

    def cast_scope(self, work_id: str, part_id: str, *, speaking: bool = False) -> list[str] | None:
        """Who a chapter of a book casts (ADR-0018): the narrator and the open characters who speak in it - by the
        reading of the book before the lines are directed, by the lines themselves afterwards (``speaking``). A
        later chapter casts its newcomers; nobody is designed before the chapter that needs them is prepared.
        ``None`` for a work that is not a book: every open character, as before."""
        work = self.store.work(work_id)
        if not work.get("book"):
            return None
        part = self.store.part(work_id, part_id)
        visible = st.visible_cast(work, part)
        if speaking:
            speakers = {(doc.voice_owner(work, s) or {}).get("id") for s in part.get("segments", []) if st.is_spoken(s, work)}
            return [c["id"] for c in visible if c["id"] in speakers and not (c.get("voice") or {}).get("profile_id")]
        # before the lines are directed only the narrator and the people who carry the book (several chapters, an arc):
        # a minor part the reading thought might speak is cast once the lines show that it does
        return [c["id"] for c in visible if not (c.get("voice") or {}).get("profile_id")
                and (c.get("role") == "narrator" or (part_id in (c.get("chapters") or []) and (len(c.get("chapters") or []) >= 2 or c.get("arc"))))]

    def cast(self, job: Job, work_id: str, character_ids: list[str] | None = None, note: str = "", design_only: bool = False,
             part_id: str | None = None) -> None:
        work = self.store.work(work_id)
        wanted = [c for c in work["characters"] if (c["id"] in character_ids if character_ids else not (c.get("voice") or {}).get("profile_id"))]
        if not wanted:
            if character_ids:
                job.log("Everyone already has a voice.")
            return
        voices = self.voices()
        language = work.get("language") or "en"
        candidates = [] if design_only else sorted((v for v in voices if v["language"] == language), key=lambda v: v["name"].lower())
        # in a collection only the voices of the same story are taken; the voices of the other tales are an ensemble
        # the caster may reuse (one storyteller company for many tales, not a new voice for every king)
        part = self.store.part(work_id, part_id) if part_id and st.is_collection(work) else None
        others = [c for c in work["characters"] if c not in wanted]
        visible = {c["id"] for c in st.visible_cast(work, part)} if part is not None else {c["id"] for c in others}
        taken = {(c.get("voice") or {}).get("profile_id") for c in others if c["id"] in visible} - {None}
        ensemble = {(c.get("voice") or {}).get("profile_id") for c in others if c["id"] not in visible} - {None} - taken
        job.progress("cast", f"Casting {len(wanted)} voice{'s' if len(wanted) != 1 else ''}")
        decisions: dict[str, dict] = {}
        if self.assistant.status()["ready"]:
            reply = self.assistant.json("cast", director.CAST_INSTRUCTIONS, director.cast_prompt(work, wanted, candidates, taken, note, ensemble),
                                        ("cast",))
            decisions = director.normalise_cast(reply, wanted, candidates, taken)
        by_id = {v["id"]: v for v in voices}
        designs = []
        for character in wanted:
            decision = decisions.get(character["id"])
            if decision and decision.get("profile_id"):
                voice = by_id[decision["profile_id"]]
                self._assign(work_id, character["id"], {
                    "profile_id": voice["id"], "profile_name": voice["name"], "kind": voice["kind"], "source": "library", "status": "proposed",
                    "why": decision["why"], "alternatives": [{"profile_id": a, "profile_name": by_id[a]["name"]} for a in decision["alternatives"] if a in by_id],
                }, by="assistant")
                job.log(f"{character['name']}: {voice['name']}")
            else:
                design = (decision or {}).get("design") or {}
                designs.append((character, design.get("brief") or director.fallback_brief(character, language),
                                design.get("audition") or director.default_audition(character, language), (decision or {}).get("why", "")))
        if designs:
            self._design_voices(job, work_id, designs)

    def _assign(self, work_id: str, character_id: str, voice: dict, by: str = "user") -> None:
        def change(work: dict) -> None:
            target = st.character(work, character_id)
            if target is None:
                return
            previous = target.get("voice") or {}
            if previous.get("profile_id") and previous["profile_id"] != voice.get("profile_id"):
                voice.setdefault("replaced", previous.get("profile_name"))
            voice["candidates"] = voice.get("candidates") or previous.get("candidates") or []
            voice["brief"] = voice.get("brief") or previous.get("brief") or ""
            voice["audition"] = voice.get("audition") or previous.get("audition") or ""
            voice["assigned_at"] = st.now()
            target["voice"] = voice

        self.store.update_work(work_id, change)
        self.store.log(work_id, "voice.assigned", {"character": character_id, "voice": voice.get("profile_name"), "source": voice.get("source")}, by=by)

    def _design_draft(self, work: dict) -> str:
        """The design draft that collects this work's voice candidates (a draft is a container, never a voice)."""
        draft_id = (work.get("settings") or {}).get("design_draft_id")
        if draft_id and self.vb.profile(draft_id) is not None:
            return draft_id
        name = f"Creator · {work['title']}"[:86]
        try:
            draft = self.vb.create_design_draft(name, work.get("language") or "en", "Voices designed for this production.")
        except VoiceboxError:
            draft = self.vb.create_design_draft(f"{name} {uuid.uuid4().hex[:4]}", work.get("language") or "en", "Voices designed for this production.")
        self.store.update_work(work["id"], lambda w: w.setdefault("settings", {}).update({"design_draft_id": draft["id"]}))
        return draft["id"]

    def _design_voices(self, job: Job, work_id: str, designs: list[tuple[dict, str, str, str]], keep: bool = True, count: int = DESIGN_CANDIDATES) -> None:
        work = self.store.work(work_id)
        if not self.vb.capabilities().get("voice_design", True):
            raise st.CreatorError("This Voicebox server cannot design voices. Choose saved voices for the remaining characters.", 409)
        draft_id = self._design_draft(work)
        language = work.get("language") or "en"
        rows, owners = [], []
        for character, brief, audition, _why in designs:
            for _ in range(count):
                rows.append({"profile_id": draft_id, "text": audition[:900], "language": language, "instruct": brief})
                owners.append(character["id"])
        job.progress("design", f"Designing {len(designs)} new voice{'s' if len(designs) != 1 else ''} ({len(rows)} candidates)", 0, len(rows))
        with self.jobs.render_lock:
            queued = self.vb.batch(rows, "qwen_voice_design", batch_size=4, seed=_seed(work_id, "design", str(time.time())))
            ids = [g["id"] for g in queued["generations"]]
            done = {"n": 0}

            def tick(_record: dict) -> None:
                done["n"] += 1
                job.progress(done=done["n"])

            try:
                records = self.vb.wait(ids, cancelled=job.cancelled, on_progress=tick)
            finally:
                if job.cancelled():
                    self.vb.cancel_batch(queued["batch_id"], ids)
        job.check()
        model = self._asr()
        for character, brief, audition, why in designs:
            candidates = []
            for generation_id, owner in zip(ids, owners):
                if owner != character["id"]:
                    continue
                record = records.get(generation_id) or {}
                entry = {"id": generation_id, "at": st.now(), "status": "failed" if record.get("status") != "completed" else "ok", "brief": brief}
                if entry["status"] == "ok":
                    wav = self.vb.audio(generation_id)
                    self.store.put_audio(work_id, generation_id, wav)
                    samples, rate = sc.read_wav(wav)
                    measures = sc.measure(samples, rate)
                    verdict = sc.judge(measures, audition, self.vb.transcribe(wav, language, model) if model else None, language)
                    analysis = self.vb.analysis(generation_id) or {}
                    gender = analysis.get("gender") or {}
                    if gender.get("flip_suspected"):
                        verdict["reasons"].append({"level": "warn", "code": "gender", "message": "May not match the described gender."})
                        verdict["level"] = "warn" if verdict["level"] == "ok" else verdict["level"]
                    if not 3.0 <= measures["duration_s"] <= 29.5:
                        verdict["reasons"].append({"level": "fail", "code": "reference_length", "message": "Too short or too long to become a voice."})
                        verdict["level"] = "fail"
                    entry.update({"screen": verdict, "duration": measures["duration_s"]})
                else:
                    entry["screen"] = {"level": "fail", "reasons": [{"level": "fail", "code": "render", "message": record.get("error") or "Rendering failed."}], "measures": {}}
                candidates.append(entry)
            usable = [c for c in sc.rank(candidates) if c["screen"]["level"] != "fail"]

            def remember(target_work: dict, character_id=character["id"], new=candidates, brief=brief, audition=audition) -> None:
                target = st.character(target_work, character_id)
                if target is None:
                    return
                voice = target.get("voice") or {}
                voice["candidates"] = (voice.get("candidates") or []) + new
                voice["brief"], voice["audition"] = brief, audition
                target["voice"] = voice if voice.get("profile_id") else {**voice, "profile_id": None, "status": "open"}

            self.store.update_work(work_id, remember)
            if not usable:
                job.log(f"{character['name']}: no usable voice candidate - choose a voice or try again.")
                continue
            if keep:
                self.keep_candidate(work_id, character["id"], usable[0]["id"], why=why, by="assistant", status="proposed")
                job.log(f"{character['name']}: new voice designed ({len(usable)} of {len(candidates)} candidates usable).")
            else:
                job.log(f"{character['name']}: {len(usable)} more voice candidate{'s' if len(usable) != 1 else ''} to hear.")

    def keep_candidate(self, work_id: str, character_id: str, generation_id: str, *, why: str = "", by: str = "user", status: str = "confirmed") -> dict:
        """Turn a design candidate into a saved voice and give it to the character."""
        work = self.store.work(work_id)
        character = st.character(work, character_id)
        if character is None:
            raise st.CreatorError("This character does not exist.", 404)
        candidate = next((c for c in ((character.get("voice") or {}).get("candidates") or []) if c["id"] == generation_id), None)
        if candidate is None:
            raise st.CreatorError("This voice candidate does not exist.", 404)
        if candidate.get("profile_id") and self.vb.profile(candidate["profile_id"]) is not None:
            profile = self.vb.profile(candidate["profile_id"])
        else:
            base = f"{character['name']} · {work['title']}"[:90]
            profile = None
            taken_names = {p.get("name") for p in self.vb.profiles()}
            name, suffix = base, 2
            while name in taken_names:  # voice names are unique on the server
                name, suffix = f"{base} {suffix}", suffix + 1
            profile = self.vb.keep_voice(generation_id, name, description=(candidate.get("brief") or "")[:480], language=work.get("language"))

        def mark(target_work: dict) -> None:
            target = st.character(target_work, character_id)
            for entry in (target.get("voice") or {}).get("candidates") or []:
                if entry["id"] == generation_id:
                    entry["profile_id"] = profile["id"]

        self.store.update_work(work_id, mark)
        self._assign(work_id, character_id, {"profile_id": profile["id"], "profile_name": profile["name"], "kind": "designed", "source": "designed",
                                             "status": status, "why": why, "generation_id": generation_id}, by=by)
        return profile

    def more_candidates(self, job: Job, work_id: str, character_id: str, brief: str = "", note: str = "") -> None:
        work = self.store.work(work_id)
        character = st.character(work, character_id)
        if character is None:
            raise st.CreatorError("This character does not exist.", 404)
        voice = character.get("voice") or {}
        language = work.get("language") or "en"
        new_brief = brief.strip() or voice.get("brief") or ""
        audition = voice.get("audition") or ""
        if (note.strip() or not new_brief or not audition) and self.assistant.status()["ready"]:
            wish = f"Design a new voice for this character. {note.strip()}".strip()
            if new_brief:
                wish += f" The previous brief was: {new_brief}"
            reply = self.assistant.json("cast", director.CAST_INSTRUCTIONS, director.cast_prompt(work, [character], [], set(), wish), ("cast",))
            design = (director.normalise_cast(reply, [character], [], set()).get(character_id) or {}).get("design") or {}
            new_brief = design.get("brief") or new_brief
            audition = design.get("audition") or audition
        self._design_voices(job, work_id, [(character, new_brief or director.fallback_brief(character, language),
                                            audition or director.default_audition(character, language), "")], keep=False)

    # ── produce ──────────────────────────────────────────────────────────
    def _asr(self) -> str | None:
        """The recogniser used for the words check: the best Whisper model that is already downloaded."""
        if self._asr_model is None:
            downloaded = {str(m.get("model_name") or m.get("name") or ""): m for m in self.vb.model_status() if m.get("downloaded")}
            self._asr_model = ""
            for size in ("turbo", "large", "medium", "small", "base"):
                if any(f"whisper-{size}" in name or name.endswith(f"-{size}") for name in downloaded):
                    self._asr_model = size
                    break
        return self._asr_model or None

    def produce(self, job: Job, work_id: str, part_id: str, *, segment_ids: list[str] | None = None, force: bool = False,
                reason: str = "first", cut: bool = True) -> None:
        """Render what the part still needs (or the given segments), screen, retake failures, pick, then cut."""
        work = self.store.work(work_id)
        free = self.store.usage(work_id)["free_bytes"]
        if free < MIN_FREE_BYTES:
            raise st.CreatorError(f"Only {free / 1e9:.1f} GB free on the Creator's drive. Free some space before rendering.", 507)
        if not self.vb.healthy():
            raise st.CreatorError("The Voicebox server is not running. Start the backend, then produce again.", 503)
        language = work.get("language") or "en"
        self.store.update_part(work_id, part_id, lambda p: p.update({"paths": doc.voice_paths(work, p, p.get("paths"))}))
        self._prepare_runons(job, work_id, part_id, segment_ids)
        if not force:
            reused = self._reuse(work_id, part_id, segment_ids)
            if reused:
                job.log(f"{reused} passage{'s' if reused != 1 else ''} already had a matching take: reused, not rendered again.")
        with self.jobs.render_lock:
            # One engine after the other, each with its own retake rounds: the server keeps at most two Qwen
            # engines loaded and unloads the Base model on every switch (measured in session 26), so a job that
            # alternated engines per round paid a model load per round.
            rendered_any = False
            for engine in doc.ENGINES:
                for round_number in range(RETAKE_ROUNDS + 1):
                    job.check()
                    work, part = self.store.work(work_id), self.store.part(work_id, part_id)
                    targets = []
                    for seg in part["segments"]:
                        if segment_ids is not None and seg["id"] not in segment_ids:
                            continue
                        info = doc.state(work, seg, part.get("paths"))
                        if info.get("engine") != engine:
                            continue
                        if round_number == 0:
                            if info["state"] in {"missing", "stale"} or (force and info["state"] == "ok") or info["state"] == "pending":
                                targets.append(seg)
                        elif seg.get("auto_retake"):
                            targets.append(seg)
                    if not targets:
                        break
                    rendered_any = True
                    label = "Rendering" if round_number == 0 else f"Checking again: {len(targets)} take{'s' if len(targets) != 1 else ''} did not pass"
                    if engine == doc.EXPRESSIVE_ENGINE:
                        label = "Performing expressive lines" if round_number == 0 else label
                        self._render_expressive(job, work, part, targets, language, label, reason if round_number == 0 else "auto-retake", round_number)
                    else:
                        self._render_round(job, work, part, targets, language, label, reason if round_number == 0 else "auto-retake", round_number, engine)
            if not rendered_any:
                work, part = self.store.work(work_id), self.store.part(work_id, part_id)
                unvoiced = [s for s in part["segments"] if doc.state(work, s, part.get("paths"))["state"] == "unvoiced"]
                job.log("Nothing to render: every passage is up to date." if not unvoiced else
                        f"{len(unvoiced)} passage{'s' if len(unvoiced) != 1 else ''} without a voice - cast them first.")
            self._coherence(work_id, part_id)
        job.check()
        part = self.store.part(work_id, part_id)
        work = self.store.work(work_id)
        view = doc.view(work, part)
        counts = view["counts"]
        if cut and counts["ok"] > 0 and not view["cut_current"] and counts["pending"] == 0:
            # a cut is made from what is there: passages that are still missing are simply not in it yet
            self.cut(job, work_id, part_id)
        if counts["flagged"]:
            job.log(f"{counts['flagged']} take{'s' if counts['flagged'] != 1 else ''} marked for your ears.")
        job.result(counts=counts)

    def preview(self, job: Job, work_id: str, part_id: str, segment_ids: list[str] | None = None) -> dict:
        """A short, representative stretch of a prepared chapter, recorded and mixed on its own (ADR-0018): about a
        minute with the narrator and the people of the chapter, so voices, direction and sound can be judged before
        the whole chapter is produced. The takes are the chapter's own - producing the chapter later reuses them.
        ``segment_ids``: the author's own choice of passages."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if not part.get("segments"):
            raise st.CreatorError("Prepare the chapter first: a preview needs its interpretation and its cast.", 400)
        if segment_ids:
            order = [s["id"] for s in part["segments"]]
            ids = [i for i in order if i in set(segment_ids)]
            chosen = {"segments": ids, "why": "the passages you chose", "by": "author"}
        else:
            chosen = bw.choose_preview(work, part) or {}
            chosen["by"] = "director"
        ids = [i for i in chosen.get("segments") or [] if st.is_spoken(st.segment(part, i) or {}, work)]
        if not ids:
            raise st.CreatorError("There is nothing to hear in this stretch.", 400)
        silent_voices = sorted({(doc.voice_owner(work, s) or {}).get("name") or "?" for s in part["segments"] if s["id"] in ids
                                and doc.state(work, s, part.get("paths"))["state"] == "unvoiced"})
        if silent_voices:
            raise st.CreatorError(f"Cast {', '.join(silent_voices)} first: the preview has lines without a voice.", 409, "needs_cast")
        job.log(f"Preview: {chosen.get('why') or len(ids)}")
        self.store.update_part(work_id, part_id, lambda p: p.update({"preview": {"segments": ids, "why": chosen.get("why", ""), "by": chosen["by"],
                                                                                "at": st.now()}}) and None)
        self.produce(job, work_id, part_id, segment_ids=ids, reason="preview", cut=False)
        job.check()
        record = self.cut(job, work_id, part_id, only=ids, preview=chosen)
        self.store.update_part(work_id, part_id, lambda p: p.setdefault("preview", {}).update({"cut": record["id"], "duration": record["duration"]}) and None)
        job.result(preview={"cut": record["id"], "segments": ids, "why": chosen.get("why", ""), "duration": record["duration"]})
        return record

    def _prepare_runons(self, job: Job, work_id: str, part_id: str, segment_ids: list[str] | None) -> None:
        """A line someone interrupts is performed in full flow (ADR-0015, in natural timing): rendered with a
        continuation nobody is meant to hear and cut where the other voice comes in. The continuation is written
        here, once per line; without the assistant or the server's word alignment the line is performed as broken
        off, as in the classic way."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if doc.dialogue_timing(work) == "classic":
            return
        wanted = [s["id"] for s in part["segments"]
                  if s.get("broken_off") and st.is_spoken(s, work) and (segment_ids is None or s["id"] in segment_ids)
                  and not (s.get("direction") or {}).get("event") and not doc.runon_more(work, s)]
        if not wanted:
            return
        fallback = "Interrupted lines are performed as broken off"
        if not self.assistant.status()["ready"]:
            job.log(f"{fallback}: performing them in full flow needs the assistant.")
            return
        if not self.vb.capabilities().get("word_alignment"):
            job.log(f"{fallback}: performing them in full flow needs the server's word alignment (restart or update the backend).")
            return
        job.progress("render", "Preparing the interrupted lines")
        try:
            more = director.continuations(self.assistant, work, part, wanted)
        except LLMError as error:
            job.log(f"{fallback}: {error}")
            return
        if not more:
            job.log(f"{fallback}: the assistant gave no usable continuation.")
            return

        def change(target: dict) -> None:
            for seg in target["segments"]:
                if seg["id"] in more:
                    seg["runon"] = {"text": more[seg["id"]], "for": st.fingerprint(doc.spoken(seg)), "by": "assistant", "at": st.now()}

        self.store.update_part(work_id, part_id, change)
        job.log(f"{len(more)} interrupted line{'s' if len(more) != 1 else ''} will be performed in full flow, then cut where the other voice comes in.")

    def _reuse(self, work_id: str, part_id: str, segment_ids: list[str] | None) -> int:
        """Going back is free: a passage whose document asks again for something it was already recorded as (the
        earlier voice, the earlier direction) gets that take back instead of a new render."""
        work = self.store.work(work_id)
        count = [0]
        self.store.update_part(work_id, part_id, lambda part: count.__setitem__(0, hs.reuse_matching(work, part, segment_ids)))
        return count[0]

    def _render_round(self, job: Job, work: dict, part: dict, targets: list[dict], language: str, label: str, reason: str, round_number: int,
                      engine: str) -> None:
        work_id, part_id = work["id"], part["id"]
        rows: list[dict] = []
        for seg in targets:
            plan = doc.route(work, seg, part.get("paths"))
            if plan is None:
                continue
            resumed = [t["id"] for t in seg.get("takes", []) if t.get("status") == "pending" and t.get("fingerprint") == doc.route_fingerprint(plan)]
            copies = 0 if resumed else (2 if ((doc.hard(seg) and round_number == 0) or seg.get("identity_retaken")) else 1)
            rows.append({"segment": seg["id"], "plan": plan, "fingerprint": doc.route_fingerprint(plan), "copies": copies, "resumed": resumed})
        total = sum(row["copies"] + len(row["resumed"]) for row in rows)
        job.progress("render", f"{label}: {len(rows)} passage{'s' if len(rows) != 1 else ''}", 0, total)
        finished = {"n": 0}
        # fast mode is an explicit trade (AGENTS.md, engines): the first pass may drop words, so its words check is
        # strict and every retake runs on the proven path
        fast = (work.get("settings") or {}).get("render") == "fast" and round_number == 0
        # one request per window: neighbours render together
        for _engine in (engine,):
            engine_rows = [row for row in rows if row["plan"]["engine"] == engine]
            for offset in range(0, len(engine_rows), MAX_ROWS_PER_REQUEST):
                job.check()
                window = engine_rows[offset: offset + MAX_ROWS_PER_REQUEST]
                items, owners = [], []
                for row in window:
                    for _ in range(row["copies"]):
                        items.append({"profile_id": row["plan"]["profile_id"], "text": row["plan"]["text"], "language": language,
                                      "instruct": row["plan"]["instruct"] or None})
                        owners.append(row)
                queued_ids: list[str] = []
                batch_id = None
                if items:
                    queued = self.vb.batch(items, engine, batch_size=4, mode="graph" if fast else "upstream",
                                           seed=_seed(work_id, part_id, engine, str(round_number), str(time.time_ns())))
                    batch_id = queued["batch_id"]
                    queued_ids = [g["id"] for g in queued["generations"]]
                    seed = (queued["generations"][0] or {}).get("seed") if queued["generations"] else None

                    def remember(target: dict, owners=owners, queued_ids=queued_ids, engine=engine, seed=seed) -> None:
                        for row, generation_id in zip(owners, queued_ids):
                            seg = st.segment(target, row["segment"])
                            if seg is not None:
                                seg.setdefault("takes", []).append({
                                    "id": generation_id, "at": st.now(), "status": "pending", "engine": engine, "profile_id": row["plan"]["profile_id"],
                                    "text": row["plan"]["text"], "instruct": row["plan"]["instruct"], "fingerprint": row["fingerprint"],
                                    "reason": reason, "seed": seed, **({"runon": dict(row["plan"]["runon"])} if row["plan"].get("runon") else {})})

                    self.store.update_part(work_id, part_id, remember)
                waiting = queued_ids + [generation_id for row in window for generation_id in row["resumed"]]
                owner_of = {generation_id: row for row, generation_id in zip(owners, queued_ids)}
                owner_of.update({generation_id: row for row in window for generation_id in row["resumed"]})

                def on_done(record: dict, owner_of=owner_of) -> None:
                    self._finish_take(work, part_id, owner_of[record["id"]], record, language, strict_words=fast)
                    finished["n"] += 1
                    job.progress(done=finished["n"])

                try:
                    self.vb.wait(waiting, cancelled=job.cancelled, on_progress=on_done)
                finally:
                    if job.cancelled() and batch_id:
                        self.vb.cancel_batch(batch_id, queued_ids)
                job.check()
                self._pick(work_id, part_id, [row["segment"] for row in window], reason, last_round=round_number == RETAKE_ROUNDS)

    def _render_expressive(self, job: Job, work: dict, part: dict, targets: list[dict], language: str, label: str, reason: str,
                           round_number: int) -> None:
        """Whisper, laugh, cry (experimental): a donor performs the line, the cast voice takes the performance over.

        Acting by demonstration (harvest 2026-11-25, idea A; server ADR-0010): pass 1 renders each line with a donor
        that has the ability - a voice designed on the spot for the character and the event, or a voice with a heard
        laugh or sob replayed in front - and keeps its acoustic codes; pass 2 replays the first two codebooks of the
        best donor take on the cast voice, twice, so the pick can prefer the take that stays the speaker (H67).
        Where the server cannot do this, the line is rendered as directed speech and says so.
        """
        work_id, part_id = work["id"], part["id"]
        capabilities = self.vb.capabilities()
        available = bool(capabilities.get("expressive_frames") and capabilities.get("hybrid_engine"))
        assets = self.vb.expression_assets() if available else []
        profiles = {p["id"]: p for p in self.vb.profiles()} if available else {}
        rows = []
        for seg in targets:
            plan = doc.route(work, seg, part.get("paths"))
            if plan is None:
                continue
            rows.append({"segment": seg["id"], "plan": plan, "fingerprint": doc.route_fingerprint(plan), "performed": available,
                         "character": st.character(work, seg.get("speaker")) or {}})
        if not rows:
            return
        if not available:
            note = "This Voicebox server has no expressive method: rendered as directed speech."
            job.log(f"{len(rows)} expressive line{'s' if len(rows) != 1 else ''}: {note}")
            self._expressive_fallback(job, work, part_id, rows, language, reason, round_number, note)
            return
        draft_id = self._design_draft(work)
        done = {"n": 0}

        # pass 1: donors
        donor_items, owners = [], []
        for row in rows:
            donor = expressive_donor(row["plan"], row["character"], assets, profiles, language, draft_id)
            row["donor"] = donor
            row["extra_s"] = donor["extra_s"]
            for item in donor["items"]:
                donor_items.append(item)
                owners.append(row)
        job.progress("render", f"{label}: {len(rows)} passage{'s' if len(rows) != 1 else ''} (donor performances)", 0,
                     len(donor_items) + 2 * len(rows))
        queued = self.vb.batch(donor_items, doc.EXPRESSIVE_ENGINE, batch_size=4, keep_codes=True,
                               seed=_seed(work_id, part_id, "donor", str(round_number), str(time.time_ns())))
        donor_ids = [g["id"] for g in queued["generations"]]

        def donor_done(_record: dict) -> None:
            done["n"] += 1
            job.progress(done=done["n"])

        try:
            records = self.vb.wait(donor_ids, cancelled=job.cancelled, on_progress=donor_done)
        finally:
            if job.cancelled():
                self.vb.cancel_batch(queued["batch_id"], donor_ids)
        job.check()
        model = self._asr()
        fallback_rows = []
        for row in rows:
            candidates = []
            for generation_id, owner in zip(donor_ids, owners, strict=True):
                if owner is not row or (records.get(generation_id) or {}).get("status") != "completed":
                    continue
                wav = self.vb.audio(generation_id)
                samples, rate = sc.read_wav(wav)
                measures = sc.measure(samples, rate)
                event = row["plan"]["event"]
                verdict = sc.judge(measures, row["plan"]["text"], self.vb.transcribe(wav, language, model) if model else None, language,
                                   event=event, extra_s=row["donor"]["extra_s"], quiet=True,
                                   voiced=sc.voiced_ratio(samples, rate) if event == "whisper" else None)
                candidates.append({"id": generation_id, "screen": verdict, "duration": measures["duration_s"]})
            usable = [c for c in sc.rank(candidates) if c["screen"]["level"] != "fail"]
            whisper = row["plan"]["event"] == "whisper"
            if whisper:
                # a voiced "whisper" has nothing to hand over: transferred, it came out as ordinary speech in a foreign
                # melody (first real run: donor 0.39 voiced -> takes 0.58 and 0.67)
                voiceless = [c for c in usable if c["screen"].get("measures", {}).get("voiced", 1.0) <= WHISPER_DONOR_VOICED]
                if usable and not voiceless:
                    row["fallback_note"] = "No donor really whispered this line: rendered as quiet directed speech."
                usable = voiceless
            if not usable:
                # donors are a draw: before giving the event up, the donor of an earlier take of this passage that
                # passed is transferred again (second real run: four donors in a row did not whisper where two had)
                proven = self._proven_donor(work_id, part_id, row)
                if proven is not None:
                    row["donor"] = {**row["donor"], **proven["donor"]}
                    row["extra_s"] = row["donor"]["extra_s"]
                    row.pop("fallback_note", None)
                    usable = [proven["take"]]
                    job.log(f"Passage {row['segment']}: no new donor qualified - the donor of an earlier take performs it again.")
            if usable:
                # among usable donors a whisper that is really voiceless comes first; a laugh or a sob that runs on
                # (a take far longer than its words) comes last
                usable.sort(key=lambda c: (c["screen"].get("measures", {}).get("voiced", 0.0) if row["plan"]["event"] == "whisper" else 0.0,
                                           c["screen"]["level"] != "ok", c["duration"]))
                row["donor_take"], row["donor_candidates"] = usable[0], candidates
            else:
                row["performed"] = False
                row.setdefault("fallback_note", "No donor performance passed the checks: rendered as directed speech.")
                fallback_rows.append(row)
        performed = [row for row in rows if row.get("donor_take")]

        # pass 2: the performance on the cast voice
        if performed:
            job.progress(message=f"{label}: transferring {len(performed)} performance{'s' if len(performed) != 1 else ''} to the cast")
            items, take_owners = [], []
            for row in performed:
                for _ in range(2):
                    items.append({"profile_id": row["plan"]["profile_id"], "text": row["plan"]["text"], "language": language,
                                  "expression": {"generation_id": row["donor_take"]["id"], "books": 2, "mode": "replay"}})
                    take_owners.append(row)
            queued = self.vb.batch(items, doc.EXPRESSIVE_ENGINE, batch_size=4,
                                   seed=_seed(work_id, part_id, "transfer", str(round_number), str(time.time_ns())))
            take_ids = [g["id"] for g in queued["generations"]]
            seed = (queued["generations"][0] or {}).get("seed") if queued["generations"] else None

            def remember(target: dict) -> None:
                for row, generation_id in zip(take_owners, take_ids, strict=True):
                    seg = st.segment(target, row["segment"])
                    if seg is not None:
                        seg.setdefault("takes", []).append({
                            "id": generation_id, "at": st.now(), "status": "pending", "engine": doc.EXPRESSIVE_ENGINE, "profile_id": row["plan"]["profile_id"],
                            "text": row["plan"]["text"], "instruct": row["plan"]["instruct"], "fingerprint": row["fingerprint"], "reason": reason, "seed": seed,
                            "method": "performance", "event": row["plan"]["event"],
                            "donor": {"take": row["donor_take"]["id"], "kind": row["donor"]["kind"], "label": row["donor"]["label"],
                                      "screen": row["donor_take"]["screen"]["level"], "extra_s": row["donor"]["extra_s"]}})

            self.store.update_part(work_id, part_id, remember)
            owner_of = dict(zip(take_ids, take_owners, strict=True))

            def take_done(record: dict) -> None:
                self._finish_take(work, part_id, owner_of[record["id"]], record, language)
                done["n"] += 1
                job.progress(done=done["n"])

            try:
                self.vb.wait(take_ids, cancelled=job.cancelled, on_progress=take_done)
            finally:
                if job.cancelled():
                    self.vb.cancel_batch(queued["batch_id"], take_ids)
            job.check()
            self._pick(work_id, part_id, [row["segment"] for row in performed], reason, last_round=round_number == RETAKE_ROUNDS)
        if fallback_rows:
            for row in fallback_rows:
                job.log(f"Passage {row['segment']}: {row['fallback_note']}")
            self._expressive_fallback(job, work, part_id, fallback_rows, language, reason, round_number, fallback_rows[0]["fallback_note"])

    def _proven_donor(self, work_id: str, part_id: str, row: dict) -> dict | None:
        """The donor behind an earlier performed take of this passage that passed every check, if the server still has it."""
        seg = st.segment(self.store.part(work_id, part_id), row["segment"]) or {}
        for take in reversed(seg.get("takes") or []):
            donor = take.get("donor") or {}
            if (take.get("method") != "performance" or take.get("status") != "ok" or take.get("fingerprint") != row["fingerprint"]
                    or (take.get("screen") or {}).get("level") != "ok" or not donor.get("take")):
                continue
            if self.vb.has_codes(donor["take"]):
                return {"take": {"id": donor["take"], "screen": {"level": donor.get("screen") or "ok", "measures": {}}, "duration": take.get("duration") or 0.0},
                        "donor": {"kind": donor.get("kind") or "designed", "label": donor.get("label") or "an earlier donor",
                                  "extra_s": float(donor.get("extra_s") or 0.0)}}
        return None

    def _expressive_fallback(self, job: Job, work: dict, part_id: str, rows: list[dict], language: str, reason: str, round_number: int, note: str) -> None:
        """Render expressive lines as directed speech (the event named in the direction) and say so on the take."""
        work_id = work["id"]
        items = []
        for row in rows:
            row["performed"] = False
            row.setdefault("fallback_note", note)
            instruct = f"{EVENT_DIRECTIONS.get(row['plan']['event'], '')} {row['plan']['instruct']}".strip()
            items.append({"profile_id": row["plan"]["profile_id"], "text": row["plan"]["text"], "language": language, "instruct": instruct})
        queued = self.vb.batch(items, doc.DIRECTED_ENGINE, batch_size=4, seed=_seed(work_id, part_id, "fallback", str(round_number), str(time.time_ns())))
        ids = [g["id"] for g in queued["generations"]]

        def remember(target: dict) -> None:
            for row, item, generation_id in zip(rows, items, ids, strict=True):
                seg = st.segment(target, row["segment"])
                if seg is not None:
                    seg.setdefault("takes", []).append({
                        "id": generation_id, "at": st.now(), "status": "pending", "engine": doc.DIRECTED_ENGINE, "profile_id": row["plan"]["profile_id"],
                        "text": row["plan"]["text"], "instruct": item["instruct"], "fingerprint": row["fingerprint"], "reason": reason,
                        "method": "directed-fallback", "event": row["plan"]["event"]})

        self.store.update_part(work_id, part_id, remember)
        owner_of = dict(zip(ids, rows, strict=True))
        try:
            self.vb.wait(ids, cancelled=job.cancelled, on_progress=lambda record: self._finish_take(work, part_id, owner_of[record["id"]], record, language))
        finally:
            if job.cancelled():
                self.vb.cancel_batch(queued["batch_id"], ids)
        job.check()
        self._pick(work_id, part_id, [row["segment"] for row in rows], reason, last_round=True)

    def _finish_take(self, work: dict, part_id: str, row: dict, record: dict, language: str, strict_words: bool = False) -> None:
        """Fetch, cache and screen one finished take, then write the verdict into the part."""
        generation_id = record["id"]
        update: dict = {"status": "failed", "error": record.get("error") or "Rendering failed.",
                        "screen": {"level": "fail", "reasons": [{"level": "fail", "code": "render", "message": record.get("error") or "Rendering failed."}], "measures": {}}}
        if record.get("status") == "completed":
            try:
                wav = self.vb.audio(generation_id)
                self.store.put_audio(work["id"], generation_id, wav)
                samples, rate = sc.read_wav(wav)
                measures = sc.measure(samples, rate)
                seg = st.segment(self.store.part(work["id"], part_id), row["segment"]) or {}
                direction = seg.get("direction") or {}
                register = mx.register_of(direction)
                model = self._asr()
                transcript = self.vb.transcribe(wav, language, model) if model else None
                event = row["plan"].get("event") or ""
                directed = row["plan"]["engine"] != doc.FAITHFUL_ENGINE
                long_enough = measures["speech_s"] >= sc.SPEAKER_MIN_SPEECH_S  # the speaker measure means nothing on a short take
                similarity = self.vb.similarity(generation_id, row["plan"]["profile_id"]) if (directed and long_enough) else None
                # a replayed performance is cut at the donor's length by design: the frame cap is not a runaway there
                truncated = not event and any("frame cap" in str(note).lower() or "runaway" in str(note).lower() for note in record.get("runtime_events") or [])
                verdict = sc.judge(measures, row["plan"]["text"], transcript, language, similarity=similarity,
                                   strong=int(direction.get("intensity") or 1) >= 4 or register in {"whisper", "shout"},
                                   quiet=register == "whisper" or bool(event), truncated=truncated, strict_words=strict_words,
                                   event=event if row.get("performed", True) else "", extra_s=float(row.get("extra_s") or 0.0),
                                   voiced=sc.voiced_ratio(samples, rate) if event == "whisper" else None)
                if event and not row.get("performed", True):
                    verdict["reasons"].append({"level": "warn", "code": "expressive_unavailable", "message": row.get("fallback_note") or
                                               "The expressive method was not available: rendered as directed speech."})
                    verdict["level"] = "warn" if verdict["level"] == "ok" else verdict["level"]
                if transcript is None:
                    verdict["words_checked"] = False
                update = {"status": "ok", "duration": measures["duration_s"], "screen": verdict, "transcript": transcript, "error": None}
                if row["plan"].get("runon"):
                    # a run-on take is only usable when the end of the written words is found in it: everything
                    # after that point is the continuation nobody is meant to hear
                    said = int(row["plan"]["runon"]["words"])
                    bounds = wd.speech_bounds(wd.take_words(self.store, self.vb, work["id"], generation_id, row["plan"]["text"],
                                                            self.store.audio_path(work["id"], generation_id)), said)
                    update["runon"] = {"words": said}
                    if bounds is not None and bounds["end"] is not None:
                        update["runon"].update(text_end_s=round(bounds["end"], 3), stops=[round(t, 3) for t in bounds["stops"]])
                    else:
                        verdict["reasons"].append({"level": "fail", "code": "runon_unsure",
                                                   "message": "The end of the written words could not be found in this take."})
                        verdict["level"] = "fail"
            except (VoiceboxError, OSError, ValueError) as error:
                update["error"] = f"The take could not be read: {error}"

        def change(target: dict) -> None:
            seg = st.segment(target, row["segment"])
            take = st.take(seg, generation_id) if seg else None
            if take is not None:
                take.update(update)

        self.store.update_part(work["id"], part_id, change)

    def _pick(self, work_id: str, part_id: str, segment_ids: list[str], reason: str, last_round: bool) -> None:
        """Choose among the new takes of each segment; mark segments whose every new take failed for a retake."""
        work = self.store.work(work_id)

        def change(part: dict) -> None:
            for segment_id in segment_ids:
                seg = st.segment(part, segment_id)
                if seg is None:
                    continue
                plan = doc.route(work, seg, part.get("paths"))
                if plan is None:
                    continue
                wanted = doc.route_fingerprint(plan)
                fresh = [t for t in seg.get("takes", []) if t.get("fingerprint") == wanted and t.get("status") in {"ok", "failed"}]
                usable = [t for t in sc.rank([t for t in fresh if t.get("status") == "ok"])
                          if (t.get("screen") or {}).get("level") != "fail" and not doc.rejected(t)]
                newest_reason = fresh[-1].get("reason") if fresh else None  # takes are appended in the order they were asked for
                drifted = bool(usable) and not last_round and not seg.get("identity_retaken") and all(
                    any(r.get("code") == "speaker" for r in (t.get("screen") or {}).get("reasons", [])) for t in usable)
                if drifted:
                    # harvest H67: the spread between samples is larger than any setting - sample again and keep
                    # the take that is most the speaker
                    seg["identity_retaken"] = True
                    seg["auto_retake"] = True
                if usable:
                    # after an explicit retake the newest usable take is the proposal; otherwise the best screened one
                    explicit = seg.get("retake") or newest_reason in {"retake", "revise"}
                    newest = [t for t in usable if t.get("reason") == newest_reason] if explicit else usable
                    choice = (newest or usable)[0]
                    if seg.get("pick") and seg["pick"] != choice["id"] and st.take(seg, seg["pick"]) is not None:
                        seg["previous_pick"] = seg["pick"]
                    seg["pick"] = choice["id"]
                    if not drifted:
                        seg.pop("auto_retake", None)
                        seg.pop("identity_retaken", None)
                    seg.pop("accepted", None)
                    seg.pop("retake", None)
                elif fresh and not last_round:
                    seg["auto_retake"] = True
                elif fresh:
                    # nothing passed after every retake: keep the least bad take audible and say so
                    seg.pop("auto_retake", None)
                    seg.pop("retake", None)
                    readable = sc.rank([t for t in fresh if t.get("status") == "ok"])
                    if readable and not (seg.get("pick") and st.take(seg, seg["pick"]) and st.take(seg, seg["pick"]).get("fingerprint") == wanted):
                        if seg.get("pick") and seg["pick"] != readable[0]["id"]:
                            seg["previous_pick"] = seg["pick"]
                        seg["pick"] = readable[0]["id"]
                        seg.pop("accepted", None)

        self.store.update_part(work_id, part_id, change)

    def _coherence(self, work_id: str, part_id: str) -> None:
        """Scene-level check the single-take screen cannot do: a pick far off its voice's usual pace is flagged."""
        work = self.store.work(work_id)

        def change(part: dict) -> None:
            paces: dict[str, list[float]] = {}
            for seg in part["segments"]:
                take = st.take(seg, seg.get("pick"))
                pace = ((take or {}).get("screen") or {}).get("measures", {}).get("pace_cps")
                if take and pace and len(seg.get("text") or "") >= 30 and st.is_spoken(seg, work):
                    paces.setdefault(seg.get("speaker") or "", []).append(pace)
            for seg in part["segments"]:
                take = st.take(seg, seg.get("pick"))
                verdict = (take or {}).get("screen")
                if not verdict:
                    continue
                verdict["reasons"] = [r for r in verdict.get("reasons", []) if r.get("code") != "pace_outlier"]
                series = sorted(paces.get(seg.get("speaker") or "", []))
                pace = verdict.get("measures", {}).get("pace_cps")
                words = f"{(seg.get('direction') or {}).get('instruct', '')}".lower()
                asked = any(w in words for w in ("slow", "fast", "quick", "hurr", "rush", "drawl", "pause", "linger", "sleep", "drows", "rapid"))
                if pace and len(series) >= 5 and len(seg.get("text") or "") >= 30 and not asked:
                    median = series[len(series) // 2]
                    if pace > 1.6 * median or pace < 0.55 * median:
                        verdict["reasons"].append({"level": "warn", "code": "pace_outlier",
                                                   "message": "Noticeably " + ("faster" if pace > median else "slower") + " than this voice's other lines."})
                        if verdict.get("level") == "ok":
                            verdict["level"] = "warn"
                    elif verdict.get("level") == "warn" and not any(r["level"] == "warn" for r in verdict["reasons"]):
                        verdict["level"] = "ok"

        self.store.update_part(work_id, part_id, change)

    # ── sound (ADR-0016) ─────────────────────────────────────────────────
    def sound_direction(self, job: Job, work_id: str, part_id: str, note: str = "", mode: str = "", scenes: list[str] | None = None) -> dict:
        """The director decides what is heard beside the voices: a stance, the places, the events and where it is
        dry - from the interpretation, the work's sound world and the music. With an existing design the iteration
        has a ``mode`` (``sound.SOUND_MODES``; default ``revise`` with a note, ``anew`` without): what is kept is
        decided in code (``sound.merge``), not by the director's memory. Returns what ``sound.from_assistant``
        returned, with the merged soundscape."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if not part.get("segments"):
            raise st.CreatorError("Interpret the text first: the sound follows its passages.", 400)
        job.progress("sound", "Reading the text for what should be heard")
        view = dict(part)
        view["score"] = mu.normalise_score(part.get("score") or {}, part, {t["id"]: t for t in work.get("music", [])})
        view["soundscape"] = sd.normalise(part.get("soundscape"), part, sd.palette(work)) if part.get("soundscape") else None
        if mode not in sd.SOUND_MODES:
            mode = "revise" if note.strip() else "anew"
        reply = self.assistant.json("sound", sd.SOUND_INSTRUCTIONS, sd.sound_prompt(director.work_context(work, part), work, view, note, mode, scenes),
                                    ("stance",))
        result = sd.from_assistant(reply, work, part, note)
        if view["soundscape"] and not sd.empty(view["soundscape"]):
            current_ids = {i["id"] for group in ("ambiences", "events") for i in view["soundscape"].get(group) or []}
            repeated = {str(i.get("id")) for group in ("ambiences", "events") for i in reply.get(group) or []
                        if isinstance(i, dict) and str(i.get("id") or "") in current_ids}
            remove = [str(r) for r in reply.get("remove") or [] if str(r) in current_ids]
            merged = sd.merge(view["soundscape"], result["soundscape"], part, mode, repeated=repeated, scenes=scenes, remove=remove)
            result["soundscape"] = sd.normalise({**merged, "by": "assistant"}, part, {e["id"]: e for e in result["sounds"]} | sd.palette(work))
            result["mode"] = mode
            job.log({"revise": "Kept everything the note did not touch.", "add": "Kept the whole design and added to it.",
                     "scenes": f"Changed only {', '.join(scenes or [])}; everything else stays.", "anew": "Designed anew."}[mode])
        music_notes: list[str] = []

        def change(target_work: dict, target_part: dict) -> None:
            known = {e["id"]: e for e in target_work.get("sounds") or []}
            target_work["sounds"] = [e if e["id"] in result["changed"] or e["id"] not in known else known[e["id"]] for e in result["sounds"]]
            bible = target_work.setdefault("bible", {})
            if result["style"] and not (bible.get("sound") or "").strip():
                bible["sound"] = result["style"]
            if not sd.empty(target_part.get("soundscape")):
                target_part["soundscape_previous"] = target_part["soundscape"]
            target_part["soundscape"] = result["soundscape"]
            if result["music"] and (target_part.get("score") or {}).get("sections"):
                tracks = {t["id"]: t for t in target_work.get("music", [])}
                score = mu.normalise_score(target_part["score"], target_part, tracks)
                music_notes[:] = mu.adjust(score, result["music"])
                if music_notes:
                    target_part["score"] = mu.normalise_score(score, target_part, tracks)

        self.store.update_both(work_id, part_id, change)
        scape = result["soundscape"]
        places = sum(1 for a in scape["ambiences"] if a["sound"])
        self.store.log(work_id, "sound.proposed", {"part": part_id, "stance": scape["stance"], "ambiences": places, "events": len(scape["events"]),
                                                   "dropped": len(result["dropped"]), "note": note[:200]}, by="assistant")
        stance = sd.STANCE_WORDS.get(scape["stance"] or "off", "Voices only")
        if places or scape["events"]:
            job.log(f"Sound: {stance.lower()} - {places} place{'s' if places != 1 else ''}, {len(scape['events'])} event{'s' if len(scape['events']) != 1 else ''}."
                    + (f" {scape['stance_why']}" if scape.get("stance_why") else ""))
        else:
            job.log(f"The director suggests no sound for this part. {scape.get('stance_why') or ''}".strip())
        if result["dropped"]:
            job.log(f"{len(result['dropped'])} suggested sound{'s' if len(result['dropped']) != 1 else ''} left out: the text does not name them.")
        for line in music_notes:
            job.log(line)
        return result

    def _search(self, query: str, kind: str) -> tuple[list[dict], str]:
        """Candidates from the sources for these words, and what went wrong if nothing could be asked."""
        problem = ""
        for source in self.sources:
            try:
                found = source.search(query, kind)
            except sl.SourceError as error:
                problem = str(error)
                continue
            if found:
                return found, ""
        return [], problem

    def _candidates(self, query: str, kind: str) -> tuple[list[dict], str]:
        """Search results for a sound. A library is searched by the words a recordist used, so a phrase that finds
        little is tried again more plainly: without the words that only describe ("distant", "quiet"), then by the
        thing itself."""
        words = sl.tokens(query)
        specific = [w for w in words if w not in sl._GENERIC]
        bed = " ambience" if kind == "ambience" else ""
        variants = [query, " ".join(specific), " ".join(specific[-2:]) + bed, " ".join(specific[-1:]) + bed]
        found: list[dict] = []
        problem = ""
        for variant in dict.fromkeys(" ".join(v.split()) for v in variants if v.strip()):
            more, trouble = self._search(variant, kind)
            problem = problem or trouble
            known = {c["id"] for c in found}
            found += [c for c in more if c["id"] not in known]
            if len(found) >= 3:
                break
        return found, "" if found else problem

    @staticmethod
    def _sure(entry: dict, candidate: dict) -> bool:
        """Whether a single search result names what is looked for (then nobody has to be asked)."""
        return sl.fit(candidate, entry.get("query") or entry.get("name") or "", entry["kind"], entry.get("seconds")) >= 4.0

    def fetch_candidate(self, candidate: dict, kind: str, found_for: str = "") -> dict:
        """A search result as an asset of the library: fetched once, measured, kept with where it comes from."""
        existing = self.library.from_source(candidate.get("provider") or "", candidate.get("id") or "")
        if existing is not None:
            return existing
        source = next((s for s in self.sources if s.name == candidate.get("provider")), None)
        if source is None:
            raise st.CreatorError("This sound source is not available.", 409)
        try:
            data = source.fetch(candidate)
        except sl.SourceError as error:
            raise st.CreatorError(str(error), 502, "sound_source") from error
        origin = {key: candidate.get(key) for key in ("provider", "id", "via", "page", "url", "creator", "creator_url", "license", "license_version",
                                                      "license_url", "attribution")}
        return self.library.add(data, f"{candidate.get('title') or 'sound'}{candidate.get('suffix') or '.mp3'}", kind=kind, title=candidate.get("title") or "",
                                tags=candidate.get("tags"), source=origin, found_for=found_for)

    def source_sounds(self, job: Job, work_id: str, sound_ids: list[str] | None = None, *, again: bool = False, part_id: str | None = None) -> dict:
        """Give every sound of the work that has no recording one (or look again for the given ones): first what
        the library already holds, then the sources. The assistant orders the candidates by their descriptions when
        it is connected; a recording that fails the technical check is not used. What was not chosen stays with
        the sound as alternatives. With ``part_id`` only what that part plays at its current stance is looked for:
        a plan made for a fuller staging fetches nothing nobody will hear. Returns ``{"found": n, "missing": [names]}``."""
        work = self.store.work(work_id)
        heard = sd.needed(work, self.store.part(work_id, part_id)) if part_id and sound_ids is None else None
        wanted = [e for e in work.get("sounds") or [] if (e["id"] in sound_ids if sound_ids is not None else not e.get("asset"))
                  and (heard is None or e["id"] in heard)]
        if not wanted:
            return {"found": 0, "missing": []}
        style = ((work.get("bible") or {}).get("sound") or "").strip()
        results: dict[str, dict] = {}
        searching: list[tuple[dict, list[dict]]] = []
        problem = ""
        for number, entry in enumerate(wanted):
            job.check()
            job.progress("sound", f"Looking for “{entry['name']}”", number, len(wanted))
            query = entry.get("query") or entry.get("name") or ""
            skip = set(entry.get("rejected") or []) | ({entry["asset"]} if entry.get("asset") else set())
            own = [] if again else self.library.find(query, entry["kind"], exclude=skip)
            if own and own[0][0] >= 1.0:  # the library holds exactly this: nothing is looked for or fetched
                results[entry["id"]] = {"asset": own[0][1], "alternatives": [{"asset": a["id"], **sl.brief(a)} for _hit, a in own[1:]], "reused": True}
                continue
            found, trouble = self._candidates(query, entry["kind"])
            problem = problem or trouble
            taken = {(a.get("source") or {}).get("id") for a in self.library.assets() if a["id"] in skip}
            fresh = [c for c in sl.ranked(found, query, entry["kind"], entry.get("seconds")) if c["id"] not in taken][:8]
            # what the library holds that is close goes into the same list: the assistant sees both and may prefer it
            searching.append((entry, [*fresh, *[{"asset": a["id"], **sl.brief(a)} for _hit, a in own]]))
        # the assistant reads every list - also an empty one, for which it proposes other search words
        choosable = [(entry, found) for entry, found in searching if len(found) != 1 or not self._sure(entry, found[0])]
        if choosable and self.assistant.status()["ready"]:
            job.progress("sound", "Choosing among what was found")
            try:
                reply = self.assistant.json("quick", sl.CHOOSE_INSTRUCTIONS, sl.choose_prompt(choosable, style), ("choices",))
            except LLMError as error:
                job.log(f"The assistant could not order the candidates ({error}); the best match by description is used.")
                reply = {}
            lists = {entry["id"]: found for entry, found in searching}
            kinds = {entry["id"]: entry["kind"] for entry, _found in searching}
            seconds = {entry["id"]: entry.get("seconds") for entry, _found in searching}
            for choice in reply.get("choices") or []:
                if not isinstance(choice, dict) or choice.get("sound") not in lists:
                    continue
                found = lists[choice["sound"]]
                order = [int(n) - 1 for n in choice.get("order") or [] if str(n).isdigit() and 0 < int(n) <= len(found)]
                if order:
                    found[:] = [found[k] for k in dict.fromkeys(order)] + [c for k, c in enumerate(found) if k not in order]
                elif isinstance(choice.get("query"), str) and choice["query"].strip():
                    better, _trouble = self._candidates(choice["query"], kinds[choice["sound"]])
                    if better:
                        found[:] = sl.ranked(better, choice["query"], kinds[choice["sound"]], seconds.get(choice["sound"]))[:8]
                        results.setdefault(choice["sound"], {})["query"] = sd._clip(choice["query"], 120)
        for number, (entry, found) in enumerate(searching):
            job.check()
            job.progress("sound", f"Fetching “{entry['name']}”", number, len(searching))
            chosen, tried, rejected = None, 0, []
            for candidate in found:
                if tried >= 3:
                    break
                if candidate.get("asset"):
                    asset = self.library.get(candidate["asset"])
                    if asset is None:
                        continue
                else:
                    tried += 1
                    try:
                        asset = self.fetch_candidate(candidate, entry["kind"], entry.get("query") or "")
                    except st.CreatorError as error:
                        problem = problem or str(error)
                        continue
                    if (asset.get("checks") or {}).get("level") == "fail":
                        rejected.append(asset["id"])
                        self.library.remove(asset["id"])  # a damaged or silent file is not kept
                        continue
                if chosen is None:
                    chosen = (asset, candidate)
                if (asset.get("checks") or {}).get("level") == "ok":
                    chosen = (asset, candidate)  # a recording without a warning before one with (clipped peaks, loud moments)
                    break
            outcome = results.setdefault(entry["id"], {})
            outcome["rejected"] = rejected
            if chosen is not None:
                outcome["asset"] = chosen[0]
                outcome["alternatives"] = [c for c in found if c is not chosen[1]][:6]
        missing: list[str] = []
        asked = {e["id"] for e in wanted}

        def change(target: dict) -> None:
            for entry in target.get("sounds") or []:
                if entry["id"] not in asked:
                    continue
                outcome = results.get(entry["id"]) or {}
                if outcome.get("query"):
                    entry["query"] = outcome["query"]
                if outcome.get("rejected"):
                    entry["rejected"] = list(dict.fromkeys([*(entry.get("rejected") or []), *outcome["rejected"]]))[-20:]
                if outcome.get("asset"):
                    alternatives = outcome.get("alternatives", [])
                    was = entry.pop("was", None)
                    if was and was.get("asset") != outcome["asset"]["id"]:
                        alternatives = [was, *alternatives][:7]  # the recording it had before its character changed
                    if entry.get("asset") and entry["asset"] != outcome["asset"]["id"] and entry.get("asset_info"):
                        alternatives = [{"asset": entry["asset"], **entry["asset_info"]}, *alternatives][:7]  # the one it had stays a click away
                    entry["asset"], entry["asset_info"], entry["alternatives"] = outcome["asset"]["id"], sl.brief(outcome["asset"]), alternatives
                    entry.pop("locked", None)
                    entry.pop("problem", None)
                elif not entry.get("asset"):
                    entry["problem"] = problem or "Nothing fitting was found for these search words."
                    missing.append(entry.get("name") or entry["id"])

        self.store.update_work(work_id, change)
        found_count = sum(1 for outcome in results.values() if outcome.get("asset"))
        reused = sum(1 for outcome in results.values() if outcome.get("reused"))
        self.store.log(work_id, "sound.sourced", {"found": found_count, "reused": reused, "missing": missing}, by="system")
        if found_count:
            job.log(f"{found_count} sound{'s' if found_count != 1 else ''} ready" + (f" ({reused} from your library)" if reused else "") + ".")
        if missing:
            job.log(f"No recording yet for: {', '.join(missing[:6])}{'…' if len(missing) > 6 else ''}. {problem}".strip()
                    + " Change the search words or import a file.")
        return {"found": found_count, "missing": missing}

    # ── cut ──────────────────────────────────────────────────────────────
    def cut(self, job: Job | None, work_id: str, part_id: str, *, only: list[str] | None = None, preview: dict | None = None) -> dict:
        """Mix the picked takes into a new immutable cut. Returns the cut record. ``only`` (with ``preview``): a preview
        of a stretch of the part - its own mix, never mistaken for the part's (ADR-0018)."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if job:
            job.progress("cut", "Mixing the piece")
        tracks = {t["id"]: t for t in work.get("music", []) if self.store.music_path(work_id, t).is_file()}
        score = mu.normalise_score(part.get("score") or {}, part, tracks)
        music_pause, head_s, tail_s = mu.pauses(score, part, tracks)
        # sound (ADR-0016): what is heard at the current stance, limited to recordings that are really there. A part
        # without sound adds nothing here and takes exactly the path it took before.
        assets = self.library.available() if part.get("soundscape") else {}
        planned = sd.plan(work, part, set(assets)) if assets else {"stance": "off", "beds": [], "events": []}
        sound_pause, sound_head, sound_tail = sd.pauses(planned, part)
        head_s, tail_s = max(head_s, sound_head), max(tail_s, sound_tail)
        timing = doc.dialogue_timing(work)
        items, by_id = self.mix_items(work, part, {key: music_pause.get(key, 0) + sound_pause.get(key, 0) for key in {*music_pause, *sound_pause}},
                                      only=set(only) if only else None)
        if not items:
            raise st.CreatorError("There is no audio to mix yet.", 400)
        pace = float((work.get("settings") or {}).get("pace") or 1.0)
        audio, rate, cues = mx.assemble(items, pace=pace, head_s=head_s, tail_s=tail_s, timing=timing)
        cut_id, directory = self.store.new_cut_dir(work_id, part)
        timeline = [{"id": c["id"], "start": c["start"], "end": c["end"]} for c in cues]
        placed = mu.placements(score, part, tracks, timeline)
        heard = sd.placements(planned, part, timeline)
        speech_rate, music_record, sound_record, credits = rate, [], [], []
        if placed or heard["beds"] or heard["events"]:
            # music and sound: the voice and each layer are kept apart beside the master, so any can be replaced later
            duration = max(len(audio) / rate, *(p["end"] + p["fade_out_s"] for p in placed), *(b["end"] + b["fade_out_s"] for b in heard["beds"]),
                           *(e["end"] + 0.1 for e in heard["events"]))
            layers = None
            if placed:
                if job:
                    job.progress("cut", "Mixing the music")
                layers = mu.render_bed(placed, tracks, lambda track: mu.decode(self.store.music_path(work_id, track)), duration)
                st.atomic_write_bytes(directory / "music.wav", mu.wav_bytes(layers, mu.MASTER_RATE))
                music_record = [{k: v for k, v in p.items() if k != "speech"} | {"title": tracks[p["track"]].get("title")} for p in placed]
            if heard["beds"] or heard["events"]:
                if job:
                    job.progress("cut", "Mixing the sound")
                sound = sd.render(heard, assets, lambda asset: mu.decode(self.library.path(asset)), duration)
                st.atomic_write_bytes(directory / "sound.wav", mu.wav_bytes(sound, mu.MASTER_RATE))
                layers = sound if layers is None else layers + sound
                sound_record, credits = sd.record(heard, sd.palette(work))
            stereo, voice = mu.master(audio, rate, layers)
            st.atomic_write_bytes(directory / "voice.wav", mu.wav_bytes(voice, mu.MASTER_RATE))
            st.atomic_write_bytes(directory / "master.wav", mu.wav_bytes(stereo, mu.MASTER_RATE))
            audio, rate = stereo.mean(axis=1), mu.MASTER_RATE
        else:
            st.atomic_write_bytes(directory / "master.wav", mx.wav_bytes(audio, rate))
        characters = {c["id"]: c for c in work["characters"]}
        sheet = {
            "schema": "voicebox-creator-cut/1", "cut": cut_id, "work": {"id": work["id"], "title": work["title"], "kind": work.get("kind"), "language": work.get("language")},
            "part": {"id": part["id"], "title": part["title"], "kind": part.get("kind"), "revision": part.get("revision")},
            "created_at": st.now(), "sample_rate": rate, "duration": round(len(audio) / rate, 3), "audio": "master.wav",
            "channels": 2 if music_record or sound_record else 1, "speech_rate": speech_rate,
            **({"timing": timing} if timing != "classic" else {}),
            **({"music": music_record} if music_record else {}),
            **({"sound": sound_record, "sound_stance": planned["stance"], "credits": credits} if sound_record else {}),
            **({"stems": {"voice": "voice.wav", **({"music": "music.wav"} if music_record else {}), **({"sound": "sound.wav"} if sound_record else {})}}
               if music_record or sound_record else {}),
            "speakers": {cid: {"name": characters[cid]["name"], "role": characters[cid].get("role"),
                               "voice": (characters[cid].get("voice") or {}).get("profile_name"),
                               "voice_id": (characters[cid].get("voice") or {}).get("profile_id"),
                               "voice_kind": (characters[cid].get("voice") or {}).get("kind")}
                         for cid in dict.fromkeys(i["speaker"] for i in items) if cid in characters},
            "scenes": [{"id": s["id"], "title": s.get("title"), "mood": s.get("mood"), "direction": s.get("direction")} for s in part.get("scenes", [])],
            "cues": [], "envelope": mx.envelope(audio, rate),
        }
        for cue in cues:
            seg, take = by_id[cue["id"]]
            sheet["cues"].append({
                "segment": seg["id"], "scene": seg.get("scene"), "speaker": seg.get("speaker"), "role": seg.get("role"),
                "start": cue["start"], "end": cue["end"], "text": seg["text"], "spoken": doc.spoken(seg),
                "source_span": None if seg.get("edited") else [seg["start"], seg["end"]],
                "direction": seg.get("direction") or {}, "gap_ms": cue["gap_ms"], "gain_db": cue["gain_db"],
                **({"entry": cue["entry"]} if cue.get("entry") else {}), **({"cut_off": True} if cue.get("cut_off") else {}),
                **{key: cue[key] for key in ("speech_start", "speech_end", "heard_gap_ms", "pause_why", "runon_s") if cue.get(key) is not None},
                "take": {"id": take["id"], "engine": take.get("engine"), "instruct": take.get("instruct"), "seed": take.get("seed"),
                         "offset_s": cue["take_offset_s"], "duration": take.get("duration"), "reason": take.get("reason"),
                         "screen": (take.get("screen") or {}).get("level"),
                         # a run-on take was rendered from more words than the passage has: its words are aligned
                         # with its own text, and only the passage's words are ever shown
                         **({"text": take.get("text"), "runon_words": take["runon"].get("words")} if take.get("runon") else {})},
            })
        if self.history is not None:
            # the working state this mix was made from: an export of it can always be restored (ADR-0014)
            others = self.history.documents(work_id)[1]
            sheet["state"] = self.history.keep(work_id, (work, {**others, part_id: part}))
        st.atomic_write(directory / "cut.json", json.dumps(sheet, ensure_ascii=False, indent=1))
        record = {"id": cut_id, "at": sheet["created_at"], "duration": sheet["duration"], "segments": len(cues), "signature": doc.cut_signature(work, part)}
        if preview:
            # a preview is a mix of its own: it never makes the part look mixed, and it replaces no mix of the part
            record.update(signature=f"preview:{st.fingerprint(only or [])}", preview={k: preview[k] for k in ("why", "by") if preview.get(k)}
                          | {"from": (only or [None])[0], "to": (only or [None])[-1]})
        previous: list[dict] = []

        def change(target: dict) -> None:
            previous[:] = (target.get("cuts") or [])[-1:]
            target.setdefault("cuts", []).append(record)
            target["next_cut"] = int(target.get("next_cut") or 1) + 1
            target["status"] = "previewed" if preview and target.get("status") != "produced" else "produced"

        self.store.update_part(work_id, part_id, change)
        self.store.log(work_id, "cut.made", {"part": part_id, "cut": cut_id, "duration": sheet["duration"], "segments": len(cues)}, by="system")
        if previous and not preview:
            self.replace_draft_mix(work_id, part_id, previous[0]["id"], cut_id)
        if job:
            job.log(f"Cut {cut_id}: {int(sheet['duration'] // 60)}:{int(sheet['duration'] % 60):02d} from {len(cues)} takes"
                    + (f", {len(music_record)} stretch{'es' if len(music_record) != 1 else ''} of music" if music_record else "")
                    + (f", {len(sound_record)} sound{'s' if len(sound_record) != 1 else ''} ({sd.STANCE_WORDS[planned['stance']].lower()})" if sound_record else "") + ".")
            job.result(cut=cut_id, duration=sheet["duration"])
        # Word times are not found here: a take is aligned when something needs its words - a line performed in full
        # flow (when it is screened), a video, subtitles, the production JSON, the take archive - and then cached per
        # take for every later mix and export (``align_cut``). A mix never loads the aligner: natural timing finds
        # the heard speech in the takes themselves (ADR-0017).
        return record

    def mix_items(self, work: dict, part: dict, extra_pause: dict | None = None, timing: str | None = None,
                  only: set[str] | None = None) -> tuple[list[dict], dict]:
        """What the montage is given: one item per voiced passage with a usable pick, in order, and
        ``{segment id: (segment, take)}``. ``extra_pause``: room a layer asks for before a passage (music, sound), in
        ms. ``timing`` defaults to the work's own."""
        work_id = work["id"]
        timing = timing or doc.dialogue_timing(work)
        items, by_id = [], {}
        stage_pause = 0
        tempo, scene = "", None
        scene_tempo = {s["id"]: s.get("tempo") or "" for s in part.get("scenes", [])}
        for seg in part["segments"]:
            if seg.get("scene") != scene:
                scene, tempo = seg.get("scene"), scene_tempo.get(seg.get("scene"), "")
            if seg.get("tempo") in director.TEMPOS:
                tempo = seg["tempo"]  # the exchange changes its tempo here, until it changes again or the scene ends
            if seg.get("role") == "stage":
                stage_pause = max(stage_pause, mx.stage_pause_ms(seg.get("text") or ""))
            if not st.is_spoken(seg, work) or not seg.get("pick") or (only is not None and seg["id"] not in only):
                continue
            take = st.take(seg, seg["pick"])
            if take is None or take.get("status") != "ok":
                continue
            path = self.store.audio_path(work_id, take["id"])
            if not path.is_file():
                self.store.put_audio(work_id, take["id"], self.vb.audio(take["id"]))
            samples, rate = sc.read_wav(path.read_bytes())
            items.append({"id": seg["id"], "samples": samples, "rate": rate, "speaker": seg.get("speaker"), "role": seg.get("role"),
                          "paragraph": seg.get("paragraph"), "scene": seg.get("scene"), "text": seg.get("text"),
                          "register": mx.register_of(seg.get("direction")), "gap_ms": seg.get("gap_ms"),
                          "trim_start_s": seg.get("trim_start_s"), "trim_end_s": seg.get("trim_end_s"), "stage_pause_ms": stage_pause,
                          "entry": seg.get("entry"), "entry_ms": seg.get("entry_ms"),
                          "tempo": tempo if timing == "natural" else scene_tempo.get(seg.get("scene")) or None,
                          "music_pause_ms": (extra_pause or {}).get(seg["id"], 0)})
            if take.get("runon"):
                # whatever the mix: a run-on take is never heard past the written words by more than a breath
                end, sure = runon_end(take, len(samples) / rate)
                if timing == "natural":
                    items[-1].update(speech_end_s=end, runon={"stops": (take["runon"].get("stops") or []) if sure else [], "unsure": not sure})
                else:
                    items[-1]["trim_end_s"] = max(float(seg.get("trim_end_s") or 0.0), len(samples) / rate - end - mx.RUNON_SAFE_FADE_S)
            stage_pause = 0
            by_id[seg["id"]] = (seg, take)
        return items, by_id

    def draft_mix(self, work_id: str, part_id: str, cut_id: str) -> bool:
        """A mix nobody keeps: nothing exported from it, no version names it, no running job reads it. Ten slider
        moves must not leave ten 90 MB mixes behind (ADR-0014); a draft is replaced by the next mix and can be made
        again in seconds from its takes."""
        directory = self.store.cut_dir(work_id, part_id, cut_id)
        if not directory.is_dir() or exported_from(directory):
            return False
        if self.history is not None and cut_id in self.history.kept_cuts(work_id, part_id):
            return False
        return not any(job.get("cut") == cut_id and job.get("part_id") == part_id for job in self.jobs.active(work_id))

    def replace_draft_mix(self, work_id: str, part_id: str, cut_id: str, newer: str) -> bool:
        """Retire the mix a new one supersedes, if it is a draft. Nothing else is ever removed automatically."""
        if cut_id == newer or not self.draft_mix(work_id, part_id, cut_id):
            return False
        directory = self.store.cut_dir(work_id, part_id, cut_id)
        retired = directory.with_name(f".replaced-{cut_id}-{uuid.uuid4().hex[:6]}")
        try:
            directory.rename(retired)  # atomic; refused while anything (a player, an export) has one of its files open
        except OSError:
            return False
        self.store.update_part(work_id, part_id, lambda part: part.update({"cuts": [c for c in part.get("cuts") or [] if c["id"] != cut_id]}) and None)
        shutil.rmtree(retired, ignore_errors=True)
        self.store.log(work_id, "cut.replaced", {"part": part_id, "cut": cut_id, "by": newer}, by="system")
        return True

    def align_cut(self, job: Job | None, work_id: str, sheet: dict) -> dict:
        """Word times for the cut's takes: each take is aligned once (cached), so later mixes cost nothing. Never
        fails a mix; without the server's aligner word times stay estimated and say so."""
        def progress(done: int, total: int) -> None:
            if job:
                job.check()
                job.progress(message=f"Finding word times: take {done + 1} of {total}")

        result = wd.ensure(self.store, self.vb, work_id, sheet, lambda take_id: self.store.audio_path(work_id, take_id), progress)
        if job and result["missing"] and not result["aligned"]:
            job.log("Word times are estimated: the Voicebox server cannot align words (restart or update the backend).")
        return result



def runon_end(take: dict, duration: float) -> tuple[float, bool]:
    """Where the written words end in a run-on take (seconds of the take) and whether that was measured. Unmeasured,
    the point is estimated from the share of the letters and set early: rather a clipped last word than a word of
    the continuation in the piece."""
    runon = take.get("runon") or {}
    if runon.get("text_end_s") is not None:
        return float(runon["text_end_s"]), True
    words = (take.get("text") or "").split()
    said = words[: int(runon.get("words") or 0)]
    share = sum(len(word) for word in said) / max(1, sum(len(word) for word in words))
    return max(0.2, duration * share - 0.25), False


def exported_from(directory) -> bool:
    """Whether anything was exported from a cut (a file in its ``exports`` folder)."""
    out = directory / "exports"
    return out.is_dir() and any(path.is_file() for path in out.iterdir())


EVENT_DIRECTIONS = {
    # directed speech when no performance is available; the directions the research takes were made with
    "whisper": "Whisper softly and secretively, very quiet and breathy.",
    "laugh": "Start with a short laugh, then speak while laughing, amused and delighted.",
    "cry": "Speak in a sad, broken voice, slow, sobbing and close to tears.",
}
EVENT_DESCRIPTIONS = {
    "whisper": "Whispering the whole time: a real voiceless whisper without any voiced tone, breathy, very quiet, close to the listener, secretive.",
    "laugh": "Laughing: bursts into a short real laugh first, then keeps speaking through the laughter, amused and delighted.",
    "cry": "Crying: speaks through sobs in a broken, tearful voice, slow, close to breaking down.",
}
EVENT_AFTER = {
    "laugh": "Amused and delighted, still smiling, speaking clearly right after the laugh.",
    "cry": "Sad and broken, close to tears, speaking slowly through the sob.",
}
EVENT_REGISTERS = {"laugh": "laugh", "cry": "sob"}
WHISPER_DONOR_VOICED = 0.3  # voiced share above which a donor is not a whisper (research whispers 0.06-0.08, speech 0.44-0.96)
NATIVE_PRESETS = {("en", "m"): "ryan"}  # built-in speakers that are native in a language (CustomVoice speaker table)
LANGUAGE_NAMES = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "pt": "Portuguese", "nl": "Dutch",
                  "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "ru": "Russian"}


def expressive_donor(plan: dict, character: dict, assets: list[dict], profiles: dict[str, dict], language: str, draft_id: str) -> dict:
    """Who performs an expressive line before the cast voice takes it over.

    * a **heard event** (a laugh, a sob from the asset library) replayed in front of a donor voice that speaks the
      work's language natively - the asset's own voice, or a built-in native speaker - when one of the right gender exists;
    * otherwise a **designed donor**: a voice described for this character and this event, rendered once. This is the
      only path for a whisper (the research found whispering by example, not by a prefix) and the fallback for the rest.

    Returns ``{"items": batch rows (the candidates), "kind", "label", "extra_s"}``; the rows are rendered on the Hybrid
    with kept codes.
    """
    event = plan["event"]
    gender = character.get("gender") if character.get("gender") in {"f", "m"} else ""
    register = EVENT_REGISTERS.get(event)
    if register:
        fitting = [a for a in assets if a.get("register") == register and a.get("kind") == "event" and (not gender or a.get("gender") == gender)]
        # a clear but compact event: about 1.5-2 s (first real run: a 2.7 s laugh set the whole line laughing)
        fitting.sort(key=lambda a: abs(float(a.get("seconds") or 0.0) - 1.7))
        for asset in fitting:
            expression = {"asset": asset["id"], "books": 16, "mode": "prefix"}
            extra = float(asset.get("seconds") or 0.0)
            after = f"{EVENT_AFTER[event]} {plan.get('instruct') or ''}".strip()  # the event is there: direct what follows it
            voice = profiles.get(asset.get("voice_profile_id") or "")
            if voice is not None and voice.get("language") == language and voice.get("voice_type") == "cloned":
                item = {"profile_id": voice["id"], "text": plan["text"], "language": language, "instruct": after, "expression": expression}
                return {"items": [item, dict(item)], "kind": "event", "label": f"{asset.get('label')} on {voice.get('name')}", "extra_s": extra}
            preset = NATIVE_PRESETS.get((language, asset.get("gender") or ""))
            if preset:
                item = {"profile_id": plan["profile_id"], "text": plan["text"], "language": language, "instruct": after,
                        "speaker": {"sources": [{"preset": preset}]}, "expression": expression}
                return {"items": [item, dict(item)], "kind": "event", "label": f"{asset.get('label')} on the built-in speaker {preset}", "extra_s": extra}
    who = {"f": "A woman", "m": "A man"}.get(gender, "A person")
    age = f", {character['age']}" if character.get("age") else ""
    native = f"native {LANGUAGE_NAMES.get(language, language)} speaker"
    voice_idea = (character.get("voice_brief") or "")[:260]
    full = f"{who}{age}, {native}. {EVENT_DESCRIPTIONS[event]} {voice_idea}".strip()
    lean = f"{who}{age}, {native}. {EVENT_DESCRIPTIONS[event]}"  # nothing that competes with the event
    descriptions = [lean, lean, full, full] if event == "whisper" else [full, lean]
    return {"items": [{"profile_id": draft_id, "text": plan["text"], "language": language, "instruct": d[:1900]} for d in descriptions],
            "kind": "designed", "label": "a voice designed for this line", "extra_s": 0.0}


def _plain_interpretation(atoms: list[dict]) -> tuple[dict, dict[int, dict]]:
    """Without an assistant: a script's speaker names are taken as written, prose is narrated. No directions."""
    annotations = {}
    for atom in atoms:
        if atom["kind"] == "line" and atom.get("speaker_hint"):
            annotations[atom["index"]] = {"role": "speech", "speaker": f"new:{atom['speaker_hint']}", "emotion": "", "intensity": 1, "instruct": "", "confidence": 1.0}
        elif atom["kind"] == "quote":
            annotations[atom["index"]] = {"role": "speech", "speaker": None, "emotion": "", "intensity": 1, "instruct": "", "confidence": 0.0}
    names = list(dict.fromkeys(a["speaker_hint"] for a in atoms if a["kind"] == "line" and a.get("speaker_hint")))
    understanding = {"title": "", "summary": "", "arc": "", "work": {}, "updates": [], "scenes": [{"start": 0, "title": "", "mood": "", "direction": ""}],
                     "characters": [{"name": name, "aliases": [], "role": "character", "gender": "", "age": "", "description": "", "delivery": "",
                                     "voice_brief": "", "range": 1.0, "evidence": ""} for name in names]}
    return understanding, annotations


def _seed(*parts: str) -> int:
    return zlib.crc32("|".join(parts).encode("utf-8")) % 2_000_000_000
