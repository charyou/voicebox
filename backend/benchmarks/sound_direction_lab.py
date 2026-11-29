"""Listening experiment for Creator sound direction (ADR-0016): the same takes with and without the sound design.

Input is a run folder with mixes made by the product's own cut flow on copies of real productions, one folder per
mix under ``src/``::

    src/<name>/cut.json     the cue sheet of the cut
    src/<name>/master.wav   the mix with its sound design
    src/<name>/plain.wav    the same cut without it (the Creator's ``without-sound.wav``: voices and music as they are)

Names: ``rot-subtle``, ``rot-cinematic`` (*Rotkäppchen hat keine Zeit*, a spoken-word thriller), ``stadt-atmospheric``
(*Eine Stadt lang*, a fairy tale of two rivers), ``castle-subtle``, ``castle-atmospheric`` (*Castle Victoria*, a
first-person account with music). The builder cuts excerpts at cue boundaries and writes ``experiment.json`` (schema:
``tools/studio/LAB.md``), so the experiment appears in Studio -> Research -> Listening Lab. ``src/`` can be deleted
afterwards; the excerpts under ``wav/`` are all the experiment needs.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.sound_direction_lab backend\\tests\\results\\expressive\\sound-20261129
"""

# ruff: noqa: RUF001 - the questions are German prose for the listener
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

from backend.benchmarks.research_experiments import write_experiment

ARMS = [
    {"id": "plain", "label": "ohne Sounddesign", "role": "baseline",
     "description": "Derselbe Mix ohne die Klangebene: dieselben Takes an denselben Stellen, die Musik unverändert."},
    {"id": "director", "label": "Klangregie (Vorschlag des Directors)", "role": "candidate",
     "description": "Orte und Geräusche, wie der Director sie aus dem Text geplant und in der vorgeschlagenen Intensität gemischt hat."},
    {"id": "fuller", "label": "Klangregie, eine Stufe voller", "role": "candidate",
     "description": "Derselbe Plan, in der Intensität eine oder zwei Stufen höher: zusätzliche Geräusche der Stufen „Atmosphäre“ und „Ornament“."},
]


def _excerpt(run: Path, name: str, file: str, first: str | None, last: str | None, out: str) -> dict:
    """Cut ``src/<name>/<file>`` from shortly before cue ``first`` to shortly after cue ``last`` (both in the cut)."""
    source = run / "src" / name
    sheet = json.loads((source / "cut.json").read_text(encoding="utf-8"))
    order = [cue["segment"] for cue in sheet["cues"]]
    cues = {cue["segment"]: cue for cue in sheet["cues"]}
    a = order.index(first) if first else 0
    b = order.index(last) if last else len(order) - 1
    start = max(0.0, cues[order[a]]["start"] - (2.2 if a else 0.0))
    end = min(sheet["duration"], (cues[order[b + 1]]["start"] - 0.1) if b + 1 < len(order) else sheet["duration"])
    with wave.open(str(source / file)) as handle:
        params = handle.getparams()
        handle.setpos(int(start * params.framerate))
        frames = handle.readframes(int((end - start) * params.framerate))
    (run / "wav").mkdir(exist_ok=True)
    with wave.open(str(run / "wav" / out), "wb") as handle:
        handle.setparams(params)
        handle.writeframes(frames)
    heard = [row for row in sheet.get("sound") or [] if row["start"] < end and row["end"] > start]
    return {"file": f"wav/{out}", "seconds": round(end - start, 1), "stance": sheet.get("sound_stance"),
            "sounds": [f"{row['name']} ({'Ort' if row['kind'] == 'ambience' else 'Geräusch'})" for row in heard] if file == "master.wav" else []}


def build(run: Path) -> dict:
    takes, trials = [], []

    def take(take_id: str, arm: str, label: str, name: str, first: str | None, last: str | None) -> str:
        info = _excerpt(run, name, "plain.wav" if arm == "plain" else "master.wav", first, last, f"{take_id}.wav")
        takes.append({"id": take_id, "arm": arm, "label": label, "audio": {"file": info["file"]},
                      "metrics": {"seconds": info["seconds"], **({"stance": info["stance"], "heard": info["sounds"]} if arm != "plain" else {})}})
        return take_id

    def ab(trial_id: str, a: str, b: str, question: str, criterion: str = "preference") -> None:
        trials.append({"id": trial_id, "kind": "ab", "a": a, "b": b, "blind": True, "criterion": criterion, "question": question})

    # Rotkäppchen hat keine Zeit: a spoken-word thriller - the case where too much sound would hurt
    r1p = take("rot-anruf-ohne", "plain", "Rotkäppchen · Anruf · ohne", "rot-subtle", "s0020", "s0033")
    r1s = take("rot-anruf-dezent", "director", "Rotkäppchen · Anruf · dezent", "rot-subtle", "s0020", "s0033")
    ab("rot-anruf", r1p, r1s, "Slam-Text, der Anruf (Café → „Bei Oma klingelt das Festnetz“ → Jäger): Einmal nur Stimmen und Musik, einmal mit "
       "einem leisen Café, einer Küche und einem einzelnen Klingeln. Was ist besser – oder stört die Klangebene den Sprechrhythmus? "
       "(„gleich“ ist eine gute Antwort.)")
    r2p = take("rot-schluss-ohne", "plain", "Rotkäppchen · Schluss · ohne", "rot-subtle", "s0047", None)
    r2s = take("rot-schluss-dezent", "director", "Rotkäppchen · Schluss · dezent", "rot-subtle", "s0047", None)
    r2c = take("rot-schluss-voll", "fuller", "Rotkäppchen · Schluss · filmisch", "rot-cinematic", "s0047", None)
    ab("rot-schluss", r2p, r2s, "Slam-Text, der Schluss („Klick.“ … „Ich hab Zeit, Oma.“): ohne Klangebene gegen dezent (Leitungsklick, "
       "Kopfhörer auf dem Tisch, fast stille Küche). Welche Fassung würdest du veröffentlichen?")
    ab("rot-intensitaet", r2s, r2c, "Derselbe Schluss, derselbe Plan, zwei Intensitäten: dezent gegen filmisch (zusätzlich der gefaltete Brief, "
       "alles etwas präsenter). Wie viel verträgt dieser Text?")
    # Eine Stadt lang: a fairy tale of two rivers - the case where sound should add something
    m1p = take("stadt-anfang-ohne", "plain", "Flussmärchen · Anfang · ohne", "stadt-atmospheric", None, "s0007")
    m1a = take("stadt-anfang-atmo", "director", "Flussmärchen · Anfang · atmosphärisch", "stadt-atmospheric", None, "s0007")
    ab("stadt-anfang", m1p, m1a, "Märchen, Anfang (zwei Flüsse): ohne Klangebene gegen atmosphärisch – unter dem Intro ein Fluss über Kies, "
       "dann das stille Ufer; die Rufe über die Dächer bleiben trocken. Trägt das Wasser die Erzählung, oder konkurriert es mit Musik und Stimme?")
    m2p = take("stadt-muendung-ohne", "plain", "Flussmärchen · Mündung · ohne", "stadt-atmospheric", "s0024", None)
    m2a = take("stadt-muendung-atmo", "director", "Flussmärchen · Mündung · atmosphärisch", "stadt-atmospheric", "s0024", None)
    ab("stadt-muendung", m2p, m2a, "Märchen, Zusammenfluss und Schluss: ohne Klangebene gegen atmosphärisch (das ruhige Wasser unterhalb der "
       "Mündung, am Ende trinken die Hunde). Macht die Klangebene den Schluss stärker?")
    # Castle Victoria: a first-person account with existing music
    c1p = take("castle-ankunft-ohne", "plain", "Castle Victoria · Ankunft · ohne", "castle-subtle", "s0008", "s0024")
    c1s = take("castle-ankunft-dezent", "director", "Castle Victoria · Ankunft · dezent", "castle-subtle", "s0008", "s0024")
    c1a = take("castle-ankunft-atmo", "fuller", "Castle Victoria · Ankunft · atmosphärisch", "castle-atmospheric", "s0008", "s0024")
    ab("castle-ankunft", c1p, c1s, "Castle Victoria, die Ankunft (die Musik endet, die Kinder kommen): ohne Klangebene gegen dezent – ein kaum "
       "hörbarer Saal mit fernen Gästen. Gibt der Raum der Szene Größe, oder lenkt er ab?")
    ab("castle-intensitaet", c1s, c1a, "Dieselbe Ankunft: dezent gegen atmosphärisch (der Saal etwas präsenter, dazu Alices Schritte quer durch "
       "die Halle). Welche Intensität passt zu Victorias Erzählton?")
    c2p = take("castle-ballsaal-ohne", "plain", "Castle Victoria · Ballsaal · ohne", "castle-subtle", "s0440", None)
    c2s = take("castle-ballsaal-dezent", "director", "Castle Victoria · Ballsaal · dezent", "castle-subtle", "s0440", None)
    ab("castle-ballsaal", c2p, c2s, "Castle Victoria, Schluss im Ballsaal – hier spielt Musik: ohne Klangebene gegen dezent (der Raum des Ballsaals "
       "unter der Musik, er klingt nach dem letzten Satz kurz nach). Arbeiten Musik und Raum zusammen oder gegeneinander?")
    trials.append({"id": "stadt-note", "kind": "rate", "take": m2a, "criteria": ["naturalness", "expressiveness", "usability"],
                   "question": "Die Klangregie für sich (Märchen, Schluss): Wie überzeugend ist die Inszenierung – Auswahl der Geräusche, Pegel, Übergänge?"})
    return {
        "schema_version": 1, "kind": "probe-run", "status": "needs-listening", "id": "sound-direction", "priority": 13,
        "title": "Klangregie: dieselben Takes mit und ohne Sounddesign",
        "hypothesis": "L-2026-11-69",
        "question": "Macht die Klangebene, die der Creator selbst aus dem Text entwickelt und aus offenen Bibliotheken besetzt, eine Produktion "
                    "besser – und hält sie sich dort zurück, wo sie stören würde?",
        "why": "Der Director liest Orte, Geräusche und Stille aus dem Text und schlägt eine Intensität vor (Slam-Text und Ich-Erzählung: "
               "dezent; Märchen: atmosphärisch). Gemessen ist nur, dass die Ebenen dort liegen, wo sie sollen (Orte etwa 20–25 dB unter der "
               "Stimme, Geräusche mit Spitzen unter denen der Stimme). Ob eine Aufnahme die richtige ist und ob die Pegel stimmen, hört nur ein Mensch.",
        "baseline": "Derselbe Mix ohne Klangebene: dieselben Takes an denselben Stellen, Musik unverändert (die Vergleichsfassung, die der "
                    "Creator im Tab „Sound“ unter „Without sound design“ abspielt).",
        "novelty": "Klangregie (ADR-0016): Klangwelt pro Werk, Klanglandschaft pro Teil, Intensität als Filter über einen Plan. Aufnahmen von "
                   "Freesound über Openverse (CC0 / CC BY), automatisch gesucht, technisch geprüft und auf die Länge ihres Moments begrenzt. "
                   "Für keine Fassung wurde eine Stimme neu aufgenommen.",
        "listen_for": ["Ist die Aufnahme das, was die Szene meint (ein Festnetzklingeln, kein Handyton; ein Saal, keine Bahnhofshalle)?",
                       "Sitzen die Orte zu leise (nicht wahrnehmbar) oder zu laut (Rauschen unter der Stimme)?",
                       "Sind Einsätze und Enden sauber – oder hört man einen Schnitt, eine Schleife, ein abruptes Ende?",
                       "Verliert die Stimme an Verständlichkeit oder der Text an Rhythmus?",
                       "Wo wäre Stille besser gewesen?"],
        "promising_if": "Das Märchen gewinnt mit Klangebene, und beim Slam-Text sowie bei Castle Victoria ist „dezent“ gleich gut oder besser als ohne.",
        "decision": "Gewinnt die Klangebene dort, wo sie etwas beitragen soll, ohne in den zurückhaltenden Fällen zu verlieren → die Option "
                    "„Let the director add places and sounds“ wird für neue Werke vorausgewählt. Verliert „dezent“ → die Pegel der Orte und die "
                    "Auswahlregeln werden nach deinen Notizen korrigiert, bevor irgendetwas Standard wird. Fallen einzelne Aufnahmen durch → "
                    "Auswahl verbessern (Hörprobe vor der Übernahme, strengere Kandidatenwahl), der Plan selbst bleibt.",
        "automated": {"summary": "Pro Mix gemessen: Stimme bei -19 dB (aktiv), Orte 20-27 dB darunter je nach Intensität und Regie, Geräusche "
                                 "mit Spitzen unter -8 dBFS; jede Aufnahme technisch geprüft (kein Clipping, nicht stumm). Nichts davon sagt, "
                                 "ob eine Aufnahme zur Szene passt."},
        "publishable": True, "arms": ARMS, "takes": takes, "trials": trials,
    }


if __name__ == "__main__":
    folder = Path(sys.argv[1]).resolve()
    print(write_experiment(folder, build(folder)))
