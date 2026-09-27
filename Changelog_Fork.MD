# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 18 — 2026-08-23 — Mixed Studio History and Podcast naming

### Changes

- Replaced the Podcast-first, newest-100 History surface with a single
  chronological job stream. Studio reconstructs Podcast/batch/clip jobs from
  core history `batch_id` values plus its recent-batch and durable Podcast
  metadata; grouping, filtering, search, and incremental core-history loading
  do not require a ROCm/model-server job endpoint. The UI adds visible full job
  IDs with copy actions, type/state chips, month headings, and playback.
- Added production-time Podcast titles with imported-filename/first-line
  fallback, durable inline rename, and a clean “prepare another” path that
  keeps reusable series/format/production preferences but clears episode
  identity, script, cast, and output state. Large historic matrices now have
  turn search, state filters, and 40-row progressive rendering.
- Added capability-gated 192 kbps MP3 derivatives and safe output-folder
  opening for completed standalone generations while retaining WAV downloads.
  Added an explicit `generation_exports` capability flag so an older enhanced
  server never receives MP3/folder controls for routes it lacks.
- Fixed route scroll restoration, profile-aligned Create/Batch language
  defaults, Create output restoration by persisted generation ID, recent Batch
  links into History, and Studio-launcher-only `/` redirection.
- Validation passed: 43 focused backend tests, 12 Studio contract tests,
  TypeScript, scoped Ruff, Python compilation, an alternate-output production
  build, and in-app browser interaction/responsive checks. A live backend
  restart was deliberately skipped because roughly 100 generation rows were
  active; no model, GPU benchmark, push, or PR work ran.

### Files changed

- `app/src/studio/App.tsx`, `api.ts`, `components.tsx`, `history.ts`, `pages.tsx`,
  `types.ts`, `studio.css`, `app/vite.config.ts`,
  `app/tests/studio-contracts.test.mjs`
- `backend/models.py`, `backend/routes/{generations,history,studio}.py`,
  `backend/services/history.py`, `backend/tests/test_studio_api.py`
- `tools/studio/app.py`, `CHANGELOG.md`, `Changelog_Fork.MD`, `HANDSOFF.md`,
  `tools/studio/HANDOFF.md`, `README.md`, and `UX.md`

## Session 17 — 2026-08-21 — Studio MCP setup workspace

### Changes

- Added a seventh Studio workspace for the existing Voicebox Streamable HTTP
  MCP endpoint, including the configured host, port, path, and backend state.
- Added copy-ready Claude Code CLI, Codex TOML, OpenCode JSON, and generic JSON
  presets with distinct per-client binding headers.
- Added a real MCP initialize-handshake connection test, the registered core
  tool summary, official client documentation links, responsive layout, and
  contract coverage for custom backend ports and preset generation.
- Studio contracts, TypeScript checking, scoped lint, and the Vite multi-entry
  production build passed. No model, GPU, generation, benchmark, push, or PR
  work ran.

### Files changed

- `app/src/studio/App.tsx`, `app/src/studio/McpPage.tsx`,
  `app/src/studio/mcpConfig.ts`, `app/src/studio/studio.css`
- `app/src/global.d.ts`, `app/vite.config.ts`,
  `app/tests/studio-contracts.test.mjs`
- `CHANGELOG.md`, `Changelog_Fork.MD`, `tools/studio/HANDOFF.md`,
  `tools/studio/README.md`, `tools/studio/SEPARATION-RELEASE-MCP-PLAN.md`

## Session 16 — 2026-08-21 — Studio cold-start regression and ROCm launch audit

### Changes

- Reproduced the post-`6cbe967` Podcast failure with the backend unavailable:
  `PodcastPage` repeatedly rewrote its persisted draft while capabilities were
  unknown, producing `Maximum update depth exceeded` and an apparent internal
  runtime/blank-screen failure.
- Made capability reconciliation inert during connection startup, idempotent
  once capabilities are known, and reference-preserving when no downgrade is
  required. Existing B-size/mode choices now survive the unknown-capability
  interval.
- Added disconnected, enhanced, baseline-downgrade, and idempotency coverage.
  Nine Studio contract tests, TypeScript checking, a production build, and an
  offline browser cold-start passed without update-depth warnings.
- Repeated the supported launcher test from closed ports with normal AppData
  access. Studio rendered before backend import completed, then selected the
  ROCm 7.14 environment and reported Torch 2.12.0/ROCm 7.14 on the RX 9070 XT.
  Capability, model-load, tensor-batch, and Podcast snapshot writes returned
  successfully. The earlier reported 500s were SQLite `readonly database`
  failures from a Codex-sandboxed test launch, not HIP/ROCm runtime failures.

### Files changed

- `app/src/studio/api.ts`, `app/src/studio/pages.tsx`
- `app/tests/studio-contracts.test.mjs`
- `CHANGELOG.md`, `Changelog_Fork.MD`, `HANDSOFF.md`,
  `tools/studio/HANDOFF.md`

## Session 15 — 2026-08-20 — Studio packaging and documentation audit

Confirmed Studio's HTTP-only runtime boundary without claiming independent
packaging, defined the companion-first ownership split, bound material work to
durable documentation/release-note gates, and recorded local-ref facts without
inventing fresh remote state. Files: `AGENTS.md`, `CLAUDE.md`, `HANDSOFF.md`,
`CHANGELOG.md`, `Changelog_Fork.MD`, and Studio planning/handoff documents.

## Session 14 — 2026-08-20 — Studio Priority A compatibility contracts

Added capability-driven baseline/enhanced Studio adapters, portable schema-v1
Podcast contracts and migrations, truthful fallback workflows, and focused
frontend/backend coverage without GPU or performance work.

Files: `app/src/studio`, `app/tests/studio-contracts.test.mjs`,
`backend/{models.py,routes/studio.py,services/podcast_jobs.py}`, Studio backend
tests, and the Studio planning/handoff documentation.

## Session 13 — 2026-08-20 — Studio separation and Podcast MCP plan

- Defined the Voicebox server, React Studio, and optional HTTP-only companion
  ownership boundary; mapped baseline/enhanced compatibility and the future
  Podcast MCP flow.
- Changed `tools/studio/{SEPARATION-RELEASE-MCP-PLAN,NEXT-SESSION-PROMPT,
  README,HANDOFF}.md`, `HANDSOFF.md`, and `Changelog_Fork.MD`.

## Session 12 — 2026-08-12 — Durable Podcast jobs and remix workspace

Added atomic Podcast job snapshots, reopen/cancel/remix/export and queued
replacement takes without mutating original rows. Legacy reconstruction labels
unknown fields instead of inventing them, and React updater/error parsing fixes
prevent replay/restart crashes. Focused API, TypeScript, Ruff, build, live-job
completion and browser resume checks passed. Files: Podcast backend
models/routes/services/tests, Studio API/pages/types/CSS, and project/Studio
handoff and status documents.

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

Added the guarded, RNG-preserving Fast CodePredictor with eager fallback plus
Phase-1 Whisper/blind/voice-switch tooling, and rejected the aligned ROCm 7.14
Chatterbox stack after its T3 regression remained. The aggregate branch also
received the Phase-0 harness, modular ROCm setup, focused tests, repository
contracts, and Windows/Linux setup scripts. Local reference metadata remained
ignored and uncommitted.
