# ADR-0011: The Creator after first use — how a part is told, untidy imports, dialogue timing, music

- **Status:** accepted, 2026-11-26 (implemented · technically tested · exercised on a copy of a real work with the
  real assistant · **not listened to by the owner yet**)
- **Builds on** ADR-0009 (works as documents, derived state, immutable cuts). Supersedes nothing.

## Context

The owner used the Creator for a day and reported four things: untidy pasted text (PDF line breaks, hyphenation,
speakers written in other ways) defeats the import; stories are told monotonously unless the author asks for a
lively telling (then the result was "really good"); there is no music; dialogue cannot interrupt, overlap or follow
on without a pause. The owner asked for causes rather than assumed fixes, and for simple operation.

What the store showed (L-2026-11-57): the same narrator voice, without and with the author's note, had 5 of 28 and
26 of 38 narration passages directed; the montage had no way to place a line before the end of the one before; the
voice briefs written by the caster asked for "narrow pitch range" and "nearly level pitch" for four of seven
characters.

## Decision

1. **A part has a telling** — `calm` | `natural` | `lively` | `performed` — decided by the director from genre,
   audience and the author's notes (fairy tales, fables, children's stories, adventure and humour are `lively` unless
   asked otherwise), shown in the part overview, changeable by the author (`telling_locked`). The telling is the
   instruction for how narration is directed, and it chooses the narrator's rendering path: a designed or built-in
   narrator of a `lively` or `performed` part is a **storyteller** (faithful where undirected, directed from
   intensity 2); a clone of a real recording keeps the identity path. Casting is told that expressive range belongs to
   the voice — flat briefs only for flat characters, auditions with natural life — because a reference keeps its
   melody and direction cannot add range later. The telling is decided before casting.
2. **Intake is a recipe, never an edit.** An imported text is diagnosed; if it is untidy, a recipe of six
   deterministic operations (`clean_characters`, `drop_lines`, `join_hyphenated`, `speaker_lines`, `replace`,
   `unwrap`) is executed (`tools/studio/creator/intake.py`). The assistant writes the recipe — including its own
   regular expressions for a format nobody anticipated — from the diagnosis and samples; without the assistant a
   recipe is derived from the diagnosis. Each operation is checked against **the words of the text** and rejected as a
   whole when it would change one (the rejection is sent back for one repair round); only `join_hyphenated` changes
   word boundaries (letters unchanged) and only `drop_lines` removes words (bounded, every removed line with words is
   listed). Uncertain items are listed and can be reverted one by one; the paste stays in `part.source`. A passage
   whose words did not change keeps its takes when spans move.
3. **Dialogue timing is a property of the line, applied in the cut.** `segment.entry` says how a line comes in:
   `latch` (on the last word), `overlap` (over the end of the line before, which finishes), `interrupt` (the line
   before stops shortly after this one cuts in) or `together`; `entry_ms` tunes it. The director sets it per line
   (`t`), infers `interrupt` where the text breaks a line off with a dash, sets a scene `tempo` that scales turn
   gaps, and changes it from a note ("let them interrupt each other"); the inspector sets it by hand. A line that is
   interrupted is **performed** as broken off (its direction says so) and **cut** in the mix — performance and edit
   together, not a hard cut of a finished sentence. Parts interpreted before this change keep their takes and their
   mix signature.
4. **Music is a layer of the cut.** Tracks belong to the work (`work.music`, files in `works/<work>/music`), so a show
   keeps its theme. A part's **score** holds cues anchored to passages (`from`/`to` segment ids), never to seconds.
   The assistant develops a musical idea from the interpretation, reuses tracks, and writes a prompt for an external
   music generator with the length the cue has to run; the Creator does not generate music itself. The cut stays
   the single source of exports (ADR-0009): it mixes the picked takes as before and then each cue as a bed — looped
   with a crossfade when the track is shorter, faded, ducked under speech and lifted in pauses, with room for an
   intro before the first words and a tail after the last. A cut with music is 48 kHz stereo and keeps `voice.wav`
   and `music.wav` beside the master. Changing music or timing makes a new cut from the same takes in seconds; no
   voice is rendered again.

## Consequences

- The UI gains one tab (*Music*), one control in the part overview (*How it is told*), one in the inspector (*Comes
  in*), a tempo per scene and an *Imported text* review. Nothing else in the Creator changed its place.
- More narration is rendered on the directed engine in lively parts; the directed engine is the one the owner heard
  as "really good" with the note. Speaker similarity on narrators is screened as before.
- Generator knowledge (how to prompt a music generator for an underscore) is Studio-owned data in `music.py`
  (`GENERATOR_GUIDE`), checked against official sources on 2026-11-26; it is replaceable like the other model
  knowledge (ADR-0006).
- Music decoding uses ffmpeg when present; without it only PCM WAV can be imported.
- Not built: an automatic sidechain from loudness (ducking follows the cue sheet, which knows exactly when someone
  speaks), music generation inside Studio, word-level cut points for interruptions (no aligner), sound effects.

## How to maintain this document

Immutable decision record. Supersede it with a new ADR when one of the four decisions changes. Practical
reference: `tools/studio/CREATOR.md`; export schema: `docs/creator/export-format.md`.
