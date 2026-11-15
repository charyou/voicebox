"""U11/H11: a speaker-vector gender axis that flags gender-flipped design takes.

Axis = mean(embedding of takes designed as women) - mean(designed as men),
normalised, built from existing VoiceDesign probe runs (no GPU). Each take's
projection on the axis is compared with its description's gender; takes on the
"wrong" side are flagged. Validated against the owner's listening report
(L-2026-11-18: a female take in `age68_acoustic_graph`). Also measures H11:
does the first second of a take already carry its gender/identity?

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.gender_axis_probe
"""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
RUNS = ("hypC-20261114", "hypC2-graph-vs-upstream")


def described_gender(instruct: str) -> str | None:
    text = instruct.lower()
    if any(word in text for word in ("woman", "female", "frau", " her ")):
        return "f"
    if any(word in text for word in (" man ", "a man", "male", "mann", " his ")):
        return "m"
    return None


def main() -> None:
    import soundfile as sf
    import torch

    sys.path.insert(0, str(REPO))
    from backend.backends.qwen_speaker import QwenSpeakerEncoder

    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    encoder = QwenSpeakerEncoder(checkpoint, device="cpu")
    takes = []
    for run in RUNS:
        for row in json.loads((RESULTS / run / "records.eval.json").read_text(encoding="utf-8")):
            gender = described_gender(row["instruct"])
            if gender is None:
                continue
            wav, sr = sf.read(str(RESULTS / run / row["wav"]), dtype="float32")
            takes.append({
                "id": f"{run}/{row['id']}", "condition": row["condition"], "gender": gender,
                "full": encoder.embed((wav, sr)), "first1s": encoder.embed((wav[: sr], sr)),
                "first2s": encoder.embed((wav[: 2 * sr], sr)), "f0": row.get("f0_median"),
            })
    center = torch.stack([t["full"] for t in takes]).mean(0)
    female = torch.stack([t["full"] for t in takes if t["gender"] == "f"]).mean(0)
    male = torch.stack([t["full"] for t in takes if t["gender"] == "m"]).mean(0)
    axis = (female - male) / (female - male).norm()
    threshold = float(((female - center) @ axis + (male - center) @ axis) / 2)
    flagged, rows = [], []
    for take in takes:
        score = float((take["full"] - center) @ axis) - threshold
        early1 = float((take["first1s"] - center) @ axis) - threshold
        early2 = float((take["first2s"] - center) @ axis) - threshold
        heard_as = "f" if score > 0 else "m"
        row = {"id": take["id"], "condition": take["condition"], "described": take["gender"], "score": round(score, 2),
               "early1s": round(early1, 2), "early2s": round(early2, 2), "f0": take["f0"],
               "flip": heard_as != take["gender"],
               "id_sim_first1s_to_full": round(float(torch.nn.functional.cosine_similarity(take["first1s"] - center, take["full"] - center, dim=0)), 3),
               "id_sim_first2s_to_full": round(float(torch.nn.functional.cosine_similarity(take["first2s"] - center, take["full"] - center, dim=0)), 3)}
        rows.append(row)
        if row["flip"]:
            flagged.append(row)
    agree1 = sum((r["early1s"] > 0) == (r["score"] > 0) for r in rows) / len(rows)
    agree2 = sum((r["early2s"] > 0) == (r["score"] > 0) for r in rows) / len(rows)
    by_gender = {g: [r["score"] for r in rows if r["described"] == g] for g in ("m", "f")}
    summary = {
        "takes": len(rows), "flagged": flagged,
        "score_median_by_described": {g: round(statistics.median(v), 2) for g, v in by_gender.items()},
        "early_gender_agreement": {"first1s": round(agree1, 3), "first2s": round(agree2, 3)},
        "early_identity_similarity_median": {
            "first1s": statistics.median(r["id_sim_first1s_to_full"] for r in rows),
            "first2s": statistics.median(r["id_sim_first2s_to_full"] for r in rows),
        },
    }
    out = RESULTS / "gender-axis-20261115.json"
    out.write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    torch.save({"center": center, "axis": axis, "threshold": threshold}, RESULTS / "gender-axis-20261115.pt")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
