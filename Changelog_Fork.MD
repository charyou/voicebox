# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 5 — 2026-08-10 — CodePredictor graph spike

### Changes

- Inspected `faster-qwen3-tts` at commit `a70afc0` and confirmed coverage of
  1.7B Base full-ICL cloning as well as CustomVoice. Kept its NVIDIA results
  external and unverified, and did not vendor the repository.
- Proved that one real Qwen 1.7B full-ICL CodePredictor residual loop captures
  and replays with Transformers `StaticCache` and legacy CUDAGraph on gfx1201.
  The component microbenchmark measured 138.848 ms upstream versus 19.412 ms
  graphed (7.15×); changed input changed replayed tokens.
- Added an opt-in, Qwen-specific, CodePredictor-only graph implementation with
  lazy scalar shape-keyed capture, fixed buffers, cloned output, capability
  reporting, and RNG-safe whole-request eager fallback. Talker is not captured.
  Graph mode supersedes rather than composes with Fast CodePredictor.
- Completed the 30-request production run. Graph medians were 76.663, 73.742,
  and 72.081 ms/frame with IQR 5.594, 11.247, and 1.882: 2.04×, 2.13×, and
  2.31× over baseline D. Median RTF was below 1.0 in all buckets. All waveform
  checks passed, no fallback occurred, and peak allocated VRAM was 5.330 GiB.
- Completed a 100-generation fixed-shape soak: 67.953 median ms/frame, 7.30%
  maximum deviation, one capture, no fallback, and zero steady allocated or
  reserved-memory growth.
- Ran segmented ASR. Short and medium comparisons passed, but long median WER
  regressed from 0.0430 to 0.0526, outside the 5% gate. Graph mode remains
  opt-in pending blind listening and StaticCache/RNG/sampling isolation.
- Deferred the 2/4/6/8 batching sweep so a second semantic change does not
  obscure the graph quality result. Recorded that batching is long-form-only,
  full-text, and does not improve TTFA or streaming.
- Passed one Chatterbox waveform smoke in both environments. Cold `n=1` walls
  were 28.126 s on ROCm 7.2.1 and 48.268 s on ROCm 7.14; these are correctness
  smokes only.
- Final Ruff and diff checks passed. Focused validation passed `27` tests on
  ROCm 7.14 and `22` tests in each runtime; the practical broad suite reported
  `183 passed, 7 skipped, 2` unchanged pre-existing failures.
- Added the compatibility ledger, layer tags, upstream-readiness assessment,
  successor-model harness assessment, RTF convention warning, and zero-context
  exact continuation.

### Files changed

- `AGENTS.md`
- `CLAUDE.md`
- `COMPATIBILITY-LEDGER.md`
- `ROADMAP-STATUS.md`
- `ROCM-714-EVALUATION.md`
- `HANDSOFF.md`
- `Changelog_Fork.MD`
- `backend/backends/qwen_predictor_graph.py`
- `backend/backends/qwen_optimizations.py`
- `backend/benchmarks/phase0.py`
- `backend/benchmarks/README.md`
- `backend/tests/test_phase1_benchmark.py`

## Session 4 — 2026-08-03 — Diagnose before optimization

### Changes

- Repaired the benchmark comparison contract: primary ms/generated acoustic
  frame, frame counts on every request, at least ten observations per compared
  bucket, median/Q1/Q3/IQR, secondary wall/RTF, bucket selection, and
  per-request JSONL checkpointing.
- Added opt-in Qwen loop diagnostics with HIP event spans around AR,
  CodePredictor, and all 15 residual codebook forwards, plus host completion
  poll counts and explicit profiler limitations. Exact kernel counts remain
  unavailable on native Windows.
- Recorded a valid 30-request ROCm 7.14 Qwen baseline: median 156.140,
  156.882, and 166.393 ms/frame across the exact production buckets.
- Fixed the long-form quality evaluator by segmenting Whisper input. The old
  0.594 long WER was one-window ASR truncation, not a generation defect; the
  valid long baseline has median WER 0.043 with no loop or tail-drop flags.
  Added pause data/plot, expected duration/frame ratios, repeated n-gram, and
  final-segment diagnostics.
- Found 15 serial Python residual layers at roughly 6.7–7.1 ms each; their HIP
  spans cover 90–91% of CodePredictor wall. Because those spans also contain
  launch gaps, compute/memory/launch classification remains unresolved and
  graph work stays blocked. HIP spans are not mislabeled as GPU busy time.
- Verified that installed qwen-tts supports padded batch AR decode and per-row
  EOS. A benchmark-local two-chunk long batch measured 119.149 ms/frame versus
  166.393 unchunked (1.40×), with median WER 0.040 and no automated loop/tail
  flags. Human crossfade/prosody listening remains open.
- Found the existing serial chunk path unsafe for this workload: one request
  ran away to 677 seconds of audio and about 29 minutes of unusable generation.
- Measured two concurrent model processes: aggregate throughput scaled 1.63×,
  proving reclaimable interleaving while also showing sublinear device
  contention. Batching now precedes graph work; no optimization or graph code
  was written.
- Kept Chatterbox held until its `n=1` attribution is replaced by medians and
  retained the UI/product block until a stable cross-bucket 2× passes quality.

### Files changed

- `AGENTS.md`
- `CLAUDE.md`
- `ROADMAP-STATUS.md`
- `ROCM-714-EVALUATION.md`
- `HANDSOFF.md`
- `Changelog_Fork.MD`
- `backend/benchmarks/phase0.py`
- `backend/benchmarks/phase1.py`
- `backend/benchmarks/README.md`
- `backend/tests/test_phase0_benchmark.py`
- `backend/tests/test_phase1_benchmark.py`

## Session 3 — 2026-08-03 — Production workload and ROCm 7.14 evaluation

### Changes

- Moved all Linux tests and Linux-specific engineering to an explicit,
  recoverable backlog. Windows is the active qualification target; portable
  capability gates and the existing Linux setup work are retained for later
  backporting.
- Added a production workload to the standalone harness: 100–1500-character
  exact buckets, new text and deterministic seed every request, rotating local
  MP3+transcript references of different durations, and per-request cold
  reference preparation.
- Added synchronized seven-stage reporting for cold start/ROCm warmup, text,
  reference decode/encode, AR prefill, AR decode including MTP, waveform
  reconstruction, and post/I/O/framework overhead. Records state 12 Hz and
  keep real TTFB null because the engines return complete waveforms.
- Added an opt-in Qwen dtype switch for matched BF16/FP16 experiments while
  preserving BF16 by default and FP32 on CPU.
- Measured Qwen production attribution on ROCm 7.14: AR decode including
  MTP/CodePredictor consumed 95.3–97.7% across all three buckets. CodePredictor
  alone remained the largest target.
- Measured realistic 7.14 versus 7.2.1 Qwen shape sweeps. 7.14 improved
  normalized throughput by 19.4%, 148.5%, and 47.3%, largely by avoiding large
  changing-shape codec stalls. These are single observations, not a stable 2×
  product claim.
- Rejected eager attention (22–34% lower normalized throughput) and blanket
  FP16 (mixed throughput, long-input wall/memory regression). Fixed Whisper
  quality was similar, but long-form WER was poor in both dtypes.
- Tested new 7.14/PyTorch 2.12 paths: legacy CUDAGraph passes; accelerator
  Graph fails; compile is blocked by missing Triton; profiler has zero GPU
  events; expandable segments pass only a smoke; 2:4 FP16 sparsity crashes in
  `torch_hip.dll` and is blacklisted.
- Measured Chatterbox production attribution on 7.2.1. T3 dominates short
  input, while S3Gen dominates 400–1500 characters at about 60%; reference
  conditioning remains below 1%.
- Documented ranked high-leverage options and kept the new UI blocked. Existing
  profiles/queue are reusable, but stable backend speedup is below 2× and no
  engine-scoped runtime dispatcher exists.
- Final focused validation passed in both runtimes (`22 passed` each). Ruff and
  `git diff --check` passed. The practical broad suite reported `178 passed, 7
  skipped, 2` unchanged pre-existing failures.

### Files changed

- `AGENTS.md`
- `CLAUDE.md`
- `ROADMAP.md`
- `ROADMAP-STATUS.md`
- `ROCM-714-EVALUATION.md`
- `HANDSOFF.md`
- `Changelog_Fork.md`
- `backend/backends/pytorch_backend.py`
- `backend/benchmarks/phase0.py`
- `backend/benchmarks/phase0_corpus.json`
- `backend/benchmarks/phase1.py`
- `backend/benchmarks/README.md`
- `backend/tests/test_phase0_benchmark.py`

## Session 2 — 2026-08-03 — Roadmap audit and Phase-2 prompt cache

Imported the canonical roadmap/status structure and fixed the Qwen 0.1.1
prompt cache with bounded, threadsafe live residency, secure disk round-trips,
key memoization, diagnostics, and unload invalidation. Real ROCm prompt reuse
and both local runtimes were validated.

Files changed: `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`,
`ROADMAP-STATUS.md`, `HANDSOFF.md`, `Handsoff-Phase1.MD`,
`Changelog_Fork.MD`, `backend/utils/cache.py`,
`backend/backends/pytorch_backend.py`, `backend/benchmarks/phase0.py`,
`backend/benchmarks/README.md`, and `backend/tests/test_voice_prompt_cache.py`.

## Session 1 — 2026-07-30 — AMD/ROCm Phase 1

### Changes

- Added the opt-in, guarded, RNG-preserving Fast CodePredictor path with eager
  request fallback. It retained bit-identical Tiny output, measured 13.4%
  faster on Tiny and 7.9% faster on the stable Short series, and showed no
  fallback or steady-VRAM growth in qualification.
- Added Phase-1 Whisper/blind/voice-switch tooling and recorded the completed
  human blind gate. Rejected aligned Torch 2.11/ROCm 7.14 for Chatterbox because
  its T3 regression remained.
- Included the prior Phase-0 harness, ROCm 7.14 modular setup, tests, and
  repository contracts in the aggregate backup branch.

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
