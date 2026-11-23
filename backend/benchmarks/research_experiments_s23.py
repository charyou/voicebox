"""Listening experiments for the session-23 probe runs (Studio Research → Listening Lab).

Same manifest schema and builder as ``research_experiments`` (ADR-0007); kept
separate so the 2026-11-15 experiments stay untouched. Experiments whose run has
not been rendered yet are skipped.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.research_experiments_s23
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from backend.benchmarks.research_experiments import RESULTS, Builder, write_experiment

VOICES = {"emma": "55837816", "jakob": "658fcad1", "old": "80d8ff5a", "markus": "8af529c3"}
LABELS = {"emma": "Emma", "jakob": "Jakob", "old": "Neugieriger älterer Mann", "markus": "Markus (Oberbayern)"}
UNIFIED = "u23-unified-20261123"
CONTROL = "c23-control-20261123"
EXPRESSIVE = "x23-expressive-20261123"
VECTOR = "v23-text-to-vector-20261123"
DISTILL = "d23-distill-06b-20261123"


def unified_design_direct(server: str | None) -> dict:
    b = Builder(UNIFIED)
    vd = b.arm("vd", "VoiceDesign", "Heutiger Design-Pfad (eigenes 1.7B-Modell).", "baseline", "describe")
    cv = b.arm("cv", "CustomVoice", "Heutiger Directed-Pfad (eigenes 1.7B-Modell).", "baseline", "direct")
    hy = b.arm("hybrid", "Hybrid t = 0.3", "Ein Modell für Design und Regie (CustomVoice 30 % Richtung VoiceDesign).", method="hybrid")
    for brief, label in (("f_young", "junge Frau"), ("m_40", "Mann, 40, Bariton"), ("m_68", "Mann, 68, gealtert"),
                         ("f_60", "Frau, 60, Alt"), ("m_raspy", "junger Mann, rau, schnell")):
        a = b.take(f"design-vd_design-{brief}-0", vd, f"VoiceDesign · {label}")
        c = b.take(f"design-hybrid_design-{brief}-0", hy, f"Hybrid · {label}")
        b.ab(f"design-{brief}", a, c, f"Welche Stimme passt besser zur Beschreibung ({label}) und klingt natürlicher?", "fit",
             note=b.records[f"design-vd_design-{brief}-0"]["instruct"])
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        for direction, text in (("neutral", "neutral"), ("joy", "freudig"), ("sad", "traurig")):
            if direction != "neutral" and voice in ("old", "markus"):
                continue
            a = b.take(f"direct-cv_{direction}-{voice}-0", cv, f"CustomVoice · {LABELS[voice]} · {text}")
            c = b.take(f"direct-hybrid_{direction}-{voice}-0", hy, f"Hybrid · {LABELS[voice]} · {text}")
            b.ab(f"direct-{voice}-{direction}", a, c, f"Welche Aufnahme klingt mehr nach der Referenz ({LABELS[voice]}, {text})?",
                 "identity", reference=ref)
            if direction != "neutral":
                b.ab(f"direct-{voice}-{direction}-expr", a, c, f"Bei welcher wirkt die Regie „{text}“ stärker und glaubwürdiger?", "expressiveness")
    for voice in ("emma", "jakob"):
        ref = b.reference(VOICES[voice], server)
        a = b.take(f"anchored-vd_older-{voice}-0", vd, f"VoiceDesign-Anker · {LABELS[voice]} · älter")
        c = b.take(f"anchored-hybrid_older-{voice}-0", hy, f"Hybrid · {LABELS[voice]} · älter")
        b.ab(f"older-{voice}-identity", a, c, f"Welche ist eher noch {LABELS[voice]} - nur älter?", "identity", reference=ref)
        b.ab(f"older-{voice}-fit", a, c, "Welche klingt glaubwürdiger nach einer deutlich älteren Person?", "fit")
    return b.manifest(
        id="s23-hybrid-one-engine", title="Hybrid als einzige Engine: Design, Regie und „gleiche Person, aber älter“",
        hypothesis="H25 (aus H10B)", priority=12,
        question="Kann der Hybrid VoiceDesign (Design) und CustomVoice (Regie) im Alltag ersetzen?",
        why="Ein residentes Modell statt zwei bis drei: keine Modellwechsel in einer Voice-Lab-Sitzung, 4 GB statt 8-12 GB VRAM.",
        baseline="Die spezialisierten Modelle mit identischem Text und Seed.",
        novelty="Ein gemergtes Modell rendert alle drei Aufgaben.",
        listen_for=["Design: passt die Stimme zur Beschreibung, klingt sie natürlich?", "Regie: bleibt die Person erkennbar?",
                    "Älter: dieselbe Person oder eine andere?", "Artefakte, Lautstärke-Einbrüche"],
        promising_if="Hybrid im Design gleichauf, bei Identität nicht klar schlechter, bei „älter“ besser.",
        decision="Vielversprechend → Hybrid wird Standard-Engine im Voice Lab (Beta); sonst bleibt er Lab-Flag.",
        automated={"summary": "Design: Geschlecht 12/12 (VD 12/12), WER-Median 0. Regie neutral: Identität 0,72 (CV 0,74); traurig/flüsternd "
                              "bricht die Identität bei Männerstimmen ein. Älter: Identität 0,76 (VD-Anker 0,37)."},
        publishable=True)


def unified_icl(server: str | None) -> dict:
    b = Builder(UNIFIED)
    base = b.arm("base", "Base ICL", "Heutiger Faithful-Pfad (Referenz-Audio als ICL-Prompt).", "baseline")
    hy = b.arm("hybrid", "Hybrid ICL", "Dasselbe ICL-Prompt im Hybrid-Modell.", method="hybrid")
    cv = b.arm("cv", "CustomVoice ICL", "Dasselbe ICL-Prompt in CustomVoice.")
    for voice in VOICES:
        ref = b.reference(VOICES[voice], server)
        a = b.take(f"icl-base_neutral-{voice}-0", base, f"Base ICL · {LABELS[voice]}")
        c = b.take(f"icl-hybrid_neutral-{voice}-0", hy, f"Hybrid ICL · {LABELS[voice]}")
        d = b.take(f"icl-cv_neutral-{voice}-0", cv, f"CustomVoice ICL · {LABELS[voice]}")
        b.ab(f"icl-{voice}-hybrid", a, c, f"Welche Aufnahme ist näher an der Referenz ({LABELS[voice]})?", "identity", reference=ref)
        b.ab(f"icl-{voice}-cv", a, d, f"Welche Aufnahme ist näher an der Referenz ({LABELS[voice]})?", "identity", reference=ref)
        b.rate(f"icl-{voice}-nat", c, "Wie natürlich klingt das Hybrid-ICL?", ["naturalness"])
    return b.manifest(
        id="s23-faithful-without-base", title="Referenztreues Klonen ohne Base-Modell (ICL im Hybrid)",
        hypothesis="H19", priority=11,
        question="Klont der Hybrid per ICL so treu wie Base - dann bräuchte Faithful kein drittes Modell?",
        why="Base (4 GB) wäre nur noch für den Speaker-Encoder nötig (50 MB): alle Workflows aus einem Modell.",
        baseline="Base ICL mit derselben Referenz, demselben Text und Seed.",
        novelty="ICL-Prompt in CustomVoice/Hybrid, die offiziell nicht fürs Klonen gedacht sind.",
        listen_for=["Stimmfarbe und Sprechweise der Referenz", "Artefakte am Satzanfang", "Aussprache"],
        promising_if="Hybrid in ≥ 3 von 4 Stimmen gleich nah oder näher.",
        decision="Vielversprechend → Hybrid-ICL als Faithful-Pfad qualifizieren (30-Request-Lauf), Base wird optional.",
        automated={"summary": "Zentrierte Identität (n = 4): Base 0,73 (Rang-1 3/4), CustomVoice 0,78 (4/4), Hybrid 0,80 (4/4); WER 0."},
        publishable=True)


def stream_seam() -> dict | None:
    b = Builder(CONTROL)
    streamed = b.arm("streamed", "Gestreamt", "In 4-Frame-Paketen dekodiert, während der Talker noch generiert.", method="hybrid")
    oneshot = b.arm("oneshot", "Am Stück", "Derselbe Code am Ende einmal dekodiert.", "baseline")
    found = False
    for case in ("vector", "design"):
        streamed_id, oneshot_id = f"H18-hybrid-graph_streamed_p4c8-{case}-0", f"H18-hybrid-graph_oneshot-{case}-0"
        if streamed_id in b.records and oneshot_id in b.records:
            a = b.take(oneshot_id, oneshot, f"Am Stück · {case}")
            c = b.take(streamed_id, streamed, f"Gestreamt · {case}")
            b.ab(f"stream-{case}", a, c, "Hörst du einen Unterschied - Knackser, Sprünge, andere Klangfarbe?", "preference")
            found = True
    if not found:
        return None
    return b.manifest(
        id="s23-streaming-seams", title="Echtes Streaming: hört man die Paketgrenzen?", hypothesis="H18", priority=8,
        question="Ist paketweises Dekodieren (4 Frames, 8 Frames Kontext) hörbar schlechter als das Dekodieren am Stück?",
        why="Erster Ton nach ≈ 0,2 s statt nach dem ganzen Take; Voraussetzung für eine Streaming-Route.",
        baseline="Dieselben Codes am Stück dekodiert.", novelty="Inkrementelles Dekodieren mit festem Linkskontext.",
        listen_for=["Knackser im 0,32-s-Raster", "Lautstärkesprünge", "dumpfere Höhen"],
        promising_if="Kein hörbarer Unterschied.", decision="Vielversprechend → Streaming-Route `/generate/stream` echt implementieren.",
        automated={"summary": "Graph-CodePredictor: erster Ton 225 ms, Echtzeitfaktor 0,68, 0 Unterläufe; gestreamt vs. am Stück 14 dB SNR (8 Frames Kontext), 18-19 dB (24 Frames)."}, publishable=True)


def whisper_methods(server: str | None) -> dict | None:
    b = Builder(EXPRESSIVE)
    arms = {
        "none": b.arm("none", "Ohne Regie", "Neutral, zum Vergleich.", "baseline"),
        "instruct": b.arm("instruct", "Nur Instruktion", "Heutiger Weg: „Whisper softly …“.", "baseline", "direct"),
    }
    chosen = json.loads((RESULTS / EXPRESSIVE / "listening-picks.json").read_text(encoding="utf-8")) if (RESULTS / EXPRESSIVE / "listening-picks.json").exists() else None
    if not chosen:
        return None
    for key, meta in chosen["arms"].items():
        arms[key] = b.arm(key, meta["label"], meta["description"])
    refs = {voice: b.reference(VOICES[voice], server) for voice in ("jakob", "markus")}
    for voice in ("jakob", "markus"):
        for take in chosen["takes"]:
            ids = {}
            for key, variant in {"none": "H32-whisper_none", "instruct": "H32-whisper_instruct",
                                 **{k: m["variant"] for k, m in chosen["arms"].items()}}.items():
                record = f"{variant}-{voice}-{take}"
                if record in b.records:
                    ids[key] = b.take(record, arms[key], f"{b.arms[arms[key]]['label']} · {LABELS[voice]}")
            for key, take_id in ids.items():
                if key == "none":
                    continue
                b.rate(f"whisper-{voice}-{take}-{key}", take_id, "Ist das echtes Flüstern? Und noch dieselbe Person?",
                       ["expressiveness", "identity", "naturalness"], reference=refs[voice])
    return b.manifest(
        id="s23-whisper-unlocked", title="Flüstern für geklonte Stimmen: Steering, Slot-Offset, Tag-LoRA", hypothesis="H32 / H34 / H36",
        priority=10, question="Macht eine der drei Methoden echtes Flüstern auf Stimmen zuverlässig, bei denen die Instruktion scheitert?",
        why="Pilot für das Verfahren, mit dem die Referenz-Samples (Schreien, Weinen, Lachen) eingebracht werden sollen.",
        baseline="Dieselbe Stimme mit der Flüster-Instruktion.",
        novelty="Aus seltenen eigenen Treffern (≈ 1 von 20 Takes) gelernte Zusatzdateien; Hybrid-Gewichte unverändert.",
        listen_for=["Stimmlos geflüstert oder nur leise/hauchig?", "Verständlichkeit", "Bleibt die Person?"],
        promising_if="Eine Methode flüstert in den meisten Takes bei erkennbarer Person.",
        decision="Vielversprechend → dieselbe Methode zuerst auf die Referenz-Samples anwenden.",
        automated={"summary": chosen.get("summary", "")}, publishable=True)


def vector_from_text() -> dict | None:
    b = Builder(VECTOR)
    design = b.arm("design", "Hybrid-Design aus dem Text", "Die Beschreibung erzeugt die Stimme beim Rendern.", "baseline", "hybrid")
    vector = b.arm("vector", "Vorhergesagter Vektor", "Sprechervektor aus der Beschreibung vorhergesagt; beim Rendern keine Beschreibung.")
    both = b.arm("both", "Vektor + Beschreibung", "Vorhergesagter Vektor, zusätzlich die Beschreibung als Text.")
    voices = sorted({r["voice"] for r in b.records.values() if r["experiment"] == "H23" and r["variant"] == "vector"})[:8]
    if not voices:
        return None
    for voice in voices:
        brief = b.records[f"H23-design-{voice}-0"]["instruct"]
        a = b.take(f"H23-design-{voice}-0", design, f"Design · {voice}")
        c = b.take(f"H23-vector-{voice}-0", vector, f"Vektor · {voice}")
        d = b.take(f"H23-vector+brief-{voice}-0", both, f"Vektor + Text · {voice}")
        b.ab(f"fit-{voice}", a, c, "Welche Stimme passt besser zur Beschreibung?", "fit", note=brief)
        b.ab(f"fit2-{voice}", a, d, "Welche Stimme passt besser zur Beschreibung?", "fit", note=brief)
    return b.manifest(
        id="s23-vector-from-description", title="Sprechervektor direkt aus der Beschreibung", hypothesis="H23", priority=9,
        question="Trifft ein aus der Beschreibung vorhergesagter Sprechervektor die beschriebene Stimme so gut wie ein Design-Take?",
        why="Sofortige Stimmvorschläge ohne VoiceDesign-Rendering; die Vorschläge sind reproduzierbare, mischbare Rezept-Vektoren.",
        baseline="Hybrid-Design aus derselben Beschreibung, gleicher Text und Seed.",
        novelty="Ridge-Regression Beschreibung -> Vektor, gelernt aus 960 kurzen VoiceDesign-Takes.",
        listen_for=["Geschlecht, Alter, Tonhöhe, Klangfarbe wie beschrieben?", "Klingt der Vektor-Take generischer?", "Tempo (steckt nicht im Vektor)"],
        promising_if="Vektor (+ Text) in mindestens der Hälfte der Vergleiche gleich gut oder besser.",
        decision="Vielversprechend -> als Vorschlagsstufe vor 2-Sekunden-Vorschauen ins Voice Lab.",
        automated={"summary": "16 gehaltene Briefs: Geschlecht 16/16, Tonhöhen-Stufung korrekt, Ähnlichkeit zu den VoiceDesign-Takes 0,63 "
                              "(Hybrid-Design 0,46); Tempo nur mit Text."}, publishable=True)


def distill_06b() -> dict | None:
    b = Builder(DISTILL)
    before = b.arm("before", "0.6B unverändert", "CustomVoice 0.6B ohne Sprecher, nur mit Beschreibung.", "baseline")
    after = b.arm("after", "0.6B + Design-LoRA", "Dasselbe Modell nach 7 Minuten LoRA-Training auf Takes des 1.7B-VoiceDesign-Teachers.")
    voices = sorted({r["voice"] for r in b.records.values() if r["variant"] == "student_after-fixed"})[:10]
    if not voices:
        return None
    for voice in voices:
        a = b.take(f"H35-student_before-{voice}-0", before, f"vorher · {voice}")
        c = b.take(f"H35-student_after-fixed-{voice}-0", after, f"nachher · {voice}")
        b.ab(f"fit-{voice}", a, c, "Welche Stimme passt besser zur Beschreibung und klingt sauberer?", "fit",
             note=b.records[f"H35-student_before-{voice}-0"]["instruct"])
    return b.manifest(
        id="s23-design-in-06b", title="Voice Design im 0.6B-Modell (Destillation vom 1.7B-Teacher)", hypothesis="H35", priority=7,
        question="Hört man, dass das 0.6B-Modell nach der Destillation Beschreibungen besser umsetzt?",
        why="Ein Design-fähiges 2-GB-Modell; Grundlage für sprachspezialisierte kleine Engines.",
        baseline="Das unveränderte 0.6B-CustomVoice mit derselben Beschreibung, demselben Text und Seed.",
        novelty="LoRA (20 M Parameter) auf 896 Kurz-Takes des Teachers; die Aufnahmen brechen nach etwa 9 s ab (Trainingsdaten ohne Satzende).",
        listen_for=["Geschlecht, Alter, Klangfarbe wie beschrieben?", "Artefakte, Verständlichkeit", "Nicht bewerten: das abrupte Ende"],
        promising_if="Nachher in der Mehrzahl der Vergleiche passender, ohne mehr Artefakte.",
        decision="Vielversprechend -> größerer Datensatz mit vollständigen Takes, deutsch spezialisiert.",
        automated={"summary": "32 gehaltene Briefs: Geschlecht 26/32 -> 31/32; Ähnlichkeit zu den Teacher-Takes 0,31 -> 0,41 (Teacher untereinander 0,45)."},
        publishable=True)


def _safe_ids(manifest: dict) -> None:
    """The Lab store accepts only [A-Za-z0-9._-] in ids; probe variants may contain '+'."""
    rename = {take["id"]: take["id"].replace("+", "_and_") for take in manifest["takes"]}
    for take in manifest["takes"]:
        take["id"] = rename[take["id"]]
    for trial in manifest["trials"]:
        for key in ("a", "b", "take", "reference"):
            if trial.get(key) in rename:
                trial[key] = rename[trial[key]]


def build_all(server: str | None) -> list[Path]:
    written = []
    for folder, build in (("s23-hybrid-one-engine", lambda: unified_design_direct(server)), ("s23-faithful-without-base", lambda: unified_icl(server)),
                          ("s23-streaming-seams", stream_seam), ("s23-whisper-unlocked", lambda: whisper_methods(server)),
                          ("s23-vector-from-description", vector_from_text), ("s23-design-in-06b", distill_06b)):
        try:
            manifest = build()
        except (FileNotFoundError, KeyError) as error:
            print(f"{folder}: skipped ({type(error).__name__}: {error})")
            continue
        if manifest is None:
            print(f"{folder}: skipped (run not rendered yet)")
            continue
        target = RESULTS / folder
        target.mkdir(parents=True, exist_ok=True)
        for take in manifest["takes"]:
            take["audio"].setdefault("run", manifest["source"]["run"])
        _safe_ids(manifest)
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
