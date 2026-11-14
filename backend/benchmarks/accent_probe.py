"""Can a delivery instruct remove a built-in speaker's foreign accent?

Renders CustomVoice's English speakers (Aiden, Ryan) on German texts with and
without accent instructions, plus a German cloned voice as native control.
Whisper WER is only a weak proxy for accent; the listening page is the result.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.accent_probe generate --control-profile f58db882
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.accent_probe evaluate --run <dir>
"""

from __future__ import annotations

import argparse
import html
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"

TEXTS = [
    "Gestern war ich auf dem Wochenmarkt. Zwischen Äpfeln, Kürbissen und frischem Brot habe ich zufällig meine alte Lehrerin getroffen.",
    "Bitte überprüfen Sie zuerst die Verbindung. Wenn die Anzeige grün leuchtet, drücken Sie zweimal kurz auf den Schalter.",
    "Das Eichhörnchen sprang über die Mauer, schnappte sich die Nuss und verschwand blitzschnell im dichten Gebüsch.",
]
INSTRUCTS = {
    "none": None,
    "en_native": "Speak German like a native German speaker, with clear standard High German pronunciation and no English accent.",
    "en_phonetic": (
        "A native German speaker. Pronounce every word the German way: crisp consonants, a uvular German r, "
        "pure monophthong vowels, clear umlauts, no American r and no English diphthongs."
    ),
    "de_native": "Sprich wie ein deutscher Muttersprachler, akzentfreies Hochdeutsch.",
}


def generate(args: argparse.Namespace) -> Path:
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    sys.path.insert(0, str(REPO))
    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import (
        QwenSpeakerEncoder,
        generate_with_speaker_embeddings,
        native_speaker_embedding,
    )
    from backend.benchmarks.expressive_clone_probe import resolve_references
    from backend.utils.windows_scheduling import configure_windows_scheduling

    configure_windows_scheduling()
    run_dir = RESULTS / (args.name or datetime.now().strftime("%Y%m%d-%H%M%S-accent"))
    (run_dir / "wav").mkdir(parents=True, exist_ok=True)
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    vectors = {"aiden": native_speaker_embedding(cv, "aiden"), "ryan": native_speaker_embedding(cv, "ryan")}
    if args.control_profile:
        ref = resolve_references(args.base_url, [args.control_profile])[0]
        checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
        vectors["german_clone"] = QwenSpeakerEncoder(checkpoint, device="cuda").embed(ref.audio)
    rows = []
    for speaker in ("aiden", "ryan"):
        for key in INSTRUCTS if speaker == "aiden" else ("none", "en_native"):
            for index, text in enumerate(TEXTS):
                rows.append({"speaker": speaker, "instruct_key": key, "text_index": index, "text": text})
    if "german_clone" in vectors:
        rows += [{"speaker": "german_clone", "instruct_key": "none", "text_index": i, "text": t} for i, t in enumerate(TEXTS)]
    records = []
    for start in range(0, len(rows), 4):
        chunk = rows[start : start + 4]
        texts = [r["text"] for r in chunk]
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        torch.cuda.synchronize()
        t = time.perf_counter()
        wavs, sr = generate_with_speaker_embeddings(
            cv, texts, [vectors[r["speaker"]] for r in chunk], ["german"] * len(chunk),
            [INSTRUCTS[r["instruct_key"]] for r in chunk], max_new_tokens=qwen_frame_budget(texts),
        )
        torch.cuda.synchronize()
        wall = time.perf_counter() - t
        for offset, (row, wav) in enumerate(zip(chunk, wavs, strict=True)):
            rid = f"{row['speaker']}-{row['instruct_key']}-{row['text_index']}"
            sf.write(str(run_dir / "wav" / f"{rid}.wav"), wav, sr)
            records.append({**row, "id": rid, "wav": f"wav/{rid}.wav", "duration_s": round(len(wav) / sr, 2), "batch_wall_s": round(wall, 1), "batch_row": offset})
        print(f"batch {start // 4}: {wall:.1f}s", flush=True)
    (run_dir / "records.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "meta.json").write_text(json.dumps({"created": datetime.now().isoformat(timespec="seconds"), "seed": args.seed,
        "torch": torch.__version__, "hip": getattr(torch.version, "hip", None), "instructs": INSTRUCTS}, indent=2), encoding="utf-8")
    print(run_dir)
    return run_dir


def evaluate(args: argparse.Namespace) -> None:
    sys.path.insert(0, str(REPO))
    from backend.benchmarks.voice_design_http import _transcribe, word_error_rate

    run_dir = Path(args.run)
    records = json.loads((run_dir / "records.json").read_text(encoding="utf-8"))
    for row in records:
        hyp = _transcribe(args.base_url, (run_dir / row["wav"]).read_bytes(), "de", args.asr_model)
        row["asr"] = hyp
        row["wer"] = round(word_error_rate(row["text"], hyp), 3)
        row["chars_per_s"] = round(len(row["text"]) / max(0.1, row["duration_s"]), 1)
    groups: dict[str, list[dict]] = {}
    for row in records:
        groups.setdefault(f"{row['speaker']}:{row['instruct_key']}", []).append(row)
    summary = {
        key: {"n": len(rows), "wer_median": round(statistics.median(r["wer"] for r in rows), 3),
              "wer_max": max(r["wer"] for r in rows), "chars_per_s": round(statistics.median(r["chars_per_s"] for r in rows), 1)}
        for key, rows in groups.items()
    }
    (run_dir / "records.eval.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_listening_page(run_dir, records)
    print(json.dumps(summary, indent=2))


SPEAKER_NAMES = {"aiden": "Aiden", "ryan": "Ryan", "german_clone": "German clone"}


def write_listening_page(run_dir: Path, records: list[dict]) -> None:
    from backend.benchmarks.listen_page import DOWNLOAD_CSS, audio_cell, begin_page, download_name

    begin_page(run_dir)
    groups: dict[str, list[dict]] = {}
    for row in records:
        groups.setdefault(f"{row['speaker']}:{row['instruct_key']}", []).append(row)
    parts = ["<!doctype html><meta charset=utf-8><title>Accent probe</title><style>body{font:14px system-ui;margin:24px}"
             "td{padding:4px 8px;vertical-align:top}audio{width:220px}" + DOWNLOAD_CSS + "</style>",
             "<h1>Accent probe: CustomVoice English speakers on German</h1><table><tr><th>speaker / instruct</th>"
             "<th>text 1</th><th>text 2</th><th>text 3</th></tr>"]
    for key, rows in groups.items():
        instruct = INSTRUCTS.get(rows[0]["instruct_key"]) or "-"
        cells = "".join(
            f"<td>{audio_cell(r['wav'], download_name(SPEAKER_NAMES.get(r['speaker'], r['speaker']), r['instruct_key'], INSTRUCTS.get(r['instruct_key']), f'text {r["text_index"] + 1}'))}"
            f"<br>WER {r.get('wer', '')}</td>"
            for r in sorted(rows, key=lambda r: r["text_index"])
        )
        parts.append(f"<tr><td><b>{html.escape(key)}</b><br><small>{html.escape(instruct)}</small></td>{cells}</tr>")
    parts.append("</table>")
    (run_dir / "listen.html").write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--control-profile", help="cloned German profile id prefix used as native control")
    g.add_argument("--base-url", default="http://127.0.0.1:17493")
    g.add_argument("--seed", type=int, default=31)
    g.add_argument("--name")
    e = sub.add_parser("evaluate")
    e.add_argument("--run", required=True)
    e.add_argument("--base-url", default="http://127.0.0.1:17493")
    e.add_argument("--asr-model", default="small")
    args = parser.parse_args()
    generate(args) if args.command == "generate" else evaluate(args)


if __name__ == "__main__":
    main()
