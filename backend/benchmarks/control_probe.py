"""Sampling-control hypotheses on the merged engine (session 23). No training.

* ``cfg``      H30 instruction guidance and H31 speaker guidance: classifier-free
               guidance on Talker codebook-0 logits (cond row vs a twin row
               without the instruction / with the population-mean speaker).
* ``preview``  H21 two-second previews with *exact* continuation: the chosen
               preview's codes are replayed as a forced prefix, so the finished
               take starts with the very audio that was auditioned.
* ``stream``   H18 time to first audio and per-frame pace of one scalar stream,
               plus a check that incremental codec decoding matches the full decode.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.control_probe cfg --engine hybrid
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.control_probe evaluate
"""

from __future__ import annotations

import argparse
import itertools
import json
import time

from backend.benchmarks import research_lab as lab
from backend.benchmarks.unified_probe import BRIEF_GENDER, BRIEFS, DIRECTIONS, T_DIALOG, T_NARRATION, load_engine

NAME = "c23-control-20261123"


def _context(args):
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    scorer = lab.Scorer()
    vectors_path = run.dir / "reference_vectors.pt"
    if vectors_path.exists():
        vectors = torch.load(vectors_path)
    else:
        vectors = {key: scorer.embed(ref.audio) for key, ref in lab.references().items()}
        torch.save(vectors, vectors_path)
    wrapper = load_engine(args.engine)
    if args.predictor != "upstream":
        from backend.backends.qwen_optimizations import configure_qwen_code_predictor

        status = configure_qwen_code_predictor(wrapper, args.predictor)
        print(f"code predictor: requested {args.predictor}, selected {status.selected} ({status.reason})", flush=True)
        args.engine = f"{args.engine}-{status.selected}"
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    return run, scorer, vectors, wrapper


def cfg(args) -> None:
    run, scorer, vectors, wrapper = _context(args)
    tag = args.engine
    mean = scorer.centre * (float(vectors["jakob"].norm()) / float(scorer.centre.norm()))

    def guided(experiment, variant, voices, instruct, uncond_rows, scale, text=T_DIALOG, **extra):
        cond = [{"text": text, "instruct": instruct, "vector": vectors[v]} for v in voices]
        result = lab.generate(wrapper, cond + uncond_rows, seed=args.seed, control=lab.Control(guidance=scale))
        codes = result["codes"][: len(voices)]
        wavs, sr = lab.decode(wrapper, codes)
        for voice, wav, code in zip(voices, wavs, codes, strict=True):
            run.add(experiment, f"{tag}_{variant}_s{scale}", voice, wav, sr, text=text, instruct=instruct, engine=tag,
                    guidance=scale, frames=int(code.shape[0]), identity_ref=voice, ms_per_step=round(result["ms_per_step"], 1),
                    **extra)
        run.save()
        print(f"{experiment}/{variant} s={scale}: {result['steps']} steps {result['wall_s']:.1f}s", flush=True)

    pair = ["jakob", "emma"]
    for key in ("whisper", "joy", "sad", "angry"):
        for scale in (1.0, 2.0, 3.0):
            guided("H30", key, pair, DIRECTIONS[key], [{"text": T_DIALOG, "vector": vectors[v]} for v in pair], scale, direction=key)
    for scale in (1.0, 1.5, 2.0, 3.0):
        voices = list(vectors)
        guided("H31", "speaker", voices, None, [{"text": T_NARRATION, "vector": mean} for _ in voices], scale,
               text=T_NARRATION, direction="neutral")
    for scale in (2.0,):
        guided("H31", "speaker+whisper", pair, DIRECTIONS["whisper"], [{"text": T_DIALOG, "vector": mean} for _ in pair], scale,
               direction="whisper")


def preview(args) -> None:
    run, _scorer, _vectors, wrapper = _context(args)
    import torch

    tag = args.engine
    frames = args.preview_frames
    keys = ["m_40", "m_68", "f_60", "m_raspy"]
    rows = [{"text": T_NARRATION, "instruct": BRIEFS[k]} for k in keys for _ in range(2)]
    labels = [(k, take) for k in keys for take in range(2)]
    result = lab.generate(wrapper, rows, seed=args.seed, cap=frames)
    started = time.perf_counter()
    wavs, sr = lab.decode(wrapper, result["codes"])
    decode_s = time.perf_counter() - started
    for (key, take), wav in zip(labels, wavs, strict=True):
        run.add("H21", f"{tag}_preview{frames}", key, wav, sr, text=T_NARRATION, instruct=BRIEFS[key], take=take, engine=tag,
                described=BRIEF_GENDER[key], preview_frames=frames, skip_asr=True)
    print(f"preview: {len(rows)} candidates x {frames} frames in {result['wall_s']:.1f}s + decode {decode_s:.2f}s", flush=True)
    timing = {"preview_batch": len(rows), "preview_frames": frames, "preview_wall_s": round(result["wall_s"], 2),
              "preview_decode_s": round(decode_s, 2)}
    # Finish every candidate from its own prefix (B8), so preview→full agreement has n = 8.
    control = lab.Control(prefix=[c.clone() for c in result["codes"]])
    full = lab.generate(wrapper, rows, seed=args.seed + 1, control=control)
    exact = all(bool(torch.equal(f[: p.shape[0]], p)) for f, p in zip(full["codes"], result["codes"], strict=True))
    wavs, sr = lab.decode(wrapper, full["codes"])
    for (key, take), wav, code in zip(labels, wavs, full["codes"], strict=True):
        run.add("H21", f"{tag}_finished", key, wav, sr, text=T_NARRATION, instruct=BRIEFS[key], take=take, engine=tag,
                described=BRIEF_GENDER[key], frames=int(code.shape[0]), pair=f"H21-{tag}_preview{frames}-{key}-{take}")
    timing.update({"finish_batch": len(rows), "finish_wall_s": round(full["wall_s"], 2), "finish_steps": full["steps"],
                   "prefix_exact": exact, "predictor_calls": control.predictor_calls})
    # Finishing only two chosen candidates (the product flow) and an uncontrolled B8 baseline.
    chosen = [0, 5]
    control = lab.Control(prefix=[result["codes"][i].clone() for i in chosen])
    two = lab.generate(wrapper, [rows[i] for i in chosen], seed=args.seed + 2, control=control)
    baseline = lab.generate(wrapper, rows, seed=args.seed)
    timing.update({"finish2_wall_s": round(two["wall_s"], 2), "finish2_steps": two["steps"],
                   "full_b8_wall_s": round(baseline["wall_s"], 2), "full_b8_steps": baseline["steps"]})
    (run.dir / f"h21-timing-{tag}.json").write_text(json.dumps(timing, indent=1), encoding="utf-8")
    run.save()
    print(json.dumps(timing), flush=True)


def stream(args) -> None:
    run, _scorer, vectors, wrapper = _context(args)
    import torch

    tag = args.engine
    tokenizer = wrapper.model.speech_tokenizer
    out = []
    for label, row, non_streaming in (
        ("vector", {"text": T_NARRATION, "vector": vectors["jakob"]}, True),
        ("vector_textstream", {"text": T_NARRATION, "vector": vectors["jakob"]}, False),
        ("design", {"text": T_NARRATION, "instruct": BRIEFS["m_40"]}, True),
    ):
        for repeat in range(3):
            control = lab.Control(tap=True)
            result = lab.generate(wrapper, [row], seed=args.seed + repeat, control=control, non_streaming=non_streaming)
            times = [t - result["started"] for t in control.frame_times]
            codes = result["codes"][0]
            packet = codes[:4]
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            first, _sr = tokenizer.decode([{"audio_codes": packet}])
            torch.cuda.synchronize()
            packet_decode = time.perf_counter() - t0
            full, _ = tokenizer.decode([{"audio_codes": codes}])
            n = min(len(first[0]), len(full[0]))
            gaps = [b - a for a, b in itertools.pairwise(times)]
            entry = {"case": label, "repeat": repeat, "frames": int(codes.shape[0]), "first_frame_ms": round(1000 * times[0], 1),
                     "packet4_ready_ms": round(1000 * times[3], 1), "packet4_decode_ms": round(1000 * packet_decode, 1),
                     "ttfa_ms": round(1000 * (times[3] + packet_decode), 1),
                     "ms_per_frame_steady": round(1000 * lab.median(gaps), 1), "frame_ms_p95": round(1000 * sorted(gaps)[int(0.95 * len(gaps))], 1),
                     "realtime_factor": round(lab.median(gaps) * lab.FRAME_HZ, 2),
                     "packet_vs_full_max_abs": round(float(abs(first[0][:n] - full[0][:n]).max()), 4)}
            out.append(entry)
            print(json.dumps(entry), flush=True)
    (run.dir / f"h18-stream-{tag}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def streamdemo(args) -> None:
    """H18 end to end in the harness: audio chunks are decoded and handed out while the Talker is still generating.

    Packets of ``packet`` frames are decoded with a bounded left context (fixed
    tensor shapes, warmed once, so no MIOpen search can stall playback). Reports
    time to first audio, the worst lateness against a real-time playback clock
    and how far the streamed waveform is from the one-shot decode.
    """
    run, _scorer, vectors, wrapper = _context(args)
    import numpy as np
    import torch

    tag = args.engine
    tokenizer = wrapper.model.speech_tokenizer
    samples_per_frame = 1920  # 24 kHz / 12.5 Hz

    def decode(codes):
        wavs, sr = tokenizer.decode([{"audio_codes": codes}])
        return wavs[0], sr

    out = []
    rows = {"vector": {"text": T_NARRATION + " " + T_DIALOG, "vector": vectors["jakob"]},
            "design": {"text": T_NARRATION + " " + T_DIALOG, "instruct": BRIEFS["m_40"]}}
    for packet, context in ((4, 8), (4, 24), (8, 8)):
        for length in range(packet, packet + context + 1, packet):  # warm every decode shape used below
            decode(torch.randint(0, 2048, (length, 16), device="cuda"))
        for case, row in rows.items():
            frames: list = []
            chunks: list = []
            arrivals: list[float] = []
            state = {"sent": 0}

            def emit(final: bool = False, frames=frames, chunks=chunks, arrivals=arrivals, state=state, packet=packet, context=context):
                start, end = state["sent"], len(frames)
                ctx = min(context, start)
                block = frames[start - ctx : end]
                keep = end - start
                if final and keep < packet:  # pad the tail to the warmed shape
                    block = block + [frames[-1]] * (packet - keep)
                wav, _ = decode(torch.stack(block))
                chunks.append(wav[ctx * samples_per_frame : (ctx + keep) * samples_per_frame])
                arrivals.append(time.perf_counter())
                state["sent"] = end

            def on_frame(_step, codes, frames=frames, state=state, packet=packet, emit=emit):
                frames.append(codes[0].clone())
                if len(frames) - state["sent"] >= packet:
                    emit()

            result = lab.generate(wrapper, [row], seed=args.seed, control=lab.Control(on_frame=on_frame))
            if state["sent"] < len(frames):
                emit(final=True)
            finished = time.perf_counter()
            streamed = np.concatenate(chunks)
            full, sr = decode(result["codes"][0])
            n = min(len(streamed), len(full))
            error = streamed[:n] - full[:n]
            played = np.cumsum([0] + [len(c) for c in chunks[:-1]]) / sr
            lateness = [arrival - (arrivals[0] + offset) for arrival, offset in zip(arrivals, played, strict=True)]
            entry = {"engine": tag, "case": case, "packet_frames": packet, "context_frames": context, "frames": len(frames),
                     "audio_s": round(len(streamed) / sr, 2), "ttfa_ms": round(1000 * (arrivals[0] - result["started"]), 1),
                     "total_s": round(finished - result["started"], 2),
                     "realtime_factor": round((finished - result["started"]) / (len(streamed) / sr), 3),
                     "max_lateness_ms": round(1000 * float(max(lateness)), 1), "underruns": int(sum(value > 0 for value in lateness)),
                     "stream_vs_full_max_abs": round(float(np.abs(error).max()), 4),
                     "stream_vs_full_snr_db": round(float(10 * np.log10((full[:n] ** 2).mean() / max((error ** 2).mean(), 1e-12))), 1),
                     "codes_match": bool(torch.equal(torch.stack(frames), result["codes"][0]))}
            out.append(entry)
            print(json.dumps(entry), flush=True)
            if (packet, context) == (4, 8):
                run.add("H18", f"{tag}_streamed_p{packet}c{context}", case, streamed, sr, text=row["text"], instruct=row.get("instruct"))
                run.add("H18", f"{tag}_oneshot", case, full, sr, text=row["text"], instruct=row.get("instruct"))
    run.save()
    (run.dir / f"h18-streamdemo-{tag}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    scorer = lab.Scorer()
    lab.evaluate_run(run, scorer, lab.Asr(), torch.load(run.dir / "reference_vectors.pt"))
    take_vectors = torch.load(run.dir / "take_vectors.pt")
    by_id = {r["id"]: r for r in run.records}
    for row in run.records:
        if row.get("pair") in take_vectors:
            row["preview_identity"] = scorer.similarity(take_vectors[row["id"]], take_vectors[row["pair"]])
            row["preview_gender_agrees"] = (row["gender_score"] > 0) == (by_id[row["pair"]]["gender_score"] > 0)
    run.save()
    groups: dict[str, list[dict]] = {}
    for row in run.records:
        groups.setdefault(f"{row['experiment']}|{row['variant']}", []).append(row)
    summary = {}
    for key, rows in sorted(groups.items()):
        summary[key] = {"n": len(rows), "wer_max": max(r["wer"] for r in rows), "identity": lab.median(r.get("identity") for r in rows),
                        "per_voice": {r["voice"] + str(r["take"]): {"id": r.get("identity"), "f0": r.get("f0_median"),
                                                                    "f0_iqr": r.get("f0_iqr"), "rms": r.get("rms_db_mean"),
                                                                    "voiced": r.get("voiced_ratio"), "flat": r.get("flatness"),
                                                                    "dur": r["duration_s"], "wer": r["wer"],
                                                                    "gender": r["gender_score"], "prev_id": r.get("preview_identity"),
                                                                    "prev_gender": r.get("preview_gender_agrees")} for r in rows}}
        print(key, json.dumps(summary[key]), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Sampling control: guidance (H30/H31), previews (H21)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["cfg", "preview", "stream", "streamdemo", "evaluate"])
    parser.add_argument("--engine", default="hybrid")
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2311)
    parser.add_argument("--preview-frames", type=int, default=25)
    parser.add_argument("--predictor", default="upstream", choices=["upstream", "fast", "graph", "full-graph"],
                        help="CodePredictor implementation (production graph modes are reused unchanged)")
    args = parser.parse_args()
    {"cfg": cfg, "preview": preview, "stream": stream, "streamdemo": streamdemo, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
