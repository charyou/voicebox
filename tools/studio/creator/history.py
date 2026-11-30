"""Creator history: versions, undo/redo and selective restore (ADR-0014, ``docs/creator/versions.md``).

Layout under ``works/<work>/history/``::

    objects/<hash>.json.gz   a work.json or a part.json as it was; content-addressed, so an unchanged part is stored once
    versions.json            versions the user saved, and the safety points the system keeps before risky actions
    steps.json               the undo and redo stacks: logical edits, a burst of slider moves is one step

A *state* names one object per document: ``{"work": hash, "parts": {"p001": hash}}``. Audio is never copied: takes
are append-only and cached under ``audio/``, mixes are referenced by id.

Restoring never overwrites history. It applies *aspects* of an earlier state onto the current documents:

    work                  title, kind, language, world (bible), settings, the music library
    voice:<character>     who speaks a character (the cast decision)
    character:<character> everything else about a character (description, delivery, range, ...)
    part:<part>           an episode's own fields (title, telling, scenes, intake, ...)
    script:<part>         the passages themselves (text and interpretation); covers part:<part> and its segments
    segment:<part>:<seg>  one passage's decisions: speaker, direction, take, pause, timing, reading form
    music:<part>          the episode's score
    sound:<part>          the episode's soundscape (ambiences, events, their mix)

Takes are merged, never replaced: a restored passage keeps every take made since (as long as it is the same text),
so nothing rendered is lost and going back is free. Characters and episodes added since are kept. Whether a take
is current afterwards is derived as always (ADR-0009): a restored voice brings its earlier takes back where the
direction is unchanged, and marks exactly the passages that were directed differently since.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from . import document as doc
from . import screen as sc
from . import store as st

VOLATILE = ("revision", "updated_at")
WORK_SKIP = frozenset({"characters", "parts", "next_part", "next_track", "revision", "updated_at", "created_at", "schema", "id", "deleted_at"})
PART_SKIP = frozenset({"segments", "score", "score_previous", "soundscape", "soundscape_previous", "cuts", "next_cut", "next_segment", "status", "revision", "updated_at",
                       "created_at", "schema", "id", "work_id", "paths"})
COALESCE_S = 120  # edits of the same thing within two minutes are one undo step
IDLE_S = 45 * 60  # the first edit after a pause keeps the state before it as an automatic version
MAX_STEPS = 200
WORK_KINDS = ("work", "voice", "character")
SEGMENT_FIELDS = (  # what a passage's difference is called, in this order
    ("speaker", "speaker"), ("direction", "direction"), ("pick", "take"), ("accepted", "take"), ("gap_ms", "pause"),
    ("entry", "timing"), ("entry_ms", "timing"), ("tempo", "tempo"), ("spoken", "reading form"), ("silent", "muted"), ("trim_start_s", "trim"),
    ("trim_end_s", "trim"),
)


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def clean(document: dict) -> dict:
    return {k: v for k, v in document.items() if k not in VOLATILE}


def digest(document: dict) -> str:
    return hashlib.sha256(_dump(clean(document)).encode("utf-8")).hexdigest()[:24]


# ── aspects ──────────────────────────────────────────────────────────────


def _voice_value(voice: dict | None) -> dict | None:
    """The cast decision without the list of design candidates (designing alternatives does not change who speaks)."""
    if not isinstance(voice, dict):
        return None
    return {k: v for k, v in voice.items() if k != "candidates"}


def aspects(work: dict, parts: dict[str, dict]) -> dict[str, Any]:
    out: dict[str, Any] = {"work": {k: v for k, v in work.items() if k not in WORK_SKIP}}
    for character in work.get("characters", []):
        out[f"voice:{character['id']}"] = _voice_value(character.get("voice"))
        out[f"character:{character['id']}"] = {k: v for k, v in character.items() if k != "voice"}
    for part_id, part in parts.items():
        out[f"script:{part_id}"] = [[s["id"], s.get("text"), s.get("start"), s.get("end")] for s in part.get("segments", [])]
        out[f"part:{part_id}"] = {k: v for k, v in part.items() if k not in PART_SKIP}
        out[f"music:{part_id}"] = {"score": part.get("score"), "score_previous": part.get("score_previous")}
        out[f"sound:{part_id}"] = {"soundscape": part.get("soundscape"), "soundscape_previous": part.get("soundscape_previous")}
        for seg in part.get("segments", []):
            out[f"segment:{part_id}:{seg['id']}"] = {k: v for k, v in seg.items() if k != "takes"}
    return out


def key_part(key: str) -> str | None:
    kind, _, rest = key.partition(":")
    return None if kind in WORK_KINDS else rest.split(":", 1)[0]


def changed(before: dict, after: dict, scope: str | None = None) -> list[str]:
    """The aspects that differ between two aspect maps; ``scope`` limits them to one part (and the work)."""
    keys = []
    for key in list(dict.fromkeys([*before, *after])):
        if scope is not None and key_part(key) not in (None, scope):
            continue
        if _dump(before.get(key)) != _dump(after.get(key)):
            keys.append(key)
    return fold(keys)


def fold(keys: list[str]) -> list[str]:
    """A changed passage structure covers the part's own fields and its passages."""
    structural = {k.split(":", 1)[1] for k in keys if k.startswith("script:")}
    return [k for k in keys if not (k.split(":", 1)[0] in {"segment", "part"} and key_part(k) in structural)]


def restorable(source: dict, current: dict) -> list[str]:
    """What restoring ``source`` would change. Things added since (characters, episodes) are kept, not removed."""
    keys = [k for k in changed(current, source) if k in source]
    missing = {key_part(k) for k in keys if k.startswith("script:") and k not in current}
    return [k for k in keys if not (k.startswith(("music:", "sound:")) and key_part(k) in missing)]


# ── applying an earlier state ────────────────────────────────────────────


def _merge_takes(current: dict | None, source: dict) -> list[dict]:
    """Every take of the restored passage plus every take made since - when it is still the same text."""
    takes = {t["id"]: t for t in copy.deepcopy(source.get("takes") or [])}
    if current is not None and current.get("text") == source.get("text"):
        for take in current.get("takes") or []:
            takes[take["id"]] = take  # the current copy carries later status updates and verdicts
    return sorted(takes.values(), key=lambda t: t.get("at") or "")


def _restore_segment(current: dict | None, source: dict) -> dict:
    restored = {k: copy.deepcopy(v) for k, v in source.items() if k != "takes"}
    restored["takes"] = _merge_takes(current, source)
    return restored


def _apply_meta(part: dict, source: dict) -> None:
    for key in [k for k in part if k not in PART_SKIP and k not in source]:
        del part[key]
    for key, value in source.items():
        if key not in PART_SKIP:
            part[key] = copy.deepcopy(value)


def _apply_script(part: dict, source: dict) -> None:
    by_id = {s["id"]: s for s in part.get("segments", [])}
    part["segments"] = [_restore_segment(by_id.get(s["id"]), s) for s in source.get("segments", [])]
    _apply_meta(part, source)
    # ids are never handed out twice: a passage made later must not meet the takes of another passage of that id
    part["next_segment"] = max(int(part.get("next_segment") or 1), int(source.get("next_segment") or 1))


def _apply_music(work: dict, source_work: dict, part: dict, source: dict) -> None:
    for key in ("score", "score_previous"):
        if key in source:
            part[key] = copy.deepcopy(source[key])
        else:
            part.pop(key, None)
    # a restored score needs its tracks in the library (a track removed since comes back; its file is never deleted)
    wanted = set()
    for theme in (part.get("score") or {}).get("themes") or []:
        if theme.get("track"):
            wanted.add(theme["track"])
    for cue in (part.get("score") or {}).get("cues") or []:
        if cue.get("track"):
            wanted.add(cue["track"])
    have = {t["id"] for t in work.get("music", [])}
    for track in source_work.get("music", []):
        if track["id"] in wanted and track["id"] not in have:
            work.setdefault("music", []).append(copy.deepcopy(track))


def _apply_sound(work: dict, source_work: dict, part: dict, source: dict) -> None:
    for key in ("soundscape", "soundscape_previous"):
        if key in source:
            part[key] = copy.deepcopy(source[key])
        else:
            part.pop(key, None)
    # a restored soundscape needs its sounds in the work's sound world (one removed since comes back)
    scape = part.get("soundscape") or {}
    wanted = {item.get("sound") for group in ("ambiences", "events") for item in scape.get(group) or [] if item.get("sound")}
    have = {e["id"] for e in work.get("sounds") or []}
    for entry in source_work.get("sounds") or []:
        if entry["id"] in wanted and entry["id"] not in have:
            work.setdefault("sounds", []).append(copy.deepcopy(entry))


def _apply_work(work: dict, source: dict) -> None:
    for key in [k for k in work if k not in WORK_SKIP and k not in source and k != "sounds"]:
        del work[key]
    current_tracks = work.get("music", [])
    current_sounds = work.get("sounds") or []
    for key, value in source.items():
        if key not in WORK_SKIP:
            work[key] = copy.deepcopy(value)
    # the library only grows: a track imported since stays (a current score may use it)
    known = {t["id"] for t in work.get("music", [])}
    work["music"] = [*work.get("music", []), *[t for t in current_tracks if t["id"] not in known]]
    # so does the sound world: a sound added since stays (a current soundscape may use it)
    if "sounds" in source or current_sounds:
        known = {e["id"] for e in source.get("sounds") or []}
        work["sounds"] = [*copy.deepcopy(source.get("sounds") or []), *[e for e in current_sounds if e["id"] not in known]]
    work["next_track"] = max(int(work.get("next_track") or 1), int(source.get("next_track") or 1))


def _apply_character(work: dict, source_work: dict, character_id: str, what: str) -> bool:
    source = st.character(source_work, character_id)
    if source is None:
        return False
    current = st.character(work, character_id)
    if current is None:
        work.setdefault("characters", []).append(copy.deepcopy(source))
        return True
    if what == "voice":
        candidates = {c.get("id"): c for c in ((source.get("voice") or {}).get("candidates") or [])}
        candidates.update({c.get("id"): c for c in ((current.get("voice") or {}).get("candidates") or [])})
        voice = copy.deepcopy(source.get("voice"))
        if candidates:
            voice = {**(voice or {"profile_id": None, "profile_name": None, "status": "open"}), "candidates": list(candidates.values())}
        current["voice"] = voice
    else:
        for key in [k for k in current if k not in {"id", "voice"} and k not in source]:
            del current[key]
        for key, value in source.items():
            if key not in {"id", "voice"}:
                current[key] = copy.deepcopy(value)
    return True


def picks_of(work: dict, part: dict, source: dict) -> int:
    """After a restore, a passage that is out of date gets the very take the restored state had picked, when that
    take fits what the passage asks for now (it was the user's or the screen's choice then, flags and all)."""
    count = 0
    for seg in part.get("segments", []):
        info = doc.state(work, seg, part.get("paths"))
        if info["state"] != "stale" or info.get("why") == "retake":
            continue
        then = st.segment(source, seg["id"]) or {}
        take = st.take(seg, then.get("pick"))
        if take is None or take["id"] == seg.get("pick"):
            continue
        if take.get("fingerprint") == info["fingerprint"] or then.get("accepted") == info["fingerprint"]:
            seg["previous_pick"] = seg.get("pick")
            seg["pick"] = take["id"]
            if then.get("accepted") == info["fingerprint"]:
                seg["accepted"] = then["accepted"]
            else:
                seg.pop("accepted", None)
            count += 1
    return count


def reuse_matching(work: dict, part: dict, segment_ids: list[str] | None = None) -> int:
    """Going back is free: a passage whose document asks again for something it was already recorded as (the
    earlier voice, the earlier direction) gets that take back instead of a new render."""
    count = 0
    for seg in part.get("segments", []):
        if segment_ids is not None and seg["id"] not in segment_ids:
            continue
        info = doc.state(work, seg, part.get("paths"))
        if info["state"] != "stale" or info.get("why") == "retake":
            continue
        matching = [t for t in seg.get("takes", []) if t.get("fingerprint") == info["fingerprint"] and t.get("status") == "ok"
                    and (t.get("screen") or {}).get("level") != "fail" and not doc.rejected(t)]
        if matching:
            seg["previous_pick"] = seg.get("pick")
            seg["pick"] = sc.rank(matching)[0]["id"]
            seg.pop("accepted", None)
            count += 1
    return count


# ── the history of one store ─────────────────────────────────────────────


class History:
    def __init__(self, store: st.CreatorStore) -> None:
        self.store = store
        self._cache: OrderedDict[tuple[str, str], dict] = OrderedDict()
        self._lock = threading.RLock()
        self._sessions: set[str] = set()  # works edited since the companion started

    # ── objects and states ───────────────────────────────────────────────
    def directory(self, work_id: str) -> Path:
        return self.store.work_dir(work_id) / "history"

    def put(self, work_id: str, document: dict) -> str:
        key = digest(document)
        path = self.directory(work_id) / "objects" / f"{key}.json.gz"
        if not path.is_file():
            st.atomic_write_bytes(path, gzip.compress(_dump(clean(document)).encode("utf-8"), compresslevel=6))
        return key

    def get(self, work_id: str, key: str) -> dict:
        cached = self._cache.get((work_id, key))
        if cached is not None:
            self._cache.move_to_end((work_id, key))
            return copy.deepcopy(cached)
        path = self.directory(work_id) / "objects" / f"{st.check_id(key, 'object')}.json.gz"
        try:
            value = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        except (OSError, ValueError) as error:
            raise st.CreatorError("A saved state of this work cannot be read.", 410, "history_missing") from error
        with self._lock:
            self._cache[(work_id, key)] = value
            while len(self._cache) > 96:
                self._cache.popitem(last=False)
        return copy.deepcopy(value)

    def documents(self, work_id: str) -> tuple[dict, dict[str, dict]]:
        work = self.store.work(work_id)
        parts = {}
        for entry in work.get("parts", []):
            try:
                parts[entry["id"]] = self.store.part(work_id, entry["id"])
            except st.CreatorError:
                continue
        return work, parts

    def capture(self, work_id: str, *, keep: bool = True) -> tuple[dict, dict, dict[str, dict]]:
        """The current state (objects written when ``keep``), with its documents."""
        with self.store._lock:
            work, parts = self.documents(work_id)
        if keep:
            state = {"work": self.put(work_id, work), "parts": {pid: self.put(work_id, part) for pid, part in parts.items()}}
        else:
            state = {"work": digest(work), "parts": {pid: digest(part) for pid, part in parts.items()}}
        return state, work, parts

    def load(self, work_id: str, state: dict) -> tuple[dict, dict[str, dict]]:
        return self.get(work_id, state["work"]), {pid: self.get(work_id, key) for pid, key in (state.get("parts") or {}).items()}

    # ── versions ─────────────────────────────────────────────────────────
    def _versions(self, work_id: str) -> dict:
        value = st.read_json(self.directory(work_id) / "versions.json")
        return value if isinstance(value, dict) and isinstance(value.get("versions"), list) else {"versions": [], "next": 1}

    def _save_versions(self, work_id: str, data: dict) -> None:
        st.atomic_write(self.directory(work_id) / "versions.json", json.dumps(data, ensure_ascii=False, indent=1))

    def versions(self, work_id: str) -> list[dict]:
        return list(self._versions(work_id)["versions"])

    def version(self, work_id: str, version_id: str) -> dict:
        found = next((v for v in self.versions(work_id) if v["id"] == version_id), None)
        if found is None:
            raise st.CreatorError("This version does not exist.", 404, "not_found")
        return found

    def add_version(self, work_id: str, *, kind: str, label: str, name: str = "", pinned: bool = False, state: dict | None = None,
                    cuts: dict | None = None, part: str | None = None, reason: str = "", dedupe: bool = True) -> dict:
        """Keep a state. ``dedupe``: an automatic version of a state that a version already holds is not made twice
        (that one is returned). A version names the mix that was current for its state, so the mix is kept and
        a restore is heard at once."""
        if state is None:
            state, work, parts = self.capture(work_id)
        elif cuts is None:
            work, parts = self.load(work_id, state)
        if cuts is None:
            cuts = {}
            for pid, document in parts.items():
                last = (document.get("cuts") or [None])[-1]
                if last and last.get("signature") == doc.cut_signature(work, document):
                    cuts[pid] = last["id"]
        with self._lock:
            data = self._versions(work_id)
            same = next((v for v in reversed(data["versions"]) if _dump(v.get("state")) == _dump(state)), None) if dedupe else None
            if same is not None:
                return same  # this exact state is kept already
            number = int(data.get("next") or 1)
            version = {"id": f"v{number:04d}", "at": st.now(), "kind": kind, "label": label[:160], "name": name.strip()[:120], "pinned": bool(pinned),
                       "state": state, "cuts": cuts or {}, "part": part, "reason": reason}
            data["versions"].append(version)
            data["next"] = number + 1
            self._save_versions(work_id, data)
        self.store.log(work_id, "version.kept", {"version": version["id"], "type": kind, "label": version["label"], "name": version["name"]},
                       by="user" if kind == "saved" else "system")
        return version

    def update_version(self, work_id: str, version_id: str, patch: dict) -> dict:
        with self._lock:
            data = self._versions(work_id)
            version = next((v for v in data["versions"] if v["id"] == version_id), None)
            if version is None:
                raise st.CreatorError("This version does not exist.", 404, "not_found")
            if isinstance(patch.get("name"), str):
                version["name"] = patch["name"].strip()[:120]
                if version["name"] and version["kind"] == "auto":
                    version["kind"] = "saved"  # a name makes a safety point something the user keeps
            if "pinned" in patch:
                version["pinned"] = bool(patch["pinned"])
            self._save_versions(work_id, data)
            return version

    def delete_version(self, work_id: str, version_id: str) -> None:
        """Forget a version. Its objects and mixes stay on disk (other versions may share them); freeing space is a
        separate, explicit operation. The working state is never a version, so it cannot be lost here."""
        with self._lock:
            data = self._versions(work_id)
            version = next((v for v in data["versions"] if v["id"] == version_id), None)
            if version is None:
                raise st.CreatorError("This version does not exist.", 404, "not_found")
            if version.get("pinned"):
                raise st.CreatorError("This version is pinned. Unpin it first to delete it.", 409, "pinned")
            data["versions"] = [v for v in data["versions"] if v["id"] != version_id]
            self._save_versions(work_id, data)
        self.store.log(work_id, "version.deleted", {"version": version_id, "label": version.get("name") or version.get("label")})

    def drop_part(self, work_id: str, part_id: str) -> int:
        """Remove an episode from every version (the user asked to free its takes). Returns how many changed."""
        with self._lock:
            data = self._versions(work_id)
            count = 0
            for version in data["versions"]:
                if part_id in (version.get("state") or {}).get("parts", {}):
                    version["state"]["parts"].pop(part_id)
                    version.get("cuts", {}).pop(part_id, None)
                    count += 1
            self._save_versions(work_id, data)
            steps = self._steps(work_id)
            for stack in ("undo", "redo"):
                steps[stack] = [s for s in steps[stack] if part_id not in ((s.get("before") or {}).get("parts") or {})]
            self._save_steps(work_id, steps)
        return count

    def kept_cuts(self, work_id: str, part_id: str) -> set[str]:
        return {v["cuts"][part_id] for v in self.versions(work_id) if (v.get("cuts") or {}).get(part_id)}

    def parts_in_versions(self, work_id: str) -> set[str]:
        return {pid for v in self.versions(work_id) for pid in ((v.get("state") or {}).get("parts") or {})}

    # ── undo steps ───────────────────────────────────────────────────────
    def _steps(self, work_id: str) -> dict:
        value = st.read_json(self.directory(work_id) / "steps.json")
        if not isinstance(value, dict):
            return {"undo": [], "redo": [], "next": 1}
        return {"undo": list(value.get("undo") or []), "redo": list(value.get("redo") or []), "next": int(value.get("next") or 1)}

    def _save_steps(self, work_id: str, steps: dict) -> None:
        st.atomic_write(self.directory(work_id) / "steps.json", json.dumps(steps, ensure_ascii=False, indent=1))

    def steps(self, work_id: str) -> dict:
        return self._steps(work_id)

    def begin(self, work_id: str, coalesce: str | None = None) -> dict:
        """Before a user edit: the state it starts from."""
        steps = self._steps(work_id)
        top = steps["undo"][-1] if steps["undo"] else None
        joins = bool(coalesce and top and top.get("coalesce") == coalesce and not steps["redo"]
                     and time.time() - float(top.get("until_ts") or 0) < COALESCE_S)
        with self.store._lock:
            work, parts = self.documents(work_id)
        return {"documents": (work, parts), "aspects": aspects(work, parts), "joins": joins, "top": (top or {}).get("id"),
                "idle": work_id not in self._sessions or not top or time.time() - float(top.get("until_ts") or 0) > IDLE_S}

    def keep(self, work_id: str, documents: tuple[dict, dict[str, dict]]) -> dict:
        work, parts = documents
        return {"work": self.put(work_id, work), "parts": {pid: self.put(work_id, part) for pid, part in parts.items()}}

    def commit(self, work_id: str, token: dict, label: str, *, coalesce: str | None = None, scope: str | None = None,
               part: str | None = None, kind: str = "edit") -> dict | None:
        """After a user edit: one undo step for what it changed (or the step it continues)."""
        with self.store._lock:
            work, parts = self.documents(work_id)
        keys = changed(token["aspects"], aspects(work, parts), scope)
        if not keys:
            return None
        with self._lock:
            steps = self._steps(work_id)
            top = steps["undo"][-1] if steps["undo"] else None
            if token["joins"] and top and top["id"] == token["top"]:
                top["aspects"] = fold(list(dict.fromkeys([*top["aspects"], *keys])))
                top["until"], top["until_ts"], top["count"] = st.now(), time.time(), int(top.get("count") or 1) + 1
                self._save_steps(work_id, steps)
                return top
            state = self.keep(work_id, token["documents"])  # the state this edit started from (written once, shared)
            if token["idle"]:
                self.add_version(work_id, kind="auto", label="Before editing", state=state, reason="session")
            self._sessions.add(work_id)
            number = steps["next"]
            step = {"id": f"e{number:05d}", "at": st.now(), "until": st.now(), "until_ts": time.time(), "label": label[:120], "kind": kind,
                    "coalesce": coalesce, "part": part, "aspects": keys, "before": state, "after": None, "count": 1}
            steps["undo"] = [*steps["undo"], step][-MAX_STEPS:]
            steps["redo"] = []
            steps["next"] = number + 1
            self._save_steps(work_id, steps)
            return step

    def record(self, work_id: str, before: dict, label: str, keys: list[str], *, part: str | None = None, kind: str = "restore") -> dict:
        """A step whose aspects are known (a restore): it can be undone like any edit."""
        with self._lock:
            steps = self._steps(work_id)
            number = steps["next"]
            step = {"id": f"e{number:05d}", "at": st.now(), "until": st.now(), "until_ts": time.time(), "label": label[:120], "kind": kind,
                    "coalesce": None, "part": part, "aspects": keys, "before": before, "after": None, "count": 1}
            steps["undo"] = [*steps["undo"], step][-MAX_STEPS:]
            steps["redo"] = []
            steps["next"] = number + 1
            self._save_steps(work_id, steps)
            self._sessions.add(work_id)
            return step

    def take_step(self, work_id: str, direction: str) -> dict:
        """Pop the step to undo (``undo``) or redo (``redo``); the caller applies it and calls ``put_step``."""
        with self._lock:
            steps = self._steps(work_id)
            if not steps[direction]:
                raise st.CreatorError("Nothing to undo." if direction == "undo" else "Nothing to redo.", 409, f"nothing_to_{direction}")
            return steps[direction][-1]

    def move_step(self, work_id: str, step: dict, direction: str, after: dict) -> None:
        """A step was undone (or redone): it moves to the other stack with the state it replaced."""
        other = "redo" if direction == "undo" else "undo"
        with self._lock:
            steps = self._steps(work_id)
            steps[direction] = [s for s in steps[direction] if s["id"] != step["id"]]
            moved = {**step, ("after" if direction == "undo" else "before"): after, "until_ts": 0}  # a moved step never absorbs edits
            steps[other] = [*steps[other], moved][-MAX_STEPS:]
            self._save_steps(work_id, steps)

    # ── applying ─────────────────────────────────────────────────────────
    def apply(self, work_id: str, state: dict, keys: list[str]) -> dict:
        """Write the given aspects of ``state`` onto the current documents. Everything else stays as it is."""
        source_work, source_parts = self.load(work_id, state)
        applied, skipped, recreated = [], [], []
        with self.store._lock:
            work, parts = self.documents(work_id)
            touched: set[str] = set()
            for key in keys:
                kind, _, rest = key.partition(":")
                part_id = key_part(key)
                if kind == "work":
                    _apply_work(work, source_work)
                elif kind in {"voice", "character"}:
                    if not _apply_character(work, source_work, rest, kind):
                        skipped.append({"key": key, "why": "not in that version"})
                        continue
                    touched.update(pid for pid, p in parts.items() if any(s.get("speaker") == rest for s in p.get("segments", [])))
                elif part_id not in source_parts:
                    skipped.append({"key": key, "why": "that version has no such episode"})
                    continue
                elif kind == "script" and part_id not in parts:
                    restored = copy.deepcopy(source_parts[part_id])
                    restored["cuts"] = [c for c in restored.get("cuts") or [] if self.store.cut_dir(work_id, part_id, c["id"]).is_dir()]
                    parts[part_id] = restored
                    recreated.append(part_id)
                    touched.add(part_id)
                elif part_id not in parts:
                    skipped.append({"key": key, "why": "this episode was removed"})
                    continue
                elif kind == "script":
                    _apply_script(parts[part_id], source_parts[part_id])
                    touched.add(part_id)
                elif kind == "part":
                    _apply_meta(parts[part_id], source_parts[part_id])
                    touched.add(part_id)
                elif kind == "music":
                    _apply_music(work, source_work, parts[part_id], source_parts[part_id])
                    touched.add(part_id)
                elif kind == "sound":
                    _apply_sound(work, source_work, parts[part_id], source_parts[part_id])
                    touched.add(part_id)
                elif kind == "segment":
                    segment_id = rest.split(":", 1)[1]
                    source = st.segment(source_parts[part_id], segment_id)
                    index = next((k for k, s in enumerate(parts[part_id]["segments"]) if s["id"] == segment_id), None)
                    if source is None or index is None:
                        skipped.append({"key": key, "why": "the passages changed since"})
                        continue
                    parts[part_id]["segments"][index] = _restore_segment(parts[part_id]["segments"][index], source)
                    touched.add(part_id)
                else:
                    skipped.append({"key": key, "why": "unknown"})
                    continue
                applied.append(key)
            # a restored passage may be spoken by a character removed since: it comes back with it
            for part_id in touched:
                for seg in parts[part_id].get("segments", []):
                    if seg.get("speaker") and st.character(work, seg["speaker"]) is None and st.character(source_work, seg["speaker"]):
                        work.setdefault("characters", []).append(copy.deepcopy(st.character(source_work, seg["speaker"])))
            for part_id in recreated:
                work.setdefault("parts", []).append({"id": part_id, "title": parts[part_id].get("title"), "status": parts[part_id].get("status"),
                                                     "kind": parts[part_id].get("kind", "chapter")})
                work["parts"].sort(key=lambda entry: entry["id"])
            mixes: dict[str, str] = {}
            reused = 0
            for part_id in touched:
                part = parts[part_id]
                part["paths"] = doc.voice_paths(work, part, part.get("paths"))
                if part_id in source_parts:
                    reused += picks_of(work, part, source_parts[part_id])
                reused += reuse_matching(work, part)
                mixes[part_id] = self.current_mix(work_id, work, part)
            if applied:
                self.store.save_work(work)
                for part_id in sorted(touched):
                    if part_id in recreated:
                        st.atomic_write(self.store.part_path(work_id, part_id), json.dumps(parts[part_id], ensure_ascii=False, indent=1))
                    self.store.save_part(parts[part_id])
            outdated = 0
            for part_id in touched:
                view = doc.view(work, parts[part_id])["counts"]
                outdated += view["stale"] + view["missing"]
        return {"applied": applied, "skipped": skipped, "recreated": recreated, "parts": sorted(touched), "reused": reused, "outdated": outdated,
                "mixes": mixes}

    def current_mix(self, work_id: str, work: dict, part: dict) -> str:
        """``current`` when the newest mix matches the document; a kept mix that matches it becomes the newest again
        (no re-render); otherwise ``outdated`` (one click, seconds) or ``none``."""
        cuts = part.get("cuts") or []
        if not cuts:
            return "none"
        signature = doc.cut_signature(work, part)
        if cuts[-1].get("signature") == signature:
            return "current"
        for record in reversed(cuts[:-1]):
            if record.get("signature") == signature and self.store.cut_dir(work_id, part["id"], record["id"]).is_dir():
                part["cuts"] = [c for c in cuts if c["id"] != record["id"]] + [record]
                return record["id"]
        return "outdated"

    # ── describing a difference ──────────────────────────────────────────
    def describe(self, work_id: str, state: dict) -> dict:
        """What restoring ``state`` would change, item by item, in words (the UI and agents read the same list)."""
        source_work, source_parts = self.load(work_id, state)
        with self.store._lock:
            work, parts = self.documents(work_id)
        source, current = aspects(source_work, source_parts), aspects(work, parts)
        items = [describe_item(key, source_work, source_parts, work, parts) for key in restorable(source, current)]
        added_parts = [pid for pid in parts if pid not in source_parts]
        added_characters = [c["name"] for c in work.get("characters", []) if st.character(source_work, c["id"]) is None]
        return {"items": items, "kept": {"parts": [parts[p].get("title") for p in added_parts], "characters": added_characters},
                "same": not items}

    def earlier_voices(self, work_id: str, limit: int = 3) -> dict[str, list[dict]]:
        """Voices a character had in kept versions and in the undo history, newest first, except the current one."""
        work = self.store.work(work_id)
        current = {c["id"]: (c.get("voice") or {}).get("profile_id") for c in work.get("characters", [])}
        sources: list[tuple[str, dict, dict]] = []
        for version in self.versions(work_id):
            sources.append((version["at"], version["state"], {"version": version["id"], "label": version.get("name") or version.get("label")}))
        for step in self._steps(work_id)["undo"]:
            if any(k.startswith("voice:") for k in step.get("aspects", [])):
                sources.append((step["at"], step["before"], {"step": step["id"], "label": f"before “{step['label']}”"}))
        out: dict[str, list[dict]] = {}
        seen: dict[str, set] = {}
        for at, state, origin in sorted(sources, key=lambda item: item[0], reverse=True):
            try:
                earlier = self.get(work_id, state["work"])
            except st.CreatorError:
                continue
            for character in earlier.get("characters", []):
                voice = character.get("voice") or {}
                profile = voice.get("profile_id")
                cid = character["id"]
                if not profile or cid not in current or profile == current[cid] or profile in seen.setdefault(cid, set()):
                    continue
                seen[cid].add(profile)
                if len(out.setdefault(cid, [])) < limit:
                    out[cid].append({"profile_id": profile, "profile_name": voice.get("profile_name"), "kind": voice.get("kind"), "at": at, **origin})
        return out


# ── words for a difference ───────────────────────────────────────────────


def _short(text: Any, limit: int = 70) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _level(score: dict | None) -> str:
    mix = (score or {}).get("mix") or {}
    if not (score or {}).get("sections") and not (score or {}).get("cues"):
        return "no music"
    playing = sum(1 for s in (score or {}).get("sections") or [] if s.get("music"))
    parts = [f"music in {playing} section{'s' if playing != 1 else ''}"]
    if mix.get("level_db") is not None:
        parts.append(f"{mix['level_db']:+g} dB")
    if mix.get("duck") is False:
        parts.append("not lowered under the voices")
    return " · ".join(parts)


def _sound_words(scape: dict | None) -> str:
    places = sum(1 for a in (scape or {}).get("ambiences") or [] if a.get("sound"))
    events = len((scape or {}).get("events") or [])
    if not places and not events:
        return "no sound"
    return f"{places} place{'s' if places != 1 else ''}, {events} event{'s' if events != 1 else ''}"


def describe_item(key: str, source_work: dict, source_parts: dict, work: dict, parts: dict) -> dict:
    kind, _, rest = key.partition(":")
    part_id = key_part(key)
    item: dict[str, Any] = {"key": key, "kind": kind, "part": part_id,
                            "part_title": (parts.get(part_id) or source_parts.get(part_id) or {}).get("title") if part_id else None}
    if kind == "voice":
        then, now = st.character(source_work, rest) or {}, st.character(work, rest) or {}
        item.update(title=f"Voice of {now.get('name') or then.get('name')}", then=(then.get("voice") or {}).get("profile_name") or "no voice",
                    now=(now.get("voice") or {}).get("profile_name") or "no voice", character=rest)
    elif kind == "character":
        then, now = st.character(source_work, rest) or {}, st.character(work, rest) or {}
        fields = [f for f in ("name", "description", "delivery", "voice_brief", "range", "gender", "age", "role", "aliases") if then.get(f) != now.get(f)]
        item.update(title=f"{now.get('name') or then.get('name')}: {', '.join(f.replace('_', ' ') for f in fields) or 'details'}",
                    then=_short(then.get("description") or then.get("delivery")), now=_short(now.get("description") or now.get("delivery")),
                    character=rest)
    elif kind == "work":
        then = {k: v for k, v in source_work.items() if k not in WORK_SKIP}
        now = {k: v for k, v in work.items() if k not in WORK_SKIP}
        fields = [f for f in sorted(set(then) | set(now)) if _dump(then.get(f)) != _dump(now.get(f))]
        names = {"bible": "world", "music": "music library", "settings": "settings", "sounds": "sound world"}
        item.update(title="Work: " + ", ".join(names.get(f, f) for f in fields), then=_short(then.get("title")), now=_short(now.get("title")))
    elif kind == "music":
        item.update(title="Music", then=_level((source_parts[part_id] or {}).get("score")), now=_level((parts.get(part_id) or {}).get("score")))
    elif kind == "sound":
        item.update(title="Sound", then=_sound_words((source_parts[part_id] or {}).get("soundscape")), now=_sound_words((parts.get(part_id) or {}).get("soundscape")))
    elif kind == "script":
        then, now = source_parts.get(part_id) or {}, parts.get(part_id)
        count = lambda p: sum(1 for s in (p or {}).get("segments", []) if not s.get("silent"))
        if now is None:
            item.update(title="The whole episode (removed since)", then=f"{count(then)} passages", now="removed")
        else:
            words = "text and interpretation" if then.get("text") != now.get("text") else "interpretation"
            item.update(title=f"The {words}", then=f"{count(then)} passages", now=f"{count(now)} passages")
    elif kind == "part":
        then, now = source_parts.get(part_id) or {}, parts.get(part_id) or {}
        fields = [f for f in sorted(set(then) | set(now)) if f not in PART_SKIP and _dump(then.get(f)) != _dump(now.get(f))]
        names = {"telling": "telling", "telling_locked": "telling", "scenes": "scene tempo", "title": "title", "timing": "timing"}
        label = ", ".join(dict.fromkeys(names.get(f, f.replace("_", " ")) for f in fields))
        item.update(title=f"Episode: {label}", then=_short(then.get("telling") or then.get("title")), now=_short(now.get("telling") or now.get("title")))
    elif kind == "segment":
        segment_id = rest.split(":", 1)[1]
        then = st.segment(source_parts.get(part_id) or {}, segment_id) or {}
        now = st.segment(parts.get(part_id) or {}, segment_id) or {}
        fields = list(dict.fromkeys(word for field, word in SEGMENT_FIELDS if _dump(then.get(field)) != _dump(now.get(field)))) or ["details"]
        def say(seg: dict) -> str:
            bits = []
            if "speaker" in fields:
                bits.append((st.character(work, seg.get("speaker")) or st.character(source_work, seg.get("speaker")) or {}).get("name") or "nobody")
            if "direction" in fields:
                bits.append(_short((seg.get("direction") or {}).get("instruct") or (seg.get("direction") or {}).get("emotion") or "undirected", 60))
            if "take" in fields:
                take = st.take(seg, seg.get("pick"))
                bits.append(f"take of {str((take or {}).get('at') or '')[5:16].replace('T', ' ')}" if take else "no take")
            if "pause" in fields:
                bits.append("pause auto" if seg.get("gap_ms") is None else f"pause {seg['gap_ms']} ms")
            if "timing" in fields:
                bits.append(seg.get("entry") or "after a pause")
            if "reading form" in fields:
                bits.append(_short(seg.get("spoken") or "as written", 50))
            return " · ".join(bits)
        item.update(title=f"“{_short(now.get('text') or then.get('text'), 48)}”: {', '.join(fields)}", then=say(then), now=say(now),
                    segment=segment_id, fields=fields)
    return item
