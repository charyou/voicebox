# Voicebox Studio UX contract

Voicebox Studio is a polished local product surface for exercising the shared
Voicebox backend. It is not a second voice store, model process, or inference
queue. The UI may expose research controls, but only when a user deliberately
opens them.

## Product principles

1. Start from the user's intended output, not backend primitives.
2. Keep the primary action and the current state visible; hide diagnostics and
   uncommon controls behind progressive disclosure.
3. Never describe a measured throughput result as interactive latency or a
   quality-unsafe mode as production-ready.
4. Restore drafts from the browser and restore generation truth from the
   backend after reload.
5. Make every long-running workflow resumable, cancellable, and auditable.
6. Treat a generation as one output and a persisted batch as one job; do not
   let implementation rows define the user's information architecture.

## Global shell

- A compact left rail switches between Create, Podcast, Batch, Research,
  Voices, and History.
- The top bar always exposes backend/device state, active work, and an all-time
  statistics drawer.
- An activity dock follows active or recently completed backend generations on
  every screen. Reloading the UI must repopulate it from `/tasks/active` and
  `/history`, not from an in-memory Python generator.
- The default density targets 1920x1080 Windows desktops. The rail collapses
  and two-column layouts stack at narrower widths.

## Create

The shortest path is voice, text, language, and Generate. The safe upstream
mode is the default. Chunking, seed, normalization, crossfade, and optimization
mode live in Advanced. The completed result shows audio and a compact speed
summary; raw runtime events remain hidden until requested.

## Podcast

Podcast creation is two independent workflows presented as four production
steps.

### Workflow A: prompt generation

The user defines the editorial brief and speaker identities/roles, then copies
or downloads an LLM prompt. No Voicebox profile is required and no profile ID
is embedded. The LLM owns the resulting speaker names and script content.

### Workflow B: episode production

1. Name the episode, then import or paste a CSV/script. The script is the source
   of truth for speaker names, row order, text, optional pauses, and optional
   per-row language. The title is non-blocking: an imported filename or the
   first script words provide a fallback.
2. Voicebox detects the distinct speakers. The user independently maps each
   speaker to a saved voice profile and chooses a default language per speaker.
   A non-empty row language overrides that speaker default.
3. Review chunking, pauses, batch mode, risk, and estimated/known performance.
4. Render, monitor, resume, retry failures, and export the ordered master plus
   source turns and manifest.

The browser saves the imported script, mappings, current step, and submitted
generation IDs. Backend history remains authoritative for generation status.
A durable Podcast can be renamed from its reopened workspace. Preparing another
episode clears episode/script/cast/output identity but keeps reusable series,
format, and production preferences.

## Batch

Batch is optimized for one prepared voice and many related texts. Users preview
the expanded rows before submitting. B1/B2/B4 are qualified selections; B6/B8
are explicitly experimental shape tests. The UI never implies that a larger
batch improves single-request latency or time-to-first-audio.

## Research

Research exposes configuration recipes instead of an unexplained matrix:

- Safe reference: upstream, scalar, no semantic quality risk.
- Qualified throughput: upstream B4, measured 2.77x aggregate throughput in a
  bounded same-voice screen; broader quality listening remains open.
- Long-form chunk study: upstream chunking with a 50 ms crossfade, measured
  1.40x only in the long two-chunk diagnostic; splice/prosody listening open.
- Graph mechanism: 2.04x-2.31x measured speedup, known severe omissions, never
  labelled safe.

Batching and chunking can also be configured independently. Combining two
measured optimizations does not manufacture a combined speed claim.

## Voices

Voices reuses persistent Voicebox profiles and exact sample transcripts.

## History

History is one chronological, job-oriented stream ordered by the latest
generation activity. It never reserves the top of the page for one media type.

- **All / Podcasts / Batches / Clips** are visible chips, not a dropdown.
- **All states / Active / Needs attention / Complete** are a second visible
  filter row. Search covers titles, scripts, sources, and voice names.
- Only explicit persisted `batch_id` values create groups. A Podcast batch is
  one Podcast job, another explicit batch is one Batch job, and an unbatched
  generation is one Clip. Studio does not guess that unrelated MCP calls form
  a batch.
- Studio shows the full Job ID (or Generation ID for a Clip) with a copy action.
- Studio reconstructs and filters jobs itself from core history. It loads older
  generation pages as the user scrolls,
  retains a manual “Load older jobs” fallback, and introduces month headings as
  the timeline crosses calendar boundaries.
- A card leads with title, state, voice, progress/duration, and playback. RTF
  remains available but visually secondary.
- Podcasts open their durable matrix; batches can disclose their outputs;
  completed clips retain WAV and, when explicitly advertised by the server,
  add a 192 kbps MP3 derivative and safe local-folder action.
- Old or stock servers use the same core-history grouping path. Only MP3 and
  folder controls require separately advertised `generation_exports` behavior.

All-time statistics derive from all persisted generations and remain globally
accessible. Long Podcast matrices must filter/search and progressively render
rows rather than placing hundreds of editable controls in the initial DOM.
