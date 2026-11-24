"""An optional underscore for the showcase mixes: a quiet synthesized pad, no samples, no external music.

Deterministic and small on purpose. It enters under the line where the clone breaks down, moves through four slow
chords and resolves when the piece says good night; it is gone before the closing announcement. It is a separate
variant of the mix (``*_full-score.wav``): the plain mixes and the comparison with stock stay untouched, and the same
layer is added to both versions.
"""

from __future__ import annotations

import numpy as np

# D minor (add 9) -> B flat major 7 -> F major (add 9) -> C major (sus 2 -> major): from grief to a quiet "yes"
CHORDS = [
    (38, 50, 57, 62, 65, 69, 76),
    (34, 46, 53, 58, 62, 65, 69),
    (41, 53, 57, 60, 65, 69, 72),
    (36, 48, 55, 60, 62, 67, 72),
]


def _note(midi: int, seconds: float, sr: int, rng) -> np.ndarray:
    """One soft voice: a few partials, two slightly detuned copies per channel, slow attack and release."""
    t = np.arange(int(seconds * sr)) / sr
    freq = 440.0 * 2 ** ((midi - 69) / 12)
    out = np.zeros((len(t), 2), np.float32)
    for channel, detune in enumerate((-0.0018, 0.0021)):
        wave = np.zeros(len(t))
        for partial, weight in ((1, 1.0), (2, 0.32), (3, 0.12), (4, 0.05)):
            phase = rng.uniform(0, 2 * np.pi)
            drift = 1.0 + 0.0009 * np.sin(2 * np.pi * rng.uniform(0.08, 0.2) * t + rng.uniform(0, 6))
            wave += weight / (1 + 0.004 * freq * partial) * np.sin(2 * np.pi * freq * partial * (1 + detune) * drift * t + phase)
        out[:, channel] = wave
    attack, release = min(2.8, seconds * 0.35), min(3.5, seconds * 0.4)
    envelope = np.minimum(1.0, t / attack) ** 1.5 * np.minimum(1.0, (seconds - t) / release) ** 1.5
    return out * envelope[:, None].astype(np.float32)


def pad(total_samples: int, sr: int, start_s: float, resolve_s: float, end_s: float, level_db: float = -44.0, seed: int = 25) -> np.ndarray:
    """Stereo underscore from ``start_s`` to ``end_s``; the last chord arrives at ``resolve_s``."""
    rng = np.random.default_rng(seed)
    out = np.zeros((total_samples, 2), np.float32)
    span = max(resolve_s - start_s, 12.0)
    step = span / (len(CHORDS) - 1)
    for index, chord in enumerate(CHORDS):
        begin = start_s + index * step
        length = (end_s - begin + 2.0) if index == len(CHORDS) - 1 else step + 4.5  # chords overlap: no gap, no hard change
        for midi in chord:
            note = _note(midi, length, sr, rng) * (0.6 if midi < 45 else 1.0)
            a = int(begin * sr)
            b = min(a + len(note), total_samples)
            if b > a:
                out[a:b] += note[: b - a]
    # darker than a raw additive pad: a gentle one-pole low-pass
    from scipy.signal import lfilter

    alpha = float(np.exp(-2 * np.pi * 1800.0 / sr))
    out = lfilter([1 - alpha], [1.0, -alpha], out, axis=0).astype(np.float32)
    active = out[int(start_s * sr) : int(end_s * sr)]
    rms = float(np.sqrt(np.mean(active ** 2))) if len(active) else 0.0
    if rms > 0:
        out *= 10 ** (level_db / 20) / rms
    fade = int(3.0 * sr)
    stop = min(int(end_s * sr), total_samples)
    if stop > fade:
        out[stop - fade : stop] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None] ** 2
    out[stop:] = 0.0
    return out


def from_file(path, total_samples: int, sr: int, start_s: float, end_s: float, level_db: float = -44.0) -> np.ndarray:
    """An external piece of music (any format ffmpeg reads) as the underscore: placed from ``start_s`` to ``end_s``,
    looped with a crossfade if it is shorter, faded in and out, at the same level as the synthesized pad."""
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("ffmpeg not found on PATH")
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"], check=True, capture_output=True).stdout
    music = np.frombuffer(raw, dtype=np.float32).reshape(-1, 2)
    need = int((end_s - start_s) * sr)
    cross = int(3.0 * sr)
    piece = music
    while len(piece) < need and len(music) > 2 * cross:  # loop: the end of one pass fades into the start of the next
        ramp = np.linspace(0, 1, cross, dtype=np.float32)[:, None]
        piece = np.concatenate([piece[:-cross], piece[-cross:] * (1 - ramp) + music[:cross] * ramp, music[cross:]])
    piece = piece[:need].copy()
    rms = float(np.sqrt(np.mean(piece ** 2))) if len(piece) else 0.0
    if rms > 0:
        piece *= 10 ** (level_db / 20) / rms
    fade_in, fade_out = min(int(2.5 * sr), len(piece) // 3), min(int(4.0 * sr), len(piece) // 3)
    piece[:fade_in] *= np.linspace(0, 1, fade_in, dtype=np.float32)[:, None] ** 2
    piece[len(piece) - fade_out :] *= np.linspace(1, 0, fade_out, dtype=np.float32)[:, None] ** 2
    out = np.zeros((total_samples, 2), np.float32)
    a = max(int(start_s * sr), 0)
    b = min(a + len(piece), total_samples)
    out[a:b] = piece[: b - a]
    return out
