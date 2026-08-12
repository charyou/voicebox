"""Run fixed-model ASR quality checks on a saved Qwen batch screen."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any

from .phase0 import collect_runtime
from .phase1 import _error_rate, _transcribe_segmented
from .qwen_batch_screen import DEFAULT_TEXTS


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--screen",
        type=Path,
        default=Path("backend/tests/results/n5-qwen-batch-screen.json"),
    )
    parser.add_argument("--asr-model", default="small")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("backend/tests/results/n5-qwen-batch-asr.json"),
    )
    return parser.parse_args()


def _dispersion(values: list[float]) -> dict[str, float]:
    quartiles = statistics.quantiles(values, n=4, method="inclusive")
    return {
        "median": statistics.median(values),
        "q1": quartiles[0],
        "q3": quartiles[2],
        "iqr": quartiles[2] - quartiles[0],
        "worst": max(values),
    }


async def _run(args: argparse.Namespace) -> int:
    screen = json.loads(args.screen.read_text(encoding="utf-8"))
    audio_dir = args.screen.with_suffix("")
    from backend.backends.pytorch_backend import PyTorchSTTBackend

    adapter = PyTorchSTTBackend(args.asr_model)
    analyses: list[dict[str, Any]] = []
    try:
        await adapter.load_model_async(args.asr_model)
        for result in screen["results"]:
            batch_size = int(result["batch_size"])
            for index, expected in enumerate(DEFAULT_TEXTS, start=1):
                audio_path = audio_dir / f"b{batch_size}-row-{index}.wav"
                transcript, segments = await _transcribe_segmented(
                    adapter,
                    audio_path,
                    language="de",
                )
                analysis = {
                    "batch_size": batch_size,
                    "text_index": index,
                    "audio_file": str(audio_path),
                    "expected_text": expected,
                    "transcript": transcript,
                    "transcript_segments": segments,
                    "word_error_rate": _error_rate(expected, transcript),
                    "character_error_rate": _error_rate(expected, transcript, characters=True),
                }
                analyses.append(analysis)
                print(
                    f"ASR B{batch_size} row={index} WER={analysis['word_error_rate']:.3f}",
                    flush=True,
                )
    finally:
        adapter.unload_model()

    summary = {}
    for batch_size in sorted({item["batch_size"] for item in analyses}):
        group = [item for item in analyses if item["batch_size"] == batch_size]
        wer = _dispersion([item["word_error_rate"] for item in group])
        cer = _dispersion([item["character_error_rate"] for item in group])
        tail_threshold = 3 * wer["median"]
        summary[f"B{batch_size}"] = {
            "files": len(group),
            "wer": wer,
            "cer": cer,
            "tail_threshold": tail_threshold,
            "tail": [
                {
                    "text_index": item["text_index"],
                    "word_error_rate": item["word_error_rate"],
                    "transcript": item["transcript"],
                }
                for item in group
                if item["word_error_rate"] > tail_threshold
            ],
        }
    baseline = {
        item["text_index"]: item
        for item in analyses
        if item["batch_size"] == 1
    }
    paired = {}
    for batch_size in sorted({item["batch_size"] for item in analyses if item["batch_size"] != 1}):
        deltas = [
            item["word_error_rate"] - baseline[item["text_index"]]["word_error_rate"]
            for item in analyses
            if item["batch_size"] == batch_size
        ]
        paired[f"B{batch_size}-B1"] = {
            "median_wer_delta": statistics.median(deltas),
            "deltas": deltas,
        }
    payload = {
        "created": datetime.now().astimezone().isoformat(),
        "source_screen": str(args.screen.resolve()),
        "asr_model": args.asr_model,
        "runtime": collect_runtime(),
        "analyses": analyses,
        "summary": summary,
        "paired": paired,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "paired": paired}, indent=2, ensure_ascii=False))
    return 0


def main() -> int:
    return asyncio.run(_run(_arguments()))


if __name__ == "__main__":
    raise SystemExit(main())
