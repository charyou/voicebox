"""Creator store: works, parts, cached takes, cuts and jobs as plain files.

Layout under the root (default ``<repo>/data/studio-creator``, override ``VOICEBOX_STUDIO_CREATOR_DIR``)::

    works/<work>/work.json              title, kind, language, bible, characters (cast), part index, settings
    works/<work>/parts/<part>.json      verbatim text, scenes, segments with their takes and picks
    works/<work>/audio/<generation>.wav cached takes (the server's history stays the origin of a take)
    works/<work>/words/<generation>.json word times of a take (forced alignment, keyed by its spoken text)
    works/<work>/cuts/<part>/<cut>/     one immutable cut: master.wav, cut.json and the exports made from it
    works/<work>/events.jsonl           append-only log of decisions (who changed what, when)
    jobs/<job>.json                     background jobs, so a reload or a restart can show and resume them
    settings.json                       Studio-wide defaults for every work (video line)

Conventions follow the Lab store: validated ids, atomic writes, one lock, ``revision`` for optimistic concurrency.
Pure standard library.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
FEATURES = (
    "works", "parts", "analysis", "casting", "voice-design", "production", "screening", "retakes",
    "revise", "write", "cuts", "exports", "video", "jobs", "providers", "sound", "books",
)
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
WORK_KINDS = ("story", "book", "podcast", "drama", "other")
NARRATOR_ID = "narrator"
NEW_WORK_DIALOGUE = "natural"  # how a new work's mix is timed (ADR-0017); a work without the setting was made before it


class CreatorError(RuntimeError):
    """User-presentable failure; ``status`` becomes the HTTP status."""

    def __init__(self, message: str, status: int = 400, code: str = "creator_error") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def check_id(value: Any, what: str = "id") -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise CreatorError(f"Invalid {what}.", 400)
    return value


def slug(text: str, fallback: str = "item", limit: int = 40) -> str:
    table = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})
    value = re.sub(r"[^a-z0-9]+", "-", text.translate(table).lower()).strip("-")[:limit].strip("-")
    return value or fallback


def default_root() -> Path:
    override = os.environ.get("VOICEBOX_STUDIO_CREATOR_DIR")
    return Path(override) if override else Path(__file__).resolve().parents[3] / "data" / "studio-creator"


BUSY_WAITS = (0.02, 0.05, 0.1, 0.2, 0.4, 0.8, 1.2)  # seconds; about 2.8 s in all


def _replace(temporary: Path, path: Path) -> None:
    """``os.replace`` that waits for a reader to let go.

    On Windows a file cannot be replaced while anything has it open - the page polling the part in another thread,
    a second Studio, a backup, a virus scanner. That is a matter of milliseconds, so the write waits instead of
    failing (a production was lost to exactly this on 2026-11-25).
    """
    for wait in (*BUSY_WAITS, None):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if wait is None:
                temporary.unlink(missing_ok=True)
                raise
            time.sleep(wait)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    temporary.write_text(text, encoding="utf-8")
    _replace(temporary, path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    temporary.write_bytes(data)
    _replace(temporary, path)


def read_json(path: Path) -> Any:
    for wait in (*BUSY_WAITS[:4], None):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:  # being replaced right now (Windows): look again in a moment
            if wait is None:
                return None
            time.sleep(wait)
        except (OSError, ValueError):
            return None
    return None


def link_or_copy(source: Path, target: Path) -> str:
    """Give ``target`` the content of ``source`` without sharing its fate: a hard link where the file system allows it
    (no extra space; deleting either name leaves the other intact), else a copy. Only for files that are never
    written in place - takes, word times, mixes, music; every write here replaces a file atomically."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        return "linked"
    except OSError:
        shutil.copy2(source, target)
        return "copied"


def freeable_bytes(path: Path) -> int:
    """What deleting ``path`` would really free: files another name (a duplicate's hard link) still holds are not
    counted."""
    files = [path] if path.is_file() else (list(path.rglob("*")) if path.is_dir() else [])
    total = 0
    for item in files:
        if item.is_file():
            info = item.stat()
            total += info.st_size if info.st_nlink <= 1 else 0
    return total


def tree_bytes(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) if path.is_dir() else 0


def fingerprint(*parts: Any) -> str:
    """A short stable hash of what a take was rendered from (spoken text, voice, route, direction)."""
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


README = """# Voicebox Studio Creator store

Works (books, podcasts, stories), their parts (chapters, episodes), the cast, every take and every cut.
Plain JSON and WAV; safe to back up, copy or read with other tools. Written by the Studio companion
(tools/studio/creator). Do not edit files while Studio is rendering.
"""


class CreatorStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root else default_root()
        self._lock = threading.RLock()

    # ── paths ────────────────────────────────────────────────────────────
    def _ensure(self) -> None:
        if not (self.root / "README.md").is_file():
            (self.root / "works").mkdir(parents=True, exist_ok=True)
            (self.root / "jobs").mkdir(parents=True, exist_ok=True)
            atomic_write(self.root / "README.md", README)

    # ── Studio-wide defaults (``settings.json``; a work's own settings win) ──
    def settings(self) -> dict:
        value = read_json(self.root / "settings.json")
        return value if isinstance(value, dict) else {}

    def update_settings(self, patch: dict) -> dict:
        with self._lock:
            self._ensure()
            settings = {**self.settings(), **patch}
            atomic_write(self.root / "settings.json", json.dumps(settings, ensure_ascii=False, indent=1))
            return settings

    def work_dir(self, work_id: str) -> Path:
        return self.root / "works" / check_id(work_id, "work id")

    def part_path(self, work_id: str, part_id: str) -> Path:
        return self.work_dir(work_id) / "parts" / f"{check_id(part_id, 'part id')}.json"

    def audio_path(self, work_id: str, generation_id: str) -> Path:
        return self.work_dir(work_id) / "audio" / f"{check_id(generation_id, 'take id')}.wav"

    def music_dir(self, work_id: str) -> Path:
        return self.work_dir(work_id) / "music"

    def music_path(self, work_id: str, track: dict) -> Path:
        return self.music_dir(work_id) / Path(str(track.get("file") or "")).name

    def cut_dir(self, work_id: str, part_id: str, cut_id: str) -> Path:
        return self.work_dir(work_id) / "cuts" / check_id(part_id, "part id") / check_id(cut_id, "cut id")

    # ── works ────────────────────────────────────────────────────────────
    def list_works(self) -> list[dict]:
        self._ensure()
        works = []
        for path in sorted((self.root / "works").glob("*/work.json")):
            work = read_json(path)
            if isinstance(work, dict) and not work.get("deleted_at"):
                works.append({
                    "id": work["id"], "title": work.get("title"), "kind": work.get("kind"), "language": work.get("language"),
                    "updated_at": work.get("updated_at"), "created_at": work.get("created_at"),
                    "parts": [{k: part.get(k) for k in ("id", "title", "status", "duration", "segments")} for part in work.get("parts", [])],
                    "characters": [{"id": c["id"], "name": c.get("name"), "voice": (c.get("voice") or {}).get("profile_name")}
                                   for c in work.get("characters", [])],
                })
        return sorted(works, key=lambda w: w.get("updated_at") or "", reverse=True)

    def work(self, work_id: str) -> dict:
        work = read_json(self.work_dir(work_id) / "work.json")
        if not isinstance(work, dict) or work.get("deleted_at"):
            raise CreatorError("This work does not exist.", 404, "not_found")
        return work

    def create_work(self, title: str, kind: str = "other", language: str = "en") -> dict:
        with self._lock:
            self._ensure()
            base = slug(title, "work")
            work_id = base
            while (self.root / "works" / work_id).exists():
                work_id = f"{base}-{uuid.uuid4().hex[:4]}"
            work = {
                "schema": SCHEMA_VERSION, "id": work_id, "title": title.strip()[:160] or "Untitled", "kind": kind if kind in WORK_KINDS else "other",
                "language": language, "created_at": now(), "updated_at": now(), "revision": 1,
                "bible": {"premise": "", "style": "", "narration": "", "format": "", "notes": "", "locked": []},
                "characters": [], "parts": [], "settings": {"speaker_tags": "keep", "disclosure": "", "dialogue": NEW_WORK_DIALOGUE}, "next_part": 1,
            }
            atomic_write(self.work_dir(work_id) / "work.json", json.dumps(work, ensure_ascii=False, indent=1))
            self.log(work_id, "work.created", {"title": work["title"], "kind": work["kind"]})
            return work

    def save_work(self, work: dict, *, expect_revision: int | None = None) -> dict:
        with self._lock:
            current = read_json(self.work_dir(work["id"]) / "work.json") or {}
            if expect_revision is not None and current.get("revision") not in (None, expect_revision):
                raise CreatorError("This work was changed elsewhere. Reload and try again.", 409, "conflict")
            work["revision"] = int(current.get("revision") or 0) + 1
            work["updated_at"] = now()
            atomic_write(self.work_dir(work["id"]) / "work.json", json.dumps(work, ensure_ascii=False, indent=1))
            return work

    def update_work(self, work_id: str, change) -> dict:
        """Read-modify-write under the store lock: ``change(work)`` mutates the document."""
        with self._lock:
            work = self.work(work_id)
            change(work)
            return self.save_work(work)

    def delete_work(self, work_id: str) -> None:
        """Soft delete: the folder stays (audio and decisions are user data) and can be restored by hand."""
        with self._lock:
            work = self.work(work_id)
            work["deleted_at"] = now()
            atomic_write(self.work_dir(work_id) / "work.json", json.dumps(work, ensure_ascii=False, indent=1))

    # ── parts ────────────────────────────────────────────────────────────
    def part(self, work_id: str, part_id: str) -> dict:
        part = read_json(self.part_path(work_id, part_id))
        if not isinstance(part, dict):
            raise CreatorError("This chapter or episode does not exist.", 404, "not_found")
        return part

    def create_part(self, work_id: str, title: str, text: str, origin: str = "imported", kind: str = "chapter") -> dict:
        with self._lock:
            work = self.work(work_id)
            number = int(work.get("next_part") or 1)
            part_id = f"p{number:03d}"
            part = {
                "schema": SCHEMA_VERSION, "id": part_id, "work_id": work_id, "title": title.strip()[:200] or f"Part {number}",
                "kind": kind, "origin": origin, "text": text, "text_locked": origin == "imported", "status": "draft",
                "summary": "", "arc": "", "brief": "", "scenes": [], "segments": [], "next_segment": 1, "cuts": [], "next_cut": 1,
                "created_at": now(), "updated_at": now(), "revision": 1,
            }
            atomic_write(self.part_path(work_id, part_id), json.dumps(part, ensure_ascii=False, indent=1))
            work["next_part"] = number + 1
            work["parts"].append({"id": part_id, "title": part["title"], "status": "draft", "kind": kind})
            self.save_work(work)
            self.log(work_id, "part.created", {"part": part_id, "title": part["title"], "origin": origin, "chars": len(text)})
            return part

    def create_parts(self, work_id: str, items: list[dict]) -> list[dict]:
        """Many parts at once (a book's chapters): ``[{"title", "text", "kind"?, **extra}]``, one write of the work."""
        with self._lock:
            work = self.work(work_id)
            created = []
            for item in items:
                number = int(work.get("next_part") or 1)
                part_id = f"p{number:03d}"
                extra = {k: v for k, v in item.items() if k not in {"title", "text", "kind", "origin"}}
                part = {
                    "schema": SCHEMA_VERSION, "id": part_id, "work_id": work_id, "title": str(item.get("title") or "").strip()[:200] or f"Part {number}",
                    "kind": item.get("kind") or "chapter", "origin": item.get("origin") or "imported", "text": item.get("text") or "",
                    "text_locked": True, "status": "draft", "summary": "", "arc": "", "brief": "", "scenes": [], "segments": [], "next_segment": 1,
                    "cuts": [], "next_cut": 1, "created_at": now(), "updated_at": now(), "revision": 1, **extra,
                }
                atomic_write(self.part_path(work_id, part_id), json.dumps(part, ensure_ascii=False, indent=1))
                work["next_part"] = number + 1
                work["parts"].append({"id": part_id, "title": part["title"], "status": "draft", "kind": part["kind"],
                                      **{k: part[k] for k in ("entry", "story", "group") if part.get(k)}})
                created.append(part)
            self.save_work(work)
            self.log(work_id, "parts.created", {"parts": [p["id"] for p in created][:400], "count": len(created)})
            return created

    def book_dir(self, work_id: str) -> Path:
        return self.work_dir(work_id) / "book"

    def save_part(self, part: dict) -> dict:
        with self._lock:
            part["revision"] = int(part.get("revision") or 0) + 1
            part["updated_at"] = now()
            atomic_write(self.part_path(part["work_id"], part["id"]), json.dumps(part, ensure_ascii=False, indent=1))
            work = self.work(part["work_id"])
            for entry in work["parts"]:
                if entry["id"] == part["id"]:
                    entry.update({
                        "title": part["title"], "status": part["status"], "summary": part.get("summary", ""),
                        "segments": sum(1 for s in part["segments"] if not s.get("silent")),
                        "duration": (part["cuts"][-1].get("duration") if part.get("cuts") else None),
                    })
                    for key in ("entry", "story", "group", "approved"):  # a book's chapter (ADR-0018)
                        if part.get(key):
                            entry[key] = part[key]
                        else:
                            entry.pop(key, None)
            self.save_work(work)
            return part

    def update_part(self, work_id: str, part_id: str, change) -> dict:
        """Read-modify-write under the store lock; the only way jobs and requests change a part."""
        with self._lock:
            part = self.part(work_id, part_id)
            result = change(part)
            self.save_part(part)
            return result if result is not None else part

    def update_both(self, work_id: str, part_id: str, change) -> Any:
        """``change(work, part)`` under one lock, for edits that touch the cast and the segments together."""
        with self._lock:
            work, part = self.work(work_id), self.part(work_id, part_id)
            result = change(work, part)
            self.save_work(work)
            self.save_part(part)
            return result

    def delete_part(self, work_id: str, part_id: str) -> None:
        with self._lock:
            work = self.work(work_id)
            work["parts"] = [p for p in work["parts"] if p["id"] != part_id]
            self.save_work(work)
            path = self.part_path(work_id, part_id)
            if path.is_file():
                os.replace(path, path.with_suffix(".deleted.json"))
            self.log(work_id, "part.deleted", {"part": part_id})

    # ── audio cache ──────────────────────────────────────────────────────
    def has_audio(self, work_id: str, generation_id: str) -> bool:
        return self.audio_path(work_id, generation_id).is_file()

    def put_audio(self, work_id: str, generation_id: str, data: bytes) -> Path:
        path = self.audio_path(work_id, generation_id)
        if not path.is_file():
            atomic_write_bytes(path, data)
        return path

    # ── cuts ─────────────────────────────────────────────────────────────
    def new_cut_dir(self, work_id: str, part: dict) -> tuple[str, Path]:
        cut_id = f"c{int(part.get('next_cut') or 1):03d}"
        directory = self.cut_dir(work_id, part["id"], cut_id)
        directory.mkdir(parents=True, exist_ok=True)
        return cut_id, directory

    # ── decisions log ────────────────────────────────────────────────────
    def log(self, work_id: str, kind: str, data: dict | None = None, by: str = "user") -> None:
        entry = {"at": now(), "kind": kind, "by": by, **(data or {})}
        with self._lock:
            path = self.work_dir(work_id) / "events.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def events(self, work_id: str, limit: int = 200) -> list[dict]:
        path = self.work_dir(work_id) / "events.jsonl"
        if not path.is_file():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out

    # ── jobs ─────────────────────────────────────────────────────────────
    def save_job(self, job: dict) -> None:
        self._ensure()
        atomic_write(self.root / "jobs" / f"{check_id(job['id'], 'job id')}.json", json.dumps(job, ensure_ascii=False, indent=1))

    def job(self, job_id: str) -> dict | None:
        value = read_json(self.root / "jobs" / f"{check_id(job_id, 'job id')}.json")
        return value if isinstance(value, dict) else None

    def jobs(self, work_id: str | None = None, limit: int = 30) -> list[dict]:
        self._ensure()
        paths = sorted((self.root / "jobs").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        out = []
        for path in paths:
            job = read_json(path)
            if isinstance(job, dict) and (work_id is None or job.get("work_id") == work_id):
                out.append(job)
                if len(out) >= limit:
                    break
        return out

    def prune_jobs(self, keep: int = 200) -> None:
        paths = sorted((self.root / "jobs").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in paths[keep:]:
            path.unlink(missing_ok=True)

    # ── disk ─────────────────────────────────────────────────────────────
    def usage(self, work_id: str) -> dict:
        directory = self.work_dir(work_id)
        total = sum(path.stat().st_size for path in directory.rglob("*") if path.is_file()) if directory.exists() else 0
        free = shutil.disk_usage(self.root if self.root.exists() else self.root.parent).free
        return {"bytes": total, "free_bytes": free}


# ── document helpers shared by the director, production and exports ──────


def character(work: dict, character_id: str | None) -> dict | None:
    return next((c for c in work.get("characters", []) if c["id"] == character_id), None)


def find_character(work: dict, name: str) -> dict | None:
    """A character by id, name or alias (case- and punctuation-insensitive)."""
    key = slug(name or "", "")
    if not key:
        return None
    for candidate in work.get("characters", []):
        names = [candidate["id"], candidate.get("name", ""), *candidate.get("aliases", [])]
        if any(slug(n, "") == key for n in names):
            return candidate
    return None


def new_character(work: dict, name: str, role: str = "character") -> dict:
    base = NARRATOR_ID if role == "narrator" else slug(name, "character").replace("-", "_")
    character_id, suffix = base, 2
    while character(work, character_id):
        character_id, suffix = f"{base}_{suffix}", suffix + 1
    entry = {
        "id": character_id, "name": name.strip()[:80] or "Unnamed", "aliases": [], "role": role,
        "description": "", "delivery": "", "range": 1.0, "voice_brief": "", "gender": "", "age": "", "evidence": "",
        "voice": None, "history": [], "first_part": "", "locked": [], "created_at": now(),
    }
    work.setdefault("characters", []).append(entry)
    return entry


def segment(part: dict, segment_id: str) -> dict | None:
    return next((s for s in part.get("segments", []) if s["id"] == segment_id), None)


def take(seg: dict, take_id: str | None) -> dict | None:
    return next((t for t in seg.get("takes", []) if t["id"] == take_id), None)


def is_spoken(seg: dict, work: dict | None = None) -> bool:
    """Whether a segment is voiced at all (stage directions never; headings and speaker tags by setting)."""
    return not silence(seg, work)


def silence(seg: dict, work: dict | None = None) -> str:
    """Why a segment is not heard, or ``""`` when it is: ``muted`` (the author or the director switched it off),
    ``stage`` (a stage direction), ``empty``, ``tag-rule`` (a speaker attribution, and the work's rule skips them -
    unless this passage is an exception: ``speak: true``)."""
    if seg.get("silent"):
        return "muted"
    if seg.get("kind") == "direction":
        return "stage"
    if not (seg.get("text") or "").strip():
        return "empty"
    if seg.get("role") == "tag" and work is not None and (work.get("settings") or {}).get("speaker_tags") == "skip" and not seg.get("speak"):
        return "tag-rule"
    return ""


# ── books: collections keep a cast per story (ADR-0018) ──────────────────


def is_collection(work: dict) -> bool:
    return ((work.get("book") or {}).get("form")) == "collection"


def story_of(part: dict | None) -> str:
    """The story a part belongs to in a collection: its own id unless several parts form one story."""
    return str((part or {}).get("story") or (part or {}).get("id") or "")


def visible_cast(work: dict, part: dict | None) -> list[dict]:
    """The characters a part can see. In a collection of independent stories a character belongs to its story (the
    king of one tale is not the king of another); the narrator and characters without a story belong to all."""
    characters = work.get("characters", [])
    if part is None or not is_collection(work):
        return characters
    story = story_of(part)
    return [c for c in characters if not c.get("story") or c.get("story") == story]


def scoped(work: dict, part: dict | None) -> dict:
    """The work as a part of it sees it (``visible_cast``): for prompts and name matching, never for saving."""
    if part is None or not is_collection(work):
        return work
    return {**work, "characters": visible_cast(work, part)}
