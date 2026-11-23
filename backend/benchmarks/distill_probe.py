"""H35 — can the 0.6B model learn voice design from the 1.7B teacher? (session 23)

There is no 0.6B VoiceDesign checkpoint and the published 0.6B CustomVoice has no
instruction control. The 12 Hz codec is shared across sizes, so codes rendered by
the 1.7B VoiceDesign teacher (``text_to_vector_probe dataset``) are direct
training targets for the 0.6B Talker: brief + text -> codes, no speaker slot.

* ``facts``   0.6B runtime facts next to 1.7B: memory, eager ms/frame (B1/B4).
* ``train``   LoRA on the 0.6B CustomVoice Talker with the teacher's short takes;
              design from held-out briefs before and after (described gender,
              pitch ordering, similarity to the teacher's takes of the same brief).

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.distill_probe facts
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.distill_probe train --steps 1500
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.distill_probe evaluate
"""

from __future__ import annotations

import argparse
import json
import random

from backend.benchmarks import research_lab as lab, research_train as rt
from backend.benchmarks.text_to_vector_probe import NAME as DATASET_RUN, PITCH, TEXTS

NAME = "d23-distill-06b-20261123"
EVAL_TEXT = TEXTS[0]


def facts(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    out = {}
    for kind in ("cv06", "cv"):
        torch.cuda.reset_peak_memory_stats()
        wrapper = lab.load(kind)
        loaded = lab.vram_mb()
        lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "speaker": "ryan"}], cap=48)
        timing = {}
        for batch in (1, 4):
            rows = [{"text": TEXTS[i % len(TEXTS)], "speaker": "ryan"} for i in range(batch)]
            results = [lab.generate(wrapper, rows, seed=args.seed + repeat) for repeat in range(3)]
            timing[f"b{batch}_ms_per_step"] = lab.median(r["ms_per_step"] for r in results)
            if batch == 1:
                wavs, sr = lab.decode(wrapper, results[0]["codes"])
                run.add("H35", f"{kind}_ryan", "ryan", wavs[0], sr, text=rows[0]["text"])
        out[kind] = {"loaded_mb": loaded["allocated_mb"], "peak_mb": lab.vram_mb()["peak_mb"], **timing,
                     "talker_hidden": wrapper.model.talker.config.hidden_size, "talker_layers": len(wrapper.model.talker.model.layers),
                     "parameters_m": round(sum(p.numel() for p in wrapper.model.parameters()) / 1e6, 1)}
        print(kind, json.dumps(out[kind]), flush=True)
        del wrapper
        lab.free()
    run.save()
    (run.dir / "facts.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def _split(items, seed: int, held_out: int):
    briefs = sorted({item["brief"] for item in items})
    random.Random(seed).shuffle(briefs)
    test = set(briefs[:held_out])
    return [i for i in items if i["brief"] not in test], [i for i in items if i["brief"] in test]


def train(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    items = torch.load(lab.RESULTS / DATASET_RUN / "dataset-vd.pt")
    train_items, test_items = _split(items, args.seed, args.held_out)
    test_briefs = {}
    for item in test_items:
        test_briefs.setdefault(item["brief"], {**{k: item[k] for k in ("brief", "gender", "age", "pitch", "pace")}, "teacher": []})
        test_briefs[item["brief"]]["teacher"].append(item["vector"])
    torch.save(test_briefs, run.dir / "test_briefs.pt")
    wrapper = lab.load("cv06")
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "speaker": "ryan"}], cap=32)

    def design(variant: str) -> None:
        briefs = list(test_briefs.values())
        for start in range(0, len(briefs), 8):
            chunk = briefs[start : start + 8]
            result = lab.generate(wrapper, [{"text": EVAL_TEXT, "instruct": b["brief"]} for b in chunk], seed=args.seed, cap=args.eval_frames)
            wavs, sr = lab.decode(wrapper, result["codes"])
            for offset, (b, wav) in enumerate(zip(chunk, wavs, strict=True)):
                run.add("H35", variant, f"{start + offset:02d}_{b['gender']}_{b['age']}_{b['pitch']}", wav, sr, text=EVAL_TEXT,
                        instruct=b["brief"], described=b["gender"], pitch=b["pitch"], pace=b["pace"], brief=b["brief"])
        run.save()
        print(f"design {variant}: {len(briefs)} held-out briefs", flush=True)

    def held_out_loss() -> float:
        with torch.inference_mode():
            values = [float(rt.teacher_force(wrapper, {"text": i["text"], "instruct": i["brief"]}, i["codes"].long(), eos=False)["loss"])
                      for i in test_items[:48]]
        return round(sum(values) / len(values), 4)

    sfx = f"-{args.suffix}" if args.suffix else ""
    if not sfx:
        design("student_before")
    before = held_out_loss()
    adapter = rt.LoRA(wrapper, rank=args.rank, alpha=2 * args.rank)
    print(f"LoRA parameters: {adapter.count() / 1e6:.1f} M on {len(adapter.layers)} layers; train takes {len(train_items)}", flush=True)
    history = rt.train(adapter.parameters(), train_items,
                       lambda i: rt.teacher_force(wrapper, {"text": i["text"], "instruct": i["brief"]}, i["codes"].long(), eos=False)["loss"],
                       steps=args.steps, lr=args.lr, accumulate=4, log_every=50, seed=args.seed)
    after = held_out_loss()
    design(f"student_after{sfx}")
    # the built-in speakers must survive the adapter (no instruction, speaker row)
    result = lab.generate(wrapper, [{"text": EVAL_TEXT, "speaker": "ryan"}], seed=args.seed)
    wavs, sr = lab.decode(wrapper, result["codes"])
    run.add("H35", f"student_after{sfx}_preset", "ryan", wavs[0], sr, text=EVAL_TEXT)
    run.save()
    report = {"teacher": "Qwen3-TTS-12Hz-1.7B-VoiceDesign", "student": "Qwen3-TTS-12Hz-0.6B-CustomVoice + LoRA", "rank": args.rank,
              "parameters_m": round(adapter.count() / 1e6, 2), "train_takes": len(train_items), "held_out_briefs": len(test_briefs),
              "steps": args.steps, "lr": args.lr, "held_out_loss_before": before, "held_out_loss_after": after, "history": history}
    print(json.dumps({k: v for k, v in report.items() if k != "history"}), flush=True)
    torch.save({**adapter.state(), **report}, run.dir / f"lora-design-06b{sfx}.pt")
    (run.dir / f"train{sfx}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    scorer = lab.Scorer()
    lab.evaluate_run(run, scorer, lab.Asr())
    vectors = torch.load(run.dir / "take_vectors.pt")
    path = run.dir / "test_briefs.pt"
    test_briefs = torch.load(path) if path.exists() else {}
    summary = {}
    for variant in ("student_before", "student_after", "student_after-fixed"):
        rows = [r for r in run.records if r["variant"] == variant]
        if not rows:
            continue
        own, other = [], []
        for row in rows:
            teacher = torch.stack([v.float() for v in test_briefs[row["brief"]]["teacher"]]).mean(0)
            own.append(scorer.similarity(vectors[row["id"]], teacher))
            others = [torch.stack([v.float() for v in b["teacher"]]).mean(0) for key, b in test_briefs.items() if key != row["brief"]]
            other.append(lab.median(scorer.similarity(vectors[row["id"]], v) for v in others))
            row["sim_teacher_same_brief"], row["sim_teacher_other_briefs"] = own[-1], other[-1]
        f0 = {g: {p: lab.median(r.get("f0_median") for r in rows if r["described"] == g and r["pitch"] == p) for p in PITCH} for g in "mf"}
        summary[variant] = {
            "n": len(rows), "gender_ok": f"{sum((r['gender_score'] > 0) == (r['described'] == 'f') for r in rows)}/{len(rows)}",
            "wer_median": lab.median(r["wer"] for r in rows), "sim_teacher_same_brief": lab.median(own),
            "sim_teacher_other_briefs": lab.median(other), "f0_by_gender_and_pitch": f0,
            "cps_by_pace": {p: lab.median(r.get("chars_per_s") for r in rows if r["pace"] == p) for p in ("slow", "mid", "fast")},
            "duration": lab.median(r["duration_s"] for r in rows),
        }
        print(variant, json.dumps(summary[variant]), flush=True)
    run.save()
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("H35 voice design distilled into the 0.6B model (before / after)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["facts", "train", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2311)
    parser.add_argument("--steps", type=int, default=1500)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--rank", type=int, default=32)
    parser.add_argument("--held-out", type=int, default=32)
    parser.add_argument("--eval-frames", type=int, default=110)
    parser.add_argument("--suffix", default="", help="tag for re-runs (variant names and artefact files)")
    args = parser.parse_args()
    {"facts": facts, "train": train, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
