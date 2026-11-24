"""Registry of research model artefacts (session 23).

Weights and learned artefacts never go into git (``data/`` and
``backend/tests/results/`` are ignored). Reproducibility is kept by a small
tracked manifest, ``docs/research/model-artifacts.json``:

* the source checkpoints (Hugging Face repo, snapshot revision, SHA-256 and size
  of every weight file) - the Hybrid is a deterministic function of two of them;
* the Hybrid merge recipe as the production code defines it;
* every learned artefact (steering directions, slot offsets, LoRA factors,
  predictors, distillation data) with its SHA-256, size and the command that
  produced it.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.research_artifacts snapshot
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.research_artifacts verify
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MODELS = REPO / "data" / "models"
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
MANIFEST = REPO / "docs" / "research" / "model-artifacts.json"
CHECKPOINTS = {
    "base": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    "custom_voice": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "voice_design": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    "base_06b": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
    "custom_voice_06b": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
}
PROBE = "backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks."
# artefact glob (relative to the results tree) -> (what, producing command)
ARTEFACTS = {
    "x23-expressive-20261123/pairs-*.pt": ("(expressive, neutral) code pairs", PROBE + "expressive_probe pairs --expression <e>"),
    "x23-expressive-20261123/steer-*.pt": ("per-layer steering directions (H32)", PROBE + "expressive_probe steer --expression <e>"),
    "x23-expressive-20261123/offset-*.pt": ("speaker-slot delivery offset + encoder axis (H34)", PROBE + "expressive_probe offset --expression <e>"),
    "x23-expressive-20261123/lora-*.pt": ("inline-tag LoRA factors on the Hybrid Talker (H36)", PROBE + "expressive_probe lora --expression <e>"),
    "v23-text-to-vector-20261123/dataset-*.pt": ("VoiceDesign short takes: brief, codes, speaker vector (H23/H35)", PROBE + "text_to_vector_probe dataset --briefs 480"),
    "v23-text-to-vector-20261123/predictor-*.pt": ("ridge predictor brief -> speaker vector (H23)", PROBE + "text_to_vector_probe fit"),
    "x24-laughter-20261124/prefix-*.pt": ("codec-code prefixes of owner-confirmed laughs (H38)", PROBE + "laugh_probe render"),
    "x24-laughter-20261124/steer-laugh-onset.pt": ("onset steering directions from two laughs (H39, no effect)", PROBE + "laugh_probe render"),
    "x24-capabilities-20261124/acts-vd-dataset.pt": ("layer-mean Talker activations of the 960 labelled design takes (H37/H41)",
                                                     PROBE + "capability_probe acts"),
    "x24-real-speakers-20261124/clips.pt": ("speaker vectors + Whisper features of 4,445 labelled Common Voice clips (H45)",
                                             PROBE + "real_speaker_probe vectors"),
    "x24-real-speakers-20261124/real-age.pt": ("age regressor and old-minus-young directions from real speakers (H45)",
                                                PROBE + "real_speaker_probe decode"),
    "x24-real-speakers-20261124/accent-meter.pt": ("Austrian/Swiss accent meter and phonetic age estimate on Whisper features (H47)",
                                                    PROBE + "real_speaker_probe decode"),
    "x24-real-speakers-20261124/acts-real.pt": ("layer-mean Talker activations of 296 real clips (accent steering, no effect)",
                                                 PROBE + "real_speaker_probe acts"),
    "d23-distill-06b-20261123/lora-design-06b-fixed.pt": ("voice-design LoRA for the 0.6B CustomVoice Talker (H35)",
                                                        PROBE + "distill_probe train --steps 1500 --suffix fixed"),
}


# Evaluation-only downloads (user-level Hugging Face cache, never loaded by a generation path).
EVALUATION_DOWNLOADS = {
    "audio_event_classifier": {"repo": "MIT/ast-finetuned-audioset-10-10-0.4593", "revision": "f826b80d28226b62986cc218e5cec390b1096902",
                               "use": "event_screen.py: AudioSet probabilities as a screen (not a verdict)", "licence": "BSD-3-Clause"},
    "common_voice_german": {"repo": "fsicoli/common_voice_22_0 (dataset; community mirror of Mozilla Common Voice 22.0)",
                            "revision": "ae911de250fe9375d08e2daa2105b671d659d446",
                            "files": ["transcript/de/{test,dev,other}.tsv", "audio/de/test/de_test_0.tar", "audio/de/dev/de_dev_0.tar",
                                      "audio/de/other/de_other_0.tar"],
                            "use": "real_speaker_probe.py: self-reported age and accent of real speakers", "licence": "CC0-1.0",
                            "note": "clips stay local; reference clips of contributors are for local research listening only"},
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()


def checkpoints(previous: dict) -> dict:
    out = {}
    for name, repo in CHECKPOINTS.items():
        snapshots = MODELS / f"models--{repo.replace('/', '--')}" / "snapshots"
        if not snapshots.is_dir():
            continue
        snapshot = next(snapshots.iterdir())
        files = {}
        for weights in sorted(snapshot.rglob("*.safetensors")):
            key = weights.relative_to(snapshot).as_posix()
            size = weights.stat().st_size
            known = previous.get(name, {}).get("files", {}).get(key)
            files[key] = known if known and known["bytes"] == size else {"bytes": size, "sha256": sha256(weights)}
        out[name] = {"repo": repo, "revision": snapshot.name, "files": files}
        print(f"{name}: {repo}@{snapshot.name[:12]} ({len(files)} weight files)", flush=True)
    return out


def hybrid_recipe() -> dict:
    from backend.backends.qwen_hybrid_backend import (
        _KEEP_SUFFIXES,
        QWEN_HYBRID_DEFAULT_MIX,
        QWEN_HYBRID_MIX_ENV,
        QWEN_HYBRID_VD_REPO,
    )

    return {"engine": "qwen_hybrid", "code": "backend/backends/qwen_hybrid_backend.py (merge_toward)",
            "formula": "w = (1 - t) * w_custom_voice + t * w_voice_design, in place after loading CustomVoice (bf16, on device)",
            "t": QWEN_HYBRID_DEFAULT_MIX, "t_override_env": QWEN_HYBRID_MIX_ENV, "kept_from_custom_voice": list(_KEEP_SUFFIXES),
            "toward": QWEN_HYBRID_VD_REPO, "expected_merged_tensors": 403, "stored_on_disk": False,
            "reproduce": "load CustomVoice, call merge_toward(model, VoiceDesign *.safetensors, t); research_lab.load('cv', hybrid_t=0.3)"}


def learned() -> list[dict]:
    out = []
    for pattern, (what, command) in ARTEFACTS.items():
        for path in sorted(RESULTS.glob(pattern)):
            out.append({"path": "backend/tests/results/expressive/" + path.relative_to(RESULTS).as_posix(), "what": what,
                        "bytes": path.stat().st_size, "sha256": sha256(path), "command": command, "base": "qwen_hybrid t=0.3"
                        if path.parts[-2].startswith("x23") else None})
    return out


def snapshot(_args) -> None:
    previous = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    manifest = {"schema_version": 1, "note": "Weights are not in git. This manifest pins them; see backend/benchmarks/research_artifacts.py.",
                "checkpoints": checkpoints(previous.get("checkpoints", {})), "hybrid": hybrid_recipe(), "learned_artefacts": learned(),
                "evaluation_downloads": EVALUATION_DOWNLOADS}
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {MANIFEST.relative_to(REPO)} ({len(manifest['learned_artefacts'])} learned artefacts)")


def verify(_args) -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    problems = []
    for name, entry in manifest["checkpoints"].items():
        snapshot_dir = MODELS / f"models--{entry['repo'].replace('/', '--')}" / "snapshots" / entry["revision"]
        for key, meta in entry["files"].items():
            path = snapshot_dir / key
            if not path.is_file():
                problems.append(f"{name}: missing {key}")
            elif sha256(path) != meta["sha256"]:
                problems.append(f"{name}: {key} changed")
    for item in manifest["learned_artefacts"]:
        path = REPO / item["path"]
        if not path.is_file():
            problems.append(f"missing {item['path']} (re-create: {item['command']})")
        elif sha256(path) != item["sha256"]:
            problems.append(f"changed {item['path']}")
    print("\n".join(problems) if problems else "VERIFIED: checkpoints and learned artefacts match the manifest")
    raise SystemExit(1 if problems else 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["snapshot", "verify"])
    args = parser.parse_args()
    {"snapshot": snapshot, "verify": verify}[args.command](args)


if __name__ == "__main__":
    main()
