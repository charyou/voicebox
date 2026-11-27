"""Per-frame benchmark and quality comparison of experimental frame renderers.

    python bench.py <repo> <cut dir> <out dir> <format> <variant> [frames]

Writes <out>/<variant>_<format>.json (timings) and <out>/<variant>_<format>_stills.npz (frames at fixed times,
compared against numpy_<format>_stills.npz when that exists).
"""

from __future__ import annotations

import json
import os
import sys
import time
import types
import wave
from pathlib import Path

import numpy as np

repo, cut, out, fmt, variant = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5]
count = int(sys.argv[6]) if len(sys.argv) > 6 else 120
out.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(Path(__file__).parent))

try:
    import soundfile  # noqa: F401
except ImportError:  # the system Python (moderngl) has no soundfile: read PCM WAV with the standard library
    def _read(path, dtype="float32"):
        with wave.open(str(path)) as handle:
            frames = handle.readframes(handle.getnframes())
            data = np.frombuffer(frames, "<i2").astype(np.float32) / 32768.0
            if handle.getnchannels() > 1:
                data = data.reshape(-1, handle.getnchannels())
            return data, handle.getframerate()
    sys.modules["soundfile"] = types.SimpleNamespace(read=_read)

import variants

module = variants.load(repo)
sys.path.insert(0, str(repo / "tools" / "studio"))
sheet = json.loads((cut / "cut.json").read_text(encoding="utf-8"))
spec_module = None
try:
    from creator import exports as ex
    from creator import mix as mx
    spec = ex.video_spec(sheet, disclosure="Voicebox Studio · 27.11.26 · @charyou", register_of=mx.register_of)
except Exception:  # noqa: BLE001 - the system Python may lack the creator's imports: use a saved spec
    spec = json.loads((out / "spec.json").read_text(encoding="utf-8"))
(out / "spec.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

cls = variants.make(module, variant)
start = time.perf_counter()
gram = cls(cut / "voice.wav", spec, fmt=fmt)
init_s = time.perf_counter() - start
if hasattr(gram, "setup_fast"):
    start = time.perf_counter()
    gram.setup_fast()
    setup_s = time.perf_counter() - start
else:
    setup_s = 0.0

# fixed stills: the middle of the first orb cues and of a line cue
orb = [c for c in gram.cues if gram.speakers[c["speaker"]]["style"] == "orb"][:4]
line = [c for c in gram.cues if gram.speakers[c["speaker"]]["style"] == "line"][:2]
times = [round((c["start"] + c["end"]) / 2 * 30) / 30 for c in orb + line] + [0.5]


def draw(t):
    if hasattr(gram, "frame_array"):
        return gram.frame_array(t)
    return np.asarray(gram.frame(t))


draw(times[0])  # warm up (numba compile, GL shader compile)
stills = np.stack([draw(t) for t in times])
np.savez_compressed(out / f"{variant}_{fmt}_stills.npz", stills=stills, times=np.array(times))

first = round(orb[0]["start"] * 30) if orb else 300
if hasattr(gram, "gl_time"):
    gram.gl_time = 0.0
start = time.perf_counter()
for n in range(first, first + count):
    frame = draw(n / 30)
    bytes(memoryview(frame)) if variant != "numpy" else frame.tobytes()
per_frame = (time.perf_counter() - start) / count
result = {"variant": variant, "format": fmt, "python": sys.executable, "frames": count, "ms_per_frame": round(per_frame * 1000, 2),
          "init_s": round(init_s, 2), "setup_s": round(setup_s, 2), "pid": os.getpid()}
if hasattr(gram, "gl_time"):
    result["gl_ms_per_frame"] = round(gram.gl_time / count * 1000, 2)
try:
    import psutil

    result["rss_mb"] = round(psutil.Process().memory_info().rss / 1e6)
except ImportError:
    pass

baseline = out / f"numpy_{fmt}_stills.npz"
if variant != "numpy" and baseline.is_file():
    base = np.load(baseline)["stills"].astype(np.float32)
    mine = stills.astype(np.float32)
    diff = np.abs(base - mine)
    mse = np.mean((base - mine) ** 2, axis=(1, 2, 3))
    result["psnr_db"] = [round(float(10 * np.log10(255 ** 2 / max(m, 1e-9))), 1) for m in mse]
    result["max_abs_diff"] = [int(d.max()) for d in diff]
    result["share_pixels_diff_gt_8"] = [round(float((d.max(axis=2) > 8).mean() * 100), 3) for d in diff]
(out / f"{variant}_{fmt}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
print(json.dumps(result))
