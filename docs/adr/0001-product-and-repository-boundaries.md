# ADR-0001: Product and repository boundaries (Studio, Voicebox server, ROCm acceleration)

- **Status:** accepted, 2026-11-13
- **Supersedes:** nothing; refines `tools/studio/SEPARATION-RELEASE-MCP-PLAN.md` (still the detailed release/MCP plan)

## Context

The repository is a full fork of `jamiepine/voicebox` that grew three different
things in one tree:

1. the **Voicebox server** (FastAPI, engines, profiles, history, queue) — mostly
   upstream code;
2. an **AMD/ROCm acceleration layer** (`backend/backends/qwen_optimizations.py`,
   `qwen_*_graph.py`, runtime/venv tooling, `backend/benchmarks/`, evaluation docs);
3. **Voicebox Studio** (`app/src/studio`, `tools/studio/app.py`) — a workflow UI
   that already talks to the server only over HTTP with capability negotiation.

The owner wants Studio to become an independent product and the ROCm work to
stay upstream-near so focused changes can be contributed back.

Evidence checked on 2026-11-13 (code, not docs):

- Studio imports no backend/engine code; all access is `fetch('/api/...')` plus
  the loopback supervisor. Runtime separation already exists.
- Studio still shares `app/package.json`, the Vite multi-entry build and Biome
  config with the upstream Tauri UI; `tools/studio/app.py` (~2,300 lines, incl.
  the legacy Gradio UI) derives venv/binary/data paths from this checkout.
- Studio-only state and composition live **in the server**:
  `backend/routes/studio.py` (Podcast job snapshots, remix/export ZIP, MP3
  derivatives, "open folder") and `backend/services/podcast_jobs.py`.
- Engine dispatch is spread over if/elif chains (`backends/__init__.py` load,
  unload, status, cache checks, factory) — adding VoiceDesign touched 7 sites.
- The documented release gates for a separate Studio repository (stock-server
  smoke, companion extraction, lint gate, license inventory) are not met.

## Decision

1. **Do not split repositories now.** A split today would copy files without a
   working runtime dependency mechanism, freeze moving contracts, and delay
   product work. Instead, enforce the boundaries inside this repository and
   split when the gates below pass (filtered history split, not a fresh copy).
2. **Three logical products with explicit ownership:**

   | Product | Owns | Must not own |
   |---|---|---|
   | Voicebox server (upstream-shaped) | engines and model residency, profiles/samples, generation + history, the serial GPU queue, capability reporting, engine-level batching | workflow drafts, Podcast editorial state, exports/mixing |
   | ROCm acceleration (fork layer) | CodePredictor/Talker modes, graph capture, runtime selection, Windows ROCm environments, benchmarks/qualification | product workflows, Studio state |
   | Voicebox Studio (+ optional companion) | workflow UI, drafts, Podcast briefs/jobs/mixing/export, Studio MCP, supervision of a local server | model loading, inference, a second profile store |

3. **New capabilities go to the layer that owns the concept, independent of
   who needs them first.** VoiceDesign is a server engine plus a generic
   "promote a take to a voice" route (ADR-0002) — upstream material — even
   though Studio is its first consumer. Podcast job snapshots are Studio
   concepts and move out of the server (migration step 2 below).
4. **The only Studio→server dependency is the versioned HTTP contract**
   (`voicebox-http/1` + capability document + `/models/status`). No git
   submodule or source dependency is needed: a stock or fork server is supplied
   separately, exactly like any HTTP backend. Unmodified upstream Voicebox
   components are therefore consumed as a *running service*, which is
   reproducible (versioned server build) and keeps MIT attribution simple.

## Migration path (incremental, each step independently shippable)

1. **Done in this session:** VoiceDesign implemented on the server/core side
   (engine + `/profiles/from-generation`); Studio consumes it via capabilities
   and model registry; the shared Qwen engine core (ADR-0003) removes duplicated
   engine code.
2. Move `backend/routes/studio.py` Podcast job/export/MP3/folder behavior behind
   a loopback **Studio companion** process (HTTP-only, no model), keep the fork
   routes as an enhanced adapter until parity tests pass.
3. Rename `GET /studio/capabilities` to a server-level `GET /capabilities`
   (keep the old path as an alias): it describes server behavior, not Studio.
4. Replace engine if/elif dispatch with one engine-descriptor table (name,
   repos, model sizes, loader, residency group, capabilities). Upstream PR
   candidate.
5. Give Studio its own `package.json`/Vite config under `studio/` and delete the
   legacy Gradio UI from `tools/studio/app.py`.
6. Split: `git filter-repo` Studio + companion into `voicebox-studio`
   (history-preserving, MIT attribution, "unofficial" naming); this fork keeps
   server + ROCm layer, rebased on `upstream/main`, with focused topic branches
   per upstream contribution.

**Split gates:** steps 2–5 done; Studio passes contract tests against baseline
and enhanced mocks; one stock-server Create + serial Podcast smoke; license
inventory; Studio builds without the upstream `app/` package.

## Consequences

- Studio already works against a stock server in baseline mode; enhanced
  features light up only through advertised capabilities.
- Upstream contribution candidates are identifiable by layer: VoiceDesign engine
  + from-generation route + shared Qwen core (server), CodePredictor modes and
  benchmarks (acceleration), each on a fresh topic branch from `upstream/main`.
- Until step 2, Studio-specific server routes remain a known coupling, recorded
  in `COMPATIBILITY-LEDGER.md`.

## How to maintain this document

ADRs are immutable records of a decision. Do not rewrite history here: when the
decision changes, add a new ADR that supersedes this one and update the status
line. Progress on the migration steps belongs in `ARCHITECTURE.md` (current
state) and `HANDSOFF.md` (next action), not here.
