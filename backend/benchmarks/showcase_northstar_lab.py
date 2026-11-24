"""Listening Lab experiments for the audio showcase "Achtzehn Sekunden" (``showcase_northstar``).

* ``ns25-showcase``        the finished pieces: full and short cut, ours against stock (blind), plus one rating each.
* ``ns25-showcase-lines``  line by line, level-matched: ours against stock on the lines where a delivery matters,
                           "is it still him" for the clone's four strong deliveries, and three method alternatives
                           the automatic selection could not decide by ear.

The clone of a real person never leaves this machine: both experiments are ``publishable: false``.
"""

from __future__ import annotations

import json
import shutil

from backend.benchmarks import research_lab as lab
from backend.benchmarks.research_experiments import write_experiment
from backend.benchmarks.research_experiments_s24 import level_match
from backend.benchmarks.showcase_northstar import BY_ID, CAST, LINES

PIECES_ID, LINES_ID = "ns25-showcase", "ns25-showcase-lines"
AB_LINES = {
    # line: what to listen for
    "L01": "Jule flüstert allein im Studio: Ist es ein echtes Flüstern, und ist es angenehm zu hören?",
    "L02": "Der erste Satz der Stimme: Welche klingt mehr nach Merz - und natürlicher?",
    "L08": "Empörung: Welche schreit wirklich - und bleibt dabei erkennbar dieselbe Stimme?",
    "L10": "Die Stimme bricht: Wo hörst du Schluchzen oder eine brechende Stimme?",
    "L13": "Der alte Erzähler lacht: Wo ist ein echtes Lachen, und wo ein vorgelesenes?",
    "L14": "Neun Sekunden: Welches Kichern ist echt?",
    "L15": "Die Stimme lacht zum ersten Mal: Welche Fassung überzeugt?",
    "L18": "Gute Nacht, Frau Zimmermann: Welche Fassung flüstert - und ist noch Merz?",
    "L20": "Der letzte Satz: Welche Fassung flüstert und sitzt als Pointe?",
}
IDENTITY_LINES = {"L08": "Schreien", "L10": "Schluchzen", "L15": "Lachen", "L18": "Flüstern"}
ALTERNATIVES = ("L08", "L10", "L18")


def build(args) -> None:
    run_dir = lab.RESULTS / args.name
    records = {r["id"]: r for r in json.loads((run_dir / "records.json").read_text(encoding="utf-8"))}
    selection = json.loads((run_dir / "selection.json").read_text(encoding="utf-8"))
    mix = json.loads((run_dir / "final" / "mix.json").read_text(encoding="utf-8"))
    assets = json.loads((run_dir / "assets.json").read_text(encoding="utf-8"))
    ours, stock = selection["ours"], selection["stock"]
    arms = [
        {"id": "ours", "label": "Unsere Verfahren", "role": "candidate", "method": "hybrid",
         "description": "Hybrid (CustomVoice→VoiceDesign t = 0,3): ICL, Regie auf Sprechervektoren, Lach- und Schluchz-Präfixe, "
                        "Flüstern über umgestimmte Referenz, gestapelte Referenzen."},
        {"id": "stock", "label": "Stock Qwen3-TTS 1.7B Base", "role": "baseline",
         "description": "Unverändertes Base über die offizielle qwen-tts-API (volles ICL aus denselben Referenzen), nur Textsignale; "
                        "gleich viele Kandidaten pro Zeile, dieselbe automatische Auswahl, dieselbe Montage."},
        {"id": "reference", "label": "Referenz", "role": "reference", "description": "Die Ausgangsreferenz des Profils."},
    ]
    methods = "; ".join(f"{line['id']} {ours[line['id']]['method']}" for line in LINES if line["id"] in ours)
    counts = (f"Kandidaten: ours {sum(p['candidates'] for p in ours.values())}, stock {sum(p['candidates'] for p in stock.values())}. "
              f"Zeilen, bei denen der gewählte Take das automatische Tor besteht: ours {sum(p['gate'] for p in ours.values())}/{len(ours)}, "
              f"stock {sum(p['gate'] for p in stock.values())}/{len(stock)}.")

    # ── the finished pieces ──────────────────────────────────────────────────────
    takes, trials = [], []
    for cut, label in (("full", "Vollversion"), ("short", "Short-Cut")):
        for version in ("ours", "stock"):
            entry = mix[f"{version}_{cut}"]
            takes.append({"id": f"{cut}-{version}", "arm": version, "label": f"{label} · {arms[0 if version == 'ours' else 1]['label']}",
                          "audio": {"file": entry["file"]}, "metrics": {"duration_s": entry["duration_s"]}})
        trials.append({"id": f"ab-{cut}", "kind": "ab", "a": f"{cut}-ours", "b": f"{cut}-stock", "criterion": "preference",
                       "question": f"{label}: Welche Fassung ist das stärkere Hörstück - Figuren, Gefühl, Timing, Wirkung?"})
    for version in ("ours", "stock"):
        trials.append({"id": f"rate-full-{version}", "kind": "rate", "take": f"full-{version}",
                       "criteria": ["expressiveness", "naturalness", "usability"],
                       "question": "Das ganze Stück: Wie lebendig, wie natürlich, wie vorzeigbar?"})
    pieces = {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "source": {"kind": "probe-run", "run": args.name},
        "id": PIECES_ID, "title": "Audio-Showcase „Achtzehn Sekunden“ - unsere Verfahren gegen Stock", "hypothesis": "North Star", "priority": 40,
        "question": "Trägt das Stück als Hörspiel - und wie deutlich ist der Unterschied zu einer sorgfältigen Stock-Umsetzung?",
        "why": "Erster integrierter Test aller Bausteine in einer echten Produktion: Pegel über Zeilen, wiederholte Ereignisse, "
               "Stimmdrift, Übergänge. Kein Take wurde vorab gehört; die Auswahl ist rein automatisch.",
        "baseline": "Dasselbe Skript mit unverändertem Qwen3-TTS 1.7B Base: volles ICL aus denselben Referenzen (Merz: dieselbe "
                    "Ausgangsreferenz), Lachen als Text, gleiche Kandidatenzahl, gleiche Auswahlregel, gleiche Montage.",
        "novelty": "Hybrid-ICL, gerichtete Vektoren, eigenes Lachen als Präfix, Schluchzen mit zwei Codebooks, Flüstern über eine "
                   "umgestimmte Referenz, gestapelte Referenzen für Schreien und Weinen im Klon.",
        "listen_for": ["Bleibt die Stimme über alle Lagen erkennbar Merz (ruhig, empört, weinend, lachend, flüsternd)?",
                       "Sind Lachen, Schluchzen und Flüstern echte Ereignisse oder vorgelesen?",
                       "Brüche: Pegelsprünge, Stimmwechsel einer Figur, abgeschnittene Wörter, unnatürliche Pausen.",
                       "Trägt die Pointe am Ende - und funktioniert das Stück ohne Bild?"],
        "promising_if": "Die Fassung mit unseren Verfahren wird als Stück bevorzugt und mindestens drei der vier starken Lagen des Klons überzeugen.",
        "decision": "Trägt es: Ereignis-Bausteine, Beispiel-Referenzen und Hybrid-ICL als experimentelle Methoden in den Produktpfad. "
                    "Trägt es nicht: die schwächsten Zeilen einzeln nacharbeiten (Zeilen-Experiment) statt neuer Raster.",
        "automated": {"summary": counts + " Methoden der gewählten Takes: " + methods},
        "publishable": False, "arms": arms[:2], "takes": takes, "trials": trials,
    }
    write_experiment(run_dir, pieces)

    # ── line by line ─────────────────────────────────────────────────────────────
    folder = lab.RESULTS / LINES_ID
    (folder / "wav").mkdir(parents=True, exist_ok=True)
    takes, trials = {}, []

    def take(record_id: str, arm: str, label: str) -> str:
        if record_id not in takes:
            record = records[record_id]
            takes[record_id] = {"id": record_id, "arm": arm, "label": label, "audio": {"file": record["wav"], "run": args.name},
                                "text": record["text"], "instruct": record.get("instruct"),
                                "metrics": {key: record.get(key) for key in ("wer", "identity", "f0_median", "voiced_ratio", "duration_s",
                                                                             "gender_score", "onset_event") if record.get(key) is not None}}
        return record_id

    shutil.copyfile(run_dir / "refs" / "merz.wav", folder / "wav" / "reference-merz.wav")
    for line_id, question in AB_LINES.items():
        who = CAST[BY_ID[line_id]["who"]][1]
        a = take(ours[line_id]["id"], "ours", f"{line_id} · {who} · {ours[line_id]['method']}")
        b = take(stock[line_id]["id"], "stock", f"{line_id} · {who} · Base ICL")
        trials.append({"id": f"ab-{line_id}", "kind": "ab", "a": a, "b": b, "criterion": "expressiveness", "question": question})
    for line_id, delivery in IDENTITY_LINES.items():
        trials.append({"id": f"merz-{line_id}", "kind": "rate", "take": ours[line_id]["id"], "reference": "reference-merz",
                       "criteria": ["identity", "expressiveness", "naturalness"],
                       "question": f"{delivery}: Ist das Ereignis da, und erkennst du die Stimme der Referenz noch?"})
    for line_id in ALTERNATIVES:
        other = ours[line_id].get("runner_up")
        if other and other in records:
            a = take(ours[line_id]["id"], "ours", f"{line_id} · gewählt · {ours[line_id]['method']}")
            b = take(other, "ours", f"{line_id} · Alternative · {records[other]['method']}")
            trials.append({"id": f"alt-{line_id}", "kind": "ab", "a": a, "b": b, "criterion": "preference",
                           "question": "Zwei unserer Verfahren für dieselbe Zeile: Welche Fassung gehört ins Stück?"})
    manifest = {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "source": {"kind": "probe-run", "run": args.name},
        "id": LINES_ID, "title": "„Achtzehn Sekunden“ Zeile für Zeile - wo liegt der Unterschied zu Stock?", "hypothesis": "North Star",
        "priority": 39,
        "question": "In welchen Zeilen bringen unsere Verfahren hörbar mehr als Stock - und bleibt der Klon unter starker Regie erkennbar?",
        "why": "Das Gesamtstück zeigt die Wirkung, die Zeilen zeigen die Ursache. Alle Takes sind pegelangeglichen.",
        "baseline": "Der automatisch gewählte Stock-Take derselben Zeile (Base ICL, gleiche Referenz).",
        "novelty": "Je Zeile das Verfahren, das im Stück gelandet ist; bei drei Zeilen zusätzlich die zweitbeste eigene Methode.",
        "listen_for": ["Ist das Ereignis da (Flüstern, Schreien, Schluchzen, Lachen) - ja oder nein?", "Erkennbarkeit des Klons gegen die Referenz.",
                       "„gleich“ ist eine erwartete Antwort bei den ruhigen Zeilen."],
        "promising_if": "Ereignis-Zeilen gehen klar an unsere Verfahren, und der Klon bleibt in mindestens drei von vier Lagen plausibel dieselbe Stimme.",
        "decision": "Zeilen, in denen eine Alternative gewinnt, werden über overrides.json ausgetauscht und das Stück neu gemischt.",
        "automated": {"summary": counts + " Ereignis-Assets: " + "; ".join(json.dumps(e, ensure_ascii=False) for e in assets.get("log", []))[:900]},
        "publishable": False, "arms": arms,
        "takes": [*takes.values(), {"id": "reference-merz", "arm": "reference", "label": "Referenz · Friedrich Merz 20 s (lokal)",
                                    "audio": {"file": "wav/reference-merz.wav"}}],
        "trials": trials,
    }
    reference = manifest["takes"].pop()  # the reference is not level-matched from the run folder
    level_match(manifest, folder)
    manifest["takes"].append(reference)
    write_experiment(folder, manifest)
    print(f"experiments: {PIECES_ID} ({len(pieces['trials'])} trials), {LINES_ID} ({len(trials)} trials)", flush=True)


# ── round 2: retakes after the owner's listening (2026-11-24) ─────────────────

RETAKES_ID = "ns25b-showcase-retakes"
RETAKE_LINES = {
    # line: (question, methods offered - at most this many takes each)
    "L08": ("Schreien: Ist es ein echter Schrei, stabil und ohne Artefakte - und noch Merz?",
            {"revoice_markus_b2": 2, "stack_screamhead": 1, "stack_shout_hard": 1}),
    "L10": ("Weinen: Hörst du echtes Schluchzen oder eine brechende Stimme, technisch sauber - und noch Merz?",
            {"revoice_jakob_b2": 2, "vec_sob16_r2": 1, "stackcry_sob16": 1, "stackcry": 1}),
}
LABELS = {
    "revoice_markus_b2": "Markus schreit die Zeile, umgestimmt mit 2 Codebooks", "revoice_markus_b3": "… umgestimmt mit 3 Codebooks",
    "stack_screamjakob": "Jakobs Schrei (umgestimmt) als Beispiel im Kontext", "stack_screamhead": "Markus: „Raus hier, sofort!“ (umgestimmt) als Beispiel",
    "stack_shout2": "zwei eigene Schrei-Takes als Beispiel", "stack_shout_hard": "eigener Schrei-Take als Beispiel, schärfere Regie",
    "stack_shout": "Runde 1 (eigener Schrei-Take als Beispiel)",
    "vec_sob16_r2": "gehörtes Rezept: Schluchz-Präfix voll + traurige Regie (Vektor)", "vec_sob4": "Schluchz-Präfix mit 4 Codebooks",
    "revoice_jakob_b2": "Jakob weint die Zeile, umgestimmt mit 2 Codebooks", "revoice_jakob_b3": "… umgestimmt mit 3 Codebooks",
    "stackcry_sob16": "Jakobs Weinen (umgestimmt) als Beispiel + Schluchz-Präfix", "stackcry": "Jakobs Weinen (umgestimmt) als Beispiel, ohne Präfix",
    "stackown_sob16": "eigener Wein-Take als Beispiel + Schluchz-Präfix",
}


def retakes(args) -> None:
    """Candidates for the two lines the owner wants redone, the new laugh against the old one, and the new cut."""
    run_dir = lab.RESULTS / args.name
    records = json.loads((run_dir / "records.json").read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in records}
    selection = json.loads((run_dir / "selection.json").read_text(encoding="utf-8"))
    mix = json.loads((run_dir / args.final / "mix.json").read_text(encoding="utf-8"))
    first_path = run_dir / "selection-v1.json"
    first = json.loads(first_path.read_text(encoding="utf-8")) if first_path.exists() else {}
    folder = lab.RESULTS / RETAKES_ID
    (folder / "wav").mkdir(parents=True, exist_ok=True)
    arms = [{"id": "retake", "label": "Neue Takes (Runde 2)", "role": "candidate", "method": "hybrid",
             "description": "Neue Verfahren und mehr Kandidaten nach deinem Feedback."},
            {"id": "round1", "label": "Runde 1", "role": "baseline", "description": "Der Take aus dem ersten Schnitt."},
            {"id": "piece", "label": "Das Stück", "role": "candidate", "description": "Fertige Schnitte."},
            {"id": "reference", "label": "Referenz", "role": "reference", "description": "Die Ausgangsreferenz des Profils."}]
    takes, trials, offered = {}, [], {}

    def take(record_id: str, arm: str, label: str) -> str:
        record = by_id[record_id]
        takes.setdefault(record_id, {"id": record_id, "arm": arm, "label": label, "audio": {"file": record["wav"], "run": args.name},
                                     "text": record["text"], "instruct": record.get("instruct"),
                                     "metrics": {key: record.get(key) for key in ("wer", "identity", "identity_after", "f0_median", "duration_s",
                                                                                  "max_gap_s", "speech_delay_s", "onset_event", "voiced_ratio")
                                                 if record.get(key) is not None}})
        return record_id

    for line_id, (question, methods) in RETAKE_LINES.items():
        offered[line_id] = []
        for method, count in methods.items():
            pool = sorted((r for r in records if r["experiment"] == "ours" and r.get("line") == line_id and r["method"] == method and r.get("gate")),
                          key=lambda r: r["score"])
            for record in pool[:count]:
                take(record["id"], "retake", f"{line_id} · {LABELS.get(method, method)} · Take {record['take']}")
                offered[line_id].append(record["id"])
        before = first.get("ours", {}).get(line_id, {}).get("id")
        if line_id == "L08" and before in by_id:  # the first cut's scream stays in the comparison ("louder, pleading")
            take(before, "round1", f"{line_id} · Runde 1 ({by_id[before]['method']})")
            offered[line_id].append(before)
        for number, record_id in enumerate(offered[line_id], start=1):
            trials.append({"id": f"cand-{line_id}-{number}", "kind": "rate", "take": record_id, "reference": "reference-merz",
                           "criteria": ["expressiveness", "naturalness", "identity"], "question": question})
    old = first.get("ours", {}).get("L15", {}).get("id")
    new = selection["ours"]["L15"]["id"]
    if old and old != new and old in by_id:
        trials.append({"id": "ab-L15", "kind": "ab", "a": take(new, "retake", "L15 · neu: nach Identität der ersten Wörter gewählt"),
                       "b": take(old, "round1", "L15 · Runde 1"), "criterion": "preference",
                       "question": "Lachen: In welcher Fassung klingen die ersten Wörter nach dem Lachen („Neun Sekunden!“) nach Merz?"})
    manifest = {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "source": {"kind": "probe-run", "run": args.name},
        "id": RETAKES_ID, "title": "„Achtzehn Sekunden“ Runde 2 - Schrei, Weinen, Lachen: welche Takes gehören ins Stück?", "hypothesis": "North Star",
        "priority": 41,
        "question": "Welche der neuen Takes für Schreien und Weinen sind echt, stabil und noch Merz - und hilft ein leiser Underscore dem Stück?",
        "why": "Dein Feedback: der Wein-Take war defekt, das Schreien nur „flehend lauter“, die ersten Wörter nach dem Lachen nicht Merz. "
               "Ob ein Schrei trägt oder bricht, hört kein Messwert - deshalb mehrere Kandidaten zur Auswahl.",
        "baseline": "Die Takes des ersten Schnitts.",
        "novelty": "Schauspiel per Vorführung (eine andere Stimme spielt die Zeile, die Performance wird auf die Zielstimme umgestimmt), "
                   "gehörte Takes anderer Stimmen als Beispiel im Kontext, das gehörte Wein-Rezept mit mehr Kandidaten, Defekt-Prüfungen in der Auswahl.",
        "listen_for": ["Bricht der Take irgendwo (Knacken, Rauschen, verschluckte Wörter)?", "Ist das Ereignis echt (Schrei, Schluchzen)?",
                       "Noch dieselbe Stimme wie die Referenz?", "Bewerte ruhig streng: der beste Take je Zeile wandert danach ins Stück."],
        "promising_if": "Je Zeile mindestens ein Take mit Natürlichkeit ≥ 4 und Ausdruck ≥ 4.",
        "decision": "Die Bewertungen werden mit `showcase_northstar feedback` in overrides.json übernommen; danach neuer Schnitt und neues Video.",
        "automated": {"summary": "Alle angebotenen Takes bestehen das automatische Tor (Text vollständig, Sprache beginnt nach dem Ereignis, kein Loch, "
                                 "Identität beim Schreien ≥ 0,45). Angeboten: " + "; ".join(f"{k} {len(v)}" for k, v in offered.items())},
        "publishable": False, "arms": arms, "takes": list(takes.values()), "trials": trials,
    }
    level_match(manifest, folder)
    shutil.copyfile(run_dir / "refs" / "merz.wav", folder / "wav" / "reference-merz.wav")
    manifest["takes"].append({"id": "reference-merz", "arm": "reference", "label": "Referenz · Friedrich Merz 20 s (lokal)",
                              "audio": {"file": "wav/reference-merz.wav"}})
    pieces = set()
    for key, label in (("ours_full", "Vollversion, neuer Schnitt"), ("ours_full-score", "Vollversion, neuer Schnitt mit Underscore"),
                       ("stock_full", "Vollversion Stock, neuer Schnitt")):
        if key in mix:  # finished pieces keep their own levels: copied next to the experiment, not level-matched
            take_id = key.replace("_", "-")
            shutil.copyfile(run_dir / mix[key]["file"], folder / "wav" / f"{take_id}.wav")
            manifest["takes"].append({"id": take_id, "arm": "piece", "label": label, "audio": {"file": f"wav/{take_id}.wav"},
                                      "metrics": {"duration_s": mix[key]["duration_s"]}})
            pieces.add(take_id)
    if {"ours-full", "ours-full-score"} <= pieces:
        manifest["trials"].append({"id": "ab-score", "kind": "ab", "a": "ours-full-score", "b": "ours-full", "criterion": "preference",
                                   "question": "Derselbe Schnitt mit und ohne leisen Underscore (ab der Wein-Zeile): Was trägt das Stück besser?"})
    if {"ours-full", "stock-full"} <= pieces:
        manifest["trials"].append({"id": "ab-piece", "kind": "ab", "a": "ours-full", "b": "stock-full", "criterion": "preference",
                                   "question": "Neuer Schnitt gegen Stock (vorläufig, bis deine Auswahl eingearbeitet ist): Welches Stück ist stärker?"})
    write_experiment(folder, manifest)
    print(f"experiment: {RETAKES_ID} ({len(manifest['trials'])} trials, offered {offered})", flush=True)


def feedback(args) -> None:
    """The owner's ratings of the retakes -> ``overrides.json`` (best take per line; naturalness counts most)."""
    run_dir = lab.RESULTS / args.name
    manifest = json.loads((lab.RESULTS / RETAKES_ID / "experiment.json").read_text(encoding="utf-8"))
    path = lab.REPO / "data" / "studio-lab" / "feedback" / f"{RETAKES_ID}.jsonl"
    if not path.exists():
        print("no feedback yet", flush=True)
        return
    latest: dict[tuple[str, str], object] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event.get("kind") in ("rating", "choice") and event.get("trial_id"):
            latest[(event["trial_id"], event.get("criterion") or "")] = event.get("value")
    overrides_path = run_dir / "overrides.json"
    overrides = json.loads(overrides_path.read_text(encoding="utf-8")) if overrides_path.exists() else {}
    best: dict[str, tuple[float, str]] = {}
    for trial in manifest["trials"]:
        if not trial["id"].startswith("cand-"):
            continue
        line_id = trial["id"].split("-")[1]
        values = {c: latest.get((trial["id"], c)) for c in ("naturalness", "expressiveness", "identity")}
        if not isinstance(values["naturalness"], (int, float)) or values["naturalness"] < 3:
            continue
        total = 1.5 * values["naturalness"] + sum(v if isinstance(v, (int, float)) else 3 for v in (values["expressiveness"], values["identity"]))
        if line_id not in best or total > best[line_id][0]:
            best[line_id] = (total, trial["take"])
    for line_id, (total, take_id) in best.items():
        overrides.setdefault("ours", {})[line_id] = take_id
        print(f"{line_id}: {take_id} (score {total})", flush=True)
    choice = latest.get(("ab-L15", "preference"))
    if isinstance(choice, str) and choice.startswith("ours-L15"):
        overrides.setdefault("ours", {})["L15"] = choice
        print(f"L15: {choice}", flush=True)
    overrides_path.write_text(json.dumps(overrides, indent=1), encoding="utf-8")
    print(f"overrides: {overrides}", flush=True)


# ── round 3: the final cut and the one open choice (2026-11-25) ───────────────

FINAL_ID = "ns25c-showcase-final"


def final(args) -> None:
    """The owner's idea for the scream line, built three ways, and the final cut with the quieter underscore."""
    import soundfile as sf

    from backend.benchmarks.showcase_northstar import _assemble

    run = lab.Run(args.name)
    run_dir = run.dir
    by_id = {r["id"]: r for r in run.records}
    selection = json.loads((run_dir / "selection.json").read_text(encoding="utf-8"))["ours"]
    overrides = json.loads((run_dir / "overrides.json").read_text(encoding="utf-8"))
    mix = json.loads((run_dir / args.final / "mix.json").read_text(encoding="utf-8"))
    folder = lab.RESULTS / FINAL_ID
    (folder / "wav").mkdir(parents=True, exist_ok=True)
    stammer = min((r for r in run.records if r["experiment"] == "ours" and r.get("line") == "L08a" and r["method"] == "icl_stammer" and r.get("gate")),
                  key=lambda r: r["score"], default=None)
    takes, trials = [], []

    def composite(take_id: str, label: str, ids: list[str], picks: dict) -> None:
        audio, sr, _cues = _assemble(run, picks, ids, sound_design=False, trims=overrides.get("trim", {}))
        sf.write(str(folder / "wav" / f"{take_id}.wav"), audio, sr, subtype="PCM_16")
        takes.append({"id": take_id, "arm": "line", "label": label, "audio": {"file": f"wav/{take_id}.wav"}})

    composite("L08-split", "„Eine Minute?!“ als eigenes, staunendes Take + der Schrei für den Rest", ["L08a", "L08"], selection)
    composite("L08-whole", "der Schrei-Take am Stück (zweiter Schnitt)", ["L08"], selection)
    trials.append({"id": "ab-L08-split", "kind": "ab", "a": "L08-split", "b": "L08-whole", "criterion": "preference",
                   "question": "Deine Idee umgesetzt: erst Staunen, dann Eskalation - oder doch der Schrei am Stück?"})
    if stammer is not None:
        composite("L08-stammer", "mit Stammeln: „Eine … eine Minute?!“ + der Schrei für den Rest", ["L08a", "L08"],
                  {**selection, "L08a": {"id": stammer["id"]}})
        trials.append({"id": "ab-L08-stammer", "kind": "ab", "a": "L08-stammer", "b": "L08-split", "criterion": "preference",
                       "question": "Mit oder ohne Stammeln? (Das Stammeln ändert den Text um ein Wort; im Stück ist die Fassung ohne.)"})
    for key, label in (("ours_full-score", "Finaler Schnitt mit Underscore (7 dB leiser als zuvor)"), ("ours_full", "Finaler Schnitt ohne Underscore")):
        take_id = "final-" + key.split("_", 1)[1]
        shutil.copyfile(run_dir / mix[key]["file"], folder / "wav" / f"{take_id}.wav")
        takes.append({"id": take_id, "arm": "piece", "label": label, "audio": {"file": f"wav/{take_id}.wav"}, "metrics": {"duration_s": mix[key]["duration_s"]}})
    trials.append({"id": "ab-final-score", "kind": "ab", "a": "final-full-score", "b": "final-full", "criterion": "preference",
                   "question": "Der finale Schnitt: Sitzt der Underscore jetzt weit genug im Hintergrund - mit oder ohne?"})
    trials.append({"id": "rate-final", "kind": "rate", "take": "final-full-score", "criteria": ["expressiveness", "naturalness", "usability"],
                   "question": "Der finale Schnitt als Ganzes."})
    manifest = {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "source": {"kind": "probe-run", "run": args.name},
        "id": FINAL_ID, "title": "„Achtzehn Sekunden“ - finaler Schnitt und die eine offene Entscheidung", "hypothesis": "North Star", "priority": 42,
        "question": "Trägt die geteilte Schrei-Zeile (Staunen, dann Eskalation), und sitzt der Underscore jetzt richtig?",
        "why": "Deine Bewertungen sind eingearbeitet (Weinen: Jakobs Performance umgestimmt; Lachen: neuer Take; Schrei: dein Favorit). "
               "Bei der Schrei-Zeile warst du unsicher, ob „Eine Minute?!“ ein eigenes Take werden soll - hier ist beides.",
        "baseline": "Der Schrei-Take am Stück aus dem zweiten Schnitt.",
        "novelty": "Die Zeile aus zwei Takes: ein staunendes „Eine Minute?!“ (eigene Regie) und der Rest des gewählten Schrei-Takes, an seiner Pause geschnitten.",
        "listen_for": ["Ist der Übergang vom Staunen zum Schrei glaubwürdig oder ein Bruch (zwei verschiedene Stimmen, Pegelsprung)?",
                       "Underscore: nur noch Atmosphäre, oder immer noch zu präsent?"],
        "promising_if": "Die geteilte Zeile gewinnt ohne hörbaren Stimmbruch.",
        "decision": "Gewinnt „am Stück“: `trim` aus overrides.json entfernen und neu mischen. Gewinnt das Stammeln: L08a per override auf den Stammel-Take setzen.",
        "automated": {"summary": f"Schnittpunkt im Schrei-Take bei {next(iter(overrides.get('trim', {}).values()), None)} s (Pegel -53 dB, ASR: „Eine Minute!“ / Rest vollständig). "
                                 f"Staunen-Take: {by_id[selection['L08a']['id']]['method']}, Identität {by_id[selection['L08a']['id']].get('identity')}."},
        "publishable": False,
        "arms": [{"id": "line", "label": "Die Schrei-Zeile", "role": "candidate", "method": "hybrid", "description": "L08 in drei Bauweisen, ohne Raumton."},
                 {"id": "piece", "label": "Das Stück", "role": "candidate", "description": "Finaler Schnitt."}],
        "takes": takes, "trials": trials,
    }
    write_experiment(folder, manifest)
    print(f"experiment: {FINAL_ID} ({len(trials)} trials)", flush=True)
