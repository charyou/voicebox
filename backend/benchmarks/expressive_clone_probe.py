"""Expressive-cloning probe: Base ICL vs x-vector vs CustomVoice(+embedding).

Research harness for LEARNINGS (Hypothesis A/B). Two phases so the GPU is
owned by one process at a time:

``generate``  standalone ROCm process; loads Qwen Base 1.7B + CustomVoice 1.7B
              and renders a matrix of conditions per reference voice.
``evaluate``  CPU speaker encoder + server Whisper (``/transcribe``) for WER,
              speaker similarity, prosody statistics; writes JSON/CSV/Markdown
              and an unlabeled-friendly HTML listening page.

Reference voices are resolved from a running Voicebox server by profile-id
prefix (cloned profiles only). Outputs go to the ignored
``backend/tests/results/expressive/<run>/`` tree.

Example::

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.expressive_clone_probe generate \\
        --profiles 55837816 658fcad1 80d8ff5a 25cf7c25
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.expressive_clone_probe evaluate --run <dir>
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
DEFAULT_BASE_URL = "http://127.0.0.1:17493"

TEXTS_DE = {
    "narration": (
        "Am Rand der alten Stadt steht ein kleines Observatorium. Jede Nacht notiert dort jemand "
        "geduldig, welche Sterne heller werden und welche langsam verschwinden."
    ),
    "excited": (
        "Moment mal. Das kann doch nicht wahr sein! Wir haben tatsächlich ein Signal empfangen, nach "
        "all den Jahren. Ich bekomme gerade richtig Gänsehaut."
    ),
    "dry": (
        "Natürlich hat der Drucker genau dann gestreikt, als die Präsentation begann. Man könnte fast "
        "meinen, er hätte einen eigenen Sinn für Dramatik."
    ),
}

TEXTS_EN = {
    "narration": (
        "At the edge of the old town stands a small observatory. Every night someone patiently records which "
        "stars grow brighter and which slowly disappear."
    ),
    "excited": (
        "Wait a moment. This cannot be true! We have actually received a signal, after all these years. "
        "I am getting goosebumps right now."
    ),
    "dry": (
        "Naturally the printer gave up exactly when the presentation began. One might almost think it had "
        "its own sense of drama."
    ),
}
TEXTS = {"de": TEXTS_DE, "en": TEXTS_EN}
LANGUAGE_NAMES = {"de": "German", "en": "English"}

INSTRUCTS = {
    "joy_en": "Speak with growing excitement and joy, energetic, bright and fast.",
    "sad_en": "Speak in a sad, quiet voice, slow and heavy, close to tears.",
    "ironic_en": "Speak in a dry, ironic, deadpan tone, unimpressed.",
    "whisper_en": "Whisper softly and secretively, very quiet and breathy.",
    "angry_en": "Speak angrily, loud, sharp and tense.",
    "joy_de": "Sprich mit wachsender Begeisterung, lebhaft, strahlend und schnell.",
}

NATIVE_CONTROLS = ("ryan", "aiden")


@dataclass
class Reference:
    key: str
    name: str
    audio: Path
    transcript: str
    language: str


def _http_json(base: str, path: str) -> Any:
    import urllib.request

    with urllib.request.urlopen(f"{base}{path}", timeout=30) as response:
        return json.loads(response.read())


def resolve_references(base: str, prefixes: list[str]) -> list[Reference]:
    data_dir = Path(os.environ.get("APPDATA", "")) / "sh.voicebox.app"
    profiles = _http_json(base, "/profiles")
    refs: list[Reference] = []
    for prefix in prefixes:
        match = [p for p in profiles if p["id"].startswith(prefix)]
        if len(match) != 1:
            raise SystemExit(f"profile prefix {prefix!r} matched {len(match)} profiles")
        profile = match[0]
        if (profile.get("voice_type") or "cloned") != "cloned":
            raise SystemExit(f"{profile['name']} is not a cloned profile")
        samples = _http_json(base, f"/profiles/{profile['id']}/samples")
        if not samples:
            raise SystemExit(f"{profile['name']} has no samples")
        sample = samples[0]
        audio = Path(sample["audio_path"])
        if not audio.is_absolute():
            audio = data_dir / audio
        refs.append(
            Reference(
                key=prefix,
                name=profile["name"],
                audio=audio,
                transcript=sample["reference_text"],
                language=profile.get("language") or "de",
            )
        )
    return refs


def _rows_for(refs: list[Reference], natives: tuple[str, ...] = NATIVE_CONTROLS) -> list[dict]:
    """The condition matrix. Every row is one synthesized clip."""
    rows: list[dict] = []
    for ref in refs:
        for text_key in TEXTS_DE:
            for condition in ("base_icl", "base_xvec", "cv_xvec"):
                rows.append({"voice": ref.key, "condition": condition, "text_key": text_key, "instruct_key": None})
        for instruct_key in INSTRUCTS:
            text_key = "dry" if instruct_key.startswith("ironic") else "excited"
            rows.append({"voice": ref.key, "condition": "cv_xvec", "text_key": text_key, "instruct_key": instruct_key})
    for speaker in natives:
        for text_key in TEXTS_DE:
            rows.append({"voice": speaker, "condition": "cv_native", "text_key": text_key, "instruct_key": None})
        for instruct_key in INSTRUCTS:
            text_key = "dry" if instruct_key.startswith("ironic") else "excited"
            rows.append({"voice": speaker, "condition": "cv_native", "text_key": text_key, "instruct_key": instruct_key})
    for index, row in enumerate(rows):
        row["id"] = f"r{index:03d}"
    return rows


def _sync() -> None:
    import torch

    if torch.cuda.is_available():
        torch.cuda.synchronize()


def generate(args: argparse.Namespace) -> Path:
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    sys.path.insert(0, str(REPO))
    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import (
        generate_with_speaker_embeddings,
        native_speaker_embedding,
    )
    from backend.utils.windows_scheduling import configure_windows_scheduling

    configure_windows_scheduling()  # same process conditions as the server (L-2026-11-17)
    refs = resolve_references(args.base_url, args.profiles)
    run_dir = RESULTS / (args.name or datetime.now().strftime("%Y%m%d-%H%M%S-hypA"))
    (run_dir / "wav").mkdir(parents=True, exist_ok=True)
    texts_for = TEXTS[args.language]
    rows = _rows_for(refs)
    if args.limit:
        rows = rows[: args.limit]

    load_kwargs = {
        "device_map": "cuda",
        "torch_dtype": torch.bfloat16,
        "attn_implementation": "sdpa",
        "cache_dir": os.environ["HF_HUB_CACHE"],
    }
    t0 = time.perf_counter()
    base = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-Base", **load_kwargs)
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", **load_kwargs)
    _sync()
    load_s = time.perf_counter() - t0

    # Prepared voices: full ICL prompt items and x-vector-only items (same encoder pass).
    prompts: dict[str, dict] = {}
    for ref in refs:
        icl = base.create_voice_clone_prompt(ref_audio=str(ref.audio), ref_text=ref.transcript)
        xv = base.create_voice_clone_prompt(ref_audio=str(ref.audio), x_vector_only_mode=True)
        prompts[ref.key] = {"icl": icl[0], "xvec": xv[0], "embedding": xv[0].ref_spk_embedding.detach().float().cpu()}
    natives = {name: native_speaker_embedding(cv, name) for name in NATIVE_CONTROLS}

    embeddings_meta = {
        key: {"norm": float(p["embedding"].norm()), "dim": int(p["embedding"].numel())} for key, p in prompts.items()
    }
    embeddings_meta.update(
        {f"native:{k}": {"norm": float(v.norm()), "dim": int(v.numel())} for k, v in natives.items()}
    )
    torch.save(
        {"refs": {k: p["embedding"] for k, p in prompts.items()}, "natives": natives},
        run_dir / "embeddings.pt",
    )

    # Warmup (unmeasured) on each model.
    language = LANGUAGE_NAMES[args.language]
    base.generate_voice_clone(text="Ein kurzer Aufwärmsatz.", language=language, voice_clone_prompt=[prompts[refs[0].key]["icl"]])
    generate_with_speaker_embeddings(cv, ["Ein kurzer Aufwärmsatz."], [natives["ryan"]], [language])

    # Group rows into batches of identical (model, condition) so timings are per mode.
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["condition"], []).append(row)

    records: list[dict] = []
    for condition, group in groups.items():
        for start in range(0, len(group), args.batch):
            chunk = group[start : start + args.batch]
            texts = [texts_for[r["text_key"]] for r in chunk]
            languages = [language] * len(chunk)
            torch.manual_seed(args.seed)
            torch.cuda.manual_seed_all(args.seed)
            cap = qwen_frame_budget(texts)
            _sync()
            t = time.perf_counter()
            if condition == "base_icl":
                wavs, sr = base.generate_voice_clone(
                    text=texts, language=languages, voice_clone_prompt=[prompts[r["voice"]]["icl"] for r in chunk],
                    max_new_tokens=cap,
                )
            elif condition == "base_xvec":
                wavs, sr = base.generate_voice_clone(
                    text=texts, language=languages, voice_clone_prompt=[prompts[r["voice"]]["xvec"] for r in chunk],
                    max_new_tokens=cap,
                )
            else:
                vectors = [
                    natives[r["voice"]] if condition == "cv_native" else prompts[r["voice"]]["embedding"]
                    for r in chunk
                ]
                wavs, sr = generate_with_speaker_embeddings(
                    cv,
                    texts,
                    vectors,
                    languages,
                    [INSTRUCTS[r["instruct_key"]] if r["instruct_key"] else None for r in chunk],
                    max_new_tokens=cap,
                )
            _sync()
            wall = time.perf_counter() - t
            frames = sum(round(len(w) / sr * 12.5) for w in wavs)
            for row, wav in zip(chunk, wavs, strict=True):
                path = run_dir / "wav" / f"{row['id']}.wav"
                sf.write(str(path), wav, sr)
                records.append(
                    {
                        **row,
                        "text": texts_for[row["text_key"]],
                        "instruct": INSTRUCTS.get(row["instruct_key"] or ""),
                        "wav": str(path.relative_to(run_dir)),
                        "duration_s": round(len(wav) / sr, 3),
                        "batch_size": len(chunk),
                        "batch_wall_s": round(wall, 3),
                        "batch_ms_per_frame": round(1000 * wall / max(1, frames), 2),
                        "frame_cap": cap,
                        "hit_frame_cap": round(len(wav) / sr * 12.5) >= cap - 1,
                    }
                )
            print(f"{condition} B{len(chunk)}: {wall:.1f}s, {1000 * wall / max(1, frames):.1f} ms/frame", flush=True)

    meta = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "torch": torch.__version__,
        "hip": getattr(torch.version, "hip", None),
        "device": torch.cuda.get_device_name(0),
        "dtype": "bf16",
        "attention": "sdpa",
        "code_predictor": "upstream",
        "seed": args.seed,
        "language": args.language,
        "batch": args.batch,
        "load_s": round(load_s, 1),
        "peak_allocated_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "references": [
            {"key": r.key, "name": r.name, "language": r.language, "transcript_chars": len(r.transcript)} for r in refs
        ],
        "embeddings": embeddings_meta,
        "instructs": INSTRUCTS,
    }
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "records.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    print(run_dir)
    return run_dir


# ── evaluation ─────────────────────────────────────────────────────────


def _prosody(wav: np.ndarray, sr: int) -> dict:
    import librosa

    y = wav.astype(np.float32)
    f0 = librosa.yin(y, fmin=60, fmax=500, sr=sr, frame_length=2048)
    rms = librosa.feature.rms(y=y)[0]
    voiced = rms > max(1e-4, 0.1 * float(np.median(rms)))
    f0v = f0[: len(voiced)][voiced[: len(f0)]] if len(f0) else f0
    f0v = f0v[(f0v > 60) & (f0v < 500)]
    return {
        "f0_median": round(float(np.median(f0v)), 1) if f0v.size else None,
        "f0_iqr": round(float(np.subtract(*np.percentile(f0v, [75, 25]))), 1) if f0v.size else None,
        "rms_db_mean": round(float(20 * np.log10(np.mean(rms) + 1e-9)), 1),
        "rms_db_std": round(float(np.std(20 * np.log10(rms + 1e-9))), 1),
    }


def evaluate(args: argparse.Namespace) -> None:
    import soundfile as sf
    import torch

    sys.path.insert(0, str(REPO))
    from backend.backends.qwen_speaker import QwenSpeakerEncoder, speaker_similarity
    from backend.benchmarks.voice_design_http import _transcribe, waveform_checks, word_error_rate

    run_dir = Path(args.run)
    records = json.loads((run_dir / "records.json").read_text(encoding="utf-8"))
    language = json.loads((run_dir / "meta.json").read_text(encoding="utf-8")).get("language", "de")
    emb = torch.load(run_dir / "embeddings.pt")
    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    encoder = QwenSpeakerEncoder(checkpoint, device="cpu")
    for row in records:
        path = run_dir / row["wav"]
        wav, sr = sf.read(str(path), dtype="float32")
        vector = encoder.embed((wav, sr))
        target = emb["natives"][row["voice"]] if row["condition"] == "cv_native" else emb["refs"][row["voice"]]
        row["speaker_sim"] = round(speaker_similarity(vector, target), 4)
        row.update(_prosody(wav, sr))
        row["waveform_passed"] = waveform_checks(wav, sr)["passed"]
        row["chars_per_s"] = round(len(row["text"]) / max(0.1, row["duration_s"]), 1)
        if not args.skip_asr:
            hyp = _transcribe(args.base_url, path.read_bytes(), language, args.asr_model)
            row["asr"] = hyp
            row["wer"] = round(word_error_rate(row["text"], hyp), 3)
        print(row["id"], row["voice"], row["condition"], row.get("instruct_key"), row["speaker_sim"], row.get("wer"), flush=True)

    # Native table row vs. encoder embedding of what that row produces: are the spaces aligned?
    alignment = {}
    for name, native in emb["natives"].items():
        outs = [r for r in records if r["voice"] == name and not r["instruct_key"]]
        sims = []
        for r in outs:
            wav, sr = sf.read(str(run_dir / r["wav"]), dtype="float32")
            sims.append(speaker_similarity(encoder.embed((wav, sr)), native))
        alignment[name] = round(statistics.median(sims), 4) if sims else None
    # Standalone encoder (CPU fp32) vs the Base model's own embedding (GPU bf16).
    parity = {}
    for ref in resolve_references(args.base_url, list(emb["refs"])):
        parity[ref.key] = round(speaker_similarity(encoder.embed(ref.audio), emb["refs"][ref.key]), 5)
    cross = {}
    keys = list(emb["refs"])
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            cross[f"{a}~{b}"] = round(speaker_similarity(emb["refs"][a], emb["refs"][b]), 4)

    (run_dir / "records.eval.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    fields = sorted({k for r in records for k in r})
    with (run_dir / "records.eval.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)

    def summarize(selector) -> dict:
        rows = [r for r in records if selector(r)]
        out = {"n": len(rows)}
        for key in ("speaker_sim", "wer", "batch_ms_per_frame", "f0_median", "f0_iqr", "rms_db_mean", "chars_per_s"):
            vals = [r[key] for r in rows if r.get(key) is not None]
            if vals:
                out[key] = round(statistics.median(vals), 3)
        if any(r.get("wer") is not None for r in rows):
            out["wer_max"] = max(r["wer"] for r in rows if r.get("wer") is not None)
        return out

    summary = {
        "by_condition": {
            c: summarize(lambda r, c=c: r["condition"] == c and not r["instruct_key"])
            for c in ("base_icl", "base_xvec", "cv_xvec", "cv_native")
        },
        "by_instruct": {
            f"{c}:{k}": summarize(lambda r, c=c, k=k: r["condition"] == c and r["instruct_key"] == k)
            for c in ("cv_xvec", "cv_native")
            for k in [None, *INSTRUCTS]
        },
        "native_row_vs_output_similarity": alignment,
        "standalone_encoder_parity": parity,
        "reference_cross_similarity": cross,
    }
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _write_listening_page(run_dir, records)
    print(json.dumps(summary, indent=2))


def _voice_names(run_dir: Path) -> dict[str, str]:
    """Profile prefix -> profile name from the run metadata; natives capitalised."""
    try:
        meta = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    names = {ref["key"]: ref["name"] for ref in meta.get("references", [])}
    return names | {native: native.capitalize() for native in NATIVE_CONTROLS}


def _write_listening_page(run_dir: Path, records: list[dict]) -> None:
    from backend.benchmarks.listen_page import DOWNLOAD_CSS, audio_cell, begin_page, download_name

    begin_page(run_dir)
    names = _voice_names(run_dir)
    by_voice: dict[str, list[dict]] = {}
    for r in records:
        by_voice.setdefault(r["voice"], []).append(r)
    parts = [
        "<!doctype html><meta charset=utf-8><title>Expressive cloning probe</title>",
        "<style>body{font:14px system-ui;margin:24px;max-width:1100px}td,th{padding:4px 8px;border-bottom:1px solid #ddd;"
        "vertical-align:top}audio{width:260px}" + DOWNLOAD_CSS + "</style>",
        "<h1>Expressive cloning probe</h1><p>Conditions: base_icl = Base with reference audio + transcript; "
        "base_xvec = Base speaker vector only; cv_xvec = CustomVoice with the cloned speaker vector; cv_native = "
        "built-in CustomVoice speaker.</p>",
    ]
    for voice, rows in by_voice.items():
        parts.append(f"<h2>{html.escape(names.get(voice, voice))}</h2><table><tr><th>condition</th><th>instruct</th><th>text</th>"
                     "<th>audio</th><th>sim</th><th>WER</th><th>F0 med / IQR</th></tr>")
        for r in rows:
            parts.append(
                "<tr>"
                f"<td>{r['condition']}</td><td>{html.escape(r.get('instruct') or '-')}</td><td>{r['text_key']}</td>"
                f"<td>{audio_cell(r['wav'], download_name(names.get(voice, voice), r['condition'], r.get('instruct'), r['text_key']))}</td>"
                f"<td>{r.get('speaker_sim', '')}</td><td>{r.get('wer', '')}</td>"
                f"<td>{r.get('f0_median', '')} / {r.get('f0_iqr', '')}</td></tr>"
            )
        parts.append("</table>")
    (run_dir / "listen.html").write_text("\n".join(parts), encoding="utf-8")


# ── Hypothesis B: blending and baking ────────────────────────────────────


BLEND_TEXT = TEXTS_DE["narration"]
BLEND_WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0)


def blend(args: argparse.Namespace) -> Path:
    """Interpolate speaker vectors of voice pairs, render each mix, bake t=0.5.

    Evaluated in the same run: similarity of every rendering to both endpoint
    vectors (does the mix move smoothly?), and for the baked take how close the
    re-extracted vector stays to the blend it came from.
    """
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    sys.path.insert(0, str(REPO))
    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import (
        QwenSpeakerEncoder,
        blend_speaker_embeddings,
        generate_with_speaker_embeddings,
        native_speaker_embedding,
        speaker_similarity,
    )

    refs = {r.key: r for r in resolve_references(args.base_url, args.profiles)}
    run_dir = RESULTS / (args.name or datetime.now().strftime("%Y%m%d-%H%M%S-hypB"))
    (run_dir / "wav").mkdir(parents=True, exist_ok=True)
    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    encoder = QwenSpeakerEncoder(checkpoint, device="cuda")
    cv = Qwen3TTSModel.from_pretrained(
        "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
        attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"],
    )
    vectors = {key: encoder.embed(ref.audio) for key, ref in refs.items()}
    vectors["ryan"] = native_speaker_embedding(cv, "ryan")
    pairs = [tuple(pair.split("+")) for pair in args.pairs]
    records = []

    def render(label: str, vector, text: str = BLEND_TEXT, instruct: str | None = None) -> tuple[Path, float]:
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        wavs, sr = generate_with_speaker_embeddings(cv, [text], [vector], ["german"], [instruct], max_new_tokens=qwen_frame_budget([text]))
        path = run_dir / "wav" / f"{label}.wav"
        sf.write(str(path), wavs[0], sr)
        return path, len(wavs[0]) / sr

    for a, b in pairs:
        va, vb = vectors[a], vectors[b]
        for t in BLEND_WEIGHTS:
            mixed = blend_speaker_embeddings([va, vb], [1 - t, t])
            label = f"{a}+{b}@{t:.2f}"
            path, duration = render(label, mixed)
            out = encoder.embed(path)
            records.append({
                "pair": f"{a}+{b}", "t": t, "wav": f"wav/{path.name}", "duration_s": round(duration, 2),
                "sim_out_to_a": round(speaker_similarity(out, va), 4), "sim_out_to_b": round(speaker_similarity(out, vb), 4),
                "sim_out_to_blend": round(speaker_similarity(out, mixed), 4), "kind": "blend",
            })
        # Bake: render the 0.5 blend, re-extract, render again from the baked vector.
        half = blend_speaker_embeddings([va, vb], [0.5, 0.5])
        baked_path, _ = render(f"{a}+{b}@bake-source", half, TEXTS_DE["dry"])
        baked = encoder.embed(baked_path)
        path, duration = render(f"{a}+{b}@baked", baked)
        out = encoder.embed(path)
        records.append({
            "pair": f"{a}+{b}", "t": 0.5, "wav": f"wav/{path.name}", "duration_s": round(duration, 2), "kind": "baked",
            "sim_baked_vector_to_blend": round(speaker_similarity(baked, half), 4),
            "sim_out_to_a": round(speaker_similarity(out, va), 4), "sim_out_to_b": round(speaker_similarity(out, vb), 4),
            "sim_out_to_blend": round(speaker_similarity(out, half), 4),
        })
        print(a, b, "done", flush=True)
    cross = {f"{a}~{b}": round(speaker_similarity(vectors[a], vectors[b]), 4) for a, b in pairs}
    (run_dir / "blend.json").write_text(json.dumps({"records": records, "endpoint_similarity": cross,
        "norms": {k: round(float(v.norm()), 2) for k, v in vectors.items()}}, indent=2), encoding="utf-8")
    write_blend_page(run_dir, records)
    print(json.dumps(records, indent=1))
    return run_dir


def write_blend_page(run_dir: Path, records: list[dict]) -> None:
    from backend.benchmarks.listen_page import DOWNLOAD_CSS, audio_cell, begin_page, download_name

    begin_page(run_dir)
    parts = ["<!doctype html><meta charset=utf-8><title>Voice blends</title><style>body{font:14px system-ui;margin:24px}"
             "td{padding:4px 8px;vertical-align:top}" + DOWNLOAD_CSS + "</style><h1>Voice blends</h1><table>"]
    try:  # best effort: show profile names instead of id prefixes
        profiles = _http_json(DEFAULT_BASE_URL, "/profiles")
    except OSError:
        profiles = []

    def label(key: str) -> str:
        match = [p["name"] for p in profiles if p["id"].startswith(key)]
        return match[0] if len(match) == 1 else key.capitalize() if key in NATIVE_CONTROLS else key

    for r in records:
        condition = f"{r['kind']} t{r['t']:.2f}"
        pair = " + ".join(label(key) for key in r["pair"].split("+"))
        cell = audio_cell(r["wav"], download_name(f"blend {pair}", condition, None, "narration"))
        parts.append(f"<tr><td>{html.escape(pair)}</td><td>{condition}</td><td>{cell}</td>"
                     f"<td>→A {r['sim_out_to_a']} · →B {r['sim_out_to_b']} · →mix {r['sim_out_to_blend']}</td></tr>")
    parts.append("</table>")
    (run_dir / "listen.html").write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--profiles", nargs="+", required=True, help="cloned profile id prefixes")
    g.add_argument("--base-url", default=DEFAULT_BASE_URL)
    g.add_argument("--batch", type=int, default=6)
    g.add_argument("--seed", type=int, default=1234)
    g.add_argument("--limit", type=int, default=0)
    g.add_argument("--name")
    g.add_argument("--language", choices=sorted(TEXTS), default="de")
    e = sub.add_parser("evaluate")
    e.add_argument("--run", required=True)
    e.add_argument("--base-url", default=DEFAULT_BASE_URL)
    e.add_argument("--asr-model", default="small")
    e.add_argument("--skip-asr", action="store_true")
    b = sub.add_parser("blend")
    b.add_argument("--profiles", nargs="+", required=True)
    b.add_argument("--pairs", nargs="+", required=True, help="key+key, keys are profile prefixes or 'ryan'")
    b.add_argument("--base-url", default=DEFAULT_BASE_URL)
    b.add_argument("--seed", type=int, default=1234)
    b.add_argument("--name")
    args = parser.parse_args()
    if args.command == "generate":
        generate(args)
    elif args.command == "blend":
        blend(args)
    else:
        evaluate(args)


if __name__ == "__main__":
    main()
