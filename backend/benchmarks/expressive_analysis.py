"""Second-stage analysis for expressive_clone_probe runs.

Raw cosine of the 2,048-dim Qwen ECAPA vector is not discriminative (different
real speakers score 0.92-0.99), so identity is judged by *mean-centred* cosine
and rank-1 identification among the run's references. Delivery effects are
paired per voice and text against that voice's neutral take.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.expressive_analysis --run <dir>
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    import soundfile as sf
    import torch

    sys.path.insert(0, str(REPO))
    from backend.backends.qwen_speaker import QwenSpeakerEncoder

    run = Path(args.run)
    records = json.loads((run / "records.eval.json").read_text(encoding="utf-8"))
    emb = torch.load(run / "embeddings.pt")
    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    encoder = QwenSpeakerEncoder(checkpoint, device="cpu")
    vectors = {}
    for row in records:
        wav, sr = sf.read(str(run / row["wav"]), dtype="float32")
        vectors[row["id"]] = encoder.embed((wav, sr))
    refs = {k: v.float() for k, v in emb["refs"].items()}
    center = torch.stack(list(vectors.values()) + list(refs.values())).mean(0)

    def centred(a, b):
        a, b = a - center, b - center
        return float(torch.nn.functional.cosine_similarity(a, b, dim=0))

    ref_keys = list(refs)
    identity = {}
    for row in records:
        if row["condition"] == "cv_native":
            continue
        sims = {k: centred(vectors[row["id"]], refs[k]) for k in ref_keys}
        row["centred_sim"] = round(sims[row["voice"]], 3)
        row["rank1_correct"] = max(sims, key=sims.get) == row["voice"]
        key = row["condition"] + (":" + row["instruct_key"] if row["instruct_key"] else ":neutral")
        identity.setdefault(key, []).append(row)
    identity_summary = {
        key: {
            "n": len(rows),
            "rank1": f"{sum(r['rank1_correct'] for r in rows)}/{len(rows)}",
            "centred_sim_median": round(statistics.median(r["centred_sim"] for r in rows), 3),
        }
        for key, rows in identity.items()
    }
    ref_matrix = {f"{a}~{b}": round(centred(refs[a], refs[b]), 3) for i, a in enumerate(ref_keys) for b in ref_keys[i + 1 :]}

    # Paired delivery deltas: same voice, same text, instruct vs neutral.
    neutral = {(r["voice"], r["condition"], r["text_key"]): r for r in records if not r["instruct_key"]}
    deltas: dict[str, list[dict]] = {}
    for row in records:
        if not row["instruct_key"]:
            continue
        base = neutral.get((row["voice"], row["condition"], row["text_key"]))
        if not base:
            continue
        group = f"{'clone' if row['condition'] == 'cv_xvec' else 'native'}:{row['instruct_key']}"
        deltas.setdefault(group, []).append({
            "f0_median": (row["f0_median"] or 0) - (base["f0_median"] or 0),
            "f0_iqr": (row["f0_iqr"] or 0) - (base["f0_iqr"] or 0),
            "rms_db": row["rms_db_mean"] - base["rms_db_mean"],
            "pace": row["chars_per_s"] - base["chars_per_s"],
        })
    delta_summary = {
        group: {k: round(statistics.median(d[k] for d in items), 1) for k in ("f0_median", "f0_iqr", "rms_db", "pace")} | {"n": len(items)}
        for group, items in sorted(deltas.items())
    }
    out = {"identity": identity_summary, "reference_centred_similarity": ref_matrix, "delivery_deltas_vs_neutral": delta_summary}
    (run / "analysis.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    (run / "records.eval.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
