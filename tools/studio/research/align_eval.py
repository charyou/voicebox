"""Word alignment on real Creator takes: MMS_FA forced alignment vs the energy heuristic of the video renderer.

No ground truth exists for TTS takes, so three proxies:
1. pauses: inside a take, every clear silence (>= 150 ms below -40 dB of the take's loud level) should sit *between*
   two words; a word that straddles such a silence is a wrong time (or a pause inside a word).
2. boundaries: how far the nearest word boundary is from the middle of each silence.
3. robustness: align with a sentence that was never spoken inserted, and with a spoken sentence left out.
"""
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

repo = Path(sys.argv[1])
device = sys.argv[2] if len(sys.argv) > 2 else "cpu"
sys.path.insert(0, str(repo))
import torch

if device == "cpu":
    torch.cuda.is_available = lambda: False  # force the service onto the CPU for this measurement
from backend.services import alignment as al

spec = importlib.util.spec_from_file_location("ag", repo / "tools" / "studio" / "audiogram.py")
ag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ag)

CUTS = [("die-frau-die-fuer-alle-einen-platz-fand", "p002", "c025", "de"),
        ("grand-slams", "p003", None, "de"),
        ("alice-s-adventures-in-wonderland", "p002", "c006", "en"),
        ("the-bliss-protocol", "p002", None, "en")]


def silences(mono, sr, min_s=0.15):
    hop = sr // 100
    frames = np.sqrt(np.mean(mono[: len(mono) // hop * hop].reshape(-1, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(frames + 1e-9)
    loud = np.percentile(db, 95)
    quiet = db < loud - 40
    out, start = [], None
    for k, q in enumerate(np.append(quiet, False)):
        if q and start is None:
            start = k
        elif not q and start is not None:
            if (k - start) / 100 >= min_s:
                out.append((start / 100, k / 100))
            start = None
    # only silences inside the speech (not lead/tail)
    if out and out[0][0] <= 0.02:
        out = out[1:]
    if out and out[-1][1] >= len(frames) / 100 - 0.02:
        out = out[:-1]
    return out


def judge(words, gaps):
    """words: [(start, end)] in order. Returns straddles, boundary distances."""
    straddle, dist = 0, []
    for a, b in gaps:
        mid = (a + b) / 2
        for s, e in words:
            overlap = min(e, b) - max(s, a)
            if overlap > 0.08 and (b - a) > 0.15 and s < a - 0.02 and e > b + 0.02:
                straddle += 1
        bounds = [x for s, e in words for x in (s, e)]
        if bounds:
            nearest = min(bounds, key=lambda x: abs(x - mid))
            inside = a - 0.03 <= nearest <= b + 0.03
            dist.append(0.0 if inside else min(abs(nearest - a), abs(nearest - b)))
    return straddle, dist


def heuristic(mono, sr, text):
    cue = {"start": 0.0, "end": len(mono) / sr, "text": text}
    feats = {"mono": mono}
    return [(a, b) for _w, a, b in ag.word_times(cue, feats, sr)]


rows = {"mms": {"straddle": 0, "dist": [], "words": 0, "unreliable": 0, "scores": []},
        "heuristic": {"straddle": 0, "dist": [], "words": 0}}
timing = []
lang_rows = {}
examples = []
for work, part, cut, language in CUTS:
    base = repo / "data" / "studio-creator" / "works" / work
    cut = cut or json.loads((base / "parts" / f"{part}.json").read_text(encoding="utf-8"))["cuts"][-1]["id"]
    sheet = json.loads((base / "cuts" / part / cut / "cut.json").read_text(encoding="utf-8"))
    for cue in sheet["cues"][:14]:
        path = base / "audio" / f"{cue['take']['id']}.wav"
        if not path.is_file() or not cue.get("spoken", "").strip():
            continue
        mono, sr = sf.read(str(path), dtype="float32")
        if mono.ndim > 1:
            mono = mono.mean(axis=1)
        text = cue["spoken"]
        t0 = time.perf_counter()
        result = al.align(mono, sr, text)
        if device != "cpu":
            torch.cuda.synchronize()
        timing.append((time.perf_counter() - t0, len(mono) / sr))
        timed = [(w["start"], w["end"]) for w in result["words"] if w["start"] is not None]
        gaps = silences(mono, sr)
        st_m, d_m = judge(timed, gaps)
        st_h, d_h = judge(heuristic(mono, sr, text), gaps)
        r = rows["mms"]
        r["straddle"] += st_m
        r["dist"] += d_m
        r["words"] += len(result["words"])
        r["unreliable"] += sum(1 for w in result["words"] if not w["reliable"])
        r["scores"] += [w["score"] for w in result["words"] if w["score"] is not None]
        h = rows["heuristic"]
        h["straddle"] += st_h
        h["dist"] += d_h
        h["words"] += len(result["words"])
        lang_rows.setdefault(language, []).append((st_m, st_h, len(gaps)))
        if len(examples) < 3 and len(result["words"]) > 6:
            examples.append({"take": cue["take"]["id"][:8], "lang": language,
                             "words": [(w["text"], w["start"], w["end"], w["score"]) for w in result["words"][:8]]})

print(f"device={device}  takes={len(timing)}  audio={sum(d for _t, d in timing):.1f}s  align wall={sum(t for t, _d in timing):.2f}s "
      f"(first call incl. load {timing[0][0]:.2f}s; median per take {np.median([t for t, _d in timing[1:]]) * 1000:.0f} ms, "
      f"per audio second {np.median([t / d for t, d in timing[1:]]) * 1000:.0f} ms)")
for name, r in rows.items():
    d = np.array(r["dist"]) * 1000
    print(f"{name:9}: silences {len(d)}, straddled {r['straddle']}, boundary inside silence {np.mean(d == 0) * 100:.0f} %, "
          f"miss median {np.median(d[d > 0]) if (d > 0).any() else 0:.0f} ms")
r = rows["mms"]
print(f"mms scores: words {r['words']}, unreliable {r['unreliable']}, score p5/p50 {np.percentile(r['scores'], 5):.2f}/{np.percentile(r['scores'], 50):.2f}")
for lang, items in lang_rows.items():
    print(lang, "straddles mms/heuristic:", sum(a for a, _b, _c in items), "/", sum(b for _a, b, _c in items), "of silences", sum(c for *_x, c in items))
for example in examples:
    print(json.dumps(example, ensure_ascii=False))

# robustness: one German and one English take, a sentence inserted / removed
for work, part, cut, language, extra in [("die-frau-die-fuer-alle-einen-platz-fand", "p002", "c025", "de", "Das hier wurde niemals gesagt und fehlt."),
                                         ("alice-s-adventures-in-wonderland", "p002", "c006", "en", "This sentence was never spoken at all.")]:
    base = repo / "data" / "studio-creator" / "works" / work
    sheet = json.loads((base / "cuts" / part / cut / "cut.json").read_text(encoding="utf-8"))
    cue = max(sheet["cues"][:14], key=lambda c: c["spoken"].count("."))
    mono, sr = sf.read(str(base / "audio" / f"{cue['take']['id']}.wav"), dtype="float32")
    mono = mono.mean(axis=1) if mono.ndim > 1 else mono
    sentences = [s for s in cue["spoken"].replace("! ", "!|").replace("? ", "?|").replace(". ", ".|").split("|") if s]
    inserted = " ".join(sentences[:1] + [extra] + sentences[1:])
    removed = " ".join(sentences[:1] + sentences[2:]) if len(sentences) > 2 else None
    for label, text in (("as spoken", cue["spoken"]), ("inserted", inserted), ("removed", removed)):
        if not text:
            continue
        res = al.align(mono, sr, text)
        flags = [(w["text"], w["score"], round((w["end"] or 0) - (w["start"] or 0), 2)) for w in res["words"] if not w["reliable"]]
        durations = [(w["end"] - w["start"]) / max(1, len(al.romanise(w["text"]))) for w in res["words"] if w["start"] is not None]
        longest = max(res["words"], key=lambda w: (w["end"] or 0) - (w["start"] or 0))
        print(f"{language} {label:9}: words {len(res['words'])}, unreliable {len(flags)}: {flags[:9]}; "
              f"longest word '{longest['text']}' {longest['end'] - longest['start']:.2f}s; s/char p95 {np.percentile(durations, 95):.3f}")
    if removed:
        print("   removed sentence:", sentences[1][:80])
