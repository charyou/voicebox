# Creator versions — concept (proposal, not implemented)

Status 2026-11-27: **proposal** for the owner's decision. Implemented today: every mix (cut) is immutable and
reachable in the Export tab (version select, files of earlier mixes grouped by mix, exports and videos from an
earlier mix). Nothing here deletes anything; no automatic cleanup exists or is proposed without the owner's approval.

## Three needs, one model

The owner named three needs that are technically related but different for the user:

| Need | Question the user has | Today |
|---|---|---|
| Earlier exports | "Where is the video I sent on Tuesday?" | in the Export tab, grouped by mix |
| Earlier mixes | "Render the square video of the version before the music change." | version select in the Export tab |
| Earlier working states | "Undo what I changed since yesterday's version." | not possible |

Proposal: the user sees **one history of versions per part**. A *version* is a mix the user made (a cut), shown
with what changed and when. Its exports hang under it; its working state can be restored. Export files are never a
separate history, they belong to the version they were made from — that is what the owner already sees and what a
file can always be traced back to.

```
Versions of "Eine Stadt lang"
  ● Version 28 · now · current       3:16 · music level −17 dB            [MP3] [Video 9:16]
  ▸ 12 earlier versions · 3 with exports · 1 named
      ★ "Für YouTube" · 26.11. 22:52 · v25 · retook 3 passages           [Video 9:16] [SRT]   Listen · Open · Restore
        26.11. 20:03 · v20 · text changed in 2 passages                 [Video 16:9] [Video 9:16]
        4 quick mixes · 26.11. 20:00–20:02 (music edits)                 folded
```

- **Newest first and only the newest open.** Earlier versions are one collapsed line that says how many there are
  and how many have exports or a name. Opening it shows each version with its summary and its files.
- **What changed** is written by the system from the decision log it already keeps (`events.jsonl`): retakes,
  text or direction edits, music changes, casting. The cut records its `reason` and a short summary when it is made.
- **Bursts are folded.** Moving the music slider makes a mix each time; versions made within a few minutes with no
  export, name or pin fold into one line ("4 quick mixes"). Nothing is lost; the line opens.
- **Name and pin** a version ("Für YouTube"): named or pinned versions are never part of any cleanup and stay
  visible in the folded list.
- **Compare** a version with the current one by ear: the same A/B player as the listening queue (blind on request).

## Restoring a working state

Every cut stores a **snapshot of the part** at the moment it was made: text, segments with direction and picks
(take ids), pauses, telling, the score (sections, themes, mix). Takes are never deleted (ADR-0009), so a snapshot is
a few tens of kilobytes and restores exactly.

**Restore** never overwrites: it first makes the current state a version ("Before restoring v20"), then writes the
snapshot as a new revision of the part. The restored version becomes current *as a working state*; its old mix is
offered as the current mix if nothing differs (no re-render), otherwise "Update the mix" makes a new one from the
same takes in seconds. Casting is work-wide: a restore keeps the current cast and says when the snapshot used a
voice that has changed since.

Between versions (edits not yet mixed) a short **undo** of the last edits is a separate, transient tool in the
script, not part of the version history.

## Keeping and freeing space (concept only)

The 2.8 GB of cuts today are mostly `master.wav`, `voice.wav` and `music.wav` of drafts. A cut's audio is
*derivable*: the mix is a deterministic function of takes, pauses, levels and music, all of which the snapshot
names. So space can be freed without losing a version:

- three kinds of versions: **kept** (named, pinned or exported), **drafts** (everything else), **current**;
- a *Storage* view lists drafts with their size and offers "free the audio of drafts older than …" — the version
  stays in the history with its snapshot and summary and can be mixed again on demand;
- deleting a kept version or an export always asks, and says what cannot be made again (an export of a draft
  whose takes were deleted on the server is still kept: the Creator caches every take it uses).

Before any of this ships, the determinism claim needs a test (re-mix of a snapshot equals the stored master within
float tolerance) — that is the safety net that makes freeing draft audio harmless.

## Order of work (proposal)

1. Snapshot and change summary stored with every new cut (cheap; enables everything else; old cuts show "no
   snapshot").
2. Versions panel in the Export tab (folded bursts, names, pins); reuses today's version select and file grouping.
3. Restore as a new revision (with "Before restoring" version).
4. Re-mix determinism test, then the Storage view with manual freeing of draft audio. **Needs the owner's decision.**
5. Undo of recent edits in the script.

## Decisions for the owner

- Is one history per part right, or should versions also exist per work (all parts at once, e.g. "Season 1
  final")? Recommendation: per part now; a work-level "release" that names one version per part later.
- Retention: may draft audio ever be freed, and after how long? Recommendation: only on request from the Storage
  view, never automatically.
