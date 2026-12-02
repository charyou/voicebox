# Creator export format — `voicebox-creator-production/1`

Every export of the Creator is derived from one immutable **cut** of one part (a chapter, an episode, a text).
A retake or a changed pause makes a *new* cut; earlier cuts and their exports stay exactly as they were.

```
data/studio-creator/works/<work>/cuts/<part>/
  latest.json                      {"cut": "c003", "folder": "c003", "at": "...", "duration": 142.82}
  c003/
    master.wav                     the finished mix (mono, 24 kHz, 16-bit; with music: stereo, 48 kHz, 16-bit)
    voice.wav, music.wav           only in a cut with music: the voices alone (mono 48 kHz) and the music bed (stereo)
    sound.wav                      only in a cut with sound design (ADR-0016): places and single sounds (stereo 48 kHz);
                                   voice.wav is kept beside it too. Each layer is as long as the master.
    without-sound.wav              a listening aid, made when somebody compares in the UI: the mix without sound.wav
    cut.json                       the cue sheet the exports are made from (internal; includes a draw envelope)
    measured.json                  the master's true peak (dBTP, 4x oversampled), measured on the first MP3 export
    exports/
      <work>_<part>_c003.wav       the mix itself under a publishable name (a hard link of master.wav where the file
                                   system allows it, else a copy; both are never written in place)
      <work>_<part>_c003_192k.mp3  MP3 (128 / 192 / 256 / 320 kbit/s; needs ffmpeg); lowered by the excess + 0.3 dB when
                                   the master's true peak is above -1 dBTP (the file record says `true_peak_trim_db`)
      <work>_<part>_c003.json      the production manifest described below
      <work>_<part>_c003.srt       subtitles (SubRip)
      <work>_<part>_c003.vtt       subtitles (WebVTT)
      <work>_<part>_c003_transcript.md
      <work>_<part>_c003_takes.zip raw takes + production.json + master.wav (+ voice.wav, music.wav, sound.wav) + README.txt
      <work>_<part>_c003_credits.txt the recordings of the sound design and the credit each licence asks for; written
                                   beside every export of a cut that owes a credit, or on request (`credits`)
      <work>_<part>_c003_<format>.mp4 (+ .srt)   video: landscape | short | square
```

A pipeline that always wants the newest state reads `latest.json`, then the manifest in that folder.

## The manifest

```jsonc
{
  "schema": "voicebox-creator-production/1",
  "work":  {"id": "the-bliss-protocol", "title": "The Bliss Protocol", "kind": "drama", "language": "en"},
  "part":  {"id": "p001", "title": "The Bliss Protocol", "kind": "episode", "revision": 61},
  "cut":   {"id": "c003", "created_at": "2026-11-25T13:55:10Z", "duration": 142.82, "sample_rate": 24000, "channels": 1},
  "files": {"mp3": "..._192k.mp3", "wav": "....wav", "srt": "....srt", "manifest": "....json", "stems": "..._takes.zip"},
  "speakers": [
    {"id": "picard", "name": "Picard", "role": "character",
     "voice": "Patrick Stewart", "voice_id": "<profile id>", "voice_kind": "cloned"}   // cloned | designed | preset
  ],
  "scenes": [{"id": "sc01", "title": "The Meadow", "mood": "Brittle then easy", "direction": "..."}],
  "segments": [
    {
      "id": "s0029",                 // stable for the life of the part; a split keeps the id on the first beat
      "index": 27,                   // position in this cut
      "scene": "sc01", "speaker": "picard",
      "role": "speech",              // speech | narration | tag | heading
      "start": 91.84, "end": 93.65, "duration": 1.81,      // seconds in the finished audio (measured)
      "text": "I am not trying.",    // the wording of the document
      "spoken": "I am not trying.",  // what the speech model was given (reading form)
      "source_span": [1412, 1428],   // character span in the part's source text; null after a wording edit
      "direction": {"emotion": "icy restraint", "intensity": 2, "instruct": "Icy and barely audible ..."},
      "pause_before_ms": 330, "gain_db": -5.4,   // negative when the line comes in over the one before
      "entry": "interrupt",          // only when the line latches, overlaps, interrupts or comes in together (ADR-0011)
      "cut_off": true,               // only on a line that the next one interrupts: its end in the audio is earlier than its take's
      "take": {"id": "<generation id>", "engine": "qwen_custom_voice", "instruct": "...", "seed": 123,
               "offset_s": 0.03, "duration": 1.84, "reason": "revise", "screen": "ok",
               "file": "takes/0028_s0029_picard.wav"},      // present when raw takes were exported
      "words": [                     // when the takes are aligned (server POST /align; ADR-0013): one entry per word of
        {"text": "I", "start": 91.86, "end": 91.95, "estimated": false},          //   `text`, seconds in the finished audio
        {"text": "am", "start": 92.02, "end": 92.16, "estimated": false},
        {"text": "not", "start": 92.2, "end": 92.41, "estimated": true},         // aligner unsure: shared out between
        {"text": "trying.", "start": 92.45, "end": 93.6, "estimated": false}     //   sure neighbours, never presented as measured
      ]                              // a word an interruption cut before it was heard: {"text", "start": null, "cut": true}
    }
  ],
  "music": [                         // empty without music (ADR-0011, ADR-0012): one entry per continuous bed
    {"cue": "b01", "theme": "t01", "sections": ["a01"], "track": "m01", "title": "Puls", "start": 0.0, "end": 83.49,
     "fade_in_s": 2.5, "fade_out_s": 3.5, "level_db": -21, "duck": true, "swell_db": 7, "offset_s": 0,
     "levels": [[122.47, 147.87, -4]]}   // stretches where a section is quieter or louder (seconds, dB)
  ],
  "sound": [                         // empty without sound design (ADR-0016), sorted by start
    {"kind": "ambience", "id": "b01", "sound": "fx02", "name": "Hedwigs Küche", "asset": "99254eae2a7dee1c",
     "title": "room tone medium apartment kitchen night quiet", "start": 78.95, "end": 209.6, "level_db": -23.0,
     "items": ["m03"], "license": "cc0", "source": "https://freesound.org/people/…/sounds/…"},
    {"kind": "event", "id": "e01", "sound": "fx03", "name": "Festnetzklingeln", "asset": "…", "title": "Phone Old Landline Ringing",
     "start": 79.85, "end": 80.92, "level_db": -13.0, "segment": "s0026", "where": "under",   // before | under | after
     "license": "cc0", "source": "https://freesound.org/…"}
  ],                                 // level_db: relative to the active level of the speech
  "credits": [                       // one entry per recording of the sound design
    {"asset": "53075881ad16d8f1", "title": "small cafe ambience", "creator": "Tomlija", "license": "by",
     "source": "https://freesound.org/people/Tomlija/sounds/99632",
     "credit": "\"small cafe ambience.wav\" by Tomlija is licensed under CC BY 3.0. …"}   // null: nothing has to be said
  ],
  "timing": {
    "unit": "seconds",
    "segment_times": "measured (positions in the finished audio)",
    "caption_times": "from word times where segments have them, else shared out by characters",
    "word_times": "forced alignment for 30 of 30 segments",   // null when no take of the cut is aligned
    "word_times_note": "segments[].words: ..."
  }
}
```

Guarantees (tested in `backend/tests/test_studio_creator.py`):

- segments are in playing order; they never overlap unless a segment carries an `entry` (`overlap`, `interrupt`,
  `together`), which says so; the last `end` is inside the audio; `cut.duration` equals the length of `master.wav`;
- a music cue's `level_db` is the bed's active level under speech relative to the speech; where nobody speaks for at
  least 1.2 s a ducked bed rises by 7 dB; `end` is the end of its last passage plus its tail, the fade follows;
- `text` equals `source[source_span]` for every unedited segment;
- the manifest of an older cut never changes when a newer cut is made;
- `take.reason` tells where a take came from: `first`, `update` (a change), `retake`, `revise` (a note),
  `auto-retake` (a failed screen).

Word times come from forced alignment of each take's spoken text (MMS_FA in the Voicebox server, once per take,
cached under `works/<work>/words/`); without an aligning server they are absent and captions inside a segment are
an estimate that says so. Not in the manifest: the assistant's internal prompts, voice reference audio.

## Natural timing (ADR-0017, ADR-0015)

A cut mixed with natural timing says so in `cut.json` (`"timing": "natural"`; a cut of the experimental first step
says `"played"`) and its cues carry `speech_start` and `speech_end` (seconds of the piece: where the heard speech
of the line begins and ends; for an interrupted line the end of its last *written* word), `heard_gap_ms` (the
silence before the line, from the last audible speech before it; negative when it starts while another voice is
still heard) with `pause_why` (the reasons, e.g. `["turn", "brisk", "short reply"]`), and `runon_s` on an
interrupted line that was performed in full flow (how long the voice went on past its written words, under the
voice that cut in). `pause_before_ms` in the manifest (`gap_ms` in the cue sheet) is that heard silence; in a
classic cut it is the gap between the edges of the two takes, which is about 130 ms less than what is heard. Such a line's take was rendered from more words than the passage has: `take.text` is what was
rendered, `take.runon_words` how many of its words are the passage. `segments[].words`, subtitles and the
transcript contain the passage's words only. A raw take in the take archive is the whole take, continuation
included; rebuild a mix from `start`, `end` and the take's `offset_s`, never from the whole file.

## Shorts (ADR-0019)

A short is rendered into cuts of its own, in the same schema, so every export above works on it unchanged:

```
data/studio-creator/works/<work>/shorts/<short>/
  short.json                       the short: clips, transitions, bed, headline, end card, renders
  cuts/<cut>/master.wav            the short (stereo, 48 kHz, 16-bit; speech at about -14 LUFS, true peak at most -1.1 dBTP)
  cuts/<cut>/voice.wav             its voices alone (mono 48 kHz; drives the video's picture)
  cuts/<cut>/cut.json, exports/    as for a chapter; file names use the short's title in place of the part's
data/studio-creator/works/<work>/shorts/sources/<source>/   the stretches of chapter mixes the clips play from
```

Differences in the cue sheet and the manifest: `part` is the short (`{"id": "sh001", "title": …, "kind": "short"}`);
a segment's `id` is `<part>/<segment>` of the chapter it comes from (`p003/s0042`; a passage used twice gets
`#2`), with `part` and `passage` beside it and `clip` naming the clip; `start`/`end` are seconds of the short; a line
started or ended inside by the author carries `words_from`/`words_to` (indices into the passage's words) and its
`text` is the words heard; `take.offset_s` is the point of the take where the line begins in the short. `music` lists
the bed (a theme of the work) if there is one; `credits` the recordings of the chapters' sound design that are heard.
`cut.json` adds `short`: `{hook, end_card, caption, format, clips: [{id, part, part_title, cut, source, from, to,
start, end, voice_start, voice_end, transition, estimated_cut, music, sound}], bed, gain_db, estimated, sources,
signature, qa}`; `qa` is what the render measured of itself: `{ok, problems, lufs, true_peak_db, leak_db, clipped,
silences: [{clip, asked_ms, heard_ms}]}`. The take archive (`stems`) is not offered for shorts.

## Rebuilding the mix from raw takes

For every segment: load `take.file`, skip `take.offset_s` seconds, trim trailing silence, apply `gain_db`, place it
at `start` (a `cut_off` segment ends at its `end`, with a 60 ms fade). With music, the voice and the bed are also
exported separately (`voice.wav`, `music.wav`), so either can be replaced in another editor. The montage itself (`tools/studio/creator/mix.py`) also applies a soft-knee limiter (knee 0.7, ceiling
0.89) to the summed signal.
