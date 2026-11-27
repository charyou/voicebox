"""The Creator's operations: what the companion routes, the UI and agents call.

One object, plain dict in and out. Quick edits answer directly; everything that calls the assistant or renders
audio starts a job and returns it (``{"job": {...}}``), so the same call works for a person watching a progress
bar and for an agent polling ``job(id)``.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import director
from . import document as doc
from . import exports as ex
from . import mix as mx
from . import music as mu
from . import store as st
from . import text as tx
from . import words as wd
from .production import Flows, Job, Jobs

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


class Creator:
    def __init__(self, store: st.CreatorStore, assistant, voicebox) -> None:
        self.store = store
        self.assistant = assistant
        self.vb = voicebox
        self.jobs = Jobs(store)
        self.flows = Flows(store, assistant, voicebox, self.jobs)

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
                            minutes=float(payload.get("minutes") or 3), note=str(payload.get("note") or ""), kind=kind)
        return {"work_id": work["id"], "part_id": part["id"], **job}

    def pipeline(self, work_id: str, part_id: str, *, write: bool = False, premise: str = "", auto: bool = False, minutes: float = 3.0,
                 note: str = "", kind: str = "", interpret: bool = True) -> dict:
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

    def update_work(self, work_id: str, patch: dict) -> dict:
        def change(work: dict) -> None:
            if isinstance(patch.get("title"), str) and patch["title"].strip():
                work["title"] = patch["title"].strip()[:160]
            if patch.get("kind") in st.WORK_KINDS:
                work["kind"] = patch["kind"]
            if isinstance(patch.get("language"), str) and re.fullmatch(r"[a-z]{2}", patch["language"]):
                work["language"] = patch["language"]
            if isinstance(patch.get("bible"), dict):
                for key in ("premise", "style", "narration", "format", "notes"):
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
                if patch["settings"].get("render") in {"safe", "fast"}:
                    settings["render"] = patch["settings"]["render"]
                if "pace" in patch["settings"]:
                    settings["pace"] = min(1.6, max(0.6, float(patch["settings"]["pace"] or 1.0)))

        self.store.update_work(work_id, change)
        return self.work(work_id)

    def delete_work(self, work_id: str) -> dict:
        self.store.delete_work(work_id)
        return {"deleted": work_id}

    # ── characters ───────────────────────────────────────────────────────
    def update_character(self, work_id: str, character_id: str, patch: dict) -> dict:
        voices = {v["id"]: v for v in self.flows.voices()} if "voice" in patch else {}

        def change(work: dict) -> None:
            target = st.character(work, character_id)
            if target is None:
                raise st.CreatorError("This character does not exist.", 404)
            for key, limit in (("name", 80), ("description", 600), ("delivery", 300), ("voice_brief", 1200), ("age", 30)):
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

    def keep_voice_candidate(self, work_id: str, character_id: str, generation_id: str) -> dict:
        self.flows.keep_candidate(work_id, character_id, generation_id)
        return self.work(work_id)

    # ── parts ────────────────────────────────────────────────────────────
    def part(self, work_id: str, part_id: str) -> dict:
        work = self.store.work(work_id)
        view = doc.view(work, self.store.part(work_id, part_id))
        if view.get("score"):
            sheet = None
            if view.get("cuts"):
                try:
                    sheet = ex.load_cut(self.store.cut_dir(work_id, part_id, view["cuts"][-1]["id"]))
                except (OSError, ValueError):
                    sheet = None
            # sections with their length, themes with the sections they serve and how long their music has to run
            score = mu.normalise_score(view["score"], view, {t["id"]: t for t in work.get("music", [])})
            view["score"] = mu.annotate(score, view, sheet)
        return {"part": view, "jobs": [j for j in self.jobs.active(work_id) if j.get("part_id") in (None, part_id)]}

    def add_part(self, work_id: str, payload: dict) -> dict:
        return self.create({**payload, "work_id": work_id})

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

    def delete_part(self, work_id: str, part_id: str) -> dict:
        self.store.delete_part(work_id, part_id)
        return self.work(work_id)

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

    def split_segment(self, work_id: str, part_id: str, segment_id: str, payload: dict) -> dict:
        offsets = [int(o) for o in (payload.get("offsets") or [payload.get("offset")]) if o is not None]
        self.store.update_part(work_id, part_id, lambda part: doc.split_segment(part, segment_id, offsets) and None)
        return self.part(work_id, part_id)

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
                                                director.revise_prompt(current_work, current_part, note, [segment_id], "selection"), ("changes",))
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
        self.store.update_work(work_id, lambda w: w.update({"music": [t for t in w.get("music", []) if t["id"] != track_id]}))
        self.store.music_path(work_id, track).unlink(missing_ok=True)
        return self.work(work_id)

    def music_path(self, work_id: str, track_id: str) -> Path:
        track = next((t for t in self.store.work(work_id).get("music", []) if t["id"] == st.check_id(track_id, "track")), None)
        if track is None or not self.store.music_path(work_id, track).is_file():
            raise st.CreatorError("This track does not exist.", 404)
        return self.store.music_path(work_id, track)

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
        note = str(payload.get("note") or "")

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

        return {"job": self.jobs.start("music", "Music idea", flow, work_id=work_id, part_id=part_id)}

    # ── revise in natural language ───────────────────────────────────────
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
            reply = self.assistant.json("revise", director.REVISE_INSTRUCTIONS, director.revise_prompt(work, part, note, selected, scope), ("changes",))
            plan = director.normalise_revision(reply, work, part)
            plan["note"] = note
            if plan.get("scene"):
                first = st.segment(part, selected[0]) if selected else (part["segments"][0] if part["segments"] else None)
                plan["scene_id"] = (first or {}).get("scene")
            job.result(plan=plan)
            if plan["question"] and not plan["changes"]:
                job.log(plan["question"])
                return
            job.log(plan["understanding"] or f"{len(plan['changes'])} change{'s' if len(plan['changes']) != 1 else ''} proposed.")
            if auto_apply:
                touched = self._apply(work_id, part_id, plan)
                job.result(applied=True, touched=touched)
                if touched:
                    self.flows.produce(job, work_id, part_id, segment_ids=touched, reason="revise")

        return {"job": self.jobs.start("revise", "Direct", flow, work_id=work_id, part_id=part_id)}

    def _apply(self, work_id: str, part_id: str, plan: dict) -> list[str]:
        touched: list[str] = []
        self.store.update_both(work_id, part_id, lambda work, part: touched.extend(doc.apply_plan(work, part, plan)) or None)
        self.store.log(work_id, "revision.applied", {"part": part_id, "note": plan.get("note", "")[:300], "segments": [c["id"] for c in plan.get("changes", [])][:30]})
        return touched

    def apply_revision(self, work_id: str, part_id: str, payload: dict) -> dict:
        """Apply a plan from ``revise`` (possibly edited or thinned out by the user) and produce what it changed."""
        work, part = self.store.work(work_id), self.store.part(work_id, part_id)
        raw = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
        plan = director.normalise_revision({**raw, "changes": [_as_reply(change) for change in raw.get("changes", [])]}, work, part)
        plan["note"], plan["scene_id"] = str(raw.get("note") or ""), raw.get("scene_id")
        touched = self._apply(work_id, part_id, plan)
        result: dict = {"touched": touched, **self.part(work_id, part_id)}
        if touched and payload.get("produce", True):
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
        path = (directory / "exports" / name).resolve()
        if path.parent != (directory / "exports").resolve() or not path.is_file():
            raise st.CreatorError("This file does not exist.", 404)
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
        return {"files": files, "all": ex.listing(directory), "cut": directory.name, "folder": str(directory / "exports")}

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

        return {"job": self.jobs.start("video", f"Video ({fmt})", flow, work_id=work_id, part_id=part_id)}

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
