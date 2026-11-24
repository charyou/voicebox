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
    none = b.arm("none", "Ohne Steering", "Gespeicherte Stimme, neutral.", "baseline", "direct")
    arm = b.arm("steer", "Attribut-Steering", "Aktivierungsrichtung aus 960 beschrifteten VoiceDesign-Takes, auf die gespeicherte Stimme addiert.",
                method="hybrid")
    summary_path = RESULTS / STEER / "summary-steer.json"
    if not summary_path.exists():
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    labels = {"age-80": "älter (≈ 80)", "timbre-raspy": "rauer", "mood-tired": "müder"}
    for prefix, label in labels.items():
        key = f"self_{prefix.replace('-', '_')}"
        usable = {v: s for v, s in summary.items() if v.startswith(prefix) and not s["runaway"] and (s["wer"] or 0) <= 0.1}
        if not usable:
            continue
        variant = max(usable, key=lambda v: usable[v].get(key) or 0)
        for voice in (list(VOICES) if prefix == "age-80" else ["emma", "jakob"]):
            a = b.take(f"steer-none-{voice}-0", none, f"neutral · {LABELS[voice]}")
            c = b.take(f"steer-{variant}-{voice}-0", arm, f"{label} · {LABELS[voice]} · {variant}")
            b.ab(f"{prefix}-{voice}-fit", a, c, f"Welche Aufnahme klingt {label}?", "fit")
            b.rate(f"{prefix}-{voice}-id", c, f"Noch dieselbe Person wie die Referenz - nur {label}? Natürlich?", ["identity", "naturalness"],
                   reference=b.reference(VOICES[voice], server))
    if not b.trials:
        return None
    return b.manifest(
        id="s24-attribute-steering", title="Alter, Rauheit, Müdigkeit per Steering auf gespeicherten Stimmen", hypothesis="H41", priority=13,
        question="Verändert eine aus beschrifteten Design-Takes gewonnene Aktivierungsrichtung eine gespeicherte Stimme hörbar in die gewünschte Richtung?",
        why="Alter ließ sich per Regie im Hybrid nicht steuern („klingt nicht älter“). Steering hat beim Flüstern funktioniert.",
        baseline="Dieselbe Stimme, derselbe Text und Seed ohne Steering.",
        novelty="Richtungen aus 960 vorhandenen Takes mit Etikett statt aus eigens erzeugten Paaren; kein Training.",
        listen_for=["Klingt es wirklich älter / rauer / müder - oder nur leiser, langsamer, kaputt?", "Bleibt die Person?", "Artefakte"],
        promising_if="Die gesteuerte Aufnahme gewinnt die Mehrzahl der Vergleiche bei Identität >= 4.",
        decision="Vielversprechend -> Alters-/Klang-Regler als Rezept-Baustein; sonst echte altersbeschriftete Sprecherdaten (Common Voice).",
        automated={"summary": "Selbst-Check (Klassifikator auf den Aktivierungen der erzeugten Codes) und Messwerte in summary-steer.json; "
                              "vorausgewählt ist je Attribut die Variante mit dem höchsten Selbst-Check ohne Wortfehler."},
        publishable=True)


def build_all(server: str | None) -> list:
    written = []
    for folder, build in (("s24-laughter", lambda: laughter(server)), ("s24-capability-census", census),
                          ("s24-attribute-steering", lambda: attribute_steering(server))):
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
    args = parser.parse_args()
    build_all(args.server or None)


if __name__ == "__main__":
    main()
