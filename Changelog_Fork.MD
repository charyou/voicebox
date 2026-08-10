# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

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
