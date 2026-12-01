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


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    report = copy_work(Path(argv[0]), Path(argv[1]), argv[2], dry_run="--dry-run" in argv)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
