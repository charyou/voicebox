"""H20 (new 2026-11-15): closed-loop speaker-vector correction for CustomVoice.

Observation that motivates it: a CustomVoice take rendered from speaker vector
``t`` re-encodes to only ~0.6-0.7 centred similarity of ``t`` (L-2026-11-25).
If the gap is systematic, correcting the *input* by the measured error,
``v_{k+1} = v_k + alpha * (t - enc(render(v_k)))`` (norm kept), should move the
*output* closer to the target identity — a fixed-point iteration through the
renderer. Two seeds, alpha 1.0 and 0.5, three renders each; identity measured
with the learned space's mean (centred cosine) against the target vector.

Writes WAVs + records under ``backend/tests/results/expressive/<name>/`` and a
Listening Lab experiment (reference vs uncorrected vs corrected).

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.vector_feedback_probe --source <generation id>
"""

# ruff: noqa: RUF001  (German listening texts use typographic symbols)
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
TEXT = ("Servus beinand. Heut erklär i eich, warum a Schwarzes Loch gar ned so schwarz is, wia ma moant. "
        "Des is a bisserl wia beim Schreiner: Was ma ned siagt, is oft as Wichtigste.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, help="generation id whose audio defines the target identity")
    parser.add_argument("--name", default="h20-vector-feedback-20261115")
    parser.add_argument("--iterations", type=int, default=3)
    args = parser.parse_args()
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    sys.path.insert(0, str(REPO))
    from backend.utils.windows_scheduling import configure_windows_scheduling

    configure_windows_scheduling()
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import QwenSpeakerEncoder, generate_with_speaker_embeddings

    data = Path(os.environ["APPDATA"]) / "sh.voicebox.app"
    db = sqlite3.connect(f"file:{data / 'voicebox.db'}?mode=ro", uri=True)
    audio_path = db.execute("select audio_path from generations where id=?", (args.source,)).fetchone()[0]
    source_wav = Path(audio_path) if Path(audio_path).is_absolute() else data / audio_path
    space = torch.load(data / "cache" / "speaker_space" / "space.pt", weights_only=False)
    mean = space["mean"].float()

    def centred(a, b) -> float:
        return float(torch.nn.functional.cosine_similarity(a.float() - mean, b.float() - mean, dim=0))

    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    encoder = QwenSpeakerEncoder(checkpoint, device="cpu")
    target = encoder.embed(source_wav)
    model = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                          attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    out = RESULTS / args.name
    (out / "wav").mkdir(parents=True, exist_ok=True)
    reference_audio, reference_sr = sf.read(str(source_wav))
    sf.write(str(out / "wav" / "reference.wav"), reference_audio, reference_sr)
    records = []
    seeds = (11, 22)
    for alpha in (1.0, 0.5):
        vectors = [target.clone() for _ in seeds]
        for iteration in range(args.iterations):
            started = time.perf_counter()
            wavs = []
            for seed, vector in zip(seeds, vectors, strict=True):
                torch.manual_seed(seed)
                torch.cuda.manual_seed_all(seed)
                rendered, sr = generate_with_speaker_embeddings(model, [TEXT], [vector], ["german"], [None], max_new_tokens=cap)
                wavs.append((rendered[0], sr))
            for index, (seed, (wav, sr)) in enumerate(zip(seeds, wavs, strict=True)):
                take_id = f"a{alpha}-s{seed}-it{iteration}".replace(".", "")
                sf.write(str(out / "wav" / f"{take_id}.wav"), wav, sr)
                encoded = encoder.embed((wav, sr))
                similarity = centred(encoded, target)
                records.append({"id": take_id, "alpha": alpha, "seed": seed, "iteration": iteration, "wav": f"wav/{take_id}.wav",
                                "identity_to_target": round(similarity, 3),
                                "input_vs_target": round(centred(vectors[index], target), 3),
                                "duration_s": round(len(wav) / sr, 2)})
                corrected = vectors[index] + alpha * (target - encoded)
                vectors[index] = corrected * (float(target.norm()) / float(corrected.norm()))
            print(f"alpha {alpha} it {iteration}: " + ", ".join(
                f"{r['identity_to_target']}" for r in records[-len(seeds):]) + f" ({time.perf_counter() - started:.0f}s)", flush=True)
    (out / "records.json").write_text(json.dumps(records, indent=1), encoding="utf-8")

    def take(record_id, arm, label):
        record = next(r for r in records if r["id"] == record_id)
        return {"id": record_id, "arm": arm, "label": label, "audio": {"file": record["wav"]},
                "metrics": {"duration_s": record["duration_s"], "centred_sim": record["identity_to_target"]}}

    last = args.iterations - 1
    takes = [{"id": "reference", "arm": "reference", "label": "Referenz (Quell-Take)", "audio": {"file": "wav/reference.wav"}}]
    trials = []
    for seed in seeds:
        base, fixed = f"a10-s{seed}-it0", f"a10-s{seed}-it{last}"
        takes += [take(base, "plain", f"ohne Korrektur · Seed {seed}"), take(fixed, "corrected", f"korrigiert (α 1, {last}×) · Seed {seed}")]
        trials.append({"id": f"ab-{seed}", "kind": "ab", "a": base, "b": fixed, "reference": "reference", "criterion": "identity",
                       "question": "Welche Aufnahme klingt mehr nach der Referenz?"})
        trials.append({"id": f"nat-{seed}", "kind": "rate", "take": fixed, "criteria": ["naturalness"]})
    summary = "; ".join(f"α{r['alpha']} s{r['seed']} it{r['iteration']}: {r['identity_to_target']}" for r in records)
    manifest = {
        "schema_version": 1, "id": "h20-vector-feedback", "title": "Treuere Identität durch Vektor-Rückkopplung?",
        "hypothesis": "H20", "priority": 3, "kind": "probe-run",
        "question": "Klingt eine CustomVoice-Stimme mehr nach ihrer Vorlage, wenn der Eingabevektor um die gemessene Abweichung "
                    "des Outputs korrigiert wird?",
        "why": "CustomVoice trifft die angefragte Identität nur zu ~60–70 % (Encoder-Schätzung). Eine billige Korrektur würde "
               "Direct, Nudge, Relatives und Blend gleichzeitig treuer machen.",
        "baseline": "Direkter Render mit dem Vektor der Vorlage (heutiger Direct-Pfad).",
        "novelty": "Nach jedem Render: Eingabe += (Ziel − gemessener Output), 2 Iterationen.",
        "listen_for": ["Ist die korrigierte Version näher an der Referenz-Person?", "Bleibt sie natürlich, ohne Artefakte?"],
        "promising_if": "Korrigiert gewinnt im A/B und Natürlichkeit ≥ 4.",
        "decision": "Vielversprechend → Korrektur als Option („treuer“) für alle Vektor-Methoden; sonst verwerfen.",
        "automated": {"summary": summary + ". Encoder-Schätzungen; die Korrektur optimiert genau diese Metrik — Hören entscheidet."},
        "arms": [{"id": "reference", "label": "Referenz", "role": "reference"},
                 {"id": "plain", "label": "ohne Korrektur", "role": "baseline", "method": "direct"},
                 {"id": "corrected", "label": "mit Rückkopplung", "role": "candidate", "method": "direct.feedback"}],
        "takes": takes, "trials": trials, "publishable": True,
    }
    (out / "experiment.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"done -> {out}")


if __name__ == "__main__":
    main()
