"""An independent ear for non-verbal events: an AudioSet classifier over research takes.

Session 24 screened laughs with a hand-made onset rule calibrated on two takes.
This module replaces such rules with a pretrained audio-event classifier (AST,
527 AudioSet classes) and checks it against what the owner heard:

    scan      score every take under the research results (2 s windows + whole clip)
    validate  compare with the listening verdicts of session 24
    finds     strongest events per class outside the takes already listened to

The classifier is evaluation-only: it never touches a generation path. It is an
automated estimate, not a judgement of naturalness.

Run with the ROCm environment (GPU) or any environment with transformers (CPU).
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

from backend.benchmarks import research_lab as lab

MODEL = "MIT/ast-finetuned-audioset-10-10-0.4593"
REVISION = "f826b80d28226b62986cc218e5cec390b1096902"
RUN = "x24-events-20261124"
# Evaluation-only downloads live in the user-level Hugging Face cache, not in the project's model folder.
EXTERNAL_CACHE = Path(os.environ.get("VOICEBOX_RESEARCH_CACHE") or Path.home() / ".cache" / "huggingface" / "hub")
# 1 s windows: against 19 laughs the owner confirmed, a 1 s onset window separates them from neutral takes
# (AUC 0.96, 16/19 above the neutral maximum); 2 s windows do not (0.74) - the sentence drowns a 0.6-0.9 s event.
WINDOW_S, DENSE_UNTIL_S = 1.0, 3.0

# AudioSet class names per event group; a group's score is the maximum of its classes.
GROUPS: dict[str, list[str]] = {
    "laugh": ["Laughter", "Giggle", "Chuckle, chortle", "Snicker", "Belly laugh", "Baby laughter"],
    "cry": ["Crying, sobbing", "Whimper", "Wail, moan", "Baby cry, infant cry"],
    "sigh": ["Sigh"],
    "gasp": ["Gasp", "Pant"],
    "breath": ["Breathing", "Wheeze", "Snoring"],
    "cough": ["Cough", "Throat clearing", "Sneeze", "Sniff"],
    "groan": ["Groan", "Grunt"],
    "whisper": ["Whispering"],
    "shout": ["Shout", "Yell", "Screaming", "Bellow", "Whoop", "Children shouting"],
    "sing": ["Singing", "Male singing", "Female singing", "Humming", "Chant", "Rapping", "Yodeling", "Choir"],
    "speech": ["Speech"],
}


class Events:
    """AudioSet probabilities for a waveform, per event group."""

    def __init__(self, device: str | None = None):
        import torch
        from huggingface_hub import snapshot_download
        from transformers import ASTFeatureExtractor, ASTForAudioClassification

        path = snapshot_download(MODEL, revision=REVISION, local_files_only=True, cache_dir=EXTERNAL_CACHE)
        self.extractor = ASTFeatureExtractor.from_pretrained(path)
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model = ASTForAudioClassification.from_pretrained(path).to(self.device).eval()
        names = {name: index for index, name in self.model.config.id2label.items()}
        missing = [name for group in GROUPS.values() for name in group if name not in names]
        if missing:
            raise KeyError(f"not AudioSet class names: {missing}")
        self.index = {group: [int(names[name]) for name in members] for group, members in GROUPS.items()}

    def _probabilities(self, pieces: list):
        """Sigmoid scores per piece. Batches have one fixed size (the last is padded) so the GPU sees one shape."""
        import torch

        size, out = 16, []
        for start in range(0, len(pieces), size):
            chunk = pieces[start : start + size]
            padded = chunk + [chunk[-1]] * (size - len(chunk))
            features = self.extractor(padded, sampling_rate=16000, return_tensors="pt").input_values.to(self.device)
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16, enabled=self.device == "cuda"):
                logits = self.model(features).logits
            out.append(torch.sigmoid(logits.float())[: len(chunk)].cpu())
        return torch.cat(out)

    def _groups(self, row) -> dict[str, float]:
        return {group: round(float(row[ids].max()), 4) for group, ids in self.index.items()}

    def score(self, wav, sr: int) -> dict[str, Any]:
        """``whole`` (10 s chunks, max), ``onset`` (first second), ``peak`` + ``peak_s`` (best 1 s window).

        Windows start every 0.5 s in the first three seconds and every second after that.
        Probabilities of short events are small (a confirmed laugh: 0.01-0.3); compare with neutral takes, not with 0.5."""
        import librosa
        import numpy as np

        y = np.asarray(wav, dtype=np.float32)
        if y.ndim > 1:
            y = y.mean(axis=1)
        if sr != 16000:
            y = librosa.resample(y, orig_sr=sr, target_sr=16000)
        if y.size < 1600:
            return {}
        window = int(WINDOW_S * 16000)
        seconds = [0.5 * i for i in range(int(DENSE_UNTIL_S * 2))] + [float(i) for i in range(int(DENSE_UNTIL_S), 600)]
        starts = [int(t * 16000) for t in seconds if t == 0 or t * 16000 < y.size - window // 2]
        short = [y[s : s + window] for s in starts]
        long = [y[s : s + 160000] for s in range(0, y.size, 160000) if y[s : s + 160000].size >= 1600]
        probabilities = self._probabilities(short + long)
        windows, whole = probabilities[: len(short)], probabilities[len(short) :].max(dim=0).values
        peak = self._groups(windows.max(dim=0).values)
        peak_s = {group: round(starts[int(windows[:, ids].max(dim=1).values.argmax())] / 16000, 1)
                  for group, ids in self.index.items()}
        return {"whole": self._groups(whole), "onset": self._groups(windows[0]), "peak": peak, "peak_s": peak_s}


def take_files() -> list[tuple[str, dict | None, Path]]:
    """Every take of every run: ``(key, record, path)``; Listening Lab folders (level-matched copies) are skipped."""
    out = []
    for folder in sorted(p for p in lab.RESULTS.iterdir() if p.is_dir() and (p / "wav").is_dir() and not (p / "experiment.json").exists()):
        records_path = folder / "records.json"
        records = {r["wav"]: r for r in json.loads(records_path.read_text(encoding="utf-8"))} if records_path.exists() else {}
        for path in sorted((folder / "wav").glob("*.wav")):
            out.append((f"{folder.name}/{path.stem}", records.get(f"wav/{path.name}"), path))
    return out


def load_scan() -> dict[str, dict]:
    path = lab.RESULTS / RUN / "scan.json"
    table = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    copies = {p.name for p in lab.RESULTS.iterdir() if (p / "experiment.json").exists()}
    return {key: row for key, row in table.items() if key.split("/")[0] not in copies}


def scan(_args) -> None:
    import soundfile as sf

    folder = lab.RESULTS / RUN
    folder.mkdir(parents=True, exist_ok=True)
    done = load_scan()
    events = Events()
    files = take_files()
    print(f"{len(files)} takes, {len(done)} already scored, device {events.device}", flush=True)
    for count, (key, record, path) in enumerate(files):
        if key in done:
            continue
        wav, sr = sf.read(str(path), dtype="float32")
        row = events.score(wav, sr)
        row.update({"run": key.split("/")[0], "duration_s": round(len(wav) / sr, 2)})
        for field in ("experiment", "variant", "voice", "instruct", "engine", "ability", "text"):
            if record and record.get(field) is not None:
                row[field] = record[field]
        done[key] = row
        if count % 250 == 0:
            (folder / "scan.json").write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            print(f"{count}/{len(files)} at {time.strftime('%H:%M:%S')}", flush=True)
    (folder / "scan.json").write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps({"model": MODEL, "revision": REVISION, "window_s": WINDOW_S, "dense_until_s": DENSE_UNTIL_S,
                                                  "groups": GROUPS, "takes": len(done)}, indent=1), encoding="utf-8")
    print(f"scored {len(done)} takes -> {folder / 'scan.json'}", flush=True)


def auc(positives: list[float], negatives: list[float]) -> float | None:
    if not positives or not negatives:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in positives for n in negatives)
    return round(wins / (len(positives) * len(negatives)), 3)


def heard() -> dict[str, dict[str, list[str]]]:
    """Owner verdicts of session 24 as take keys: ``{event: {"yes": [...], "no": [...]}}``.

    Read from the Lab store: a take counts as heard "yes" when its
    expressiveness rating (the "do you hear it" criterion) is 4 or 5, "no" at 1 or 2.
    """
    from tools.studio.lab_store import LabStore, latest_answers

    store = LabStore()
    manifests = store._all_manifests()
    table = load_scan()
    out: dict[str, dict[str, list[str]]] = {}
    sources = {"s24-laughter": ("x24-laughter-20261124", lambda trial: "laugh"),
               "s24b-own-laugh-and-sob": ("x24-laughter-20261124", lambda trial: "cry" if "cry" in trial or "sob" in trial else "laugh"),
               "s24-capability-census": ("x24-census-20261124", lambda trial: trial.split("-")[0])}
    for experiment_id, (run, event_of) in sources.items():
        if experiment_id not in manifests:
            continue
        keys = {key.split("/")[1].replace(".", "_"): key for key in table if key.startswith(run + "/")}
        trials = {trial["id"]: trial for trial in manifests[experiment_id][0].get("trials", [])}
        for (trial_id, criterion, _rater), event in latest_answers(store.feedback(experiment_id)).items():
            trial = trials.get(trial_id) or {}
            if criterion != "expressiveness" or not isinstance(event.get("value"), (int, float)) or event["value"] == 3:
                continue
            key = keys.get(str(trial.get("take")))
            if key:
                out.setdefault(event_of(trial_id), {"yes": [], "no": []})["yes" if event["value"] >= 4 else "no"].append(key)
    return out


def validate(_args) -> None:
    table = load_scan()
    verdicts = heard()
    report: dict[str, Any] = {"heard": {}, "variants": {}}
    for event, sides in verdicts.items():
        if event not in GROUPS:
            continue
        rows = {side: [table[key]["peak"][event] for key in keys if key in table] for side, keys in sides.items()}
        report["heard"][event] = {"yes": sorted(rows["yes"]), "no": sorted(rows["no"]), "auc_yes_vs_no": auc(rows["yes"], rows["no"])}
        print(f"heard {event:8s} yes {sorted(rows['yes'])}  no {sorted(rows['no'])}", flush=True)
    # neutral takes of the session-24 runs: the false-alarm side for every group
    neutral = [row for key, row in table.items() if row.get("variant") in ("none", "neutral-n") and row["run"].startswith("x24-")]
    report["neutral_n"] = len(neutral)
    report["neutral_p95"] = {group: round(sorted(row["peak"][group] for row in neutral)[int(0.95 * (len(neutral) - 1))], 3)
                             for group in GROUPS}
    report["neutral_max"] = {group: max(row["peak"][group] for row in neutral) for group in GROUPS}
    print("neutral p95", report["neutral_p95"], flush=True)
    print("neutral max", report["neutral_max"], flush=True)
    for run in ("x24-laughter-20261124", "x24-census-20261124"):
        groups: dict[str, list[dict]] = {}
        for row in table.values():
            if row["run"] == run:
                groups.setdefault(f"{row.get('experiment')}/{row.get('variant')}", []).append(row)
        for name, rows in groups.items():
            summary = {group: [round(lab.median([r["peak"][group] for r in rows]), 3),
                               sum(r["peak"][group] > max(0.1, report["neutral_max"][group]) for r in rows)]
                       for group in ("laugh", "cry", "whisper", "shout", "sing", "sigh", "cough")}
            report["variants"][f"{run}:{name}"] = {"n": len(rows), **summary}
            print(f"{name:34s} n={len(rows):2d} " + " ".join(f"{g}:{v[0]:.2f}/{v[1]}" for g, v in summary.items()), flush=True)
    (lab.RESULTS / RUN / "validate.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


def finds(args) -> None:
    """Strongest events per group, with where they came from."""
    table = load_scan()
    report = {}
    for group in GROUPS:
        if group == "speech":
            continue
        ranked = sorted(table.items(), key=lambda item: -item[1].get("peak", {}).get(group, 0.0))[: args.top]
        report[group] = [{"key": key, "p": row["peak"][group], "at_s": row["peak_s"][group], "onset": row["onset"][group],
                          "variant": row.get("variant"), "voice": row.get("voice"), "instruct": (row.get("instruct") or "")[:80]}
                         for key, row in ranked]
        above = sum(row.get("peak", {}).get(group, 0.0) >= args.threshold for row in table.values())
        print(f"\n== {group}: {above} takes >= {args.threshold}", flush=True)
        for item in report[group][: args.show]:
            print(f"  {item['p']:.2f} @{item['at_s']:>4}s  {item['key']}  [{item['variant']}] {item['instruct'][:50]}", flush=True)
    (lab.RESULTS / RUN / "finds.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("scan")
    sub.add_parser("validate")
    p = sub.add_parser("finds")
    p.add_argument("--top", type=int, default=40)
    p.add_argument("--show", type=int, default=12)
    p.add_argument("--threshold", type=float, default=0.3)
    args = parser.parse_args()
    lab.setup()
    {"scan": scan, "validate": validate, "finds": finds}[args.command](args)


if __name__ == "__main__":
    main()
