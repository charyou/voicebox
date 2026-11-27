# Creator versions, undo and safe editing — practical reference

Decision record: [ADR-0014](../adr/0014-creator-history-versions-undo-restore.md). Status 2026-11-27: implemented ·
technically tested (8 backend tests, 2 contract tests) · exercised through the UI on a copy of a real production ·
not yet used by the owner. Code: `tools/studio/creator/history.py` (store, aspects, apply), `service.py` (steps around
edits and jobs, routes), `production.py` (mix state, draft mixes), UI `VersionsPanel` in `app/src/studio/CreatorPage.tsx`.

## What the user sees

| Need | Where | What happens |
|---|---|---|
| Take back the last change | **↶ / ↷** in the work header, **Ctrl+Z / Ctrl+Shift+Z** (Ctrl+Y) outside text fields | One logical step: ten slider moves, several edits of one direction, one applied note. The tooltip names the step. |
| Keep a good state | **Versions** → name (optional) → *Save this version* | A whole-work version: cast, every episode, music, and the mix that was current. |
| Go back to it | Versions → *Restore* | The current state becomes a safety point first, the restore is one undo step; takes made since stay; the version's mix plays at once. |
| Only one decision back | Versions → *What differs* → *Bring back* on one line (a voice, the music, the passages of an episode, one passage, the text) | Only that aspect changes. Passages that were directed differently since are marked out of date; everything else that matches its earlier take gets it back without a render. |
| An earlier voice | Cast card → *Earlier* chip | The same, right where the voice is chosen. |
| Protect a version | pin (📌) | A pinned version cannot be deleted. |
| Remove a version | 🗑 on the version | Only the entry goes; the working state and every other version stay; files are not freed now. |
| Two interpretations side by side | ⋯ → *Duplicate…* (all episodes or only the open one) | An independent work, every take and the current mix included, history starts fresh. |
| Remove an episode / a work | *Remove this episode…* in the episode panel · ⋯ → *Delete this work…* | A dialog lists takes, mixes, versions and exported files; exports are kept (moved to `kept-exports/`) unless chosen otherwise; irreversible deletes need "I understand". |
| Remove one exported file | 🗑 beside the file in the Export tab | Only that file. |

Safety points appear by themselves before: interpreting, tidying, rewriting, casting, a music idea, direction by
note, after-listening follow-ups, a restore, removing an episode, and the first edit of a session (after 45 minutes
without edits or a restart). An export keeps the state of the mix it came from as a version. None of this asks.

## Files

```
works/<w>/history/objects/<hash>.json.gz   work.json and part documents as they were (content-addressed, gzip)
works/<w>/history/versions.json            {versions: [{id, at, kind, label, name, pinned, state, cuts, part, reason}], next}
works/<w>/history/steps.json               {undo: [step], redo: [step], next}; a step: {id, label, aspects, before, after, count, ...}
works/<w>/cuts/<p>/<c>/cut.json            now also "state": the state the mix was made from
```

`kind`: `saved` (by the user; a named safety point becomes saved), `auto` (safety point), `export`, `initial`
(start of a duplicate). A version's `cuts` names, per part, the mix that was current for its state.

## Aspects

`work` (title, kind, language, world, settings, music library) · `voice:<c>` (the cast decision, without design
candidates) · `character:<c>` (the rest of a character) · `part:<p>` (an episode's own fields) · `script:<p>` (the
passage structure; covers `part:<p>` and the passages) · `segment:<p>:<s>` (one passage without its takes) ·
`music:<p>` (score and previous score). The difference list (`GET …/diff`) words each aspect with *then* and *now*.

Rules when applying (`History.apply`): takes merged by id when the passage text is the same; characters, episodes and
tracks added since are kept; a removed character or track that a restored aspect needs comes back; `next_segment`
only grows; afterwards `picks_of` (the restored state's own pick, if it fits now) then `reuse_matching` (any matching
take), then the newest kept mix whose signature matches is made current.

## Mixes and space

| | Kept | Removed automatically |
|---|---|---|
| Edit steps | the last 200 per work | — |
| Versions | until the user deletes them | never |
| Mixes | current, exported from, named by a version, read by a running job | a draft mix when the next mix supersedes it |
| Exports | always | never |
| Objects of deleted versions, files of removed tracks | on disk | never (a storage view to free them is not built) |

## Agents

Routes are under `/studio-control/creator/works/<w>/`: `GET history` · `POST history/versions {name?, pinned?}` ·
`PATCH|DELETE history/versions/<v>` · `GET history/versions/<v>/diff` · `POST history/restore {version | step,
aspects?}` · `POST history/undo` · `POST history/redo` · `GET history/voices` · `GET inventory[?part=]` ·
`POST duplicate {title?, parts?}` · `DELETE ?purge=1&exports=keep|delete` · `DELETE parts/<p>?purge=1&exports=…&versions=0|1`
· `DELETE parts/<p>/cuts/<c>/files/<name>`. Mutating responses carry `history: {undo, redo}`.

## Open product decisions

- A **storage view**: list objects of deleted versions, removed tracks and unreferenced mixes with their size, free
  them on request. Never automatic.
- **Comparing by ear**: play the version's mix against the current one (A/B, blind on request).
- **Field-level** restore inside a passage (only the pause, only the take) — the aspect is the whole passage today.
- A **work-level release** ("Season 1 final") naming one version per episode.
- Whether the first-edit-of-a-session safety point is too frequent once the owner works daily (it is deduplicated
  and folded; measure before changing).
