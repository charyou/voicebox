"""H4: do Chinese VoiceDesign descriptions behave differently from English ones?

Qwen documents VoiceDesign descriptions in English and Chinese; Studio writes
English (German descriptions failed, L-2026-11-12). This probe renders the same
four briefs in English and in Chinese with the same German script and the same
seed through the *served* path (``/generate/qwen-batch``), adds automated
estimates (duration, gender side vs description) and writes a Listening Lab
experiment with blind EN-vs-ZH pairs into the Studio Lab store.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.brief_language_probe [--server http://127.0.0.1:17493]
"""

# ruff: noqa: RUF001  (Chinese briefs use full-width punctuation on purpose)
from __future__ import annotations

import argparse
import importlib.util
import json
import random
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = (
    "Wissen Sie, was mich an den Sternen am meisten fasziniert? Dass wir heute Licht sehen, das losgeschickt wurde, "
    "lange bevor es uns überhaupt gab. Eigentlich schauen wir jede Nacht in die Vergangenheit."
)
BRIEFS = [
    ("bavarian_old_man", "m",
     "A man in his early seventies from Upper Bavaria, native German speaker with a warm, noticeable Bavarian accent. "
     "Low, slightly gravelly voice, slow and deliberate pace, dry humour, like a craftsman explaining physics.",
     "一位七十出头、来自上巴伐利亚的男性，母语为德语，带有温暖而明显的巴伐利亚口音。声音低沉，略带沙哑，语速缓慢而从容，"
     "带着冷幽默，像一位工匠在讲解物理。"),
    ("bright_young_woman", "f",
     "A cheerful young woman in her early twenties, native German speaker. Bright, clear, high voice, fast and lively, "
     "smiling while she talks, full of curiosity.",
     "一位二十出头、开朗的年轻女性，母语为德语。声音明亮、清澈、偏高，语速快而活泼，说话时面带微笑，充满好奇心。"),
    ("calm_documentary_woman", "f",
     "A woman in her forties, native German speaker, calm documentary narrator. Deep, warm, velvety voice, steady breath, "
     "measured pace with gentle pauses, quiet authority.",
     "一位四十多岁的女性，母语为德语，沉稳的纪录片旁白。声音低沉、温暖、如天鹅绒般柔和，气息平稳，语速适中并带有轻柔的停顿，"
     "透着安静的权威感。"),
    ("raspy_sarcastic_man", "m",
     "A man in his fifties, native German speaker. Raspy, smoky voice with a dry, sarcastic edge, medium-low pitch, "
     "relaxed pace, sounds slightly unimpressed.",
     "一位五十多岁的男性，母语为德语。声音沙哑、带烟嗓，语气干涩而带点讽刺，音调中低，语速放松，听起来有点不以为然。"),
]


def _json(server: str, path: str, payload: dict | None = None, method: str | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(f"{server}{path}", data=data, method=method or ("POST" if data else "GET"),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.loads(response.read())


def _wait(server: str, ids: list[str]) -> list[dict]:
    while True:
        rows = [_json(server, f"/history/{gid}") for gid in ids]
        if all(row["status"] in {"completed", "failed"} for row in rows):
            return rows
        time.sleep(3)


def _lab_store():
    spec = importlib.util.spec_from_file_location("lab_store_probe", REPO / "tools" / "studio" / "lab_store.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", default="http://127.0.0.1:17493")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else random.randint(0, 2_000_000_000)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M")
    draft = _json(args.server, "/profiles", {
        "name": f"Research · brief language EN vs ZH · {stamp}", "language": "de", "voice_type": "designed",
        "design_prompt": BRIEFS[0][2], "default_engine": "qwen_voice_design", "description": "H4 probe (Voice Lab research).",
    })
    takes: dict[str, list[dict]] = {}
    for lang, index in (("en", 2), ("zh", 3)):
        response = _json(args.server, "/generate/qwen-batch", {
            "engine": "qwen_voice_design", "batch_size": 4, "optimization_mode": "upstream", "normalize": True,
            "sort_by_length": False, "source": "studio_voice_lab",
            "items": [{"profile_id": draft["id"], "text": SCRIPT, "language": "de", "seed": seed, "instruct": brief[index]}
                      for brief in BRIEFS],
        })
        takes[lang] = _wait(args.server, [row["id"] for row in response["generations"]])
        print(f"{lang}: {[round(row.get('duration') or 0, 1) for row in takes[lang]]} s", flush=True)
    lab = _lab_store()
    manifest_takes, trials, summary = [], [], []
    for position, (key, described, _en, _zh) in enumerate(BRIEFS):
        pair = []
        for lang in ("en", "zh"):
            row = takes[lang][position]
            metrics = {"duration_s": round(row.get("duration") or 0, 2)}
            try:
                analysis = _json(args.server, f"/voices/analysis/{row['id']}")
                if analysis.get("gender"):
                    metrics["gender_score"] = analysis["gender"]["score"]
            except Exception as error:  # estimates are optional
                print(f"analysis failed for {row['id']}: {error}", file=sys.stderr)
            manifest_takes.append({
                "id": row["id"], "arm": f"brief-{lang}", "label": f"{key} · {lang.upper()}", "method": f"describe.brief-{lang}",
                "audio": {"generation_id": row["id"]}, "text": SCRIPT, "instruct": row.get("instruct"), "metrics": metrics,
            })
            pair.append(row["id"])
            side = "f" if metrics.get("gender_score", 0) > 0 else "m"
            summary.append(f"{key}/{lang}: {metrics['duration_s']} s, sounds {side} (described {described})")
        trials.append({"id": f"ab-{key}", "kind": "ab", "a": pair[0], "b": pair[1], "criterion": "fit", "blind": True,
                       "question": f"Which take matches the description better? ({key.replace('_', ' ')})"})
        trials.append({"id": f"same-{key}", "kind": "ab", "a": pair[0], "b": pair[1], "criterion": "naturalness", "blind": True,
                       "question": "Which take sounds more natural (ignore whether it fits)?"})
    manifest = lab.normalize_experiment({
        "id": f"h4-brief-language-{stamp}",
        "title": "Chinesische vs. englische Stimmbeschreibungen (VoiceDesign)",
        "hypothesis": "H4",
        "priority": 7,
        "kind": "probe-run",
        "question": "Folgt VoiceDesign einer chinesischen Beschreibung genauer oder anders als derselben Beschreibung auf Englisch?",
        "why": "Qwen dokumentiert Beschreibungen auf Englisch und Chinesisch; wir nutzen nur Englisch. Wenn Chinesisch präziser "
               "trifft (Alter, Geschlecht, Akzent), wird es ein Lab-Flag oder sogar der Standard.",
        "baseline": "Englische Beschreibung (heutiger Standard). Gleiches deutsches Skript, gleicher Seed, gleiches Modell.",
        "novelty": "Dieselbe Beschreibung, sinngetreu ins Chinesische übersetzt.",
        "listen_for": ["Passt die Stimme zur Beschreibung (Alter, Geschlecht, Akzent, Charakter)?",
                       "Klingt das Deutsch natürlich – oder schleicht sich ein fremder Akzent ein?",
                       "Hörst du überhaupt einen Unterschied? „Kein Unterschied“ ist eine wertvolle Antwort."],
        "promising_if": "Chinesisch trifft die Beschreibung mindestens gleich gut und klingt nicht fremder.",
        "decision": "Vielversprechend → „中文“ wird ein Voice-Lab-Flag bzw. Standard-Option; sonst bleibt Englisch.",
        "automated": {"summary": "; ".join(summary) + ". Schätzungen, kein Urteil."},
        "source": {"kind": "probe-run", "probe": "brief_language_probe", "draft_profile_id": draft["id"], "seed": seed},
        "arms": [{"id": "brief-en", "label": "English brief", "role": "baseline", "method": "describe.brief-en"},
                 {"id": "brief-zh", "label": "中文 brief", "role": "candidate", "method": "describe.brief-zh"}],
        "takes": manifest_takes,
        "trials": trials,
        "publishable": True,
    })
    folder = REPO / "data" / "studio-lab" / "experiments" / manifest["id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "experiment.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    print("\n".join(summary))
    print(f"experiment {manifest['id']} -> {folder}")


if __name__ == "__main__":
    main()
