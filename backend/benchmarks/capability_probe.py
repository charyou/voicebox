"""Session 24 — which described attributes does the model realise, and can they be steered?

Uses the 960 labelled VoiceDesign takes of session 23 (``v23-…/dataset-vd.pt``:
gender x age x pitch x timbre x pace x mood, random factorial design, 12 texts)
as a *labelled activation dataset* — no new teacher rendering needed.

* ``acts``     teacher-force every take through the merged engine as a plain
               vector row (its own speaker vector, **no description in context**)
               and store the mean Talker activation per layer over the frames.
* ``decode``   grouped cross-validation: is an attribute class decodable from
               the speaker vector / from the activations of a layer? An attribute
               that is not decodable from the model's own activations was not
               realised by VoiceDesign in a way this engine represents.
* ``steer``    class-mean activation differences as steering directions on
               saved voices (vector rows, no instruction), in "whisper units":
               the norm of the session-23 whisper direction at the same layer.
* ``evaluate`` WER, prosody, identity, plus a *self-check*: the rendered codes are
               teacher-forced again without steering and classified by the
               activation classifier (did the output land in the class region?).

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_probe acts
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_probe decode
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_probe steer --targets age=80 timbre=nasal
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_probe agecheck   # score vs owner judgements
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_probe age        # dosed age move
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.capability_probe evaluate
"""

from __future__ import annotations

import argparse
import json

from backend.benchmarks import research_lab as lab, research_train as rt
from backend.benchmarks.text_to_vector_probe import TEXTS

NAME = "x24-capabilities-20261124"
DATASET = lab.RESULTS / "v23-text-to-vector-20261123" / "dataset-vd.pt"
WHISPER_DIRECTION = lab.RESULTS / "x23-expressive-20261123" / "steer-whisper-self-window.pt"
ATTRIBUTES = ("gender", "age", "pitch", "timbre", "pace", "mood")
WINDOW = (4, 49)
LAYERS = (4, 8, 12, 16, 20, 24)
TEST_TEXTS = TEXTS[8:10]


def _dataset():
    import torch

    return torch.load(DATASET)


def acts(args) -> None:
    """Layer-mean activations of every labelled take, teacher-forced as a vector row."""
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    items = _dataset()
    means, nll = [], []
    with torch.inference_mode():
        for index, item in enumerate(items):
            row = {"text": item["text"], "vector": item["vector"].float()}
            out = rt.teacher_force(wrapper, row, item["codes"].long(), hidden_layers=True, sub=False, eos=False, window=WINDOW)
            means.append(out["layer_means"].half().cpu())
            nll.append(float(out["loss0"]))
            if index % 120 == 0:
                print(f"acts {index}/{len(items)} nll {nll[-1]:.2f}", flush=True)
    torch.save({"means": torch.stack(means), "nll": nll, "window": WINDOW, "engine": "hybrid t=0.3", "row": "vector, no instruct"},
               run.dir / "acts-vd-dataset.pt")
    print(f"saved {len(means)} x {tuple(means[0].shape)}; mean nll {sum(nll) / len(nll):.3f}", flush=True)


def _features():
    import numpy as np
    import torch

    items = _dataset()
    stored = torch.load(lab.RESULTS / NAME / "acts-vd-dataset.pt")
    labels = {a: np.array([i[a] for i in items]) for a in ATTRIBUTES}
    groups = np.array([hash(i["brief"]) % 10**9 for i in items])
    spaces = {"vector": torch.stack([i["vector"].float() for i in items]).numpy()}
    for layer in LAYERS:
        spaces[f"L{layer}"] = stored["means"][:, layer].float().numpy()
    return items, labels, groups, spaces, stored


def _reduce(x, k: int = 64):
    import numpy as np

    centred = x - x.mean(0)
    _u, _s, vt = np.linalg.svd(centred, full_matrices=False)
    z = centred @ vt[:k].T
    return (z - z.mean(0)) / (z.std(0) + 1e-6), vt[:k], x.mean(0), z.mean(0), z.std(0) + 1e-6


def decode(args) -> None:
    """One-vs-rest AUC per attribute class, per representation (5-fold, grouped by brief)."""
    import warnings

    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupKFold

    warnings.filterwarnings("ignore")
    _items, labels, groups, spaces, _stored = _features()
    table: dict[str, dict[str, dict[str, float]]] = {}
    for space, x in spaces.items():
        z = _reduce(x)[0]
        for attribute in ATTRIBUTES:
            y = labels[attribute]
            classes = sorted(set(y))
            proba = np.zeros((len(y), len(classes)))
            for train, test in GroupKFold(5).split(z, y, groups):
                model = LogisticRegression(C=0.3, max_iter=3000).fit(z[train], y[train])
                proba[test] = model.predict_proba(z[test])
            for j, cls in enumerate(classes):
                auc = 1.0 if len(classes) == 2 and j else roc_auc_score(y == cls, proba[:, j])
                table.setdefault(attribute, {}).setdefault(str(cls), {})[space] = round(float(auc), 3)
    out = lab.RESULTS / NAME / "decode.json"
    out.write_text(json.dumps(table, indent=1), encoding="utf-8")
    header = ["attribute", "class", *spaces]
    print(" | ".join(header))
    for attribute, classes in table.items():
        for cls, row in classes.items():
            print(" | ".join([attribute, cls, *[f"{row[s]:.2f}" for s in spaces]]))


def _direction(stored, labels, attribute: str, cls: str, layer: int, gender: str | None = None):
    """Class mean minus the mean of the other classes at one layer (optionally within one gender)."""
    import numpy as np
    import torch

    mask = labels[attribute] == cls
    rest = ~mask
    if attribute == "age" and cls == "80":  # contrast against clearly younger voices, not against "68"
        rest = np.isin(labels["age"], ["20s", "30s", "40s"])
    if gender:
        mask &= labels["gender"] == gender
        rest &= labels["gender"] == gender
    means = stored["means"][:, layer].float()
    return means[torch.from_numpy(mask)].mean(0) - means[torch.from_numpy(rest)].mean(0), int(mask.sum()), int(rest.sum())


def steer(args) -> None:
    """Steer saved voices toward an attribute class; weights in units of the whisper direction's norm."""
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    scorer = lab.Scorer()
    path = run.dir / "reference_vectors.pt"
    if path.exists():
        vectors = torch.load(path)
    else:
        vectors = {key: scorer.embed(ref.audio) for key, ref in lab.references().items()}
        torch.save(vectors, path)
    _items, labels, _groups, _spaces, stored = _features()
    whisper_norm = torch.load(WHISPER_DIRECTION)["directions"].norm(dim=1)
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    voices = args.voices
    genders = {"emma": "f", "jakob": "m", "old": "m", "markus": "m"}
    rows = [{"text": text, "vector": vectors[voice]} for voice in voices for text in TEST_TEXTS]
    tags = [(voice, index) for voice in voices for index in range(len(TEST_TEXTS))]

    def render(variant, context=None, instruct=None, **extra):
        import contextlib

        batch = [{**row, "instruct": instruct} for row in rows]
        with context if context is not None else contextlib.nullcontext():
            result = lab.generate(wrapper, batch, seed=args.seed)
        wavs, sr = lab.decode(wrapper, result["codes"])
        for row, wav, codes, (voice, take) in zip(batch, wavs, result["codes"], tags, strict=True):
            record = run.add("steer", variant, voice, wav, sr, text=row["text"], instruct=instruct, take=take, identity_ref=voice, **extra)
            torch.save(codes.to(torch.int16).cpu(), run.dir / "wav" / f"{record['id']}.codes.pt")
        run.save()
        print(f"steer/{variant}: {result['wall_s']:.1f}s frames {result['frames']}", flush=True)

    if not any(r["variant"] == "none" for r in run.records):
        render("none")
    for target in args.targets:
        attribute, cls = target.split("=")
        for layer in args.layers:
            direction, n_pos, n_neg = _direction(stored, labels, attribute, cls, layer)
            # keep only the part inside the 64 leading components of this layer's activations: the class-mean
            # difference of ~150 vs ~500 heterogeneous takes is mostly sampling noise in the other 1,984 directions
            basis = torch.from_numpy(_reduce(_spaces[f"L{layer}"])[1]).float()
            direction = (direction @ basis.T) @ basis
            unit = direction / direction.norm() * float(whisper_norm[layer])
            print(f"{target} L{layer}: raw norm {float(direction.norm()):.2f} (whisper {float(whisper_norm[layer]):.1f}), "
                  f"n {n_pos} vs {n_neg}", flush=True)
            for alpha in args.alphas:
                render(f"{attribute}-{cls}_L{layer}_a{alpha}", target=target, layer=layer, alpha=alpha,
                       context=rt.steering(wrapper, {layer: unit.to("cuda")}, alpha=alpha, decay=args.decay))
    del genders


def evaluate(args) -> None:
    """Standard metrics plus the activation self-check for steered takes."""
    lab.setup()
    import numpy as np
    import torch
    from sklearn.linear_model import LogisticRegression

    run = lab.Run(args.name)
    vectors = torch.load(run.dir / "reference_vectors.pt")
    lab.evaluate_run(run, reference_vectors=vectors)
    old_age = OldAge()
    take_vectors = torch.load(run.dir / "take_vectors.pt")
    for row in run.records:
        row["p_old"] = old_age.probability(take_vectors[row["id"]])
    _items, labels, _groups, spaces, _stored = _features()
    layer = args.check_layer
    z, basis, mean, zmean, zstd = _reduce(spaces[f"L{layer}"])
    models = {a: LogisticRegression(C=0.3, max_iter=3000).fit(z, labels[a]) for a in ATTRIBUTES}
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    with torch.inference_mode():
        for row in run.records:
            codes_path = run.dir / "wav" / f"{row['id']}.codes.pt"
            if "self" in row or not codes_path.exists() or row.get("runaway"):
                continue
            codes = torch.load(codes_path).long()
            out = rt.teacher_force(wrapper, {"text": row["text"], "vector": vectors[row["voice"]]}, codes, hidden_layers=True,
                                   sub=False, eos=False, window=(4, min(int(codes.shape[0]), 120)))
            feature = ((out["layer_means"][layer].float().cpu().numpy() - mean) @ basis.T - zmean) / zstd
            row["self"] = {a: {str(c): round(float(p), 3) for c, p in zip(m.classes_, m.predict_proba(feature[None])[0], strict=True)}
                           for a, m in models.items()}
    run.save()
    summary = {}
    for variant in sorted({r["variant"] for r in run.records}):
        rows = [r for r in run.records if r["variant"] == variant]
        entry = {"n": len(rows), "runaway": sum(bool(r.get("runaway")) for r in rows),
                 "wer": lab.median([r.get("wer") for r in rows]), "identity": lab.median([r.get("identity") for r in rows]),
                 "f0": lab.median([r.get("f0_median") for r in rows]), "rms_db": lab.median([r.get("rms_db_mean") for r in rows]),
                 "voiced": lab.median([r.get("voiced_ratio") for r in rows]), "cps": lab.median([r.get("chars_per_s") for r in rows]),
                 "flatness": lab.median([r.get("flatness") for r in rows]), "centroid": lab.median([r.get("centroid_hz") for r in rows]),
                 "p_old": lab.median([r.get("p_old") for r in rows]), "p_old_by_voice": {
                     voice: round(float(np.mean([r["p_old"] for r in rows if r["voice"] == voice])), 2) for voice in sorted({r["voice"] for r in rows})},
                 "identity_by_voice": {voice: lab.median([r.get("identity") for r in rows if r["voice"] == voice])
                                       for voice in sorted({r["voice"] for r in rows})}}
        target = rows[0].get("target")
        for attribute, cls in ([target.split("=")] if target else [("age", "80"), ("timbre", "nasal")]):
            values = [r["self"][attribute][cls] for r in rows if "self" in r]
            entry[f"self_{attribute}_{cls}"] = round(float(np.mean(values)), 3) if values else None
        summary[variant] = entry
        print(variant, json.dumps(entry), flush=True)
    (run.dir / "summary-steer.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Session 24 - attribute steering on saved voices")


# ── an "apparent old age" score checked against listening, and a dosed age move ──────────

OWNER_AGE_CASES = [
    # (label, run, take, baseline take, owner judgement 2026-11-24, heard as older?)
    ("Emma axis +1", "hypD-20261115", "H7-age_axis_0_1_2-55837816-1", "H7-age_axis_0_1_2-55837816-0", "fit 5", True),
    ("Emma axis +2", "hypD-20261115", "H7-age_axis_0_1_2-55837816-2", "H7-age_axis_0_1_2-55837816-0", "fit 3: much older, feels only slower", True),
    ("Jakob axis +1", "hypD-20261115", "H7-age_axis_0_1_2-658fcad1-1", "H7-age_axis_0_1_2-658fcad1-0", "fit 2: not older", False),
    ("Jakob axis +2", "hypD-20261115", "H7-age_axis_0_1_2-658fcad1-2", "H7-age_axis_0_1_2-658fcad1-0", "fit 5: frailer, aged", True),
    ("Jakob VoiceDesign anchor", "hypD-20261115", "H8-older-658fcad1-0", "H8-same-658fcad1-0", "fit 5", True),
    ("Emma VoiceDesign anchor", "hypD-20261115", "H8-older-55837816-0", "H8-same-55837816-0", "fit 4", True),
    ("Jakob Hybrid t0.3 instruction", "hypE-20261115", "H10B-t0.3_vector_older-658fcad1-0", "H10B-t0.3_vector_neutral-658fcad1-0", "fit 2: not that old", False),
    ("Jakob Hybrid t0.5 instruction", "hypD-20261115", "H10B-vector_older-658fcad1-0", "H10B-vector_neutral-658fcad1-0", "fit 4: maybe older", True),
    ("Jakob Hybrid instruction (s23)", "u23-unified-20261123", "anchored-hybrid_older-jakob-0", "direct-hybrid_neutral-jakob-0", "does not sound older", False),
    ("Jakob VoiceDesign anchor (s23)", "u23-unified-20261123", "anchored-vd_older-jakob-0", "direct-hybrid_neutral-jakob-0", "moderately older", True),
    ("Emma Hybrid instruction (s23)", "u23-unified-20261123", "anchored-hybrid_older-emma-0", "direct-hybrid_neutral-emma-0", "not much older", False),
    ("Emma VoiceDesign anchor (s23)", "u23-unified-20261123", "anchored-vd_older-emma-0", "direct-hybrid_neutral-emma-0", "older, the better of the two", True),
]
OLD_INSTRUCT = "Very old voice, about eighty: thin, frail and trembling, weak breath support, slow."


class OldAge:
    """P("about eighty") from a speaker vector: logistic regression on the 960 labelled design takes.

    Checked against the owner's age judgements of twelve existing takes (``agecheck``).
    Also provides the natural direction "toward very old" per gender for a dosed move.
    """

    def __init__(self):
        import numpy as np
        import torch
        from sklearn.linear_model import LogisticRegression

        items = _dataset()
        x = torch.stack([i["vector"].float() for i in items]).numpy()
        old = np.array([i["age"] == "80" for i in items])
        young = np.array([i["age"] in ("20s", "30s", "40s") for i in items])
        gender = np.array([i["gender"] for i in items])
        self.mean = x.mean(0)
        _u, _s, vt = np.linalg.svd(x - self.mean, full_matrices=False)
        self.basis = vt[:64]
        z = (x - self.mean) @ self.basis.T
        self.zmean, self.zstd = z.mean(0), z.std(0) + 1e-6
        self.model = LogisticRegression(C=0.3, max_iter=3000).fit((z - self.zmean) / self.zstd, old)
        self.gradient = (self.model.coef_[0] / self.zstd) @ self.basis  # d logit / d vector
        self.direction = {}
        for g in ("m", "f"):
            delta = x[old & (gender == g)].mean(0) - x[young & (gender == g)].mean(0)
            self.direction[g] = (delta @ self.basis.T) @ self.basis  # the part inside the 64 leading components

    def logit(self, vector) -> float:
        import numpy as np

        v = np.asarray(vector.float().cpu() if hasattr(vector, "float") else vector, dtype=np.float32)
        return float(self.model.decision_function(((((v - self.mean) @ self.basis.T) - self.zmean) / self.zstd)[None])[0])

    def probability(self, vector) -> float:
        import math

        return round(1 / (1 + math.exp(-self.logit(vector))), 3)

    def move(self, vector, gender: str, target_probability: float):
        """The vector moved along the gender's "very old" direction until its own score hits the target; norm kept."""
        import math

        import torch

        direction = self.direction[gender]
        step = (math.log(target_probability / (1 - target_probability)) - self.logit(vector)) / float(self.gradient @ direction)
        moved = vector.float().cpu() + step * torch.from_numpy(direction).float()
        return moved * (float(vector.float().norm()) / float(moved.norm())), step


def agecheck(args) -> None:
    """The score on the takes the owner judged for "sounds older" (CPU, no model load)."""
    import soundfile as sf

    lab.setup()
    from backend.backends.qwen_speaker import QwenSpeakerEncoder

    score = OldAge()
    encoder = QwenSpeakerEncoder(lab.snapshot("base"), device="cpu")

    def probability(run, take):
        wav, sr = sf.read(str(lab.RESULTS / run / "wav" / f"{take}.wav"), dtype="float32")
        return score.probability(encoder.embed((wav, sr)))

    rows = []
    for label, run, take, base, owner, heard_older in OWNER_AGE_CASES:
        before, after = probability(run, base), probability(run, take)
        rows.append({"case": label, "p_old_baseline": before, "p_old": after, "delta": round(after - before, 3), "owner": owner,
                     "heard_older": heard_older})
        print(f"{label:34s} {before:.2f} -> {after:.2f} ({after - before:+.2f})  owner: {owner}", flush=True)
    older = [r["delta"] for r in rows if r["heard_older"]]
    same = [r["delta"] for r in rows if not r["heard_older"]]
    result = {"cases": rows, "min_delta_heard_older": min(older), "max_delta_not_older": max(same),
              "separable": min(older) > max(same)}
    out = lab.RESULTS / args.name
    out.mkdir(parents=True, exist_ok=True)
    (out / "agecheck.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "cases"}), flush=True)


def age(args) -> None:
    """Dosed age move on saved voices: the vector is moved until its own score reaches a target, with/without instruction."""
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    scorer = lab.Scorer()
    vectors = torch.load(run.dir / "reference_vectors.pt")
    score = OldAge()
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    voices = args.voices
    genders = {voice: ("f" if scorer.gender_score(vectors[voice]) > 0 else "m") for voice in voices}
    done = {r["variant"] for r in run.records}

    def render(variant, moved, instruct=None, **extra):
        if variant in done:
            return
        rows = [{"text": text, "vector": moved[voice], "instruct": instruct} for voice in voices for text in TEST_TEXTS]
        result = lab.generate(wrapper, rows, seed=args.seed)
        wavs, sr = lab.decode(wrapper, result["codes"])
        index = 0
        for voice in voices:
            for take in range(len(TEST_TEXTS)):
                run.add("age", variant, voice, wavs[index], sr, text=rows[index]["text"], instruct=instruct, take=take, identity_ref=voice,
                        p_old_input=score.probability(moved[voice]), **extra)
                index += 1
        run.save()
        print(f"age/{variant}: {result['wall_s']:.1f}s", flush=True)

    render("age-none", vectors)
    render("age-instruct", vectors, instruct=OLD_INSTRUCT)
    for target in args.age_targets:
        moved, steps = {}, {}
        for voice in voices:
            moved[voice], steps[voice] = score.move(vectors[voice], genders[voice], target)
        print(f"target {target}: steps {json.dumps({v: round(s, 2) for v, s in steps.items()})}", flush=True)
        render(f"age-move_p{target}", moved, p_target=target)
        if target == args.age_targets[len(args.age_targets) // 2]:
            render(f"age-move_p{target}+instruct", moved, instruct=OLD_INSTRUCT, p_target=target)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["acts", "decode", "steer", "evaluate", "agecheck", "age"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2411)
    parser.add_argument("--targets", nargs="*", default=["age=80", "timbre=nasal"])
    parser.add_argument("--layers", nargs="*", type=int, default=[12, 20])
    parser.add_argument("--alphas", nargs="*", type=float, default=[0.5, 1.0])
    parser.add_argument("--decay", type=float, default=0.99)
    parser.add_argument("--voices", nargs="*", default=["emma", "jakob", "old", "markus"])
    parser.add_argument("--check-layer", type=int, default=16)
    parser.add_argument("--age-targets", nargs="*", type=float, default=[0.5, 0.9, 0.99])
    args = parser.parse_args()
    {"acts": acts, "decode": decode, "steer": steer, "evaluate": evaluate, "agecheck": agecheck, "age": age}[args.command](args)


if __name__ == "__main__":
    main()
