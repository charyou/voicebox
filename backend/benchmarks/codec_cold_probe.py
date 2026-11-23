"""Codec decode cold-start cost per input shape (session 23, runtime/environment work).

The first decode of a new code length stalled for 10-16 s in the preview and
streaming probes. This times a fixed sequence of decode shapes in one process so
the cost can be attributed (first decode of the process vs every new shape) and
compared across ``MIOPEN_FIND_MODE`` settings.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.codec_cold_probe
    set MIOPEN_FIND_MODE=2 && backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.codec_cold_probe
"""

from __future__ import annotations

import json
import os
import time

from backend.benchmarks import research_lab as lab

SHAPES = [(1, 4), (1, 4), (1, 8), (1, 12), (1, 12), (1, 25), (8, 25), (8, 25), (1, 130), (1, 131), (1, 131), (4, 150), (4, 163)]


def main() -> None:
    lab.setup()
    import torch

    wrapper = lab.load("cv")
    tokenizer = wrapper.model.speech_tokenizer
    generator = torch.Generator().manual_seed(1)
    out = []
    for batch, frames in SHAPES:
        codes = [torch.randint(0, 2048, (frames, 16), generator=generator).to("cuda") for _ in range(batch)]
        torch.cuda.synchronize()
        started = time.perf_counter()
        tokenizer.decode([{"audio_codes": c} for c in codes])
        torch.cuda.synchronize()
        out.append({"batch": batch, "frames": frames, "ms": round(1000 * (time.perf_counter() - started), 1)})
        print(json.dumps(out[-1]), flush=True)
    mode = os.environ.get("MIOPEN_FIND_MODE", "default")
    path = lab.RESULTS / "c23-control-20261123" / f"codec-cold-findmode-{mode}.json"
    path.write_text(json.dumps({"MIOPEN_FIND_MODE": mode, "runtime": lab.runtime_identity(), "decodes": out}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
