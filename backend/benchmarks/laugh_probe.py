"""Session 24 — can spontaneous laughter at the start of a take be reproduced and steered?

The owner marked two takes that begin with a short laugh (Listening Lab,
2026-11-24): ``direct-hybrid_joy-jakob-0`` (Hybrid, Jakob's vector + joy
direction; a giggle in the first ≈ 0.6 s) and ``H13-anchored_male-short_man-1``
(VoiceDesign + male anchor; breathy laughter in the first ≈ 0.8 s). Both show a
burst-gap pattern in the first codec frames. Three ways to get it on demand, all
without touching weights:

* ``prime``  the laugh's codec frames as a forced *prefix* (session-23 prefix
             replay): the take starts with exactly that laugh and the model
             continues with the text.
* ``steer``  activation steering during the first frames only: mean Talker
             activation over the laugh frames minus the mean over the first
             frames of neutral takes, added with a fast decay.
* instruction only (baseline): how often does a joy / laughing direction start
             with a laugh by itself?

``evaluate`` adds a screening score (short loud bursts separated by gaps in the
first second). It is a *candidate filter calibrated on two positives*, not a
laughter classifier: listening decides.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.laugh_probe render
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.laugh_probe evaluate
"""

from __future__ import annotations

import argparse
import contextlib
import json

from backend.benchmarks import research_lab as lab, research_train as rt
from backend.benchmarks.text_to_vector_probe import TEXTS

NAME = "x24-laughter-20261124"
POSITIVES = {
    # name: (run, record id, laugh frames [first, last), owner comment)
    "giggle": ("u23-unified-20261123", "direct-hybrid_joy-jakob-0", (1, 8)),
    "laugh": ("hypE-20261115", "H13-anchored_male-short_man-1", (1, 11)),
}
INSTRUCTS = {
    "joy": "Speak with growing excitement and joy, energetic, bright and fast.",
    "laughing": "Start with a short laugh, then speak while laughing, amused and delighted.",
}
TEST_TEXTS = TEXTS[8:10]
VOICES = ("emma", "jakob", "old", "markus")


def onset_bursts(wav, sr: int, frames: int = 13) -> dict:
    """Short loud bursts separated by gaps within the first ``frames`` codec frames (80 ms each)."""
    import numpy as np

    y = np.asarray(wav, dtype=np.float32)
    hop = int(sr * 0.08)
    n = min(len(y) // hop, 400)
    if n < frames:
        return {"onset_bursts": 0, "onset_pattern": ""}
    rms = np.array([np.sqrt(np.mean(y[k * hop:(k + 1) * hop] ** 2) + 1e-12) for k in range(n)])
    level = 20 * np.log10(rms + 1e-9)
    level -= np.percentile(level, 95)
    pattern, state = [], None
    for value in level[:frames]:
        symbol = "L" if value > -12 else ("Q" if value < -18 else None)
        if symbol and symbol != state:
            pattern.append(symbol)
            state = symbol
    text = "".join(pattern)
    bursts = sum(1 for i in range(len(text) - 1) if text[i] == "L" and text[i + 1] == "Q")  # loud runs that end in a gap
    # first frame from which speech is sustained (≥ 5 of 6 frames loud)
    loud = level > -15
    start = next((k for k in range(n - 6) if loud[k:k + 6].sum() >= 5), 0)
    # "onset event": bursts before sustained speech begins. Both owner-confirmed laughs satisfy it; none of the
    # 24 neutral takes of this probe does (plain burst counts alone fire on 3 of 24).
    return {"onset_bursts": bursts, "onset_pattern": text, "speech_start_s": round(start * 0.08, 2),
            "onset_event": bool(bursts >= 2 and start * 0.08 >= 0.6)}


def _positive(wrapper, scorer, name: str):
    import soundfile as sf

    run_name, record_id, span = POSITIVES[name]
    records = json.loads((lab.RESULTS / run_name / "records.json").read_text(encoding="utf-8"))
    record = next(r for r in records if r["id"] == record_id)
    path = lab.RESULTS / run_name / record["wav"]
    codes = lab.encode_reference(wrapper, path)
    wav, sr = sf.read(str(path), dtype="float32")
    return {"codes": codes, "span": span, "text": record["text"], "vector": scorer.embed((wav, sr)), "record": record_id}


def render(args) -> None:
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
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    positives = {name: _positive(wrapper, scorer, name) for name in POSITIVES}
    rows = [{"text": text, "vector": vectors[voice]} for voice in VOICES for text in TEST_TEXTS]

    def take(variant, seed_index=0, instruct=None, control=None, context=None, **extra):
        batch = [{**row, "instruct": instruct} for row in rows]
        with context if context is not None else contextlib.nullcontext():
            result = lab.generate(wrapper, batch, seed=args.seed + 97 * seed_index, control=control)
        wavs, sr = lab.decode(wrapper, result["codes"])
        index = 0
        for voice in VOICES:
            for text_index in range(len(TEST_TEXTS)):
                record = run.add("laugh", variant, voice, wavs[index], sr, text=rows[index]["text"], instruct=instruct,
                                 take=seed_index * len(TEST_TEXTS) + text_index, identity_ref=voice, **extra)
                torch.save(result["codes"][index].to(torch.int16).cpu(), run.dir / "wav" / f"{record['id']}.codes.pt")
                index += 1
        run.save()
        print(f"laugh/{variant} seed {seed_index}: {result['wall_s']:.1f}s", flush=True)
        return result

    done = {r["variant"] for r in run.records}
    # baselines: how often does the instruction start with a laugh by itself?
    for seed_index in range(args.seeds):
        if "none" not in done:
            take("none", seed_index)
        for key, instruct in INSTRUCTS.items():
            if f"instruct-{key}" not in done:
                take(f"instruct-{key}", seed_index, instruct=instruct)

    # 1) prefix priming: the confirmed laugh's frames replayed, then free continuation
    for name, positive in positives.items():
        last = positive["span"][1]
        prefix = positive["codes"][:last].to("cuda").long()
        torch.save({"codes": prefix.to(torch.int16).cpu(), "source": positive["record"], "frames": int(last), "frame_hz": lab.FRAME_HZ,
                    "note": "codec codes (T, 16) of an owner-confirmed laugh; replay with research_lab.Control(prefix=...)"},
                   run.dir / f"prefix-{name}.pt")
        for label, instruct in (("", None), ("+joy", INSTRUCTS["joy"])):
            variant = f"prime-{name}{label}"
            if variant not in done:
                take(variant, instruct=instruct, control=lab.Control(prefix=[prefix] * len(rows)), prime=name)

    # 2) onset steering: laugh frames minus the first frames of this run's neutral takes
    neutral_sum, count = 0, 0
    with torch.inference_mode():
        for record in [r for r in run.records if r["variant"] == "none"][:8]:
            codes = torch.load(run.dir / "wav" / f"{record['id']}.codes.pt").long()
            out = rt.teacher_force(wrapper, {"text": record["text"], "vector": vectors[record["voice"]]}, codes, hidden_layers=True,
                                   sub=False, eos=False, window=(0, 10))
            neutral_sum, count = neutral_sum + out["layer_means"], count + 1
        positive_sum = 0
        for positive in positives.values():
            out = rt.teacher_force(wrapper, {"text": positive["text"], "vector": positive["vector"]}, positive["codes"].long(),
                                   hidden_layers=True, sub=False, eos=False, window=positive["span"])
            positive_sum = positive_sum + out["layer_means"]
    directions = positive_sum / len(positives) - neutral_sum / count
    torch.save({"directions": directions.cpu(), "positives": {k: v["record"] for k, v in positives.items()}, "neutral_takes": count,
                "engine": "hybrid t=0.3"}, run.dir / "steer-laugh-onset.pt")
    print("laugh direction norm per layer:", [round(float(n), 1) for n in directions.norm(dim=1)], flush=True)
    for layer in args.layers:
        for alpha in args.alphas:
            for label, instruct in (("", None), ("+joy", INSTRUCTS["joy"]), ("+laughing", INSTRUCTS["laughing"])):
                variant = f"steer{args.tag}_L{layer}_a{alpha}{label}"
                if variant in done or (label == "+joy" and alpha != args.alphas[0]) or (label == "+laughing" and not args.tag):
                    continue
                for seed_index in range(args.steer_seeds):  # one hook context per batch: the decay restarts
                    take(variant, seed_index, instruct=instruct, layer=layer, alpha=alpha,
                         context=rt.steering(wrapper, {layer: directions[layer]}, alpha=alpha, decay=args.decay))


# ── follow-up to the owner's listening of ``s24-laughter`` (2026-11-24) ─────────────────
#
# Heard: both prefixes are real laughs with a natural transition (8/8), but Jakob's giggle on
# the female voice loses the person (identity 2). The four screened "laughing"-instruction
# takes are real laughs too (4/4). One onset-steering take "sounds rather like crying or
# sobbing at the start". So: (1) every voice gets a prefix mined from *its own* takes,
# (2) the sob-like onset is tried as a prefix for crying, which no instruction reaches.

SOB_SOURCE = "laugh-steer_L16_a1.0+joy-markus-1"
CRY_TEXT = "Ich kann einfach nicht mehr, es ist alles zu viel. Ich habe so lange gewartet, und jetzt ist alles vorbei."
SAD = "Speak in a sad, broken voice, slow, sobbing and close to tears."


def cut_prefix(codes, speech_start_s: float):
    """The frames before sustained speech begins (one frame of margin), i.e. the non-verbal event."""
    frames = round(speech_start_s / 0.08) - 1
    return codes[: max(frames, 0)]


def own(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    vectors = torch.load(run.dir / "reference_vectors.pt")
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    done = {r["variant"] for r in run.records}
    prefixes: dict[str, dict] = {}
    # 1) screened hits of the first run (the owner rated the four he heard as real laughs)
    for record in sorted((r for r in run.records if r["variant"] == "instruct-laughing" and r.get("onset_event")),
                         key=lambda r: -r["onset_bursts"]):
        if record["voice"] not in prefixes:
            codes = torch.load(run.dir / "wav" / f"{record['id']}.codes.pt").long()
            prefixes[record["voice"]] = {"codes": cut_prefix(codes, record["speech_start_s"]), "source": record["id"], "mined": False}
    # 2) mine the voices that have none yet
    for voice in VOICES:
        attempt = 0
        while voice not in prefixes and attempt < args.attempts:
            rows = [{"text": TEXTS[i % 8], "vector": vectors[voice], "instruct": INSTRUCTS["laughing"]} for i in range(16)]
            result = lab.generate(wrapper, rows, seed=args.seed + 7919 * (attempt + 1))
            wavs, sr = lab.decode(wrapper, result["codes"])
            hits = []
            for index, (wav, codes) in enumerate(zip(wavs, result["codes"], strict=True)):
                screen = onset_bursts(wav, sr)
                if screen["onset_event"]:
                    hits.append((screen["onset_bursts"], index, screen, wav, codes))
            print(f"mine {voice} attempt {attempt}: {len(hits)}/16 onset events", flush=True)
            for rank, (_bursts, index, screen, wav, codes) in enumerate(sorted(hits, key=lambda h: -h[0])[:3]):
                record = run.add("laugh", "mined-laughing", voice, wav, sr, text=rows[index]["text"], instruct=INSTRUCTS["laughing"],
                                 take=attempt * 3 + rank, identity_ref=voice, **screen)
                torch.save(codes.to(torch.int16).cpu(), run.dir / "wav" / f"{record['id']}.codes.pt")
                if voice not in prefixes:
                    prefixes[voice] = {"codes": cut_prefix(codes.long(), screen["speech_start_s"]), "source": record["id"], "mined": True}
            run.save()
            attempt += 1
    for voice, entry in prefixes.items():
        torch.save({"codes": entry["codes"].to(torch.int16).cpu(), "source": entry["source"], "frames": int(entry["codes"].shape[0]),
                    "frame_hz": lab.FRAME_HZ, "voice": voice, "note": "laugh mined from this voice's own take (onset-event screen)"},
                   run.dir / f"prefix-own-{voice}.pt")
        print(f"own prefix {voice}: {int(entry['codes'].shape[0])} frames from {entry['source']}", flush=True)

    def take(variant, voices, texts, prefix_for=None, instruct=None, **extra):
        if variant in done:
            return
        rows = [{"text": text, "vector": vectors[voice], "instruct": instruct} for voice in voices for text in texts]
        control = None
        if prefix_for is not None:
            control = lab.Control(prefix=[prefix_for(voice).to("cuda").long() for voice in voices for _ in texts])
        result = lab.generate(wrapper, rows, seed=args.seed, control=control)
        wavs, sr = lab.decode(wrapper, result["codes"])
        index = 0
        for voice in voices:
            for text_index in range(len(texts)):
                run.add("laugh", variant, voice, wavs[index], sr, text=rows[index]["text"], instruct=instruct, take=text_index,
                        identity_ref=voice, **extra)
                index += 1
        run.save()
        print(f"laugh/{variant}: {result['wall_s']:.1f}s", flush=True)

    # 3) every voice with its own laugh in front of new sentences (prefix lengths differ per row: residuals are
    #    forced row by row, see Control.residuals)
    have = [voice for voice in VOICES if voice in prefixes and prefixes[voice]["codes"].shape[0] >= 4]
    take("own-prefix", have, TEST_TEXTS, prefix_for=lambda voice: prefixes[voice]["codes"])
    # 4) the sob-like onset as a prefix for crying
    record = next(r for r in run.records if r["id"] == SOB_SOURCE)
    sob = cut_prefix(torch.load(run.dir / "wav" / f"{record['id']}.codes.pt").long(), record["speech_start_s"])
    torch.save({"codes": sob.to(torch.int16).cpu(), "source": SOB_SOURCE, "frames": int(sob.shape[0]), "frame_hz": lab.FRAME_HZ,
                "note": "onset the owner heard as crying/sobbing (steering take); replay as a prefix"}, run.dir / "prefix-sob.pt")
    print(f"sob prefix: {int(sob.shape[0])} frames", flush=True)
    take("cry-sad-instruct", list(VOICES), [CRY_TEXT], instruct=SAD)
    take("cry-sob-prefix+sad", list(VOICES), [CRY_TEXT], prefix_for=lambda _voice: sob, instruct=SAD)
    take("cry-sob-prefix", list(VOICES), [CRY_TEXT], prefix_for=lambda _voice: sob)


CRY_TEXTS = [  # robustness: a second sad text, an apology, and a sentence without any sad content
    "Sie hat mir nie gesagt, dass sie geht. Ich stand am Bahnhof und habe einfach nur gewartet.",
    "Es tut mir so leid. Ich wollte das alles nicht, wirklich nicht.",
    "Der Bus fährt um halb neun, und das Paket liegt beim Nachbarn im ersten Stock.",
]


def cry(args) -> None:
    """Does the sob prefix + sad direction hold on other texts and seeds? (The owner heard it on one text and seed.)"""
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    vectors = torch.load(run.dir / "reference_vectors.pt")
    sob = torch.load(run.dir / "prefix-sob.pt")["codes"].long()
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    done = {r["variant"] for r in run.records}
    for seed_index in range(args.seeds):
        for variant, prefix in ((f"cry2-sad-instruct-s{seed_index}", False), (f"cry2-sob-prefix+sad-s{seed_index}", True)):
            if variant in done:
                continue
            rows = [{"text": text, "vector": vectors[voice], "instruct": SAD} for voice in VOICES for text in CRY_TEXTS]
            control = lab.Control(prefix=[sob.to("cuda") for _ in rows]) if prefix else None
            result = lab.generate(wrapper, rows, seed=args.seed + 104729 * (seed_index + 1), control=control)
            wavs, sr = lab.decode(wrapper, result["codes"])
            index = 0
            for voice in VOICES:
                for text_index in range(len(CRY_TEXTS)):
                    run.add("cry", variant, voice, wavs[index], sr, text=rows[index]["text"], instruct=SAD, take=text_index,
                            identity_ref=voice, seed_index=seed_index, sob_prefix=prefix)
                    index += 1
            run.save()
            print(f"cry/{variant}: {result['wall_s']:.1f}s frames {result['frames']}", flush=True)


def evaluate(args) -> None:
    lab.setup()
    run = lab.Run(args.name)
    if args.command == "evaluate":
        import torch

        lab.evaluate_run(run, reference_vectors=torch.load(run.dir / "reference_vectors.pt"))
    for row in run.records:
        wav, sr = run.audio(row)
        row.update(onset_bursts(wav, sr))
    run.save()
    summary = {}
    for variant in sorted({r["variant"] for r in run.records}):
        rows = [r for r in run.records if r["variant"] == variant]
        summary[variant] = {
            "n": len(rows), "onset_events": sum(r["onset_event"] for r in rows), "candidates_ge2": sum(r["onset_bursts"] >= 2 for r in rows),
            "bursts": [r["onset_bursts"] for r in rows], "speech_start_s": lab.median([r.get("speech_start_s") for r in rows]),
            "wer": lab.median([r.get("wer") for r in rows]), "wer_max": max((r.get("wer") or 0) for r in rows),
            "identity": lab.median([r.get("identity") for r in rows]), "runaway": sum(bool(r.get("runaway")) for r in rows),
            "duration_s": lab.median([r["duration_s"] for r in rows]),
        }
        print(variant, json.dumps(summary[variant]), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Session 24 - laughter at the start of a take")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["render", "own", "cry", "evaluate", "summary"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2411)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--layers", nargs="*", type=int, default=[12, 16, 20])
    parser.add_argument("--alphas", nargs="*", type=float, default=[1.0, 2.0])
    parser.add_argument("--decay", type=float, default=0.85)
    parser.add_argument("--steer-seeds", type=int, default=1)
    parser.add_argument("--attempts", type=int, default=4, help="own: batches of 16 per voice while mining")
    parser.add_argument("--tag", default="", help="suffix for a repeat series of steering variants, e.g. R")
    args = parser.parse_args()
    {"render": render, "own": own, "cry": cry, "evaluate": evaluate, "summary": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
