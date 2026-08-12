# Voicebox Studio deep-dive handoff

**Updated:** 2026-08-12  
**Scope:** `tools/studio`, `app/src/studio`, and the small persisted/backend API
surface required by Studio.  
**Launch command:** `python tools/studio/app.py`

This document explains why the current Studio is structured as it is. Read it
before changing Studio UX, workflow boundaries, persistence, or backend
supervision. Performance evidence remains governed by `AGENTS.md` and
`ROADMAP-STATUS.md`.

## Product intent

Studio is an internal development application, but it must behave like a
credible customer product. Its purpose is to exercise the real Voicebox
backend without exposing backend implementation detail as the primary
information architecture.

The design target is a reduced, workflow-led application in the general class
of OpenAI or ElevenLabs tools:

- one obvious next action;
- only relevant controls visible at the current step;
- safe defaults before experimental controls;
- persistent jobs and global observability;
- enough technical evidence to make research decisions, without making every
  screen look like a debug form;
- Windows/full-HD first, with responsive behavior rather than a fixed desktop
  canvas.

The React Studio is the default. The former Gradio UI remains temporarily
available through `VOICEBOX_STUDIO_LEGACY_GRADIO=1`, but it is not the product
surface and should not drive new UX decisions.

## Information architecture

The persistent shell contains six workspaces:

1. **Create** — focused single-voice synthesis. The safe path is visible;
   chunking, seed, normalization, and research modes are disclosed only under
   Advanced controls.
2. **Podcast** — an editorial handoff and a separate production workflow.
3. **Batch** — deterministic template expansion and explicit throughput work.
4. **Research** — evidence-labelled configuration composition, not a generic
   bag of toggles.
5. **Voices** — persistent cloned profiles and exact-transcript samples.
6. **History** — durable output inspection, retry, flagging, and download.

Two controls are global because their relevance does not depend on the current
workspace:

- the bottom activity dock combines live task state with persisted generating
  history rows;
- the top-right all-time statistics modal reads backend history totals.

The backend connection chip is interactive. It opens the backend control modal
instead of permanently occupying the interface with operational controls.

## Podcast reasoning and logical flow

The old workflow incorrectly coupled an LLM writing prompt to local voice
profiles. That made the exported prompt environment-specific and forced users
to reconstruct names and settings after the script returned.

The new design treats editorial identity and production casting as separate
domains:

```text
Editorial brief
  topic + length + tone + speaker identities/roles
  -> portable LLM prompt (no local profile IDs)

Returned script
  CSV or [Speaker]: labelled text
  -> detect the cast from the script
  -> map each detected speaker to a local voice profile
  -> choose a default language per speaker
  -> let an optional row language override that default
  -> sentence-split oversized turns
  -> review batch/mode risk
  -> render through the shared backend
  -> resume from persisted batch rows
  -> export master WAV + turns + transcript + manifest
```

Production has four explicit steps:

1. **Import script.** The script owns speaker names, order, text, optional
   `pause_ms`, and optional row `language`.
2. **Map voices.** Every detected speaker gets a local profile and a default
   language. This mapping is deliberately not embedded into the portable
   script.
3. **Review.** Show turn/chunk/speaker counts and the selected batch/mode risk
   before spending GPU time.
4. **Render.** Show persisted progress, resume/recent jobs, cancellation, and
   export. Do not return the user to setup while a job is running.

The browser persists editorial text, imported script, detected cast, mappings,
current step, batch ID, and generation IDs. Backend history is authoritative
for generation status. `batch_id` plus `batch_index` allows the browser to
reconstruct the exact job after reload; local storage never fabricates a
completed backend state.

The API accepts up to 500 render rows. The reported 215-turn Podcast failed
because the former request model stopped at 200 even though execution was
already internally bounded. Rows are now accepted once and executed in groups
of the chosen tensor batch size.

## Batching, chunking, and evidence labels

Batching and chunking solve different problems and remain independently
selectable:

- batching groups complete compatible rows for aggregate throughput;
- chunking splits long text and changes splice/prosody risk;
- neither creates streaming or real time-to-first-audio;
- published speedups are never multiplied when options are combined.

B1/B2/B4 are exposed as the measured family. B4 is the largest qualified
configuration, not a proven model maximum. B6/B8 are deliberately available
for experiments but labelled unmeasured. Graph remains research-only with a
critical warning because severe semantic omissions reproduced despite clean
waveform and operational checks.

Research recipe cards cite the actual evidence boundary:

- safe upstream baseline: 156–166 ms/generated frame;
- B4 bounded same-voice screen: 2.77× aggregate throughput;
- two-chunk long diagnostic: 1.40×, with splice/prosody listening open;
- CodePredictor graph: 2.04–2.31× mechanism evidence, known severe omissions.

## State and resume model

There are three distinct state layers:

| Layer | Owns | Why |
|---|---|---|
| Browser local storage | drafts, editor text, current workflow step, selected mapping | fast UX continuity; safe to reconstruct |
| SQLite/history API | generation status, batch identity/order, audio paths, telemetry | durable source of truth across browser and Studio restarts |
| In-process task manager | currently active scalar tasks | live operational detail only; not sufficient for batch resume |

The global activity dock therefore merges `/tasks/active` with history rows in
`loading_model` or `generating`. Relying only on `/tasks/active` hides model
batch work because batch rows are persisted but are not represented as normal
scalar generation tasks.

## Backend supervision

Studio must remain usable when the API is absent. This cannot be implemented by
an endpoint on the absent API, so the Python launcher owns a second, minimal
control plane:

```text
Browser
  /api/*             -> Vite proxy -> Voicebox FastAPI :17493
  /studio-control/*  -> Vite proxy -> Python supervisor on an ephemeral port

Python supervisor
  GET  /status
  POST /start
  POST /restart
```

The supervisor is bound to `127.0.0.1`, uses an ephemeral port, and requires a
random token. Vite injects the token server-side; frontend JavaScript never
receives it. The UI automatically requests `/start` after a failed health poll,
with a cooldown to prevent a restart loop. The connection chip exposes manual
status, start, and restart actions.

Backend discovery/start runs in a daemon thread so Vite and the Studio shell
become available immediately. A cold ROCm Python process can take roughly 20
seconds to import and become healthy on this machine; the UI therefore renders
an explicit offline/starting state instead of making the user wait on a blank
launcher. The supervisor lock serializes discovery, automatic recovery, and
manual actions. Frontend polling suppresses automatic recovery while a manual
start/restart is active so the deliberate shutdown window cannot race a second
start request.

Launcher preference is:

1. explicit `VOICEBOX_BACKEND_COMMAND`;
2. installed ROCm backend binary;
3. repository `backend/venv-rocm714`;
4. repository `backend/venv`;
5. a compatible current-Python bridge into those environments;
6. current Python only when it can import FastAPI, Uvicorn, and Torch;
7. packaged CPU backend with an explicit warning.

Restart calls the existing loopback `/shutdown` endpoint first so model unload
and application shutdown remain graceful. It waits for the API to disappear,
clears any child-process handle owned by Studio, then runs the same preferred
ROCm discovery path. Restarting interrupts active generations; the modal says
so. Persisted generation and Podcast job records remain available afterward.

On Windows, a compatible-Python bridge must include `site-packages`, `win32`,
and `win32/lib` in `PYTHONPATH`, and `pywin32_system32` plus `torch/lib` in
`PATH`. Merely adding `site-packages` can pass a shallow FastAPI probe and then
fail importing `pywintypes` when the real backend loads FastMCP.

## Visual system

The UI uses the repository's React 18/Vite/Tailwind/Radix/Lucide/Framer Motion
stack. The visual language is dark obsidian, quiet borders, one lavender
primary accent, mint success, amber qualification risk, and red destructive or
known-bad states. Segoe UI Variable is preferred for native Windows rendering.

Layout rules:

- 1920×1080 is the primary composition target;
- wide screens use a persistent left rail and multi-column work areas;
- technical metadata stays in side panels, disclosures, or modals;
- at 900 px the rail collapses to icons;
- at 700 px navigation becomes a bottom bar and content becomes single-column;
- the activity dock remains reachable at every breakpoint.

Motion is limited to short page transitions, progress activity, and modal/toast
feedback. It indicates state change rather than decorating static controls.

## Important implementation files

- `app/studio.html` — Vite entry point.
- `app/src/studio/App.tsx` — shell, polling, global activity/stats, supervisor UI.
- `app/src/studio/pages.tsx` — six workflows and Podcast state machine.
- `app/src/studio/podcast.ts` — portable prompt, CSV/label parser, turn splitting.
- `app/src/studio/api.ts` — backend and supervisor client contracts.
- `app/src/studio/studio.css` — design tokens, layouts, responsive behavior.
- `tools/studio/app.py` — legacy helpers, backend discovery, supervisor, Vite launcher.
- `backend/routes/generations.py` — batch submit/restore/recent/cancel.
- `backend/routes/studio.py` — validated Podcast composition/export.
- `backend/database/models.py` and `migrations.py` — persisted batch identity/order.

## Validation completed

- 36 focused Studio/backend tests pass after the supervisor work.
- Scoped Ruff, Python compilation, TypeScript checking, and the Vite multi-entry
  production build pass.
- Browser UX was checked at 1920×1080, 1280×800, 900×900, and 700×900.
- Prompt/production separation, speaker detection, reload persistence, stats,
  offline recovery, manual restart, and reconnect were exercised.
- The exact `python tools/studio/app.py` command was tested from a stopped
  backend and selected the ROCm 7.14 Python backend. Vite was available before
  the cold backend finished starting; the backend-control modal exposed its
  progress and completed state.

No new performance claim follows from this UI work. A full retained-audio
generation was deliberately not started during backend lifecycle QA; existing
profiles and persisted history were visible after reconnect.

## Mistakes and lessons from this session

1. The first launcher check was invalid evidence for autostart because the
   backend was already running. Always begin an autostart test by verifying the
   API port is closed, then observe the selected launcher and healthy device.
2. A shallow dependency probe (`fastapi`, `uvicorn`) can select a Python that
   cannot run Voicebox. Torch must also import, and a detached Windows venv
   bridge needs pywin32 import and DLL paths.
3. The initial UI treated `/tasks/active` as complete live state. Batch jobs
   proved that persistence and live task registries have different coverage;
   global activity must merge both.
4. The original Podcast API limit (200) contradicted the valid 215-row product
   workflow. Validate limits against user-scale artifacts, not small demo data.
5. Podcast prompt generation must not contain local voice-profile configuration.
   Editorial identities are portable; production casting is environment-local.
6. A locally persisted setter recreated on every render and was used as an
   effect dependency, which could churn Podcast polling. Keep persistent-state
   setters stable with `useCallback`.
7. Export originally globbed the turns directory and could include stale files
   from an earlier export with the same job ID. Archive only the exact files
   produced by the current request.
8. Vite builds must run with `app` as the working directory. Running from the
   repository root with only `--config app/vite.config.ts` resolves the HTML
   root incorrectly. A temporary output directory avoids a Windows `EPERM`
   when `app/dist` is held by another process.
9. Browser screenshots are useful only after DOM/interaction checks. Verify
   step transitions, reload state, and actionable controls, then inspect visual
   balance at the required breakpoints.
10. A manual restart creates an intentional offline interval. Initial polling
    treated it as a crash and raced the restart with automatic recovery. Guard
    recovery with a manual-action ref (not only render state), serialize the
    supervisor, and show a truthful restarting status until a new healthy
    process is confirmed.

## Remaining risks and next work

- Add per-row runaway limits before treating long Podcast batches as robust.
- Run varied-voice, long-form retained-audio batches and blind human
  splice/prosody/similarity listening.
- B6/B8 are UI-accessible experiments, not qualified defaults.
- The legacy Gradio code is still large and duplicates some helpers. Remove it
  only after the React flow has covered any still-needed blind A/B tooling.
- Plain `vite` development without `python tools/studio/app.py` has no
  supervisor by design; the backend-control modal explains the required launch
  command.
- Keep the supervisor loopback-only. Do not turn it into a remote process
  manager or expose restart without authentication.

Exact next action: run the Studio with an existing cloned profile, execute a
small safe upstream Podcast job, kill/restart the backend during an idle period,
verify resume/export from backend history, then proceed to the retained-audio
varied-voice quality gate.
