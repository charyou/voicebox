"""Move a production between Creator stores without losing anything: copy one work with everything it needs, verify
it, and only then make it visible in the target store.

A work folder is self-contained (documents, takes, word times, mixes and exports, history and versions, music, the
book's original file) except for the recordings of its sound design, which live in the store's shared sound library
(content-addressed: the same id is the same file in every store). Voices are not copied: they are profiles of the
Voicebox server, which every store on this machine shares.

Rules: nothing in the target is overwritten (a work id that exists there is refused); the copy is built in a hidden
folder, every file is compared by SHA-256, the copy is opened as the Creator would open it, and only then renamed
into place. The source is never modified. Pure standard library.

    python -m tools.studio.creator.transfer <source store> <target store> <work id> [--dry-run]

``copy_moments`` brings the moments, ideas and shorts of a work into the same work of another store that exists there
already (ADR-0019):

    python -m tools.studio.creator.transfer moments <source store> <target store> <work id> [--dry-run]
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
import uuid
from pathlib import Path

from . import document as doc
from . import history as hs
from . import soundlib as sl
from . import store as st


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def referenced_sounds(work: dict) -> set[str]:
    """Every library asset a work's sound world names: the chosen recording, its alternatives, the one it had before."""
    ids: set[str] = set()
    for entry in work.get("sounds") or []:
        for value in (entry.get("asset"), (entry.get("was") or {}).get("asset")):
            if value:
                ids.add(str(value))
        for alternative in entry.get("alternatives") or []:
            if isinstance(alternative, dict) and alternative.get("asset"):
                ids.add(str(alternative["asset"]))
    return ids


def check(store: st.CreatorStore, work_id: str) -> dict:
    """Open a work the way the Creator does and say what is missing: every part, every picked take's audio, every
    mix with its master, every version of its history, every sound recording it names."""
    work = store.work(work_id)
    problems: list[str] = []
    takes = mixes = 0
    for entry in work.get("parts", []):
        part = store.part(work_id, entry["id"])
        doc.view(work, part)
        for seg in part.get("segments", []):
            if seg.get("pick") and st.is_spoken(seg, work):
                takes += 1
                if not store.audio_path(work_id, seg["pick"]).is_file():
                    problems.append(f"{entry['id']}/{seg['id']}: the audio of its take is missing")
        for cut in part.get("cuts") or []:
            mixes += 1
            if not (store.cut_dir(work_id, entry["id"], cut["id"]) / "master.wav").is_file():
                problems.append(f"{entry['id']}/{cut['id']}: the mix is missing")
    versions = hs.History(store).versions(work_id)
    for version in versions:
        try:
            hs.History(store).load(work_id, version["state"])
        except Exception as error:  # noqa: BLE001 - a version that does not open is exactly what this check is for
            problems.append(f"version {version.get('id')}: {error}")
    library = sl.Library(store)
    available = library.available()
    for asset in referenced_sounds(work):
        if asset not in available:
            problems.append(f"sound recording {asset} is not in the library")
    for track in work.get("music", []):
        if not store.music_path(work_id, track).is_file():
            problems.append(f"music {track.get('id')} is missing")
    return {"parts": len(work.get("parts", [])), "takes": takes, "mixes": mixes, "versions": len(versions),
            "sounds": len(referenced_sounds(work)), "music": len(work.get("music", [])), "problems": problems}


def copy_work(source_root: Path, target_root: Path, work_id: str, *, dry_run: bool = False) -> dict:
    """Copy a work with its sound recordings from one store into another, verified. Returns a report."""
    source, target = st.CreatorStore(Path(source_root)), st.CreatorStore(Path(target_root))
    if source.root.resolve() == target.root.resolve():
        raise st.CreatorError("Source and target are the same store.", 400)
    work = source.work(work_id)
    origin = source.work_dir(work_id)
    destination = target.root / "works" / work_id
    if destination.exists():
        raise st.CreatorError(f"The target store already has a work '{work_id}': nothing was copied.", 409)
    before = check(source, work_id)
    if before["problems"]:
        raise st.CreatorError("The source does not open cleanly: " + "; ".join(before["problems"][:5]), 409)
    files = [p for p in origin.rglob("*") if p.is_file() and not p.name.endswith(".tmp")]
    library_source, library_target = sl.Library(source), sl.Library(target)
    assets = [a for a in library_source.assets() if a["id"] in referenced_sounds(work)]
    report = {"work": work_id, "title": work.get("title"), "files": len(files), "bytes": sum(p.stat().st_size for p in files),
              "sounds": len(assets), "sounds_new": [a["id"] for a in assets if library_target.get(a["id"]) is None], "source_check": before}
    if dry_run:
        return report
    target._ensure()
    staging = target.root / "works" / f".incoming-{work_id}-{uuid.uuid4().hex[:6]}"
    try:
        for path in files:
            relative = path.relative_to(origin)
            copy = staging / relative
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
            if _sha(path) != _sha(copy):
                raise st.CreatorError(f"{relative} differs after copying.", 500)
        # the sound recordings this work names, into the target's library (same id = same content; never replaced)
        with target._lock:
            document = library_target._read()
            known = {a["id"] for a in document["assets"]}
            (library_target.root / "files").mkdir(parents=True, exist_ok=True)
            for asset in assets:
                file_source, file_target = library_source.path(asset), library_target.path(asset)
                if not file_target.is_file():
                    shutil.copy2(file_source, file_target)
                    if _sha(file_source) != _sha(file_target):
                        raise st.CreatorError(f"sound {asset['id']} differs after copying.", 500)
                if asset["id"] not in known:
                    document["assets"].append(json.loads(json.dumps(asset)))
            library_target._write(document)
        staging.rename(destination)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    target.log(work_id, "work.transferred", {"from": str(source.root), "files": report["files"], "sounds": report["sounds"]}, by="system")
    after = check(target, work_id)
    report.update(target_check=after, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if after["problems"]:
        raise st.CreatorError("The copy does not open cleanly: " + "; ".join(after["problems"][:5]), 500)
    return report


def _same_passages(source_part: dict, target_part: dict, first: str, last: str) -> bool:
    """Whether a range of passages means the same in both stores: the same ids, in the same order, with the same text."""
    from . import moments as mo

    here, there = mo.span(source_part, first, last), mo.span(target_part, first, last)
    return bool(here) and [(s["id"], s.get("text")) for s in here] == [(s["id"], s.get("text")) for s in there]


def copy_moments(source_root: Path, target_root: Path, work_id: str, *, by: tuple[str, ...] = ("director", "facts"),
                 dry_run: bool = False) -> dict:
    """Bring the moments, ideas and shorts of one work from another store into the same work of this store, which may
    already have moments of its own (ADR-0019).

    Selected: moments made by ``by`` (proposed, kept or dismissed - a dismissal is what keeps the director from
    proposing it again), ideas by ``by`` that are not dismissed, and shorts made by ``by`` or built from a selected
    idea; a moment such an idea or short uses is brought along too (as a proposal with a note when nobody of ``by``
    made it). Nothing is taken whose passages do not mean the same in the target (same ids, same text). Ids that the
    target uses already get new ones, and every reference follows. A short brings the recordings it plays from
    (hard-linked or copied, verified) and, when it keeps its id, its newest render and every render something was
    exported from; one that had to change its id is rendered again by the target. Nothing in the target is
    overwritten; ``moments.json`` is written last."""
    from . import moments as mo

    source, target = st.CreatorStore(Path(source_root)), st.CreatorStore(Path(target_root))
    if source.root.resolve() == target.root.resolve():
        raise st.CreatorError("Source and target are the same store.", 400)
    source.work(work_id)
    target_work = target.work(work_id)
    mine, theirs = mo.load(source, work_id), mo.load(target, work_id)
    parts_here: dict[str, dict] = {}
    parts_there: dict[str, dict] = {}

    def part(store: st.CreatorStore, cache: dict, part_id: str) -> dict | None:
        if part_id not in cache:
            try:
                cache[part_id] = store.part(work_id, part_id) if any(p["id"] == part_id for p in store.work(work_id).get("parts", [])) else None
            except st.CreatorError:
                cache[part_id] = None
        return cache[part_id]

    def anchored(item: dict) -> bool:
        here, there = part(source, parts_here, item.get("part") or ""), part(target, parts_there, item.get("part") or "")
        return here is not None and there is not None and _same_passages(here, there, item["from"], item["to"])

    skipped: list[str] = []
    ideas = [i for i in mine["ideas"] if i.get("by") in by and i.get("status") != "dismissed"]
    shorts = [s for s in mo.list_shorts(source, work_id) if s.get("by") in by or s.get("from_idea") in {i["id"] for i in ideas}]
    wanted = {m["id"] for m in mine["moments"] if m.get("by") in by}
    wanted |= {c["moment"] for i in ideas for c in i.get("clips") or []}
    wanted |= {c.get("moment") for s in shorts for c in s.get("clips") or [] if c.get("moment")}
    moments = []
    for moment in mine["moments"]:
        if moment["id"] not in wanted:
            continue
        if not anchored(moment):
            skipped.append(f"moment {moment['id']} “{moment.get('title')}”: its passages differ in the target")
            continue
        moments.append(json.loads(json.dumps(moment)))
    kept_moments = {m["id"] for m in moments}
    for idea in list(ideas):
        if any(c["moment"] not in kept_moments for c in idea.get("clips") or []):
            skipped.append(f"idea {idea['id']} “{idea.get('title')}”: a moment it uses cannot be brought")
            ideas.remove(idea)
    for short in list(shorts):
        trouble = [c["id"] for c in short.get("clips") or [] if part(target, parts_there, c["part"]) is None]
        trouble += [c["id"] for c in short.get("clips") or [] if not (mo.sources_dir(source, work_id) / str(c.get("source") or "-") / "source.json").is_file()]
        if trouble:
            skipped.append(f"short {short['id']} “{short.get('title')}”: clips {', '.join(trouble)} cannot be brought")
            shorts.remove(short)

    # new ids where the target uses them already; every reference follows
    taken = {"moment": {m["id"] for m in theirs["moments"]}, "idea": {i["id"] for i in theirs["ideas"]},
             "run": {r["id"] for r in theirs["runs"]}, "short": {s["id"] for s in mo.list_shorts(target, work_id)}
             | {p.name for p in (target.work_dir(work_id) / "shorts").glob("sh*")}}
    plan = json.loads(json.dumps(theirs))
    rename: dict[str, dict[str, str]] = {kind: {} for kind in taken}
    for kind, items in (("moment", moments), ("idea", ideas), ("short", shorts)):
        for item in items:
            new = item["id"]
            while new in taken[kind]:
                new = mo.new_id(plan, kind)
            taken[kind].add(new)
            rename[kind][item["id"]] = new
    runs = {m.get("run") for m in moments} | {i.get("run") for i in ideas}
    for run in mine["runs"]:
        if run["id"] in runs:
            new = run["id"]
            while new in taken["run"]:
                new = mo.new_id(plan, "run")
            taken["run"].add(new)
            rename["run"][run["id"]] = new

    def moved(kind: str, value):
        return rename[kind].get(value, value) if value else value

    for moment in moments:
        moment["id"], moment["run"] = moved("moment", moment["id"]), moved("run", moment.get("run"))
        if moment.get("by") not in by and moment.get("status") == "saved":
            # a passage someone else kept (a development test, another author): offered, never imposed
            moment["status"] = "proposed"
            moment["note"] = (moment.get("note") or "") + " Brought along because an idea or a short of the director uses it."
        moment.setdefault("transferred", {"from": str(source.root), "at": st.now()})
    for idea in ideas:
        idea["id"], idea["run"], idea["short"] = moved("idea", idea["id"]), moved("run", idea.get("run")), moved("short", idea.get("short"))
        for clip in idea.get("clips") or []:
            clip["moment"] = moved("moment", clip["moment"])
    report = {"work": work_id, "title": target_work.get("title"), "moments": [m["id"] for m in moments], "ideas": [i["id"] for i in ideas],
              "shorts": [], "renamed": {k: v for k, v in rename.items() if any(a != b for a, b in v.items())}, "skipped": skipped,
              "sources": 0, "renders": 0, "files": 0}
    if dry_run:
        report["shorts"] = [moved("short", s["id"]) for s in shorts]
        return report

    staging = target.work_dir(work_id) / "shorts" / f".incoming-{uuid.uuid4().hex[:6]}"
    rerender = []
    try:
        for short in shorts:
            new_id = moved("short", short["id"])
            for clip in short.get("clips") or []:
                source_id = str(clip.get("source") or "")
                there = mo.sources_dir(target, work_id) / source_id
                if not source_id or there.is_dir() or (staging / "sources" / source_id).is_dir():
                    continue  # the same stretch of the same mix: one source for every short (content-named)
                for path in (mo.sources_dir(source, work_id) / source_id).iterdir():
                    if path.is_file():
                        copy = staging / "sources" / source_id / path.name
                        if path.suffix == ".wav":
                            st.link_or_copy(path, copy)  # immutable audio: a link costs no space
                        else:
                            copy.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(path, copy)
                        if _sha(path) != _sha(copy):
                            raise st.CreatorError(f"source {source_id}/{path.name} differs after copying.", 500)
                        report["files"] += 1
                report["sources"] += 1
            document = json.loads(json.dumps(short))
            document.update(id=new_id, from_idea=moved("idea", short.get("from_idea")), transferred={"from": str(source.root), "id": short["id"], "at": st.now()})
            for clip in document.get("clips") or []:
                clip["moment"] = moved("moment", clip.get("moment"))
            folder = staging / "shorts" / new_id
            renders = document.get("renders") or []
            if new_id == short["id"]:
                origin = mo.short_dir(source, work_id, short["id"]) / "cuts"
                keep = [r for r in renders if r is renders[-1] or ex_exported(origin / r["id"])]
                for record in keep:
                    for path in (origin / record["id"]).rglob("*"):
                        if path.is_file():
                            copy = folder / "cuts" / record["id"] / path.relative_to(origin / record["id"])
                            if path.suffix.lower() in {".wav", ".mp3", ".mp4"}:
                                st.link_or_copy(path, copy)
                            else:
                                copy.parent.mkdir(parents=True, exist_ok=True)
                                shutil.copy2(path, copy)
                            if _sha(path) != _sha(copy):
                                raise st.CreatorError(f"{short['id']}/{record['id']}/{path.name} differs after copying.", 500)
                            report["files"] += 1
                    report["renders"] += 1
                document["renders"] = keep
            else:
                document["renders"], document["next_cut"] = [], 1
                rerender.append(new_id)
            st.atomic_write(folder / "short.json", json.dumps(document, ensure_ascii=False, indent=1))
            report["shorts"].append(new_id)
        # into place: sources first, then the shorts, then the document that names them
        (mo.sources_dir(target, work_id)).mkdir(parents=True, exist_ok=True)
        for item in sorted((staging / "sources").iterdir()) if (staging / "sources").is_dir() else []:
            item.rename(mo.sources_dir(target, work_id) / item.name)
        for item in sorted((staging / "shorts").iterdir()) if (staging / "shorts").is_dir() else []:
            item.rename(target.work_dir(work_id) / "shorts" / item.name)
        shutil.rmtree(staging, ignore_errors=True)

        def merge(data: dict) -> None:
            data["moments"].extend(moments)
            data["ideas"].extend(ideas)
            data["runs"] = [*data["runs"], *[{**r, "id": moved("run", r["id"])} for r in mine["runs"] if r["id"] in rename["run"]]][-40:]
            for kind, prefix in ID_PREFIX.items():
                used = [int(x[len(prefix):]) for x in taken[kind] if x.startswith(prefix) and x[len(prefix):].isdigit()]
                data[f"next_{kind}"] = max(int(data.get(f"next_{kind}") or 1), max(used, default=0) + 1)

        mo.change(target, work_id, merge)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    target.log(work_id, "moments.transferred", {"from": str(source.root), "moments": len(moments), "ideas": len(ideas), "shorts": report["shorts"]},
               by="system")
    # opened as the Creator opens them: every moment anchored, every short's recordings and renders present
    data = mo.load(target, work_id)
    parts = {p: part(target, parts_there, p) for p in {m["part"] for m in data["moments"]}}
    problems = [f"moment {m['id']}: {d['anchor']}" for m in data["moments"] if (d := mo.describe(target, target.work(work_id), parts, m))["anchor"] != "ok"]
    for short_id in report["shorts"]:
        document = mo.read_short(target, work_id, short_id)
        for clip in document.get("clips") or []:
            if mo.read_source(target, work_id, clip.get("source")) is None:
                problems.append(f"short {short_id}: the recording of clip {clip['id']} is missing")
        for record in document.get("renders") or []:
            if not (mo.short_dir(target, work_id, short_id) / "cuts" / record["id"] / "master.wav").is_file():
                problems.append(f"short {short_id}: render {record['id']} is missing")
    report.update(rerender=rerender, problems=problems)
    return report


ID_PREFIX = {"moment": "m", "idea": "i", "run": "r", "short": "sh"}


def ex_exported(directory: Path) -> bool:
    out = directory / "exports"
    return out.is_dir() and any(path.is_file() for path in out.iterdir())


def main(argv: list[str]) -> int:
    if argv[:1] == ["moments"] and len(argv) >= 4:
        report = copy_moments(Path(argv[1]), Path(argv[2]), argv[3], dry_run="--dry-run" in argv)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0
    if len(argv) < 3:
        print(__doc__)
        return 2
    report = copy_work(Path(argv[0]), Path(argv[1]), argv[2], dry_run="--dry-run" in argv)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
