"""Shared research harness (session 23, branch ``research/unified-hybrid-expressive``).

One place for what the hypothesis probes kept re-implementing (harvest A4):

* checkpoint loading and **weight recipes** (linear combinations of the sibling
  checkpoints applied in memory; the files on disk are never written),
* **controlled generation**: a single row format for design / vector / ICL rows,
  with hooks into Talker sampling for classifier-free guidance, exact prefix
  continuation (previews) and per-frame timing (streaming),
* in-process Whisper ASR, speaker/prosody metrics with a *fixed* population
  centre, and a one-writer recorder that feeds the existing listening pages.

Research only: nothing here is imported by the server. Run with the ROCm venv::

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.unified_probe --help
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
MODELS = REPO / "data" / "models"
CHECKPOINTS = {
    "base": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    "cv": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
    "vd": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
    "base06": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
    "cv06": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
}
KEEP_KEYS = ("talker.model.codec_embedding.weight",)  # CustomVoice speaker rows
FRAME_HZ = 12.5
SERVER = "http://127.0.0.1:17493"


def setup() -> None:
    os.environ.setdefault("HF_HUB_CACHE", str(MODELS))
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from backend.utils.windows_scheduling import configure_windows_scheduling

    configure_windows_scheduling()


def snapshot(kind_or_repo: str) -> Path:
    repo = CHECKPOINTS.get(kind_or_repo, kind_or_repo)
    return next((MODELS / f"models--{repo.replace('/', '--')}" / "snapshots").iterdir())


def runtime_identity() -> dict[str, Any]:
    import platform
    from importlib.metadata import version

    import torch

    return {
        "os": platform.platform(), "python": platform.python_version(), "torch": torch.__version__,
        "hip": getattr(torch.version, "hip", None), "transformers": version("transformers"),
        "qwen_tts": version("qwen-tts"), "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "dtype": "bfloat16", "attention": "sdpa", "code_predictor": "upstream (eager)", "process": "standalone harness",
        "windows_scheduling": "1 ms timer + no EcoQoS",
    }


# ── loading and weight recipes ──────────────────────────────────────────────


def load(kind: str = "cv", recipe: dict[str, float] | None = None, hybrid_t: float | None = None):
    """Load a checkpoint; optionally turn it into a merged variant in memory.

    ``hybrid_t`` uses the production merge (``qwen_hybrid_backend.merge_toward``),
    so ``load("cv", hybrid_t=0.3)`` is the served Hybrid engine's model.
    ``recipe`` is the general form: ``w += Σ a_k · (w_k - w_ref)``.
    """
    import torch
    from qwen_tts import Qwen3TTSModel

    wrapper = Qwen3TTSModel.from_pretrained(CHECKPOINTS.get(kind, kind), device_map="cuda", torch_dtype=torch.bfloat16,
                                            attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    if hybrid_t is not None:
        from backend.backends.qwen_hybrid_backend import merge_toward

        changed = merge_toward(wrapper.model, sorted(snapshot("vd").glob("*.safetensors")), hybrid_t)
        print(f"hybrid: merged {changed} tensors toward VoiceDesign at t={hybrid_t}", flush=True)
    if recipe:
        changed = apply_recipe(wrapper, recipe, reference=kind)
        print(f"recipe {recipe} on {kind}: {changed} tensors", flush=True)
    return wrapper


def apply_recipe(wrapper, recipe: dict[str, float], reference: str = "cv", keep: tuple[str, ...] = KEEP_KEYS,
                 select=None) -> int:
    """In place: ``w += Σ a_k (w_k - w_ref)`` for tensors present in every checkpoint.

    ``select(key) -> float`` may scale the step per tensor (layer-wise recipes).
    """
    import torch
    from safetensors import safe_open

    params = dict(wrapper.model.named_parameters())
    files = {name: next(snapshot(name).glob("model*.safetensors")) for name in {reference, *recipe}}
    changed = 0
    with contextlib.ExitStack() as stack, torch.no_grad():
        handles = {name: stack.enter_context(safe_open(str(path), framework="pt")) for name, path in files.items()}
        keysets = {name: set(handle.keys()) for name, handle in handles.items()}
        for key in handles[reference].keys():  # noqa: SIM118 - safe_open is not a dict
            if key.endswith(keep) or key not in params or not all(key in keysets[name] for name in recipe):
                continue
            target = params[key]
            ref = handles[reference].get_tensor(key).to(target.device, torch.float32)
            if tuple(ref.shape) != tuple(target.shape):
                continue
            scale = 1.0 if select is None else float(select(key))
            if scale == 0.0:
                continue
            delta = torch.zeros_like(ref)
            for name, weight in recipe.items():
                other = handles[name].get_tensor(key)
                if tuple(other.shape) != tuple(ref.shape):
                    delta = None
                    break
                delta += weight * (other.to(target.device, torch.float32) - ref)
            if delta is None:
                continue
            target.copy_((target.float() + scale * delta).to(target.dtype))
            changed += 1
    return changed


def free(*objects) -> None:
    import gc

    import torch

    del objects
    gc.collect()
    torch.cuda.empty_cache()


def vram_mb() -> dict[str, float]:
    import torch

    return {"allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
            "peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1)}


# ── controlled generation ───────────────────────────────────────────────────


class Control:
    """Hooks into Talker sampling.

    * ``guidance``: the batch is ``[cond rows…, uncond rows…]``; codebook-0 logits
      are mixed ``uncond + s·(cond - uncond)``, one token is sampled per pair and
      forced on both rows; residual codes of the cond row are copied to its twin.
    * ``prefix``: per-row code tensors ``(n_i, 16)`` that are replayed exactly
      (the CodePredictor is skipped while every row is still inside its prefix).
      ``prefix_books`` < 16 replays only the first codebooks of the prefix and lets
      the CodePredictor sample the remaining residual codebooks for the row's own
      speaker (1 = codebook 0 only): the content of the prefix in another voice.
      It may also be a list with one tensor ``(n_i,)`` per row giving the number of
      replayed codebooks per frame - e.g. 16 for the frames of an earlier take and
      2 for an event inserted after them (an event in the middle of a sentence).
    * ``tap``: records a timestamp per finished frame (for streaming latency).
    * ``on_frame(step, codes)``: called with every finished frame ``(B, 16)`` while
      generation is still running (incremental decoding / streaming).
    """

    def __init__(self, guidance: float | None = None, prefix: list | None = None, tap: bool = False,
                 temperature: float = 0.9, top_k: int = 50, on_frame=None, prefix_books: int = 16):
        self.guidance, self.prefix, self.tap = guidance, prefix, tap
        self.prefix_books = prefix_books
        self.temperature, self.top_k, self.on_frame = temperature, top_k, on_frame
        self.reset()

    def reset(self) -> None:
        self.logit_step = 0
        self.residual_step = 0
        self.frame_times: list[float] = []
        self.predictor_calls = 0
        self.code0 = None

    def logits(self, scores):
        import torch

        step = self.logit_step
        self.logit_step += 1
        if self.guidance is not None:
            half = scores.shape[0] // 2
            cond = scores[:half].float().log_softmax(-1)
            uncond = scores[half:].float().log_softmax(-1)
            mixed = uncond + self.guidance * (cond - uncond)
            mixed = torch.where(torch.isfinite(cond), torch.nan_to_num(mixed, nan=float("-inf")), cond)
            mixed = mixed / self.temperature
            kth = torch.topk(mixed, min(self.top_k, mixed.shape[-1]), dim=-1).values[:, -1:]
            mixed = mixed.masked_fill(mixed < kth, float("-inf"))
            token = torch.multinomial(torch.softmax(mixed, dim=-1), 1)
            forced = torch.full_like(scores[:half], float("-inf")).scatter_(1, token, 0.0)
            scores = torch.cat([forced, forced], dim=0)
        if self.prefix is not None:
            for row, codes in enumerate(self.prefix):
                if codes is not None and step < codes.shape[0]:
                    scores[row] = float("-inf")
                    scores[row, int(codes[step, 0])] = 0.0
        return scores

    def forced_residuals(self, step: int, batch: int, device):
        import torch

        if self.prefix is None or len(self.prefix) != batch:
            return None
        if not all(codes is not None and step < codes.shape[0] for codes in self.prefix):
            return None
        if any(self.books(row, step) < 16 for row in range(batch)):
            return None
        return torch.stack([codes[step, 1:] for codes in self.prefix]).to(device)

    def residuals(self, step: int, sequences):
        if self.guidance is not None:
            half = sequences.shape[0] // 2
            sequences[half:] = sequences[:half]
        if self.prefix is not None:
            for row, codes in enumerate(self.prefix):
                if codes is not None and step < codes.shape[0]:
                    keep = self.books(row, step) - 1  # residual codebooks taken from the prefix; the rest stays as sampled
                    if keep > 0:
                        sequences[row, :keep] = codes[step, 1 : 1 + keep].to(sequences.device)
        return sequences

    def books(self, row: int, step: int) -> int:
        """How many codebooks of the prefix are replayed for this row at this frame."""
        if isinstance(self.prefix_books, int):
            return self.prefix_books
        return int(self.prefix_books[row][step])

    def partial(self, step: int) -> bool:
        """True when a row inside its prefix replays some, but not all, residual codebooks at this frame."""
        if self.prefix is None:
            return False
        return any(codes is not None and step < codes.shape[0] and 1 < self.books(row, step) < 16
                   for row, codes in enumerate(self.prefix))

    def residual_logits(self, step: int, position: int, scores):
        """Inside the CodePredictor: force residual codebook ``position + 1`` of rows still inside their prefix."""
        if self.prefix is None:
            return scores
        for row, codes in enumerate(self.prefix):
            if codes is not None and step < codes.shape[0] and row < scores.shape[0] and position < self.books(row, step) - 1:
                scores[row] = float("-inf")
                scores[row, int(codes[step, position + 1])] = 0.0
        return scores


@contextlib.contextmanager
def controlled(wrapper, control: Control | None):
    """Install ``control`` on a wrapper for the duration of one ``generate``."""
    if control is None:
        yield
        return
    import torch
    from transformers import LogitsProcessor, LogitsProcessorList

    talker = wrapper.model.talker
    predictor = talker.code_predictor
    original_talker_generate, original_predictor_generate = talker.generate, predictor.generate

    class Processor(LogitsProcessor):
        def __call__(self, input_ids, scores):
            return control.logits(scores)

    def talker_generate(*args, **kwargs):
        control.reset()
        return original_talker_generate(*args, logits_processor=LogitsProcessorList([Processor()]), **kwargs)

    def predictor_generate(*args, **kwargs):
        step = control.residual_step
        control.residual_step += 1
        embeds = kwargs["inputs_embeds"]
        forced = control.forced_residuals(step, embeds.shape[0], embeds.device)
        if forced is not None:
            result = SimpleNamespace(sequences=forced)
        else:
            control.predictor_calls += 1
            if control.partial(step):
                # partial replay: the forced residual codebooks must be forced *while* the predictor runs,
                # because every later codebook is sampled given the earlier ones
                class Residual(LogitsProcessor):  # the signature must be exactly (input_ids, scores)
                    def __init__(self, frame: int):
                        self.frame, self.position = frame, 0

                    def __call__(self, input_ids, scores):
                        scores = control.residual_logits(self.frame, self.position, scores)
                        self.position += 1
                        return scores

                kwargs = {**kwargs, "logits_processor": LogitsProcessorList([Residual(step)])}
            result = original_predictor_generate(*args, **kwargs)
            result.sequences = control.residuals(step, result.sequences)
        if control.tap:
            torch.cuda.synchronize()
            control.frame_times.append(time.perf_counter())
        if control.on_frame is not None:  # the finished frame: codebook 0 (Talker input) + 15 residual codes
            control.on_frame(step, torch.cat((control.code0, result.sequences), dim=-1))
        return result

    def remember_code0(_module, _args, kwargs):
        control.code0 = kwargs.get("input_ids")

    handle = talker.register_forward_pre_hook(remember_code0, with_kwargs=True)
    talker.generate, predictor.generate = talker_generate, predictor_generate
    try:
        yield
    finally:
        handle.remove()
        talker.generate, predictor.generate = original_talker_generate, original_predictor_generate


def generate(wrapper, rows: list[dict], *, seed: int | None = None, cap: int | None = None,
             control: Control | None = None, non_streaming: bool = True, **gen) -> dict[str, Any]:
    """Generate codes for ``rows``.

    Row keys: ``text``, ``language`` (default german), ``instruct``, ``vector``
    (speaker vector), ``ref_code`` + ``ref_text`` (ICL; also needs ``vector``),
    ``speaker`` (CustomVoice preset name; only when no row has a vector).
    Returns ``{"codes": [...], "wall_s", "frames", "ms_per_frame", "steps"}``.
    """
    import torch

    from backend.backends.pytorch_backend import qwen_frame_budget

    inner = wrapper.model
    texts = [row["text"] for row in rows]
    languages = [row.get("language", "german") for row in rows]
    input_ids = wrapper._tokenize_texts([wrapper._build_assistant_text(text) for text in texts])
    instruct_ids = [wrapper._tokenize_texts([wrapper._build_instruct_text(row["instruct"])])[0] if row.get("instruct") else None
                    for row in rows]
    prompt = ref_ids = speakers = None
    if any(row.get("vector") is not None for row in rows):
        dim = inner.talker.get_input_embeddings().weight.shape[-1]
        prompt = {
            "ref_code": [row.get("ref_code") for row in rows],
            "ref_spk_embedding": [row["vector"].flatten() if row.get("vector") is not None else torch.zeros(dim) for row in rows],
            "x_vector_only_mode": [row.get("vector") is not None and row.get("ref_code") is None for row in rows],
            "icl_mode": [row.get("ref_code") is not None for row in rows],
        }
        if any(prompt["icl_mode"]):
            ref_ids = [wrapper._tokenize_texts([wrapper._build_ref_text(row["ref_text"])])[0] if row.get("ref_code") is not None
                       else None for row in rows]
    elif any(row.get("speaker") for row in rows):
        speakers = [row.get("speaker") for row in rows]
    if cap is None:
        cap = qwen_frame_budget(texts)
    kwargs = wrapper._merge_generate_kwargs(max_new_tokens=cap, **gen)
    if seed is not None:
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
    with controlled(wrapper, control), torch.inference_mode():
        torch.cuda.synchronize()
        started = time.perf_counter()
        codes, _ = inner.generate(input_ids=input_ids, instruct_ids=instruct_ids, ref_ids=ref_ids, voice_clone_prompt=prompt,
                                  languages=languages, speakers=speakers, non_streaming_mode=non_streaming, **kwargs)
        torch.cuda.synchronize()
        wall = time.perf_counter() - started
    steps = max(int(c.shape[0]) for c in codes)
    return {"codes": codes, "wall_s": wall, "started": started, "frames": [int(c.shape[0]) for c in codes], "steps": steps,
            "ms_per_step": 1000 * wall / max(steps, 1), "ms_per_frame": 1000 * wall / max(sum(int(c.shape[0]) for c in codes), 1)}


def decode(wrapper, codes: list, ref_codes: list | None = None):
    """Codec decode; ICL rows are decoded with their reference prefix and cut."""
    import torch

    tokenizer = wrapper.model.speech_tokenizer
    refs = ref_codes or [None] * len(codes)
    joined = [torch.cat([ref.to(code.device), code], dim=0) if ref is not None else code for code, ref in zip(codes, refs, strict=True)]
    wavs, sr = tokenizer.decode([{"audio_codes": c} for c in joined])
    out = []
    for wav, code, ref, full in zip(wavs, codes, refs, joined, strict=True):
        if ref is not None:
            wav = wav[int(ref.shape[0] / max(int(full.shape[0]), 1) * wav.shape[0]):]
        out.append(wav)
        del code
    return out, sr


def encode_reference(wrapper, audio_path: str | Path):
    """Codec codes ``(T, 16)`` of a reference clip (any checkpoint's tokenizer)."""
    import librosa

    wav, sr = librosa.load(str(audio_path), sr=None, mono=True)
    return wrapper.model.speech_tokenizer.encode([wav], sr=sr).audio_codes[0]


# ── references, metrics, ASR ────────────────────────────────────────────────

VOICES = {"emma": "55837816", "jakob": "658fcad1", "old": "80d8ff5a", "markus": "8af529c3"}


def references(keys: list[str] | None = None) -> dict[str, Any]:
    """Saved test voices (HANDSOFF "Test profiles") by short name."""
    from backend.benchmarks.expressive_clone_probe import resolve_references

    keys = keys or list(VOICES)
    refs = resolve_references(SERVER, [VOICES[key] for key in keys])
    return dict(zip(keys, refs, strict=True))


class Scorer:
    """Speaker metrics against a fixed population centre.

    Centre = mean of the 243-take probe space (``hypD-20261115/space.pt``), so
    centred similarities are comparable across runs (earlier probes centred on
    each run's own mean). Gender axis: ``gender-axis-20261115.pt``.
    """

    def __init__(self, device: str = "cuda"):
        import torch

        from backend.backends.qwen_speaker import QwenSpeakerEncoder

        self.encoder = QwenSpeakerEncoder(snapshot("base"), device=device)
        self.space = torch.load(RESULTS / "hypD-20261115" / "space.pt")
        self.centre = self.space["mean"].float()
        self.gender = torch.load(RESULTS / "gender-axis-20261115.pt")

    def embed(self, audio):
        return self.encoder.embed(audio)

    def gender_score(self, vector) -> float:
        return round(float((vector - self.gender["center"]) @ self.gender["axis"]) - float(self.gender["threshold"]), 2)

    def similarity(self, a, b) -> float:
        import torch

        return round(float(torch.nn.functional.cosine_similarity(a.float() - self.centre, b.float() - self.centre, dim=0)), 3)

    def sample(self, generator, scale: float = 1.0):
        """A new speaker vector from the 24-component Gaussian."""
        import torch

        z = torch.randn(self.space["basis"].shape[0], generator=generator) * self.space["std"] * scale
        vector = self.centre + z @ self.space["basis"]
        return vector * (float(self.centre.norm()) / float(vector.norm()))


def prosody(wav, sr: int) -> dict[str, Any]:
    """F0, level and voicing/noisiness (whisper = low voicing, high flatness)."""
    import librosa
    import numpy as np

    y = np.asarray(wav, dtype=np.float32)
    if y.size < 2048:
        return {}
    f0, voiced_flag, _ = librosa.pyin(y, fmin=60, fmax=600, sr=sr, frame_length=2048)
    rms = librosa.feature.rms(y=y)[0]
    active = rms > max(1e-4, 0.1 * float(np.median(rms)))
    n = min(len(active), len(voiced_flag))
    speech = active[:n]
    voiced = voiced_flag[:n] & speech
    f0v = f0[:n][voiced]
    flatness = librosa.feature.spectral_flatness(y=y)[0][:n]
    centroid = librosa.feature.spectral_centroid(y=y, sr=sr)[0][:n]
    level = 20 * np.log10(rms + 1e-9)
    return {
        "f0_median": round(float(np.median(f0v)), 1) if f0v.size else None,
        "f0_iqr": round(float(np.subtract(*np.percentile(f0v, [75, 25]))), 1) if f0v.size else None,
        "f0_p95": round(float(np.percentile(f0v, 95)), 1) if f0v.size else None,
        "rms_db_mean": round(float(20 * np.log10(np.mean(rms) + 1e-9)), 1),
        "rms_db_p95": round(float(np.percentile(level, 95)), 1),
        "rms_db_std": round(float(np.std(level[: n][speech])) if speech.any() else 0.0, 1),
        "voiced_ratio": round(float(voiced.sum() / max(int(speech.sum()), 1)), 3),
        "flatness": round(float(np.median(flatness[speech])) if speech.any() else 0.0, 4),
        "centroid_hz": round(float(np.median(centroid[speech])) if speech.any() else 0.0, 0),
    }


class Asr:
    """In-process Whisper (local cache), so probes need no server round trip."""

    def __init__(self, size: str = "small", device: str = "cuda"):
        import torch
        from transformers import WhisperForConditionalGeneration, WhisperProcessor

        path = snapshot(f"openai/whisper-{size}")
        self.processor = WhisperProcessor.from_pretrained(path)
        self.model = WhisperForConditionalGeneration.from_pretrained(path, torch_dtype=torch.float16).to(device).eval()
        self.device = device

    def transcribe(self, wav, sr: int, language: str = "de") -> str:
        import librosa
        import numpy as np
        import torch

        y = np.asarray(wav, dtype=np.float32)
        if sr != 16000:
            y = librosa.resample(y, orig_sr=sr, target_sr=16000)
        pieces = []
        for start in range(0, max(len(y), 1), 28 * 16000):
            chunk = y[start : start + 28 * 16000]
            if chunk.size < 1600:
                continue
            features = self.processor(chunk, sampling_rate=16000, return_tensors="pt").input_features
            with torch.inference_mode():
                ids = self.model.generate(features.to(self.device, torch.float16), language=language, task="transcribe",
                                          max_new_tokens=220)
            pieces.append(self.processor.batch_decode(ids, skip_special_tokens=True)[0].strip())
        return " ".join(pieces)


def wer(reference: str, hypothesis: str) -> float:
    from backend.benchmarks.voice_design_http import word_error_rate

    return round(word_error_rate(reference, hypothesis), 3)


# ── recording ───────────────────────────────────────────────────────────────


class Run:
    """One writer per run directory: ``records.json`` + ``wav/`` + ``meta.json``."""

    def __init__(self, name: str, fresh: bool = False, **meta):
        import soundfile as sf

        self.sf = sf
        self.dir = RESULTS / name
        (self.dir / "wav").mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "records.json"
        self.records = [] if fresh or not self.path.exists() else json.loads(self.path.read_text(encoding="utf-8"))
        meta_path = self.dir / "meta.json"
        previous = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        meta_path.write_text(json.dumps({**previous, **meta, "runtime": runtime_identity()}, indent=1, ensure_ascii=False),
                             encoding="utf-8")

    def drop(self, experiment: str) -> None:
        self.records = [r for r in self.records if r["experiment"] != experiment]

    def add(self, experiment: str, variant: str, voice: str, wav, sr: int, *, text: str, instruct: str | None = None,
            take: int = 0, **extra) -> dict:
        rid = f"{experiment}-{variant}-{voice}-{take}".replace(" ", "_").replace("/", "_")
        self.sf.write(str(self.dir / "wav" / f"{rid}.wav"), wav, sr)
        row = {"id": rid, "experiment": experiment, "variant": variant, "voice": voice, "instruct": instruct, "text": text,
               "take": take, "wav": f"wav/{rid}.wav", "duration_s": round(len(wav) / sr, 2), **extra}
        self.records = [r for r in self.records if r["id"] != rid] + [row]
        return row

    def save(self) -> None:
        self.path.write_text(json.dumps(self.records, indent=1, ensure_ascii=False), encoding="utf-8")

    def audio(self, row: dict):
        return self.sf.read(str(self.dir / row["wav"]), dtype="float32")

    def page(self, title: str) -> None:
        """Plain listening page grouped by experiment · variant · voice."""
        import html

        from backend.benchmarks.listen_page import DOWNLOAD_CSS, audio_cell, begin_page, download_name, write_page

        begin_page(self.dir)
        groups: dict[str, list[dict]] = {}
        for row in self.records:
            groups.setdefault(f"{row['experiment']} · {row['variant']} · {row['voice']}", []).append(row)
        parts = ["<!doctype html><meta charset=utf-8><title>" + html.escape(title) + "</title><style>body{font:14px system-ui;"
                 "margin:24px}td{padding:4px 8px;vertical-align:top;border-bottom:1px solid #ddd}audio{width:230px}"
                 + DOWNLOAD_CSS + "</style>", f"<h1>{html.escape(title)}</h1><table>"]
        for key, rows in groups.items():
            cells = "".join(
                f"<td>{audio_cell(r['wav'], download_name(r['voice'], r['experiment'] + ' ' + r['variant'], r.get('instruct'), 'take ' + str(r['take'] + 1)))}"
                f"<br><small>id {r.get('identity', '')} · gender {r.get('gender_score', '')} · F0 {r.get('f0_median', '')} · "
                f"WER {r.get('wer', '')} · {r.get('duration_s', '')} s</small></td>" for r in rows)
            parts.append(f"<tr><td><b>{html.escape(key)}</b><br><small>{html.escape(rows[0].get('instruct') or 'neutral')}</small>"
                         f"<br><small>{html.escape(rows[0]['text'][:90])}</small></td>{cells}</tr>")
        parts.append("</table>")
        write_page(self.dir, parts)


def evaluate_run(run: Run, scorer: Scorer | None = None, asr: Asr | None = None, reference_vectors: dict | None = None,
                 language: str = "de") -> None:
    """Add WER, prosody, gender score and identity (vs ``reference_vectors[voice]``) to every unevaluated record."""
    import torch

    scorer = scorer or Scorer()
    asr = asr or Asr()
    vectors_path = run.dir / "take_vectors.pt"
    vectors = torch.load(vectors_path) if vectors_path.exists() else {}
    for row in run.records:
        if "wer" in row and row["id"] in vectors:
            continue
        wav, sr = run.audio(row)
        vector = scorer.embed((wav, sr))
        vectors[row["id"]] = vector
        row["gender_score"] = scorer.gender_score(vector)
        expected_s = len(row["text"]) / 4.0 + 10.0  # the frame cap's own bound (4 chars/s + 10 s)
        if row["duration_s"] >= expected_s - 0.5:
            # ran into the frame cap: a runaway, not speech worth scoring (and minutes of pyin/ASR)
            row.update({"runaway": True, "asr": "", "wer": 1.0})
        else:
            row.update(prosody(wav, sr))
            row["asr"] = asr.transcribe(wav, sr, row.get("asr_language", language))
            row["wer"] = wer(row["text"], row["asr"])
        row["chars_per_s"] = round(len(row["text"]) / max(row["duration_s"], 0.1), 2)
        reference = (reference_vectors or {}).get(row.get("identity_ref") or row["voice"])
        if reference is not None:
            row["identity"] = scorer.similarity(vector, reference)
            sims = {key: scorer.similarity(vector, ref) for key, ref in reference_vectors.items()}
            row["rank1"] = max(sims, key=sims.get) == (row.get("identity_ref") or row["voice"])
    torch.save(vectors, vectors_path)
    run.save()


def median(values) -> float | None:
    import statistics

    values = [v for v in values if v is not None]
    return round(statistics.median(values), 3) if values else None
