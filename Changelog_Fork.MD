# Voicebox fork session changelog

Keep the newest three sessions detailed. When a fourth session is added,
compact the oldest detailed entry to its most important changes and its
changed-file list; repeat so that no more than three sessions remain detailed.
Do not include local benchmark outputs, environments, models, reference audio,
transcripts, or secrets.

## Session 28 — 2026-11-27 — Creator exports: faster video, own video line, earlier mixes

Branch `feature/creator-expressive-engine`. Studio companion + UI only.

### Changes

- Video rendering split into drawing and encoding; parallel worker processes with per-frame seeded noise, silent
  segments joined without re-encoding, sound added once, metadata (title, album, AI note); cancellable, eager
  fallback (L-2026-11-62).
- Video line: Studio-wide default template (`creator/settings`), per-work override, `{date}` `{work}` `{part}`.
- Music level default -15 dB (low -19, high -11).
- Video jobs no longer lock the part in the UI.
- Export tab: version select over all mixes (newest by default), earlier mixes' files grouped by mix, exports and
  videos from an earlier mix; `GET …/parts/<p>/cuts`.
- E2E fixes: concat list moved to the temp folder (Windows MAX_PATH), SRT sidecar written before the render, only a
  finished video is moved into place.
- Word times: server `POST /align` (MMS_FA), Creator `words.py` (per-take cache, cut mapping, honest estimates),
  used by video, SRT/VTT and the manifest (ADR-0013, L-2026-11-63).
- Research: renderer prototypes and concurrency with TTS (L-2026-11-64); concepts `docs/creator/versions.md`,
  `docs/creator/video.md`.
- Video stage in numba with numpy fallback, two workers while voices render (L-2026-11-65): 68 s instead of 188 s
  for a 3:16 short; `tools/studio/audiogram.py`, `creator/{exports,service}.py`, tests.

### Files

`tools/studio/audiogram.py`, `tools/studio/creator/{exports,service,store,music}.py`, `tools/studio/app.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`, `backend/tests/test_studio_{audiogram,creator}.py`,
`tools/studio/CREATOR.md`, `LEARNINGS.md`, `HANDSOFF.md`; then `backend/services/alignment.py`, `backend/models.py`,
`backend/routes/{transcription,studio}.py`, `tools/studio/creator/{words,voicebox,production}.py`,
`backend/tests/test_alignment.py`, `docs/adr/0013-word-times-forced-alignment.md`, `docs/creator/{export-format,versions,video}.md`,
`ARCHITECTURE.md`, `COMPATIBILITY-LEDGER.md`.

## Session 27 — 2026-11-26 — Creator after first use: lively tellings, untidy imports, dialogue timing, music

Branch `feature/creator-expressive-engine`. Studio product code only (companion + UI); no server, engine or
checkpoint change. Decision: ADR-0011. Reference: `tools/studio/CREATOR.md`.

### Changes

- **How a part is told** (L-2026-11-57). The director decides a telling (calm · natural · lively · performed) from
  genre and audience before casting; narration is directed by it; a designed narrator of a lively part renders on a
  new *storyteller* path (directed from intensity 2). Casting rules: expressive range is part of the voice, flat
  briefs only for flat characters, auditions with life. Part overview: *How it is told*.
- **Untidy imports** (`creator/intake.py`). Diagnosis, a recipe of six deterministic operations written by the
  assistant (its own patterns) or derived without it, a word check per operation with one repair round, review
  items that can be undone one by one, `part.source` kept. Takes survive spans that move.
- **Dialogue timing.** `segment.entry` (latch, overlap, interrupt, together) by the director, a dash, a note or the
  inspector; interrupted lines performed as broken off and cut in the mix; scene tempo scales turn gaps.
- **Music** (`creator/music.py`, *Music* tab). Tracks per work; a score of cues anchored to passages; the music
  director writes the idea and generator prompts (with the needed length); import into a cue; beds looped, faded,
  ducked, with intro and tail; 48 kHz stereo master plus `voice.wav` and `music.wav`; a remix never renders a voice.
- **Exports:** manifest gains `cut.channels`, `segments[].entry/cut_off`, `music` (additive, same schema id).

### Validation

- `backend/tests/test_studio_creator.py` 37 passed (12 new: telling path, director fields, broken-off lines, entries
  in the mix, unchanged signatures of older parts, intake on a PDF paste, rejected rules, other speaker formats, the
  assistant's recipe with repair and an undone item, a tidy text left alone, a score mixed without rendering,
  anchors and bounds); contract tests 52 passed; typecheck and ruff clean.
- Real stack on a **copy** of the owner's *Grand Slams* (never the live store): the real assistant chose *lively*
  for "Rotkäppchen hat keine Zeit" without a note (narration directed 39 of 42 passages instead of 7), set latches
  in the wolf's question-and-answer and a brisk tempo; the music director stopped the music before the punchline
  once cues could end at a passage; a track imported through the raw-body route and a remix in seconds.

### Later the same day

- The owner's blind A/B: *lively* won the first minute and 5 of 8 passages; *lively* no longer prescribes melody
  (L-2026-11-60). Listening Lab audio served with HTTP Range (seekable).
- **Music as sections and themes** (ADR-0012): the cue model replaced after the owner's feedback; script markers,
  visible ducking, quick layouts, themes as a family; first-format scores are read. After the owner's note the
  part's music level is a dB slider again (it writes when released), and each theme has quieter/normal/louder.

### Not done

- Listening by the owner (telling A/B, timing, music). Word-level cut points, sound effects, music generation in
  Studio, MCP tools for the new routes.

## Session 26 — 2026-11-25 — Creator: from a text or an idea to a directed, exportable production

Branch `research/unified-hybrid-expressive`. Studio product code (companion + UI) and one server enum value. No
inference path, checkpoint or engine code changed.

### Changes

- **Creator workspace (beta, new landing page).** Companion package `tools/studio/creator/` (text atoms, store,
  assistant providers, director prompts and validation, document logic, server client, take screening, montage,
  jobs and flows, exports, service) with routes under `/studio-control/creator/*`; UI `CreatorPage.tsx`,
  `creator.ts`, `creator.css`. Decision: ADR-0009. Reference: `tools/studio/CREATOR.md`,
  `docs/creator/export-format.md`.
- **Works as documents:** bible, cast with voices, parts with verbatim text, scenes, segments, every take and the
  pick; immutable cuts; a decision log; resumable jobs. Store: `data/studio-creator` (ignored, in the backup).
- **Interpretation:** deterministic atoms annotated by number; one understanding call plus parallel direction
  windows; evidence-gated character memory; casting from saved voices or VoiceDesign candidates kept through
  `profiles/from-generation`, running while the lines are directed.
- **Production:** one rendering path per voice and part; tensor batches per engine; screening with reasons (words,
  added sounds, runaway, truncation, holes, speaker on takes ≥ 2.5 s, pace against the voice's other lines);
  automatic retakes; reuse of earlier takes when a change is undone; montage with register levels, structural gaps
  and pauses from stage directions.
- **Direction after production:** notes in natural language → validated plans (speaker, direction, beats, pause,
  reading form, retake) → only the planned passages are re-recorded; previous takes stay.
- **Exports:** MP3, WAV, manifest `voicebox-creator-production/1`, SRT, VTT, transcript, raw takes, video (the
  audiogram tool is now wired in).
- **Assistant:** a second provider (any OpenAI-compatible endpoint with a stored key) next to ChatGPT sign-in.
- **Studio shell:** Creator first in the rail; Podcast labelled *legacy*; every earlier workspace unchanged.
- **Server:** `QwenBatchRequest.source` accepts `studio_creator` (client falls back on older servers).

### Validation

- `backend/tests/test_studio_creator.py`: 16 tests (coverage, a book growing by chapters, evidence-gated memory,
  automatic repair of a damaged take, recast re-rendering exactly the affected lines, notes and beats, exports
  matching the audio, written scripts, no-assistant path, protected wording). All Studio tests: 74 passed.
- `app`: typecheck clean; contract tests 50 passed (6 new in `tests/creator-contracts.test.mjs`).
- Ruff clean on `tools/studio/creator`, `tools/studio/app.py`, the new test.
- Two real productions through the UI on a second Studio instance: *Alice's Adventures in Wonderland* (chapter I
  opening 0:48, chapter VII opening 2:51, five cuts after corrections) and *The Bliss Protocol* (2:22, written from
  an idea, Picard on the saved clone, two designed voices, a line split into three beats by a note). Checked by
  transcripts, signal measures and server records; **not listened** (the agent cannot hear).
- Findings: `LEARNINGS.md` L-2026-11-49…51; field report `docs/harvest/2026-11-25-creator-first-slice.md`.

### Not done

- No listening verdict. No served-path performance claim (the batch timing is one run). No PyInstaller build. The
  broad backend suite was not run (one enum value changed in `backend/models.py`; `test_studio_api.py` passed).
- Forced-frame methods (events, stacked references, acting by demonstration) are not in the Creator; proposal in
  the harvest, section 6. *(Superseded by part 2 below for whisper, laugh and crying.)*

### Part 2 — expressive events in the served engine and the Creator; fixed cost; pasted text

Branch `feature/creator-expressive-engine` (from `research/unified-hybrid-expressive` after the Creator commits
`dfacb7e`, `6c7ae2e`). **Engine code changed** (opt-in per batch row, experimental). No checkpoint changed.

Changes

- **Engine: forced frames per batch row (ADR-0010).** `backends/qwen_expression.py` (performance transfer by
  replaying the first N codebooks of a kept take; event prefix with all codebooks), wired into the vector path of
  `qwen_custom_voice` and `qwen_hybrid` (`qwen_speaker.generate_with_speaker_embeddings`), `upstream` mode only,
  not MLX. Contract: `QwenBatchItem.expression`, `QwenBatchRequest.keep_codes`, `/expression/assets`,
  `/expression/codes/{id}`, capability `expressive_frames`. `backend/benchmarks/export_expression_assets.py`
  imports heard research events into the data directory.
- **Creator: whisper, laugh, crying as a direction (experimental).** `direction.event` set by the director (script
  asides, prose), by a note or by hand; donor-then-transfer in `production._render_expressive`; donor gate for
  whispers (voiced share); reuse of a donor that worked for the passage; directed fallback with a visible reason;
  `screen.voiced_ratio` and `not_whispered`; UI chip, inspector select, take method, work setting.
- **Creator: one engine after the other.** A production finishes an engine, retake rounds included, before the
  next; the server reloaded a model at every change between engines (L-2026-11-52).
- **Creator: pasted book text.** Hard-wrapped lines are unwrapped into paragraphs; quotation marks are paired by
  family (L-2026-11-54). Found by the owner's first own text.

Validation

- `backend/tests/test_qwen_expression.py` 8 passed; `backend/tests/test_studio_creator.py` 22 passed; all Studio
  test files together 88 passed; `app` typecheck clean, contract tests 50 passed; ruff clean on the new and the
  Creator files (`backend/models.py` keeps its older annotation style).
- Broad backend suite once in this part: 350 passed; two failures in `test_amd_gpu_detect` and `test_progress`
  and a collection error in `test_profile_duplicate_names.py` — unrelated to the changed files, **not** checked
  against the base commit.
- Real server: one Creator part of four expressive lines, three runs (L-2026-11-53) — a voiceless whisper on one
  voice in two of three runs (once through donor reuse), a half-voiced whisper on a child's voice, a laugh with
  complete words after the asset was shortened, a "crying" take nothing can measure. **Not listened.**

Not done

- No listening verdict on any expressive take. No measurement of the engine order's effect. No CPU, MLX or
  packaged-build check of the new server routes. Kept codes are not deleted with their generation. No MCP tool for
  expressions. Events inside a sentence, stacked references and whisper by example are not in the served engine.

Files (part 2): `backend/backends/qwen_expression.py`, `qwen_speaker.py`, `qwen_custom_voice_backend.py`,
`qwen_hybrid_backend.py`, `backends/__init__.py`, `backend/models.py`, `backend/routes/expression.py`,
`routes/generations.py`, `routes/studio.py`, `routes/__init__.py`, `backend/services/expression.py`,
`services/generation.py`, `backend/benchmarks/export_expression_assets.py`, `backend/tests/test_qwen_expression.py`,
`test_studio_api.py`, `test_studio_creator.py`, `tools/studio/creator/{director,document,mix,production,screen,service,text,voicebox}.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`, `app/tests/creator-contracts.test.mjs`,
`docs/adr/0010-forced-frames-and-expressive-events.md`,
`docs/harvest/2026-11-25-creator-expressive-and-product-harvest.md`, `tools/studio/CREATOR.md`, `ARCHITECTURE.md`,
`COMPATIBILITY-LEDGER.md`, `LEARNINGS.md`, `AGENTS.md` = `CLAUDE.md`, `CHANGELOG.md`, `HANDSOFF.md`, this file.

### Part 3 — first listening verdict, retrospective, listening queue, a lost production

Changes

- **Listening queue with stored verdicts.** `service.heard` / `POST …/parts/<p>/heard` (verdict per take: good,
  again, wrong + note; `apply` → one job "After listening" that retakes and directs), `GET works/<w>/heard`
  (evidence by method), `document.state` (a verdict outranks the screen), rejected takes are never picked or
  reused; UI `ListenQueue` in `CreatorPage.tsx` (context tail of the passage before, keys G/A/W/Space/arrows,
  rounds *To check* and *Not heard yet*, summary with one follow-up button), `listenItems`/`listenQueue` in
  `creator.ts`.
- **Store robustness (Windows).** A write waits for a reader instead of failing (`store._replace`, read retry):
  a production of the owner had failed with `WinError 5` after 2 of 14 passages (L-2026-11-56). Pick order no
  longer depends on one-second timestamps.
- **Retrospective** `docs/harvest/2026-11-25-creator-retrospective-and-bets.md` and L-2026-11-55: the owner's first
  listening verdict ("outstanding", the expressive part), usage data of the first day, wrong assumptions,
  hypotheses H1–H6, priorities. One claim of the part-2 harvest is withdrawn (flags are 6 % of picks, not a third).

Validation

- `backend/tests/test_studio_creator.py` 25 passed (verdicts and follow-up, notes without the assistant, the
  waiting write); contract tests 51 passed (queue order, context, modes); typecheck clean; ruff clean on
  `tools/studio` and the test.
- Real stack, on a **copy** of one work (never the owner's store): the queue through keyboard and note field;
  verdicts stored and summarised by method; one follow-up job retook a passage on the server in 14 s, kept the
  rejected take with its verdict and picked the new one.

Not done

- Nobody has used the queue with ears yet. Calibration of the screen from verdicts, the single-writer guard for
  the store, cut retention and every hypothesis of the retrospective are open.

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
