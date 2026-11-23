"""Expressivity research on the merged engine (session 23).

Three ways to add or strengthen a delivery *without* touching checkpoint files,
all trained/extracted from (expressive, neutral) code pairs of the same voice
and text. Today the pairs are self-generated (instruction + guidance); the same
commands accept reference audio from another system (``ingest``).

* ``pairs``    render (neutral, expressive) pairs for several voices and texts.
* ``ingest``   turn a folder of reference clips + manifest.csv into pairs.
* ``steer``    H32 activation steering: per-layer mean difference of Talker
               activations (teacher-forced), added during generation.
* ``offset``   H34 delivery offset: a trainable vector added to the speaker slot
               (2,048 numbers), optimised by backprop through the frozen model.
* ``lora``     H36 inline tag: low-rank adapters so "[tag] text" triggers the
               delivery without an instruction.
* ``evaluate`` ASR, identity and voicing/level/pitch metrics for every take.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.expressive_probe pairs --expression whisper --guidance 2
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.expressive_probe steer --expression whisper
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from backend.benchmarks import research_lab as lab, research_train as rt
from backend.benchmarks.text_to_vector_probe import TEXTS
from backend.benchmarks.unified_probe import load_engine

NAME = "x23-expressive-20261123"
INSTRUCTS = {
    "whisper": "Whisper softly and secretively, very quiet and breathy.",
    "angry": "Shout angrily and very loudly, furious, sharp, tense and forceful.",
    "sad": "Speak in a sad, broken voice, slow, sobbing and close to tears.",
    "joy": "Speak with overflowing excitement and joy, laughing, energetic, bright and fast.",
    # expressions of the reference-sample spec (docs/research/expressive-reference-spec.md)
    "scream": "Scream at the top of your voice, extremely loud, furious and strained.",
    "cry": "Speak while crying, sobbing, with a breaking, tearful voice.",
    "laugh": "Speak while laughing out loud, with real laughter between the words.",
    "anger": "Speak angrily and loudly, sharp, tense and forceful.",
    "sadness": "Speak in a sad, quiet voice, slow and close to tears.",
}
TAGS = {"whisper": "[whisper]", "angry": "[shouting]", "sad": "[crying]", "joy": "[laughing]", "scream": "[scream]", "cry": "[cry]",
        "laugh": "[laugh]", "anger": "[angry]", "sadness": "[sad]"}
TEST_VOICES = ("jakob", "markus")  # never used for extraction or training
TRAIN_TEXTS, TEST_TEXTS = TEXTS[:8], TEXTS[8:10]


def _setup(args, load: bool = True):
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
    wrapper = None
    if load:
        wrapper = load_engine(args.engine)
        wrapper.model.requires_grad_(False)
        lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    return run, scorer, vectors, wrapper


def _pairs_path(run, args) -> Path:
    return run.dir / f"pairs-{args.expression}-{args.source}.pt"


# Automated success criterion per expression: (metric, "lt" | "gt", threshold). Whisper = hardly any voiced frames.
SUCCESS = {"whisper": ("voiced_ratio", "lt", 0.30)}


def _voice_pool(scorer, vectors, sampled: int, seed: int) -> dict:
    """Saved test voices plus voices sampled from the speaker space (more speakers for the same GPU time)."""
    import torch

    generator = torch.Generator().manual_seed(seed)
    pool = dict(vectors)
    for index in range(sampled):
        pool[f"s{index}"] = scorer.sample(generator)
    return pool


def pairs(args) -> None:
    """Self-generated pairs with selection ("filtered self-distillation").

    For every voice and text: one neutral take and ``--attempts`` directed takes
    (instruction, optional guidance). A direction that the model only hits
    sometimes (real voiceless whispering) becomes training material by keeping
    the attempt that scores best on the expression's automated criterion and
    marking whether it passed. Held-out: voices in TEST_VOICES and TEST_TEXTS.
    """
    run, scorer, vectors, wrapper = _setup(args)
    import torch

    pool = _voice_pool(scorer, vectors, args.sampled_voices, args.seed)
    torch.save(pool, run.dir / "voice_pool.pt")
    voices = list(pool)
    metric, direction, threshold = SUCCESS.get(args.expression, (None, None, None))
    items = []
    texts = [*TRAIN_TEXTS[: args.texts], *TEST_TEXTS]
    for text_index, text in enumerate(texts):
        neutral = lab.generate(wrapper, [{"text": text, "vector": pool[v]} for v in voices], seed=args.seed + text_index)
        best: dict[str, dict] = {}
        for attempt in range(args.attempts):
            cond = [{"text": text, "vector": pool[v], "instruct": INSTRUCTS[args.expression]} for v in voices]
            seed = args.seed + 1000 * (attempt + 1) + text_index
            if args.guidance and args.guidance != 1.0:
                result = lab.generate(wrapper, cond + [{"text": text, "vector": pool[v]} for v in voices], seed=seed,
                                      control=lab.Control(guidance=args.guidance))
                codes = result["codes"][: len(voices)]
            else:
                codes = lab.generate(wrapper, cond, seed=seed)["codes"]
            wavs, sr = lab.decode(wrapper, codes)
            for voice, code, wav in zip(voices, codes, wavs, strict=True):
                stats = lab.prosody(wav, sr)
                value = stats.get(metric) if metric else 0.0
                rank = value if direction == "lt" else -(value or 0.0)
                if voice not in best or rank < best[voice]["rank"]:
                    best[voice] = {"rank": rank, "value": value, "codes": code.cpu(), "wav": wav, "attempt": attempt}
        wavs_n, sr = lab.decode(wrapper, neutral["codes"])
        passed = 0
        for voice, cn, wn in zip(voices, neutral["codes"], wavs_n, strict=True):
            chosen = best[voice]
            value = chosen["value"]
            ok = metric is None or (value is not None and (value < threshold if direction == "lt" else value > threshold))
            passed += bool(ok)
            split = "test" if voice in TEST_VOICES or text in TEST_TEXTS else "train"
            items.append({"voice": voice, "text": text, "split": split, "expression": args.expression, "selected": bool(ok),
                          "score": value, "neutral": cn.cpu(), "expressive": chosen["codes"], "vector": pool[voice]})
            if text_index < 2 and voice in ("emma", "jakob", "markus", "old", "s0", "s1"):
                run.add("pairs", f"{args.expression}_neutral", voice, wn, sr, text=text, take=text_index)
                run.add("pairs", f"{args.expression}_best_of_{args.attempts}", voice, chosen["wav"], sr, text=text,
                        instruct=INSTRUCTS[args.expression], take=text_index, selected=bool(ok), score=value)
        torch.save(items, _pairs_path(run, args))
        run.save()
        print(f"pairs {args.expression}: text {text_index + 1}/{len(texts)} - {passed}/{len(voices)} voices passed "
              f"({metric} {direction} {threshold}); scores {[round(best[v]['value'] or 0, 2) for v in voices]}", flush=True)
    by_voice = {v: f"{sum(i['selected'] for i in items if i['voice'] == v)}/{sum(1 for i in items if i['voice'] == v)}" for v in voices}
    print("passed per voice:", json.dumps(by_voice), flush=True)
    (run.dir / f"pairs-{args.expression}-{args.source}.json").write_text(json.dumps(
        {"expression": args.expression, "criterion": [metric, direction, threshold], "attempts": args.attempts, "guidance": args.guidance,
         "passed_per_voice": by_voice, "pairs": len(items), "selected": sum(i["selected"] for i in items)}, indent=1), encoding="utf-8")


def ingest(args) -> None:
    """Reference clips → pairs. manifest.csv columns: file, voice, language, text, expression, intensity, pair_id.

    Rows sharing ``pair_id`` and ``voice`` form a pair when one of them has
    ``expression == neutral``. The speaker vector is taken from the neutral clip.
    """
    run, scorer, _vectors, wrapper = _setup(args)
    import torch

    folder = Path(args.folder)
    with (folder / "manifest.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    groups: dict[tuple[str, str], dict[str, dict]] = {}
    for row in rows:
        groups.setdefault((row["voice"], row["pair_id"]), {})[row["expression"]] = row
    items, report = [], []
    for (voice, pair_id), group in groups.items():
        neutral = group.get("neutral")
        for expression, row in group.items():
            codes = lab.encode_reference(wrapper, folder / row["file"]).cpu()
            wavs, sr = lab.decode(wrapper, [codes.to("cuda")])
            source_vector = scorer.embed(folder / row["file"])
            round_trip = scorer.similarity(scorer.embed((wavs[0], sr)), source_vector)
            report.append({"file": row["file"], "voice": voice, "expression": expression, "frames": int(codes.shape[0]),
                           "codec_roundtrip_identity": round_trip, **lab.prosody(wavs[0], sr)})
            run.add("ingest", f"roundtrip_{expression}", voice, wavs[0], sr, text=row["text"], take=len(report))
            if expression == "neutral" or neutral is None:
                continue
            items.append({"voice": voice, "text": row["text"], "language": row.get("language", "german"), "split": row.get("split", "train"),
                          "expression": expression, "intensity": row.get("intensity"), "pair_id": pair_id,
                          "neutral": lab.encode_reference(wrapper, folder / neutral["file"]).cpu(), "expressive": codes,
                          "neutral_text": neutral["text"], "vector": scorer.embed(folder / neutral["file"])})
    for expression in sorted({item["expression"] for item in items}):
        torch.save([i for i in items if i["expression"] == expression], run.dir / f"pairs-{expression}-reference.pt")
    (run.dir / "ingest-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    run.save()
    print(f"ingested {len(rows)} clips → {len(items)} pairs", flush=True)


def _load_pairs(run, args):
    import torch

    items = torch.load(_pairs_path(run, args))
    usable = [i for i in items if i.get("selected", True)]
    return [i for i in usable if i["split"] == "train"], [i for i in usable if i["split"] == "test"]


def _row(item, tag: str | None = None, instruct: str | None = None) -> dict:
    text = f"{tag} {item['text']}" if tag else item["text"]
    return {"text": text, "vector": item["vector"], "instruct": instruct, "language": item.get("language", "german")}


def _render(run, wrapper, experiment, variant, rows, labels, seed, context=None, **extra):
    import contextlib

    with context if context is not None else contextlib.nullcontext():
        result = lab.generate(wrapper, rows, seed=seed)
    wavs, sr = lab.decode(wrapper, result["codes"])
    for row, wav, (voice, take) in zip(rows, wavs, labels, strict=True):
        run.add(experiment, variant, voice, wav, sr, text=row["text"], instruct=row.get("instruct"), take=take, identity_ref=voice,
                asr_text=extra.get("asr_text", {}).get(take), ms_per_step=round(result["ms_per_step"], 1))
    run.save()
    print(f"{experiment}/{variant}: {result['wall_s']:.1f}s", flush=True)


def _test_rows(vectors, instruct=None, tag=None, repeats: int = 2):
    """Held-out voices x held-out texts x ``repeats`` (rows of one batch sample independently)."""
    rows, labels = [], []
    for voice in TEST_VOICES:
        for index, text in enumerate(TEST_TEXTS):
            for repeat in range(repeats):
                rows.append({"text": (f"{tag} {text}" if tag else text), "vector": vectors[voice], "instruct": instruct})
                labels.append((voice, index * repeats + repeat))
    return rows, labels


def steer(args) -> None:
    """Extract per-layer directions (once) and render steered takes on the held-out voices.

    ``--plan wide``   first attempt: the mean difference on 5-11 layers at once (overshoots: takes
                      run into the frame cap - a layer's difference already contains the earlier layers).
    ``--plan single`` one layer at a time, weights in units of that layer's own difference.
    ``--plan window`` directions from frames 4-60 only and a decaying weight (takes of different length
                      otherwise put "not yet at the end" into the difference, which suppresses end-of-speech).
    """
    run, _scorer, vectors, wrapper = _setup(args)
    import torch

    window = (4, 60) if args.plan == "window" else None
    path = run.dir / (f"steer-{args.expression}-{args.source}" + ("-window" if window else "") + ".pt")
    if path.exists():
        directions = torch.load(path)["directions"].to("cuda")
    else:
        train, _test = _load_pairs(run, args)
        sums = {"expressive": 0, "neutral": 0}
        with torch.inference_mode():
            for item in train:
                pre = rt.prefill(wrapper, _row(item))
                for key in sums:
                    sums[key] = sums[key] + rt.teacher_force(wrapper, _row(item), item[key], pre=pre, hidden_layers=True, sub=False,
                                                             window=window)["layer_means"]
        directions = (sums["expressive"] - sums["neutral"]) / len(train)  # (layers, D)
        torch.save({"directions": directions.cpu(), "neutral_mean_norm": (sums["neutral"] / len(train)).norm(dim=1).cpu(),
                    "expression": args.expression, "pairs": len(train), "engine": args.engine}, path)
        print("direction norm per layer:", [round(float(n), 2) for n in directions.norm(dim=1)], flush=True)
        print("neutral activation norm per layer:", [round(float(n), 1) for n in (sums["neutral"] / len(train)).norm(dim=1)], flush=True)
    e = args.expression
    rows, labels = _test_rows(vectors)
    rows_i, _ = _test_rows(vectors, instruct=INSTRUCTS[e])
    if args.plan == "wide":
        _render(run, wrapper, "H32", f"{e}_none", rows, labels, args.seed)
        _render(run, wrapper, "H32", f"{e}_instruct", rows_i, labels, args.seed)
        for first, last in ((16, 26), (21, 25), (8, 26)):
            for alpha in (1.0, 2.0, 4.0):
                chosen = {i: directions[i] for i in range(first, last + 1)}
                _render(run, wrapper, "H32", f"{e}_steer_L{first}-{last}_a{alpha}", rows, labels, args.seed,
                        context=rt.steering(wrapper, chosen, alpha=alpha / len(chosen) * 4))
        return
    if args.plan == "window":
        # third attempt: directions from frames 4-60 only (no end-of-utterance component) and a decaying weight
        for layer in (12, 16, 20):
            for alpha in (1.0, 2.0):
                _render(run, wrapper, "H32", f"{e}_steerW_L{layer}_a{alpha}", rows, labels, args.seed,
                        context=rt.steering(wrapper, {layer: directions[layer]}, alpha=alpha, decay=0.99))
        _render(run, wrapper, "H32", f"{e}_instruct+steerW_L16_a1.0", rows_i, labels, args.seed,
                context=rt.steering(wrapper, {16: directions[16]}, alpha=1.0, decay=0.99))
        return
    for layer in (8, 12, 16, 20, 24):
        for alpha in (1.0, 2.0, 4.0):
            _render(run, wrapper, "H32", f"{e}_steer1_L{layer}_a{alpha}", rows, labels, args.seed,
                    context=rt.steering(wrapper, {layer: directions[layer]}, alpha=alpha))
    for layer, alpha in ((12, 2.0), (16, 1.0), (16, 2.0)):
        _render(run, wrapper, "H32", f"{e}_instruct+steer1_L{layer}_a{alpha}", rows_i, labels, args.seed,
                context=rt.steering(wrapper, {layer: directions[layer]}, alpha=alpha))


def offset(args) -> None:
    run, scorer, vectors, wrapper = _setup(args)
    import torch

    train, test = _load_pairs(run, args)
    delta = torch.nn.Parameter(torch.zeros(vectors["emma"].numel(), device="cuda"))
    prefills = {id(item): rt.prefill(wrapper, _row(item)) for item in [*train, *test]}

    def nll(items, slot=None, instruct=None):
        with torch.inference_mode():
            values = [float(rt.teacher_force(wrapper, _row(i, instruct=instruct), i["expressive"],
                                             pre=None if instruct else prefills[id(i)], slot_offset=slot)["loss"]) for i in items]
        return round(sum(values) / len(values), 4)

    before = {"train": nll(train), "test": nll(test), "test_with_instruct": nll(test, instruct=INSTRUCTS[args.expression])}
    history = rt.train([delta], train, lambda item: rt.teacher_force(wrapper, _row(item), item["expressive"], pre=prefills[id(item)],
                                                                     slot_offset=delta)["loss"] + 1e-4 * delta.pow(2).sum(),
                       steps=args.steps, lr=args.lr, accumulate=4, seed=args.seed)
    after = {"train": nll(train, delta.detach()), "test": nll(test, delta.detach())}
    learned = delta.detach().float().cpu()
    # H34a: the same idea without gradients - difference of encoder vectors (expressive take minus neutral take).
    with torch.inference_mode():
        enc = []
        for item in train:
            wavs, sr = lab.decode(wrapper, [item["expressive"].to("cuda"), item["neutral"].to("cuda")])
            enc.append(scorer.embed((wavs[0], sr)) - scorer.embed((wavs[1], sr)))
    encoder_axis = torch.stack(enc).mean(0)
    report = {"expression": args.expression, "nll_before": before, "nll_after": after, "offset_norm": round(float(learned.norm()), 3),
              "encoder_axis_norm": round(float(encoder_axis.norm()), 3),
              "cos_offset_encoder_axis": round(float(torch.nn.functional.cosine_similarity(learned, encoder_axis, dim=0)), 3),
              "speaker_norm": round(float(vectors["emma"].norm()), 2), "history": history}
    print(json.dumps(report), flush=True)
    sfx = f"-{args.suffix}" if args.suffix else ""
    torch.save({"offset": learned, "encoder_axis": encoder_axis, **report}, run.dir / f"offset-{args.expression}-{args.source}{sfx}.pt")
    e = args.expression
    rows, labels = _test_rows(vectors)
    for scale in (0.5, 1.0, 1.5) if sfx else (1.0, 1.5, 2.5):
        _render(run, wrapper, "H34", f"{e}_offset{sfx}_x{scale}", rows, labels, args.seed, context=rt.slot_offset_generation(wrapper, learned, scale))
    for scale in () if sfx else (1.0, 2.0, 4.0):  # the encoder axis involves no training: rendered once
        _render(run, wrapper, "H34", f"{e}_encoderaxis_x{scale}", rows, labels, args.seed,
                context=rt.slot_offset_generation(wrapper, encoder_axis, scale))


def lora(args) -> None:
    run, _scorer, vectors, wrapper = _setup(args)
    import torch

    train, test = _load_pairs(run, args)
    tag = TAGS[args.expression]
    adapter = rt.LoRA(wrapper, rank=args.rank, alpha=2 * args.rank, layers=range(args.first_layer, 28))
    examples = [(_row(i, tag=tag), i["expressive"]) for i in train] + [(_row(i), i["neutral"]) for i in train]
    prefills = [rt.prefill(wrapper, row) for row, _ in examples]

    def held_out():
        with torch.inference_mode():
            tagged = [float(rt.teacher_force(wrapper, _row(i, tag=tag), i["expressive"])["loss"]) for i in test]
            plain = [float(rt.teacher_force(wrapper, _row(i), i["neutral"])["loss"]) for i in test]
        return {"tagged_expressive": round(sum(tagged) / len(tagged), 4), "plain_neutral": round(sum(plain) / len(plain), 4)}

    before = held_out()
    index = {id(example): n for n, example in enumerate(examples)}
    history = rt.train(adapter.parameters(), examples,
                       lambda ex: rt.teacher_force(wrapper, ex[0], ex[1], pre=prefills[index[id(ex)]])["loss"],
                       steps=args.steps, lr=args.lr, accumulate=4, seed=args.seed)
    after = held_out()
    report = {"expression": args.expression, "tag": tag, "rank": args.rank, "layers": [args.first_layer, 27], "parameters": adapter.count(),
              "nll_before": before, "nll_after": after, "history": history, "steps": args.steps, "lr": args.lr}
    print(json.dumps(report), flush=True)
    sfx = f"-{args.suffix}" if args.suffix else ""
    torch.save({**adapter.state(), **report, "base": f"{args.engine} (CustomVoice→VoiceDesign t=0.3)"},
               run.dir / f"lora-{args.expression}-{args.source}{sfx}.pt")
    e = f"{args.expression}{sfx}"
    rows, labels = _test_rows(vectors)
    rows_t, _ = _test_rows(vectors, tag=tag)
    asr = {take: TEST_TEXTS[take // 2] for take in range(2 * len(TEST_TEXTS))}
    _render(run, wrapper, "H36", f"{e}_lora_tagged", rows_t, labels, args.seed, asr_text=asr)
    _render(run, wrapper, "H36", f"{e}_lora_plain", rows, labels, args.seed)
    mixed = [{"text": f"{TEST_TEXTS[0]} {tag} {TEST_TEXTS[1]}", "vector": vectors[v]} for v in TEST_VOICES]
    _render(run, wrapper, "H36", f"{e}_lora_switch", mixed, [(v, 0) for v in TEST_VOICES], args.seed,
            asr_text={0: f"{TEST_TEXTS[0]} {TEST_TEXTS[1]}"})
    adapter.set_enabled(False)
    _render(run, wrapper, "H36", f"{e}_base_tagged", rows_t, labels, args.seed, asr_text=asr)
    adapter.remove()


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    for row in run.records:  # tags are not spoken: score ASR against the untagged text
        if row.get("asr_text"):
            row["text_shown"], row["text"] = row["text"], row["asr_text"]
            row["asr_text"] = None
    lab.evaluate_run(run, lab.Scorer(), lab.Asr(), torch.load(run.dir / "reference_vectors.pt"))
    groups: dict[str, list[dict]] = {}
    for row in run.records:
        groups.setdefault(f"{row['experiment']}|{row['variant']}", []).append(row)
    summary = {}
    for key, rows in sorted(groups.items()):
        summary[key] = {"n": len(rows), "voiced": lab.median(r.get("voiced_ratio") for r in rows), "flat": lab.median(r.get("flatness") for r in rows),
                        "rms_db": lab.median(r.get("rms_db_mean") for r in rows), "rms_p95": lab.median(r.get("rms_db_p95") for r in rows),
                        "f0": lab.median(r.get("f0_median") for r in rows), "f0_iqr": lab.median(r.get("f0_iqr") for r in rows),
                        "cps": lab.median(r.get("chars_per_s") for r in rows), "identity": lab.median(r.get("identity") for r in rows),
                        "wer_median": lab.median(r["wer"] for r in rows), "wer_max": max(r["wer"] for r in rows)}
        print(key, json.dumps(summary[key]), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Expressivity: steering (H32), delivery offsets (H34), inline-tag LoRA (H36)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["pairs", "ingest", "steer", "offset", "lora", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--engine", default="hybrid")
    parser.add_argument("--expression", default="whisper")
    parser.add_argument("--source", default="self", help="'self' (generated pairs) or 'reference' (ingested clips)")
    parser.add_argument("--guidance", type=float, default=1.0)
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--texts", type=int, default=6)
    parser.add_argument("--sampled-voices", type=int, default=8)
    parser.add_argument("--folder", help="ingest: folder with clips and manifest.csv")
    parser.add_argument("--seed", type=int, default=2311)
    parser.add_argument("--steps", type=int, default=320)
    parser.add_argument("--lr", type=float, default=0.02)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--first-layer", type=int, default=14)
    parser.add_argument("--suffix", default="", help="tag for re-runs (variant names and artefact files)")
    parser.add_argument("--plan", default="single", choices=["wide", "single", "window"], help="steer: which variant set to render")
    args = parser.parse_args()
    {"pairs": pairs, "ingest": ingest, "steer": steer, "offset": offset, "lora": lora, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
