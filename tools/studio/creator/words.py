"""Word times: when each word of a passage is heard, in its take and in a cut.

Per take: the server's forced alignment of the text the take was rendered from (``POST /align``), cached in
``works/<w>/words/<take>.json`` and keyed by that text, so a take is aligned once and every cut, export and video
reuses it. Per cut: the same words moved onto the cut's timeline (the take's offset after trimming, the passage's
place in the piece, a line cut off by an interruption). Overlapping lines keep their own times.

Honesty rule: a word the aligner could not place or was unsure of (left out, said differently, swallowed by a
neighbour) is *estimated* between its sure neighbours and marked ``estimated: true``; a word after the point where
an interruption cut the line is marked ``cut: true`` and has no time. Nothing estimated is ever presented as measured.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from pathlib import Path

from . import store as st

VERSION = 1
CUT_TOLERANCE_S = 0.03


def text_key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def _path(store: st.CreatorStore, work_id: str, take_id: str) -> Path:
    return store.work_dir(work_id) / "words" / f"{st.check_id(take_id, 'take id')}.json"


def cached(store: st.CreatorStore, work_id: str, take_id: str, text: str) -> dict | None:
    doc = st.read_json(_path(store, work_id, take_id))
    if isinstance(doc, dict) and doc.get("version") == VERSION and doc.get("text") == text_key(text):
        return doc
    return None


def take_words(store: st.CreatorStore, vb, work_id: str, take_id: str, text: str, audio: Path) -> dict | None:
    """The take's words, aligned once and then read from the cache; ``None`` when the server cannot align."""
    doc = cached(store, work_id, take_id, text)
    if doc is not None or vb is None or not audio.is_file():
        return doc
    result = vb.align(audio.read_bytes(), text)
    if result is None:
        return None
    doc = {"version": VERSION, "text": text_key(text), "model": result.get("model"), "duration": result.get("duration"),
           "words": [{key: word.get(key) for key in ("text", "start", "end", "score", "reliable")} for word in result["words"]]}
    path = _path(store, work_id, take_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    st.atomic_write(path, json.dumps(doc, ensure_ascii=False))
    return doc


def ensure(store: st.CreatorStore, vb, work_id: str, sheet: dict, audio_of, progress=None) -> dict:
    """Align every take of a cut that is not aligned yet. ``audio_of(take_id) -> Path``. Never raises for a take:
    a take that cannot be aligned keeps estimated word times."""
    cues = [cue for cue in sheet["cues"] if (cue.get("spoken") or cue.get("text") or "").strip()]
    aligned = missing = 0
    for index, cue in enumerate(cues):
        text = cue.get("spoken") or cue["text"]
        if cached(store, work_id, cue["take"]["id"], text) is None and progress:
            progress(index, len(cues))
        try:
            doc = take_words(store, vb, work_id, cue["take"]["id"], text, audio_of(cue["take"]["id"]))
        except Exception:  # noqa: BLE001 - a missing take or a server hiccup must not fail an export
            doc = None
        if doc is None:
            missing += 1
        else:
            aligned += 1
    return {"aligned": aligned, "missing": missing}


def _norm(word: str) -> str:
    return re.sub(r"[^\w']", "", word.lower())


def _to_displayed(spoken_words: list[dict], displayed: list[str]) -> list[dict | None]:
    """The aligned words of the spoken text, matched to the words the caption shows (they differ only when the text
    was spoken differently from how it is shown); an unmatched shown word gets ``None``."""
    spoken = [_norm(word["text"]) for word in spoken_words]
    shown = [_norm(word) for word in displayed]
    if spoken == shown:
        return list(spoken_words)
    out: list[dict | None] = [None] * len(displayed)
    for block in difflib.SequenceMatcher(a=shown, b=spoken, autojunk=False).get_matching_blocks():
        for k in range(block.size):
            out[block.a + k] = spoken_words[block.b + k]
    return out


def _fill(words: list[dict], lo: float, hi: float) -> None:
    """Give estimated times to words without a sure time, shared out by letters between their sure neighbours."""
    k = 0
    while k < len(words):
        if words[k].get("cut") or not words[k]["estimated"]:
            k += 1
            continue
        j = k
        while j < len(words) and words[j]["estimated"] and not words[j].get("cut"):
            j += 1
        start = words[k - 1]["end"] if k > 0 and words[k - 1].get("end") is not None else lo
        end = words[j]["start"] if j < len(words) and words[j].get("start") is not None else hi
        end = max(end, start)
        weights = [len(word["text"]) + 1 for word in words[k:j]]
        total = sum(weights) or 1
        cursor = start
        for word, weight in zip(words[k:j], weights, strict=True):
            word["start"] = round(cursor, 3)
            cursor += (end - start) * weight / total
            word["end"] = round(cursor, 3)
        k = j


def cue_words(cue: dict, doc: dict | None) -> list[dict] | None:
    """One cue's words on the cut's timeline, aligned 1:1 with ``cue["text"].split()``; ``None`` without alignment."""
    if doc is None:
        return None
    displayed = cue["text"].split()
    matched = _to_displayed(doc["words"], displayed)
    offset = float(cue["take"].get("offset_s") or 0.0)
    shift = cue["start"] - offset
    out = []
    for text, word in zip(displayed, matched, strict=True):
        entry = {"text": text, "start": None, "end": None, "estimated": True}
        if word is not None and word.get("start") is not None:
            start, end = word["start"] + shift, word["end"] + shift
            if start >= cue["end"] - CUT_TOLERANCE_S:
                entry["cut"] = True  # interrupted before this word was heard
                out.append(entry)
                continue
            entry.update(start=round(max(start, cue["start"]), 3), end=round(min(end, cue["end"]), 3),
                         estimated=not word.get("reliable", False))
            if entry["estimated"]:  # placed, but unsure: keep it as a hint for the estimate, not as a measurement
                entry["start"] = entry["end"] = None
        out.append(entry)
    _fill(out, cue["start"], cue["end"])
    return out


def cut_words(store: st.CreatorStore, work_id: str, sheet: dict) -> dict[str, list[dict]]:
    """Every aligned cue of a cut: ``{segment id: words}`` (cache only; ``ensure`` aligns what is missing)."""
    out = {}
    for cue in sheet["cues"]:
        text = cue.get("spoken") or cue.get("text") or ""
        if not text.strip():
            continue
        words = cue_words(cue, cached(store, work_id, cue["take"]["id"], text))
        if words is not None:
            out[cue["segment"]] = words
    return out
