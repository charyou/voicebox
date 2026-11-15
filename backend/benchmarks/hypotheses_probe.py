"""Session-21 hypothesis batch: H3 (temperature), H8 (VoiceDesign + speaker
vector), H6 (vector norm / native blend for directed clones), H10B (CV↔VD
weight interpolation). Research only; production paths are untouched.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.hypotheses_probe vd --name hypD-20261115
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.hypotheses_probe cv --name hypD-20261115
    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.hypotheses_probe evaluate --name hypD-20261115
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "backend" / "tests" / "results" / "expressive"
TEXT = (
    "Am Rand der alten Stadt steht ein kleines Observatorium. Jede Nacht notiert dort jemand geduldig, welche "
    "Sterne heller werden und welche langsam verschwinden."
)
SHORT_MAN = "A German man in his forties."
AGE68 = (
    "A man in his late sixties, about 68 years old, native German speaker. Aged voice: thinner and slightly rough, "
    "gravelly timbre, less breath support, slower tempo, a slight tremor, lower energy."
)
OLDER = "The same voice, but much older: about 80 years old, thinner, slower, slightly trembling, native German speaker."
SAME = "The same voice, native German speaker, calm narration."
DESIGN_NEW = "A cheerful young woman in her twenties, bright and fast, native German speaker."
WHISPER = "Whisper softly and secretively, very quiet and breathy."
JOY = "Speak with growing excitement and joy, energetic, bright and fast."


def _setup():
    os.environ.setdefault("HF_HUB_CACHE", str(REPO / "data" / "models"))
    sys.path.insert(0, str(REPO))
    from backend.utils.windows_scheduling import configure_windows_scheduling

    configure_windows_scheduling()


def _encoder(device="cuda"):
    from backend.backends.qwen_speaker import QwenSpeakerEncoder

    checkpoint = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-Base" / "snapshots").iterdir())
    return QwenSpeakerEncoder(checkpoint, device=device)


def _refs(prefixes):
    from backend.benchmarks.expressive_clone_probe import resolve_references

    return {r.key: r for r in resolve_references("http://127.0.0.1:17493", prefixes)}


class Recorder:
    def __init__(self, name: str):
        import soundfile as sf

        self.sf = sf
        self.dir = RESULTS / name
        (self.dir / "wav").mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "records.json"
        self.records = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []

    def add(self, experiment, variant, voice, instruct, wavs, sr, wall, **extra):
        for index, wav in enumerate(wavs):
            rid = f"{experiment}-{variant}-{voice}-{index}".replace(" ", "_")
            self.sf.write(str(self.dir / "wav" / f"{rid}.wav"), wav, sr)
            self.records.append({"id": rid, "experiment": experiment, "variant": variant, "voice": voice,
                                 "instruct": instruct, "text": TEXT, "take": index, "wav": f"wav/{rid}.wav",
                                 "duration_s": round(len(wav) / sr, 2), "batch_wall_s": round(wall, 1), **extra})
        self.path.write_text(json.dumps(self.records, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{experiment}/{variant}/{voice}: {wall:.1f}s", flush=True)


def _timed(fn):
    import torch

    torch.cuda.synchronize()
    started = time.perf_counter()
    result = fn()
    torch.cuda.synchronize()
    return result, time.perf_counter() - started


def run_vd(args):
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import generate_with_speaker_embeddings

    rec = Recorder(args.name)
    vd = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    vd.generate_voice_design(text="Kurzer Aufwärmsatz.", instruct="A calm man.", language="german", max_new_tokens=64)
    # H3: temperature sweep (talker temperature, subtalker = CodePredictor temperature).
    for brief_key, brief in (("short_man", SHORT_MAN), ("age68", AGE68)):
        for talker_t, sub_t in ((0.9, 0.9), (0.7, 0.9), (0.5, 0.9), (0.7, 0.6)):
            torch.manual_seed(args.seed)
            torch.cuda.manual_seed_all(args.seed)
            (wavs, sr), wall = _timed(lambda: vd.generate_voice_design(
                text=[TEXT] * 4, instruct=[brief] * 4, language=["german"] * 4,
                temperature=talker_t, subtalker_temperature=sub_t, max_new_tokens=cap))
            rec.add("H3", f"t{talker_t}_s{sub_t}", brief_key, brief, wavs, sr, wall, described="m",
                    temperature=talker_t, subtalker_temperature=sub_t)
    # H8: VoiceDesign conditioned on a cloned speaker vector.
    encoder = _encoder()
    refs = _refs(["658fcad1", "55837816"])
    for key, ref in refs.items():
        vector = encoder.embed(ref.audio)
        for variant, instruct in (("same", SAME), ("older", OLDER), ("new_design", DESIGN_NEW), ("no_instruct", None)):
            torch.manual_seed(args.seed)
            torch.cuda.manual_seed_all(args.seed)
            (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
                vd, [TEXT] * 2, [vector] * 2, ["german"] * 2, [instruct] * 2, max_new_tokens=cap))
            rec.add("H8", variant, key, instruct, wavs, sr, wall, described="f" if key == "55837816" else "m")
        # control: VoiceDesign without vector, same "older" brief written as a full description
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        (wavs, sr), wall = _timed(lambda: vd.generate_voice_design(
            text=[TEXT] * 2, instruct=[OLDER] * 2, language=["german"] * 2, max_new_tokens=cap))
        rec.add("H8", "older_without_vector", key, OLDER, wavs, sr, wall, described="f" if key == "55837816" else "m")


def run_cv(args):
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import blend_speaker_embeddings, generate_with_speaker_embeddings, native_speaker_embedding

    rec = Recorder(args.name)
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    encoder = _encoder()
    refs = _refs(["25cf7c25", "55837816", "658fcad1"])
    vectors = {key: encoder.embed(ref.audio) for key, ref in refs.items()}
    natives = {name: native_speaker_embedding(cv, name) for name in ("ryan", "serena")}
    torch.save({"refs": vectors, "natives": natives}, rec.dir / "vectors.pt")

    def render(experiment, variant, voice, vectors_, instructs, **extra):
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
            cv, [TEXT] * len(vectors_), vectors_, ["german"] * len(vectors_), instructs, max_new_tokens=cap))
        rec.add(experiment, variant, voice, " | ".join(i or "neutral" for i in instructs), wavs, sr, wall, **extra)

    # H6: norm scaling and native admixture; neutral / whisper / joy for each variant.
    for key, native in (("25cf7c25", "ryan"), ("55837816", "serena")):
        base = vectors[key]
        variants = {
            "orig": base,
            "norm14": base * (14.0 / float(base.norm())),
            "norm19": base * (19.0 / float(base.norm())),
            "blend15": blend_speaker_embeddings([base, natives[native]], [0.85, 0.15]),
            "blend30": blend_speaker_embeddings([base, natives[native]], [0.70, 0.30]),
        }
        for variant, vector in variants.items():
            render("H6", variant, key, [vector] * 3, [None, WHISPER, JOY], norm=round(float(vector.norm()), 2))


def run_merge(args):
    """H10B: interpolate CustomVoice weights toward VoiceDesign in place."""
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel
    from safetensors import safe_open

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import generate_with_speaker_embeddings

    rec = Recorder(args.name)
    rec.records = [r for r in rec.records if r["experiment"] != "H10B"]  # drop the invalid unmerged run
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    encoder = _encoder()
    vectors = {"658fcad1": encoder.embed(_refs(["658fcad1"])["658fcad1"].audio)}

    def render(experiment, variant, voice, vectors_, instructs, **extra):
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
            cv, [TEXT] * len(vectors_), vectors_, ["german"] * len(vectors_), instructs, max_new_tokens=cap))
        rec.add(experiment, variant, voice, " | ".join(i or "neutral" for i in instructs), wavs, sr, wall, **extra)

    # H10B: interpolate CustomVoice weights halfway toward VoiceDesign, in place.
    vd_file = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign" / "snapshots").iterdir()) / "model.safetensors"
    params = dict(cv.model.named_parameters())
    changed = 0
    with safe_open(str(vd_file), "pt") as handle, torch.no_grad():
        for key in handle.keys():  # noqa: SIM118 - safe_open is not a dict
            if key in params and tuple(params[key].shape) == tuple(handle.get_slice(key).get_shape()) and not key.endswith("codec_embedding.weight"):
                target = handle.get_tensor(key).to(params[key].device, params[key].dtype)
                params[key].lerp_(target, args.merge_t)
                changed += 1
    print(f"merged {changed} tensors at t={args.merge_t} (CustomVoice codec/speaker table kept)", flush=True)
    jakob = vectors["658fcad1"]
    render("H10B", "vector_neutral", "658fcad1", [jakob] * 2, [None, None], merge_t=args.merge_t)
    render("H10B", "vector_joy", "658fcad1", [jakob] * 2, [JOY, JOY], merge_t=args.merge_t)
    render("H10B", "vector_older", "658fcad1", [jakob] * 2, [OLDER, OLDER], merge_t=args.merge_t)
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)
    (wavs, sr), wall = _timed(lambda: cv.model.generate(
        input_ids=cv._tokenize_texts([cv._build_assistant_text(TEXT)] * 2),
        instruct_ids=[cv._tokenize_texts([cv._build_instruct_text(DESIGN_NEW)])[0]] * 2,
        languages=["german"] * 2, non_streaming_mode=True, **cv._merge_generate_kwargs(max_new_tokens=cap)))
    wavs, sr = cv.model.speech_tokenizer.decode([{"audio_codes": c} for c in wavs])
    rec.add("H10B", "design_without_vector", "none", DESIGN_NEW, wavs, sr, wall, merge_t=args.merge_t, described="f")


def run_h1(args):
    """H1: are all 15 residual codebooks needed? (a) decode-only truncation of
    full codes, (b) CodePredictor generating only k-1 residuals with the
    missing embeddings zeroed in the Talker input (real speedup)."""
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import native_speaker_embedding

    rec = Recorder(args.name if not getattr(args, "timing_only", False) else args.name + "-timing")
    rec.records = [r for r in rec.records if r["experiment"] not in ("H1a", "H1b")]  # rerun replaces partial H1 rows
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    encoder = _encoder()
    jakob = encoder.embed(_refs(["658fcad1"])["658fcad1"].audio)
    voices = {"ryan": native_speaker_embedding(cv, "ryan"), "658fcad1": jakob}
    inner = cv.model
    predictor = inner.talker.code_predictor
    groups = inner.talker.config.num_code_groups
    original_generate = predictor.generate
    original_embeddings = list(predictor.get_input_embeddings())

    class ZeroEmbedding(torch.nn.Module):
        def __init__(self, dim):
            super().__init__()
            self.dim = dim

        def forward(self, ids):
            return torch.zeros(*ids.shape, self.dim, device=ids.device, dtype=torch.bfloat16)

    def generate_codes(vector, k):
        if k < groups:
            def limited(*a, max_new_tokens=None, **kw):
                out = original_generate(*a, max_new_tokens=k - 1, **kw)
                seq = out.sequences
                pad = torch.zeros(seq.shape[0], groups - k, dtype=seq.dtype, device=seq.device)
                out.sequences = torch.cat([seq, pad], dim=-1)
                return out
            predictor.generate = limited
            embeddings = predictor.get_input_embeddings()
            for i in range(k - 1, groups - 1):
                embeddings[i] = ZeroEmbedding(original_embeddings[i].embedding_dim)
        try:
            torch.manual_seed(args.seed)
            torch.cuda.manual_seed_all(args.seed)
            ids = cv._tokenize_texts([cv._build_assistant_text(TEXT)])
            prompt = {"ref_code": [None], "ref_spk_embedding": [vector], "x_vector_only_mode": [True], "icl_mode": [False]}
            torch.cuda.synchronize()
            started = time.perf_counter()
            codes, _ = inner.generate(input_ids=ids, instruct_ids=[None], voice_clone_prompt=prompt, languages=["german"],
                                      non_streaming_mode=True, **cv._merge_generate_kwargs(max_new_tokens=cap))
            torch.cuda.synchronize()
            return codes[0], time.perf_counter() - started
        finally:
            predictor.generate = original_generate
            embeddings = predictor.get_input_embeddings()
            for i, module in enumerate(original_embeddings):
                embeddings[i] = module

    # The codec insists on 16 codebook columns; drop residual layers inside the
    # quantizer instead (layer 0 is the semantic codebook, rvq_rest holds 1..15).
    rest_vq = inner.speech_tokenizer.model.decoder.quantizer.rvq_rest.vq
    original_rest_decode = rest_vq.decode

    def decode(codes, k):
        def truncated(layer_codes):
            if k <= 1:
                return original_rest_decode(layer_codes[:1]) * 0
            return original_rest_decode(layer_codes[: k - 1])

        rest_vq.decode = truncated
        try:
            return inner.speech_tokenizer.decode([{"audio_codes": codes}])
        finally:
            rest_vq.decode = original_rest_decode

    generate_codes(voices["ryan"], groups)  # warmup
    if getattr(args, "timing_only", False):
        for k in (16, 12, 8, 16, 12, 8, 16, 12, 8):
            codes, wall = generate_codes(voices["ryan"], k)
            print(f"TIMING k={k} frames={codes.shape[0]} wall={wall:.2f}s ms_per_frame={1000 * wall / codes.shape[0]:.1f}", flush=True)
        return
    for voice, vector in voices.items():
        full, wall = generate_codes(vector, groups)
        frames = full.shape[0]
        for k in (16, 12, 8, 4, 2, 1):
            wavs, sr = decode(full, k)
            rec.add("H1a", f"decode_k{k:02d}", voice, None, wavs, sr, wall, k=k, frames=frames,
                    ms_per_frame=round(1000 * wall / frames, 1), base_id=f"H1a-decode_k16-{voice}-0")
        for k in (12, 8, 4):
            codes, wall_k = generate_codes(vector, k)
            wavs, sr = decode(codes, k)
            rec.add("H1b", f"gen_k{k:02d}", voice, None, wavs, sr, wall_k, k=k, frames=codes.shape[0],
                    ms_per_frame=round(1000 * wall_k / codes.shape[0], 1))


SPACE_RUNS = ("hypA-20261114", "hypA-hq-en-20261115", "hypC-20261114", "hypC2-graph-vs-upstream", "accent-aiden-20261115")


def _space_vectors(encoder):
    """Speaker vectors of every rendered probe take (encoder space), with labels."""
    import soundfile as sf

    items = []
    for run in SPACE_RUNS:
        source = RESULTS / run / "records.eval.json"
        if not source.exists():
            source = RESULTS / run / "records.json"
        for row in json.loads(source.read_text(encoding="utf-8")):
            wav, sr = sf.read(str(RESULTS / run / row["wav"]), dtype="float32")
            items.append({"run": run, "condition": row.get("condition") or row.get("instruct_key"), "vector": encoder.embed((wav, sr))})
    return items


def run_space(args):
    """H12 (sample new voices from the speaker-vector distribution) and H7
    (age/gender directions applied to a saved voice), rendered with CustomVoice."""
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import generate_with_speaker_embeddings

    rec = Recorder(args.name)
    encoder = _encoder()
    items = _space_vectors(encoder)
    stack = torch.stack([i["vector"] for i in items])
    mean = stack.mean(0)
    centred = stack - mean
    # Low-rank Gaussian: top principal directions carry most speaker variation.
    _u, sing, v = torch.linalg.svd(centred, full_matrices=False)
    components = 24
    std = sing[:components] / (len(items) - 1) ** 0.5
    basis = v[:components]
    norms = stack.norm(dim=1)
    target_norm = float(norms.median())
    gen = torch.Generator().manual_seed(args.seed)

    def sample(scale):
        z = torch.randn(components, generator=gen) * std * scale
        vector = mean + z @ basis
        return vector * (target_norm / float(vector.norm()))

    def axis(select_a, select_b):
        a = torch.stack([i["vector"] for i in items if select_a(i)]).mean(0)
        b = torch.stack([i["vector"] for i in items if select_b(i)]).mean(0)
        return a - b

    age_axis = axis(lambda i: i["condition"] and str(i["condition"]).startswith(("age85", "age68_acoustic")),
                    lambda i: i["condition"] and str(i["condition"]).startswith("age40"))
    gender = torch.load(RESULTS / "gender-axis-20261115.pt")
    torch.save({"mean": mean, "basis": basis, "std": std, "age_axis": age_axis, "count": len(items)}, rec.dir / "space.pt")
    print(f"space from {len(items)} takes; age axis norm {float(age_axis.norm()):.2f}", flush=True)

    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])

    def render(experiment, variant, voice, vectors_, instructs=None, **extra):
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        instructs = instructs or [None] * len(vectors_)
        (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
            cv, [TEXT] * len(vectors_), vectors_, ["german"] * len(vectors_), instructs, max_new_tokens=cap))
        rec.add(experiment, variant, voice, " | ".join(i or "neutral" for i in instructs), wavs, sr, wall, **extra)

    for scale in (1.0, 2.0):
        render("H12", f"sampled_{scale:.0f}sigma", "random", [sample(scale) for _ in range(4)], scale=scale)
    render("H12", "sampled_1sigma_joy", "random", [sample(1.0) for _ in range(2)], [JOY, JOY], scale=1.0)
    jakob = encoder.embed(_refs(["658fcad1"])["658fcad1"].audio)
    emma = encoder.embed(_refs(["55837816"])["55837816"].audio)
    for name, base in (("658fcad1", jakob), ("55837816", emma)):
        moved = [base + age_axis * t for t in (0.0, 1.0, 2.0)]
        moved = [m * (float(base.norm()) / float(m.norm())) for m in moved]
        render("H7", "age_axis_0_1_2", name, moved, age_steps=[0, 1, 2])
    flip = gender["axis"] * 2.5
    render("H7", "gender_flip", "658fcad1", [jakob, jakob + flip * float(jakob.norm()) / 10], gender_steps=[0, 2.5])


def _space(encoder=None):
    """Gaussian speaker space saved by the `space` phase (hypD)."""
    import torch

    return torch.load(RESULTS / "hypD-20261115" / "space.pt")


def _sample_gendered(space, gender, want, count, gen, scale=1.0):
    """Sample vectors whose gender-axis score has the wanted sign (|score| > 0.8)."""
    import torch

    out = []
    norms = float(space["mean"].norm())
    while len(out) < count:
        z = torch.randn(space["basis"].shape[0], generator=gen) * space["std"] * scale
        vector = space["mean"] + z @ space["basis"]
        vector = vector * (norms / float(vector.norm())) * 1.0
        score = float((vector - gender["center"]) @ gender["axis"]) - gender["threshold"]
        if (score < -0.8) if want == "m" else (score > 0.8):
            out.append(vector)
    return out


def run_anchored(args):
    """H13: VoiceDesign anchored on vectors sampled from the described gender region."""
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import generate_with_speaker_embeddings

    rec = Recorder(args.name)
    space = _space()
    gender = torch.load(RESULTS / "gender-axis-20261115.pt")
    gen = torch.Generator().manual_seed(args.seed)
    vd = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    for brief_key, brief in (("short_man", SHORT_MAN), ("age68", AGE68)):
        vectors = _sample_gendered(space, gender, "m", 4, gen)
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
            vd, [TEXT] * 4, vectors, ["german"] * 4, [brief] * 4, max_new_tokens=cap))
        rec.add("H13", "anchored_male", brief_key, brief, wavs, sr, wall, described="m")
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        (wavs, sr), wall = _timed(lambda: vd.generate_voice_design(
            text=[TEXT] * 4, instruct=[brief] * 4, language=["german"] * 4, max_new_tokens=cap))
        rec.add("H13", "plain_control", brief_key, brief, wavs, sr, wall, described="m")
    # "More like this" via one anchor vector + varied descriptions (close variants).
    anchor = _sample_gendered(space, gender, "m", 1, gen)[0]
    variants = [AGE68, AGE68.replace("gravelly", "smooth"), AGE68.replace("slower tempo", "lively tempo"), SHORT_MAN]
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)
    (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
        vd, [TEXT] * 4, [anchor] * 4, ["german"] * 4, variants, max_new_tokens=cap))
    rec.add("H13", "one_anchor_varied_briefs", "anchor", " | ".join(v[:40] for v in variants), wavs, sr, wall, described="m")


def run_h1c(args):
    """H1c: skipped codebooks filled with their mean embedding instead of zeros."""
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import native_speaker_embedding

    rec = Recorder(args.name)
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    inner = cv.model
    predictor = inner.talker.code_predictor
    groups = inner.talker.config.num_code_groups
    original_generate = predictor.generate
    originals = list(predictor.get_input_embeddings())
    rest_vq = inner.speech_tokenizer.model.decoder.quantizer.rvq_rest.vq
    original_rest_decode = rest_vq.decode

    class MeanEmbedding(torch.nn.Module):
        def __init__(self, table):
            super().__init__()
            self.register_buffer("mean", table.weight.detach().mean(0))

        def forward(self, ids):
            return self.mean.expand(*ids.shape, -1).to(torch.bfloat16)

    jakob = _encoder().embed(_refs(["658fcad1"])["658fcad1"].audio)
    voices = {"ryan": native_speaker_embedding(cv, "ryan"), "658fcad1": jakob}

    def render(vector, k):
        if k < groups:
            def limited(*a, max_new_tokens=None, **kw):
                out = original_generate(*a, max_new_tokens=k - 1, **kw)
                pad = torch.zeros(out.sequences.shape[0], groups - k, dtype=out.sequences.dtype, device=out.sequences.device)
                out.sequences = torch.cat([out.sequences, pad], dim=-1)
                return out
            predictor.generate = limited
            embeddings = predictor.get_input_embeddings()
            for i in range(k - 1, groups - 1):
                embeddings[i] = MeanEmbedding(originals[i])
            rest_vq.decode = lambda layer_codes: original_rest_decode(layer_codes[: k - 1])
        try:
            torch.manual_seed(args.seed)
            torch.cuda.manual_seed_all(args.seed)
            ids = cv._tokenize_texts([cv._build_assistant_text(TEXT)])
            prompt = {"ref_code": [None], "ref_spk_embedding": [vector], "x_vector_only_mode": [True], "icl_mode": [False]}
            torch.cuda.synchronize()
            started = time.perf_counter()
            codes, _ = inner.generate(input_ids=ids, instruct_ids=[None], voice_clone_prompt=prompt, languages=["german"],
                                      non_streaming_mode=True, **cv._merge_generate_kwargs(max_new_tokens=cap))
            torch.cuda.synchronize()
            wall = time.perf_counter() - started
            wavs, sr = inner.speech_tokenizer.decode([{"audio_codes": codes[0]}])
            return wavs, sr, wall, codes[0].shape[0]
        finally:
            predictor.generate = original_generate
            rest_vq.decode = original_rest_decode
            embeddings = predictor.get_input_embeddings()
            for i, module in enumerate(originals):
                embeddings[i] = module

    render(voices["ryan"], groups)  # warmup
    for voice, vector in voices.items():
        for k in (16, 12, 10, 8):
            wavs, sr, wall, frames = render(vector, k)
            rec.add("H1c", f"meanfill_k{k:02d}", voice, None, wavs, sr, wall, k=k, frames=frames,
                    ms_per_frame=round(1000 * wall / frames, 1))


def run_mergesweep(args):
    """H10B sweep: CustomVoice→VoiceDesign interpolation at t = 0.3 and 0.7."""
    _setup()
    import torch
    from qwen_tts import Qwen3TTSModel
    from safetensors import safe_open

    from backend.backends.pytorch_backend import qwen_frame_budget
    from backend.backends.qwen_speaker import generate_with_speaker_embeddings

    rec = Recorder(args.name)
    cv = Qwen3TTSModel.from_pretrained("Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice", device_map="cuda", torch_dtype=torch.bfloat16,
                                       attn_implementation="sdpa", cache_dir=os.environ["HF_HUB_CACHE"])
    cap = qwen_frame_budget([TEXT])
    jakob = _encoder().embed(_refs(["658fcad1"])["658fcad1"].audio)
    vd_file = next((REPO / "data" / "models" / "models--Qwen--Qwen3-TTS-12Hz-1.7B-VoiceDesign" / "snapshots").iterdir()) / "model.safetensors"
    params = dict(cv.model.named_parameters())
    current = 0.0
    for t in (0.3, 0.7):
        step = (t - current) / (1 - current)  # lerp from the current mix toward VoiceDesign
        with safe_open(str(vd_file), "pt") as handle, torch.no_grad():
            for key in handle.keys():  # noqa: SIM118 - safe_open is not a dict
                if key in params and tuple(params[key].shape) == tuple(handle.get_slice(key).get_shape()) and not key.endswith("codec_embedding.weight"):
                    params[key].lerp_(handle.get_tensor(key).to(params[key].device, params[key].dtype), step)
        current = t
        for variant, vectors, instructs in (("vector_neutral", [jakob] * 2, [None, None]), ("vector_older", [jakob] * 2, [OLDER, OLDER]),
                                            ("vector_joy", [jakob] * 2, [JOY, JOY])):
            torch.manual_seed(args.seed)
            torch.cuda.manual_seed_all(args.seed)
            (wavs, sr), wall = _timed(lambda: generate_with_speaker_embeddings(
                cv, [TEXT] * 2, vectors, ["german"] * 2, instructs, max_new_tokens=cap))
            rec.add("H10B", f"t{t}_{variant}", "658fcad1", instructs[0], wavs, sr, wall, merge_t=t)
        torch.manual_seed(args.seed)
        torch.cuda.manual_seed_all(args.seed)
        (codes, _), wall = _timed(lambda: cv.model.generate(
            input_ids=cv._tokenize_texts([cv._build_assistant_text(TEXT)] * 2),
            instruct_ids=[cv._tokenize_texts([cv._build_instruct_text(DESIGN_NEW)])[0]] * 2,
            languages=["german"] * 2, non_streaming_mode=True, **cv._merge_generate_kwargs(max_new_tokens=cap)))
        wavs, sr = cv.model.speech_tokenizer.decode([{"audio_codes": c} for c in codes])
        rec.add("H10B", f"t{t}_design_without_vector", "none", DESIGN_NEW, wavs, sr, wall, merge_t=t, described="f")


def evaluate(args):
    import soundfile as sf
    import torch

    sys.path.insert(0, str(REPO))
    from backend.benchmarks.expressive_clone_probe import _prosody
    from backend.benchmarks.voice_design_http import _transcribe, word_error_rate

    run = RESULTS / args.name
    records = json.loads((run / "records.json").read_text(encoding="utf-8"))
    axis = torch.load(RESULTS / "gender-axis-20261115.pt")
    encoder = _encoder("cpu")
    refs = _refs(["25cf7c25", "55837816", "658fcad1"])
    ref_vectors = {k: encoder.embed(r.audio) for k, r in refs.items()}
    embeds = {}
    for row in records:
        wav, sr = sf.read(str(run / row["wav"]), dtype="float32")
        vector = encoder.embed((wav, sr))
        embeds[row["id"]] = vector
        row["gender_score"] = round(float((vector - axis["center"]) @ axis["axis"]) - axis["threshold"], 2)
        row.update(_prosody(wav, sr))
        hyp = _transcribe("http://127.0.0.1:17493", (run / row["wav"]).read_bytes(), "de", "small")
        row["wer"] = round(word_error_rate(row["text"], hyp), 3)
    import librosa
    import numpy as np

    mels = {}
    for row in records:
        if row["experiment"].startswith("H1"):
            wav, sr = sf.read(str(run / row["wav"]), dtype="float32")
            mels[row["id"]] = np.log(librosa.feature.melspectrogram(y=wav, sr=sr, n_mels=80) + 1e-5)
    for row in records:
        base_id = row.get("base_id")
        if base_id in mels and row["id"] in mels:
            a, b = mels[row["id"]], mels[base_id]
            n = min(a.shape[1], b.shape[1])
            row["logmel_l1_vs_full"] = round(float(np.abs(a[:, :n] - b[:, :n]).mean()), 3)
    center = torch.stack(list(embeds.values()) + list(ref_vectors.values())).mean(0)
    for row in records:
        if row["voice"] in ref_vectors:
            sims = {k: float(torch.nn.functional.cosine_similarity(embeds[row["id"]] - center, v - center, dim=0)) for k, v in ref_vectors.items()}
            row["centred_sim"] = round(sims[row["voice"]], 3)
            row["rank1"] = max(sims, key=sims.get) == row["voice"]
    groups = {}
    for row in records:
        groups.setdefault(f"{row['experiment']}|{row['variant']}|{row['voice']}", []).append(row)
    summary = {}
    for key, rows in groups.items():
        def med(field, rows=rows):
            vals = [r[field] for r in rows if r.get(field) is not None]
            return round(statistics.median(vals), 3) if vals else None
        pairs = [float(torch.nn.functional.cosine_similarity(embeds[a["id"]] - center, embeds[b["id"]] - center, dim=0))
                 for i, a in enumerate(rows) for b in rows[i + 1:]]
        summary[key] = {"n": len(rows), "gender_scores": [r["gender_score"] for r in rows], "f0": med("f0_median"),
                        "f0_iqr": med("f0_iqr"), "rms_db": med("rms_db_mean"), "dur": med("duration_s"), "wer_max": max(r["wer"] for r in rows),
                        "centred_sim": med("centred_sim"), "rank1": sum(bool(r.get("rank1")) for r in rows),
                        "within_sim": round(statistics.median(pairs), 3) if pairs else None,
                        "ms_per_frame": med("ms_per_frame"), "logmel_l1": med("logmel_l1_vs_full")}
    (run / "records.eval.json").write_text(json.dumps(records, indent=1, ensure_ascii=False), encoding="utf-8")
    (run / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_listening_page(run, records)
    for key, value in summary.items():
        print(key, value)


def write_listening_page(run_dir: Path, records: list[dict]) -> None:
    import html

    from backend.benchmarks.listen_page import DOWNLOAD_CSS, audio_cell, begin_page, download_name, write_page

    begin_page(run_dir)
    groups = {}
    for row in records:
        groups.setdefault(f"{row['experiment']} · {row['variant']} · {row['voice']}", []).append(row)
    parts = ["<!doctype html><meta charset=utf-8><title>Hypothesis batch</title><style>body{font:14px system-ui;margin:24px}"
             "td{padding:4px 8px;vertical-align:top;border-bottom:1px solid #ddd}audio{width:230px}" + DOWNLOAD_CSS + "</style>",
             "<h1>Hypothesis batch (H3 temperature, H8 VoiceDesign + vector, H6 norm/blend, H10B weight merge)</h1><table>"]
    for key, rows in groups.items():
        cells = "".join(
            f"<td>{audio_cell(r['wav'], download_name(r['voice'], r['experiment'] + ' ' + r['variant'], r.get('instruct'), 'narration take ' + str(r['take'] + 1)))}"
            f"<br>gender {r.get('gender_score', '')} · F0 {r.get('f0_median', '')} · WER {r.get('wer', '')}</td>" for r in rows)
        parts.append(f"<tr><td><b>{html.escape(key)}</b><br><small>{html.escape(rows[0].get('instruct') or 'neutral')}</small></td>{cells}</tr>")
    parts.append("</table>")
    write_page(run_dir, parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["vd", "cv", "merge", "h1", "space", "anchored", "h1c", "mergesweep", "evaluate"])
    parser.add_argument("--name", default="hypD-20261115")
    parser.add_argument("--seed", type=int, default=515)
    parser.add_argument("--merge-t", type=float, default=0.5)
    parser.add_argument("--timing-only", action="store_true", help="h1: clean per-k timing, no records")
    args = parser.parse_args()
    {"vd": run_vd, "cv": run_cv, "merge": run_merge, "h1": run_h1, "anchored": run_anchored, "h1c": run_h1c, "mergesweep": run_mergesweep, "space": run_space, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
