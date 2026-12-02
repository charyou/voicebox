# ADR-0019: Moments and shorts — passages worth hearing again, and short productions made from finished mixes

- **Status:** accepted 2026-12-02 (implemented · technically tested · run with the real assistant on copies of three
  real productions (*Weihnachtslied*, *Castle Victoria*, *Grand Slams*) and on *Alice* without it; shorts built,
  rendered, exported and drawn as video through the routes and the UI · **not listened to by the owner yet**).
- **Builds on** ADR-0009 (works and parts, derived states, immutable cuts as the only source of exports), ADR-0013
  (word times), ADR-0014 (history; drafts replaced by the next mix), ADR-0016 (sound as a layer of the cut),
  ADR-0017 (natural timing: cues know where speech is heard), ADR-0018 (books: chapters, summaries, a collection's
  stories). **Changes nothing** in how chapters are interpreted, rendered or mixed.

## Context

A finished chapter is 20-45 minutes of audio. The owner wants it to be more than one episode: a library of moments
worth sharing - marked while listening, proposed by the director, turned into teasers of 15 seconds to two minutes,
alone or as a montage of passages from anywhere in the book, with the sound and music of the production, exported as
audio and as social-ready video with captions. Without rebuilding scenes, without rendering voices again, without
leaving Studio, and without a finished teaser changing when its chapter is mixed again.

What existed: every mix is an immutable cut with a cue sheet (each passage's place, take, speech span, gain) and,
when it has music or sound, its layers kept apart (`voice.wav`, `music.wav`, `sound.wav`); takes are aligned once
per take; the video template draws any cue sheet; the director already reads chapters and knows the book's arcs.

## Decisions

1. **A moment is anchored to passages, never to a mix** (`moments.json`: `part`, `from`, `to`, `skip`). Segment ids
   survive remixes, retakes, music and sound changes; the mix it was heard in is provenance (`heard_in`). It plays
   from the newest mix of its chapter that contains it - a chapter mix or a preview -, and a moment of a chapter
   without a mix is a candidate from the text and says so. Anchoring to a cut and a time range was rejected: the
   draft mix it points at is replaced by the next mix (ADR-0014), and a time range drifts with every pause.
2. **What is known about a moment is evidence, not a score** (`moments.evidence`): `heard` (every take heard by the
   author and kept), `mixed` (in a mix, not all heard), `text` (not produced); strong deliveries the screen left for
   the ears, performed events, takes with a doubt. Nothing measures whether a moment is good; the director judges
   the text and the production facts, the author's ear decides.
3. **The director is a teaser editor with its own brief** (`SCOUT_INSTRUCTIONS`, `IDEAS_INSTRUCTIONS`): what works
   for a stranger who knows nothing of the story, listening impact over literary importance, no spoilers (it is
   shown what happens later in the book), no edits that change the meaning, selective (zero is an answer; at most
   six per chapter). One call per chapter (in parallel) reads the chapter as it is heard - numbered passages with
   speaker, measured seconds, direction, verdicts, strong deliveries -, then one call turns the candidates into
   **ideas for shorts**: standalone or montage, the clips in order, how each comes in, music (none, the scenes'
   own, or a theme of the work), a recommended length, a headline, a post text, an end card. A request in plain
   words ("the three funniest moments", "introduce Scrooge") and a length lead both calls. Its answers are checked
   in code: passages exist and are heard, lengths are measured in the mix (3-240 s), a moment kept, dismissed or
   proposed before is not proposed again, an idea's clips are known moments. Earlier proposals stay until the
   author keeps or dismisses them: a second question never loses the first answer.
4. **Ideas may use part of a moment.** A trailer needs a few lines of each place, not whole scenes (found on a real
   run: whole moments made 2:30 of a 43-second trailer). The ideas step sees every line of every candidate with its
   measured length and names stretches (`"3.2"`-`"3.5"`); the director says how the *next* clip comes in, a short
   keeps on each clip how *it* comes in.
5. **Without the assistant, production facts point** (`fact_candidates`): exchanges between characters, strong
   deliveries, performed events, takes kept by ear, in windows of 12-60 s - labelled as facts, never as
   understanding (AI-enhanced, not AI-dependent). Marking, shaping and exporting never need the assistant.
6. **A short is its own small production** (`shorts/<id>/short.json`): clips (a chapter's passages, lines left out,
   a start and an end inside a line by word, the scene's music and sound kept or not, their level, the clip's
   level), a transition into each clip (hard cut, pause, crossfade, dip, through the music) whose `ms` is the silence
   heard between the two voices, an optional bed from the work's music (ducked, music alone before and after), a
   headline, a post text, an end card, a target length, a video format. Its own undo (`steps.json`), duplicates,
   deletion that keeps exported renders. Shorts are not part of the work's history: nothing about them changes a
   chapter, and a chapter's undo never changes a short.
7. **A short plays from snapshots of the mix's layers** (`shorts/sources/<id>/`: the stretch of a chapter mix around
   the clip's passages, 6 s of room on each side, layer by layer, with its cue sheet). A source is made once per
   stretch of a mix and shared by every short that uses it (about 30 MB per minute with layers). Pinning the chapter
   mix instead was rejected (it keeps 1-2 GB alive per chapter); re-mixing the clip from takes was rejected (it would
   not be the scene as heard: music, sound, timing and level of the chapter mix are the production).
8. **A short never changes by itself.** When a chapter is mixed again, each clip compares its source with the newest
   mix that has its passages - takes, the pauses between its lines, its level, the music and the sound under it,
   unproduced changes in the chapter - and says what differs (`changed`, `same`, `pending`, `gone`). The author takes
   the new recording (*Use the new recordings*) or keeps the old one (*Keep these*, then it is said quietly). A clip
   whose passages left the chapter keeps playing its recording.
9. **The montage of a short** (`moments.render`): each clip's voice is masked to its kept lines (a neighbouring line
   never leaks in; a line cut inside fades over 60 ms), the place and music under it keep their mixed balance; a
   passage left out is cut from halfway into the pause before it to halfway into the pause after it, the place
   crossfaded over 40 ms. Transitions shape only the room: a crossfade overlaps the places for the whole gap, a dip
   fades out and in, a cut switches in the middle. One gain brings the speech to -17 dB active (about -14 LUFS,
   where platforms normalise); the limiter holds -1 dBFS. A render takes about a second and never needs the server.
10. **A render is an immutable cut of the short**, in the same schema as a chapter's cut (`part.kind: short`, segment
    ids `<part>/<segment>`, a `short` block with clips, bed, headline, end card): MP3, WAV, subtitles with measured
    word times, transcript, production JSON and video come from the existing exports unchanged. A render nothing was
    exported from is replaced by the next one. The video template (`audiogram.py`) gained what a short needs and a
    chapter video does not use: the headline above the stage, the chapter label and the speakers of the clip heard
    now, an end card, titles that fit beside the small print.
11. **Marking stays in the flow of listening.** In the script, *M* keeps the passage the mix plays (and the one
    before it when the current one began less than 1.5 s ago - M is pressed after something was heard); M again on
    the lines that follow within 15 s grows the same moment; selected passages, the context menu and a button do the
    same. Moments of the chapter are marked in the text. The *Moments* tab holds the chapter's or the whole book's
    moments, the director's ideas, the shorts and the work's style for new shorts; a short opens in place.

## Consequences

- Agents use the same routes as the UI (`/studio-control/creator/works/<w>/moments…`, `…/shorts…`; reference in
  `tools/studio/CREATOR.md`). Only text goes to the assistant: passages, names, directions, verdict words - never
  audio.
- Disk: sources (seconds of a mix per clip) and renders (stereo 48 kHz, about 11 MB per minute, the newest and the
  exported ones kept). Moment previews are cached (40 files at most).
- The work's undo (Ctrl+Z) does not reach a short; inside an open short Ctrl+Z is the short's own.
- **Not built:** a spoken intro or outro (it would render a voice), per-work visual identity in the video (colours,
  cover, logo; the template is one look), a waveform editor with free cut points (cuts are at words and passage
  boundaries), stereo placement or effects on the voices of a short, publishing to platforms, MCP tools (the routes
  are the agent surface, as for the rest of the Creator). Whether a short *works* is not measured; the owner has not
  listened to one yet.

## How to maintain this document

Immutable decision record. Supersede it with a new ADR when what a moment is anchored to, where a short's audio comes
from, or the rule that a short never changes by itself changes. Practical reference: `tools/studio/CREATOR.md`
(*Moments and shorts*); export schema: `docs/creator/export-format.md`.
