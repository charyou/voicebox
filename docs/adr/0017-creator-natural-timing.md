# ADR-0017: Natural timing — one montage, heard pauses, a table that reads its context, the director for the exceptions

- **Status:** accepted 2026-11-30 as the timing of **new works** (implemented · technically tested · measured on
  nine real productions, the same takes mixed three ways · **not listened to by the owner yet**: Listening Lab
  experiment `dialogue-natural`; the director's new rules **not run with the real assistant**: its usage limit was
  reached that day).
- **Supersedes** ADR-0015, decision 1 (two ways of timing, `played` opt-in and experimental) and decision 2 (turns
  timed from word to word), and narrows decision 5 (a mix no longer aligns anything). **Keeps** ADR-0015, decisions
  3 (a held moment is an entry), 4 (an interrupted line is performed in full flow; the continuation is never part
  of the work) and 6 (the director is told what a mix does). Builds on ADR-0009 (immutable cuts), ADR-0011
  (entries, scene tempo), ADR-0013 (word times).

## Context

The owner, after using `played` in his own productions: promising in constructed scenes, but ordinary audiobook
conversations felt rushed, mechanical and too tightly assembled; classic had more room but pauses that were
sometimes too long and inconsistent. He asked for one path that is better than both, without micromanagement.

Measured before anything was changed (L-2026-11-70; his copy of *Castle Victoria*, 452 takes, the same takes in
every mix, voices only; silence found in the takes themselves):

| | classic | played | 
|---|---|---|
| silence at an ordinary turn (median; n = 76) | 365 ms | 174 ms |
| silence at a `latch` (n = 60) | 158 ms | −38 ms: the voices overlap |
| turns that start while the line before is still heard, not asked for | 0 of 136 | 52 of 136 |
| distinct pauses | varied with the takes | 80, 264 and 324 ms from word to word cover 82 % |
| silence around narration | 695 ms | 695 ms |

Three mechanisms, each in a different layer:

1. **The anchor was not what is heard (montage).** `played` timed from the aligned end of the last word to the
   aligned start of the first. Against the takes' own audio, the voice is still audible 61 ms after that end
   (median; quartiles 31–97, up to 0.8 s) and already audible 31 ms before that start. A pause "of 264 ms" was
   174 ms of silence; a latch "of 80 ms" was an overlap. Where the last word was unsure or misplaced by the
   aligner, the next speaker talked over the end of the line (three turns by 0.7–0.9 s). And the classic
   mix was never as random as it looked from word to word: acoustically its turns sat within 325–390 ms. Its
   longer pauses were partly wanted; that was said in the first listening and now has a number.
2. **The numbers were the classic numbers with the padding removed (montage).** Played took the classic table and
   deleted about 190 ms from every turn, then made every turn of one kind identical. Turns were shaped by nothing
   but the scene's tempo.
3. **The director's vocabulary met a literal montage (director × montage).** It had set `latch` on 60 of 136 turns
   (its rules said "real conversations do not wait politely … latch for quick comebacks, eager answers and
   banter"), which the classic mix softened to 158 ms and `played` executed as written. One tempo covered 442 of
   452 passages ("brisk"); the same scene's own direction asked to "make room for the pauses" later on. And dialogue
   and narration were timed by two systems: 174 ms between two characters, 695 ms around every narrated line.

The director's reading of the scenes was not the weak layer; what it could say and what the montage did with it
were.

## Decision

1. **One way of timing: `natural`.** Every transition of a piece — narration, tags, turns, entries — is placed by
   one montage (`mix.assemble(timing="natural")`). The experimental `played` montage is removed; a work stored as
   `played` is read as `natural`. `classic` stays reachable per work as *the earlier way* (and bit-identical for the
   same takes) until the owner's verdict; it is not developed further.
2. **A pause is the silence that is heard.** Anchors are acoustic and found in the take itself
   (`mix.speech_span`: the first and the last stretch within 30 dB of the take's loud level; a single frame is a
   click). The pause before a line is the time from the last audible speech so far to the line's first sound. A
   mix needs no word times, no aligner and no server, and is the same on every machine. Word times are needed
   only where a line is cut inside its words (a run-on take, aligned when it is screened).
3. **One table, in heard milliseconds** (`mix.NATURAL_MS`), set where the listening verdicts were: scene 1400,
   heading 1050, paragraph 680, after a tag 600, a voice's own new paragraph 520, a turn 500, narration and speech
   inside a paragraph 420, one voice carrying on 380, after a tag inside a paragraph 350, a tag 260 — the classic
   mix's medians for narration and ordinary conversation, without its outliers.
4. **A turn reads its context** (`mix.natural_pause`): the tempo of the exchange (relaxed 1.25, natural 1.0, brisk
   0.85, heated 0.36; a line directed as quiet inside a quick exchange 0.7), the weight of the line before (0.88
   to 1.12 with its length), a reply of one or two words (0.88), a quiet line (1.12) or a loud one (0.85), and how
   fast both lines were actually spoken against their voices' own medians (0.88 to 1.15; narration follows this
   too). A turn never leaves less than 120 ms; a line that trails off is left hanging 250 ms longer; one cut off
   by a dash is answered within 90 ms. The heated numbers and the quiet-line rule reproduce the repaired played mix
   the owner chose (L-2026-11-67) within about ±50 ms per line.
5. **A latch is quick for the exchange it is in**: 0.35 of the ordinary pause at that spot (40–200 ms): about 55 ms
   in a quarrel, 125–165 ms elsewhere; on a narrator's tag half the ordinary pause. `beat` 820 ms, 420 ms for a
   speaker who was just cut off; overlap and interrupt reach 380 and 220 ms into the end of the line before.
   An entry that reaches back refers to a line of another character: nobody talks over the narrator or over
   himself. `"No," James says. "Yes," I say at the same time.` starts the second line with the first, not over the
   tag (the classic and the played mix laid it over the narrator: 1.3 s in *Castle Victoria*); where there is no
   such line the entry becomes a quick one.
6. **The director directs exceptions; the montage carries the rest.** Its rules now say what the mix does by
   itself, that a prompt or eager answer is not a latch, and that a latch is an exception outside quarrels and
   banter. New: **the tempo of an exchange can change inside a scene** — `"p"` on the first line of a stretch
   (`segment.tempo`: from this line on, until the next mark or the end of the scene), also by note (`tempo`) and
   in the inspector (*Tempo from here*). What belongs to a scene or a character stays a direction, never a
   constant of the montage (the lesson of ADR-0015's recovery rule).
7. **Every pause can say why.** A cue carries `heard_gap_ms` (`gap_ms` is the same number: what is asked is what
   is heard) and `pause_why` (`["turn", "brisk", "short reply"]`); the director's prompt for a timing note reads
   them from any natural mix without word times.
8. **Who gets it.** A new work is created with `settings.dialogue = "natural"` (`store.NEW_WORK_DIALOGUE`). A work
   without the setting was made before and keeps `classic` until its author switches it (*Cast & world* →
   *Timing*): one new mix from the same takes, one undoable step, nothing rendered except interrupted lines at the
   next *Produce*. Nothing is migrated and no mix changes by itself. The signature of a natural mix carries a
   generation number: raising it when the montage changes what a document sounds like marks earlier mixes as out
   of date instead of changing them silently.

## Consequences

- An existing `played` work shows *Update the mix* after a Studio restart; the new mix is natural.
- A pause the user set (`gap_ms`) and an entry's `entry_ms` now mean heard silence: a stored 600 is heard as
  600 ms, not as 600 ms plus the takes' edges (about 130 ms less than in a classic mix).
- A part interpreted before today benefits from the montage alone (its latches become prompt answers instead of
  collisions, its turns get room and variation); tempo changes inside a scene and the more sparing use of latches
  need *Interpret again*, which keeps takes where the direction stays the same.
- Mixes of the same takes differ in length by under 1 % from classic (*Castle Victoria*: 1105 s against 1112 s).
- Removed: `Flows._speech_bounds` (aligning the takes around turns before a mix), `mix.played_turn_ms`, the
  `PLAYED_*` constants. The listening baseline is rebuilt from git (`dialogue_natural_lab.played_montage`).
- Not built: joint take choice over a scene, reactions the text does not contain, a review pass that reads a
  performance sheet (harvest 2026-11-29), pauses inside a take, a breath as part of a pause.

## What decides the default

The owner's blind A/B `dialogue-natural` (seven trials and a rating, the same takes in every version): natural
against classic and against played on an ordinary conversation of *Castle Victoria*, a longer passage, the quarrel
and the whole scene of *Der Umzug*, the calm control, and a work that was never mixed otherwise. Natural wins
against played clearly and is the same or better against classic → it stays the default and classic is removed
after a transition. It loses to classic in ordinary passages → `store.NEW_WORK_DIALOGUE` goes back to `classic`
and the table is corrected from the notes. It loses only the quarrel → `heated` and the latch are tightened.

## How to maintain this document

Immutable decision record. Numbers of the table live in `tools/studio/creator/mix.py` and may be tuned after
listening without a new ADR; a change of principle (anchors, who decides what) needs one. Evidence:
`LEARNINGS.md` L-2026-11-70. Reference: `tools/studio/CREATOR.md` (section *Natural timing*).
