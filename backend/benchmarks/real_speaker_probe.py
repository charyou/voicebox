"""Session 24 — age and accent from real speakers (Common Voice German, CC0).

VoiceDesign's own labels cannot teach fine age steps or dialect (L-2026-11-34):
its takes do not realise them. Real speakers with self-reported age and accent can.

    vectors   speaker vectors (Qwen Base encoder) and Whisper-encoder features of labelled clips
    decode    what is decodable (age, gender, Austrian/Swiss accent); a real-age regressor;
              how the session-24 "old age" score behaves on real people
    acts      Talker activations of real clips (teacher-forced) -> accent steering directions
    render    age steps on saved voices, clones from accented references, accent steering
    evaluate  WER/prosody/identity + predicted age + accent meter on the rendered takes

The corpus is read from the user-level Hugging Face cache (three archives, 2.1 GB,
mirror ``fsicoli/common_voice_22_0`` at a pinned revision); clips stay local and
are never committed. Reference clips of real contributors are used for local
research listening only.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import tarfile
from pathlib import Path
from typing import Any

from backend.benchmarks import research_lab as lab, research_train as rt
from backend.benchmarks.event_screen import EXTERNAL_CACHE

CV_REPO = "fsicoli/common_voice_22_0"
CV_REVISION = "ae911de250fe9375d08e2daa2105b671d659d446"
SPLITS = ("test", "dev", "other")
NAME = "x24-real-speakers-20261124"
YEARS = {"teens": 16, "twenties": 25, "thirties": 35, "fourties": 45, "fifties": 55, "sixties": 65, "seventies": 75,
         "eighties": 85, "nineties": 95}
WHISPER_LAYERS = (6, 12)
REGIONS = {"bavarian": ("bay", "bair"), "swabian": ("schwäb", "schwab"), "saxon": ("sächs", "sachs"), "franconian": ("fränk",),
           "viennese": ("wien",), "tyrolean": ("tirol",), "north": ("nordd", "hamburg", "platt"), "ruhr": ("ruhr",),
           "rhine": ("rhein", "köln", "koel"), "berlin": ("berlin",), "hessian": ("hess",)}
NEW_TEXTS = ["Ich habe gestern Abend noch lange mit meiner Schwester über das Wetter und die Ernte geredet.",
             "Wenn du magst, zeige ich dir nachher den kürzesten Weg durch die Stadt zum Bahnhof."]
WINDOW = (4, 60)


def corpus() -> Path:
    return EXTERNAL_CACHE / f"datasets--{CV_REPO.replace('/', '--')}" / "snapshots" / CV_REVISION


def accent_class(label: str) -> str | None:
    low = label.lower()
    if not low:
        return None
    foreign = any(word in low for word in ("amerikan", "britisch", "französ", "niederländ", "ungar", "russ", "tschech", "poln",
                                           "italien", "slowak", "span", "rumän", "griech", "türk", "akzent aus", "luxemb"))
    if foreign:
        return "foreign"
    if "österreich" in low or "wien" in low or "tirol" in low:
        return "at"
    if "schweiz" in low:
        return "ch"
    return "de"


def region(label: str) -> str | None:
    low = label.lower().replace("niedersächs", "nieders.")  # Lower Saxony is not Saxon
    for name, needles in REGIONS.items():
        if any(needle in low for needle in needles):
            return name
    return None


def metadata() -> list[dict[str, Any]]:
    csv.field_size_limit(10**9)
    rows = []
    for split in SPLITS:
        with open(corpus() / "transcript" / "de" / f"{split}.tsv", encoding="utf-8") as handle:
            for row in csv.DictReader(handle, delimiter="\t", quoting=csv.QUOTE_NONE):
                rows.append({"split": split, "speaker": row["client_id"][:16], "path": row["path"], "text": row["sentence"],
                             "age": row["age"] or None, "gender": {"male_masculine": "m", "female_feminine": "f"}.get(row["gender"]),
                             "accent_label": row["accents"], "accent": accent_class(row["accents"]), "region": region(row["accents"])})
    return rows


def select(rows: list[dict], per_speaker: int, plain_de: int, seed: int = 2411) -> list[dict]:
    """Up to ``per_speaker`` clips of every speaker with an age, a non-German accent or a region; plus a
    bounded sample of speakers labelled only "Deutschland Deutsch"."""
    speakers: dict[str, list[dict]] = {}
    for row in rows:
        speakers.setdefault(row["speaker"], []).append(row)
    rng = random.Random(seed)
    chosen, plain = [], []
    for speaker, clips in speakers.items():
        head = clips[0]
        informative = head["age"] or head["accent"] in ("at", "ch") or head["region"]
        if informative:
            chosen.append(speaker)
        elif head["accent"] == "de":
            plain.append(speaker)
    chosen += rng.sample(plain, min(plain_de, len(plain)))
    return [clip for speaker in chosen for clip in sorted(speakers[speaker], key=lambda c: -len(c["text"]))[:per_speaker]]


def read_clips(wanted: dict[str, dict]):
    """Yield ``(meta, wav, sr)`` for the wanted clip paths, reading the archives sequentially."""
    import soundfile as sf

    for split in SPLITS:
        if not any(meta["split"] == split for meta in wanted.values()):
            continue
        for archive in sorted((corpus() / "audio" / "de" / split).glob("*.tar")):
            with tarfile.open(archive) as tar:
                for member in tar:
                    name = member.name.rsplit("/", 1)[-1]
                    if not member.isfile() or name not in wanted or wanted[name]["split"] != split:
                        continue
                    try:
                        wav, sr = sf.read(io.BytesIO(tar.extractfile(member).read()), dtype="float32")
                    except Exception as error:  # a damaged clip must not stop the pass
                        print(f"unreadable {name}: {error}", flush=True)
                        continue
                    yield wanted[name], (wav.mean(axis=1) if wav.ndim > 1 else wav), sr


def trim(wav, sr: int):
    import librosa

    cut, _ = librosa.effects.trim(wav, top_db=35)
    return cut if cut.size > sr // 2 else wav


class WhisperFeatures:
    """Mean-pooled Whisper-small encoder states: a phonetic view that a speaker vector does not have."""

    def __init__(self, asr: lab.Asr | None = None):
        self.asr = asr or lab.Asr()

    def __call__(self, wav, sr: int):
        import librosa
        import numpy as np
        import torch

        y = np.asarray(wav, dtype=np.float32)
        if sr != 16000:
            y = librosa.resample(y, orig_sr=sr, target_sr=16000)
        y = y[: 12 * 16000]
        features = self.asr.processor(y, sampling_rate=16000, return_tensors="pt").input_features
        with torch.inference_mode():
            out = self.asr.model.model.encoder(features.to(self.asr.device, torch.float16), output_hidden_states=True)
        frames = max(int(len(y) / 320), 1)  # encoder frames are 20 ms
        return {layer: out.hidden_states[layer][0, :frames].float().mean(0).cpu() for layer in WHISPER_LAYERS}


def vectors(args) -> None:
    lab.setup()
    import torch

    folder = lab.RESULTS / args.name
    folder.mkdir(parents=True, exist_ok=True)
    clips = select(metadata(), args.per_speaker, args.plain_de)
    wanted = {clip["path"]: clip for clip in clips}
    print(f"{len(clips)} clips of {len({c['speaker'] for c in clips})} speakers", flush=True)
    scorer = lab.Scorer()
    whisper = WhisperFeatures()
    meta, speaker, phonetic = [], [], {layer: [] for layer in WHISPER_LAYERS}
    for count, (clip, wav, sr) in enumerate(read_clips(wanted)):
        wav = trim(wav, sr)
        if len(wav) / sr < 2.0:
            continue
        speaker.append(scorer.embed((wav, sr)).float().cpu().half())
        features = whisper(wav, sr)
        for layer in WHISPER_LAYERS:
            phonetic[layer].append(features[layer].half())
        meta.append({**clip, "duration_s": round(len(wav) / sr, 2)})
        if count % 500 == 0:
            print(f"{count}/{len(clips)}", flush=True)
    torch.save({"meta": meta, "speaker": torch.stack(speaker), "whisper": {layer: torch.stack(v) for layer, v in phonetic.items()},
                "corpus": {"repo": CV_REPO, "revision": CV_REVISION, "splits": SPLITS}}, folder / "clips.pt")
    print(f"saved {len(meta)} clips -> {folder / 'clips.pt'}", flush=True)


# ── analysis ────────────────────────────────────────────────────────────────


def _speaker_table(stored):
    """Per speaker: mean vectors and labels."""
    import numpy as np

    groups: dict[str, list[int]] = {}
    for index, meta in enumerate(stored["meta"]):
        groups.setdefault(meta["speaker"], []).append(index)
    speakers = list(groups)
    head = [stored["meta"][groups[s][0]] for s in speakers]
    table = {"speaker": speakers, "age": np.array([YEARS.get(h["age"] or "", np.nan) for h in head], dtype=float),
             "gender": np.array([h["gender"] or "" for h in head]), "accent": np.array([h["accent"] or "" for h in head]),
             "x": np.stack([stored["speaker"][groups[s]].float().mean(0).numpy() for s in speakers])}
    for layer in WHISPER_LAYERS:
        table[f"w{layer}"] = np.stack([stored["whisper"][layer][groups[s]].float().mean(0).numpy() for s in speakers])
    return table


def _pca(x, k: int = 64):
    import numpy as np

    mean = x.mean(0)
    _u, _s, vt = np.linalg.svd(x - mean, full_matrices=False)
    z = (x - mean) @ vt[:k].T
    return mean, vt[:k], z.mean(0), z.std(0) + 1e-6


def _auc(z, y, folds: int = 5, seed: int = 0) -> float:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import StratifiedKFold, cross_val_predict

    proba = cross_val_predict(LogisticRegression(C=0.3, max_iter=3000, class_weight="balanced"), z, y,
                              cv=StratifiedKFold(folds, shuffle=True, random_state=seed), method="predict_proba")[:, 1]
    return round(float(roc_auc_score(y, proba)), 3)


class RealAge:
    """Predicted age in years from a speaker vector: ridge on 64 components, per gender, on real speakers.

    ``move`` shifts a vector along the gender's old-minus-young mean difference (inside the
    64 components) until the regressor predicts the target age; the norm is kept.
    """

    def __init__(self, table=None, gender_of=None):
        import numpy as np
        import torch
        from sklearn.linear_model import Ridge

        path = lab.RESULTS / NAME / "real-age.pt"
        if table is None:
            state = torch.load(path)
            for key, value in state.items():
                if isinstance(value, dict):
                    value = {g: (v.numpy() if hasattr(v, "numpy") else v) for g, v in value.items()}
                setattr(self, key, value.numpy() if hasattr(value, "numpy") else value)
            return
        known = ~np.isnan(table["age"])
        x, years = table["x"][known], table["age"][known]
        genders = np.array([gender_of(row) for row in x])
        self.mean, self.basis, self.zmean, self.zstd = _pca(table["x"])
        self.weights, self.bias, self.direction, self.count = {}, {}, {}, {}
        for g in ("m", "f"):
            mask = genders == g
            z = self._z(x[mask])
            model = Ridge(alpha=30.0).fit(z, years[mask])
            self.weights[g] = (model.coef_ / self.zstd) @ self.basis  # d years / d vector
            self.bias[g] = float(model.intercept_ - (self.zmean / self.zstd) @ model.coef_ - self.mean @ self.weights[g])
            delta = x[mask & (years >= 60)].mean(0) - x[mask & (years <= 35)].mean(0)
            self.direction[g] = (delta @ self.basis.T) @ self.basis
            self.count[g] = {"speakers": int(mask.sum()), "old": int((mask & (years >= 60)).sum()), "young": int((mask & (years <= 35)).sum())}

    def _z(self, x):
        return ((x - self.mean) @ self.basis.T - self.zmean) / self.zstd

    def save(self) -> None:
        import torch

        def tensor(value):
            return torch.from_numpy(value) if hasattr(value, "shape") else value

        state = {k: ({g: tensor(x) for g, x in v.items()} if isinstance(v, dict) else tensor(v)) for k, v in self.__dict__.items()}
        torch.save(state, lab.RESULTS / NAME / "real-age.pt")

    def years(self, vector, gender: str) -> float:
        import numpy as np

        v = np.asarray(vector.float().cpu() if hasattr(vector, "float") else vector, dtype=np.float32)
        return round(float(v @ self.weights[gender] + self.bias[gender]), 1)

    def move(self, vector, gender: str, target_years: float):
        import torch

        direction = self.direction[gender]
        step = (target_years - self.years(vector, gender)) / float(self.weights[gender] @ direction)
        moved = vector.float().cpu() + step * torch.from_numpy(direction).float()
        return moved * (float(vector.float().norm()) / float(moved.norm())), step


def decode(args) -> None:
    import warnings

    import numpy as np
    import torch
    from sklearn.linear_model import Ridge
    from sklearn.model_selection import KFold, cross_val_predict

    from backend.benchmarks.capability_probe import OldAge

    warnings.filterwarnings("ignore")
    lab.setup()
    folder = lab.RESULTS / args.name
    table = _speaker_table(torch.load(folder / "clips.pt"))
    scorer_gender = torch.load(lab.RESULTS / "gender-axis-20261115.pt")

    def gender_of(vector) -> str:
        score = float((torch.from_numpy(vector).float() - scorer_gender["center"]) @ scorer_gender["axis"]) - float(scorer_gender["threshold"])
        return "f" if score > 0 else "m"

    axis_gender = np.array([gender_of(row) for row in table["x"]])
    labelled = table["gender"] != ""
    report: dict[str, Any] = {"speakers": len(table["speaker"]),
                              "gender_axis_agreement": round(float((axis_gender[labelled] == table["gender"][labelled]).mean()), 3),
                              "gender_labelled": int(labelled.sum())}
    spaces = {"vector": "x", **{f"whisper L{layer}": f"w{layer}" for layer in WHISPER_LAYERS}}
    known = ~np.isnan(table["age"])
    years = table["age"][known]
    report["age"] = {"speakers": int(known.sum()), "per_decade": {str(int(y)): int((years == y).sum()) for y in sorted(set(years))}}
    for name, key in spaces.items():
        mean, basis, zmean, zstd = _pca(table[key])
        z = ((table[key] - mean) @ basis.T - zmean) / zstd
        entry: dict[str, Any] = {}
        # age: cross-validated regression within each gender (gender from the axis, since few speakers report it)
        predicted = np.zeros(int(known.sum()))
        for g in ("m", "f"):
            mask = axis_gender[known] == g
            predicted[mask] = cross_val_predict(Ridge(alpha=30.0), z[known][mask], years[mask], cv=KFold(5, shuffle=True, random_state=0))
        entry["age_r"] = round(float(np.corrcoef(predicted, years)[0, 1]), 3)
        entry["age_mae_years"] = round(float(np.abs(predicted - years).mean()), 1)
        entry["age_baseline_mae"] = round(float(np.abs(years - years.mean()).mean()), 1)
        entry["age_mean_prediction_by_decade"] = {str(int(y)): round(float(predicted[years == y].mean()), 1) for y in sorted(set(years))}
        for g in ("m", "f"):
            mask = axis_gender[known] == g
            old, young = mask & (years >= 60), mask & (years <= 35)
            if old.sum() >= 8:
                both = old | young
                entry[f"auc_60plus_vs_35minus_{g}"] = [_auc(z[known][both], old[both]), int(old.sum()), int(young.sum())]
            mid, twenties = mask & (years == 45), mask & (years == 25)
            if mid.sum() >= 8:
                both = mid | twenties
                entry[f"auc_fourties_vs_twenties_{g}"] = [_auc(z[known][both], mid[both]), int(mid.sum()), int(twenties.sum())]
        for accent in ("at", "ch"):
            both = np.isin(table["accent"], [accent, "de"])
            y = table["accent"][both] == accent
            entry[f"auc_{accent}_vs_de"] = [_auc(z[both], y), int(y.sum()), int((~y).sum())]
        report[name] = entry
        print(name, json.dumps(entry), flush=True)
    # the session-24 "old age" score (trained on VoiceDesign labels) on real speakers
    old_age = OldAge()
    logits = np.array([old_age.logit(torch.from_numpy(row)) for row in table["x"][known]])
    report["old_age_score_on_real_speakers"] = {
        "r_with_years": round(float(np.corrcoef(logits, years)[0, 1]), 3),
        "mean_p_by_decade": {str(int(y)): round(float((1 / (1 + np.exp(-logits[years == y]))).mean()), 3) for y in sorted(set(years))}}
    real_age = RealAge(table, gender_of)
    real_age.save()
    report["real_age_counts"] = real_age.count
    report["cosine_real_vs_voicedesign_old_direction"] = {
        g: round(float(real_age.direction[g] @ old_age.direction[g] / (np.linalg.norm(real_age.direction[g]) * np.linalg.norm(old_age.direction[g]))), 3)
        for g in ("m", "f")}
    print(json.dumps({k: report[k] for k in ("old_age_score_on_real_speakers", "real_age_counts", "cosine_real_vs_voicedesign_old_direction",
                                             "gender_axis_agreement")}), flush=True)
    # accent meter on Whisper features, kept for the rendered takes
    key = f"w{args.accent_layer}"
    mean, basis, zmean, zstd = _pca(table[key])
    from sklearn.linear_model import LogisticRegression

    meters = {}
    for accent in ("at", "ch"):
        both = np.isin(table["accent"], [accent, "de"])
        z = ((table[key][both] - mean) @ basis.T - zmean) / zstd
        model = LogisticRegression(C=0.3, max_iter=3000, class_weight="balanced").fit(z, table["accent"][both] == accent)
        meters[accent] = {"coef": torch.from_numpy(model.coef_[0]).float(), "intercept": float(model.intercept_[0])}
    z_known = ((table[key][known] - mean) @ basis.T - zmean) / zstd
    age_model = Ridge(alpha=30.0).fit(z_known, years)
    torch.save({"layer": args.accent_layer, "mean": torch.from_numpy(mean), "basis": torch.from_numpy(basis), "zmean": torch.from_numpy(zmean),
                "zstd": torch.from_numpy(zstd), "meters": meters,
                "age": {"coef": torch.from_numpy(age_model.coef_).float(), "intercept": float(age_model.intercept_)}}, folder / "accent-meter.pt")
    (folder / "decode.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


class AccentMeter:
    """P(Austrian) / P(Swiss) against German-labelled speakers and an age estimate, from Whisper-encoder features.

    Trained on real recordings (many microphones); on clean synthetic speech only differences
    between takes of one experiment are meaningful, not the absolute values."""

    def __init__(self, whisper: WhisperFeatures | None = None):
        import torch

        self.state = torch.load(lab.RESULTS / NAME / "accent-meter.pt")
        self.whisper = whisper

    def __call__(self, wav, sr: int) -> dict[str, float]:
        return self.from_feature(self.whisper(wav, sr)[self.state["layer"]])

    def from_feature(self, feature) -> dict[str, float]:
        import math

        s = self.state
        z = ((feature.float() - s["mean"]) @ s["basis"].T - s["zmean"]) / s["zstd"]
        out = {accent: round(1 / (1 + math.exp(-(float(z @ m["coef"]) + m["intercept"]))), 3) for accent, m in s["meters"].items()}
        out["years"] = round(float(z @ s["age"]["coef"]) + s["age"]["intercept"], 1)
        return out


# ── model experiments ───────────────────────────────────────────────────────


def _pick_references(stored, per_class: int, seed: int = 2411, label_contains: list[str] | None = None) -> list[dict]:
    """Clips to clone from: accented and regional speakers plus German controls, 5-9 s, one clip per speaker.

    ``label_contains`` instead takes every speaker whose self-reported accent contains one of the words."""
    rng = random.Random(seed)
    meter = AccentMeter()
    if label_contains:
        speakers: dict[str, dict] = {}
        for index, meta in enumerate(stored["meta"]):
            low = meta["accent_label"].lower().replace("niedersächs", "nieders.")
            hit = next((word for word in label_contains if word.lower() in low), None)
            if hit and 3.5 <= meta["duration_s"] <= 10.0:
                scores = meter.from_feature(stored["whisper"][meter.state["layer"]][index])
                speakers.setdefault(meta["speaker"], {**meta, "index": index, "meter": scores, "class": region(meta["accent_label"]) or hit})
        return list(speakers.values())
    by_class: dict[str, dict[str, dict]] = {}
    for index, meta in enumerate(stored["meta"]):
        if not 5.0 <= meta["duration_s"] <= 9.5:
            continue
        cls = meta["region"] or meta["accent"]
        if cls in (None, "foreign") or (cls == "de" and meta["accent_label"] != "Deutschland Deutsch"):
            continue
        scores = meter.from_feature(stored["whisper"][meter.state["layer"]][index])
        by_class.setdefault(cls, {}).setdefault(meta["speaker"], {**meta, "index": index, "meter": scores})
    picks = []
    for cls, speakers in sorted(by_class.items()):
        if cls in ("at", "ch"):  # the clearest accents by the meter (in-sample: a way to pick, not a result)
            chosen = sorted(speakers, key=lambda s: -speakers[s]["meter"][cls])[:per_class]
        elif cls == "de":
            chosen = sorted(speakers, key=lambda s: speakers[s]["meter"]["at"] + speakers[s]["meter"]["ch"])[:per_class]
        else:
            chosen = rng.sample(sorted(speakers), min(per_class, len(speakers)))
        picks += [{**speakers[s], "class": cls} for s in chosen]
    return picks


def acts(args) -> None:
    """Teacher-force real clips through the merged engine; store layer means per clip (accent directions)."""
    lab.setup()
    import torch

    folder = lab.RESULTS / args.name
    stored = torch.load(folder / "clips.pt")
    rng = random.Random(2411)
    per_speaker: dict[str, dict] = {}
    for index, meta in enumerate(stored["meta"]):
        if meta["accent"] in ("at", "ch", "de") and 3.5 <= meta["duration_s"] <= 9.0 and not meta["region"]:
            per_speaker.setdefault(meta["speaker"], {**meta, "index": index})
    chosen = []
    for accent in ("at", "ch", "de"):
        pool = [m for m in per_speaker.values() if m["accent"] == accent]
        chosen += rng.sample(pool, min(args.acts_per_class, len(pool)))
    wanted = {clip["path"]: clip for clip in chosen}
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    out_meta, means, nll = [], [], []
    with torch.inference_mode():
        for count, (clip, wav, sr) in enumerate(read_clips(wanted)):
            wav = trim(wav, sr)
            codes = wrapper.model.speech_tokenizer.encode([wav], sr=sr).audio_codes[0]
            row = {"text": clip["text"], "vector": stored["speaker"][clip["index"]].float()}
            out = rt.teacher_force(wrapper, row, codes.long(), hidden_layers=True, sub=False, eos=False, window=WINDOW)
            means.append(out["layer_means"].half().cpu())
            nll.append(float(out["loss0"]))
            out_meta.append(clip)
            if count % 60 == 0:
                print(f"acts {count}/{len(chosen)} nll {nll[-1]:.2f}", flush=True)
    torch.save({"meta": out_meta, "means": torch.stack(means), "nll": nll, "window": WINDOW}, folder / "acts-real.pt")
    print(f"saved {len(out_meta)} clips; mean nll {sum(nll) / len(nll):.2f}", flush=True)


def _accent_direction(layer: int, accent: str, whisper_norm):
    """Accent-minus-German class mean at one layer, inside its 64 leading components, in whisper units."""
    import numpy as np
    import torch

    stored = torch.load(lab.RESULTS / NAME / "acts-real.pt")
    labels = np.array([m["accent"] for m in stored["meta"]])
    means = stored["means"][:, layer].float()
    delta = means[torch.from_numpy(labels == accent)].mean(0) - means[torch.from_numpy(labels == "de")].mean(0)
    _mean, basis, _zm, _zs = _pca(means.numpy())
    basis = torch.from_numpy(basis).float()
    delta = (delta @ basis.T) @ basis
    return delta / delta.norm() * float(whisper_norm[layer]), float(delta.norm())


def render(args) -> None:
    lab.setup()
    import contextlib

    import soundfile as sf
    import torch

    from backend.benchmarks.capability_probe import OLD_INSTRUCT, WHISPER_DIRECTION

    run = lab.Run(args.name, seed=args.seed)
    folder = run.dir
    scorer = lab.Scorer()
    path = folder / "reference_vectors.pt"
    vectors = torch.load(path) if path.exists() else {key: scorer.embed(ref.audio) for key, ref in lab.references().items()}
    torch.save(vectors, path)
    voices = args.voices
    genders = {voice: ("f" if scorer.gender_score(vectors[voice]) > 0 else "m") for voice in voices}
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    done = {r["variant"] for r in run.records}

    def batch(experiment, variant, rows, tags, context=None, ref_codes=None, **extra):
        if variant in done:
            return
        with context if context is not None else contextlib.nullcontext():
            result = lab.generate(wrapper, rows, seed=args.seed)
        wavs, sr = lab.decode(wrapper, result["codes"], ref_codes)
        for row, wav, (voice, take, more) in zip(rows, wavs, tags, strict=True):
            run.add(experiment, variant, voice, wav, sr, text=row["text"], instruct=row.get("instruct"), take=take, **extra, **more)
        run.save()
        print(f"{experiment}/{variant}: {result['wall_s']:.1f}s frames {result['frames']}", flush=True)

    if "age" in args.parts:
        real_age = RealAge()
        base = {voice: real_age.years(vectors[voice], genders[voice]) for voice in voices}
        print("predicted age of the saved voices:", base, flush=True)
        tags = [(voice, take, {"identity_ref": voice, "gender": genders[voice]}) for voice in voices for take in range(len(NEW_TEXTS))]
        batch("age", "realage-none", [{"text": text, "vector": vectors[voice]} for voice in voices for text in NEW_TEXTS], tags)
        for target in args.ages:
            moved = {voice: real_age.move(vectors[voice], genders[voice], target) for voice in voices}
            print(f"age {target}: steps {json.dumps({v: round(m[1], 2) for v, m in moved.items()})}", flush=True)
            rows = [{"text": text, "vector": moved[voice][0]} for voice in voices for text in NEW_TEXTS]
            batch("age", f"realage-{int(target)}", rows, tags, target_years=target)
            if target == max(args.ages):
                batch("age", f"realage-{int(target)}+instruct", [{**row, "instruct": OLD_INSTRUCT} for row in rows], tags, target_years=target)

    if "clone" in args.parts:
        stored = torch.load(folder / "clips.pt")
        picks = _pick_references(stored, args.refs_per_class, label_contains=args.label_contains)
        wanted = {pick["path"]: pick for pick in picks}
        (folder / "refs").mkdir(exist_ok=True)
        for pick, wav, sr in read_clips(wanted):
            wav = trim(wav, sr)
            voice = f"{pick['class']}-{pick['speaker'][:6]}"
            ref_path = folder / "refs" / f"{voice}.wav"
            sf.write(str(ref_path), wav, sr)
            vector = stored["speaker"][pick["index"]].float()
            codes = wrapper.model.speech_tokenizer.encode([wav], sr=sr).audio_codes[0]
            more = {"identity_ref": voice, "accent": pick["accent"], "class": pick["class"], "accent_label": pick["accent_label"],
                    "ref_wav": f"refs/{voice}.wav", "ref_text": pick["text"], "age_label": pick["age"], "ref_meter": pick["meter"]}
            vectors[voice] = vector
            tags = [(voice, take, more) for take in range(len(NEW_TEXTS))]
            if not any(r["variant"] == "clone-icl" and r["voice"] == voice for r in run.records):
                rows = [{"text": text, "vector": vector, "ref_code": codes, "ref_text": pick["text"]} for text in NEW_TEXTS]
                done.discard("clone-icl")
                batch("clone", "clone-icl", rows, tags, ref_codes=[codes] * len(rows))
                done.discard("clone-vector")
                batch("clone", "clone-vector", [{"text": text, "vector": vector} for text in NEW_TEXTS], tags)
        torch.save(vectors, path)

    if "steer" in args.parts:
        whisper_norm = torch.load(WHISPER_DIRECTION)["directions"].norm(dim=1)
        steer_voices = [voice for voice in voices if voice in ("emma", "jakob", "markus")]
        tags = [(voice, take, {"identity_ref": voice}) for voice in steer_voices for take in range(len(NEW_TEXTS))]
        rows = [{"text": text, "vector": vectors[voice]} for voice in steer_voices for text in NEW_TEXTS]
        batch("accent", "accent-none", rows, tags)
        for accent in args.accents:
            for layer in args.layers:
                unit, raw = _accent_direction(layer, accent, whisper_norm)
                print(f"{accent} L{layer}: raw norm {raw:.2f} (whisper {float(whisper_norm[layer]):.1f})", flush=True)
                for alpha in args.alphas:
                    batch("accent", f"accent-{accent}_L{layer}_a{alpha}", rows, tags, target=accent, layer=layer, alpha=alpha,
                          context=rt.steering(wrapper, {layer: unit.to("cuda")}, alpha=alpha, decay=args.decay))


def evaluate(args) -> None:
    lab.setup()
    import torch

    from backend.benchmarks.capability_probe import OldAge

    run = lab.Run(args.name)
    vectors = torch.load(run.dir / "reference_vectors.pt")
    asr = lab.Asr()
    lab.evaluate_run(run, asr=asr, reference_vectors=vectors)
    take_vectors = torch.load(run.dir / "take_vectors.pt")
    real_age, old_age, meter = RealAge(), OldAge(), AccentMeter(WhisperFeatures(asr))
    scorer_gender = torch.load(lab.RESULTS / "gender-axis-20261115.pt")
    for row in run.records:
        vector = take_vectors[row["id"]].float().cpu()
        gender = row.get("gender") or ("f" if float((vector - scorer_gender["center"]) @ scorer_gender["axis"]) > float(scorer_gender["threshold"]) else "m")
        row["years"] = real_age.years(vector, gender)
        row["p_old"] = old_age.probability(vector)
        if "accent_meter" not in row:
            wav, sr = run.audio(row)
            row["accent_meter"] = meter(wav, sr)
    run.save()
    summary: dict[str, Any] = {}
    for experiment in sorted({r["experiment"] for r in run.records}):
        for variant in sorted({r["variant"] for r in run.records if r["experiment"] == experiment}):
            rows = [r for r in run.records if r["variant"] == variant and r["experiment"] == experiment]
            entry = {"n": len(rows), "runaway": sum(bool(r.get("runaway")) for r in rows), "wer": lab.median([r.get("wer") for r in rows]),
                     "identity": lab.median([r.get("identity") for r in rows]), "rms_db": lab.median([r.get("rms_db_mean") for r in rows]),
                     "f0_iqr": lab.median([r.get("f0_iqr") for r in rows]),
                     "years": lab.median([r["years"] for r in rows]), "p_old": lab.median([r["p_old"] for r in rows]),
                     "years_phonetic": lab.median([r["accent_meter"]["years"] for r in rows]),
                     "p_at": lab.median([r["accent_meter"]["at"] for r in rows]), "p_ch": lab.median([r["accent_meter"]["ch"] for r in rows])}
            if experiment == "age":
                entry["years_by_voice"] = {v: lab.median([r["years"] for r in rows if r["voice"] == v]) for v in sorted({r["voice"] for r in rows})}
                entry["years_phonetic_by_voice"] = {v: lab.median([r["accent_meter"]["years"] for r in rows if r["voice"] == v])
                                                    for v in sorted({r["voice"] for r in rows})}
                entry["identity_by_voice"] = {v: lab.median([r.get("identity") for r in rows if r["voice"] == v]) for v in sorted({r["voice"] for r in rows})}
            if experiment == "clone":
                for cls in sorted({r["class"] for r in rows}):
                    part = [r for r in rows if r["class"] == cls]
                    entry[f"{cls}"] = {"n": len(part), "p_at": lab.median([r["accent_meter"]["at"] for r in part]),
                                       "p_ch": lab.median([r["accent_meter"]["ch"] for r in part]), "wer": lab.median([r.get("wer") for r in part]),
                                       "identity": lab.median([r.get("identity") for r in part])}
            summary[f"{experiment}/{variant}"] = entry
            print(f"{experiment}/{variant}", json.dumps(entry), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Session 24 - real-speaker age axis, accented clones, accent steering")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["vectors", "decode", "acts", "render", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2411)
    parser.add_argument("--per-speaker", type=int, default=3)
    parser.add_argument("--plain-de", type=int, default=350)
    parser.add_argument("--accent-layer", type=int, default=6)
    parser.add_argument("--acts-per-class", type=int, default=110)
    parser.add_argument("--parts", nargs="*", default=["age", "clone", "steer"])
    parser.add_argument("--voices", nargs="*", default=["emma", "jakob", "old", "markus"])
    parser.add_argument("--ages", nargs="*", type=float, default=[25, 45, 65, 80])
    parser.add_argument("--refs-per-class", type=int, default=2)
    parser.add_argument("--label-contains", nargs="*", help="clone: every speaker whose accent label contains one of these words")
    parser.add_argument("--accents", nargs="*", default=["at", "ch"])
    parser.add_argument("--layers", nargs="*", type=int, default=[12, 20])
    parser.add_argument("--alphas", nargs="*", type=float, default=[0.3, 0.6])
    parser.add_argument("--decay", type=float, default=0.99)
    args = parser.parse_args()
    {"vectors": vectors, "decode": decode, "acts": acts, "render": render, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
