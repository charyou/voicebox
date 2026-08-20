# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 12 — 2026-08-12 — Durable Podcast jobs and remix workspace

### Changes

- Added atomic backend Podcast job snapshots keyed by `batch_id`, preserving
  the exact production matrix, B-size/mode, mix settings, replacement takes,
  and immutable export revisions independently of browser drafts.
- Podcast now reopens an active/selected job by default; History opens any
  Podcast into the same editable matrix with progress, aggregate RTF, cancel,
  bundle export, and constrained export-folder access.
- Added Crossfade-only re-export from existing turn WAVs, exact Repeat through
  generation versioning, and edited per-line Rerender through the shared serial
  GPU queue while preserving prior generation IDs.
- Added explicit legacy-job reconstruction. Authoritative generation fields
  are restored; unavailable historical speaker labels/pauses are visibly
  marked as inferred rather than fabricated.
- Fixed a Studio crash caused by throwing validation inside a replayable React
  functional state updater and recorded purity as a project contract. Error
  responses are now read once before JSON parsing, avoiding consumed-body
  failures during the supervisor's intentional restart interval.
- Waited for the live 282-turn job to finish 282/282 before gracefully
  restarting. In-app browser QA reopened the matrix, verified RTF 1.898 and
  navigation resume, and found no frontend warnings/errors.
- Validation passed 13 focused API tests, TypeScript, scoped Ruff, and a Vite
  multi-entry build to a temporary output directory.

### Files changed

- `backend/services/podcast_jobs.py`, `backend/models.py`,
  `backend/routes/studio.py`, `backend/tests/test_studio_api.py`
- `app/src/studio/{api,pages,types}.ts*`, `app/src/studio/studio.css`
- `AGENTS.md`, `CLAUDE.md`, `tools/studio/HANDOFF.md`, `HANDSOFF.md`,
  `ROADMAP-STATUS.md`, `Changelog_Fork.MD`

## Session 11 — 2026-08-12 — Podcast finishing and voice maintenance

### Changes

- Fixed stale Podcast render identity after script/cast edits by invalidating
  prepared rows, batch/job IDs, and generation IDs, and by preventing forward
  stepper jumps into old output.
- Clustered History rows into Podcast jobs and added aggregate throughput RTF
  from deduplicated tensor-batch inference wall over total generated duration.
- Added Off/Normal/Dynamic/Advanced Podcast transition presets, equal-power/
  S-curve/linear fades, line-length-aware overlaps, and negative-pause
  interruption cutoffs. Export manifests record the applied transitions.
- Added optional FFmpeg-gated MP3 alongside the existing WAV/turn/transcript/
  manifest bundle.
- Added editing for cloned profiles and their samples: metadata, exact
  transcript, playback/download, replacement, additional samples, and explicit
  mono conversion. Audio mutations keep backups and invalidate voice caches.
- Replaced the small Podcast prompt with a structured writer's-room handoff,
  format presets, and reusable podcast-series contracts stored independently
  from local voice casting.
- Diagnosed the live runtime as one real ROCm backend/model owner; B4 uses one
  resident model with four tensor rows, not duplicate models. Graceful restart
  returned with a new healthy model-unloaded backend PID.
- Validation passed 32 focused tests, TypeScript checking, Vite build, scoped
  Ruff, live API checks, and interaction/reload/Full-HD browser QA. No model
  generation or new performance benchmark was run.

### Files changed

- `app/src/studio/{api,pages,podcast,types}.ts*`, `app/src/studio/studio.css`
- `backend/models.py`, `backend/routes/{generations,profiles,studio}.py`,
  `backend/services/profiles.py`, `backend/tests/test_studio_api.py`
- `tools/studio/HANDOFF.md`, `HANDSOFF.md`, `ROADMAP-STATUS.md`,
  `Changelog_Fork.MD`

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

Added safe B1/B2/B4 padded Qwen batching behind one resident model and serial
GPU slot, the first four-speaker Podcast flow, accurate serving telemetry, and
the cache-parity diagnosis that keeps Graph research-only. The bounded screen
measured B4 at 2.77x aggregate throughput with all retained waveform checks
passing; broader varied-voice and long-form listening remained open.

### Files changed

- Qwen batching/backend/telemetry, Podcast Studio, parity/ASR/benchmark tools,
  focused tests, and project handoff/evaluation documents.

## Session 8 — 2026-08-10 — Standalone Gradio studio

- Added the first standalone HTTP-only Studio with loopback ROCm backend
  auto-start, saved profiles/history, single generation, blind A/B, templated
  batch workflow, live runtime/performance telemetry, retry/cancel/flagging,
  and manifest export. It reused the shared backend queue and never loaded a
  second model. Validation passed 28 focused tests plus scoped static checks.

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
