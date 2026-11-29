# ADR-0015: Played dialogue — turns timed from word to word, held moments, interruptions in full flow

- **Status:** accepted as an **experimental, opt-in** capability, 2026-11-29 (implemented · technically tested ·
  produced through the real stack on two scenes · **not listened to by the owner yet**: Listening Lab experiment
  `dialogue-played`). The classic way stays the default and is unchanged.
- **Builds on** ADR-0009 (works as documents, immutable cuts), ADR-0011 (entries: latch, overlap, interrupt, together;
  scene tempo), ADR-0013 (word times by forced alignment). **Amends ADR-0013, decision 3:** a take is no longer
  aligned with every first mix but when something needs its words (below, decision 5).

## Context

The owner's remaining weakness: quick dialogue, interruptions and emotional exchanges sound "wooden" — assembled
takes rather than a scene played together, even with tight timing. Measured before anything was changed
(L-2026-11-67):

- **The mix timed files, not speech.** A pause was measured from the end of one take's audio to the start of the
  next. A take carries a soft start and a tail the listener does not hear as speech (about 100 ms and 140 ms in
  the median, each varying by 100 ms). In *Castle Victoria* (452 aligned takes) a `latch` asked for 40 ms and was
  heard after 273 ms (121–1001 ms); an ordinary turn asked for 230–300 ms and was heard after 506 ms. The pauses
  were both longer than the direction and random with respect to it.
- **An interruption was not an interruption.** The interrupted line was rendered complete (told to "break off")
  and cut 220 ms before the end of its *file*. In the test scene the voice that cuts in started 7 ms *after* the
  last word in the median (−99 … +73 ms): nobody ever spoke at the same time.
- **A scene had one tempo.** The moment a quarrel tips into something quiet got the same 135 ms as the quarrel.
- The director was not the weak layer: it had set five interruptions, six latches and a heated tempo correctly.
  The layers did not meet: what the director asked for was not what the montage made audible.

## Decision

1. **A second way of timing dialogue, `played`, chosen per work** (`work.settings.dialogue`, *Cast & world* →
   *Dialogue*). `classic` is the default, takes the unchanged code path, and mixes bit-identically to before for
   the same takes (verified on real audio and by test). `played` is part of a cut's signature and is recorded in
   the cue sheet (`timing: "played"`).
2. **Turns are timed from the last word to the first word.** In `played`, a turn between two characters inside a
   scene and every entry are placed so that the pause the document asks for is the pause that is heard
   (`mix.assemble(timing="played")`; speech marks from the cached word alignment of the takes around the turn, the
   take's padded edges when it cannot be aligned). Narration, tags and one voice carrying on keep the classic
   placement: the owner is content with them. A line directed as quiet, soft or sad does not inherit a brisk or
   heated scene tempo.
3. **A held moment is an entry.** `beat` joins latch, overlap, interrupt and together: silence as the reaction
   (default 900 ms from word to word). The director may set it (`t`), a note may, the inspector may. The classic
   mix treats it as an ordinary turn, so the director's new option cannot change a classic production.
4. **An interrupted line is performed in full flow.** In `played`, a line someone interrupts is rendered with a
   continuation nobody is meant to hear — written once per line by the assistant (`director.continuations`, text
   only), stored on the passage (`segment.runon`, bound to the passage's words) — and without the instruction to
   break off. The take is aligned when it is screened; the end of the written words must be found in it
   (`take.runon.text_end_s`), otherwise the take fails and is taken again. In the mix the other voice comes in
   inside the last written word and the interrupted voice runs on under it — to the end of the next word where one
   ends in time — while it gives way in level.
   **The continuation is never part of the work:** it is not in the text, the transcript, the subtitles or the
   production JSON; a run-on take is never heard past its written words by more than `mix.RUNON_MAX_S` (0.65 s),
   in any mix (the classic mix and a take nobody interrupts end with the written words); played by itself in
   Studio a run-on take ends with its written words (`audition_path`); how far a cue ran on is in the cue sheet
   (`runon_s`). Without the assistant or the server's word alignment the line is performed as broken off, as
   before, and the job says so.
5. **Word times are found when something needs them.** A cut no longer aligns every take. Played dialogue aligns
   the takes around turns before it mixes; a run-on take is aligned when it is screened; a video, subtitles, the
   production JSON and the take archive align what is missing before they are made. The cache per take (keyed by
   the text the take was rendered from) is unchanged: a mix change, another cut or another export never aligns
   again. A plain audio production never loads the aligner (1.2 GB on the device, up to a minute on first use).
6. **The director is told what a mix does.** The prompt for a note now carries, per line, the pause that was asked
   for and the pause that is heard in the current mix (`words.heard_timing`, from the cut's speech marks or cached
   word times; never a server call), so "this reaction comes too late" is answered with a number.

## Consequences

- Switching a work to `played` records only its interrupted lines again (5 of 21 in the test scene, 42 s including
  the assistant call) and mixes anew; switching back takes the earlier takes and timing back without rendering.
- A passage whose pick is a run-on take says so in the script ("runs on") and in the take list.
- Captions of a played cut may overlap where people really speak at the same time; overlapping silent edges do not
  count as that.
- Whether any of this sounds better is not decided by a measure. The owner's blind A/B (`dialogue-played`: the
  quarrel, timing alone, the interruption method, how long the voice runs on, the turn of the scene, the whole
  scene, a calm control) decides whether `played` becomes the default for new works, whether only the timing
  does, or whether it stays a tool for quick scenes.
- Not built (the next chances, harvest `docs/harvest/2026-11-29-dialogue-played.md`): choosing takes jointly over a
  scene, reactions the text does not contain (backchannels), a review pass in which the assistant reads a
  performance sheet of the takes and proposes retakes, tempo that changes inside a scene.

## How to maintain this document

Immutable decision record. When the listening verdict changes the default, write a new ADR that supersedes
decision 1. Practical reference: `tools/studio/CREATOR.md`; cue-sheet fields: `docs/creator/export-format.md`.
