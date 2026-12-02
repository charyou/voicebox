"""Director lab for moments (ADR-0019): the teaser editor of two contract versions on the same copies, side by side.

Each version is a ``moments.py``: ``v1`` as it is on ``main`` (``git show main:tools/studio/creator/moments.py``),
``v2`` the working tree (or any file given as ``name=path``). For every work and chapter the lab builds the version's
scouting prompt from the newest mix, asks the Studio's own assistant (the signed-in session; text only), checks the
answer with the version's own validation, then lets the version's ideas step turn the candidates into shorts - exactly
as ``MomentOps.find_moments`` does, but without writing to any store. Results and a report go to the run folder
(ignored: ``backend/tests/results/…``). Nothing is rendered; nothing is heard; a report is a reading aid, not a verdict.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.moments_director_lab run <store> <run folder> grand-slams alice-s-adventures-in-wonderland:p002 [--versions v1,v2] [--request "..."]
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.moments_director_lab report <run folder>
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools" / "studio"))


def _companion():
    studio = importlib.import_module("app")  # tools/studio/app.py: the companion's own wiring
    package = studio._creator_package()
    return studio, package


def load_version(name: str, source: str | None, folder: Path):
    """A ``moments.py`` as a module of the Creator package (its relative imports resolve to the package)."""
    _companion()
    if source is None:
        if name == "v1":
            text = subprocess.run(["git", "show", "main:tools/studio/creator/moments.py"], cwd=REPO, capture_output=True, text=True,
                                  encoding="utf-8", check=True).stdout
        else:
            text = (REPO / "tools" / "studio" / "creator" / "moments.py").read_text(encoding="utf-8")
    else:
        text = Path(source).read_text(encoding="utf-8")
    file = folder / f"moments_{name}.py"
    file.write_text(text, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(f"voicebox_studio_creator.moments_{name}", file)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def newest_mix(store, work_id: str, part: dict, mo):
    for record in sorted(reversed(part.get("cuts") or []), key=lambda r: bool(r.get("preview"))):
        sheet = mo.sheet(store.cut_dir(work_id, part["id"], record["id"]))
        if sheet:
            return record["id"], sheet
    return None


def run_one(mo, version: str, creator, work_id: str, part_ids: list[str] | None, request: str, length: dict | None) -> dict:
    director = importlib.import_module("voicebox_studio_creator.director")
    store = creator.store
    work = store.work(work_id)
    order = [entry["id"] for entry in work.get("parts", [])]
    part_ids = part_ids or [p for p in order if store.part(work_id, p).get("cuts")]
    parts = {p: store.part(work_id, p) for p in part_ids}
    tracks = [t for t in work.get("music") or [] if store.music_path(work_id, t).is_file()]
    result = {"version": version, "work": work_id, "title": work.get("title"), "parts": part_ids, "request": request, "length": length,
              "moments": [], "ideas": [], "problems": [], "replies": {}, "seconds": {}}
    found = []
    for part_id in part_ids:
        part = parts[part_id]
        mixed = newest_mix(store, work_id, part, mo)
        started = time.perf_counter()
        prompt, ids = mo.scout_prompt(director.work_context(work, part), work, part, mixed, request=request, length=length, saved=[], of=len(part_ids))
        reply = creator.assistant.json("moments", mo.SCOUT_INSTRUCTIONS, prompt, ("moments",))
        result["seconds"][part_id] = round(time.perf_counter() - started, 1)
        result["replies"][part_id] = reply
        moments, problems = mo.read_moments(reply, work, part, ids, mixed, existing=[])
        result["problems"] += [f"{part_id}: {p}" for p in problems]
        for k, moment in enumerate(moments, start=1):
            moment["id"] = f"{part_id}-m{k}"
            found.append(moment)
    if hasattr(mo, "text_key"):  # versions of one text propose the same lines twice: one moment per text (as the service does)
        seen, unique = set(), []
        for moment in found:
            key = mo.text_key(parts[moment["part"]], moment)
            if key in seen:
                result["problems"].append(f"{moment['part']}: “{moment.get('title')}” says what another moment says")
                continue
            seen.add(key)
            unique.append(moment)
        found = unique
    described = [mo.describe(store, work, parts, m) for m in found]
    for item in described:
        item["part_title"] = item.get("part_title") or work.get("title")
    pool = [c for c in described if c.get("anchor") == "ok" and (c.get("evidence") or {}).get("level") != "text"]
    if version != "v1":
        pool = sorted(pool, key=lambda c: -(c.get("strength") or 3))
    pool = pool[: getattr(mo, "MAX_CANDIDATES", 24)]
    if pool:
        reply = creator.assistant.json("moments", mo.IDEAS_INSTRUCTIONS, mo.ideas_prompt(director.work_context(work, None), pool, request=request,
                                                                                         length=length, tracks=tracks), ("ideas",))
        result["replies"]["ideas"] = reply
        ideas, problems = mo.read_ideas(reply, pool, tracks)
        result["problems"] += [f"ideas: {p}" for p in problems]
        by_id = {c["id"]: c for c in pool}
        for idea in ideas:
            clips = [{"moment": c["moment"], "title": by_id[c["moment"]].get("title"), "part": by_id[c["moment"]]["part"],
                      "seconds": c.get("seconds") or by_id[c["moment"]].get("seconds"), "partial": bool(c.get("from")), "transition": c.get("transition")}
                     for c in idea["clips"]]
            result["ideas"].append({**{k: idea.get(k) for k in ("title", "kind", "idea", "why", "hook", "music", "length_s")}, "clips": clips,
                                    "seconds": round(sum(c["seconds"] or 0 for c in clips) + 0.9 * max(0, len(clips) - 1), 1)})
    result["moments"] = [{**{k: m.get(k) for k in ("id", "part", "from", "to", "title", "kind", "form", "strength", "seconds", "opening", "payoff",
                                                     "hook", "why", "standalone", "spoiler")}, "quote": m.get("quote")} for m in described]
    return result


def run(store_root: Path, folder: Path, targets: list[str], versions: list[str], request: str = "", length: dict | None = None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    studio, package = _companion()
    assist = studio._assist_module()
    creator = package.service.build(assist.StudioAssistant("http://127.0.0.1:17493"), assist, "http://127.0.0.1:17493", store_root)
    if not creator.assistant.status().get("ready"):
        raise SystemExit("The assistant is not signed in.")
    modules = {}
    for spec in versions:
        name, _, source = spec.partition("=")
        modules[name] = load_version(name, source or None, folder)
    for target in targets:
        work_id, _, parts = target.partition(":")
        for name, mo in modules.items():
            out = folder / f"{work_id}{('-' + parts.replace(',', '+')) if parts else ''}.{name}.json"
            if out.is_file():
                print(f"{out.name}: kept from an earlier run", flush=True)
                continue
            started = time.perf_counter()
            result = run_one(mo, name, creator, work_id, [p for p in parts.split(",") if p] or None, request, length)
            out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{out.name}: {len(result['moments'])} moments, {len(result['ideas'])} ideas in {time.perf_counter() - started:.0f} s", flush=True)
    report(folder)


def _clock(seconds) -> str:
    if seconds is None:
        return "?"
    seconds = round(seconds)
    return f"{seconds // 60}:{seconds % 60:02d}"


def report(folder: Path) -> Path:
    """A side-by-side reading of every work: moments (length, form, strength, payoff) and ideas (length, clips)."""
    results: dict[str, dict[str, dict]] = {}
    for file in sorted(folder.glob("*.v*.json")):
        stem, version = file.stem.rsplit(".", 1)
        results.setdefault(stem, {})[version] = json.loads(file.read_text(encoding="utf-8"))
    lines = ["# Teaser editor: versions side by side", "", "Text only; nothing was rendered or heard. Beats = moments of 20 s or less.", ""]
    lines += ["| Work | Version | Moments | Beats (≤20 s) | Median moment | Ideas | Idea lengths |", "|---|---|---|---|---|---|---|"]
    for stem, versions in results.items():
        for version, result in sorted(versions.items()):
            seconds = [m["seconds"] for m in result["moments"] if m.get("seconds")]
            lines.append(f"| {stem} | {version} | {len(result['moments'])} | {sum(1 for s in seconds if s <= 20)} | "
                         f"{_clock(statistics.median(seconds)) if seconds else '-'} | {len(result['ideas'])} | "
                         f"{', '.join(_clock(i['seconds']) for i in result['ideas']) or '-'} |")
    for stem, versions in results.items():
        lines += ["", f"## {stem}", ""]
        for version, result in sorted(versions.items()):
            lines += [f"### {version}", "", "Moments:", ""]
            for m in sorted(result["moments"], key=lambda m: (m["part"], m["from"])):
                lines.append(f"- **{m['title']}** ({m['part']} {m['from']}-{m['to']}, {_clock(m.get('seconds'))}"
                             f"{', ' + m['form'] if m.get('form') else ''}{', strength ' + str(m['strength']) if m.get('strength') else ''}, {m.get('kind')})"
                             f"{' - payoff: ' + m['payoff'] if m.get('payoff') else ''}  ")
                lines.append(f"  {m.get('why') or ''}")
            lines += ["", "Ideas:", ""]
            for idea in result["ideas"]:
                clips = "; ".join(f"{c['title']} ({_clock(c['seconds'])}{', part of it' if c['partial'] else ''})" for c in idea["clips"])
                lines.append(f"- **{idea['title']}** ({idea['kind']}, {_clock(idea['seconds'])}) “{idea.get('hook') or ''}” - {clips}  ")
                lines.append(f"  {idea.get('idea') or ''} {idea.get('why') or ''}")
            if result["problems"]:
                lines += ["", "Set aside: " + "; ".join(result["problems"][:8])]
            lines.append("")
    out = folder / "report.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report: {out}")
    return out


def main(argv: list[str]) -> int:
    if argv[:1] == ["report"] and len(argv) == 2:
        report(Path(argv[1]))
        return 0
    if argv[:1] != ["run"] or len(argv) < 4:
        print(__doc__)
        return 2
    options = {"versions": "v1,v2", "request": ""}
    rest = []
    k = 1
    while k < len(argv):
        if argv[k].startswith("--") and k + 1 < len(argv):
            options[argv[k][2:]] = argv[k + 1]
            k += 2
        else:
            rest.append(argv[k])
            k += 1
    length = None
    if options.get("length"):
        low, high = options["length"].split("-")
        length = {"min": int(low), "max": int(high)}
    run(Path(rest[0]), Path(rest[1]), rest[2:], options["versions"].split(","), options["request"], length)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
