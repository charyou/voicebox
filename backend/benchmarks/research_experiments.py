"""Listening experiments for probe runs (Studio Research → Listening Lab).

A probe run only becomes a decision once a human has listened. This module
turns the 2026-11 probe runs into ``experiment.json`` manifests (schema:
``tools/studio/lab_store.py``, ADR-0007) that say, for each experiment:

* which question/hypothesis is tested, why it matters, what the baseline is and
  what is new,
* what to listen for and which decision the answer informs,
* blind A/B, absolute rating and identity trials over the run's WAVs, with the
  automated measurements attached (shown only after answering).

The Studio companion lists every ``<results>/<run>/experiment.json``; feedback
is stored in the Studio Lab store, never in the run folder. Reference clips of
the source voices are copied into ``<run>/refs/`` (local only; the results tree
is git-ignored). Celebrity clones are marked ``publishable: false``.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.research_experiments [--server http://127.0.0.1:17493]

Future probes: build a manifest with :func:`write_experiment` next to their
``listen.html``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
METRIC_KEYS = ("duration_s", "wer", "gender_score", "f0_median", "f0_iqr", "rms_db_mean", "centred_sim", "rank1_correct")
VOICE_NAMES = {
    "658fcad1": "Jakob (raue Männerstimme)",
    "55837816": "Emma (tiefe Frauenstimme)",
    "25cf7c25": "Sebastian (schwacher Clone)",
    "80d8ff5a": "Neugieriger älterer Mann",
    "42c5a535": "Patrick Stewart (en, lokal)",
    "f58db882": "Friedrich Merz (lokal)",
    "ryan": "Ryan (CustomVoice-Preset)",
    "aiden": "Aiden (CustomVoice-Preset)",
}


def _records(run: str) -> dict[str, dict[str, Any]]:
    folder = RESULTS / run
    source = folder / "records.eval.json"
    if not source.exists():
        source = folder / "records.json"
    rows = json.loads(source.read_text(encoding="utf-8"))
    return {row["id"]: row for row in rows}


class Builder:
    """Collects arms, takes and trials for one manifest."""

    def __init__(self, run: str):
        self.run = run
        self.records = _records(run)
        self.arms: dict[str, dict[str, Any]] = {}
        self.takes: dict[str, dict[str, Any]] = {}
        self.trials: list[dict[str, Any]] = []

    def arm(self, arm_id: str, label: str, description: str, role: str = "candidate", method: str | None = None) -> str:
        self.arms[arm_id] = {"id": arm_id, "label": label, "description": description, "role": role,
                             **({"method": method} if method else {})}
        return arm_id

    def take(self, record_id: str, arm: str, label: str, run: str | None = None) -> str:
        records = self.records if run in (None, self.run) else _records(run)
        record = records[record_id]
        take_id = (f"{run}-{record_id}" if run and run != self.run else record_id).replace(".", "_")
        audio: dict[str, Any] = {"file": str(record["wav"]).replace("\\", "/")}
        if run and run != self.run:
            audio["run"] = run
        self.takes[take_id] = {
            "id": take_id, "arm": arm, "label": label, "audio": audio,
            "text": record.get("text"), "instruct": record.get("instruct"),
            "voice": VOICE_NAMES.get(str(record.get("voice")), record.get("voice")),
            "metrics": {key: record[key] for key in METRIC_KEYS if record.get(key) is not None},
        }
        return take_id

    def reference(self, prefix: str, server: str | None) -> str | None:
        """Copy the voice's reference clip into ``refs/`` and register it as a take."""
        target = RESULTS / self.run / "refs" / f"{prefix}.wav"
        if not target.exists():
            if not server:
                return None
            try:
                from .expressive_clone_probe import resolve_references

                [ref] = resolve_references(server, [prefix])
            except (SystemExit, OSError, ValueError) as error:
                print(f"  reference {prefix} unavailable: {error}", file=sys.stderr)
                return None
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ref.audio, target)
        self.arms.setdefault("reference", {"id": "reference", "label": "Original-Referenz", "role": "reference",
                                           "description": "Die gespeicherte Referenzaufnahme der Stimme."})
        take_id = f"ref-{prefix}"
        self.takes[take_id] = {"id": take_id, "arm": "reference", "label": f"Referenz · {VOICE_NAMES.get(prefix, prefix)}",
                               "audio": {"file": f"refs/{prefix}.wav"}, "voice": VOICE_NAMES.get(prefix, prefix)}
        return take_id

    def ab(self, trial_id: str, a: str, b: str, question: str, criterion: str = "preference",
           reference: str | None = None, note: str | None = None) -> None:
        self.trials.append({"id": trial_id, "kind": "ab", "a": a, "b": b, "question": question, "criterion": criterion,
                            "blind": True, **({"reference": reference} if reference else {}), **({"note": note} if note else {})})

    def rate(self, trial_id: str, take: str, question: str, criteria: list[str], reference: str | None = None,
             note: str | None = None) -> None:
        kind = "identity" if criteria == ["identity"] else "rate"
        self.trials.append({"id": trial_id, "kind": kind, "take": take, "question": question, "criteria": criteria,
                            **({"reference": reference} if reference else {}), **({"note": note} if note else {})})

    def manifest(self, **fields: Any) -> dict[str, Any]:
        return {"schema_version": 1, "kind": "probe-run", "status": "needs-listening",
                "source": {"kind": "probe-run", "run": self.run}, **fields,
                "arms": list(self.arms.values()), "takes": list(self.takes.values()), "trials": self.trials}


def write_experiment(run_dir: Path, manifest: dict[str, Any]) -> Path:
    path = run_dir / "experiment.json"
    path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


# ── experiments ───────────────────────────────────────────────────────────


def merge_experiment(server: str | None) -> dict[str, Any]:
    b = Builder("hypE-20261115")
    ref = b.reference("658fcad1", server)
    cv = b.arm("cv", "CustomVoice pur (t = 0)", "Heutiger Directed-Clone-Pfad: CustomVoice mit Jakobs Speaker-Vektor.",
               "baseline", "direct")
    t03 = b.arm("t03", "Hybrid t = 0.3", "CustomVoice zu 30 % in Richtung VoiceDesign gemischt.", method="hybrid")
    t05 = b.arm("t05", "Hybrid t = 0.5", "Halbe Mischung (Lauf hypD).", method="hybrid")
    t07 = b.arm("t07", "Hybrid t = 0.7", "Überwiegend VoiceDesign.", method="hybrid")
    base = b.take("H1c-meanfill_k16-658fcad1-0", cv, "CustomVoice · neutral")
    n03 = b.take("H10B-t0.3_vector_neutral-658fcad1-0", t03, "t 0.3 · neutral")
    n05 = b.take("H10B-vector_neutral-658fcad1-0", t05, "t 0.5 · neutral", run="hypD-20261115")
    n07 = b.take("H10B-t0.7_vector_neutral-658fcad1-0", t07, "t 0.7 · neutral")
    if ref:
        for trial_id, take, label in (("id-cv", base, "CustomVoice"), ("id-t03", n03, "t 0.3"),
                                      ("id-t05", n05, "t 0.5"), ("id-t07", n07, "t 0.7")):
            b.rate(trial_id, take, f"Ist das noch Jakob? ({label})", ["identity"], reference=ref)
        b.ab("ab-cv-t03", base, n03, "Welche Aufnahme klingt mehr nach der Referenz (Jakob)?", "identity", reference=ref)
    for trial_id, record, arm, label in (
        ("design-t03", "H10B-t0.3_design_without_vector-none-0", t03, "t 0.3"),
        ("design-t05", "H10B-design_without_vector-none-0", t05, "t 0.5"),
        ("design-t07", "H10B-t0.7_design_without_vector-none-0", t07, "t 0.7"),
    ):
        run = "hypD-20261115" if arm == t05 else None
        take = b.take(record, arm, f"{label} · Design aus Text", run=run)
        b.rate(trial_id, take, "Design nur aus Text: „A cheerful young woman in her twenties, bright and fast“. "
               "Passt die Stimme, klingt sie natürlich?", ["fit", "naturalness", "usability"])
    for trial_id, record, arm, label in (
        ("older-t03", "H10B-t0.3_vector_older-658fcad1-0", t03, "t 0.3"),
        ("older-t05", "H10B-vector_older-658fcad1-0", t05, "t 0.5"),
    ):
        run = "hypD-20261115" if arm == t05 else None
        take = b.take(record, arm, f"{label} · Jakob „viel älter“", run=run)
        b.rate(trial_id, take, "Anweisung „The same voice, but much older (about 80)“: klingt er älter und noch nach Jakob?",
               ["fit", "identity"], reference=ref)
    joy = b.take("H10B-t0.3_vector_joy-658fcad1-0", t03, "t 0.3 · Freude")
    b.rate("joy-t03", joy, "Anweisung „wachsende Begeisterung und Freude“: wie ausdrucksstark und natürlich?",
           ["expressiveness", "naturalness"])
    return b.manifest(
        id="hypE-merge-hybrid",
        title="Ein Modell für Design und Regie? (Hybrid aus CustomVoice + VoiceDesign)",
        hypothesis="H10B",
        priority=10,
        question="Kann ein gemischtes Modell (Gewichte CustomVoice → VoiceDesign, t ≈ 0.3) aus einer Beschreibung neue "
                 "Stimmen entwerfen UND eine gespeicherte Stimme mit Regieanweisungen führen, ohne sie zu verlieren?",
        why="Heute braucht der Weg Entwerfen → Regie zwei Modelle (2 × 4,3 GB) und einen Modellwechsel. Ein Modell für beides "
            "wäre schneller, sparsamer und macht „diese Stimme, aber …“ in einem Schritt möglich.",
        baseline="CustomVoice pur mit Jakobs Speaker-Vektor (unser heutiger Directed-Clone-Pfad). Für das Design aus Text "
                 "gibt es in diesem Lauf keinen VoiceDesign-Vergleich – bitte absolut bewerten.",
        novelty="Die Mischungen t = 0.3/0.5/0.7. Automatisch gemessen: Identität sinkt mit t (0.83 → 0.63 → 0.62 → 0.43), "
                "Design aus Text funktioniert ab t = 0.3.",
        listen_for=[
            "Identität: Klingt die neutrale Aufnahme noch nach Jakob (gleiche Person, Klangfarbe, Rauheit)?",
            "Design aus Text: Ist das eine glaubwürdige, natürliche junge Frauenstimme – oder künstlich/verwaschen?",
            "Regie „viel älter“: hörbar älter, ohne dass Jakob verschwindet?",
            "Artefakte: Knacksen, Rauschen, metallischer Klang, verschluckte Wörter.",
        ],
        promising_if="t = 0.3 hält Jakob erkennbar (Identität ≥ 4) und das Text-Design ist brauchbar (≥ 3).",
        decision="Vielversprechend → nächster Schritt ist die Hybrid-Engine als Standard-Kandidat (Sweep t 0.2–0.4 auf dem "
                 "Produktionskorpus). Nicht vielversprechend → Speaker-Space-Methoden zuerst, Hybrid bleibt Forschung.",
        automated={"summary": "Zentrierte Identität zu Jakobs Referenz: t0 0.83, t0.3 0.63, t0.5 0.62, t0.7 0.43. "
                              "Text-Design: F0 260/305/332 Hz, WER 0–0.09. Automatische Werte sind Schätzungen."},
        publishable=True,
    )


def anchored_experiment(server: str | None) -> dict[str, Any]:
    b = Builder("hypD-20261115")
    anchored = b.arm("anchored", "VoiceDesign + Identitätsanker", "VoiceDesign bekommt den Speaker-Vektor der Stimme; die "
                     "Beschreibung wirkt darauf.", method="anchored")
    plain = b.arm("plain", "VoiceDesign ohne Anker", "Gleiche „older“-Beschreibung, aber ohne Vektor (neue Person).",
                  "baseline", "describe")
    for prefix, name in (("658fcad1", "Jakob"), ("55837816", "Emma")):
        ref = b.reference(prefix, server)
        same = b.take(f"H8-same-{prefix}-0", anchored, f"{name} · „the same voice“")
        older = b.take(f"H8-older-{prefix}-0", anchored, f"{name} · „much older“ mit Anker")
        control = b.take(f"H8-older_without_vector-{prefix}-0", plain, f"{name} · „much older“ ohne Anker")
        if ref:
            b.rate(f"same-{prefix}", same, f"„The same voice, calm narration“ mit {name}s Anker: dieselbe Person wie die Referenz?",
                   ["identity", "naturalness"], reference=ref)
            b.rate(f"older-{prefix}", older, f"„The same voice, but much older“: klingt das wie eine ältere Version von {name}?",
                   ["identity", "fit", "naturalness"], reference=ref)
        b.ab(f"ab-older-{prefix}", older, control,
             f"Welche Aufnahme ist eher „{name}, nur viel älter“?", "fit", reference=ref)
    new = b.take("H8-new_design-658fcad1-0", anchored, "Jakob-Anker + „cheerful young woman“")
    b.rate("new-design", new, "Jakobs Anker mit der Beschreibung „cheerful young woman“: was entsteht? Natürlich? "
           "(Kein richtig/falsch – reine Neugier: wie stark überschreibt die Beschreibung den Anker?)",
           ["fit", "naturalness"])
    return b.manifest(
        id="hypD-anchored-redesign",
        title="„Diese Stimme, aber älter“ – VoiceDesign mit Identitätsanker",
        hypothesis="H8",
        priority=9,
        question="Kann VoiceDesign eine bestehende Stimme verändern (älter, anderer Charakter), wenn es ihren Speaker-Vektor "
                 "als Anker bekommt – obwohl es dafür nie trainiert wurde?",
        why="Das ist die Kernfunktion im neuen Designer: einen Kandidaten weiterentwickeln, statt jedes Mal eine neue Person "
            "zu würfeln („etwas jünger“, „mehr Charakter“).",
        baseline="Dieselbe „older“-Beschreibung ohne Anker – VoiceDesign erfindet dann eine neue Person.",
        novelty="Der Anker. Automatisch gemessen: Ähnlichkeit zur Quelle 0.48–0.67 (Emma) bzw. 0.19–0.37 (Jakob) statt ≈ 0 "
                "ohne Anker; „older“ spricht deutlich langsamer.",
        listen_for=[
            "Erkennst du die Person der Referenz wieder (Klangfarbe, Sprechweise)?",
            "Klingt die „ältere“ Version wirklich älter – oder nur langsamer?",
            "Ist die Aufnahme natürlich, ohne Artefakte?",
        ],
        promising_if="Mit Anker klar näher an „derselben Person, älter“ als ohne Anker.",
        decision="Vielversprechend → „Same person, but…“ wird im Voice Lab Beta zur Hauptmethode für Wünsche. Sonst bleibt "
                 "dort der Speaker-Space-Nudge (H7) bzw. neues Design.",
        automated={"summary": "Zentrierte Identität zur Quelle (n = 2 je Zelle): Emma 0.48–0.67 (Kontrolle −0.24), "
                              "Jakob 0.19–0.37 (Kontrolle −0.09). Dauer „older“: Emma 14.8 s vs 10.0 s."},
        publishable=True,
    )


def sampled_experiment() -> dict[str, Any]:
    b = Builder("hypD-20261115")
    one = b.arm("s1", "Stichprobe 1σ", "Typischer Bereich des Speaker-Raums.", method="discover")
    two = b.arm("s2", "Stichprobe 2σ", "Ungewöhnlicher Bereich – mehr Charakter oder mehr Fehler?", method="discover")
    for index in range(4):
        take = b.take(f"H12-sampled_1sigma-random-{index}", one, f"Neue Stimme 1σ · {index + 1}")
        b.rate(f"s1-{index}", take, "Eine Stimme, die es nie gab (zufällig aus dem Speaker-Raum). Natürlich? Brauchbar?",
               ["naturalness", "usability"])
    for index in range(4):
        take = b.take(f"H12-sampled_2sigma-random-{index}", two, f"Neue Stimme 2σ · {index + 1}")
        b.rate(f"s2-{index}", take, "Weiter außen im Speaker-Raum gezogen. Natürlich? Brauchbar? Charaktervoll?",
               ["naturalness", "usability"])
    joy = b.take("H12-sampled_1sigma_joy-random-0", one, "Neue Stimme + Freude")
    b.rate("s1-joy", joy, "Neue Stimme mit Regie „wachsende Freude“: funktioniert Ausdruck auch auf erfundenen Stimmen?",
           ["expressiveness", "naturalness"])
    return b.manifest(
        id="hypD-discover-voices",
        title="Stimmen entdecken: neue Sprecher aus dem Speaker-Raum",
        hypothesis="H12",
        priority=8,
        question="Sind zufällig aus dem gelernten Speaker-Raum gezogene Vektoren glaubwürdige, neue Stimmen?",
        why="Ergibt „Entdecken“ ohne Beschreibung: in Sekunden neue Sprecher, mit eingebauter Regie (CustomVoice) und exakt "
            "reproduzierbar (der Vektor wird gespeichert).",
        baseline="Keine – absolute Bewertung. Zum Vergleich: deine bisher gespeicherten Stimmen.",
        novelty="Stimmen ohne Beschreibung und ohne Referenz. Automatisch: alle verständlich (WER ≤ 0.04), beide "
                "Geschlechter, untereinander verschieden.",
        listen_for=[
            "Klingt die Stimme wie ein echter Mensch – oder synthetisch, gepresst, verwaschen?",
            "Würdest du sie in einer Produktion nutzen (Erzähler, Nebenrolle)?",
            "1σ vs 2σ: wird es interessanter oder kaputter?",
        ],
        promising_if="Mindestens die Hälfte der 1σ-Stimmen natürlich (≥ 4).",
        decision="Vielversprechend → „Discover“ wird eine sichtbare (experimentelle) Methode im Voice Lab mit 1σ als "
                 "Standard. Sonst bleibt Entdecken bei Beschreibungen.",
        automated={"summary": "10 Stimmen aus einer 24-Komponenten-Gauß-Verteilung über 243 Takes; WER ≤ 0.043, F0 90–239 Hz."},
        publishable=True,
    )


def axes_experiment() -> dict[str, Any]:
    b = Builder("hypD-20261115")
    base = b.arm("step0", "Original-Vektor", "Ausgangsstimme (Schritt 0) – dient als Referenz.", "reference")
    nudge = b.arm("nudge", "Achsen-Schritt", "Vektor entlang der gelernten Alters-/Geschlechtsachse verschoben.",
                  method="nudge")
    for prefix, name in (("55837816", "Emma"), ("658fcad1", "Jakob")):
        start = b.take(f"H7-age_axis_0_1_2-{prefix}-0", base, f"{name} · Schritt 0")
        for step in (1, 2):
            take = b.take(f"H7-age_axis_0_1_2-{prefix}-{step}", nudge, f"{name} · Alter +{step}")
            b.rate(f"age-{prefix}-{step}", take, f"{name}, {step} Schritt(e) älter. Klingt es älter – und noch nach derselben "
                   "Person wie Schritt 0?", ["fit", "identity", "naturalness"], reference=start)
    flip = b.take("H7-gender_flip-658fcad1-1", nudge, "Jakob · Geschlechtsachse +2.5")
    b.rate("gender-flip", flip, "Jakob entlang der Geschlechtsachse verschoben: entsteht eine glaubwürdige weibliche "
           "„Schwester“? Natürlich?", ["fit", "naturalness"])
    return b.manifest(
        id="hypD-axis-nudges",
        title="Stimmen verschieben: Alters- und Geschlechtsachse",
        hypothesis="H7",
        priority=7,
        question="Kann man eine Stimme im Speaker-Raum gezielt „älter“ (oder weiblicher) schieben und dabei die Person halten?",
        why="Das wäre der schnelle, präzise Regler hinter Wünschen wie „etwas jünger“ – ohne neue Beschreibung, ohne neue Person.",
        baseline="Schritt 0 (unveränderter Vektor) derselben Stimme.",
        novelty="Achsen aus gelabelten Design-Takes. Automatisch: Emma behält Identität (0.82 → 0.75 → 0.74), Jakob verliert "
                "mehr (0.74 → 0.61 → 0.47); Sprechtempo langsamer, tiefer.",
        listen_for=["Wird die Stimme hörbar älter (nicht nur langsamer)?", "Ist es noch dieselbe Person?",
                    "Bleibt sie natürlich?"],
        promising_if="Schritt 1 klingt älter und Identität ≥ 4.",
        decision="Vielversprechend → „Nudge“-Regler (Alter) im Voice Lab mit Schrittweite ±1. Sonst nur über Beschreibung/Anker.",
        automated={"summary": "Alter +1/+2: Emma 11.2 → 14.9 → 15.8 s, F0 236 → 185 → 199 Hz; Jakob Identität 0.74 → 0.61 → 0.47. "
                              "Geschlecht: F0 109 → 207 Hz."},
        publishable=True,
    )


def codebook_experiment() -> dict[str, Any]:
    b = Builder("hypE-20261115")
    full = b.arm("k16", "16 Codebooks (heute)", "Volle akustische Detailtiefe.", "baseline")
    k12 = b.arm("k12", "12 Codebooks + Mittelwert-Füllung", "≈ 16–23 % schneller pro Frame.", method="draft-speed")
    k8 = b.arm("k08", "8 Codebooks + Mittelwert-Füllung", "≈ 40 % schneller, Identität sinkt messbar.", method="draft-speed")
    for voice, name in (("ryan", "Ryan"), ("658fcad1", "Jakob")):
        a = b.take(f"H1c-meanfill_k16-{voice}-0", full, f"{name} · 16")
        b12 = b.take(f"H1c-meanfill_k12-{voice}-0", k12, f"{name} · 12")
        b8 = b.take(f"H1c-meanfill_k08-{voice}-0", k8, f"{name} · 8")
        b.ab(f"ab12-{voice}", a, b12, f"{name}: Hörst du einen Unterschied? Welche klingt besser?",
             note="„Kein Unterschied hörbar“ ist hier die wichtigste Antwort.")
        b.ab(f"ab8-{voice}", a, b8, f"{name}: Welche klingt besser?")
    return b.manifest(
        id="hypE-draft-speed",
        title="Schneller rendern mit weniger Codebooks („Draft Speed“)",
        hypothesis="H1c",
        priority=5,
        question="Hört man es, wenn nur 12 (oder 8) der 16 akustischen Codebooks generiert und die übrigen mit ihrem "
                 "Mittelwert gefüllt werden?",
        why="12 Codebooks sparen 16–23 % Rechenzeit pro Frame – ideal für schnelle Entwürfe im Designer, wenn es kaum hörbar ist.",
        baseline="Volle 16 Codebooks, gleicher Text, gleicher Seed.",
        novelty="Mittelwert-Füllung statt Nullen (Nullen zerstörten den Inhalt unter 12).",
        listen_for=["Klangfarbe/Brillanz: fehlt Detail, klingt es dumpfer?", "Ist es noch dieselbe Person?",
                    "Verständlichkeit und Tempo."],
        promising_if="Bei 12 meist „kein Unterschied hörbar“.",
        decision="Vielversprechend → optionaler „Draft“-Modus für Kandidaten-Runden (Qualitäts-Gate + 30-Request-Lauf folgt).",
        automated={"summary": "ms/Frame: 154–158 (16), 124–133 (12), 94–96 (8). Identität Jakob 0.825 → 0.77 → 0.39; WER 0–0.09."},
        publishable=True,
    )


def anchored_flip_experiment() -> dict[str, Any]:
    b = Builder("hypE-20261115")
    anchored = b.arm("anchored", "VoiceDesign + männlicher Anker", "Zufälliger Vektor von der männlichen Seite als Anker.",
                     method="anchored-sample")
    plain = b.arm("plain", "VoiceDesign pur", "Nur Beschreibung (heutiger Designer).", "baseline", "describe")
    for brief, label in (("short_man", "„A German man in his forties.“"), ("age68", "„A man in his late sixties …“")):
        for index in (0, 1):
            a = b.take(f"H13-anchored_male-{brief}-{index}", anchored, f"{brief} · Anker {index + 1}")
            c = b.take(f"H13-plain_control-{brief}-{index}", plain, f"{brief} · pur {index + 1}")
            b.ab(f"ab-{brief}-{index}", a, c, f"Beschreibung {label}: Welche Aufnahme passt besser und klingt natürlicher?",
                 "fit", note="Achtung: Anker-Takes sind leiser (≈ −10 dB) – Lautstärke bitte ignorieren.")
    return b.manifest(
        id="hypE-anchored-sampling",
        title="Weniger Fehlgriffe beim Entwerfen? Design mit zufälligem Anker",
        hypothesis="H13",
        priority=4,
        question="Verhindert ein Anker von der „richtigen“ Seite der Geschlechtsachse, dass VoiceDesign für eine Männer-"
                 "beschreibung gelegentlich eine Frauenstimme liefert – ohne Qualität zu verlieren?",
        why="Ca. 6 % der Design-Takes kippen ins andere Geschlecht (du hast das gehört). Ein Anker könnte das abstellen.",
        baseline="VoiceDesign pur mit derselben Beschreibung und demselben Seed.",
        novelty="Zufälliger Anker. Automatisch: alle Anker-Takes männlich, mehr Vielfalt, aber leiser und langsamer.",
        listen_for=["Passt die Stimme zur Beschreibung?", "Klingt sie natürlich (oder gedämpft, zögerlich)?"],
        promising_if="Anker gewinnt oder „kein Unterschied“ – dann ist er ein billiger Schutz.",
        decision="Vielversprechend → Anker als optionaler Schutz im Designer. Sonst bleibt die automatische Warnung (U11).",
        automated={"summary": "12/12 Anker-Takes männlich (Kontrolle hier auch ohne Kipper); RMS ≈ −36 vs −23 dB; 16–19 s vs 14 s."},
        publishable=True,
    )


def directed_hq_experiment(server: str | None) -> dict[str, Any]:
    b = Builder("hypA-hq-en-20261115")
    faithful = b.arm("faithful", "Faithful (Base ICL)", "Heutiger Standard: Referenz-Klonen mit Base.", "baseline", "faithful")
    directed = b.arm("directed", "Directed (CustomVoice + Vektor)", "Gleiche Stimme mit Regie-Fähigkeit.", method="direct")
    for prefix in ("42c5a535", "f58db882"):
        ref = b.reference(prefix, server)
        name = VOICE_NAMES[prefix]
        rows = {(r["condition"], r.get("instruct_key"), r.get("text_key")): r for r in b.records.values() if r["voice"] == prefix}
        f = b.take(rows[("base_icl", None, "narration")]["id"], faithful, f"{name} · faithful")
        d = b.take(rows[("cv_xvec", None, "narration")]["id"], directed, f"{name} · directed neutral")
        if ref:
            b.ab(f"ab-{prefix}", f, d, f"{name}: Welche klingt mehr nach der Referenz?", "identity", reference=ref)
            b.rate(f"id-{prefix}", d, f"{name} directed (neutral): dieselbe Person?", ["identity"], reference=ref)
        for key, label in (("sad_en", "traurig"), ("angry_en", "wütend"), ("whisper_en", "flüsternd")):
            take = b.take(rows[("cv_xvec", key, "excited")]["id"], directed, f"{name} · {label}")
            b.rate(f"dir-{prefix}-{key}", take, f"{name}, Regie „{label}“: wirkt die Regie – und bleibt die Person?",
                   ["expressiveness", "identity", "naturalness"], reference=ref)
    return b.manifest(
        id="hypA-hq-directed-identity",
        title="Directed Clones mit hochwertigen Referenzen: bleibt die Person erkennbar?",
        hypothesis="Hypothese A (ADR-0005)",
        priority=6,
        question="Halten Directed Clones (CustomVoice + Speaker-Vektor) bei sehr guten Referenzen die Identität – auch mit "
                 "starker Regie?",
        why="Entscheidet, ob „Directed“ in Create/Batch das Experimental-Label verliert.",
        baseline="Faithful (Base ICL) mit derselben Referenz und demselben Text.",
        novelty="Regie (traurig, wütend, flüsternd) auf geklonten Stimmen.",
        listen_for=["Ist es dieselbe Person wie die Referenz?", "Wirkt die Regie?", "Natürlich, ohne Artefakte?"],
        promising_if="Directed neutral ≥ 4 Identität und Regie hörbar.",
        decision="Vielversprechend → „Directed“ wird Beta statt experimentell.",
        automated={"summary": "Zentrierte Identität: Stewart faithful 0.81, directed 0.61–0.70; Merz directed 0.30–0.75 "
                              "(neutral narration auffällig niedrig)."},
        publishable=False,
        publish_note="Enthält Klone realer Personen – nur lokal anhören, nicht veröffentlichen.",
    )


def build_all(server: str | None) -> list[Path]:
    builders = [
        ("hypE-20261115", lambda: merge_experiment(server)),
        ("hypD-20261115", lambda: anchored_experiment(server)),
        ("hypD-20261115-discover", sampled_experiment),
        ("hypD-20261115-axes", axes_experiment),
        ("hypE-20261115-speed", codebook_experiment),
        ("hypE-20261115-anchor", anchored_flip_experiment),
        ("hypA-hq-en-20261115", lambda: directed_hq_experiment(server)),
    ]
    written = []
    for folder_name, build in builders:
        manifest = build()
        run = manifest["source"]["run"]
        folder = RESULTS / run if folder_name == run else RESULTS / folder_name
        if folder_name != run:
            # Several experiments per run: one folder per experiment that points at the run's audio.
            folder.mkdir(parents=True, exist_ok=True)
            for take in manifest["takes"]:
                take["audio"].setdefault("run", run)
        written.append(write_experiment(folder, manifest))
        print(f"{manifest['id']}: {len(manifest['trials'])} trials -> {folder.name}/experiment.json")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", default="http://127.0.0.1:17493", help="Voicebox server for reference clips ('' = offline)")
    args = parser.parse_args()
    build_all(args.server or None)


if __name__ == "__main__":
    main()
