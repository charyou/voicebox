"""The Creator's operations: what the companion routes, the UI and agents call.

One object, plain dict in and out. Quick edits answer directly; everything that calls the assistant or renders
audio starts a job and returns it (``{"job": {...}}``), so the same call works for a person watching a progress
bar and for an agent polling ``job(id)``.
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any

from . import brackets as br
from . import director
from . import document as doc
from . import exports as ex
from . import history as hs
from . import mix as mx
from . import music as mu
from . import screen as sc
from . import sound as sd
from . import soundlib as sl
from . import store as st
from . import text as tx
from . import words as wd
from .book_service import BOOK_SETTINGS, BookOps
from .book_service import voice_names as book_voice_names
from .moment_service import MomentOps
from .production import Flows, Job, Jobs, runon_end
from .steps import _shape, recorded

FOLLOW_UP_NOTES = 12  # notes turned into direction by one follow-up job (the rest is simply recorded again)


def _heard_record(seg: dict, take: dict) -> dict:
    """A verdict with what is known about the take: the method, the event, the donor, the screen's opinion."""
    screen = take.get("screen") or {}
    how = take.get("method") or ("faithful" if take.get("engine") == doc.FAITHFUL_ENGINE else "directed")
    if take.get("event"):
        how = f"{how}:{take['event']}"
    return {"segment": seg["id"], "take": take["id"], "verdict": take["heard"]["verdict"], "note": take["heard"].get("note", ""),
            "how": how, "engine": take.get("engine"), "donor": (take.get("donor") or {}).get("kind"),
            "screen": screen.get("level"), "reasons": [reason.get("code") for reason in screen.get("reasons", [])]}

API_VERSION = 1
READ_ONLY_JOBS = {"video", "short-video", "moments"}  # read immutable cuts or only read the documents; never hold them
WORK_ONLY = "\x00"  # a history scope that matches no part: the step covers the work's own aspects only
# jobs that change the documents as one user action: one undo step each, and a safety version first when there is
# something to protect (ADR-0014). Producing, mixing and video are not steps: their picks follow the user's decisions.
RECORDED_JOBS = {"pipeline": "Interpretation", "interpret": "Interpretation", "tidy": "Tidying the text", "cast": "Casting",
                 "music": "Music idea", "revise": "Direction by note", "listen": "After listening", "design": "Voice alternatives",
                 "sound": "Sound direction", "sounds": "Sound search"}
SAFETY_JOBS = {"pipeline", "interpret", "tidy", "cast", "music", "revise", "listen", "sound"}


SEGMENT_WORDS = (("pick", "Take"), ("direction", "Direction"), ("role", "What the passage is"), ("speak", "Heard or not"), ("thought_voice", "Voice of a thought"), ("speaker", "Speaker"), ("confirm_speaker", "Speaker"), ("gap_ms", "Pause"),
                 ("entry", "Timing"), ("entry_ms", "Timing"), ("tempo", "Tempo of the exchange"), ("spoken", "Reading form"), ("text", "Wording"), ("silent", "Muted passage"),
                 ("settle", "Comparison settled"), ("retake", "Marked for another take"))


def _segments_label(_self, _work_id: str, _part_id: str, payload: dict) -> str:
    patch = payload.get("patch") if isinstance(payload.get("patch"), dict) else {}
    word = next((w for key, w in SEGMENT_WORDS if key in patch), "Passage")
    count = len(payload.get("ids") or [])
    return f"{word} · {count} passages" if count > 1 else word


def _score_label(_self, _work_id: str, _part_id: str, payload: dict) -> str:
    if payload.get("restore"):
        return "Previous music idea"
    if isinstance(payload.get("mix"), dict):
        return "Music level" if {"level", "level_db"} & set(payload["mix"]) else "Music under the voices"
    if payload.get("quick"):
        return "Music layout"
    if payload.get("section"):
        return "Music section"
    if payload.get("theme"):
        return "Music theme"
    if payload.get("add_theme") or payload.get("remove_theme"):
        return "Music themes"
    if payload.get("split") or payload.get("merge"):
        return "Music sections"
    return "Music"


def _sound_label(_self, _work_id: str, _part_id: str, payload: dict) -> str:
    if payload.get("restore"):
        return "Previous sound design"
    if payload.get("clear"):
        return "Sound design removed"
    if isinstance(payload.get("mix"), dict):
        return "Sound level"
    if payload.get("event") or payload.get("add_event") or payload.get("remove_event"):
        return "Sound event"
    return "Ambience" if payload.get("ambience") or payload.get("add_ambience") or payload.get("remove_ambience") else "Sound"


def _part_label(_self, _work_id: str, _part_id: str, patch: dict) -> str:
    for key, word in (("title", "Episode title"), ("telling", "Telling"), ("scenes", "Scene tempo"), ("text", "Text"), ("text_locked", "Text protection")):
        if key in patch:
            return word
    return "Episode"


def _work_label(_self, _work_id: str, patch: dict) -> str:
    if "title" in patch:
        return "Title"
    if "bible" in patch:
        return "World"
    names = {"pace": "Pace", "expressive": "Whisper, laugh, crying", "render": "Rendering", "disclosure": "Video line", "speaker_tags": "Speaker names",
             "dialogue": "Dialogue timing", "sound": "Amount of sound"}
    settings = patch.get("settings") if isinstance(patch.get("settings"), dict) else {}
    return next((names[k] for k in settings if k in names), "Settings" if settings else "Work")


def _character_label(self, work_id: str, character_id: str, patch: dict | None = None) -> str:
    name = (st.character(self.store.work(work_id), character_id) or {}).get("name") or "a character"
    if patch is None or "voice" in patch:
        return f"Voice of {name}"
    return f"{name}: " + ", ".join(k.replace("_", " ") for k in patch)[:60]


class Creator(BookOps, MomentOps):
    def __init__(self, store: st.CreatorStore, assistant, voicebox) -> None:
        self.store = store
        self.assistant = assistant
        self.vb = voicebox
        self.jobs = Jobs(store)
        self.flows = Flows(store, assistant, voicebox, self.jobs)
        self.history = hs.History(store)
        self.flows.history = self.history
        self.jobs.around = self._around_job

    # ── history: steps around edits and jobs (ADR-0014) ──────────────────
    def _recorded(self, method, label, scope: str, coalesce, args: tuple, kwargs: dict) -> Any:
        work_id = args[0]
        part_id = args[1] if scope == "part" else None
        key = coalesce(*args) if coalesce else None
        try:
            text = label(self, *args) if callable(label) else label
            token = self.history.begin(work_id, key)
        except st.CreatorError:
            return method(self, *args, **kwargs)  # the work does not exist: the method says so
        result = method(self, *args, **kwargs)
        try:
            self.history.commit(work_id, token, text, coalesce=key, part=part_id,
                                scope=part_id if scope == "part" else (WORK_ONLY if scope == "work" else None))
        except (st.CreatorError, OSError) as error:  # the edit stands; only its undo step is missing, and the log says why
            self.store.log(work_id, "history.failed", {"label": text, "error": str(error)[:200]}, by="system")
        if isinstance(result, dict):
            result["history"] = self.history_brief(work_id)
        return result

    def _around_job(self, data: dict, flow):
        kind, work_id, part_id = data.get("kind"), data.get("work_id"), data.get("part_id")
        if not work_id or kind not in RECORDED_JOBS:
            return flow
        label = RECORDED_JOBS[kind] if kind != "pipeline" or not part_id else data.get("title") or RECORDED_JOBS[kind]

        def wrapped(job: Job) -> None:
            try:
                token = self.history.begin(work_id)
            except st.CreatorError:
                flow(job)
                return
            _work, parts = token["documents"]
            worth_keeping = (any(p.get("segments") for p in parts.values()) if part_id is None or kind == "cast"
                             else bool((parts.get(part_id) or {}).get("segments")))
            if kind in SAFETY_JOBS and worth_keeping:
                self.history.add_version(work_id, kind="auto", label=f"Before: {data.get('title') or label}", state=self.history.keep(work_id, token["documents"]),
                                         part=part_id, reason=kind)
            try:
                flow(job)
            finally:
                # the first interpretation of a new episode is no step: there is nothing to go back to
                if worth_keeping:
                    try:
                        self.history.commit(work_id, token, data.get("title") or label, part=part_id, kind="job", scope=part_id)
                    except (st.CreatorError, OSError):
                        pass

        return wrapped

    def _refuse_while_editing(self, work_id: str) -> None:
        running = [job for job in self.jobs.active(work_id) if job.get("kind") not in READ_ONLY_JOBS]
        if running:
            raise st.CreatorError(f"“{running[0].get('title')}” is still running. Wait for it to finish or stop it, then try again.", 409, "busy")

    @staticmethod
    def _step_brief(step: dict | None) -> dict | None:
        if not step:
            return None
        return {"id": step["id"], "label": step["label"], "at": step.get("at"), "until": step.get("until"), "count": step.get("count", 1),
                "part": step.get("part"), "kind": step.get("kind"), "aspects": len(step.get("aspects") or [])}

    def history_brief(self, work_id: str) -> dict:
        steps = self.history.steps(work_id)
        return {"undo": self._step_brief((steps["undo"] or [None])[-1]), "redo": self._step_brief((steps["redo"] or [None])[-1])}

    def history_view(self, work_id: str) -> dict:
        """Versions newest first (with their mixes and the files exported from them), the recent undo steps, and
        which version is the working state right now."""
        work = self.store.work(work_id)
        now = self.history.capture(work_id, keep=False)[0]
        titles = {entry["id"]: entry.get("title") for entry in work.get("parts", [])}
        versions = []
        for version in reversed(self.history.versions(work_id)):
            mixes = []
            for part_id, cut_id in (version.get("cuts") or {}).items():
                directory = self.store.cut_dir(work_id, part_id, cut_id)
                mixes.append({"part": part_id, "part_title": titles.get(part_id), "cut": cut_id, "exists": directory.is_dir(),
                              "files": ex.listing(directory) if directory.is_dir() else []})
            versions.append({**version, "mixes": mixes, "current": json.dumps(version.get("state"), sort_keys=True) == json.dumps(now, sort_keys=True),
                             "parts": sorted((version.get("state") or {}).get("parts") or {})})
        steps = self.history.steps(work_id)
        return {"versions": versions, "steps": [self._step_brief(s) for s in reversed(steps["undo"][-40:])],
                "redo_steps": [self._step_brief(s) for s in reversed(steps["redo"][-10:])], **self.history_brief(work_id)}

    def save_version(self, work_id: str, payload: dict) -> dict:
        name = str(payload.get("name") or "").strip()
        version = self.history.add_version(work_id, kind="saved", label=name or "Saved version", name=name, pinned=bool(payload.get("pinned")),
                                           part=payload.get("part") if isinstance(payload.get("part"), str) else None, dedupe=False)
        return {"version": version, **self.history_view(work_id)}

    def update_version(self, work_id: str, version_id: str, patch: dict) -> dict:
        self.history.update_version(work_id, version_id, patch)
        return self.history_view(work_id)

    def delete_version(self, work_id: str, version_id: str) -> dict:
        self.history.delete_version(work_id, version_id)
        return self.history_view(work_id)

    def _source(self, work_id: str, payload: dict) -> tuple[dict, str]:
        if payload.get("version"):
            version = self.history.version(work_id, str(payload["version"]))
            return version["state"], version.get("name") or version.get("label") or version["id"]
        if payload.get("step"):
            step = next((s for s in self.history.steps(work_id)["undo"] if s["id"] == payload["step"]), None)
            if step is None:
                raise st.CreatorError("This step is no longer in the history.", 404, "not_found")
            return step["before"], f"before “{step['label']}”"
        raise st.CreatorError("Say which version to restore.", 400)

    def version_diff(self, work_id: str, version_id: str) -> dict:
        version = self.history.version(work_id, version_id)
        return {"version": {k: v for k, v in version.items() if k != "state"}, **self.history.describe(work_id, version["state"])}

    def restore(self, work_id: str, payload: dict) -> dict:
        """Bring back a version (``{"version"}``) or only some of its decisions (``"aspects": [keys from the diff]``).
        Nothing is overwritten: the current state becomes a version first, the restore is one undo step, takes made
        since stay with their passages, and a kept mix that matches becomes current again without a render."""
        self._refuse_while_editing(work_id)
        state, title = self._source(work_id, payload)
        current, work, parts = self.history.capture(work_id)
        source_work, source_parts = self.history.load(work_id, state)
        every = hs.restorable(hs.aspects(source_work, source_parts), hs.aspects(work, parts))
        wanted = payload.get("aspects") if isinstance(payload.get("aspects"), list) else None
        keys = every if wanted is None else [k for k in every if k in {str(w) for w in wanted}]
        if not keys:
            return {"report": {"applied": [], "skipped": [], "recreated": [], "parts": [], "reused": 0, "outdated": 0, "mixes": {}}, "same": True,
                    **self.work(work_id), "history": self.history_brief(work_id)}
        whole = wanted is None or set(keys) == set(every)
        items = [hs.describe_item(k, source_work, source_parts, work, parts) for k in keys[:3]]
        what = items[0]["title"] if len(keys) == 1 else f"{len(keys)} decisions"
        self.history.add_version(work_id, kind="auto", label=f"Before restoring “{title}”" if whole else f"Before bringing back {what}", state=current,
                                 reason="restore")
        report = self.history.apply(work_id, state, keys)
        label = f"Restore “{title}”" if whole else f"Bring back {what}"
        if report["applied"]:
            self.history.record(work_id, current, label, report["applied"], part=report["parts"][0] if len(report["parts"]) == 1 else None)
        self.store.log(work_id, "version.restored", {"from": payload.get("version") or payload.get("step"), "aspects": report["applied"][:40],
                                                     "whole": whole, "reused": report["reused"], "outdated": report["outdated"]})
        return {"report": report, "label": label, **self.work(work_id), "history": self.history_brief(work_id)}

    def undo(self, work_id: str, direction: str = "undo") -> dict:
        """Undo (or redo) the last logical edit: its aspects go back to how they were; takes are never lost."""
        self._refuse_while_editing(work_id)
        step = self.history.take_step(work_id, direction)
        target = step["before"] if direction == "undo" else step.get("after")
        if not target:
            raise st.CreatorError("This step cannot be redone.", 409, "nothing_to_redo")
        current = self.history.capture(work_id)[0]
        report = self.history.apply(work_id, target, step["aspects"])
        self.history.move_step(work_id, step, direction, current)
        self.store.log(work_id, f"history.{direction}", {"step": step["id"], "label": step["label"], "aspects": step["aspects"][:40]})
        return {"step": self._step_brief(step), "report": report, **self.work(work_id), "history": self.history_brief(work_id)}

    def earlier_voices(self, work_id: str) -> dict:
        return {"voices": self.history.earlier_voices(work_id)}

    def _keep_exported(self, work_id: str, part_id: str, cut_id: str, what: str) -> None:
        """An export makes its mix something the user keeps: a version names it (the state it was made from)."""
        if cut_id in self.history.kept_cuts(work_id, part_id):
            return
        try:
            state = ex.load_cut(self.store.cut_dir(work_id, part_id, cut_id)).get("state")
        except (OSError, ValueError):
            state = None
        if isinstance(state, dict) and state.get("work"):
            self.history.add_version(work_id, kind="export", label=f"Exported {what} · mix {cut_id.replace('c', '#')}", state=state,
                                     cuts={part_id: cut_id}, part=part_id, dedupe=False)

    # ── handshake and overview ───────────────────────────────────────────
    def version(self) -> dict:
        return {"creator": API_VERSION, "schema": st.SCHEMA_VERSION, "features": list(st.FEATURES), "root": str(self.store.root),
                "ffmpeg": ex.ffmpeg_path() is not None}

    def overview(self) -> dict:
        return {"works": self.store.list_works(), "assistant": self._assistant_brief(), "jobs": self.jobs.active(),
                "ffmpeg": ex.ffmpeg_path() is not None}

    def _assistant_brief(self) -> dict:
        status = self.assistant.status()
        return {"ready": status["ready"], "active": status["active"], "chatgpt": status["chatgpt"]["signed_in"], "email": status["chatgpt"].get("email")}

    def assistant_status(self) -> dict:
        return self.assistant.status()

    def configure_assistant(self, payload: dict) -> dict:
        return self.assistant.configure(payload)

    def voices(self) -> dict:
        voices = self.flows.voices()
        cast: dict[str, list[str]] = {}
        for work in self.store.list_works():
            for character in self.store.work(work["id"]).get("characters", []):
                profile_id = (character.get("voice") or {}).get("profile_id")
                if profile_id:
                    cast.setdefault(profile_id, []).append(f"{character['name']} ({work['title']})")
        for voice in voices:
            voice["cast_as"] = cast.get(voice["id"], [])
        return {"voices": voices}

    # ── the one-step entry ───────────────────────────────────────────────
    def create(self, payload: dict) -> dict:
        """Start from a text or an idea. Creates the work if none is given, adds a part and runs the pipeline.

        ``{"text"? , "premise"?, "work_id"?, "title"?, "kind"?, "language"?, "minutes"?, "note"?, "auto": bool}``.
        ``auto`` produces audio without stopping for review; otherwise the pipeline stops after the casting proposal.
        ``sound``: the director also develops the sound of the part (and finds its recordings) before anything is
        produced, so the first mix already has it; without it a part is voices only until somebody asks.
        """
        raw = str(payload.get("text") or "")
        text = tx.normalise(raw)
        premise = str(payload.get("premise") or "").strip()
        if not text and not premise:
            raise st.CreatorError("Paste a text or describe an idea first.", 400)
        if len(text) > 400_000:
            raise st.CreatorError("This text is very long. Add it chapter by chapter (up to about 400,000 characters each).", 413)
        if premise and not text and not self.assistant.status()["ready"]:
            raise st.CreatorError("Writing from an idea needs the assistant. Connect ChatGPT or add an API key, or paste a finished text.", 401, "assistant_required")
        language = str(payload.get("language") or "").strip().lower() or tx.detect_language(text or premise)
        kind = payload.get("kind") if payload.get("kind") in st.WORK_KINDS else ""
        work_id = payload.get("work_id")
        if work_id:
            work = self.store.work(work_id)
        else:
            title = str(payload.get("title") or "").strip() or _title_from(text or premise)
            guessed = kind or ("podcast" if (text and tx.looks_like_script(text)) else "other")
            work = self.store.create_work(title, guessed, language)
            note = str(payload.get("note") or "").strip()
            if note:
                self.store.update_work(work["id"], lambda w: w["bible"].update({"notes": note}))
        part_title = str(payload.get("part_title") or "").strip() or (_heading_title(text) if text else "") or \
            (work["title"] if not work.get("parts") and not payload.get("work_id") else f"Part {int(work.get('next_part') or 1)}")
        part_kind = "episode" if work.get("kind") in {"podcast", "drama"} else "chapter"
        part = self.store.create_part(work["id"], part_title, text, origin="imported" if text else "written", kind=part_kind)
        if premise:
            self.store.update_part(work["id"], part["id"], lambda p: p.update({"brief": premise}))
        if text:
            self.store.update_part(work["id"], part["id"], lambda p: p.update({"source": raw.replace("\r\n", "\n")}))
        job = self.pipeline(work["id"], part["id"], write=bool(premise and not text), premise=premise, auto=bool(payload.get("auto")),
                            minutes=float(payload.get("minutes") or 3), note=str(payload.get("note") or ""), kind=kind,
                            sound=_truthy(payload.get("sound")))
        return {"work_id": work["id"], "part_id": part["id"], **job}

    def pipeline(self, work_id: str, part_id: str, *, write: bool = False, premise: str = "", auto: bool = False, minutes: float = 3.0,
                 note: str = "", kind: str = "", interpret: bool = True, sound: bool = False) -> dict:
        def flow(job: Job) -> None:
            if write:
                self.flows.write(job, work_id, part_id, premise, kind=kind, minutes=minutes, note=note)
                job.check()
            if interpret:
                if not write and self.store.part(work_id, part_id).get("origin") == "imported":
                    self.flows.tidy(job, work_id, part_id)  # an untidy paste is tidied before anybody reads it
                    job.check()
                self.flows.interpret(job, work_id, part_id, note=note, cast=True)
            else:
                self.flows.cast(job, work_id)
            job.check()
            if sound and self.assistant.status()["ready"] and self.store.part(work_id, part_id).get("segments"):
                # the sound is read from the interpretation, like the direction: it needs no audio, so it is planned
                # before the voices are recorded and the first mix is made with it
                self.flows.sound_direction(job, work_id, part_id)
                job.check()
                self.flows.source_sounds(job, work_id, part_id=part_id)
                job.check()
            if auto:
                self.flows.produce(job, work_id, part_id, reason="first")
            else:
                job.log("Ready for your review: check the cast and the direction, then produce.")

        title = ("Write, interpret and produce" if write else "Interpret and produce") if auto else ("Write and interpret" if write else "Interpret and cast")
        return {"job": self.jobs.start("pipeline", title, flow, work_id=work_id, part_id=part_id)}

    # ── works ────────────────────────────────────────────────────────────
    def work(self, work_id: str) -> dict:
        work = self.store.work(work_id)
        return {"work": work, "usage": self.store.usage(work_id), "jobs": self.jobs.active(work_id), "events": self.store.events(work_id, 40)}

    @recorded(_work_label, scope="work", coalesce=lambda work_id, patch: f"work:{_shape(patch)}")
    def update_work(self, work_id: str, patch: dict) -> dict:
        def change(work: dict) -> None:
            if isinstance(patch.get("title"), str) and patch["title"].strip():
                work["title"] = patch["title"].strip()[:160]
            if patch.get("kind") in st.WORK_KINDS:
                work["kind"] = patch["kind"]
            if isinstance(patch.get("language"), str) and re.fullmatch(r"[a-z]{2}", patch["language"]):
                work["language"] = patch["language"]
            if isinstance(patch.get("bible"), dict):
                for key in ("premise", "style", "narration", "format", "notes", "sound"):
                    if key in patch["bible"]:
                        work["bible"][key] = str(patch["bible"][key] or "")[:4000]
                        locked = work["bible"].setdefault("locked", [])
                        if key not in locked:
                            locked.append(key)
            if isinstance(patch.get("settings"), dict):
                settings = work.setdefault("settings", {})
                if patch["settings"].get("speaker_tags") in {"keep", "skip"}:
                    settings["speaker_tags"] = patch["settings"]["speaker_tags"]
                if "disclosure" in patch["settings"]:
                    settings["disclosure"] = str(patch["settings"]["disclosure"] or "")[:200]
                if patch["settings"].get("expressive") in {"on", "off"}:
                    settings["expressive"] = patch["settings"]["expressive"]
                if patch["settings"].get("dialogue") in {*doc.DIALOGUE_TIMINGS, "played"}:
                    # how the mix is timed (ADR-0017); "played" was the experimental first step and means natural now
                    settings["dialogue"] = "classic" if patch["settings"]["dialogue"] == "classic" else "natural"
                if "sound" in patch["settings"]:
                    # how much of the sound design is heard (ADR-0016); anything else gives the choice back to the director
                    if patch["settings"]["sound"] in sd.STANCES:
                        settings["sound"] = patch["settings"]["sound"]
                    else:
                        settings.pop("sound", None)
                for key, allowed in BOOK_SETTINGS.items():  # books: cast approval, who voices thoughts, accent reminders (ADR-0018)
                    if patch["settings"].get(key) in allowed:
                        settings[key] = patch["settings"][key]
                if patch["settings"].get("render") in {"safe", "fast"}:
                    settings["render"] = patch["settings"]["render"]
                if "pace" in patch["settings"]:
                    settings["pace"] = min(1.6, max(0.6, float(patch["settings"]["pace"] or 1.0)))

        self.store.update_work(work_id, change)
        return self.work(work_id)

    def delete_work(self, work_id: str, options: dict | None = None) -> dict:
        """Without ``purge``: the old soft delete (hidden, the folder stays). With ``purge``: the work and everything in
        its folder are removed - takes, mixes, versions, music. Exported files are moved to ``kept-exports/`` unless
        ``exports`` is ``delete``. Nothing outside the folder is touched (saved voices stay on the server)."""
        options = options or {}
        if not _truthy(options.get("purge")):
            self.store.delete_work(work_id)
            return {"deleted": work_id}
        work = self.store.work(work_id)
        if self.jobs.active(work_id):
            raise st.CreatorError("Something is still running in this work. Stop it first.", 409, "busy")
        inventory = self.inventory(work_id)
        kept = self._move_exports(work, inventory["exports"]) if options.get("exports") != "delete" else None
        directory = self.store.work_dir(work_id)
        freed = st.freeable_bytes(directory)  # a duplicate's hard links keep their files: those bytes are not freed
        trash = self.store.root / "trash" / f"{work_id}-{time.strftime('%Y%m%d-%H%M%S')}"
        trash.parent.mkdir(parents=True, exist_ok=True)
        try:
            directory.rename(trash)  # one atomic step: the work is gone from the list even if removing its files fails
        except OSError as error:
            raise st.CreatorError("The work's folder is in use (a player or an explorer window?). Close it and try again.", 409, "busy") from error
        shutil.rmtree(trash, ignore_errors=True)
        return {"deleted": work_id, "kept_exports": kept, "freed_bytes": freed,
                "left_over": str(trash) if trash.exists() else None}

    def inventory(self, work_id: str, part_id: str | None = None) -> dict:
        """What a work (or one episode) holds on disk: takes, mixes, exports, versions - for an honest delete dialog."""
        work = self.store.work(work_id)
        part_ids = [part_id] if part_id else [entry["id"] for entry in work.get("parts", [])]
        if part_id and part_id not in {entry["id"] for entry in work.get("parts", [])}:
            raise st.CreatorError("This chapter or episode does not exist.", 404, "not_found")
        titles = {entry["id"]: entry.get("title") for entry in work.get("parts", [])}
        takes, take_bytes, mixes, mix_bytes, exports = 0, 0, 0, 0, []
        for pid in part_ids:
            try:
                part = self.store.part(work_id, pid)
            except st.CreatorError:
                continue
            for seg in part.get("segments", []):
                for take in seg.get("takes", []):
                    path = self.store.audio_path(work_id, take["id"]) if st._ID_RE.match(take.get("id") or "") else None
                    if path is not None and path.is_file():
                        takes += 1
                        take_bytes += path.stat().st_size
            cuts = self.store.work_dir(work_id) / "cuts" / pid
            for directory in sorted(cuts.iterdir()) if cuts.is_dir() else []:
                if not directory.is_dir() or directory.name.startswith("."):
                    continue
                mixes += 1
                mix_bytes += sum(f.stat().st_size for f in directory.iterdir() if f.is_file())
                for file in ex.listing(directory):
                    exports.append({**file, "part": pid, "part_title": titles.get(pid), "cut": directory.name,
                                    "path": str(directory / "exports" / file["name"])})
        in_versions = self.history.parts_in_versions(work_id)
        return {"work": work_id, "title": work.get("title"), "parts": [{"id": pid, "title": titles.get(pid)} for pid in part_ids],
                "takes": {"count": takes, "bytes": take_bytes}, "mixes": {"count": mixes, "bytes": mix_bytes},
                "exports": exports, "exports_bytes": sum(int(e.get("bytes") or 0) for e in exports),
                "versions": len(self.history.versions(work_id)), "in_versions": bool(part_id and part_id in in_versions),
                "music": {"count": len(work.get("music", [])), "bytes": st.tree_bytes(self.store.music_dir(work_id))} if not part_id else None,
                "bytes": st.tree_bytes(self.store.work_dir(work_id)) if not part_id else take_bytes + mix_bytes + sum(int(e.get("bytes") or 0) for e in exports)}

    def _move_exports(self, work: dict, exports: list[dict]) -> str | None:
        """Exported files the user keeps when a work or an episode goes: ``kept-exports/<work> <date>/``."""
        if not exports:
            return None
        target = self.store.root / "kept-exports" / f"{st.slug(work.get('title') or work['id'], 'work')}-{time.strftime('%Y%m%d-%H%M%S')}"
        for entry in exports:
            source = Path(entry["path"])
            if not source.is_file():
                continue
            destination = target / st.slug(entry.get("part_title") or entry["part"], entry["part"]) / source.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                destination = destination.with_name(f"{destination.stem}-{entry['cut']}{destination.suffix}")
            shutil.move(str(source), str(destination))
        return str(target)

    def duplicate_work(self, work_id: str, payload: dict) -> dict:
        """A new, independent work from this one's current state: cast, world, settings, music, the chosen episodes
        with every take and their current mix. Files are hard links where possible (no space, independent deletion),
        else copies. The copy starts its own history with one version; nothing is rendered again."""
        source = self.store.work(work_id)
        wanted = payload.get("parts") if isinstance(payload.get("parts"), list) else None
        entries = [copy.deepcopy(e) for e in source.get("parts", []) if wanted is None or e["id"] in wanted]
        if not entries:
            raise st.CreatorError("Choose at least one chapter or episode to duplicate.", 400)
        title = str(payload.get("title") or "").strip()[:160] or f"{source.get('title') or 'Untitled'} (copy)"
        target = self.store.create_work(title, source.get("kind") or "other", source.get("language") or "en")
        new_id = target["id"]
        source_dir, target_dir = self.store.work_dir(work_id), self.store.work_dir(new_id)
        files = {"linked": 0, "copied": 0}

        def bring(relative: str) -> None:
            origin, destination = source_dir / relative, target_dir / relative
            if origin.is_file() and not destination.exists():
                files[st.link_or_copy(origin, destination)] += 1

        for entry in entries:
            part = copy.deepcopy(self.store.part(work_id, entry["id"]))
            part["work_id"] = new_id
            for seg in part.get("segments", []):
                for take in seg.get("takes", []):
                    if st._ID_RE.match(take.get("id") or ""):
                        bring(f"audio/{take['id']}.wav")
                        bring(f"words/{take['id']}.json")
            kept_cuts = []
            for record in (part.get("cuts") or [])[-1:]:  # the current mix comes along; earlier mixes and exports stay with the original
                folder = source_dir / "cuts" / part["id"] / record["id"]
                if not folder.is_dir():
                    continue
                for name in ("master.wav", "voice.wav", "music.wav", "sound.wav"):
                    bring(f"cuts/{part['id']}/{record['id']}/{name}")
                sheet = st.read_json(folder / "cut.json")
                if isinstance(sheet, dict):
                    sheet.pop("state", None)  # it named objects of the original's history
                    sheet["work"] = {**(sheet.get("work") or {}), "id": new_id, "title": title}
                    st.atomic_write(target_dir / "cuts" / part["id"] / record["id"] / "cut.json", json.dumps(sheet, ensure_ascii=False, indent=1))
                    kept_cuts.append(record)
            part["cuts"] = kept_cuts
            part["status"] = part.get("status") if kept_cuts or part.get("status") != "produced" else "draft"
            st.atomic_write(self.store.part_path(new_id, part["id"]), json.dumps(part, ensure_ascii=False, indent=1))
        for track in source.get("music", []):
            bring(f"music/{Path(str(track.get('file') or '')).name}")

        def fill(work: dict) -> None:
            for key in ("bible", "characters", "settings", "music", "sounds", "next_track", "next_part"):
                if key in source:
                    work[key] = copy.deepcopy(source[key])
            work["parts"] = entries
            work["duplicated_from"] = {"work": work_id, "title": source.get("title"), "at": st.now()}

        self.store.update_work(new_id, fill)
        for entry in entries:  # the index carries each part's derived summary
            self.store.update_part(new_id, entry["id"], lambda part: None)
        self.store.log(new_id, "work.duplicated", {"from": work_id, "title": source.get("title"), "parts": [e["id"] for e in entries], **files})
        self.store.log(work_id, "work.duplicate_made", {"to": new_id, "title": title})
        self.history.add_version(new_id, kind="initial", label=f"Duplicated from “{source.get('title')}”", dedupe=False)
        return {"work_id": new_id, "files": files, **self.work(new_id)}

    def delete_export(self, work_id: str, part_id: str, cut_id: str, name: str) -> dict:
        """Delete one exported file (asked for by the user). The mix and every version stay."""
        path = self.cut_file(work_id, part_id, cut_id, name)
        if path.name in {"master.wav", "cut.json"}:
            raise st.CreatorError("Only exported files can be deleted here.", 400)
        path.unlink(missing_ok=True)
        self.store.log(work_id, "export.deleted", {"part": part_id, "cut": cut_id, "name": name})
        return self.cuts(work_id, part_id)

    # ── characters ───────────────────────────────────────────────────────
    @recorded(_character_label, scope="work", coalesce=lambda work_id, character_id, patch: f"character:{character_id}:{_shape(patch)}")
    def update_character(self, work_id: str, character_id: str, patch: dict) -> dict:
        voices = {v["id"]: v for v in self.flows.voices()} if "voice" in patch else {}

        def change(work: dict) -> None:
            target = st.character(work, character_id)
            if target is None:
                raise st.CreatorError("This character does not exist.", 404)
            for key, limit in (("name", 80), ("description", 600), ("delivery", 300), ("voice_brief", 1200), ("age", 30), ("accent", 80)):
                if isinstance(patch.get(key), str):
                    target[key] = patch[key].strip()[:limit]
                    if key not in target.setdefault("locked", []):
                        target["locked"].append(key)
            if patch.get("gender") in {"f", "m", "n", ""}:
                target["gender"] = patch["gender"]
            if patch.get("role") in {"narrator", "character", "host", "guest"}:
                target["role"] = patch["role"]
            if "range" in patch:
                target["range"] = min(1.0, max(0.2, float(patch["range"])))
            if isinstance(patch.get("aliases"), list):
                target["aliases"] = [str(a).strip()[:60] for a in patch["aliases"] if str(a).strip()][:8]
            if "voice" in patch:
                wanted = patch["voice"]
                if wanted is None:
                    target["voice"] = {**(target.get("voice") or {}), "profile_id": None, "profile_name": None, "status": "open"}
                elif isinstance(wanted, dict) and wanted.get("confirm") and (target.get("voice") or {}).get("profile_id"):
                    target["voice"]["status"] = "confirmed"
                elif isinstance(wanted, dict) and wanted.get("profile_id") in voices:
                    voice = voices[wanted["profile_id"]]
                    previous = target.get("voice") or {}
                    target["voice"] = {**previous, "profile_id": voice["id"], "profile_name": voice["name"], "kind": voice["kind"], "source": "manual",
                                       "status": "confirmed", "why": "", "assigned_at": st.now(),
                                       "replaced": previous.get("profile_name") if previous.get("profile_id") not in (None, voice["id"]) else previous.get("replaced")}
                else:
                    raise st.CreatorError("This voice is not available.", 404)

        self.store.update_work(work_id, change)
        if "voice" in patch:
            name = ((st.character(self.store.work(work_id), character_id) or {}).get("voice") or {}).get("profile_name")
            self.store.log(work_id, "voice.assigned", {"character": character_id, "voice": name, "source": "manual"})
        return self.work(work_id)

    @recorded("New character", scope="work")
    def add_character(self, work_id: str, payload: dict) -> dict:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise st.CreatorError("Give the character a name.", 400)
        created: dict = {}

        def change(work: dict) -> None:
            if st.find_character(work, name) is not None:
                raise st.CreatorError("A character with this name already exists.", 409)
            role = payload.get("role") if payload.get("role") in {"narrator", "character", "host", "guest"} else "character"
            created.update(st.new_character(work, name, role))

        self.store.update_work(work_id, change)
        patch = {k: v for k, v in payload.items() if k in {"description", "delivery", "voice_brief", "gender", "age", "range", "voice"}}
        return self.update_character(work_id, created["id"], patch) if patch else self.work(work_id)

    @recorded("Merged two characters", scope="all")
    def merge_characters(self, work_id: str, source_id: str, target_id: str) -> dict:
        """Two entries turned out to be one person: every line of ``source`` goes to ``target``."""
        work = self.store.work(work_id)
        source, target = st.character(work, source_id), st.character(work, target_id)
        if source is None or target is None or source_id == target_id:
            raise st.CreatorError("Choose two different characters.", 400)
        for entry in work["parts"]:
            def change(part: dict) -> None:
                for seg in part["segments"]:
                    if seg.get("speaker") == source_id:
                        seg["speaker"] = target_id
                    if seg.get("alt_speaker") == source_id:
                        seg["alt_speaker"] = target_id

            self.store.update_part(work_id, entry["id"], change)

        def change_work(target_work: dict) -> None:
            keep = st.character(target_work, target_id)
            gone = st.character(target_work, source_id)
            keep["aliases"] = list(dict.fromkeys([*keep.get("aliases", []), gone["name"], *gone.get("aliases", [])]))
            keep["history"] = [*keep.get("history", []), *gone.get("history", [])]
            target_work["characters"] = [c for c in target_work["characters"] if c["id"] != source_id]

        self.store.update_work(work_id, change_work)
        self.store.log(work_id, "character.merged", {"from": source_id, "into": target_id})
        return self.work(work_id)

    @recorded("Removed a character", scope="work")
    def delete_character(self, work_id: str, character_id: str) -> dict:
        work = self.store.work(work_id)
        for entry in work["parts"]:
            if any(seg.get("speaker") == character_id for seg in self.store.part(work_id, entry["id"])["segments"]):
                raise st.CreatorError("This character still has lines. Give them to someone else first.", 409)
        self.store.update_work(work_id, lambda w: w.update({"characters": [c for c in w["characters"] if c["id"] != character_id]}))
        return self.work(work_id)

    def cast(self, work_id: str, payload: dict) -> dict:
        ids = payload.get("characters") if isinstance(payload.get("characters"), list) else None
        note = str(payload.get("note") or "")
        design_only = bool(payload.get("design"))
        return {"job": self.jobs.start("cast", "Cast voices", lambda job: self.flows.cast(job, work_id, ids, note, design_only), work_id=work_id)}

    def more_voice_candidates(self, work_id: str, character_id: str, payload: dict) -> dict:
        return {"job": self.jobs.start("design", "Design voice alternatives",
                                       lambda job: self.flows.more_candidates(job, work_id, character_id, str(payload.get("brief") or ""), str(payload.get("note") or "")),
                                       work_id=work_id)}

    @recorded(lambda self, work_id, character_id, generation_id: _character_label(self, work_id, character_id), scope="work")
    def keep_voice_candidate(self, work_id: str, character_id: str, generation_id: str) -> dict:
        self.flows.keep_candidate(work_id, character_id, generation_id)
        return self.work(work_id)

    # ── parts ────────────────────────────────────────────────────────────
    def part(self, work_id: str, part_id: str) -> dict:
        work = self.store.work(work_id)
        view = doc.view(work, self.store.part(work_id, part_id))
        sheet = None
        if (view.get("score") or view.get("soundscape")) and view.get("cuts"):
            try:
                sheet = ex.load_cut(self.store.cut_dir(work_id, part_id, view["cuts"][-1]["id"]))
            except (OSError, ValueError):
                sheet = None
        if sheet is not None:
            view["mix_layers"] = {"music": bool(sheet.get("music")), "sound": bool(sheet.get("sound")), "stance": sheet.get("sound_stance")}
        if view.get("soundscape"):
            # every ambience and event with whether it is heard at the current stance, and why not
            view["soundscape"] = sd.annotate(work, view, sheet)
        if view.get("score"):
            # sections with their length, themes with the sections they serve and how long their music has to run
            score = mu.normalise_score(view["score"], view, {t["id"]: t for t in work.get("music", [])})
            view["score"] = mu.annotate(score, view, sheet)
        return {"part": view, "jobs": [j for j in self.jobs.active(work_id) if j.get("part_id") in (None, part_id)]}

    def add_part(self, work_id: str, payload: dict) -> dict:
        return self.create({**payload, "work_id": work_id})

    @recorded(_part_label, coalesce=lambda work_id, part_id, patch: f"part:{part_id}:{_shape(patch)}")
    def update_part(self, work_id: str, part_id: str, patch: dict) -> dict:
        def change(part: dict) -> None:
            if isinstance(patch.get("title"), str) and patch["title"].strip():
                part["title"] = patch["title"].strip()[:200]
            if isinstance(patch.get("text"), str):
                if part.get("text_locked") and not patch.get("unlock"):
                    raise st.CreatorError("This text was imported and is protected. Unlock it to edit the wording.", 409)
                new_text = tx.normalise(patch["text"])
                if new_text != part.get("text"):
                    part["text"] = new_text
                    part["status"] = "draft"
                    part["needs_interpretation"] = True
            if "text_locked" in patch:
                part["text_locked"] = bool(patch["text_locked"])
            if "telling" in patch:
                # the author's choice of how the part is told; it shapes the next interpretation and the narrator's path
                if patch["telling"] in director.TELLINGS:
                    part["telling"], part["telling_locked"] = patch["telling"], True
                else:
                    part["telling_locked"] = False
                part["paths"] = doc.voice_paths(self.store.work(work_id), part, part.get("paths"))
            if isinstance(patch.get("scenes"), list):
                for update in patch["scenes"]:
                    scene = next((s for s in part["scenes"] if s["id"] == update.get("id")), None)
                    if scene is not None:
                        for key, limit in (("title", 80), ("mood", 60), ("direction", 300)):
                            if isinstance(update.get(key), str):
                                scene[key] = update[key].strip()[:limit]
                        if "tempo" in update:
                            if update["tempo"] in director.TEMPOS:
                                scene["tempo"] = update["tempo"]
                            else:
                                scene.pop("tempo", None)

        self.store.update_part(work_id, part_id, change)
        return self.part(work_id, part_id)

    def delete_part(self, work_id: str, part_id: str, options: dict | None = None) -> dict:
        """Without ``purge``: the old removal (the file is renamed, everything stays). With ``purge``: the episode, its
        mixes and (unless ``exports=keep``, the default) its exports go. Its takes stay while a version or an undo
        step still holds the episode - a safety version is made first, so it can be brought back - unless
        ``versions`` asks to remove it from every version too; then its takes and word times are freed as well."""
        options = options or {}
        if not _truthy(options.get("purge")):
            self.history.add_version(work_id, kind="auto", label=f"Before removing “{(self.store.part(work_id, part_id) or {}).get('title')}”",
                                     reason="delete_part")
            self.store.delete_part(work_id, part_id)
            return self.work(work_id)
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        if self.jobs.active(work_id):
            raise st.CreatorError("Something is still running in this work. Stop it first.", 409, "busy")
        inventory = self.inventory(work_id, part_id)
        forget = _truthy(options.get("versions"))
        if forget:
            self.history.drop_part(work_id, part_id)
        else:
            self.history.add_version(work_id, kind="auto", label=f"Before removing “{part.get('title')}”", reason="delete_part", part=part_id)
        kept = self._move_exports(work, inventory["exports"]) if options.get("exports") != "delete" else None
        self.store.delete_part(work_id, part_id)
        self.store.part_path(work_id, part_id).with_suffix(".deleted.json").unlink(missing_ok=True)
        cuts = self.store.work_dir(work_id) / "cuts" / part_id
        freed = st.freeable_bytes(cuts)
        if cuts.is_dir():
            retired = cuts.with_name(f".removed-{part_id}-{time.strftime('%Y%m%d%H%M%S')}")
            try:
                cuts.rename(retired)
                shutil.rmtree(retired, ignore_errors=True)
            except OSError:
                shutil.rmtree(cuts, ignore_errors=True)
        if forget:
            for seg in part.get("segments", []):
                for take in seg.get("takes", []):
                    if st._ID_RE.match(take.get("id") or ""):
                        audio = self.store.audio_path(work_id, take["id"])
                        freed += st.freeable_bytes(audio)
                        audio.unlink(missing_ok=True)
                        audio.with_name(f"{audio.stem}.heard.wav").unlink(missing_ok=True)  # a run-on take's audition copy
                        (self.store.work_dir(work_id) / "words" / f"{take['id']}.json").unlink(missing_ok=True)
        self.store.log(work_id, "part.purged", {"part": part_id, "title": part.get("title"), "forgot_versions": forget, "kept_exports": kept})
        return {**self.work(work_id), "kept_exports": kept, "freed_bytes": freed, "takes_kept": not forget}

    def interpret(self, work_id: str, part_id: str, payload: dict) -> dict:
        note = str(payload.get("note") or "")
        return {"job": self.jobs.start("interpret", "Interpret", lambda job: self.flows.interpret(job, work_id, part_id, note), work_id=work_id, part_id=part_id)}

    def tidy(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Tidy the imported text again: ``{"note"?, "keep"?: [item keys], "recipe"?: [...]}``. The words never change;
        a part that was interpreted already is marked for interpretation when its text changed."""
        keep = [str(k) for k in payload["keep"]] if isinstance(payload.get("keep"), list) else None
        recipe = payload.get("recipe") if isinstance(payload.get("recipe"), list) else None
        note = str(payload.get("note") or "")
        return {"job": self.jobs.start("tidy", "Tidy the text", lambda job: job.result(**self.flows.tidy(job, work_id, part_id, note=note, keep=keep,
                                                                                                          recipe=recipe, always=True)),
                                       work_id=work_id, part_id=part_id)}

    def rewrite(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Write again from the premise with a note ("shorter", "more banter"); the cast is kept, the audio is not."""
        part = self.store.part(work_id, part_id)
        premise = str(payload.get("premise") or part.get("brief") or "").strip()
        if not premise:
            raise st.CreatorError("There is no premise to write from.", 400)
        return self.pipeline(work_id, part_id, write=True, premise=premise, minutes=float(payload.get("minutes") or 3), note=str(payload.get("note") or ""))

    # ── segments ─────────────────────────────────────────────────────────
    @recorded(_segments_label, coalesce=lambda work_id, part_id, payload: f"segments:{part_id}:{','.join(sorted(map(str, payload.get('ids') or [])))}:{_shape(payload.get('patch'))}")
    def update_segments(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Direct edits of one or several segments: ``{"ids": [...], "patch": {...}}``. Every edited field is locked
        against later re-interpretation."""
        ids = [str(i) for i in (payload.get("ids") or [])]
        patch = payload.get("patch") if isinstance(payload.get("patch"), dict) else {}
        work = self.store.work(work_id)

        def change(part: dict) -> None:
            for segment_id in ids:
                seg = st.segment(part, segment_id)
                if seg is None:
                    continue
                classify = {k: patch[k] for k in ("role", "speak", "thought_voice") if k in patch}
                if classify:
                    # what a passage is and whether it is heard (ADR-0018): the same operation the director's plan uses
                    if "speak" in classify and classify["speak"] is None:
                        seg.pop("speak", None)  # back to the work's rule
                        classify.pop("speak")
                    if classify.get("role") not in (None, "speech", "thought", "narration", "tag"):
                        raise st.CreatorError("A passage is speech, a thought, narration or an attribution.", 400)
                    doc.apply_plan(work, part, {"changes": [{"id": segment_id, **classify,
                                                             **({"speaker": patch["speaker"]} if patch.get("speaker") and classify.get("role") else {})}]})
                    if classify.get("role"):
                        continue
                if "speaker" in patch:
                    if patch["speaker"] is not None and st.character(work, patch["speaker"]) is None:
                        raise st.CreatorError("This character does not exist.", 404)
                    seg["speaker"] = patch["speaker"]
                    narrator = (st.character(work, patch["speaker"]) or {}).get("role") == "narrator"
                    if seg.get("role") in {"speech", "narration", "tag"}:
                        seg["role"] = "narration" if narrator and seg.get("kind") != "line" else "speech"
                    seg["confidence"], seg["alt_speaker"] = 1.0, None
                    doc._lock(seg, "speaker")
                if isinstance(patch.get("direction"), dict):
                    current = dict(seg.get("direction") or {})
                    for key in ("emotion", "instruct"):
                        if isinstance(patch["direction"].get(key), str):
                            current[key] = patch["direction"][key].strip()[: director.INSTRUCT_MAX if key == "instruct" else 40]
                    if "intensity" in patch["direction"]:
                        current["intensity"] = min(5, max(1, int(patch["direction"]["intensity"])))
                    if "accent" in patch["direction"]:  # a line's own accent: "" none, text another one, None the character's
                        if patch["direction"]["accent"] is None:
                            current.pop("accent", None)
                        else:
                            current["accent"] = str(patch["direction"]["accent"]).strip()[:80]
                    if "event" in patch["direction"]:
                        if patch["direction"]["event"] in director.EVENTS:
                            current["event"] = patch["direction"]["event"]
                        else:
                            current.pop("event", None)
                    seg["direction"] = current
                    doc._lock(seg, "direction")
                if "spoken" in patch:
                    seg["spoken"] = (str(patch["spoken"]).strip()[:1200] or None) if patch["spoken"] else None
                    doc._lock(seg, "spoken")
                if isinstance(patch.get("text"), str) and patch["text"].strip() and patch["text"].strip() != seg["text"]:
                    if part.get("text_locked"):
                        raise st.CreatorError("This text was imported and is protected. Unlock it to edit the wording.", 409)
                    seg["text"], seg["edited"], seg["spoken"] = patch["text"].strip()[:1200], True, None
                if "silent" in patch:
                    seg["silent"] = bool(patch["silent"])
                if "gap_ms" in patch:
                    seg["gap_ms"] = None if patch["gap_ms"] is None else min(6000, max(0, int(patch["gap_ms"])))
                if "entry" in patch:
                    seg["entry"] = patch["entry"] if patch["entry"] in director.ENTRIES else None
                    seg["entry_ms"] = None
                    doc._lock(seg, "entry")
                    part["timing"] = 1
                if "entry_ms" in patch:
                    seg["entry_ms"] = None if patch["entry_ms"] is None else min(2500, max(0, int(patch["entry_ms"])))
                if "tempo" in patch:
                    # from this line on the exchange has another tempo (until the next mark or the end of the scene)
                    seg.pop("tempo", None)
                    if patch["tempo"] in director.TEMPOS:
                        seg["tempo"] = patch["tempo"]
                    doc._lock(seg, "tempo")
                if "confirm_speaker" in patch:
                    seg["confidence"] = 1.0
                    doc._lock(seg, "speaker")
                if patch.get("retake"):
                    seg["retake"] = True
                if "pick" in patch:
                    take = st.take(seg, patch["pick"])
                    if take is None or take.get("status") != "ok":
                        raise st.CreatorError("This take is not available.", 404)
                    if seg.get("pick") != take["id"]:
                        seg["previous_pick"] = seg.get("pick")
                    seg["pick"] = take["id"]
                    plan = doc.route(work, seg, part.get("paths"))
                    seg["accepted"] = doc.route_fingerprint(plan) if plan else None  # the user's choice stands, even against a newer direction
                    seg.pop("retake", None)
                if patch.get("settle"):  # the comparison is decided: keep what is picked
                    seg.pop("previous_pick", None)
            if "entry" in patch:
                doc.sync_timing(work, part)  # the line before an interruption is now performed as broken off

        self.store.update_part(work_id, part_id, change)
        if ids:
            self.store.log(work_id, "segments.edited", {"part": part_id, "ids": ids[:20], "fields": sorted(patch)[:8]})
        return self.part(work_id, part_id)

    # ── brackets: how a passage with round brackets is read aloud ────────
    def brackets(self, work_id: str, part_id: str, payload: dict | None = None) -> dict:
        """The passages of a part with round brackets: how each is heard now, what each bracket is, and a reading for
        those still read as written (the assistant's when it was asked, ``brackets.render`` otherwise). ``{"ask":
        true}`` asks the assistant (a job; its readings are kept as proposals); ``{"use": [ids]}`` takes the proposals of
        these passages (``use_brackets``). A passage with a take needs a new one after it reads differently."""
        payload = payload or {}
        if payload.get("use"):
            return self.use_brackets(work_id, part_id, {"ids": [str(i) for i in payload["use"]]})
        if payload.get("ask"):
            if not self.assistant.status()["ready"]:
                raise st.CreatorError("Reading brackets with the assistant needs it signed in. The rules' readings are there without it.", 401, "assistant_required")
            return {"job": self.jobs.start("brackets", "Reading brackets", self._brackets_flow(work_id, part_id), work_id=work_id, part_id=part_id)}
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        rows = []
        for seg in part.get("segments", []):
            if seg.get("kind") == "line" or seg.get("role") in {"stage", "heading"} or not br.find(seg.get("text") or "") or not st.is_spoken(seg, work):
                continue
            literal = br.has_brackets(seg, work)
            proposal = self._bracket_proposal(seg, work) if literal else None
            rows.append({"id": seg["id"], "text": seg.get("text") or "", "heard": doc.spoken(seg), "literal": literal,
                         "kinds": (proposal or {}).get("kinds") or (seg.get("brackets") or {}).get("kinds") or [],
                         "by": (proposal or {}).get("by") or (seg.get("brackets") or {}).get("by") or ("author" if "spoken" in (seg.get("locked") or []) else None),
                         "proposal": proposal, "takes": len([t for t in seg.get("takes") or [] if t.get("status") == "ok"])})
        return {"brackets": rows, "kinds": br.KIND_WORDS, "assistant": bool(self.assistant.status()["ready"])}

    @staticmethod
    def _bracket_proposal(seg: dict, work: dict) -> dict:
        """The assistant's kept proposal while the passage still reads what it was made for, else the rules'."""
        kept = seg.get("bracket_proposal") or {}
        if kept.get("source") == br.source(seg) and kept.get("spoken"):
            return {k: kept[k] for k in ("kinds", "reading", "spoken", "by")}
        text = br.source(seg)
        kinds = [br.guess(text, b) for b in br.find(text)]
        reading = br.render(text, kinds)
        return {"kinds": kinds, "reading": reading, "spoken": br.reading_form(text, seg.get("kind") or "prose", reading), "by": "rules"}

    def _brackets_flow(self, work_id: str, part_id: str):
        def flow(job: Job) -> None:
            work, part = self.store.work(work_id), self.store.part(work_id, part_id)
            wanted = [s for s in part.get("segments", []) if br.has_brackets(s, work)]
            if not wanted:
                job.log("No passage reads a bracket as written.")
                return
            job.progress("brackets", f"Reading the brackets of {len(wanted)} passage{'s' if len(wanted) != 1 else ''}")
            read_from = {s["id"]: br.source(s) for s in wanted}
            readings = br.propose(self.assistant, st.scoped(work, part), [br.item(s, work) for s in wanted], log=job.log)

            def change(target: dict) -> None:
                for seg in target.get("segments", []):
                    reading = readings.get(seg["id"])
                    if reading and br.source(seg) == read_from.get(seg["id"]):
                        seg["bracket_proposal"] = {**reading, "source": read_from[seg["id"]]}

            self.store.update_part(work_id, part_id, change)
            asked = sum(1 for r in readings.values() if r["by"] == "assistant")
            job.log(f"Proposed readings for {len(readings)} passage{'s' if len(readings) != 1 else ''}: {asked} by the assistant, "
                    f"{len(readings) - asked} by the rules (the assistant's reading did not keep the words). Nothing is changed until you take them.")
            job.result(proposed=len(readings), assistant=asked)

        return flow

    @recorded("Reading form · brackets")
    def use_brackets(self, work_id: str, part_id: str, payload: dict) -> dict:
        """These passages read their brackets as proposed (their reading form; the text keeps every bracket). The
        reading is the author's from now on: a new interpretation keeps it. A passage with a take needs a new one."""
        ids = {str(i) for i in payload.get("ids") or []}
        work = self.store.work(work_id)
        done: list[str] = []

        def change(part: dict) -> None:
            for seg in part.get("segments", []):
                if seg["id"] in ids and br.has_brackets(seg, work):
                    br.apply(seg, self._bracket_proposal(seg, work))
                    seg.pop("bracket_proposal", None)
                    doc._lock(seg, "spoken")
                    done.append(seg["id"])

        self.store.update_part(work_id, part_id, change)
        if done:
            self.store.log(work_id, "brackets.used", {"part": part_id, "ids": done[:40]})
        return {**self.brackets(work_id, part_id), **self.part(work_id, part_id)}

    @recorded("Split a passage")
    def split_segment(self, work_id: str, part_id: str, segment_id: str, payload: dict) -> dict:
        offsets = [int(o) for o in (payload.get("offsets") or [payload.get("offset")]) if o is not None]
        self.store.update_part(work_id, part_id, lambda part: doc.split_segment(part, segment_id, offsets) and None)
        return self.part(work_id, part_id)

    @recorded("Joined two passages")
    def merge_segment(self, work_id: str, part_id: str, segment_id: str) -> dict:
        self.store.update_part(work_id, part_id, lambda part: doc.merge_with_next(part, segment_id) and None)
        return self.part(work_id, part_id)

    # ── production ───────────────────────────────────────────────────────
    def produce(self, work_id: str, part_id: str, payload: dict) -> dict:
        ids = [str(i) for i in payload["segments"]] if isinstance(payload.get("segments"), list) else None
        force = bool(payload.get("force"))
        reason = "retake" if force else "update"
        if force and ids:
            def mark(part: dict) -> None:
                for segment_id in ids:
                    seg = st.segment(part, segment_id)
                    if seg is not None:
                        seg["retake"] = True

            self.store.update_part(work_id, part_id, mark)
        title = "Retake" if force else "Produce"
        return {"job": self.jobs.start("produce", title, lambda job: self.flows.produce(job, work_id, part_id, segment_ids=ids, force=force, reason=reason),
                                       work_id=work_id, part_id=part_id)}

    # ── listening ────────────────────────────────────────────────────────
    def heard(self, work_id: str, part_id: str, payload: dict) -> dict:
        """What the user's ears said: ``{"verdicts": [{"segment", "take"?, "verdict": "good"|"again"|"wrong"|null, "note"?}], "apply"?}``.

        A verdict is stored on the take (default: the passage's pick) and written to the decision log together with
        how the take was made and what the screen had said - the only evidence that can calibrate the screen.
        ``good`` clears the passage's flag; ``again`` and ``wrong`` keep it open and the take is never proposed again.
        ``apply`` starts one job: every passage heard as ``again`` is recorded once more, every ``wrong`` with a note
        is directed by that note and recorded.
        """
        entries = payload.get("verdicts") if isinstance(payload.get("verdicts"), list) else []
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("verdict") not in {None, *doc.HEARD}:
                raise st.CreatorError("A verdict is good, again or wrong.", 400)
        logged: list[dict] = []

        def change(part: dict) -> None:
            for entry in entries:
                seg = st.segment(part, str(entry.get("segment") or ""))
                take = st.take(seg, str(entry.get("take") or seg.get("pick") or "")) if seg else None
                if take is None:
                    continue
                if entry["verdict"] is None:
                    take.pop("heard", None)
                    continue
                note = str(entry.get("note") or "").strip()[:400]
                take["heard"] = {"verdict": entry["verdict"], "at": st.now(), **({"note": note} if note else {})}
                logged.append({"part": part_id, **_heard_record(seg, take)})

        if entries:
            self.store.update_part(work_id, part_id, change)
        for record in logged:
            self.store.log(work_id, "take.heard", record)
        result = self.part(work_id, part_id)
        if payload.get("apply"):
            result.update(self._follow_up(work_id, part_id))
        return result

    def _follow_up(self, work_id: str, part_id: str) -> dict:
        """One job for everything the user heard and did not accept among the current picks."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        again: list[str] = []
        notes: list[tuple[str, str]] = []
        for seg in part["segments"]:
            pick = st.take(seg, seg.get("pick"))
            if doc.state(work, seg, part.get("paths")).get("state") != "ok" or not doc.rejected(pick):
                continue
            note = (pick["heard"].get("note") or "") if pick["heard"]["verdict"] == "wrong" else ""
            if note:
                notes.append((seg["id"], note))
            else:
                again.append(seg["id"])
        if not again and not notes:
            raise st.CreatorError("Nothing to follow up: no passage is marked 'again' or 'wrong feeling'.", 409, "nothing_to_follow_up")

        def flow(job: Job) -> None:
            retake, touched = list(again), []
            if notes and not self.assistant.status()["ready"]:
                job.log("Your notes need the assistant: these passages are recorded again as they are. The notes stay on the takes.")
                retake += [segment_id for segment_id, _note in notes]
            elif notes:
                for index, (segment_id, note) in enumerate(notes[:FOLLOW_UP_NOTES]):
                    job.check()
                    job.progress("revise", f"Reading your note {index + 1} of {len(notes)}")
                    current_work, current_part = self.store.work(work_id), self.store.part(work_id, part_id)
                    reply = self.assistant.json("revise", director.REVISE_INSTRUCTIONS,
                                                director.revise_prompt(current_work, current_part, note, [segment_id], "selection",
                                                                       self.heard_timing(work_id, current_part)), ("changes",))
                    plan = director.normalise_revision(reply, current_work, current_part)
                    plan["note"] = note
                    changed = self._apply(work_id, part_id, plan) if plan["changes"] else []
                    touched += [i for i in changed if i not in touched]
                    if segment_id not in changed:
                        retake.append(segment_id)  # the note changed nothing in the document: at least another take
                retake += [segment_id for segment_id, _note in notes[FOLLOW_UP_NOTES:]]
            retake = [i for i in dict.fromkeys(retake) if i not in touched]
            job.result(retaken=retake, directed=touched)
            if retake:
                def mark(target: dict) -> None:
                    for segment_id in retake:
                        seg = st.segment(target, segment_id)
                        if seg is not None:
                            seg["retake"] = True

                self.store.update_part(work_id, part_id, mark)
                self.flows.produce(job, work_id, part_id, segment_ids=retake, force=True, reason="retake", cut=not touched)
            if touched:
                self.flows.produce(job, work_id, part_id, segment_ids=touched, reason="revise")

        return {"job": self.jobs.start("listen", "After listening", flow, work_id=work_id, part_id=part_id)}

    def heard_summary(self, work_id: str) -> dict:
        """Every listening verdict of a work with how its take was made - for people and agents who calibrate the screen."""
        work = self.store.work(work_id)
        verdicts: list[dict] = []
        for entry in work.get("parts", []):
            try:
                part = self.store.part(work_id, entry["id"])
            except st.CreatorError:
                continue
            for seg in part["segments"]:
                for take in seg.get("takes", []):
                    if doc.heard_verdict(take):
                        verdicts.append({"part": part["id"], **_heard_record(seg, take), "at": take["heard"].get("at"),
                                         "picked": seg.get("pick") == take["id"], "measures": (take.get("screen") or {}).get("measures") or {}})
        by_method: dict[str, dict[str, int]] = {}
        for record in verdicts:
            bucket = by_method.setdefault(record["how"], {verdict: 0 for verdict in doc.HEARD})
            bucket[record["verdict"]] += 1
        return {"verdicts": verdicts, "by_method": by_method, "total": len(verdicts)}

    def recut(self, work_id: str, part_id: str) -> dict:
        return {"job": self.jobs.start("cut", "Mix", lambda job: self.flows.cut(job, work_id, part_id) and None, work_id=work_id, part_id=part_id)}

    # ── music (ADR-0011) ─────────────────────────────────────────────────
    @recorded("Imported music", scope="all")
    def import_music(self, work_id: str, data: bytes, filename: str, title: str = "", theme: str = "", part_id: str = "") -> dict:
        """A track for the work's library (a file the author generated elsewhere, or their own). With ``theme`` and
        ``part_id`` it becomes that theme's track; the track remembers the theme's name, concept and prompt."""
        suffix = Path(filename or "").suffix.lower()
        if suffix not in mu.AUDIO_TYPES:
            raise st.CreatorError("Import an audio file (WAV, MP3, M4A, OGG, FLAC).", 415)
        if not data:
            raise st.CreatorError("The file is empty.", 400)
        work = self.store.work(work_id)
        digest = mu.sha(data)
        existing = next((t for t in work.get("music", []) if t.get("sha") == digest), None)
        if existing is None:
            number = int(work.get("next_track") or 1)
            track = {"id": f"m{number:02d}", "file": f"m{number:02d}{suffix}", "title": title.strip()[:80] or mu.safe_title(filename),
                     "original_name": Path(filename).name[:160], "sha": digest, "added_at": st.now(), "mood": "", "prompt": ""}
            directory = self.store.music_dir(work_id)
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / track["file"]
            st.atomic_write_bytes(path, data)
            try:
                track.update(mu.analyse(mu.decode(path)))
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                path.unlink(missing_ok=True)
                raise st.CreatorError(f"This file could not be read as audio: {error}", 415) from error
            if track["duration_s"] > mu.MAX_TRACK_S:
                path.unlink(missing_ok=True)
                raise st.CreatorError("This track is longer than 20 minutes.", 413)
            if theme and part_id:  # what the track was made for stays with it: the library says what each track is
                source = next((t for t in mu.normalise_score(self.store.part(work_id, part_id).get("score") or {}, self.store.part(work_id, part_id),
                                                             {}).get("themes", []) if t["id"] == theme), None)
                if source:
                    track.update({"prompt": source.get("prompt", ""), "concept": source.get("concept", ""), "theme_name": source.get("name", ""),
                                  "made_for": {"part": part_id, "theme": theme}})

            def add(target: dict) -> None:
                target.setdefault("music", []).append(track)
                target["next_track"] = number + 1

            self.store.update_work(work_id, add)
            self.store.log(work_id, "music.imported", {"track": track["id"], "title": track["title"], "seconds": track["duration_s"]})
            existing = track
        if theme and part_id:
            self.update_score(work_id, part_id, {"theme": theme, "patch": {"track": existing["id"]}})
        return {**self.work(work_id), "track": existing}

    @recorded("Music library", scope="work", coalesce=lambda work_id, track_id, patch: f"track:{track_id}:{_shape(patch)}")
    def update_music(self, work_id: str, track_id: str, patch: dict) -> dict:
        def change(work: dict) -> None:
            track = next((t for t in work.get("music", []) if t["id"] == track_id), None)
            if track is None:
                raise st.CreatorError("This track does not exist.", 404)
            for key, limit in (("title", 80), ("mood", 60), ("prompt", 900), ("concept", 500)):
                if isinstance(patch.get(key), str):
                    track[key] = patch[key].strip()[:limit]

        self.store.update_work(work_id, change)
        return self.work(work_id)

    @recorded("Removed a track", scope="work")
    def delete_music(self, work_id: str, track_id: str) -> dict:
        work = self.store.work(work_id)
        for entry in work.get("parts", []):
            part = self.store.part(work_id, entry["id"])
            score = mu.normalise_score(part.get("score") or {}, part, {t["id"]: t for t in work.get("music", [])})
            if any(t.get("track") == track_id for t in score.get("themes", [])):
                raise st.CreatorError(f"This track is used in “{entry.get('title')}”. Take it out of the theme first.", 409)
        track = next((t for t in work.get("music", []) if t["id"] == track_id), None)
        if track is None:
            raise st.CreatorError("This track does not exist.", 404)
        # the file stays on disk: an earlier version (or an undo) may bring the track back
        self.store.update_work(work_id, lambda w: w.update({"music": [t for t in w.get("music", []) if t["id"] != track_id]}))
        return self.work(work_id)

    def music_path(self, work_id: str, track_id: str) -> Path:
        track = next((t for t in self.store.work(work_id).get("music", []) if t["id"] == st.check_id(track_id, "track")), None)
        if track is None or not self.store.music_path(work_id, track).is_file():
            raise st.CreatorError("This track does not exist.", 404)
        return self.store.music_path(work_id, track)

    @recorded(_score_label, coalesce=lambda work_id, part_id, payload: f"score:{part_id}:{payload.get('section') or payload.get('theme') or ''}:{_shape(payload)}")
    def update_score(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Edit the score without losing its structure.

        ``{"section": id, "patch"}`` (title, function, music, theme, level, lead_in_s, tail_s, fade_s, from) ·
        ``{"split": {"section": id, "at": passage}}`` · ``{"merge": id}`` (into the section before) ·
        ``{"theme": id, "patch"}`` (name, concept, prompt, track, offset_s) · ``{"add_theme": {...}}`` ·
        ``{"remove_theme": id}`` · ``{"mix": {"duck", "level"}}`` · ``{"quick": "one"|"each"|"proposed"|"none"}`` ·
        ``{"score": {...}}`` replaces it · ``{"restore": true}`` brings back the score before the last idea."""
        work = self.store.work(work_id)
        tracks = {t["id"]: t for t in work.get("music", [])}

        def change(part: dict) -> None:
            if payload.get("restore") and part.get("score_previous"):
                part["score"], part["score_previous"] = part["score_previous"], part.get("score")
                return
            raw = payload["score"] if isinstance(payload.get("score"), dict) else (part.get("score") or {})
            score = mu.normalise_score(raw, part, tracks)
            if not score["sections"] and part.get("segments"):
                # a score starts as one section over the whole part, without music
                score["sections"] = mu.normalise_score({"sections": [{"from": part["segments"][0]["id"], "music": False}]}, part, tracks)["sections"]
            sections, themes = score["sections"], score["themes"]
            by_id = {s["id"]: s for s in sections}
            themes_by_id = {t["id"]: t for t in themes}

            def new_theme(fields: dict) -> dict:
                theme_id = next(f"t{n:02d}" for n in range(1, 99) if f"t{n:02d}" not in themes_by_id)
                theme = {"id": theme_id, "name": f"Theme {len(themes) + 1}", "concept": "", "prompt": "", "track": None, "offset_s": 0.0,
                         **{k: v for k, v in fields.items() if k != "id"}}
                themes.append(theme)
                themes_by_id[theme_id] = theme
                return theme

            if payload.get("section") and isinstance(payload.get("patch"), dict):
                section = by_id.get(payload["section"])
                if section is None:
                    raise st.CreatorError("This music section does not exist.", 404)
                patch = {k: v for k, v in payload["patch"].items() if k != "id"}
                if patch.get("music") and not (patch.get("theme") or section.get("theme")):
                    # switching music on without a theme: the theme the part already uses, or a new one
                    patch["theme"] = themes[0]["id"] if themes else new_theme({})["id"]
                if patch.get("theme") == "new":
                    patch["theme"] = new_theme({"name": f"{section.get('title') or 'Theme'}"[:60]})["id"]
                if patch.get("theme"):
                    patch.setdefault("music", True)
                section.update(patch)
            if isinstance(payload.get("split"), dict):
                section = by_id.get(payload["split"].get("section"))
                if section is not None:
                    sections.append({**section, "id": "", "from": payload["split"].get("at"), "title": "", "function": "",
                                     "lead_in_s": 0.0, "tail_s": 0.0})
            if payload.get("merge"):
                index = next((k for k, s in enumerate(sections) if s["id"] == payload["merge"]), None)
                if index:
                    del sections[index]
            if payload.get("theme") and isinstance(payload.get("patch"), dict):
                theme = themes_by_id.get(payload["theme"])
                if theme is None:
                    raise st.CreatorError("This theme does not exist.", 404)
                theme.update({k: v for k, v in payload["patch"].items() if k != "id"})
            if isinstance(payload.get("add_theme"), dict):
                new_theme(payload["add_theme"])
            if payload.get("remove_theme"):
                score["themes"] = [t for t in themes if t["id"] != payload["remove_theme"]]
                for section in sections:
                    if section.get("theme") == payload["remove_theme"]:
                        section["theme"], section["music"] = None, False
            if isinstance(payload.get("mix"), dict):
                score["mix"].update({k: v for k, v in payload["mix"].items() if k in {"duck", "level", "level_db", "swell_db"}})
                if payload["mix"].get("level") in mu.MIX_LEVELS:
                    score["mix"]["level_db"] = mu.MIX_LEVELS[payload["mix"]["level"]]
            if payload.get("quick") in {"one", "each", "proposed", "none"}:
                mu.quick(score, payload["quick"])
            if isinstance(payload.get("idea"), str):
                score["idea"] = payload["idea"]
            if isinstance(payload.get("score"), dict) or any(k in payload for k in ("section", "split", "merge", "theme", "add_theme", "remove_theme", "quick")):
                score["by"] = "author" if not score.get("proposed") else score.get("by", "author")
            part["score"] = mu.normalise_score(score, part, tracks)

        self.store.update_part(work_id, part_id, change)
        return self.part(work_id, part_id)

    def score_idea(self, work_id: str, part_id: str, payload: dict) -> dict:
        """The director develops the music of the part: a dramaturgy in sections (with or without music, and why),
        themes written as a family with a generator prompt each, the mix. Tracks of the work are reused; the previous
        score is kept for ``restore``."""
        if not self.assistant.status()["ready"]:
            raise st.CreatorError("A musical idea needs the assistant. You can still lay out sections and themes by hand.", 401, "assistant_required")
        return {"job": self.jobs.start("music", "Music idea", self._music_flow(work_id, part_id, str(payload.get("note") or "")), work_id=work_id, part_id=part_id)}

    def _music_flow(self, work_id: str, part_id: str, note: str = ""):
        def flow(job: Job) -> None:
            work, part = self.store.work(work_id), self.store.part(work_id, part_id)
            if not part.get("segments"):
                raise st.CreatorError("Interpret the text first: the music follows its passages.", 400)
            job.progress("music", "Developing a musical idea")
            sheet = None
            if part.get("cuts"):
                try:
                    sheet = ex.load_cut(self._cut_dir(work_id, part_id, None))
                except (st.CreatorError, OSError, ValueError):
                    sheet = None
            tracks = work.get("music", [])
            current = dict(part)
            current["score"] = mu.normalise_score(part.get("score") or {}, part, {t["id"]: t for t in tracks})
            reply = self.assistant.json("music", mu.SCORE_INSTRUCTIONS, mu.score_prompt(director.work_context(work, part), current, tracks, sheet, note),
                                        ("sections",))
            score = mu.from_assistant(reply, part, {t["id"]: t for t in tracks})

            def change(target: dict) -> None:
                if (target.get("score") or {}).get("sections") or (target.get("score") or {}).get("cues"):
                    target["score_previous"] = target["score"]
                target["score"] = score

            self.store.update_part(work_id, part_id, change)
            self.store.log(work_id, "score.proposed", {"part": part_id, "sections": len(score["sections"]), "themes": len(score["themes"])}, by="assistant")
            playing = sum(1 for s in score["sections"] if s["music"])
            waiting = sum(1 for t in score["themes"] if not t.get("track"))
            if playing:
                job.log(f"{len(score['sections'])} sections, music in {playing}; {len(score['themes'])} theme{'s' if len(score['themes']) != 1 else ''}"
                        + (f", {waiting} waiting for a track." if waiting else "."))
            else:
                job.log("The director suggests no music for this part.")
            job.result(sections=len(score["sections"]), themes=len(score["themes"]), waiting=waiting)

        return flow

    # ── sound (ADR-0016) ─────────────────────────────────────────────────
    def _remix(self, job: Job, work_id: str, part_id: str) -> None:
        """A new mix when there is audio and the last mix no longer says what the documents say."""
        view = doc.view(self.store.work(work_id), self.store.part(work_id, part_id))
        if view["counts"]["ok"] > 0 and not view["cut_current"] and view["counts"]["pending"] == 0:
            self.flows.cut(job, work_id, part_id)

    def sound_idea(self, work_id: str, part_id: str, payload: dict) -> dict:
        """The director develops what is heard beside the voices - or revises it from a note ("only a quiet forest,
        no single sounds", "the steps should be stronger", "this scene without music, keep the rain") - then every
        sound of the plan gets a recording (the library first, then the sources) and the part is mixed again from
        the same takes. ``music``: develop a musical idea first, in the same job. The previous design is kept for
        ``restore``."""
        if not self.assistant.status()["ready"]:
            raise st.CreatorError("Developing the sound needs the assistant. You can still add places and sounds by hand.", 401, "assistant_required")
        note = str(payload.get("note") or "")
        with_music = _truthy(payload.get("music"))
        mode = payload.get("mode") if payload.get("mode") in sd.SOUND_MODES else ""
        scenes = [str(s) for s in payload.get("scenes") or []] if isinstance(payload.get("scenes"), list) else None
        if mode == "scenes" and not scenes:
            raise st.CreatorError("Say which scenes to change.", 400)

        def flow(job: Job) -> None:
            if with_music:
                self._music_flow(work_id, part_id)(job)
                job.check()
            self.flows.sound_direction(job, work_id, part_id, note, mode, scenes)
            job.check()
            self.flows.source_sounds(job, work_id, part_id=part_id)
            job.check()
            self._remix(job, work_id, part_id)

        title = "Sound by note" if note.strip() else ("Sound and music" if with_music else "Sound direction")
        return {"job": self.jobs.start("sound", title, flow, work_id=work_id, part_id=part_id)}

    @recorded(_sound_label, scope="all", coalesce=lambda work_id, part_id, payload: f"sound:{part_id}:{payload.get('event') or payload.get('ambience') or ''}:{_shape(payload)}")
    def update_soundscape(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Edit the soundscape by hand.

        ``{"event": id, "patch"}`` (on, level, where, at, tier, why, offset_ms, sound | name + query) · ``{"add_event":
        {at, where, sound | name + query, why?}}`` · ``{"remove_event": id}`` · ``{"ambience": id, "patch"}`` (on, level,
        from, lead_in_s, tail_s, why, sound | name + query | sound: null) · ``{"add_ambience": {from, sound | name +
        query}}`` · ``{"remove_ambience": id}`` · ``{"mix": {ambience_db, events_db, duck}}`` · ``{"restore": true}`` the
        design before the last idea · ``{"clear": true}`` no sound design. A name that is not a sound of the work yet
        becomes one (``created``); it plays once it has a recording."""
        created: list[str] = []

        def change(work: dict, part: dict) -> None:
            if payload.get("restore") and part.get("soundscape_previous"):
                part["soundscape"], part["soundscape_previous"] = part["soundscape_previous"], part.get("soundscape")
                return
            if payload.get("clear"):
                if not sd.empty(part.get("soundscape")):
                    part["soundscape_previous"] = part["soundscape"]
                part.pop("soundscape", None)
                return
            sounds = work.setdefault("sounds", [])

            def sound_for(spec: dict, kind: str) -> str | None:
                known = next((e for e in sounds if e["id"] == spec.get("sound") and e["kind"] == kind), None)
                if known is not None:
                    return known["id"]
                name = str(spec.get("name") or "").strip()
                if not name:
                    return None
                entry = sd.new_sound(sounds, kind, name, str(spec.get("description") or ""), str(spec.get("query") or name))
                sounds.append(entry)
                created.append(entry["id"])
                return entry["id"]

            scape = sd.normalise(part.get("soundscape"), part, sd.palette(work))
            order = [s["id"] for s in part.get("segments", [])]
            if not scape["ambiences"] and order:
                scape["ambiences"] = [{"id": "", "from": order[0], "sound": None}]
            if scape["stance"] is None:
                scape["stance"] = "atmospheric"  # a design made by hand is meant to be heard
            patch = payload.get("patch") if isinstance(payload.get("patch"), dict) else {}
            if payload.get("event"):
                event = next((e for e in scape["events"] if e["id"] == payload["event"]), None)
                if event is None:
                    raise st.CreatorError("This sound event does not exist.", 404)
                event.update({k: patch[k] for k in ("on", "level", "where", "at", "tier", "why", "offset_ms") if k in patch})
                if "sound" in patch or "name" in patch:
                    event["sound"] = sound_for(patch, "event") or event["sound"]
            if isinstance(payload.get("add_event"), dict):
                spec = payload["add_event"]
                sound_id = sound_for(spec, "event")
                if sound_id is None or spec.get("at") not in order:
                    raise st.CreatorError("Say which sound, and at which passage.", 400)
                scape["events"].append({"at": spec["at"], "where": spec.get("where"), "sound": sound_id, "why": spec.get("why"), "tier": 1, "on": True})
            if payload.get("remove_event"):
                scape["events"] = [e for e in scape["events"] if e["id"] != payload["remove_event"]]
            if payload.get("ambience"):
                ambience = next((a for a in scape["ambiences"] if a["id"] == payload["ambience"]), None)
                if ambience is None:
                    raise st.CreatorError("This ambience does not exist.", 404)
                ambience.update({k: patch[k] for k in ("on", "level", "lead_in_s", "tail_s", "why") if k in patch})
                if patch.get("from") in order and ambience is not scape["ambiences"][0]:
                    ambience["from"] = patch["from"]
                if "sound" in patch or "name" in patch:
                    ambience["sound"] = sound_for(patch, "ambience")  # no sound: this stretch is dry
            if isinstance(payload.get("add_ambience"), dict):
                spec = payload["add_ambience"]
                if spec.get("from") not in order:
                    raise st.CreatorError("Say where the ambience begins.", 400)
                fresh = {"from": spec["from"], "sound": sound_for(spec, "ambience"), "why": spec.get("why"), "on": True}
                scape["ambiences"] = [a for a in scape["ambiences"] if a["from"] != spec["from"]] + [fresh]
            if payload.get("remove_ambience"):
                first = scape["ambiences"][0]["id"] if scape["ambiences"] else None
                if payload["remove_ambience"] == first:
                    scape["ambiences"][0]["sound"] = None  # the first stretch cannot go, but it can be dry
                else:
                    scape["ambiences"] = [a for a in scape["ambiences"] if a["id"] != payload["remove_ambience"]]
            if isinstance(payload.get("mix"), dict):
                scape["mix"].update({k: v for k, v in payload["mix"].items() if k in {"ambience_db", "events_db", "duck"}})
            part["soundscape"] = sd.normalise(scape, part, sd.palette(work))

        self.store.update_both(work_id, part_id, change)
        return {**self.part(work_id, part_id), "work": self.store.work(work_id), "created": created}

    @recorded("Sound of the work", scope="work", coalesce=lambda work_id, sound_id, patch: f"sound-entry:{sound_id}:{_shape(patch)}")
    def update_sound(self, work_id: str, sound_id: str, patch: dict) -> dict:
        def change(work: dict) -> None:
            entry = sd.palette(work).get(sound_id)
            if entry is None:
                raise st.CreatorError("This sound is not part of the work.", 404)
            if isinstance(patch.get("name"), str) and patch["name"].strip():
                entry["name"] = patch["name"].strip()[:60]
            for key, limit in (("description", 300), ("query", 120)):
                if isinstance(patch.get(key), str):
                    entry[key] = " ".join(patch[key].split())[:limit]
            if entry["kind"] == "event" and patch.get("seconds") is not None:
                entry["seconds"] = sd._number(patch["seconds"], 0.2, sd.EVENT_MAX_S, sd.EVENT_DEFAULT_S)  # how long it is heard
            if patch.get("level") in sd.LEVELS:
                entry["level"] = patch["level"]

        self.store.update_work(work_id, change)
        return self.work(work_id)

    def _sound_users(self, work_id: str, sound_id: str) -> list[str]:
        used = []
        for entry in self.store.work(work_id).get("parts", []):
            scape = self.store.part(work_id, entry["id"]).get("soundscape") or {}
            if any(item.get("sound") == sound_id for group in ("ambiences", "events") for item in scape.get(group) or []):
                used.append(entry.get("title") or entry["id"])
        return used

    @recorded("Sound removed", scope="work")
    def delete_sound(self, work_id: str, sound_id: str) -> dict:
        used = self._sound_users(work_id, sound_id)
        if used:
            raise st.CreatorError(f"“{used[0]}” still uses this sound. Take it out there first.", 409)
        self.store.update_work(work_id, lambda w: w.update({"sounds": [e for e in w.get("sounds") or [] if e["id"] != sound_id]}))
        return self.work(work_id)

    def find_sounds(self, work_id: str, payload: dict) -> dict:
        """Look for recordings: for every sound that has none, or again for one (``sound``, optionally with new
        search ``query`` words; the recording it has stays among its alternatives). ``part``: mix that part again."""
        sound_id = payload.get("sound")
        query = " ".join(str(payload.get("query") or "").split())[:120]
        part_id = payload.get("part")
        if sound_id:
            if sound_id not in sd.palette(self.store.work(work_id)):
                raise st.CreatorError("This sound is not part of the work.", 404)
            if query:
                self.store.update_work(work_id, lambda w: sd.palette(w)[sound_id].update({"query": query}))

        def flow(job: Job) -> None:
            self.flows.source_sounds(job, work_id, [sound_id] if sound_id else None, again=bool(sound_id), part_id=part_id)
            if part_id:
                job.check()
                self._remix(job, work_id, part_id)

        return {"job": self.jobs.start("sounds", "Sound search", flow, work_id=work_id, part_id=part_id or None)}

    @recorded("Sound recording", scope="work")
    def use_sound(self, work_id: str, sound_id: str, payload: dict) -> dict:
        """Give a sound another recording: one of its ``alternative``s (by position; fetched now if it is a search
        result) or an ``asset`` of the library. The one it had stays among the alternatives; the author's choice is
        not replaced by a later search unless they ask."""
        entry = sd.palette(self.store.work(work_id)).get(sound_id)
        if entry is None:
            raise st.CreatorError("This sound is not part of the work.", 404)
        alternatives = list(entry.get("alternatives") or [])
        if payload.get("asset"):
            asset = self.flows.library.get(str(payload["asset"]))
        else:
            try:
                chosen = alternatives.pop(int(payload.get("alternative")))
            except (TypeError, ValueError, IndexError):
                raise st.CreatorError("This alternative does not exist any more.", 404) from None
            asset = self.flows.library.get(chosen["asset"]) if chosen.get("asset") else self.flows.fetch_candidate(chosen, entry["kind"], entry.get("query") or "")
        if asset is None or not self.flows.library.path(asset).is_file():
            raise st.CreatorError("This recording is not in the library any more.", 404)

        def change(work: dict) -> None:
            target = sd.palette(work)[sound_id]
            rest = [a for a in alternatives if a.get("asset") != asset["id"]]
            if target.get("asset") and target["asset"] != asset["id"] and target.get("asset_info"):
                rest = [{"asset": target["asset"], **target["asset_info"]}, *rest]
            target.update({"asset": asset["id"], "asset_info": sl.brief(asset), "alternatives": rest[:7], "locked": True})
            target.pop("problem", None)

        self.store.update_work(work_id, change)
        return self.work(work_id)

    @recorded("Imported sound", scope="work")
    def import_sound(self, work_id: str, data: bytes, filename: str, sound_id: str = "", kind: str = "", title: str = "") -> dict:
        """A file of the author's for the library; with ``sound_id`` it becomes that sound's recording."""
        work = self.store.work(work_id)
        entry = sd.palette(work).get(sound_id) if sound_id else None
        if sound_id and entry is None:
            raise st.CreatorError("This sound is not part of the work.", 404)
        if len(data) > sl.MAX_IMPORT_BYTES:
            raise st.CreatorError("This file is too large for a sound (120 MB at most).", 413)
        asset = self.flows.library.add(data, filename, kind=(entry or {}).get("kind") or (kind if kind in sd.KINDS else "event"), title=title)
        if entry is not None:
            def change(target_work: dict) -> None:
                target = sd.palette(target_work)[sound_id]
                rest = list(target.get("alternatives") or [])
                if target.get("asset") and target["asset"] != asset["id"] and target.get("asset_info"):
                    rest = [{"asset": target["asset"], **target["asset_info"]}, *rest]
                target.update({"asset": asset["id"], "asset_info": sl.brief(asset), "alternatives": rest[:7], "locked": True})
                target.pop("problem", None)

            self.store.update_work(work_id, change)
        self.store.log(work_id, "sound.imported", {"asset": asset["id"], "title": asset["title"], "sound": sound_id or None})
        return {"asset": asset, **self.work(work_id)}

    def _asset_users(self) -> dict[str, list[dict]]:
        users: dict[str, list[dict]] = {}
        for listed in self.store.list_works():
            try:
                work = self.store.work(listed["id"])
            except st.CreatorError:
                continue
            for entry in work.get("sounds") or []:
                if entry.get("asset"):
                    users.setdefault(entry["asset"], []).append({"work": work["id"], "title": work.get("title"), "sound": entry.get("name")})
        return users

    def sound_library(self) -> dict:
        """Every sound Studio holds, newest first, with where it comes from and which works use it."""
        users = self._asset_users()
        assets = [{**asset, "used_in": users.get(asset["id"], [])} for asset in self.flows.library.assets() if self.flows.library.path(asset).is_file()]
        return {"assets": sorted(assets, key=lambda a: a.get("added_at") or "", reverse=True), "sources": [{"name": s.name, "label": s.label} for s in self.flows.sources],
                "licences": sl.LICENCE_NAMES}

    def library_sound_path(self, asset_id: str) -> Path:
        asset = self.flows.library.get(st.check_id(asset_id, "sound"))
        if asset is None or not self.flows.library.path(asset).is_file():
            raise st.CreatorError("This sound is not in the library.", 404)
        return self.flows.library.path(asset)

    def delete_library_sound(self, asset_id: str) -> dict:
        used = self._asset_users().get(asset_id)
        if used:
            raise st.CreatorError(f"“{used[0]['title']}” uses this sound ({used[0]['sound']}). Give that sound another recording first.", 409)
        self.flows.library.remove(st.check_id(asset_id, "sound"))
        return self.sound_library()

    # ── revise in natural language ───────────────────────────────────────
    def heard_timing(self, work_id: str, part: dict) -> dict:
        """What the newest mix of a part actually does between its lines (``words.heard_timing``), for the director:
        a timing note is answered from what is heard, not from what was asked for. Empty when the mix is out of date
        or its words are not known; never calls the server."""
        cuts = part.get("cuts") or []
        if not cuts or cuts[-1].get("signature") != doc.cut_signature(self.store.work(work_id), part):
            return {}
        sheet = st.read_json(self.store.cut_dir(work_id, part["id"], cuts[-1]["id"]) / "cut.json")
        return wd.heard_timing(self.store, work_id, sheet) if isinstance(sheet, dict) else {}

    def revise(self, work_id: str, part_id: str, payload: dict) -> dict:
        """A note on a passage -> a plan of changes (a job; the plan is its result and is applied with ``apply``)."""
        note = str(payload.get("note") or "").strip()
        if not note:
            raise st.CreatorError("Say what should change.", 400)
        selected = [str(i) for i in (payload.get("segments") or [])]
        scope = payload.get("scope") if payload.get("scope") in {"selection", "scene", "part"} else ("selection" if selected else "part")
        auto_apply = bool(payload.get("apply"))

        def flow(job: Job) -> None:
            work, part = self.store.work(work_id), self.store.part(work_id, part_id)
            job.progress("revise", "Reading your note")
            try:  # the saved voices a note may name; a note never fails because the server is down
                voices = book_voice_names(self.flows.voices(), work.get("language") or "en")
            except Exception:  # noqa: BLE001 - any failure to list voices only means none can be named
                voices = []
            reply = self.assistant.json("revise", director.REVISE_INSTRUCTIONS,
                                        director.revise_prompt(st.scoped(work, part), part, note, selected, scope, self.heard_timing(work_id, part), voices),
                                        ("changes",))
            plan = director.normalise_revision(reply, work, part)
            plan["note"] = note
            if plan.get("scene"):
                first = st.segment(part, selected[0]) if selected else (part["segments"][0] if part["segments"] else None)
                plan["scene_id"] = (first or {}).get("scene")
            job.result(plan=plan)
            if plan["question"] and not plan["changes"] and not plan["characters"]:
                job.log(plan["question"])
                return
            job.log(plan["understanding"] or f"{len(plan['changes'])} change{'s' if len(plan['changes']) != 1 else ''} proposed.")
            if auto_apply:
                touched = self._apply(work_id, part_id, plan)
                job.result(applied=True, touched=touched)
                for character_id, wish in self._voice_requests(work_id, plan):
                    self.flows.more_candidates(job, work_id, character_id, note=wish)
                if touched:
                    self.flows.produce(job, work_id, part_id, segment_ids=touched, reason="revise")

        return {"job": self.jobs.start("revise", "Direct", flow, work_id=work_id, part_id=part_id)}

    def _apply(self, work_id: str, part_id: str, plan: dict) -> list[str]:
        touched: list[str] = []
        self.store.update_both(work_id, part_id, lambda work, part: touched.extend(doc.apply_plan(work, part, plan)) or None)
        self._remember_rule(work_id, plan)
        if any((c.get("voice") or {}).get("use") for c in plan.get("characters") or []):
            self._voice_requests(work_id, {**plan, "characters": [c for c in plan["characters"] if (c.get("voice") or {}).get("use")]})
            work, part = self.store.work(work_id), self.store.part(work_id, part_id)
            touched.extend(s["id"] for s in part["segments"] if doc.state(work, s, part.get("paths")).get("state") == "stale")
            touched = list(dict.fromkeys(touched))
        self.store.log(work_id, "revision.applied", {"part": part_id, "note": plan.get("note", "")[:300], "segments": [c["id"] for c in plan.get("changes", [])][:30]})
        return touched

    @recorded("Direction by note")
    def apply_revision(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Apply a plan from ``revise`` (possibly edited or thinned out by the user) and produce what it changed."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        raw = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
        plan = director.normalise_revision({**raw, "changes": [_as_reply(change) for change in raw.get("changes", [])]}, work, part)
        plan["note"], plan["scene_id"] = str(raw.get("note") or ""), raw.get("scene_id")
        touched = self._apply(work_id, part_id, plan)
        result: dict = {"touched": touched, **self.part(work_id, part_id)}
        designs = [(cid, wish) for cid, wish in ((c["id"], (c.get("voice") or {}).get("design")) for c in plan.get("characters") or []) if wish]
        if designs:
            # "find another voice": candidates to hear, the voice is changed only when the author keeps one
            result.update({"job": self.jobs.start("design", "Design voice alternatives",
                                                  lambda job: [self.flows.more_candidates(job, work_id, cid, note=wish) for cid, wish in designs] and None,
                                                  work_id=work_id)})
        elif touched and payload.get("produce", True):
            result.update(self.jobs_start_produce(work_id, part_id, touched))
        return result

    def jobs_start_produce(self, work_id: str, part_id: str, ids: list[str]) -> dict:
        return {"job": self.jobs.start("produce", "Retake", lambda job: self.flows.produce(job, work_id, part_id, segment_ids=ids, reason="revise"),
                                       work_id=work_id, part_id=part_id)}

    # ── jobs ─────────────────────────────────────────────────────────────
    def job(self, job_id: str) -> dict:
        return {"job": self.jobs.get(job_id)}

    def cancel_job(self, job_id: str) -> dict:
        return {"job": self.jobs.cancel(job_id)}

    def job_list(self, work_id: str | None = None) -> dict:
        active = self.jobs.active(work_id)
        live = {job["id"]: job for job in active}  # the stored copy of a running job lags behind
        return {"jobs": [live.get(job["id"], job) for job in self.store.jobs(work_id, 20)], "active": active}

    # ── audio and exports ────────────────────────────────────────────────
    def take_path(self, work_id: str, generation_id: str) -> Path:
        path = self.store.audio_path(work_id, generation_id)
        if not path.is_file():
            self.store.put_audio(work_id, generation_id, self.vb.audio(generation_id))
        return path

    def audition_path(self, work_id: str, generation_id: str) -> Path:
        """What is heard when a take is played by itself (the script, the take list, the listening queue). A run-on
        take - an interrupted line performed with a continuation nobody is meant to hear (ADR-0015) - is served up to
        the end of its written words; the raw take stays what exports of raw takes and the aligner read."""
        path = self.take_path(work_id, generation_id)
        take = self._runon_takes(work_id).get(generation_id)
        if take is None:
            return path
        heard = path.with_name(f"{path.stem}.heard.wav")
        if not heard.is_file():
            samples, rate = sc.read_wav(path.read_bytes())
            end, _sure = runon_end(take, len(samples) / rate)
            fade = int(mx.RUNON_SAFE_FADE_S * rate)
            st.atomic_write_bytes(heard, mx.wav_bytes(mx.faded(samples[: min(len(samples), int(end * rate) + fade)], fade), rate))
        return heard

    def _runon_takes(self, work_id: str) -> dict[str, dict]:
        work = self.store.work(work_id)
        key = (work_id, work.get("revision"), work.get("updated_at"))
        if getattr(self, "_runon_cache", (None, {}))[0] != key:
            takes = {take["id"]: take for entry in work.get("parts", []) for seg in self.store.part(work_id, entry["id"])["segments"]
                     for take in seg.get("takes", []) if take.get("runon")}
            self._runon_cache = (key, takes)
        return self._runon_cache[1]

    def _cut_dir(self, work_id: str, part_id: str, cut_id: str | None) -> Path:
        part = self.store.part(work_id, part_id)
        if not part.get("cuts"):
            raise st.CreatorError("There is no finished cut yet. Produce the part first.", 404)
        cut_id = cut_id or part["cuts"][-1]["id"]
        directory = self.store.cut_dir(work_id, part_id, cut_id)
        if not directory.is_dir():
            raise st.CreatorError("This cut no longer exists.", 404)
        return directory

    def cut_file(self, work_id: str, part_id: str, cut_id: str | None, name: str) -> Path:
        directory = self._cut_dir(work_id, part_id, None if cut_id == "latest" else cut_id)
        if name in {"master.wav", "cut.json"}:
            return directory / name
        if name in {"voice.wav", "music.wav", "sound.wav"}:  # the layers of a mix with music or sound: for comparing by ear
            if not (directory / name).is_file():
                raise st.CreatorError("This mix has no such layer.", 404)
            return directory / name
        if name == "without-sound.wav":
            return self._without_sound(directory)
        path = (directory / "exports" / name).resolve()
        if path.parent != (directory / "exports").resolve() or not path.is_file():
            raise st.CreatorError("This file does not exist.", 404)
        return path

    @staticmethod
    def _without_sound(directory: Path) -> Path:
        """The same mix without its sound design: the same takes at the same places, the music as it is. Made the
        first time somebody wants to compare (a mix with voices only is its ``voice.wav``), then kept beside the
        mix; it is a listening aid, never an export."""
        if not (directory / "sound.wav").is_file():
            raise st.CreatorError("This mix has no sound design to leave out.", 404)
        if not (directory / "music.wav").is_file():
            return directory / "voice.wav"
        path = directory / "without-sound.wav"
        if not path.is_file():
            import numpy as np

            def layer(name: str):
                with wave.open(str(directory / name), "rb") as handle:
                    data = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
                    return data.reshape(-1, handle.getnchannels())

            voice, music = layer("voice.wav"), layer("music.wav")
            out = np.zeros((max(len(voice), len(music)), 2), dtype=np.float32)
            out[: len(voice)] += voice
            out[: len(music)] += music
            st.atomic_write_bytes(path, mu.wav_bytes(mx.limit(out), mu.MASTER_RATE))
        return path

    def cuts(self, work_id: str, part_id: str) -> dict:
        """Every mix of the part, newest first, with the files exported from it (a mix is immutable; a change makes a
        new one, so this is the part's version history as far as audio goes)."""
        part = self.store.part(work_id, part_id)
        out = []
        for record in reversed(part.get("cuts") or []):
            directory = self.store.cut_dir(work_id, part_id, record["id"])
            if directory.is_dir():
                out.append({**{k: v for k, v in record.items() if k != "signature"}, "files": ex.listing(directory)})
        return {"cuts": out}

    def cut(self, work_id: str, part_id: str, cut_id: str | None = None) -> dict:
        directory = self._cut_dir(work_id, part_id, None if cut_id == "latest" else cut_id)
        return {"cut": ex.load_cut(directory), "files": ex.listing(directory), "folder": str(directory)}

    def export(self, work_id: str, part_id: str, payload: dict) -> dict:
        directory = self._cut_dir(work_id, part_id, payload.get("cut"))
        formats = [str(f) for f in (payload.get("formats") or ["mp3"])]
        sheet = ex.load_cut(directory)
        if {"srt", "vtt", "manifest", "stems"} & set(formats):  # word times: aligned once per take, then cached
            wd.ensure(self.store, self.vb, work_id, sheet, lambda take_id: self.take_path(work_id, take_id))
        files = ex.build(directory, formats, mp3_kbps=int(payload.get("mp3_kbps") or 192), take_audio=lambda take_id: self.take_path(work_id, take_id),
                         words=wd.cut_words(self.store, work_id, sheet))
        self.store.log(work_id, "export.made", {"part": part_id, "cut": directory.name, "formats": formats})
        self._keep_exported(work_id, part_id, directory.name, ", ".join(f.upper() for f in formats)[:40])
        return {"files": files, "all": ex.listing(directory), "cut": directory.name, "folder": str(directory / "exports"),
                "history": self.history_brief(work_id)}

    # ── Studio-wide defaults ─────────────────────────────────────────────
    def settings(self) -> dict:
        """Defaults for every work. ``video_line`` is the small print on screen (``{date}``, ``{work}``, ``{part}``)."""
        stored = self.store.settings()
        return {"settings": {"video_line": str(stored.get("video_line") or ex.DEFAULT_VIDEO_LINE)},
                "builtin": {"video_line": ex.DEFAULT_VIDEO_LINE}}

    def update_settings(self, patch: dict) -> dict:
        if "video_line" in patch:
            self.store.update_settings({"video_line": str(patch["video_line"] or "").strip()[:200]})
        return self.settings()

    def video_line_template(self, work: dict) -> str:
        """A work's own line wins; otherwise the Studio-wide default."""
        own = str((work.get("settings") or {}).get("disclosure") or "").strip()
        return own or self.settings()["settings"]["video_line"]

    def export_video(self, work_id: str, part_id: str, payload: dict) -> dict:
        directory = self._cut_dir(work_id, part_id, payload.get("cut"))
        fmt = str(payload.get("format") or "landscape")
        work = self.store.work(work_id)
        template = str(payload.get("disclosure") or self.video_line_template(work))
        disclosure = ex.video_line(template, ex.load_cut(directory), work.get("language") or "en")

        def flow(job: Job) -> None:
            def report(message: str, done: int | None = None, total: int | None = None) -> None:
                job.check()  # a cancelled job stops every worker
                job.progress(message=message, done=done, total=total)

            job.progress("video", "Preparing the video")
            sheet = ex.load_cut(directory)
            aligned = self.flows.align_cut(job, work_id, sheet)
            words = wd.cut_words(self.store, work_id, sheet)
            if aligned["missing"]:
                job.log(f"Word times measured for {len(words)} of {len(sheet['cues'])} passages; the rest are estimated.")
            made = ex.render_video(directory, fmt, disclosure=disclosure, register_of=mx.register_of, progress=report, words=words,
                                   voices_busy=self.jobs.render_lock.locked())
            job.log(f"Drawn by {made.get('stage', 'numpy')} in {made.get('workers', 1)} process{'es' if made.get('workers', 1) != 1 else ''}.")
            job.result(file=made, cut=directory.name)
            job.log(f"Video ready: {made['name']}")
            self._keep_exported(work_id, part_id, directory.name, f"video ({fmt})")

        return {"job": self.jobs.start("video", f"Video ({fmt})", flow, work_id=work_id, part_id=part_id, cut=directory.name)}

    def open_folder(self, work_id: str, part_id: str | None = None) -> dict:
        """Show the work's (or the newest cut's export) folder in the file manager. Loopback companion only."""
        if part_id:
            try:
                directory = self._cut_dir(work_id, part_id, None) / "exports"
                directory.mkdir(exist_ok=True)
            except st.CreatorError:
                directory = self.store.work_dir(work_id)
        else:
            directory = self.store.work_dir(work_id)
        if sys.platform == "win32":
            os.startfile(str(directory))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(directory)])
        return {"opened": str(directory)}


def _as_reply(change: dict) -> dict:
    """A stored plan change in the shape the validator reads (the same shape the assistant returns)."""
    return change if isinstance(change, dict) else {}


def _title_from(text: str) -> str:
    heading = _heading_title(text)
    if heading:
        return heading
    first = re.sub(r"\s+", " ", text.strip().split("\n")[0])[:60].strip(" .,:;!?\"'")
    return first or "Untitled"


def _heading_title(text: str) -> str:
    first = text.strip().split("\n")[0].strip()
    match = tx._HEADING.match(first) if len(first) <= 120 else None
    if not match:
        return ""
    title = (match.group("a") or match.group("b") or "").strip()
    return tx.spoken_text(title, "heading")[:120]


def build(studio_assistant: Any, assist_module: Any, voicebox_url: str, root: Path | None = None) -> Creator:
    """Wire a Creator for the companion."""
    from .llm import Assistant
    from .voicebox import Voicebox

    store = st.CreatorStore(root)
    assistant = Assistant(studio_assistant, assist_module, store.root / "assistant.json")
    return Creator(store, assistant, Voicebox(voicebox_url))


def _truthy(value: Any) -> bool:
    return value is True or str(value).lower() in {"1", "true", "yes", "on"}
