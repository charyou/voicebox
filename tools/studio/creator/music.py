"""Music: the tracks of a work, the score of a part, and the music in a cut (ADR-0011).

* A **track** belongs to the work (``work["music"]``, files under ``works/<work>/music``) so a show keeps its theme
  from episode to episode. Tracks are imported (a file the author made with an external generator, or their own).
* A **score** belongs to a part (``part["score"]``): a musical idea and a few **cues**. A cue is anchored to passages
  (``from`` / ``to`` segment ids, usually the first and last passage of scenes), never to seconds, so it follows the
  speech when takes, pauses or timing change. A cue without a track is a slot that waits for one; it carries the
  prompt the author can paste into a music generator.
* The **mix** happens when a cut is made (``production.cut``): the speech montage as before, then every cue becomes
  a music bed - looped if the track is shorter than its span, faded in and out, ducked under speech and lifted in the
  gaps. Changing a track or a fade makes a new cut from the same takes in seconds; no voice is rendered again. A cut
  with music is 48 kHz stereo and keeps the voice and the music as separate files beside the master.

numpy only (imported lazily); decoding uses ffmpeg when it is installed, plain PCM WAV otherwise.
"""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

from . import mix as mx

MASTER_RATE = 48000
ROLES = ("intro", "underscore", "transition", "outro")
LEVELS = {"low": -21.0, "medium": -17.0, "high": -13.0}  # active level of a bed under speech, relative to the speech
DEFAULTS = {"level_db": -17.0, "fade_in_s": 2.5, "fade_out_s": 3.5, "lead_in_s": 0.0, "tail_s": 0.0, "offset_s": 0.0, "duck": True}
SWELL_DB = 7.0           # how much a ducked bed rises where nobody speaks
SWELL_MIN_GAP_S = 1.2    # shorter gaps stay ducked: no pumping between sentences
LOOP_CROSSFADE_S = 2.0
MAX_CUES = 8
MAX_TRACK_S = 20 * 60
AUDIO_TYPES = (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".webm")

# What a music generator needs to make a usable underscore (Studio-owned model knowledge, checked 2026-11-26 against
# Google's Lyria 3 / Gemini app prompting tips: genre, mood, tempo, instruments, "instrumental", structure; tracks are
# about 30 s (Lyria 3) up to about 3 min (Lyria 3 Pro and later) - the Creator loops a bed that is shorter than its span).
GENERATOR_GUIDE = """How to write a prompt for a text-to-music generator (Gemini / Lyria and similar), for music under a voice:
- English, 40-90 words, one paragraph, no lyrics.
- Start with the genre or style and its era or setting, then the mood, then the tempo in BPM and the feel.
- Name 2-4 instruments and how they play (soft felt piano, pizzicato strings, warm analog pad, brushed drums).
- Always say "instrumental, no vocals". Under narration ask for a sparse, steady arrangement that leaves room for a
  voice: no lead melody in the voice's range, no sudden hits or drops, a consistent texture.
- Describe the shape: a soft beginning, how it develops, and an ending (a gentle fade or a resolved final chord).
  For a bed longer than about two minutes ask for an even, loopable texture.
- For a sting or transition: 5-15 seconds, one clear gesture (a swell, a chime, a resolving chord).
- Never ask for the style of a named living artist or a copyrighted piece."""

SCORE_INSTRUCTIONS = """You are the music supervisor of an audio production: a narrated story, an audio play or a podcast episode. Develop a
musical idea for this part from its interpretation, and turn it into a few music cues that make the production
atmospheric without competing with the voices.

Principles:
- Music serves the words. Most stories need one or two beds, not one per scene. Silence is a valid choice: a quiet,
  intimate or very dialogue-heavy part may get only an intro and an outro, or no music at all (return no cues).
- Shape a dramaturgy across the whole part: where the music opens the world, where it holds back, where it carries a
  change of scene, where it resolves. A cue spans consecutive passages: name its first and last passage ("from", "to")
  so that it starts and stops exactly where the story asks for it (it may stop before a reveal and leave the punchline
  dry); "scenes" is a shortcut for whole scenes.
- A recurring show reuses its theme: if the work already has a track for an intro or outro, use that track again.
  Reuse any existing track that fits; ask for a new one only where nothing fits.
- Roles: "intro" (opens the part; music alone for a few seconds before the first words), "underscore" (a bed under a
  stretch of speech), "transition" (a short bridge between scenes), "outro" (closes the part after the last words).
- Level under speech: "low" for dense or delicate speech, "medium" by default, "high" only for sparse moments.

""" + GENERATOR_GUIDE + """

Return a JSON object:
{"idea": "two or three sentences in the language of the work: the musical idea and how it develops across the part",
 "cues": [{"from": "first passage id", "to": "last passage id", "role": "intro" | "underscore" | "transition" | "outro",
           "mood": "three or four words", "track": "id of an existing track to reuse, or null",
           "prompt": "the prompt for the music generator (only when no existing track is used)",
           "level": "low" | "medium" | "high", "lead_in_s": seconds of music alone before the first words of the cue (0-8),
           "tail_s": seconds of music after its last words (0-8), "fade_in_s": 0.5-8, "fade_out_s": 0.5-10}]}"""


# ── tracks ───────────────────────────────────────────────────────────────


def ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


def decode(path: Path, rate: int = MASTER_RATE):
    """``(frames, 2)`` float32 at ``rate``. ffmpeg reads any common format; without it only PCM WAV is read."""
    import numpy as np

    tool = ffmpeg()
    if tool:
        result = subprocess.run([tool, "-hide_banner", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(rate), "-"],
                                capture_output=True, timeout=300, check=False)
        if result.returncode != 0 or not result.stdout:
            raise ValueError((result.stderr or b"").decode("utf-8", "replace").strip()[:200] or "the file could not be decoded")
        return np.frombuffer(result.stdout, dtype="<f4").reshape(-1, 2).copy()
    if path.suffix.lower() != ".wav":
        raise ValueError("Reading this format needs ffmpeg on this computer; WAV files work without it.")
    with wave.open(str(path), "rb") as handle:
        channels, width, source_rate, frames = handle.getnchannels(), handle.getsampwidth(), handle.getframerate(), handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2:
        raise ValueError("Without ffmpeg only 16-bit WAV files can be read.")
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float32).reshape(-1, channels) / 32768.0
    samples = samples[:, :2] if channels >= 2 else np.repeat(samples, 2, axis=1)
    if source_rate != rate:
        samples = np.stack([mx._resample(samples[:, c], source_rate, rate) for c in range(2)], axis=1)
    return samples.astype(np.float32)


def analyse(samples, rate: int = MASTER_RATE) -> dict:
    import numpy as np

    mono = samples.mean(axis=1) if samples.ndim == 2 else samples
    return {"duration_s": round(len(mono) / rate, 2), "active_db": round(mx.active_db(mono, rate), 1),
            "peak": round(float(np.max(np.abs(samples))) if len(samples) else 0.0, 3)}


def sha(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:16]


def safe_title(name: str) -> str:
    stem = Path(name or "track").stem
    return re.sub(r"[_]+", " ", stem).strip()[:80] or "Track"


# ── score ────────────────────────────────────────────────────────────────


def _number(value: Any, low: float, high: float, default: float) -> float:
    try:
        return round(min(high, max(low, float(value))), 2)
    except (TypeError, ValueError):
        return default


def normalise_cue(raw: dict, part: dict, tracks: dict[str, dict], number: int) -> dict | None:
    """A cue as stored: anchors that exist, bounded numbers, a known track or none."""
    order = [s["id"] for s in part.get("segments", [])]
    first, last = raw.get("from"), raw.get("to")
    if first not in order:
        return None
    if last is not None and (last not in order or order.index(last) < order.index(first)):
        last = None
    level = raw.get("level")
    cue = {
        "id": str(raw.get("id") or f"q{number:02d}")[:12], "from": first, "to": last,
        "role": raw.get("role") if raw.get("role") in ROLES else "underscore",
        "mood": str(raw.get("mood") or "")[:60], "prompt": str(raw.get("prompt") or "")[:900],
        "track": raw.get("track") if raw.get("track") in tracks else None,
        "level_db": LEVELS[level] if level in LEVELS else _number(raw.get("level_db"), -36.0, -4.0, DEFAULTS["level_db"]),
        "fade_in_s": _number(raw.get("fade_in_s"), 0.0, 15.0, DEFAULTS["fade_in_s"]),
        "fade_out_s": _number(raw.get("fade_out_s"), 0.0, 20.0, DEFAULTS["fade_out_s"]),
        "lead_in_s": _number(raw.get("lead_in_s"), 0.0, 20.0, DEFAULTS["lead_in_s"]),
        "tail_s": _number(raw.get("tail_s"), 0.0, 20.0, DEFAULTS["tail_s"]),
        "offset_s": _number(raw.get("offset_s"), 0.0, MAX_TRACK_S, 0.0),
        "duck": raw.get("duck", True) is not False,
    }
    return cue


def normalise_score(raw: dict, part: dict, tracks: dict[str, dict]) -> dict:
    cues, seen = [], set()
    for number, entry in enumerate((raw.get("cues") or [])[:MAX_CUES], start=1):
        cue = normalise_cue(entry, part, tracks, number) if isinstance(entry, dict) else None
        if cue is None:
            continue
        while cue["id"] in seen:
            cue["id"] = f"{cue['id']}b"
        seen.add(cue["id"])
        cues.append(cue)
    order = {s["id"]: k for k, s in enumerate(part.get("segments", []))}
    cues.sort(key=lambda c: order[c["from"]])
    return {"idea": str(raw.get("idea") or "")[:800], "cues": cues, "by": raw.get("by") if raw.get("by") in {"assistant", "author"} else "author"}


def scene_span(part: dict, scene_ids: list[str]) -> tuple[str, str] | None:
    """First and last passage of a run of scenes."""
    segments = part.get("segments", [])
    ids = [s for s in scene_ids if any(seg.get("scene") == s for seg in segments)]
    if not ids:
        return None
    positions = [k for k, seg in enumerate(segments) if seg.get("scene") in ids]
    return segments[min(positions)]["id"], segments[max(positions)]["id"]


def from_assistant(reply: dict, part: dict, tracks: dict[str, dict]) -> dict:
    """The assistant names scenes; the score stores passages."""
    cues = []
    scene_ids = [s["id"] for s in part.get("scenes", [])]
    order = [s["id"] for s in part.get("segments", [])]
    for entry in reply.get("cues") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("from") in order:
            last = entry.get("to") if entry.get("to") in order and order.index(entry["to"]) >= order.index(entry["from"]) else None
            cues.append({**entry, "to": last})
            continue
        wanted = [s for s in (entry.get("scenes") or []) if s in scene_ids]
        if len(wanted) >= 2:
            a, b = sorted((scene_ids.index(wanted[0]), scene_ids.index(wanted[-1])))
            wanted = scene_ids[a: b + 1]
        span = scene_span(part, wanted)
        if span is None:
            continue
        cues.append({**entry, "from": span[0], "to": span[1]})
    return normalise_score({"idea": reply.get("idea"), "cues": cues, "by": "assistant"}, part, tracks)


def estimate_seconds(part: dict, cue: dict, sheet: dict | None) -> float:
    """How long a cue's music has to run: from the cut when there is one, else from the text (about 14 characters a second)."""
    order = [s["id"] for s in part.get("segments", [])]
    first = order.index(cue["from"]) if cue["from"] in order else 0
    last = order.index(cue["to"]) if cue.get("to") in order else len(order) - 1
    span_ids = set(order[first: last + 1])
    timed = [c for c in (sheet or {}).get("cues", []) if c.get("segment") in span_ids]
    if timed:
        speech = max(c["end"] for c in timed) - min(c["start"] for c in timed)
    else:
        speech = sum(len(s.get("text") or "") for s in part.get("segments", []) if s["id"] in span_ids) / 14.0
    return round(speech + cue.get("lead_in_s", 0) + cue.get("tail_s", 0) + cue.get("fade_out_s", 0), 1)


def score_prompt(work_context: str, part: dict, tracks: list[dict], sheet: dict | None, note: str = "") -> str:
    lines = [work_context, "", f"PART: {part.get('title')}", f"Summary: {part.get('summary') or '-'}", f"Arc: {part.get('arc') or '-'}"]
    if part.get("telling"):
        lines.append(f"Telling: {part['telling']}")
    lines.append("\nSCENES (id | title | mood | staging | about how long | how it begins):")
    for scene in part.get("scenes", []):
        span = scene_span(part, [scene["id"]])
        if span is None:
            continue
        seconds = estimate_seconds(part, {"from": span[0], "to": span[1]}, sheet)
        opening = next((s.get("text") or "" for s in part["segments"] if s["id"] == span[0]), "")
        lines.append(f"- {scene['id']} | {scene.get('title') or '-'} | {scene.get('mood') or '-'} | {scene.get('direction') or '-'} | "
                     f"{int(seconds // 60)}:{int(seconds % 60):02d} | {opening[:90]}")
    segments = part.get("segments", [])
    width = 70 if len(segments) <= 250 else 36
    lines.append("\nPASSAGES (id | scene | who | beginning):")
    for seg in segments:
        if (seg.get("text") or "").strip() and seg.get("role") != "stage":
            lines.append(f"{seg['id']} | {seg.get('scene')} | {seg.get('speaker') or '-'} | {' '.join((seg.get('text') or '').split())[:width]}")
    lines.append("\nTRACKS OF THIS WORK (id | title | mood | length | made for):")
    for track in tracks:
        lines.append(f"- {track['id']} | {track.get('title')} | {track.get('mood') or '-'} | {track.get('duration_s', 0):.0f} s | {(track.get('prompt') or '-')[:120]}")
    if not tracks:
        lines.append("(none yet)")
    current = part.get("score") or {}
    if current.get("cues"):
        lines.append("\nTHE CURRENT SCORE (the author may have chosen tracks for it):")
        for cue in current["cues"]:
            lines.append(f"- {cue['role']} from {cue['from']} to {cue.get('to') or 'the end'}: {cue.get('mood')} | track {cue.get('track') or 'none'}")
    if note.strip():
        lines.append(f"\nTHE AUTHOR'S NOTE: {note.strip()}")
    return "\n".join(lines)


# ── the mix ──────────────────────────────────────────────────────────────


def playable(score: dict | None, tracks: dict[str, dict]) -> list[dict]:
    return [c for c in (score or {}).get("cues", []) if c.get("track") in tracks]


def pauses(score: dict | None, part: dict, tracks: dict[str, dict]) -> tuple[dict[str, int], float, float]:
    """Room the music asks for in the speech: ``({segment id: extra ms before it}, extra seconds at the start, at the
    end)``. An intro plays alone before the first words; a cue's tail plays before the next passage."""
    extra: dict[str, int] = {}
    spoken = [s["id"] for s in part.get("segments", []) if (s.get("text") or "").strip() and not s.get("silent") and s.get("role") != "stage"]
    head, tail = 0.0, 0.0
    for cue in playable(score, tracks):
        if cue.get("lead_in_s"):
            anchor = next((sid for sid in spoken if _index(part, sid) >= _index(part, cue["from"])), None)
            if anchor == (spoken[0] if spoken else None):
                head = max(head, cue["lead_in_s"])
            elif anchor:
                extra[anchor] = extra.get(anchor, 0) + int(cue["lead_in_s"] * 1000)
        if cue.get("tail_s"):
            end = cue.get("to") or (spoken[-1] if spoken else None)
            following = next((sid for sid in spoken if _index(part, sid) > _index(part, end)), None) if end else None
            if following:
                extra[following] = extra.get(following, 0) + int(cue["tail_s"] * 1000)
            else:
                tail = max(tail, cue["tail_s"])
    return extra, head, tail


def _index(part: dict, segment_id: str | None) -> int:
    for k, seg in enumerate(part.get("segments", [])):
        if seg["id"] == segment_id:
            return k
    return -1


def placements(score: dict | None, part: dict, tracks: dict[str, dict], cues: list[dict]) -> list[dict]:
    """Where each playable cue sits in the cut: seconds, from the speech cues it is anchored to."""
    timed = {c["id"]: c for c in cues}
    order = [s["id"] for s in part.get("segments", [])]
    out = []
    for cue in playable(score, tracks):
        first = order.index(cue["from"])
        last = order.index(cue["to"]) if cue.get("to") in order else len(order) - 1
        inside = [timed[sid] for sid in order[first: last + 1] if sid in timed]
        if not inside:
            continue
        start = max(0.0, min(c["start"] for c in inside) - cue["lead_in_s"] - (0.0 if cue["lead_in_s"] else cue["fade_in_s"] * 0.5))
        end = max(c["end"] for c in inside) + cue["tail_s"]
        out.append({"cue": cue["id"], "track": cue["track"], "role": cue["role"], "start": round(start, 3), "end": round(end, 3),
                    "fade_in_s": cue["fade_in_s"], "fade_out_s": cue["fade_out_s"], "level_db": cue["level_db"], "duck": cue["duck"],
                    "offset_s": cue["offset_s"], "speech": [(c["start"], c["end"]) for c in cues]})
    return out


def _looped(track, frames: int, offset: int, rate: int):
    """``frames`` of a track from ``offset``, looped with a crossfade where it is shorter."""
    import numpy as np

    body = track[min(offset, max(0, len(track) - 1)):]
    if len(body) >= frames:
        return body[:frames].copy()
    fade = min(int(LOOP_CROSSFADE_S * rate), len(track) // 4)
    out = body.copy()
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None] if fade else None
    while len(out) < frames:
        piece = track.copy()
        if fade:
            out[-fade:] = out[-fade:] * (1 - ramp) + piece[:fade] * ramp
            out = np.concatenate([out, piece[fade:]])
        else:
            out = np.concatenate([out, piece])
    return out[:frames]


def _duck_envelope(start: float, frames: int, rate: int, speech: list[tuple[float, float]]):
    """Gain in dB over the bed: 0 under speech, +SWELL_DB in gaps of at least SWELL_MIN_GAP_S; smooth ramps."""
    import numpy as np

    control = 100  # Hz
    n = int(frames / rate * control) + 2
    times = start + np.arange(n) / control
    busy = np.zeros(n, dtype=bool)
    merged: list[list[float]] = []
    for a, b in sorted(speech):
        if merged and a - merged[-1][1] < SWELL_MIN_GAP_S:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in merged:
        busy |= (times >= a - 0.25) & (times <= b + 0.35)  # duck a little before the voice, release a little after
    target = np.where(busy, 0.0, SWELL_DB)
    smooth = np.empty(n)
    level = target[0]
    down, up = 1 - np.exp(-1 / (0.18 * control)), 1 - np.exp(-1 / (0.9 * control))
    for k in range(n):
        level += (target[k] - level) * (down if target[k] < level else up)
        smooth[k] = level
    gain = 10 ** (smooth / 20)
    return np.interp(np.arange(frames) / rate * control, np.arange(n), gain).astype(np.float32)


def render_bed(items: list[dict], tracks: dict[str, dict], load, duration_s: float, rate: int = MASTER_RATE,
               speech_level_db: float = mx.PIECE_ACTIVE_DB):
    """The music of a cut: ``(frames, 2)`` float32. ``load(track) -> samples`` decodes a track."""
    import numpy as np

    total = int(duration_s * rate)
    bed = np.zeros((total, 2), dtype=np.float32)
    cache: dict[str, Any] = {}
    for item in items:
        track = tracks[item["track"]]
        if item["track"] not in cache:
            cache[item["track"]] = load(track)
        audio = cache[item["track"]]
        start = int(item["start"] * rate)
        frames = min(total - start, int((item["end"] - item["start"] + item["fade_out_s"]) * rate))
        if frames <= 0 or not len(audio):
            continue
        piece = _looped(audio, frames, int(item["offset_s"] * rate), rate)
        base = speech_level_db + item["level_db"] - float(track.get("active_db") or -20.0)
        gain = np.full(frames, 10 ** (base / 20), dtype=np.float32)
        if item["duck"]:
            gain *= _duck_envelope(item["start"], frames, rate, item["speech"])
        fade_in = min(int(item["fade_in_s"] * rate), frames)
        if fade_in:
            gain[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32) ** 2
        fade_out = min(int(item["fade_out_s"] * rate), frames)
        if fade_out:
            gain[frames - fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32) ** 2
        bed[start: start + frames] += piece * gain[:, None]
    return bed


def upsample(samples, source: int, target: int = MASTER_RATE):
    """Speech at the master rate. Twice the rate (the usual 24 kHz -> 48 kHz) with a windowed-sinc filter; anything
    else linearly."""
    import numpy as np

    if source == target:
        return samples.astype(np.float32)
    if target != 2 * source:
        return mx._resample(samples, source, target)
    taps = np.arange(-48, 49)
    kernel = np.sinc(taps / 2) * np.blackman(len(taps))
    kernel *= 2 / kernel.sum()
    stuffed = np.zeros(len(samples) * 2, dtype=np.float32)
    stuffed[::2] = samples
    return np.convolve(stuffed, kernel, mode="same").astype(np.float32)


def master(speech, speech_rate: int, bed):
    """Speech (mono) and music (stereo) -> the stereo master at MASTER_RATE, peaks rounded by the limiter."""
    import numpy as np

    voice = upsample(speech, speech_rate)
    frames = max(len(voice), len(bed))
    out = np.zeros((frames, 2), dtype=np.float32)
    out[: len(voice)] += voice[:, None]
    out[: len(bed)] += bed
    return mx.limit(out), voice


def wav_bytes(samples, rate: int) -> bytes:
    """16-bit WAV of mono ``(n,)`` or stereo ``(n, 2)`` samples."""
    import numpy as np

    data = np.asarray(samples, dtype=np.float32)
    channels = 1 if data.ndim == 1 else data.shape[1]
    pcm = (np.clip(data, -1.0, 1.0) * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()
