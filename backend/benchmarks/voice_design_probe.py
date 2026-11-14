"""VoiceDesign controllability probe (Hypothesis C/E).

Questions: does age render (40s vs 60s vs 80s)? Does a Bavarian accent come
from the description, from the script, or both? Do long descriptions (>500
chars) add control or hurt? English vs German instructions? Does the graph
CodePredictor change voice diversity versus upstream?

Each condition renders ``--takes`` rows of the same (instruct, text) as one
tensor batch (= one Studio round). Outputs go to the ignored
``backend/tests/results/expressive/<run>/``; ``evaluate`` reuses the probe
evaluator in expressive_clone_probe (speaker similarity is computed between
takes, not against a reference).

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.voice_design_probe generate
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.voice_design_probe evaluate --run <dir>
"""

from __future__ import annotations

import argparse
import html
import itertools
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"

TEXT_STANDARD = (
    "Heute Morgen lag dichter Nebel über dem Tal. Ich habe meinen Kaffee genommen, mich ans Fenster gesetzt "
    "und einfach zugeschaut, wie die Sonne langsam durchkommt. Manchmal braucht man gar nicht mehr."
)
TEXT_BAVARIAN = (
    "Servus miteinand! Heit in da Fruah is a dicker Nebel überm Tal glegn. I hob mein Kaffee gnumma, hob mi "
    "ans Fensta gsetzt und hob oafach zuagschaut, wia d'Sonn langsam durchkimmt. Mehra brauchts ned."
)

AGE_ACOUSTIC_68 = (
    "A man in his late sixties, about 68 years old, native German speaker. Aged voice: thinner and slightly rough, "
    "gravelly timbre, less breath support, slower tempo, a slight tremor, lower energy."
)
BAVARIAN_DETAILED = (
    "A hearty man in his fifties from Upper Bavaria, speaking German with a strong Bavarian accent: rolled r, "
    "broad open vowels, diphthongs like 'oa', relaxed melodic rhythm. Warm, chesty voice, humorous."
)
LONG_FEMALE = (
    "A woman in her early thirties, native German speaker from Hamburg with clear standard pronunciation. "
    "Her voice sits in a warm mid-low register, slightly husky with a soft breathy edge on phrase endings, and "
    "a gentle chest resonance that makes her sound close to the microphone. She speaks at a calm, unhurried "
    "pace with natural pauses after each thought, never rushing, and lets sentences fall gently at the end. "
    "Her articulation is precise but relaxed, consonants crisp, vowels open. Emotionally she is composed and "
    "quietly amused, with a faint smile audible in her voice, curious about small everyday details, never "
    "theatrical. She sounds like the host of a late-evening radio show for thoughtful listeners: intimate, "
    "trustworthy, observant, a little melancholic, with dry understatement rather than jokes. Loudness is "
    "moderate and steady; she does not shout or whisper."
)
MEDIUM_FEMALE = (
    "A woman in her early thirties, native German speaker, warm mid-low voice, slightly husky and breathy, calm "
    "unhurried pace with natural pauses, quietly amused and observant, like a late-evening radio host."
)

# Each condition: key, instruct, text, CodePredictor mode.
CONDITIONS = [
    ("age40_short", "A German man in his forties.", TEXT_STANDARD, "upstream"),
    ("age65_short", "A German man in his sixties.", TEXT_STANDARD, "upstream"),
    ("age68_acoustic", AGE_ACOUSTIC_68, TEXT_STANDARD, "upstream"),
    ("age85_acoustic", "A very old man, about 85, native German speaker. Frail, thin and quavering voice, audible breaths, very slow and hesitant speech.", TEXT_STANDARD, "upstream"),
    ("age68_german_instruct", "Ein deutscher Mann Ende sechzig, etwa 68 Jahre alt. Alte, dünne, leicht raue und brüchige Stimme, wenig Atemstütze, langsames Tempo, leichtes Zittern.", TEXT_STANDARD, "upstream"),
    ("age68_acoustic_graph", AGE_ACOUSTIC_68, TEXT_STANDARD, "graph"),
    ("bav_short_std", "A man from Bavaria with a strong Bavarian accent.", TEXT_STANDARD, "upstream"),
    ("bav_detailed_std", BAVARIAN_DETAILED, TEXT_STANDARD, "upstream"),
    ("bav_detailed_bavscript", BAVARIAN_DETAILED, TEXT_BAVARIAN, "upstream"),
    ("bav_german_bavscript", "Ein gemütlicher Mann aus Oberbayern in seinen Fünfzigern mit starkem bairischem Dialekt, rollendes R, breite Vokale, warme Stimme.", TEXT_BAVARIAN, "upstream"),
    ("plain_bavscript", "A man in his fifties, warm chesty voice, relaxed and humorous.", TEXT_BAVARIAN, "upstream"),
    ("len_short", "A calm, slightly husky woman in her thirties.", TEXT_STANDARD, "upstream"),
    ("len_medium", MEDIUM_FEMALE, TEXT_STANDARD, "upstream"),
    ("len_long", LONG_FEMALE, TEXT_STANDARD, "upstream"),
]


def generate(args: argparse.Namespace) -> Path:
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    sys.path.insert(0, str(REPO))
    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_optimizations import configure_qwen_code_predictor

    run_dir = RESULTS / (args.name or datetime.now().strftime("%Y%m%d-%H%M%S-hypC"))
    (run_dir / "wav").mkdir(parents=True, exist_ok=True)
    model = Qwen3TTSModel.from_pretrained(
        "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        device_map="cuda",
        torch_dtype=torch.bfloat16,
        attn_implementation="sdpa",
        cache_dir=os.environ["HF_HUB_CACHE"],
    )
    model.generate_voice_design(text="Ein kurzer Aufwärmsatz für das Modell.", instruct="A calm man.", language="german")
    records = []
    current_mode = None
    conditions = [c for c in CONDITIONS if not args.only or c[0] in args.only]
    if args.modes:
        # Paired mode comparison: every selected condition once per mode.
        conditions = [(f"{key}@{mode}", instruct, text, mode) for mode in args.modes for key, instruct, text, _ in conditions]
    for key, instruct, text, mode in conditions:
        if mode != current_mode:
            status = configure_qwen_code_predictor(model, mode)
            current_mode = mode
            print("mode", mode, "->", status.selected, flush=True)
        texts = [text] * args.takes
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        torch.cuda.synchronize()
        started = time.perf_counter()
        wavs, sr = model.generate_voice_design(
            text=texts,
            instruct=[instruct] * args.takes,
            language=["german"] * args.takes,
            max_new_tokens=qwen_frame_budget(texts),
        )
        torch.cuda.synchronize()
        wall = time.perf_counter() - started
        frames = sum(round(len(w) / sr * 12.5) for w in wavs)
        print(f"{key}: {wall:.1f}s {1000 * wall / max(1, frames):.1f} ms/frame", flush=True)
        for index, wav in enumerate(wavs):
            rid = f"{key}-{index}"
            sf.write(str(run_dir / "wav" / f"{rid}.wav"), wav, sr)
            records.append({
                "id": rid, "condition": key, "take": index, "instruct": instruct, "instruct_chars": len(instruct),
                "text": text, "mode": mode, "wav": f"wav/{rid}.wav", "duration_s": round(len(wav) / sr, 3),
                "batch_ms_per_frame": round(1000 * wall / max(1, frames), 2),
            })
    (run_dir / "records.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "meta.json").write_text(json.dumps({
        "created": datetime.now().isoformat(timespec="seconds"), "torch": torch.__version__,
        "hip": getattr(torch.version, "hip", None), "device": torch.cuda.get_device_name(0),
        "seed": args.seed, "takes": args.takes, "dtype": "bf16", "attention": "sdpa",
    }, indent=2), encoding="utf-8")
    print(run_dir)
    return run_dir


def evaluate(args: argparse.Namespace) -> None:
    import soundfile as sf

    sys.path.insert(0, str(REPO))
    from backend.backends.qwen_speaker import QwenSpeakerEncoder, speaker_similarity
    from backend.benchmarks.expressive_clone_probe import _prosody
    from backend.benchmarks.voice_design_http import _transcribe, waveform_checks, word_error_rate

    run_dir = Path(args.run)
    records = json.loads((run_dir / "records.json").read_text(encoding="utf-8"))
    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    encoder = QwenSpeakerEncoder(checkpoint, device="cpu")
    vectors = {}
    for row in records:
        wav, sr = sf.read(str(run_dir / row["wav"]), dtype="float32")
        vectors[row["id"]] = encoder.embed((wav, sr))
        row.update(_prosody(wav, sr))
        row["waveform_passed"] = waveform_checks(wav, sr)["passed"]
        row["chars_per_s"] = round(len(row["text"]) / max(0.1, row["duration_s"]), 1)
        if not args.skip_asr:
            hyp = _transcribe(args.base_url, (run_dir / row["wav"]).read_bytes(), "de", args.asr_model)
            row["asr"] = hyp
            row["wer"] = round(word_error_rate(row["text"], hyp), 3)
        print(row["id"], row.get("f0_median"), row.get("wer"), flush=True)

    by_condition: dict[str, list[dict]] = {}
    for row in records:
        by_condition.setdefault(row["condition"], []).append(row)
    summary = {}
    centroids = {}
    import torch

    for key, rows in by_condition.items():
        ids = [r["id"] for r in rows]
        pairs = [speaker_similarity(vectors[a], vectors[b]) for a, b in itertools.combinations(ids, 2)]
        centroids[key] = torch.stack([vectors[i] for i in ids]).mean(0)
        def med(field, rows=rows):
            vals = [r[field] for r in rows if r.get(field) is not None]
            return round(statistics.median(vals), 3) if vals else None
        summary[key] = {
            "instruct_chars": rows[0]["instruct_chars"],
            "within_similarity_median": round(statistics.median(pairs), 4) if pairs else None,
            "f0_median": med("f0_median"), "f0_iqr": med("f0_iqr"), "chars_per_s": med("chars_per_s"),
            "duration_s": med("duration_s"), "wer_median": med("wer"),
            "wer_max": max((r["wer"] for r in rows if r.get("wer") is not None), default=None),
            "ms_per_frame": rows[0]["batch_ms_per_frame"],
        }
    keys = list(centroids)
    between = {f"{a}~{b}": round(speaker_similarity(centroids[a], centroids[b]), 4) for a, b in itertools.combinations(keys, 2)}
    (run_dir / "records.eval.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({"conditions": summary, "centroid_similarity": between}, indent=2), encoding="utf-8")
    write_listening_page(run_dir, records)
    print(json.dumps(summary, indent=2))


def write_listening_page(run_dir: Path, records: list[dict]) -> None:
    from backend.benchmarks.listen_page import DOWNLOAD_CSS, audio_cell, begin_page, download_name

    begin_page(run_dir)
    by_condition: dict[str, list[dict]] = {}
    for row in records:
        by_condition.setdefault(row["condition"], []).append(row)
    parts = ["<!doctype html><meta charset=utf-8><title>VoiceDesign probe</title><style>body{font:14px system-ui;margin:24px}"
             "td{padding:4px 8px;border-bottom:1px solid #ddd;vertical-align:top}audio{width:240px}" + DOWNLOAD_CSS
             + "</style><h1>VoiceDesign probe</h1>"]
    for key, rows in by_condition.items():
        text_type = "bavarian script" if rows[0]["text"] == TEXT_BAVARIAN else "standard script"
        parts.append(f"<h2>{html.escape(key)}</h2><p><b>instruct ({rows[0]['instruct_chars']} chars):</b> "
                     f"{html.escape(rows[0]['instruct'])}</p><p><i>{html.escape(rows[0]['text'])}</i></p><table><tr>")
        for r in rows:
            name = download_name(f"VoiceDesign take {r['take'] + 1}", key, r["instruct"], text_type)
            parts.append(f"<td>{audio_cell(r['wav'], name)}<br>F0 {r.get('f0_median')} · {r['duration_s']} s · "
                         f"WER {r.get('wer', '')}</td>")
        parts.append("</tr></table>")
    (run_dir / "listen.html").write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--takes", type=int, default=4)
    g.add_argument("--seed", type=int, default=2026)
    g.add_argument("--name")
    g.add_argument("--only", nargs="*")
    g.add_argument("--modes", nargs="*", help="render every selected condition in each of these CodePredictor modes")
    e = sub.add_parser("evaluate")
    e.add_argument("--run", required=True)
    e.add_argument("--base-url", default="http://127.0.0.1:17493")
    e.add_argument("--asr-model", default="small")
    e.add_argument("--skip-asr", action="store_true")
    args = parser.parse_args()
    generate(args) if args.command == "generate" else evaluate(args)


if __name__ == "__main__":
    main()
