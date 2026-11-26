# ADR-0012: Creator music as sections and themes

- **Status:** accepted, 2026-11-26 (implemented · technically tested · exercised on a copy with the real assistant ·
  not listened to with a real generated track)
- **Supersedes** decision 4 of ADR-0011 (music as cues) in its data model and UI. Music still belongs to the work,
  is anchored to passages and mixed into the cut, and a remix still never renders a voice.

## Context

After first use the owner found the music workflow confusing: the idea came with roles (intro, underscore,
transition, outro) that did not appear in the script, cues could be added elsewhere with the same roles, one cue
carried its own prompt, track, level and fades, and there was no visible setting for lowering music under speech
(ducking existed, hidden in a cue's details). He asked for a structure derived from the script, several themes
that develop as a whole, concepts kept with what they were made for, an obvious ducking control, and quick changes
("no music here", "one track for everything") without losing the structure (L-2026-11-61).

The cause was one object for four things: a cue was a stretch of the story, a role, a piece of music and a mix
setting at once. Changing one meant rebuilding the others.

## Decision

1. **Sections** describe the musical dramaturgy: consecutive stretches of passages that cover the whole part. Each
   says what the music does there and why — or why there is none. A section lasts until the next begins (only
   `from` is stored), so the structure can never have gaps or overlaps. The script shows a marker where each starts.
2. **Themes** are the pieces of music the author generates or imports: name, concept (why, and how it relates to the
   other themes), generator prompt, track. Several sections may use one theme; consecutive sections with the same
   theme are one continuous bed (no restart), a change of theme crossfades. The director writes themes as a family
   and reuses tracks of the work; a track remembers the theme, concept and prompt it was made for.
3. **The mix** is one setting for the part: lower the music while someone speaks (on by default), level under the
   voices; a section can be quieter or louder.
4. **Trying things keeps the structure:** one theme throughout, a theme per section, the director's proposal, no
   music — each changes only which theme plays where. The director's assignment is stored (`proposed`).
5. Scores in the first format (cues) are read as sections and themes; nothing is migrated on disk until edited.

## Consequences

- Roles disappear from the UI; "intro" and "outro" are expressed as music alone before the first words / after the
  last words of a section.
- A mix made with the first format is shown as outdated once (its signature is computed from the new beds); *Update
  the mix* restores it from the same takes.
- More choices are visible at once (sections, themes, mix). The tab keeps them in three cards in the order of the
  workflow: idea → sections → themes, with the library last.

## How to maintain this document

Immutable decision record. Practical reference: `tools/studio/CREATOR.md`; export schema:
`docs/creator/export-format.md`.
