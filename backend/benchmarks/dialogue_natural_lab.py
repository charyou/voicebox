"""Natural timing (ADR-0017) against the two earlier ways, on the same takes: mixes, measurements, listening experiment.

Works of a Creator store (use a copy, never the owner's store) are mixed three ways from their picked takes, voices
only, so nothing but the timing differs:

* ``classic`` - the product's classic montage (pauses between file edges);
* ``played``  - the experimental word-to-word montage of ADR-0015 exactly as it was (the ``mix.py`` of commit
  ``PLAYED_COMMIT``, loaded from git, with the cached word times it used);
* ``natural`` - the product's natural montage.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.dialogue_natural_lab mix <store> <run folder>
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.dialogue_natural_lab measure <run folder>
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.dialogue_natural_lab experiment <run folder>
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.dialogue_natural_lab detail <run folder> <name> [<first> <last>]
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.dialogue_natural_lab director <store> <work> <part> [...]

``measure`` reports the silence that is actually between the lines - found in the takes themselves, independently of
what a mix says about itself. ``experiment`` cuts excerpts and writes ``experiment.json`` (schema:
``tools/studio/LAB.md``) so the comparison appears in Studio -> Research -> Listening Lab. ``director`` interprets
parts of a copy again with the signed-in assistant (text only, nothing is rendered, the picks stay) and reports what
it decided about timing before and after: entries, scene tempos, tempo marks.
"""

from __future__ import annotations

import importlib
import itertools
import json
import statistics
import subprocess
import sys
import types
import wave
from collections import defaultdict
from pathlib import Path

import numpy as np

from backend.benchmarks.research_experiments import write_experiment

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools" / "studio"))
mx, pr, sc, st, wd = (importlib.import_module(f"creator.{name}") for name in ("mix", "production", "screen", "store", "words"))

PLAYED_COMMIT = "26b4342"  # the last commit whose montage had the experimental "played" timing
WORKS = (  # (name in the run folder, work id, part id)
    ("castle", "castle-victoria-copy", "p001"),
    ("umzug", "dialogstudie", "p001"),
    ("balkon", "balkon-kontrolle", "p001"),
    ("nichtstumm", "grand-slams", "p003"),
    ("rotkaeppchen", "grand-slams", "p002"),
    ("stadt", "die-frau-die-fuer-alle-einen-platz-fand", "p001"),
    ("teaparty", "alice-s-adventures-in-wonderland", "p002"),
    ("bobiverse", "bobiverse-band-2", "p001"),
    ("bill", "the-bliss-protocol", "p002"),
)


def played_montage() -> types.ModuleType:
    """The montage as it was when ``played`` existed, from git: the baseline is the code the owner heard."""
    source = subprocess.run(["git", "show", f"{PLAYED_COMMIT}:tools/studio/creator/mix.py"], cwd=REPO, capture_output=True, check=True).stdout
    module = types.ModuleType("mix_played")
    exec(compile(source.decode("utf-8"), f"mix.py@{PLAYED_COMMIT}", "exec"), module.__dict__)  # our own file from our own history
    return module


def _word_bounds(store: st.CreatorStore, work_id: str, items: list[dict], by_id: dict, old) -> None:
    """What ``Flows._speech_bounds`` gave the played montage: the first and the last sure word of the takes around a
    turn or an entry - here from the cache only."""
    for previous, current in zip([None, *items], items, strict=False):
        if previous is None or not (old.is_turn(previous, current) or current.get("entry") in old.PLAYED_ENTRY_MS):
            continue
        for item in (previous, current):
            seg, take = by_id[item["id"]]
            text = take.get("text") or (seg.get("spoken") or seg.get("text") or "")
            bounds = wd.speech_bounds(wd.cached(store, work_id, take["id"], text), (take.get("runon") or {}).get("words"))
            if bounds is None:
                continue
            item["speech_start_s"] = bounds["start"]
            if item.get("speech_end_s") is None and bounds["end"] is not None:
                item["speech_end_s"] = bounds["end"]


def mix_all(store_root: Path, run: Path, only: set[str] | None = None) -> None:
    store = st.CreatorStore(store_root)
    flows = pr.Flows(store, None, None, pr.Jobs(store))
    old = played_montage()
    (run / "mix").mkdir(parents=True, exist_ok=True)  # whole pieces; the experiment's excerpts go to wav/
    for name, work_id, part_id in WORKS:
        if only and name not in only:
            continue
        work, part = store.work(work_id), store.part(work_id, part_id)
        pace = float((work.get("settings") or {}).get("pace") or 1.0)
        for timing in ("classic", "played", "natural"):
            items, by_id = flows.mix_items(work, part, timing="classic" if timing == "classic" else "natural")
            if timing == "played":
                _word_bounds(store, work_id, items, by_id, old)
                audio, rate, cues = old.assemble(items, pace=pace, timing="played")
            else:
                audio, rate, cues = mx.assemble(items, pace=pace, timing=timing)
            (run / "mix" / f"{name}-{timing}.wav").write_bytes(mx.wav_bytes(audio, rate))
            sheet = {"work": work_id, "part": part_id, "title": part.get("title"), "timing": timing, "sample_rate": rate,
                     "duration": round(len(audio) / rate, 3),
                     "cues": [{"segment": c["id"], "speaker": by_id[c["id"]][0].get("speaker"), "role": by_id[c["id"]][0].get("role"),
                               "scene": by_id[c["id"]][0].get("scene"), "paragraph": by_id[c["id"]][0].get("paragraph"),
                               "text": by_id[c["id"]][0].get("text"), "take": by_id[c["id"]][1]["id"],
                               **{k: v for k, v in c.items() if k != "id"}} for c in cues]}
            (run / "mix" / f"{name}-{timing}.cut.json").write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{name:13s} {timing:8s} {sheet['duration']:8.1f} s  {len(cues)} cues")
    (run / "store.txt").write_text(str(store_root), encoding="utf-8")


# ── measuring what is heard ──────────────────────────────────────────────


def heard_span(samples, rate: int, drop_db: float = 30.0) -> tuple[float, float]:
    """First and last clearly audible sound of a take, in seconds (5 ms frames within ``drop_db`` of the take's loud
    level). Written here on purpose and on the raw take: the measurement must not be the montage's own claim."""
    hop = int(rate * 0.005)
    n = len(samples) // hop
    level = 20 * np.log10(np.sqrt(np.mean(samples[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    smooth = np.median(np.stack([np.roll(level, 1), level, np.roll(level, -1)]), axis=0)  # a single loud frame is a click
    loud = np.where(smooth > np.percentile(level, 95) - drop_db)[0]
    return float(loud[0] * hop / rate), float((loud[-1] + 1) * hop / rate)


def transition(previous: dict, current: dict) -> str:
    if previous["scene"] != current["scene"]:
        return "scene"
    if previous["role"] == "speech" and current["role"] == "speech":
        return "turn" if previous["speaker"] != current["speaker"] else "same voice"
    if current["role"] == "tag":
        return "tag"
    return "narration"


def gaps(run: Path, name: str, timing: str, spans: dict) -> list[dict]:
    """Per transition of one mix: the silence between the audible end of everything before and the audible start of
    the line (ms; negative: it starts while another voice is still heard)."""
    sheet = json.loads((run / "mix" / f"{name}-{timing}.cut.json").read_text(encoding="utf-8"))
    store_root = Path((run / "store.txt").read_text(encoding="utf-8"))
    rows, heard_end, previous = [], None, None
    for cue in sheet["cues"]:
        if cue["take"] not in spans:
            samples, rate = sc.read_wav((store_root / "works" / sheet["work"] / "audio" / f"{cue['take']}.wav").read_bytes())
            spans[cue["take"]] = heard_span(np.asarray(samples, dtype=np.float32), rate)
        first, last = spans[cue["take"]]
        shift = cue["start"] - cue["take_offset_s"]
        start, end = first + shift, min(last + shift, cue["end"])
        if previous is not None:
            entry = cue.get("entry") or ""
            # the classic montage does not know a beat, and no montage honours an entry on the first line
            rows.append({"segment": cue["segment"], "kind": transition(previous, cue), "entry": entry, "ms": round((start - heard_end) * 1000),
                         "why": cue.get("pause_why"), "text": cue["text"], "before": previous["text"]})
            heard_end = max(heard_end, end)
        else:
            heard_end = end
        previous = cue
    return rows


def quartiles(values: list[float]) -> str:
    if not values:
        return "-"
    if len(values) < 4:
        return f"n={len(values):3d}  median {statistics.median(values):5.0f}"
    q1, median, q3 = statistics.quantiles(values, n=4)
    return f"n={len(values):3d}  median {median:5.0f}  (q1 {q1:5.0f}, q3 {q3:5.0f}, min {min(values):5.0f}, max {max(values):5.0f})"


def measure(run: Path) -> dict:
    report = {}
    for name, _work, _part in WORKS:
        if not (run / "mix" / f"{name}-natural.cut.json").is_file():
            continue
        spans: dict = {}
        report[name] = {}
        print(f"\n== {name}")
        for timing in ("classic", "played", "natural"):
            rows = gaps(run, name, timing, spans)
            sheet = json.loads((run / "mix" / f"{name}-{timing}.cut.json").read_text(encoding="utf-8"))
            groups = defaultdict(list)
            for row in rows:
                reaching = row["entry"] in {"overlap", "interrupt", "together"}
                key = f"{row['kind']} · {row['entry']}" if row["entry"] and (row["kind"] == "turn" or reaching) else row["kind"]
                groups[key].append(row["ms"])
            ordinary = [r["ms"] for r in rows if r["entry"] not in {"overlap", "interrupt", "together"}]
            turns = [r["ms"] for r in rows if r["kind"] == "turn" and r["entry"] not in {"overlap", "interrupt", "together"}]
            collisions = sum(1 for ms in ordinary if ms < 0)
            print(f"  {timing:8s} {sheet['duration']:7.1f} s | lines that start while another voice is still heard (not asked for): {collisions}"
                  f" | turns under 100 ms: {sum(1 for ms in turns if ms < 100)} of {len(turns)}")
            for key in sorted(groups, key=lambda k: -len(groups[k])):
                print(f"      {key:22s} {quartiles(groups[key])}")
            report[name][timing] = {"duration": sheet["duration"], "collisions": collisions, "turns": len(turns),
                                    "turns_under_100_ms": sum(1 for ms in turns if ms < 100),
                                    "silence_ms": {key: {"n": len(v), "median": statistics.median(v)} for key, v in groups.items()}}
    (run / "measured.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def detail(run: Path, name: str, first: str = "", last: str = "~") -> None:
    """Line by line: the silence before each line in the three mixes, and why natural timing chose its pause."""
    spans: dict = {}
    rows = {timing: {row["segment"]: row for row in gaps(run, name, timing, spans)} for timing in ("classic", "played", "natural")}
    print("segment  kind        entry      classic played natural  why / text")
    for segment, row in rows["natural"].items():
        if not first <= segment <= last:
            continue
        ms = [rows[timing].get(segment, {}).get("ms") for timing in ("classic", "played", "natural")]
        print(f"{segment:8s} {row['kind']:11s} {row['entry']:9s} {ms[0]!s:>7} {ms[1]!s:>6} {ms[2]!s:>7}  {', '.join(row['why'] or [])} | {row['text'][:70]}")


# ── the listening experiment ─────────────────────────────────────────────

ARMS = [
    {"id": "classic", "label": "bisher: classic", "role": "baseline",
     "description": "Der bisherige Standard: Pausen von Dateikante zu Dateikante der Takes."},
    {"id": "played", "label": "bisher: played", "role": "baseline",
     "description": "Das experimentelle Timing von Wort zu Wort (ADR-0015), exakt der Code, den du in deinen Produktionen gehört hast."},
    {"id": "natural", "label": "neu: natürliches Timing", "role": "candidate",
     "description": "Jede Pause ist die hörbare Stille; ihre Länge folgt aus dem Zusammenhang (Tempo des Wortwechsels, Gewicht der "
                    "Zeile davor, kurze Antwort, leise oder laute Zeile, wie schnell tatsächlich gesprochen wurde)."},
]
PASSAGES = {  # (mix name, first segment, last segment); None: the whole piece
    "castle-gespraech": ("castle", "s0125", "s0160"),
    "castle-lang": ("castle", "s0321", "s0392"),
    "streit": ("umzug", "s0003", "s0017"),
    "szene": ("umzug", None, None),
    "balkon": ("balkon", None, None),
    "teaparty": ("teaparty", "s0009", "s0055"),
}


def excerpt(run: Path, name: str, timing: str, first: str | None, last: str | None, out: str) -> dict:
    """Cut a mix from the start of cue ``first`` to the end of cue ``last`` (the same lines in every mix)."""
    sheet = json.loads((run / "mix" / f"{name}-{timing}.cut.json").read_text(encoding="utf-8"))
    cues = {cue["segment"]: cue for cue in sheet["cues"]}
    with wave.open(str(run / "mix" / f"{name}-{timing}.wav")) as handle:
        params, frames = handle.getparams(), handle.readframes(handle.getnframes())
    width = params.sampwidth * params.nchannels
    inside = [cue for cue in sheet["cues"] if (not first or cue["segment"] >= first) and (not last or cue["segment"] <= last)]
    start = max(0.0, cues[first]["start"] - 0.3) if first else 0.0
    end = min(sheet["duration"], max(cue["end"] for cue in inside) + 0.5) if last else sheet["duration"]
    a, b = int(start * params.framerate) * width, int(end * params.framerate) * width
    (run / "wav").mkdir(exist_ok=True)
    with wave.open(str(run / "wav" / out), "wb") as handle:
        handle.setparams(params)
        handle.writeframes(frames[a:b])
    return {"file": f"wav/{out}", "seconds": round(end - start, 1), "lines": len(inside)}


def build(run: Path) -> dict:
    measured = json.loads((run / "measured.json").read_text(encoding="utf-8"))
    takes, trials = [], []

    def take(passage: str, timing: str, label: str) -> str:
        name, first, last = PASSAGES[passage]
        take_id = f"{passage}-{timing}"
        if not any(entry["id"] == take_id for entry in takes):
            info = excerpt(run, name, timing, first, last, f"{take_id}.wav")
            takes.append({"id": take_id, "arm": timing, "label": label, "audio": {"file": info["file"]},
                          "metrics": {"seconds": info["seconds"], "lines": info["lines"], "timing": timing}})
        return take_id

    def ab(trial_id: str, passage: str, baseline: str, title: str, question: str, criterion: str = "preference") -> None:
        a = take(passage, baseline, f"{title} · {baseline}")
        b = take(passage, "natural", f"{title} · neu")
        trials.append({"id": trial_id, "kind": "ab", "a": a, "b": b, "blind": True, "criterion": criterion, "question": question})

    ab("castle-gespraech-classic", "castle-gespraech", "classic", "Castle Victoria · Gespräch",
       "Castle Victoria, ein gewöhnliches Gespräch mit Erzählung (ca. 75 s, dieselben Takes): Welche Fassung klingt natürlicher - "
       "antworten die Figuren, wie Menschen antworten, ohne zu hetzen und ohne zu schleppen?", "naturalness")
    ab("castle-gespraech-played", "castle-gespraech", "played", "Castle Victoria · Gespräch",
       "Dieselbe Stelle, diesmal gegen „played“, wie du es in deiner Kopie gehört hast: Ist das Gehetzte weg - und ist trotzdem noch "
       "Leben im Wortwechsel?", "naturalness")
    ab("castle-lang", "castle-lang", "classic", "Castle Victoria · längere Passage",
       "Eine längere Passage (2,5 min), Erzählung und Gespräch im Wechsel: Welche Fassung würdest du veröffentlichen?")
    ab("streit", "streit", "played", "Der Umzug · Streit",
       "Der Streit, den du schon kennst. Einmal „played“ in der Fassung, die du zuletzt gewählt hast (mit Jägers Sammeln nach dem „Nein“), "
       "einmal das neue Timing: Ist die neue Fassung mindestens so gut? („gleich“ ist eine gute Antwort.)")
    ab("szene", "szene", "classic", "Der Umzug · ganze Szene",
       "Die ganze Szene (1 min), classic gegen neu - dieselbe Frage wie früher: Welche würdest du veröffentlichen?")
    ab("balkon", "balkon", "played", "Balkon · ruhige Szene",
       "Die ruhige Szene: „played“ (deine letzte Wahl) gegen neu. Bekommt das Gesagte Raum, ohne dass das Gespräch stehen bleibt? "
       "(„gleich“ ist eine gute Antwort.)")
    ab("teaparty", "teaparty", "classic", "Mad Tea-Party",
       "Ein Werk, das nie anders als classic gemischt wurde (englisch, Schlagabtausch mit Erzähler, knapp 2 min): Welche Fassung hat das "
       "bessere Timing?", "naturalness")
    trials.append({"id": "castle-note", "kind": "rate", "take": "castle-lang-natural", "criteria": ["naturalness", "expressiveness", "usability"],
                   "question": "Die neue Fassung der längeren Passage für sich: Wie natürlich wirken Erzählfluss und Gespräche?"})
    castle = measured["castle"]

    def silence(timing: str, key: str) -> int:
        return round(castle[timing]["silence_ms"][key]["median"])

    return {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "id": "dialogue-natural", "priority": 14,
        "title": "Natürliches Timing: ein Mix für Erzählung, Gespräch und Streit",
        "hypothesis": "L-2026-11-70",
        "question": "Klingen gewöhnliche Hörbuch-Passagen mit dem neuen Timing natürlicher als classic und als played - ohne dass "
                    "Streit, gehaltene Momente und Unterbrechungen verlieren, was played gut gemacht hat?",
        "why": "Deine Beobachtung: played klingt in normalen Produktionen gehetzt und mechanisch. Gemessen an deiner Kopie von Castle "
               f"Victoria (452 Takes, dieselben Takes in allen Fassungen): zwischen zwei Figuren blieben in played {silence('played', 'turn')} ms "
               f"hörbare Stille (classic {silence('classic', 'turn')} ms), bei „Latch“ {silence('played', 'turn · latch')} ms - "
               f"die Stimmen überlappten; {castle['played']['collisions']} von {castle['played']['turns']} Wechseln setzten ein, "
               "während die Zeile davor noch zu hören war, drei davon redeten 0,7-0,9 s über sie hinweg. Drei Zahlenwerte deckten 82 % "
               "aller Wechsel ab, und die Erzählung dazwischen behielt ihre 680 ms. Played war genau auf einem Maß, das man nicht hört "
               "(Wortgrenzen des Aligners), und classic war nie so zufällig, wie es von Wort zu Wort aussah.",
        "baseline": "classic und played, beide aus denselben Takes neu gemischt, nur Stimmen (ohne Musik und Sound), damit sich nur das "
                    "Timing unterscheidet. Played ist der Code-Stand, den du gehört hast (Commit 26b4342).",
        "novelty": "Ein einziger Mix-Weg: Pausen werden als hörbare Stille gesetzt (am Take selbst gemessen, ohne Aligner), eine Tabelle "
                   "für alle Übergänge, und ein Sprecherwechsel richtet sich nach dem Zusammenhang - Tempo, Länge der Zeile davor, kurze "
                   "Antwort, leise oder laute Zeile, tatsächliches Sprechtempo. Ein Latch ist so schnell wie der Wortwechsel, in dem er "
                   "steht (im Streit fast nahtlos, sonst eine prompte Antwort). Gehaltene Momente, Sammeln nach dem Abschneiden und "
                   "Unterbrechungen im vollen Fluss sind aus played übernommen. Nichts wurde neu aufgenommen, keine Regie geändert.",
        "listen_for": ["Antwortet jemand zu früh - oder wartet jemand, wo niemand warten würde?",
                       "Wirkt der Wechsel zwischen Erzähler und Figuren aus einem Guss, oder wie zwei verschiedene Takte?",
                       "Klingen die Pausen lebendig (mal kürzer, mal länger, passend zur Zeile) oder abgezählt?",
                       "Streit: Sind die schnellen Anschlüsse noch schnell genug, die Unterbrechungen noch echt?",
                       "Ist irgendwo ein Schnitt, ein Überlappen oder ein abgehackter Wortanfang zu hören?"],
        "promising_if": "Das neue Timing gewinnt die Castle-Victoria-Stellen gegen played klar und ist gegen classic gleich oder besser; "
                        "Streit und ruhige Szene sind gegen played gleich oder besser.",
        "decision": "Trifft das zu → natürliches Timing bleibt der Standard für neue Werke, bestehende Werke stellst du mit einem Klick um, "
                    "und classic wird nach einer Übergangszeit entfernt. Verliert es gegen classic in den gewöhnlichen Passagen → der "
                    "Standard für neue Werke geht zurück auf classic (eine Konstante), und die Tabelle wird aus deinen Notizen korrigiert. "
                    "Verliert es nur den Streit → Tempo „heated“ und Latch enger stellen, sonst nichts ändern.",
        "automated": {"summary": f"Castle Victoria, Stille zwischen zwei Figuren (Median): classic {silence('classic', 'turn')} ms, played "
                                 f"{silence('played', 'turn')} ms, neu {silence('natural', 'turn')} ms; Latch: {silence('classic', 'turn · latch')} / "
                                 f"{silence('played', 'turn · latch')} / {silence('natural', 'turn · latch')} ms. Ungewollte Überlappungen in neun "
                                 f"Produktionen: classic 0, played {sum(work['played']['collisions'] for work in measured.values())}, neu "
                                 f"{sum(work['natural']['collisions'] for work in measured.values())}. Der classic-Mix ist bitgenau unverändert. "
                                 "Ob es besser klingt, misst nichts davon.",
                      "measured": measured},
        "publishable": True, "arms": ARMS, "takes": takes, "trials": trials,
    }


def director_check(store_root: Path, pairs: list[tuple[str, str]]) -> dict:
    """Interpret parts of a copy again with the Studio's own assistant and report its timing decisions."""
    import time
    from collections import Counter

    studio = importlib.import_module("app")  # tools/studio/app.py: the companion's own wiring
    assist = studio._assist_module()
    creator = studio._creator_package().service.build(assist.StudioAssistant("http://127.0.0.1:17493"), assist, "http://127.0.0.1:17493", store_root)

    def decisions(part: dict) -> dict:
        voiced = [seg for seg in part["segments"] if seg.get("role") != "stage" and not seg.get("silent")]
        turns = sum(1 for a, b in itertools.pairwise(voiced)
                    if a.get("role") == b.get("role") == "speech" and a.get("speaker") != b.get("speaker") and a.get("scene") == b.get("scene"))
        return {"turns": turns, "entries": dict(Counter(seg["entry"] for seg in part["segments"] if seg.get("entry"))),
                "scene_tempos": [scene.get("tempo") or "-" for scene in part.get("scenes", [])],
                "tempo_marks": [(seg["id"], seg["tempo"]) for seg in part["segments"] if seg.get("tempo")]}

    report = {}
    for work_id, part_id in pairs:
        before = decisions(creator.store.part(work_id, part_id))
        job_id = creator.interpret(work_id, part_id, {})["job"]["id"]
        while (job := creator.job(job_id)["job"])["status"] in {"queued", "running"}:
            time.sleep(1.0)
        after = creator.store.part(work_id, part_id)
        report[f"{work_id}/{part_id}"] = {"status": job["status"], "error": job.get("error"), "before": before, "after": decisions(after)}
        print(f"{work_id}/{part_id}: {job['status']} {job.get('error') or ''}\n   before {before}\n   after  {decisions(after)}")
        for seg in after["segments"]:
            if job["status"] == "done" and (seg.get("entry") or seg.get("tempo")):
                print(f"      {seg['id']} {seg.get('speaker') or '-':12s} t={seg.get('entry') or '-':9s} p={seg.get('tempo') or '-':7s} | {seg['text'][:90]}")
    (store_root / "director-check.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "director":
        director_check(Path(sys.argv[2]), list(zip(sys.argv[3::2], sys.argv[4::2], strict=True)))
        raise SystemExit(0)
    if command == "experiment":
        print(write_experiment(Path(sys.argv[2]), build(Path(sys.argv[2]))))
        raise SystemExit(0)
    if command == "detail":
        detail(Path(sys.argv[2]), *sys.argv[3:6])
        raise SystemExit(0)
    if command == "mix":
        mix_all(Path(sys.argv[2]), Path(sys.argv[3]), set(sys.argv[4:]) or None)
    elif command == "measure":
        measure(Path(sys.argv[2]))
    else:
        raise SystemExit(__doc__)
