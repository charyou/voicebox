# Voicebox (AMD/ROCm fork) + Voicebox Studio — architecture

**State as of 2026-11-13** (branch `feature/voicedesign-studio`). This file
describes what the code does today. Decisions and their rationale live in
[`docs/adr/`](docs/adr/); measurements and negative results in
[`LEARNINGS.md`](LEARNINGS.md); the next action in [`HANDSOFF.md`](HANDSOFF.md).

## Processes

```text
Browser ─ React Studio (app/src/studio, Vite)
   │  /api/*             → Vite proxy → Voicebox server :17493 (FastAPI, one process)
   │  /studio-control/*  → Vite proxy (+ injected token) → Studio companion
   │
Studio companion = tools/studio/app.py supervisor + tools/studio/assist.py
   - starts/restarts a loopback Voicebox server (prefers backend/venv-rocm714)
   - Studio assistant: ChatGPT (Sign in with ChatGPT, Responses API) or the
     server's local LLM; owns all assistant credentials
   - never imports an engine, never owns a model
Voicebox server (backend/) — the only GPU/model owner
   routes → services → backends (engine registry) → qwen-tts / other engines
   SQLite + audio under %APPDATA%\sh.voicebox.app ; HF models under data/models
```

The upstream Tauri app (`app/src` outside `studio/`, `tauri/`) talks to the
same server; Studio and the Tauri UI share `app/package.json` and the Vite
multi-entry build (a known coupling, ADR-0001 step 5).

## Server responsibilities

| Area | Where | Notes |
|---|---|---|
| Engine registry, residency | `backend/backends/__init__.py` | if/elif dispatch (ADR-0001 step 4). Default `single` residency; `qwen` + `qwen_voice_design` may stay co-resident with ≥6 GiB headroom (`VOICEBOX_TTS_CORESIDENCY=0` disables). |
| Qwen engine core | `backend/backends/pytorch_backend.py` (`PyTorchTTSBackend`) | Loading, BF16/SDPA, CodePredictor modes (`upstream`/`fast`/`graph`/`full-graph`) with whole-request eager fallback and duration health check, frame telemetry, padded tensor batching. Checkpoint subclasses override `MODEL_REPOS` and `_synthesize[_batch]`. |
| Qwen Base (clone) | `PyTorchTTSBackend` itself | Owns the prepared-voice prompt cache (`utils/cache.py`). |
| Qwen VoiceDesign | `backends/qwen_voice_design_backend.py` | Subclass; `instruct` per row; no prompt cache. |
| Qwen CustomVoice | `backends/qwen_custom_voice_backend.py` | Still a separate, unoptimized class (not yet on the core). |
| ROCm acceleration | `backends/qwen_optimizations.py`, `qwen_predictor_graph.py`, `qwen_talker_graph.py` | Model-generic over `model.model.talker.code_predictor`; selected per request via `optimization_mode`. |
| Generation pipeline | `services/generation.py`, `services/task_queue.py` | One serial GPU slot. Scalar `run_generation` and `run_qwen_batch_generation(engine=…)`. VoiceDesign takes are never chunked. |
| Profiles | `services/profiles.py`, `routes/profiles.py` | `cloned` / `preset` / `designed`; `origin` JSON provenance; `POST /profiles/from-generation`. |
| Capabilities | `GET /studio/capabilities` (`routes/studio.py`) | Route/build level incl. `voice_design`, `profile_from_generation`; model install state via `/models/status`. |
| Studio-only server routes | `routes/studio.py`, `services/podcast_jobs.py` | Podcast job snapshots, export/remix, MP3, open-folder — slated for the companion (ADR-0001 step 2). |
| Benchmarks | `backend/benchmarks/` | Phase-0/1 harnesses; `voice_design_http` drives the real serving path over HTTP. |

## Voice identity model

| `voice_type` | Meaning | Engines | Stable identity |
|---|---|---|---|
| `cloned` | reference audio + exact transcript | `qwen`, others in `CLONING_ENGINES` | yes |
| `preset` | built-in speaker | `qwen_custom_voice`, `kokoro` | yes |
| `designed` | a text brief (draft) | `qwen_voice_design` only | **no** — every take is a new speaker |

A designed take becomes an identity only by `POST /profiles/from-generation`,
which creates a `cloned` profile (ADR-0002). Studio hides drafts from Create,
Batch and Podcast; they appear in Design and as "Design drafts" in Voices.

## Studio

Workspaces: Create, **Design**, Podcast, Batch, Research, Voices, History, MCP
(`app/src/studio/App.tsx`). Design logic is split into pure domain code
(`voiceDesign.ts`, contract-tested) and the page (`DesignPage.tsx`). All server
access goes through `api.ts`, which negotiates capabilities (enhanced document,
or OpenAPI probe for stock servers) and degrades features instead of failing.
Browser storage holds drafts/preferences only; backend history is
authoritative for takes and jobs.

## User data and backups

`scripts/backup-workspace.ps1` archives source, a full git bundle, unique
ignored repo data and `%APPDATA%\sh.voicebox.app` (SQLite via online-backup
API, secret columns redacted) and verifies every entry. Not covered: browser
localStorage, `%LOCALAPPDATA%\VoiceboxStudio` (encrypted assistant
credentials, intentionally excluded).

## How to maintain this document

- **Purpose:** the current, verifiable architecture and ownership map.
- **Update when:** a responsibility moves, a process/route/engine is added or
  removed, or an ADR migration step lands. Update in the same commit.
- **Not here:** rationale (ADRs), measurements (LEARNINGS.md), task lists or
  session history (HANDSOFF.md, Changelog_Fork.MD), wishes (ROADMAP.md).
- **Stale content:** delete it; git history is the archive.
