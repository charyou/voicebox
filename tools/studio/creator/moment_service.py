"""Moments and shorts as operations of the Creator (ADR-0019): mark a moment while listening, let the director find
moments and propose shorts, make a short from moments - standalone or a montage across chapters -, shape it, hear
it, export it as audio, subtitles and video.

A mixin of ``service.Creator``: the same object the routes, the UI and agents call. Finding moments with the
assistant and drawing a video are jobs; everything else answers directly. A short renders in about a second, so an
edit renders it again at once (the same recordings, never a voice). Shorts keep their own undo; they are not part of
the work's history, and nothing about them changes a chapter.
"""

from __future__ import annotations

import concurrent.futures
import json
import shutil
import threading
from pathlib import Path
from typing import Any, ClassVar

from . import director
from . import exports as ex
from . import mix as mx
from . import moments as mo
from . import music as mu
from . import store as st
from . import words as wd
from .production import Job

FIND_PARALLEL = 3
MAX_STEPS = 60
LISTEN_CACHE = 40  # moment previews kept on disk (a few MB each)


class MomentOps:
    """Moments and shorts; ``self`` is the Creator (store, jobs, assistant, vb)."""

    _short_locks: ClassVar[dict[str, threading.Lock]] = {}
    _short_locks_guard: ClassVar[threading.Lock] = threading.Lock()

    def _short_lock(self, work_id: str, short_id: str) -> threading.Lock:
        key = f"{work_id}/{short_id}"
        with self._short_locks_guard:
            return self._short_locks.setdefault(key, threading.Lock())

    def _parts_of(self, work: dict, ids) -> dict[str, dict]:
        known = {entry["id"] for entry in work.get("parts", [])}
        out = {}
        for part_id in dict.fromkeys(ids):
            if part_id in known:
                try:
                    out[part_id] = self.store.part(work["id"], part_id)
                except st.CreatorError:
                    continue
        return out

    def _tracks(self, work: dict) -> dict[str, dict]:
        return {t["id"]: t for t in work.get("music") or [] if self.store.music_path(work["id"], t).is_file()}

    # ── the view ─────────────────────────────────────────────────────────
    def moments_view(self, work_id: str, part_id: str | None = None) -> dict:
        """Every moment of the work (the author's, and the director's proposals), the director's ideas for shorts, the
        shorts, the work's short style, and which chapters can be heard (have a mix)."""
        work = self.store.work(work_id)
        data = mo.load(self.store, work_id)
        shorts = mo.list_shorts(self.store, work_id)
        wanted = [m.get("part") for m in data["moments"]] + [c.get("part") for s in shorts for c in s.get("clips") or []]
        parts = self._parts_of(work, [*([part_id] if part_id else []), *wanted])
        moments = [mo.describe(self.store, work, parts, m) for m in data["moments"] if m.get("status") != "dismissed"]
        by_id = {m["id"]: m for m in moments}
        ideas = []
        for idea in data["ideas"]:
            if idea.get("status") == "dismissed":
                continue
            clips = [{**clip, "title": (by_id.get(clip["moment"]) or {}).get("title"), "part_title": (by_id.get(clip["moment"]) or {}).get("part_title"),
                      "seconds": clip.get("seconds") or (by_id.get(clip["moment"]) or {}).get("seconds"),
                      "level": ((by_id.get(clip["moment"]) or {}).get("evidence") or {}).get("level"), "partial": bool(clip.get("from")),
                      "missing": clip["moment"] not in by_id} for clip in idea.get("clips") or []]
            ideas.append({**idea, "clips": clips, "seconds": round(sum(c["seconds"] or 0 for c in clips) + 0.9 * max(0, len(clips) - 1), 1),
                          "playable": all(c["level"] in {"heard", "mixed"} for c in clips)})
        return {
            "moments": moments, "ideas": ideas, "runs": data["runs"][-6:], "style": data["style"],
            "dismissed": sum(1 for m in data["moments"] if m.get("status") == "dismissed"),
            "dismissed_list": [{"id": m["id"], "title": m.get("title"), "part": m.get("part"), "by": m.get("by")}
                               for m in data["moments"] if m.get("status") == "dismissed"][-40:],
            "shorts": [self._short_brief(work, s, parts) for s in shorts],
            "parts": [{"id": entry["id"], "title": entry.get("title"), "mixed": bool(entry.get("duration")) or bool(self._has_mix(work_id, entry["id"])),
                       "status": entry.get("status")} for entry in work.get("parts", [])],
            "tracks": [{"id": t["id"], "title": t.get("title"), "duration_s": t.get("duration_s")} for t in self._tracks(work).values()],
            "jobs": [j for j in self.jobs.active(work_id) if j.get("kind") in {"moments", "short-video"}],
        }

    def _has_mix(self, work_id: str, part_id: str) -> bool:
        try:
            return bool(self.store.part(work_id, part_id).get("cuts"))
        except st.CreatorError:
            return False

    def _short_brief(self, work: dict, short: dict, parts: dict[str, dict]) -> dict:
        render = (short.get("renders") or [None])[-1]
        directory = mo.short_dir(self.store, work["id"], short["id"]) / "cuts" / render["id"] if render else None
        states = [self._clip_state(work, parts, clip) for clip in short.get("clips") or []]
        changed = sum(1 for state in states if state["state"] == "changed" and not state.get("kept"))
        return {"id": short["id"], "title": short.get("title"), "hook": short.get("hook"), "format": short.get("format"), "clips": len(short.get("clips") or []),
                "parts": list(dict.fromkeys((parts.get(c["part"]) or {}).get("title") or c["part"] for c in short.get("clips") or [])),
                "duration": render.get("duration") if render else None, "render": render["id"] if render else None,
                "exports": len(ex.listing(directory)) if directory and directory.is_dir() else 0, "changed": changed,
                "updated_at": short.get("updated_at"), "created_at": short.get("created_at"), "by": short.get("by")}

    def _clip_state(self, work: dict, parts: dict[str, dict], clip: dict) -> dict:
        source = mo.read_source(self.store, work["id"], clip.get("source"))
        state = mo.source_state(self.store, work, parts.get(clip["part"]), clip, source)
        if state["state"] == "changed" and clip.get("acknowledged") and clip["acknowledged"] == state.get("cut"):
            state["kept"] = True  # the author heard about it and kept the recording the short was made with
        return state

    # ── moments ──────────────────────────────────────────────────────────
    def _range_of(self, work: dict, part: dict, payload: dict) -> tuple[str, str, list[str]]:
        """``from``/``to``/``skip`` from a payload: a range, or the passages someone selected (passages between them
        that were not selected are left out)."""
        index = mo.segment_index(part)
        if payload.get("segments"):
            chosen = [s for s in payload["segments"] if s in index]
            if not chosen:
                raise st.CreatorError("These passages are not in the chapter.", 400)
            chosen.sort(key=index.get)
            between = mo.span(part, chosen[0], chosen[-1])
            skip = [seg["id"] for seg in between if seg["id"] not in set(chosen) and mo.is_heard(seg, work)]
            return chosen[0], chosen[-1], skip
        first, last = payload.get("from"), payload.get("to") or payload.get("from")
        if first not in index or last not in index:
            raise st.CreatorError("These passages are not in the chapter.", 400)
        if index[last] < index[first]:
            first, last = last, first
        between = {seg["id"] for seg in mo.span(part, first, last)}
        return first, last, [s for s in payload.get("skip") or [] if s in between and s not in {first, last}]

    @staticmethod
    def _title_for(work: dict, part: dict, first: str, last: str, skip: list[str]) -> str:
        segments = [s for s in mo.span(part, first, last) if s["id"] not in set(skip) and mo.is_heard(s, work)]
        line = next((s for s in segments if s.get("role") == "speech"), segments[0] if segments else None)
        if line is None:
            return "Moment"
        words = (line.get("text") or "").strip().strip("«»\"'„“”‚‘’ ").split()
        return " ".join(words[:6]).rstrip(",;:–—-") + ("…" if len(words) > 6 else "")

    def add_moment(self, work_id: str, payload: dict) -> dict:
        """Keep a moment: passages of one chapter (``segments``, or ``from``/``to``/``skip``). ``extend``: a moment marked
        a moment ago grows to take these passages in (marking while listening: M, M, M). ``heard_in``: the mix and the
        time it was heard at (provenance only)."""
        work = self.store.work(work_id)
        part_id = str(payload.get("part") or "")
        part = self.store.part(work_id, part_id)
        first, last, skip = self._range_of(work, part, payload)
        index = mo.segment_index(part)

        def edit(data: dict) -> dict:
            target = next((m for m in data["moments"] if m["id"] == payload.get("extend") and m.get("part") == part_id), None) if payload.get("extend") else None
            if target is not None:
                lo = min(index.get(target["from"], index[first]), index[first])
                hi = max(index.get(target["to"], index[last]), index[last])
                ids = [s["id"] for s in part["segments"]]
                target.update({"from": ids[lo], "to": ids[hi], "skip": sorted(set(target.get("skip") or []) | set(skip)), "updated_at": st.now()})
                return target
            moment = {"id": mo.new_id(data, "moment"), "part": part_id, "from": first, "to": last, "skip": skip,
                      "title": str(payload.get("title") or "").strip()[:80] or self._title_for(work, part, first, last, skip),
                      "note": str(payload.get("note") or "").strip()[:400], "kind": payload.get("kind") if payload.get("kind") in mo.KINDS else "",
                      "by": "author", "status": "saved", "created_at": st.now(), "updated_at": st.now()}
            if isinstance(payload.get("heard_in"), dict):
                moment["heard_in"] = {k: payload["heard_in"].get(k) for k in ("cut", "at") if payload["heard_in"].get(k) is not None}
            data["moments"].append(moment)
            return moment

        moment = mo.change(self.store, work_id, edit)
        self.store.log(work_id, "moment.saved", {"moment": moment["id"], "part": part_id, "from": moment["from"], "to": moment["to"]})
        return {"moment": mo.describe(self.store, work, {part_id: part}, moment), "marks": self._marks(work_id, part_id)}

    def _marks(self, work_id: str, part_id: str) -> list[dict]:
        """The kept moments of one chapter, for the script (which passages belong to which moment)."""
        part = self.store.part(work_id, part_id)
        out = []
        for moment in mo.load(self.store, work_id)["moments"]:
            if moment.get("part") != part_id or moment.get("status") != "saved":
                continue
            ids = [s["id"] for s in mo.span(part, moment["from"], moment["to"]) if s["id"] not in set(moment.get("skip") or [])]
            out.append({"id": moment["id"], "title": moment.get("title"), "from": moment["from"], "to": moment["to"], "segments": ids,
                        "by": moment.get("by")})
        return out

    def moment_marks(self, work_id: str, part_id: str) -> dict:
        return {"marks": self._marks(work_id, part_id)}

    def update_moment(self, work_id: str, moment_id: str, patch: dict) -> dict:
        """Rename, note, change the passages (``from``/``to``/``skip``, or ``grow``: ``{"side": "before"|"after", "by": 1|-1}``),
        keep a proposal (``status: saved``) or dismiss it (``status: dismissed``: the director will not propose it again)."""
        work = self.store.work(work_id)
        data = mo.load(self.store, work_id)
        current = next((m for m in data["moments"] if m["id"] == moment_id), None)
        if current is None:
            raise st.CreatorError("This moment does not exist.", 404, "not_found")
        part = self.store.part(work_id, current["part"])
        update: dict[str, Any] = {}
        if isinstance(patch.get("grow"), dict):
            update.update(self._grown(work, part, current, patch["grow"]))
        if any(k in patch for k in ("from", "to", "skip", "segments")):
            first, last, skip = self._range_of(work, part, {"from": patch.get("from", current["from"]), "to": patch.get("to", current["to"]),
                                                            "skip": patch.get("skip", current.get("skip")), "segments": patch.get("segments")})
            update.update({"from": first, "to": last, "skip": skip})
        for key, limit in (("title", 80), ("note", 400)):
            if key in patch:
                update[key] = str(patch[key] or "").strip()[:limit]
        if patch.get("kind") in (*mo.KINDS, ""):
            update["kind"] = patch["kind"]
        if patch.get("status") in {"saved", "dismissed", "proposed"}:
            update["status"] = patch["status"]
            if patch["status"] == "saved" and current.get("status") == "proposed":
                update["kept_at"] = st.now()

        def edit(target: dict) -> dict:
            moment = next(m for m in target["moments"] if m["id"] == moment_id)
            moment.update(update, updated_at=st.now())
            return moment

        moment = mo.change(self.store, work_id, edit)
        if "status" in update:
            self.store.log(work_id, f"moment.{update['status']}", {"moment": moment_id, "by": current.get("by")})
        return {"moment": mo.describe(self.store, work, {part["id"]: part}, moment)}

    @staticmethod
    def _grown(work: dict, part: dict, current: dict, grow: dict) -> dict:
        """One heard passage more (``by: 1``) or less (``by: -1``) at one end."""
        heard = [s["id"] for s in part["segments"] if mo.is_heard(s, work)]
        index = {s: k for k, s in enumerate(heard)}
        first, last = current["from"], current["to"]
        lo = index.get(first, next((index[s["id"]] for s in mo.span(part, first, last) if s["id"] in index), 0))
        hi = index.get(last, lo)
        by = 1 if int(grow.get("by") or 1) > 0 else -1
        if grow.get("side") == "before":
            lo = max(0, min(hi, lo - by))
        else:
            hi = min(len(heard) - 1, max(lo, hi + by))
        return {"from": heard[lo], "to": heard[hi]}

    def delete_moment(self, work_id: str, moment_id: str) -> dict:
        def edit(data: dict) -> None:
            before = len(data["moments"])
            data["moments"] = [m for m in data["moments"] if m["id"] != moment_id]
            if len(data["moments"]) == before:
                raise st.CreatorError("This moment does not exist.", 404, "not_found")

        mo.change(self.store, work_id, edit)
        self.store.log(work_id, "moment.deleted", {"moment": moment_id})
        return {"deleted": moment_id}

    def moment_audio(self, work_id: str, moment_id: str) -> Path:
        """A moment as it sounds on its own: its passages from the newest mix that has them, with the place around
        them and soft edges - the voice of a neighbouring line never leaks in. Kept as a small file for replays."""
        work = self.store.work(work_id)
        moment = next((m for m in mo.load(self.store, work_id)["moments"] if m["id"] == moment_id), None)
        if moment is None:
            raise st.CreatorError("This moment does not exist.", 404, "not_found")
        part = self.store.part(work_id, moment["part"])
        ids = mo.heard_ids(work, part, moment["from"], moment["to"], moment.get("skip"))
        mixed = mo.mix_for(self.store, work_id, part, ids)
        if mixed is None:
            raise st.CreatorError("This moment is not in a mix yet: produce the chapter to hear it.", 409, "unmixed")
        source = mo.from_mix(part, mixed[0], mixed[1], ids)
        key = st.fingerprint(moment["from"], moment["to"], moment.get("skip"), source["id"])
        folder = self.store.work_dir(work_id) / "shorts" / "listen"
        file = folder / f"{moment_id}-{key}.wav"
        if file.is_file():
            return file
        files, offset = mo.source_files(self.store, work_id, source)
        clip = {**mo.new_clip(moment, 1), "source": source["id"], "transition": None}
        result = mo.render({"clips": [clip], "bed": {}}, {source["id"]: source}, {source["id"]: mo.Layers(files, source, offset)},
                           words_of=self._words_of(work_id))
        st.atomic_write_bytes(file, mu.wav_bytes(result["master"], mo.MASTER_RATE))
        cached = sorted(folder.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in cached[LISTEN_CACHE:]:
            old.unlink(missing_ok=True)
        return file

    # ── the director: finding moments, proposing shorts ──────────────────
    def find_moments(self, work_id: str, payload: dict) -> dict:
        """Let the director look for moments (a job): in the given chapters (``parts``), or in every chapter that has a
        mix. ``request``: what the author wants ("the three funniest moments", "a mysterious teaser for Scrooge");
        ``length``: ``{min, max}`` seconds or nothing (the director recommends). Without the assistant the production's
        own facts point at stretches (exchanges, strong deliveries, takes kept by ear) and say that they are facts."""
        work = self.store.work(work_id)
        order = [entry["id"] for entry in work.get("parts", [])]
        wanted = [p for p in payload.get("parts") or [] if p in order] or [p for p in order if self._has_mix(work_id, p)]
        if not wanted:
            raise st.CreatorError("No chapter has a mix yet. Produce one, then look for its moments.", 409, "unmixed")
        request = str(payload.get("request") or "").strip()[:600]
        length = payload.get("length") if isinstance(payload.get("length"), dict) else None
        if length:
            length = {"min": max(5, int(length.get("min") or 15)), "max": max(5, int(length.get("max") or 60))}
        ready = bool(self.assistant.status().get("ready"))
        title = "Finding moments" if ready else "Finding moments (production facts)"
        return {"job": self.jobs.start("moments", title, lambda job: self._find_flow(job, work_id, wanted, request, length, ready), work_id=work_id)}

    def _newest_mix(self, work_id: str, part: dict) -> tuple[str, dict] | None:
        """The chapter as it is heard now: its newest full mix, else its newest preview."""
        records = list(reversed(part.get("cuts") or []))
        for record in sorted(records, key=lambda r: bool(r.get("preview"))):
            cue_sheet = mo.sheet(self.store.cut_dir(work_id, part["id"], record["id"]))
            if cue_sheet:
                return record["id"], cue_sheet
        return None

    def _find_flow(self, job: Job, work_id: str, part_ids: list[str], request: str, length: dict | None, ready: bool) -> None:
        work = self.store.work(work_id)
        existing = mo.load(self.store, work_id)["moments"]
        tracks = list(self._tracks(work).values())
        found: list[dict] = []
        problems: list[str] = []
        job.progress("moments", f"Listening through {len(part_ids)} chapter{'s' if len(part_ids) != 1 else ''}", 0, len(part_ids) + 1)

        def one(part_id: str) -> tuple[str, list[dict], list[str], str]:
            part = self.store.part(work_id, part_id)
            mixed = self._newest_mix(work_id, part)
            if not ready:
                if mixed is None:
                    return part_id, [], [], ""
                return part_id, mo.fact_candidates(work, part, mixed, existing=existing), [], ""
            prompt, ids = mo.scout_prompt(director.work_context(work, part), work, part, mixed, request=request, length=length, saved=existing,
                                          of=len(part_ids))
            if not ids:
                return part_id, [], ["nothing heard in this chapter"], ""
            reply = self.assistant.json("moments", mo.SCOUT_INSTRUCTIONS, prompt, ("moments",))
            moments, trouble = mo.read_moments(reply, work, part, ids, mixed, existing=existing)
            return part_id, moments, trouble, str(reply.get("notes") or "")[:400]

        notes = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=FIND_PARALLEL) as pool:
            for done, (part_id, moments, trouble, note) in enumerate(pool.map(one, part_ids), start=1):
                job.check()
                found.extend(moments)
                problems.extend(f"{part_id}: {p}" for p in trouble)
                if note:
                    notes[part_id] = note
                job.progress(done=done, message=f"{len(found)} moment{'s' if len(found) != 1 else ''} so far")
        job.check()
        found = self._one_per_text(work, found, existing, problems)
        titles = {entry["id"]: entry.get("title") for entry in work.get("parts", [])}
        parts = self._parts_of(work, {m["part"] for m in found} | {m["part"] for m in existing if m.get("status") == "saved"} | set(part_ids))

        def store_run(data: dict) -> tuple[dict, list[dict]]:
            run = {"id": mo.new_id(data, "run"), "at": st.now(), "request": request, "length": length, "parts": part_ids,
                   "by": "director" if ready else "facts", "notes": notes, "problems": problems[:20]}
            # earlier proposals stay until the author keeps or dismisses them: a second question never loses the first answer
            made = []
            for moment in found:
                moment = {**moment, "id": mo.new_id(data, "moment"), "run": run["id"], "request": request, "created_at": st.now(), "updated_at": st.now()}
                data["moments"].append(moment)
                made.append(moment)
            data["runs"] = [*data["runs"], run][-20:]
            return run, made

        run, made = mo.change(self.store, work_id, store_run)
        job.progress(done=len(part_ids), message="Thinking about shorts")
        candidates = [mo.describe(self.store, work, parts, m) for m in made]
        # what a short can be made of: the moments the author kept anywhere in the work, the proposals of these
        # chapters nobody decided on yet, and what was found now
        made_ids = {m["id"] for m in made}
        kept = [mo.describe(self.store, work, parts, m) for m in mo.load(self.store, work_id)["moments"]
                if m["id"] not in made_ids and m.get("part") in parts
                and (m.get("status") == "saved" or (m.get("status") == "proposed" and m.get("part") in part_ids))]
        # the strongest first: what the author kept, then by the strength the scouting gave each (an idea step that sees
        # an introduction before a brilliant beat tends to build the introduction)
        pool_of = sorted([c for c in [*kept, *candidates] if c.get("anchor") == "ok" and (c.get("evidence") or {}).get("level") != "text"],
                         key=lambda c: (c.get("status") != "saved" or c.get("by") != "author", -(c.get("strength") or 3)))[:mo.MAX_CANDIDATES]
        for item in pool_of:
            item["part_title"] = item.get("part_title") or titles.get(item["part"])
        ideas: list[dict] = []
        if ready and pool_of:
            job.check()
            try:
                reply = self.assistant.json("moments", mo.IDEAS_INSTRUCTIONS,
                                            mo.ideas_prompt(director.work_context(work, None), pool_of, request=request, length=length, tracks=tracks), ("ideas",))
                ideas, trouble = mo.read_ideas(reply, pool_of, tracks, length=length)
                problems.extend(trouble)
            except Exception as error:  # noqa: BLE001 - the moments stand; only the ideas are missing, and the log says why
                job.log(f"No ideas for shorts this time: {error}")
        elif pool_of:
            best = sorted(candidates or pool_of, key=lambda m: -(m.get("seconds") or 0) if m.get("by") == "author" else 0)[:2]
            ideas = [{"title": m.get("title") or "Moment", "kind": "standalone", "idea": "This moment as it is.", "why": m.get("why") or "",
                      "clips": [{"moment": m["id"], "transition": "pause"}], "music": "none", "length_s": m.get("seconds"),
                      "hook": "", "caption": "", "end_card": "", "by": "facts", "status": "proposed"} for m in best]

        def store_ideas(data: dict) -> list[dict]:
            out = []
            known = {tuple(c["moment"] for c in i.get("clips") or []) for i in data["ideas"] if i.get("status") != "dismissed"}
            for idea in ideas:
                if tuple(c["moment"] for c in idea["clips"]) in known:
                    continue  # the same short again
                known.add(tuple(c["moment"] for c in idea["clips"]))
                idea = {**idea, "id": mo.new_id(data, "idea"), "run": run["id"], "request": request, "created_at": st.now()}
                data["ideas"].append(idea)
                out.append(idea)
            for entry in data["runs"]:
                if entry["id"] == run["id"]:
                    entry.update(ideas=len(out), moments=len(made), problems=problems[:20])
            return out

        stored = mo.change(self.store, work_id, store_ideas)
        self.store.log(work_id, "moments.found", {"run": run["id"], "parts": part_ids, "moments": len(made), "ideas": len(stored), "by": run["by"]},
                       by="assistant" if ready else "system")
        job.progress(done=len(part_ids) + 1)
        if not ready:
            job.log("The assistant is not connected: these stretches were found by production facts (exchanges, strong deliveries, "
                    "takes you kept by ear), not by understanding the story.")
        job.log(f"{len(made)} moment{'s' if len(made) != 1 else ''} and {len(stored)} idea{'s' if len(stored) != 1 else ''} for shorts"
                + (f" ({len(problems)} proposal{'s' if len(problems) != 1 else ''} set aside: {problems[0]})" if problems else "") + ".")
        job.result(run=run["id"], moments=[m["id"] for m in made], ideas=[i["id"] for i in stored])

    def _one_per_text(self, work: dict, found: list[dict], existing: list[dict], problems: list[str]) -> list[dict]:
        """One moment per text: parts that are versions of one text propose the same lines twice."""
        parts = self._parts_of(work, {m["part"] for m in [*found, *existing]})
        seen = {mo.text_key(parts[m["part"]], m) for m in existing if m.get("part") in parts and mo.span(parts[m["part"]], m["from"], m["to"])}
        out = []
        for moment in found:
            key = mo.text_key(parts[moment["part"]], moment)
            if key and key in seen:
                problems.append(f"{moment['part']}: “{moment.get('title')}” says what another moment says (a version of the same text)")
                continue
            seen.add(key)
            out.append(moment)
        return out

    def update_idea(self, work_id: str, idea_id: str, patch: dict) -> dict:
        def edit(data: dict) -> dict:
            idea = next((i for i in data["ideas"] if i["id"] == idea_id), None)
            if idea is None:
                raise st.CreatorError("This idea does not exist.", 404, "not_found")
            if patch.get("status") in {"dismissed", "proposed"}:
                idea["status"] = patch["status"]
            return idea

        return {"idea": mo.change(self.store, work_id, edit)}

    def update_style(self, work_id: str, patch: dict) -> dict:
        """The work's short style: what a new short starts with (``format``, ``track`` for a bed, ``level``,
        ``end_card``, ``target``: ``{min, max}`` seconds)."""
        work = self.store.work(work_id)
        tracks = self._tracks(work)

        def edit(data: dict) -> dict:
            style = data["style"]
            if patch.get("format") in mo.FORMATS:
                style["format"] = patch["format"]
            if "track" in patch:
                style["track"] = patch["track"] if patch["track"] in tracks else None
            if patch.get("level") in mo.BED_LEVELS:
                style["level"] = patch["level"]
            if "end_card" in patch:
                style["end_card"] = str(patch["end_card"] or "").strip()[:160]
            if isinstance(patch.get("target"), dict):
                low, high = int(patch["target"].get("min") or 30), int(patch["target"].get("max") or 60)
                style["target"], style["target_set"] = {"min": max(5, min(low, high)), "max": max(5, max(low, high))}, True
            elif "target" in patch and patch["target"] is None:
                style["target"], style["target_set"] = None, True  # the material decides
            return style

        return {"style": mo.change(self.store, work_id, edit)}

    # ── shorts ───────────────────────────────────────────────────────────
    def create_short(self, work_id: str, payload: dict) -> dict:
        """A new short from moments (``moments``: ids in the order heard), from passages (``clips``: ``[{part, from,
        to, skip?}]``), or from the director's idea (``idea``). It is rendered at once."""
        work = self.store.work(work_id)
        data = mo.load(self.store, work_id)
        by_id = {m["id"]: m for m in data["moments"]}
        idea = next((i for i in data["ideas"] if i["id"] == payload.get("idea")), None) if payload.get("idea") else None
        if payload.get("idea") and idea is None:
            raise st.CreatorError("This idea does not exist.", 404, "not_found")
        sources: list[dict] = []
        transitions: list[str | None] = []
        if idea:
            for clip in idea.get("clips") or []:
                if clip["moment"] in by_id:
                    moment = by_id[clip["moment"]]
                    if clip.get("from") and clip.get("to"):  # the director used part of the moment
                        part = self.store.part(work_id, moment["part"])
                        inside = {s["id"] for s in mo.span(part, clip["from"], clip["to"])}
                        moment = {**moment, "from": clip["from"], "to": clip["to"], "skip": [s for s in moment.get("skip") or [] if s in inside]}
                    sources.append(moment)
                    transitions.append(clip.get("transition"))
        for moment_id in payload.get("moments") or []:
            if moment_id not in by_id:
                raise st.CreatorError("A moment of this short does not exist.", 404, "not_found")
            sources.append(by_id[moment_id])
            transitions.append(None)
        for raw in payload.get("clips") or []:
            part = self.store.part(work_id, str(raw.get("part") or ""))
            first, last, skip = self._range_of(work, part, raw)
            sources.append({"part": part["id"], "from": first, "to": last, "skip": skip, "id": None, "title": self._title_for(work, part, first, last, skip)})
            transitions.append(None)
        if not sources:
            raise st.CreatorError("Choose at least one moment for the short.", 400)
        style = data["style"]
        tracks = self._tracks(work)
        track = None
        if idea and idea.get("music") in tracks:
            track = idea["music"]
        elif not idea and style.get("track") in tracks:
            track = style["track"]
        clips = []
        for k, (moment, transition) in enumerate(zip(sources, transitions, strict=True)):
            clip = mo.new_clip(moment, k + 1)
            if k and transition in mo.TRANSITIONS:
                clip["transition"] = {"kind": transition, "ms": mo.TRANSITION_MS[transition]}
                clip["transition_set"] = True  # the director chose it: it stays when clips move
            if track or (idea and idea.get("music") == "none"):
                clip["keep_music"] = False  # one music at a time: the bed, or none at all
            clips.append(clip)
        first = sources[0]
        length = (idea or {}).get("length_s")
        target = {"min": max(5, int(length * 0.75)), "max": int(length * 1.3) + 1} if length else (dict(style["target"]) if style.get("target") else None)
        title = str(payload.get("title") or "").strip() or (idea or {}).get("title") or first.get("title") or "Short"
        end_card = (idea or {}).get("end_card") or style.get("end_card") or work.get("title") or ""

        def reserve(target_data: dict) -> str:
            return mo.new_id(target_data, "short")

        short_id = mo.change(self.store, work_id, reserve)
        parts = self._parts_of(work, [c["part"] for c in clips])
        short = mo.normalise_short({
            "schema": mo.SCHEMA, "id": short_id, "title": title, "hook": (idea or {}).get("hook") or first.get("hook") or "",
            "caption": (idea or {}).get("caption") or "", "end_card": end_card, "format": style.get("format") or "short", "target": target,
            "clips": clips, "bed": {"track": track, "level": style.get("level") or "low", "intro_s": 1.2 if track else 0.0, "outro_s": 2.5 if track else 0.0},
            "by": "director" if idea else "author", "from_idea": idea["id"] if idea else None, "created_at": st.now(), "renders": [], "next_cut": 1,
        }, parts, work)
        mo.write_short(self.store, work_id, short)
        if idea:
            mo.change(self.store, work_id, lambda d: [i.update(status="built", short=short_id) for i in d["ideas"] if i["id"] == idea["id"]] and None)
        self.store.log(work_id, "short.created", {"short": short_id, "clips": len(clips), "from_idea": (idea or {}).get("id")})
        return self._render_and_view(work_id, short_id)

    def short_view(self, work_id: str, short_id: str) -> dict:
        """A short with everything its editor shows: each clip with its passages (and the ones around it), whether it
        still matches its chapter, the newest render (its clips and lines on the timeline, its files), its own undo."""
        work = self.store.work(work_id)
        short = mo.read_short(self.store, work_id, short_id)
        parts = self._parts_of(work, [c["part"] for c in short.get("clips") or []])
        names = {c["id"]: c.get("name") for c in work.get("characters", [])}
        render = (short.get("renders") or [None])[-1]
        sheet = None
        if render:
            directory = mo.short_dir(self.store, work_id, short_id) / "cuts" / render["id"]
            sheet = mo.sheet(directory)
        rows = {row["id"]: row for row in ((sheet or {}).get("short") or {}).get("clips") or []}
        clips = []
        for clip in short.get("clips") or []:
            part = parts.get(clip["part"])
            source = mo.read_source(self.store, work_id, clip.get("source"))
            passages, around = [], {"before": None, "after": None}
            if part is not None and mo.span(part, clip["from"], clip["to"]):
                skip = set(clip.get("skip") or [])
                for seg in mo.span(part, clip["from"], clip["to"]):
                    if not mo.is_heard(seg, work):
                        continue
                    passages.append({"id": seg["id"], "speaker": names.get(seg.get("speaker"), seg.get("speaker")) if seg.get("role") in {"speech", "thought"} else "Narrator",
                                     "speaker_id": seg.get("speaker"), "role": seg.get("role"), "text": seg.get("text") or "", "left_out": seg["id"] in skip})
                heard = [s for s in part["segments"] if mo.is_heard(s, work)]
                index = {s["id"]: k for k, s in enumerate(heard)}
                lo, hi = index.get(passages[0]["id"]) if passages else None, index.get(passages[-1]["id"]) if passages else None
                if lo is not None and lo > 0:
                    seg = heard[lo - 1]
                    around["before"] = {"id": seg["id"], "text": seg.get("text") or "", "speaker": names.get(seg.get("speaker"), "Narrator")}
                if hi is not None and hi + 1 < len(heard):
                    seg = heard[hi + 1]
                    around["after"] = {"id": seg["id"], "text": seg.get("text") or "", "speaker": names.get(seg.get("speaker"), "Narrator")}
            elif source:  # the chapter changed here: the clip plays the recording it was made with
                passages = [{"id": cue["segment"], "speaker": (source.get("speakers") or {}).get(cue.get("speaker"), {}).get("name", "Narrator"),
                             "speaker_id": cue.get("speaker"), "role": cue.get("role"), "text": cue.get("text") or "", "left_out": cue["segment"] in set(clip.get("skip") or [])}
                            for cue in source.get("cues") or [] if cue.get("inside")]
            clips.append({**clip, "part_title": (part or {}).get("title") or (source or {}).get("part_title"), "passages": passages, "around": around,
                          "state": self._clip_state(work, parts, clip), "recording": {"cut": source.get("cut"), "at": source.get("created_at"), "preview": source.get("preview")} if source else None,
                          "placed": rows.get(clip["id"])})
        steps = self._short_steps(work_id, short_id)
        sources = self._sources_of(work_id, short)
        current = bool(render) and render.get("signature") == mo.signature(short, sources, work)
        return {"short": {**{k: v for k, v in short.items() if k != "clips"}, "clips": clips},
                "render": ({**render, "current": current, "clips": list(rows.values()),
                            "cues": [{k: cue.get(k) for k in ("segment", "start", "end", "speaker", "text", "clip", "part", "passage")} for cue in (sheet or {}).get("cues") or []],
                            "envelope": (sheet or {}).get("envelope") or [], "credits": (sheet or {}).get("credits") or [], "bed": ((sheet or {}).get("short") or {}).get("bed"),
                            "estimated": ((sheet or {}).get("short") or {}).get("estimated"), "qa": ((sheet or {}).get("short") or {}).get("qa"),
                            "files": ex.listing(mo.short_dir(self.store, work_id, short_id) / "cuts" / render["id"])} if render else None),
                "renders": [{**r, "files": ex.listing(mo.short_dir(self.store, work_id, short_id) / "cuts" / r["id"])} for r in reversed(short.get("renders") or [])],
                # its own undo, apart from the work's history ("history" is the work's in every other answer)
                "steps": {"undo": (steps["undo"][-1]["label"] if steps["undo"] else None), "redo": (steps["redo"][-1]["label"] if steps["redo"] else None)},
                "speakers": {c["id"]: c.get("name") for c in work.get("characters", [])},
                "tracks": [{"id": t["id"], "title": t.get("title"), "duration_s": t.get("duration_s")} for t in self._tracks(work).values()],
                "jobs": [j for j in self.jobs.active(work_id) if j.get("kind") == "short-video" and j.get("short") == short_id]}

    def _sources_of(self, work_id: str, short: dict) -> dict[str, dict]:
        out = {}
        for clip in short.get("clips") or []:
            source = mo.read_source(self.store, work_id, clip.get("source"))
            if source:
                out[source["id"]] = source
        return out

    # undo of a short: its own small stack of editable states
    def _steps_path(self, work_id: str, short_id: str) -> Path:
        return mo.short_dir(self.store, work_id, short_id) / "steps.json"

    def _short_steps(self, work_id: str, short_id: str) -> dict:
        value = st.read_json(self._steps_path(work_id, short_id))
        return value if isinstance(value, dict) and "undo" in value else {"undo": [], "redo": []}

    def _push_step(self, work_id: str, short_id: str, before: dict, label: str) -> None:
        steps = self._short_steps(work_id, short_id)
        last = steps["undo"][-1] if steps["undo"] else None
        if last and last.get("label") == label and label.endswith("…") and st.now()[:16] == str(last.get("at"))[:16]:
            pass  # a burst of the same edit (typing a title): one step
        else:
            steps["undo"] = [*steps["undo"], {"label": label, "at": st.now(), "state": before}][-MAX_STEPS:]
        steps["redo"] = []
        st.atomic_write(self._steps_path(work_id, short_id), json.dumps(steps, ensure_ascii=False))

    def undo_short(self, work_id: str, short_id: str, direction: str = "undo") -> dict:
        with self._short_lock(work_id, short_id):
            work = self.store.work(work_id)
            short = mo.read_short(self.store, work_id, short_id)
            steps = self._short_steps(work_id, short_id)
            stack, other = ("undo", "redo") if direction == "undo" else ("redo", "undo")
            if not steps[stack]:
                raise st.CreatorError("Nothing to " + direction + ".", 409, f"nothing_to_{direction}")
            step = steps[stack].pop()
            steps[other].append({"label": step["label"], "at": st.now(), "state": mo.editable(short)})
            short.update(step["state"])
            parts = self._parts_of(work, [c["part"] for c in short.get("clips") or []])
            short = mo.normalise_short(short, parts, work)
            mo.write_short(self.store, work_id, short)
            st.atomic_write(self._steps_path(work_id, short_id), json.dumps(steps, ensure_ascii=False))
        view = self._render_and_view(work_id, short_id)
        view["step"] = step["label"]
        return view

    def update_short(self, work_id: str, short_id: str, patch: dict) -> dict:
        """Change a short and hear it again at once. Fields: ``title``, ``hook``, ``caption``, ``end_card``, ``format``,
        ``target``, ``bed`` (merged), ``clips`` (the whole list). Operations: ``clip`` + ``patch`` (one clip's fields:
        ``skip``, ``start_word``, ``end_word``, ``end_fade`` (seconds: fade out from the end word instead of stopping),
        ``keep_music``, ``keep_sound``, ``layers_db``, ``gain_db``, ``lead_s``, ``tail_s``, ``transition``), ``move`` ``{clip, to}``, ``remove`` (a clip id), ``add`` (``{moment}`` or ``{part,
        from, to}``, with ``at``), ``grow`` ``{clip, side: before|after, by: 1|-1}``. ``render: false`` only saves."""
        with self._short_lock(work_id, short_id):
            work = self.store.work(work_id)
            short = mo.read_short(self.store, work_id, short_id)
            before = mo.editable(short)
            label = self._apply_short_patch(work, short, patch)
            parts = self._parts_of(work, [c["part"] for c in short.get("clips") or []])
            short = mo.normalise_short(short, parts, work)
            if mo.editable(short) == before:
                return self.short_view(work_id, short_id)
            self._push_step(work_id, short_id, before, label)
            mo.write_short(self.store, work_id, short)
        if patch.get("render") is False:
            return self.short_view(work_id, short_id)
        return self._render_and_view(work_id, short_id)

    def _apply_short_patch(self, work: dict, short: dict, patch: dict) -> str:
        label = "Edit"
        for key, word in (("title", "Title…"), ("hook", "Headline…"), ("caption", "Post text…"), ("end_card", "End card…"), ("format", "Format"),
                          ("target", "Length")):
            if key in patch:
                short[key] = patch[key]
                label = word
        if isinstance(patch.get("bed"), dict):
            short["bed"] = {**(short.get("bed") or {}), **patch["bed"]}
            if patch["bed"].get("track"):
                for clip in short.get("clips") or []:
                    clip["keep_music"] = False  # a bed replaces the scenes' own music unless the author brings it back
            label = "Music"
        if isinstance(patch.get("clips"), list):
            short["clips"] = patch["clips"]
            label = "Clips"
        clips = short.get("clips") or []
        by_id = {c["id"]: c for c in clips}
        if patch.get("clip") in by_id and isinstance(patch.get("patch"), dict):
            allowed = {"skip", "start_word", "end_word", "end_fade", "keep_music", "keep_sound", "layers_db", "gain_db", "lead_s", "tail_s", "transition",
                       "from", "to"}
            change = {k: v for k, v in patch["patch"].items() if k in allowed}
            by_id[patch["clip"]].update(change)
            label = {"skip": "Passage left out or back", "start_word": "Start of a clip", "end_word": "End of a clip", "end_fade": "Fade at the end",
                     "transition": "Transition",
                     "keep_music": "The scene's music", "keep_sound": "The scene's sound", "layers_db": "Place level", "gain_db": "Clip level",
                     "lead_s": "Room before", "tail_s": "Room after"}.get(next(iter(change), ""), "Clip")
            if {"from", "to"} & set(change):
                by_id[patch["clip"]].update(start_word=0, end_word=None)
        if isinstance(patch.get("move"), dict) and patch["move"].get("clip") in by_id:
            clip = by_id[patch["move"]["clip"]]
            clips.remove(clip)
            clips.insert(max(0, min(len(clips), int(patch["move"].get("to") or 0))), clip)
            for item in clips:  # a new neighbour: the director's or default transition is decided again where none was chosen
                if not item.get("transition_set"):
                    item["transition"] = None
            label = "Order of the clips"
        if patch.get("remove") in by_id:
            clips.remove(by_id[patch["remove"]])
            label = "Clip removed"
        if isinstance(patch.get("add"), dict):
            data = mo.load(self.store, work["id"])
            moment = next((m for m in data["moments"] if m["id"] == patch["add"].get("moment")), None)
            if moment is None and patch["add"].get("part"):
                part = self.store.part(work["id"], patch["add"]["part"])
                first, last, skip = self._range_of(work, part, patch["add"])
                moment = {"id": None, "part": part["id"], "from": first, "to": last, "skip": skip}
            if moment is None:
                raise st.CreatorError("This moment does not exist.", 404, "not_found")
            number = 1 + max([int(c["id"][1:]) for c in clips if str(c.get("id", "")).startswith("k") and c["id"][1:].isdigit()] or [0])
            clip = mo.new_clip(moment, number)
            if (short.get("bed") or {}).get("track"):
                clip["keep_music"] = False
            at = patch["add"].get("at")
            clips.insert(len(clips) if at is None else max(0, min(len(clips), int(at))), clip)
            label = "Clip added"
        if isinstance(patch.get("grow"), dict) and patch["grow"].get("clip") in by_id:
            clip = by_id[patch["grow"]["clip"]]
            part = self.store.part(work["id"], clip["part"])
            clip.update(self._grown(work, part, clip, patch["grow"]))
            clip.update(start_word=0, end_word=None)
            label = "Passages of a clip"
        if patch.get("clip") in by_id and isinstance(patch.get("patch"), dict) and "transition" in patch["patch"]:
            by_id[patch["clip"]]["transition_set"] = True
        short["clips"] = clips
        return label

    def _ensure_sources(self, work: dict, short: dict, parts: dict[str, dict]) -> tuple[dict[str, dict], list[str]]:
        """Every clip's recording: kept as it is while it covers the clip; taken from the same mix when the clip grew;
        from the chapter's newest mix that has it otherwise. Returns the sources and what could not be played."""
        work_id = work["id"]
        sources, problems = {}, []
        for clip in short.get("clips") or []:
            part = parts.get(clip["part"])
            source = mo.read_source(self.store, work_id, clip.get("source"))
            ids = mo.clip_ids(work, part, clip) if part is not None and mo.span(part, clip["from"], clip["to"]) else []
            if source is not None and (not ids or mo.source_covers(source, ids)):
                sources[source["id"]] = source
                continue
            if not ids:
                problems.append(f"{clip['id']}: its passages are gone and it has no recording")
                continue
            made = None
            if source is not None:  # the clip grew: take the new passages from the same mix, if it is still there
                cue_sheet = mo.sheet(self.store.cut_dir(work_id, part["id"], source["cut"]))
                if cue_sheet and set(ids) <= {c["segment"] for c in cue_sheet.get("cues") or []}:
                    made = mo.excerpt(self.store, work_id, part, source["cut"], cue_sheet, ids)
            if made is None:
                mixed = mo.mix_for(self.store, work_id, part, ids)
                if mixed is None:
                    problems.append(f"{clip['id']}: “{(part or {}).get('title')}” has no mix with these passages yet")
                    continue
                made = mo.excerpt(self.store, work_id, part, mixed[0], mixed[1], ids)
            clip["source"] = made["id"]
            clip.pop("acknowledged", None)
            sources[made["id"]] = made
        return sources, problems

    def _words_of(self, work_id: str):
        """A cue's words in its own timeline: measured where the take is aligned (cache only), estimated otherwise."""
        def words(cue: dict) -> list[dict]:
            take = cue.get("take") or {}
            doc = wd.cached(self.store, work_id, take["id"], wd.cue_text(cue)) if take.get("id") else None
            return mo.cue_words(cue, doc)

        return words

    def _load_track(self, work_id: str):
        cache: dict[str, Any] = {}

        def load(track: dict):
            if track["id"] not in cache:
                cache[track["id"]] = mu.decode(self.store.music_path(work_id, track))
            return cache[track["id"]]

        return load

    def _render_and_view(self, work_id: str, short_id: str, *, force: bool = False) -> dict:
        problems: list[str] = []
        try:
            problems = self.render_short(work_id, short_id, force=force)["problems"]
        except st.CreatorError as error:
            problems = [str(error)]
        view = self.short_view(work_id, short_id)
        view["problems"] = problems
        return view

    def render_view(self, work_id: str, short_id: str, payload: dict | None = None) -> dict:
        """Render the short (when it changed, or ``force``) and return its view."""
        return self._render_and_view(work_id, short_id, force=bool((payload or {}).get("force")))

    def render_short(self, work_id: str, short_id: str, *, force: bool = False) -> dict:
        """Hear the short as it is now: a new render (an immutable cut of the short) unless the newest one already is
        this short. A render nothing was exported from is replaced by the next."""
        with self._short_lock(work_id, short_id):
            work = self.store.work(work_id)
            short = mo.read_short(self.store, work_id, short_id)
            parts = self._parts_of(work, [c["part"] for c in short.get("clips") or []])
            before = json.dumps(short.get("clips"), sort_keys=True)
            sources, problems = self._ensure_sources(work, short, parts)
            if json.dumps(short.get("clips"), sort_keys=True) != before:
                mo.write_short(self.store, work_id, short)
            wanted = mo.signature(short, sources, work)
            last = (short.get("renders") or [None])[-1]
            folder = mo.short_dir(self.store, work_id, short_id) / "cuts"
            if last and last.get("signature") == wanted and (folder / last["id"] / "master.wav").is_file() and not force:
                return {"render": last, "problems": problems, "made": False}
            readers = {}
            for source in sources.values():
                files, offset = mo.source_files(self.store, work_id, source)
                readers[source["id"]] = mo.Layers(files, source, offset)
            tracks = self._tracks(work)
            playable = {**short, "clips": [c for c in short.get("clips") or [] if c.get("source") in sources]}
            result = mo.render(playable, sources, readers, words_of=self._words_of(work_id), tracks=tracks, load_track=self._load_track(work_id))
            cut_id = f"c{int(short.get('next_cut') or 1):03d}"
            directory = folder / cut_id
            directory.mkdir(parents=True, exist_ok=True)
            st.atomic_write_bytes(directory / "voice.wav", mu.wav_bytes(result["voice"], mo.MASTER_RATE))
            st.atomic_write_bytes(directory / "master.wav", mu.wav_bytes(result["master"], mo.MASTER_RATE))
            speakers = {}
            for source in sources.values():
                speakers.update(source.get("speakers") or {})
            used = {cue.get("speaker") for cue in result["cues"]}
            credits = list(result["credits"])
            if result["bed"]:
                track = tracks.get(result["bed"]["track"]) or {}
                if track.get("credit"):
                    credits.append({"title": track.get("title"), "credit": track["credit"]})
            sheet = {
                "schema": "voicebox-creator-cut/1", "cut": cut_id,
                "work": {"id": work["id"], "title": work["title"], "kind": work.get("kind"), "language": work.get("language")},
                "part": {"id": short_id, "title": short.get("title") or "Short", "kind": "short"},
                "created_at": st.now(), "sample_rate": mo.MASTER_RATE, "duration": result["duration"], "audio": "master.wav", "channels": 2,
                "speech_rate": mo.MASTER_RATE, "timing": "natural",
                "music": [result["bed"]] if result["bed"] else [], "sound": [], "credits": credits,
                "stems": {"voice": "voice.wav"},
                "speakers": {key: value for key, value in speakers.items() if key in used},
                "scenes": [], "cues": [{"spoken": cue.get("text"), "source_span": None, "direction": {}, "gap_ms": 0, "gain_db": 0.0, "scene": None, **cue}
                                       for cue in result["cues"]],
                "envelope": mx.envelope(result["master"].mean(axis=1), mo.MASTER_RATE),
                "short": {"id": short_id, "hook": short.get("hook"), "end_card": short.get("end_card"), "caption": short.get("caption"),
                          "format": short.get("format"), "clips": result["clips"], "bed": result["bed"], "gain_db": result["gain_db"],
                          "estimated": result["estimated"], "sources": sorted(sources), "signature": wanted, "qa": result["qa"]},
            }
            st.atomic_write(directory / "cut.json", json.dumps(sheet, ensure_ascii=False, indent=1))
            record = {"id": cut_id, "at": sheet["created_at"], "duration": sheet["duration"], "signature": wanted, "clips": len(result["clips"]),
                      "qa": {k: result["qa"][k] for k in ("ok", "lufs", "true_peak_db", "problems")}}
            previous = last
            short["renders"] = [*(short.get("renders") or []), record]
            short["next_cut"] = int(short.get("next_cut") or 1) + 1
            if previous and (folder / previous["id"]).is_dir() and not _exported(folder / previous["id"]):
                retired = folder / f".replaced-{previous['id']}"
                try:
                    (folder / previous["id"]).rename(retired)
                    shutil.rmtree(retired, ignore_errors=True)
                    short["renders"] = [r for r in short["renders"] if r["id"] != previous["id"]]
                except OSError:
                    pass  # a player still has it open: it stays until the next render
            mo.write_short(self.store, work_id, short)
        return {"render": record, "problems": problems, "made": True}

    def refresh_short(self, work_id: str, short_id: str, payload: dict) -> dict:
        """Take the chapters' newest recordings for some clips (``clips``) or every clip that changed, and hear it."""
        with self._short_lock(work_id, short_id):
            work = self.store.work(work_id)
            short = mo.read_short(self.store, work_id, short_id)
            parts = self._parts_of(work, [c["part"] for c in short.get("clips") or []])
            wanted = set(payload.get("clips") or [])
            before = mo.editable(short)
            touched = 0
            for clip in short.get("clips") or []:
                state = self._clip_state(work, parts, clip)
                chosen = (clip["id"] in wanted) or (not wanted and state["state"] in {"changed", "same"})
                if chosen and state["state"] in {"changed", "same", "current"} and state.get("cut"):
                    clip["source"] = None
                    clip.pop("acknowledged", None)
                    touched += 1
            if touched:
                self._push_step(work_id, short_id, before, "Newer recordings")
                mo.write_short(self.store, work_id, short)
        view = self._render_and_view(work_id, short_id)
        view["refreshed"] = touched
        return view

    def keep_short_recordings(self, work_id: str, short_id: str, payload: dict) -> dict:
        """Keep the recordings a short was made with although the chapter changed (``clips`` or every changed clip):
        the short says so quietly instead of asking again."""
        with self._short_lock(work_id, short_id):
            work = self.store.work(work_id)
            short = mo.read_short(self.store, work_id, short_id)
            parts = self._parts_of(work, [c["part"] for c in short.get("clips") or []])
            wanted = set(payload.get("clips") or [])
            for clip in short.get("clips") or []:
                state = self._clip_state(work, parts, clip)
                if state["state"] == "changed" and (not wanted or clip["id"] in wanted):
                    clip["acknowledged"] = state.get("cut")
            mo.write_short(self.store, work_id, short)
        return self.short_view(work_id, short_id)

    def duplicate_short(self, work_id: str, short_id: str, payload: dict | None = None) -> dict:
        """Another version of a short to try something else: the same clips and recordings, a fresh undo."""
        short = mo.read_short(self.store, work_id, short_id)
        new_id = mo.change(self.store, work_id, lambda data: mo.new_id(data, "short"))
        copy = {**json.loads(json.dumps(short)), "id": new_id, "title": str((payload or {}).get("title") or f"{short.get('title') or 'Short'} (2)")[:120],
                "created_at": st.now(), "renders": [], "next_cut": 1, "copied_from": short_id, "by": "author"}
        mo.write_short(self.store, work_id, copy)
        self.store.log(work_id, "short.duplicated", {"short": new_id, "from": short_id})
        return self._render_and_view(work_id, new_id)

    def delete_short(self, work_id: str, short_id: str) -> dict:
        """Delete a short: its renders go unless something was exported from them (those stay, with the short's file);
        the recordings it kept go when no other short uses them."""
        short = mo.read_short(self.store, work_id, short_id)
        folder = mo.short_dir(self.store, work_id, short_id)
        exported = [d for d in (folder / "cuts").iterdir() if d.is_dir() and _exported(d)] if (folder / "cuts").is_dir() else []
        if exported:
            short["deleted_at"] = st.now()
            mo.write_short(self.store, work_id, short)
            for directory in (folder / "cuts").iterdir():
                if directory.is_dir() and directory not in exported:
                    shutil.rmtree(directory, ignore_errors=True)
        else:
            shutil.rmtree(folder, ignore_errors=True)
        used = {c.get("source") for s in mo.list_shorts(self.store, work_id) for c in s.get("clips") or []}
        freed = 0
        for clip in short.get("clips") or []:
            if clip.get("source") and clip["source"] not in used:
                path = mo.sources_dir(self.store, work_id) / clip["source"]
                if path.is_dir():
                    freed += st.tree_bytes(path)
                    shutil.rmtree(path, ignore_errors=True)
        mo.change(self.store, work_id, lambda data: [i.update(status="proposed", short=None) for i in data["ideas"] if i.get("short") == short_id] and None)
        self.store.log(work_id, "short.deleted", {"short": short_id, "kept_exports": len(exported)})
        return {"deleted": short_id, "kept_exports": len(exported), "freed_bytes": freed}

    def short_file(self, work_id: str, short_id: str, cut_id: str, name: str) -> Path:
        short = mo.read_short(self.store, work_id, short_id)
        renders = short.get("renders") or []
        if not renders:
            raise st.CreatorError("This short has not been rendered yet.", 404)
        cut_id = renders[-1]["id"] if cut_id == "latest" else st.check_id(cut_id, "cut id")
        directory = mo.short_dir(self.store, work_id, short_id) / "cuts" / cut_id
        if name in {"master.wav", "voice.wav", "cut.json"}:
            if not (directory / name).is_file():
                raise st.CreatorError("This render no longer exists.", 404)
            return directory / name
        path = (directory / "exports" / name).resolve()
        if path.parent != (directory / "exports").resolve() or not path.is_file():
            raise st.CreatorError("This file does not exist.", 404)
        return path

    def _short_render_dir(self, work_id: str, short_id: str, cut_id: str | None) -> Path:
        short = mo.read_short(self.store, work_id, short_id)
        renders = short.get("renders") or []
        if not renders:
            raise st.CreatorError("This short has not been rendered yet.", 404)
        cut_id = cut_id or renders[-1]["id"]
        directory = mo.short_dir(self.store, work_id, short_id) / "cuts" / st.check_id(cut_id, "cut id")
        if not (directory / "master.wav").is_file():
            raise st.CreatorError("This render no longer exists.", 404)
        return directory

    def export_short(self, work_id: str, short_id: str, payload: dict) -> dict:
        """MP3, WAV, subtitles (SRT, VTT), transcript, production JSON - from the newest render (or ``cut``). Subtitles
        use measured word times where the takes are aligned (aligned once, then cached)."""
        directory = self._short_render_dir(work_id, short_id, payload.get("cut"))
        formats = [str(f) for f in (payload.get("formats") or ["mp3"]) if str(f) in ex.FORMATS and str(f) != "stems"]
        sheet = ex.load_cut(directory)
        if {"srt", "vtt", "manifest"} & set(formats):
            wd.ensure(self.store, self.vb, work_id, sheet, lambda take_id: self.take_path(work_id, take_id))
        files = ex.build(directory, formats or ["mp3"], mp3_kbps=int(payload.get("mp3_kbps") or 192), words=wd.cut_words(self.store, work_id, sheet))
        self.store.log(work_id, "short.exported", {"short": short_id, "cut": directory.name, "formats": formats})
        return {"files": files, "all": ex.listing(directory), "cut": directory.name, "folder": str(directory / "exports")}

    def short_video(self, work_id: str, short_id: str, payload: dict) -> dict:
        """A video of the short (a job): its format (``short`` 9:16, ``square``, ``landscape``) unless ``format`` says
        otherwise; the headline first, captions word by word, the end card at the end."""
        directory = self._short_render_dir(work_id, short_id, payload.get("cut"))
        short = mo.read_short(self.store, work_id, short_id)
        fmt = str(payload.get("format") or short.get("format") or "short")
        work = self.store.work(work_id)
        template = str(payload.get("disclosure") or self.video_line_template(work))
        disclosure = ex.video_line(template, ex.load_cut(directory), work.get("language") or "en")

        def flow(job: Job) -> None:
            def report(message: str, done: int | None = None, total: int | None = None) -> None:
                job.check()
                job.progress(message=message, done=done, total=total)

            job.progress("video", "Preparing the video")
            sheet = ex.load_cut(directory)
            aligned = self.flows.align_cut(job, work_id, sheet)
            words = wd.cut_words(self.store, work_id, sheet)
            if aligned["missing"]:
                job.log(f"Word times measured for {len(words)} of {len(sheet['cues'])} lines; the rest are estimated.")
            made = ex.render_video(directory, fmt, disclosure=disclosure, register_of=mx.register_of, progress=report, words=words,
                                   voices_busy=self.jobs.render_lock.locked())
            job.result(file=made, cut=directory.name, short=short_id)
            job.log(f"Video ready: {made['name']}")
            self.store.log(work_id, "short.video", {"short": short_id, "cut": directory.name, "format": fmt})

        started = self.jobs.start("short-video", f"Video of “{short.get('title') or 'the short'}” ({fmt})", flow, work_id=work_id, cut=directory.name)
        started["short"] = short_id
        return {"job": started}

    def clip_words(self, work_id: str, short_id: str, clip_id: str) -> dict:
        """The words of a clip's first and last passages, to choose where it starts and ends inside them. Their takes
        are aligned on the way when the server can (once per take); otherwise the times are estimates and say so."""
        work = self.store.work(work_id)
        short = mo.read_short(self.store, work_id, short_id)
        clip = next((c for c in short.get("clips") or [] if c["id"] == clip_id), None)
        if clip is None:
            raise st.CreatorError("This clip does not exist.", 404, "not_found")
        source = mo.read_source(self.store, work_id, clip.get("source"))
        if source is None:
            raise st.CreatorError("This clip has no recording yet.", 409, "unmixed")
        cues = {cue["segment"]: cue for cue in source.get("cues") or []}
        part = self._parts_of(work, [clip["part"]]).get(clip["part"])
        ids = [i for i in (mo.clip_ids(work, part, clip) if part else []) if i in cues] or [c["segment"] for c in source.get("cues") or [] if c.get("inside")]
        out = []
        for seg_id in dict.fromkeys([ids[0], ids[-1]] if ids else []):
            cue = cues[seg_id]
            take = cue.get("take") or {}
            doc = None
            if take.get("id"):
                try:
                    doc = wd.take_words(self.store, self.vb, work_id, take["id"], wd.cue_text(cue), self.take_path(work_id, take["id"]))
                except Exception:  # noqa: BLE001 - without the aligner the cut points are estimated, and say so
                    doc = None
            words = mo.cue_words(cue, doc)
            out.append({"passage": seg_id, "text": cue.get("text") or "", "words": [w["text"] for w in words],
                        "measured": [not w.get("estimated") for w in words], "estimated": all(w.get("estimated") for w in words),
                        "first": seg_id == ids[0], "last": seg_id == ids[-1]})
        return {"clip": clip_id, "passages": out}


def _exported(directory: Path) -> bool:
    out = directory / "exports"
    return out.is_dir() and any(path.is_file() for path in out.iterdir())
