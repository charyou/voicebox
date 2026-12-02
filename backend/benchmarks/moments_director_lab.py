"""Director lab for moments (ADR-0019): the teaser editor of two contract versions on the same copies, side by side.

Each version is a ``moments.py``: ``v1`` as it is on ``main`` (``git show main:tools/studio/creator/moments.py``),
``v2`` the working tree (or any file given as ``name=path``). For every work and chapter the lab builds the version's
scouting prompt from the newest mix, asks the Studio's own assistant (the signed-in session; text only), checks the
answer with the version's own validation, then lets the version's ideas step turn the candidates into shorts - exactly
as ``MomentOps.find_moments`` does, but without writing to any store. Results and a report go to the run folder
(ignored: ``backend/tests/results/…``). A report is a reading aid, not a verdict.

``listen`` makes the ideas audible: every idea of the given results is rendered from the chapter mixes exactly as the
Creator renders a short (``moments.render``; read-only - nothing is written to the store, the stretches are read from
the mixes themselves), and the run becomes a listening experiment in Studio -> Research -> Listening Lab (schema:
``tools/studio/LAB.md``): one arm per version of the brief, one take per idea with what the director said about it.
A result of an earlier lab version is replayed from its stored answers with the brief it was made with (no call).
``stored:<work>:<idea>`` takes an idea already kept in the store (an earlier run of the product itself).

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.moments_director_lab run <store> <run folder> grand-slams alice-s-adventures-in-wonderland:p002 [--versions v1,v2] [--request "..."] [--length 30-60] [--scouts <version>]
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.moments_director_lab report <run folder>
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.moments_director_lab listen <store> <experiment folder> <result.json[@tag] | stored:<work>:<idea>[@tag]>...
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.moments_director_lab experiment <experiment folder>
"""

# ruff: noqa: RUF001 - the notes are German prose for the listener
from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import re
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


def run_one(mo, version: str, creator, work_id: str, part_ids: list[str] | None, request: str, length: dict | None,
            replies: dict | None = None) -> dict:
    """One version of the brief on one work. With ``replies`` (a stored run) nothing is asked: the answers are read again."""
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
        reply = replies[part_id] if replies is not None else creator.assistant.json("moments", mo.SCOUT_INSTRUCTIONS, prompt, ("moments",))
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
        reply = replies["ideas"] if replies is not None and "ideas" in replies else creator.assistant.json(
            "moments", mo.IDEAS_INSTRUCTIONS, mo.ideas_prompt(director.work_context(work, None), pool, request=request, length=length, tracks=tracks), ("ideas",))
        result["replies"]["ideas"] = reply
        ideas, problems = (mo.read_ideas(reply or {}, pool, tracks, length=length) if "length" in inspect.signature(mo.read_ideas).parameters
                           else mo.read_ideas(reply or {}, pool, tracks))
        result["problems"] += [f"ideas: {p}" for p in problems]
        by_id = {c["id"]: c for c in pool}
        for idea in ideas:
            clips = [{"moment": c["moment"], "title": by_id[c["moment"]].get("title"), "part": by_id[c["moment"]]["part"],
                      "seconds": c.get("seconds") or by_id[c["moment"]].get("seconds"), "partial": bool(c.get("from")), "transition": c.get("transition"),
                      "from": c.get("from"), "to": c.get("to")}
                     for c in idea["clips"]]
            result["ideas"].append({**{k: idea.get(k) for k in ("title", "kind", "use", "idea", "why", "hook", "music", "length_s")}, "clips": clips,
                                    "seconds": round(sum(c["seconds"] or 0 for c in clips) + 0.9 * max(0, len(clips) - 1), 1)})
    result["moments"] = [{**{k: m.get(k) for k in ("id", "part", "from", "to", "skip", "title", "kind", "form", "strength", "seconds", "opening",
                                                     "payoff", "hook", "echo", "why", "standalone", "spoiler")}, "quote": m.get("quote")} for m in described]
    result["full"] = True
    return result


def run(store_root: Path, folder: Path, targets: list[str], versions: list[str], request: str = "", length: dict | None = None,
        scouts: str | None = None) -> None:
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
            replies = None
            if scouts:
                earlier = json.loads((folder / f"{work_id}{('-' + parts.replace(',', '+')) if parts else ''}.{scouts}.json").read_text(encoding="utf-8"))
                replies = {k: v for k, v in earlier["replies"].items() if k != "ideas"}
            result = run_one(mo, name, creator, work_id, [p for p in parts.split(",") if p] or None, request, length, replies=replies)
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


# ── listening ─────────────────────────────────────────────────────────


def replay(creator, file: Path) -> dict:
    """A stored result with everything ``listen`` needs; an older one is read again from its answers with its own brief."""
    result = json.loads(file.read_text(encoding="utf-8"))
    if result.get("full"):
        return result
    mo = load_version(result["version"], str(file.parent / f"moments_{result['version']}.py"), file.parent)
    again = run_one(mo, result["version"], creator, result["work"], result["parts"], result.get("request") or "", result.get("length"),
                    replies=result["replies"])
    titles = [(i["title"], len(i["clips"])) for i in again["ideas"]]
    if titles != [(i["title"], len(i["clips"])) for i in result["ideas"]]:
        raise SystemExit(f"{file.name}: the replay does not give the stored ideas ({titles})")
    return again


def stored(creator, work_id: str, idea_id: str) -> dict:
    """An idea the store keeps (a run of the product itself) as a result of one idea."""
    data = creator_moments(creator).load(creator.store, work_id)
    idea = next(i for i in data["ideas"] if i["id"] == idea_id)
    run = next((r for r in data.get("runs") or [] if r["id"] == idea.get("run")), {})
    by_id = {m["id"]: m for m in data["moments"]}
    clips = [{**c, "moment": c["moment"], "title": by_id[c["moment"]].get("title"), "part": by_id[c["moment"]]["part"]} for c in idea["clips"]]
    return {"version": "v1", "work": work_id, "request": run.get("request") or "", "length": run.get("length"), "stored": idea_id, "full": True,
            "moments": [by_id[c["moment"]] for c in idea["clips"]], "ideas": [{**idea, "clips": clips}]}


def creator_moments(creator):
    return importlib.import_module("voicebox_studio_creator.moments")


def render_idea(creator, work_id: str, idea: dict, moments: dict[str, dict]) -> dict:
    """An idea heard as the Creator would build and render it (``create_short`` + ``render_short``), from the mixes
    themselves: no source is kept, no short is stored."""
    mo = creator_moments(creator)
    store = creator.store
    work = store.work(work_id)
    tracks = creator._tracks(work)
    track = idea.get("music") if idea.get("music") in tracks else None
    clips = []
    for k, raw in enumerate(idea["clips"]):
        moment = dict(moments[raw["moment"]])
        if raw.get("from") and raw.get("to"):
            part = store.part(work_id, moment["part"])
            inside = {s["id"] for s in mo.span(part, raw["from"], raw["to"])}
            moment.update({"from": raw["from"], "to": raw["to"], "skip": [s for s in moment.get("skip") or [] if s in inside]})
        clip = mo.new_clip(moment, k + 1)
        if k and raw.get("transition") in mo.TRANSITIONS:
            clip["transition"] = {"kind": raw["transition"], "ms": mo.TRANSITION_MS[raw["transition"]]}
            clip["transition_set"] = True
        if track or idea.get("music") == "none":
            clip["keep_music"] = False
        clips.append(clip)
    parts = creator._parts_of(work, [c["part"] for c in clips])
    short = mo.normalise_short({"schema": mo.SCHEMA, "id": "sh999", "title": idea.get("title") or "Short", "hook": idea.get("hook") or "",
                                "caption": "", "end_card": "", "format": "short", "target": None, "clips": clips,
                                "bed": {"track": track, "level": "low", "intro_s": 1.2 if track else 0.0, "outro_s": 2.5 if track else 0.0}},
                               parts, work)
    sources, readers = {}, {}
    for clip in short["clips"]:
        part = parts[clip["part"]]
        ids = mo.clip_ids(work, part, clip)
        mixed = mo.mix_for(store, work_id, part, ids)
        if mixed is None:
            raise SystemExit(f"{work_id}: no mix has {ids[0]}..{ids[-1]}")
        source = mo.from_mix(part, mixed[0], mixed[1], ids)
        clip["source"] = source["id"]
        sources[source["id"]] = source
        files, offset = mo.source_files(store, work_id, source)
        readers[source["id"]] = mo.Layers(files, source, offset)
    return mo.render(short, sources, readers, words_of=creator._words_of(work_id), tracks=tracks, load_track=creator._load_track(work_id))


def listen(store_root: Path, folder: Path, items: list[str]) -> list[dict]:
    """Render every idea of the given results into ``folder/wav``; returns one take per idea (for an experiment)."""
    studio, package = _companion()
    assist = studio._assist_module()
    creator = package.service.build(assist.StudioAssistant("http://127.0.0.1:17493"), assist, "http://127.0.0.1:17493", store_root)
    from voicebox_studio_creator import music as mu

    mo = creator_moments(creator)
    (folder / "wav").mkdir(parents=True, exist_ok=True)
    takes, heard = [], {}
    for item in items:
        item, _, tag = item.partition("@")  # "@tag" names a run with a request in the take ids
        if item.startswith("stored:"):
            _, work_id, idea_id = item.split(":")
            result = stored(creator, work_id, idea_id)
        else:
            result = replay(creator, Path(item))
        work = creator.store.work(result["work"])
        moments = {m["id"]: m for m in result["moments"]}
        asked = bool((result.get("request") or "").strip() or result.get("length"))
        for k, idea in enumerate(result["ideas"], start=1):
            arm = re.match(r"v\d+", result["version"]).group(0)
            # the same stretches proposed again by a later version are one take: it says who proposed it
            same = (result["work"], tuple((moments[c["moment"]]["part"], c.get("from") or moments[c["moment"]]["from"],
                                           c.get("to") or moments[c["moment"]]["to"]) for c in idea["clips"]))
            if same in heard:
                if f"again in {result['version']}" not in heard[same]["voice"]:
                    heard[same]["voice"] += f" · again in {result['version']}"
                continue
            name = "-".join(result["work"].split("-")[:2])[:20]
            take_id = f"{name}-{result['version']}{'-' + (tag or 'asked') if asked else ''}-{result.get('stored') or k}"
            made = render_idea(creator, result["work"], idea, moments)
            (folder / "wav" / f"{take_id}.wav").write_bytes(mu.wav_bytes(made["master"], mo.MASTER_RATE))
            lines = []
            for clip in idea["clips"]:
                moment = moments[clip["moment"]]
                facts = ", ".join(str(x) for x in (moment.get("form"), f"Stärke {moment['strength']}" if moment.get("strength") else None,
                                                   moment.get("kind")) if x)
                lines.append(f"„{moment.get('title')}“ ({facts}){' – ein Teil davon' if clip.get('from') else ''}"
                             + (f": {moment['why']}" if moment.get("why") else "") + (f" Pointe: {moment['payoff']}" if moment.get("payoff") else ""))
            note = " ".join(x for x in [f"Wunsch: „{result['request']}“." if (result.get("request") or "").strip() else "",
                                        f"Länge gewünscht: {result['length']['min']}-{result['length']['max']} s." if result.get("length") else "",
                                        idea.get("idea") or "", idea.get("why") or "",
                                        f"Headline: „{idea['hook']}“." if idea.get("hook") else "", "Momente: " + " · ".join(lines)] if x)
            takes.append({"id": take_id, "arm": arm, "work": work.get("title"), "work_id": result["work"], "asked": asked,
                          "label": f"{work.get('title')} · {idea.get('title')} · {_clock(made['duration'])}",
                          "voice": f"{result['version']}{' · mit Wunsch' if asked else ''} · {idea.get('kind')}{' · für ' + idea['use'] if idea.get('use') else ''}"
                                   f" · {len(idea['clips'])} Clip{'s' if len(idea['clips']) != 1 else ''}",
                          "note": note, "audio": {"file": f"wav/{take_id}.wav"},
                          "metrics": {"duration_s": round(made["duration"], 1), "lufs": made["qa"]["lufs"]}, "qa": made["qa"]["ok"]})
            heard[same] = takes[-1]
            print(f"{take_id}: {made['duration']:.1f} s, {made['qa']['lufs']} LUFS{'' if made['qa']['ok'] else ' - ' + '; '.join(made['qa']['problems'])}", flush=True)
    (folder / "takes.json").write_text(json.dumps(takes, ensure_ascii=False, indent=1), encoding="utf-8")
    return takes


DIRECTOR_ARMS = [
    {"id": "v1", "label": "Fassung 1 (Session 34)", "role": "baseline",
     "description": "Die Anweisung, mit der die Shorts in deinen Werken entstanden sind: ein Teaser-Redakteur ohne Begriff von Form oder "
                    "Stärke; „30–60 Sekunden sind üblich“. Mit Wunsch (Scrooge, Trailer) aus deinen Werken."},
    {"id": "v2", "label": "Fassung 2: Social-Media-Instinkt (Session 35)", "role": "candidate",
     "description": "Die stärkste Stelle zuerst: Pointe, Wiedererkennung, Performance; keine Längenvorgabe; „ein Beat von 8–15 Sekunden "
                    "schlägt 45 Sekunden, die erklären“. v2b/v2c: dieselbe Anweisung mit Korrekturen gegen Dubletten."},
    {"id": "v3", "label": "Fassung 3: kurz und lang (Session 36, jetzt im Studio)", "role": "candidate",
     "description": "Drei Arten Material gleichwertig: was sofort sitzt, was trägt (auch Erzählung), was neben anderem etwas Neues ergibt. "
                    "Jede Idee sagt, wofür sie taugt (Story, Feed, Hörprobe); eine gewünschte Länge gilt. v3: erster Versuch des "
                    "Ideen-Schritts (wählte nur Szenen); v3b/v3c: der jetzige Stand."},
]

# take ids follow listen(): <work>-<version>[-<tag>]-<n>; the trials ask what the comparison was for
DIRECTOR_TRIALS = [
    ("gs-ohren", "ab", ("grand-slams-v2b-2", "grand-slams-v3b-1"), ["preference"],
     "Grand Slams, die Rotkäppchen-Stelle („Sie haben aber große Ohren“): einmal nur der Wortwechsel (0:14), einmal die Szene mit "
     "Anlauf (0:44). Welche Fassung würdest du posten – bei welcher bleibt ein Fremder dran?"),
    ("castle-ballsaal", "ab", ("castle-victoria-v2-2", "castle-victoria-v3b-1"), ["preference"],
     "Castle Victoria, die Ballsaal-Erzählung in zwei Längen: 0:30 gegen 0:56. Was hält einen Fremden besser – der Kern oder das Ganze?"),
    ("alice-kurz-lang", "ab", ("alice-s-v2c-1", "alice-s-v3b-2"), ["preference"],
     "Alice, dasselbe Kapitel, zwei Vorschläge: eine kurze Pointe (0:13) und ein langer Wortwechsel (0:56). Welchen würdest du "
     "zuerst posten?"),
    ("gs-trailer", "ab", ("grand-slams-v1-trailer-i003", "grand-slams-v2c-trailer-1"), ["preference"],
     "Derselbe Wunsch – ein Trailer über alle drei Texte, 30–60 s –, zwei Fassungen des Directors (die zweite endet auf der "
     "Rotkäppchen-Pointe). Welcher macht neugieriger auf das Ganze?"),
    ("wl-tuer", "rate", "weihnachtslied-eine-v3b-3", ["pull", "usability"],
     "Weihnachtsgeschichte, „Durch die verschlossene Tür“ – fast anderthalb Minuten Spannung, die meiste Zeit Erzählung. Trägt "
     "das als Short, oder verliert es einen Fremden?"),
    ("wl-montage", "rate", "weihnachtslied-eine-v3-3", ["pull", "usability"],
     "Die einzige Montage, die ein Director ohne Wunsch vorgeschlagen hat: zwei Stellen, eine Haltung („Um keine Ausrede "
     "verlegen“). Ergibt das etwas Neues – oder sind es zwei Clips hintereinander?"),
    ("wl-hoerprobe", "rate", "weihnachtslied-eine-v3b-sample-1", ["pull", "fit"],
     "Wunsch: „Eine Hörprobe für den Buchhandel – Stimme, Welt und Ton des Buchs“. Fast 1:40, ruhig. Würdest du danach das Buch "
     "hören wollen?"),
    ("castle-acht", "rate", "castle-victoria-v2-1", ["pull", "usability"],
     "Ein Clip von 8 Sekunden („I Have Met You“). Kommt ein Fremder überhaupt an, bevor er vorbei ist?"),
]


def director_experiment(folder: Path) -> Path:
    """The listening experiment of the director's versions (Session 36): takes from ``listen``, trials for the open questions."""
    from backend.benchmarks.research_experiments import write_experiment

    takes = json.loads((folder / "takes.json").read_text(encoding="utf-8"))
    ids = {t["id"] for t in takes}
    trials = []
    for trial_id, kind, target, criteria, question in DIRECTOR_TRIALS:
        if kind == "ab":
            assert set(target) <= ids, (trial_id, target)
            trials.append({"id": trial_id, "kind": "ab", "a": target[0], "b": target[1], "blind": True, "criterion": criteria[0], "question": question})
        else:
            assert target in ids, (trial_id, target)
            trials.append({"id": trial_id, "kind": "rate", "take": target, "criteria": criteria, "question": question})
    seconds = sum(t["metrics"]["duration_s"] for t in takes)
    manifest = {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "id": "moments-director", "priority": 15,
        "title": "Director: Momente und Shorts – drei Fassungen zum Hören",
        "hypothesis": "L-2026-12-77",
        "question": "Welche Vorschläge des Directors machen einen Fremden neugierig – und halten ihn: die kurze Pointe, die Szene, die "
                    "lange Erzählung, die Montage? Und hat eine Fassung etwas verloren, das eine andere konnte?",
        "why": "Fassung 2 fand kurze, eigenständige Pointen (die Rotkäppchen-Stelle in 11 Sekunden), verlor aber Erzählung und längere "
               "Szenen – die Scrooge-Vorstellung, die du gut fandest, war eine Minute Erzählung. Fassung 3 soll beides finden und je nach "
               "Zweck empfehlen. Verglichen wurde bisher nur Text; ob etwas trägt, hört nur ein Mensch.",
        "baseline": "Fassung 1: die Shorts, wie sie in deinen Werken entstanden sind (dieselben Mixe).",
        "novelty": "Jeder Short ist aus denselben Kapitelmixen gerendert wie im Creator (gleiche Montage, Pegel um -14,5 LUFS); keine "
                   "Stimme neu aufgenommen. Bei jedem Take steht unter „Why this take“, was der Director dazu gesagt hat. Ein Short, den "
                   "mehrere Fassungen vorgeschlagen haben, steht nur einmal da („again in …“).",
        "listen_for": ["Bleibst du nach den ersten drei Sekunden dran – und warum (Pointe, Stimme, Bild, Frage)?",
                       "Lohnt das, was nach dem Einstieg kommt, das Dranbleiben – oder ist der Short nach der Pointe zu Ende?",
                       "Ist ein langer Short lang, weil er trägt, oder weil niemand gekürzt hat?",
                       "Versteht man ihn ohne das Buch?",
                       "Welche Art Short fehlt dir in einem Kapitel ganz?"],
        "promising_if": "Kurze und lange Vorschläge gewinnen jeweils dort, wo das Material sie trägt – und Fassung 3 hat beide im Angebot.",
        "decision": "Gewinnen die Szenen deutlich → Fassung 3 bleibt, Beats werden seltener vorgeschlagen. Gewinnen die Pointen deutlich → "
                    "die Auswahlregeln rücken wieder zu Fassung 2. Fällt die Montage durch → Montagen nur noch auf Wunsch. Deine Notizen "
                    "zu einzelnen Takes gehen direkt in die nächste Anweisung.",
        "automated": {"summary": f"{len(takes)} Shorts, {round(seconds / 60)} Minuten; jeder Render misst sich selbst (keine Stimme außerhalb "
                                 "der Zeilen, Pausen wie gesetzt, -14,2 bis -15,3 LUFS, True Peak unter -1 dBTP). Nichts davon sagt, ob ein "
                                 "Short trägt."},
        "publishable": False, "arms": DIRECTOR_ARMS,
        "takes": [{k: t[k] for k in ("id", "arm", "label", "voice", "note", "audio", "metrics")} for t in takes],
        "trials": trials,
    }
    return write_experiment(folder, manifest)


def main(argv: list[str]) -> int:
    if argv[:1] == ["experiment"] and len(argv) == 2:
        print(director_experiment(Path(argv[1])))
        return 0
    if argv[:1] == ["report"] and len(argv) == 2:
        report(Path(argv[1]))
        return 0
    if argv[:1] == ["listen"] and len(argv) >= 4:
        listen(Path(argv[1]), Path(argv[2]), argv[3:])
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
    run(Path(rest[0]), Path(rest[1]), rest[2:], options["versions"].split(","), options["request"], length, options.get("scouts"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
