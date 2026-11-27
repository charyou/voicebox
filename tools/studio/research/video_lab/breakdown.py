"""Where the remaining time of a fused frame goes (numba variant, or gl with the system Python)."""
import json
import sys
import time
import types
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

repo, cut, out, variant = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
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

module = variants.load(repo)
spec = json.loads((out / "spec.json").read_text(encoding="utf-8"))
gram = variants.make(module, variant)(cut / "voice.wav", spec, fmt="short")
gram.setup_fast()
orb = next(c for c in gram.cues if gram.speakers[c["speaker"]]["style"] == "orb")
first = round(orb["start"] * 30)
timers = dict.fromkeys(["inputs", "stage", "fromarray", "waveform", "chrome", "captions", "asarray", "pipe_bytes"], 0.0)
N = 150
for n in range(first, first + N):
    t = n / 30
    index = n
    cue = gram._cue_at(t)
    s = time.perf_counter()
    inputs = variants.ring_inputs(gram, t, index, cue)
    timers["inputs"] += time.perf_counter() - s
    s = time.perf_counter()
    if variant == "gl":
        rings, dash, inv_w2, weights, scale, core_gain, halo_gain, colour = inputs
        gram.rings_tex.write(rings.astype("f4").tobytes())
        gram.dash_tex.write(dash.astype("f4").tobytes())
        for name, value in (("inv_w2", tuple(map(float, inv_w2))), ("weights", tuple(map(float, weights))), ("scale", float(scale)),
                            ("core_gain", float(core_gain)), ("halo_gain", float(halo_gain)), ("colour", tuple(map(float, colour)))):
            gram.prog[name] = value
        gram.fbo.use()
        gram.bg_tex.use(0)
        gram.rings_tex.use(1)
        gram.dash_tex.use(2)
        gram.vao.render(mode=5)
        gram.fbo.read_into(gram.readback, components=3, alignment=1)
        canvas = np.flipud(gram.readback)
    else:
        canvas = gram.background8.copy()
        rings, dash, inv_w2, weights, scale, core_gain, halo_gain, colour = inputs
        gram._stage_k(canvas, gram.background, gram.rr, gram.angle_index32, gram.core, gram.halo, gram.edge, rings, dash, inv_w2, weights,
                      scale, core_gain, halo_gain, colour, gram.y0, gram.x0, gram.ys0, gram.ys1, gram.xs0, gram.xs1, gram._empty)
    timers["stage"] += time.perf_counter() - s
    s = time.perf_counter()
    image = Image.fromarray(canvas)
    timers["fromarray"] += time.perf_counter() - s
    s = time.perf_counter()
    if cue and gram.speakers[cue["speaker"]]["style"] == "line":
        gram._waveform(image, t, cue, module.rgb8(gram.speakers[cue["speaker"]]["color"]))
    timers["waveform"] += time.perf_counter() - s
    draw = ImageDraw.Draw(image, "RGBA")
    s = time.perf_counter()
    gram._chrome(draw, t, cue)
    timers["chrome"] += time.perf_counter() - s
    s = time.perf_counter()
    gram._captions(draw, t, cue)
    timers["captions"] += time.perf_counter() - s
    s = time.perf_counter()
    frame = np.asarray(image)
    timers["asarray"] += time.perf_counter() - s
    s = time.perf_counter()
    bytes(memoryview(frame))
    timers["pipe_bytes"] += time.perf_counter() - s
print(variant, {k: round(v / N * 1000, 2) for k, v in timers.items()}, "total", round(sum(timers.values()) / N * 1000, 1))
