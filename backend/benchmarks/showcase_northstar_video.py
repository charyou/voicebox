"""Cue sheets and videos for the showcase mixes (``showcase_northstar mix`` -> ``tools/studio/audiogram.py``).

The audiogram tool is generic; this module only translates the showcase's cue sheet (``final/mix.json``) into the
tool's spec: speakers with their look, the register of each line as the ring's mood, where speech starts after a
forced laugh or sob, and the counter that shows the clone's age.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar_video --mix ours_short --format short
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar_video --mix ours_full --format landscape --still 30 61.5
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
NAME = "ns25-showcase-20261124"
SPEAKERS = {
    "jule": {"label": "Jule", "color": "#F2B66D", "style": "line"},
    "merz": {"label": "Die Stimme", "color": "#6FB1FF", "style": "orb"},
    "alter": {"label": "Erzählstimme 3", "color": "#7BE0A6", "style": "orb"},
    "jakob": {"label": "Neun Sekunden", "color": "#FF8FB1", "style": "orb"},
    "ansage": {"label": "Ansage", "color": "#E8EAF0", "style": "plain", "shelf": False},
}
EVENTS = {("sob", "merz"): "schluchzt", ("laugh", "merz"): "lacht", ("laugh", "alter"): "lacht", ("laugh", "jakob"): "kichert"}
FRAME_HZ = 12.5


def spec_for(run_dir: Path, mix_key: str, final: str = "final") -> dict:
    """The audiogram spec of one finished mix."""
    from backend.benchmarks.showcase_northstar import BY_ID

    mix = json.loads((run_dir / final / "mix.json").read_text(encoding="utf-8"))[mix_key]
    records = {r["id"]: r for r in json.loads((run_dir / "records.json").read_text(encoding="utf-8"))}
    cues = []
    for cue in mix["cues"]:
        line, record = BY_ID[cue["line"]], records[cue["take"]]
        entry = {"start": cue["start_s"], "end": cue["end_s"], "speaker": cue["who"], "text": cue.get("text") or line["text"],
                 "mood": line["mode"]}
        prefix = record.get("prefix_frames") or 0
        if prefix and record.get("onset_event", True) and not cue.get("trimmed"):
            entry["text_start"] = round(cue["start_s"] + prefix / FRAME_HZ, 2)
            entry["event"] = EVENTS.get((line["mode"], cue["who"]), "…")
        cues.append(entry)
    voice = [c for c in cues if c["speaker"] == "merz"]
    spec = {"title": "Achtzehn Sekunden", "subtitle": "Ein Hörspiel aus dem Stimmenlabor", "disclosure": "Alle Stimmen KI-generiert",
            "speakers": SPEAKERS, "cues": cues}
    if voice:
        spec["counters"] = [{"label": "ALTER DER STIMME", "start": voice[0]["start"], "end": voice[-1]["end"] + 0.6}]
    return spec


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--mix", default="ours_short", help="key in final/mix.json, e.g. ours_full, ours_short, stock_full")
    parser.add_argument("--format", default="short", choices=["short", "landscape", "square"])
    parser.add_argument("--still", type=float, nargs="*", help="write PNG stills at these seconds instead of the video")
    parser.add_argument("--audio", type=Path, help="another audio file with the same timing (e.g. a mix with a score)")
    parser.add_argument("--suffix", default="")
    parser.add_argument("--final", default="final", help="folder of the cut inside the run folder")
    args = parser.parse_args()
    sys.path.insert(0, str(REPO))
    sys.path.insert(0, str(REPO / "tools" / "studio"))
    import audiogram

    run_dir = RESULTS / args.name
    mix = json.loads((run_dir / args.final / "mix.json").read_text(encoding="utf-8"))[args.mix]
    spec = spec_for(run_dir, args.mix, args.final)
    audio = args.audio or run_dir / mix["file"]
    spec_path = (run_dir / mix["file"]).with_suffix(".audiogram.json")
    spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    gram = audiogram.Audiogram(audio, spec, args.format)
    stem = (run_dir / mix["file"]).with_suffix("").name + f"_{args.format}{args.suffix}"
    video_dir = run_dir / ("video" if args.final == "final" else f"video-{args.final.removeprefix('final-')}")
    video_dir.mkdir(exist_ok=True)
    if args.still is not None:
        for second in args.still:
            target = video_dir / f"{stem}-{second:07.2f}.png"
            gram.still(second, target)
            print(target)
        return
    out = video_dir / f"{stem}.mp4"
    out.with_suffix(".srt").write_text(gram.subtitles(), encoding="utf-8")  # the captions as a sidecar file
    gram.render(audio, out)
    print(out)


if __name__ == "__main__":
    main()
