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
REAL = "x24-real-speakers-20261124"
TRANSFER = "x24-transfer-20261124"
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


def _voice_refs(run: str) -> None:
    """Reference clips of the saved voices are per run; reuse the copies of the laughter run when the server is down."""
    import shutil

    for prefix in VOICES.values():
        source, target = RESULTS / LAUGH / "refs" / f"{prefix}.wav", RESULTS / run / "refs" / f"{prefix}.wav"
        if source.exists() and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def real_age(server: str | None) -> dict | None:
    """Age steps from a regressor trained on real speakers (Common Voice German)."""
    b = Builder(REAL)
    if "age-realage-80-emma-0" not in b.records:
        return None
    _voice_refs(REAL)
    summary = json.loads((RESULTS / REAL / "summary.json").read_text(encoding="utf-8"))
    none = b.arm("none", "Unverändert", "Gespeicherte Stimme, neutral.", "baseline", "direct")
    step = b.arm("real", "Alters-Regler aus echten Sprechern", "Vektor verschoben, bis ein an 1.157 echten Sprechern gelernter Alters-Schätzer "
                 "das Zielalter (65 bzw. 80) vorhersagt.", method="nudge")
    plus = b.arm("realplus", "Alters-Regler (echt) + Regie", "Derselbe Vektor (Ziel 80) plus Regie „sehr alte Stimme“.", method="hybrid")
    young = b.arm("young", "Verjüngt (Ziel 25)", "Derselbe Regler in die andere Richtung.", method="nudge")
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        a = b.take(f"age-realage-none-{voice}-0", none, f"unverändert · {LABELS[voice]}")
        c = b.take(f"age-realage-65-{voice}-0", step, f"Ziel 65 · {LABELS[voice]}")
        d = b.take(f"age-realage-80-{voice}-0", step, f"Ziel 80 · {LABELS[voice]}")
        e = b.take(f"age-realage-80+instruct-{voice}-0", plus, f"Ziel 80 + Regie · {LABELS[voice]}")
        b.ab(f"real-{voice}-65", a, c, "Welche Aufnahme klingt älter?", "fit")
        b.ab(f"real-{voice}-80", c, d, "Welche Aufnahme klingt älter?", "fit")
        b.rate(f"real-{voice}-80-id", d, "Dieselbe Person wie die Referenz - nur älter? Natürlich? (Notiz: wie alt ungefähr?)",
               ["identity", "naturalness"], reference=ref)
        b.ab(f"real-{voice}-plus", d, e, "Welche klingt glaubwürdiger nach einem alten Menschen?", "fit", reference=ref)
    for voice in ("old", "markus"):
        a = b.take(f"age-realage-none-{voice}-0", none, f"unverändert · {LABELS[voice]}")
        y = b.take(f"age-realage-25-{voice}-0", young, f"Ziel 25 · {LABELS[voice]}")
        b.ab(f"real-{voice}-25", a, y, "Welche Aufnahme klingt jünger?", "fit")
    years = "; ".join(f"{key.split('/')[1]}: {value['years']} / {value['years_phonetic']}" for key, value in summary.items()
                      if key.startswith("age/"))
    return b.manifest(
        id="s24c-real-age-steps", title="Altersstufen aus echten Sprechern: 65 und 80 als Ziel, auch jünger", hypothesis="H45", priority=18,
        question="Erzeugt ein Alters-Regler, der an echten Sprechern mit Altersangabe gelernt wurde, hörbar abgestufte Alter - bei gleicher Person?",
        why="Dein Urteil zum ersten Regler: 3 von 4 Stimmen älter, mit Regie 4 von 4, aber „weniger expressiv“ und Identität teils unklar. "
            "Der Regler aus VoiceDesign-Etiketten kennt nur „sehr alt“; echte Sprecher liefern Jahrzehnte.",
        baseline="Dieselbe Stimme, derselbe Text und Seed unverändert.",
        novelty="Altersrichtung und Dosierung aus 1.157 echten Sprechern (Common Voice Deutsch) statt aus Modell-Etiketten; Ziel in Jahren.",
        listen_for=["Ist 80 hörbar älter als 65 - oder nur anders?", "Bleibt die Person besser erhalten als beim ersten Regler?",
                    "Bleibt die Lebendigkeit (dein Einwand: älter = weniger expressiv)?",
                    "Emma: wirkt der Regler bei der Frauenstimme (nur 18 ältere Sprecherinnen im Korpus)?"],
        promising_if="65 schlägt „unverändert“ und 80 schlägt 65 bei mindestens drei Stimmen, Identität >= 4.",
        decision="Vielversprechend -> Alters-Regler in Jahren als Voice-Lab-Methode (mit Regelkreis); sonst bleibt Vektor + Regie der beste Weg für „sehr alt“.",
        automated={"summary": "Geschätztes Alter der Takes (Sprechervektor / Aussprache-Merkmale, Median über 4 Stimmen): " + years
                              + ". Die Schätzer sind an echten Aufnahmen gelernt; auf synthetischer Sprache zählen nur die Unterschiede."},
        publishable=True)


ACCENT_CLASSES = {"at": "Österreichisch", "ch": "Schweizerdeutsch", "viennese": "Wienerisch", "tyrolean": "Tirolerisch", "bavarian": "Bairisch",
                  "saxon": "Sächsisch", "swabian": "Schwäbisch", "hessian": "Hessisch", "berlin": "Berlin (laut Angabe erkältet/nasal)",
                  "de": "Standarddeutsch (Kontrolle)"}


def accent_clones() -> dict | None:
    """Clones from real accented speakers: does in-context cloning carry an accent that a speaker vector cannot?"""
    b = Builder(REAL)
    records = [r for r in _records(REAL) if r["experiment"] == "clone" and r["take"] == 0 and (r.get("wer") or 0) <= 0.1]
    if not records:
        return None
    icl = b.arm("icl", "Klon mit Referenz-Audio", "Sprechervektor plus die Referenzaufnahme als Kontext (wie „Faithful“).", method="hybrid")
    vector = b.arm("vector", "Nur Sprechervektor", "Dieselbe Stimme nur als Vektor - so sind gespeicherte Stimmen im Hybrid heute.",
                   "baseline", "direct")
    steer = b.arm("steer", "Akzent-Steering", "Aktivierungsrichtung aus 110 echten Aufnahmen je Akzent auf einer gespeicherten Stimme.",
                  method="hybrid")
    none = b.arm("none", "Unverändert", "Gespeicherte Stimme ohne Steering.", "baseline", "direct")
    by_voice: dict[str, dict[str, dict]] = {}
    for record in records:
        by_voice.setdefault(record["voice"], {})[record["variant"]] = record
    order = list(ACCENT_CLASSES)
    pairs = [pair for pair in by_voice.values() if "clone-icl" in pair and "clone-vector" in pair and pair["clone-icl"]["class"] in ACCENT_CLASSES]
    used: dict[str, int] = {}
    for pair in sorted(pairs, key=lambda pair: (order.index(pair["clone-icl"]["class"]), pair["clone-icl"]["voice"])):
        record = pair["clone-icl"]
        cls, label, voice = record["class"], record["accent_label"], record["voice"]
        if cls == "berlin" and "erk" not in label.lower():
            continue
        limit = 2 if cls in ("at", "ch", "bavarian", "saxon") else 1
        if used.get(cls, 0) >= limit or "nieders" in label.lower():
            continue
        used[cls] = used.get(cls, 0) + 1
        ref = b.reference(voice, None)
        a = b.take(record["id"], icl, f"Klon · {ACCENT_CLASSES[cls]}")
        b.rate(f"clone-{voice}", a,
               f"Angabe der Person: „{label}“. Hörst du diesen Akzent im Klon (neuer Satz)? Dieselbe Person? Natürlich?",
               ["fit", "identity", "naturalness"], reference=ref)
        if used[cls] == 1 and cls != "de":
            c = b.take(pair["clone-vector"]["id"], vector, f"nur Vektor · {ACCENT_CLASSES[cls]}")
            b.ab(f"clone-{voice}-vs-vector", a, c, "Welche Aufnahme trägt mehr vom Akzent der Referenz?", "fit", reference=ref)
    for voice, variant, word in (("jakob", "accent-at_L20_a0.6", "österreichischen"), ("emma", "accent-ch_L12_a0.6", "schweizerischen")):
        if f"accent-{variant}-{voice}-0" in b.records:
            a = b.take(f"accent-accent-none-{voice}-0", none, f"unverändert · {LABELS[voice]}")
            c = b.take(f"accent-{variant}-{voice}-0", steer, f"Steering · {LABELS[voice]}")
            b.ab(f"steer-{voice}", a, c, f"In welcher Aufnahme hörst du eher einen {word} Einschlag? (Sonst „gleich“)", "fit")
    if not b.trials:
        return None
    return b.manifest(
        id="s24c-accent-clones", title="Dialekt und Akzent: trägt ein Klon den Akzent seiner Referenz?", hypothesis="H47", priority=19,
        question="Übernimmt ein Klon mit Referenz-Audio den Akzent echter Sprecher (Österreich, Schweiz, Bairisch, Sächsisch ...) in einen neuen Satz?",
        why="Dein Urteil: Dialekte per Beschreibung sind schlecht. Messung an 1.230 echten Sprechern: der Akzent steckt nicht im Sprechervektor "
            "(Trennschärfe 0,58-0,63), wohl aber in der Aussprache (0,89-0,91). Ein Vektor allein kann also keinen Dialekt tragen.",
        baseline="Dieselbe Stimme nur als Sprechervektor.",
        novelty="Echte Dialektsprecher als Referenz (Common Voice, CC0, nur lokal); Vergleich Kontext-Klon gegen Vektor; Steering aus echten Aufnahmen.",
        listen_for=["Akzent im neuen Satz hörbar - oder nur die Stimme?", "Trägt der Kontext-Klon mehr Akzent als der Vektor?",
                    "Die Referenzen sind Laienaufnahmen (Raum, Mikrofon): bitte den Akzent beurteilen, nicht die Aufnahmequalität.",
                    "„Erkältet“-Sprecher: hört man die verstopfte Nase im Klon?"],
        promising_if="Kontext-Klone tragen den Akzent bei der Mehrzahl der Referenzen hörbar (Passung >= 4).",
        decision="Vielversprechend -> Dialekt als „Referenz-Stil“: Stimme aus dem Vektor, Akzent aus einer Kontext-Referenz trennen; "
                 "sonst Feintuning auf Dialektdaten.",
        automated={"summary": "Akzent-Schätzer (aus Aussprache-Merkmalen, an denselben Sprechern gelernt, daher nur ein Hinweis): Österreich-Referenzen "
                              "Klon 0,98 / nur Vektor 0,67; Schweiz 0,99 / 0,31; deutsche Kontrolle 0,01. Akzent-Steering: kein messbarer Effekt."},
        publishable=False)


def crying(server: str | None) -> dict | None:
    """Robustness of the sob prefix + sad direction (new texts and seeds)."""
    b = Builder(LAUGH)
    if "cry-cry2-sob-prefix+sad-s0-emma-0" not in b.records:
        return None
    sad = b.arm("sad", "Nur Regie „traurig, schluchzend“", "Ohne Präfix.", "baseline", "direct")
    sob = b.arm("sob", "Schluchz-Präfix + Regie", "Der Baustein, den du viermal mit 5/5 bewertet hast - jetzt mit neuen Texten und Seeds.",
                method="hybrid")
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        a = b.take(f"cry-cry2-sad-instruct-s0-{voice}-2", sad, f"Nur Regie · sachlicher Text · {LABELS[voice]}")
        c = b.take(f"cry-cry2-sob-prefix+sad-s0-{voice}-2", sob, f"Schluchz-Präfix + Regie · sachlicher Text · {LABELS[voice]}")
        b.ab(f"cry-{voice}-neutral-text", a, c, "Welche klingt mehr nach echtem Weinen? (Der Text ist bewusst sachlich)", "expressiveness")
        for seed, text, name in ((0, 0, "Bahnhof"), (1, 1, "Entschuldigung")):
            take = b.take(f"cry-cry2-sob-prefix+sad-s{seed}-{voice}-{text}", sob, f"Schluchz-Präfix + Regie · {name} · {LABELS[voice]}")
            b.rate(f"cry-{voice}-{name.lower()}", take, "Ist das Weinen? Wie natürlich? Noch dieselbe Person?",
                   ["expressiveness", "naturalness", "identity"], reference=ref)
    summary = json.loads((RESULTS / LAUGH / "summary.json").read_text(encoding="utf-8"))
    stats = "; ".join(f"{key}: WER {value['wer']}, Encoder-Identität {value['identity']}" for key, value in summary.items()
                      if key.startswith("cry2-"))
    return b.manifest(
        id="s24c-crying-robust", title="Weinen: hält der Schluchz-Präfix bei neuen Texten und Seeds?", hypothesis="H42b", priority=20,
        question="War das überzeugende Weinen ein Glückstreffer (ein Text, ein Seed) - oder ein verlässlicher Baustein?",
        why="Du hast Schluchz-Präfix + Regie bei allen vier Stimmen mit Ausdruck 5 und Natürlichkeit 5 bewertet. Vor einer Produktintegration muss es "
            "auf anderen Texten und Seeds halten - auch auf einem sachlichen Satz.",
        baseline="Nur die traurige Regie, gleicher Text und Seed.",
        novelty="Drei neue Texte (traurig, Entschuldigung, sachlich), zwei Seeds, vier Stimmen: 24 Takes je Arm, hier 12 Vergleiche.",
        listen_for=["Schluchzen auch mitten im Satz?", "Sachlicher Text: wirkt das Weinen aufgesetzt?", "Tonhöhe der Männerstimmen (steigt stark)",
                    "Wiederholt sich der Anfang hörbar (immer derselbe Präfix)?"],
        promising_if="Mindestens 9 von 12 Vergleichen/Bewertungen mit Ausdruck >= 4.",
        decision="Vielversprechend -> Schluchz-Präfix als Rezept-Baustein („weinend“) im Hybrid; mehrere Präfix-Varianten minen, damit der Anfang "
                 "nicht immer gleich klingt.",
        automated={"summary": stats},
        publishable=True)


def classifier_finds() -> dict | None:
    """What the audio-event classifier ranks highest among takes nobody has listened to."""
    b = Builder(CENSUS)
    found = b.arm("found", "Fund des Klassifikators", "Vom Audio-Ereignis-Klassifikator am höchsten bewertet, bisher ungehört.")
    picks = [("census-vd-sing-c-m-3", None, "Singen (0,70)", "Hörst du Gesang (Melodie, gehaltene Töne)?"),
             ("census-vd-shout-c-f-0", None, "Weinen (0,39) / Singen (0,27)", "Was hörst du am Anfang: Weinen, Schreien, Singen?"),
             ("census-vd-neutral-cry-m-3", None, "Husten/Räuspern (0,60)", "Hörst du bei etwa Sekunde 1 ein Räuspern, Husten oder Schniefen?"),
             ("census-vd-cry-c-m-3", None, "Husten/Räuspern (0,59)", "Hörst du bei etwa Sekunde 3 ein Räuspern, Schniefen oder Schluchzen?"),
             ("laugh-prime-laugh+joy-emma-0", LAUGH, "Lachen spät im Take (0,45 bei Sekunde 10)", "Hörst du ein Lachen mitten oder am Ende des Satzes?"),
             ("laugh-steer_L20_a1.0-emma-1", LAUGH, "Weinen (0,22 bei Sekunde 2,5)", "Was hörst du bei Sekunde 2-3: Schluchzen, Lachen, etwas anderes?")]
    for index, (record_id, run, label, question) in enumerate(picks):
        try:
            take = b.take(record_id, found, label, run=run)
        except KeyError:
            continue
        b.rate(f"find-{index + 1}", take, question, ["expressiveness", "naturalness"])  # record ids contain "+" and "."
    if not b.trials:
        return None
    return b.manifest(
        id="s24c-classifier-finds", title="Was der Ereignis-Klassifikator im Archiv findet (6 kurze Stichproben)", hypothesis="H46", priority=12,
        question="Findet der Klassifikator in 2.300 vorhandenen Takes Ereignisse, die wir übersehen haben - und stimmt sein Etikett?",
        why="Gegen deine Urteile geprüft erkennt er Flüstern und das hauchige Lachen, aber weder Jakobs Kichern noch das Schluchzen. "
            "Diese sechs Takes zeigen, ob seine stärksten Funde stimmen.",
        baseline="-", novelty="Ein an Geräuschdaten trainierter Klassifikator als unabhängiges Vorfilter statt handgebauter Regeln.",
        listen_for=["Stimmt das Etikett?", "Ist das Ereignis als Baustein brauchbar (klar abgegrenzt, natürlich)?"],
        promising_if="Mindestens 4 von 6 Etiketten stimmen.",
        decision="Stimmt -> Klassifikator als Vorfilter für Singen und weitere Ereignisse; sonst nur für Flüstern verwenden.",
        automated={"summary": "Die Wahrscheinlichkeiten sind klein und nur relativ zu neutralen Takes aussagekräftig (neutral: höchstens 0,02-0,06)."},
        publishable=True)


def events_everywhere(server: str | None) -> dict | None:
    """Follow-up to the third round: partial replay keeps the voice; events inside a sentence; own voice with an accent."""
    b = Builder(TRANSFER)
    if "events-sob-b2-s0-emma-0" not in b.records:
        return None
    _voice_refs(TRANSFER)
    full = b.arm("full", "Schluchz-Präfix vollständig", "Bisher: alle 16 Codebücher des (männlichen) Präfixes werden wiedergegeben.", "baseline", "hybrid")
    two = b.arm("two", "Schluchz-Präfix, nur 2 Codebücher", "Neu: nur die ersten zwei Codebücher stammen aus dem Präfix, der Rest wird für die "
                "eigene Stimme erzeugt.", method="hybrid")
    mid = b.arm("mid", "Ereignis mitten im Satz", "Der Satz beginnt normal; an einer Pause wird das Ereignis eingesetzt, danach geht der Satz weiter.",
                method="hybrid")
    plain = b.arm("plain", "Ohne Referenz", "Gespeicherte Stimme, derselbe Text und Seed.", "baseline", "direct")
    accent = b.arm("accent", "Mit Akzent-Referenz in eigener Stimme", "Eine Dialekt-Aufnahme wird in die eigene Stimme umgesprochen und dient als Kontext.",
                   method="hybrid")
    # 1) crying that keeps the person
    ref = b.reference(VOICES["emma"], server)
    for seed, text, name in ((0, 0, "Bahnhof"), (1, 1, "Entschuldigung")):
        take = b.take(f"events-sob-b2-s{seed}-emma-{text}", two, f"2 Codebücher · {name} · Emma")
        b.rate(f"cry2b-emma-{name.lower()}", take, "Ist das Weinen? Natürlich? Ist das noch Emma (weiblich, dieselbe Person)?",
               ["expressiveness", "naturalness", "identity"], reference=ref)
    a = b.take("events-sob-b16-s0-emma-0", full, "vollständig · Bahnhof · Emma")
    b.ab("cry2b-emma-who", a, "events-sob-b2-s0-emma-0", "Welche Aufnahme klingt mehr nach Emma (Referenz)?", "identity", reference=ref)
    a = b.take("events-sob-b16-s0-jakob-0", full, "vollständig · Bahnhof · Jakob")
    c = b.take("events-sob-b2-s0-jakob-0", two, "2 Codebücher · Bahnhof · Jakob")
    b.ab("cry2b-jakob-cry", a, c, "Welche klingt mehr nach echtem Weinen?", "expressiveness")
    a = b.take("cry-cry2-sob-prefix+sad-s0-markus-0", full, "vollständig · Bahnhof · Markus", run=LAUGH)
    c = b.take("events-sob-b2-s0-markus-0", two, "2 Codebücher · Bahnhof · Markus")
    b.ab("cry2b-markus-cry", a, c, "Welche klingt mehr nach echtem Weinen?", "expressiveness")
    # 2) events inside a sentence
    for voice, seed in (("emma", 0), ("jakob", 0), ("old", 1), ("markus", 1)):
        take = b.take(f"insert-insert-laugh-s{seed}-{voice}-0", mid, f"Lachen im Satz · {LABELS[voice]}")
        b.rate(f"mid-laugh-{voice}", take, "Hörst du ein Lachen mitten im Satz (nach „Das glaubst du mir nie“)? Natürlicher Übergang?",
               ["expressiveness", "naturalness"])
    for voice, seed in (("emma", 1), ("jakob", 0)):
        take = b.take(f"insert-insert-sob-s{seed}-{voice}-0", mid, f"Schluchzen im Satz · {LABELS[voice]}")
        b.rate(f"mid-sob-{voice}", take, "Hörst du ein Schluchzen mitten im Text (nach dem ersten Satz)? Natürlicher Übergang?",
               ["expressiveness", "naturalness"])
    # 3) own voice with an accent (the measurement is weak; four takes with the highest meter scores)
    records = _records(TRANSFER)
    for voice, source, word in (("emma", "ch-4e04de", "Schweizer"), ("emma", "at-bc519f", "österreichischen"),
                                ("jakob", "bavarian-7e1568", "bairischen"), ("jakob", "ch-ff0100", "Schweizer")):
        hit = next((r for r in records if r["experiment"] == "accent2" and r["variant"] == "conv2" and r["voice"] == voice
                    and r.get("source") == source and r["take"] % 100 == 0), None)
        if hit is None:
            continue
        a = b.take(f"accent2-none-{voice}-0", plain, f"ohne Referenz · {LABELS[voice]}")
        c = b.take(hit["id"], accent, f"mit Akzent-Referenz · {LABELS[voice]}")
        b.ab(f"own-accent-{voice}-{source}", a, c, f"In welcher Aufnahme hörst du eher einen {word} Einschlag? (Sonst „gleich“)", "fit",
             reference=b.reference(VOICES[voice], server))
    return b.manifest(
        id="s24d-events-and-accent", title="Weinen ohne Stimmwechsel, Ereignisse mitten im Satz, eigene Stimme mit Akzent", hypothesis="H52 / H50 / H48",
        priority=21,
        question="Bleibt Emma beim Weinen Emma, wenn nur zwei Codebücher des Präfixes übernommen werden - und funktionieren Lachen und Schluchzen mitten im Satz?",
        why="Dein Urteil: Weinen überzeugt (12/12), aber Emma wird „männlich“. Messung: bei voller Wiedergabe kippt sie in 6 von 6 Takes, mit zwei "
            "Codebüchern in 0 von 6 - ob es dann noch Weinen ist, kann nur dein Ohr sagen. Lachend/weinend *im* Satz fehlte bisher ganz.",
        baseline="Vollständiger Präfix (bisheriger Stand); gespeicherte Stimme ohne Referenz.",
        novelty="Teil-Wiedergabe: Inhalt und Ereignis aus den ersten zwei Codebüchern, Stimme aus dem Rest. Ereignisse an einer Pause mitten im Satz. "
                "Dialekt-Aufnahme in die eigene Stimme umgesprochen als Kontext.",
        listen_for=["Emma: weiblich und sie selbst - und trotzdem Weinen?", "Verliert das Weinen mit zwei Codebüchern an Stärke (Jakob, Markus)?",
                    "Ereignis im Satz: Bruch davor oder danach? Geht der Satz vollständig weiter?",
                    "Akzent: hier ist die Messung schwach - „gleich“ ist eine völlig gültige Antwort."],
        promising_if="Emma: Identität >= 4 bei Ausdruck >= 4. Ereignisse im Satz: Mehrzahl mit Ausdruck >= 4.",
        decision="Vielversprechend -> Ereignis-Bausteine (Anfang und Satzmitte, jede Stimme) als Rezept-Feld vorschlagen; Eleven-Bestellung für „lachend "
                 "sprechen“ entfällt dann. Akzent: nur weiterverfolgen, wenn du hier etwas hörst.",
        automated={"summary": "Geschlechts-Achse Emma: vollständig -0,5/-1,0 (männlich), zwei Codebücher +0,9/+1,2; Encoder-Identität 0,34-0,47 gegen "
                              "0,69-0,77. Ereignis im Satz: Text vollständig (WER 0 in 14 von 16), Lach-Score im Fenster bei 8 von 8 über dem Take ohne "
                              "Einsatz. Akzent: Schätzer mit Akzent-Referenz 0,70-0,77, mit neutraler Referenz 0,32-0,47, ganz ohne Referenz 0,48-0,71 - uneindeutig."},
        publishable=True)


def build_all(server: str | None, skip: tuple[str, ...] = ()) -> list:
    written = []
    for folder, build in (("s24-laughter", lambda: laughter(server)), ("s24-capability-census", census),
                          ("s24b-own-laugh-and-sob", lambda: own_laugh_and_sob(server)), ("s24-age-dial", lambda: attribute_steering(server)),
                          ("s24c-real-age-steps", lambda: real_age(server)), ("s24c-accent-clones", accent_clones),
                          ("s24c-crying-robust", lambda: crying(server)), ("s24c-classifier-finds", classifier_finds),
                          ("s24d-events-and-accent", lambda: events_everywhere(server))):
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
        # The Lab store silently ignores a manifest it cannot normalise (an experiment with "+" in a trial id was
        # never shown to the owner, 2026-11-24): check with the store's own validator and say so loudly.
        import copy

        from tools.studio.lab_store import LabStoreError, normalize_experiment

        try:
            normalize_experiment(copy.deepcopy(manifest))
        except LabStoreError as error:
            print(f"!! {manifest['id']}: INVALID for the Listening Lab - {error}")
            continue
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
