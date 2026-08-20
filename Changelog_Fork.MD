# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 14 — 2026-08-20 — Studio Priority A compatibility contracts

### Changes

- Added the schema-v1 `GET /studio/capabilities` fork endpoint and a single
  baseline/enhanced client adapter. A 404 falls back through read-only health
  and exact OpenAPI path/method probes; no vendor, GPU, or version heuristic is
  used and true audio streaming remains false.
- Added truthful Disconnected/Baseline/Enhanced UI states. Baseline retains
  core Create/history/profiles and safely queues Batch/Podcast rows through
  ordered scalar `/generate`; fork-only runtime, tensor, durable Podcast,
  research, and sample-audio actions are hidden or disabled. Enhanced retains
  the existing full flow.
- Added runtime-validated schema-v1 contracts and migration for Format Preset,
  Series Bible, Guest Dossier, Episode Brief, Writer Handoff, Imported Script,
  and Durable Job Snapshot. Editorial contracts exclude local profile IDs and
  machine paths; guided/exploratory modes require topic selection before the
  writer handoff.
- Versioned existing backend Podcast snapshots and migrated absolute export
  paths to portable artifact names. Existing parser/row types remain the one
  script domain.
- Added short Node contract tests and backend capability/snapshot tests. Seven
  Node and fifteen Python tests passed; TypeScript and an alternate-output
  production build passed. The required global lint remains red on pre-existing
  repository diagnostics, so the optional MCP scaffold was not started. No GPU
  or performance work ran.

### Files changed

- `app/src/studio/{App,api,pages,podcast,podcastContracts,types}.ts*`,
  `app/tests/studio-contracts.test.mjs`, `app/package.json`
- `backend/models.py`, `backend/routes/studio.py`,
  `backend/services/podcast_jobs.py`, `backend/tests/test_studio_api.py`
- `tools/studio/{SEPARATION-RELEASE-MCP-PLAN,HANDOFF}.md`, `HANDSOFF.md`,
  `Changelog_Fork.MD`

## Session 13 — 2026-08-20 — Studio separation and Podcast MCP plan

### Changes

- Documented a strict boundary between the Voicebox model server, the React
  Studio, and an optional loopback Studio companion that remains HTTP-only.
- Audited present Studio calls into stock versus fork-only API capabilities and
  defined baseline/enhanced compatibility with graceful serial Podcast
  fallbacks.
- Defined release gates for a focused branch first and a possible standalone
  GitHub repository later, including MIT attribution and third-party license
  checks.
- Specified a Podcast MCP workflow based on reusable series bibles, per-episode
  guests/topics, a one-call portable writer handoff, validated script import,
  explicit production casting, and durable render/remix/export jobs.
- Prioritized capability negotiation, versioned Podcast schemas, mock contract
  tests, and a read-only MCP adapter before any additional GPU-backed work.

### Files changed

- `tools/studio/SEPARATION-RELEASE-MCP-PLAN.md`
- `tools/studio/NEXT-SESSION-PROMPT.md`
- `tools/studio/{README,HANDOFF}.md`
- `HANDSOFF.md`, `Changelog_Fork.MD`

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

Fixed stale Podcast cast/output identity, added clustered job history and
correct aggregate RTF, introduced deterministic transition/remix presets plus
optional MP3, and added recoverable sample maintenance. The structured
writer's-room prompt kept editorial identity separate from local casting.
Focused tests, TypeScript, build, Ruff, live API, restart, responsive browser,
and reload QA passed; no new performance benchmark ran. Files: Studio
API/pages/podcast/types/CSS, Podcast/profile backend models/routes/services and
tests, plus Studio/project handoff/status documentation.

## Session 10 — 2026-08-12 — Professional workflow-first Studio

Added the workflow-first React/Vite Studio, Podcast editorial/production split,
durable batch identity, Podcast export, responsive shell, and token-protected
loopback backend supervision. The Studio remained an HTTP-only client and the
legacy Gradio UI became opt-in. Focused tests, TypeScript, Ruff, builds, browser
breakpoints, stopped-port autostart, and manual restart/reconnect passed; no new
model benchmark was run.

### Files changed

- `app/studio.html`, `app/src/studio/*`, `app/vite.config.ts`
- `tools/studio/*`, generation/history persistence and routes,
  `backend/routes/studio.py`, focused tests, and handoff/status documentation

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
