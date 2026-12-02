"""Voicebox Studio Lab store: Voice Lab sessions, experiments and listening feedback.

Owned by the Studio companion (ADR-0001: editorial and evaluation state is
Studio state; the TTS server owns voices, takes and their conditioning). The
store is deliberately plain files so people *and agents* can read it without a
running Studio (ADR-0007):

    <root>/                         default <repo>/data/studio-lab, override VOICEBOX_STUDIO_LAB_DIR
      README.md                     layout + schemas (written on first use)
      sessions/<id>.json            Voice Lab sessions (rounds, moves, shortlist, kept voices)
      experiments/<id>/experiment.json   experiments created in Studio or by agents
      feedback/<experiment>.jsonl   append-only listening feedback (one JSON event per line)
      reports/                      exported shareable reports (zip)

Probe runs contribute experiments without copying audio: every
``<results>/<run>/experiment.json`` (default ``backend/tests/results/expressive``,
override ``VOICEBOX_STUDIO_RESEARCH_RUNS``, ``os.pathsep``-separated) is listed
and its file takes are served from the run folder. Voice Lab sessions surface
as synthetic ``lab-<session>`` experiments so product use produces research
evidence per method.

Feedback is append-only; aggregation keeps the *latest* answer per (trial,
criterion, rater) so a listener can change their mind without losing history.
Standard library only: the companion must start without extra dependencies.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import logging
import os
import re
import threading
import uuid
import zipfile
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
# Bumped when the Studio page needs a newer companion (the page hot-reloads, the
# companion process does not): sessions, experiments, pair trials, history recovery.
FEATURES = ("sessions", "experiments", "evidence", "reports", "pairs")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
CHOICE_ANSWERS = ("same", "both_bad", "cannot_judge")
VERDICTS = ("promising", "not_promising", "inconclusive")
CRITERIA: dict[str, dict[str, Any]] = {
    "preference": {"label": "Overall preference", "scale": "ab"},
    "naturalness": {"label": "Naturalness", "scale": "1-5", "low": "robotic / broken", "high": "fully natural"},
    "identity": {"label": "Same person?", "scale": "1-5", "low": "clearly someone else", "high": "clearly the same person"},
    "expressiveness": {"label": "Expressiveness", "scale": "1-5", "low": "flat", "high": "vivid, convincing"},
    "fit": {"label": "Matches the brief/wish", "scale": "1-5", "low": "not at all", "high": "exactly"},
    "usability": {"label": "Usable in a production", "scale": "1-5", "low": "no", "high": "yes, as is"},
    # a teaser, an excerpt, a sample: does it make a stranger stay? (Creator moments and shorts, ADR-0019)
    "pull": {"label": "Want to keep listening", "scale": "1-5", "low": "I would scroll on", "high": "I want to hear more"},
}
LAB_SESSION_PREFIX = "lab-"
_REPO_ROOT = Path(__file__).resolve().parents[2]

STORE_README = """# Voicebox Studio Lab store

Plain files written by the Studio companion (`tools/studio/lab_store.py`).
Agents may read everything here; write through the companion HTTP API
(`/studio-control/lab/*` via the Studio Vite proxy at http://127.0.0.1:7860)
so revisions and the append-only log stay consistent.

- `sessions/<id>.json` - Voice Lab sessions: idea, scripts, rounds of takes
  (server generation ids + method + recipe + parent takes), shortlist, kept voices.
- `experiments/<id>/experiment.json` - experiments created in Studio/by agents.
  Probe-run experiments live beside their audio in the results folders.
- `feedback/<experiment>.jsonl` - one listening event per line:
  `{"id","at","experiment_id","trial_id","kind":"choice|rating|comment|verdict|flag",
  "criterion","value","take_id","comment","rater","context"}`.
  Choice values are a take id or `same` / `both_bad` / `cannot_judge`;
  ratings are 1-5 or `cannot_judge`. The latest answer per trial+criterion counts.
- `reports/` - exported, self-contained HTML reports (zip with audio).

Schemas: ADR-0007 and `tools/studio/LAB.md`.
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class LabStoreError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _check_id(value: Any, what: str) -> str:
    text = str(value or "")
    if not _ID_RE.match(text):
        raise LabStoreError(f"Invalid {what} id")
    return text


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{uuid.uuid4().hex[:6]}.tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def side_swap(experiment_id: str, trial_id: str) -> bool:
    """Stable, hidden A/B side assignment for blind trials."""
    return hashlib.sha256(f"{experiment_id}/{trial_id}".encode()).digest()[0] % 2 == 1


# ── manifest validation ───────────────────────────────────────────────────


def normalize_experiment(manifest: dict[str, Any]) -> dict[str, Any]:
    """Validate and fill defaults for an experiment manifest (schema v1)."""
    if not isinstance(manifest, dict):
        raise LabStoreError("Experiment manifest must be an object")
    experiment_id = _check_id(manifest.get("id"), "experiment")
    title = str(manifest.get("title") or "").strip()
    if not title:
        raise LabStoreError("Experiment needs a title")
    arms = manifest.get("arms") or []
    takes = manifest.get("takes") or []
    trials = manifest.get("trials") or []
    if not isinstance(arms, list) or not isinstance(takes, list) or not isinstance(trials, list):
        raise LabStoreError("arms, takes and trials must be lists")
    arm_ids = set()
    for arm in arms:
        arm_ids.add(_check_id(arm.get("id"), "arm"))
        arm.setdefault("role", "candidate")
        arm.setdefault("label", arm["id"])
    take_ids = set()
    for take in takes:
        take_ids.add(_check_id(take.get("id"), "take"))
        audio = take.get("audio") or {}
        if not (audio.get("file") or audio.get("generation_id")):
            raise LabStoreError(f"Take {take['id']} needs audio.file or audio.generation_id")
        if audio.get("file") and (".." in Path(str(audio["file"])).parts or Path(str(audio["file"])).is_absolute()):
            raise LabStoreError(f"Take {take['id']} audio must be relative to the experiment folder")
        if audio.get("run") is not None:
            _check_id(audio["run"], "run")
        if take.get("arm") and take["arm"] not in arm_ids:
            raise LabStoreError(f"Take {take['id']} references unknown arm {take['arm']}")
    trial_ids = set()
    for trial in trials:
        trial_ids.add(_check_id(trial.get("id"), "trial"))
        kind = trial.get("kind")
        if kind == "ab":
            for side in ("a", "b"):
                if trial.get(side) not in take_ids:
                    raise LabStoreError(f"Trial {trial['id']} side {side} is not a take")
            trial.setdefault("criterion", "preference")
            trial.setdefault("blind", True)
        elif kind in {"rate", "identity"}:
            if trial.get("take") not in take_ids:
                raise LabStoreError(f"Trial {trial['id']} take is not a take")
            if kind == "identity" and trial.get("reference") not in take_ids:
                raise LabStoreError(f"Identity trial {trial['id']} needs a reference take")
            trial.setdefault("criteria", ["identity"] if kind == "identity" else ["naturalness", "usability"])
            unknown = [c for c in trial["criteria"] if c not in CRITERIA]
            if unknown:
                raise LabStoreError(f"Trial {trial['id']} has unknown criteria {unknown}")
        else:
            raise LabStoreError(f"Trial {trial.get('id')} has unknown kind {kind!r}")
        if trial.get("reference") and trial["reference"] not in take_ids:
            raise LabStoreError(f"Trial {trial['id']} reference is not a take")
    if len(trial_ids) != len(trials) or len(take_ids) != len(takes):
        raise LabStoreError("Take and trial ids must be unique")
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "needs-listening",
        "kind": "manual",
        "listen_for": [],
        "created_at": _now(),
        **manifest,
        "id": experiment_id,
        "title": title,
        "arms": arms,
        "takes": takes,
        "trials": trials,
    }


# ── aggregation ───────────────────────────────────────────────────────────


def latest_answers(events: Iterable[dict[str, Any]]) -> dict[tuple[str, str, str], dict[str, Any]]:
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for event in events:
        if event.get("kind") not in {"choice", "rating"} or not event.get("trial_id"):
            continue
        key = (str(event["trial_id"]), str(event.get("criterion") or ""), str(event.get("rater") or "owner"))
        latest[key] = event
    return latest


def aggregate(manifest: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-trial and per-arm results, progress and the latest verdict."""
    takes = {take["id"]: take for take in manifest.get("takes", [])}
    arms = {arm["id"]: {**arm, "wins": 0, "losses": 0, "ties": 0, "both_bad": 0, "cannot_judge": 0, "ratings": {}}
            for arm in manifest.get("arms", [])}
    answers = latest_answers(events)
    answered_trials: set[str] = set()
    trials_out: list[dict[str, Any]] = []
    for trial in manifest.get("trials", []):
        trial_answers = [a for (trial_id, _c, _r), a in answers.items() if trial_id == trial["id"]]
        criteria = [trial.get("criterion", "preference")] if trial["kind"] == "ab" else trial.get("criteria", [])
        complete = bool(criteria) and all(any(a.get("criterion") == c for a in trial_answers) for c in criteria)
        if complete:
            answered_trials.add(trial["id"])
        trials_out.append({"id": trial["id"], "answers": trial_answers, "complete": complete})
        for answer in trial_answers:
            value = answer.get("value")
            if trial["kind"] == "ab":
                arm_a = takes.get(trial["a"], {}).get("arm")
                arm_b = takes.get(trial["b"], {}).get("arm")
                if value in {trial["a"], trial["b"]}:
                    winner, loser = (arm_a, arm_b) if value == trial["a"] else (arm_b, arm_a)
                    if winner in arms:
                        arms[winner]["wins"] += 1
                    if loser in arms:
                        arms[loser]["losses"] += 1
                else:
                    field = {"same": "ties", "both_bad": "both_bad", "cannot_judge": "cannot_judge"}.get(str(value))
                    for arm_id in (arm_a, arm_b):
                        if field and arm_id in arms:
                            arms[arm_id][field] += 1
            else:
                arm_id = takes.get(trial["take"], {}).get("arm")
                if arm_id not in arms:
                    continue
                if value == "cannot_judge":
                    arms[arm_id]["cannot_judge"] += 1
                    continue
                try:
                    score = float(value)
                except (TypeError, ValueError):
                    continue
                arms[arm_id]["ratings"].setdefault(str(answer.get("criterion")), []).append(score)
    for arm in arms.values():
        arm["mean"] = {criterion: round(sum(values) / len(values), 2) for criterion, values in arm["ratings"].items()}
        arm["n"] = {criterion: len(values) for criterion, values in arm["ratings"].items()}
    verdicts = [event for event in events if event.get("kind") == "verdict"]
    comments = [event for event in events if event.get("kind") in {"comment", "flag"} or event.get("comment")]
    total = len(manifest.get("trials", []))
    return {
        "progress": {"answered": len(answered_trials), "total": total},
        "trials": trials_out,
        "arms": list(arms.values()),
        "verdict": verdicts[-1] if verdicts else None,
        "comments": comments,
    }


# ── the store ─────────────────────────────────────────────────────────────


class LabStore:
    def __init__(self, root: Path | None = None, research_roots: list[Path] | None = None):
        default_root = Path(os.environ.get("VOICEBOX_STUDIO_LAB_DIR") or (_REPO_ROOT / "data" / "studio-lab"))
        self.root = Path(root or default_root)
        if research_roots is None:
            configured = os.environ.get("VOICEBOX_STUDIO_RESEARCH_RUNS")
            research_roots = (
                [Path(part) for part in configured.split(os.pathsep) if part]
                if configured
                else [_REPO_ROOT / "backend" / "tests" / "results" / "expressive"]
            )
        self.research_roots = research_roots
        self._lock = threading.RLock()

    # layout --------------------------------------------------------------

    def _ensure(self) -> None:
        for name in ("sessions", "experiments", "feedback", "reports"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        readme = self.root / "README.md"
        if not readme.exists():
            readme.write_text(STORE_README, encoding="utf-8")

    def _feedback_path(self, experiment_id: str) -> Path:
        return self.root / "feedback" / f"{_check_id(experiment_id, 'experiment')}.jsonl"

    # experiments -----------------------------------------------------------

    def _probe_manifests(self) -> dict[str, tuple[dict[str, Any], Path]]:
        found: dict[str, tuple[dict[str, Any], Path]] = {}
        for root in self.research_roots:
            if not root.is_dir():
                continue
            for path in sorted(root.glob("*/experiment.json")):
                manifest = _load_manifest(path, default_kind="probe-run")
                if manifest:
                    found[manifest["id"]] = (manifest, path.parent)
        return found

    def _store_manifests(self) -> dict[str, tuple[dict[str, Any], Path]]:
        found: dict[str, tuple[dict[str, Any], Path]] = {}
        for path in sorted((self.root / "experiments").glob("*/experiment.json")):
            manifest = _load_manifest(path)
            if manifest:
                found[manifest["id"]] = (manifest, path.parent)
        return found

    def _session_manifests(self) -> dict[str, tuple[dict[str, Any], Path | None]]:
        found: dict[str, tuple[dict[str, Any], Path | None]] = {}
        for session in self.list_sessions(full=True):
            manifest = session_experiment(session)
            if manifest["takes"]:
                found[manifest["id"]] = (manifest, None)
        return found

    def _all_manifests(self) -> dict[str, tuple[dict[str, Any], Path | None]]:
        self._ensure()
        return {**self._probe_manifests(), **self._session_manifests(), **self._store_manifests()}

    def _manifest(self, experiment_id: str) -> tuple[dict[str, Any], Path | None]:
        _check_id(experiment_id, "experiment")
        found = self._all_manifests().get(experiment_id)
        if found is None:
            raise LabStoreError("Experiment not found", 404)
        return found

    def feedback(self, experiment_id: str) -> list[dict[str, Any]]:
        path = self._feedback_path(experiment_id)
        if not path.is_file():
            return []
        events = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
        return events

    def overview(self) -> dict[str, Any]:
        experiments = []
        for experiment_id, (manifest, _folder) in self._all_manifests().items():
            events = self.feedback(experiment_id)
            result = aggregate(manifest, events)
            verdict = result["verdict"]
            experiments.append({
                "id": experiment_id,
                "title": manifest.get("title"),
                "question": manifest.get("question"),
                "hypothesis": manifest.get("hypothesis"),
                "kind": manifest.get("kind"),
                "status": "concluded" if verdict else manifest.get("status", "needs-listening"),
                "priority": manifest.get("priority"),
                "decision": manifest.get("decision"),
                "created_at": manifest.get("created_at"),
                "progress": result["progress"],
                "verdict": verdict.get("value") if verdict else None,
                "last_feedback_at": events[-1]["at"] if events else None,
            })
        experiments.sort(key=lambda item: (
            item["status"] == "concluded",
            -(item.get("priority") or 0),
            item.get("created_at") or "",
        ))
        return {"root": str(self.root), "experiments": experiments, "sessions": self.list_sessions()}

    def experiment(self, experiment_id: str) -> dict[str, Any]:
        manifest, folder = self._manifest(experiment_id)
        events = self.feedback(experiment_id)
        blind = {trial["id"]: side_swap(experiment_id, trial["id"]) for trial in manifest.get("trials", [])
                 if trial.get("kind") == "ab"}
        return {
            "manifest": manifest,
            "feedback": events,
            "results": aggregate(manifest, events),
            "swap": blind,
            "criteria": CRITERIA,
            "editable": folder is not None and folder.parent == self.root / "experiments",
        }

    def create_experiment(self, manifest: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._ensure()
            normalized = normalize_experiment(manifest)
            if normalized["id"] in self._all_manifests():
                raise LabStoreError("An experiment with this id exists already", 409)
            folder = self.root / "experiments" / normalized["id"]
            _atomic_write(folder / "experiment.json", json.dumps(normalized, indent=1, ensure_ascii=False))
        return self.experiment(normalized["id"])

    def update_experiment(self, experiment_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            manifest, folder = self._manifest(experiment_id)
            if folder is None or folder.parent != self.root / "experiments":
                raise LabStoreError("Only experiments created in the Lab store can be edited; record a verdict instead", 409)
            allowed = {"title", "question", "why", "baseline", "novelty", "listen_for", "decision", "status",
                       "promising_if", "notes", "trials", "takes", "arms", "conclusion", "priority"}
            updated = normalize_experiment({**manifest, **{k: v for k, v in patch.items() if k in allowed}})
            updated["updated_at"] = _now()
            _atomic_write(folder / "experiment.json", json.dumps(updated, indent=1, ensure_ascii=False))
        return self.experiment(experiment_id)

    def add_feedback(self, experiment_id: str, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        manifest, _folder = self._manifest(experiment_id)
        trials = {trial["id"]: trial for trial in manifest.get("trials", [])}
        takes = {take["id"] for take in manifest.get("takes", [])}
        stored: list[dict[str, Any]] = []
        for raw in events:
            kind = raw.get("kind")
            event = {
                "id": uuid.uuid4().hex[:12],
                "at": _now(),
                "experiment_id": experiment_id,
                "kind": kind,
                "rater": str(raw.get("rater") or "owner")[:60],
            }
            trial_id = raw.get("trial_id")
            if kind in {"choice", "rating"}:
                trial = trials.get(str(trial_id))
                if trial is None:
                    raise LabStoreError(f"Unknown trial {trial_id}")
                value = raw.get("value")
                if kind == "choice":
                    if trial["kind"] != "ab" or (value not in CHOICE_ANSWERS and value not in {trial["a"], trial["b"]}):
                        raise LabStoreError("A choice is one of the two takes or same / both_bad / cannot_judge")
                    event["criterion"] = trial.get("criterion", "preference")
                else:
                    criterion = raw.get("criterion")
                    if criterion not in (trial.get("criteria") or []):
                        raise LabStoreError(f"Trial {trial_id} does not rate {criterion!r}")
                    if value != "cannot_judge" and not (isinstance(value, (int, float)) and 1 <= value <= 5):
                        raise LabStoreError("Ratings are 1-5 or cannot_judge")
                    event["criterion"] = criterion
                event.update({"trial_id": trial_id, "value": value})
            elif kind == "verdict":
                if raw.get("value") not in VERDICTS:
                    raise LabStoreError(f"Verdict is one of {', '.join(VERDICTS)}")
                event["value"] = raw["value"]
            elif kind == "flag":
                if raw.get("value") not in {"interesting", "problem", "favorite", "reject"}:
                    raise LabStoreError("Flag is interesting / problem / favorite / reject")
                event["value"] = raw["value"]
            elif kind != "comment":
                raise LabStoreError(f"Unknown feedback kind {kind!r}")
            if trial_id and "trial_id" not in event:
                if str(trial_id) not in trials:
                    raise LabStoreError(f"Unknown trial {trial_id}")
                event["trial_id"] = trial_id
            take_id = raw.get("take_id")
            if take_id:
                if take_id not in takes:
                    raise LabStoreError(f"Unknown take {take_id}")
                event["take_id"] = take_id
            comment = str(raw.get("comment") or "").strip()
            if comment:
                event["comment"] = comment[:4000]
            if kind == "comment" and not comment:
                raise LabStoreError("A comment needs text")
            if isinstance(raw.get("context"), dict):
                event["context"] = {k: v for k, v in raw["context"].items() if isinstance(k, str)}
            stored.append(event)
        with self._lock:
            self._ensure()
            with self._feedback_path(experiment_id).open("a", encoding="utf-8") as handle:
                for event in stored:
                    handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        return stored

    def all_feedback(self, since: str | None = None) -> list[dict[str, Any]]:
        self._ensure()
        events: list[dict[str, Any]] = []
        for path in sorted((self.root / "feedback").glob("*.jsonl")):
            events.extend(event for event in self.feedback(path.stem) if not since or str(event.get("at")) > since)
        events.sort(key=lambda event: str(event.get("at")))
        return events

    def evidence(self) -> dict[str, Any]:
        """Listening evidence per generation *method* across all experiments."""
        methods: dict[str, dict[str, Any]] = {}
        for experiment_id, (manifest, _folder) in self._all_manifests().items():
            arm_method = {arm["id"]: arm.get("method") for arm in manifest.get("arms", []) if arm.get("method")}
            take_method = {take["id"]: take.get("method") or arm_method.get(take.get("arm")) for take in manifest.get("takes", [])}
            trials = {trial["id"]: trial for trial in manifest.get("trials", [])}
            events = self.feedback(experiment_id)
            for answer in latest_answers(events).values():
                trial = trials.get(answer["trial_id"])
                if not trial:
                    continue
                if trial["kind"] == "ab":
                    for side in ("a", "b"):
                        method = take_method.get(trial[side])
                        if not method:
                            continue
                        bucket = methods.setdefault(method, _empty_evidence())
                        bucket["judgments"] += 1
                        bucket["experiments"].add(experiment_id)
                        if answer["value"] == trial[side]:
                            bucket["positive"] += 1
                        elif answer["value"] in {trial["a"], trial["b"]} or answer["value"] == "both_bad":
                            bucket["negative"] += 1
                else:
                    method = take_method.get(trial["take"])
                    if not method or answer.get("value") == "cannot_judge":
                        continue
                    bucket = methods.setdefault(method, _empty_evidence())
                    bucket["judgments"] += 1
                    bucket["experiments"].add(experiment_id)
                    score = float(answer["value"])
                    bucket["ratings"].setdefault(answer["criterion"], []).append(score)
                    bucket["positive" if score >= 4 else "negative" if score <= 2 else "neutral"] += 1
            for event in events:
                if event.get("kind") == "flag" and event.get("take_id") in take_method and take_method[event["take_id"]]:
                    bucket = methods.setdefault(take_method[event["take_id"]], _empty_evidence())
                    bucket["flags"][event["value"]] = bucket["flags"].get(event["value"], 0) + 1
                    bucket["experiments"].add(experiment_id)
        return {
            method: {
                **{k: v for k, v in bucket.items() if k not in {"experiments", "ratings"}},
                "experiments": sorted(bucket["experiments"]),
                "mean": {c: round(sum(v) / len(v), 2) for c, v in bucket["ratings"].items()},
            }
            for method, bucket in methods.items()
        }

    def take_audio(self, experiment_id: str, take_id: str) -> Path:
        manifest, folder = self._manifest(experiment_id)
        take = next((t for t in manifest.get("takes", []) if t.get("id") == take_id), None)
        if take is None:
            raise LabStoreError("Take not found", 404)
        audio = take.get("audio") or {}
        relative = audio.get("file")
        if not relative or folder is None:
            raise LabStoreError("This take is a server generation; load it from /api/audio/<generation_id>", 404)
        # ``run`` points at a sibling probe-run folder in the same results root.
        base = (folder.parent / _check_id(audio["run"], "run")) if audio.get("run") else folder
        path = (base / relative).resolve()
        if base.resolve() not in path.parents or folder.parent.resolve() not in path.parents or not path.is_file():
            raise LabStoreError("Audio file not found", 404)
        return path

    def export_report(self, experiment_id: str, fetch_generation: Callable[[str], bytes] | None = None) -> tuple[str, bytes]:
        """A shareable zip: self-contained ``report.html`` + ``audio/`` + ``results.json``."""
        data = self.experiment(experiment_id)
        manifest = data["manifest"]
        buffer = io.BytesIO()
        audio_names: dict[str, str] = {}
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for take in manifest.get("takes", []):
                name = f"audio/{take['id']}.wav"
                try:
                    if (take.get("audio") or {}).get("file"):
                        archive.write(self.take_audio(experiment_id, take["id"]), name)
                    elif fetch_generation and (take.get("audio") or {}).get("generation_id"):
                        archive.writestr(name, fetch_generation(take["audio"]["generation_id"]))
                    else:
                        continue
                except (OSError, LabStoreError, ValueError, RuntimeError) as error:
                    logger.warning("Report %s: audio of take %s not exported: %s", experiment_id, take["id"], error)
                    continue
                audio_names[take["id"]] = name
            archive.writestr("report.html", render_report(data, audio_names))
            archive.writestr("results.json", json.dumps({
                "manifest": manifest, "results": data["results"], "feedback": data["feedback"],
                "exported_at": _now(),
            }, indent=1, ensure_ascii=False))
        payload = buffer.getvalue()
        self._ensure()
        name = f"{experiment_id}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.zip"
        (self.root / "reports" / name).write_bytes(payload)
        return name, payload

    # Voice Lab sessions ------------------------------------------------------

    def list_sessions(self, full: bool = False) -> list[dict[str, Any]]:
        self._ensure()
        sessions = []
        for path in (self.root / "sessions").glob("*.json"):
            session = _read_json(path)
            if not session:
                continue
            if full:
                sessions.append(session)
                continue
            takes = sum(len(round_.get("takes") or []) for round_ in session.get("rounds") or [])
            sessions.append({
                "id": session.get("id"), "title": session.get("title"), "idea": session.get("idea"),
                "language": session.get("language"), "updated_at": session.get("updated_at"),
                "created_at": session.get("created_at"), "rounds": len(session.get("rounds") or []),
                "takes": takes, "kept": len(session.get("kept") or []),
                "draft_profile_id": session.get("draft_profile_id"),
            })
        sessions.sort(key=lambda item: str(item.get("updated_at") or ""), reverse=True)
        return sessions

    def session(self, session_id: str) -> dict[str, Any]:
        path = self.root / "sessions" / f"{_check_id(session_id, 'session')}.json"
        session = _read_json(path)
        if session is None:
            raise LabStoreError("Session not found", 404)
        return session

    def save_session(self, session_id: str, document: dict[str, Any]) -> dict[str, Any]:
        """Replace a session document; ``revision`` guards against lost updates."""
        session_id = _check_id(session_id, "session")
        if not isinstance(document, dict):
            raise LabStoreError("Session must be an object")
        with self._lock:
            self._ensure()
            path = self.root / "sessions" / f"{session_id}.json"
            current = _read_json(path)
            if current is not None and int(document.get("revision") or 0) != int(current.get("revision") or 0):
                raise LabStoreError("This session changed elsewhere; reload it", 409)
            title = str(document.get("title") or document.get("idea") or "Untitled voice").strip()[:160]
            saved = {
                "schema_version": SCHEMA_VERSION,
                "rounds": [], "shortlist": [], "kept": [], "scripts": [],
                **document,
                "id": session_id,
                "title": title,
                "created_at": (current or {}).get("created_at") or document.get("created_at") or _now(),
                "updated_at": _now(),
                "revision": int((current or {}).get("revision") or 0) + 1,
            }
            if len(json.dumps(saved)) > 2_000_000:
                raise LabStoreError("Session is too large", 413)
            _atomic_write(path, json.dumps(saved, indent=1, ensure_ascii=False))
        return saved

    def delete_session(self, session_id: str) -> None:
        path = self.root / "sessions" / f"{_check_id(session_id, 'session')}.json"
        with self._lock:
            if path.exists():
                path.unlink()


def _load_manifest(path: Path, default_kind: str | None = None) -> dict[str, Any] | None:
    """Read and normalise a manifest; an invalid one is skipped with a warning."""
    raw = _read_json(path)
    if raw is None:
        return None
    if default_kind:
        raw.setdefault("kind", default_kind)
    try:
        return normalize_experiment(raw)
    except LabStoreError as error:
        logger.warning("Ignoring invalid experiment manifest %s: %s", path, error)
        return None


def _empty_evidence() -> dict[str, Any]:
    return {"judgments": 0, "positive": 0, "negative": 0, "neutral": 0, "flags": {}, "ratings": {}, "experiments": set()}


def session_experiment(session: dict[str, Any]) -> dict[str, Any]:
    """A Voice Lab session seen as an experiment: one arm per method, one rate trial per take."""
    session_id = str(session.get("id"))
    arms: dict[str, dict[str, Any]] = {}
    takes: list[dict[str, Any]] = []
    trials: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Rounds are stored newest first, so a refined take is visited before its parent: collect every
    # take id up front, otherwise the identity reference is dropped and the trial asks "same person?"
    # without anything to compare with (owner notes 2026-11-24: "Wo ist die Referenz?").
    known = {str(take.get("generation_id")) for round_ in session.get("rounds") or [] for take in round_.get("takes") or []
             if take.get("generation_id") and _ID_RE.match(str(take.get("generation_id")))}
    for round_ in session.get("rounds") or []:
        for take in round_.get("takes") or []:
            generation_id = take.get("generation_id")
            if not generation_id or generation_id in seen or not _ID_RE.match(str(generation_id)):
                continue
            seen.add(generation_id)
            method = str(take.get("method") or round_.get("kind") or "describe")
            if not _ID_RE.match(method):
                continue
            # Lab flags render one candidate several ways (brief language, engine):
            # each variant is its own arm so its evidence stays separate.
            variant = str(take.get("variant") or "")
            arm_id = f"{method}.{variant}" if variant and _ID_RE.match(variant) else method
            arms.setdefault(arm_id, {"id": arm_id, "label": arm_id.replace("-", " ").replace(".", " · "), "role": "candidate", "method": arm_id})
            takes.append({
                "id": generation_id, "arm": arm_id, "method": arm_id, "label": take.get("label") or method,
                "audio": {"generation_id": generation_id}, "text": take.get("text"), "instruct": take.get("instruct"),
                "recipe": take.get("recipe"), "parents": take.get("parent_ids") or [], "round": round_.get("id"),
                "wish": round_.get("wish"),
            })
            criteria = ["fit", "naturalness"]
            # identity_of: the take this one is meant to stay the same person as
            # (older sessions only recorded lineage in parent_ids).
            identity_of = take.get("identity_of", (take.get("parent_ids") or [None])[0])
            if identity_of not in known or identity_of == generation_id:
                identity_of = None  # no audible reference in this session: do not ask for identity
            if identity_of:
                criteria.append("identity")
            trials.append({
                "id": f"t-{generation_id}", "kind": "rate", "take": generation_id, "criteria": criteria,
                "reference": identity_of,
                "question": round_.get("wish") or session.get("idea"),
            })
    for round_ in session.get("rounds") or []:
        for pair in round_.get("pairs") or []:
            a, b = pair.get("a"), pair.get("b")
            if a in seen and b in seen and a != b:
                trials.append({
                    "id": f"p-{a}-{b}"[:120], "kind": "ab", "a": a, "b": b, "criterion": "preference", "blind": True,
                    "question": f"Same candidate, two ways ({pair.get('factor') or 'variant'}): which is better?",
                })
    for trial in trials:
        if trial.get("reference") is None:
            trial.pop("reference", None)
    return {
        "schema_version": SCHEMA_VERSION,
        "id": f"{LAB_SESSION_PREFIX}{session_id}",
        "title": f"Voice Lab · {session.get('title') or 'session'}",
        "kind": "lab-session",
        "status": "in-progress",
        "question": "Which Voice Lab methods give the voices you want? Your reactions in the Lab are recorded here.",
        "decision": "Methods with consistently positive judgements graduate from experimental to beta.",
        "listen_for": ["Does the take match the brief or wish?", "Does a refined take still sound like its parent?"],
        "source": {"kind": "lab-session", "session_id": session_id},
        "created_at": session.get("created_at"),
        "arms": list(arms.values()),
        "takes": takes,
        "trials": trials,
    }


# ── report rendering ──────────────────────────────────────────────────────


def _escape(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def render_report(data: dict[str, Any], audio_names: dict[str, str]) -> str:
    manifest, results = data["manifest"], data["results"]
    takes = {take["id"]: take for take in manifest.get("takes", [])}
    arm_rows = "".join(
        f"<tr><td><strong>{_escape(arm.get('label'))}</strong><br><small>{_escape(arm.get('description'))}</small></td>"
        f"<td>{_escape(arm.get('role'))}</td><td>{arm['wins']}/{arm['losses']}/{arm['ties']}</td>"
        f"<td>{_escape(', '.join(f'{k} {v} (n={arm['n'][k]})' for k, v in arm['mean'].items()) or '—')}</td></tr>"
        for arm in results["arms"]
    )
    take_cards = "".join(
        f"<figure><figcaption><strong>{_escape(take.get('label') or take['id'])}</strong>"
        f"<small>{_escape(take.get('arm'))}</small></figcaption>"
        + (f"<audio controls preload=none src='{_escape(audio_names[take['id']])}'></audio>" if take["id"] in audio_names else "<em>audio not exported</em>")
        + (f"<p class=instruct>{_escape(take.get('instruct'))}</p>" if take.get("instruct") else "")
        + "</figure>"
        for take in takes.values()
    )
    comments = "".join(
        f"<li><time>{_escape(event.get('at'))}</time> {_escape(event.get('comment') or event.get('value'))}"
        + (f" <small>({_escape(takes.get(event.get('take_id'), {}).get('label') or event.get('take_id'))})</small>" if event.get("take_id") else "")
        + "</li>"
        for event in results["comments"]
    )
    verdict = results.get("verdict")
    listen = "".join(f"<li>{_escape(item)}</li>" for item in manifest.get("listen_for") or [])
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{_escape(manifest.get('title'))}</title>
<style>
:root{{--bg:#fbfaf7;--fg:#1d1c1a;--muted:#6b675f;--line:#e4dfd5;--accent:#5b4bdb}}
@media (prefers-color-scheme:dark){{:root{{--bg:#151413;--fg:#efece6;--muted:#a59f94;--line:#2e2b27;--accent:#a99cff}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.6 Georgia,'Iowan Old Style',serif}}
main{{max-width:880px;margin:0 auto;padding:48px 20px}}h1{{font-size:2.1rem;line-height:1.2;margin:.2em 0}}
.eyebrow{{font:600 12px/1 system-ui;letter-spacing:.12em;text-transform:uppercase;color:var(--accent)}}
section{{margin:36px 0}}h2{{font:600 1.05rem system-ui;border-bottom:1px solid var(--line);padding-bottom:6px}}
table{{width:100%;border-collapse:collapse;font:14px system-ui}}td,th{{border-bottom:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}}
figure{{margin:0;border:1px solid var(--line);border-radius:12px;padding:12px}}figcaption{{display:flex;justify-content:space-between;gap:8px;font:14px system-ui}}
audio{{width:100%;margin-top:8px}}.instruct{{font:13px system-ui;color:var(--muted)}}small,time{{color:var(--muted);font-family:system-ui}}
.verdict{{font:600 15px system-ui;padding:12px 14px;border-left:4px solid var(--accent);background:color-mix(in srgb,var(--accent) 8%,transparent)}}
</style><main>
<p class=eyebrow>Voicebox research · {_escape(manifest.get('hypothesis') or manifest.get('kind'))}</p>
<h1>{_escape(manifest.get('title'))}</h1>
<p><strong>Question.</strong> {_escape(manifest.get('question'))}</p>
{f"<p><strong>Why it matters.</strong> {_escape(manifest.get('why'))}</p>" if manifest.get('why') else ''}
{f"<p><strong>Baseline.</strong> {_escape(manifest.get('baseline'))}</p>" if manifest.get('baseline') else ''}
{f"<p><strong>What is new.</strong> {_escape(manifest.get('novelty'))}</p>" if manifest.get('novelty') else ''}
{f"<section><h2>What listeners focused on</h2><ul>{listen}</ul></section>" if listen else ''}
<section><h2>Result</h2>
{f"<p class=verdict>Verdict: {_escape(verdict['value'].replace('_', ' '))}{(' — ' + _escape(verdict.get('comment'))) if verdict.get('comment') else ''}</p>" if verdict else '<p>No verdict recorded yet.</p>'}
<p><small>{results['progress']['answered']} of {results['progress']['total']} listening trials answered. Ratings are 1–5; A/B shows wins/losses/no-difference.</small></p>
<table><tr><th>Variant</th><th>Role</th><th>A/B w/l/same</th><th>Mean ratings</th></tr>{arm_rows}</table></section>
{f"<section><h2>Listener notes</h2><ul>{comments}</ul></section>" if comments else ''}
<section><h2>Audio</h2><div class=grid>{take_cards}</div></section>
{f"<section><h2>Automated measurements</h2><p>{_escape((manifest.get('automated') or {}).get('summary'))}</p><p><small>Automated scores are estimates and never replace listening.</small></p></section>" if (manifest.get('automated') or {}).get('summary') else ''}
<footer><small>Exported from Voicebox Studio · {_escape(_now())}</small></footer>
</main></html>"""


__all__ = [
    "CRITERIA",
    "LabStore",
    "LabStoreError",
    "aggregate",
    "latest_answers",
    "normalize_experiment",
    "render_report",
    "session_experiment",
    "side_swap",
]
