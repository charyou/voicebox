# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 7 — 2026-08-10 — Graph state hygiene and test UI

### Changes

- Reconstructed the hardware timeline: genuine WATCHDOG dumps occurred at
  09:56 and 11:03. The older graph 30-run spans the latter at a non-anomalous
  request 27; all N+3-labelled runs are after it. WER re-report bursts at 14:18
  and 18:00 referenced old dumps. Added per-request start/completion records and
  dump-time-aware event filtering.
- Corrected contaminated Talker arithmetic. The qualified combination is
  modeled at 54.657/54.089/52.681 ms/frame, 2.86×/2.90×/3.16× over baseline D,
  RTF about 0.683/0.676/0.659, and only 1.40×/1.36×/1.37× marginal over the CP
  graph. Talker-only is an approximately 1.84× modeled speedup.
- Added permanent graph cache-address, zero-tail, mask-geometry, request-epoch,
  device-sentinel, replay-canary, and finite-output assertions. The crash-free
  Talker request-6 reproducer still reached capacity, eliminating H1–H5 while
  leaving the deeper defect unresolved.
- Ran two 100-request varying-shape CodePredictor graph soaks. Operational
  telemetry was clean, but the audio pass reproduced two one-phrase omissions
  at WER/CER 0.960/0.956; seed 42 reproduced byte-identically fresh. Restored
  upstream as the safe application/backend default and kept graphs explicit.
- Built the test UI: persistent profile/sample/transcript reuse, normal
  `upstream`/`fast`/`graph` selection, persisted and visible fallback/device
  events, safe serial mode reload, and randomized unlabeled matched A/B
  playback with reveal.
- Added exact paired quality reporting to Phase 1. Focused validation passed 49
  tests, scoped Ruff, frontend type-check, and Vite production build.

### Files changed

- `AGENTS.md`, `CLAUDE.md`, `HANDSOFF.md`, `ROADMAP-STATUS.md`,
  `ROCM-714-EVALUATION.md`, `COMPATIBILITY-LEDGER.md`, `Changelog_Fork.MD`
- `backend/backends/qwen_optimizations.py`
- `backend/backends/qwen_predictor_graph.py`
- `backend/backends/qwen_talker_graph.py`
- `backend/benchmarks/phase0.py`, `backend/benchmarks/phase1.py`
- generation API/service/database models and focused tests
- generation form/progress/types plus `BlindABTest.tsx`

## Session 6 — 2026-08-10 — WER resolution and Talker capture

### Changes

- Confirmed that baseline D and CodePredictor graph used exactly the same 30
  text/seed/reference triples. Added WER/CER Q1/Q3/IQR reporting and persisted
  seed/reference identity in quality analyses.
- Reported paired WER deltas. The long distributions overlap substantially and
  split six worse/four better, so the apparent 0.0430 to 0.0526 regression is
  not established. Promoted capability-gated CodePredictor graph to the product
  default while retaining eager whole-request fallback and explicit upstream
  benchmark mode.
- Tested and rejected a separately registered graph-safe CodePredictor
  generator/reset. A 30-request reused process omitted nearly all content on
  requests 1 and 7 at WER 0.960, while exact seed 42 scored 0.080 fresh. The
  previously qualified graph RNG behavior was restored.
- Inspected `faster-qwen3-tts` Talker handling and added research-only
  `full-graph`: eager prefill copied into one 2,048-position `StaticCache`, a
  position-mask table, and one legacy Talker graph. Upstream Talker sampling is
  retained.
- Measured final full-graph medians 39.938/39.372/38.915 ms/frame (IQR
  0.682/0.511/0.222), 3.91×/3.99×/4.28× over baseline D and
  1.92×/1.87×/1.85× over CodePredictor-only. Median RTF was
  0.509/0.497/0.488; all waveform checks passed, captures stayed 1/1,
  fallbacks 0/0, and peak allocation was 5.216 GiB. Because that run included
  the rejected separate generator, it is mechanism evidence rather than a clean
  marginal Talker qualification.
- Rejected full-graph for product use. Long median WER was 0.0994 and one
  reused-graph clip omitted a middle passage at WER 0.424; the exact fresh graph
  scored 0.029. Upstream sampling produced byte-identical 30-clip output, so
  reusable fixed-cache/position state is the remaining defect. With the
  qualified CodePredictor RNG restored, a six-request diagnostic independently
  ran request 6 to Talker's 2,048-position capacity; safe upstream retry
  returned the correct 834-frame output. No 100-run soak or batching was
  stacked onto the failed path.
- Corrected H-AMD-1: the local 7.15× component result versus an external,
  unverified approximately 6.8× wider-path figure is a scope comparison, not a
  hardware verdict.
- Recommended reopening the UI gate without building it. The minimum later UI
  reuses FastAPI routes, persistent uploaded voice profiles, and the serial
  queue with an `upstream`/`fast`/`graph` selector.
- Recorded the shape of a possible `faster-qwen3-tts` CodePredictor contribution;
  no PR, outreach, branch, or vendoring occurred.
- Chatterbox waveform smokes passed in both runtimes. The n=1 walls remain
  correctness observations only; 7.2.1 stays selected.
- Focused validation passed 28 tests in both runtimes and Ruff passed. The
  remaining practical non-slow suite passed 182 with 7 skipped/1 deselected;
  the two unchanged failures and known package-context collection defect were
  explicitly isolated.

### Files changed

- `AGENTS.md`
- `CLAUDE.md`
- `COMPATIBILITY-LEDGER.md`
- `ROADMAP-STATUS.md`
- `ROCM-714-EVALUATION.md`
- `HANDSOFF.md`
- `Changelog_Fork.MD`
- `backend/backends/pytorch_backend.py`
- `backend/backends/qwen_optimizations.py`
- `backend/backends/qwen_predictor_graph.py`
- `backend/backends/qwen_talker_graph.py`
- `backend/benchmarks/phase0.py`
- `backend/benchmarks/phase1.py`
- `backend/benchmarks/README.md`
- `backend/tests/test_phase1_benchmark.py`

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

Established the normalized baseline (156.140/156.882/166.393 ms/frame), fixed
long ASR truncation, added exact-bucket/dispersion/loop diagnostics, identified
the 15-layer serial CodePredictor bottleneck, measured the 1.40× long-only batch
diagnostic and 1.63× two-process aggregate throughput, and recorded the unsafe
677-second serial-chunk runaway. Files: contracts/status/evaluation/handoff,
Phase-0/Phase-1 benchmarks and README, and their focused tests.

## Session 3 — 2026-08-03 — Production workload and ROCm 7.14 evaluation

Moved Linux to a recoverable backlog; added the exact-bucket production
workload, seven-stage synchronized reporting, per-request records, and Qwen
dtype control. Selected ROCm 7.14/BF16/SDPA for Qwen, retained 7.2.1 for
Chatterbox, rejected eager attention and blanket FP16, and recorded native
Windows graph/compiler/profiler/sparsity capability results. Production
attribution identified Qwen AR/MTP and length-dependent Chatterbox T3/S3Gen.

Files changed: `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`, `ROADMAP-STATUS.md`,
`ROCM-714-EVALUATION.md`, `HANDSOFF.md`, `Changelog_Fork.md`,
`backend/backends/pytorch_backend.py`, `backend/benchmarks/phase0.py`,
`backend/benchmarks/phase0_corpus.json`, `backend/benchmarks/phase1.py`,
`backend/benchmarks/README.md`, and `backend/tests/test_phase0_benchmark.py`.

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
