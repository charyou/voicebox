# Voicebox Studio deep-dive handoff

**Updated:** 2026-12-02
**Scope:** `tools/studio`, `app/src/studio`, and the small persisted/backend API
surface required by Studio.  
**Launch command:** `python tools/studio/app.py`

This document explains why the current Studio is structured as it is. Read it
before changing Studio UX, workflow boundaries, persistence, or backend
supervision. Performance evidence remains governed by `AGENTS.md` and
`ROADMAP-STATUS.md`.

## 2026-12-02 Creator: moments and shorts

Decision: [ADR-0019](../../docs/adr/0019-creator-moments-and-shorts.md); routes and fields in [CREATOR.md](CREATOR.md)
(section *Moments and shorts*). New HTTP surface under `works/<w>/moments…` and `works/<w>/shorts…` (companion only;
no server change). UI: a *Moments* tab between *Sound* and *Export* (`CreatorMoments.tsx`; a short opens in place,
`&short=<id>` in the URL), **M** / *Moment* / context menu in the script, moment marks in the text.

Lessons:

- **Anchor to what the author means, not to the file it was heard in.** A moment is passages; a mix is replaced by
  the next draft. A short, on the other hand, must keep the sound it was made with: two different anchors for two
  different promises.
- **Marking must not stop listening.** M marks what was just heard (the line before too when the current one has just
  begun) and grows on the next lines; the toast says what happened, including "already in it".
- **A short has its own undo.** The work's Ctrl+Z does not reach it, and inside an open short Ctrl+Z is the short's -
  two histories, each where its edits are made.
- **A model's references need the form spelled out.** "3.2" is clear to a reader and was an integer 3 to a parser.
- **The page's generic action handler reads `history`, `work`, `part`, `job` from any answer**: a short's own undo
  information is called `steps` for that reason.

## 2026-12-01 Creator: books

Decision: [ADR-0018](../../docs/adr/0018-creator-books.md); routes and fields in [CREATOR.md](CREATOR.md) (section
*Books*). New HTTP surface: `PUT books` (raw file body, up to 80 MB), `GET/PATCH works/<w>/book`, `POST works/<w>/book/read`,
`POST works/<w>/book/initials`, `PATCH works/<w>/book/entries/<e>`, `POST works/<w>/cast/approve`, `POST/PATCH/DELETE
works/<w>/rules[/<r>]`, `POST works/<w>/rules/apply`, `POST …/parts/<p>/{prepare,preview,approve}`; `segments` and
`sound/idea` take new fields. No new boundary: book files are read by the companion with the standard library
(`zipfile`, `html.parser`, `xml.etree`) and stay in the work's folder; only chapter text goes to the assistant, as
before. UI: a *Book* (or *Collection*) tab first for book works (`CreatorBook.tsx`), *I have a book* on the start
screen, *Not heard* in the script toolbar.

Lessons:

- **One next step beats a dashboard.** A 194-tale collection and a 5-chapter novel open on the same card: what to
  do now, with what it costs, and the rest below it.
- **Nothing expensive happens because a file was opened.** Import is structure; reading, casting and rendering are
  each one decision of the author (or of `auto`).
- **A validator has to follow intent.** Twice the assistant's plan was right and the checks threw it away (a new
  person whose name overlapped an old one, Mrs. folded into Mr.). Strict where somebody says "new", loose only where
  a model guesses.
- **Show why something is silent.** A struck-through line says nothing; "skipped · rule · speak" says what to do.

## 2026-11-29 Creator: sound direction

Decision: [ADR-0016](../../docs/adr/0016-creator-sound-direction.md); routes and fields in [CREATOR.md](CREATOR.md)
(section *Sound*). New HTTP surface: `POST …/parts/<p>/sound`, `POST …/parts/<p>/sound/idea`, `PUT works/<w>/sounds`
(raw file body, up to 120 MB), `PATCH/DELETE works/<w>/sounds/<s>`, `POST …/sounds/<s>/use`, `POST works/<w>/sounds/find`,
`GET sounds`, `GET sounds/<asset>/audio`, `DELETE sounds/<asset>`; `…/cuts/<c>/files/` also serves the layers and
`without-sound.wav`.

**A new boundary: the companion now talks to the internet for one purpose.** Looking for a sound sends a few English
search words to `api.openverse.org` and fetches the chosen file over https from the host that catalogue names
(Freesound's CDN, Wikimedia). Nothing else leaves: no text of a work, no audio, no account, a generic client name
(`soundlib.USER_AGENT`). It happens only when somebody asks for a sound design or a search, never in the
background; without a connection every other part of the Creator works and a sound says that it waits. The UI
plays a search result that is not fetched yet straight from its host, so the browser tells that host this page's
local origin. Fetched files are decoded by ffmpeg like imported music and stay under 16 MB each.

Lessons:

- **Plan rich, play restrained.** One plan with tiers and a filter beats a plan per taste: the amount of sound is
  then a control, not a conversation, and "off" is exactly the piece that existed before.
- **Measure a real mix before trusting a level.** Every number that was wrong (places 31 dB under the voices, a
  ring of eight seconds, a click louder than speech) passed its unit test and was plain on the first real mix.
- **What a model chose from a title must be one click from an ear.** The recording by itself, its alternatives and
  the same mix without sound are each one click; the check says only what it measured.
- **Reuse by identity, not by similarity.** "Room tone" is not a place. A library that reuses loosely makes every
  hall sound like the first café it met.
- **A sound belongs to its passage.** Mute the passage and the sound goes with it; never let an anchor fall
  through to the nearest thing that is audible.
- **Develop on the owner's real productions, on copies.** Two thirds of one reference production were muted by its
  author; no fixture had that.

## 2026-11-26 Creator: telling, intake, dialogue timing, music

Decision: [ADR-0011](../../docs/adr/0011-creator-telling-intake-timing-music.md); routes and fields in
[CREATOR.md](CREATOR.md). New HTTP surface: `POST …/parts/<p>/tidy`, `POST …/parts/<p>/score`,
`POST …/parts/<p>/score/idea`, `PUT works/<w>/music` (raw file body, up to 300 MB — the JSON body limit is for
documents), `PATCH/DELETE works/<w>/music/<t>`, `GET works/<w>/music/<t>/audio`. Lessons:

- **Anchor to the document, never to seconds.** Music cues sit on passages, timing sits on segments; both follow
  any retake, pause or re-interpretation, and the cut stays the only place where seconds exist.
- **Ask the model for a recipe, execute it yourself.** The assistant may write regular expressions for an unknown
  text format; the companion runs them and refuses any that change a word. Flexibility without trusting output.
- **Give an assistant the granularity its own idea needs.** The music director's first ideas ended music "before
  the punchline" but could only anchor to scenes (L-2026-11-58).
- **An out-of-band change does not refresh the page.** A track imported through the API showed "No track yet"
  until the work was reloaded; the UI path returns the new work and is current.
- QA again on a second instance with `VOICEBOX_STUDIO_CREATOR_DIR` pointing at a **copy** of one work.

## 2026-11-25 Creator (first vertical slice)

Decision: [ADR-0009](../../docs/adr/0009-creator-work-documents-and-production.md); practical reference:
[CREATOR.md](CREATOR.md); field report: `docs/harvest/2026-11-25-creator-first-slice.md`.

The Creator is the new landing workspace: text or idea in, a work document with cast, direction, takes, cuts and
exports out. It is the first consumer of the audiogram tool (video export from a cut's cue sheet) and of the
take-screening ideas of the North-Star harvest (`creator/screen.py`). Lessons that apply to any later Studio work:

- **Derived state beats flags.** "Is this audio still valid" is computed from what a take was rendered from. A
  recast, an edit and an undo all fall out of one comparison, and nothing can go stale silently.
- **A page that shows derived state must re-read it when its inputs change.** The script view once said "up to
  date" after a recast because only the work was refreshed; the part is now re-read whenever the work changes.
- **Job lists read from disk lag behind the live job** (progress is saved at most every 0.4 s and not at all
  between events). Overlay the live state.
- **A proposal the user has to act on belongs where the user is** (the plan card sits in the sticky director bar,
  not at the end of the script).
- **Buttons that repeat in a list need distinct accessible names** ("Use the saved voice X"); the agent's own
  mis-click in the voice picker was the test.
- **The companion has to be restarted for Python changes; the page hot-reloads.** The Creator page shows a
  clear message when it talks to a companion without Creator routes (`GET creator/version` → 404).
- QA was done on a second instance (`VOICEBOX_STUDIO_PORT=7861`, `VOICEBOX_STUDIO_INBROWSER=0`) that reuses the
  running backend; the owner's Studio on 7860 was never restarted.

## 2026-11-25 Audiogram export tool (from the North-Star showcase)

`tools/studio/audiogram.py` is a new standalone export tool: an audio file plus a cue sheet (speakers, line
times, texts, optional register and events) becomes a captioned, audio-reactive MP4 in short, landscape or
square format, with a `.srt` sidecar. It imports no engine and talks to no server; it needs numpy, Pillow and
the `ffmpeg` binary. Usage and spec: `tools/studio/README.md`; tests: `backend/tests/test_studio_audiogram.py`.

It is wired into the Creator's Export tab since session 26 (`creator/exports.py`); the research montage
(`backend/benchmarks/showcase_northstar_video.py`) is the other cue-sheet producer. The intended product step - an adapter from a Podcast job
snapshot and a companion route - is described with its first step and success criterion in
`docs/harvest/2026-11-25-north-star-production.md` (idea F), together with the design reasons kept from the
build: one stage instead of a speaker grid, per-cue normalisation of the audio features (a whisper has to move
as much as a shout), the lowest fifth of a short left free, an always-visible disclosure line for cloned
voices. Known weakness: caption chunks break by length, not by clause.

## 2026-11-15 Voice Lab (Designer Beta) and Listening Lab

Decision: [ADR-0007](../../docs/adr/0007-voice-lab-and-listening-lab.md); practical reference: [LAB.md](LAB.md).

- **Why a second designer instead of rebuilding Design:** the classic Design
  workspace is a reliable, assistant-independent path (owner request: keep
  it). The Lab is AI-first and exposes experimental methods; mixing both would
  make the reliable path harder to trust.
- **Mental model: a family of takes.** A session = idea + one shared audition
  script + rounds. Every take records method, label, parent takes (lineage)
  and `identity_of` (the take it should still sound like); vector methods also
  carry the server-stored voice recipe. The shared script makes rounds
  comparable; script changes are versioned in the session.
- **Wish → plan → takes.** ChatGPT gets the method catalog (with maturity and
  research notes), the engine guides and the listening evidence, and returns
  2–4 moves (usually identity-keeping experimental ones plus a stable
  alternative). The plan is editable before rendering (labels, briefs,
  deliveries, sliders, blend partner, seeds). Without ChatGPT: keyword planner
  + manual method palette. Moves are grouped into one tensor batch per engine.
- **Product use = research evidence.** ♥/✕/"same person?" in the Lab are
  feedback events on the synthetic experiment `lab-<session>`; a shortlist
  becomes a blind pairwise experiment. Method badges show the evidence.
- **Listening Lab replaces static listening pages for collaboration.** The
  owner's complaint (2026-11-15) was not knowing what each page tested; every
  experiment now opens with question, why, baseline vs new, listen-for,
  promising-if and the decision it drives. Measurements are revealed only after
  answering. `listen_page --serve` remains for raw browsing.
- **Persistence:** sessions/experiments/feedback in the companion Lab store
  (files, revision-guarded session PUTs, append-only feedback); takes in server
  history. The Lab saves through one serialised chain with the latest revision
  so quick successive edits never conflict; state updaters stay pure.

Lessons: Windows Git Bash cut long heredocs in tool calls — write patch scripts
to files. Vite dev server must be restarted for a new companion (the Studio
already running on :7860 keeps the old companion until restarted; QA ran a
second instance on :7861 against the same backend). Hash routes now accept
parameters (`#/research?experiment=…`).

Open: owner listening of the seven probe experiments; method graduation;
Podcast per-speaker delivery (still open from 2026-11-14).

**Same evening, after the owner's first use:** the three entries were engines
disguised as intents and Discover ignored the description; methods were named
by implementation. Rebuilt around intents ("what reaches the model" line,
intent-grouped palette, Lab flags for A/B pairs, Relatives). The lost sessions
came from a stale companion behind a hot-reloaded page — every companion
feature now needs the `/lab/version` handshake and a client fallback. Owner's
words that guided it: "Make older … sofort klar, was es hilft."

## 2026-11-14 Voice discovery, directed delivery and agent parity

Journey this serves: Discover → Design → Audition → Compare → Refine → Save →
Direct → Produce → Reuse. Separate concepts in the UI and code: **identity**
(profile), **text**, **delivery direction** (`instruct`), model-specific
controls.

- **Design → voice ideas** (`voiceIdeas.ts`, pure, contract-tested): the
  assistant writes *pairs* of description + audition script, because the
  script shapes character as much as the description (Bavarian words carry a
  dialect better than any description; a dry line makes a dry voice audible).
  Controls stay few: Similar/Distinct/Wild, Subtle/Balanced/Bold, optional
  style directions. "Design N ideas" renders every idea as one take of one
  tensor batch (per-row instruct + text). "More like this" on a take asks for
  close variants of that take's description, keeps its script for a fair
  comparison and uses the optional free-text feedback ("older, more gravel").
  Description and script regenerate independently ("New description",
  "New script", both undoable).
- **Audition length is duration-based, not a character cap.** Target 20–25 s,
  hard maximum 30 s (a kept take becomes the clone reference). Pace differs by
  voice (German VoiceDesign median 14.7 chars/s, slow voices ~10), so the
  budget comes from a pace class of the description and, once takes exist,
  from their *measured* pace. Scripts are trimmed only at sentence ends.
  The prompt gives the LLM per-pace character targets because it chooses
  the voice's pace itself.
- **Without ChatGPT** the same buttons work: local Qwen3 if its JSON parses,
  otherwise a curated library of eight characterful pairs (de/en). The source
  is always shown.
- **Directed delivery** (ADR-0005): Create and Batch offer Faithful (Base ICL,
  default) vs Directed (CustomVoice with the voice's speaker vector +
  direction). Direction presets plus "Suggest for this text" (assistant with
  the delivery guide). Voices → "Try deliveries" auditions one saved voice in
  Faithful + up to four directions with the same words (fixed comparison text
  for fair A/B, or a fresh assistant script). This supersedes the 2026-11-13
  rule "do not expose per-line emotion for saved voices".
- **Model knowledge** comes from server engine guides (ADR-0006), fetched once
  per session; stock servers fall back to a one-line default.
- **Agents** reach the same operations through MCP (`voice_guide`,
  `design_voices`, `keep_voice`, `generation_status`, `speak` with
  `instruct`) — no second business logic.

Lessons: JS `\b` is ASCII-only even with `/u` ("älterer" did not match a
`\balt` pattern) — use `(?<!\p{L})`; a `<Field>` is a `<label>`, so a chip row
inside it forwards label clicks to the first chip — use a `<div>` wrapper.

- **Surprise me** (`surprise.ts`, owner request 2026-11-15): one random
  persona *spark* from local pools (role, audible age traits, temperament,
  timbre, German regional accent; "absurd" = role-breaking characters). It is
  persona-first by default because the persona is the strongest creative lever
  and the user's script should survive; "with a fitting script" writes both.
  Offline the spark itself becomes the description; with an assistant it is
  expanded, not replaced. Franchise characters are expressed generically
  ("fairy-tale princess"), never by name. Seeds are scrambled so neighbouring
  seeds do not correlate.
- **Voice ideas are browser drafts** (localStorage): they survive workspace
  switches and reloads; takes remain backend history.

Open: Podcast per-speaker delivery mode with per-line directions needs the
durable job snapshot to persist engine/instruct per row (not done); blind
listening of directed vs faithful identity.

## 2026-11-13 Design workspace (Qwen VoiceDesign) and Studio assistant

New eighth workspace **Design** (`DesignPage.tsx`, pure logic in
`voiceDesign.ts`). Journey: Describe → Listen/compare → Keep → Reuse.

- **Describe:** free text plus toggleable trait chips (exclusive groups for
  voice/age; whole-phrase matching so "male voice" never matches inside
  "female voice"). Chips write English phrases because Qwen documents
  English/Chinese briefs; the voice still speaks the selected language.
  "Polish" rewrites the brief through the Studio assistant (ChatGPT when
  connected, else local Qwen3) and is undoable.
- **Listen:** one primary action designs 2–4 takes as one tensor batch (one
  shared seed; each row is still a different speaker). The test line doubles as
  the future reference, so it is capped at 350 chars and the default lines aim
  for ~8–15 s. Rounds are rebuilt from server history (`/history?profile_id=`),
  so takes survive reload and restart; the draft id is the only browser state.
- **Keep:** opens a dialog with a suggested name; Whisper verifies the take
  speaks its exact line (mismatch requires "Save anyway"), then
  `/profiles/from-generation` creates a normal cloned voice with provenance.
  The dialog immediately offers "Speak" with the saved voice (Base engine,
  exactly what Create/Batch/Podcast use) and "Use in Create".
- **Drafts** are `designed` profiles. Create/Batch/Podcast never list them;
  Voices shows them as "Design drafts" with "Open in Design"; designed voices
  show their brief/seed/source take.
- Model state is visible next to the primary action (installed / loads with
  the first take / not installed + Download).

Product decisions and their reasons: [ADR-0002](../../docs/adr/0002-voice-design-then-clone.md),
assistant boundary [ADR-0004](../../docs/adr/0004-studio-assistant-llm.md).
(Superseded 2026-11-14: per-line direction for saved voices now uses
directed clones, see above. Re-designing per line still changes the speaker.)

Lessons: an `includes()` trait check produced a visible false positive
(Female implied Male); the local LLM was briefly removed and restored —
keep local paths as alternate execution routes of the same function, not
separate features; a non-daemon `threading.Timer` kept test processes and the
launcher alive for 10 minutes — every helper thread in the companion must be a
daemon.

## 2026-09-27 Qwen preset voices and model visibility

Studio now reads the complete `/profiles` list. Voices groups reference clones
and presets, puts the latter first, and shows each preset's required engine and
speaker ID without reference-sample controls. Its selected-voice panel opens
Create with that profile. Create passes the preset engine explicitly to
`/generate`, exposes Qwen CustomVoice's optional style instruction, and omits
Qwen Base-only optimization modes for presets. It offers model-size switching
only between installed Qwen sizes when `/models/status` is available and
distinguishes the selected size from the model currently loaded in the server.
Generation history displays the
actual engine and size recorded by the backend.

Batch, Podcast, and Research still receive cloned profiles only. Their
`/generate/qwen-batch` path validates every row against the Qwen Base engine;
showing a preset there would make an apparently valid selection fail. The
existing Qwen model registry and model-status route supply the overview;
Studio does not own a second model inventory or model process. `designed`
profile metadata remains a future schema path, not a Voice Designer engine.

The 2026-09-27 loopback API reported 19 clones, two Qwen CustomVoice presets,
three Kokoro presets, Qwen Base 1.7B installed, and Qwen CustomVoice 1.7B
installed and loaded. MCP `initialize` and `voicebox.list_profiles` succeeded.
This UI change made no backend edit and required no restart, model unload, or
generation. Validation: 15 Studio contract tests, TypeScript checking, and a
multi-entry production build passed. Browser QA confirmed Aiden and Ryan in
Voices, Aiden preselected in Create with a 1.7B loaded status and style field,
and clone-only Batch choices. No new audio-quality or performance claim follows.

Next: add a serial preset-capable job contract and corresponding resume path
before exposing CustomVoice in Podcast or Batch. A real Voice Designer engine
requires separate model, generation, hardware, and packaging qualification.

## 2026-08-23 mixed History and Podcast identity UX

History is now one chronological job stream rather than a Podcast cluster
followed by an incomplete newest-100 generation grid. The React Studio owns the
view model: it groups the core history ledger by persisted `batch_id`, uses
recent Studio metadata and durable Podcast snapshots for classification/title
and replacement-take membership, and treats unbatched generations as Clips.
Filtering, search, status aggregation, ordering, and incremental `/history`
pagination happen in Studio. Tensor inference time is aggregated once per
batch group before RTF is computed.

The UI presents full visible job IDs with copy actions, type and state chips, search, month headings,
incremental scroll loading plus a manual fallback, and job-specific actions.
Podcast opens the durable matrix, Batch discloses child outputs, and Clip keeps
playback/WAV prominent. Only MP3/folder actions depend on the separately
advertised `generation_exports` feature. A rolling or older server can therefore
still expose correctly grouped Studio jobs and working filters from its core
history response.

Podcast identity is now captured in Production step 1. An imported filename or
the first script words provide a non-blocking fallback, reopened durable jobs
rename through a title-only snapshot update, and “Prepare another Podcast”
clears episode/script/cast/render identity while keeping reusable series,
format, speaker-brief, and production preferences. The historic turn matrix
adds search, state filtering, and 40-row progressive rendering.

Related fixes: Studio-launched Vite redirects `/` to `/studio.html` without
changing the normal Voicebox app root; route changes reset the workspace scroll;
Create and Batch follow the selected profile language; Create persists its last
submitted generation ID and restores that output from authoritative history;
recent Batch entries link into the Batch-filtered History view; completed clips
can request a cached 192 kbps MP3 derivative and open only the known persisted
audio directory. WAV remains the archival source.

Validation: 17 Studio API tests and 26 adjacent Studio/generation tests passed
with the repository packages under compatible bundled Python 3.12. TypeScript,
12 Studio contract tests, scoped Ruff, Python compilation, and a multi-entry
Vite production build to a temporary output directory passed. The in-app
browser verified visible full IDs and that the Podcast and Batch filters find
Studio-owned jobs while progressively reading the unchanged core history API.
The backend did not need a restart for this repair. No GPU, audio-quality, or
performance claim changed.

## 2026-08-21 MCP integrations workspace

Studio now has a seventh persistent workspace, **MCP**, for discovering and
configuring the existing Voicebox MCP server. This is a client-setup surface;
it does not create a second MCP server or implement the still-deferred Studio
Podcast MCP companion.

- The displayed endpoint is derived at Vite startup from the same configured
  `VOICEBOX_API_URL` used by the `/api` proxy, so custom backend ports remain
  truthful. The default is `http://127.0.0.1:17493/mcp`.
- Copy-ready presets cover Claude Code (CLI), Codex (TOML), OpenCode (remote
  MCP JSON), and a generic `mcpServers` JSON shape. Each preset uses a stable,
  distinct `X-Voicebox-Client-Id` for per-client voice bindings.
- **Test connection** sends a real, read-only MCP `initialize` request through
  Studio's backend proxy. It is disabled while the backend is offline.
- The page names the four currently registered core tools and links to each
  client's official MCP documentation. OpenCode's remote `type`, `url`,
  `enabled`, and `headers` schema was checked against its current official
  documentation on 2026-08-21.
- The configured URL and preset generators have contract coverage, and the
  TypeScript check plus a multi-entry production build pass.

This page deliberately does not edit other applications' configuration files,
does not claim localhost works from ChatGPT web, and does not expose the
planned Podcast writer-handoff MCP before the companion ownership boundary is
implemented.

## Product intent

Studio is an internal development application, but it must behave like a
credible customer product. Its purpose is to exercise the real Voicebox
backend without exposing backend implementation detail as the primary
information architecture.

The design target is a reduced, workflow-led application in the general class
of OpenAI or ElevenLabs tools:

- one obvious next action;
- only relevant controls visible at the current step;
- safe defaults before experimental controls;
- persistent jobs and global observability;
- enough technical evidence to make research decisions, without making every
  screen look like a debug form;
- Windows/full-HD first, with responsive behavior rather than a fixed desktop
  canvas.

The React Studio is the default. The former Gradio UI remains temporarily
available through `VOICEBOX_STUDIO_LEGACY_GRADIO=1`, but it is not the product
surface and should not drive new UX decisions.

## 2026-08-21 Podcast cold-start regression fix

Opening Studio directly on `#/podcast` while backend capability negotiation was
still pending previously caused an infinite React update loop. The Podcast
capability effect treated the unknown state as proven baseline support and
repeatedly replaced the persisted draft with another `upstream` object. React
reported `Maximum update depth exceeded`, flooded the console, and could leave
the page unresponsive or apparently blank.

The reconciliation contract is now:

- unknown/disconnected capabilities never mutate the draft;
- a connected baseline server downgrades unsupported tensor batch size and
  research mode once;
- an enhanced or already-reconciled draft retains object identity;
- selected durable jobs are cleared only after connected capabilities prove
  durable Podcast support absent.

Regression coverage checks disconnected identity preservation, enhanced
identity preservation, baseline downgrade, and repeated idempotency. The exact
offline browser cold-start stayed rendered for five seconds with no
update-depth warning. The only console errors were expected failed API/control
requests from intentionally running plain Vite without a backend/supervisor.

The supervisor was also retested from a real cold state with ports 7860 and
17493 closed. The React shell became available while backend import was still
running, then the launcher selected `backend/venv-rocm714` and health reported
Torch `2.12.0+rocm7.14.0`, HIP `7.14.60850`, and the RX 9070 XT. Capability
negotiation switched the UI to Voicebox enhanced. A subsequent model load,
tensor-batch POST, and durable Podcast snapshot PUT all succeeded, confirming
normal AppData write access as well as process startup.

Do not diagnose the prior `Internal Server Error` as ROCm from its UI context.
The captured failing backend log says `sqlite3.OperationalError: attempt to
write a readonly database`; it came from a deliberately sandboxed Codex launch
that could read but not write the user's AppData directory. Likewise, injecting
an old venv through `PYTHONPATH` can override the direct 7.14 environment and
produce misleading 7.2 runtime telemetry. Production launcher qualification
must use a clean environment and normal AppData permissions.

## 2026-08-20 packaging and ownership audit

The product goal is a separately shippable, more capable Studio that uses a
Voicebox-compatible server rather than embedding TTS. The current code has the
right runtime boundary but has not completed the release/package boundary.

- Baseline/enhanced means observable HTTP capability, not official/fork name or
  ROCm/CUDA/CPU identity. The capability endpoint does not restrict server
  behavior. Its present fields are route/build-level; selected-engine support
  is a separate concern and must fail safely until represented explicitly.
- The React entry point uses Studio-local components and imports no backend or
  engine code. It still shares `app/package.json`, dependencies, Vite config,
  and a multi-entry build with the normal Voicebox UI.
- `tools/studio/app.py` is model-free but still derives repository, venv,
  binary, data, and `node_modules` paths from the current checkout. Plain Vite
  is possible but relies on the `/api` proxy; this is not yet a standalone
  installer/static distribution contract.
- Fork-only durable Podcast jobs, replacement takes, mixing, export, and local
  directory behavior currently execute inside `backend/routes/studio.py` and
  `backend/services/podcast_jobs.py`. During Priority B, Studio-specific state
  and composition should move behind companion interfaces while the current
  fork routes remain an enhanced adapter during migration.
- Voicebox remains responsible for models, profiles/samples, generation,
  history, shared queue, runtime reporting, and engine-specific batching. Do
  not copy those implementations into Studio or create a second model owner.
- Tests are separated by concern but not yet by package: browser contracts are
  under `app/tests`; Studio FastAPI and launcher tests are under
  `backend/tests`; ROCm/model correctness and benchmarks also remain under
  `backend`. Companion extraction must move only companion-owned tests.

Corrected assumptions: a common frontend build does not prove independent
shipping; HTTP-only does not prove the launcher is repository-independent; and
the local refs show `origin/main` aligned with `upstream/main`, with the ROCm
work on the aggregate branch. Do not infer fresh remote state without fetching.

Exact next architecture action: define/scaffold the no-GPU companion package,
configurable static/API proxy boundary, and ownership tests. Extract durable
Podcast persistence/composition behind that interface before exposing the
read-only Podcast MCP. Retain baseline/enhanced adapters and keep all TTS model
ownership in Voicebox.

## 2026-08-20 Priority A compatibility and Podcast contracts

### Decisions and contracts

- The fork now exposes one read-only `GET /studio/capabilities` document with
  `schema_version: 1` and `api_contract: voicebox-http/1`. This endpoint does
  not inspect or initialize an engine. Its enhanced fields are explicit;
  `true_audio_streaming` is false.
- A capabilities 404 means an older server. The client verifies `/health` and
  reads `/openapi.json`, then derives only exact baseline path/method support.
  Missing core operations fail closed. Server version, GPU, vendor, runtime,
  and backend strings never activate a feature.
- The same React build renders `Disconnected`, `Voicebox baseline`, or
  `Voicebox enhanced`. Baseline retains profiles, samples, Create, history,
  scalar Batch, and scalar Podcast production. Runtime details, tensor batch,
  durable Podcast jobs/remix/export, research-only modes/flagging, sample audio
  download/replacement/mono conversion are hidden or disabled. Enhanced keeps
  the complete existing fork flow.
- Baseline Batch/Podcast submits ordered `/generate` requests with `upstream`
  semantics and omits the fork-only optimization field. Voicebox remains the
  only queue/model owner. Browser draft plus recorded generation IDs permit a
  baseline Podcast to poll authoritative history across reload; this is not a
  durable backend job and the UI says so.
- `podcastContracts.ts` is the runtime-validated schema-v1 contract source for
  Format Preset, Series Bible, Guest Dossier, Episode Brief, Writer Handoff,
  Imported Script, and Durable Job Snapshot. Existing `ScriptRow` and
  `parsePodcastScript` remain the import domain; no second parser was added.
  Series owns reusable world/hosts/tone/rules/continuity, Episode owns topic
  and guest selection, and Guest Dossiers are independently reusable.
- Guided/exploratory briefs require an explicit selected-topic checkpoint
  before `createWriterHandoff`. Writer handoff and Imported Script are strict
  editorial contracts and reject local profile IDs. The local Production Cast
  is the first place profiles appear. Portable contracts reject Windows/UNC/
  common absolute Unix/file-URI paths.
- Backend Podcast snapshots now carry schema version 1, kind, and stable ID.
  Legacy snapshots migrate on read; absolute `zip_path` fields become portable
  `artifact_name` values. Internal filesystem resolution remains private to
  the backend.

### Validated flows and failures

- `npm run test:studio-contracts`: 7 passed. This covers 404 baseline fallback,
  missing-core fail-closed behavior, ordered scalar fallback without
  `optimization_mode`, Enhanced tensor routing, capability-driven Runtime/
  Batch/Podcast availability, guided/exploratory checkpoints, portable writer
  handoff, parser-row reuse, and schema migration.
- `backend/tests/test_studio_api.py`: 15 passed with the documented bundled
  Python 3.12.13 plus the reference venv packages; no model was initialized.
- `npm run typecheck` passed. `npm run build` reached output cleanup but failed
  because `app/dist/assets` is locked; the same Vite multi-entry build passed
  to `backend/tests/.tmp-priority-a-build`.
- `npm run lint` was executed and failed on existing repository-wide Biome
  accessibility/style diagnostics outside Priority A. Scoped Ruff passed for
  route/service/test files; `backend/models.py` still has its pre-existing
  whole-file modernization debt. No unrelated lint rewrite was attempted.
- No browser interaction smoke and no live stock Voicebox server smoke ran.
  No GPU, model, audio generation, benchmark, push, PR, or external action ran.

The optional Podcast MCP was not started. The real Studio MCP surface is still
empty: no resources, HTTP mount, or `get_podcast_writer_handoff` tool exists.
Exact next action: clear/waive the global lint gate and run one stock-server
Create plus small serial Podcast interaction smoke; then implement read-only
companion resources and `get_podcast_writer_handoff` against the schema-v1
contracts. Do not add `submit_podcast_script` until parser validation and
idempotency are specified and tested.

## Information architecture

The persistent shell contains seven workspaces:

1. **Create** — focused single-voice synthesis. The safe path is visible;
   chunking, seed, normalization, and research modes are disclosed only under
   Advanced controls.
2. **Podcast** — an editorial handoff and a separate production workflow.
3. **Batch** — deterministic template expansion and explicit throughput work.
4. **Research** — evidence-labelled configuration composition, not a generic
   bag of toggles.
5. **Voices** — persistent cloned profiles and exact-transcript samples.
6. **History** — durable output inspection, retry, flagging, and download.
7. **MCP** — the active backend endpoint, port, client presets, and connection
   test for the existing Voicebox MCP tools.

Two controls are global because their relevance does not depend on the current
workspace:

- the bottom activity dock combines live task state with persisted generating
  history rows;
- the top-right all-time statistics modal reads backend history totals.

The backend connection chip is interactive. It opens the backend control modal
instead of permanently occupying the interface with operational controls.

## Podcast reasoning and logical flow

The old workflow incorrectly coupled an LLM writing prompt to local voice
profiles. That made the exported prompt environment-specific and forced users
to reconstruct names and settings after the script returned.

The new design treats editorial identity and production casting as separate
domains:

```text
Editorial brief
  topic + length + tone + speaker identities/roles
  -> portable LLM prompt (no local profile IDs)

Returned script
  CSV or [Speaker]: labelled text
  -> detect the cast from the script
  -> map each detected speaker to a local voice profile
  -> choose a default language per speaker
  -> let an optional row language override that default
  -> sentence-split oversized turns
  -> review batch/mode risk
  -> render through the shared backend
  -> resume from persisted batch rows
  -> export master WAV + turns + transcript + manifest
```

Production has four explicit steps:

1. **Import script.** The script owns speaker names, order, text, optional
   `pause_ms`, and optional row `language`.
2. **Map voices.** Every detected speaker gets a local profile and a default
   language. This mapping is deliberately not embedded into the portable
   script.
3. **Review.** Show turn/chunk/speaker counts and the selected batch/mode risk
   before spending GPU time.
4. **Render.** Show persisted progress, resume/recent jobs, cancellation, and
   export. Do not return the user to setup while a job is running.

### Podcast state invalidation and post-production

Changing the imported script or any speaker-to-profile mapping invalidates all
derived render state: prepared rows, batch ID, job ID, and generation IDs. The
stepper allows backward navigation but never a forward jump into stale review
or render data. This fixes the observed case where a user rendered with one
cast, went back, selected another cast, and then heard generation IDs belonging
to the old cast.

Podcast export is an explicit post-production pass and does not alter the
generated turn WAVs. It supports four transition presets:

- **Off** preserves the CSV timing;
- **Normal** uses one consistent overlap/fade;
- **Dynamic** interpolates overlap by outgoing line length;
- **Advanced** exposes the short/long thresholds, three fade durations, curve,
  and interruption cutoff.

Equal-power is the default curve; S-curve and linear are alternatives.
Positive `pause_ms` is reduced by the chosen overlap. Negative `pause_ms`
starts the incoming speaker early and applies a configurable cutoff fade to the
outgoing speaker so an interruption sounds intentional. The manifest records
the resolved transition applied after every turn. MP3 is capability-gated on a
local FFmpeg executable and is optional alongside the lossless WAV bundle.

Podcast history groups persisted generation rows by `batch_id` for display.
Job RTF is throughput-oriented: sum unique tensor-batch-group inference wall
times (plus scalar rows) and divide by the sum of generated turn durations.
Never sum the same tensor-group wall time once per row, and never present this
number as individual latency or real TTFA.

The browser persists editorial text, imported script, detected cast, mappings,
current step, batch ID, and generation IDs. Backend history is authoritative
for generation status. `batch_id` plus `batch_index` allows the browser to
reconstruct the exact job after reload; local storage never fabricates a
completed backend state.

Every newly queued Podcast also writes an atomic JSON job snapshot under the
data directory, keyed by `batch_id`. It owns the title, exact speaker/profile/
text/language/pause matrix, selected B-size/mode, mix settings, replacement
generation IDs, and export revision records. History opens this same job
workspace. When a job is active, Podcast selects it by default after navigation;
"Prepare another Podcast" keeps the existing job reachable while a new draft
is prepared and queued through the same serial GPU slot.

Older batches predate these snapshots. They are reconstructed from generation
history with an explicit warning: voice, text, language, mode, order, status,
and metrics are authoritative, while unavailable editorial speaker labels and
pauses fall back to the profile name and 350 ms. Never present inferred fields
as original settings.

Post-production exports are immutable revisions below one job directory. A
different Crossfade preset recomposes completed turn WAVs without TTS. Exact
"Repeat" uses generation versioning with the same settings; edited line text,
voice, language, speaker, or pause creates a queued replacement generation and
retains the prior generation ID in the job snapshot. Replacement takes do not
reuse `batch_index`, because the original tensor batch remains immutable.

The editorial prompt builder now uses a structured writer's-room brief with
format contract, continuity/world facts, character engines, scene/dramatic
arc, dialogue/TTS passes, adversarial review, and a strict CSV handoff. New
series request a reusable `PODCAST_FORMAT` JSON block before the episode CSV.
Saved series keep that block in browser storage and pass it back as
authoritative context, instructing later LLM sessions to skip format/world
reconstruction. Presets change the format brief without coupling it to local
voice profiles.

## Voice sample ownership

New cloned-voice uploads have always passed through backend reference
validation and are stored as canonical 24 kHz mono WAVs. The Voices workspace
now exposes that metadata rather than leaving the normalization implicit. A
profile can be renamed and described; each sample can be played, downloaded,
given a corrected transcript, replaced, or explicitly converted to mono.
Replacement and stereo-to-mono conversion keep a timestamped profile-local
backup of the prior WAV and invalidate combined-reference and prepared-prompt
caches so the next generation cannot reuse old conditioning.

Do not label Qwen CustomVoice as a "Voice Designer". Installed qwen-tts has a
separate `generate_voice_design` capability, but adding it to Voicebox is a new
engine/backend integration and must pass the repository's add-engine Phase-0
dependency, model-load, generation, packaging, and hardware checks before a UI
tab is exposed.

The API accepts up to 500 render rows. The reported 215-turn Podcast failed
because the former request model stopped at 200 even though execution was
already internally bounded. Rows are now accepted once and executed in groups
of the chosen tensor batch size.

## Batching, chunking, and evidence labels

Batching and chunking solve different problems and remain independently
selectable:

- batching groups complete compatible rows for aggregate throughput;
- chunking splits long text and changes splice/prosody risk;
- neither creates streaming or real time-to-first-audio;
- published speedups are never multiplied when options are combined.

B1/B2/B4 are exposed as the measured family. B4 is the largest qualified
configuration, not a proven model maximum. B6/B8 are deliberately available
for experiments but labelled unmeasured. Graph remains research-only with a
critical warning because severe semantic omissions reproduced despite clean
waveform and operational checks.

Research recipe cards cite the actual evidence boundary:

- safe upstream baseline: 156–166 ms/generated frame;
- B4 bounded same-voice screen: 2.77× aggregate throughput;
- two-chunk long diagnostic: 1.40×, with splice/prosody listening open;
- CodePredictor graph: 2.04–2.31× mechanism evidence, known severe omissions.

## State and resume model

There are three distinct state layers:

| Layer | Owns | Why |
|---|---|---|
| Browser local storage | drafts, editor text, current workflow step, selected mapping | fast UX continuity; safe to reconstruct |
| SQLite/history API | generation status, batch identity/order, audio paths, telemetry | durable source of truth across browser and Studio restarts |
| In-process task manager | currently active scalar tasks | live operational detail only; not sufficient for batch resume |

The global activity dock therefore merges `/tasks/active` with history rows in
`loading_model` or `generating`. Relying only on `/tasks/active` hides model
batch work because batch rows are persisted but are not represented as normal
scalar generation tasks.

## Backend supervision

Studio must remain usable when the API is absent. This cannot be implemented by
an endpoint on the absent API, so the Python launcher owns a second, minimal
control plane:

```text
Browser
  /api/*             -> Vite proxy -> Voicebox FastAPI :17493
  /studio-control/*  -> Vite proxy -> Python supervisor on an ephemeral port

Python supervisor
  GET  /status
  POST /start
  POST /restart
```

The supervisor is bound to `127.0.0.1`, uses an ephemeral port, and requires a
random token. Vite injects the token server-side; frontend JavaScript never
receives it. The UI automatically requests `/start` after a failed health poll,
with a cooldown to prevent a restart loop. The connection chip exposes manual
status, start, and restart actions.

Backend discovery/start runs in a daemon thread so Vite and the Studio shell
become available immediately. A cold ROCm Python process can take roughly 20
seconds to import and become healthy on this machine; the UI therefore renders
an explicit offline/starting state instead of making the user wait on a blank
launcher. The supervisor lock serializes discovery, automatic recovery, and
manual actions. Frontend polling suppresses automatic recovery while a manual
start/restart is active so the deliberate shutdown window cannot race a second
start request.

Launcher preference is:

1. explicit `VOICEBOX_BACKEND_COMMAND`;
2. installed ROCm backend binary;
3. repository `backend/venv-rocm714`;
4. repository `backend/venv`;
5. a compatible current-Python bridge into those environments;
6. current Python only when it can import FastAPI, Uvicorn, and Torch;
7. packaged CPU backend with an explicit warning.

Restart calls the existing loopback `/shutdown` endpoint first so model unload
and application shutdown remain graceful. It waits for the API to disappear,
clears any child-process handle owned by Studio, then runs the same preferred
ROCm discovery path. Restarting interrupts active generations; the modal says
so. Persisted generation and Podcast job records remain available afterward.

On Windows, a compatible-Python bridge must include `site-packages`, `win32`,
and `win32/lib` in `PYTHONPATH`, and `pywin32_system32` plus `torch/lib` in
`PATH`. Merely adding `site-packages` can pass a shallow FastAPI probe and then
fail importing `pywintypes` when the real backend loads FastMCP.

## Visual system

The UI uses the repository's React 18/Vite/Tailwind/Radix/Lucide/Framer Motion
stack. The visual language is dark obsidian, quiet borders, one lavender
primary accent, mint success, amber qualification risk, and red destructive or
known-bad states. Segoe UI Variable is preferred for native Windows rendering.

Layout rules:

- 1920×1080 is the primary composition target;
- wide screens use a persistent left rail and multi-column work areas;
- technical metadata stays in side panels, disclosures, or modals;
- at 900 px the rail collapses to icons;
- at 700 px navigation becomes a bottom bar and content becomes single-column;
- the activity dock remains reachable at every breakpoint.

Motion is limited to short page transitions, progress activity, and modal/toast
feedback. It indicates state change rather than decorating static controls.

## Important implementation files

- `app/studio.html` — Vite entry point.
- `app/src/studio/App.tsx` — shell, polling, global activity/stats, supervisor UI.
- `app/src/studio/pages.tsx` — seven workflows and Podcast state machine.
- `app/src/studio/podcast.ts` — portable prompt, CSV/label parser, turn splitting.
- `app/src/studio/api.ts` — backend and supervisor client contracts.
- `app/src/studio/studio.css` — design tokens, layouts, responsive behavior.
- `tools/studio/app.py` — legacy helpers, backend discovery, supervisor, Vite launcher.
- `backend/routes/generations.py` — batch submit/restore/recent/cancel.
- `backend/routes/studio.py` — validated Podcast composition/export.
- `backend/services/podcast_jobs.py` — atomic job snapshots, legacy inference,
  row replacement history, and export revisions.
- `backend/database/models.py` and `migrations.py` — persisted batch identity/order.

## Validation completed

- 36 focused Studio/backend tests pass after the supervisor work.
- Scoped Ruff, Python compilation, TypeScript checking, and the Vite multi-entry
  production build pass.
- Browser UX was checked at 1920×1080, 1280×800, 900×900, and 700×900.
- Prompt/production separation, speaker detection, reload persistence, stats,
  offline recovery, manual restart, and reconnect were exercised.
- The exact `python tools/studio/app.py` command was tested from a stopped
  backend and selected the ROCm 7.14 Python backend. Vite was available before
  the cold backend finished starting; the backend-control modal exposed its
  progress and completed state.
- The job-workspace addition passed 13 focused Studio API tests, scoped Ruff,
  TypeScript checking, and a Vite build to a temporary output directory. The
  in-app browser reopened the completed 282-turn job from History, showed B4/
  Graph plus aggregate RTF 1.898, survived Research -> Podcast navigation, and
  reported no console warnings/errors.
- The mixed-History addition passed 43 focused/adjacent backend tests, 10
  frontend contracts, TypeScript, scoped Ruff, Python compilation, and an
  alternate-output production build. Browser QA covered interaction and the
  700 px breakpoint without restarting an actively rendering backend.

No new performance claim follows from this UI work. A full retained-audio
generation was deliberately not started during backend lifecycle QA; existing
profiles and persisted history were visible after reconnect.

## Mistakes and lessons from this session

1. The first launcher check was invalid evidence for autostart because the
   backend was already running. Always begin an autostart test by verifying the
   API port is closed, then observe the selected launcher and healthy device.
2. A shallow dependency probe (`fastapi`, `uvicorn`) can select a Python that
   cannot run Voicebox. Torch must also import, and a detached Windows venv
   bridge needs pywin32 import and DLL paths.
3. The initial UI treated `/tasks/active` as complete live state. Batch jobs
   proved that persistence and live task registries have different coverage;
   global activity must merge both.
4. The original Podcast API limit (200) contradicted the valid 215-row product
   workflow. Validate limits against user-scale artifacts, not small demo data.
5. Podcast prompt generation must not contain local voice-profile configuration.
   Editorial identities are portable; production casting is environment-local.
6. A locally persisted setter recreated on every render and was used as an
   effect dependency, which could churn Podcast polling. Keep persistent-state
   setters stable with `useCallback`.
7. Export originally globbed the turns directory and could include stale files
   from an earlier export with the same job ID. Archive only the exact files
   produced by the current request.
8. Vite builds must run with `app` as the working directory. Running from the
   repository root with only `--config app/vite.config.ts` resolves the HTML
   root incorrectly. A temporary output directory avoids a Windows `EPERM`
   when `app/dist` is held by another process.
9. Browser screenshots are useful only after DOM/interaction checks. Verify
   step transitions, reload state, and actionable controls, then inspect visual
   balance at the required breakpoints.
10. A manual restart creates an intentional offline interval. Initial polling
    treated it as a crash and raced the restart with automatic recovery. Guard
    recovery with a manual-action ref (not only render state), serialize the
    supervisor, and show a truthful restarting status until a new healthy
    process is confirmed.
11. React functional updater callbacks can be replayed during development/HMR.
    A Podcast validation that threw inside `setDraft(current => ...)` crashed
    the entire Studio when replayed. Derive and validate outside the setter;
    keep the updater itself pure.
12. A failed fetch body is a one-shot stream. Read it as text once and parse
    that string as JSON; trying `response.json()` and then `response.text()`
    can hide the real restart-time error behind "body stream already read".

## Remaining risks and next work

The release boundary and MCP direction are now specified in
[`SEPARATION-RELEASE-MCP-PLAN.md`](SEPARATION-RELEASE-MCP-PLAN.md). The key
decision is to keep Voicebox as the model/API owner and make Studio plus an
optional loopback companion responsible for workflow state, compatibility
fallbacks, Podcast context, composition, and Studio MCP. Stock servers get a
baseline serial workflow; enhanced fork capabilities are negotiated rather
than assumed.

- Add per-row runaway limits before treating long Podcast batches as robust.
- Run varied-voice, long-form retained-audio batches and blind human
  splice/prosody/similarity listening.
- B6/B8 are UI-accessible experiments, not qualified defaults.
- The legacy Gradio code is still large and duplicates some helpers. Remove it
  only after the React flow has covered any still-needed blind A/B tooling.
- Plain `vite` development without `python tools/studio/app.py` has no
  supervisor by design; the backend-control modal explains the required launch
  command.
- Keep the supervisor loopback-only. Do not turn it into a remote process
  manager or expose restart without authentication.

Exact next Studio action: after the current large render is complete, restart
the supported Studio/backend during an idle window so the new advertised
routes are active. In the in-app browser, verify that the real 4,000+ record
database produces mixed Podcast/Batch/Clip groups across at least two pages and
month boundaries, then exercise one MP3 derivative and safe folder open. Do not
start a new model workload merely for that UI check.

The parallel architecture action remains the no-GPU companion/package boundary
and read-only `get_podcast_writer_handoff` MCP operation. It does not supersede
the performance roadmap's StaticCache investigation or the retained-audio
varied-voice quality gate.
