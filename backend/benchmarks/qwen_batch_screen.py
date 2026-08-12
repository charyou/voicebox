"""Bounded B1/B2/B4 screen against the local Qwen batch API.

The run submits at most 13 output rows by default (one warmup plus four rows
for each batch size) and has a hard 20-minute wall deadline. Results and WAVs
are written only below the ignored benchmark-results tree.
"""

from __future__ import annotations

import argparse
import json
import time
import wave
from pathlib import Path
from typing import Any

import httpx
import numpy as np

DEFAULT_TEXTS = (
    "Willkommen zum kurzen Voicebox-Batchtest auf der Radeon RX 9070 XT.",
    "Heute vergleichen wir echte Tensor-Batches mit identischen Texten und derselben Stimme.",
    "Die Reihenfolge wird nach dem Längensortieren wieder korrekt zusammengesetzt.",
    "Am Ende zählen nur gemessener Durchsatz, stabile Audiodateien und ehrliche Grenzen.",
)
TERMINAL = {"completed", "failed"}


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:17493")
    parser.add_argument("--profile-id")
    parser.add_argument("--batch-sizes", default="1,2,4")
    parser.add_argument("--max-requests", type=int, default=20)
    parser.add_argument("--max-seconds", type=float, default=20 * 60)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("backend/tests/results/n5-qwen-batch-screen.json"),
    )
    return parser.parse_args()


def _profiles(client: httpx.Client) -> list[dict[str, Any]]:
    response = client.get("/profiles")
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, list) else payload.get("items", [])


def _wait_for_rows(
    client: httpx.Client,
    queued: dict[str, Any],
    deadline: float,
) -> list[dict[str, Any]]:
    generation_ids = [item["id"] for item in queued["generations"]]
    while True:
        rows = []
        for generation_id in generation_ids:
            response = client.get(f"/history/{generation_id}")
            response.raise_for_status()
            rows.append(response.json())
        if all(row.get("status") in TERMINAL for row in rows):
            return rows
        if time.monotonic() >= deadline:
            client.post(
                f"/generate/qwen-batch/{queued['batch_id']}/cancel",
                json={"generation_ids": generation_ids},
            ).raise_for_status()
            raise TimeoutError("The global 20-minute batch-screen deadline was reached.")
        time.sleep(0.75)


def _submit(
    client: httpx.Client,
    *,
    profile_id: str,
    texts: tuple[str, ...],
    batch_size: int,
    deadline: float,
) -> tuple[list[dict[str, Any]], float]:
    payload = {
        "items": [
            {
                "profile_id": profile_id,
                "text": text,
                "language": "de",
                "seed": 42,
            }
            for text in texts
        ],
        "batch_size": batch_size,
        "model_size": "1.7B",
        "optimization_mode": "upstream",
        "normalize": False,
        "sort_by_length": True,
    }
    started = time.perf_counter()
    response = client.post("/generate/qwen-batch", json=payload)
    response.raise_for_status()
    rows = _wait_for_rows(client, response.json(), deadline)
    return rows, time.perf_counter() - started


def _waveform_check(content: bytes, destination: Path) -> dict[str, Any]:
    destination.write_bytes(content)
    with wave.open(str(destination), "rb") as audio:
        channels = audio.getnchannels()
        sample_rate = audio.getframerate()
        sample_width = audio.getsampwidth()
        frame_count = audio.getnframes()
        raw = audio.readframes(frame_count)
    dtype = {1: np.uint8, 2: np.int16, 4: np.int32}.get(sample_width)
    if dtype is None:
        raise ValueError(f"Unsupported PCM width: {sample_width}")
    samples = np.frombuffer(raw, dtype=dtype)
    if dtype == np.uint8:
        normalized = (samples.astype(np.float32) - 128.0) / 128.0
    else:
        normalized = samples.astype(np.float32) / float(np.iinfo(dtype).max)
    peak = float(np.max(np.abs(normalized))) if normalized.size else 0.0
    return {
        "channels": channels,
        "sample_rate": sample_rate,
        "sample_width": sample_width,
        "frames": frame_count,
        "duration_seconds": frame_count / sample_rate,
        "finite": bool(np.isfinite(normalized).all()),
        "non_silent": bool(peak > 1e-4),
        "peak": peak,
        "clipped": bool(peak >= 0.99999),
    }


def _summarize(
    client: httpx.Client,
    rows: list[dict[str, Any]],
    wall_seconds: float,
    audio_dir: Path,
    batch_size: int,
) -> dict[str, Any]:
    failures = [row for row in rows if row.get("status") != "completed"]
    if failures:
        raise RuntimeError(
            f"B{batch_size} failed: "
            + "; ".join(str(row.get("error") or row.get("status")) for row in failures)
        )
    groups: dict[int | tuple[float, int], dict[str, Any]] = {}
    waveform = []
    for index, row in enumerate(rows, start=1):
        performance = row.get("performance") or {}
        fallback_key = (
            float(performance.get("batch_inference_seconds") or 0.0),
            int(performance.get("batch_acoustic_frames") or 0),
        )
        key = performance.get("batch_group_index", fallback_key)
        groups.setdefault(key, performance)
        response = client.get(f"/audio/{row['id']}")
        response.raise_for_status()
        waveform.append(
            _waveform_check(response.content, audio_dir / f"b{batch_size}-row-{index}.wav")
        )
    inference_seconds = sum(float(item["batch_inference_seconds"]) for item in groups.values())
    acoustic_frames = sum(int(item.get("batch_acoustic_frames") or 0) for item in groups.values())
    audio_seconds = sum(float(row.get("duration") or 0.0) for row in rows)
    return {
        "batch_size": batch_size,
        "rows": len(rows),
        "tensor_calls": len(groups),
        "wall_seconds": wall_seconds,
        "inference_seconds": inference_seconds,
        "audio_seconds": audio_seconds,
        "aggregate_rtf": inference_seconds / audio_seconds,
        "audio_seconds_per_inference_second": audio_seconds / inference_seconds,
        "acoustic_frames": acoustic_frames,
        "inference_ms_per_frame": inference_seconds * 1000 / acoustic_frames,
        "optimization_selected": sorted({row.get("optimization_selected") for row in rows}),
        "runtime_events": sorted({event for row in rows for event in row.get("runtime_events", [])}),
        "waveform_checks": waveform,
    }


def main() -> int:
    args = _arguments()
    batch_sizes = tuple(int(value) for value in args.batch_sizes.split(","))
    requested_rows = 1 + len(DEFAULT_TEXTS) * len(batch_sizes)
    if requested_rows > args.max_requests:
        raise ValueError(f"Screen requires {requested_rows} rows, max is {args.max_requests}.")
    max_seconds = min(float(args.max_seconds), 20 * 60)
    deadline = time.monotonic() + max_seconds
    args.output.parent.mkdir(parents=True, exist_ok=True)
    audio_dir = args.output.with_suffix("")
    audio_dir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=30.0) as client:
        profiles = _profiles(client)
        profile_id = args.profile_id or next(
            (item["id"] for item in profiles if item.get("voice_type", "cloned") == "cloned"),
            None,
        )
        if not profile_id:
            raise RuntimeError("No cloned Voicebox profile is available.")
        runtime_before = client.get("/health/runtime").json()
        _submit(
            client,
            profile_id=profile_id,
            texts=(DEFAULT_TEXTS[0],),
            batch_size=1,
            deadline=deadline,
        )
        results = []
        for batch_size in batch_sizes:
            rows, wall_seconds = _submit(
                client,
                profile_id=profile_id,
                texts=DEFAULT_TEXTS,
                batch_size=batch_size,
                deadline=deadline,
            )
            results.append(
                _summarize(client, rows, wall_seconds, audio_dir, batch_size)
            )
        baseline_seconds = results[0]["inference_seconds"]
        for result in results:
            result["throughput_speedup_vs_b1"] = baseline_seconds / result["inference_seconds"]
        record = {
            "contract": {
                "max_requests": args.max_requests,
                "actual_output_rows_including_warmup": requested_rows,
                "max_seconds": max_seconds,
                "warmups": 1,
                "mode": "upstream",
                "same_profile": profile_id,
                "same_seed": 42,
                "sort_by_length": True,
            },
            "runtime_before": runtime_before,
            "runtime_after": client.get("/health/runtime").json(),
            "results": results,
        }
    args.output.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
