"""Full video export with an experimental frame renderer: N worker processes, segments, join, sound.

    python full_export.py <repo> <cut dir> <out dir> <format> <variant> <workers> <encoder> [start end]
    python full_export.py --worker <repo> <cut dir> <spec> <format> <variant> <a> <b> <segment> <encoder>

encoder: x264 (libx264 medium crf 19, as the product) | amf (h264_amf, AMD hardware encoder) | ffv1 (lossless reference)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import types
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
try:
    import soundfile  # noqa: F401
except ImportError:
    def _read(path, dtype="float32"):
        with wave.open(str(path)) as handle:
            data = np.frombuffer(handle.readframes(handle.getnframes()), "<i2").astype(np.float32) / 32768.0
            return data, handle.getframerate()
    sys.modules["soundfile"] = types.SimpleNamespace(read=_read)
import variants

CODECS = {
    "x264": ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p"],
    "amf": ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20", "-qp_b", "22", "-pix_fmt", "yuv420p"],
    "ffv1": ["-c:v", "ffv1", "-level", "3", "-pix_fmt", "yuv444p"],
}


def encode(gram, first, last, segment, encoder, threads=None, report=None):
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{gram.width}x{gram.height}", "-r", "30",
               "-i", "-", "-an", *CODECS[encoder], *(["-threads", str(threads)] if threads else []), str(segment)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    for n, frame in enumerate(gram.frames(first, last), start=1):
        process.stdin.write(frame)
        if report and n % 15 == 0:
            report(n)
    process.stdin.close()
    if process.wait() != 0:
        raise SystemExit("ffmpeg failed")


def build(repo, cut, spec, fmt, variant):
    module = variants.load(repo)
    gram = variants.make(module, variant)(cut / "voice.wav", spec, fmt=fmt)
    if hasattr(gram, "setup_fast"):
        gram.setup_fast()
    return module, gram


if sys.argv[1] == "--worker":
    repo, cut, spec_path, fmt, variant = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), sys.argv[5], sys.argv[6]
    a, b, segment, encoder = int(sys.argv[7]), int(sys.argv[8]), Path(sys.argv[9]), sys.argv[10]
    _module, gram = build(repo, cut, json.loads(spec_path.read_text(encoding="utf-8")), fmt, variant)
    encode(gram, a, b, segment, encoder, threads=2, report=lambda n: print(f"@{n}", flush=True))
    raise SystemExit(0)

repo, cut, out, fmt, variant, workers, encoder = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5], int(sys.argv[6]), sys.argv[7]
start_s = float(sys.argv[8]) if len(sys.argv) > 8 else 0.0
end_s = float(sys.argv[9]) if len(sys.argv) > 9 else None
spec = json.loads((out / "spec.json").read_text(encoding="utf-8"))
t0 = time.perf_counter()
module, gram = build(repo, cut, spec, fmt, variant)
first, last = gram.frame_range(start_s, end_s)
target = out / f"full_{variant}_{fmt}_w{workers}_{encoder}{'' if end_s is None else f'_{int(start_s)}-{int(end_s)}'}.{'mkv' if encoder == 'ffv1' else 'mp4'}"
with tempfile.TemporaryDirectory(prefix="vlab-") as folder:
    temp = Path(folder)
    if workers == 1:
        segments = [temp / ("part00.mkv" if encoder == "ffv1" else "part00.mp4")]
        encode(gram, first, last, segments[0], encoder)
    else:
        spec_path = temp / "spec.json"
        spec_path.write_text(json.dumps(gram.worker_spec(), ensure_ascii=False), encoding="utf-8")

        def command(a, b, segment):
            return [sys.executable, __file__, "--worker", str(repo), str(cut), str(spec_path), fmt, variant, str(a), str(b),
                    str(segment), encoder]

        module.encode_parallel(command, first, last, workers, temp, lambda done, total: None)
        segments = sorted(temp.glob("part*.mp4"))
    listing = temp / "parts.txt"
    listing.write_text("".join(f"file '{s.as_posix()}'\n" for s in segments), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-ss", f"{first / 30:.3f}",
                    "-t", f"{(last - first) / 30:.3f}", "-i", str(cut / "master.wav"), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(target)], check=True)
wall = time.perf_counter() - t0
seconds = (last - first) / 30
result = {"variant": variant, "workers": workers, "encoder": encoder, "format": fmt, "video_s": round(seconds, 1), "wall_s": round(wall, 1),
          "x_realtime": round(wall / seconds, 2), "bytes": target.stat().st_size, "file": target.name}
print(json.dumps(result), flush=True)
with (out / "full_exports.jsonl").open("a", encoding="utf-8") as handle:
    handle.write(json.dumps(result) + "\n")
