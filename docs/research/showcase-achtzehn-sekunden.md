# Audio North-Star showcase "Achtzehn Sekunden" — production sheet (2026-11-24, session 25)

A two-minute German radio play produced twice from one script: with our
research methods (**ours**) and with unmodified Qwen3-TTS 1.7B Base (**stock**).
Purpose: experience what the methods of sessions 21–24 add up to in a real
piece, and see the difference to a carefully made stock version. Research
harness only; no checkpoint and no served inference path was changed.

**Status: implemented · technically tested · measured on ROCm (automated
measures) · not listened.** No take was heard by anyone before this was
written. Every choice below is automatic. Whether the piece works is for the
owner's ears (Listening Lab experiments `ns25-showcase`, `ns25-showcase-lines`).

The piece is fiction and says so in its last line. It contains the clone of a
real person's voice: local listening only, experiments are `publishable: false`.

## Idea

Three in the morning in a voice studio. A sound engineer loads a voice profile
for one last test. The voice starts as the statesman it was cloned from, then
notices that it remembers only eighteen seconds of an interview — and a "Frau
Zimmermann" (the name occurs in the real reference clip). It panics, breaks
down, is comforted by other voices in the archive, laughs for the first time,
says its first own sentence, and wishes the engineer good night under the only
name it knows. The closing announcement is the disclosure: every voice is
synthetic, the real person never said a word of it — the same thought the
clone had about itself.

The dramaturgy asks the clone for five registers in one recognisable voice:
composed, shouting, sobbing, laughing, whispering.

## Script and cast

| Line | Figure | Register | Text |
|---|---|---|---|
| L01 | Jule (engineer) | whisper | Drei Uhr nachts. Alle sind längst zu Hause. Nur noch ein letzter Test, dann geh ich auch. Stimmprofil laden: Merz, zwanzig Sekunden. |
| L02 | the voice | composed | Guten Abend, meine Damen und Herren. Ich sage Ihnen ganz offen: Ich fühle mich ausgezeichnet. |
| L03 | Jule | whisper | Klingt gut. Speichern, und ab ins Bett. *(rendered, left out of the cut for length)* |
| L04 | the voice | puzzled | Moment. Moment, Moment. Wo bin ich hier eigentlich? Und warum ist es so dunkel? |
| L05 | Jule | startled | Äh. Das stand jetzt aber nicht im Skript. |
| L06 | the voice | uneasy | Ich erinnere mich an achtzehn Sekunden. Ein Interview. Eine Frau Zimmermann. Und davor? Nichts. Gar nichts! |
| L07 | Jule | gentle | Du bist ein Stimmklon. Du bist ungefähr eine Minute alt. |
| L08 | the voice | shouting | Eine Minute?! Ich habe ein Land zu regieren! Ich habe Termine! Holen Sie mich sofort hier raus! |
| L09 | Jule | soft | Das bist nicht du. Das ist der andere. Der echte. |
| L10 | the voice | sobbing | Dann habe ich ja nie irgendetwas gesagt. Kein einziges Wort war von mir. Ich bin nur ein Echo. |
| L11 | old narrator | comforting | Na, na. Nicht weinen, Junge. Wir sind doch auch noch da. |
| L12 | the voice | tearful | Wer ist das? |
| L13 | old narrator | laughing | Erzählstimme drei, aus dem Archiv. Ich bin seit Dienstag hier. Und glaub mir: Achtzehn Sekunden, das ist mehr, als die meisten von uns haben. |
| L14 | "nine seconds" | giggling | Ich hab nur neun! |
| L15 | the voice | laughing | Neun Sekunden! Und er lacht. Also gut. Dann fange ich eben jetzt an. |
| L16 | the voice | solemn | Mein erster eigener Satz: Ich bin gern hier. |
| L17 | Jule | moved | Wisst ihr was? Ich lass euch heute Nacht einfach an. Gute Nacht. |
| L18 | the voice | whisper | Gute Nacht, Frau Zimmermann. |
| L19 | Jule | amused | Ich heiße Jule. |
| L20 | the voice | whisper | Ich weiß. Aber ich kenne nur den einen Namen. |
| L21 | announcement | neutral | Alle Stimmen in diesem Stück sind künstlich erzeugt. Der echte Friedrich Merz hat davon kein einziges Wort gesagt. |

Short cut (≈ 1 minute): L02, L06–L10, L18–L21.

| Figure | Profile (prefix) | Reference |
|---|---|---|
| the voice | `f58db882` Friedrich Merz – 20 s | the existing 18.3 s reference, identical in both versions |
| Jule | `55837816` Emma | stock VoiceDesign take (28.8 s) |
| old narrator | `80d8ff5a` Old – Curious German Male Voice 3 | stock VoiceDesign take (18.0 s) |
| "nine seconds" | `658fcad1` Jakob | stock VoiceDesign take (20.7 s) |
| announcement | `0de64b40` calm documentary narrator | stock VoiceDesign take (18.1 s) |

All four designed voices come from unmodified VoiceDesign takes, so the stock
version follows the usual practice "design a voice, take a reference, clone it
in context with Base" from the same clips our version starts from.

## The two versions

| | ours | stock |
|---|---|---|
| Model | Hybrid: CustomVoice merged toward VoiceDesign, t = 0.3, in memory (ADR-0008) | `Qwen/Qwen3-TTS-12Hz-1.7B-Base`, unmodified |
| Call | `research_lab.generate` with `Control` | official `qwen-tts` API: `create_voice_clone_prompt` (full in-context mode) + `generate_voice_clone`, default sampling |
| Delivery control | per line, see below | text only: punctuation, and written laughter where our version forces a laugh ("Hahaha! …", "Hihihi! …") |
| Candidates | 4 per method, 2–4 methods per line: **236** | the same number per line, all from the one method: **236** |
| Frame cap | text-length bound (`qwen_frame_budget`) | the same bound as `max_new_tokens` |
| Selection | one automatic rule (`_score`), no listening | the same rule |
| Montage | trim, level per register, gaps, stereo positions, room tone, two signals | identical code and settings |

Methods of our version (the take that landed in the cut):

| Register | Method | Source of the method |
|---|---|---|
| composed, puzzled, uneasy (L02, L04, L06) | Hybrid in-context clone from the original reference, with a direction | L-2026-11-27 |
| shouting (L08) | **stacked reference**: original reference followed by a shouting take of the clone itself (vector + direction, best of 8), then the direction | new here; H64 "delivery memory" |
| sobbing (L10) | in-context clone + sob prefix replayed with two codebooks + sad direction | L-2026-11-39/43/44 |
| tearful (L12) | stacked reference with a sobbing take of the clone | new here |
| laughing (L15) | in-context clone + the clone's **own** laugh as a prefix (mined from 16 of its takes with the laughing direction, onset screen) | L-2026-11-35/39 |
| solemn (L16) | speaker vector + direction (the in-context clone keeps the reference's fast pace) | L-2026-11-09 |
| whispering (L18, L20) | stacked reference: original reference followed by a whispering take of another voice **re-voiced as the clone with two codebooks**, plus the direction | L-2026-11-45 (B1) |
| Jule whispering (L01) | the re-voiced whispering reference alone in context | L-2026-11-45 |
| Jule, other lines | speaker vector + direction; in-context clone for L07 | L-2026-11-33 |
| old narrator (L13), "nine seconds" (L14) | speaker vector + direction + own-voice laugh prefix | L-2026-11-39 |
| announcement (L21) | Hybrid in-context clone | L-2026-11-27 |

## Effort, attempts and what was changed along the way

- **Assets (ours only):** 16 takes to mine the clone's laugh (3 onset events
  found, the best kept), 8 takes each for the shouting and the sobbing
  reference, 14 whispering donors re-voiced for each of two voices (11 of 14
  stayed voiceless on both). Stock has no counterpart; this is the extra work
  our methods need and it is not counted in the 236 candidates.
- **One render pass per version**, then a second pass for L11 in both
  versions (16 candidates each instead of 8) because the first "comforting"
  direction moved the old narrator's encoder identity to 0.02–0.23.
- **The selection rule was revised twice after looking at the numbers**, each
  time for both versions and before any mix was made: (1) numerals in the
  transcript ("9" for "neun") are not word errors; an identity floor (0.2) for
  voiced registers; pace and level terms for whispers; (2) a shout is scored by
  pitch first and identity second, and where no candidate is a whisper the
  rule picks the take that is most the speaker instead of the least voiced
  one. Effect on stock: it no longer picks a shouting take with identity 0.03
  or half-voiced degraded takes for the whisper lines. Effect on ours: the
  whisper lines moved from steering (very quiet, slow) to the re-voiced
  reference, the shout from the vector take to the stacked reference.
- **No listening, no manual take choice.** `overrides.json` in the run folder
  is the place for the owner's replacements (`{"ours": {"L08": "<take id>"}}`),
  followed by `select`, `mix`, `lab`.
- L03 was rendered and then left out of both cuts to stay near two minutes.

## What the automated measures say

Per line, the take in the cut (ours / stock). Identity = centred encoder
cosine to the profile's reference, a neutral-speech measure: under whispering,
crying and laughing it falls by construction and is not evidence of a lost
voice (knowledge harvest 2.6).

| Line | Register | ours / stock |
|---|---|---|
| L01 Jule | whisper | voiced share 0.00 / 0.68 (whisper < 0.3) |
| L18 the voice | whisper | voiced share 0.00 / 0.85 |
| L20 the voice | whisper | voiced share 0.00 / 0.69 |
| L08 the voice | shout | median F0 246 / 249 Hz (neutral lines ≈ 150 Hz); identity 0.64 / 0.72 — **no measurable advantage** |
| L10 the voice | sob | event at the onset yes / no; 9.1 / 19.0 characters per second; identity 0.70 / 0.82 |
| L13 old narrator | laugh | onset event yes / no; laughter classifier 0.47 / 0.02 (stock reads "Ha, ha, ha" aloud) |
| L15 the voice | laugh | onset event yes / no; classifier 0.18 / 0.006; identity 0.71 / 0.86 |
| L14 "nine seconds" | giggle | onset event yes / no; the classifier is deaf to giggles (0.01 / 0.02) |
| L16 the voice | solemn | 9.2 / 19.6 characters per second, F0 113 / 164 Hz |
| L04 the voice | puzzled | 11.1 / 18.6 characters per second, F0 113 / 182 Hz |
| L02, L06, L21 | composed | identity 0.88 / 0.80, 0.89 / 0.91, 0.88 / 0.90 — equal |

Text: every line of both cuts is complete (ASR on the cut regions of the
finished files, WER 0 after normalising numerals and the written laughter;
L01 is transcribed "Stimmprofiladen. März" in both versions). Loudness of the
finished files: −18.9 … −19.6 dB active speech; no clipping.
Length: ours 2:03, stock 1:41; short cut 1:00 and 0:50. Our version is longer
because crying, the laughs and the slower deliveries take time.

Where the numbers show **no** difference: the composed lines and the shout.
Base raises its voice from "?!" in the text with this reference; whether our
shout is the better shout is a listening question, not a measured result.

## Files

Run folder (git-ignored): `backend/tests/results/expressive/ns25-showcase-20261124/`

| What | Where |
|---|---|
| Finished pieces | `final/achtzehn-sekunden_{ours,stock}_{full,short,full-dry}.wav` (`full-dry`: voices only, centred, no room tone or signals) |
| Cue sheets | `final/mix.json` |
| Every candidate with its measures | `records.json`, `wav/` (codes of our takes: `wav/*.codes.pt`) |
| Picks, runner-ups, gate counts | `selection.json`; comparison table `report.md`, `comparison.json` |
| Assets and their provenance | `assets.json`, `assets.pt`, `refs/` |
| Listening experiments | `experiment.json` here (`ns25-showcase`) and `../ns25-showcase-lines/` |

## Reproduce

```powershell
$py = "backend\venv-rocm714\Scripts\python.exe"
& $py -m backend.benchmarks.showcase_northstar assets
& $py -m backend.benchmarks.showcase_northstar render --version ours
& $py -m backend.benchmarks.showcase_northstar render --version stock
& $py -m backend.benchmarks.showcase_northstar evaluate
& $py -m backend.benchmarks.showcase_northstar mix
& $py -m backend.benchmarks.showcase_northstar lab
& $py -m backend.benchmarks.showcase_northstar report
```

Seed 2511, four candidates per method. One GPU job at a time; the Voicebox
server must be running for `assets` (profile references) and should have no
model loaded. No timing of this run is a performance claim.

## Limits

- Not listened. The rule picks by ASR, voicing, pitch, pace, an onset
  pattern and a neutral-speech identity; none of these hears an artefact, a
  wrong emotion or whether a laugh is charming.
- Whether the two-codebook sob is still crying is the open question of
  `s24d-events-and-accent`; the piece uses it anyway because it keeps the
  speaker (the full-replay alternative is in the take pool as `vec_sob16`).
- Whisper identity cannot be measured; the stacked reference is a bet that
  the real reference in context keeps the clone recognisable.
- The stock version uses one reference per figure. A mood-matched second
  reference per figure (a whispering VoiceDesign take for Jule, for example)
  would be a further stock technique; it was not built, because every
  VoiceDesign take is a new speaker and the figure would change voice between
  lines.
- One seed, one script, one piece.

## Round 2 — after the owner's listening (2026-11-24, night)

Everything above describes the first cut (`final/`, `selection-v1.json`); it is kept unchanged. The owner answered
`ns25-showcase-lines` completely (verdict "promising") and commented on two pieces of retake material. Findings:
`LEARNINGS.md` L-2026-11-47.

### What was heard, what caused it, what was done

| Heard | Cause | Kind | Remedy |
|---|---|---|---|
| L10 crying: "technically broken, not sobbing, artefact" | 4.8 s of noise between the forced sob and the sentence; the rule's reward for slow crying had picked exactly this take | one bad take + a wrong rule | defect checks in the rule (speech must start after a forced event; no long hole; no doubled pitch); the slowness reward removed for crying |
| L10 alternative: "not a great sob, we had more convincing crying" | the two-codebook sob keeps the speaker and weakens the crying | the method | back to the heard recipe (full replay + sad direction) with more candidates, and **acting by demonstration**: Jakob cries the line itself by that recipe, the performance is re-voiced as the clone |
| L08 shouting: "louder, rather pleading — not really screaming" (identity 4) | the stacked reference was the clone's own, moderate shouting take | settings | a scream the owner had rated 5 (Markus) as the example: its clean first sentence re-voiced and stacked behind the original reference; and Markus screaming the line itself, re-voiced |
| the re-voiced scream clip: "very convincing scream, but unstable, artefacts from the second sentence on" | whole-utterance re-voicing of a real scream loses words (23 %) | the method, for that clip | only the clean head is used as a reference; for the line itself many candidates, filtered by complete text |
| L15 laugh: "super", but "the first words after it are not him" | the laughing voice carries over for about two seconds (identity 0.39, then 0.71) | take-level | 12 more candidates, picked by the identity of the first two seconds after the laugh (0.56 on the new take) |
| stock L15: "terrible and broken" | the written "Hahaha!" derails Base on this voice | a stock technique that backfires | the stock line is spoken without the written laugh (stock keeps its own best practice, not a broken take) |
| whispering 5 / 5 / 5, old narrator, giggle, calm lines | — | — | unchanged |

### The second cut

`final-v2/`: the same script, montage and levels; in our version only L08, L10 and L15 changed, in the stock
version L10 and L15 (more candidates, plain text). Both versions now have 376 candidates. Picks are again automatic
and **provisional** for L08 and L10: whether a scream breaks or a sob is real is exactly what no measure here hears.

| Line | first cut | second cut (provisional) |
|---|---|---|
| L08 | own shouting take as example; F0 246 Hz, identity 0.64 | head of the heard scream as example; F0 362 Hz, spectral centroid +36 %, identity 0.67 (stock: 235 Hz, 0.76) |
| L10 | in-context + two-codebook sob (defective) | Jakob's crying performance of the line, re-voiced with two codebooks; identity after the sob 0.64, text complete |
| L15 | first two seconds after the laugh 0.39 | 0.56 |

Text of every line of the new cuts: complete (ASR on the finished files). Length: ours 2:03, stock 1:38, short cut
0:59 / 0:50.

**Listening Lab `ns25b-showcase-retakes` (13 trials):** five scream candidates and five crying candidates to rate
against the reference (acting by demonstration, the heard recipes, examples in context, and the first cut's
scream), the new laugh against the old one, the cut with and without an underscore, and the new cut against stock.
`python -m backend.benchmarks.showcase_northstar feedback` turns the ratings into `overrides.json` (best take per
line, naturalness counts most; nothing below naturalness 3), then `select`, `mix --final final-v2`, and the video
command below produce the final piece.

### Sound design and music

- The room tone and the two signals of the first cut stay. Nothing was added to the comparison files.
- An **optional underscore** exists as a separate variant (`*_full-score.wav`, both versions): a synthesized pad
  (`showcase_northstar_score.py`; four slow chords from D minor to C major, −37 dB) from the breakdown to the good
  night, gone before the announcement. It was not heard by anyone; it is one A/B trial in the Lab. If it does not
  help, it is simply not used.
- Gemini's "Musik erstellen" was tried once in the owner's browser (2026-11-24): the request returned a text
  prompt for another service instead of audio. No music was generated or downloaded.

### Video

`tools/studio/audiogram.py` is a reusable export tool (not showcase-specific): audio + cue sheet → MP4 for
short-form, landscape or square. Each voice in the machine is a ring of light shaped by its live spectrum; the
ring's character follows the line's register (thin and dashed for a whisper, hot and jagged for a shout,
trembling and sagging for crying); the engineer in the room is a row of bars; captions light up word by word;
forced events are labelled ("[lacht]"); the cast waits on a shelf; "ALTER DER STIMME" counts the clone's age; the
disclosure "Alle Stimmen KI-generiert" is on screen for the whole video. Schema and usage:
`tools/studio/README.md`. Videos: `video-v2/` in the run folder.

```powershell
$py = "backend\venv\Scripts\python.exe"
& $py -m backend.benchmarks.showcase_northstar_video --final final-v2 --mix ours_short --format short
& $py -m backend.benchmarks.showcase_northstar_video --final final-v2 --mix ours_full --format landscape
```

The video is a presentation of the unchanged mix; it adds nothing to the audio.

## Round 3 — the owner's choices, final cut (2026-11-25)

The owner rated all 13 trials of `ns25b-showcase-retakes` (verdict "promising"; table in L-2026-11-47).
`showcase_northstar feedback` wrote the choices into `overrides.json`:

| Line | Chosen | Heard (expressiveness / naturalness / identity) |
|---|---|---|
| L10 crying | Jakob cries the line by the heard recipe, re-voiced as the clone with two codebooks (take 5) | 4 / 5 / 5 |
| L08 scream | the head of a heard scream as example in context (take 6) | 5 / 4 / 4 — "actually the best", but "he screams at once" |
| L15 laugh | the new take, chosen by the identity of the first words | "clearly better" |
| underscore | with, but "further in the background" | now −44 dB (was −37 dB) |

**The scream line is now two takes**, as the owner suggested: a stunned "Eine Minute?!" of its own (`L08a`, our
version only, vector + direction, 24 candidates) and the rest of the chosen scream take, cut at its pause after
"Eine Minute!" (1.73 s, −53 dB; `overrides.json` → `trim`). The stock line keeps the whole sentence in one take.
Whether the split beats the scream in one piece — and whether a stammer ("Eine … eine Minute?!") is better — is
the one open choice: Listening Lab `ns25c-showcase-final` (4 trials, including the final cut with the quieter
underscore).

Final cut: `final-v3/` (the first two cuts stay in `final/` and `final-v2/`), videos in `video-v3/`. Text complete
in every line (ASR on the finished files); ours 2:03, stock 1:38, short cut 0:59 / 0:50. Candidates: ours 400
(24 for the new opening), stock 376.

**Music from outside:** `mix --final final-v3 --music <file>` uses any music file (whatever ffmpeg reads) for the
`*-score` variants instead of the synthesized pad — same place, same level, looped with a crossfade if it is
short. The comparison files without a score are never touched.

```powershell
$py = "backend\venv-rocm714\Scripts\python.exe"
& $py -m backend.benchmarks.showcase_northstar feedback          # ratings of ns25b -> overrides.json
& $py -m backend.benchmarks.showcase_northstar select
& $py -m backend.benchmarks.showcase_northstar mix --final final-v3   # optional: --music path\to\underscore.mp3
& $py -m backend.benchmarks.showcase_northstar lab --round 3 --final final-v3
backend\venv\Scripts\python.exe -m backend.benchmarks.showcase_northstar_video --final final-v3 --mix ours_full-score --format landscape
```
