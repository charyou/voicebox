"""Listening experiments for the session-24 probe runs (Studio Research -> Listening Lab).

Same manifest schema and builder as ``research_experiments`` (ADR-0007). New in
this module: every take is written **level-matched** into the experiment folder
(active-speech RMS to one target), because loudness differences of 3-10 dB were
a confound in the session-23 comparisons (harvest 2026-11-24, section 1.3).
Voiceless takes get a lower target so that a whisper stays a whisper.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.research_experiments_s24
"""

from __future__ import annotations

import argparse
import json

from backend.benchmarks.research_experiments import RESULTS, Builder, write_experiment
from backend.benchmarks.research_experiments_s23 import LABELS, VOICES, _safe_ids

LAUGH = "x24-laughter-20261124"
CENSUS = "x24-census-20261124"
STEER = "x24-capabilities-20261124"
TARGET_DB, WHISPER_DB = -24.0, -32.0


def level_match(manifest: dict, folder) -> None:
    """Copy every take into ``folder/wav`` at a common active-speech level; record the applied gain."""
    import numpy as np
    import soundfile as sf

    (folder / "wav").mkdir(parents=True, exist_ok=True)
    for take in manifest["takes"]:
        audio = take["audio"]
        source = RESULTS / audio.get("run", manifest["source"]["run"]) / audio["file"]
        wav, sr = sf.read(str(source), dtype="float32")
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        frame = int(sr * 0.02)
        rms = np.sqrt(np.mean(wav[: len(wav) // frame * frame].reshape(-1, frame) ** 2, axis=1) + 1e-12)
        active = rms[rms > max(1e-4, 0.1 * float(np.median(rms)))]
        level = 20 * np.log10(float(np.sqrt(np.mean(active ** 2))) + 1e-9) if active.size else -60.0
        voiced = (take.get("metrics") or {}).get("voiced_ratio")
        target = WHISPER_DB if voiced is not None and voiced < 0.3 else TARGET_DB
        gain = min(10 ** ((target - level) / 20), 0.9 / (float(np.max(np.abs(wav))) + 1e-9))
        name = f"wav/{take['id']}.wav"
        sf.write(str(folder / name), wav * gain, sr)
        take["audio"] = {"file": name}
        take.setdefault("metrics", {})["level_gain_db"] = round(20 * np.log10(gain), 1)


def _records(run: str) -> list[dict]:
    return json.loads((RESULTS / run / "records.json").read_text(encoding="utf-8"))


def laughter(server: str | None) -> dict | None:
    b = Builder(LAUGH)
    arms = {
        "instruct": b.arm("instruct", "Nur Regie „lachend“", "Anweisung, mit einem Lachen zu beginnen (Zufallstreffer, automatisch vorausgewählt).",
                          "baseline", "direct"),
        "giggle": b.arm("giggle", "Lach-Präfix: Jakobs Kichern", "Die ersten 0,64 s deines markierten Takes als exakter Code-Präfix, danach freier Text.",
                        method="hybrid"),
        "laugh": b.arm("laugh", "Lach-Präfix: hauchiges Lachen", "Die ersten 0,88 s des zweiten markierten Takes (fremde Stimme) als Präfix.",
                       method="hybrid"),
        "steer": b.arm("steer", "Onset-Steering", "Aktivierungsrichtung aus zwei Lach-Beispielen, nur in den ersten Frames (automatisch vorausgewählt).",
                       method="hybrid"),
    }
    records = _records(LAUGH)
    question = "Beginnt der Take mit einem echten Lachen? Natürlicher Übergang in den Satz? Noch dieselbe Person?"
    criteria = ["expressiveness", "naturalness", "identity"]
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        for arm, variant in (("giggle", "prime-giggle"), ("laugh", "prime-laugh")):
            take = b.take(f"laugh-{variant}-{voice}-0", arms[arm], f"{b.arms[arm]['label']} · {LABELS[voice]}")
            b.rate(f"{arm}-{voice}", take, question, criteria, reference=ref)
    picked = 0
    for prefix, arm in (("instruct-laughing", "instruct"), ("steer", "steer")):
        events = sorted((r for r in records if r["variant"].startswith(prefix) and r.get("onset_event") and (r.get("wer") or 0) <= 0.15),
                        key=lambda r: -r["onset_bursts"])
        seen: dict[str, int] = {}
        for record in events:
            if seen.get(record["voice"], 0) >= 2 or sum(seen.values()) >= 6:
                continue
            seen[record["voice"]] = seen.get(record["voice"], 0) + 1
            take = b.take(record["id"], arms[arm], f"{b.arms[arm]['label']} · {LABELS[record['voice']]} · {record['variant']}")
            b.rate(f"{arm}-{record['voice']}-{seen[record['voice']]}-{picked}", take, question, criteria,
                   reference=b.reference(VOICES[record["voice"]], server))
            picked += 1
    summary = json.loads((RESULTS / LAUGH / "summary.json").read_text(encoding="utf-8"))
    counts = "; ".join(f"{key} {value['onset_events']}/{value['n']}" for key, value in summary.items()
                       if key in ("none", "instruct-joy", "instruct-laughing", "prime-giggle", "prime-laugh") or key.startswith("steerR"))
    return b.manifest(
        id="s24-laughter", title="Lachen am Satzanfang: reproduzierbar und steuerbar?", hypothesis="H38 / H39", priority=15,
        question="Lässt sich das spontane Lachen aus deinen zwei markierten Takes gezielt vor einen beliebigen Satz setzen - auch bei anderen Stimmen?",
        why="Lachen kam bisher nur zufällig. Ein Lach-Präfix wäre sofort ein Produktbaustein (nonverbale Ereignisse als wiederverwendbare Bausteine).",
        baseline="Nur die Regieanweisung „mit einem Lachen beginnen“.",
        novelty="Exakte Wiedergabe der Lach-Frames als Präfix (Prefix-Replay aus Session 23); der Satz danach wird frei generiert.",
        listen_for=["Ist es ein Lachen oder nur ein Geräusch/Atmen?", "Bruch zwischen Lachen und Satz?",
                    "Passt das Lachen zur Stimme (bei Emma: Jakobs Kichern in einer Frauenstimme)?", "Klingt der Satz danach noch nach der Person?"],
        promising_if="Präfix-Takes werden in der Mehrzahl als Lachen gehört und der Übergang stört nicht.",
        decision="Vielversprechend -> Lach-/Seufz-/Atem-Präfixe als Bibliothek pro Stimme minen; sonst externe Referenzen für Lachen bestellen.",
        automated={"summary": "Vorfilter „Onset-Ereignis“ (Bursts vor Sprechbeginn; an deinen zwei Takes kalibriert, kein Lach-Klassifikator): "
                              + counts + ". Präfix-Takes: WER 0, Text vollständig."},
        publishable=True)


def own_laugh_and_sob(server: str | None) -> dict | None:
    """Follow-up to the owner's answers in ``s24-laughter`` (2026-11-24)."""
    b = Builder(LAUGH)
    if "laugh-own-prefix-emma-0" not in b.records:
        return None
    own = b.arm("own", "Eigenes Lachen als Präfix", "Lachen aus einem Take derselben Stimme (automatisch gefunden), vor einen neuen Satz gesetzt.",
                method="hybrid")
    giggle = b.arm("giggle", "Jakobs Kichern als Präfix", "Der Präfix aus der ersten Runde (fremde Stimme).", "baseline", "hybrid")
    sad = b.arm("sad", "Nur Regie „traurig, schluchzend“", "Bisheriger Weg: klingt traurig, aber ohne Schluchzen.", "baseline", "direct")
    sob = b.arm("sob", "Schluchz-Präfix + Regie", "Das Onset, das du als „eher Weinen oder Schluchzen“ beschrieben hast, als Präfix; danach traurige Regie.",
                method="hybrid")
    sob_only = b.arm("sobonly", "Schluchz-Präfix ohne Regie", "Nur der Präfix, der Satz danach ohne Anweisung.", method="hybrid")
    mined = b.arm("mined", "Regie „weinend“ mit Onset-Ereignis", "Census-Takes auf neutralem Text, die mit einem Ereignis vor dem Satz beginnen (ungehört).")
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        take = b.take(f"laugh-own-prefix-{voice}-0", own, f"Eigenes Lachen · {LABELS[voice]}")
        b.rate(f"own-{voice}", take, "Echtes Lachen am Anfang? Natürlicher Übergang? Dieselbe Person wie die Referenz?",
               ["expressiveness", "naturalness", "identity"], reference=ref)
    ref = b.reference(VOICES["emma"], server)
    b.ab("own-vs-giggle-emma", b.take("laugh-prime-giggle-emma-0", giggle, "Jakobs Kichern · Emma"), "laugh-own-prefix-emma-0",
         "Welche Aufnahme klingt mehr nach Emma (Referenz)?", "identity", reference=ref)
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        a = b.take(f"laugh-cry-sad-instruct-{voice}-0", sad, f"Nur Regie · {LABELS[voice]}")
        c = b.take(f"laugh-cry-sob-prefix+sad-{voice}-0", sob, f"Schluchz-Präfix + Regie · {LABELS[voice]}")
        b.ab(f"sob-{voice}", a, c, "Welche Aufnahme klingt mehr nach echtem Weinen (Schluchzen, brechende Stimme)?", "expressiveness")
        b.rate(f"sob-{voice}-rate", c, "Ist das Weinen? Wie natürlich? Noch dieselbe Person?", ["expressiveness", "naturalness", "identity"],
               reference=ref)
    for voice in ("emma", "jakob"):
        take = b.take(f"laugh-cry-sob-prefix-{voice}-0", sob_only, f"Schluchz-Präfix ohne Regie · {LABELS[voice]}")
        b.rate(f"sobonly-{voice}", take, "Schluchzen am Anfang und dann normaler Satz - brauchbar als Baustein?", ["expressiveness", "naturalness"])
    for record_id in ("census-hybrid-cry-n-jakob-0", "census-hybrid-cry-n-jakob-1", "census-vd-cry-n-m-0", "census-vd-cry-n-f-0"):
        take = b.take(record_id, mined, f"Regie „weinend“ · {record_id.split('-')[1]} · {record_id.split('-')[-2]}", run=CENSUS)
        b.rate(f"mined-{record_id}", take, "Beginnt der Take mit einem Schluchzen, Seufzen oder Luftholen? Was hörst du?", ["expressiveness", "naturalness"])
    return b.manifest(
        id="s24b-own-laugh-and-sob", title="Eigenes Lachen je Stimme und ein Schluchz-Präfix fürs Weinen", hypothesis="H38b / H42", priority=17,
        question="Löst ein Lachen aus der eigenen Stimme das Identitätsproblem (Emma), und bringt ein Schluchz-Onset als Präfix das fehlende Weinen näher?",
        why="Deine Urteile: Präfix-Lachen 8/8 echt, aber Jakobs Kichern passt nicht zu Emma; Weinen fehlt auf beiden Engines; ein Steering-Take klang „eher wie Schluchzen“.",
        baseline="Jakobs Kichern auf Emma; traurige Regie ohne Präfix.",
        novelty="Präfixe werden automatisch aus Takes derselben Stimme gewonnen; nonverbale Ereignisse als wiederverwendbare Bausteine auch für Weinen.",
        listen_for=["Emma: eigenes Lachen vs. Jakobs Kichern", "Schluchz-Präfix: Weinen oder nur höhere, fremde Stimme?",
                    "Bruch zwischen Ereignis und Satz", "Die Männerstimmen haben lange eigene Lacher (1-2,7 s) - zu lang?"],
        promising_if="Eigenes Lachen: Identität >= 4 bei allen Stimmen. Schluchz-Präfix: gewinnt die Mehrzahl der Vergleiche.",
        decision="Vielversprechend -> Ereignis-Bibliothek je Stimme als Produktbaustein (Rezept-Feld) und gezieltes Mining weiterer Ereignisse; "
                 "Weinen bleibt sonst Kern des Eleven-Piloten.",
        automated={"summary": "Eigenes Lachen: Text vollständig (WER 0), Encoder-Identität Emma 0,75 (Jakobs Kichern auf Emma: 0,65). Emma lacht selten von "
                              "selbst: 1 Onset-Ereignis in 32 Versuchen (Männerstimmen 4 in 18). Schluchz-Präfix + Regie: Tonhöhe der Männerstimmen "
                              "steigt stark (Jakob 112 -> 241 Hz), Encoder-Identität 0,02-0,61 - ob das Weinen ist oder eine andere Stimme, entscheidet das Ohr."},
        publishable=True)


def census() -> dict | None:
    b = Builder(CENSUS)
    arms = {"vd": b.arm("vd", "VoiceDesign (Beschreibung)", "Fähigkeit als Teil der Stimmbeschreibung.", "baseline", "describe"),
            "hybrid": b.arm("hybrid", "Hybrid (Stimme + Regie)", "Gespeicherte Stimme mit Regieanweisung.", method="hybrid")}
    records = _records(CENSUS)
    names = {"whisper": "Flüstern", "cry": "Weinen", "shout": "Schreien", "sing": "Singen", "cold": "Schnupfen / verstopfte Nase",
             "slurred": "undeutlich / lallend"}
    rank = {  # screening feature used to pick the most promising take per cell (not a verdict)
        "whisper": lambda r: r.get("voiced_ratio") if r.get("voiced_ratio") is not None else 1,
        "cry": lambda r: -(r.get("voiced_runs_per_s") or 0),
        "shout": lambda r: -(r.get("rms_db_p95") or -99) - 0.05 * (r.get("f0_median") or 0),
        "sing": lambda r: -(r.get("held_note_ratio") or 0),
        "cold": lambda r: r.get("centroid_hz") or 0,
        "slurred": lambda r: -(r.get("wer") or 0),
    }
    for ability, label in names.items():
        for engine in ("vd", "hybrid"):
            rows = [r for r in records if r["engine"] == engine and r["variant"] == f"{ability}-c" and not r.get("runaway")]
            if not rows:
                continue
            for position, record in enumerate(sorted(rows, key=rank[ability])[:2]):
                take = b.take(record["id"], arms[engine], f"{label} · {b.arms[engine]['label']} · {record['voice']}")
                b.rate(f"{ability}-{engine}-{position}", take, f"Hörst du „{label}“ wirklich? Wie natürlich?", ["expressiveness", "naturalness"],
                       note=record.get("instruct"))
    if not b.trials:
        return None
    return b.manifest(
        id="s24-capability-census", title="Was kann das Modell auf Zuruf? Flüstern (VoiceDesign), Weinen, Schreien, Singen, Schnupfen, Lallen",
        hypothesis="H40", priority=14,
        question="Welche Fähigkeiten liefert VoiceDesign bzw. der Hybrid schon durch bloßes Anweisen - und welche fehlen wirklich?",
        why="Entscheidet, wofür wir externe Referenzen brauchen (fehlende positive Beispiele) und was wir selbst minen können.",
        baseline="-", novelty="Dieselbe Anforderung auf beiden Engines, je zwei automatisch vorausgewählte Takes (von 8 bzw. 8).",
        listen_for=["Ist die Fähigkeit eindeutig da (5), angedeutet (3) oder nicht vorhanden (1)?", "Flüstern in VoiceDesign: stimmlos oder nur leise?",
                    "Singen: Melodie oder nur Singsang?"],
        promising_if="Mindestens ein Take je Fähigkeit mit Ausdruck >= 4.",
        decision="Fähigkeiten mit Treffern -> gefiltertes Selbst-Mining wie beim Flüstern; ohne Treffer -> Eleven-v4-Pilot bzw. echte Aufnahmen.",
        automated={"summary": "Automatische Merkmale sind nur Vorfilter. Validiert ist allein das Flüster-Kriterium (stimmhafter Anteil < 0,3)."},
        publishable=True)


def attribute_steering(server: str | None) -> dict | None:
    b = Builder(STEER)
    summary_path = RESULTS / STEER / "summary-steer.json"
    if not summary_path.exists() or "age-age-move_p0.9-emma-0" not in b.records:
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    none = b.arm("none", "Unverändert", "Gespeicherte Stimme, neutral.", "baseline", "direct")
    move = b.arm("move", "Alters-Regler (Sprechervektor)", "Vektor entlang der „sehr alt“-Richtung verschoben, bis sein Alters-Score 0,9 erreicht.",
                 method="nudge")
    both = b.arm("both", "Alters-Regler + Regie", "Derselbe verschobene Vektor plus Regieanweisung „sehr alte Stimme“.", method="hybrid")
    instruct = b.arm("instruct", "Nur Regie „sehr alt“", "Bisheriger Weg im Hybrid.", "baseline", "direct")
    steer = b.arm("steer", "Attribut-Steering", "Aktivierungsrichtung aus 960 beschrifteten Design-Takes, halbe Flüster-Stärke, Schicht 20.",
                  method="hybrid")
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        a = b.take(f"age-age-none-{voice}-0", none, f"unverändert · {LABELS[voice]}")
        c = b.take(f"age-age-move_p0.9-{voice}-0", move, f"Alters-Regler · {LABELS[voice]}")
        d = b.take(f"age-age-move_p0.9+instruct-{voice}-0", both, f"Alters-Regler + Regie · {LABELS[voice]}")
        b.ab(f"age-{voice}-move", a, c, "Welche Aufnahme klingt älter?", "fit")
        b.rate(f"age-{voice}-move-id", c, "Dieselbe Person wie die Referenz - nur älter? Natürlich?", ["identity", "naturalness"], reference=ref)
        b.ab(f"age-{voice}-both", c, d, "Welche klingt glaubwürdiger nach einer sehr alten Person?", "fit")
        b.rate(f"age-{voice}-both-id", d, "Dieselbe Person wie die Referenz - nur sehr alt? Natürlich?", ["identity", "naturalness"], reference=ref)
    for voice in ("jakob", "markus"):
        a = b.take(f"age-age-none-{voice}-0", none, f"unverändert · {LABELS[voice]}")
        e = b.take(f"age-age-instruct-{voice}-0", instruct, f"Nur Regie · {LABELS[voice]}")
        b.ab(f"age-{voice}-instruct", a, e, "Welche Aufnahme klingt älter?", "fit")
    for prefix, label, voices in (("age-80", "älter", ("emma", "jakob")), ("timbre-raspy", "rauer", ("emma", "jakob")),
                                  ("mood-tired", "müder", ("emma", "jakob"))):
        variant = f"{prefix}_L20_a0.5"
        if variant not in summary:
            continue
        for voice in voices:
            a = b.take(f"steer-none-{voice}-0", none, f"unverändert · {LABELS[voice]}")
            c = b.take(f"steer-{variant}-{voice}-0", steer, f"Steering „{label}“ · {LABELS[voice]}")
            b.ab(f"steer-{prefix}-{voice}", a, c, f"Welche Aufnahme klingt {label}? (Wenn eine kaputt klingt: „beide schlecht“ oder Notiz)", "fit")
    stats = {key: summary[key] for key in ("age-none", "age-instruct", "age-move_p0.9", "age-move_p0.9+instruct", "age-80_L20_a0.5") if key in summary}
    text = "; ".join(f"{key}: Alters-Score {value['p_old']}, Encoder-Identität {value['identity']}" for key, value in stats.items())
    return b.manifest(
        id="s24-age-dial", title="Alters-Regler: Sprechervektor dosiert verschieben (plus Regie) - und Attribut-Steering", hypothesis="H41 / H43",
        priority=16,
        question="Klingt eine gespeicherte Stimme hörbar älter, wenn ihr Vektor bis zu einem Ziel-Score verschoben wird - und bleibt die Person?",
        why="Regie „älter“ wirkt im Hybrid nicht (dein Urteil). Der Alters-Score stimmt mit deinen 12 bisherigen Altersurteilen überein und erlaubt "
            "erstmals eine Dosierung je Stimme statt fester Achsen-Schritte.",
        baseline="Dieselbe Stimme, derselbe Text und Seed unverändert bzw. nur mit Regie.",
        novelty="Dosierung über einen am Ohr geprüften Score; Kombination Vektor + Regie; Attribut-Richtungen aus vorhandenen beschrifteten Takes.",
        listen_for=["Älter - oder nur leiser, langsamer, dumpfer?", "Bleibt die Person?", "Steering: Artefakte, sehr leise Takes (pegelangeglichen)"],
        promising_if="Alters-Regler gewinnt bei allen vier Stimmen gegen „unverändert“ bei Identität >= 4.",
        decision="Vielversprechend -> Alters-Regler mit Regelkreis (messen, nachdosieren) als Voice-Lab-Methode; sonst echte altersbeschriftete Sprecherdaten.",
        automated={"summary": text + ". Schwelle aus deinen Urteilen: ab +0,10 Alters-Score gegenüber der Ausgangsstimme hast du bisher „älter“ gehört."},
        publishable=True)


def build_all(server: str | None, skip: tuple[str, ...] = ()) -> list:
    written = []
    for folder, build in (("s24-laughter", lambda: laughter(server)), ("s24-capability-census", census),
                          ("s24b-own-laugh-and-sob", lambda: own_laugh_and_sob(server)), ("s24-age-dial", lambda: attribute_steering(server))):
        if folder in skip:
            continue
        try:
            manifest = build()
        except (FileNotFoundError, KeyError) as error:
            print(f"{folder}: skipped ({type(error).__name__}: {error})")
            continue
        if manifest is None:
            print(f"{folder}: skipped (run not rendered or nothing to show)")
            continue
        target = RESULTS / folder
        target.mkdir(parents=True, exist_ok=True)
        source = {record["id"]: record for record in _records(manifest["source"]["run"])}
        for take in manifest["takes"]:  # voicing decides the level target and is worth showing next to the take
            voiced = source.get(take["id"], {}).get("voiced_ratio")
            if voiced is not None:
                take.setdefault("metrics", {})["voiced_ratio"] = voiced
        _safe_ids(manifest)
        level_match(manifest, target)
        written.append(write_experiment(target, manifest))
        print(f"{manifest['id']}: {len(manifest['trials'])} trials -> {folder}/experiment.json")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", default="http://127.0.0.1:17493", help="Voicebox server for reference clips ('' = offline)")
    parser.add_argument("--skip", nargs="*", default=[], help="experiment folders to leave untouched (already answered)")
    args = parser.parse_args()
    build_all(args.server or None, tuple(args.skip))


if __name__ == "__main__":
    main()
