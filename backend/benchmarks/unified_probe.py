"""H25 — can one merged engine cover every Qwen workflow? (session 23)

Renders the same workflow matrix with each engine under identical texts and
seeds, then scores it in-process:

* ``design``    text-only voice design            (VoiceDesign vs Hybrid)
* ``direct``    speaker vector + delivery          (CustomVoice vs Hybrid)
* ``icl``       reference-faithful ICL cloning     (Base vs CustomVoice vs Hybrid vs tri-merge), ± direction
* ``anchored``  vector + "same voice, but…" brief  (VoiceDesign vs Hybrid)
* ``preset``    built-in speakers                  (CustomVoice vs Hybrid)

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.unified_probe render --engine hybrid
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.unified_probe evaluate

Engines: ``vd``, ``cv``, ``base``, ``hybrid`` (= served engine, CV→VD t 0.3),
``tri`` (Base + 0.4·ΔCV + 0.3·ΔVD), or ``mix:<vd>:<base>`` for other recipes.
Standalone harness, eager CodePredictor; timings are per-batch observations.
"""

from __future__ import annotations

import argparse
import json

from backend.benchmarks import research_lab as lab

T_NARRATION = (
    "Am Rand der alten Stadt steht ein kleines Observatorium. Jede Nacht notiert dort jemand geduldig, welche "
    "Sterne heller werden und welche langsam verschwinden."
)
T_DIALOG = (
    "Ich habe dir doch gesagt, dass wir heute pünktlich losfahren müssen. Jetzt stehen wir wieder im Stau und "
    "verpassen den ganzen Anfang."
)
BRIEFS = {
    "f_young": "A cheerful young woman in her twenties, bright and fast, native German speaker.",
    "m_40": "A German man in his forties with a warm, deep baritone voice. Calm, confident, measured pace, clear "
            "articulation, native German speaker.",
    "m_68": "A man in his late sixties, about 68 years old, native German speaker. Aged voice: thinner and slightly rough, "
            "gravelly timbre, less breath support, slower tempo, a slight tremor, lower energy.",
    "f_60": "A woman around sixty, native German speaker. Mature, slightly husky alto voice, slow thoughtful tempo, gentle "
            "and warm.",
    "m_raspy": "A young man in his early twenties, native German speaker, with a raspy, energetic tenor voice; he speaks "
               "fast and enthusiastically.",
    "f_whisper": "A young woman whispering softly and secretively, very quiet and breathy, native German speaker.",
}
BRIEF_GENDER = {"f_young": "f", "m_40": "m", "m_68": "m", "f_60": "f", "m_raspy": "m", "f_whisper": "f"}
DIRECTIONS = {
    "neutral": None,
    "joy": "Speak with growing excitement and joy, energetic, bright and fast.",
    "sad": "Speak in a sad, quiet voice, slow and close to tears.",
    "whisper": "Whisper softly and secretively, very quiet and breathy.",
    "angry": "Speak angrily and loudly, sharp, tense and forceful.",
}
ANCHORED = {
    "same": "The same voice, native German speaker, calm narration.",
    "older": "The same voice, but much older: about 80 years old, thinner, slower, slightly trembling, native German speaker.",
}
PHASES = {"vd": ["design", "anchored"], "cv": ["direct", "icl", "preset"], "base": ["icl"],
          "hybrid": ["design", "direct", "icl", "anchored", "preset"], "tri": ["design", "direct", "icl"]}


def load_engine(name: str):
    if name == "hybrid":
        return lab.load("cv", hybrid_t=0.3)
    if name == "tri":
        return lab.load("cv", recipe={"vd": 0.3, "base": 0.3})
    if name.startswith("mix:"):
        _, vd, base = name.split(":")
        return lab.load("cv", recipe={k: float(v) for k, v in (("vd", vd), ("base", base)) if float(v)})
    return lab.load(name)


def render(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    scorer = lab.Scorer()
    refs = lab.references()
    vectors = {key: scorer.embed(ref.audio) for key, ref in refs.items()}
    torch.save(vectors, run.dir / "reference_vectors.pt")
    torch.cuda.reset_peak_memory_stats()
    engine = args.engine
    wrapper = load_engine(engine)
    loaded = lab.vram_mb()
    phases = args.phases or PHASES.get(engine, PHASES["hybrid"])
    tag = engine.replace(":", "_")
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)  # warm-up
    timing: list[dict] = []

    def batch(experiment, rows, labels, cap=None, non_streaming=True):
        result = lab.generate(wrapper, rows, seed=args.seed, cap=cap, non_streaming=non_streaming)
        wavs, sr = lab.decode(wrapper, result["codes"], [row.get("ref_code") for row in rows])
        for row, wav, (variant, voice, take, extra), frames in zip(rows, wavs, labels, result["frames"], strict=True):
            run.add(experiment, f"{tag}_{variant}", voice, wav, sr, text=row["text"], instruct=row.get("instruct"), take=take,
                    engine=engine, frames=frames, batch=len(rows), batch_wall_s=round(result["wall_s"], 2),
                    ms_per_step=round(result["ms_per_step"], 1), **extra)
        timing.append({"experiment": experiment, "batch": len(rows), "steps": result["steps"], "wall_s": round(result["wall_s"], 2),
                       "ms_per_step": round(result["ms_per_step"], 1), "ms_per_frame": round(result["ms_per_frame"], 1)})
        run.save()
        print(f"{engine}/{experiment}: {len(rows)} rows, {result['steps']} steps, {result['wall_s']:.1f}s "
              f"({result['ms_per_frame']:.0f} ms/frame aggregate)", flush=True)

    if "design" in phases:
        keys = list(BRIEFS)
        for i in range(0, len(keys), 2):
            pair = keys[i : i + 2]
            rows = [{"text": T_NARRATION, "instruct": BRIEFS[k]} for k in pair for _ in range(2)]
            labels = [("design", k, take, {"described": BRIEF_GENDER[k]}) for k in pair for take in range(2)]
            batch("design", rows, labels)
    if "direct" in phases:
        for key, instruct in DIRECTIONS.items():
            rows = [{"text": T_DIALOG, "instruct": instruct, "vector": vectors[v]} for v in vectors]
            batch("direct", rows, [(key, v, 0, {"identity_ref": v, "direction": key}) for v in vectors])
    if "icl" in phases:
        codes = {key: lab.encode_reference(wrapper, ref.audio) for key, ref in refs.items()}
        for key, instruct in (("neutral", None), ("joy", DIRECTIONS["joy"]), ("whisper", DIRECTIONS["whisper"])):
            rows = [{"text": T_NARRATION, "instruct": instruct, "vector": vectors[v], "ref_code": codes[v],
                     "ref_text": refs[v].transcript} for v in vectors]
            batch("icl", rows, [(key, v, 0, {"identity_ref": v, "direction": key}) for v in vectors],
                  cap=lab_cap(T_NARRATION), non_streaming=False)
    if "anchored" in phases:
        rows = [{"text": T_NARRATION, "instruct": ANCHORED[a], "vector": vectors[v]} for v in ("emma", "jakob") for a in ANCHORED]
        batch("anchored", rows, [(a, v, 0, {"identity_ref": v}) for v in ("emma", "jakob") for a in ANCHORED])
    if "preset" in phases:
        rows = [{"text": T_DIALOG, "instruct": DIRECTIONS[d], "speaker": s} for s in ("ryan", "serena") for d in ("neutral", "joy")]
        batch("preset", rows, [(d, s, 0, {"direction": d}) for s in ("ryan", "serena") for d in ("neutral", "joy")])
    engines_path = run.dir / "engines.json"
    engines = json.loads(engines_path.read_text(encoding="utf-8")) if engines_path.exists() else {}
    engines[engine] = {"loaded": loaded, "after": lab.vram_mb(), "timing": timing}
    engines_path.write_text(json.dumps(engines, indent=1), encoding="utf-8")
    print(f"{engine}: VRAM after load {loaded['allocated_mb']} MB, peak {lab.vram_mb()['peak_mb']} MB", flush=True)


def lab_cap(text: str) -> int:
    from backend.backends.pytorch_backend import qwen_frame_budget

    return qwen_frame_budget([text])


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    scorer = lab.Scorer()
    lab.evaluate_run(run, scorer, lab.Asr(), torch.load(run.dir / "reference_vectors.pt"))
    groups: dict[str, list[dict]] = {}
    for row in run.records:
        groups.setdefault(f"{row['experiment']}|{row['variant']}", []).append(row)
    summary = {}
    for key, rows in sorted(groups.items()):
        described = [r for r in rows if r.get("described")]
        summary[key] = {
            "n": len(rows), "wer_median": lab.median(r["wer"] for r in rows), "wer_max": max(r["wer"] for r in rows),
            "identity": lab.median(r.get("identity") for r in rows),
            "rank1": f"{sum(bool(r.get('rank1')) for r in rows)}/{sum('rank1' in r for r in rows)}",
            "gender_ok": (f"{sum((r['gender_score'] > 0) == (r['described'] == 'f') for r in described)}/{len(described)}"
                          if described else None),
            "f0": lab.median(r.get("f0_median") for r in rows), "f0_iqr": lab.median(r.get("f0_iqr") for r in rows),
            "rms_db": lab.median(r.get("rms_db_mean") for r in rows), "voiced": lab.median(r.get("voiced_ratio") for r in rows),
            "dur": lab.median(r["duration_s"] for r in rows), "ms_per_step": lab.median(r.get("ms_per_step") for r in rows),
        }
        print(key, summary[key], flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("H25 unified engine: VoiceDesign / CustomVoice / Base vs Hybrid")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["render", "evaluate"])
    parser.add_argument("--engine", default="hybrid")
    parser.add_argument("--phases", nargs="*")
    parser.add_argument("--name", default="u23-unified-20261123")
    parser.add_argument("--seed", type=int, default=2311)
    args = parser.parse_args()
    {"render": render, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
