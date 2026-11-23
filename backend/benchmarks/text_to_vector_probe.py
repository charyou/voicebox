"""H23 — speaker vectors straight from descriptions (session 23).

Idea: VoiceDesign turns a brief into a new speaker, but only by rendering audio.
If the mapping brief → speaker vector can be learned, "describe a voice" becomes
an instant vector proposal that CustomVoice/Hybrid renders with delivery control.

* ``dataset``  VoiceDesign renders many *short* takes (default 50 frames = 4 s) for
               generated briefs (2 takes per brief); stores codes, the take's
               speaker vector and three brief representations from the model
               itself. The codes double as distillation targets (H35).
* ``fit``      ridge regression brief features → vector (PCA coordinates);
               held-out briefs; compared with the same-brief take-to-take ceiling.
* ``render``   held-out briefs through the merged engine: predicted vector,
               predicted vector + brief, and text-only design.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.text_to_vector_probe dataset --briefs 240
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.text_to_vector_probe fit
"""

from __future__ import annotations

import argparse
import json
import random

from backend.benchmarks import research_lab as lab

NAME = "v23-text-to-vector-20261123"
AGES = {
    "20s": ("in {their} early twenties", ""),
    "30s": ("in {their} thirties", ""),
    "40s": ("in {their} forties", ""),
    "50s": ("in {their} mid-fifties", " Mature voice with a little roughness."),
    "68": ("in {their} late sixties", " Aged voice: thinner and slightly rough, less breath support, a slight tremor."),
    "80": ("about eighty years old", " Very old voice: thin, frail and trembling, weak breath support, slow."),
}
PITCH = {"low": "deep, low-pitched", "mid": "medium-pitched", "high": "bright, high-pitched"}
TIMBRE = ["warm", "raspy", "smooth", "husky", "clear", "breathy", "nasal", "resonant"]
PACE = {"slow": "slow, deliberate tempo", "mid": "measured tempo", "fast": "fast, lively tempo"}
MOOD = ["calm", "energetic", "serious", "cheerful", "tired", "confident", "shy", "gentle"]
TEXTS = [
    "Am Rand der alten Stadt steht ein kleines Observatorium, in dem jede Nacht jemand die Sterne zählt.",
    "Heute Morgen habe ich den Zug verpasst und musste eine halbe Stunde im Regen auf den nächsten warten.",
    "Wenn du die Tür leise öffnest, hörst du vielleicht noch, wie die Katze durch den Flur schleicht.",
    "Die Bäckerei an der Ecke verkauft seit vierzig Jahren dieselben Brötchen, und sie schmecken immer noch.",
    "Bitte denken Sie daran, Ihre Unterlagen bis Freitag einzureichen, sonst verzögert sich die Bearbeitung.",
    "Im Sommer fuhren wir jedes Jahr an denselben See, und jedes Jahr war das Wasser ein bisschen kälter.",
    "Ich bin mir nicht sicher, ob das eine gute Idee ist, aber wir können es gern einmal ausprobieren.",
    "Der alte Leuchtturm wurde vor langer Zeit stillgelegt, doch nachts brennt dort manchmal noch ein Licht.",
    "Nach dem dritten Kaffee fiel mir endlich ein, wo ich den Schlüssel am Abend zuvor hingelegt hatte.",
    "Wissenschaftler haben herausgefunden, dass Krähen sich Gesichter über viele Jahre hinweg merken können.",
    "Kannst du mir bitte kurz helfen, die Kisten in den Keller zu tragen, bevor es wieder anfängt zu regnen?",
    "Auf dem Markt roch es nach frischem Brot, nach Äpfeln und nach dem ersten kalten Wind des Herbstes.",
]


def make_brief(rng: random.Random) -> dict:
    gender = rng.choice(["m", "f"])
    age = rng.choice(list(AGES))
    pitch, pace = rng.choice(list(PITCH)), rng.choice(list(PACE))
    timbre, mood = rng.choice(TIMBRE), rng.choice(MOOD)
    noun, their = ("man", "his") if gender == "m" else ("woman", "her")
    phrase, aged = AGES[age]
    text = (f"A {noun} {phrase.format(their=their)}, native German speaker. {PITCH[pitch].capitalize()}, {timbre} voice, "
            f"{PACE[pace]}, {mood}.{aged}")
    return {"brief": text, "gender": gender, "age": age, "pitch": pitch, "pace": pace, "timbre": timbre, "mood": mood}


def brief_features(wrapper, brief: str, text: str) -> dict:
    """Three representations of a brief taken from the model itself."""
    import torch

    from backend.benchmarks.research_train import prefill

    talker = wrapper.model.talker
    ids = wrapper._tokenize_texts([wrapper._build_instruct_text(brief)])[0]
    with torch.inference_mode():
        pooled = talker.text_projection(talker.get_text_embeddings()(ids))[0].float().mean(0)
    pre = prefill(wrapper, {"text": text, "instruct": brief})
    with torch.inference_mode():
        out = talker(inputs_embeds=pre["embeds"], attention_mask=torch.ones(pre["embeds"].shape[:2], dtype=torch.long,
                                                                           device=pre["embeds"].device),
                     use_cache=False, output_hidden_states=True)
        hidden = out.hidden_states[0]
        n = ids.shape[1]
    return {"pooled": pooled.cpu(), "last": hidden[-1][0, -1].float().cpu(), "mid": hidden[14][0, :n].float().mean(0).cpu()}


def dataset(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed, frames=args.frames)
    scorer = lab.Scorer()
    wrapper = lab.load(args.teacher) if args.teacher != "hybrid" else lab.load("cv", hybrid_t=0.3)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=32)
    rng = random.Random(args.seed)
    path = run.dir / f"dataset-{args.teacher}.pt"
    items = torch.load(path) if path.exists() else []
    seen = {item["brief"] for item in items}
    half = args.batch // 2
    while len(seen) < args.briefs:
        briefs = []
        while len(briefs) < half:
            candidate = make_brief(rng)
            if candidate["brief"] not in seen and candidate["brief"] not in {b["brief"] for b in briefs}:
                briefs.append(candidate)
        rows, meta = [], []
        for brief in briefs:
            for take in range(2):
                text = rng.choice(TEXTS)
                rows.append({"text": text, "instruct": brief["brief"]})
                meta.append({**brief, "text": text, "take": take})
        result = lab.generate(wrapper, rows, seed=rng.randrange(1 << 30), cap=args.frames)
        wavs, sr = lab.decode(wrapper, result["codes"])
        for entry, wav, codes, row in zip(meta, wavs, result["codes"], rows, strict=True):
            vector = scorer.embed((wav, sr))
            entry.update({"codes": codes.to(torch.int16).cpu(), "vector": vector.half(), "gender_score": scorer.gender_score(vector),
                          "frames": int(codes.shape[0])})
            if entry["take"] == 0:
                entry["features"] = brief_features(wrapper, row["instruct"], row["text"])
            if len(items) < 16:
                run.add("H23", "dataset_sample", f"{entry['gender']}_{entry['age']}_{entry['pitch']}", wav, sr, text=entry["text"],
                        instruct=entry["brief"], take=len(items))
            items.append(entry)
        seen.update(b["brief"] for b in briefs)
        torch.save(items, path)
        run.save()
        print(f"{len(seen)}/{args.briefs} briefs · batch {len(rows)} x {result['steps']} steps in {result['wall_s']:.1f}s "
              f"({result['ms_per_step']:.0f} ms/step)", flush=True)


def _pairs(items):
    """One entry per brief: features + both take vectors."""
    by_brief: dict[str, dict] = {}
    for item in items:
        entry = by_brief.setdefault(item["brief"], {"takes": [], **{k: item[k] for k in ("brief", "gender", "age", "pitch", "pace", "timbre", "mood")}})
        entry["takes"].append(item)
        if "features" in item:
            entry["features"] = item["features"]
    return [b for b in by_brief.values() if len(b["takes"]) == 2 and "features" in b]


def _onehot(brief: dict):
    import torch

    parts = []
    for key, values in (("gender", ["m", "f"]), ("age", list(AGES)), ("pitch", list(PITCH)), ("pace", list(PACE)),
                        ("timbre", TIMBRE), ("mood", MOOD)):
        parts.append(torch.tensor([1.0 if brief[key] == v else 0.0 for v in values]))
    return torch.cat(parts)


def _ridge(x_train, y_train, x_test, lam: float):
    import torch

    mean, std = x_train.mean(0), x_train.std(0).clamp_min(1e-6)
    a, b = (x_train - mean) / std, (x_test - mean) / std
    y_mean = y_train.mean(0)
    gram = a @ a.T + lam * torch.eye(a.shape[0])  # dual form: features ≫ samples
    alpha = torch.linalg.solve(gram, y_train - y_mean)
    return b @ a.T @ alpha + y_mean


def fit(args) -> None:
    lab.setup()
    import torch

    run_dir = lab.RESULTS / args.name
    items = torch.load(run_dir / f"dataset-{args.teacher}.pt")
    briefs = _pairs(items)
    scorer = lab.Scorer("cpu")
    centre = scorer.centre
    rng = random.Random(args.seed)
    rng.shuffle(briefs)
    split = int(0.8 * len(briefs))
    train, test = briefs[:split], briefs[split:]

    def target(b):  # mean of the two takes = the brief's expected speaker
        return torch.stack([t["vector"].float() for t in b["takes"]]).mean(0) - centre

    y_train = torch.stack([target(b) for b in train])
    _u, _s, v = torch.linalg.svd(y_train - y_train.mean(0), full_matrices=False)
    basis = v[: args.components]
    coords_train = (y_train - y_train.mean(0)) @ basis.T
    cos = torch.nn.functional.cosine_similarity
    take_a = torch.stack([b["takes"][0]["vector"].float() - centre for b in test])
    take_b = torch.stack([b["takes"][1]["vector"].float() - centre for b in test])
    report = {"briefs": len(briefs), "train": len(train), "test": len(test), "frames": int(items[0]["frames"]),
              "ceiling_same_brief_take_to_take": round(float(cos(take_a, take_b).median()), 3),
              "floor_random_pairs": round(float(cos(take_a, take_b.roll(1, 0)).median()), 3),
              "floor_train_mean": round(float(cos(y_train.mean(0).expand_as(take_a), take_a).median()), 3), "features": {}}
    best = None
    feature_sets = {
        "onehot": lambda b: _onehot(b),
        "pooled": lambda b: b["features"]["pooled"],
        "last": lambda b: b["features"]["last"],
        "mid": lambda b: b["features"]["mid"],
        "last+mid": lambda b: torch.cat([b["features"]["last"], b["features"]["mid"]]),
    }
    for name, extract in feature_sets.items():
        x_train, x_test = torch.stack([extract(b) for b in train]), torch.stack([extract(b) for b in test])
        entry = {}
        for lam in (1.0, 10.0, 100.0, 1000.0):
            pred = _ridge(x_train, coords_train, x_test, lam) @ basis + y_train.mean(0)
            sim_a = cos(pred, take_a)
            sims = cos(pred[:, None, :], take_a[None, :, :], dim=-1)  # retrieval among held-out takes
            rank = (sims > sims.diag()[:, None]).sum(1)
            gender = [(scorer.gender_score(p + centre) > 0) == (b["gender"] == "f") for p, b in zip(pred, test, strict=True)]
            entry[f"lam{lam:g}"] = {"cos_pred_take": round(float(sim_a.median()), 3), "top1": round(float((rank == 0).float().mean()), 3),
                                    "top5": round(float((rank < 5).float().mean()), 3), "gender_ok": round(sum(gender) / len(gender), 3)}
            if best is None or entry[f"lam{lam:g}"]["cos_pred_take"] > best[0]:
                best = (entry[f"lam{lam:g}"]["cos_pred_take"], name, lam)
        report["features"][name] = entry
        print(name, json.dumps(entry), flush=True)
    report["best"] = {"feature": best[1], "lam": best[2], "cos_pred_take": best[0]}
    # Conditional Gaussian for variety: residual spread of takes around the prediction (train set, PCA space).
    _, name, lam = best
    extract = feature_sets[name]
    x_train = torch.stack([extract(b) for b in train])
    fitted = _ridge(x_train, coords_train, x_train, lam)
    residual = torch.stack([(t["vector"].float() - centre - y_train.mean(0)) @ basis.T - fitted[i]
                            for i, b in enumerate(train) for t in b["takes"]])
    x_test = torch.stack([extract(b) for b in test])
    pred_test = _ridge(x_train, coords_train, x_test, lam) @ basis + y_train.mean(0) + centre
    norm = float(torch.stack([t["vector"].float() for b in train for t in b["takes"]]).norm(dim=1).median())
    pred_test = pred_test * (norm / pred_test.norm(dim=1, keepdim=True))
    torch.save({"feature": name, "lam": lam, "basis": basis, "residual_std": residual.std(0), "norm": norm,
                "test": [{**{k: b[k] for k in ("brief", "gender", "age", "pitch", "pace", "timbre", "mood")}, "predicted": p,
                          "take_vectors": [t["vector"] for t in b["takes"]]} for b, p in zip(test, pred_test, strict=True)]},
               run_dir / f"predictor-{args.teacher}.pt")
    print(json.dumps({k: v for k, v in report.items() if k != "features"}), flush=True)
    (run_dir / f"fit-{args.teacher}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


def render(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    predictor = torch.load(run.dir / f"predictor-{args.teacher}.pt")
    wrapper = lab.load("cv", hybrid_t=0.3)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=32)
    gen = torch.Generator().manual_seed(args.seed)
    text = TEXTS[0] + " " + TEXTS[7]
    test = predictor["test"][: args.render]
    for start in range(0, len(test), 4):
        chunk = test[start : start + 4]
        variants = {
            "vector": [{"text": text, "vector": b["predicted"]} for b in chunk],
            "vector+brief": [{"text": text, "vector": b["predicted"], "instruct": b["brief"]} for b in chunk],
            "sampled": [{"text": text, "vector": b["predicted"] + (torch.randn(predictor["basis"].shape[0], generator=gen)
                                                                   * predictor["residual_std"]) @ predictor["basis"]} for b in chunk],
            "design": [{"text": text, "instruct": b["brief"]} for b in chunk],
        }
        for variant, rows in variants.items():
            result = lab.generate(wrapper, rows, seed=args.seed)
            wavs, sr = lab.decode(wrapper, result["codes"])
            for offset, (b, wav) in enumerate(zip(chunk, wavs, strict=True)):
                run.add("H23", variant, f"{start + offset:02d}_{b['gender']}_{b['age']}_{b['pitch']}_{b['pace']}", wav, sr, text=text,
                        instruct=b["brief"], described=b["gender"], age=b["age"], pitch=b["pitch"], pace=b["pace"],
                        ms_per_step=round(result["ms_per_step"], 1))
            run.save()
            print(f"render {variant} {start}: {result['wall_s']:.1f}s", flush=True)


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    scorer = lab.Scorer()
    predictor = torch.load(run.dir / f"predictor-{args.teacher}.pt")
    lab.evaluate_run(run, scorer, lab.Asr())
    vectors = torch.load(run.dir / "take_vectors.pt")
    summary = {}
    for variant in ("vector", "vector+brief", "sampled", "design"):
        rows = [r for r in run.records if r["variant"] == variant]
        if not rows:
            continue
        for row in rows:
            entry = predictor["test"][int(row["voice"][:2])]
            teacher = torch.stack([v.float() for v in entry["take_vectors"]]).mean(0)
            row["sim_to_teacher_takes"] = scorer.similarity(vectors[row["id"]], teacher)
            row["sim_to_predicted"] = scorer.similarity(vectors[row["id"]], entry["predicted"])

        def spearman(key, order, field, rows=rows):
            import statistics

            groups = {level: [r[field] for r in rows if r[key] == level and r.get(field) is not None] for level in order}
            return {level: round(statistics.median(vals), 2) for level, vals in groups.items() if vals}

        summary[variant] = {
            "n": len(rows), "gender_ok": f"{sum((r['gender_score'] > 0) == (r['described'] == 'f') for r in rows)}/{len(rows)}",
            "wer_median": lab.median(r["wer"] for r in rows), "wer_max": max(r["wer"] for r in rows),
            "sim_to_teacher_takes": lab.median(r["sim_to_teacher_takes"] for r in rows),
            "sim_to_predicted": lab.median(r["sim_to_predicted"] for r in rows),
            "f0_by_pitch_m": spearman("pitch", list(PITCH), "f0_median", [r for r in rows if r["described"] == "m"]),
            "f0_by_pitch_f": spearman("pitch", list(PITCH), "f0_median", [r for r in rows if r["described"] == "f"]),
            "cps_by_pace": spearman("pace", list(PACE), "chars_per_s"), "cps_by_age": spearman("age", list(AGES), "chars_per_s"),
            "ms_per_step": lab.median(r.get("ms_per_step") for r in rows),
        }
        print(variant, json.dumps(summary[variant]), flush=True)
    run.save()
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("H23 speaker vectors from descriptions (predicted vs designed)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["dataset", "fit", "render", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--teacher", default="vd", choices=["vd", "hybrid"])
    parser.add_argument("--seed", type=int, default=2311)
    parser.add_argument("--briefs", type=int, default=240)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--frames", type=int, default=50)
    parser.add_argument("--components", type=int, default=32)
    parser.add_argument("--render", type=int, default=16)
    args = parser.parse_args()
    {"dataset": dataset, "fit": fit, "render": render, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
