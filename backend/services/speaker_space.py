"""Speaker space: Qwen3-TTS speaker vectors as a creative surface (ADR-0007).

Qwen3-TTS conditions its Talker on one speaker vector (``qwen_speaker``). The
2026-11 research (LEARNINGS L-2026-11-09..23, harvest sections 11-13) showed that the
vector space is *usable*: blends are smooth, vectors sampled from a Gaussian
fitted to real voices are new intelligible speakers, age/gender directions act
audibly, and VoiceDesign accepts a vector as an identity anchor. This module
turns those findings into one server concept instead of probe scripts:

* **Voice recipe** — a declarative, persisted description of a speaker vector:
  weighted sources (takes, saved voices, built-in speakers) *or* a sample from
  the learned space, optionally moved along learned axes (``age``, ``gender``).
  Recipes ride on generation requests (``QwenBatchItem.speaker``).
* **Conditioning** — right before rendering the server resolves the recipe to a
  vector and stores the recipe, the resolved vector (float16, base64) and the
  resolution trace on the generation. A take therefore stays reproducible even
  when the space is relearned, and lineage (which takes a take came from) is
  part of its provenance.
* **Learned space** — fitted on this installation's own voices: completed
  VoiceDesign takes (labelled by the gender/age words of their description),
  saved cloned voices and the CustomVoice built-in speakers. Axes are mean
  differences of labelled groups; sampling uses a low-rank Gaussian (PCA).
* **Analysis** — automated *estimates* for a take: side of the gender axis vs
  its description (flip warning, U11) and mean-centred identity similarity to
  its recipe sources. Estimates, never judgements (AGENTS.md §4 quality).

All vectors come from the standalone Base speaker encoder on the **CPU**: it
needs ~0.07 s per clip, never touches the GPU slot and therefore cannot disturb
graph capture or a running generation.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import torch

logger = logging.getLogger(__name__)

RECIPE_SCHEMA_VERSION = 1
SPACE_SCHEMA_VERSION = 1
MAX_COMPONENTS = 24
MIN_SPACE_VECTORS = 24
MIN_AXIS_GROUP = 4
VECTOR_CACHE_ENTRIES = 512
AXES = ("age", "gender")
# Engines whose output follows the conditioning vector closely, so a take
# rendered by them is best continued from its *conditioning* (exact) rather
# than from re-encoding its audio (which drifts a little every generation).
VECTOR_FAITHFUL_ENGINES = frozenset({"qwen_custom_voice", "qwen_hybrid"})

_FEMALE = re.compile(
    r"(?<![\w])(woman|women|female|girl|lady|she|her|frau|weiblich|mädchen|madchen|oma|\w*(?:frau|wirtin|mutter|tante|\werin))(?![\w])",
    re.IGNORECASE,
)
# German compounds count too (Gastwirt, Hausmeister, Staatsbürger).
_MALE = re.compile(
    r"(?<![\w])(man|men|male|boy|gentleman|he|his|him|mann|männlich|junge|herr|grandfather|\w*(?:mann|wirt|herr|bürger|meister|vater|onkel|opa|grantler|erzähler|bauer))(?![\w])",
    re.IGNORECASE,
)
_DECADES = {
    "teens": 16, "twenties": 25, "thirties": 35, "forties": 45, "fifties": 55,
    "sixties": 65, "seventies": 75, "eighties": 85, "nineties": 92,
}
_DECADE_RE = re.compile(r"(early|mid|late)?[\s-]*(teens|twenties|thirties|forties|fifties|sixties|seventies|eighties|nineties)", re.IGNORECASE)
_YEARS_RE = re.compile(r"(?<!\d)(\d{2})(?:\s*|-)(?:years?|year-old|jahre|jährig)", re.IGNORECASE)
_OLD_WORDS = re.compile(r"(?<![\w])(elderly|old man|old woman|very old|aged voice|senior|greis|alte[rn]?|grandfather|grandmother)(?![\w])", re.IGNORECASE)
_YOUNG_WORDS = re.compile(r"(?<![\w])(young|teenage|teenager|youthful|child|kid|jung|jugendlich)(?![\w])", re.IGNORECASE)


# ── labels from descriptions ────────────────────────────────────────────────


def described_gender(text: str | None) -> str | None:
    """``'f'``/``'m'`` from a voice description, ``None`` if absent or mixed."""
    if not text:
        return None
    female = bool(_FEMALE.search(text))
    male = bool(_MALE.search(text))
    if female == male:
        return None
    return "f" if female else "m"


def described_age(text: str | None) -> float | None:
    """Approximate stated age of a voice description, ``None`` if unstated."""
    if not text:
        return None
    match = _YEARS_RE.search(text)
    if match:
        value = int(match.group(1))
        if 5 <= value <= 99:
            return float(value)
    match = _DECADE_RE.search(text)
    if match:
        base = _DECADES[match.group(2).lower()]
        shift = {"early": -3, "mid": 0, "late": 3}.get((match.group(1) or "").lower(), 0)
        return float(base + shift)
    if _OLD_WORDS.search(text):
        return 75.0
    if _YOUNG_WORDS.search(text):
        return 24.0
    return None


# ── vector (de)serialisation ────────────────────────────────────────────────


def encode_vector(vector: torch.Tensor) -> dict[str, Any]:
    flat = vector.detach().float().cpu().flatten()
    data = flat.numpy().astype(np.float16).tobytes()
    return {
        "dtype": "float16",
        "dim": int(flat.numel()),
        "norm": round(float(flat.norm()), 4),
        "sha1": hashlib.sha1(data).hexdigest()[:16],
        "b64": base64.b64encode(data).decode("ascii"),
    }


def decode_vector(payload: dict[str, Any]) -> torch.Tensor:
    if not isinstance(payload, dict) or payload.get("dtype") != "float16" or not payload.get("b64"):
        raise ValueError("Not a stored speaker vector")
    raw = np.frombuffer(base64.b64decode(payload["b64"]), dtype=np.float16).astype(np.float32)
    if payload.get("dim") and raw.size != int(payload["dim"]):
        raise ValueError("Stored speaker vector has the wrong size")
    return torch.from_numpy(raw.copy())


def public_conditioning(conditioning: Any) -> dict[str, Any] | None:
    """Conditioning for API responses: the raw vector stays server-side."""
    if not isinstance(conditioning, dict):
        return None
    result = dict(conditioning)
    vector = result.get("vector")
    if isinstance(vector, dict):
        result["vector"] = {key: value for key, value in vector.items() if key != "b64"}
    return result


# ── the learned space ───────────────────────────────────────────────────────


@dataclass
class SpaceModel:
    """Low-rank Gaussian over speaker vectors plus labelled axes."""

    mean: torch.Tensor
    basis: torch.Tensor  # (k, D) principal directions
    std: torch.Tensor  # (k,)
    target_norm: float
    axes: dict[str, torch.Tensor] = field(default_factory=dict)  # raw mean differences
    gender_unit: torch.Tensor | None = None
    gender_threshold: float = 0.0
    gender_spread: float = 1.0
    counts: dict[str, int] = field(default_factory=dict)
    built_at: str = ""
    fingerprint: str = ""

    @property
    def dim(self) -> int:
        return int(self.mean.numel())

    def to_state(self) -> dict[str, Any]:
        return {
            "schema_version": SPACE_SCHEMA_VERSION,
            "mean": self.mean, "basis": self.basis, "std": self.std, "target_norm": self.target_norm,
            "axes": self.axes, "gender_unit": self.gender_unit, "gender_threshold": self.gender_threshold,
            "gender_spread": self.gender_spread, "counts": self.counts, "built_at": self.built_at,
            "fingerprint": self.fingerprint,
        }

    @classmethod
    def from_state(cls, state: dict[str, Any]) -> SpaceModel:
        if state.get("schema_version") != SPACE_SCHEMA_VERSION:
            raise ValueError("Unsupported speaker-space schema")
        return cls(
            mean=state["mean"], basis=state["basis"], std=state["std"], target_norm=float(state["target_norm"]),
            axes=dict(state.get("axes") or {}), gender_unit=state.get("gender_unit"),
            gender_threshold=float(state.get("gender_threshold") or 0.0),
            gender_spread=float(state.get("gender_spread") or 1.0), counts=dict(state.get("counts") or {}),
            built_at=str(state.get("built_at") or ""), fingerprint=str(state.get("fingerprint") or ""),
        )

    def status(self) -> dict[str, Any]:
        return {
            "available": True,
            "vectors": self.counts.get("vectors", 0),
            "components": int(self.basis.shape[0]),
            "dim": self.dim,
            "axes": sorted(self.axes),
            "counts": self.counts,
            "built_at": self.built_at,
            "fingerprint": self.fingerprint,
        }

    def sample(self, seed: int, spread: float = 1.0, gender: str | None = None) -> torch.Tensor:
        """A new vector from the Gaussian, optionally on one side of the gender axis."""
        generator = torch.Generator().manual_seed(int(seed))
        want = gender if gender in {"f", "m"} and self.gender_unit is not None else None
        best: torch.Tensor | None = None
        best_margin = -math.inf
        for _ in range(256 if want else 1):
            z = torch.randn(self.basis.shape[0], generator=generator) * self.std * float(spread)
            vector = self.mean + z @ self.basis
            vector = vector * (self.target_norm / max(float(vector.norm()), 1e-6))
            if not want:
                return vector
            score = self.gender_score(vector)
            margin = score if want == "f" else -score
            if margin > 0.35 * self.gender_spread:
                return vector
            if margin > best_margin:
                best, best_margin = vector, margin
        assert best is not None
        return best

    def sample_around(self, center: torch.Tensor, seed: int, spread: float = 1.2) -> torch.Tensor:
        """A "sibling": the center moved by Gaussian noise in the principal subspace.

        ``spread`` is in units of the space's per-component standard deviation;
        the result keeps the center's norm.
        """
        generator = torch.Generator().manual_seed(int(seed))
        z = torch.randn(self.basis.shape[0], generator=generator) * self.std * float(spread)
        vector = center.float() + z @ self.basis
        return vector * (float(center.norm()) / max(float(vector.norm()), 1e-6))

    def gender_score(self, vector: torch.Tensor) -> float:
        """Signed position on the female(+)/male(-) axis; 0 = decision boundary."""
        if self.gender_unit is None:
            raise ValueError("The speaker space has no gender axis yet")
        return float((vector.float() - self.mean) @ self.gender_unit) - self.gender_threshold

    def move(self, vector: torch.Tensor, axis: str, step: float) -> torch.Tensor:
        """Move along a learned axis; 1.0 = one typical group difference. Keeps the norm."""
        direction = self.axes.get(axis)
        if direction is None:
            raise ValueError(f"The speaker space has no '{axis}' axis yet (needs labelled takes)")
        moved = vector.float() + direction * float(step)
        return moved * (float(vector.norm()) / max(float(moved.norm()), 1e-6))

    def centred_similarity(self, a: torch.Tensor, b: torch.Tensor) -> float:
        """Identity similarity: cosine after removing the space mean (raw cosine is
        0.92-0.99 even for different speakers, L-2026-11-09)."""
        return float(torch.nn.functional.cosine_similarity(a.float() - self.mean, b.float() - self.mean, dim=0))


def fit_space(
    vectors: Sequence[torch.Tensor],
    genders: Sequence[str | None],
    ages: Sequence[float | None],
    *,
    components: int = MAX_COMPONENTS,
    sources: dict[str, int] | None = None,
) -> SpaceModel:
    """Fit the low-rank Gaussian and the labelled axes."""
    if len(vectors) < MIN_SPACE_VECTORS:
        raise ValueError(
            f"The speaker space needs at least {MIN_SPACE_VECTORS} voices; found {len(vectors)}. "
            "Design or save a few more voices first."
        )
    stack = torch.stack([v.float().flatten() for v in vectors])
    mean = stack.mean(0)
    centred = stack - mean
    _u, singular, v = torch.linalg.svd(centred, full_matrices=False)
    k = max(1, min(components, len(vectors) - 1, int(singular.numel())))
    std = singular[:k] / max(len(vectors) - 1, 1) ** 0.5
    basis = v[:k]
    target_norm = float(stack.norm(dim=1).median())
    axes: dict[str, torch.Tensor] = {}
    counts: dict[str, int] = {"vectors": len(vectors), **(sources or {})}
    gender_unit = None
    threshold = 0.0
    spread = 1.0
    female = [i for i, g in enumerate(genders) if g == "f"]
    male = [i for i, g in enumerate(genders) if g == "m"]
    counts["female_labelled"], counts["male_labelled"] = len(female), len(male)
    if len(female) >= MIN_AXIS_GROUP and len(male) >= MIN_AXIS_GROUP:
        f_mean, m_mean = stack[female].mean(0), stack[male].mean(0)
        axes["gender"] = f_mean - m_mean
        gender_unit = axes["gender"] / max(float(axes["gender"].norm()), 1e-6)
        threshold = float(((f_mean - mean) @ gender_unit + (m_mean - mean) @ gender_unit) / 2)
        scores = ((stack[female + male] - mean) @ gender_unit - threshold).abs()
        spread = float(scores.median()) or 1.0
    old = [i for i, a in enumerate(ages) if a is not None and a >= 60]
    young = [i for i, a in enumerate(ages) if a is not None and a <= 35]
    counts["old_labelled"], counts["young_labelled"] = len(old), len(young)
    if len(old) >= MIN_AXIS_GROUP and len(young) >= MIN_AXIS_GROUP:
        axes["age"] = stack[old].mean(0) - stack[young].mean(0)
    digest = hashlib.sha1(mean.numpy().astype(np.float16).tobytes() + str(len(vectors)).encode()).hexdigest()[:12]
    return SpaceModel(
        mean=mean, basis=basis, std=std, target_norm=target_norm, axes=axes, gender_unit=gender_unit,
        gender_threshold=threshold, gender_spread=spread, counts=counts,
        built_at=datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"), fingerprint=digest,
    )


# ── recipes ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SourceRef:
    kind: str  # generation | profile | preset
    ref: str
    weight: float = 1.0
    via: str = "auto"  # auto | audio | conditioning (generations only)

    def key(self) -> str:
        return f"{self.kind}:{self.ref}:{self.via}"


def recipe_sources(recipe: dict[str, Any]) -> list[SourceRef]:
    refs: list[SourceRef] = []
    for item in recipe.get("sources") or []:
        weight = float(item.get("weight", 1.0))
        via = str(item.get("via") or "auto")
        if item.get("generation_id"):
            refs.append(SourceRef("generation", str(item["generation_id"]), weight, via))
        elif item.get("profile_id"):
            refs.append(SourceRef("profile", str(item["profile_id"]), weight))
        elif item.get("preset"):
            refs.append(SourceRef("preset", str(item["preset"]).lower(), weight))
    return refs


def recipe_needs_space(recipe: dict[str, Any]) -> bool:
    moves = recipe.get("moves") or {}
    return bool(recipe.get("sample")) or any(abs(float(value or 0)) > 1e-9 for value in moves.values())


def validate_recipe(recipe: dict[str, Any]) -> None:
    """Structural checks shared by the route (fail fast) and the job."""
    sources = recipe_sources(recipe)
    sample = recipe.get("sample")
    if sample and sample.get("around"):
        around = recipe_sources({"sources": [sample["around"]]})
        if len(around) != 1:
            raise ValueError("sample.around needs one generation_id, profile_id or preset")
    if sources and sample:
        raise ValueError("A voice recipe uses either sources or a sample, not both")
    if not sources and not sample:
        raise ValueError("A voice recipe needs at least one source or a sample")
    if len(sources) > 4:
        raise ValueError("A voice recipe blends at most 4 sources")
    if sources and sum(max(0.0, s.weight) for s in sources) <= 0:
        raise ValueError("Source weights must not all be zero")
    if any(s.weight < 0 for s in sources):
        raise ValueError("Source weights must be non-negative")
    for name, value in (recipe.get("moves") or {}).items():
        if name not in AXES:
            raise ValueError(f"Unknown axis '{name}'; supported: {', '.join(AXES)}")
        if abs(float(value)) > 3:
            raise ValueError("Axis moves are limited to ±3 steps")
    if sample:
        spread = float(sample.get("spread", 1.0))
        if not 0.1 <= spread <= 3.0:
            raise ValueError("Sample spread must be between 0.1 and 3.0")


def resolve_recipe(
    recipe: dict[str, Any],
    lookup: Callable[[SourceRef], tuple[torch.Tensor, str]],
    space: SpaceModel | None,
) -> tuple[torch.Tensor, dict[str, Any]]:
    """Resolve a recipe to one vector plus a JSON trace of how it was formed."""
    from ..backends.qwen_speaker import blend_speaker_embeddings

    validate_recipe(recipe)
    trace: dict[str, Any] = {"sources": [], "moves": {}}
    sources = recipe_sources(recipe)
    if sources:
        vectors, weights = [], []
        for source in sources:
            vector, via = lookup(source)
            vectors.append(vector.float().flatten())
            weights.append(source.weight)
            trace["sources"].append({"kind": source.kind, "ref": source.ref, "weight": source.weight, "via": via})
        vector = vectors[0] if len(vectors) == 1 else blend_speaker_embeddings(vectors, weights)
    else:
        if space is None:
            raise ValueError("Sampling a new voice needs the learned speaker space (POST /voices/space/rebuild)")
        sample = recipe["sample"]
        seed = int(sample.get("seed", 0))
        if sample.get("around"):
            [center_ref] = recipe_sources({"sources": [sample["around"]]})
            center, via = lookup(center_ref)
            spread = float(sample.get("spread", 1.2))
            vector = space.sample_around(center.float().flatten(), seed, spread)
            trace["sample"] = {"seed": seed, "spread": spread, "around": {"kind": center_ref.kind, "ref": center_ref.ref, "via": via}}
            trace["sources"].append({"kind": center_ref.kind, "ref": center_ref.ref, "weight": 1.0, "via": via, "role": "center"})
        else:
            vector = space.sample(seed, float(sample.get("spread", 1.0)), sample.get("gender"))
            trace["sample"] = {"seed": seed, "spread": float(sample.get("spread", 1.0)), "gender": sample.get("gender")}
    for axis, step in (recipe.get("moves") or {}).items():
        if abs(float(step)) < 1e-9:
            continue
        if space is None:
            raise ValueError("Axis moves need the learned speaker space (POST /voices/space/rebuild)")
        vector = space.move(vector, axis, float(step))
        trace["moves"][axis] = float(step)
    if space is not None:
        trace["space"] = {"fingerprint": space.fingerprint, "vectors": space.counts.get("vectors", 0)}
        if space.gender_unit is not None:
            trace["gender_score"] = round(space.gender_score(vector), 3)
    return vector, trace


def build_conditioning(recipe: dict[str, Any], vector: torch.Tensor, trace: dict[str, Any], engine: str) -> dict[str, Any]:
    return {
        "schema_version": RECIPE_SCHEMA_VERSION,
        "kind": "speaker_recipe",
        "engine": engine,
        "recipe": recipe,
        "resolved": trace,
        "vector": encode_vector(vector),
        "resolved_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


# ── service (I/O: database, audio, cache) ───────────────────────────────────


class SpeakerSpaceService:
    """Process-wide vectors, learned space, recipe resolution and analysis."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._build_lock = threading.Lock()
        self._vectors: OrderedDict[str, torch.Tensor] = OrderedDict()
        self._space: SpaceModel | None = None
        self._space_loaded = False
        self._building = False
        self._last_error: str | None = None

    # paths -----------------------------------------------------------------

    @staticmethod
    def _cache_dir() -> Path:
        from .. import config

        path = config.get_cache_dir() / "speaker_space"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _space_path(self) -> Path:
        return self._cache_dir() / "space.pt"

    # encoder ---------------------------------------------------------------

    @staticmethod
    def _encoder():
        from ..backends.qwen_custom_voice_backend import QWEN_BASE_HF_REPOS
        from ..backends.qwen_speaker import get_speaker_encoder, resolve_checkpoint_dir

        directory = resolve_checkpoint_dir(QWEN_BASE_HF_REPOS["1.7B"])
        if directory is None:
            raise ValueError("Speaker vectors need the Qwen Base 1.7B model (its speaker encoder). Download 'qwen-tts-1.7B' once.")
        return get_speaker_encoder(directory, device="cpu")

    def _embed_file(self, path: Path) -> torch.Tensor:
        stat = path.stat()
        key = f"file:{path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}"
        with self._lock:
            cached = self._vectors.get(key)
            if cached is not None:
                self._vectors.move_to_end(key)
                return cached
        digest = hashlib.sha1(key.encode()).hexdigest()
        disk = self._cache_dir() / "vectors" / f"{digest}.npy"
        if disk.is_file():
            vector = torch.from_numpy(np.load(disk).astype(np.float32))
        else:
            vector = self._encoder().embed(path)
            disk.parent.mkdir(parents=True, exist_ok=True)
            np.save(disk, vector.numpy().astype(np.float32))
        with self._lock:
            self._vectors[key] = vector
            while len(self._vectors) > VECTOR_CACHE_ENTRIES:
                self._vectors.popitem(last=False)
        return vector

    # vectors of things -----------------------------------------------------

    def vector_for_generation(self, generation_id: str, db, via: str = "auto") -> tuple[torch.Tensor, str]:
        from .. import config
        from ..database import Generation as DBGeneration

        row = db.query(DBGeneration).filter_by(id=generation_id).first()
        if row is None:
            raise ValueError(f"Take {generation_id} not found")
        conditioning = getattr(row, "conditioning", None)
        stored = isinstance(conditioning, dict) and bool(conditioning.get("vector"))
        if stored and (via == "conditioning" or (via == "auto" and (row.engine or "") in VECTOR_FAITHFUL_ENGINES)):
            return decode_vector(conditioning["vector"]), "conditioning"
        if via == "conditioning":
            raise ValueError(f"Take {generation_id} was not rendered from a stored speaker vector")
        if (row.status or "completed") != "completed" or not row.audio_path:
            raise ValueError(f"Take {generation_id} has no finished audio yet")
        path = config.resolve_storage_path(row.audio_path)
        if path is None or not path.is_file():
            raise ValueError(f"Audio of take {generation_id} is missing")
        return self._embed_file(path), "audio"

    def vector_for_profile(self, profile_id: str, db) -> torch.Tensor:
        from .. import config
        from ..database import ProfileSample as DBProfileSample, VoiceProfile as DBVoiceProfile

        profile = db.query(DBVoiceProfile).filter_by(id=profile_id).first()
        if profile is None:
            raise ValueError(f"Voice {profile_id} not found")
        voice_type = profile.voice_type or "cloned"
        if voice_type == "preset":
            if (profile.preset_engine or "") != "qwen_custom_voice":
                raise ValueError(f"Preset voice '{profile.name}' is not a Qwen speaker")
            return self.vector_for_preset(profile.preset_voice_id or "")
        if voice_type != "cloned":
            raise ValueError(f"Voice '{profile.name}' has no reference audio (type {voice_type})")
        samples = db.query(DBProfileSample).filter_by(profile_id=profile_id).all()
        paths = [config.resolve_storage_path(sample.audio_path) for sample in samples]
        paths = [path for path in paths if path is not None and path.is_file()]
        if not paths:
            raise ValueError(f"Voice '{profile.name}' has no reference audio on disk")
        vectors = [self._embed_file(path) for path in paths]
        if len(vectors) == 1:
            return vectors[0]
        from ..backends.qwen_speaker import blend_speaker_embeddings

        return blend_speaker_embeddings(vectors, [1.0] * len(vectors))

    def vector_for_preset(self, speaker: str) -> torch.Tensor:
        from ..backends.qwen_custom_voice_backend import QWEN_CV_HF_REPOS
        from ..backends.qwen_speaker import native_speaker_vector_from_checkpoint, resolve_checkpoint_dir

        key = f"preset:{speaker.lower()}"
        with self._lock:
            cached = self._vectors.get(key)
            if cached is not None:
                return cached
        directory = resolve_checkpoint_dir(QWEN_CV_HF_REPOS["1.7B"])
        if directory is None:
            raise ValueError("Built-in speakers need the Qwen CustomVoice 1.7B model")
        vector = native_speaker_vector_from_checkpoint(directory, speaker)
        with self._lock:
            self._vectors[key] = vector
        return vector

    def lookup(self, db) -> Callable[[SourceRef], tuple[torch.Tensor, str]]:
        def resolve(source: SourceRef) -> tuple[torch.Tensor, str]:
            if source.kind == "generation":
                return self.vector_for_generation(source.ref, db, source.via)
            if source.kind == "profile":
                return self.vector_for_profile(source.ref, db), "reference"
            return self.vector_for_preset(source.ref), "builtin"

        return resolve

    # learned space -----------------------------------------------------------

    def space(self) -> SpaceModel | None:
        with self._lock:
            if not self._space_loaded:
                self._space_loaded = True
                path = self._space_path()
                if path.is_file():
                    try:
                        self._space = SpaceModel.from_state(torch.load(path, weights_only=False))
                    except Exception as error:  # stale or foreign file: rebuild later
                        logger.warning("Ignoring unreadable speaker space %s: %s", path, error)
            return self._space

    def status(self) -> dict[str, Any]:
        space = self.space()
        base = space.status() if space else {"available": False, "vectors": 0, "axes": [], "counts": {}}
        return {**base, "building": self._building, "last_error": self._last_error,
                "min_vectors": MIN_SPACE_VECTORS, "encoder_device": "cpu"}

    def _training_items(self, db) -> Iterable[tuple[torch.Tensor, str | None, float | None, str]]:
        from .. import config
        from ..database import Generation as DBGeneration, VoiceProfile as DBVoiceProfile

        designs = (
            db.query(DBGeneration)
            .filter(DBGeneration.engine == "qwen_voice_design", DBGeneration.status == "completed")
            .filter(DBGeneration.conditioning.is_(None))
            .order_by(DBGeneration.created_at.desc())
            .limit(2000)
            .all()
        )
        for row in designs:
            path = config.resolve_storage_path(row.audio_path) if row.audio_path else None
            if path is None or not path.is_file():
                continue
            try:
                yield self._embed_file(path), described_gender(row.instruct), described_age(row.instruct), "design_takes"
            except Exception as error:  # one unreadable file must not block the space
                logger.debug("Skipping take %s for the speaker space: %s", row.id, error)
        for profile in db.query(DBVoiceProfile).filter(DBVoiceProfile.voice_type == "cloned").all():
            try:
                vector = self.vector_for_profile(profile.id, db)
            except Exception:
                continue
            text = " ".join(filter(None, [profile.description, profile.name]))
            yield vector, described_gender(text), described_age(text), "saved_voices"
        try:
            from ..backends.qwen_custom_voice_backend import QWEN_CUSTOM_VOICES

            for speaker, _name, gender, _language, _description in QWEN_CUSTOM_VOICES:
                yield self.vector_for_preset(speaker), ("f" if gender == "female" else "m"), None, "builtin_speakers"
        except Exception:
            pass

    def rebuild(self, db) -> dict[str, Any]:
        """Relearn the space from this installation's voices (CPU, seconds)."""
        if not self._build_lock.acquire(blocking=False):
            raise RuntimeError("The speaker space is already being rebuilt")
        self._building = True
        started = time.perf_counter()
        try:
            vectors, genders, ages, sources = [], [], [], {}
            for vector, gender, age, source in self._training_items(db):
                vectors.append(vector)
                genders.append(gender)
                ages.append(age)
                sources[source] = sources.get(source, 0) + 1
            space = fit_space(vectors, genders, ages, sources=sources)
            torch.save(space.to_state(), self._space_path())
            with self._lock:
                self._space, self._space_loaded = space, True
            self._last_error = None
            logger.info("Speaker space rebuilt from %d vectors in %.1f s", len(vectors), time.perf_counter() - started)
            return {**space.status(), "seconds": round(time.perf_counter() - started, 1)}
        except Exception as error:
            self._last_error = str(error)
            raise
        finally:
            self._building = False
            self._build_lock.release()

    def ensure_space(self, db) -> SpaceModel | None:
        space = self.space()
        if space is None:
            try:
                self.rebuild(db)
            except Exception as error:
                logger.warning("Speaker space unavailable: %s", error)
            space = self.space()
        return space

    # recipes -----------------------------------------------------------------

    def resolve(self, recipe: dict[str, Any], db) -> tuple[torch.Tensor, dict[str, Any]]:
        space = self.ensure_space(db) if recipe_needs_space(recipe) else self.space()
        return resolve_recipe(recipe, self.lookup(db), space)

    # analysis ------------------------------------------------------------------

    def analyze_generation(self, generation_id: str, db) -> dict[str, Any]:
        """Automated estimates for one take (not a listening judgement)."""
        from ..database import Generation as DBGeneration, VoiceProfile as DBVoiceProfile

        row = db.query(DBGeneration).filter_by(id=generation_id).first()
        if row is None:
            raise LookupError(f"Take {generation_id} not found")
        vector, _via = self.vector_for_generation(generation_id, db, via="audio")
        space = self.space()
        result: dict[str, Any] = {
            "generation_id": generation_id,
            "label": "automated estimate",
            "space": space.status() if space else {"available": False},
        }
        description = row.instruct or ""
        if row.engine != "qwen_voice_design":
            profile = db.query(DBVoiceProfile).filter_by(id=row.profile_id).first()
            description = description or getattr(profile, "design_prompt", None) or ""
        described = described_gender(description)
        if space is not None and space.gender_unit is not None:
            score = space.gender_score(vector)
            heard = "f" if score > 0 else "m"
            result["gender"] = {
                "score": round(score, 3),
                "side": heard,
                "described": described,
                "confidence": "low" if abs(score) < 0.35 * space.gender_spread else "normal",
                "flip_suspected": bool(described and described != heard and abs(score) >= 0.2 * space.gender_spread),
            }
        conditioning = getattr(row, "conditioning", None)
        if isinstance(conditioning, dict):
            similarities = []
            if conditioning.get("vector") and space is not None:
                similarities.append({
                    "to": "conditioning", "label": "requested voice (recipe vector)",
                    "similarity": round(space.centred_similarity(vector, decode_vector(conditioning["vector"])), 3),
                })
            for source in (conditioning.get("resolved") or {}).get("sources", []):
                if source.get("kind") != "generation" or space is None:
                    continue
                try:
                    other, _ = self.vector_for_generation(source["ref"], db, via="audio")
                except ValueError:
                    continue
                similarities.append({
                    "to": f"generation:{source['ref']}", "label": "source take",
                    "similarity": round(space.centred_similarity(vector, other), 3),
                })
            result["identity"] = similarities
        return result

    def similarity(self, a: SourceRef, b: SourceRef, db) -> dict[str, Any]:
        space = self.space()
        resolve = self.lookup(db)
        va, _ = resolve(a)
        vb, _ = resolve(b)
        raw = float(torch.nn.functional.cosine_similarity(va.float(), vb.float(), dim=0))
        return {
            "label": "automated estimate",
            "centred": round(space.centred_similarity(va, vb), 3) if space else None,
            "raw_cosine": round(raw, 4),
            "note": "Centred similarity > ~0.6 usually means the same voice; raw cosine is not an identity metric.",
        }


_service: SpeakerSpaceService | None = None
_service_lock = threading.Lock()


def get_speaker_space() -> SpeakerSpaceService:
    global _service
    with _service_lock:
        if _service is None:
            _service = SpeakerSpaceService()
        return _service


__all__ = [
    "AXES",
    "RECIPE_SCHEMA_VERSION",
    "SourceRef",
    "SpaceModel",
    "SpeakerSpaceService",
    "build_conditioning",
    "decode_vector",
    "described_age",
    "described_gender",
    "encode_vector",
    "fit_space",
    "get_speaker_space",
    "public_conditioning",
    "recipe_needs_space",
    "recipe_sources",
    "resolve_recipe",
    "validate_recipe",
]
