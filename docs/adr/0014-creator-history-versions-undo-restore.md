# ADR-0014: Creator history — whole-work versions, logical undo, restore by aspect

- **Status:** accepted, 2026-11-27 (implemented · technically tested · exercised through the UI on a copy of a real
  two-episode production with music · not yet used by the owner)
- **Supersedes** the proposal in the first version of `docs/creator/versions.md` (one history per part, a snapshot
  stored with every cut). That document is now the practical reference for what is built.

## Context

The owner wants to develop existing productions without fear of losing good work: try another voice, change the
direction, swap takes, re-interpret a chapter, and come back to any earlier decision — after a restart too. Three
needs: undo of small steps, a version history (save, name, pin, restore, delete), and *selective* restore ("speaker
A was better — bring back only that, keep the direction, timing and music I did since"). Moving the music slider ten
times must not leave ten project copies or ten 90 MB mixes behind (the owner's store had 25 mixes of one part,
832 MB). Running, stopped or late jobs must not overwrite a restored state. Duplicating and deleting whole works
(and episodes) were missing.

What the data model already gave us (ADR-0009): a part document holds every take inline and takes are never
deleted; whether a take is current is *derived* from a fingerprint of voice, text and direction; a cut is immutable
and carries a signature of what it was mixed from. The cast is **work-wide**: a speaker change is a change of
`work.json`, not of the part.

## Decision

1. **A version is a whole-work state, stored as small content-addressed JSON.** `works/<w>/history/objects/` holds
   gzipped copies of `work.json` and each part document, named by the hash of their content (revision and timestamp
   stripped); a *state* is `{work: hash, parts: {p: hash}}`. An unchanged episode is stored once, however many
   versions name it. Audio is never copied: takes are append-only in `audio/`, mixes are referenced by id. Per work,
   not per part, because the cast is work-wide; a version of a show restores every episode it holds, and selective
   restore covers "only this episode".
2. **Restoring applies aspects, it never overwrites.** A state is read as aspects — `work`, `voice:<c>`,
   `character:<c>`, `part:<p>`, `script:<p>` (the passage structure; covers the part's fields and its passages),
   `segment:<p>:<s>` (one passage's decisions: speaker, direction, take, pause, timing, reading form) and
   `music:<p>`. A full restore applies every aspect that differs; a selective restore applies the ones the user
   picks from the version's difference list. In both cases:
   - **takes are merged, not replaced** — a restored passage keeps every take made since, as long as it is the same
     text; segment and character ids are never handed out twice (`next_segment` only grows);
   - **things added since are kept** (characters, episodes, music tracks); a restored passage spoken by a removed
     character brings the character back; a restored score brings back the tracks it uses (a track's file is never
     deleted by removing it from the library);
   - **dependencies resolve through the existing derived state** (ADR-0009 §5): after applying, a passage that is
     out of date first gets the very take the restored state had picked, if it fits what it asks for now, then any
     earlier take with a matching fingerprint; what remains out of date is exactly what was directed differently
     since, and *Produce* renders only that. Bringing back a voice therefore costs no render where the direction is
     unchanged;
   - **a kept mix whose signature matches becomes current again** — no render, no mix.
   The current state becomes a safety version first, and the restore is one undo step.
3. **Undo is per logical edit, by aspect, persisted.** Every user edit (service operations behind the routes)
   records one step: the aspects it changed and the state it started from (`history/steps.json`, 200 steps).
   Edits of the same thing within two minutes join one step (ten slider moves, several edits of one direction); a
   natural-language plan applied at once is one step. Undo puts the step's aspects back; redo puts them forward.
   Because it works by aspect, undoing a direction change brings back the take that fitted it and leaves edits of
   other passages alone. Jobs that change documents as one user action (interpret, tidy, cast, music idea,
   direction by note, after listening) are steps too; producing, retakes, mixing and video are not — their picks
   follow the user's decisions, and undoing the decision brings the earlier take back.
4. **Safety versions are automatic, never asked for.** Before interpreting, tidying, rewriting, casting, a music
   idea, direction by note, a restore, removing an episode — and before the first edit of a session (after 45
   minutes without edits, or a restart) — the state is kept as a version, unless a version already holds exactly
   that state. Versions show their kind (saved by you · safety point · exported · start of a copy); runs of quiet
   safety points fold into one line. An export makes a version of the state its mix was made from (each cut records
   that state), so "the video I sent on Tuesday" can always be restored.
5. **Three lifetimes for audio.** Edits are JSON steps (cheap). A *mix* is kept when something keeps it: an export
   from it, a version that names it (a version names the mix that was current for its state), or a running job
   reading it. A new mix **replaces the mix it supersedes when that one is a draft** — that is the only thing ever
   removed automatically; a draft is derivable in seconds from its takes, and a test checks that the same state
   mixes to identical audio. Exports are never touched by restores or by deleting versions; they are deleted only
   one by one on request, or with a work or episode when the user chooses so.
6. **Deleting is explicit and honest.** Deleting a version forgets its index entry only: objects and mixes stay on
   disk (freeing space is a separate, later operation — no automatic cleanup), pinned versions refuse, and the
   working state is never a version, so it cannot be lost. Deleting a work (`purge`) removes its folder after
   moving its exports to `kept-exports/` unless the user deletes them too; removing an episode removes its mixes
   and keeps its takes while a version or undo step still holds it, unless the user also removes it from the
   history. The dialog lists what goes and what stays; irreversible deletes ask for an explicit "I understand".
7. **Jobs and history do not race.** Restore, undo and redo are refused (409) while a job that edits the work runs
   (a video only reads a cut and does not block); the UI disables them. A stopped job's pending takes are part of
   the document and survive a restore with their passage, so a later production collects them. A job never writes
   after a restore because a restore cannot start while it runs.
8. **A duplicate is an independent work.** Cast, world, settings, music, the chosen episodes with every take and
   their current mix are carried over as *hard links* where the file system allows (no space, and deleting either
   name never touches the other; every write in the store replaces files atomically, never in place), else copies.
   The copy starts its own history with one version; nothing is rendered again.

## Consequences

- Versions cost tens of kilobytes; on the real production a burst of edits added a few hundred kilobytes and no
  audio. Mixes no longer accumulate during editing; existing mixes are never removed retroactively.
- One user, one companion: objects, steps and versions are written under the store's lock and atomically; there is
  no multi-writer protocol (as before).
- An agent or a second window that changes a work does not refresh an open page by itself (a reload shows it).
- Not built: a storage view that frees unreferenced objects and draft audio of deleted versions; per-field
  (rather than per-passage) restore; comparing two versions by ear; a work-level "release" naming one version per
  episode.

## How to maintain this document

Immutable decision record. Supersede it when the unit of a version, the aspect model, the take-merge rule or the
mix retention rule changes. Practical reference: `docs/creator/versions.md`; routes: `tools/studio/CREATOR.md`.
