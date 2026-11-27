"""Experimental frame renderers for the Creator audiogram (research only; the product renderer is untouched).

Every variant is a subclass of ``Audiogram`` that replaces how a frame is drawn, never what is drawn:
- ``FusedNumba``: the light ring as one fused per-pixel kernel (numba), written straight into the 8-bit canvas;
  only pixels where light can be are visited; text drawn into the same buffer (no copies).
- ``FusedNumbaHalfGlow``: as above, the wide glow at half resolution (bilinear up), the sharp line at full.
- ``GLShader``: the light ring as an OpenGL fragment shader (moderngl), read back, text drawn on the CPU.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
REPO = Path(sys.argv[0]).resolve()  # replaced by load()


def load(repo: Path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("audiogram_lab", repo / "tools" / "studio" / "audiogram.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["audiogram_lab"] = module
    spec.loader.exec_module(module)
    return module


def ring_inputs(gram, t: float, frame: int, cue):
    """Everything the ring needs that depends on the angle only (cheap, numpy): radii, dash and the scalars.
    Mirrors ``Audiogram._stage`` line by line up to the per-pixel part."""
    ag = sys.modules["audiogram_lab"]
    last = gram._previous(t)
    speaker = gram.speakers[cue["speaker"]] if cue else None
    orb_cue = cue if cue and speaker["style"] == "orb" else None
    owner = orb_cue or next((c for c in reversed(gram.cues) if c["start"] <= t and gram._is_orb(c)), None)
    if owner is None:
        owner = next((c for c in gram.cues if gram._is_orb(c)), None)
    if owner is None:
        return None
    mood_name = (orb_cue or {}).get("mood", "neutral")
    mood = ag.MOODS.get(mood_name, ag.MOODS["neutral"])
    colour = ag.rgb(gram.speakers[owner["speaker"]]["color"])
    if orb_cue is not None and last is not None and gram._is_orb(last) and last["speaker"] != orb_cue["speaker"]:
        blend = ag.ease((t - orb_cue["start"] + 0.05) / 0.4)
        colour = ag.rgb(gram.speakers[last["speaker"]]["color"]) * (1 - blend) + colour * blend
    if mood["tint"]:
        share = 0.75 if mood_name == "shout" else 0.45
        colour = colour * (1 - share) + ag.rgb(mood["tint"]) * share
    active = 0.0
    if orb_cue is not None:
        active = ag.ease((t - orb_cue["start"] + 0.05) / 0.25) * ag.ease((orb_cue["end"] + 0.25 - t) / 0.3)
    frame = min(frame, gram.feats["frames"] - 1)
    spectrum = gram.feats["spectrum"][frame] * active
    level = float(gram.feats["level"][frame]) * active
    angles, pos = gram.angles, gram.angle_pos
    shape = np.interp(pos, np.linspace(0, 1, len(spectrum)), spectrum)
    radius = gram.radius
    breathe = 1.0 + 0.012 * math.sin(t * 1.7)
    tremble = mood["tremble"] * 0.012 * math.sin(t * 31.0) * (0.4 + level)
    sag = 1.0 + mood["sag"] * 0.07 * np.clip(-np.cos(angles), 0, 1) ** 2 * (0.5 + 0.5 * math.sin(t * 2.3) ** 2)
    jitter = 0.0
    if mood["jitter"]:
        noise = np.random.default_rng((7, frame)).normal(0, 1, 96)
        jitter = mood["jitter"] * level * np.interp(pos, np.linspace(0, 1, 96), noise)
    rings = np.zeros((3, len(angles)), np.float32)
    dash = np.ones((3, len(angles)), np.float32)
    inv_w2 = np.zeros(3, np.float32)
    weights = np.zeros(3, np.float32)
    for k, (base, gain, sigma, weight) in enumerate(ag.RINGS):
        wobble = 0.010 * np.sin(angles * (3 + k) + t * (0.9 + 0.4 * k) + k)
        rings[k] = radius * ((base + wobble + tremble) * breathe * sag + mood["gain"] * gain * shape + jitter)
        width = radius * sigma * mood["thick"] * (1.0 + 1.2 * level)
        inv_w2[k] = 1.0 / (width * width)
        weights[k] = weight
        if mood["dash"]:
            dash[k] = 0.25 + 0.75 * (0.5 + 0.5 * np.cos(angles * mood["dash"] + t * 1.5 * (1 if k % 2 else -1))) ** 3
    idle = 0.30 + 0.70 * active
    if cue is not None and orb_cue is None:
        idle *= 0.45 if speaker["style"] == "line" else 0.22
    inner = (0.35 + 0.65 * idle) * mood["bright"]
    scale = idle * mood["bright"]
    core_gain = (0.10 + 0.55 * level) * inner
    halo_gain = (0.05 + 0.10 * level) * inner
    return rings, dash, inv_w2, weights, np.float32(scale), np.float32(core_gain), np.float32(halo_gain), colour.astype(np.float32)


def _kernels():
    import numba as nb

    @nb.njit(parallel=False, fastmath=True, cache=True)
    def stage(canvas, bg, rr, aidx, core, halo, edge, rings, dash, inv_w2, weights, scale, core_gain, halo_gain, colour,
              y0, x0, ys0, ys1, xs0, xs1, glow):
        """One pass: light of three rings + core + halo, added to the background, written as 8 bit.
        ``glow`` (2D, may be empty) holds a precomputed soft glow; then the wide term is not evaluated here."""
        use_glow = glow.shape[0] > 0
        for y in range(ys0, ys1):
            gy = y - y0
            for x in range(xs0, xs1):
                gx = x - x0
                e = edge[gy, gx]
                if e <= 0.0:
                    continue
                r = rr[gy, gx]
                a = aidx[gy, gx]
                light = 0.0
                for k in range(3):
                    d = r - rings[k, a]
                    q = d * d * inv_w2[k]
                    v = 0.0
                    if q < 24.0:
                        v = math.exp(-q) * dash[k, a]
                    if not use_glow:
                        q2 = q * 0.04
                        if q2 < 24.0:
                            v += 0.22 * math.exp(-q2)
                    light += v * weights[k]
                light *= scale
                if use_glow:
                    light += glow[gy, gx]
                light += core_gain * core[gy, gx] + halo_gain * halo[gy, gx]
                light *= e
                white = light - 1.05
                white = 0.0 if white < 0.0 else (min(white, 1.0))
                white *= 0.35
                for c in range(3):
                    v = bg[y, x, c] + light * colour[c] + white
                    v = 0.0 if v < 0.0 else (min(v, 1.0))
                    canvas[y, x, c] = np.uint8(v * 255.0)

    @nb.njit(parallel=False, fastmath=True, cache=True)
    def glow_low(out, rr, aidx, step, rings, inv_w2, weights, scale):
        """The wide glow (the 0.22 exp term) on a coarse grid of the stage region."""
        h, w = out.shape
        for gy in range(h):
            for gx in range(w):
                r = rr[gy * step, gx * step]
                a = aidx[gy * step, gx * step]
                light = 0.0
                for k in range(3):
                    d = r - rings[k, a]
                    q = d * d * inv_w2[k] * 0.04
                    if q < 24.0:
                        light += 0.22 * math.exp(-q) * weights[k]
                out[gy, gx] = light * scale

    return stage, glow_low


class FusedNumba:
    """Mixin: ``frame`` with the fused numba stage; text drawn into the same buffer."""

    half_glow = False

    def setup_fast(self):
        self._stage_k, self._glow_k = _kernels()
        self._empty = np.zeros((0, 0), np.float32)
        self.angle_index32 = self.angle_index.astype(np.int32)

    def frame_array(self, t: float) -> np.ndarray:
        index = int(t * self.fps)
        cue = self._cue_at(t)
        canvas = self.background8.copy()
        inputs = ring_inputs(self, t, index, cue)
        if inputs is not None:
            rings, dash, inv_w2, weights, scale, core_gain, halo_gain, colour = inputs
            glow = self._empty
            if self.half_glow:
                step = 2
                coarse = np.zeros((self.rr.shape[0] // step, self.rr.shape[1] // step), np.float32)
                self._glow_k(coarse, self.rr, self.angle_index32, step, rings, inv_w2, weights, scale)
                glow = np.asarray(Image.fromarray(coarse, mode="F").resize((self.rr.shape[1], self.rr.shape[0]), Image.Resampling.BILINEAR),
                                  dtype=np.float32)
            self._stage_k(canvas, self.background, self.rr, self.angle_index32, self.core, self.halo, self.edge, rings, dash, inv_w2,
                          weights, scale, core_gain, halo_gain, colour, self.y0, self.x0, self.ys0, self.ys1, self.xs0, self.xs1, glow)
        image = Image.fromarray(canvas)
        if cue and cue.get("mood") == "shout" and self._is_orb(cue):
            amount = float(self.feats["level"][min(index, self.feats["frames"] - 1)]) * self.unit * 0.006
            dx, dy = np.random.default_rng((8, index)).normal(0, amount, 2)
            if int(dx) or int(dy):
                image = image.transform(image.size, Image.Transform.AFFINE, (1, 0, int(dx), 0, 1, int(dy)))
        if cue and self.speakers[cue["speaker"]]["style"] == "line":
            self._waveform(image, t, cue, sys.modules["audiogram_lab"].rgb8(self.speakers[cue["speaker"]]["color"]))
        draw = ImageDraw.Draw(image, "RGBA")
        self._chrome(draw, t, cue)
        self._captions(draw, t, cue)
        return np.asarray(image)

    def frame(self, t: float) -> Image.Image:
        return Image.fromarray(self.frame_array(t))

    def frames(self, first: int, last: int):
        for index in range(first, last):
            yield memoryview(self.frame_array(index / self.fps))


GL_FRAGMENT = """
#version 330
uniform sampler2D bg;          // background, RGB float
uniform sampler2D rings;       // 1440 x 3: ring radius per angle bin (pixels)
uniform sampler2D dashes;      // 1440 x 3
uniform vec3 inv_w2;
uniform vec3 weights;
uniform float scale, core_gain, halo_gain, radius, half_size;
uniform vec2 centre;           // pixels, origin top left
uniform vec3 colour;
uniform vec2 size;
out vec4 fragColor;
const float PI = 3.14159265358979;
void main() {
    vec2 p = vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) - vec2(0.5);   // top-left origin like numpy
    vec3 base = texelFetch(bg, ivec2(int(gl_FragCoord.x), int(size.y - gl_FragCoord.y)), 0).rgb;
    vec2 d = p - centre;
    if (abs(d.x) >= half_size || abs(d.y) >= half_size) { fragColor = vec4(base, 1.0); return; }
    float r = length(d);
    float theta = atan(d.x, -d.y);
    int a = clamp(int((theta + PI) / (2.0 * PI) * 1440.0), 0, 1439);
    float light = 0.0;
    for (int k = 0; k < 3; k++) {
        float ring = texelFetch(rings, ivec2(a, k), 0).r;
        float dd = r - ring;
        float q = dd * dd * inv_w2[k];
        float v = exp(-q) * texelFetch(dashes, ivec2(a, k), 0).r + 0.22 * exp(-q * 0.04);
        light += v * weights[k];
    }
    light *= scale;
    float core = exp(-pow(r / (radius * 0.50), 2.0));
    float halo = exp(-pow(r / (radius * 1.55), 2.0));
    light += core_gain * core + halo_gain * halo;
    float e = clamp((half_size - r) / (0.30 * half_size), 0.0, 1.0);
    light *= e * e * (3.0 - 2.0 * e);
    float white = clamp(light - 1.05, 0.0, 1.0) * 0.35;
    fragColor = vec4(clamp(base + light * colour + white, 0.0, 1.0), 1.0);
}
"""
GL_VERTEX = """
#version 330
in vec2 pos;
void main() { gl_Position = vec4(pos, 0.0, 1.0); }
"""


class GLShader:
    """Mixin: the stage (background + rings) as a fragment shader; PIL draws text on the read-back frame."""

    def setup_fast(self):
        import moderngl

        self.ctx = moderngl.create_standalone_context(require=330)
        self.prog = self.ctx.program(vertex_shader=GL_VERTEX, fragment_shader=GL_FRAGMENT)
        quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4")
        self.vao = self.ctx.simple_vertex_array(self.prog, self.ctx.buffer(quad.tobytes()), "pos")
        self.fbo = self.ctx.simple_framebuffer((self.width, self.height), components=3)
        self.bg_tex = self.ctx.texture((self.width, self.height), 3, self.background.astype("f4").tobytes(), dtype="f4")
        self.rings_tex = self.ctx.texture((1440, 3), 1, dtype="f4")
        self.dash_tex = self.ctx.texture((1440, 3), 1, dtype="f4")
        for tex in (self.bg_tex, self.rings_tex, self.dash_tex):
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.prog["bg"] = 0
        self.prog["rings"] = 1
        self.prog["dashes"] = 2
        self.prog["size"] = (float(self.width), float(self.height))
        self.prog["centre"] = (float(self.cx), float(self.cy))
        self.prog["radius"] = float(self.radius)
        self.prog["half_size"] = float(self.half)
        self.readback = np.empty((self.height, self.width, 3), np.uint8)
        self.gl_time = 0.0

    def frame_array(self, t: float) -> np.ndarray:
        import time

        index = int(t * self.fps)
        cue = self._cue_at(t)
        inputs = ring_inputs(self, t, index, cue)
        start = time.perf_counter()
        if inputs is None:
            canvas = self.background8.copy()
        else:
            rings, dash, inv_w2, weights, scale, core_gain, halo_gain, colour = inputs
            self.rings_tex.write(rings.astype("f4").tobytes())
            self.dash_tex.write(dash.astype("f4").tobytes())
            self.prog["inv_w2"] = tuple(float(v) for v in inv_w2)
            self.prog["weights"] = tuple(float(v) for v in weights)
            self.prog["scale"] = float(scale)
            self.prog["core_gain"] = float(core_gain)
            self.prog["halo_gain"] = float(halo_gain)
            self.prog["colour"] = tuple(float(v) for v in colour)
            self.fbo.use()
            self.bg_tex.use(0)
            self.rings_tex.use(1)
            self.dash_tex.use(2)
            self.vao.render(mode=5)  # triangle strip
            self.fbo.read_into(self.readback, components=3, alignment=1)
            canvas = np.flipud(self.readback)
        self.gl_time += time.perf_counter() - start
        image = Image.fromarray(canvas)
        if cue and self.speakers[cue["speaker"]]["style"] == "line":
            self._waveform(image, t, cue, sys.modules["audiogram_lab"].rgb8(self.speakers[cue["speaker"]]["color"]))
        draw = ImageDraw.Draw(image, "RGBA")
        self._chrome(draw, t, cue)
        self._captions(draw, t, cue)
        return np.asarray(image)

    def frame(self, t: float) -> Image.Image:
        return Image.fromarray(self.frame_array(t))

    def frames(self, first: int, last: int):
        for index in range(first, last):
            yield memoryview(self.frame_array(index / self.fps))


def make(module, kind: str):
    if kind == "numpy":
        return module.Audiogram
    if kind == "numba":
        return type("FusedNumbaGram", (FusedNumba, module.Audiogram), {})
    if kind == "numba-halfglow":
        return type("FusedNumbaHalfGlowGram", (FusedNumba, module.Audiogram), {"half_glow": True})
    if kind == "gl":
        return type("GLGram", (GLShader, module.Audiogram), {})
    raise ValueError(kind)
