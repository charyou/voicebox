# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 36 — 2026-12-02 — The director's shorts to hear in Research; short and long

On `main` (owner's choice); `main` pushed to `origin` at `5f1ab2b` at the owner's request, the commits after it local.
Studio companion + UI; no server, engine or checkpoint change. Findings: L-2026-12-77.

### Changes

- **Listening Lab:** a take may carry `note` (*Why this take*: in the take list, in a rating trial, after an A/B
  reveal); new criterion `pull` ("Want to keep listening"); loudness (`lufs`) as a known measurement.
- **Director lab:** `listen` renders lab ideas (and ideas kept in a store) exactly as the Creator renders a short,
  read-only from the chapter mixes; older results are replayed from their stored answers; the same stretches
  proposed by two versions are one take. `experiment` publishes them as `moments-director` (33 shorts, 8 trials).
  `run --scouts <version>` asks only the ideas step again.
- **Director v3:** three kinds of material as equals (moments that land at once; stretches that hold, narration as much
  as dialogue; pieces that could become something new beside others, `echo`); length earned, never a goal; strength
  relative to the chapter. Ideas by use (`use`: a story clip, a feed short, a listening sample, a montage), only for the
  uses the material really serves. A length the author asks for decides (an idea more than half again as long is set
  aside). The Moments tab shows `echo` and `use`.

### Validation

Moments 14 + lab store 11 tests passed; Ruff clean on touched code; typecheck clean; 58 contract tests passed. Real
assistant on four works and two requests (about 18 calls): v3b ideas range 13-82 s (v1: 19-51, v2: 6-40); 10 of 26
moments mostly narration (v2: 2 of 22); the Scrooge request answered with v1's 58 s portrait; a bookshop sample request
answered with 51-97 s passages. 33 shorts rendered, every render within -14.2 to -15.3 LUFS; the experiment checked in
the dev Studio. Not run: listening, the broad suites, MCP.

- **Brackets read aloud (ADR-0020):** a round bracket is a gloss (read as an apposition), an aside (between
  pauses), a quote, a direction (not read) or an omitted note - in the reading form only. Rules find every bracket;
  the assistant classifies and reads (text only); `brackets.check` keeps every word outside and the bracket's own
  words. New passages are read after an interpretation; produced passages are offered the reading in *Script* →
  *Brackets* and change only when taken (then *Reading changed*, a new take). 40 brackets in the owner's works
  (L-2026-12-78).
- **Cuts inside a line:** a clip that starts or ends at a word is cut where the voice is quietest between that word
  and the next (measured in the recording), not at a fixed 140 ms after it, which let the next word begin (owner's
  report; 60 ms of "gerne" measured in their short). New per clip: fade out from the end word (1.5 or 3 s), the
  subtitles ending with "…". Shorts with a cut inside a line render again; others keep their render.

### Harvest

`docs/harvest/2026-12-02-reading-interpretation.md`: the speech model already paused at brackets (0.5-0.7 s; the gloss
was the audible problem - ADR-0020 addendum, L-2026-12-78); reading forms are rare, per passage, and the director's
skip the quote/capital cleanup (L-2026-12-79); the Creator's reading layer, its risks and what stays untouched.

### Heard

The owner did the 8 trials (inconclusive; no length bias either way; strongest pull: character and mystery, the montage
pull 5) and then found the director working very well in the Creator: no change for now (L-2026-12-77, *Heard*).

### Not done

Word-level start and end for moments, so that a narrated passage can be cut inside
by the director. A montage step of its own (only if the ear says montages are worth it).

### Files

`tools/studio/creator/{moments,moment_service}.py`, `tools/studio/lab_store.py`,
`app/src/studio/{CreatorMoments.tsx,creator.ts,ListeningLab.tsx,research.ts,lab.css}`,
`backend/benchmarks/moments_director_lab.py`, `backend/tests/{test_studio_creator_moments,test_studio_lab_store}.py`,
`tools/studio/{CREATOR,LAB}.md`, `LEARNINGS.md`, `HANDSOFF.md`, `Changelog_Fork.MD`, `CHANGELOG.md`.

## Session 35 — 2026-12-02 — Moments and shorts in main and in the owner's works; quick wins; a teaser editor with better instincts

`main` fast-forwarded to `feature/creator-moments` and declared the fork's integration line (AGENTS.md/CLAUDE.md
§4, at the owner's request); new work on `feature/moments-director` (nothing pushed). Studio companion + UI; no
server, engine or checkpoint change. Findings: L-2026-12-76.

### Changes

- **Transfer of the director's results** (`creator/transfer.py`: `copy_moments`, CLI `transfer moments <src> <dst>
  <work> [--dry-run]`): moments, ideas and shorts of one work merged into the same work of another store - anchors
  verified by id and text, taken ids renumbered (a renumbered short is rendered again), references followed (a
  moment of the author that an idea needs comes along as a proposal with a note), sources and renders hard-linked
  and verified, `moments.json` written last. Run on *Weihnachtslied*, *Castle Victoria (copy)* and *Grand Slams* of
  the owner's store.
- **A section break is not a passage** (`moments.is_heard`): a "* * *" stage passage made a moment look unproduced.
- **Quick wins:** quoted words keep their measured times (`words._norm`); the WAV export is a hard link of
  `master.wav`; `mix.loudness_lufs` and `mix.true_peak_db` (BS.1770, 4x oversampled); an MP3 is encoded lower only
  when its master's true peak is above -1 dBTP (`measured.json`); every short render measures itself
  (`moments.check`: leaks, silences, LUFS, dBTP, clipping), is lowered above -1.1 dBTP, and the editor shows it.
- **The teaser editor's second brief** (`moments.SCOUT_INSTRUCTIONS`, `IDEAS_RULES`): a social-media editor's
  stance (the strongest teaser is often not the introduction; recognition, setup and payoff, performance, start late
  and end early); moments carry `form` (beat · scene · arc), `strength` 1-5, `opening`, `payoff` and a kind in the
  director's words; strength below 3 is dropped; no length anchor unless the author asks (the work's style target is
  `null` by default; the old 30-60 s default is read as `null`); the ideas step sees candidates strongest first and
  keeps a beat as short as it is (under about six seconds with the line before). Deduplication keeps a beat nested in
  a scene (`same_range`) and one moment per text across versions (`text_key`); production facts find beats (a question
  answered short by another voice). UI: form chip, strength, payoff; "Material decides" as a length.
- **Director lab** (`backend/benchmarks/moments_director_lab.py`): two versions of the brief on the same copies, text
  only, side by side.

### Validation

Moments suite 13 passed; the other Studio suites 150 passed; Ruff clean; typecheck clean; 58 contract tests passed. The lab on
four works with the real assistant (about 32 calls in the session, text only): beats of 20 s or less went from 1 of 15
moments to 12 of 21; on *Grand Slams* the "Sie haben aber große Ohren" exchange (11 s, strength 5) became a standalone
idea in both runs; with the earlier trailer request the trailer ends on it. True peaks of the owner's 12 chapter MP3s
measured (one above -1 dBTP). Not run: the broad backend suite (no server code changed), listening, MCP.

### Not done

Nothing heard. The lab's v2 proposals were not written into the owner's works. No montage was proposed without a
request; strength is not calibrated.

### Files

`tools/studio/creator/{moments,moment_service,transfer,words,exports,mix}.py`,
`app/src/studio/{CreatorMoments.tsx,creator.ts}`, `backend/tests/test_studio_creator_moments.py`,
`backend/benchmarks/moments_director_lab.py` (new), `docs/creator/export-format.md`, `tools/studio/CREATOR.md`,
`LEARNINGS.md`, `AGENTS.md` = `CLAUDE.md`, `CHANGELOG.md`, `HANDSOFF.md`.

## Session 34 — 2026-12-02 — Creator: moments and shorts (marking, the director as teaser editor, shorts from finished mixes)

Branch `feature/creator-moments` (from `feature/creator-books` at `d71112e`; nothing pushed). Studio companion + UI +
the video template; no server, engine or checkpoint change. Decision: ADR-0019. Findings: L-2026-12-75.
Harvest: `docs/harvest/2026-12-02-creator-moments.md`.

### Changes

- **Moments** (`creator/moments.py`, `creator/moment_service.py`): a range of passages of one chapter, kept in
  `moments.json`, never a time in a mix; heard on its own from the newest mix that has it (a preview counts);
  evidence instead of a score (heard by the author, in a mix, text only; strong deliveries, events, doubts).
- **Marking while listening**: *M* in the script keeps the line the mix plays (and the one before when the current
  one has just begun), *M* on the following lines grows the moment; selected passages, the context menu and a button
  in the player do the same; marks in the text.
- **The director as teaser editor**: one call per chapter as it is heard (seconds, directions, verdicts, strong
  deliveries; what happens later, so nothing is spoiled), then one call for ideas of shorts that may use stretches of
  moments; requests in plain words and a length; answers checked (heard passages, 3-240 s, no repeats, known
  moments, a stretch once, music by name); earlier proposals stay until kept or dismissed. Without the assistant,
  production facts propose stretches and say so.
- **Shorts**: a document of its own with clips (lines left out, start/end inside a line by word, the scene's music
  and sound, levels), transitions whose `ms` is the silence between voices, a bed of the work's music, headline, post
  text, end card, target length, format; its own undo; duplicate; delete keeping exported renders. Sources: the
  stretch of a chapter mix around a clip, kept layer by layer and shared. The montage masks voices to the kept lines,
  keeps the scene's balance, shapes rooms by the transition, levels speech to -17 dB active (about -14 LUFS).
  Renders are immutable cuts in the chapter schema: MP3, WAV, SRT/VTT, transcript, production JSON and video come
  from the existing exports. When a chapter is mixed again, each clip says what changed; *Use the new recordings* or
  *Keep these*.
- **Video template** (`audiogram.py`, `exports.video_spec`): a short's headline above the stage, the chapter label
  and the speakers of the clip heard now, an end card; for every video a title that fits beside the small print and a
  shelf that wraps instead of leaving the frame (one row and two balanced rows unchanged).
- **UI**: the *Moments* tab (this chapter or the whole book; ask the director; ideas; moments with play, keep,
  dismiss, grow, select for a montage; shorts; the work's style for new shorts; dismissed moments to bring back) and
  the short editor in place (headline, player with a clip timeline, clips with passages, word cut points, growth,
  layers and levels, transitions between clips, music, length, end card, post text, export and video, its own undo).

### Validation

Studio suites 159 passed (test_studio_creator, _sound, _books, _moments 9, test_studio_api, test_alignment,
test_studio_lab_store, test_studio_audiogram); the moments and audiogram suites again after the last small changes; Ruff clean; typecheck clean; 58 contract tests passed. Real stack (copies of
*Weihnachtslied*, *Castle Victoria*, *Grand Slams*, *Alice* in a scratch store; six director runs, 19 assistant calls): moments found
and built into shorts through the UI and the routes, a 9:16 video rendered and inspected frame by frame, stills in
all three formats, four shorts measured (no leaks, exact silences, -14.5 to -14.9 LUFS, -1.0 dBTP), update detection
on a real chapter. Not run: the broad backend suite (no server code changed), listening by the owner, MCP.

### Not done

- The owner's ears on a short. A spoken intro or outro, a per-work visual identity in the video, free cut points on a
  waveform, publishing, MCP tools (ADR-0019, *Consequences*).

### Files

`tools/studio/creator/{moments,moment_service}.py` (new), `tools/studio/creator/{service,exports}.py`,
`tools/studio/{app,audiogram}.py`, `app/src/studio/CreatorMoments.tsx` (new), `app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`,
`backend/tests/test_studio_creator_moments.py` (new), `app/tests/creator-contracts.test.mjs`, `docs/adr/0019-creator-moments-and-shorts.md` (new),
`docs/harvest/2026-12-02-creator-moments.md` (new),
`docs/creator/{export-format,video}.md`, `tools/studio/{CREATOR,HANDOFF}.md`, `ARCHITECTURE.md`, `LEARNINGS.md`,
`AGENTS.md` = `CLAUDE.md`, `CHANGELOG.md`, `HANDSOFF.md`.

## Session 33 — 2026-12-01 — Creator: books (EPUB import, reading a book once, one chapter at a time, corrections)

Book import (EPUB/HTML/text → one structure, nothing interpreted), reading a novel once (digests, one answer for the
book), one chapter at a time with derived stages and approvals, a cast per tale in collections, corrections by plan
and standing rules, stagings apart from understanding, long productions without exhausting ports; part 2: the
Dickens production copied into the owner's store (`creator/transfer.py`), listening while editing, the Sound tab
defect fixed, narrator auditions per staging (ADR-0018, L-2026-12-71 to L-2026-12-74).

### Files

`tools/studio/creator/{books,bookwork,book_service,steps,store,document,director,production,service,sound,transfer}.py`,
`tools/studio/app.py`, `app/src/studio/{CreatorBook.tsx,CreatorPage.tsx,CreatorSound.tsx,creator.ts,creator.css}`,
`app/tests/creator-contracts.test.mjs`, `backend/tests/test_studio_creator_books.py`,
`docs/adr/0018-creator-books.md`, `docs/harvest/2026-12-01-creator-books.md`, `tools/studio/CREATOR.md`,
`ARCHITECTURE.md`, `LEARNINGS.md`, `HANDSOFF.md`, `Changelog_Fork.MD`.

## Session 32 — 2026-11-30 — Creator: natural timing (one montage, heard pauses, a table that reads its context)

Natural timing (`creator/mix.py`): every line placed by its heard speech, one table in heard milliseconds for all
transitions, a turn shaped by its context (`natural_pause`), latches relative to their exchange; the played montage
and pre-mix alignment removed (`played` is read as `natural`); classic kept bit-identical; new works natural by
default; the tempo of an exchange as a direction (`segment.tempo`); diagnosis lab `dialogue_natural_lab.py`;
listening experiment `dialogue-natural` (ADR-0017, L-2026-11-70).

### Files

`tools/studio/creator/{mix,production,document,director,service,store,history,exports}.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts}`, `app/tests/creator-contracts.test.mjs`,
`backend/tests/test_studio_creator.py`, `backend/benchmarks/dialogue_natural_lab.py`,
`docs/adr/0017-creator-natural-timing.md`, `docs/harvest/2026-11-30-natural-timing.md`,
`docs/harvest/2026-11-30-natural-timing-knowledge-and-opportunities.md`, `docs/creator/export-format.md`, `tools/studio/CREATOR.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `AGENTS.md` =
`CLAUDE.md`, `CHANGELOG.md`, `HANDSOFF.md`.

## Session 31 — 2026-11-29 — Creator sound direction: places, sounds and silence as a layer of the mix

Sound world per work, soundscape per part (ambiences and events anchored to passages, tiers, evidence in the text),
a stance as a filter, the sound director (one call per part; notes revise), a Studio-wide sound library with
Openverse as source and a technical check, the sound layer of a cut with credits, the *Sound* tab, listening
experiment `sound-direction` (ADR-0016, L-2026-11-69).

### Files

`tools/studio/creator/{sound,soundlib}.py` (new), `tools/studio/creator/{production,service,document,director,history,exports,music,store}.py`,
`tools/studio/app.py`, `app/src/studio/{CreatorSound.tsx,creatorWidgets.tsx}` (new), `app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`,
`backend/tests/test_studio_creator_sound.py` (new), `backend/benchmarks/sound_direction_lab.py` (new),
`docs/adr/0016-creator-sound-direction.md`, `docs/harvest/2026-11-29-creator-sound-direction.md`, `docs/creator/export-format.md`,
`tools/studio/CREATOR.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `AGENTS.md` = `CLAUDE.md`, `CHANGELOG.md`, `HANDSOFF.md`.

## Session 30 — 2026-11-29 — Creator: played dialogue (word-to-word timing, held moments, interruptions in full flow)

Played dialogue per work (experimental; superseded by natural timing, ADR-0017), held moments (`beat`),
interruptions in full flow with unheard continuations, word alignment on demand, timing notes with the heard pause
(ADR-0015, L-2026-11-67, L-2026-11-68).

### Files

`tools/studio/creator/{mix,words,document,director,production,service,exports}.py`, `tools/studio/app.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts}`, `app/tests/creator-contracts.test.mjs`,
`backend/tests/test_studio_creator.py`, `backend/benchmarks/dialogue_played_lab.py`,
`docs/adr/0015-played-dialogue-word-anchored-timing.md`, `docs/harvest/2026-11-29-dialogue-played.md`,
`docs/creator/export-format.md`, `tools/studio/CREATOR.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `AGENTS.md` = `CLAUDE.md`,
`CHANGELOG.md`, `HANDSOFF.md`.
## Session 29 — 2026-11-27 — Creator history: versions, undo, selective restore, duplicate and delete

Versions of a whole work as content-addressed JSON states (never audio copies), restore by aspect with merged
takes, undo/redo of logical steps across restarts, draft mixes replaced instead of accumulated, duplicate and
delete for works, episodes and exports (ADR-0014, L-2026-11-66; reference `docs/creator/versions.md`).

### Files

`tools/studio/creator/{history,service,store,production,document}.py`, `tools/studio/app.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`, `app/tests/creator-contracts.test.mjs`,
`backend/tests/test_studio_creator.py`, `docs/adr/0014-creator-history-versions-undo-restore.md`,
`docs/creator/versions.md`, `tools/studio/CREATOR.md`, `ARCHITECTURE.md`, `AGENTS.md` = `CLAUDE.md`, `LEARNINGS.md`,
`HANDSOFF.md`.

## Session 28 — 2026-11-27 — Creator exports: faster video, own video line, earlier mixes

Parallel, cancellable video rendering with a numba stage (68 s instead of 188 s for a 3:16 short; L-2026-11-62,
-64, -65); a Studio-wide video line with per-work override; exports and videos from earlier mixes; word times from
the server's forced alignment, cached per take (ADR-0013, L-2026-11-63); music level default −15 dB.

### Files

`tools/studio/audiogram.py`, `tools/studio/creator/{exports,service,store,music}.py`, `tools/studio/app.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`, `backend/tests/test_studio_{audiogram,creator}.py`,
`tools/studio/CREATOR.md`, `LEARNINGS.md`, `HANDSOFF.md`; then `backend/services/alignment.py`, `backend/models.py`,
`backend/routes/{transcription,studio}.py`, `tools/studio/creator/{words,voicebox,production}.py`,
`backend/tests/test_alignment.py`, `docs/adr/0013-word-times-forced-alignment.md`, `docs/creator/{export-format,versions,video}.md`,
`ARCHITECTURE.md`, `COMPATIBILITY-LEDGER.md`.

## Session 27 — 2026-11-26 — Creator after first use: lively tellings, untidy imports, dialogue timing, music

Compacted. ADR-0011 and ADR-0012: a telling per part decided by the director (storyteller path for designed
narrators, L-2026-11-57, refined after the owner's A/B, L-2026-11-60); intake of untidy pastes as a word-checked
recipe (`creator/intake.py`); dialogue timing as `segment.entry` with broken-off lines and scene tempo; music as
sections and themes mixed as a layer of the cut (48 kHz stereo, stems); manifest fields `cut.channels`,
`segments[].entry/cut_off`, `music`. Validation then: Creator tests 37, contract tests 52, a real copy of *Grand
Slams* with the real assistant.

Files: `tools/studio/creator/{director,document,mix,production,service,intake,music,store,exports}.py`,
`tools/studio/app.py`, `app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`, `app/tests/creator-contracts.test.mjs`,
`backend/tests/test_studio_creator.py`, `docs/adr/0011…0012`, `tools/studio/CREATOR.md`, docs.

## Session 26 — 2026-11-25 — Creator: from a text or an idea to a directed, exportable production

Compacted. Creator workspace (beta, ADR-0009): works as documents, deterministic atoms annotated by the assistant,
casting, production with screening and automatic retakes, direction by note, immutable cuts and exports, a second
assistant provider; server batch `source: studio_creator`. Part 2: forced frames per batch row in the served engine
(ADR-0010, experimental) and whisper/laugh/crying in the Creator; one engine after the other (L-2026-11-52); pasted
book text unwrapped (L-2026-11-54). Part 3: listening queue with stored verdicts, waiting writes on Windows
(L-2026-11-56), retrospective (L-2026-11-55). Validation then: Creator tests 25, contract tests 51, two real
productions and one expressive part through the UI on copies; not listened.

Files: `tools/studio/creator/*`, `tools/studio/app.py`, `app/src/studio/{CreatorPage.tsx,creator.ts,creator.css,App.tsx}`,
`app/tests/creator-contracts.test.mjs`, `backend/backends/{qwen_expression,qwen_speaker,qwen_custom_voice_backend,qwen_hybrid_backend}.py`,
`backend/models.py`, `backend/routes/{expression,generations,studio}.py`, `backend/services/{expression,generation}.py`,
`backend/benchmarks/export_expression_assets.py`, `backend/tests/{test_studio_creator,test_qwen_expression,test_studio_api}.py`,
`docs/adr/0009…0010`, `docs/creator/export-format.md`, `docs/harvest/2026-11-25-*`, `tools/studio/CREATOR.md`, docs.

## Session 25 — 2026-11-24 — Audio North-Star showcase "Achtzehn Sekunden" with a stock comparison

Branch `research/unified-hybrid-expressive`. Research harness only: no
production inference path, checkpoint or Studio code changed.

### Changes

- **`showcase_northstar.py`:** one production script for a 21-line radio play
  in two versions. *Ours:* Hybrid with in-context cloning, directed vectors,
  own-voice laugh prefixes, the two-codebook sob, whispering by a re-voiced
  reference, and a new stacked reference (original reference followed by an
  expressive take of the same voice). *Stock:* unmodified Base 1.7B through
  the official `generate_voice_clone` API, same references, text cues only,
  the same number of candidates per line. Commands: `assets`, `render`,
  `evaluate`, `select` (one automatic rule for both versions,
  `overrides.json` for replacements after listening), `mix` (trim, level per
  register, gaps, stereo positions, synthesized room tone and signals, soft
  limiter; full cut, short cut, voices-only), `report`, `lab`.
- **`showcase_northstar_lab.py`:** two Listening Lab experiments —
  `ns25-showcase` (pieces, blind against stock) and `ns25-showcase-lines`
  (level-matched lines, identity of the clone under four strong registers,
  method alternatives).
- **Docs:** production sheet `docs/research/showcase-achtzehn-sekunden.md`;
  `LEARNINGS.md` L-2026-11-46; handoff.

- **Round 2 after the owner's listening** (L-2026-11-47): defect checks and
  listening-derived criteria in the selection rule; new methods for the two
  lines heard as weak — acting by demonstration (`base="revoice"`: a donor
  voice performs the line, the performance is replayed with two or three
  codebooks on the clone's row), heard takes of other voices as stacked
  examples, the heard crying recipe with more candidates; stock drops the
  written laugh that broke its take; second cut in `final-v2/` (first cut
  kept), Lab experiment `ns25b-showcase-retakes`, `feedback` command that
  turns the ratings into `overrides.json`.
- **Round 3, the owner's choices** (2026-11-25): ratings of the retakes taken
  over by `feedback`; the scream line as two takes (`L08a` stunned opening,
  version-specific lines, `trim` in `overrides.json`, cue texts in
  `mix.json`); quieter underscore; `mix --music` for an external music file;
  final cut `final-v3/` and the check experiment `ns25c-showcase-final`.
- **Production harvest** (2026-11-25): `docs/harvest/2026-11-25-north-star-production.md`
  (method map per register, single-take vs systematic vs interaction
  failures, the history of the selection rule, eight product ideas as
  handoff cards, product-environment requirements, evaluation lessons,
  ranked next steps, hypotheses H66–H76, M7–M10); LEARNINGS L-2026-11-48.
  Quick wins: `backend/benchmarks/take_screen.py` (the production's defect
  and word-error checks as an engine-free module), audiogram `.srt`
  sidecar, take seeds that follow the line's number, probe variants; the
  H69 probe (own reference in context while re-voicing: refuted).
- **`tools/studio/audiogram.py`** (new, reusable): audio + cue sheet →
  captioned, audio-reactive MP4 in short, landscape and square formats;
  rings whose character follows the line's register, bars for a person in
  the room, word-by-word captions from energy-based word times, cast shelf,
  counter, always-visible disclosure. `showcase_northstar_video.py` is the
  first cue-sheet producer; `tools/studio/README.md` documents the spec.
- **`showcase_northstar_score.py`:** an optional synthesized underscore as a
  separate mix variant (never in the comparison files).

### Verification

Both versions rendered on ROCm (236 candidates each), evaluated (ASR,
prosody, identity, onset rule), selected and mixed; text of every line of the
finished cuts checked by ASR; levels of all finished files within 0.7 dB, no
clipping; experiments read back through the Studio companion including audio.
Ruff clean on the new modules. Round 2: 376 candidates per version, second
cut checked by ASR, 6 audiogram tests, stills of all three formats inspected,
short and full videos rendered. Round 3: final cut checked by ASR, cut point
of the split line verified by ASR on both parts, videos re-rendered. Harvest:
16 tests (take screening, audiogram), stored word-error rates of all 776
takes reproduced by the extracted module, selection byte-identical. Not
done: backend suite and Studio typecheck (no product code changed).

### Files changed

- `backend/benchmarks/showcase_northstar{,_lab,_video,_score}.py`, `backend/benchmarks/take_screen.py`,
  `backend/tests/test_take_screen.py`, `docs/harvest/2026-11-25-north-star-production.md`
- `tools/studio/audiogram.py`, `tools/studio/README.md`, `backend/tests/test_studio_audiogram.py`
- `docs/research/showcase-achtzehn-sekunden.md`, `LEARNINGS.md`, `HANDSOFF.md`, `Changelog_Fork.MD`

## Session 24 — 2026-11-24 — Listening evidence merged; crying robust; the codebook split and events anywhere; age and accent at the listener's limit

Research only for inference (branch `research/unified-hybrid-expressive`). Listening Lab answers joined with
measurements (`listening_digest.py`, L-2026-11-33); probes for capabilities, laughs and sobs as code prefixes,
crying (12/12 on new texts), age from real speakers, accent in pronunciation, the speaker in residual codebooks
2–7 and events inside a sentence (L-2026-11-34…45); knowledge and bets harvest
`docs/harvest/2026-11-24-knowledge-and-bets.md`. A machine freeze while two GPU processes ran (unattributed).

Files: `backend/benchmarks/{listening_digest,capability_probe,capability_census,laugh_probe,event_screen,real_speaker_probe,transfer_probe,research_lab,research_experiments_s24,research_artifacts}.py`,
`tools/studio/lab_store.py`, `tools/studio/LAB.md`, `app/src/studio/ListeningLab.tsx`,
`backend/tests/test_studio_lab_store.py`, `LEARNINGS.md`, `HANDSOFF.md`, `docs/harvest/2026-11-24-*.md`,
`docs/research/{expressive-reference-spec.md,expressive-reference-pilot.csv,model-artifacts.json}`.

## Session 23 — 2026-11-23 — One engine, sampling control, expressivity, text→vector, 0.6B, discoverable MCP

Branch `research/unified-hybrid-expressive` (from tag `baseline/pre-research-2026-11-23`).
Research only for inference: no production inference path changed.

### Changes

- **Research harness:** `research_lab.py` (checkpoint loading, in-memory weight
  recipes, one row format for design / vector / ICL rows, sampling hooks for
  classifier-free guidance, exact prefix continuation and per-frame taps,
  fixed-centre speaker metrics, in-process Whisper, one-writer run recorder) and
  `research_train.py` (teacher forcing with correctly aligned CodePredictor
  labels, hand-rolled LoRA, speaker-slot offsets, activation steering).
- **Probes with results** (LEARNINGS L-2026-11-27…32): `unified_probe` (Hybrid vs
  specialists incl. ICL), `served_unified` (the same session on the real
  server), `control_probe` (guidance, 2-second previews, streaming, streaming
  demo), `codec_cold_probe` (MIOpen find modes), `expressive_probe` (filtered
  whisper pairs, steering, slot offset, tag LoRA, ingest for reference clips),
  `text_to_vector_probe` (description → speaker vector), `distill_probe`
  (0.6B facts and design distillation), `mcp_playbook_e2e`.
- **Found:** the fine-tuning loss of qwen-tts 0.1.1 shifts the CodePredictor
  labels by one codebook; first training runs were re-run with aligned labels.
- **MCP:** server instructions describe the production capabilities; new tools
  `capabilities`, `list_takes`, `clone_voice`; `generation_status(wait_seconds)`
  with `audio_path`, `transcribe(generation_id)`, `list_profiles(kind)`; typed
  take and recipe schemas with examples and return shapes in the descriptions;
  `voice_guide(purpose="workflows")`. New engine guides `voicebox_workflows.md`
  (agent playbook) and `qwen3_tts_hybrid.md`; whisper guidance in the delivery
  guide updated to the measured rate.
- **Reproducibility:** ADR-0008 (research variants are in-memory recipes over
  pinned checkpoints); `research_artifacts.py` writes
  `docs/research/model-artifacts.json` (checkpoint revisions and SHA-256, Hybrid
  recipe, learned artefacts with producing commands).
- **For the owner:** `docs/research/expressive-reference-spec.md` (which
  reference clips to generate); six `s23-*` listening experiments via
  `research_experiments_s23.py`.
- Docs: LEARNINGS, harvest `docs/harvest/2026-11-23-session-23.md`, HANDSOFF,
  ARCHITECTURE, COMPATIBILITY-LEDGER, CHANGELOG `[Unreleased]`, AGENTS/CLAUDE
  doc map (`docs/research/`), `backend/mcp_server/README.md`, `tools/studio/LAB.md`.

### Verification

Full backend suite 326 passed / 7 skipped / 2 pre-existing environment failures;
focused MCP/guide tests green after the last additions; Ruff clean on new
modules and `mcp_server/tools.py`. Live: restarted server exposes 14 tools and
the new instructions; the playbook examples ran end to end through an MCP client
(22 calls, all takes completed, test data removed); six listening experiments
are listed by the Lab store with playable audio. Not done: owner listening, the
30-request production runs, served A/B of the MIOpen setting, Studio
typecheck (no Studio code changed), PyInstaller build.

### Files changed

- `backend/benchmarks/{research_lab.py,research_train.py,unified_probe.py,served_unified.py,control_probe.py,codec_cold_probe.py,expressive_probe.py,text_to_vector_probe.py,distill_probe.py,mcp_playbook_e2e.py,research_artifacts.py,research_experiments_s23.py}`
- `backend/mcp_server/{tools.py,server.py,README.md}`,
  `backend/engine_guides/{voicebox_workflows.md,qwen3_tts_hybrid.md,qwen3_tts_custom_voice_delivery.md}`,
  `backend/tests/test_agent_voice_tools.py`
- `docs/adr/0008-research-model-variants.md`, `docs/research/{expressive-reference-spec.md,model-artifacts.json}`,
  `docs/harvest/2026-11-23-session-23.md`
- `LEARNINGS.md`, `HANDSOFF.md`, `ARCHITECTURE.md`, `COMPATIBILITY-LEDGER.md`, `CHANGELOG.md`, `Changelog_Fork.MD`,
  `AGENTS.md`/`CLAUDE.md`, `tools/studio/LAB.md`, `start-studio-quick.bat` (owner's launcher, committed on the base branch)

## Session 22 — 2026-11-15 — Voice Lab (Designer Beta) and Listening Lab

- Voice recipes on batch rows with stored conditioning, a learned speaker
  space (`/voices/space`, analysis, similarity), identity-anchored VoiceDesign,
  the experimental `qwen_hybrid` engine (CustomVoice→VoiceDesign, t = 0.3).
- Studio Lab store in the companion; Voice Lab workspace (casting, take
  families, director plan, methods with maturity, shortlist, blind
  comparison); Listening Lab (briefing, blind A/B, ratings, verdicts, report).
- MCP `lab_takes`, `voice_analysis`, `speaker_space`; ADR-0007,
  `tools/studio/LAB.md`, LEARNINGS L-2026-11-24…26; evening fixes after the
  owner's first contact (stale-companion detection, session recovery, Lab
  flags, Relatives).

### Files changed

- `backend/services/speaker_space.py`, `backend/routes/voices.py`,
  `backend/backends/{qwen_hybrid_backend.py,qwen_voice_design_backend.py,qwen_speaker.py,pytorch_backend.py,__init__.py}`,
  `backend/{models.py,database/models.py,database/migrations.py}`,
  `backend/services/{generation.py,history.py,profiles.py}`,
  `backend/routes/{generations.py,history.py,studio.py,__init__.py}`, `backend/mcp_server/tools.py`,
  `backend/benchmarks/research_experiments.py`, tests `test_speaker_space.py`, `test_studio_lab_store.py`
- `tools/studio/{lab_store.py,app.py,LAB.md,HANDOFF.md}`
- `app/src/studio/{VoiceLabPage.tsx,ListeningLab.tsx,voiceLab.ts,research.ts,lab.css,App.tsx,api.ts,types.ts,voiceIdeas.ts}`,
  `app/tests/studio-contracts.test.mjs`
- `docs/adr/0007-voice-lab-and-listening-lab.md`, `ARCHITECTURE.md`, `LEARNINGS.md`,
  `COMPATIBILITY-LEDGER.md`, `CHANGELOG.md`, `HANDSOFF.md`, `AGENTS.md`/`CLAUDE.md`, `scripts/backup-workspace.ps1`

## Session 21 — 2026-11-14 — Expressive voices, AI-assisted discovery, agent contract

- `AGENTS.md`/`CLAUDE.md` rewritten around the product North Star; old ROCm
  research state moved to `ROADMAP-STATUS.md`.
- CustomVoice on the shared Qwen core with **directed clones** (Base speaker
  vector + English delivery direction; L-2026-11-09); text-length runaway guard.
- Engine guides with `/engines/guides` and MCP tools `voice_guide`,
  `design_voices`, `keep_voice`, `generation_status`, `speak(instruct)`;
  ADR-0005/0006.
- Studio: Faithful/Directed delivery, Design voice ideas and "Surprise me",
  Voices "Try deliveries"; instruct limit 500 -> 2,000; Sign in with ChatGPT
  verified.
- Served Qwen 1.7-2.8x faster on Windows (1 ms timer, no power throttling);
  unloaded models are freed.
- Research: checkpoint deltas, gender axis, 12-codebook mode, VoiceDesign with
  speaker vectors, CustomVoice<->VoiceDesign weight merge (L-2026-11-20...23).
- Files: agent contract and docs, `backend/backends/{qwen_speaker,qwen_custom_voice_backend,pytorch_backend,qwen_voice_design_backend}.py`,
  `backend/engine_guides/`, `backend/services/{engine_guides,generation,profiles}.py`, `backend/mcp_server/tools.py`,
  `backend/utils/windows_scheduling.py`, probes under `backend/benchmarks/`, `app/src/studio/*`, related tests.

## Session 20 — 2026-11-13 — VoiceDesign, design-then-clone, Studio assistant

Verified backup script (`scripts/backup-workspace.ps1`); Qwen VoiceDesign engine on
the shared Qwen core with `/profiles/from-generation` and `origin` provenance;
VoiceDesign on ROCm measured upstream B1 161.6 → graph B4 20.2 ms/frame over 100
takes; Base + VoiceDesign co-residency; Studio Design workspace; Studio assistant
(Sign in with ChatGPT, local fallback); ADR-0001…0004, `ARCHITECTURE.md`, `LEARNINGS.md`.

Files: `scripts/backup-workspace.ps1`; `backend/backends/{__init__.py,pytorch_backend.py,qwen_voice_design_backend.py}`,
`backend/{models.py,build_binary.py}`, `backend/database/{models.py,migrations.py}`,
`backend/routes/{generations.py,profiles.py,studio.py}`, `backend/services/{generation.py,profiles.py}`,
`backend/benchmarks/voice_design_http.py`, tests `test_voice_design.py`, `test_studio_assist.py`, `test_studio_api.py`;
`app/src/studio/{App.tsx,DesignPage.tsx,voiceDesign.ts,api.ts,pages.tsx,types.ts,voices.ts,studio.css}`,
`app/tests/studio-contracts.test.mjs`; `tools/studio/{assist.py,app.py,HANDOFF.md}`; docs and ADRs.

## Session 19 — 2026-09-27 — Studio preset voices and Qwen model status

Qwen CustomVoice/Kokoro presets in Voices and Create (engine + optional style
instruction), installed/loaded Qwen model status. Files:
`app/src/studio/{App.tsx,api.ts,pages.tsx,studio.css,types.ts,voices.ts}`,
contract tests, changelogs, handoffs.

## Session 18 — 2026-08-23 — Mixed Studio History and Podcast naming

Chronological job-oriented History rebuilt from core `batch_id`s; Podcast
titles with durable rename and "prepare another"; capability-gated MP3
derivatives and output-folder opening (`generation_exports`). Files:
`app/src/studio/*`, `backend/routes/{generations,history,studio}.py`,
`backend/services/history.py`, `tools/studio/app.py`, docs.

## Session 17 — 2026-08-21 — Studio MCP setup workspace

- Added the MCP workspace (endpoint display, Claude Code/Codex/OpenCode/generic
  presets with per-client headers, real initialize-handshake test).
- Files: `app/src/studio/{App.tsx,McpPage.tsx,mcpConfig.ts,studio.css}`,
  `app/{src/global.d.ts,vite.config.ts,tests/studio-contracts.test.mjs}`, docs.

## Session 16 — 2026-08-21 — Studio cold-start regression and ROCm launch audit

Fixed the Podcast cold-start render loop by preserving the draft while
capabilities are unknown and reconciling it idempotently once they are known.
Verified offline startup and a closed-port launch on ROCm 7.14. Earlier HTTP
500s traced to SQLite write permissions in the sandboxed launch.

Files: `app/src/studio/{api.ts,pages.tsx}`, `app/tests/studio-contracts.test.mjs`,
`CHANGELOG.md`, `Changelog_Fork.MD`, `HANDSOFF.md`, and `tools/studio/HANDOFF.md`.

## Session 15 — 2026-08-20 — Studio packaging and documentation audit

Confirmed Studio's HTTP-only runtime boundary without claiming independent
packaging, defined the companion-first ownership split, bound material work to
durable documentation/release-note gates, and recorded local-ref facts without
inventing fresh remote state. Files: `AGENTS.md`, `CLAUDE.md`, `HANDSOFF.md`,
`CHANGELOG.md`, `Changelog_Fork.MD`, and Studio planning/handoff documents.

## Session 14 — 2026-08-20 — Studio Priority A compatibility contracts

Added capability-driven baseline/enhanced Studio adapters, portable schema-v1
Podcast contracts and migrations, truthful fallback workflows, and focused
frontend/backend coverage without GPU or performance work.

Files: `app/src/studio`, `app/tests/studio-contracts.test.mjs`,
`backend/{models.py,routes/studio.py,services/podcast_jobs.py}`, Studio backend
tests, and the Studio planning/handoff documentation.

## Session 13 — 2026-08-20 — Studio separation and Podcast MCP plan

- Defined the Voicebox server, React Studio, and optional HTTP-only companion
  ownership boundary; mapped baseline/enhanced compatibility and the future
  Podcast MCP flow.
- Changed `tools/studio/{SEPARATION-RELEASE-MCP-PLAN,NEXT-SESSION-PROMPT,
  README,HANDOFF}.md`, `HANDSOFF.md`, and `Changelog_Fork.MD`.

## Session 12 — 2026-08-12 — Durable Podcast jobs and remix workspace

Added atomic Podcast job snapshots, reopen/cancel/remix/export and queued
replacement takes without mutating original rows. Legacy reconstruction labels
unknown fields instead of inventing them, and React updater/error parsing fixes
prevent replay/restart crashes. Focused API, TypeScript, Ruff, build, live-job
completion and browser resume checks passed. Files: Podcast backend
models/routes/services/tests, Studio API/pages/types/CSS, and project/Studio
handoff and status documents.

## Session 11 — 2026-08-12 — Podcast finishing and voice maintenance

Fixed stale Podcast cast/output identity, added clustered job history and
correct aggregate RTF, introduced deterministic transition/remix presets plus
optional MP3, and added recoverable sample maintenance. The structured
writer's-room prompt kept editorial identity separate from local casting.
Focused tests, TypeScript, build, Ruff, live API, restart, responsive browser,
and reload QA passed; no new performance benchmark ran. Files: Studio
API/pages/podcast/types/CSS, Podcast/profile backend models/routes/services and
tests, plus Studio/project handoff/status documentation.

## Session 10 — 2026-08-12 — Professional workflow-first Studio

Added the workflow-first React/Vite Studio, Podcast editorial/production split,
durable batch identity, Podcast export, responsive shell, and token-protected
loopback backend supervision. The Studio remained an HTTP-only client and the
legacy Gradio UI became opt-in. Focused tests, TypeScript, Ruff, builds, browser
breakpoints, stopped-port autostart, and manual restart/reconnect passed; no new
model benchmark was run.

### Files changed

- `app/studio.html`, `app/src/studio/*`, `app/vite.config.ts`
- `tools/studio/*`, generation/history persistence and routes,
  `backend/routes/studio.py`, focused tests, and handoff/status documentation

## Session 9 — 2026-08-11 — Safe Qwen batching and Podcast Studio

Added safe B1/B2/B4 padded Qwen batching behind one resident model and serial
GPU slot, the first four-speaker Podcast flow, accurate serving telemetry, and
the cache-parity diagnosis that keeps Graph research-only. The bounded screen
measured B4 at 2.77x aggregate throughput with all retained waveform checks
passing; broader varied-voice and long-form listening remained open.

### Files changed

- Qwen batching/backend/telemetry, Podcast Studio, parity/ASR/benchmark tools,
  focused tests, and project handoff/evaluation documents.

## Session 8 — 2026-08-10 — Standalone Gradio studio

- Added the first standalone HTTP-only Studio with loopback ROCm backend
  auto-start, saved profiles/history, single generation, blind A/B, templated
  batch workflow, live runtime/performance telemetry, retry/cancel/flagging,
  and manifest export. It reused the shared backend queue and never loaded a
  second model. Validation passed 28 focused tests plus scoped static checks.

### Files changed

- `tools/studio/app.py`, `tools/studio/requirements.txt`,
  `tools/studio/README.md`
- generation backend adapter/service/API/ORM/migration/Pydantic/history files
  and `app/src/lib/api/types.ts`
- `backend/tests/test_studio_api.py`,
  `backend/tests/test_studio_helpers.py`, `backend/tests/test_generation_ui.py`
- `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`, `ROADMAP-STATUS.md`,
  `COMPATIBILITY-LEDGER.md`, `HANDSOFF.md`, `Changelog_Fork.MD`

## Session 7 — 2026-08-10 — Graph state hygiene and test UI

Reconstructed the hardware timeline, corrected contaminated Talker arithmetic,
added permanent graph-state guards, and rejected graph promotion after two
100-request soaks reproduced severe semantic omissions. Restored upstream as
the safe default and added the first persistent test UI plus paired quality
reporting. Changes covered the AMD handoff/evaluation documents, Qwen graph
implementations, benchmark tooling, generation API/database/tests, and the
original generation UI.

## Session 6 — 2026-08-10 — WER resolution and Talker capture

Added paired WER/CER distribution reporting, rejected a separate graph RNG
reset after repeated WER-0.960 omissions, and built the research-only Talker
`full-graph` mechanism. It measured 3.91x-4.28x over baseline but failed reused-
state quality/capacity diagnostics, so upstream sampling and safe fallback were
retained. Changed the graph backends/benchmarks/tests and the performance
handoff/status/ledger documents.

## Session 5 — 2026-08-10 — CodePredictor graph spike

Proved real Qwen 1.7B CodePredictor StaticCache/CUDAGraph replay on gfx1201,
measured the 7.15× component and 2.04–2.31× production mechanisms, passed a
fixed-shape soak, and retained graph as research-only after the initial long
quality gate. Added the compatibility ledger and successor-model/upstream
assessment. Files: contracts/status/evaluation/handoff, Qwen predictor graph
and optimization wrapper, Phase-0 benchmark/README, and Phase-1 tests.
## Session 4 — 2026-08-03 — Diagnose before optimization

Established the normalized baseline (156.140/156.882/166.393 ms/frame), fixed
long ASR truncation, added exact-bucket/dispersion/loop diagnostics, identified
the 15-layer serial CodePredictor bottleneck, measured the 1.40× long-only batch
diagnostic and 1.63× two-process aggregate throughput, and recorded the unsafe
677-second serial-chunk runaway. Files: contracts/status/evaluation/handoff,
Phase-0/Phase-1 benchmarks and README, and their focused tests.

## Session 3 — 2026-08-03 — Production workload and ROCm 7.14 evaluation

Moved Linux to a recoverable backlog; added the exact-bucket production
workload, seven-stage synchronized reporting, per-request records, and Qwen
dtype control. Selected ROCm 7.14/BF16/SDPA for Qwen, retained 7.2.1 for
Chatterbox, rejected eager attention and blanket FP16, and recorded native
Windows graph/compiler/profiler/sparsity capability results. Production
attribution identified Qwen AR/MTP and length-dependent Chatterbox T3/S3Gen.

Files changed: `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`, `ROADMAP-STATUS.md`,
`ROCM-714-EVALUATION.md`, `HANDSOFF.md`, `Changelog_Fork.md`,
`backend/backends/pytorch_backend.py`, `backend/benchmarks/phase0.py`,
`backend/benchmarks/phase0_corpus.json`, `backend/benchmarks/phase1.py`,
`backend/benchmarks/README.md`, and `backend/tests/test_phase0_benchmark.py`.

## Session 2 — 2026-08-03 — Roadmap audit and Phase-2 prompt cache

Imported the canonical roadmap/status structure and fixed the Qwen 0.1.1
prompt cache with bounded, threadsafe live residency, secure disk round-trips,
key memoization, diagnostics, and unload invalidation. Real ROCm prompt reuse
and both local runtimes were validated.

Files changed: `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `ROADMAP.md`,
`ROADMAP-STATUS.md`, `HANDSOFF.md`, `Handsoff-Phase1.MD`,
`Changelog_Fork.MD`, `backend/utils/cache.py`,
`backend/backends/pytorch_backend.py`, `backend/benchmarks/phase0.py`,
`backend/benchmarks/README.md`, and `backend/tests/test_voice_prompt_cache.py`.

## Session 1 — 2026-07-30 — AMD/ROCm Phase 1

Added the guarded, RNG-preserving Fast CodePredictor with eager fallback plus
Phase-1 Whisper/blind/voice-switch tooling, and rejected the aligned ROCm 7.14
Chatterbox stack after its T3 regression remained. The aggregate branch also
received the Phase-0 harness, modular ROCm setup, focused tests, repository
contracts, and Windows/Linux setup scripts. Local reference metadata remained
ignored and uncommitted.
