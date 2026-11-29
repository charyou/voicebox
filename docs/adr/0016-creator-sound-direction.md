# ADR-0016: Creator sound direction — a sound world per work, a soundscape per part, a stance that filters the plan

- **Status:** accepted, 2026-11-29 (implemented · technically tested · exercised through the Creator UI and routes on
  copies of three real productions with the real assistant and real recordings · **not listened to by the owner
  yet**; the levels and every choice of a recording are unproven until then)
- **Builds on** ADR-0009 (works as documents, derived state, immutable cuts), ADR-0011 (music and timing as layers of
  the cut), ADR-0012 (music as sections and themes), ADR-0014 (history). Supersedes nothing: the score, its routes and
  its mixes are unchanged.

## Context

The Creator interprets a text, casts and directs voices and lays music under them. The owner asked for the next
step: an acoustic staging — places, single sounds, deliberate silence — that the Creator develops by itself where
a work gains from it and leaves out where it does not, with real sounds, without a second Creator, without a
mandatory step, and without rendering a voice again when a sound changes. He named his own technical ideas as
hypotheses (libraries first, perhaps a generative API, a provider abstraction, a cross-project library).

What the first real runs showed (copies of *Rotkäppchen hat keine Zeit*, *Castle Victoria* and *Eine Stadt lang*;
L-2026-11-69): the assistant reads sound out of a text well and is restrained by itself; the weak layers were
everything after the plan — a ten-second ringtone for "one short ring", a café room tone reused as a ballroom, a
place left silent because one search phrase had no results, and places mixed 31 dB under the voices.

## Decision

1. **Sound is read from the text, like direction.** One assistant call per part (`sound.SOUND_INSTRUCTIONS`) decides
   a *stance*, *ambiences*, *events* and where it stays dry, from the interpretation, the work's sound world and the
   music that is planned. Every event names the words of the text it comes from; an event whose quote does not
   stand in its passage or a neighbour is dropped (a note of the author is the only other source of an event).
   Sound is planned after the interpretation and needs no audio, so a new production can ask for it and get it in
   its first mix; nothing requires it.
2. **Three objects, kept apart like character, voice and line.**
   - The **sound world** belongs to the work (`work.sounds`): places and things that have a sound, each with a
     description, search words, the length an event is heard, and the recording it uses. A place that returns
     names the same entry and therefore sounds the same in every chapter. `work.bible.sound` holds the acoustic
     identity in words.
   - The **soundscape** belongs to a part (`part.soundscape`): ambiences cover the part as consecutive stretches
     (one lasts until the next begins, like music sections; `sound: null` is a deliberate dry stretch with its
     reason); events sit at a passage, *before*, *under* or *after* it. Everything is anchored to passages, never
     to seconds.
   - The **recording** belongs to Studio (`<store>/sounds/`, decision 5).
3. **The stance is a filter over one plan, not a new plan.** Every item carries a tier (1 the story needs it, 2
   atmosphere, 3 ornament). `off | subtle | atmospheric | cinematic` decide which tiers are heard and shift the two
   levels. The director proposes a stance per part; `work.settings.sound` is the author's choice and outranks it;
   an item the author switched on or off follows the author (`off` silences everything). Turning the sound down, up or
   off therefore needs no
   assistant and no voice — a new mix, and a search only for what a fuller stance newly plays.
4. **Sound is a layer of the cut** (as music is, ADR-0011). `production.cut` asks `sound.plan` what plays, widens
   pauses for sounds that need room, renders ambience beds (looped, faded, a little lower under speech) and events
   and keeps `sound.wav` beside `voice.wav` and `music.wav`. The cue sheet lists every bed and event with its
   place in the audio and the credits its recordings ask for. A part without sound, or with the stance `off`,
   takes the path it took before and keeps its mix signature (verified by test: the off mix has the signature of
   the mix made before there was any sound).
5. **One library for all works; a source is two functions.** Every sound that is found or imported is stored once,
   by its content, with origin, licence and what was measured (`soundlib.Library`). A work names an asset and keeps
   a small snapshot (title, licence, credit, where the sound sits in the file); it never copies a file. Before
   anything is fetched the library is asked; only a recording that names the same thing is reused (words every
   room tone shares do not count). The one source that ships is **Openverse** (the open-licence catalogue that
   indexes Freesound and Wikimedia Commons): no key, no cost, real recordings with licence and attribution. Only
   CC0, public domain and CC BY are fetched. A source is `search(query, kind)` and `fetch(candidate)`; a generator
   would be one more object with the same two results. No provider framework was built.
6. **Machines check what machines can check, and say where they stop.** A recording is measured when it arrives:
   unreadable, silent or badly clipped files are not used; clipped peaks, an off-centre waveform, a steady sound
   where an event was wanted, loud moments in an ambience and a too-short ambience are warnings that travel with
   the recording. The assistant orders search results by their descriptions; nothing hears them. Whether a creak
   is the right creak is the author's verdict: every recording can be auditioned, alternatives stay one click
   away, and a choice of the author is not replaced by a later search.
7. **A note revises, it does not replace.** A note to the sound director ("only the quiet room", "the steps
   stronger", "this scene without music, keep the rain") is answered with the whole design; items keep their ids
   and what the author set on them; the previous design is kept for one-click return; music changes a note asks for
   are applied through the score's own operations.
8. **One place in the UI.** The *Music* tab became *Sound*: the mix with a by-ear comparison (full · without sound
   design · voices only — the same takes at the same places), the amount of sound, a note field, then *Scene by
   scene* (music sections, places and events in the order of the text, each with its reason and whether it plays
   now), *Sounds of this work*, and the music cards as they were.

## Rejected

- **A generative sound API as the first source** (ElevenLabs and others): paid per call, a key to manage, a licence
  per plan, and no way to try it without a purchase the owner did not approve. It fits as a second source for sounds
  no library holds; the seam is the source object.
- **Freesound's own API**: better files (originals instead of 128 kbit/s previews) but an account, a key and OAuth
  for downloads. Left as an upgrade of the same catalogue.
- **A local generative model** (Stable Audio Open and similar): the local-first answer in principle, but a
  multi-gigabyte model on a disk that is nearly full, a second GPU consumer beside the TTS server, and a server-side
  engine to own. Recorded as an opportunity, not built.
- **Procedural synthesis** (noise-based rain, wind, room tone): works offline and is licence-free, but cannot be
  judged without ears and does not cover events.
- **One joint call for music and sound**: the music call exists and is validated; a combined reply is larger and
  riskier to repair. The sound call sees the score (sections, where music is silent and why) and one job can run
  both in order.
- **Seconds on a timeline, or a mixer UI**: passages are the product's coordinates (ADR-0009, 0011); a timeline
  would break on every retake.
- **Fetching every planned sound at once**: a plan made for a fuller stance would download recordings nobody hears.

## Consequences

- A cut with sound is 48 kHz stereo and one more file (`sound.wav`, as long as the master). Draft mixes are replaced
  as before (ADR-0014); a comparison file (`without-sound.wav`) is made only when somebody asks for it.
- Recordings from Freesound through Openverse are that site's MP3 previews: good under a voice, not a master. CC BY
  recordings need a credit: the cue sheet and the manifest carry it, and `…_credits.txt` is written beside every
  export of a cut that owes one.
- Search words leave the machine (a few English words per sound, with a generic client name); no text of the work,
  no audio, no personal data. The assistant sees the same text it sees for the interpretation, plus titles and tags
  of search results.
- The history gains an aspect `sound:<part>`; the sound world travels with the work aspect and only grows on a
  restore, like the music library.
- Not built: sound anchored to a word (word times exist, ADR-0013), room acoustics on the voices, stereo placement
  of events, sound for the legacy Podcast workspace, MCP tools, a library browser page (the route exists).

## How to maintain this document

Immutable decision record. Supersede it when the three objects, the stance rule or the library's ownership change.
Practical reference: `tools/studio/CREATOR.md` (section *Sound*); export schema: `docs/creator/export-format.md`;
numbers and negative results: L-2026-11-69.
