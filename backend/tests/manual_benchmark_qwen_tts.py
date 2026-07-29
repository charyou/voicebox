"""Benchmark a running Voicebox server through its direct WAV endpoint.

This script intentionally exercises the complete HTTP pipeline while avoiding
generation-history writes. Start the server with the desired
``VOICEBOX_QWEN_ATTENTION`` value before each comparison.

Example:
    python backend/tests/manual_benchmark_qwen_tts.py \
        --profile-id PROFILE_ID --label rocm-sdpa --runs 2 --warmup-runs 1
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

DEFAULT_TEXT_FILE = Path(__file__).parent / "fixtures" / "qwen_benchmark_en.txt"


def _post_wav(url: str, payload: dict) -> tuple[bytes, float]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request) as response:
            wav_bytes = response.read()
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Voicebox returned HTTP {error.code}: {detail}") from error
    return wav_bytes, time.perf_counter() - started


def _audio_duration(wav_bytes: bytes) -> float:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
        return wav_file.getnframes() / wav_file.getframerate()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-id", required=True)
    parser.add_argument("--server", default="http://127.0.0.1:17493")
    parser.add_argument("--text-file", type=Path, default=DEFAULT_TEXT_FILE)
    parser.add_argument("--engine", default="qwen")
    parser.add_argument("--model-size", default="1.7B")
    parser.add_argument("--language", default="en")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--warmup-runs", type=int, default=1)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--label", default="benchmark")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    text = args.text_file.read_text(encoding="utf-8").strip()
    payload = {
        "profile_id": args.profile_id,
        "text": text,
        "language": args.language,
        "seed": args.seed,
        "model_size": args.model_size,
        "engine": args.engine,
        "max_chunk_chars": 800,
        "crossfade_ms": 50,
        "normalize": True,
        "effects_chain": [],
    }

    endpoint = f"{args.server.rstrip('/')}/generate/stream"
    for warmup_index in range(args.warmup_runs):
        _, elapsed = _post_wav(endpoint, payload)
        print(f"warmup {warmup_index + 1}/{args.warmup_runs}: {elapsed:.3f}s", flush=True)

    measurements = []
    for run_index in range(args.runs):
        wav_bytes, elapsed = _post_wav(endpoint, payload)
        duration = _audio_duration(wav_bytes)
        measurement = {
            "run": run_index + 1,
            "wall_seconds": round(elapsed, 3),
            "audio_seconds": round(duration, 3),
            "rtf": round(elapsed / duration, 3),
        }
        measurements.append(measurement)
        print(
            f"run {run_index + 1}/{args.runs}: {elapsed:.3f}s, audio {duration:.3f}s, RTF {elapsed / duration:.3f}",
            flush=True,
        )

    wall_seconds = [measurement["wall_seconds"] for measurement in measurements]
    rtfs = [measurement["rtf"] for measurement in measurements]
    result = {
        "label": args.label,
        "server": args.server,
        "engine": args.engine,
        "model_size": args.model_size,
        "language": args.language,
        "seed": args.seed,
        "text_file": str(args.text_file.resolve()),
        "text_chars": len(text),
        "warmup_runs": args.warmup_runs,
        "measurements": measurements,
        "summary": {
            "wall_mean_seconds": round(statistics.mean(wall_seconds), 3),
            "wall_median_seconds": round(statistics.median(wall_seconds), 3),
            "rtf_mean": round(statistics.mean(rtfs), 3),
        },
    }
    rendered = json.dumps(result, indent=2)
    print(rendered)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
