# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 2 — 2026-08-03 — Roadmap audit and Phase-2 prompt cache

### Changes

- Imported the user-provided AMD/ROCm plan as canonical `ROADMAP.md`, retained
  `Roadmap-Initial.md` as provenance, and added `ROADMAP-STATUS.md` with a
  requirement-by-requirement Phase-1/2 audit. Corrected the earlier phase-name
  mismatch without discarding its valid measurements.
- Recorded that canonical Phase 1 has an engine-scoped Windows decision but is
  still open for Linux and model-level dtype/SDPA characterization. Both local
  stacks passed FP16/BF16 kernel and legacy CUDAGraph replay smokes; the new
  Torch 2.12 accelerator Graph constructor failed on native Windows HIP.
- Fixed warm Qwen prompt caching for qwen-tts 0.1.1 prompt-item lists. The old
  backend stored these lists but failed to return them as cache hits.
- Replaced the unbounded live prompt dictionary with a threadsafe LRU bounded
  by entry count and recursively accounted tensor bytes. Added environment
  overrides, diagnostics, unchanged-reference key memoization, and memory-only
  unload invalidation.
- Preserved secure `weights_only` disk loading and narrowly allowlisted only
  Qwen's installed public prompt dataclass. No unrestricted pickle fallback was
  introduced.
- Validated a real ROCm 7.14 in-process prompt hit (0.019 s, 32,512 live tensor
  bytes, zero after unload) and safe dataclass disk round-trips in both local
  runtimes. The first 45.791 s call included model load/global initialization
  and is not a prompt-only performance claim.
- Made `AGENTS.md` and `CLAUDE.md` byte-identical, with the canonical roadmap,
  current runtime decisions, cache semantics, exact commands, and session-end
  rules needed by a context-free Claude or Codex session.
- Final focused validation passed in both local runtimes (`18 passed` each).
  The broad reference suite reported `174 passed, 7 skipped, 2` known
  pre-existing failures after excluding the broken collection file and the
  heavy ROCm PyInstaller module.

### Files changed

- `.gitignore`
- `AGENTS.md`
- `CLAUDE.md`
- `ROADMAP.md`
- `ROADMAP-STATUS.md`
- `HANDSOFF.md`
- `Handsoff-Phase1.MD`
- `Changelog_Fork.MD`
- `backend/utils/cache.py`
- `backend/backends/pytorch_backend.py`
- `backend/benchmarks/phase0.py`
- `backend/benchmarks/README.md`
- `backend/tests/test_voice_prompt_cache.py`

## Session 1 — 2026-07-30 — AMD/ROCm Phase 1

### Changes

- Added an opt-in Qwen CodePredictor fast path that bypasses Transformers
  `GenerationMixin` for the fixed 31-token residual-codebook loop. The shipped
  default remains upstream, model-layout/call-shape checks provide an eager
  fallback, and runtime identity records the selected implementation.
- Preserved upstream sampling semantics by cloning/promoting logits to FP32
  before temperature/top-k/top-p processing. An initial BF16 experiment changed
  output and was rejected. The corrected path produced bit-identical WAV hashes
  on the fixed Tiny German A/B.
- Extended the standalone baseline harness with `--code-predictor` and
  `--save-audio`, including audio SHA-256 metadata.
- Added Phase-1 tooling for fixed-model Whisper WER/CER, randomized blind
  listening sets, and an in-process primary/secondary/primary Qwen voice switch
  that separates global initialization from per-voice conditioning.
- Qualified an aligned Torch 2.11/ROCm 7.14 Chatterbox environment and rejected
  it as a migration target because the T3 regression remained.
- Added Phase-1 unit coverage and updated session-continuity documentation.
- Recorded the completed human blind gate: ROCm 7.2.1 and 7.14 clips were
  indistinguishably high quality despite their different Whisper transcripts.
- Added request-level RNG-preserving runtime fallback. A fast-loop exception
  disables the optimization for the model instance, restores the generators,
  retries the complete request upstream, and emits machine-readable fallback
  counters/reasons. Per-Predictor snapshots were measured and rejected as a
  hot-path regression.
- Final request-fallback measurements retained bit-identical Tiny output,
  measured 13.4% faster than upstream on Tiny and 7.9% faster on the stable
  Short series, with zero fallbacks and no first-to-last steady VRAM growth.
- Included the previously completed but still uncommitted Phase-0 harness,
  ROCm 7.14 modular installation work, corpus/tests, and repository contracts
  in the same aggregate backup-branch commit.

### Files changed

- `.gitignore`
- `AGENTS.md`
- `backend/backends/pytorch_backend.py`
- `backend/backends/qwen_optimizations.py`
- `backend/benchmarks/__init__.py`
- `backend/benchmarks/phase0.py`
- `backend/benchmarks/phase0_corpus.json`
- `backend/benchmarks/phase1.py`
- `backend/benchmarks/README.md`
- `backend/requirements-rocm.txt`
- `backend/tests/test_phase0_benchmark.py`
- `backend/tests/test_phase1_benchmark.py`
- `backend/tests/test_rocm_requirements.py`
- `CLAUDE.md`
- `HANDSOFF.md`
- `Handsoff-Phase1.MD`
- `Changelog_Fork.MD`
- `justfile`
- `scripts/setup-rocm-linux.sh`
- `scripts/setup-rocm-windows.ps1`

Local-only metadata update, intentionally ignored and never committed:
`test data/manifest.local.json`.
