# Voicebox (AMD/ROCm fork) + Voicebox Studio — architecture

**State as of 2026-11-25** (branch `research/unified-hybrid-expressive`). This file
describes what the code does today. Decisions and their rationale live in
[`docs/adr/`](docs/adr/); measurements and negative results in
[`LEARNINGS.md`](LEARNINGS.md); the next action in [`HANDSOFF.md`](HANDSOFF.md).

## Processes

```text
Browser ─ React Studio (app/src/studio, Vite)
   │  /api/*             → Vite proxy → Voicebox server :17493 (FastAPI, one process)
   │  /studio-control/*  → Vite proxy (+ injected token) → Studio companion
   │
Studio companion = tools/studio/app.py supervisor + tools/studio/assist.py
   - starts/restarts a loopback Voicebox server (prefers backend/venv-rocm714)
   - Studio assistant: ChatGPT (Sign in with ChatGPT, Responses API) or the
     server's local LLM; owns all assistant credentials
   - Lab store (tools/studio/lab_store.py): Voice Lab sessions, experiments,
     append-only listening feedback, reports — plain files in data/studio-lab
   - Creator (tools/studio/creator/, routes /creator/*): works, intake, interpretation,
     casting, production jobs, music, sound direction, cuts, exports, versions and undo, moments and shorts — plain files in
     data/studio-creator (incl. the sound library `sounds/`, shared by all works)
   - never imports an engine, never owns a model
Voicebox server (backend/) — the only GPU/model owner
   routes → services → backends (engine registry) → qwen-tts / other engines
   SQLite + audio under %APPDATA%\sh.voicebox.app ; HF models under data/models
```

The upstream Tauri app (`app/src` outside `studio/`, `tauri/`) talks to the
same server; Studio and the Tauri UI share `app/package.json` and the Vite
multi-entry build (a known coupling, ADR-0001 step 5).

## Server responsibilities

| Area | Where | Notes |
|---|---|---|
| Process runtime | `backend/utils/windows_scheduling.py`, `backends/base.py:empty_device_cache` | Windows: 1 ms timer + no power throttling at server start; unload collects reference cycles before `empty_cache()`. |
| Engine registry, residency | `backend/backends/__init__.py` | if/elif dispatch (ADR-0001 step 4). Default `single` residency; any pair of `qwen`, `qwen_voice_design`, `qwen_custom_voice` may stay co-resident with ≥6 GiB headroom (`VOICEBOX_TTS_CORESIDENCY=0` disables). |
| Qwen engine core | `backend/backends/pytorch_backend.py` (`PyTorchTTSBackend`) | Loading, BF16/SDPA, CodePredictor modes (`upstream`/`fast`/`graph`/`full-graph`) with whole-request eager fallback and duration health check, frame telemetry, padded tensor batching, text-length runaway guard (`max_new_tokens`, `VOICEBOX_QWEN_FRAME_CAP=0` disables). Checkpoint subclasses override `MODEL_REPOS` and `_synthesize[_batch]`. |
| Qwen Base (clone) | `PyTorchTTSBackend` itself | Owns the prepared-voice prompt cache (`utils/cache.py`). |
| Qwen VoiceDesign | `backends/qwen_voice_design_backend.py` | Subclass; `instruct` per row; no prompt cache. |
| Qwen Hybrid (experimental) | `backends/qwen_hybrid_backend.py` | CustomVoice merged toward VoiceDesign at load (t = 0.3, `VOICEBOX_HYBRID_MIX`, speaker table kept): designs from a brief and directs vectors in one model (ADR-0007). |
| Qwen CustomVoice | `backends/qwen_custom_voice_backend.py` | Subclass of the core. Preset profiles → native speaker; cloned profiles → "directed clone": speaker vector from the reference audio + `instruct` delivery (ADR-0005). Mixed batches allowed. |
| Speaker space + voice recipes | `services/speaker_space.py`, `routes/voices.py` | Batch rows may carry a `speaker` recipe (blend sources / sample / axis moves); resolved on the CPU encoder before rendering and stored with recipe + vector in `generations.conditioning`. Learned space (Gaussian + age/gender axes) from this installation's voices; `/voices/space[/rebuild]`, `/voices/analysis/{id}`, `/voices/similarity`. VoiceDesign uses a recipe as identity anchor (ADR-0007). |
| Speaker vectors | `backends/qwen_speaker.py` | Model-library helpers: standalone Base speaker encoder (loads only `speaker_encoder.*`), native speaker rows, norm-preserving blend, vector-conditioned synthesis. Uses private qwen-tts 0.1.1 helpers (ledger). |
| Forced frames (experimental) | `backends/qwen_expression.py`, `services/expression.py`, `routes/expression.py` | A batch row on the vector path (`qwen_custom_voice`, `qwen_hybrid`; `upstream` mode; not MLX) may carry an `expression`: replay the first N codebooks of a kept take (performance transfer) or play an event's frames in front (prefix). Hooks on `talker.generate` and the code predictor exist only while such a batch runs. `keep_codes` stores a take's codes next to its audio; heard events live as assets in `<data dir>/expression-assets` (`/expression/assets`, `/expression/codes/{id}`). Capability `expressive_frames`. ADR-0010; private qwen-tts internals (ledger). |
| ROCm acceleration | `backends/qwen_optimizations.py`, `qwen_predictor_graph.py`, `qwen_talker_graph.py` | Model-generic over `model.model.talker.code_predictor`; selected per request via `optimization_mode`. |
| Generation pipeline | `services/generation.py`, `services/task_queue.py` | One serial GPU slot. Scalar `run_generation` and `run_qwen_batch_generation(engine=…)`. VoiceDesign takes are never chunked. |
| Word alignment | `services/alignment.py`, `POST /align` (`routes/transcription.py`) | Forced alignment of a known text against its audio (torchaudio `MMS_FA`, GPU, inside the serial slot): word start/end/score/reliable. Capability `word_alignment`. The Creator caches results per take and maps them onto cuts (`tools/studio/creator/words.py`, ADR-0013). |
| Profiles | `services/profiles.py`, `routes/profiles.py` | `cloned` / `preset` / `designed`; `origin` JSON provenance; `POST /profiles/from-generation`. |
| Capabilities | `GET /studio/capabilities` (`routes/studio.py`) | Route/build level incl. `voice_design`, `profile_from_generation`, `expressive_clone`, `expressive_frames`; model install state via `/models/status`. |
| Engine guides | `backend/engine_guides/*.md`, `services/engine_guides.py`, `GET /engines/guides[/{id}]` | Versioned model knowledge (VoiceDesign descriptions, CustomVoice delivery, cloning references) for the Studio assistant and MCP agents (ADR-0006). |
| MCP | `backend/mcp_server/tools.py` at `/mcp` | `capabilities`, `voice_guide` (incl. the `workflows` playbook), `design_voices`, `lab_takes` (typed voice recipes), `generation_status` (`wait_seconds`), `voice_analysis`, `transcribe` (also by `generation_id`), `list_takes`, `keep_voice`, `clone_voice`, `speak` (incl. `instruct`), `speaker_space`, `list_profiles`, `list_captures`; thin wrappers over the same routes/services as Studio. Server instructions, typed schemas and descriptions are the agent contract and are tested for discoverability (`backend/mcp_server/README.md`). |
| Studio-only server routes | `routes/studio.py`, `services/podcast_jobs.py` | Podcast job snapshots, export/remix, MP3, open-folder — slated for the companion (ADR-0001 step 2). |
| Benchmarks | `backend/benchmarks/` | Phase-0/1 harnesses; `voice_design_http` and `served_unified` drive the real serving path over HTTP. Research harness `research_lab.py` / `research_train.py` (in-memory weight recipes, sampling hooks, teacher forcing, LoRA, slot offsets, steering) and its probes are never imported by the server; model artefacts are pinned in `docs/research/model-artifacts.json` (ADR-0008). |

## Voice identity model

| `voice_type` | Meaning | Engines | Stable identity |
|---|---|---|---|
| `cloned` | reference audio + exact transcript | `qwen` (faithful), `qwen_custom_voice` (directed), others in `CLONING_ENGINES` | yes |
| `preset` | built-in speaker | `qwen_custom_voice`, `kokoro` | yes |
| `designed` | a text brief (draft); also the container of Voice Lab takes | `qwen_voice_design`, `qwen_hybrid`; with a voice recipe also `qwen_custom_voice` | **no** — every take is a new speaker |

A designed take becomes an identity only by `POST /profiles/from-generation`,
which creates a `cloned` profile (ADR-0002). Studio hides drafts from Create,
Batch and Podcast; they appear in Design and as "Design drafts" in Voices.

## Studio

Workspaces: **Creator** (beta, landing page), Create, Design, **Voice Lab** (beta), Podcast (legacy), Batch,
Research, Voices, History, MCP (`app/src/studio/App.tsx`).

**Creator** (ADR-0009, ADR-0011, ADR-0014, ADR-0016, ADR-0018, ADR-0019; `CreatorPage.tsx`, `CreatorSound.tsx`, `CreatorBook.tsx`, `CreatorMoments.tsx`, pure client and helpers `creator.ts`; companion package
`tools/studio/creator`, reference `tools/studio/CREATOR.md`). A work is a document: `work.json` (bible, cast,
part index), one `parts/<part>.json` per chapter or episode (verbatim text, scenes, segments with all takes and
the pick), cached take audio, immutable cuts, a decision log. Flow: `text.atomize` cuts the text
deterministically → the assistant understands the part and annotates atoms by number (`director`) →
`document.apply_interpretation` writes segments and adds new characters → casting picks saved voices or designs
new ones (VoiceDesign batch, `profiles/from-generation`) → `production.produce` renders what the document needs
as tensor batches (one request per engine), screens every take (`screen.judge`: words, defects, speaker, pace),
retakes failures, picks, and `production.cut` mixes an immutable cut (`mix.assemble`) from which every export is
derived (`exports`). Whether a take is current is derived from the route fingerprint (`document.route`), so a
recast or a new direction re-renders exactly the affected segments. Notes in natural language become validated
plans (`director.normalise_revision`, `document.apply_plan`). Listening verdicts (`service.heard`) are stored on
takes and in the decision log with the take's method and the screen's opinion; they outrank the screen in
`document.state` and are the calibration data for it (`GET works/<w>/heard`). The server sees only `voicebox-http/1` calls with
`source: studio_creator`. A passage whose direction carries an `event` (whisper, laugh, cry; experimental,
ADR-0010) is routed to `production._render_expressive`: donor takes on the Hybrid with kept codes, donor
screening, then the best donor's first two codebooks replayed on the cast voice; directed speech with a visible
reason when the server or the donors cannot do it. A production finishes one engine before the next
(faithful → directed → expressive) because the server reloads models when engines alternate (L-2026-11-52). Since ADR-0011 an untidy paste passes `intake.tidy` first (a recipe of layout operations checked against the words), a part carries a telling that shapes narration and the narrator's path, segments carry an `entry` that the montage applies (latch, overlap, interrupt, together), and a part's score of music cues (anchored to passages, tracks owned by the work) is mixed into the cut by `music.render_bed`; a cut with music is 48 kHz stereo with the voice and the music kept apart. History (ADR-0014, `creator/history.py`, reference `docs/creator/versions.md`): versions are whole-work states of content-addressed JSON objects (`works/<w>/history/`), never audio copies; restore and undo apply *aspects* of an earlier state (voice, character, passage, script, music, work) with takes merged, then re-pick fitting takes and make a kept mix with a matching signature current; every edit is one logical undo step; safety versions are made before risky jobs and restores; a new mix replaces a superseded draft mix (no export, no version, no running job), the only automatic removal; restore and undo are refused while a job edits the work. Duplicates are independent works sharing files by hard link. Natural timing (ADR-0017, `work.settings.dialogue`, the timing of new works): the montage places every line by its heard speech, found in the take itself (`mix.speech_span`; a mix needs no aligner and no server), and takes each pause from one table in heard milliseconds that reads a turn's context (`mix.natural_pause`: the tempo of the exchange, which can change inside a scene by `segment.tempo`, the line before, the reply, the register, how fast the lines were spoken); the director sets only the exceptions (latch, beat, overlap, interrupt, together). An interrupted line is rendered with an unheard continuation (`segment.runon`, written by the assistant, ADR-0015) and cut where the other voice comes in; word alignment is requested only for such a take and when an export needs words. The classic montage (pauses between file edges) stays per work as the earlier way and is unchanged; the experimental word-to-word montage of ADR-0015 is gone. Sound direction (ADR-0016, `creator/sound.py`, `creator/soundlib.py`): a work owns a sound world (places and things with a sound, each naming one recording), a part a soundscape (ambiences and events anchored to passages, each with a tier and the words of the text it comes from), and a stance (`off`, `subtle`, `atmospheric`, `cinematic`) filters that one plan; the assistant plans it in one call per part and revises it from a note; recordings come from a Studio-wide content-addressed library filled from Openverse (openly licensed, no key) or the author's files, are measured on arrival, and are mixed as a third layer of the cut (`sound.wav` beside `voice.wav` and `music.wav`) with credits in the cue sheet; a part without sound keeps its mix signature and its path. Books (ADR-0018, `creator/books.py`, `creator/bookwork.py`, `creator/book_service.py`, `CreatorBook.tsx`): a book file is read by a format reader (EPUB, HTML, Markdown/text) into pieces in reading order, and one shared structure gives every piece a role and an inclusion, restores drop-cap letters from the book itself and decides novel or collection; import creates a part per story piece and nothing else. A novel is read once (a digest per chapter, then the people with their arc per chapter, reconciled with the digests) and every chapter is interpreted only when it is prepared, with what the reading knows of each character at that point; a collection keeps a cast per story (`character.story`, `store.visible_cast`) and offers the other tales' voices as an ensemble. A chapter's stage is derived (imported → prepared → previewed → produced → approved); a preview is a mix of its own made from the chapter's takes. Revision plans can add characters, change what a passage is (speech, thought, narration, attribution) and whether it is heard, set accents (reminded only on directed takes, where the speaker vector cannot carry them), ask for voices and propose standing rules (`work.rules`) that every interpretation sees; sound iterations keep what a note is not about (`sound.merge`). Moments and shorts (ADR-0019, `creator/moments.py`, `creator/moment_service.py`, `CreatorMoments.tsx`): a moment is a range of passages of one chapter (`moments.json`), never a time in a mix; it is marked while listening (M in the script) or proposed by the director as teaser editor (one call per chapter as it is heard, then one for ideas of shorts that may use stretches of moments; production facts without the assistant), with evidence instead of a score. A short is a document of its own (clips, word-level cut points, left-out lines, transitions whose `ms` is the silence between voices, the scenes' music and sound kept or not, a bed of the work's music, headline, end card, its own undo) that plays from sources - stretches of a chapter mix kept layer by layer - and renders in about a second into an immutable cut in the chapter schema, so MP3, subtitles and video come from the existing exports; when a chapter is mixed again each clip says what changed and nothing changes until the author takes the new recording.

The other workspaces: Voice Lab (`VoiceLabPage.tsx`,
pure logic `voiceLab.ts`) grows a voice as a family of takes: casting from an
idea, wishes turned into model-aware moves by the assistant (or a keyword
planner), methods with maturity labels, keep via `/profiles/from-generation`.
Research opens on the Listening Lab (`ListeningLab.tsx`, `research.ts`):
experiments with briefing, blind A/B / rating / identity trials, results,
verdicts, report export; the speed harness is a tab. Both read/write the
companion Lab store (`labStore` in `api.ts`; guide `tools/studio/LAB.md`). Create offers Faithful/Directed delivery for cloned
voices (`delivery.ts`); Voices auditions a voice in several deliveries
(`VoiceAudition.tsx`); Design pairs descriptions with duration-budgeted
audition scripts and variations (`voiceIdeas.ts`) and offers random persona
sparks (`surprise.ts`). Design logic is split into pure domain code
(`voiceDesign.ts`, contract-tested) and the page (`DesignPage.tsx`). All server
access goes through `api.ts`, which negotiates capabilities (enhanced document,
or OpenAPI probe for stock servers) and degrades features instead of failing.
Browser storage holds drafts/preferences only; backend history is
authoritative for takes and jobs.

## User data and backups

`scripts/backup-workspace.ps1` archives source, a full git bundle, unique
ignored repo data (incl. the Studio Lab store `data/studio-lab` and the Creator store `data/studio-creator`) and `%APPDATA%\sh.voicebox.app` (SQLite via online-backup
API, secret columns redacted) and verifies every entry. Not covered: browser
localStorage, `%LOCALAPPDATA%\VoiceboxStudio` (encrypted assistant
credentials, intentionally excluded).

## How to maintain this document

- **Purpose:** the current, verifiable architecture and ownership map.
- **Update when:** a responsibility moves, a process/route/engine is added or
  removed, or an ADR migration step lands. Update in the same commit.
- **Not here:** rationale (ADRs), measurements (LEARNINGS.md), task lists or
  session history (HANDSOFF.md, Changelog_Fork.MD), wishes (ROADMAP.md).
- **Stale content:** delete it; git history is the archive.
