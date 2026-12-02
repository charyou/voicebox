"""Audiogram: turn a finished audio file plus a cue sheet into a captioned, audio-reactive MP4.

A small reusable Studio export tool (no engine, no server): ``numpy`` + ``Pillow`` draw the frames,
``ffmpeg`` encodes them. Works for a radio play, a podcast episode or a single take.

    python tools/studio/audiogram.py --audio piece.wav --spec piece.audiogram.json --out piece.mp4 --format short
    python tools/studio/audiogram.py --audio take.wav --text "One sentence." --speaker "Emma" --out take.mp4
    python tools/studio/audiogram.py --audio piece.wav --spec piece.audiogram.json --still 12.5 --out frame.png

The spec (JSON) is the whole interface; everything except ``cues`` is optional::

    {"title": "...", "subtitle": "...", "disclosure": "always-visible small print",
     "speakers": {"anna": {"label": "Anna", "color": "#F2B66D", "style": "orb" | "line" | "plain", "shelf": true}},
     "cues": [{"start": 1.2, "end": 5.8, "speaker": "anna", "text": "What is said.",
               "mood": "neutral" | "soft" | "whisper" | "shout" | "sob" | "sniff" | "laugh",
               "text_start": 2.1, "event": "lacht", "words": [["What", 1.25, 1.5], ["is", 1.55, 1.7], ["said.", 1.75, 2.3]]}],
     "counters": [{"label": "ELAPSED", "start": 11.7, "end": 90.0}]}

What it draws: one stage. A speaker with style ``orb`` is a ring of light whose outline is the live
spectrum of the voice; ``line`` is a row of bars (a person in the room next to voices in a machine);
``plain`` shows text only. The ring's character follows the cue's ``mood`` (a whisper is a thin dashed
ring, a shout a jagged hot one, crying trembles and sags). Captions appear in short chunks and light up
word by word; word times are estimated from the cue's energy (no forced alignment needed).
``text_start`` says where speech begins inside a cue that starts with a non-verbal event, and ``event``
labels that event. ``words`` (one entry per word of ``text``) replaces the estimate with measured times.
Speakers wait on a shelf at the top; the active one is lit.

Formats: ``short`` (1080x1920; the lowest fifth stays free for a platform's own controls),
``landscape`` (1920x1080; stage left, captions right) and ``square``.

Rendering is split in two: drawing (``Audiogram.frame(t)``, a pure function of the time; noise is seeded per frame)
and encoding (the module-level ``encode_*``/``mux`` helpers, which know nothing about what is drawn). Because a
frame depends only on its time, a long video is drawn by several worker processes at once (``--frames A:B`` renders
one stretch to a silent segment); the segments are joined without re-encoding and the sound is added once.

The light ring is drawn by one fused pass compiled with numba when it is importable (about 2.7x faster per video,
the same picture within 1/255) and by numpy otherwise; ``VOICEBOX_STUDIO_VIDEO_STAGE=numpy`` forces the reference
path. Each process logs its choice to stderr (``audiogram: stage numba|numpy (why)``).
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ANGLE_BINS = 1440
FORMATS = {"short": (1080, 1920), "landscape": (1920, 1080), "square": (1080, 1080)}
PALETTE = ["#6FB1FF", "#F2B66D", "#7BE0A6", "#FF8FB1", "#C7A6FF", "#7FE3E3", "#F28C6D", "#E8E8E8"]
FONT_CANDIDATES = {
    "caption": ["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Helvetica.ttc"],
    "label": ["bahnschrift.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "Helvetica.ttc"],
    "italic": ["segoeuii.ttf", "ariali.ttf", "DejaVuSans-Oblique.ttf", "Helvetica.ttc"],
}
# ring character per mood: thickness, spectrum gain, jitter, dash count, hot/cool tint, tremble, sag, brightness
MOODS = {
    "neutral": {"thick": 1.0, "gain": 1.0, "jitter": 0.0, "dash": 0, "tint": None, "tremble": 0.0, "sag": 0.0, "bright": 1.0},
    "soft": {"thick": 0.9, "gain": 0.8, "jitter": 0.0, "dash": 0, "tint": None, "tremble": 0.0, "sag": 0.0, "bright": 0.85},
    "whisper": {"thick": 0.55, "gain": 0.7, "jitter": 0.0, "dash": 46, "tint": None, "tremble": 0.0, "sag": 0.0, "bright": 0.7},
    "shout": {"thick": 1.5, "gain": 1.9, "jitter": 0.10, "dash": 0, "tint": "#FF5A3C", "tremble": 0.0, "sag": 0.0, "bright": 1.35},
    "sob": {"thick": 0.9, "gain": 0.9, "jitter": 0.02, "dash": 0, "tint": "#5A7BFF", "tremble": 1.0, "sag": 1.0, "bright": 0.8},
    "sniff": {"thick": 0.8, "gain": 0.8, "jitter": 0.0, "dash": 0, "tint": "#5A7BFF", "tremble": 0.5, "sag": 0.5, "bright": 0.75},
    "laugh": {"thick": 1.1, "gain": 1.4, "jitter": 0.03, "dash": 0, "tint": "#FFD36B", "tremble": 0.0, "sag": 0.0, "bright": 1.15},
}
RINGS = ((0.62, 0.10, 0.014, 0.55), (0.78, 0.26, 0.011, 1.0), (0.94, 0.16, 0.020, 0.40))  # base radius, spectrum gain, width, weight


def rgb(value: str) -> np.ndarray:
    value = value.lstrip("#")
    return np.array([int(value[i : i + 2], 16) for i in (0, 2, 4)], dtype=np.float32) / 255.0


def rgb8(value: str) -> tuple[int, int, int]:
    return tuple(int(v * 255) for v in rgb(value))


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for name in FONT_CANDIDATES[kind]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


# ── the light ring as one fused pass (numba), with numpy as the reference and fallback ────────────────────

_STAGE: dict = {"kernel": None, "name": None, "why": ""}


def stage_kernel():
    """The compiled stage kernel, or ``None`` (numpy). Chosen once per process and logged to stderr:
    ``VOICEBOX_STUDIO_VIDEO_STAGE`` = ``auto`` (default: numba when importable), ``numba`` or ``numpy``."""
    if _STAGE["name"] is None:
        wanted = os.environ.get("VOICEBOX_STUDIO_VIDEO_STAGE", "auto").strip().lower()
        if wanted == "numpy":
            _STAGE.update(name="numpy", why="VOICEBOX_STUDIO_VIDEO_STAGE=numpy")
        else:
            try:
                _STAGE.update(kernel=_compile_stage(), name="numba", why="numba is available")
            except Exception as error:  # noqa: BLE001 - not installed, or it cannot compile here: numpy draws the same picture
                _STAGE.update(name="numpy", why=f"numba unavailable ({type(error).__name__}: {error})"[:200])
        print(f"audiogram: stage {_STAGE['name']} ({_STAGE['why']})", file=sys.stderr, flush=True)
    return _STAGE["kernel"]


def stage_name() -> str:
    stage_kernel()
    return _STAGE["name"]


def disable_stage_kernel(why: str) -> None:
    _STAGE.update(kernel=None, name="numpy", why=why)
    print(f"audiogram: stage numpy ({why})", file=sys.stderr, flush=True)


def _compile_stage():
    import numba

    # no on-disk cache: a cached kernel remembers the module name it was compiled under, and the companion, a worker
    # (``__main__``) and the tests load this file under different names (L-2026-11-65); compiling takes about 0.8 s
    @numba.njit(cache=False, fastmath=True, nogil=True)
    def stage(canvas, bg, rr, aidx, core, halo, edge, rings, dash, inv_w2, weights, scale, core_gain, halo_gain, colour,
              y0, x0, ys0, ys1, xs0, xs1):  # pragma: no cover - compiled
        for y in range(ys0, ys1):
            gy = y - y0
            for x in range(xs0, xs1):
                gx = x - x0
                fade = edge[gy, gx]
                if fade <= 0.0:
                    continue  # outside the light: the background is already there
                r = rr[gy, gx]
                a = aidx[gy, gx]
                light = 0.0
                for k in range(rings.shape[0]):
                    d = r - rings[k, a]
                    q = d * d * inv_w2[k]
                    v = 0.0
                    if q < 30.0:  # exp(-30) is below one 8-bit step at any brightness
                        v = math.exp(-q) * dash[k, a]
                    if q < 750.0:
                        v += 0.22 * math.exp(-q * 0.04)
                    light += v * weights[k]
                light = (light * scale + core_gain * core[gy, gx] + halo_gain * halo[gy, gx]) * fade
                white = min(max(light - 1.05, 0.0), 1.0) * 0.35
                for c in range(3):
                    value = min(max(bg[y, x, c] + light * colour[c] + white, 0.0), 1.0)
                    canvas[y, x, c] = np.uint8(value * 255.0)

    # compile now (or load the cache), so a failure is a fallback here and not in the middle of a video
    tiny = np.zeros((2, 2, 3), np.uint8)
    grid = np.ones((2, 2), np.float32)
    stage(tiny, np.zeros((2, 2, 3), np.float32), grid, np.zeros((2, 2), np.int32), grid, grid, grid, np.ones((3, ANGLE_BINS), np.float32),
          np.ones((3, ANGLE_BINS), np.float32), np.ones(3, np.float32), np.ones(3, np.float32), np.float32(1), np.float32(0), np.float32(0),
          np.ones(3, np.float32), 0, 0, 0, 2, 0, 2)
    return stage


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


# ── audio features ──────────────────────────────────────────────────────────


def features(audio: np.ndarray, sr: int, fps: int, bands: int = 48) -> dict:
    """Per video frame: smoothed log-spectrum bands and level, plus the mono signal."""
    mono = audio.mean(axis=1) if audio.ndim > 1 else audio
    frames = math.ceil(len(mono) / sr * fps)
    size = 2048
    padded = np.concatenate([np.zeros(size // 2, np.float32), mono.astype(np.float32), np.zeros(size, np.float32)])
    window = np.hanning(size).astype(np.float32)
    edges = np.geomspace(90, min(8000, sr / 2 - 100), bands + 1)
    bins = np.fft.rfftfreq(size, 1 / sr)
    index = [np.where((bins >= lo) & (bins < hi))[0] for lo, hi in itertools.pairwise(edges)]
    spectrum = np.zeros((frames, bands), np.float32)
    level = np.zeros(frames, np.float32)
    for f in range(frames):
        start = int(f / fps * sr)
        chunk = padded[start : start + size]
        magnitude = np.abs(np.fft.rfft(chunk * window))
        spectrum[f] = [magnitude[i].mean() if len(i) else 0.0 for i in index]
        level[f] = np.sqrt(np.mean(chunk ** 2))
    spectrum = np.log1p(spectrum * 40.0)
    for f in range(1, frames):  # fast attack, slow release
        spectrum[f] = np.maximum(spectrum[f], spectrum[f - 1] * 0.72)
        level[f] = max(level[f], level[f - 1] * 0.80)
    return {"spectrum": spectrum, "level": level, "mono": mono.astype(np.float32), "frames": frames}


def normalise_per_cue(feats: dict, cues: list[dict], fps: int) -> None:
    """Scale level and spectrum by each cue's own loud parts, so that a whisper moves as much as a shout."""
    spectrum, level = feats["spectrum"], feats["level"]
    gain_s = np.full(len(level), 1.0 / (np.percentile(spectrum, 99) + 1e-6), np.float32)
    gain_l = np.full(len(level), 1.0 / (np.percentile(level, 99) + 1e-6), np.float32)
    for cue in cues:
        a, b = int(cue["start"] * fps), min(int(cue["end"] * fps) + 1, len(level))
        if b - a < 3:
            continue
        gain_s[a:b] = 1.0 / (np.percentile(spectrum[a:b], 97) + 1e-6)
        gain_l[a:b] = 1.0 / (np.percentile(level[a:b], 97) + 1e-6)
    feats["spectrum"] = np.clip(spectrum * gain_s[:, None], 0.0, 1.3)
    feats["level"] = np.clip(level * gain_l, 0.0, 1.3)


# ── captions ────────────────────────────────────────────────────────────────


def word_times(cue: dict, feats: dict, sr: int) -> list[tuple[str, float, float]]:
    """Estimate a start and end per word from the energy inside the cue (words take time in proportion to their
    letters, measured in spoken energy rather than seconds, so pauses do not shift the captions)."""
    words = cue.get("text", "").split()
    if not words:
        return []
    given = cue.get("words")  # measured word times ([text, start, end] per word of the text), e.g. forced alignment
    if isinstance(given, list) and len(given) == len(words):
        return [(word, float(item[1]), float(item[2])) for word, item in zip(words, given, strict=True)]
    start = cue.get("text_start", cue["start"])
    a, b = int(start * sr), int(cue["end"] * sr)
    piece = np.abs(feats["mono"][a:b])
    if len(piece) < sr // 10:
        return [(word, start, cue["end"]) for word in words]
    hop = sr // 100
    energy = piece[: len(piece) // hop * hop].reshape(-1, hop).mean(axis=1)
    energy = np.clip(energy - 0.08 * energy.max(), 0, None) + 1e-5 * energy.max()
    cumulative = np.concatenate([[0.0], np.cumsum(energy)])
    cumulative /= cumulative[-1]
    weights = np.array([len(word) + 1.5 for word in words], dtype=np.float64)
    marks = np.concatenate([[0.0], np.cumsum(weights) / weights.sum()])
    times = start + np.interp(marks, cumulative, np.arange(len(cumulative)) / 100.0)
    return [(word, float(times[i]), float(times[i + 1])) for i, word in enumerate(words)]


def chunks(timed: list[tuple[str, float, float]], max_chars: int) -> list[list[tuple[str, float, float]]]:
    """Split a line into caption chunks at sentence ends, or when a chunk gets long."""
    out, current, count = [], [], 0
    for item in timed:
        current.append(item)
        count += len(item[0]) + 1
        if (item[0][-1] in ".!?" and count > max_chars * 0.35) or count > max_chars:
            out.append(current)
            current, count = [], 0
    if current:
        if out and count < max_chars * 0.25:
            out[-1].extend(current)
        else:
            out.append(current)
    return out


# ── the renderer ────────────────────────────────────────────────────────────


class Audiogram:
    def __init__(self, audio_path: Path, spec: dict, fmt: str = "short", fps: int = 30):
        import soundfile as sf

        self.spec, self.fps, self.fmt, self.audio_path = spec, fps, fmt, Path(audio_path)
        self.width, self.height = FORMATS[fmt]
        audio, self.sr = sf.read(str(audio_path), dtype="float32")
        self.duration = len(audio) / self.sr
        self.cues = sorted(spec.get("cues") or [{"start": 0.0, "end": self.duration, "speaker": "voice", "text": ""}], key=lambda c: c["start"])
        self.speakers = dict(spec.get("speakers") or {})
        for index, key in enumerate(dict.fromkeys(cue["speaker"] for cue in self.cues)):
            entry = self.speakers.setdefault(key, {})
            entry.setdefault("label", key)
            entry.setdefault("color", PALETTE[index % len(PALETTE)])
            entry.setdefault("style", "orb")
        self.feats = features(audio, self.sr, fps)
        normalise_per_cue(self.feats, self.cues, fps)
        self.rng = np.random.default_rng(7)
        self._angle_index32 = None
        w, h = self.width, self.height
        unit = min(w, h)
        self.unit = unit
        if h > w:  # short: stage above, captions below, the lowest fifth stays free for a platform's own controls
            self.cx, self.cy, self.radius = w // 2, int(h * 0.40), unit * 0.235
            self.caption_x, self.caption_y, self.caption_w, self.caption_chars = w // 2, int(h * 0.665), w * 0.84, 34
        elif w > h:  # landscape: stage on the left, captions in the right column
            self.cx, self.cy, self.radius = int(w * 0.29), int(h * 0.56), h * 0.24
            self.caption_x, self.caption_y, self.caption_w, self.caption_chars = int(w * 0.69), int(h * 0.47), w * 0.50, 30
        else:
            self.cx, self.cy, self.radius = w // 2, int(h * 0.40), unit * 0.155
            self.caption_x, self.caption_y, self.caption_w, self.caption_chars = w // 2, int(h * 0.72), w * 0.86, 34
        if spec.get("hook"):  # a short's headline needs room above the stage
            if h > w:
                self.cy = int(h * 0.43)
            elif w == h:
                self.cy, self.radius = int(h * 0.47), unit * 0.13
        self.fonts = {"caption": font("caption", int(unit * 0.058)), "label": font("label", int(unit * 0.026)),
                      "title": font("label", int(unit * 0.034)), "small": font("label", int(unit * 0.021)),
                      "event": font("italic", int(unit * 0.036)), "counter": font("label", int(unit * 0.030)),
                      "hook": font("caption", int(unit * (0.060 if h > w else 0.050))), "card": font("caption", int(unit * 0.068)),
                      "card_text": font("label", int(unit * 0.036))}
        self._hook_lines = self._wrap(spec.get("hook") or "", self.fonts["hook"], w * (0.50 if w > h else 0.86), 2 if h >= w else 3)
        self._background()
        self._stage_grid()
        self.set_texts()

    def set_texts(self) -> None:
        """(Re)compute word times and caption chunks from the cues' texts."""
        for cue in self.cues:
            cue["_words"] = word_times(cue, self.feats, self.sr)
            cue["_chunks"] = chunks(cue["_words"], self.caption_chars)

    # static layers
    def _background(self) -> None:
        w, h = self.width, self.height
        y = np.linspace(0, 1, h, dtype=np.float32)[:, None]
        x = np.linspace(0, 1, w, dtype=np.float32)[None, :]
        top, bottom = rgb("#090C14"), rgb("#05060A")
        base = top[None, None, :] * (1 - y[..., None]) + bottom[None, None, :] * y[..., None]
        base = np.broadcast_to(base, (h, w, 3)).copy()
        vignette = 1.0 - 0.55 * (((x - 0.5) * 1.15) ** 2 + ((y - 0.45) * 0.95) ** 2)
        base *= np.clip(vignette, 0.25, 1.0)[..., None]
        base += self.rng.normal(0.0, 0.006, (h, w, 1)).astype(np.float32)  # a little grain against banding
        self.background = np.clip(base, 0, 1).astype(np.float32)
        self.background8 = (self.background * 255).astype(np.uint8)

    def _stage_grid(self) -> None:
        """Per-pixel radius and angle index of the stage region; everything a ring needs depends on the angle only."""
        half = int(self.radius * 2.15)
        self.half = half
        ys, xs = np.mgrid[-half:half, -half:half].astype(np.float32)
        self.rr = np.sqrt(xs ** 2 + ys ** 2)
        theta = np.arctan2(xs, -ys)  # 0 at the top
        self.angles = np.linspace(-np.pi, np.pi, ANGLE_BINS, endpoint=False, dtype=np.float32)
        self.angle_index = np.clip(((theta + np.pi) / (2 * np.pi) * ANGLE_BINS).astype(np.int32), 0, ANGLE_BINS - 1)
        self.angle_pos = np.abs(self.angles) / np.pi  # 0 at the top, 1 at the bottom, the same left and right
        edge = np.clip((half - self.rr) / (0.30 * half), 0.0, 1.0)
        self.edge = (edge * edge * (3 - 2 * edge)).astype(np.float32)  # the light ends before the edge of its region
        self.core = np.exp(-((self.rr / (self.radius * 0.50)) ** 2)).astype(np.float32)
        self.halo = np.exp(-((self.rr / (self.radius * 1.55)) ** 2)).astype(np.float32)
        self.x0, self.y0 = self.cx - half, self.cy - half
        self.ys0, self.ys1 = max(self.y0, 0), min(self.y0 + 2 * half, self.height)
        self.xs0, self.xs1 = max(self.x0, 0), min(self.x0 + 2 * half, self.width)

    # state at a time
    def _cue_at(self, t: float):
        current = None
        for cue in self.cues:
            if cue["start"] - 0.05 <= t <= cue["end"] + 0.25:
                current = cue
        return current

    def _previous(self, t: float):
        earlier = [cue for cue in self.cues if cue["end"] + 0.25 < t]
        return earlier[-1] if earlier else None

    def _is_orb(self, cue: dict) -> bool:
        return self.speakers[cue["speaker"]]["style"] == "orb"

    def _ring(self, t: float, frame: int, cue) -> dict | None:
        """Everything the light ring needs at a time that depends on the angle only (cheap): the three rings'
        radii and dash per angle bin, their widths and weights, and the light's scale and colour. ``None``: no orb."""
        last = self._previous(t)
        speaker = self.speakers[cue["speaker"]] if cue else None
        orb_cue = cue if cue and speaker["style"] == "orb" else None
        # the orb belongs to the last orb speaker; it idles while a person (line) or the announcer (plain) speaks
        owner = orb_cue or next((c for c in reversed(self.cues) if c["start"] <= t and self._is_orb(c)), None)
        if owner is None:
            owner = next((c for c in self.cues if self._is_orb(c)), None)
        if owner is None:
            return None
        mood_name = (orb_cue or {}).get("mood", "neutral")
        mood = MOODS.get(mood_name, MOODS["neutral"])
        colour = rgb(self.speakers[owner["speaker"]]["color"])
        if orb_cue is not None and last is not None and self._is_orb(last) and last["speaker"] != orb_cue["speaker"]:
            blend = ease((t - orb_cue["start"] + 0.05) / 0.4)
            colour = rgb(self.speakers[last["speaker"]]["color"]) * (1 - blend) + colour * blend
        if mood["tint"]:
            share = 0.75 if mood_name == "shout" else 0.45
            colour = colour * (1 - share) + rgb(mood["tint"]) * share
        active = 0.0
        if orb_cue is not None:
            active = ease((t - orb_cue["start"] + 0.05) / 0.25) * ease((orb_cue["end"] + 0.25 - t) / 0.3)
        frame = min(frame, self.feats["frames"] - 1)
        spectrum = self.feats["spectrum"][frame] * active
        level = float(self.feats["level"][frame]) * active
        angles, pos = self.angles, self.angle_pos
        shape = np.interp(pos, np.linspace(0, 1, len(spectrum)), spectrum)
        radius = self.radius
        breathe = 1.0 + 0.012 * math.sin(t * 1.7)
        tremble = mood["tremble"] * 0.012 * math.sin(t * 31.0) * (0.4 + level)
        sag = 1.0 + mood["sag"] * 0.07 * np.clip(-np.cos(angles), 0, 1) ** 2 * (0.5 + 0.5 * math.sin(t * 2.3) ** 2)
        jitter = 0.0
        if mood["jitter"]:
            noise = np.random.default_rng((7, frame)).normal(0, 1, 96)  # seeded per frame: the same picture in any process
            jitter = mood["jitter"] * level * np.interp(pos, np.linspace(0, 1, 96), noise)
        rings = np.empty((len(RINGS), ANGLE_BINS), np.float32)
        dash = np.ones((len(RINGS), ANGLE_BINS), np.float32)
        inv_w2 = np.empty(len(RINGS), np.float32)
        weights = np.empty(len(RINGS), np.float32)
        for k, (base, gain, sigma, weight) in enumerate(RINGS):
            wobble = 0.010 * np.sin(angles * (3 + k) + t * (0.9 + 0.4 * k) + k)
            rings[k] = radius * ((base + wobble + tremble) * breathe * sag + mood["gain"] * gain * shape + jitter)
            width = radius * sigma * mood["thick"] * (1.0 + 1.2 * level)
            inv_w2[k] = 1.0 / (width * width)
            weights[k] = weight
            if mood["dash"]:
                dash[k] = 0.25 + 0.75 * (0.5 + 0.5 * np.cos(angles * mood["dash"] + t * 1.5 * (1 if k % 2 else -1))) ** 3
        idle = 0.30 + 0.70 * active
        if cue is not None and orb_cue is None:  # someone outside the machine speaks: the ring waits, dimmed
            idle *= 0.45 if speaker["style"] == "line" else 0.22
        inner = (0.35 + 0.65 * idle) * mood["bright"]
        return {"rings": rings, "dash": dash, "dashed": bool(mood["dash"]), "inv_w2": inv_w2, "weights": weights,
                "scale": np.float32(idle * mood["bright"]), "core": np.float32((0.10 + 0.55 * level) * inner),
                "halo": np.float32((0.05 + 0.10 * level) * inner), "colour": colour.astype(np.float32)}

    def _stage(self, t: float, frame: int, cue) -> np.ndarray:
        """The orb region as additive light (float RGB), in numpy: the reference and the fallback."""
        ring = self._ring(t, frame, cue)
        if ring is None:
            return np.zeros((2 * self.half, 2 * self.half, 3), np.float32)
        light = np.zeros_like(self.rr)
        for k in range(len(RINGS)):
            distance = self.rr - ring["rings"][k][self.angle_index]
            distance *= distance
            line = np.exp(distance * np.float32(-ring["inv_w2"][k]))
            if ring["dashed"]:
                line *= ring["dash"][k][self.angle_index]
            line += np.float32(0.22) * np.exp(distance * np.float32(-ring["inv_w2"][k] / 25.0))
            line *= ring["weights"][k]
            light += line
        light *= ring["scale"]
        light += ring["core"] * self.core
        light += ring["halo"] * self.halo
        light *= self.edge
        white = np.clip(light - np.float32(1.05), 0, 1)[..., None] * np.float32(0.35)  # only the brightest parts burn towards white
        return light[..., None] * ring["colour"][None, None, :] + white

    def _paint_stage(self, canvas: np.ndarray, t: float, index: int, cue) -> None:
        """Light the stage region of the 8-bit ``canvas``: one fused pass when numba is available, else numpy."""
        kernel = stage_kernel()
        if kernel is not None:
            ring = self._ring(t, index, cue)
            if ring is None:
                return
            if self._angle_index32 is None:
                self._angle_index32 = np.ascontiguousarray(self.angle_index, dtype=np.int32)
            try:
                kernel(canvas, self.background, self.rr, self._angle_index32, self.core, self.halo, self.edge, ring["rings"], ring["dash"],
                       ring["inv_w2"], ring["weights"], ring["scale"], ring["core"], ring["halo"], ring["colour"],
                       self.y0, self.x0, self.ys0, self.ys1, self.xs0, self.xs1)
                return
            except Exception as error:  # noqa: BLE001 - any failure of the optimized path falls back, and says so
                disable_stage_kernel(f"numba stage failed ({type(error).__name__}: {error})")
                canvas[self.ys0 : self.ys1, self.xs0 : self.xs1] = self.background8[self.ys0 : self.ys1, self.xs0 : self.xs1]
        stage = self._stage(t, index, cue)
        sy, sx = self.ys0 - self.y0, self.xs0 - self.x0
        region = self.background[self.ys0 : self.ys1, self.xs0 : self.xs1] + stage[sy : sy + self.ys1 - self.ys0, sx : sx + self.xs1 - self.xs0]
        np.clip(region, 0, 1, out=region)
        canvas[self.ys0 : self.ys1, self.xs0 : self.xs1] = (region * 255).astype(np.uint8)

    def _waveform(self, image: Image.Image, t: float, cue: dict, colour: tuple[int, int, int]) -> None:
        """A person in the room: a row of bars across the stage, the live spectrum mirrored around the middle."""
        w, unit = self.width, self.unit
        strip_h = int(unit * 0.30)
        frame = min(int(t * self.fps), self.feats["frames"] - 1)
        active = ease((t - cue["start"] + 0.05) / 0.25) * ease((cue["end"] + 0.25 - t) / 0.3)
        spectrum = self.feats["spectrum"][frame]
        level = float(self.feats["level"][frame])
        half = 30
        heights = np.interp(np.linspace(0, 1, half) ** 1.25, np.linspace(0, 1, len(spectrum)), spectrum)
        heights = np.concatenate([heights[::-1], heights]) * np.sin(np.linspace(0.08, np.pi - 0.08, 2 * half)) ** 0.6
        heights = (0.02 + heights * (0.35 + 0.65 * level)) * active
        left, right = max(self.cx - self.radius * 1.62, w * 0.04), min(self.cx + self.radius * 1.62, w * 0.96)
        slot = (right - left) / (2 * half)
        bar = max(3.0, slot * 0.46)
        strip = Image.new("L", (w, strip_h), 0)
        pen = ImageDraw.Draw(strip)
        for index, height in enumerate(heights):
            x = left + (index + 0.5) * slot
            extent = max(bar / 2, float(height) * strip_h * 0.46)
            pen.rounded_rectangle((x - bar / 2, strip_h / 2 - extent, x + bar / 2, strip_h / 2 + extent), radius=bar / 2, fill=255)
        glow = strip.filter(ImageFilter.GaussianBlur(unit / 70))
        top = self.cy - strip_h // 2
        tinted = Image.new("RGB", (w, strip_h), colour)
        for layer, alpha in ((glow, 0.75), (strip, 1.0)):
            image.paste(tinted, (0, top), layer.point(lambda v, a=alpha * (0.25 + 0.75 * active): int(v * a)))

    def frame(self, t: float) -> Image.Image:
        index = int(t * self.fps)
        cue = self._cue_at(t)
        canvas = self.background8.copy()  # the background stays 8 bit; only the stage region is lit
        self._paint_stage(canvas, t, index, cue)
        image = Image.fromarray(canvas)
        if cue and cue.get("mood") == "shout" and self._is_orb(cue):
            amount = float(self.feats["level"][min(index, self.feats["frames"] - 1)]) * self.unit * 0.006
            dx, dy = np.random.default_rng((8, index)).normal(0, amount, 2)
            shake = (int(dx), int(dy))
            if shake != (0, 0):
                image = image.transform(image.size, Image.Transform.AFFINE, (1, 0, shake[0], 0, 1, shake[1]))
        if cue and self.speakers[cue["speaker"]]["style"] == "line":
            self._waveform(image, t, cue, rgb8(self.speakers[cue["speaker"]]["color"]))
        draw = ImageDraw.Draw(image, "RGBA")
        self._chrome(draw, t, cue)
        self._captions(draw, t, cue)
        self._end_card(draw, t)
        return image

    def _wrap(self, text: str, typeface, width: float, lines: int) -> list[str]:
        """``text`` broken into at most ``lines`` lines that fit ``width`` (the last one shortened with an ellipsis)."""
        words = text.split()
        if not words:
            return []
        pen = ImageDraw.Draw(Image.new("L", (8, 8)))
        out, line = [], ""
        for word in words:
            trial = f"{line} {word}".strip()
            if line and pen.textlength(trial, font=typeface) > width:
                out.append(line)
                line = word
            else:
                line = trial
        out.append(line)
        if len(out) > lines:
            out = out[:lines]
            while out[-1] and pen.textlength(out[-1] + "…", font=typeface) > width:
                out[-1] = out[-1].rsplit(" ", 1)[0] if " " in out[-1] else out[-1][:-1]
            out[-1] += "…"
        return out

    def _hook(self, draw: ImageDraw.ImageDraw, top: int, fade: int) -> None:
        """A short's headline: what a stranger reads first, above the stage (in the caption column when landscape)."""
        if not self._hook_lines:
            return
        w, h = self.width, self.height
        line_height = int(self.fonts["hook"].size * 1.22)
        x, y = (self.caption_x, int(h * 0.25)) if w > h else (w // 2, top)
        for k, text in enumerate(self._hook_lines):
            draw.text((x, y + k * line_height), text, font=self.fonts["hook"], fill=(250, 251, 255, fade), anchor="ma")

    def _end_card(self, draw: ImageDraw.ImageDraw, t: float) -> None:
        """The end of a short: the stage dims, the work's title and a line (where to hear it) come up."""
        card = self.spec.get("end_card") or {}
        start = float(card.get("start", self.duration))
        if not card.get("text") or t < start:
            return
        w, h, unit = self.width, self.height, self.unit
        light = ease((t - start) / 0.6)
        draw.rectangle((0, 0, w, h), fill=(5, 6, 10, int(190 * light)))
        alpha = int(255 * light * ease((self.duration - t) / 0.4 + 0.25))
        cy = int(h * (0.42 if h > w else 0.45))
        title = self._wrap(self.spec.get("title") or "", self.fonts["card"], w * 0.84, 2)
        line_height = int(self.fonts["card"].size * 1.2)
        for k, text in enumerate(title):
            draw.text((w // 2, cy + (k - len(title)) * line_height), text, font=self.fonts["card"], fill=(250, 251, 255, alpha), anchor="ma")
        line = "" if card["text"].strip().lower() == (self.spec.get("title") or "").strip().lower() else card["text"]
        for k, text in enumerate(self._wrap(line, self.fonts["card_text"], w * 0.80, 3)):
            draw.text((w // 2, cy + int(unit * 0.035) + k * int(self.fonts["card_text"].size * 1.3)), text, font=self.fonts["card_text"],
                      fill=(190, 198, 215, alpha), anchor="ma")

    def _title_line(self, draw: ImageDraw.ImageDraw, margin: int) -> str:
        """The title in capitals, shortened with an ellipsis where it would reach the small print on the right."""
        if getattr(self, "_title_cache", None) is None:
            text = (self.spec.get("title") or "").upper()
            room = self.width - 2 * margin
            if self.spec.get("disclosure"):
                room -= draw.textbbox((0, 0), self.spec["disclosure"], font=self.fonts["small"])[2] + int(self.unit * 0.04)
            while text and draw.textlength(text, font=self.fonts["title"]) > room:
                text = text[:-2].rstrip() + "…"
            self._title_cache = text
        return self._title_cache

    def _shelf_keys(self, t: float) -> list[str]:
        """Who is on the shelf: everybody, or in a short the speakers of the clip heard now."""
        keys = [key for key, entry in self.speakers.items() if entry.get("shelf", True)]
        clips = [clip for clip in self.spec.get("clips") or [] if clip.get("speakers")]
        if not clips:
            return keys
        now = next((clip for clip in clips if clip["start"] <= t <= clip["end"] + 0.4), None)
        if now is None:
            now = min(clips, key=lambda clip: abs(clip["start"] - t))
        return [key for key in keys if key in set(now["speakers"])]

    @staticmethod
    def _shelf_rows(keys: list[str], widths: dict, room: float, dot: int, gap: int, pad: int) -> list[list[str]]:
        """One row when it fits, else two balanced rows (as always); only when a half does not fit either, rows fill
        up one after the other (at most three; who does not fit is left off rather than drawn off the frame)."""
        def width(row):
            return sum(widths[key] for key in row) + len(row) * (dot * 2 + pad) + gap * (len(row) - 1)

        if width(keys) <= room:
            return [keys]
        halves = [keys[: (len(keys) + 1) // 2], keys[(len(keys) + 1) // 2 :]]
        if all(width(row) <= room for row in halves):
            return halves
        rows: list[list[str]] = [[]]
        for key in keys:
            if rows[-1] and width([*rows[-1], key]) > room:
                if len(rows) == 3:
                    break
                rows.append([])
            rows[-1].append(key)
        return rows

    def _most_shelf_rows(self, draw: ImageDraw.ImageDraw, margin: int) -> int:
        if getattr(self, "_shelf_most", None) is None:
            unit = self.unit
            dot, gap, pad = int(unit * 0.011), int(unit * 0.045), int(unit * 0.014)
            sets = [self._shelf_keys(clip["start"]) for clip in self.spec.get("clips") or []] or [self._shelf_keys(0.0)]
            most = 0
            for keys in sets:
                if len(keys) > 1:
                    widths = {key: draw.textbbox((0, 0), self.speakers[key]["label"], font=self.fonts["label"])[2] for key in keys}
                    most = max(most, len(self._shelf_rows(keys, widths, self.width - 2 * margin, dot, gap, pad)))
            self._shelf_most = most
        return self._shelf_most

    def _chrome(self, draw: ImageDraw.ImageDraw, t: float, cue) -> None:
        w, h, unit = self.width, self.height, self.unit
        margin = int(unit * 0.06)
        fade = int(255 * ease(t / 0.8) * ease((self.duration - t) / 0.6))
        if self.spec.get("title"):
            draw.text((margin, margin), self._title_line(draw, margin), font=self.fonts["title"], fill=(235, 238, 245, fade))
        subtitle = self.spec.get("subtitle")
        for clip in self.spec.get("clips") or []:  # a short from several places: where the passage heard now comes from
            if clip["start"] <= t <= clip["end"] + 0.4:
                subtitle = clip.get("label") or subtitle
        if subtitle:
            draw.text((margin, margin + int(unit * 0.046)), subtitle, font=self.fonts["small"], fill=(150, 158, 175, fade))
        if self.spec.get("disclosure"):
            box = draw.textbbox((0, 0), self.spec["disclosure"], font=self.fonts["small"])
            draw.text((w - margin - box[2], margin + int(unit * 0.008)), self.spec["disclosure"], font=self.fonts["small"], fill=(150, 158, 175, fade))
        # the shelf: who is in this piece, the active one lit (a square short with a headline has no room for both)
        keys = self._shelf_keys(t)
        if self._hook_lines and w == h:
            keys = []
        shelf_rows = 0
        if len(keys) > 1:
            shelf_y = margin + int(unit * 0.125)
            widths = {key: draw.textbbox((0, 0), self.speakers[key]["label"], font=self.fonts["label"])[2] for key in keys}
            dot, gap, pad = int(unit * 0.011), int(unit * 0.045), int(unit * 0.014)
            rows = self._shelf_rows(keys, widths, w - 2 * margin, dot, gap, pad)
            shelf_rows = len(rows)

            def row_width(row):
                return sum(widths[key] for key in row) + len(row) * (dot * 2 + pad) + gap * (len(row) - 1)

            for row_index, row in enumerate(rows):
                x = (w - row_width(row)) // 2
                y = shelf_y + row_index * int(unit * 0.042)
                for key in row:
                    on = cue is not None and cue["speaker"] == key
                    colour = rgb8(self.speakers[key]["color"])
                    alpha = int(fade * (1.0 if on else 0.38))
                    if on:
                        draw.ellipse((x - dot * 0.8, y - dot * 1.8, x + dot * 2.8, y + dot * 1.8), fill=(*colour, int(fade * 0.22)))
                    draw.ellipse((x, y - dot, x + 2 * dot, y + dot), fill=(*colour, alpha))
                    draw.text((x + 2 * dot + pad, y), self.speakers[key]["label"], font=self.fonts["label"], fill=(235, 238, 245, alpha), anchor="lm")
                    x += 2 * dot + pad + widths[key] + gap
        if self._hook_lines:
            # the headline stays where it is when the shelf changes (a square short has no shelf beside a headline)
            rows = 0 if w == h else max(shelf_rows, self._most_shelf_rows(draw, margin))
            top = margin + int(unit * (0.125 + 0.042 * rows + 0.035)) if rows else margin + int(unit * 0.105)
            self._hook(draw, top, int(fade * ease((self.spec.get("end_card") or {}).get("start", self.duration) - t + 0.6)))
        for counter in self.spec.get("counters") or []:
            if counter["start"] <= t <= counter.get("end", self.duration):
                seconds = t - counter["start"]
                text = f"{counter['label']}   {int(seconds // 60):02d}:{seconds % 60:04.1f}"
                alpha = int(fade * 0.75 * ease((t - counter["start"]) / 0.6))
                draw.text((self.cx, self.cy + int(self.radius * 1.42)), text, font=self.fonts["counter"], fill=(170, 180, 200, alpha), anchor="mm")
        bar_y = h - margin
        draw.rounded_rectangle((margin, bar_y - 3, w - margin, bar_y + 3), radius=3, fill=(255, 255, 255, int(fade * 0.10)))
        colour = rgb8(self.speakers[cue["speaker"]]["color"]) if cue else (235, 238, 245)
        draw.rounded_rectangle((margin, bar_y - 3, margin + (w - 2 * margin) * t / self.duration, bar_y + 3), radius=3, fill=(*colour, int(fade * 0.85)))

    def _captions(self, draw: ImageDraw.ImageDraw, t: float, cue) -> None:
        if cue is None:
            return
        unit, cx, y = self.unit, self.caption_x, self.caption_y
        speaker = self.speakers[cue["speaker"]]
        colour = rgb8(speaker["color"])
        appear = ease((t - cue["start"] + 0.05) / 0.2) * ease((cue["end"] + 0.25 - t) / 0.25)
        draw.text((cx, y - int(unit * 0.062)), speaker["label"].upper(), font=self.fonts["label"], fill=(*colour, int(235 * appear)), anchor="mm")
        text_start = cue.get("text_start", cue["start"])
        if cue.get("event") and t < text_start + 0.15:
            draw.text((cx, y + int(unit * 0.03)), f"[{cue['event']}]", font=self.fonts["event"], fill=(200, 206, 220, int(220 * appear)), anchor="mm")
            return
        parts = cue["_chunks"]
        if not parts:
            return
        current = parts[0]
        for part in parts:
            if t >= part[0][1] - 0.12:
                current = part
        caption = self.fonts["caption"]
        space = draw.textlength(" ", font=caption)
        lines, line, used = [], [], 0.0
        for word in current:  # wrap the chunk into centred lines
            length = draw.textlength(word[0], font=caption)
            if line and used + space + length > self.caption_w:
                lines.append((line, used))
                line, used = [], 0.0
            used += (space if line else 0.0) + length
            line.append((word, length))
        lines.append((line, used))
        chunk_in = ease((t - current[0][1] + 0.12) / 0.18)
        line_height = int(unit * 0.078)
        for row, (items, used) in enumerate(lines):
            x = cx - used / 2
            for (word, begin, end), length in items:
                if t >= end:
                    fill = (245, 247, 252, int(255 * appear * chunk_in))  # said
                elif t >= begin - 0.03:
                    fill = (*colour, int(255 * appear * chunk_in))  # being said
                else:
                    fill = (245, 247, 252, int(95 * appear * chunk_in))  # to come
                draw.text((x, y + row * line_height), word, font=caption, fill=fill)
                x += length + space

    # output
    def subtitles(self) -> str:
        """The captions as SubRip text: one entry per caption chunk, the speaker named at the start of each cue,
        non-verbal events as "[...]". A sidecar for players and platforms; the video carries its captions anyway."""

        def stamp(t: float) -> str:
            ms = round(t * 1000)
            return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

        entries = []
        for cue in self.cues:
            label = self.speakers[cue["speaker"]]["label"]
            text_start = cue.get("text_start", cue["start"])
            if cue.get("event") and text_start > cue["start"] + 0.2:
                entries.append((cue["start"], text_start, f"{label}: [{cue['event']}]"))
            for index, part in enumerate(cue["_chunks"]):
                words = " ".join(word for word, _a, _b in part)
                entries.append((part[0][1], max(part[-1][2], part[0][1] + 0.3), f"{label}: {words}" if index == 0 else words))
        return "".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n" for n, (a, b, text) in enumerate(entries, start=1))

    def still(self, t: float, out: Path) -> None:
        self.frame(t).save(out)

    def frame_range(self, start: float = 0.0, end: float | None = None) -> tuple[int, int]:
        """Global frame indices ``[first, last)`` for a stretch in seconds; frame ``k`` shows the time ``k / fps``."""
        end = min(end or self.duration, self.duration)
        return round(start * self.fps), round(end * self.fps)

    def frames(self, first: int, last: int) -> Iterable[bytes]:
        for index in range(first, last):
            yield self.frame(index / self.fps).tobytes()

    def worker_spec(self) -> dict:
        """The spec as this instance uses it (texts set after loading included), for a worker process."""
        return {**self.spec, "speakers": self.speakers,
                "cues": [{key: value for key, value in cue.items() if not key.startswith("_")} for cue in self.cues]}

    def render(self, audio_path: Path, out: Path, crf: int = 19, start: float = 0.0, end: float | None = None, *,
               workers: int = 1, progress: Callable[[int, int], None] | None = None, metadata: dict | None = None) -> None:
        """Draw, encode and add ``audio_path`` as the sound. ``workers > 1`` draws stretches in parallel processes;
        ``progress(done, total)`` is called now and then (it may raise to stop the render)."""
        first, last = self.frame_range(start, end)
        total = last - first
        report = progress or (lambda done, total: None)
        stage_kernel()  # choose and log once here; every worker process chooses (and compiles, about 0.8 s) for itself
        with tempfile.TemporaryDirectory(prefix="audiogram-") as folder:
            temp = Path(folder)
            segments = None
            if workers > 1 and total >= self.fps * 20 and not getattr(sys, "frozen", False):
                spec_path = temp / "spec.json"
                spec_path.write_text(json.dumps(self.worker_spec(), ensure_ascii=False), encoding="utf-8")

                def command(a: int, b: int, segment: Path) -> list[str]:
                    return [sys.executable, str(Path(__file__).resolve()), "--audio", str(self.audio_path), "--spec", str(spec_path),
                            "--format", self.fmt, "--fps", str(self.fps), "--crf", str(crf), "--frames", f"{a}:{b}", "--threads", "2",
                            "--out", str(segment)]

                try:
                    segments = encode_parallel(command, first, last, workers, temp, report)
                except ParallelRenderError as error:  # the in-process path below always works; say why it is used
                    print(f"audiogram: parallel rendering failed ({error}); drawing in this process", flush=True)
            if segments is None:
                segments = [temp / "video.mp4"]
                encode_video(self.frames(first, last), (self.width, self.height), self.fps, segments[0], crf,
                             on_frame=lambda n: report(n, total) if n % self.fps == 0 else None)
            report(total, total)
            finished = temp / f"finished{Path(out).suffix}"
            mux(segments, audio_path, finished, start=first / self.fps, duration=total / self.fps, metadata=metadata)
            shutil.move(str(finished), str(out))  # only a finished file ever appears at ``out``


# ── encoding: knows frames and files, not what is drawn ─────────────────────


class ParallelRenderError(RuntimeError):
    pass


def _ffmpeg() -> str:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg not found on PATH")
    return ffmpeg


def encode_video(frames: Iterable[bytes], size: tuple[int, int], fps: int, out: Path, crf: int = 19, *, threads: int | None = None,
                 on_frame: Callable[[int], None] | None = None) -> None:
    """RGB24 frames -> a silent H.264 file."""
    command = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps),
               "-i", "-", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
               *(["-threads", str(threads)] if threads else []), str(out)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    try:
        for n, frame in enumerate(frames, start=1):
            process.stdin.write(frame)
            if on_frame:
                on_frame(n)
    except BaseException:
        process.kill()
        process.wait()
        raise
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass
    if process.wait() != 0:
        raise SystemExit("ffmpeg failed")


def encode_parallel(command: Callable[[int, int, Path], list[str]], first: int, last: int, workers: int, folder: Path,
                    progress: Callable[[int, int], None]) -> list[Path]:
    """Frames ``[first, last)`` in ``workers`` contiguous stretches, each drawn and encoded by its own process
    (``command(a, b, segment)`` starts it; it prints ``@<frames done>`` lines). Returns the segments in order.
    ``progress`` may raise (a cancelled job): every worker is stopped."""
    total = last - first
    count = max(1, min(workers, total // 60 or 1))
    bounds = [first + total * k // count for k in range(count + 1)]
    done = [0] * count
    segments = [folder / f"part{k:02d}.mp4" for k in range(count)]
    flags = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # Windows: voices being rendered keep their priority
    processes: list[subprocess.Popen] = []
    readers: list[threading.Thread] = []

    def read(k: int, stream) -> None:
        for line in stream:
            if line.startswith("@"):
                try:
                    done[k] = int(line[1:])
                except ValueError:
                    pass

    try:
        for k in range(count):
            with (folder / f"part{k:02d}.log").open("w", encoding="utf-8") as log:
                try:
                    process = subprocess.Popen(command(bounds[k], bounds[k + 1], segments[k]), stdout=subprocess.PIPE, stderr=log,
                                               text=True, creationflags=flags)
                except OSError as error:
                    raise ParallelRenderError(f"a worker could not start: {error}") from error
            processes.append(process)
            reader = threading.Thread(target=read, args=(k, process.stdout), daemon=True)
            reader.start()
            readers.append(reader)
        while any(process.poll() is None for process in processes):
            progress(sum(done), total)
            time.sleep(0.5)
        for reader in readers:
            reader.join(timeout=5)
        failed = [k for k, process in enumerate(processes) if process.returncode != 0 or not segments[k].is_file()]
        if failed:
            tail = (folder / f"part{failed[0]:02d}.log").read_text(encoding="utf-8", errors="replace").strip()[-300:]
            raise ParallelRenderError(f"worker {failed[0] + 1} of {count} failed: {tail or 'no output'}")
        return segments
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
            if process.stdout:
                process.stdout.close()


def mux(segments: list[Path], audio_path: Path, out: Path, *, start: float = 0.0, duration: float | None = None,
        metadata: dict | None = None) -> None:
    """Join silent segments without re-encoding and add the sound (AAC), ready for streaming (faststart)."""
    listing = segments[0].parent / f"{out.stem}.parts.txt"  # beside the segments: short temp path (Windows MAX_PATH)
    listing.write_text("".join(f"file '{segment.resolve().as_posix()}'\n" for segment in segments), encoding="utf-8")
    tags = [arg for key, value in (metadata or {}).items() if value for arg in ("-metadata", f"{key}={value}")]
    command = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
               "-ss", f"{start:.3f}", *(["-t", f"{duration:.3f}"] if duration else []), "-i", str(audio_path),
               "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", *tags, "-movflags", "+faststart",
               "-shortest", str(out)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    finally:
        listing.unlink(missing_ok=True)
    if result.returncode != 0:
        out.unlink(missing_ok=True)
        raise SystemExit(f"ffmpeg failed: {result.stderr.strip()[-300:]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--audio", required=True, type=Path)
    parser.add_argument("--spec", type=Path, help="cue sheet (JSON); without it the whole file is one cue")
    parser.add_argument("--text", default="", help="without --spec: the words of the take")
    parser.add_argument("--speaker", default="Voice", help="without --spec: the speaker's label")
    parser.add_argument("--title", default=None)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--format", default="short", choices=sorted(FORMATS))
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--crf", type=int, default=19)
    parser.add_argument("--still", type=float, nargs="*", help="write PNG stills at these seconds instead of a video")
    parser.add_argument("--srt", type=Path, help="also write the captions as a SubRip (.srt) file")
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--end", type=float, default=None)
    parser.add_argument("--workers", type=int, default=1, help="draw in this many processes at once")
    parser.add_argument("--frames", default=None, help="worker mode: draw frames A:B into a silent segment at --out")
    parser.add_argument("--threads", type=int, default=None, help="worker mode: encoder threads")
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text(encoding="utf-8")) if args.spec else {"speakers": {"voice": {"label": args.speaker}}, "cues": []}
    if args.title:
        spec["title"] = args.title
    gram = Audiogram(args.audio, spec, args.format, args.fps)
    if not args.spec:
        gram.cues[0]["text"] = args.text
        gram.set_texts()
    if args.srt:
        args.srt.write_text(gram.subtitles(), encoding="utf-8")
        print(args.srt)
    if args.still is not None:
        for second in args.still or [gram.duration / 2]:
            target = args.out.with_name(f"{args.out.stem}-{second:07.2f}.png")
            gram.still(second, target)
            print(target)
        return
    if args.frames:
        first, last = (int(value) for value in args.frames.split(":"))
        encode_video(gram.frames(first, last), (gram.width, gram.height), gram.fps, args.out, args.crf, threads=args.threads,
                     on_frame=lambda n: print(f"@{n}", flush=True) if n % 15 == 0 else None)
        return
    gram.render(args.audio, args.out, args.crf, args.start, args.end, workers=args.workers,
                progress=lambda done, total: print(f"  {done / gram.fps:6.1f} / {total / gram.fps:.1f} s", flush=True))
    print(args.out)


if __name__ == "__main__":
    main()
