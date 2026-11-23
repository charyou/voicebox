# ADR-0008: Research model variants are in-memory recipes over pinned checkpoints

- **Status:** accepted (2026-11-23)
- **Context owner:** ROCm acceleration / research harness (`backend/benchmarks`)
- **Related:** ADR-0003 (shared Qwen core), ADR-0007 (Voice Lab, Hybrid engine), `docs/research/model-artifacts.json`

## Context

Session 23 started weight-level research on top of the Hybrid engine: weight recipes (multi-checkpoint merges), low-rank
adapters, trainable offsets in the speaker slot, activation steering and distillation into the 0.6B model. The owner's
conditions: the current Hybrid — recipe, weights or reproducible creation, inference paths, results — stays intact and is
the unchanged baseline; new variants are created additionally and in isolation; weights and large artefacts do not enter
git but stay versioned and reproducible; integration is a separate decision once a variant is demonstrably better.

## Decision

1. **Checkpoints on disk are read-only.** No probe writes into `data/models`. The Hybrid itself is not a stored
   checkpoint: it is `merge_toward(CustomVoice, VoiceDesign, t = 0.3)` applied in memory at load
   (`backend/backends/qwen_hybrid_backend.py`), so pinning the two source checkpoints and the recipe pins the Hybrid.
2. **Variants are recipes or additive structures applied in memory** by the research harness
   (`backend/benchmarks/research_lab.py`, `research_train.py`):
   - weight recipes `w += Σ a_k (w_k − w_ref)` over sibling checkpoints (`apply_recipe`);
   - additive adapters and hooks that leave every base tensor untouched: LoRA factors (forward hooks on `nn.Linear`),
     speaker-slot delivery offsets, per-layer steering directions.
   Removing the hooks or reloading restores the baseline exactly.
3. **Learned artefacts are small files under the ignored results tree**, each with the command that produced it. The
   tracked manifest `docs/research/model-artifacts.json` (written by `backend.benchmarks.research_artifacts snapshot`,
   checked by `… verify`) records for every source checkpoint the Hugging Face repo, snapshot revision, size and SHA-256
   of each weight file, the Hybrid recipe as the production code defines it, and size + SHA-256 + producing command of
   every learned artefact. A missing artefact is re-created by its command; a changed checkpoint is detected.
4. **No research code is imported by the server.** Production inference paths change only through a separate,
   evidence-backed decision (listening verdict plus the measurement gates of AGENTS.md §4), never as a side effect of a
   probe. The harness may *reuse* production code unchanged (the merge function, the graph CodePredictor).
5. **A variant graduates in three steps:** automated probe (this harness) → listening experiment in the Studio Lab store
   with a recorded verdict → opt-in engine or mode with its own maturity label (ADR-0007). Only then may it replace a
   baseline.

## Consequences

- The baseline is always one `research_lab.load("cv", hybrid_t=0.3)` away; A/B comparisons are same-process and
  same-seed.
- A full fine-tune that cannot be expressed as an additive structure would need its own checkpoint directory outside
  `data/models/models--Qwen--*` and a manifest entry; none exists yet.
- Reproducing a result on another machine needs the pinned checkpoints (downloadable by revision), the repository at
  the commit of the run, and the artefact commands — not a copy of gigabytes of derived weights.
- The manifest is the only tracked trace of these files; `scripts/backup-workspace.ps1` remains the way to archive the
  ignored trees.
