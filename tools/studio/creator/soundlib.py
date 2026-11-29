"""The sound library: every sound the Creator ever found, imported or was given, kept once (ADR-0016).

* The library belongs to Studio, not to a work (``<store>/sounds/``): ``library.json`` and the files as they arrived,
  named by their content. A sound fetched twice is stored once; a work never copies a file, it names the asset.
* Every asset says where it comes from and under which licence (``source``), what was measured when it arrived
  (``duration_s``, ``active_db``, ``span`` - where the sound sits in the file) and what the technical check found
  (``checks``: clipping, silence, a constant background behind an event, loud moments in an ambience ...).
* **Sources** find and fetch sounds. One real source ships: Openverse (the catalogue of openly licensed media that
  indexes Freesound and Wikimedia Commons), which needs no key and costs nothing. A source is two functions
  (``search``, ``fetch``); a generator would be one more with ``search`` replaced by ``generate``. Files from the
  user's disk enter through ``Library.add`` directly.

What a check can and cannot say: it finds a damaged, clipped, silent or noisy file. It does not hear whether a
door creak is the right creak - that stays with the user's ears, and the UI says so.

numpy only (imported lazily); decoding is ``music.decode`` (ffmpeg, or PCM WAV without it).
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import mix as mx
from . import music as mu
from . import store as st

SCHEMA = "voicebox-creator-sounds/1"
KINDS = ("ambience", "event")
AUDIO_TYPES = mu.AUDIO_TYPES
MAX_BYTES = 16_000_000          # a fetched file; an hour-long field recording is not an ambience bed
MAX_IMPORT_BYTES = 120_000_000  # a file the user chose
MAX_AMBIENCE_S = 15 * 60
# Licences a sound may have to be used without asking: public domain and attribution. Share-alike, non-commercial
# and no-derivatives licences restrict what the finished production may be and are not fetched (checked against the
# Creative Commons licence texts on 2026-11-29: a mix is an adaptation of the sound).
LICENCES = ("cc0", "pdm", "by")
LICENCE_NAMES = {"cc0": "CC0 (public domain)", "pdm": "Public domain", "by": "CC BY (credit required)", "own": "Your own file",
                 "by-sa": "CC BY-SA", "by-nc": "CC BY-NC", "by-nd": "CC BY-ND", "by-nc-sa": "CC BY-NC-SA", "by-nc-nd": "CC BY-NC-ND"}
USER_AGENT = "studio-sound-library/1.0"  # no personal or project data leaves the machine with a search

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "on", "in", "at", "and", "with", "wav", "mp3", "flac", "ogg", "sound", "sounds", "sfx", "fx", "effect",
         "recording", "stereo", "mono", "khz", "bit", "hz"}
# words in a title or tag that say a file is not what a sound design wants
_NOT_A_SOUND = {"music", "song", "remix", "beat", "melody", "synth", "loop120", "bpm", "voice", "vocal", "speech", "talking", "talk", "spoken",
                "interview", "podcast", "singing", "rap"}
_BED_WORDS = {"ambience", "ambiance", "ambient", "atmosphere", "atmos", "background", "soundscape", "field"}
# words that describe a recording without saying what it is of: two files that share only these are not the same sound
_GENERIC = _BED_WORDS | {"room", "tone", "roomtone", "interior", "exterior", "indoor", "outdoor", "inside", "outside", "quiet", "loud", "soft", "small", "large",
                         "big", "single", "short", "long", "close", "distant", "far", "old", "new", "light", "heavy", "slow", "fast", "day", "night", "loop",
                         "general", "medium", "low", "high", "one", "two", "int", "ext"}


def tokens(text: Any) -> list[str]:
    return [w for w in _WORD.findall(str(text or "").lower()) if w not in _STOP and len(w) > 1]


# ── the technical check ──────────────────────────────────────────────────


def measure(samples, rate: int, kind: str = "event") -> dict:
    """What can be measured on a sound: length, level, where the sound sits, and a verdict with reasons.

    ``level`` is ``ok``, ``warn`` (usable, something to know) or ``fail`` (not used by itself). ``span`` is where the
    sound is in the file, in seconds: an event is played from there, without the silence before it.
    """
    import numpy as np

    data = np.asarray(samples, dtype=np.float32)
    mono = data.mean(axis=1) if data.ndim == 2 else data
    duration = len(mono) / rate if rate else 0.0
    reasons: list[dict] = []

    def say(code: str, level: str, detail: str) -> None:
        reasons.append({"code": code, "level": level, "detail": detail})

    peak = float(np.max(np.abs(mono))) if len(mono) else 0.0
    active = mx.active_db(mono, rate) if len(mono) else -60.0
    span = [0.0, round(duration, 3)]
    parts: list[list[float]] = []
    if duration < 0.12:
        say("empty", "fail", "The file holds no sound.")
    elif active < -58.0 or peak < 0.003:
        say("silent", "fail", "The file is silent.")
    else:
        hop = max(1, int(rate * 0.02))
        n = len(mono) // hop
        level = 20 * np.log10(np.sqrt(np.mean(mono[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
        top = float(np.percentile(level, 98))
        loud = np.where(level > top - 40.0)[0]
        if loud.size:
            span = [round(max(0.0, int(loud[0]) * hop / rate - 0.01), 3), round(min(duration, (int(loud[-1]) + 1) * hop / rate + 0.08), 3)]
            if kind == "event":
                # the stretches of sound in the file: a telephone that rings four times is four parts. An event is
                # played up to a gap near the length it is wanted for, not to the end of the file.
                hear = np.where(level > top - 30.0)[0]
                gap = max(1, int(0.2 / 0.02))
                starts = [int(hear[0])] + [int(hear[k]) for k in range(1, len(hear)) if hear[k] - hear[k - 1] > gap]
                ends = [int(hear[k - 1]) for k in range(1, len(hear)) if hear[k] - hear[k - 1] > gap] + [int(hear[-1])]
                parts = [[round(max(0.0, a * hop / rate - 0.01), 3), round(min(duration, (b + 1) * hop / rate + 0.06), 3)] for a, b in zip(starts, ends, strict=True)][:16]
        flat = float(np.mean(np.abs(mono) >= 0.985))
        if flat > 0.02:
            say("clipped", "fail", "The recording is badly clipped.")
        elif flat > 0.002:
            say("clipped", "warn", "Some peaks are clipped.")
        if abs(float(np.mean(mono))) > 0.03:
            say("offset", "warn", "The waveform is off-centre (DC offset); it may click at its edges.")
        if active < -48.0:
            say("quiet", "warn", "A very quiet recording: lifting it also lifts its noise.")
        inside = level[int(span[0] * rate / hop): max(int(span[0] * rate / hop) + 1, int(span[1] * rate / hop))]
        if kind == "event":
            if span[1] - span[0] > 15.0:
                say("long", "warn", "Long for a single event: only its first seconds are used.")
            if span[1] - span[0] > 2.0 and inside.size > 10 and float(np.percentile(inside, 10)) > float(np.percentile(inside, 95)) - 9.0:
                say("steady", "warn", "A steady sound rather than a single event.")
        else:
            if duration < 6.0:
                say("short", "warn", "Short for an ambience: its loop may be heard.")
            seconds = max(1, int(rate))
            m = len(mono) // seconds
            if m >= 6:
                slow = 20 * np.log10(np.sqrt(np.mean(mono[: m * seconds].reshape(m, seconds) ** 2, axis=1)) + 1e-9)
                if float(np.max(slow) - np.median(slow)) > 14.0:
                    say("jumps", "warn", "Has loud moments that stand out of the background.")
    worst = "fail" if any(r["level"] == "fail" for r in reasons) else ("warn" if reasons else "ok")
    return {"duration_s": round(duration, 2), "active_db": round(active, 1), "peak": round(peak, 3), "span": span,
            **({"parts": parts} if len(parts) > 1 else {}), "checks": {"level": worst, "reasons": reasons}}


# ── sources ──────────────────────────────────────────────────────────────


class SourceError(RuntimeError):
    pass


def http_get(url: str, *, timeout: float = 25.0, limit: int = MAX_BYTES) -> bytes:
    """One GET over https, bounded in size. Nothing but the URL and a generic client name is sent."""
    if not url.lower().startswith("https://"):
        raise SourceError("Only https sources are fetched.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # https only, checked above
            data = response.read(limit + 1)
    except urllib.error.HTTPError as error:
        raise SourceError(f"The sound source answered {error.code}.") from error
    except (OSError, ValueError) as error:
        raise SourceError("The sound source is not reachable (no connection?).") from error
    if len(data) > limit:
        raise SourceError("This file is too large to fetch.")
    return data


class Openverse:
    """Search and fetch openly licensed sounds through Openverse (api.openverse.org; indexes Freesound and Wikimedia
    Commons). Anonymous use is allowed and rate-limited (100 requests a minute, 1000 a day; checked 2026-11-29). The
    files it points to for Freesound are that site's MP3 previews (128 kbit/s): good under a voice, not a master."""

    name = "openverse"
    label = "Openverse (Freesound, Wikimedia Commons)"
    endpoint = "https://api.openverse.org/v1/audio/"

    def __init__(self, get=http_get) -> None:
        self._get = get

    def search(self, query: str, kind: str = "event", limit: int = 12) -> list[dict]:
        params = {"q": " ".join(str(query or "").split())[:120], "license": ",".join(LICENCES), "page_size": str(min(20, max(1, limit))),
                  "source": "freesound,wikimedia_audio", "filter_dead": "true"}
        if not params["q"]:
            return []
        if kind == "event":
            params["length"] = "shortest"  # under 30 seconds
        try:
            reply = json.loads(self._get(f"{self.endpoint}?{urllib.parse.urlencode(params)}", timeout=25.0, limit=2_000_000))
        except ValueError as error:
            raise SourceError("The sound source sent an unreadable answer.") from error
        out = []
        for raw in reply.get("results") or [] if isinstance(reply, dict) else []:
            candidate = self._candidate(raw)
            if candidate is not None:
                out.append(candidate)
        return out

    @staticmethod
    def _candidate(raw: Any) -> dict | None:
        if not isinstance(raw, dict) or not str(raw.get("url") or "").lower().startswith("https://"):
            return None
        licence = str(raw.get("license") or "").lower()
        if licence not in LICENCES:
            return None
        # the catalogue also holds spoken words (pronunciation recordings), music and programmes: none is a sound
        if str(raw.get("category") or "").lower() in {"pronunciation", "music", "audiobook", "podcast", "news"} or str(raw.get("title") or "").startswith("LL-Q"):
            return None
        size = int(raw.get("filesize") or 0)
        seconds = float(raw.get("duration") or 0) / 1000.0
        if size > MAX_BYTES or seconds > MAX_AMBIENCE_S:
            return None
        suffix = f".{str(raw.get('filetype') or '').lower()}"
        return {"provider": "openverse", "id": str(raw.get("id") or "")[:64], "via": str(raw.get("source") or "")[:40],
                "title": mu.safe_title(str(raw.get("title") or "Sound")), "tags": [str(t.get("name"))[:30] for t in (raw.get("tags") or [])[:12] if isinstance(t, dict)],
                "duration_s": round(seconds, 2), "bytes": size, "url": raw["url"], "suffix": suffix if suffix in AUDIO_TYPES else ".mp3",
                "page": str(raw.get("foreign_landing_url") or "")[:300], "creator": str(raw.get("creator") or "")[:80],
                "creator_url": str(raw.get("creator_url") or "")[:300], "license": licence, "license_version": str(raw.get("license_version") or "")[:8],
                "license_url": str(raw.get("license_url") or "")[:200], "attribution": str(raw.get("attribution") or "")[:400]}

    def fetch(self, candidate: dict) -> bytes:
        return self._get(candidate["url"], timeout=60.0, limit=MAX_BYTES)


def fit(candidate: dict, query: str, kind: str, seconds: float | None = None) -> float:
    """How well a candidate's description and length fit what is looked for (higher is better). ``seconds``: how long
    an event should be heard - a recording of about that length needs no cutting. Metadata only: nothing here has
    heard the sound."""
    wanted = set(tokens(query))
    title, tags = set(tokens(candidate.get("title"))), {w for tag in candidate.get("tags") or [] for w in tokens(tag)}
    score = 2.0 * len(wanted & title) + 1.0 * len(wanted & (tags - title))
    score -= 3.0 * len(((title | tags) & _NOT_A_SOUND) - wanted)
    seconds_wanted, seconds = seconds, float(candidate.get("duration_s") or 0.0)
    if kind == "ambience":
        score += 2.0 if 20 <= seconds <= 300 else (0.5 if 10 <= seconds < 20 or seconds > 300 else -3.0)
        score += 1.0 if (title | tags) & _BED_WORDS else 0.0
    elif wanted_s := float(seconds_wanted or 0.0):
        score += 2.5 if 0.5 * wanted_s <= seconds <= 2.5 * wanted_s else (1.0 if seconds <= 5 * wanted_s else (0.0 if seconds <= 12 else -2.5))
        score -= 1.5 if (title | tags) & _BED_WORDS - wanted else 0.0
    else:
        score += 2.0 if 0.3 <= seconds <= 6 else (0.5 if seconds <= 12 else -2.5)
        score -= 1.5 if (title | tags) & _BED_WORDS - wanted else 0.0
    if candidate.get("license") in {"cc0", "pdm"}:
        score += 0.4  # nothing to credit
    return round(score, 2)


def ranked(candidates: list[dict], query: str, kind: str, seconds: float | None = None) -> list[dict]:
    return sorted(candidates, key=lambda c: -fit(c, query, kind, seconds))


CHOOSE_INSTRUCTIONS = """You choose sound effects for an audio production from the search results of a sound library. You cannot hear them: judge by
title, tags and length, the way a sound editor reads a result list.

For every sound, order the candidates that fit from best to worst (at most four numbers). Leave out candidates that are something else
(music, a voice, a different thing with a similar name, a compilation of many sounds, the wrong place or material). An ambience should be a
continuous background of the place, long enough to run under a scene; an event should be one clear occurrence of the thing, short, without
a busy background, and about as long as asked (a longer file is cut, which may miss the moment). A candidate marked "in the library" was
used before: prefer it when it fits as well as the others. If no candidate fits, return an empty list and better search words ("query": two to four English words as a recordist
would title the file).

Return a JSON object: {"choices": [{"sound": "id", "order": [candidate numbers], "query": "only when nothing fits"}]}"""


def choose_prompt(wanted: list[tuple[dict, list[dict]]], style: str = "") -> str:
    lines = [f"SOUND STYLE OF THE WORK: {style or '-'}", ""]
    for entry, candidates in wanted:
        wanted_s = f", heard for about {entry['seconds']:g} s" if entry.get("seconds") else ""
        lines.append(f"SOUND {entry['id']} ({entry['kind']}{wanted_s}): {entry.get('name')} - {entry.get('description') or '-'}")
        if not candidates:
            lines.append(f"  (no results for the search words \"{entry.get('query')}\")")
        for number, candidate in enumerate(candidates, start=1):
            lines.append(f"  {number} | {candidate.get('title')} | {float(candidate.get('duration_s') or 0):.1f} s | tags: {', '.join(candidate.get('tags') or []) or '-'}"
                         f"{' | in the library' if candidate.get('asset') else ''}")
        lines.append("")
    return "\n".join(lines)


# ── the library ──────────────────────────────────────────────────────────


def brief(asset: dict) -> dict:
    """What a work keeps about an asset it uses: enough to place it, show it and credit it without the library."""
    source = asset.get("source") or {}
    return {"id": asset["id"], "title": asset.get("title"), "duration_s": asset.get("duration_s"), "span": asset.get("span"),
            **({"parts": asset["parts"]} if asset.get("parts") else {}), "tags": asset.get("tags") or [],
            "active_db": asset.get("active_db"), "check": (asset.get("checks") or {}).get("level"),
            "reasons": [r.get("detail") for r in (asset.get("checks") or {}).get("reasons") or []],
            "license": source.get("license"), "creator": source.get("creator"), "page": source.get("page"),
            "attribution": source.get("attribution"), "provider": source.get("provider")}


def credit_line(info: dict) -> str | None:
    """The credit a licence asks for, or ``None`` when nothing has to be said (public domain, the user's own file)."""
    if info.get("license") not in {"by", "by-sa", "by-nc", "by-nd", "by-nc-sa", "by-nc-nd"}:
        return None
    return info.get("attribution") or f"“{info.get('title')}” by {info.get('creator') or 'unknown'} ({LICENCE_NAMES.get(info['license'], info['license'])}), {info.get('page') or ''}".strip(", ")


class Library:
    def __init__(self, store: st.CreatorStore) -> None:
        self.store = store
        self.root = store.root / "sounds"

    def _read(self) -> dict:
        value = st.read_json(self.root / "library.json")
        return value if isinstance(value, dict) and isinstance(value.get("assets"), list) else {"schema": SCHEMA, "assets": []}

    def _write(self, document: dict) -> None:
        (self.root / "files").mkdir(parents=True, exist_ok=True)
        st.atomic_write(self.root / "library.json", json.dumps(document, ensure_ascii=False, indent=1))

    def assets(self) -> list[dict]:
        return self._read()["assets"]

    def get(self, asset_id: str | None) -> dict | None:
        return next((a for a in self.assets() if a["id"] == asset_id), None) if asset_id else None

    def path(self, asset: dict) -> Path:
        return self.root / "files" / Path(str(asset.get("file") or "")).name

    def available(self) -> dict[str, dict]:
        return {a["id"]: a for a in self.assets() if self.path(a).is_file()}

    def from_source(self, provider: str, source_id: str) -> dict | None:
        """The asset that was already fetched for this result of a source: nothing is fetched twice."""
        return next((a for a in self.assets() if (a.get("source") or {}).get("provider") == provider and (a.get("source") or {}).get("id") == source_id
                     and self.path(a).is_file()), None)

    def add(self, data: bytes, filename: str, *, kind: str = "event", title: str = "", tags: list[str] | None = None, source: dict | None = None,
            found_for: str = "") -> dict:
        """Take a file into the library (or return the asset it already is). Raises ``CreatorError`` when the file
        cannot be read; a file that fails the check is still kept and says why (the user may know better)."""
        suffix = Path(filename or "").suffix.lower()
        if suffix not in AUDIO_TYPES:
            raise st.CreatorError("Import an audio file (WAV, MP3, M4A, OGG, FLAC).", 415)
        if not data:
            raise st.CreatorError("The file is empty.", 400)
        digest = hashlib.sha256(data).hexdigest()[:16]
        with self.store._lock:
            existing = self.get(digest)
            if existing is not None and self.path(existing).is_file():
                return existing
            (self.root / "files").mkdir(parents=True, exist_ok=True)
            path = self.root / "files" / f"{digest}{suffix}"
            st.atomic_write_bytes(path, data)
            try:
                samples = mu.decode(path)
            except (ValueError, OSError) as error:
                path.unlink(missing_ok=True)
                raise st.CreatorError(f"This file could not be read as audio: {error}", 415) from error
            measured = measure(samples, mu.MASTER_RATE, kind if kind in KINDS else "event")
            asset = {"id": digest, "file": path.name, "title": (title or mu.safe_title(filename))[:100], "kind": kind if kind in KINDS else "event",
                     "tags": [str(t)[:30] for t in (tags or [])[:12]], **measured, "bytes": len(data),
                     "source": source or {"provider": "local", "license": "own", "file": Path(filename).name[:120]},
                     "found_for": found_for[:160], "added_at": st.now()}
            document = self._read()
            document["assets"] = [a for a in document["assets"] if a["id"] != digest] + [asset]
            self._write(document)
            return asset

    def update(self, asset_id: str, patch: dict) -> dict:
        with self.store._lock:
            document = self._read()
            asset = next((a for a in document["assets"] if a["id"] == asset_id), None)
            if asset is None:
                raise st.CreatorError("This sound is not in the library.", 404)
            if isinstance(patch.get("title"), str) and patch["title"].strip():
                asset["title"] = patch["title"].strip()[:100]
            if isinstance(patch.get("tags"), list):
                asset["tags"] = [str(t)[:30] for t in patch["tags"][:12]]
            if isinstance(patch.get("note"), str):
                asset["note"] = patch["note"][:300]
            self._write(document)
            return asset

    def remove(self, asset_id: str) -> None:
        with self.store._lock:
            document = self._read()
            asset = next((a for a in document["assets"] if a["id"] == asset_id), None)
            if asset is None:
                return
            document["assets"] = [a for a in document["assets"] if a["id"] != asset_id]
            self._write(document)
            self.path(asset).unlink(missing_ok=True)

    def find(self, query: str, kind: str, exclude: set[str] | None = None, limit: int = 4) -> list[tuple[float, dict]]:
        """Assets that were found or imported before and fit these words, with how well (1.0: every word that names
        the thing is there): looked at before anything is fetched. Words every recording shares ("room tone",
        "ambience", "quiet") do not make two sounds the same - a cafe is not a ballroom."""
        wanted = set(tokens(query)) - _GENERIC
        if not wanted:
            return []
        scored = []
        for asset in self.assets():
            if asset["id"] in (exclude or set()) or asset.get("kind") != kind or (asset.get("checks") or {}).get("level") == "fail" \
                    or not self.path(asset).is_file():
                continue
            words = set(tokens(asset.get("title"))) | {w for tag in asset.get("tags") or [] for w in tokens(tag)} | set(tokens(asset.get("found_for")))
            hit = len(wanted & words) / len(wanted)
            if hit >= 0.5:
                scored.append((hit, asset))
        return sorted(scored, key=lambda pair: -pair[0])[:limit]
