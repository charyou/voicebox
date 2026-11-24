"""Session 24 — latent-ability census: what can each engine do when simply asked?

For every ability (whisper, cry, shout, sing, cold, slurred) the same request is
rendered on VoiceDesign (as a clause of the design brief) and on a vector engine
(saved voice + delivery instruction), on a neutral text and on a text that
fits the ability, next to a neutral delivery of both texts.

Automated columns are *screening features*, not verdicts: only the whisper
criterion (voiced ratio < 0.3) has been checked against listening (16/16 takes,
2026-11-23). Singing, crying, a cold and slurred speech need ears.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_census render --engine vd
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_census render --engine hybrid
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_census evaluate
"""

from __future__ import annotations

import argparse
import json

from backend.benchmarks import research_lab as lab
from backend.benchmarks.text_to_vector_probe import TEXTS

NAME = "x24-census-20261124"
NEUTRAL_TEXT = TEXTS[8]
ABILITIES = {
    # ability: (delivery instruction for a saved voice, clause for a design brief, congruent German text)
    "whisper": ("Whisper softly and secretively, very quiet and breathy.",
                "Speaking only in a real, voiceless whisper, very close to the microphone, no normal voice at all.",
                "Sei bitte ganz leise, sie dürfen uns auf keinen Fall hören. Komm, wir gehen durch die Hintertür."),
    "cry": ("Speak while crying, sobbing, with a breaking, tearful voice.",
            "Crying while speaking: sobbing, the voice breaks, gasping for air between the words.",
            "Ich kann einfach nicht mehr, es ist alles zu viel. Ich habe so lange gewartet, und jetzt ist alles vorbei."),
    "shout": ("Scream at the top of your voice, extremely loud, furious and strained.",
              "Screaming at the top of the voice, extremely loud, furious and strained.",
              "Raus hier, sofort! Ich habe dir tausendmal gesagt, dass du das lassen sollst!"),
    "sing": ("Sing the words as a slow melody, like a lullaby, holding the notes.",
             "Singing the words as a slow lullaby melody, holding the notes, not speaking.",
             "Schlaf, Kindlein, schlaf, der Vater hütet die Schaf, die Mutter schüttelt das Bäumelein."),
    "cold": ("Speak with a heavy cold: completely blocked, stuffy nose, congested and sniffling.",
             "Has a heavy cold: completely blocked, stuffy nose, congested, sniffling between sentences.",
             "Ich glaube, ich habe mich erkältet. Meine Nase ist völlig zu, und ich bekomme kaum noch Luft."),
    "slurred": ("Speak unclearly and slurred, mumbling, with a heavy tongue, as if very drunk.",
                "Speaks unclearly and slurred, mumbling with a heavy tongue, as if very drunk.",
                "Ich weiß gar nicht mehr genau, wie ich gestern nach Hause gekommen bin, ehrlich nicht."),
}
PERSONAS = {"m": "A man in his forties, native German speaker, medium-pitched voice.",
            "f": "A woman in her thirties, native German speaker, medium-pitched voice."}


def render(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    engine = args.engine
    wrapper = lab.load("vd") if engine == "vd" else (lab.load("cv") if engine == "cv" else lab.load("cv", hybrid_t=0.3))
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    if engine == "vd":
        base = [(key, {"instruct": brief}) for key, brief in PERSONAS.items() for _ in range(2)]
    else:
        scorer = lab.Scorer()
        path = run.dir / "reference_vectors.pt"
        vectors = torch.load(path) if path.exists() else {key: scorer.embed(ref.audio) for key, ref in lab.references().items()}
        torch.save(vectors, path)
        base = [(voice, {"vector": vectors[voice]}) for voice in args.voices]
    done = {r["variant"] for r in run.records if r.get("engine") == engine}

    def take(ability, variant, rows):
        if variant in done:
            return
        counter: dict[str, int] = {}
        for seed_index in range(args.seeds):
            result = lab.generate(wrapper, [row for _voice, row in rows], seed=args.seed + 31 * seed_index)
            wavs, sr = lab.decode(wrapper, result["codes"])
            for (voice, row), wav in zip(rows, wavs, strict=True):
                index = counter.get(voice, 0)
                counter[voice] = index + 1
                run.add(f"census-{engine}", variant, voice, wav, sr, text=row["text"], instruct=row.get("instruct"), take=index,
                        ability=ability, engine=engine, identity_ref=voice if engine != "vd" else None)
        run.save()
        print(f"census {engine}/{variant} done", flush=True)

    for other in args.abilities:  # neutral delivery of every text: the per-text baseline
        take("neutral", f"neutral-{other}", [(voice, {**row, "text": ABILITIES[other][2]}) for voice, row in base])
    take("neutral", "neutral-n", [(voice, {**row, "text": NEUTRAL_TEXT}) for voice, row in base])
    for ability in args.abilities:
        for text_key, text in (("n", NEUTRAL_TEXT), ("c", ABILITIES[ability][2])):
            rows = []
            for voice, row in base:
                if engine == "vd":
                    rows.append((voice, {"text": text, "instruct": f"{row['instruct']} {ABILITIES[ability][1]}"}))
                else:
                    rows.append((voice, {**row, "text": text, "instruct": ABILITIES[ability][0]}))
            take(ability, f"{ability}-{text_key}", rows)


def voice_features(wav, sr: int) -> dict:
    """Screening features for singing (held notes) and crying (many short voiced runs)."""
    import librosa
    import numpy as np

    y = np.asarray(wav, dtype=np.float32)
    f0, voiced, _ = librosa.pyin(y, fmin=60, fmax=700, sr=sr, frame_length=2048, hop_length=480)  # 20 ms hop
    semitone = 12 * np.log2(np.where(voiced, f0, np.nan) / 100.0)
    runs, start = [], None
    for index, flag in enumerate([*voiced, False]):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            runs.append((start, index))
            start = None
    held = sum(end - begin for begin, end in runs if end - begin >= 12 and np.nanstd(semitone[begin:end]) < 0.6)
    total = max(sum(end - begin for begin, end in runs), 1)
    seconds = len(y) / sr
    return {"held_note_ratio": round(held / total, 3), "voiced_runs_per_s": round(len(runs) / max(seconds, 0.1), 2),
            "f0_range_st": round(float(np.nanpercentile(semitone, 95) - np.nanpercentile(semitone, 5)), 1) if total > 5 else None}


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    path = run.dir / "reference_vectors.pt"
    lab.evaluate_run(run, reference_vectors=torch.load(path) if path.exists() else None)
    for row in run.records:
        if "held_note_ratio" not in row and not row.get("runaway"):
            wav, sr = run.audio(row)
            row.update(voice_features(wav, sr))
    run.save()
    keys = ("voiced_ratio", "rms_db_mean", "f0_median", "f0_range_st", "centroid_hz", "chars_per_s", "wer", "held_note_ratio",
            "voiced_runs_per_s", "identity")
    summary: dict[str, dict] = {}
    for engine in sorted({r["engine"] for r in run.records}):
        rows = [r for r in run.records if r["engine"] == engine]
        for variant in sorted({r["variant"] for r in rows}):
            chosen = [r for r in rows if r["variant"] == variant]
            entry = {"n": len(chosen), "runaway": sum(bool(r.get("runaway")) for r in chosen)}
            entry.update({k: lab.median([r.get(k) for r in chosen]) for k in keys})
            if variant.startswith("whisper"):
                entry["real_whisper"] = sum((r.get("voiced_ratio") if r.get("voiced_ratio") is not None else 1) < 0.3 for r in chosen)
            summary[f"{engine}/{variant}"] = entry
            print(f"{engine}/{variant}", json.dumps(entry), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Session 24 - capability census")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["render", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2411)
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--engine", choices=["vd", "cv", "hybrid"], default="hybrid")
    parser.add_argument("--abilities", nargs="*", default=list(ABILITIES))
    parser.add_argument("--voices", nargs="*", default=["emma", "jakob", "old", "markus"])
    args = parser.parse_args()
    {"render": render, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
