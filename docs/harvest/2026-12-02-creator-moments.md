# Harvest 2026-12-02 — Creator moments and shorts

Decision: [ADR-0019](../adr/0019-creator-moments-and-shorts.md). Findings: L-2026-12-75. Firsthand knowledge, the
upcoming directions challenged and ranked opportunities: [knowledge and opportunities](2026-12-02-creator-moments-knowledge-and-opportunities.md). Reference:
`tools/studio/CREATOR.md` (*Moments and shorts*). Immutable; items graduate to `HANDSOFF.md` or ADRs.

## 1. What the brief asked and where it landed

| Brief | Where it is | State |
|---|---|---|
| Mark a moment while listening, without stopping | **M** in the script (what was just heard; again to grow), context menu, button, marks in the text | built · used |
| The director discovers moments and proposes teaser concepts, standalone and montage, selective, no spoilers, works for a stranger | one call per chapter as heard + one ideas call; evidence labels; requests and lengths | built · run 6× on 3 works |
| Distinguish textual candidates from validated audio highlights | evidence `heard` · `mixed` · `text`, strong deliveries, doubts | built |
| Montages across chapters of a book | clips from any chapter; ideas use stretches of moments | built · a 3-text trailer |
| Shape: trim, rearrange, pauses, transitions, fades, sound design, music, intro/outro | word cut points, left-out lines, order, 5 transitions with the silence between voices, the scenes' music and sound, a theme as bed with music alone before/after, headline, end card | built · used |
| Preview quickly without re-rendering | a render in ~0.7 s for 80 s; no voice, no server | built · measured |
| Save, reopen, duplicate, revise | shorts as documents, own undo, URL reopens, duplicate | built · used |
| Export audio and social video with subtitles | MP3/WAV/SRT/VTT/JSON; 9:16, 1:1, 16:9 with headline, captions, end card | built · a video inspected |
| Book and episode level, book-wide identity | *This chapter / Whole book*; the work's style for new shorts (format, music, end card, length) | built; **visual identity not built** |
| Connection to the source, update detection, no silent change | anchors to passages; sources; per-clip what changed; take new / keep old | built · tested |
| Director answers creative requests about the whole production | the same find with a request ("introduce Scrooge") | built · run |

Not built, on purpose: a spoken intro/outro (it would render a voice and is a production decision of its own), a
waveform editor with free cut points, effects on voices, publishing, MCP tools.

## 2. Decisions challenged

- **"Moments belong to episodes or to the book?"** Both views of one list: a moment names its chapter; the tab shows
  the chapter's or the book's. A separate book-level store was not needed (the work is the book, ADR-0018).
- **Re-mix clips from takes vs. play from the mix.** The mix *is* the production (sound, music, timing, level); a
  re-mix from takes would be a different scene. Snapshots of the mix's layers keep it and allow per-layer control.
- **One call for moments and ideas per chapter.** Rejected after the first design: a montage across chapters, and the
  author's own kept moments, need a second step that sees all candidates.
- **"A short is too long" is the director's problem** - it was not: ideas could not express "part of this moment".
  The fix was in the contract, not in the prompt's wording.

## 3. Defects found in passing (fixed)

- Video template: long titles ran into the small print; an overflowing speaker shelf left the frame (both also in
  chapter videos).
- Shorts' own undo information under `history` would have overwritten the work's undo state in the page.
- The voice layer of a render reached full scale (only the video uses it).

## 4. Opportunities (in order of value per effort)

1. **The owner's ears on the eight shorts on the copies** - the only real test of "works for a stranger".
2. **A per-work look for videos** (cover image as background, two brand colours, a font): the template already has a
   precomputed background layer; video.md section 4.
3. **The director remembers what was posted**: a short exported as video could be marked as published, so the next
   ideas avoid repeating it and can build series ("Scrooge, part 2").
4. **Listening-led discovery**: the director sees verdicts and strong deliveries; it could also see where the author
   listened twice (the script player knows) - a cheap signal of moments that held attention.
5. **A spoken outro by the narrator** ("Die ganze Geschichte: …") as an optional clip rendered once with the
   narrator's voice; it is a production step and should say so.
6. **Clips that start on an ambience** (the place before the first word, longer than a breath) as a transition kind
   for atmospheric trailers.
7. **MCP tools** for agents (`find_moments`, `make_short`, `export_short`) when the Creator gets its MCP surface.
