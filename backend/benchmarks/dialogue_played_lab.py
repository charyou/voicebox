"""Listening experiment for played dialogue (ADR-0015): the classic Creator mix against the new timing.

Input is a run folder with mixes made by the product's own cut flow (``<name>.cut.json`` beside ``wav/<name>.wav``):
``umzug-classic``, ``umzug-played-sametakes``, ``umzug-played-runon``, ``umzug-played-runon-short``,
``balkon-classic``, ``balkon-played``. The builder cuts excerpts at cue boundaries and writes ``experiment.json``
(schema: ``tools/studio/LAB.md``), so the experiment appears in Studio -> Research -> Listening Lab.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.dialogue_played_lab backend\\tests\\results\\expressive\\dialogue-20261129

``--followup`` builds the second round (``dialogue-played-2``) and ``--recovery`` the one-trial check of the
recovery rule (``dialogue-played-3``), each from a folder of its own.
"""

# ruff: noqa: RUF001 - the questions are German prose for the listener
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

from backend.benchmarks.research_experiments import write_experiment

ARMS = [
    {"id": "classic", "label": "bisher (classic)", "role": "baseline",
     "description": "Der heutige Creator: Abstände von Dateikante zu Dateikante, unterbrochene Zeile als „bricht ab“ gespielt."},
    {"id": "played-same", "label": "neu: nur Timing", "role": "candidate",
     "description": "Dieselben Takes, neu gemischt: Abstände von Wort zu Wort, der Unterbrecher schneidet ins letzte Wort."},
    {"id": "played", "label": "neu: played", "role": "candidate",
     "description": "Timing von Wort zu Wort, gehaltene Momente, unterbrochene Zeilen im vollen Fluss gespielt und überlappt."},
    {"id": "played-short", "label": "neu: played, kurz weiterlaufend", "role": "candidate",
     "description": "Wie „played“, aber die unterbrochene Stimme verstummt etwa 0,13 s nach ihrem Text statt am nächsten Wortende."},
]


def _excerpt(run: Path, name: str, first: str | None, last: str | None, out: str) -> dict:
    """Cut ``wav/<name>.wav`` from the start of cue ``first`` to the end of cue ``last`` (whole piece when both are None)."""
    sheet = json.loads((run / f"{name}.cut.json").read_text(encoding="utf-8"))
    cues = {cue["segment"]: cue for cue in sheet["cues"]}
    with wave.open(str(run / "wav" / f"{name}.wav")) as handle:
        params, frames = handle.getparams(), handle.readframes(handle.getnframes())
    width = params.sampwidth * params.nchannels
    start = max(0.0, cues[first]["start"] - 0.25) if first else 0.0
    end = min(sheet["duration"], max(cue["end"] for cue in sheet["cues"] if cue["segment"] <= last) + 0.45) if last else sheet["duration"]
    a, b = int(start * params.framerate) * width, int(end * params.framerate) * width
    (run / "wav").mkdir(exist_ok=True)
    with wave.open(str(run / "wav" / out), "wb") as handle:
        handle.setparams(params)
        handle.writeframes(frames[a:b])
    heard = [cue.get("heard_gap_ms") for cue in sheet["cues"] if cue.get("heard_gap_ms") is not None and (not first or cue["segment"] >= first) and (not last or cue["segment"] <= last)]
    return {"file": f"wav/{out}", "seconds": round(end - start, 1), "timing": sheet.get("timing", "classic"),
            "runon_s": [cue["runon_s"] for cue in sheet["cues"] if cue.get("runon_s") is not None], "heard_gap_ms": heard}


def build(run: Path) -> dict:
    takes, trials = [], []

    def take(take_id: str, arm: str, label: str, name: str, first: str | None, last: str | None) -> str:
        info = _excerpt(run, name, first, last, f"{take_id}.wav")
        takes.append({"id": take_id, "arm": arm, "label": label, "audio": {"file": info["file"]},
                      "metrics": {"seconds": info["seconds"], "timing": info["timing"],
                                  **({"runs_on_s": info["runon_s"]} if info["runon_s"] else {})}})
        return take_id

    def ab(trial_id: str, a: str, b: str, question: str, criterion: str = "preference") -> None:
        trials.append({"id": trial_id, "kind": "ab", "a": a, "b": b, "blind": True, "criterion": criterion, "question": question})

    # the quarrel: five interruptions, six quick comebacks (cues s0003-s0017)
    q_classic = take("streit-classic", "classic", "Streit · bisher", "umzug-classic", "s0003", "s0017")
    q_same = take("streit-same", "played-same", "Streit · nur neues Timing", "umzug-played-sametakes", "s0003", "s0017")
    q_played = take("streit-played", "played", "Streit · played", "umzug-played-runon", "s0003", "s0017")
    q_short = take("streit-short", "played-short", "Streit · played, kurz", "umzug-played-runon-short", "s0003", "s0017")
    ab("streit", q_classic, q_played, "Der Streit (ca. 40 s): In welcher Fassung spielen die drei wirklich miteinander – fallen sich ins Wort, "
       "reagieren aufeinander? Welche klingt weniger nach zusammengesetzten Takes?")
    ab("streit-nur-timing", q_classic, q_same, "Dieselben Aufnahmen, nur anders gemischt: Welche Fassung hat das glaubwürdigere Tempo "
       "zwischen den Sprechern?", "naturalness")
    ab("unterbrechung-methode", q_same, q_played, "Beide im neuen Timing. Unterschied nur bei den fünf unterbrochenen Zeilen: einmal als "
       "„bricht ab“ gespielt und hart geschnitten, einmal im vollen Fluss gespielt und überlappt. Welche Unterbrechungen sind glaubwürdiger?",
       "naturalness")
    ab("weiterlaufen-laenge", q_played, q_short, "Wie lange darf die unterbrochene Stimme weiterreden? Einmal bis zum Ende des nächsten "
       "(nicht im Skript stehenden) Wortes, einmal nur einen Atemzug. Was klingt richtig – und stört dich das zusätzliche Wort?")
    # the turn of the scene: the quarrel tips into something quiet (s0015-s0022)
    p_classic = take("wende-classic", "classic", "Wende · bisher", "umzug-classic", "s0015", None)
    p_played = take("wende-played", "played", "Wende · played", "umzug-played-runon", "s0015", None)
    ab("wende", p_classic, p_played, "Vom Streit ins Leise („Ich habe Angst um dich“): Welche Fassung lässt dem Moment den Raum, den er braucht – "
       "ohne zu schleppen?")
    # the whole scene
    w_classic = take("szene-classic", "classic", "Ganze Szene · bisher", "umzug-classic", None, None)
    w_played = take("szene-played", "played", "Ganze Szene · played", "umzug-played-runon", None, None)
    ab("szene", w_classic, w_played, "Die ganze Szene (1 min): Welche würdest du veröffentlichen?")
    # the control: a calm narration with a quiet conversation, same takes in both
    c_classic = take("balkon-classic", "classic", "Kontrolle · bisher", "balkon-classic", None, None)
    c_played = take("balkon-played", "played", "Kontrolle · played", "balkon-played", None, None)
    ab("kontrolle", c_classic, c_played, "Kontrolle, ruhige Erzählung mit Gespräch (dieselben Aufnahmen): Hörst du einen Unterschied? "
       "Wird das Gespräch im neuen Timing gehetzt oder verliert es Ruhe? („gleich“ ist eine gute Antwort.)")
    trials.append({"id": "szene-note", "kind": "rate", "take": w_played, "criteria": ["naturalness", "expressiveness", "usability"],
                   "question": "Die neue Fassung für sich: Wie natürlich wirkt das Zusammenspiel?"})
    return {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "id": "dialogue-played", "priority": 12,
        "title": "Dialoge, die gespielt klingen: neues Timing und echte Unterbrechungen",
        "hypothesis": "L-2026-11-67",
        "question": "Klingen schnelle Dialoge und Unterbrechungen glaubwürdiger, wenn der Creator von Wort zu Wort mischt, Momente hält "
                    "und unterbrochene Zeilen im vollen Fluss spielen lässt?",
        "why": "Gemessen an Castle Victoria: ein „Latch“ war mit 40 ms verlangt und nach 273 ms zu hören (121–1001 ms), ein normaler "
               "Wechsel nach 506 ms statt 230–300 ms. In der Testszene setzte der Unterbrecher im Mittel 7 ms NACH dem letzten Wort ein – "
               "es wurde nie gleichzeitig gesprochen. Die Regie war richtig; die Montage hat sie nicht hörbar gemacht.",
        "baseline": "Der heutige Creator (classic), über den normalen Produktionsweg erzeugt: Szene „Der Umzug“, Regie und Besetzung unverändert.",
        "novelty": "„Played“: Abstände vom letzten Wort zum ersten Wort (Word-Alignment), gehaltene Momente (beat) an der Wende, ruhige Zeilen "
                   "kommen nicht gehetzt, unterbrochene Zeilen mit einer erfundenen, nie als Satz hörbaren Fortsetzung gerendert und unter dem "
                   "Einsatz des anderen ausgeblendet. Kosten: 5 von 21 Zeilen neu gerendert (42 s), sonst nur neu gemischt.",
        "listen_for": ["Fallen sich die Figuren wirklich ins Wort – oder übergibt einer höflich an den nächsten?",
                       "Klingt das Ende einer unterbrochenen Zeile nach „wollte weiterreden“ oder nach „wusste, dass Schluss ist“?",
                       "Stört das eine zusätzliche, halb verdeckte Wort unter dem Unterbrecher (z. B. „… wirklich sehr schön“)?",
                       "Bekommt „Das hast du mir nie gesagt.“ den Raum eines getroffenen Menschen?",
                       "Ist irgendwo ein Schnitt, ein Klick, ein abgehackter Wortanfang zu hören?"],
        "promising_if": "„played“ gewinnt den Streit und die ganze Szene, und die Kontrolle ist gleich oder besser.",
        "decision": "Gewinnt „played“ klar → Standard für neue Werke (classic bleibt wählbar). Gewinnt nur das Timing, nicht die "
                    "Unterbrechungs-Methode → Timing als Standard, Weiterlaufen bleibt experimentell. Verliert die Kontrolle → played nur "
                    "für Szenen mit schnellem Tempo.",
        "automated": {"summary": "Alle Wörter jeder Fassung per Forced Alignment gemessen (167/167); in „played“ entspricht der gehörte "
                                 "Abstand dem verlangten (Latch 40 ms, Wende 700/900 ms); die Fortsetzung läuft 0,13–0,41 s weiter und "
                                 "erscheint in keinem Untertitel. Ob es besser klingt, misst nichts davon."},
        "publishable": True, "arms": ARMS, "takes": takes, "trials": trials,
    }


def build_followup(run: Path) -> dict:
    """The second round (2026-11-29): played as repaired after the owner's first answers, against played as he heard
    it and against classic. Needs ``umzug-classic``, ``umzug-played-runon``, ``umzug-played-v2``, ``balkon-classic``,
    ``balkon-played-v2`` in ``run`` (the same takes in every mix; nothing was rendered for it)."""
    takes, trials = [], []

    def take(take_id: str, arm: str, label: str, name: str, first: str | None, last: str | None) -> str:
        info = _excerpt(run, name, first, last, f"{take_id}.wav")
        takes.append({"id": take_id, "arm": arm, "label": label, "audio": {"file": info["file"]},
                      "metrics": {"seconds": info["seconds"], "timing": info["timing"],
                                  **({"runs_on_s": info["runon_s"]} if info["runon_s"] else {})}})
        return take_id

    def ab(trial_id: str, a: str, b: str, question: str, criterion: str = "preference") -> None:
        trials.append({"id": trial_id, "kind": "ab", "a": a, "b": b, "blind": True, "criterion": criterion, "question": question})

    q_v1 = take("streit-played-v1", "played-v1", "Streit · played, wie gehört", "umzug-played-runon", "s0003", "s0017")
    q_v2 = take("streit-played-v2", "played-v2", "Streit · played, nachgebessert", "umzug-played-v2", "s0003", "s0017")
    ab("streit-nachgebessert", q_v1, q_v2, "Der Streit, zweimal „played“: Welche Fassung ist sauberer und trotzdem lebendig? Achte auf die "
       "Unterbrechungen (redet die unterbrochene Stimme noch zu lange nach?) und darauf, ob Wechsel noch zu schnell kommen.")
    w_classic = take("szene-classic", "classic", "Ganze Szene · bisher", "umzug-classic", None, None)
    w_v2 = take("szene-played-v2", "played-v2", "Ganze Szene · played, nachgebessert", "umzug-played-v2", None, None)
    ab("szene-veroeffentlichen", w_classic, w_v2, "Die ganze Szene (1 min), dieselbe Frage wie beim ersten Mal: Welche würdest du veröffentlichen?")
    c_classic = take("balkon-classic", "classic", "Kontrolle · bisher", "balkon-classic", None, None)
    c_v2 = take("balkon-played-v2", "played-v2", "Kontrolle · played, nachgebessert", "balkon-played-v2", None, None)
    ab("kontrolle-raum", c_classic, c_v2, "Die ruhige Szene: Ist der Anfang noch gehetzt? Bekommt das Gesagte den Raum, „im Raum zu stehen“ - "
       "und bleibt die zweite Hälfte so gut wie zuvor?")
    trials.append({"id": "szene-note", "kind": "rate", "take": w_v2, "criteria": ["naturalness", "expressiveness", "usability"],
                   "question": "Die nachgebesserte Fassung für sich: Wie natürlich wirkt das Zusammenspiel jetzt?"})
    return {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "id": "dialogue-played-2", "priority": 13,
        "title": "Played, nachgebessert: fester unterbrochen, nicht mehr zu schnell, mehr Raum",
        "hypothesis": "L-2026-11-67",
        "question": "Beheben die Nachbesserungen, was du an „played“ gehört hast - ohne zu verlieren, was besser war?",
        "why": "Dein erstes Urteil: Streit, Timing und Wende gingen an played, die ganze Szene zum Veröffentlichen an classic "
               "(„angenehmer, sauberer“). Anmerkungen: manche Wechsel zu schnell, die unterbrochene Stimme redet zu lange und zu weich "
               "nach, der ruhige Anfang wirkt etwas gehetzt.",
        "baseline": "Classic wie bisher, und played so, wie du es beim ersten Mal gehört hast. Dieselben Aufnahmen in allen Fassungen.",
        "novelty": "Nur neu gemischt, nichts neu aufgenommen: die unterbrochene Stimme verstummt einen Atemzug (0,08 s) nach ihrem Text "
                   "und weicht schneller (-9 dB); ein normaler Wechsel ist nie schneller als 200 ms von Wort zu Wort, ein direkter "
                   "Anschluss 80 statt 40 ms; ruhige und natürliche Szenen bekommen mehr Raum (eigene Tempo-Tabelle); die Regie hält "
                   "jetzt auch dort einen Moment, wo das Gesagte im Raum stehen soll (in der ruhigen Szene vor „Und jetzt?“).",
        "listen_for": ["Sind die Unterbrechungen jetzt fest genug - oder zu hart?",
                       "Gibt es noch Wechsel, die zu schnell kommen? Wo fehlt umgekehrt jetzt Tempo?",
                       "Klingt die ganze Szene so sauber wie die klassische Fassung?",
                       "Ruhige Szene: steht „Ein Haus merkt, wenn man geht“ im Raum, bevor „Und jetzt?“ kommt?"],
        "promising_if": "Die nachgebesserte Fassung gewinnt gegen die erste und die ganze Szene geht nicht mehr an classic.",
        "decision": "Gewinnt sie auch die ganze Szene und die Kontrolle → played wird für Szenen mit schnellem Tempo empfohlen und der "
                    "nächste Schritt ist der Stil pro Szene durch die Regie. Geht die ganze Szene wieder an classic → played bleibt ein "
                    "Werkzeug für einzelne Stellen; dann zuerst den gehaltenen Moment in den klassischen Mix übernehmen.",
        "automated": {"summary": "Gleiche Takes in allen Fassungen; gehörte Abstände in der nachgebesserten Fassung: Anschluss 80 ms, "
                                 "schnelle Wechsel 200 ms, zögernde Zeilen 360 ms, Wende 700/900 ms; Überlappung bei Unterbrechungen "
                                 "0,30 s. Der klassische Mix ist bitgenau unverändert. Ob es besser klingt, misst nichts davon."},
        "publishable": True,
        "arms": [ARMS[0],
                 {"id": "played-v1", "label": "played, wie gehört", "role": "baseline", "description": "Die Fassung aus dem ersten Hörvergleich."},
                 {"id": "played-v2", "label": "played, nachgebessert", "role": "candidate",
                  "description": "Kurzes, festeres Weiterlaufen; Untergrenze für schnelle Wechsel; mehr Raum in ruhigen Szenen."}],
        "takes": takes, "trials": trials,
    }


def build_recovery(run: Path) -> dict:
    """One trial (2026-11-29): the interrupted speaker collects himself before he answers. Needs ``umzug-played-v2``
    and ``umzug-played-v3`` in ``run`` (the same takes; only one pause differs)."""
    takes = []
    for take_id, arm, label, name in (("nein-v2", "played-v2", "ohne Sammeln", "umzug-played-v2"), ("nein-v3", "played-v3", "mit Sammeln", "umzug-played-v3")):
        info = _excerpt(run, name, "s0005", "s0012", f"{take_id}.wav")
        takes.append({"id": take_id, "arm": arm, "label": f"Um das „Nein“ · {label}", "audio": {"file": info["file"]},
                      "metrics": {"seconds": info["seconds"], "timing": info["timing"]}})
    return {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "id": "dialogue-played-3", "priority": 13,
        "title": "Played: nach dem „Nein“ kurz sammeln",
        "hypothesis": "L-2026-11-67",
        "question": "Wirkt Jägers Antwort nach dem „Nein“, das ihn abschneidet, jetzt richtig - oder ist die Pause zu lang?",
        "why": "Deine Anmerkung aus der zweiten Runde, zweimal: nach dem „Nein“ hätte sich der andere erst kurz gesammelt; es wirkte "
               "noch etwas zu schnell.",
        "baseline": "Die nachgebesserte Fassung, die du zuletzt gehört hast (Antwort 200 ms nach dem „Nein“).",
        "novelty": "Neue Regel im Played-Mix: Wer gerade unterbrochen wurde und als Nächster spricht, kommt frühestens nach 500 ms von "
                   "Wort zu Wort - außer die Regie oder du legen den Einsatz fest. In dieser Szene ändert das genau eine Pause.",
        "listen_for": ["Sammelt sich Jäger hörbar - oder fällt die Szene an dieser Stelle aus dem Tempo?"],
        "promising_if": "Die Fassung mit Sammeln gewinnt.",
        "decision": "Gewinnt sie → Regel bleibt. Zu lang → kürzer (350 ms). Stört sie → Regel raus, die Regie setzt dort einen Moment.",
        "automated": {"summary": "Gleiche Takes; einzige Änderung: Antwort 500 statt 200 ms nach dem „Nein“. Classic bitgenau unverändert."},
        "publishable": True,
        "arms": [{"id": "played-v2", "label": "ohne Sammeln", "role": "baseline", "description": "Die Fassung der zweiten Runde."},
                 {"id": "played-v3", "label": "mit Sammeln", "role": "candidate", "description": "Wer unterbrochen wurde, antwortet frühestens nach 500 ms."}],
        "takes": takes,
        "trials": [{"id": "nein", "kind": "ab", "a": "nein-v2", "b": "nein-v3", "blind": True, "criterion": "preference",
                    "question": "Rund um das „Nein“ (ca. 20 s): In welcher Fassung reagiert Jäger glaubwürdiger darauf, dass er abgeschnitten wurde?"}],
    }


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    builder = build_recovery if "--recovery" in sys.argv else build_followup if "--followup" in sys.argv else build
    print(write_experiment(folder, builder(folder)))
