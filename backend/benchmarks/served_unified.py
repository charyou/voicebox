"""H25 on the served path: one Voice-Lab-style session, Hybrid alone vs VoiceDesign + CustomVoice.

Drives the real server over HTTP (``/generate/qwen-batch``), the same route
Studio and the MCP tools use. One session = design 4 → direct 4 → design 4 →
direct 4 → anchored 2. Compared engine sets:

* ``hybrid``        one merged model for everything
* ``split``         VoiceDesign for design/anchored + CustomVoice for direction (today)

Records wall time per round (including model loads/switches), the server's own
per-frame telemetry, reported VRAM and resident models. History rows and draft
profiles created by the run are deleted afterwards unless ``--keep-history``.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.served_unified --sets hybrid split
"""

from __future__ import annotations

import argparse
import contextlib
import json
import time
import urllib.error
from datetime import datetime
from pathlib import Path

from backend.benchmarks.voice_design_http import _request, _wait

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
QWEN_MODELS = ("qwen-tts-1.7B", "qwen-custom-voice-1.7B", "qwen-voice-design-1.7B", "qwen-hybrid-1.7B", "qwen-tts-0.6B",
               "qwen-custom-voice-0.6B", "whisper-small")
TEXTS = [
    "Am Rand der alten Stadt steht ein kleines Observatorium. Jede Nacht notiert dort jemand geduldig, welche Sterne heller werden.",
    "Heute Morgen habe ich den Zug verpasst und musste eine halbe Stunde im Regen auf den nächsten warten.",
    "Die Bäckerei an der Ecke verkauft seit vierzig Jahren dieselben Brötchen, und sie schmecken immer noch wie früher.",
    "Ich bin mir nicht sicher, ob das eine gute Idee ist, aber wir können es gern einmal zusammen ausprobieren.",
]
BRIEFS = [
    "A German man in his forties with a warm, deep baritone voice. Calm, confident, measured pace, native German speaker.",
    "A woman around sixty, native German speaker. Mature, slightly husky alto voice, slow thoughtful tempo, gentle and warm.",
    "A young man in his early twenties, native German speaker, with a raspy, energetic tenor voice; he speaks fast.",
    "A cheerful young woman in her twenties, bright and fast, native German speaker.",
]
DIRECTIONS = [None, "Speak with growing excitement and joy, energetic, bright and fast.",
              "Speak in a sad, quiet voice, slow and close to tears.", "Speak angrily and loudly, sharp, tense and forceful."]
OLDER = "The same voice, but much older: about 80 years old, thinner, slower, slightly trembling, native German speaker."
SETS = {
    "hybrid": {"design": ("qwen_hybrid", "upstream"), "direct": ("qwen_hybrid", "upstream"), "anchored": ("qwen_hybrid", "upstream")},
    "split": {"design": ("qwen_voice_design", "upstream"), "direct": ("qwen_custom_voice", "upstream"),
              "anchored": ("qwen_voice_design", "upstream")},
    "split-graph": {"design": ("qwen_voice_design", "graph"), "direct": ("qwen_custom_voice", "upstream"),
                    "anchored": ("qwen_voice_design", "upstream")},
    "hybrid-graph": {"design": ("qwen_hybrid", "graph"), "direct": ("qwen_hybrid", "graph"), "anchored": ("qwen_hybrid", "upstream")},
}


def _state(base: str) -> dict:
    health = _request(base, "GET", "/health")
    models = _request(base, "GET", "/models/status")["models"]
    return {"vram_used_mb": health.get("vram_used_mb"), "loaded": sorted(m["model_name"] for m in models if m.get("loaded"))}


def _unload_all(base: str) -> None:
    for name in QWEN_MODELS:
        with contextlib.suppress(urllib.error.URLError, KeyError):
            _request(base, "POST", f"/models/{name}/unload")


def run_set(base: str, name: str, seed: int, timeout: float, out_dir: Path, keep: bool) -> dict:
    engines = SETS[name]
    _unload_all(base)
    time.sleep(2)
    draft = _request(base, "POST", "/profiles", {"name": f"H25 served · {name} · {datetime.now():%H%M%S}", "language": "de",
                                                 "voice_type": "designed", "design_prompt": BRIEFS[0],
                                                 "description": "Created by backend.benchmarks.served_unified"})["id"]
    rounds, created = [], []

    def submit(kind: str, items: list[dict]) -> list[dict]:
        engine, mode = engines[kind]
        started = time.perf_counter()
        response = _request(base, "POST", "/generate/qwen-batch", {
            "engine": engine, "batch_size": 4 if len(items) > 2 else 2, "optimization_mode": mode, "source": "studio_voice_lab",
            "sort_by_length": False,
            "items": [{"profile_id": draft, "language": "de", "seed": seed, **item} for item in items]})
        ids = [g["id"] for g in response["generations"]]
        created.extend(ids)
        finished = _wait(base, ids, timeout)
        wall = time.perf_counter() - started
        perf = [g.get("performance") or {} for g in finished]
        frames = next((p.get("batch_acoustic_frames") for p in perf if p.get("batch_acoustic_frames")), 0)
        entry = {"round": len(rounds) + 1, "kind": kind, "engine": engine, "mode": mode, "rows": len(items),
                 "wall_s": round(wall, 2), "status": [g["status"] for g in finished],
                 "errors": [g.get("error") for g in finished if g.get("error")],
                 "optimization_selected": sorted({str(g.get("optimization_selected")) for g in finished}),
                 "batch_ms_per_frame": next((p.get("batch_inference_ms_per_frame") for p in perf if p.get("batch_inference_ms_per_frame")), None),
                 "frames": frames, "wall_ms_per_frame": round(1000 * wall / frames, 1) if frames else None,
                 "audio_s": round(sum(g.get("duration") or 0 for g in finished), 1), **_state(base)}
        rounds.append(entry)
        print(f"[{name}] round {entry['round']} {kind}/{engine}/{mode}: wall {entry['wall_s']}s, server "
              f"{entry['batch_ms_per_frame']} ms/frame, VRAM {entry['vram_used_mb']} MB, loaded {entry['loaded']}", flush=True)
        for generation in finished:
            if generation["status"] == "completed":
                wav = _request(base, "GET", f"/audio/{generation['id']}", timeout=120)
                (out_dir / f"{name}-r{entry['round']}-{kind}-{generation['id'][:8]}.wav").write_bytes(wav)
        return finished

    try:
        first = submit("design", [{"text": TEXTS[i], "instruct": BRIEFS[i]} for i in range(4)])
        source = {"sources": [{"generation_id": first[0]["id"]}]}
        submit("direct", [{"text": TEXTS[i], "instruct": DIRECTIONS[i], "speaker": source} for i in range(4)])
        second = submit("design", [{"text": TEXTS[(i + 1) % 4], "instruct": BRIEFS[(i + 2) % 4]} for i in range(4)])
        source2 = {"sources": [{"generation_id": second[1]["id"]}]}
        submit("direct", [{"text": TEXTS[(i + 2) % 4], "instruct": DIRECTIONS[i], "speaker": source2} for i in range(4)])
        submit("anchored", [{"text": TEXTS[0], "instruct": OLDER, "speaker": source}, {"text": TEXTS[1], "instruct": OLDER, "speaker": source2}])
    finally:
        if not keep:
            for generation_id in created:
                with contextlib.suppress(urllib.error.URLError):
                    _request(base, "DELETE", f"/history/{generation_id}")
            with contextlib.suppress(urllib.error.URLError):
                _request(base, "DELETE", f"/profiles/{draft}")
    total = round(sum(r["wall_s"] for r in rounds), 1)
    warm = round(sum(r["wall_s"] for r in rounds[2:]), 1)
    result = {"set": name, "total_wall_s": total, "rounds_3_to_5_wall_s": warm, "peak_vram_mb": max(r["vram_used_mb"] or 0 for r in rounds),
              "audio_s": round(sum(r["audio_s"] for r in rounds), 1), "rounds": rounds}
    print(f"[{name}] total {total}s (rounds 3-5: {warm}s), peak VRAM {result['peak_vram_mb']} MB", flush=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:17493")
    parser.add_argument("--sets", nargs="+", default=["hybrid", "split"], choices=list(SETS))
    parser.add_argument("--seed", type=int, default=2311)
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--name", default="u23-served-20261123")
    parser.add_argument("--keep-history", action="store_true")
    args = parser.parse_args()
    out_dir = RESULTS / args.name
    (out_dir / "wav").mkdir(parents=True, exist_ok=True)
    path = out_dir / "served.json"
    results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"process": "served (Studio-managed ROCm server)", "sets": []}
    for name in args.sets:
        results["sets"].append({"at": datetime.now().isoformat(timespec="seconds"),
                                **run_set(args.base_url.rstrip("/"), name, args.seed, args.timeout, out_dir / "wav", args.keep_history)})
        path.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    _unload_all(args.base_url.rstrip("/"))


if __name__ == "__main__":
    main()
