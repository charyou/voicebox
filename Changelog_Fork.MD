# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 10 — 2026-08-12 — Professional workflow-first Studio

### Changes

- Replaced the default Gradio Studio surface with a React/Vite application on
  the repository's existing React, Tailwind, Radix, Lucide, Framer Motion, and
  Zustand stack. The Python command remains the launcher and the legacy Gradio
  screen is opt-in.
- Added a responsive Windows-first shell with Create, Podcast, Batch, Research,
  Voices, and History workspaces, global backend activity, and all-time stats.
  Advanced/debug controls use progressive disclosure.
- Split Podcast into an independent editorial prompt brief and four production
  steps: import script, map detected speakers to profiles/default languages,
  review the render plan, then render/resume/export. Per-row script language
  overrides the mapped speaker default.
- Persisted batch identity and order in generation history, added batch restore
  and recent-job endpoints, and raised the bounded request maximum from 200 to
  500 so the reported 215-turn script is accepted.
- Added a backend podcast composer that validates completed rows and exports a
  master WAV, individual turns, transcript CSV, and manifest ZIP.
- Expanded Research with independent batching/chunking selection, documented
  recipe cards, and speed/risk/claim boundaries. B6/B8 are available only as
  explicit unmeasured experiments; B4 remains the largest qualified size.
- Browser QA exercised prompt/production separation, speaker detection,
  reload persistence, global stats, and 1920/1280/900/700-pixel layouts. The
  exact Python launcher was separately tested from a verified stopped backend.
- Added a token-protected loopback supervisor outside FastAPI so Studio can
  auto-start a missing backend and expose manual start/restart while `/api` is
  unavailable. Restart requests graceful shutdown and then reuses the preferred
  ROCm discovery order. Fixed compatible-Python pywin32/Torch DLL paths and
  rejected web-only Python runtimes that cannot import Torch.
- Made cold backend startup asynchronous so the Studio shell appears
  immediately, serialized lifecycle actions, and prevented health polling from
  racing automatic recovery against a manual restart. Browser QA confirmed an
  explicit restart state and reconnect to a new healthy backend PID.
- Validation passed 36 focused tests, scoped Ruff, TypeScript checking, and a
  Vite multi-entry production build. No model generation or new benchmark was
  run.

### Files changed

- `app/studio.html`, `app/src/studio/*`, `app/vite.config.ts`
- `tools/studio/app.py`, `tools/studio/README.md`, `tools/studio/UX.md`,
  `tools/studio/HANDOFF.md`
- generation/history ORM, migrations, Pydantic models, routes/services, focused
  tests, and `backend/routes/studio.py`
- `HANDSOFF.md`, `ROADMAP-STATUS.md`, `Changelog_Fork.MD`

## Session 9 — 2026-08-11 — Safe Qwen batching and Podcast Studio

### Changes

- Added real Qwen padded tensor batching at B1/B2/B4 behind one resident model
  and the existing serial GPU slot. Mixed prepared voices are supported,
  compatible rows can be length-sorted, and per-row WAV/history results retain
  original request order.
- Added a bounded batch screen and ASR companion. The 13-request maximum run
  completed in about 2.5 minutes: B1/B2/B4 measured
  169.376/94.182/62.844 ms/generated frame, yielding 1.78x and 2.77x aggregate
  throughput gains; B4 inference RTF was 0.786. All 12 retained waveform checks
  passed and no catastrophic ASR omission appeared.
- Built a clean four-speaker Podcast Studio with host/role/voice setup, CSV or
  speaker-labelled input, oversized-turn chunking, original-order WAV
  stitching, transcript/manifest ZIP, and a copyable LLM prompt derived from
  the current topic, length, tone and speaker configuration. Podcast work has
  a hard 20-minute cancellation deadline.
- Added independent live runtime polling and corrected it to report the actual
  model tensor device, serving PID, Torch/HIP and PyTorch VRAM. Browser testing
  exercised a real mixed-voice B2+B1 Podcast render without a second model.
- Added a semantic-health hook with RNG-restored whole-request upstream retry.
  The cheap duration guard catches obvious truncation/runaway only: both known
  graph WER-0.960 omissions had normal duration ratios, so graph remains
  research-only.
- Added a seed-42 CodePredictor parity harness. Graph replay was exact against
  an eager `StaticCache` twin; divergence starts when replacing upstream
  `DynamicCache`, at residual codebook 1. This redirects the graph investigation
  from replay/buffer state to cache semantics.
- Tested native masked SDPA `enable_gqa=True` and rejected it after a 2.3x-4.2x
  slowdown versus repeat-KV SDPA. Retained BF16 + existing masked attention.
- Kept full ICL cloning as the default, skipped a new Talker-only graph mode,
  and rejected a custom C++ mini-library flight because the measured leverage
  is in GPU autoregressive execution/batching rather than CPU adapter work.

### Files changed

- `AGENTS.md`, `CLAUDE.md`, `HANDSOFF.md`, `ROADMAP-STATUS.md`,
  `ROCM-714-EVALUATION.md`, `COMPATIBILITY-LEDGER.md`, `Changelog_Fork.MD`
- Qwen backend/optimization/graph adapter, batch API models/routes/services,
  runtime health route, and focused tests
- `backend/benchmarks/qwen_predictor_parity.py`, `qwen_gqa.py`,
  `qwen_batch_screen.py`, and `qwen_batch_asr_screen.py`
- `tools/studio/app.py`

## Session 8 — 2026-08-10 — Standalone Gradio studio

### Changes

- Added `tools/studio/app.py`, a no-compile Gradio 6 dev tool that uses only
  HTTP against the existing FastAPI backend. It reuses saved profiles, history,
  audio routes, retry/cancel operations, and the shared serial GPU queue; no
  second model, engine import, store, database, or migration path exists in the
  studio.
- Added loopback-only backend auto-start in a separate child process. It reuses
  an already-running API, prefers ROCm and working Python launchers, identifies
  the bundled CPU server as a last fallback, preserves the existing Voicebox
  data directory, logs startup failures, and shuts down its own child on exit.
- Reworked the Gradio UX around an explicit three-step flow: choose/create a
  voice, understand/select a mode, then generate and inspect. Mode cards include
  measured speed references and qualification warnings; custom voice creation
  and additional samples use existing profile HTTP routes with exact
  transcripts.
- Added a live generation monitor separating expected from measured speed,
  showing queue/model-load/inference state, elapsed time, scalar-vs-model
  batching status, backend/device/model state, and live VRAM. Added the nullable
  `/health/runtime` metric route; GPU busy percentage reports the concrete
  missing-provider reason instead of being guessed.
- Added single-request research controls with exact frames, ms/frame, RTF,
  requested/selected mode, categorized semantic-health/eager-fallback/device
  events, inline playback, and shared reproducibility flags.
- Mirrored randomized blind A/B semantics with independent execution and
  playback order and no mode/event-detail leak before reveal.
- Added named-placeholder expansion from pasted list, CSV, or manual rows;
  preview and evidence-based time estimates; all-row queue progress; cancel;
  failed-only retry; per-row health state; and ZIP plus all-row manifest export.
- Persisted nullable request performance telemetry on existing generation rows,
  exposed it through status/history, and added the server-side shared flag
  endpoint writing `data/flagged-outputs.jsonl`.
- Recorded templated generation as the first real use case for deferred cross-
  request batching. The studio currently queues scalar requests and leaves the
  graph-quality batching block intact.
- Validation passed 28 focused tests, scoped Ruff, TypeScript checking, Python
  compilation/diff checks, and construction of the 56-component Gradio Blocks
  tree. A separate-process ROCm 7.14 auto-start reached a healthy loopback API
  and shut down cleanly; no model was loaded, generation run, or performance
  claim made.

### Files changed

- `tools/studio/app.py`, `tools/studio/requirements.txt`,
  `tools/studio/README.md`
- generation backend adapter/service/API/ORM/migration/Pydantic/history files
  and `app/src/lib/api/types.ts`
- `backend/tests/test_studio_api.py`,
  `backend/tests/test_studio_helpers.py`, `backend/tests/test_generation_ui.py`
- `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`, `ROADMAP-STATUS.md`,
  `COMPATIBILITY-LEDGER.md`, `HANDSOFF.md`, `Changelog_Fork.MD`

## Session 7 — 2026-08-10 — Graph state hygiene and test UI

Reconstructed the hardware timeline, corrected contaminated Talker arithmetic,
added permanent graph-state guards, and rejected graph promotion after two
100-request soaks reproduced severe semantic omissions. Restored upstream as
the safe default and added the first persistent test UI plus paired quality
reporting. Changes covered the AMD handoff/evaluation documents, Qwen graph
implementations, benchmark tooling, generation API/database/tests, and the
original generation UI.

## Session 6 — 2026-08-10 — WER resolution and Talker capture

Added paired WER/CER distribution reporting, rejected a separate graph RNG
reset after repeated WER-0.960 omissions, and built the research-only Talker
`full-graph` mechanism. It measured 3.91x-4.28x over baseline but failed reused-
state quality/capacity diagnostics, so upstream sampling and safe fallback were
retained. Changed the graph backends/benchmarks/tests and the performance
handoff/status/ledger documents.

## Session 5 — 2026-08-10 — CodePredictor graph spike

Proved real Qwen 1.7B CodePredictor StaticCache/CUDAGraph replay on gfx1201,
measured the 7.15× component and 2.04–2.31× production mechanisms, passed a
fixed-shape soak, and retained graph as research-only after the initial long
quality gate. Added the compatibility ledger and successor-model/upstream
assessment. Files: contracts/status/evaluation/handoff, Qwen predictor graph
and optimization wrapper, Phase-0 benchmark/README, and Phase-1 tests.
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
