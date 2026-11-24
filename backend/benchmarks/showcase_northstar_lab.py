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
