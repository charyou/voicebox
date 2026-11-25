# ADR-0009: The Creator — works as documents, the assistant as director, production as derived state

- **Status:** accepted, 2026-11-25 (first vertical slice implemented and exercised end to end on two real
  productions; see `docs/harvest/2026-11-25-creator-first-slice.md`)
- **Supersedes nothing.** The Podcast workspace stays available as a legacy workflow until the Creator has
  demonstrably replaced it; nothing in the Creator builds on it.

## Context

The North-Star production (harvest 2026-11-25) showed what our methods can do and what it cost: a method table
per line, direction strings, a selection rule, montage constants and three listening rounds, all steered by hand.
The owner wants that quality as an ordinary Studio capability: from a pasted poem to an audiobook with recurring
characters, from a finished script to an idea for the next episode of a show — one step to a first result, every
line open for direction afterwards, exports that describe exactly the audio they come with.

## Decision

1. **Ownership.** The Creator belongs to Studio and lives in the companion: `tools/studio/creator/` (package) with
   routes under `/studio-control/creator/*`, UI in `app/src/studio/CreatorPage.tsx` + `creator.ts`. It reaches the
   Voicebox server only through `voicebox-http/1` (profiles, tensor batches, history, audio, transcription, speaker
   similarity, profile from generation) and never imports an engine. Assistant credentials stay where ADR-0004 put
   them. The one server change is an additional batch `source` value (`studio_creator`), with a client fallback.
2. **A work is a document, not a job.** `data/studio-creator/works/<work>/` holds `work.json` (bible, cast, part
   index, settings), one `parts/<part>.json` per chapter or episode (verbatim text, scenes, segments with every take
   and the pick), cached take audio, immutable cuts and an append-only decision log. A quick one-off text is simply a
   work with one part; nothing has to be configured first.
3. **The model never retypes the user's words.** Text is cut deterministically into numbered atoms (`text.py`);
   the assistant annotates atoms by number (speaker, role, direction, a reading form). Coverage — every character
   in exactly one segment — is checked and stored. Imported wording is locked; a *reading form* changes how
   something is spoken without changing the text.
4. **Interpretation is hierarchical and remembered.** One call understands a part in the context of the work
   (bible, cast, summaries of earlier parts); parallel calls direct windows of lines with that understanding. Known
   characters are never redescribed: what a part adds arrives as a dated note that must quote the text (evidence
   that does not occur in the source is dropped). Character (who they are), voice (the saved profile), expressive
   range and the momentary direction are separate fields.
5. **Whether audio is valid is derived, never flagged.** A segment's *route* (voice, engine, spoken text,
   direction) has a fingerprint; a pick is current when its take was rendered from that fingerprint (or the user
   explicitly accepted it). A recast or a changed direction therefore marks exactly the affected segments, a
   production renders only those, and going back to an earlier voice or direction reuses the earlier takes.
6. **Method choice is the product's job.** One rendering path per voice and part (`voice_paths`): designed voices
   whose lines are mostly directed render on the directed path throughout; narrators and clones of real recordings
   stay on the faithful (in-context) path and leave it only for strong moments or a direction the user wrote. New
   methods plug in at `document.route`; the UI never shows engine names.
7. **Quality policy** (harvest sections 4–5): candidates only where they pay (strong and very short lines get
   two); every take is screened with *reasons* (words, added sounds, runaway, truncation, holes, speaker drift on
   takes long enough to measure, pace against the voice's other lines); a take that fails is retaken automatically
   up to two rounds; what only warns, and every strong delivery, is kept and marked for the user's ears. The screen
   removes failures and never claims the best take.
8. **Direction after production is a plan.** A natural-language note on a selection becomes a validated plan
   (speaker, direction, beats inside a line, pause, reading form, retake) that the user reviews or applies directly;
   only the planned segments are re-rendered; previous picks stay for comparison and can be restored.
9. **A cut is immutable and is the single source of exports.** Mixing (trim, level by active speech with a register
   offset, gaps from the text's structure and stage directions, loudness target, soft limiter) writes
   `cuts/<part>/<cut>/master.wav` + `cut.json`; MP3, WAV, the production manifest
   (`voicebox-creator-production/1`), subtitles, transcript, raw takes and video are all derived from that cue sheet.
10. **Jobs are resumable by construction.** Jobs persist their state; pending takes are written into the part
    before the wait; "produce" only renders what the document still needs.

## Consequences

- The Creator is **assistant-first but not assistant-only**: without ChatGPT or an API key a script is voiced as
  written (speakers from its names, voices designed from the names, no direction) and every manual edit works;
  writing from an idea, interpretation of prose, casting by fit and direction by note need the assistant. This is
  the reading of "AI-enhanced, not AI-dependent" for a workspace whose purpose is interpretation.
- The assistant gains a second provider (any OpenAI-compatible endpoint with the user's key, stored like the
  ChatGPT tokens). Only text leaves the machine; voice profile ids are never put into prompts.
- Forced-frame methods of the research harness (event prefixes, stacked references, acting by demonstration) are
  **not** in the Creator: they need the engine contract of harvest idea D. The seam is `document.route` and the
  register detection in `mix.register_of`; see the harvest for the proposed integration.
- Server history remains the origin of a take; the Creator keeps a cached copy so a work survives history
  clean-ups and exports its raw takes.
- Speed is bounded by the served batch path, not by the Creator (measurements in the harvest).

## How to maintain this document

Immutable decision record. Supersede it with a new ADR when ownership, the document model, or the derived-state
rule changes. Practical reference: `tools/studio/CREATOR.md`; export schema: `docs/creator/export-format.md`.
