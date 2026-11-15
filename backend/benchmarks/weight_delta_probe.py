"""H10: how far are CustomVoice and VoiceDesign from Base? (CPU, streaming)

Per tensor: relative delta norm ||X - Base|| / ||Base||, fraction of exactly
equal elements, cosine between the CustomVoice and VoiceDesign deltas (task
arithmetic interference), and for sampled matrices the rank that captures 90 /
99 % of the delta's energy (low-rank delta storage).

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.weight_delta_probe
"""

from __future__ import annotations

import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "backend" / "tests" / "results" / "expressive" / "weight-deltas-20261115.json"
SVD_LAYERS = {0, 7, 14, 21, 27}


def checkpoint(name: str) -> Path:
    return next((REPO / "data" / "models" / f"models--Qwen--Qwen3-TTS-12Hz-1.7B-{name}" / "snapshots").iterdir()) / "model.safetensors"


def group_of(key: str) -> str:
    if key.startswith("talker.code_predictor"):
        return "code_predictor"
    if "codec_embedding" in key or ("embed_tokens" in key and "codec" in key):
        return "codec_embedding"
    if "text_embedding" in key or "text_projection" in key:
        return "text_path"
    if "codec_head" in key:
        return "codec_head"
    match = re.search(r"layers\.(\d+)\.(self_attn|mlp)", key)
    if match:
        return f"talker_{match.group(2)}"
    if "norm" in key:
        return "norms"
    return "other"


def main() -> None:
    import torch
    from safetensors import safe_open

    base_f, cv_f, vd_f = (safe_open(str(checkpoint(n)), "pt") for n in ("Base", "CustomVoice", "VoiceDesign"))
    keys = [k for k in base_f.keys() if not k.startswith("speaker_encoder")]  # noqa: SIM118 - safe_open is not a dict
    cv_keys, vd_keys = set(cv_f.keys()), set(vd_f.keys())
    rows = []
    svd = []
    for key in keys:
        if key not in cv_keys or key not in vd_keys:
            rows.append({"key": key, "missing": True})
            continue
        base = base_f.get_tensor(key).float()
        cv = cv_f.get_tensor(key).float()
        vd = vd_f.get_tensor(key).float()
        if base.shape != cv.shape or base.shape != vd.shape:
            rows.append({"key": key, "shape_mismatch": [list(base.shape), list(cv.shape), list(vd.shape)]})
            continue
        norm = float(base.norm()) or 1.0
        d_cv, d_vd = cv - base, vd - base
        cos = float(torch.nn.functional.cosine_similarity(d_cv.flatten(), d_vd.flatten(), dim=0)) if d_cv.abs().sum() and d_vd.abs().sum() else None
        rows.append({
            "key": key, "group": group_of(key), "numel": base.numel(),
            "rel_cv": float(d_cv.norm()) / norm, "rel_vd": float(d_vd.norm()) / norm,
            "rel_cv_vd": float((cv - vd).norm()) / norm,
            "equal_cv": float((d_cv == 0).float().mean()), "equal_vd": float((d_vd == 0).float().mean()),
            "delta_cos_cv_vd": cos,
        })
        layer = re.search(r"talker\.model\.layers\.(\d+)\.", key)
        if base.ndim == 2 and layer and int(layer.group(1)) in SVD_LAYERS and key.endswith(("q_proj.weight", "down_proj.weight")):
            for label, delta in (("cv", d_cv), ("vd", d_vd)):
                s = torch.linalg.svdvals(delta)
                energy = (s**2).cumsum(0) / (s**2).sum()
                svd.append({"key": key, "delta": label, "rank90": int((energy < 0.90).sum()) + 1,
                            "rank99": int((energy < 0.99).sum()) + 1, "full_rank": min(delta.shape)})
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if "group" in row:
            groups[row["group"]].append(row)
    summary = {}
    for group, items in groups.items():
        weight = sum(r["numel"] for r in items)
        summary[group] = {
            "tensors": len(items), "params_M": round(weight / 1e6, 1),
            "rel_cv_median": round(statistics.median(r["rel_cv"] for r in items), 4),
            "rel_vd_median": round(statistics.median(r["rel_vd"] for r in items), 4),
            "rel_cv_vd_median": round(statistics.median(r["rel_cv_vd"] for r in items), 4),
            "equal_cv_mean": round(sum(r["equal_cv"] * r["numel"] for r in items) / weight, 4),
            "delta_cos_median": round(statistics.median(r["delta_cos_cv_vd"] for r in items if r["delta_cos_cv_vd"] is not None), 4)
            if any(r["delta_cos_cv_vd"] is not None for r in items) else None,
        }
    per_layer = defaultdict(list)
    for row in rows:
        layer = re.search(r"talker\.model\.layers\.(\d+)\.", row["key"])
        if layer and "rel_cv" in row:
            per_layer[int(layer.group(1))].append(row)
    layer_profile = {i: (round(statistics.median(r["rel_cv"] for r in v), 4), round(statistics.median(r["rel_vd"] for r in v), 4))
                     for i, v in sorted(per_layer.items())}
    result = {"summary": summary, "svd": svd, "layer_profile_rel_cv_vd": layer_profile,
              "anomalies": [r for r in rows if "missing" in r or "shape_mismatch" in r]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({**result, "rows": rows}, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
