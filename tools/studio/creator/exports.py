"""Exports of a cut: finished audio, structured production data, subtitles, raw takes, video.

Everything is derived from one immutable cut (``cut.json`` + ``master.wav``), so the manifest, the subtitles, the
stems and the video always describe exactly the audio they sit next to. A retake makes a new cut; old cuts and
their exports stay untouched. Files are written into ``<cut>/exports`` and listed for download; pipelines can read
the folder directly (``latest.json`` in the part's cut folder points at the newest cut).

The manifest format is documented in ``docs/creator/export-format.md`` (``voicebox-creator-production/1``).
"""

from __future__ import annotations

import importlib.util
import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from . import store as st

MANIFEST_SCHEMA = "voicebox-creator-production/1"
CAPTION_CHARS = 84
SPEAKER_COLOURS = ["#9b8cff", "#54d6ad", "#f3ba63", "#68a8ff", "#ff8fb1", "#7ee0e8", "#c9e265", "#ff9d6c", "#b7a0ff", "#8fd3a4"]
FORMATS = ("mp3", "wav", "manifest", "srt", "vtt", "transcript", "stems", "credits")
MIME = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".json": "application/json", ".srt": "application/x-subrip", ".vtt": "text/vtt",
        ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8", ".zip": "application/zip", ".mp4": "video/mp4"}


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def load_cut(directory: Path) -> dict:
    sheet = st.read_json(directory / "cut.json")
    if not isinstance(sheet, dict) or not (directory / "master.wav").is_file():
        raise st.CreatorError("This cut no longer exists.", 404)
    return sheet


def base_name(sheet: dict) -> str:
    work, part = st.slug(sheet["work"]["title"], "work", 40), st.slug(sheet["part"]["title"], "part", 40)
    return f"{work}_{part}_{sheet['cut']}" if part != work else f"{work}_{sheet['cut']}"


# ── captions ─────────────────────────────────────────────────────────────


def caption_chunks(text: str, limit: int = CAPTION_CHARS) -> list[str]:
    """A cue's text in caption-sized pieces, broken at clauses rather than at a character count."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return [text] if text else []
    pieces = re.split(r"(?<=[.!?…;:])\s+|(?<=,)\s+|\s+(?=[—–])", text)
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        while len(piece) > limit:  # a clause longer than a caption: break at the last space
            cut = piece.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            head, piece = piece[:cut], piece[cut:].lstrip()
            if current:
                chunks.append(current)
                current = ""
            chunks.append(head)
        if not current:
            current = piece
        elif len(current) + 1 + len(piece) <= limit:
            current = f"{current} {piece}"
        else:
            chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def captions(sheet: dict, labels: bool | None = None, words: dict | None = None) -> list[dict]:
    """``[{start, end, text, speaker}]``. With ``words`` (``creator.words.cut_words``) a caption starts with its first
    word; without, time inside a cue is shared out by characters (an estimate)."""
    voices = {cue["speaker"] for cue in sheet["cues"] if cue.get("role") == "speech"}
    labels = len(voices) > 1 if labels is None else labels
    out = []
    for cue in sheet["cues"]:
        chunks = caption_chunks(cue["text"])
        total = sum(len(chunk) for chunk in chunks) or 1
        timed = (words or {}).get(cue["segment"])
        starts = None
        if timed and len(timed) == sum(len(chunk.split()) for chunk in chunks):
            starts, index = [], 0
            for chunk in chunks:  # the first heard word of each chunk (a word an interruption cut has no time)
                heard = [word["start"] for word in timed[index: index + len(chunk.split())] if word.get("start") is not None]
                starts.append(heard[0] if heard else None)
                index += len(chunk.split())
        cursor = cue["start"]
        name = (sheet["speakers"].get(cue["speaker"]) or {}).get("name", "")
        for k, chunk in enumerate(chunks):
            if starts is not None and starts[k] is None:
                continue  # never heard: cut off by the next line
            if starts is not None:
                cursor = cue["start"] if k == 0 else starts[k]
                later = [value for value in starts[k + 1:] if value is not None]
                end = later[0] if later else cue["end"]
            else:
                end = cue["end"] if k == len(chunks) - 1 else cursor + (cue["end"] - cue["start"]) * len(chunk) / total
            prefix = f"{name}: " if labels and cue.get("role") == "speech" and name and k == 0 else ""
            out.append({"start": round(cursor, 3), "end": round(end, 3), "text": prefix + chunk, "speaker": cue["speaker"], "segment": cue["segment"]})
            cursor = end
    if sheet.get("timing") in {"natural", "played"}:
        # natural timing lays the silent edges of two takes over each other: that is not two people talking. Only a
        # real overlap (an interruption, a line spoken over another) stays on screen as two captions at once.
        for earlier, later in itertools.pairwise(out):
            if earlier["segment"] != later["segment"] and 0 < earlier["end"] - later["start"] < 0.15:
                earlier["end"] = later["start"]
    return out


def _stamp(seconds: float, comma: bool) -> str:
    millis = round(seconds * 1000)
    hours, rest = divmod(millis, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{',' if comma else '.'}{millis:03d}"


def srt(sheet: dict, words: dict | None = None) -> str:
    return "\n".join(f"{k}\n{_stamp(c['start'], True)} --> {_stamp(c['end'], True)}\n{c['text']}\n"
                     for k, c in enumerate(captions(sheet, words=words), start=1))


def vtt(sheet: dict, words: dict | None = None) -> str:
    body = "\n".join(f"{_stamp(c['start'], False)} --> {_stamp(c['end'], False)}\n{c['text']}\n" for c in captions(sheet, words=words))
    return f"WEBVTT\n\n{body}"


def transcript(sheet: dict) -> str:
    lines = [f"# {sheet['work']['title']} – {sheet['part']['title']}", ""]
    scene = None
    scenes = {s["id"]: s for s in sheet.get("scenes", [])}
    for cue in sheet["cues"]:
        if cue.get("scene") != scene and len(scenes) > 1:
            scene = cue.get("scene")
            lines += [f"## {(scenes.get(scene) or {}).get('title') or scene}", ""]
        name = (sheet["speakers"].get(cue["speaker"]) or {}).get("name", cue["speaker"] or "")
        minutes, seconds = divmod(int(cue["start"]), 60)
        lines.append(f"[{minutes:02d}:{seconds:02d}] **{name}:** {cue['text']}")
    return "\n".join(lines) + "\n"


def credits(sheet: dict) -> str:
    """The recordings a cut uses besides the voices, and the credit each licence asks for."""
    lines = [f"{sheet['work']['title']} – {sheet['part']['title']}", "", "Sounds in this production", ""]
    owed = [c for c in sheet.get("credits") or [] if c.get("credit")]
    free = [c for c in sheet.get("credits") or [] if not c.get("credit")]
    if owed:
        lines += ["Credit required (include these lines where you publish the audio):", ""]
        lines += [f"- {c['credit']}" for c in owed]
        lines.append("")
    if free:
        lines += ["No credit required (public domain or your own files):", ""]
        lines += [f"- “{c.get('title')}”" + (f" by {c['creator']}" if c.get("creator") else "") + (f" ({str(c.get('license')).upper()})" if c.get("license") else "")
                  + (f", {c['source']}" if c.get("source") else "") for c in free]
        lines.append("")
    return "\n".join(lines)


# ── manifest ─────────────────────────────────────────────────────────────


def manifest(sheet: dict, files: dict[str, str], words: dict | None = None) -> dict:
    """The documented production manifest: what is said when, by whom, how, and from which take."""
    words = words or {}
    aligned = sum(1 for cue in sheet["cues"] if cue["segment"] in words)
    return {
        "schema": MANIFEST_SCHEMA,
        "work": sheet["work"], "part": sheet["part"],
        "cut": {"id": sheet["cut"], "created_at": sheet["created_at"], "duration": sheet["duration"], "sample_rate": sheet["sample_rate"],
                "channels": sheet.get("channels", 1)},
        "files": files,
        "speakers": [{"id": key, **value} for key, value in sheet["speakers"].items()],
        "scenes": sheet.get("scenes", []),
        "segments": [{
            "id": cue["segment"], "index": k, "scene": cue["scene"], "speaker": cue["speaker"], "role": cue["role"],
            "start": cue["start"], "end": cue["end"], "duration": round(cue["end"] - cue["start"], 3),
            "text": cue["text"], "spoken": cue["spoken"], "source_span": cue["source_span"],
            "direction": cue["direction"], "pause_before_ms": cue["gap_ms"], "gain_db": cue["gain_db"],
            **({"entry": cue["entry"]} if cue.get("entry") else {}), **({"cut_off": True} if cue.get("cut_off") else {}),
            "take": {**cue["take"], "file": f"takes/{k + 1:04d}_{cue['segment']}_{st.slug(cue['speaker'] or 'voice', 'voice', 24)}.wav" if "stems" in files else None},
            **({"words": words[cue["segment"]]} if cue["segment"] in words else {}),
        } for k, cue in enumerate(sheet["cues"])],
        "music": sheet.get("music", []),
        # sound design (ADR-0016): every ambience and event with its place in the audio and the recording it uses;
        # credits: one entry per recording, with the line its licence asks for (null when nothing has to be said)
        "sound": sheet.get("sound", []), "credits": sheet.get("credits", []),
        "timing": {"unit": "seconds", "segment_times": "measured (positions in the finished audio)",
                   "caption_times": "from word times where segments have them, else shared out by characters",
                   "word_times": f"forced alignment for {aligned} of {len(sheet['cues'])} segments" if aligned else None,
                   "word_times_note": ("segments[].words: start/end in seconds of the piece; estimated: true marks a word the aligner "
                                       "could not place surely (its time is shared out between sure neighbours); cut: true marks a "
                                       "word an interruption cut before it was heard") if aligned else
                                      "not provided: the takes of this cut are not aligned (the server cannot align, or no export "
                                      "or video has aligned them yet)"},
    }


# ── build ────────────────────────────────────────────────────────────────


def build(directory: Path, formats: list[str], *, mp3_kbps: int = 192, take_audio=None, words: dict | None = None) -> list[dict]:
    """Write the requested exports of the cut in ``directory``. Returns the files of this request only.

    ``take_audio(take_id) -> Path`` gives the cached raw take (needed for ``stems``); ``words`` the cut's word times.
    """
    sheet = load_cut(directory)
    out = directory / "exports"
    out.mkdir(exist_ok=True)
    name = base_name(sheet)
    wanted = [f for f in formats if f in FORMATS] or ["mp3"]
    made: dict[str, Path] = {}
    if "wav" in wanted:
        made["wav"] = out / f"{name}.wav"
        if not made["wav"].is_file():
            # the mix itself under a publishable name: a hard link (a chapter's master is up to 1-2 GB, and a mix is
            # never written in place); deleting either name leaves the other intact. A copy where links are impossible.
            st.link_or_copy(directory / "master.wav", made["wav"])
    trim = 0.0
    if "mp3" in wanted:
        ffmpeg = ffmpeg_path()
        if ffmpeg is None:
            raise st.CreatorError("MP3 export needs ffmpeg on this computer. WAV export works without it.", 409)
        kbps = mp3_kbps if mp3_kbps in (128, 192, 256, 320) else 192
        made["mp3"] = out / f"{name}_{kbps}k.mp3"
        if not made["mp3"].is_file():
            trim = mp3_trim_db(directory)
            command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(directory / "master.wav"),
                       *(["-af", f"volume={trim:.2f}dB"] if trim else []), "-codec:a", "libmp3lame",
                       "-b:a", f"{kbps}k", "-metadata", f"title={sheet['part']['title']}", "-metadata", f"album={sheet['work']['title']}",
                       "-metadata", f"comment={FILE_COMMENT}", str(made["mp3"])]
            result = subprocess.run(command, capture_output=True, text=True, timeout=600, check=False)
            if result.returncode != 0:
                made["mp3"].unlink(missing_ok=True)
                raise st.CreatorError(f"MP3 encoding failed: {result.stderr.strip()[:200]}", 500)
    if "srt" in wanted:
        made["srt"] = out / f"{name}.srt"
        st.atomic_write(made["srt"], srt(sheet, words))
    if "vtt" in wanted:
        made["vtt"] = out / f"{name}.vtt"
        st.atomic_write(made["vtt"], vtt(sheet, words))
    if "transcript" in wanted:
        made["transcript"] = out / f"{name}_transcript.md"
        st.atomic_write(made["transcript"], transcript(sheet))
    if sheet.get("credits") and ("credits" in wanted or any(c.get("credit") for c in sheet["credits"])):
        # a recording under an attribution licence travels with its credit: written beside every export of the cut
        made["credits"] = out / f"{name}_credits.txt"
        st.atomic_write(made["credits"], credits(sheet))
    files = {key: path.name for key, path in made.items()}
    if "stems" in wanted:
        files["stems"] = f"{name}_takes.zip"
    document = manifest(sheet, files, words)
    if "manifest" in wanted or "stems" in wanted:
        made["manifest"] = out / f"{name}.json"
        document["files"]["manifest"] = made["manifest"].name
        st.atomic_write(made["manifest"], json.dumps(document, ensure_ascii=False, indent=1))
    if "stems" in wanted:
        made["stems"] = out / files["stems"]
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("production.json", json.dumps(document, ensure_ascii=False, indent=1))
            archive.write(directory / "master.wav", "master.wav")
            for stem in ("voice.wav", "music.wav", "sound.wav"):
                if (directory / stem).is_file():
                    archive.write(directory / stem, stem)
            archive.writestr("README.txt", STEMS_README)
            for segment in document["segments"]:
                path = take_audio(segment["take"]["id"]) if take_audio else None
                if path is not None and Path(path).is_file():
                    archive.write(path, segment["take"]["file"])
        st.atomic_write_bytes(made["stems"], buffer.getvalue())
    st.atomic_write(directory.parent / "latest.json", json.dumps({"cut": sheet["cut"], "folder": directory.name, "at": sheet["created_at"],
                                                                 "duration": sheet["duration"]}, indent=1))
    return [{**describe(path, kind), **({"true_peak_trim_db": trim} if kind == "mp3" and trim else {})} for kind, path in made.items()]


TRUE_PEAK_CEILING_DB = -1.0  # where platforms want an encoded file's true peak
TRUE_PEAK_MARGIN_DB = 0.3


def master_true_peak(directory: Path) -> float | None:
    """The true peak of a mix's master (dBTP), measured once in chunks and kept beside the mix (``measured.json``)."""
    import wave

    import numpy as np

    from . import mix as mx

    cache = directory / "measured.json"
    known = st.read_json(cache)
    if isinstance(known, dict) and "true_peak_db" in known:
        return known["true_peak_db"]
    peak = None
    with wave.open(str(directory / "master.wav"), "rb") as handle:
        rate, channels = handle.getframerate(), handle.getnchannels()
        size = rate * 60
        tail = np.zeros((0, channels), dtype=np.float32)
        while True:
            raw = handle.readframes(size)
            if not raw:
                break
            chunk = np.frombuffer(raw, dtype="<i2").astype(np.float32).reshape(-1, channels) / 32768.0
            value = mx.true_peak_db(np.concatenate([tail, chunk]), rate, chunk_s=60.0)
            if value is None:
                return None
            peak = value if peak is None else max(peak, value)
            tail = chunk[-64:]
    if peak is not None:
        st.atomic_write(cache, json.dumps({"true_peak_db": peak}))
    return peak


def mp3_trim_db(directory: Path) -> float:
    """How much quieter an MP3 must be encoded so that its true peak stays under -1 dBTP: 0 for a master that is
    under it already (the mixes since the limiter are at about -1.0 to -1.2 dBTP, and MP3 encoding measured lower
    still), a fraction of a dB for an older master over it. The mix and its WAV export are never changed."""
    try:
        peak = master_true_peak(directory)
    except (OSError, ValueError, EOFError):
        return 0.0
    if peak is None or peak <= TRUE_PEAK_CEILING_DB:
        return 0.0
    return -round(peak - TRUE_PEAK_CEILING_DB + TRUE_PEAK_MARGIN_DB, 2)


def describe(path: Path, kind: str) -> dict:
    return {"kind": kind, "name": path.name, "bytes": path.stat().st_size, "mime": MIME.get(path.suffix.lower(), "application/octet-stream")}


def listing(directory: Path) -> list[dict]:
    out = directory / "exports"
    if not out.is_dir():
        return []
    def kind(path: Path) -> str:
        suffix = path.suffix.lower()
        if suffix == ".zip":
            return "stems"
        if suffix == ".json":
            return "manifest"
        if suffix == ".md":
            return "transcript"
        if suffix == ".txt":
            return "credits"
        return suffix.lstrip(".")

    return [describe(path, "video" if path.suffix.lower() == ".mp4" else kind(path)) for path in sorted(out.iterdir()) if path.is_file()]


STEMS_README = """Raw takes of one cut, produced with Voicebox Studio.

production.json  the manifest (schema voicebox-creator-production/1): every segment with speaker, text, direction,
                 its position in master.wav (start/end in seconds) and its take file
master.wav       the finished mix
voice.wav, music.wav, sound.wav   the layers of a mix with music or sound design, each as long as the master
takes/           one WAV per segment, exactly as rendered: untrimmed, unlevelled. To rebuild the mix, start each take
                 at take.offset_s, apply gain_db and place it at the segment's start.
"""


# ── video ────────────────────────────────────────────────────────────────

_MOOD = {"whisper": "whisper", "soft": "soft", "shout": "shout", "loud": "shout", "sad": "sob"}


def video_spec(sheet: dict, *, disclosure: str = "", register_of=None, words: dict | None = None) -> dict:
    """The cue sheet of ``tools/studio/audiogram.py`` for this cut (with measured word times where there are any)."""
    speakers = {}
    for k, (key, value) in enumerate(sheet["speakers"].items()):
        speakers[key] = {"label": value["name"], "color": SPEAKER_COLOURS[k % len(SPEAKER_COLOURS)],
                         "style": "line" if value.get("role") == "narrator" else "orb", "shelf": True}
    cues = []
    for cue in sheet["cues"]:
        register = register_of(cue.get("direction")) if register_of else ""
        entry = {"start": cue["start"], "end": cue["end"], "speaker": cue["speaker"], "text": cue["text"], "mood": _MOOD.get(register, "neutral")}
        timed = (words or {}).get(cue["segment"])
        if timed and len(timed) == len(cue["text"].split()):
            # a word an interruption cut is never lit: it sits at the end of the line
            entry["words"] = [[word["text"], word["start"] if word.get("start") is not None else cue["end"],
                               word["end"] if word.get("end") is not None else cue["end"]] for word in timed]
        cues.append(entry)
    spec = {"title": sheet["work"]["title"], "subtitle": sheet["part"]["title"] if sheet["part"]["title"] != sheet["work"]["title"] else "",
            "disclosure": disclosure, "speakers": speakers, "cues": cues}
    short = sheet.get("short")
    if isinstance(short, dict):
        # a short (ADR-0019): the headline a stranger reads first, where each clip comes from, and an end card
        spec["subtitle"] = ""
        clips = short.get("clips") or []
        several = len({clip.get("part_title") for clip in clips}) > 1
        # where each clip comes from (when they come from several places) and who speaks in it (the shelf)
        spec["clips"] = [{"start": clip["start"], "end": clip["end"], "label": (clip.get("part_title") or "") if several else "",
                          "speakers": list(dict.fromkeys(cue["speaker"] for cue in sheet["cues"] if cue.get("clip") == clip.get("id")))}
                         for clip in clips]
        if clips and not several and clips[0].get("part_title") != sheet["work"]["title"]:
            spec["subtitle"] = clips[0].get("part_title") or ""
        if short.get("hook"):
            spec["hook"] = short["hook"]
        if short.get("end_card"):
            last = max((clip.get("voice_end") or clip["end"] for clip in clips), default=sheet["duration"])
            spec["end_card"] = {"text": short["end_card"], "start": round(min(max(last + 0.3, sheet["duration"] - 3.0), sheet["duration"] - 1.2), 3)}
    return spec


DEFAULT_VIDEO_LINE = "Voicebox Studio · {date}"
DATE_FORMATS = {"de": "%d.%m.%y", "en": "%d %b %Y"}  # short; other languages get ISO dates
# machine-readable in every MP3 and video, whatever the visible line on screen says
FILE_COMMENT = "Produced with Voicebox Studio. Voices are AI-generated."


def video_line(template: str, sheet: dict, language: str = "en") -> str:
    """The small print on screen. ``{date}`` is the cut's date (short, in the work's language), ``{work}`` and
    ``{part}`` the titles; any other text stays as it is written."""
    from datetime import datetime

    made = datetime.fromisoformat(str(sheet.get("created_at") or "").replace("Z", "+00:00") or "1970-01-01T00:00:00+00:00").astimezone()
    return (template.replace("{date}", made.strftime(DATE_FORMATS.get(language, "%Y-%m-%d")))
            .replace("{work}", sheet["work"]["title"]).replace("{part}", sheet["part"]["title"]).strip())


VOICES_BUSY_WORKERS = 2  # while voices are rendered: TTS decoding is host-launch bound and slows down when the CPU is full


def video_workers(voices_busy: bool = False) -> int:
    """Processes drawing one video at once: half the logical CPUs, at most eight; two while the Creator renders voices
    (L-2026-11-64: eight CPU workers roughly halved TTS throughput). ``VOICEBOX_STUDIO_VIDEO_WORKERS`` overrides both;
    1 draws in the companion's own process."""
    import os

    configured = os.environ.get("VOICEBOX_STUDIO_VIDEO_WORKERS", "").strip()
    if configured.isdigit():
        return max(1, int(configured))
    workers = max(1, min(8, (os.cpu_count() or 2) // 2))
    return min(workers, VOICES_BUSY_WORKERS) if voices_busy else workers


def render_video(directory: Path, fmt: str, *, disclosure: str = "", register_of=None, progress=lambda message, done=None, total=None: None,
                 workers: int | None = None, words: dict | None = None, voices_busy: bool = False) -> dict:
    """Render the cut as a captioned, audio-reactive MP4 (``short`` 9:16, ``landscape`` 16:9, ``square``).

    ``progress(message, done, total)`` may raise to stop the render (a cancelled job)."""
    sheet = load_cut(directory)
    if ffmpeg_path() is None:
        raise st.CreatorError("Video export needs ffmpeg on this computer.", 409)
    module = _audiogram()
    if fmt not in module.FORMATS:
        raise st.CreatorError("Unknown video format.", 400)
    out = directory / "exports"
    out.mkdir(exist_ok=True)
    target = out / f"{base_name(sheet)}_{fmt}.mp4"
    spec = video_spec(sheet, disclosure=disclosure, register_of=register_of, words=words)
    workers = workers or video_workers(voices_busy)
    stage = module.stage_name()
    progress(f"Rendering the {fmt} video ({sheet['duration'] / 60:.1f} min of audio, {workers} worker{'s' if workers != 1 else ''}, {stage}"
             + (", fewer workers while voices render" if voices_busy and workers == VOICES_BUSY_WORKERS else "") + ")")
    shown = {"at": 0.0}

    def report(done: int, total: int) -> None:
        import time

        if time.monotonic() - shown["at"] >= 1.0 or done >= total:
            shown["at"] = time.monotonic()
            progress(f"Rendering the {fmt} video: {100 * done // max(total, 1)} %", done, total)

    sidecar = target.with_suffix(".srt")
    st.atomic_write(sidecar, srt(sheet, words))  # before the long render: a failing sidecar must never cost a finished video
    try:
        # the picture follows the voices; with music the voice alone drives it, the sound is the full master
        picture = directory / "voice.wav" if (directory / "voice.wav").is_file() else directory / "master.wav"
        gram = module.Audiogram(picture, spec, fmt=fmt)
        gram.render(directory / "master.wav", target, workers=workers, progress=report,
                    metadata={"title": sheet["part"]["title"], "album": sheet["work"]["title"], "comment": FILE_COMMENT})
    except BaseException as error:  # the renderer only ever moves a finished file to ``target``: an earlier video stays
        if not target.is_file():
            sidecar.unlink(missing_ok=True)
        if isinstance(error, SystemExit):  # the tool is a CLI at heart: it exits on ffmpeg failures
            raise st.CreatorError(f"The video could not be rendered: {error}", 500) from error
        raise
    return {**describe(target, "video"), "stage": stage, "workers": workers}


def _audiogram():
    name = "voicebox_studio_audiogram"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "audiogram.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
