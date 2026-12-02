# Voicebox Studio + Voicebox ROCm handoff

## Current state — Session 36 (2026-12-02): the director's shorts to hear in Research; short and long (beta, heard once)

**Read this block first.** Findings L-2026-12-77 (and L-2026-12-76 before it); reference `tools/studio/CREATOR.md`
(*Moments and shorts*: the brief, the director lab with `listen` / `experiment`), `tools/studio/LAB.md` (take `note`,
criterion `pull`). Session 35 below explains the integration and the quick wins.

**Branch.** Working on `main` (owner's choice: no parallel production work). `main` was fast-forwarded to
`feature/moments-director` and pushed to `origin` at `5f1ab2b` (owner's request). The commits after it - `6c22df8`
(Listening Lab: take notes, `pull`, the lab renders), `9f37aeb` (Director v3) and this documentation - are local, not
pushed.

| Item | State | Label |
|---|---|---|
| Listening experiment `moments-director`: 33 shorts of the director (v1, v2, v3; four works; with and without a request), 21 minutes, 8 trials on the open questions, each take with what the director said about it | `backend/tests/results/expressive/moments-director-20261202/` (ignored), built by `moments_director_lab listen` + `experiment` | implemented · rendered (read-only from the mixes) · checked in the dev Studio · **heard once by the owner (inconclusive)** |
| Listening Lab: a take explains itself (*Why this take*), criterion "Want to keep listening" (`pull`), loudness as a measurement | `ListeningLab.tsx`, `research.ts`, `lab_store.py` | implemented · tested · used in the browser |
| Director v3: three kinds of material as equals (narration counts), `echo`, ideas by use (`use`), an asked length decides | `creator/moments.py`, `moment_service.py`, `CreatorMoments.tsx` | implemented · tested · run with the real assistant on four works and two requests (text) · not heard |
| Round brackets read aloud (ADR-0020, L-2026-12-78): what each bracket is (gloss · aside · quote · direction · omit) decides the reading form; rules find, the assistant decides, a check keeps the words; new passages are read after an interpretation, produced ones get an offer (*Script* → **( ) Brackets**: heard now · proposal · *Ask the assistant* · *Use*, needing a new take); text, subtitles and exports keep every bracket | `creator/brackets.py`, `Flows.read_brackets`, `Creator.brackets` / `use_brackets`, route `parts/<p>/brackets`, `CreatorBrackets.tsx`, stale reason `reading` | implemented · tested · used in the dev Studio on a copy (real assistant on three Dickens passages: all asides, all passed the check) · **not heard; needs a Studio restart** |
| A clip cut inside a line stops in the quietest point between two words (the owner heard the next word begin: measured 60 ms of it at -23 to -29 dB on their *Kinder- und Hausmärchen* short; now a clean decay to -88 dB); optional **fade out from the end word** (1.5 / 3 s, subtitles end with "…") | `moments.word_cut`, `quiet_finder`, `clip_plan`, `_voice_mask`; `end_fade`; editor control | implemented · tested · measured read-only on the owner's short · used in the dev Studio (copy) · **not heard; needs a Studio restart** |

**What the owner can do now.** Restart Studio (`start-studio.bat`). This is required: the running companion does not
know the new criterion and skips the experiment until it restarts. Then **Research → Listening Lab → "Director: Momente
und Shorts – drei Fassungen zum Hören"**:
- *Listen*: 8 trials, about 10 minutes. Beat against scene of the same Rotkäppchen exchange; the ballroom in two
  lengths; a short punchline against a long exchange; two trailers for the same wish; an 85 s suspense scene; the one
  montage; a 99 s listening sample; an 8 s clip.
- *All takes*: all 33 shorts with ♥ / ✦ / ⚠ and a note on each, every one with *Why this take*.

New *Find moments* runs in the owner's works use v3. Ideas there say what they are for ("For: …"); moments show their
"Echo".

**Facts and corrected assumptions** (details L-2026-12-77).
- v2 did not lose "long teasers" so much as **narration**. A narrated passage runs 15-25 s, and moments end at passage
  boundaries, so a brief that favours 8-15 s beats cannot propose a narrated portrait at all. v1 was not better at long
  teasers either (its ideas sat at 19-51 s). The Scrooge portrait came from the owner's request: no version found it
  unasked.
- Scouting finds both kinds once asked to. The ideas step decides which survives, and it swung with its wording (v2:
  only short; first v3: only scenes). The wording now gives each idea a use.
- An asked length must win. Without that rule v3 answered "introduce Scrooge, 30-60 s" with 237 s; with it, it chose
  v1's 58 s portrait.

**What the changes mean for existing works.** Nothing in a work changes. Moments and shorts already made stay as they
are. Ideas from new runs carry `use`; moments carry `echo`. An idea far longer than a length the author asked for is
set aside, and the run says so.

**Working context.**
- The owner's Studio (7860) and backend (17493) ran throughout. UI edits reached it through Vite; the companion keeps
  its old Python until a restart.
- The dev Studio (7865, scratch store) was started to check the experiment in the browser. No feedback was recorded
  there.
- The lab reads the scratch store only; nothing was written into a work.
- Sent to the assistant (the owner's ChatGPT session, about 18 calls): the passages of *Weihnachtslied* chapter 1,
  *Castle Victoria*, *Grand Slams* and *Alice* chapter 2, with the two requests. No audio.

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m backend.benchmarks.moments_director_lab run data\studio-creator-moments backend\tests\results\moments-director\20261202 weihnachtslied-eine-gespenstergeschichte:p001 castle-victoria-copy grand-slams alice-s-adventures-in-wonderland:p002 --versions v3=tools\studio\creator\moments.py
backend\venv\Scripts\python.exe -m backend.benchmarks.moments_director_lab run … --versions v3b=tools\studio\creator\moments.py --scouts v3
backend\venv\Scripts\python.exe -m backend.benchmarks.moments_director_lab run … weihnachtslied-eine-gespenstergeschichte:p001 --versions v3c=… --request "Stell Scrooge vor: …" --length 30-60
backend\venv\Scripts\python.exe -m backend.benchmarks.moments_director_lab listen data\studio-creator-moments backend\tests\results\expressive\moments-director-20261202 <21 results and stored ideas>
backend\venv\Scripts\python.exe -m backend.benchmarks.moments_director_lab experiment backend\tests\results\expressive\moments-director-20261202
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator_moments.py backend\tests\test_studio_lab_store.py -q --basetemp backend\tests\.tmp-run6 -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator_moments.py backend\benchmarks\moments_director_lab.py
cd app; npm run typecheck; npm run test:studio-contracts
```

Results:
- 25 passed (moments 14, lab store 11). Ruff clean on the touched code; `test_studio_lab_store.py` has older PT018 findings
  that were left as they are.
- Typecheck clean; 58 contract tests passed.
- The experiment validates (33 takes, 8 trials) and plays in the dev Studio.
- Every render passes its own QA: -14.2 to -15.3 LUFS, no problems.

Not run: the broad Studio suites (only moments and the lab changed since Session 35), listening, MCP.

**Risks.**
- v3 is built on text and measurement. Which balance of short and long is right is the owner's ear, and the experiment
  exists to answer it.
- The `v3` arm mixes the first v3 ideas step (labelled "v3") with the current one ("v3b"/"v3c").
- Strength is now relative: the "große Ohren" beat was rated 4 beside a 73 s arc rated 5, and v3b chose the scene
  around it.
- One run per version: wording swings the ideas step, and runs differ beyond the strongest material.
- Brackets (harvest `docs/harvest/2026-12-02-reading-interpretation.md`): the speech model already paused at brackets
  (0.5-0.7 s), so *Brackets · N read as written* also counts asides whose retake probably changes nothing audible -
  only glosses (the apposition) and directions are a sure gain. The director's own reading forms (`say`, 25 in the
  owner's works) skip the quote/capital cleanup (6 carry »«, 1 capitals) and are checked loosely; reading decisions
  are stored per passage ("Ess Bahn" fixed in one passage only).

**Heard (details L-2026-12-77, *Heard*).** The owner did all 8 trials: inconclusive overall, no length bias either way
(long pieces usable 5 / pull 4, an 8 s clip usable 5 / pull 3); the strongest pull is character and mystery (the
director's montage pull 5; the Blutsauger portrait, found only on request). Corrected: the Marley montage the owner
liked was hand-built in Session 34, not a v1 proposal; *Grand Slams* p001 and p003 are the same text (p001 the older
production), which confounded `gs-ohren` and `gs-trailer`; nothing is voiced again for a short. Then, in the Creator
itself, the owner found the director working "very well". **Decision: no change to the director for now.**
Word-level start/end of a clip exists in the short editor (*Start or end inside a line*) but the owner looked for it at
the waveform at the top and did not know it existed.

**Exact next action:** the owner restarts Studio (`start-studio.bat`: the companion must load the new cut; the editor's
new *stop at the word / fade out* control is visible at once through Vite but does nothing until the restart), opens
*Kinder- und Hausmärchen* sh002 (its render is out of date because the cut changed; it renders again) and listens to
the end on "»Ich hätte". Then *Kinder- und Hausmärchen* "Die drei Federn" → *Script* → **( ) Brackets** → *Ask the
assistant* → *Use* on the Itsche → *Render 1 change*: does "eine große, dicke Itsche, eine Kröte, sitzen" sound
natural? (The three Dickens asides can stay as recorded: the model already paused there.) Nothing waits on the agent
for the director: the owner validates it on their own works.

Open decisions for the owner: (1) whether *Brackets* should count only what would sound different (glosses,
directions, omitted notes) instead of every bracket; (2) the 7 High German glosses in the Low German tales - read as
"Aaft, also Obst" (now) or left out. Open ideas, only on the owner's verdict: more moments and ideas to pick from; a
bed under a montage of different places; reading only the newest production when a text is present twice; making the
word-level trim easier to find; reading decisions per work ("S-Bahn → Ess Bahn" everywhere) and one reading-prep list
per chapter (harvest 2026-12-02 reading interpretation, section 5).

## Earlier — Session 35 (2026-12-02): Moments and shorts in the owner's Studio; four quick wins; a teaser editor that leads with the strongest moment (beta, not listened)

**Read this block first.** Findings L-2026-12-76; reference `tools/studio/CREATOR.md` (*Moments and shorts*: the
director's brief, the director lab, render QA; *Moving a production between stores*: `transfer moments`); export
schema `docs/creator/export-format.md` (WAV link, `measured.json`, MP3 trim, a short's `qa`). Session 34 below is still
the reference for the feature itself.

**Branches (nothing pushed).** Local `main` was fast-forwarded to `feature/creator-moments` (harvest and docs included)
and then took `51b6114`: at the owner's request `main` is now the fork's integration line (AGENTS.md/CLAUDE.md §4).
`feature/moments-director` = `main` + `8912a46` (transfer, section break) + `91f30e4` (quick wins) + `20a01d0` (director,
render QA) + this documentation. It is ready to be fast-forwarded into `main`; that is the owner's call.

| Item | State | Label |
|---|---|---|
| The director's moments, ideas and shorts of the scratch copies in the owner's works: *Weihnachtslied* (m005-m010, the author's m001 brought along as a proposal because an idea uses it, ideas i001-i004, shorts sh002-sh005), *Castle Victoria (copy)* (m001-m003, i001-i002, sh001-sh002), *Grand Slams* (m001-m010, i003, sh001) | `transfer.copy_moments`, CLI `transfer moments` | implemented · tested · run on the owner's store, anchors and sources verified |
| Quoted words keep their measured times (quote marks around a word, typographic apostrophe) | `words._norm` | implemented · tested |
| WAV export = hard link of `master.wav` | `exports`, `st.link_or_copy` | implemented · tested |
| MP3 export encoded lower only when the master's true peak is above -1 dBTP; survey of the owner's 12 chapter MP3s | `exports.mp3_trim_db`, `mix.true_peak_db`, `mix.loudness_lufs` | implemented · tested · measured (one export above: *Castle Victoria* c003, -0.6 dBTP; left as it is) |
| Every short render measures itself (leaks, silences, LUFS, dBTP, clipping), lowered above -1.1 dBTP, shown in the editor | `moments.check`, `CreatorMoments.tsx` | implemented · tested |
| The teaser editor's second brief: beats, scenes and arcs; strength, opening, payoff; no length anchor; ideas lead with strength; nested beats kept, one moment per text; fact beats | `moments.py`, `moment_service.py` | implemented · tested · **run with the real assistant on four works, text only** · not heard |
| The director lab: two versions of the brief on the same copies, side by side | `backend/benchmarks/moments_director_lab.py` | implemented · used |

**What the owner can do now.** Restart Studio (`start-studio.bat`; the companion's Python changed). The three works
then show the director's moments, ideas and shorts on their *Moments* tab. Their renders show as outdated (the
montage's generation changed with render QA) and render again when opened, in about a second; the MP3s exported from
the earlier renders stay beside them. To hear the new teaser editor: *Grand Slams* → *Moments* → whole book → **Find
moments** with no wish and no length (four assistant calls). Expected from the lab: a standalone short of about 11 s,
"Sie haben aber große Ohren". The lab's v2 results were not written into any store.

**Facts and corrected assumptions.**
- The "conventional introduction" on *Grand Slams* had two causes. One was ours: the request on the copies was a
  trailer over three texts, 30-60 s. The other was the brief, which aimed every answer at 30-60 s ("30-60 seconds is
  usual", a style default of 30-60 s for every new short). Without that anchor the same model proposes beats of
  9-16 s first. With the same trailer request it still makes a trailer, and ends it on the beat.
- Deduplication measured overlap on the shorter range and so dropped a beat nested in a scene. Versions of one text
  proposed the same passage twice. Both are fixed (L-2026-12-76).
- The owner's chapter MP3s are below -1 dBTP except one older export. Current masters measure -1.0 to -1.2 dBTP.
- A section break ("* * *") inside a moment made it look unproduced.

**What the changes mean for existing works.** No chapter, take, mix, version or export was changed. The three works
gained `moments.json` and `shorts/` (they had neither; staged, verified, renamed into place, audio hard-linked, so
no backup was needed and none was run). A work's style that still carries the old 30-60 s default is read as "the
material decides"; a length the author chose stays. New MP3 exports of a mix above -1 dBTP come out up to a dB
quieter (`true_peak_trim_db` in the file record); new WAV exports take no space.

**Working context.**
- The owner's Studio (7860) and backend (17493) ran throughout. UI edits reached their Studio through Vite; their
  companion keeps the old Python until a restart.
- Scratch store `data/studio-creator-moments` and the dev Studio on 7865 (`.claude/launch.json` "studio-moments") are
  unchanged apart from the lab's reads. **Keep it until the owner has listened**; delete it afterwards.
- Sent to the assistant (the owner's ChatGPT session; about 32 calls): the passages of *Grand Slams*, *Alice* chapter
  2, *Castle Victoria* and *Weihnachtslied* chapter 1, with names, directions and verdict words. No audio.

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator_moments.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_creator_sound.py backend\tests\test_studio_creator_books.py backend\tests\test_studio_api.py backend\tests\test_alignment.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run5 -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator_moments.py backend\benchmarks\moments_director_lab.py
cd app; npm run typecheck; npm run test:studio-contracts
backend\venv\Scripts\python.exe -m backend.benchmarks.moments_director_lab run data\studio-creator-moments backend\tests\results\moments-director\20261202 grand-slams castle-victoria-copy weihnachtslied-eine-gespenstergeschichte:p001 alice-s-adventures-in-wonderland:p002 --versions v1,v2
backend\venv\Scripts\python.exe -m tools.studio.creator.transfer moments data\studio-creator-moments data\studio-creator <work>   # three works, after --dry-run
```

Results: moments 13 passed; the other Studio suites 150 passed (test_studio_creator, _sound, _books, test_studio_api, test_alignment, test_studio_lab_store, test_studio_audiogram); Ruff clean; typecheck clean; 58 contract tests passed. Not run: the broad
backend suite (no server code changed), listening, MCP.

**Risks.**
- Nothing was heard. The new brief is judged on text alone. It finds shorter, sharper moments, but whether an 11 s beat
  works for a stranger is the owner's ear. It may also over-correct: no montage was proposed without a request, and
  strength is self-reported (4-5 for nearly everything).
- The transferred renders will render again on opening. If a source of a chapter was mixed again in the meantime, the
  clip says so (*Use the new recordings* / *Keep these*).

**Exact next action:** the owner restarts Studio and listens to the director's shorts in their own works
(*Weihnachtslied* sh002-sh005, *Castle Victoria* sh001-sh002, *Grand Slams* sh001). Then, on *Grand Slams*, they run
**Find moments** with no wish and no length and listen to the beat it proposes. Verdicts worth recording: does an
11-second beat work as a short? is the old 53-second trailer better or worse than the beat?

## Earlier — Session 34 (2026-12-02): Creator moments and shorts — teasers from finished productions (beta, not listened)

**Read this block first.** Decision: `docs/adr/0019-creator-moments-and-shorts.md`; findings L-2026-12-75; what the brief
asked and where it landed, decisions challenged, opportunities: `docs/harvest/2026-12-02-creator-moments.md`; firsthand
knowledge, pitfalls, the upcoming directions challenged (exports, agents, video, CTAs) and ranked opportunities:
`docs/harvest/2026-12-02-creator-moments-knowledge-and-opportunities.md`; reference
`tools/studio/CREATOR.md` (section *Moments and shorts*, new routes); export schema `docs/creator/export-format.md`
(*Shorts*); video `docs/creator/video.md` (*Shorts*). Branch `feature/creator-moments` (from `feature/creator-books` at
`d71112e`; nothing pushed).

| Item | State | Label |
|---|---|---|
| Moments: passages of a chapter (`moments.json`), heard alone from the newest mix that has them, evidence (heard · in the mix · text only, strong deliveries, events, doubts) | `creator/moments.py`, `moment_service.py` | implemented · tested · used on four real copies |
| Marking while listening: **M** in the script (the line playing, the one before when it has just begun; M again grows the moment), context menu, *Moment* button, marks in the text | `CreatorPage.tsx` | implemented · used in the browser on *Weihnachtslied* |
| The director as teaser editor: one call per chapter as heard (seconds, directions, verdicts, strong deliveries, what happens later), one call for ideas (stretches of moments allowed); requests and lengths; answers checked; production facts without the assistant | `moments.SCOUT_INSTRUCTIONS`, `IDEAS_INSTRUCTIONS`, `fact_candidates`, `MomentOps.find_moments` | implemented · tested · **run six times with the real assistant** (19 calls) on *Weihnachtslied*, *Castle Victoria*, *Grand Slams* |
| Shorts: clips, left-out lines, start/end inside a line by word, transitions (cut · pause · crossfade · dip · through the music; `ms` = silence between voices), the scenes' music and sound, levels, a bed of the work's music, headline, end card, post text, target length, format, own undo, duplicate, delete | `moments.render`, `MomentOps` | implemented · tested · used in the browser; **8 shorts made on the copies** (3 by hand, 5 from the director's ideas) |
| A short never changes by itself: sources are stretches of the chapter mix kept layer by layer; each clip says what changed in its chapter; *Use the new recordings* / *Keep these* | `moments.excerpt`, `source_state` | implemented · tested (fake retake) · checked on *Alice* with a staged newer mix |
| Exports and video: renders are cuts in the chapter schema (MP3, WAV, SRT/VTT, transcript, JSON); the video has the headline, the clip's chapter label and speakers, an end card; titles fit, shelves wrap | `exports.video_spec`, `audiogram.py` | implemented · tested · a 9:16 video rendered and inspected; stills in 9:16, 1:1, 16:9 |
| *Moments* tab: this chapter or the whole book, ask the director, ideas, moments, shorts, style for new shorts, dismissed moments; the short editor in place | `CreatorMoments.tsx` | implemented · used in the browser (dev Studio on the copies) |
| Audio of the shorts, measured | `scratchpad analyse_shorts.py` | 8 shorts: no voice outside the kept lines (digital silence), silences between clips exactly as set, -14.5 to -14.9 LUFS; renders 0.6-0.8 s for 80 s |

**What the owner can do now:** restart Studio (`start-studio.bat`: companion, UI and video template changed; until then
the *Moments* tab says it is not available). Then, in any produced work: *Script* → play the mix, press **M** where
something is worth hearing again (M again on the next lines takes them in) → *Moments* tab → play it, *Make a short*.
Or *Moments* → (optional) a wish such as "die drei witzigsten Momente" and a length → **Find moments** → *Build this
short* on an idea → listen, shape, *MP3* / *Video*. To hear what the director made on the copies without doing
anything: the MP3s in `data/studio-creator-moments/works/<work>/shorts/<short>/cuts/c001/exports/` (*Weihnachtslied*:
`sh002` *Ein guter Geschäftsmann* (montage), `sh003` *Was die Treppe heraufkommt*, `sh004` *Welcher Nagel ist am
totesten?*, `sh005` *Scrooge, kälter als der Winter*; *Castle Victoria*: `sh001`, `sh002`; *Grand Slams*: `sh001` *Einer
hört mit* (a trailer over three texts)), and the 9:16 video of the hand-made montage
`weihnachtslied-…/shorts/sh001/cuts/c005/exports/…_short.mp4`. The first listening questions: does a short work for a
stranger? are the cut points natural (where a clip starts and ends, how lines left out close up)? is a transition
audible as intended (pause, cut, dip)? is the level right next to other social audio (-14.5 LUFS)?

**Facts and corrected assumptions.**
- A moment anchored to a cut and a time would have broken at the next mix: draft mixes are replaced (ADR-0014). Segment
  ids are the stable anchor; a short, by contrast, needs the exact sound it was made with - hence sources.
- The director is good at this task from the first call (L-2026-12-75): selective, spoiler-aware, honest about a
  preview that is "too short to stand alone". What it needed was the ability to cut inside a moment (trailers) and
  to be told that a multi-chapter montage comes in a later step.
- The director says how the *next* clip comes in; a short stores how *a clip* comes in - shifted when ideas are read.
- A model wrote `2.3` for "line 3 of moment 2" where an integer was asked: line references are parsed as written now.
- `history` in any answer is read by the page as the work's undo state: a short's own undo is called `steps`.

**What the changes mean for existing works.** Nothing changes by itself: `moments.json` and `shorts/` appear only when
used; no chapter, take, mix or version is touched; the history is unchanged. Chapter videos: drawn exactly as before
except where they were broken (a title running into the small print now ends with "…"; a speaker shelf that fit
neither one row nor two balanced rows now wraps into three instead of leaving the frame).

**Working context.**
- **The owner's Studio (7860) and backend (17493) ran during the whole session.** UI edits in this checkout reached
  their open Studio through Vite as they were made; their companion keeps its old Python (the *Moments* tab answers
  "not available" there until a restart). Their store `data/studio-creator` was only read (copied).
- Dev Studio on port 7865 with the scratch store `data/studio-creator-moments` (`.claude/launch.json` → scratchpad
  launcher; it reused the owner's backend, rendered nothing): *Weihnachtslied*, *Grand Slams*, *Castle Victoria
  (copy)*, *Alice*, *Harry Potter (reinterpreted)*; documents and history copied, takes, word times and music
  hard-linked, only the newest mix of each part linked (no extra space for audio; shorts, sources and renders about
  340 MB). **Keep it until the owner has listened**; delete it afterwards.
- Sent to the assistant (the owner's ChatGPT session): the passages of *Weihnachtslied* chapter 1 and the chapter-2
  preview, *Castle Victoria*, the three *Grand Slams* texts, with names, directions and verdict words. No audio. No
  backup was run (no migration; new files only).

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_creator_sound.py backend\tests\test_studio_creator_books.py backend\tests\test_studio_creator_moments.py backend\tests\test_studio_api.py backend\tests\test_alignment.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run3 -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator_moments.py
cd app; npm run typecheck; npm run test:studio-contracts
```

Results: 159 passed (test_studio_creator 71, _sound 11, _books 18, _moments 9, the API, alignment, lab store and
audiogram suites 50); after the last small changes (limiter ceiling, a short's title from its passage) the moments and
audiogram suites again: 23 passed; Ruff clean; typecheck clean; 58 contract tests passed. Not run: the broad backend suite (no
server code changed), listening, MCP, a short of a collection's tale, a short with a clip from a chapter interpreted
again after the short was made (unit-tested only).

**Risks.**
- Nothing was heard. Cut points inside a line use the aligner's word times where a take is aligned and estimates
  otherwise (shown dotted, and the short says "a cut point is estimated"); a word can be clipped.
- The director's judgement of "works for a stranger" is a proposal; it was convincing on four works and never wrong
  about passages, but its lengths were wrong once (fixed by ideas that may cut inside moments).
- Sources keep about 30 MB per minute of clip (with layers); renders nobody exported are replaced, exported ones stay.
- Shorts are outside the work's history: *Delete this work* removes them with the work; *Duplicate* does not copy them.
- The owner's running Studio serves the new UI against old Python until restarted.

**Found in the knowledge harvest, not fixed (quick wins, each small):** `words._norm` keeps apostrophes, so the first
and last word of every single-quoted line (English texts) never match the aligner and are estimated - captions and
clip cut points; the WAV export copies `master.wav` instead of hard-linking it; render QA (leaks, silences, LUFS,
dBTP) exists only as a scratch script; chapter MP3s may exceed -1 dBTP (sample-peak limiter; unmeasured); 49 masters
beside their layers (8.0 GB of the owner's 30 GB store) are re-derivable.

**Exact next action:** the owner restarts Studio and listens to the director's shorts on the copies (paths above,
about 7 minutes in all), then tries **M** while listening to *Weihnachtslied* chapter 1 in their own store and makes
one short by hand. Verdicts worth recording: which shorts work for a stranger, and whether any cut or transition
sounds wrong.

## Earlier — Session 33 (2026-12-01): Creator books — EPUB import, reading a book once, one chapter at a time, corrections (beta, not listened)

Decision: `docs/adr/0018-creator-books.md`; findings L-2026-12-71 (books, reading,
name matching) and L-2026-12-72 (why accents are lost); what the brief asked and where it landed, hypotheses
checked, defects seen, opportunities: `docs/harvest/2026-12-01-creator-books.md`; product lessons of the real book, decisions challenged, opportunities (staging auditions, a production line with a listening plan, narrator-first casting, cast economics): `docs/harvest/2026-12-01-creator-books-knowledge-and-opportunities.md`; reference `tools/studio/CREATOR.md`
(section *Books*, new routes). Branch `feature/creator-books` (from `feature/creator-natural-timing` at `208255d`;
nothing pushed).

| Item | State | Label |
|---|---|---|
| Book import (EPUB 2/3, HTML, Markdown/text) → roles, inclusion, groups, novel/collection, drop caps restored, footnotes apart | `creator/books.py`, `PUT /creator/books` | implemented · tested · run on Dickens (5 chapters, 2 s) and Grimm (194 tales, 4 s; 12 of 13 initials right, the 13th flagged and corrected in the UI) |
| *Book* tab: next step, chapters with stages, people with arcs, standing rules, structure, initials, source and rights; *I have a book* | `CreatorBook.tsx`, `creator.ts` | implemented · used in the browser |
| Reading a novel once (digests + synthesis + reconciliation), arcs in every later prompt | `bookwork.py`, `POST …/book/read` | implemented · tested · run twice with the real assistant (45 → 61 people after reconciliation; Marley, Tiny Tim, Fezziwig present) |
| Prepare a chapter (interpret, cast only its speakers, optional sound, preview); cast approval; chapter approval | `book_service.prepare`, `Flows.preview`, `Flows.cast_scope` | implemented · tested · Dickens chapter 1 prepared in ~10 min (363 passages, 6 designed + 1 library voice, preview 1:30) |
| Collections: a cast per tale, one narrator, ensemble voices | `store.visible_cast`, `character.story` | implemented · tested · two Grimm tales interpreted with separate casts |
| Corrections by note: new characters, roles (thought), heard/not heard, accents, voices, standing rules | `director.normalise_revision`, `document.apply_plan` | implemented · tested · run (new collector + Marley's accent + a rule, applied in the UI) |
| Forms of address keep people apart (Mrs. ≠ Mr.); strict matching for people named as new | `director.match_character` | implemented · tested — **likely cause of the owner's Mrs. Dursley report** |
| What is heard: `silence` reasons, *Not heard* filter, *speak*/*undo* exceptions | `store.silence`, `CreatorPage.tsx` | implemented · used in the browser |
| Accent reminder on directed takes only | `document.accent_of` | implemented · tested · **effect not measured** (L-2026-12-72) |
| Sound iterations revise / add / scenes / anew decided in code | `sound.merge` | implemented · tested · **not run on a real sound design** |
| Staging apart from understanding: the reading proposes 2–3 stagings (experience, narrator persona, telling, sound, gains/risks); recommended one used until the author chooses or writes an intention; in every prompt, telling and narrator casting | `bookwork.normalise_visions`, `work.vision`, *Book* tab → *Staging* | implemented · tested · run (three distinct stagings for *Weihnachtslied*; not listened) |
| Waiting asks once per batch (a 264-take round had exhausted the local ports: Windows Tcpip 4227); 3 min grace for a slow server | `voicebox.wait` | implemented · tested · cause found in the system log |
| A reading never gives a cast character an accent; a standard in any words is no accent | `bookwork.apply_reading`, `director.real_accent` | implemented · tested (a second reading had marked 93 takes stale; caught, cleared, nothing re-rendered) |
| Dickens chapter 1 produced; chapter 2 prepared | scratch store, through the *Book* tab | chapter 1: **43:35 from 363 takes**, 45 marked for the ears, the preview mix replaced by the chapter mix, stage *produced*, **not approved** (left to the owner); about 60 minutes of rendering in two runs (the first broke at 201/315 on port exhaustion, fixed, resumed without re-rendering anything). Chapter 2: 319 passages, voices only for its newcomers, preview 1:37, stage *preview ready* |
| **Dickens preserved in the owner's store** | `creator/transfer.py` (`python -m tools.studio.creator.transfer <src> <dst> <work>`) | done and verified: full workspace backup `C:\Users\chary\VoiceboxBackups\voicebox-backup_2026-12-01_172337_feature-creator-books_7eb02df59.zip` (22 GB, **VERIFIED**, on C: because G: had ~31 GB free), then a SHA-256-verified copy into `data/studio-creator` (5 parts, 378 takes, 3 mixes, 6 versions, 14 sounds, 2 music; opened with `check()`: no problems; the owner's library 67 → 81 assets, existing entries unchanged). The scratch copy stays as archive and test copy. *Kinder- und Hausmärchen* copied the same way on request (2026-12-02: 194 tales, two interpreted, nothing cast or rendered; check without problems). Voices are profiles of the shared server (in the backup) |
| Review: the text follows the mix until you take over | `CreatorPage.tsx` *Script* | implemented · **checked in the browser** on the scratch copy: a click selects without moving the audio; double-click, context menu, inspector button or **P** play the mix from a passage; scrolling, wheel, keys or selecting while it plays let go; the chip in the player shows who speaks and *Back to playback* returns (far jumps are instant: Chromium dropped a long smooth scroll); preview passages marked, *To the preview* jumps there |
| Sound tab "always voices only" | `CreatorSound.tsx` `MixPlayer` | **cause found, fixed, checked**: (a) the newest mix (c003) was made *before* the music was imported, so it had no music - the hint was a grey line; (b) the sound design sits ~24 dB (music ~27 dB) under the voices on average and ducks under speech, so *Full mix* and *Voices only* are hard to tell apart; (c) the comparison buttons were right all along. Now the player says what the mix contains, an out-of-date mix names what it lacks (*no music yet - added after it was made*), *Sound alone* / *Music alone* play each layer, and a stance change remixes chapters up to 90 min (a 43-min chapter mixes in ~17 s). Scratch copy remixed (c004): master = voice + sound + music exactly (residue = music layer, −47.7 dBFS); all five buttons load their own file. **The owner's copy still plays c003 without music: *Update the mix* there (17 s, no voice re-rendered).** Whether the places are loud enough is an ear decision (*Levels*) |
| Hear each staging's narrator | `book_service.audition_stagings`, `POST …/book/auditions`, *Book* → *Staging* | implemented · tested · **run** on the scratch copy (3 stagings, ~1 min each incl. model load; same passage; candidates of the narrator, nothing changes until *Keep*); two of the first three briefs said "unspecified/gender-neutral" - the request now demands a concrete voice (A again: "a man of about fifty"). Not listened |

**What the owner can do now:** restart Studio (`start-studio.bat`; companion and UI changed). Then either import a
book (*Creator* → *I have a book*) or open the scratch copies (below). On *Weihnachtslied*: *Book* tab → hear the
preview of chapter 1 and the cast (*Hear the cast*), listen to chapter 1 in the script, *Approve* it, *Prepare* chapter
2. The first listening questions: do the seven voices fit (Scrooge, Marley, Fred, Bob, the collectors, the narrator)?
does Marley keep his "light Scottish accent" in directed lines (L-2026-12-72)? is the preview a good choice?

**Later versions of a work (alternative stagings, adaptations, translations; the owner will explore this in a
separate session - nothing was built for it).** What this session leaves for it: understanding (`book.reading`,
chapter digests, characters' identity and arcs, part summaries), staging (`work.vision`, tellings, narrator persona,
sound stance) and production decisions (segment directions and entries, voices, takes, mixes) are now separable.
Risks: a segment holds understanding (`speaker`, `role`) and staging (`direction`, `entry`, `tempo`) in one record, a
character holds identity next to `voice`/`delivery`, and segments are anchored to character spans of one text - a
translation keeps people, arcs and the staging but none of the passages. Valuable hooks: `duplicate_work` (an
independent copy with hard-linked takes) and the history's *aspects* (`voice:`, `character:`, `segment:`, `script:`,
`music:`, `sound:`) already allow taking over selected decisions from another state.

**Facts and corrected assumptions.**
- The Creator already was a book tool below the chapter: cast per work, *Add a chapter*, known characters kept.
  What was missing was the level above (a file with structure, the book as a whole, an order of work, corrections at
  scale). No new "book settings" object was needed: the work is the book; the *Book* tab is its view.
- "Accents get lost because the steering omits them" is partly right: directed takes come from the speaker vector,
  which carries no accent; faithful takes keep it (L-2026-12-72).
- "Mr. and Mrs. Dursley were not distinguished" was (at least partly) a code defect: forms of address were stripped.
- One long assistant answer about a whole book is not reliable for people; the per-chapter digests are.

**What the changes mean for existing works.** Nothing changes by itself: new fields are additive (`book`, `rules`,
`settings.cast_review|thoughts|accent_hold`, `character.accent|story|chapters|arc`, `segment.speak|thought_voice`,
`direction.accent`, `part.entry|group|reading|preview|approved`); existing mixes stay current (`store.silence` keeps
the old rule for stage roles). Re-interpreting an existing part may now produce `thought` passages (rendered with an
inner-voice direction) and join a quoted word into its narration; names and summaries come in the work's language.
Setting an accent on a character re-records that character's directed takes at the next *Produce*.

**Working context.**
- Owner's Studio was **not** running during this session (checked at the start). A dev Studio on port 7864 with the
  scratch store `data/studio-creator-books` started its own ROCm backend (17493) on the owner's data directory:
  **the designed voices of this session are saved profiles in the owner's voice library** ("… · Weihnachtslied. Eine
  Gespenstergeschichte"). The scratch store holds *Weihnachtslied* (read, chapter 1 prepared/produced) and
  *Kinder- und Hausmärchen* (two tales interpreted, nothing cast). **Keep it**: it is the archive and test copy of
  the Dickens production (the owner's working copy is in `data/studio-creator`, see the table); the scratch copy
  additionally has mix c004 (with music) and the staging auditions.
- Sent to the assistant: the text of the five Dickens chapters (digests), chapter 1 (interpretation, notes), two
  Grimm tales. Nothing was sent anywhere else. No backup was run (no migration).
- `.claude/launch.json` (local, excluded) points at this session's launcher `studio-books`.

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_creator_sound.py backend\tests\test_studio_creator_books.py backend\tests\test_studio_api.py backend\tests\test_alignment.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator_books.py
cd app; npm run typecheck; npm run test:studio-contracts
```

Results: 144 tests passed (test_studio_creator 71, test_studio_creator_sound 11, test_studio_creator_books 17, test_studio_api + test_alignment + test_studio_lab_store + test_studio_audiogram 45; the books file again after the last change: 18 with a premise check); Ruff clean; typecheck clean; 57 contract tests passed. Not run: the broad backend suite (no
server code changed), listening, a real sound design iteration, a voice request by note with the real assistant,
`apply_rules` with the real assistant, chapter 2, MCP.

**Risks.**
- Nothing was heard: voices, preview choice, accents, thoughts.
- The reading's people list varies between runs (minor people named descriptively, occasionally split).
- The history captures every part per step: book edits in a 194-tale collection take about a second.
- The owner's running Studio would serve the new UI against old Python until restarted.

**Chapter 2 as the author meets it (reviewed, nothing produced or prepared anew).** *Book* shows it as *preview
ready · 6 voices to hear · 304 to record*; the preview (1:37, Belle's scene) is marked in the script and *To the
preview* finds it. The way on: hear the six newcomers in *Cast* (*Keep these voices*), *Approve* chapter 1, then
*Produce* chapter 2 (~60 min of rendering) and its sound/music as for chapter 1. Seen on the way: the summaries of
chapters 1 and 2 are in English (read before the naming rule; chapters 3-5 are German) - *Read again* would fix them
but costs a reading; left as is.

**Exact next action:** the owner restarts Studio (`start-studio.bat`: companion and UI changed) and opens
*Weihnachtslied* in their own store: *Sound* tab of chapter 1 → *Update the mix* (the music came after the last mix;
17 s), then *Script* → listen while editing (double-click or **P** plays from a passage). In *Book* → *Staging*,
compare the narrators of the scratch copy's auditions or press *Hear each staging's narrator* (~3 min). Then
*Approve* chapter 1, hear the chapter 2 preview and *Keep these voices*.
## Earlier — Session 32 (2026-11-30): natural timing — one montage for narration, conversation and quarrel (default for new works, not listened)

Decision: `docs/adr/0017-creator-natural-timing.md`; evidence: L-2026-11-70; what the
session taught and what is open: `docs/harvest/2026-11-30-natural-timing.md`; what was noticed on the way, my own
decisions challenged, defects found in passing and what the work opens:
`docs/harvest/2026-11-30-natural-timing-knowledge-and-opportunities.md`; reference: `tools/studio/CREATOR.md`
(section *Natural timing*). Branch `feature/creator-natural-timing` (from `feature/creator-sound-direction` at
`26b4342`; nothing pushed).

| Item | State | Label |
|---|---|---|
| Diagnosis: `played` left 174 ms of silence at a turn (classic 365), latches overlapped (−38 ms), 52 of 136 turns started while the line before was still heard; the aligned word edge lies about 90 ms inside the audible voice; `latch` on 44 % of the turns, one tempo for 442 passages | `backend/benchmarks/dialogue_natural_lab.py` on nine real parts (copies), silence measured in the takes | measured |
| Natural timing: acoustic anchors, one table in heard ms, a turn that reads its context, a latch relative to its exchange, beats / recovering / run-on as before, `pause_why` per cue | `mix.assemble(timing="natural")`, `mix.natural_pause`, `mix.speech_span` | implemented · tested · measured on nine parts (0 unasked collisions; turns near the classic medians; the quarrel within about ±50 ms of the played mix the owner chose) · **not listened** |
| Tempo of an exchange can change inside a scene | director `"p"`, `segment.tempo`, note `tempo`, inspector *Tempo from here*, script chip | implemented · tested · UI used on a copy · **not run with the real assistant** |
| Director contract: the mix times ordinary turns; a latch is an exception outside quarrels | `director._LINE_RULES`, `_UNDERSTAND_RULES`, `REVISE_INSTRUCTIONS` | implemented · tested against fakes · **not run with the real assistant** (its usage limit was reached, twice) |
| New works are natural; a work without the setting stays classic until switched; `played` is read as natural | `store.NEW_WORK_DIALOGUE`, `doc.dialogue_timing`, *Cast & world* → *Timing* | implemented · tested · product path run on a copy (mix with music, exports, undo) |
| Classic montage | unchanged, bit-identical to the code before on all nine parts (26.7 M samples for the longest) | verified on real audio and by test |
| A line marked `together` after a narrator's tag starts with the line the tag belongs to (classic and played laid it over the tag: 1.3 s of the narrator over himself in *Castle Victoria*) | `mix._another_voice` | implemented · tested · seen in the real mix |
| Listening experiment `dialogue-natural` (7 blind A/B trials, 1 rating; the same takes in every version) | `backend/tests/results/expressive/natural-20261130/` | built · loads in the Lab · **not listened** |

**What the owner can do now (about 15 minutes, and it decides the default):** restart Studio first
(`start-studio.bat`; see *Working context*). Research → Listening Lab → *Natürliches Timing: ein Mix für Erzählung,
Gespräch und Streit* (`dialogue-natural`). The first two trials matter most: the same conversation from *Castle
Victoria* against classic and against played. To use it on a real production: *Castle Victoria (copy)* shows
*Update the mix* (it was `played`; the new mix is natural, with its music, in seconds); any other earlier work:
*Cast & world* → *Timing* → *Natural* → *Update the mix*; *Classic* or ↶ brings the earlier timing back. New works
are natural without doing anything.

**Decision rule written into the experiment:** natural wins the *Castle Victoria* trials against played clearly
and is the same or better against classic, and the quarrel and the calm scene are the same or better than played
→ it stays the default, existing works are switched by hand, classic is removed after a transition. It loses to
classic in ordinary passages → `store.NEW_WORK_DIALOGUE` back to `classic`, the table corrected from the notes.
It loses only the quarrel → tighten `heated` and the latch.

**Facts and corrected assumptions.**
- L-2026-11-67 read the classic mix as "a latch heard after 273 ms (121–1001)". That was from word to word; the
  silence is 158 ms (130–189). Classic was steadier than assumed, and part of its room was the right amount.
- The played mix's "heard = asked" was verified against the word times it was built from. Timing is now measured
  as silence in the takes, by code that does not share the montage's detector.
- The director was again not the weak layer in what it understood, but in what it was told to mark: its rules
  asked for a latch on "eager answers", and a scene was its only unit of tempo.
- No aligner is needed to time a mix. Word times remain necessary only to cut inside a line (run-on takes) and
  for exports with words.

**What the changes mean for existing productions.**
- Nothing changes by itself: no migration, no mix replaced, no take rendered. Existing cuts are immutable.
- A classic work stays classic, its mix stays current. Switching (*Timing* → *Natural*) is one undoable step and
  one new mix from the same takes; a draft mix nobody exported or versioned is replaced as always (ADR-0014).
- A `played` work (*Castle Victoria (copy)*, and the two test works) is read as natural: *Update the mix*.
- Earlier director decisions are kept and read by the new table: a latch becomes a prompt answer (about 125 ms in
  ordinary conversation, about 55 ms in a heated scene) instead of 158 ms (classic) or an overlap (played); a
  scene tempo scales turns more gently (brisk ×0.85 instead of ×0.7); beats and interruptions are as in played.
- Pauses set by hand (`gap_ms`, five in the whole store) and `entry_ms` now mean heard silence: about 130 ms less
  than the same number gave in a classic mix.
- Interrupted lines of a work switched to natural are recorded again in full flow at the next *Produce* (needs the
  assistant and a server with word alignment); until then they are mixed as broken off, as before.
- Tempo changes inside a scene and the more sparing latches come only with *Interpret again* (takes are kept where
  the direction stays the same) or by hand.

**Working context.**
- **The owner's Studio (port 7860, started 10:51) and backend (17493) were running during the whole session.**
  UI edits in this checkout reached his open Studio through Vite as they were made; his companion kept the Python
  it had loaded. Mixed states are possible until he restarts (for example: the *Timing* select shows *Natural* for
  a played work while an old companion would ignore a switch to it). No Creator job ran in his store today. His
  backend was used for health checks only (a dev Studio on port 7863 on the scratch store reused it and was
  stopped; the backend was verified alive afterwards). Nothing was rendered. `netstat | grep LISTENING` does not
  work on this German Windows; use `Get-NetTCPConnection`.
- Scratch stores (ignored, takes hard-linked to the owner's files, documents copied, no cuts):
  `data/studio-creator-natural` (eight works; one natural mix of *Castle Victoria (copy)* and one of
  *Dialogstudie* were made in it through the product path) and `data/studio-creator-natural-director` (six works
  for the director check; untouched because the assistant refused). Both can be deleted once the experiment is
  answered and the director check has run.
- Run folder `backend/tests/results/expressive/natural-20261130/` (ignored; `mix/` whole pieces three ways,
  `wav/` the excerpts, `measured.json`, `measured.txt`, `experiment.json`; about 400 MB).
- The owner's store `data/studio-creator` was read (a survey, two cut sheets and the takes of *Castle Victoria*,
  eight works copied), never written. Sent to the assistant: nothing reached it (four interpret calls were
  refused with "usage limit for connected apps is reached"). **No backup was run** (no migration; new fields are
  additive: `settings.dialogue = "natural"`, `segment.tempo`, cue fields `pause_why`).
- `.claude/launch.json` is local (excluded) and points at this session's scratch launcher.

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_creator_sound.py backend\tests\test_studio_api.py backend\tests\test_alignment.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator.py backend\benchmarks\dialogue_natural_lab.py
cd app; npm run typecheck; npm run test:studio-contracts
backend\venv\Scripts\python.exe -m backend.benchmarks.dialogue_natural_lab mix data\studio-creator-natural backend\tests\results\expressive\natural-20261130
backend\venv\Scripts\python.exe -m backend.benchmarks.dialogue_natural_lab measure backend\tests\results\expressive\natural-20261130
backend\venv\Scripts\python.exe -m backend.benchmarks.dialogue_natural_lab experiment backend\tests\results\expressive\natural-20261130
```

Results: 127 Studio tests passed (test_studio_creator 71, test_studio_creator_sound 11; the other four suites, 45
tests, were last run before the final montage fix for lines that come in over a narrator's tag, which touches
natural timing only); Ruff clean; typecheck clean; 55 contract tests passed. Browser (dev Studio on the copy): *Update the mix* on a played
work, the *Timing* select, *Tempo from here* with its chip and the mix going out of date. Not run: the broad
backend suite (no server code changed), any rendering (a new production from scratch in natural timing ran only
against fakes), a video of a natural cut, sound events in a natural mix (the scratch store has no sound library),
MCP, the director with the real assistant.

**Risks.**
- Nothing was heard. The table reproduces verdicts given on other mixes; every context factor (line length, short
  reply, loud line, how fast a line was spoken) is a bounded guess. A natural mix can be wrong in ways the silence
  measure cannot show.
- New works are natural from now on, before the owner has judged it. One constant reverts it
  (`store.NEW_WORK_DIALOGUE`); a work goes back with *Timing* → *Classic* and a new mix.
- The director's new rules are untested with the real assistant: it may set too few latches in a quarrel, or
  scatter tempo marks. The montage bounds the damage (a latch is never a collision, a turn never under 120 ms).
- The speech anchor is an energy measure: a soft reverberant tail or a breath around −30 dB can move an edge by
  up to about 150 ms.
- `classic` and `natural` now both exist; every change to the montage has to keep classic bit-identical until it
  is removed (a test holds numbers made by the old code).
- Known and not fixed (second harvest, section 2.2): a part with music or sound whose newest mix folder is missing
  cannot be opened (`Creator.part` does not catch the `CreatorError` of `load_cut`); an ordinary turn can come out
  longer than a held moment (901 ms against 820 ms in a relaxed exchange after a long, quiet, slowly spoken line);
  **whoever changes a number of the natural table must raise the generation in `document.cut_signature`**
  (`("timing", "natural", 1)`), or existing natural mixes stay marked current.
- The director's new rules also apply when a *classic* work is interpreted again: fewer latches there means
  ordinary turns where there were quick ones, and tempo marks the classic mix ignores.
- How to read the verdict: the passage for the trial against played was chosen where played collides most; and if
  the whole quarrel scene goes to classic again while *Castle Victoria* goes to natural, that points to a style of
  its own (staged: quick and clean, no overlap), not to a wrong number (second harvest, section 3.1). A lost trial
  is attributed with mix-only ablation arms before any number is changed (section 3.2).

**Exact next action:** the owner restarts Studio and listens to `dialogue-natural`. After the verdict: apply the
decision rule above. Independently, as soon as the assistant answers again:
`backend\venv\Scripts\python.exe -m backend.benchmarks.dialogue_natural_lab director data\studio-creator-natural-director dialogstudie p001 balkon-kontrolle p001 alice-s-adventures-in-wonderland p002 castle-victoria-copy p001`
and read what it decided about latches and tempo marks (text only; nothing is rendered).

## Earlier — Session 31 (2026-11-29): Creator sound direction — places, sounds and silence as a layer of the mix (beta, not listened)

Decision: `docs/adr/0016-creator-sound-direction.md`; theses, what the real runs taught
and what is open: `docs/harvest/2026-11-29-creator-sound-direction.md`; numbers: L-2026-11-69; reference:
`tools/studio/CREATOR.md` (section *Sound*). Branch `feature/creator-sound-direction` (from
`feature/creator-expressive-engine` at `c3353ed`; nothing pushed).

| Item | State | Label |
|---|---|---|
| Sound world per work, soundscape per part (ambiences, events, tiers, evidence), stance as a filter | `creator/sound.py` | implemented · tested · run on three real copies |
| Sound director (one call per part; a note revises and keeps ids, the author's settings and the previous design) | `sound.SOUND_INSTRUCTIONS`, `Flows.sound_direction` | implemented · tested · run with the real assistant |
| Sound library for all works, technical check, Openverse source (CC0 / CC BY, no key), own files | `creator/soundlib.py`, `<store>/sounds/` | implemented · tested · 17 real recordings fetched and kept |
| Finding recordings (library first, progressive search, the assistant's order, clean before warned, only what is heard) | `Flows.source_sounds` | implemented · tested · run on the real source |
| Sound as a layer of the cut (`sound.wav`, cue sheet rows, credits), exports, history aspect | `production.cut`, `exports.py`, `history.py` | implemented · tested · measured on real mixes |
| A part without sound, or with the sound off, is the piece it was | signature test; on *Rotkäppchen* the off mix is byte-identical to the owner's original mix (master, voice, music) | verified on real audio and by test |
| UI: *Sound* tab (mix + by-ear comparison, amount of sound, note, scene by scene, sounds of the work, music), script marks, composer option | `CreatorSound.tsx` | implemented · used in the browser on the copies |
| Listening experiment `sound-direction` (8 A/B trials, 1 rating, the same takes with and without sound) | `backend/benchmarks/sound_direction_lab.py` | built · **not listened** |

**What the owner can do now (about 15 minutes, and it decides the default):** Studio → Research → Listening Lab →
*Klangregie: dieselben Takes mit und ohne Sounddesign* (`sound-direction`). The first trial of each work matters
most (`rot-anruf`, `stadt-anfang`, `castle-ankunft`). To use it: restart Studio (`start-studio.bat`; companion and UI
changed), open a work → *Sound* → *Develop the sound*; *Amount of sound* → *Voices only* brings the piece back as it
was; ↶ undoes the design. Nothing is migrated; existing works are untouched until somebody asks for sound.

**Decision rule written into the experiment:** the fairy tale wins with sound and `subtle` is the same or better
on the slam poem and on *Castle Victoria* → the composer's option is preselected for new works. `subtle` loses →
levels and selection are corrected from the notes before anything becomes a default. Single recordings fail →
selection improves (an audition before acceptance); the plan stays.

**Facts and corrected assumptions.**
- The assistant was not the weak layer: its first plans were restrained and argued (a dry opening, a ring that
  takes the cut from the café to the kitchen). Everything after the plan was: lengths, reuse, search, levels,
  peaks — each found by measuring a real mix (table in the harvest).
- "A provider abstraction" turned out to be two functions (`search`, `fetch`) on one object. "A library first, a
  generator later" held; a generator was not needed to make the slice real.
- The director proposed `subtle` for everything until it was told what each stance is for.
- One of the three reference productions has two thirds of its passages muted by the author: sound has to respect
  what is in the production, not what is in the text.
- The owner's `Castle Victoria (copy)` uses played dialogue and music; sound mixes with both without a change to
  either (word times were cached; nothing was aligned again).

**Working context.** Scratch store `data/studio-creator-sound` (copies of *Castle Victoria (copy)*, *Grand Slams*,
*Die Frau, die für alle einen Platz fand*; about 6 GB with the mixes made here; its own sound library of 17 recordings, 31 MB; can be deleted once the experiment
is answered — the experiment's audio is separate). Experiment run folder
`backend/tests/results/expressive/sound-20261129/` (ignored; `wav/`, `experiment.json`; the copied mixes under
`src/` were deleted after the excerpts were cut — to rebuild, make the mixes again through the routes and run
`python -m backend.benchmarks.sound_direction_lab <folder>`). The dev Studio on port 7862 was started by this
session and is still running; the backend on 17493 was already running and was only used for nothing but health
(no voice rendered, no profile created). The owner's store `data/studio-creator` was read (a survey, three
copies, one byte comparison), never written. Sent to the assistant: the text of the three parts (as for an
interpretation) and titles and tags of search results. Sent to Openverse: search words such as "quiet kitchen
room tone" with a generic client name. **No backup was run** (no migration; new fields are additive:
`work.sounds`, `work.bible.sound`, `settings.sound`, `part.soundscape`, `part.soundscape_previous`, `<store>/sounds/`).
`.claude/launch.json` is local (excluded in `.git/info/exclude`).

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_creator_sound.py backend\tests\test_studio_api.py backend\tests\test_alignment.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator.py backend\tests\test_studio_creator_sound.py backend\benchmarks\sound_direction_lab.py
cd app; npm run typecheck; npm run test:studio-contracts
backend\venv\Scripts\python.exe -m backend.benchmarks.sound_direction_lab backend\tests\results\expressive\sound-20261129
```

Results: 119 tests passed (test_studio_creator 62, test_studio_creator_sound 11, test_studio_api, test_alignment,
test_studio_lab_store, test_studio_audiogram); Ruff clean; typecheck clean; 55 contract tests passed. Browser (dev Studio on the copies): the
*Sound* tab, a stance change that fetched a missing recording and mixed again, a note to the sound director, another
recording by *Use*, the marks in the script. Not run: the broad backend suite (no server code changed), a
production from scratch with the composer's sound option on the real stack (tested against fakes; it would render
voices), a video or an export of a cut with sound on the real stack (exports tested against fakes), English beyond
*Castle Victoria*, a part longer than 18 minutes, MCP.

**Risks.**
- Nothing was heard. The levels (places 20–27 dB under the voices) are a guess with a measurement; a recording is
  chosen from its title. Two choices I would check first by ear: "a hall at a mausoleum" as the gala's entrance
  hall, and "answering machine beeps clicks phone line hum" as a click on the line.
- Freesound files are 128 kbit/s MP3 previews.
- The search needs a connection and Openverse's anonymous limits (100 a minute, 1000 a day); without either a sound
  says so and waits.
- A cut with sound is 48 kHz stereo and one file more: an 18-minute mix grows by about 200 MB (drafts are replaced
  as before; G: has 57 GB free).
- `director.work_context` now carries the work's sound style into every assistant call of a work that has one.
- The tab is called *Sound* now; the music cards are its third view. A link with `tab=music` opens it.

**Exact next action:** the owner listens to `sound-direction`. After the verdict: apply the decision rule above,
then the first item of the harvest's section 5 that the notes point to (an audition before acceptance if
recordings failed; sound on a word if timing was the complaint; room on the voices if "voices in front of a
tape" was).

## Earlier — Session 30 (2026-11-29): played dialogue — word-to-word timing, held moments, interruptions in full flow (experimental)

**Decision: `docs/adr/0015-played-dialogue-word-anchored-timing.md`; diagnosis, cost and
the ranked next audio capabilities: `docs/harvest/2026-11-29-dialogue-played.md`; numbers: L-2026-11-67; reference:
`tools/studio/CREATOR.md` (section *Played dialogue*).

| Item | State | Label |
|---|---|---|
| Diagnosis: the mix timed file edges (latch asked 40 ms, heard 273 ms; turn asked 230–300 ms, heard 506 ms); an interruption never overlapped (+7 ms median) | measured on *Castle Victoria* (452 aligned takes, read only) and on a new test scene | measured |
| `played` dialogue per work (`settings.dialogue`, *Cast & world* → *Dialogue*): turns and entries from word to word, entry `beat`, quiet lines not rushed | `mix.assemble(timing="played")`, `words.speech_bounds` | implemented · tested · produced on ROCm through the Creator routes · **not listened** |
| Interrupted lines in full flow: continuation by the assistant, take cut where the other voice comes in, gives way | `director.continuations`, `segment.runon`, `take.runon`, `mix._give_way`, `audition_path` | implemented · tested · 5 lines on the real stack · **not listened** |
| Word alignment on demand (a plain audio production aligns nothing; exports with words align what is missing; cached per take) | `Flows.cut`, `Flows._speech_bounds`; amends ADR-0013 decision 3 | implemented · tested · measured (8 takes 2.7 s, cached 0.5 s) |
| The director sees asked and heard pauses for a timing note | `Creator.heard_timing`, `director.revise_prompt(heard=…)` | implemented · tested against fakes · **not run with the real assistant** |
| Classic path | default, same code path; today's classic mix is bit-identical to the one made before the change | verified on real audio and by test |

**North-Star harvest (same day, nothing implemented or rendered):**
`docs/harvest/2026-11-29-north-star-audio-product-service.md` — eight theses on audio (the take is not the line, a
director that reads a performance, room before ensemble), the Creator (the open verdict loop, editing the result)
and Voicebox as a production service for agents (the work as session, a timeline contract, a three-tool first
slice), each marked as independent of or waiting for the owner's verdict on `dialogue-played`. New finding
L-2026-11-68: the screen's level does not predict the stored verdicts; the word check uses the work's language.
**The owner rated `dialogue-played` on 2026-11-29: promising, not a default** (table and wording: L-2026-11-67;
consequences: addendum of the North-Star harvest). Played won the quarrel, the timing-only trial and the turn of
the scene; the whole scene to publish went to classic ("more pleasant, cleaner"); the interruption method is
undecided, the short run-on preferred; some turns are too fast and a calm opening a little rushed. Classic
stays the default; nothing was changed after the verdict.

**What the owner can do now (about 10 minutes, and it decides the default):** Studio → Research → Listening Lab →
*Dialoge, die gespielt klingen: neues Timing und echte Unterbrechungen* (`dialogue-played`): seven blind A/B trials
(the quarrel, timing alone on the same takes, the interruption method, how long the interrupted voice runs on, the
turn of the scene, the whole scene, a calm control) and one rating. To use it on a real production: restart Studio
(`start-studio.bat`; companion and UI changed), open a work → *Cast & world* → *Dialogue* → *Played (experimental)* →
*Produce*; *Classic* brings everything back without rendering.

**Decision rule written into the experiment:** `played` wins the quarrel and the whole scene and the control is the
same or better → default for new works (new ADR superseding ADR-0015 decision 1). Only the timing wins → timing as
default, run-on stays experimental. The control loses → `played` only for brisk and heated scenes.

**Facts and corrected assumptions.**
- The director was not the weak layer (it set 5 interruptions, 6 latches and a heated tempo unasked); the montage
  did not make its decisions audible. "Tight" timing was never tight: the takes' own edges added 150–270 ms.
- `broken_off` + a cut 220 ms before the end of the *file* removed silence, not speech.
- A cut used to align every take; nothing in the UI reads word times, only exports do.
- An author's note outweighs the text's form: a control scene added to a work whose note said "Hörspielszene" had
  its narration read as stage directions (made as its own work instead).

**Working context.** Scratch store `data/studio-creator-dialogue` (works *Dialogstudie*, *Balkon (Kontrolle)*; about
40 MB; can be deleted once the experiment is answered — the experiment's audio is separate). Experiment run folder
`backend/tests/results/expressive/dialogue-20261129/` (ignored; `wav/`, cut sheets, `experiment.json`; rebuild with
`python -m backend.benchmarks.dialogue_played_lab <folder>`). The dev Studio on port 7861 and the backend on 17493
were started by this session and are still running; the backend is the owner's ordinary one (ROCm 7.14) and can be
reused or closed. The owner's store `data/studio-creator` was read (one survey, one cut of *Castle Victoria*),
never written. Voices used: the saved *Grand Slams 2* voices; no voice was designed or kept. Text sent to the
assistant: the two test scenes and five continuation requests. **No backup was run** (no migration; new fields
are additive: `settings.dialogue`, `segment.runon`, `take.runon`, entry `beat`).

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_api.py backend\tests\test_alignment.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator.py backend\benchmarks\dialogue_played_lab.py
cd app; npm run typecheck; npm run test:studio-contracts
```

Results: 107 tests passed (test_studio_creator 62, test_studio_api, test_alignment, test_studio_lab_store, test_studio_audiogram); Ruff clean; typecheck clean; 54 contract tests passed. Browser (dev Studio): the *Dialogue*
switch, the "runs on" chips, *After a held moment* in the inspector, the experiment in the Listening Lab. Not run:
the broad backend suite (no server code changed), a video of a played cut (subtitles and manifest were checked
against the audio instead), a production in English, a long part, MCP.

**Risks.**
- Nothing was heard. A played mix can be worse in ways no measure shows (a cut that sounds chopped, a pause that
  drags, a voice that gives way too early).
- Usually one word that is not in the script is audible under the voice that cuts in; bounded to 0.65 s, marked in
  the cue sheet (`runon_s`), never in text, subtitles or auditions. The A/B asks whether it disturbs.
- A cut no longer aligns: the first video or subtitle export of a long part now shows "Finding word times" for
  about 0.3 s per take (once).
- `beat` is offered to the director for every new interpretation; the classic mix ignores it, the inspector shows
  it as "(played dialogue)".
- The raw take of a run-on line in the take archive (ZIP) contains the continuation by design.

**Repair after the verdict (same day, at the owner's request; played only, mix only, nothing rendered):** short
and firmer run-on (0.08 s past the text, −9 dB), latch 80 ms, a tempo table of its own for ordinary turns with a
floor of 200 ms, classic placement for a latch on a narrator's tag, and the director may hold a moment where the
line before should stand in the room (checked with the real assistant on copies: it set the beats at the turn of
the quarrel by itself). Numbers and what was observed: L-2026-11-67 (*Changed after this listening*). Classic is
still bit-identical on the real scene. **The repaired mix is not heard**: Listening Lab → *Played, nachgebessert*
(`dialogue-played-2`, three blind A/B trials and one rating, about five minutes; run folder
`backend/tests/results/expressive/dialogue-20261129b/`, built with `dialogue_played_lab <folder> --followup`).

**`dialogue-played-2` answered (2026-11-29; table: L-2026-11-67, *Heard again*):** the repaired mix won against
the first ("viel besser") and won the calm control; the whole scene went to the repaired mix hesitantly ("not
really decidable ... ich muss das mal in meinen Produktionen testen"); rating 4 / 5 / 5. One wish, named twice:
after the "Nein." that cuts him off, the interrupted speaker should collect himself before he answers (200 ms is
too quick there). Nothing was changed after this round. Played stays experimental and opt-in; classic stays the
default.

**For the owner's trial in real productions:** restart Studio (`start-studio.bat`), work → *Cast & world* →
*Dialogue* → *Played (experimental)* → *Produce* (records only interrupted lines again; needs the assistant and a
backend with word alignment). Held moments exist only in parts interpreted since 2026-11-29: use *Interpret
again* (unchanged passages keep their takes where the direction stays the same) or set *Comes in → After a held
moment* by hand. *Classic* brings the earlier takes and mix back without rendering.

**Collecting oneself after being cut off (same day):** first built as a standing rule of the played mix, heard
in `dialogue-played-3` (the owner chose the version with the 500 ms pause) — and removed as a rule at his
objection that it is wrong for a real exchange of blows. It is the director's decision now (`latch`: fires back;
`beat`: collects himself; the mix makes that beat 500 ms, `PLAYED_RECOVER_MS`). Checked with the real assistant on
a copy, two interpretations: `beat` for the hesitant Jäger, `latch` for Rike's retort; the resulting mix is
byte-identical to the one the owner chose. Detail: L-2026-11-67 (*Heard and corrected*).

**Exact next action:** nothing is waiting in the Listening Lab. The owner tries played on real productions (see
above). After that: the style per scene decided by the director (staged or real) and how long an interrupted
voice holds on (`runon.hold`) — both follow the same lesson: what belongs to a character or a scene is a
direction, not a constant of the mix. Independent of all this and still first by value: C1 of the North-Star
harvest (the screen against the stored verdicts, word check in the line's language). The ensemble-takes test is
withdrawn as a next step (North-Star harvest, A3).

## Earlier — Session 29 (2026-11-27): Creator history — versions, undo, selective restore

Decision: `docs/adr/0014-creator-history-versions-undo-restore.md`; reference
`docs/creator/versions.md`; findings L-2026-11-66.

| Item | State | Label |
|---|---|---|
| Versions (whole-work JSON states, save/name/pin/restore/delete, safety points, export versions) | `creator/history.py`, Versions panel | implemented · tested · UI on a real copy |
| Restore by aspect (voice, character, passage, script, music, work) with merged takes and mix reuse | *What differs* → *Bring back*, Cast *Earlier* chips | implemented · tested · UI on a real copy |
| Undo/redo of logical steps, persisted | header ↶ ↷, Ctrl+Z | implemented · tested · UI on a real copy, across a restart |
| Draft mixes replaced instead of accumulated | `Flows.replace_draft_mix` | implemented · tested (identical re-mix) · seen on the copy |
| Duplicate work, delete work/episode for good, delete exports | dialogs, `inventory`, `purge` | implemented · tested · UI on a real copy |

**What the owner can do now:** restart Studio (`start-studio.bat`; companion and UI changed). Nothing is migrated:
existing works get their first safety point at the first edit; their existing mixes are never removed (only a mix
superseded *after* this change, if nothing keeps it). Open a work → *Versions* (header) → *Save this version* before
experimenting; change voices, direction, music; *Restore* or *What differs* → *Bring back* returns whole states or
single decisions; ↶ / Ctrl+Z takes back the last step.

**Facts and corrected assumptions.**
- The earlier concept (one history per part, snapshot with every cut) is superseded: the cast is work-wide, so a
  version is per work; a snapshot with every cut would have pinned every 90 MB mix.
- Versions cost kilobytes; mixes were the space problem (25 mixes of one part = 832 MB in the owner's store).
- Restore must re-pick the restored state's own takes first; the screen-filtered reuse alone left passages whose
  only takes had failed the screen out of date (fixed, tested).

**Working context.** Test copy `data/studio-creator-history-e2e` (work *Die Frau, die für alle einen Platz fand*;
documents copied, audio hard-linked, ~40 MB of its own; it can be deleted). Dev Studio ran on port 7861 against it
with the owner's backend on 17493 (8 takes rendered there). The owner's store `data/studio-creator` was only read.
**No backup was run** (no migration; new files only under `history/`).

**Commands run.**

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_api.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator.py
cd app; npm run typecheck; npm run test:studio-contracts
```

Results: see the commit message of this slice (all passed at commit time). Not run: the broad backend suite (no
server code changed), Biome (not installed locally; an `npx biome` call fetched an unrelated npm package `biome@0.3.3`
into the npx cache — nothing in the repository; it can be cleared with `npm cache clean --force` if wanted).

**Risks.** The only automatic removal is a superseded draft mix; a mix the owner wanted without exporting or saving
a version is gone (re-mixable in seconds from its takes). Hard links: an external editor that writes a WAV in place
would change both copies. An open page does not refresh on changes made by an agent or another window.

**Exact next action:** the owner restarts Studio and edits one real production with *Versions* open (save → recast →
*Bring back*); then decide whether to build the storage view (free objects of deleted versions and removed tracks)
and A/B listening between versions.

## Earlier — Session 27 (2026-11-26): lively tellings, untidy imports, dialogue timing, music

**Earlier state (sessions 27-28); the session-26 blocks below still describe the Creator as a whole.**

**Session 28 (2026-11-27), owner's export notes:**
- **Music level** default (medium) is now -15 dB under the speech (low -19, high -11; was -17/-21/-13). Stored
  scores keep their own level. The owner had set -16 and -12 by hand.
- **Video line** is a template (`{date}` short in the work's language, `{work}`, `{part}`): Studio-wide default in
  `data/studio-creator/settings.json` (`GET/PATCH creator/settings`; this installation: `Voicebox Studio · {date} ·
  @charyou`), a work's own line wins (*Own line for this work*). Every MP3 and MP4 keeps the machine-readable note
  that the voices are AI-generated.
- **Video rendering** in parallel worker processes: 3.4-3.8x faster, a 3:17 short in about real time (L-2026-11-62).
  Cancellable (*Stop*), progress in percent.
- **A video no longer locks the part**: it reads an immutable cut, so editing continues (a change makes a new cut).
- **Earlier mixes** are reachable in the Export tab (version select, newest by default; *Files from earlier
  mixes* grouped by mix); exports and videos can be made from an earlier mix (`cut` on `export`/`video`,
  `GET …/parts/<p>/cuts`).
- **Word times by forced alignment** (ADR-0013, L-2026-11-63): server `POST /align` (MMS_FA on the GPU inside the
  inference slot, capability `word_alignment`, model 1.2 GB in the torch cache since 2026-11-27), Creator
  `creator/words.py` caches per take (`works/<w>/words/`) and maps onto cuts; a mix aligns its takes, video and
  subtitle exports use the words; unsure words are estimated and marked. **The owner's running backend predates the
  route: restart it** (Studio supervisor) or word times stay estimated, as before.
- **Concepts, not built:** version history (`docs/creator/versions.md`: one history per part, bursts folded, names
  and pins, restore as a new revision with a "before restoring" version, draft audio freed only on request after a
  re-mix determinism test; no automatic deletion), video architecture and growth path (`docs/creator/video.md`).
- **Renderer research** (L-2026-11-64, experimental, prototypes in `tools/studio/research/`): fused numba 2.6x per frame with an
  identical picture; OpenGL shader ring 1.3 ms, 4 processes + AMF export 0.27x real time; the product's 8 CPU
  workers roughly halved TTS throughput in one concurrency run. Recommended next: numba stage with numpy fallback.
- Not done: restore, retention, templates, the numba path (owner decides). Browser-checked: own line on/off with reload, earlier mix select, and end to end on a
  copy of a real work (`data/studio-creator-e2e`, real path lengths): a landscape video of mix c027 rendered from
  the Export tab (3:47 for 3:16 audio while a new mix c028 was made from the Music tab; 5898/5898 frames, AAC,
  metadata, line on screen) landed in c027's exports; every Music control stayed enabled. The E2E run found two
  defects, both fixed: the concat list beside the target hit Windows MAX_PATH (now in the temp folder), and a
  failing SRT sidecar after the render cost the finished video (the sidecar is now written first; the video is
  made in the temp folder and only a finished file is moved into place, so a failed re-render keeps the old one).
- E2E for word times on the copy: a short video of mix c028 with all 30 takes aligned through a scratch server on
  port 17494 (`data/studio-creator-e2e/.../c028/exports/*_c028_short.mp4`; 6 of 382 words estimated); compare with
  the owner's own `c025_short.mp4` (energy estimate). The copy (about 1 GB on G:) can be deleted.
- Checks: 56 Studio and alignment tests, `test_studio_api.py` (17), Ruff on touched code, typecheck, 52 contract tests;
  broad backend suite 399 passed, 7 skipped; 3 failures of which 1 was this change's capability contract (fixed) and 2
  are environment-bound and older (`test_progress.py` imports `utils` without the package path; `test_no_amd_via_wmi`
  finds the real AMD GPU); `test_profile_duplicate_names.py` fails to collect on the base too; vendored tests under
  `backend/tests/results/` were excluded.
- **Numba video stage in the product** (L-2026-11-65): a 3:16 short in 68 s instead of 188 s (8 workers), same
  picture within 1/255; two workers while the Creator renders voices (TTS +17 % instead of +48 %, video still
  0.76x real time). Falls back to numpy when numba is missing or fails; the job log names the path. A numba disk
  cache broke the gain across processes and was removed (0.8 s compile per process instead).
- **Exact next action:** restart the backend, then the owner watches the aligned video (or renders one) and decides:
  numba render path now?, version history step 1 (snapshot with each cut)?

**Later the same day (after the owner's feedback):**
- **The owner listened** to `creator-telling-lively`: the first minute and 5 of 8 passages went to *lively*,
  verdict "promising — definitely better, partly a bit overdone"; losses were short factual sentences whose
  direction prescribed a melody. *Lively* now directs attitude and tempo, not pitch shapes, and leaves short factual
  sentences undirected (L-2026-11-60, commit `703d3f5`; not rendered or heard since).
- **Listening Lab audio can be scrubbed** (HTTP Range on the Lab file route; it always answered 200 before).
- **Music rebuilt as sections and themes** (ADR-0012, L-2026-11-61) after the owner found the cue workflow confusing:
  sections with a reason (shown in the script), themes written as a family, one visible ducking switch and level,
  quick layouts that keep the structure; the part's music level is a dB slider, themes and sections have
  quieter/normal/louder on top. Scores of the first format are read as sections and themes; a mix made with
  them shows *Update the mix* once.
- **Exact next action:** let the owner use the new Music tab on a real piece with a real generated track; then
  render *Rotkäppchen* again on the copy with the refined *lively* rule and give him the same blind A/B.

The owner reported four observations after a day of use (untidy PDF imports; monotone stories unless asked for a
lively telling; no music; no interruptions or overlaps). Decision record: `docs/adr/0011-creator-telling-intake-timing-music.md`.
Reference: `tools/studio/CREATOR.md` (new rows, routes, section "Telling, timing, intake, music").
Findings: `LEARNINGS.md` L-2026-11-57 (cause of monotone narration, measured), -58 (music needs passage anchors),
-59 (intake heuristics).

| Item | State | Label |
|---|---|---|
| Telling per part (calm · natural · lively · performed), storyteller path, casting for range | director decides before casting; part overview control | implemented · tested · **on a copy of *Rotkäppchen*: lively chosen without a note, narration directed 39/42 (was 7/42), between-passage pitch spread +47 %** · not listened |
| Intake (`creator/intake.py`): diagnosis, assistant-written recipe, word check per operation, review items, `part.source` | runs inside *Produce it* only when the diagnosis finds something | implemented · 5 tests · constructed samples only (no real owner PDF) |
| Dialogue timing: `segment.entry` latch / overlap / interrupt / together, broken-off performance, scene tempo | director (`t`), dashes, notes, inspector | implemented · tested · the real director set latches in the wolf dialogue · not listened |
| Music (`creator/music.py`, *Music* tab): tracks per work, score per part anchored to passages, idea + generator prompts, beds with loop/fade/duck, 48 kHz stereo + stems | remix never renders a voice | implemented · tested · real assistant ideas on a copy · **mixed only with a synthetic test track** |

**Commits:** `da4c86e` (telling, timing), `9f8a8b6` (intake), `24cd211` (music), the documentation commit after
them. Branch `feature/creator-expressive-engine`; nothing pushed.

### What the owner can do now

1. **Restart Studio** (`start-studio.bat`) to load the new companion and UI. Existing works, takes and cuts are
   unchanged: parts interpreted before today keep their takes and their mix; nothing was migrated.
2. **Listen (10 minutes, the decision this session cannot make):** Research → Listening Lab → *Rotkäppchen: erzählt
   der Creator jetzt von selbst lebendig?* — blind A/B, the first minute as a whole plus eight narration passages,
   old production against the new interpretation made without any note.
3. **Try music on a real piece:** open a produced part → *Music* → *Develop a musical idea* → copy a prompt into
   Gemini → *Import into this cue* → *Update the mix*.
4. **Paste an untidy PDF text** into *I have a text*; the part overview shows *Imported text* with what was tidied.

### Working context

- The copy used for the real-stack runs: `<scratchpad>\creator-store` (work *Grand Slams*), dev Studio on port 7861
  with `VOICEBOX_STUDIO_CREATOR_DIR`. The owner's store was read once (JSON and the audio of two works, copied);
  nothing in `data/studio-creator` was written. The re-interpretation of *Rotkäppchen* exists **only in the copy**;
  its takes are in the server's history (65 generations, source `studio_creator`).
- The A/B experiment's audio is under `backend/tests/results/expressive/creator-telling-20261126/` (ignored).
- Real assistant calls on the copy: two musical ideas and one interpretation (an understanding and parallel
  direction calls); text only.
- **No backup was run this session** (no destructive migration; new fields are additive).

### Commands run

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider   # 37 passed
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\tests\test_studio_creator.py   # clean
cd app; npm run typecheck; npm run test:studio-contracts   # clean; 52 passed
```

Not run: the broad backend suite (no server code changed), any listening, a real PDF paste, music with a real
generated track, MCP tools for the new routes.

### Risks

- A lively telling directs most narration; on a designed narrator that moves it to the directed engine. The owner
  liked that with his note; whether it is too much by default is exactly the open A/B.
- Interruptions are cut at the end of the interrupted take (no word timings); `entry_ms` moves the cut earlier.
  A "broken off" performance depends on the model honouring the direction.
- Music levels are set from the cue sheet and the track's measured level, not from perceived loudness; a very
  dynamic track may sit too high or low under speech (per-cue `level_db` fixes it).
- Intake patterns written by the assistant run per line in Python `re` (no timeout); a pathological pattern on a
  very long line could be slow.

### Exact next action (needs no decision)

Read the owner's answers to `creator-telling-lively` (Lab feedback). If *lively* wins, keep it and look at the
seven picks marked for the ear in the copy; if it is judged overdone, lower the storyteller path back to intensity 3
and soften `TELLINGS["lively"]` in `director.py`, then re-run the same A/B. Independently: the single-writer guard
for the store (L-2026-11-56) is still open.

---

## Previous state — Session 26, part 3 (2026-11-25): first listening verdict, retrospective, listening queue

**Read this block first, then part 2 below (it is still the description of what exists).**

- **The owner listened to the expressive part and called it outstanding** ("klingt WAHNSINNIG gut"). One overall
  statement on four lines, no verdict per take, **nothing yet on the three ordinary productions**. It is the first
  listening evidence for the Creator and it contradicts the cautious reading of the measures (L-2026-11-55).
- **Retrospective:** `docs/harvest/2026-11-25-creator-retrospective-and-bets.md` — what the first day's usage data
  shows, which assumptions were wrong, what to keep, simplify and decide differently, structural risks with their
  evidence, the idea "a take is a performance in a voice", six hypotheses with their cheapest tests, negative
  results, moonshots, and the few next things. It withdraws one claim of the part-2 harvest ("a third of the
  passages are flagged": it is 6 %).
- **A production of the owner failed** on Windows with `WinError 5` while the part file was being read
  (L-2026-11-56). Fixed by waiting (`6beac43`). The owner's Studio needs a restart to get the fix; *Produce* then
  continues with what is missing.
- **Standing rule from this:** while the owner produces, do not read the store with scripts, do not run a second
  Studio on it, do not load the server.
- **Priorities** (retrospective, section 6): listening queue with stored verdicts → first sound within a minute →
  the floor (intake suite, meaning check, single-writer guard, cut retention). Research: do plain and recorded
  performances transfer (H1, H2) → is direction audible (H3) → one production model (H4). **Not next:** more
  events, more exports, more controls, a rewrite.

**Listening queue: built** (implemented · 25 Creator tests, 51 contract tests · exercised on the real stack on a
copy of one work · **not used with ears yet**). *Listen* in the script toolbar; verdicts good / again / wrong
feeling (+ note) per take with the keys G / A / W; rounds *To check* and *Not heard yet*; one follow-up job.
Routes `POST …/parts/<p>/heard`, `GET works/<w>/heard` (`tools/studio/CREATOR.md`). The owner's Studio needs a
restart to get it.

**What the owner can do now (10 minutes, and it is the most valuable thing):** restart Studio, open a production,
*Listen* → *Not heard yet*, and go through one of the ordinary productions with G / A / W. That is the first
listening evidence for ordinary lines and the first calibration data.

**Commits of part 3:** `6beac43` (store waits for readers), `55baa83` (retrospective), and the listening-queue
commit after them.

**Exact next action (needs no decision):** read `GET works/<w>/heard` for every work once the owner has given
verdicts, and compare them with the screen: per reason code and per method, how often did the owner say *good*
where the screen warned, and *again* / *wrong* where it passed? Start with the whisper gate (voiced share against
verdict, hypothesis H6 of the retrospective). Write the table into `LEARNINGS.md`; change a threshold only where
at least ten verdicts support it. If there are no verdicts yet, the next action is the single-writer guard for
the store (a lock file in `data/studio-creator`; a second Studio opens read-only) — L-2026-11-56.

**Dev loop, changed:** the development Studio on port 7861 must run on a **copy** of the store
(`VOICEBOX_STUDIO_CREATOR_DIR=<scratch>\creator-store`), never on `data/studio-creator` while the owner uses it.

---

## Previous state — Session 26, part 2 (2026-11-25): whisper, laugh and crying in the served engine and the Creator (experimental); fixed cost; pasted text

**Branch:** `feature/creator-expressive-engine`, cut from `research/unified-hybrid-expressive` after the Creator
commits. Everything is committed locally; nothing is pushed.

| Commit | Content |
|---|---|
| `dfacb7e`, `6c7ae2e` (on `research/unified-hybrid-expressive`) | the Creator, first slice: code and tests · documentation (part 1 below) |
| `c9bb714` | Engine: forced frames per batch row (experimental expression, ADR-0010) |
| `21f87b1` | Creator: hard-wrapped text and untidy quotation marks |
| `fd73d5c` | Creator: whisper, laugh and crying as a direction; one engine after the other |
| the documentation commit after it | ADR-0010, harvest, this handoff, learnings, changelogs, reference |

**Engine code changed** — opt-in per batch row, experimental. A batch without an `expression` takes the unchanged
path; no checkpoint, no existing work, no existing take was modified.

**Read first:** `docs/adr/0010-forced-frames-and-expressive-events.md` (mechanism, contract, the Creator method),
`docs/harvest/2026-11-25-creator-expressive-and-product-harvest.md` (results, **critical product retrospective**,
product and research approaches, North-Star ideas, ranked next steps), `tools/studio/CREATOR.md` (how to use it,
limits). Findings: `LEARNINGS.md` L-2026-11-52 (fixed cost), -53 (expressive results), -54 (pasted text).

| Item | State | Label |
|---|---|---|
| Forced frames in the served engine: performance transfer (replay N codebooks of a kept take), event prefix; `expression`, `keep_codes`, `/expression/assets`, `/expression/codes/{id}`, capability `expressive_frames` | `qwen_custom_voice` and `qwen_hybrid`, `upstream` mode, not MLX | implemented · 8 tests against fakes · run on the real model |
| Creator: `direction.event` (whisper, laugh, cry) by the director, by note, by hand; donor-then-transfer; whisper donor gate; reuse of a proven donor; directed fallback with a visible reason; switch per work | UI: chip, inspector select, take method, work setting | implemented · 22 Creator tests · one real part of four lines, three runs · **not listened** |
| Whisper | voiceless on the Hatter's voice in two of three runs (0.06–0.16 voiced share; once only through donor reuse); half-voiced on Alice's child voice (0.22–0.25) and "Don't" lost | measured · a draw |
| Laugh | words complete after preferring a 1.7 s event; the 2.7 s event ran on for 10 s | measured · one observation each |
| Crying | complete, fully voiced lines close to the speaker | **nothing measures whether it cries** |
| Fixed cost per batch (L-2026-11-50) | not polling, not screening; the server reloads a model at every engine change because Qwen models stay together only while 6 GB are free; the Creator now finishes one engine before the next | partly attributed · effect of the change **not measured** |
| Pasted book text | hard-wrapped lines and unmatched quotation marks are read as paragraphs and speech | implemented · tested (found by the owner's first own text) |

### What the owner has to do to see it

1. **Restart Studio** (`start-studio.bat`). The Studio on port 7860 still runs the Creator code of part 1: no
   events, and the old text reading. The backend on 17493 is already the new one (it was restarted from the dev
   instance while idle); a Studio restart will take it over or start its own.
2. Creator → *Alice's Adventures in Wonderland* → part **Expressive test (experimental)**: five lines, 0:22. Each
   expressive passage has several takes from the three runs in its take list — compare them; the take list says
   how each was made. **Please listen and say what landed.** This is the only evidence that counts.
3. The owner's own work *harry-potter* was interpreted with the old text reading: open the part and use
   **Interpret again** (the produced takes of unchanged passages are kept where the text still matches; most will
   not match because passages are now whole sentences and paragraphs).
4. To use events in a new production: write `NAME (whispering):` / `(laughing)` / `(crying)` in a script, or
   select a passage and write "whisper this" in the director bar, or choose *Event* in the inspector.

### Working context

- **Heard events:** seven research events were imported into the server's data directory
  (`<data dir>\expression-assets`: one sob, five laughs, one whisper example) with
  `backend\venv-rocm714\Scripts\python.exe backend\benchmarks\export_expression_assets.py --data-dir <data dir>`.
  They are data of this installation, not in git. Without them a laugh or a sob uses a designed donor.
- **Kept codes:** 24 `generations\<id>.codes.npy` files exist after the test runs (a few hundred kB). Nothing
  deletes them yet.
- **Store:** `data/studio-creator` is about 254 MB (three works incl. the owner's). **No backup was run in this
  session**; run `pwsh -File scripts\backup-workspace.ps1` before the next larger change. Drive G: about 13 GB free.
- **Dev loop:** unchanged (second Studio on port 7861 with `VOICEBOX_STUDIO_PORT=7861`,
  `VOICEBOX_STUDIO_INBROWSER=0`). The dev instance is still running and can be closed.
- **Models in play:** a production with events uses VoiceDesign, Base, CustomVoice and the Hybrid; see
  L-2026-11-52 for what that does on 16 GB.

### Commands run

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_qwen_expression.py backend\tests\test_studio_api.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_assist.py backend\tests\test_studio_helpers.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run -p no:cacheprovider   # 88 passed
backend\venv\Scripts\python.exe -m ruff check tools\studio backend\backends\qwen_expression.py backend\services\expression.py backend\routes\expression.py backend\benchmarks\export_expression_assets.py backend\tests\test_qwen_expression.py backend\tests\test_studio_creator.py   # clean
cd app; npm run typecheck; npm run test:studio-contracts                                                            # clean; 50 passed
```

The broad backend suite ran once before the last Creator changes: 350 passed, 2 failed
(`test_amd_gpu_detect::test_no_amd_via_wmi`, `test_progress::test_hf_progress_tracker`), 1 collection error
(`test_profile_duplicate_names.py`, an absolute `from database import`). None touches a changed file; **none was
checked against the base commit**, so "pre-existing" is an assumption for the two failures.

### Not run / open

- **Listening** — for every expressive take and still for both productions of part 1.
- The effect of the engine order on a production's duration; the time of a model reload.
- The engine on CPU, on MLX (capability is off there, untested), in a packaged build; `graph`/`fast` modes reject
  an expression in the route (never exercised on the real server).
- Events on German works (heard events are German voices; the route is the same, never run), on cloned voices of
  real recordings, on more than four lines, in a long production.
- Deleting kept codes with their generation; an MCP tool for expressions; the asset library has no UI.
- Everything listed under "Not run / open" in part 1 below.

### Risks

- `qwen_expression.py` patches two methods of the loaded model for the duration of a batch. A failure inside the
  batch restores them (tested against fakes); a qwen-tts update can change the internals it relies on
  (`COMPATIBILITY-LEDGER.md`). The standard path does not enter this code.
- An expressive passage can pass every check and be wrong: a whisper that lost a negation passed the word check;
  a "crying" line may not cry; a laugh may be grotesque. The UI marks every such take for the ear — the user has
  to listen.
- The expressive method renders six to eight takes per passage and adds a fourth large model; on 16 GB this
  forces reloads.
- The seven heard events come from research takes of voices designed on this installation (six with a saved
  voice kept from VoiceDesign, one without a profile); no recording of a real person is among them. The donor
  mechanism itself would replay any kept take: a real
  person's performance transferred to another voice is possible by API and is the owner's responsibility.

### Decisions needed from the owner

1. **Listen** (15 minutes: part 1's two productions, part 2's expressive part) — it re-ranks the next steps.
2. **Merge.** `feature/creator-expressive-engine` → `research/unified-hybrid-expressive` (fast-forward) if the
   experimental engine code may live on the main working branch; otherwise keep the branch apart.
3. **The direction after listening** — the harvest proposes the listening queue first (section 4.1) and one
   afternoon for "a recorded performance as donor" (5.8 → North-Star idea 6.1).
4. Whether the test voices and works stay (unchanged from part 1).

**Exact next action (needs no decision):** build the **listening queue** (harvest 4.1) in the Creator: after a
production, a playlist of exactly the picks whose screen has an `ear` or `warn` reason, each preceded by the
previous passage, with *good* / *again* / *wrong feeling*; *good* stored on the take (`heard: good`), *again*
calling `produce` with `force` for that passage. Data and routes exist (`document.view`, `takes/<id>.wav`,
`produce {segments, force}`); it is Studio work only and it turns the owner's listening into stored evidence.

### Files (part 2)

New: `backend/backends/qwen_expression.py`, `backend/services/expression.py`, `backend/routes/expression.py`,
`backend/benchmarks/export_expression_assets.py`, `backend/tests/test_qwen_expression.py`,
`docs/adr/0010-forced-frames-and-expressive-events.md`,
`docs/harvest/2026-11-25-creator-expressive-and-product-harvest.md`.
Changed: `backend/backends/{qwen_speaker,qwen_custom_voice_backend,qwen_hybrid_backend,__init__}.py`,
`backend/models.py`, `backend/routes/{generations,studio,__init__}.py`, `backend/services/generation.py`,
`backend/tests/{test_studio_api,test_studio_creator}.py`,
`tools/studio/creator/{director,document,mix,production,screen,service,text,voicebox}.py`,
`app/src/studio/{CreatorPage.tsx,creator.ts,creator.css}`, `app/tests/creator-contracts.test.mjs`,
`tools/studio/CREATOR.md`, `ARCHITECTURE.md`, `COMPATIBILITY-LEDGER.md`, `LEARNINGS.md`, `AGENTS.md` = `CLAUDE.md`,
`CHANGELOG.md`, `Changelog_Fork.MD`, this file.

---

## Previous state — Session 26, part 1 (2026-11-25): the Creator, first vertical slice, exercised on two real productions

> Superseded where part 2 above says otherwise: the Creator **is committed** (`dfacb7e`, `6c7ae2e`), expressive
> events exist experimentally, the fixed cost is partly attributed, and engine code has changed since.


**Branch:** `research/unified-hybrid-expressive` (committed after this was written: `dfacb7e` code and tests,
`6c7ae2e` documentation). **Studio product code changed** (companion + UI) and one server enum value
(`backend/models.py`: batch `source` accepts `studio_creator`). **No inference path, checkpoint or engine code was
changed.**

**Read first:** `docs/adr/0009-creator-work-documents-and-production.md` (what was decided and why),
`tools/studio/CREATOR.md` (modules, routes, quality policy, limits),
`docs/harvest/2026-11-25-creator-first-slice.md` (both test productions step by step, defects found and fixed,
measurements, the proposal for expressive events, ranked next steps). Findings: `LEARNINGS.md` L-2026-11-49…51.

| Item | State | Label |
|---|---|---|
| Creator workspace: text or idea → work document → cast → direction → audio → notes → exports | landing page of Studio; all earlier workspaces unchanged, Podcast labelled legacy | implemented · technically tested |
| Backend flow against fakes (coverage, growing book, memory, repair, recast, notes, beats, exports, no-assistant path) | 16 tests | tested |
| Test A: *Alice*, chapter I opening then chapter VII opening as a growing book | 0:48 + 2:51; cast kept, three new characters cast; speaker correction, direction note, recast and undo, restart, export — all through the UI | run once · measured · **not listened** |
| Test B: *The Bliss Protocol* from a three-sentence idea | 2:22; Picard on the saved clone as asked, two designed voices, a line split into three beats by a note, a retake, exports incl. video | run once · measured · **not listened** |
| Production speed | about 3× the audio length (careful mode); a fixed cost per batch on short lines | measured, one run · cause open (L-2026-11-50) |
| Expressive events (laugh, sob, whisper) | not producible in the Creator (served engines only); proposal in the harvest, section 6 | not implemented |

### What the owner has to do to see it

1. **Restart Studio** (`start-studio.bat`): the running Studio on port 7860 was started before the Creator existed;
   its page already shows the Creator in the rail and says "Restart Studio once to load it". The dev instance on
   port 7861 used for testing can be closed (it shares the backend).
2. Restarting the **backend** as well lets Creator takes carry `source: studio_creator` in History (until then they
   are stored as `studio_batch`; nothing else differs).
3. Open **Creator → Your works**: *Alice's Adventures in Wonderland* (two chapters, five cuts of chapter VII) and
   *The Bliss Protocol* (three cuts). Exports are in each work's `cuts/<part>/<cut>/exports` (the Export tab has
   "Open the folder"). Six voices designed for Alice and two for Bliss are saved voices now
   ("<Character> · <Work>"); delete them in Voices if they should not stay.

### Working context

- **Store:** `data/studio-creator/` (ignored by git, added to `scripts/backup-workspace.ps1`). About 60 MB after
  both productions. **No backup was run in this session** — run `pwsh -File scripts\backup-workspace.ps1` before
  the next larger change.
- **Assistant:** ChatGPT sign-in as before; the Creator adds an optional OpenAI-compatible API provider (key
  stored DPAPI-encrypted next to the ChatGPT credentials). The API path is unit-tested with a fake session only —
  **never run against a live provider**.
- **Dev loop:** `VOICEBOX_STUDIO_PORT=7861 VOICEBOX_STUDIO_INBROWSER=0 backend\venv-rocm714\Scripts\python.exe
  tools\studio\app.py` starts a second Studio that reuses the running backend; Python changes need a restart of
  that process, the page hot-reloads.
- **Drive G:** 12.8 GB free at the start of the session.

### Commands run

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests\test_studio_creator.py backend\tests\test_studio_lab_store.py backend\tests\test_studio_assist.py backend\tests\test_studio_helpers.py backend\tests\test_studio_api.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run   # 74 passed
backend\venv\Scripts\python.exe -m ruff check tools\studio\creator tools\studio\app.py backend\tests\test_studio_creator.py                  # clean
cd app; npm run typecheck; npm run test:studio-contracts                                                                                       # clean; 50 passed
```

### Not run / open

- **Listening.** Every quality statement is from transcripts, signal measures and server records.
- The broad backend suite; a CPU/non-ROCm smoke; a PyInstaller build; a production at 1280/900/700 px widths (the
  layout has breakpoints, they were not exercised); the video was rendered but not watched.
- The fast rendering mode (`graph` first pass with a strict words check) exists as a work setting and is untested
  on real audio.
- A full chapter (150+ passages), an interrupted job resumed after a companion restart on real audio (covered by
  tests against fakes only), retention of unused takes.
- The API-key provider against a live endpoint; MCP tools for the Creator.

### Risks

- The Creator designs and **keeps** voices automatically (each kept candidate is a saved voice on the server). A
  long book creates many; there is no clean-up of voices a work no longer uses.
- *The Bliss Protocol* uses the saved "Patrick Stewart" clone in a fictional scene because the task asked for it.
  The video carries an on-screen line; passing files on is the owner's decision. The server has no "real person"
  flag: the caster's restraint is a prompt rule, not an enforcement.
- The screen cannot hear a wrong emotion or a strange voice; a first production can contain takes that pass every
  check and still sound wrong.
- Assistant prompts send the work's text, character notes and directions to ChatGPT (or the configured API). No
  audio, no reference transcripts, no profile ids.
- `tools/studio/app.py` gained about 190 lines of routing in the handler closure; it follows the Lab pattern but
  the file keeps growing (ADR-0001 step 2 is unchanged).

### Decisions needed from the owner

1. **Listen** to both productions and say what is wrong — the harvest's next steps are ranked on the assumption
   that the first automatic pass is acceptable; that is unproven.
2. **Commit.** Nothing was committed. Suggested: one commit "Creator: first vertical slice (ADR-0009)" with code,
   tests and docs.
3. **Forced frames in the served engine** (unchanged from session 25, P1) — now also the gate for events in the
   Creator (harvest section 6).
4. Whether the designed test voices and the two works stay.

**Exact next action (needs no decision):** reproduce the per-batch fixed cost on short lines in the HTTP harness
(`backend/benchmarks/voice_design_http.py` conventions): 20 dialogue batches of four rows under 2 s, log generated
steps per batch against the longest row and the frame cap, one engine at a time (L-2026-11-50). It is the largest
cost a Creator user feels and it decides whether B8 or a shorter slack for short rows is the fix.

### Files

New: `tools/studio/creator/` (12 modules), `tools/studio/CREATOR.md`, `app/src/studio/CreatorPage.tsx`,
`app/src/studio/creator.ts`, `app/src/studio/creator.css`, `app/tests/creator-contracts.test.mjs`,
`backend/tests/test_studio_creator.py`, `backend/tests/fixtures/creator/alice_ch7_opening.txt`,
`docs/adr/0009-creator-work-documents-and-production.md`, `docs/creator/export-format.md`,
`docs/harvest/2026-11-25-creator-first-slice.md`.
Changed: `tools/studio/app.py` (Creator routes, file responses with Range), `app/src/studio/App.tsx` (rail, landing
page), `app/package.json` (contract test file), `backend/models.py` (one enum value), `scripts/backup-workspace.ps1`,
`AGENTS.md` = `CLAUDE.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `COMPATIBILITY-LEDGER.md`, `CHANGELOG.md`,
`Changelog_Fork.MD`, `tools/studio/HANDOFF.md`, this file.

---

## Previous state — Session 25 closed (2026-11-25): North-Star showcase finished, production harvest written

**Branch:** `research/unified-hybrid-expressive` (local commits only, not pushed). **No production inference path, no
checkpoint and no Studio product code was changed in session 25.** New code is research harness
(`backend/benchmarks/showcase_northstar*.py`, `take_screen.py`) and one standalone Studio export tool
(`tools/studio/audiogram.py`).

**Read first:** `docs/harvest/2026-11-25-north-star-production.md` — what the first complete production taught us
(method map per register, what failed and why, the history of the selection rule), eight product ideas as handoff
cards with first steps and success criteria, what a product environment must do differently, the evaluation
lessons, and the ranked next steps. Numbers: `LEARNINGS.md` L-2026-11-46…48. Script, methods and commands of the
production: `docs/research/showcase-achtzehn-sekunden.md`. The block below this one is the production log.

| Item | State | Label |
|---|---|---|
| Showcase "Achtzehn Sekunden" | final cut `final-v3/` (ours 2:03, stock 1:38, short 0:59), videos + `.srt` in `video-v3/`; the owner closed it ("sehr stark" overall; ours "stark", stock "ziemlich lahm, monoton") | heard |
| Method map for a clone (which method per register) | harvest 2.1 | heard per row, n = 1 |
| Acting by demonstration (a donor voice performs the line, re-voiced with two codebooks) | crying 4 / 5 / 5, in the piece; second take not clean | heard |
| Own reference in context while re-voicing (H69) | refuted at two codebooks; the spread between takes (0.17–0.73) is larger than the effect | measured, not listened |
| `take_screen.py` | the production's defect and word-error checks as a tested, engine-free module | implemented · 9 tests |
| `tools/studio/audiogram.py` | audio + cue sheet → captioned MP4 (short / landscape / square) + `.srt` | implemented · 7 tests · stills inspected, videos not watched by the agent |
| Stable take seeds | seeds follow the line's number, not its position | fixed |

### Working context

- **Artefacts (git-ignored, keep):** `backend/tests/results/expressive/ns25-showcase-20261124/` — `final/`,
  `final-v2/`, `final-v3/` (three immutable cuts), `video-v3/`, `wav/` (800 takes incl. 24 probe takes),
  `records.json`, `selection-v1.json`, `selection.json`, `overrides.json`, `assets.pt`, `donors/`. About 800 MB.
  **Drive G: has about 10 GB free** — the next GPU session should check before rendering.
- **Listening Lab:** `ns25-showcase-lines`, `ns25-showcase`, `ns25b-showcase-retakes` answered;
  `ns25c-showcase-final` (4 trials: split scream line vs in one piece, stammer, quieter underscore) and
  `s24d-events-and-accent` unanswered. All `ns25*` experiments are `publishable: false` (a real person's clone).
- **Heard-verdict takes** for a regression set and for the likelihood test: harvest section 6.
- **Verified backup after the harvest commit** (`scripts/backup-workspace.ps1 -IncludeBenchmarkAudio`, status VERIFIED,
  6.3 GB): `voicebox-backup_2026-11-25_004901_research-unified-hybrid-expressive_d6c34223f.zip` in the owner's backup
  folder. It contains the git bundle, user data, the Lab store and every take, cut and video of the showcase.
- Read all feedback of the production: `backend\venv\Scripts\python.exe -m backend.benchmarks.listening_digest --only ns25`.

### Commands run in the harvest

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.showcase_northstar render --version ours --lines L10   # probe variants only
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.showcase_northstar evaluate
backend\venv\Scripts\python.exe -m pytest backend\tests\test_take_screen.py backend\tests\test_studio_audiogram.py -q --basetemp backend\tests\.tmp-run
backend\venv\Scripts\python.exe -m ruff check backend\benchmarks\showcase_northstar.py backend\benchmarks\showcase_northstar_lab.py backend\benchmarks\showcase_northstar_video.py backend\benchmarks\showcase_northstar_score.py backend\benchmarks\take_screen.py tools\studio\audiogram.py
```

Results: 16 tests passed; Ruff clean; `selection.json` byte-identical before and after the refactoring to
`take_screen` (the stored word-error rates of all 776 takes are reproduced).

### Not run / open

- Backend suite, Studio typecheck and contract tests (no product code changed); no served-path measurement; no
  performance claim. `research_artifacts verify` re-run after the harvest: VERIFIED.
- Still open from sessions 23/24: Hybrid in-context cloning on the served path and the 30-request varied run,
  preview and streaming routes, the served A/B of `MIOPEN_FIND_MODE=2`, the unattributed served speed gap.
- No PyInstaller build with the new tool.

### Risks

- Everything heard is one listener, one or two takes per cell, one voice, one script.
- Acting by demonstration passed every automatic check on a take the owner rated naturalness 2: there is no screen
  for an unclean re-voiced take yet.
- The harness forces frames by patching `qwen-tts` 0.1.1 internals; a package upgrade needs a re-check.
- The pieces contain a cloned real voice in a fictional scene (spoken and on-screen disclosure); passing files on is
  the owner's decision.

### Decisions needed from the owner

1. **Forced frames in the served engine** (harvest idea D / priority P1): Hybrid in-context rows + prefix replay as an
   experimental engine capability. It is the one product step that turns whisper-by-example, own laughs and acting by
   demonstration into Studio features. A production inference path — needs your go-ahead.
2. **Production document with candidates and a retake round** in Podcast (idea C / P2) — Studio code.
3. Whether **acting by demonstration** becomes the research focus (R1) ahead of the bets of the knowledge harvest.
4. Small product steps if wanted: audiogram export for Podcast jobs (Q4), a `quality` block from `take_screen` on batch
   rows (Q5).

**Exact next action (needs no decision, harness and CPU only):** build the golden-verdict regression file from the Lab
feedback (take id → pass / fail / rank; harvest 5.3, priority Q2) with a test that runs `take_screen` and the showcase
score against it; then, in one GPU session, Q1 (four re-voicings × four performances × three registers on the four
saved test voices, picked by within-register identity — six to eight takes for the owner to hear) and Q3 (frame
likelihood on the three heard-defective takes listed in harvest section 6).

---

## Previous state — Session 25, production log (2026-11-24/25): the audio North-Star showcase "Achtzehn Sekunden", ours against stock Base

**Branch:** `research/unified-hybrid-expressive` (local commits only, not pushed). Research code only
(`backend/benchmarks/showcase_northstar.py`, `showcase_northstar_lab.py`); **no production inference path, no
checkpoint and no Studio code was changed.** Production sheet (idea, script, cast, methods per line, effort,
measures, limits): `docs/research/showcase-achtzehn-sekunden.md`. Findings: `LEARNINGS.md` L-2026-11-46.

**Round 3 (2026-11-25) — the owner rated `ns25b-showcase-retakes` (13 trials, verdict "promising"); the final cut is
`final-v3/`, videos `video-v3/`.** Chosen by his ratings (`showcase_northstar feedback` → `overrides.json`): crying =
acting by demonstration (heard 4 / 5 / 5, clearly the cloned speaker), scream = the head of a heard scream as example
(5 / 4 / 4, "actually the best"), the new laugh, the underscore "further in the background" (−44 dB). On his
suggestion the scream line is two takes: a stunned "Eine Minute?!" of its own (`L08a`, our version only) and the rest
of the scream take, cut at its pause (`overrides.json` → `trim`). Ratings table and what they mean: L-2026-11-47;
production sheet section "Round 3". `mix --music <file>` takes an external music file for the score variants.

- **Waiting in the Listening Lab:** `ns25c-showcase-final` (4 trials: the split scream line against the take in one
  piece, with and without a stammer, the final cut with and without the quieter underscore, one rating of the piece).
- **If "in one piece" wins:** remove `trim` from `overrides.json`, then `select`, `mix --final final-v3`, re-render the
  videos. **If the stammer wins:** set `"L08a"` in `overrides.json` → `ours` to the `icl_stammer` take named in the
  experiment.
- Not listened: the stunned opening take, the cut between the two takes, the underscore at its new level, the videos.

**Update, same night — round 2 after the owner's listening.** The owner answered `ns25-showcase-lines` (16 trials,
verdict "promising") and commented on retake material; details and causes: `LEARNINGS.md` L-2026-11-47, production
sheet section "Round 2". The table and notes below describe the first cut and are kept for the record.

| Round 2 | Result | Label |
|---|---|---|
| Heard | all nine line comparisons to our version; whisper by re-voiced reference 5 / 5 / 5 on the clone; own laugh "super" | heard, clear |
| Heard defects | crying take broken (4.8 s of noise after the forced sob — the rule had rewarded slowness); two-codebook sob weaker than "the crying we had"; shout "pleading, not screaming"; first words after the laugh "not him"; stock "Hahaha!" take broken; a re-voiced scream clip "convincing but unstable" | heard |
| Selection rule | defect checks (speech starts after a forced event, no long hole, no doubled pitch), identity of the first two seconds after a laugh, vocal effort for shouts; three over-reaching checks withdrawn after testing them against takes heard as good | implemented |
| Acting by demonstration | another voice performs the line by a heard recipe, the performance is re-voiced as the clone: 42 of 48 keep every word; crying identity 0.48 against ≤ 0.2 for every full-replay sob | measured · not listened |
| Second cut `final-v2/` | only L08, L10, L15 changed (stock: L10, L15); 376 candidates per version; text complete; **L08 and L10 are provisional** until the owner has chosen | implemented · not listened |
| Audiogram tool | `tools/studio/audiogram.py` + 6 tests: audio + cue sheet → captioned, audio-reactive MP4 (short, landscape, square); README section | implemented · tested · stills inspected |
| Underscore | optional synthesized pad as a separate mix variant; Gemini music returned no audio | implemented · not listened |

- **Waiting in the Listening Lab:** `ns25b-showcase-retakes` (13 trials: five scream and five crying candidates to rate
  against the reference, new laugh vs old, cut with vs without underscore, new cut vs stock).
- **After the owner rated:** `python -m backend.benchmarks.showcase_northstar feedback` (ratings → `overrides.json`), then
  `select`, `mix --final final-v2`, `lab --round 2 --final final-v2`, and
  `python -m backend.benchmarks.showcase_northstar_video --final final-v2 --mix ours_short --format short` (and
  `--mix ours_full --format landscape`).
- **Files:** first cut `final/` + `selection-v1.json` (unchanged), second cut `final-v2/`, videos `video-v2/`, donor
  performances `donors/`.
- **Incident:** a failed write emptied the still uncommitted `tools/studio/audiogram.py` once (an invalid `newline`
  argument truncates the file before raising); it was rewritten from the session's context and staged. New files are
  staged early since then.
- Tests run in round 2: `backend/tests/test_studio_audiogram.py` (6 passed); Ruff clean on the five showcase modules,
  the tool and the test. Not run: backend suite, Studio typecheck (no product code changed).

**Nothing of this session has been listened to.** All takes were chosen by one automatic rule.

| Item | Result | Label |
|---|---|---|
| Radio play, 21 lines, five figures; the Merz clone in five registers (composed, shouting, sobbing, laughing, whispering) | two finished versions, full (2:03 ours, 1:41 stock) and short cut (1:00 / 0:50), plus voices-only mixes | implemented · not listened |
| Stock comparison | unmodified Base 1.7B, official `generate_voice_clone` in full in-context mode, same references, text cues only, 236 candidates per version, same selection rule, same montage | implemented |
| Text | complete in every line of both cuts (ASR on the finished files) | measured |
| Whispering | ours voiced share 0.00 on all three whisper lines in the cut; stock 0.68–0.85; pool: re-voiced reference 15 of 16, stock 0 of 64 | measured with a listening-checked criterion |
| Laughing, sobbing | forced events audible as onsets 45 of 48; stock 2 of 48; laughter classifier 0.47 / 0.18 against 0.02 / 0.006 | measured · crying quality unheard |
| Shouting | no measured advantage (F0 246 Hz ours, 249 Hz stock) | measured |
| Clone identity over the candidate pool (composed lines) | Hybrid in context 0.80, Hybrid vector 0.72, Base in context 0.50 | measured (encoder, neutral speech only) |
| New technique | stacked reference: original reference followed by an expressive take of the same voice | measured (n = 4 per cell) · unheard |

### Working context

- **Waiting in Studio → Research → Listening Lab** (both `publishable: false`, a real person's clone):
  `ns25-showcase` (4 trials: full piece and short cut blind against stock, one rating each) and
  `ns25-showcase-lines` (16 trials: nine lines ours against stock, "is it still him" for the four strong
  registers with the reference, three method alternatives). `s24d-events-and-accent` is still unanswered.
- **Run folder** (ignored): `backend/tests/results/expressive/ns25-showcase-20261124/` — finished files in
  `final/`, every candidate in `wav/` with `records.json`, picks in `selection.json`, assets in `assets.json`.
- **Replacing a take after listening:** write `overrides.json` into the run folder
  (`{"ours": {"L08": "<record id>"}}`), then `select`, `mix`, `lab`, `report`.
- The selection rule was revised twice after looking at the numbers and before any mix; both times for both
  versions (production sheet, "Effort").
- L03 is rendered but not in the cuts (length).
- Checkpoints and artefacts were not touched; `research_artifacts verify` was not re-run this session.

### Commands run

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.showcase_northstar assets
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.showcase_northstar render --version ours    # then --lines L11
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.showcase_northstar render --version stock   # then --lines L11 --redo
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.showcase_northstar evaluate                 # then select, mix, lab, report
backend\venv\Scripts\python.exe -m ruff check backend\benchmarks\showcase_northstar.py backend\benchmarks\showcase_northstar_lab.py
```

Ruff clean on both modules. The Lab experiments were read back through the companion
(`/studio-control/lab/experiments/ns25-showcase`, audio route 200 for pieces, line takes and the reference).

### Not run / open

- Listening. No backend suite, no Studio typecheck or contract tests (no product code changed), no served-path
  measurement, no performance claim.
- A mood-matched second stock reference per figure was not built (every VoiceDesign take is a new speaker).
- MP3 copies for sharing were not made.

### Risks

- The automatic rule cannot hear artefacts, a wrong emotion, or whether the clone is still recognisable while
  whispering (encoder identity is meaningless there). Individual lines of our version may be worse by ear than
  their numbers; the line experiment and `overrides.json` exist for that.
- The two-codebook sob in the piece is unheard as crying (the open `s24d` question).
- The pieces contain the cloned voice of a real person in a fictional scene. They carry a spoken disclosure and
  are for local listening; passing files on is the owner's decision.
- Drive G: is nearly full (11 GB free at the start of the session; the run folders are about 180 MB).

**Exact next action:** listen to `ns25c-showcase-final` (4 trials, about five minutes). With that the showcase is
closed, and the product questions it was meant to settle can be decided on heard evidence: (1) **acting by
demonstration** produced the only crying that is both natural and clearly the cloned speaker — make it the next
research focus (M1: several donor performances per line, an automatic screen for the takes that are not clean,
then the owner's own voice as the donor); (2) event prefixes, delivery by example and stacked references as
experimental Voice Lab methods; (3) Hybrid in-context cloning in the served engine; (4) the audiogram tool as a
Studio export for Podcast jobs (they already hold speaker, text, order and pauses). Each of 2–4 is a product
integration and needs the owner's go-ahead.

---

## Previous state — Session 24 (2026-11-24): crying robust, the codebook split, events anywhere, age and accent at the listener's limit

**Branch:** `research/unified-hybrid-expressive` (local commits only, not pushed). Research code in
`backend/benchmarks/`; **no production inference path was changed.** Product-side changes of this session:
Listening Lab events record the displayed A/B sides; Voice Lab session experiments keep their identity
reference (`tools/studio/lab_store.py`). Evidence: `LEARNINGS.md` L-2026-11-33…45. Harvest with reconciliation,
hypothesis register and capability map: `docs/harvest/2026-11-24-session-24.md` (sections 7 and 8 = afternoon
and evening). **Read next:** `docs/harvest/2026-11-24-knowledge-and-bets.md` — the working model of the model,
undocumented technical knowledge, failed approaches with causes, the evaluation and strategy reflection, and the
ranked research bets (B1–B7, M1–M6) with the consolidated hypothesis register.

"Heard" = judged by the owner in the Listening Lab: one listener, 1–2 takes per cell. The owner states that
age, dialect and identity are at the limit of what he can judge — tendencies there, not measurements.

| Item | Result | Label |
|---|---|---|
| **Crying** (sob prefix + sad direction) | 4 voices, 4 texts, 3 seeds: 12 of 12 with expressiveness ≥ 4 in the robustness round ("definitely build on it") | heard, clear |
| Crying on the female voice | the male prefix turns her male (identity 1 twice; gender axis: 5 of 6 takes flipped) | heard + measured |
| **Two-codebook replay** | the speaker sits in residual codebooks 2–7; replaying only the first two keeps the event and the voice: female 6 of 6, identity as in ordinary takes | measured · crying quality not heard |
| Events inside a sentence | own-voice laugh or sob inserted at a pause: text complete in 14 of 16, laugh score raised in 8 of 8 | measured · not heard |
| Laugh at the start | own-voice prefix 4/4, identity 5/5/4/5 | heard |
| Age | one step older heard in 3 of 4; 65 vs 80 not orderable by ear; "very old" = vector move + direction | heard: tendency / inconclusive |
| Age regressor from real speakers | matches the owner's three free age guesses and 7 of 9 earlier verdicts | measured, not verifiable further by ear |
| Accent | clones of dialect speakers carry it (11 of 13, scale not specific); in-context beats vector only for the two strongest accents | heard: tendency |
| Own voice with an accent | plain in-context reference gives the reference's voice; re-voiced reference: no clear effect | measured: refuted / inconclusive |
| Audio-event classifier | whispering and breathy laughs; deaf to giggles and sobs | tested against verdicts |
| What VoiceDesign realises of a brief | gender, pitch, "about eighty", some moods; not timbre words or fine age | measured |
| Delivery by example in the own voice | re-voiced whispering reference: 7 of 8 voiceless takes where the instruction gets 0 of 16 | measured with a listening-checked criterion · not heard |
| Eleven v4 order | **version 4: nothing to generate now**; one conditional block of 14 clips | written |

### Working context

- **Waiting in Studio → Research → Listening Lab:** `s24d-events-and-accent` (15 trials: is the two-codebook
  crying still crying and still Emma; laugh and sob inside a sentence; four accent takes where "same" is an
  expected answer). `s24c-classifier-finds` (6) was never visible: its trial ids contained "+" and ".", and the
  store silently ignores such a manifest. Rebuilt with valid ids; optional.
- Rebuild without touching answered experiments: `python -m backend.benchmarks.research_experiments_s24 --server ""
  --skip s24-laughter s24-capability-census s24b-own-laugh-and-sob s24-age-dial s24c-real-age-steps
  s24c-accent-clones s24c-crying-robust s24c-classifier-finds`.
- **New harness capability:** `research_lab.Control(prefix=…, prefix_books=k)` — `k` codebooks of a prefix are
  replayed, the rest is sampled for the row's speaker; `prefix_books` may be per frame (replayed take frames at
  16, an inserted event at 2). Default 16 = exact replay as before.
- **Downloads** (evaluation only, user-level Hugging Face cache, pinned in `docs/research/model-artifacts.json`):
  AST AudioSet classifier; Common Voice German 22.0 (three archives, community mirror).
- **Runs** (ignored): `x24-transfer-20261124` (ladder, events, insertion, accent replication), `x24-laughter-20261124`
  (prefixes, `cry2-*`), `x24-real-speakers-20261124`, `x24-events-20261124`, `x24-capabilities-20261124`,
  `x24-census-20261124`.
- **Checkpoints and artefacts verified unchanged** (`research_artifacts verify`: VERIFIED).
- Read all feedback: `backend\venv\Scripts\python.exe -m backend.benchmarks.listening_digest --out digest.md`.

### Corrected assumptions

- "A foreign prefix only drags the delivery": it can replace the speaker, because codebooks 2–7 of the prefix
  carry the donor's voice (L-2026-11-44).
- "An event must be mined from the voice itself": a donor's event works when only two codebooks are replayed
  (measured).
- "A vector cannot carry an accent": it carries less of a strong accent; by ear the gap to an in-context clone is
  small (L-2026-11-43).
- "The accent meter shows that in-context clones carry much more accent": by ear mostly ties — the meter also
  hears room and microphone.
- "More age steps can be validated by listening": not with this listener; ten estimated years are not orderable.
- "Crying needs external positives" / "the age score measures age" / "a classifier hears what the owner hears":
  see L-2026-11-39…41.

### Commands run (evening)

```powershell
backend\venv\Scripts\python.exe -m backend.benchmarks.listening_digest --only s24c --out <file>
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.transfer_probe convert        # ladder 1/2/4/8/16
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.transfer_probe events --event-voices emma jakob old markus
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.transfer_probe insert         # then accent, accent2
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.transfer_probe evaluate
backend\venv\Scripts\python.exe -m backend.benchmarks.research_experiments_s24 --server "" --skip <answered>
backend\venv\Scripts\python.exe -m backend.benchmarks.research_artifacts verify
```

Earlier commands of the session: `Changelog_Fork.MD` (Session 24). Ruff clean on the new and touched modules.
No Studio or backend product code changed since the morning (lab-store tests 11 passed, Studio typecheck and
44 contract tests passed then).

### Not run / open

- Listening of `s24d-events-and-accent`.
- Several event variants per voice (H53), intelligible re-voicing of whole utterances (H54), steering without
  level loss (H49); closed-loop age dose (H44) is parked.
- Event placement uses the quietest frame near a comma; a wrong place costs words (2 of 16).
- Still open from session 23: Hybrid ICL on the served path + the 30-request varied run, preview and streaming
  routes, served A/B of `MIOPEN_FIND_MODE=2`, the unattributed served speed gap (L-2026-11-27).
- No PyInstaller build, no served-path measurement, no performance claim in this session.

### Risks

- The machine froze and was restarted at 15:55 while two GPU processes ran at once (IOMMU error in the system
  log); unattributed. All later GPU jobs ran one at a time. One research process hung at exit after an exception
  and had to be stopped.
- The gender axis stands in for "is this still the same person" on three agreeing cases only.
- Whether two-codebook crying is still crying is unheard; the onset rule only says an event is there.
- Accent and age conclusions are tendencies of one listener at his limit; the accent meter is noisy on
  synthetic speech (0.05–0.7 without any reference).
- Reference clips of Common Voice contributors are real people's voices: local research listening only.
- Drive G: is nearly full.

### Decisions needed from the owner

1. After `s24d`: whether event building blocks (start and inside a sentence, any voice, two-codebook replay)
   should become a **product feature** — a production integration, so it needs your go-ahead.
2. Whether the **Hybrid ICL** path should be built into the served engine (listening gate passed in session 23).
3. Eleven v4: nothing is ordered. The conditional block (14 clips) is only worth generating if the inserted
   laughs do not give you "laughing while speaking".

**How we evaluate from here on** (knowledge harvest, section 6): ask for presence, not degree; every listening
round carries two blind repeats and one control; report clear / tendency / inconclusive; a measure validated
once against clear verdicts stands in afterwards (voicing, gender axis, WER, onset rule); reversible features
whose failure is audible in use go into the Voice Lab as experimental methods after the first positive signal;
training runs, served defaults and performance claims keep the controlled gate.

**Exact next action:** listen to `s24d-events-and-accent`. If the two-codebook crying is still crying and Emma
stays Emma: (1) make two codebooks the default for foreign donors, (2) harvest three to five sob and laugh
variants per event (H53) so takes do not start identically, (3) propose the recipe field (`event`, `position`)
and the placement rule for the Hybrid row path. If the mid-sentence events break the sentence: place them only at
sentence boundaries (two rows joined) instead of inside one row. Independent of that verdict, the two cheapest
bets of the knowledge harvest are B1 (delivery by example with crying and laughing references, four codebooks
for donors that lose their mode) and B3 (frame likelihood as an artefact detector on the takes already flagged
as defective) — both need no listening to start. The owner plans the audio North-Star showcase next: use it as
the integrated test (level across rows, repeated events, voice drift).

---

## Previous state — Session 23 (2026-11-23): one engine, sampling control, expressivity, text→vector, 0.6B, MCP

**Branch:** `research/unified-hybrid-expressive` (local commits only, not pushed), cut from
tag `baseline/pre-research-2026-11-23` on `feature/voicedesign-studio` (the owner's untracked
`start-studio-quick.bat` was committed there first). Research code lives in
`backend/benchmarks/`; **no production inference path was changed.** Production-side changes
are limited to the MCP surface (`backend/mcp_server/`), two new engine guides and one updated
guide. Decision: [ADR-0008](docs/adr/0008-research-model-variants.md). Evidence:
`LEARNINGS.md` L-2026-11-27…32. Harvest with ranked directions:
`docs/harvest/2026-11-23-session-23.md`.

Everything below is an automated measurement unless it says "listened". **Nothing of this
session has been listened to yet.**

| Item | Result | Label |
|---|---|---|
| Hybrid as the only engine (H25) | design on par with VoiceDesign (gender 12/12, WER 0), direction 0.72 vs 0.74 identity, "same voice, but older" 0.76 vs 0.37, same speed, 4 GB | measured (probe) · not listened |
| ICL cloning without Base (H19) | CustomVoice 0.78 / Hybrid 0.80 identity vs Base 0.73 on four voices | measured (probe, n = 4) · not listened |
| Served session Hybrid vs VoiceDesign + CustomVoice | 99 s vs 237 s (graph: 69 s vs 172 s), 4.3 vs 8.5 GB | measured on the served path, one run per set |
| 2-second previews (H21) | 8 candidates in 1.9 s (graph), exact continuation by prefix replay | measured (probe) |
| Streaming (H18) | first audio ≈ 225 ms, real-time factor 0.68, 0 underruns in the harness (graph CodePredictor) | measured (probe) · seams not listened |
| Codec cold starts | first decode ≈ 12.5 s; new shapes up to 5 s, ≤ 0.4 s with `MIOPEN_FIND_MODE=2` | measured (standalone, one run per mode) |
| Guidance (H30/H31) | speaker guidance refuted; instruction guidance weak | measured (n = 2–4) |
| Whisper for cloned voices | instruction 0/8 → steering 6/8, speaker-space axis 4/8 on held-out male voices; LoRA/offset from 12 pairs: nothing | measured (probe, automated criterion) · not listened |
| qwen-tts 0.1.1 fine-tuning loss | CodePredictor labels shifted by one codebook; `research_train.teacher_force` aligns them | verified |
| Description → speaker vector (H23) | predicted vectors render with described gender 16/16 and pitch order; pace needs the brief | measured (probe) · not listened |
| 0.6B | same eager speed as 1.7B, half the memory; design distilled from the 1.7B teacher: gender 26/32 → 31/32 | measured (probe) · not listened |
| MCP discoverability | fresh agent: "a TTS/STT utility", recipes unguessable → after the change it planned every task in three calls; playbook examples run end to end through MCP | implemented · tested · verified live |
| Reference-sample order for the owner | `docs/research/expressive-reference-spec.md` (94 clips, ≈ 9.8 min) | written |

### Working context

- **Listening experiments are waiting in Studio → Research → Listening Lab** (built by
  `backend.benchmarks.research_experiments_s23`): `s23-hybrid-one-engine` (21 trials),
  `s23-faithful-without-base` (12), `s23-whisper-unlocked` (16), `s23-vector-from-description` (16),
  `s23-design-in-06b` (10), `s23-streaming-seams` (2). The 2026-11-15 experiments are still unanswered too.
- **The backend was restarted twice** through the companion to load the new MCP surface
  (`POST /studio-control/restart`). MCP clients must reconnect to see the new tool schemas; one
  client kept stale descriptions of existing tools across a restart.
- **Downloaded this session (official Qwen repos, via the app's model download):**
  `qwen-tts-0.6B` and `qwen-custom-voice-0.6B` (2.4 GB each) into `data/models`.
- **Research harness:** `backend/benchmarks/research_lab.py` (loading, in-memory weight recipes,
  `Control` for guidance / prefix replay / frame taps, `Scorer` with a *fixed* centre, in-process
  Whisper, `Run`) and `research_train.py` (teacher forcing, LoRA, slot offset, steering). Probes:
  `unified_probe`, `control_probe`, `expressive_probe`, `text_to_vector_probe`, `distill_probe`,
  `served_unified`, `codec_cold_probe`, `mcp_playbook_e2e`. Runs under
  `backend/tests/results/expressive/{u23,c23,x23,v23,d23}-*` (ignored), logs in `…/logs/`.
- **Model artefacts** are pinned in `docs/research/model-artifacts.json`
  (`python -m backend.benchmarks.research_artifacts snapshot|verify`). The Hybrid is not a file:
  CustomVoice + `merge_toward(VoiceDesign, t = 0.3)` at load; both checkpoints are pinned by
  revision and SHA-256.
- **Identity numbers of this session use a fixed population centre** (243-take probe space); they
  are not comparable digit for digit with L-2026-11-23/25, which centred per run.
- **Test data:** the served runs and the MCP end-to-end script delete their drafts, takes and the
  kept test voice. One aborted served run left a draft that was removed by hand; the library
  should contain no `H25 …` or `MCP playbook check …` entries.
- Unchanged from Session 22: services, ports, test profiles, assistant sign-in (see below).

### Corrected assumptions

- "Three engines for three jobs": the fine-tuned checkpoints still clone by ICL, and one merged
  model renders every Qwen workflow in the probe.
- "The 0.6B model is the fast one": on this stack it is the *small* one; eager speed is equal.
- "0.6B has no instruction control": it follows the gender of a description without a speaker row.
- "Whisper does not work on clones": it exists in roughly 1 take of 20 and can be steered.
- "A falling loss means training works": the library loss was misaligned; check a loss against a
  hand-computed value on the model's own sample first.
- "Streaming needs new kernels": the production graph CodePredictor is already fast enough.
- H21 needed seed determinism across batch shapes: prefix replay makes that unnecessary.

### Commands run

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.unified_probe render --engine vd|cv|base|hybrid|tri
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.unified_probe evaluate
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.control_probe cfg|preview|stream|streamdemo --engine hybrid [--predictor graph|full-graph]
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.codec_cold_probe            # also with MIOPEN_FIND_MODE=2 and 3
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe pairs --expression whisper --attempts 3 --texts 6 --sampled-voices 8
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe steer --expression whisper --plan wide|single|window
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_probe offset|lora --expression whisper --suffix fixed
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.text_to_vector_probe dataset --briefs 480   # then fit, render, evaluate
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.distill_probe facts                         # then train --steps 1500 --suffix fixed, evaluate
backend\venv\Scripts\python.exe -m backend.benchmarks.served_unified --sets hybrid split hybrid-graph split-graph
backend\venv\Scripts\python.exe -m backend.benchmarks.mcp_playbook_e2e
backend\venv\Scripts\python.exe -m backend.benchmarks.research_experiments_s23
backend\venv\Scripts\python.exe -m backend.benchmarks.research_artifacts snapshot
backend\venv\Scripts\python.exe -m pytest backend\tests -q --ignore=backend\tests\test_all_models_e2e.py --ignore=backend\tests\test_profile_duplicate_names.py --ignore=backend\tests\results
backend\venv\Scripts\python.exe -m ruff check backend\benchmarks backend\mcp_server\tools.py
```

Results: full backend suite 326 passed / 7 skipped / 2 pre-existing environment failures
(`test_amd_gpu_detect::test_no_amd_via_wmi`, `test_progress::test_hf_progress_tracker`) before the
last MCP additions; the focused MCP/guide tests were re-run after them (green). Ruff clean on all
new modules and `mcp_server/tools.py`.

### Not run / open

- Owner listening of the six `s23-*` experiments (and the seven older ones).
- The 30-request varied production run (three length buckets) for Hybrid design, Hybrid direct and
  Hybrid ICL; nothing here is a production performance claim.
- Hybrid ICL exists only in the harness; the served Hybrid engine has no ICL row type.
- Served A/B of `MIOPEN_FIND_MODE=2` and of a decode warm-up at model load.
- Preview and streaming routes (measured mechanisms, no served route, no Studio UI).
- A fresh agent rendering end to end on its own (planning was tested with a fresh agent; rendering
  through MCP was scripted).
- Studio typecheck/contract tests were not run: no Studio code changed.
- PyInstaller build with the new guides/tools; the stdio MCP shim with the new tools.
- Other open-weight teachers (Ming-3.0-tts, CosyVoice 3, Chatterbox Turbo, Maya1) were surveyed,
  not downloaded or tested.

### Risks

- All quality statements are encoder/ASR/voicing estimates. The encoder is the same family that
  conditions the model (optimistic for identity) and is meaningless for voiceless speech.
- The served speed gap between VoiceDesign/CustomVoice (upstream) and the Hybrid is reproduced but
  unattributed (L-2026-11-27); it may hide a defect in the served upstream batch path of the
  specialised engines.
- Steering has a narrow working range (weight 1, one layer); weight 2 produces runaways. The frame
  cap bounds them.
- The research harness patches qwen-tts 0.1.1 internals (ledger 2026-11-23); a package upgrade
  needs a re-check, including the loss alignment.
- The MCP surface grew (14 tools); descriptions are long. Clients that truncate descriptions lose
  the recipe examples — the playbook guide carries them too.

**Exact next action:** generate the reference clips ordered in
`docs/research/expressive-reference-spec.md` (at least the minimal set: block A with texts A1, A2,
A4 for both voices) and drop them with `manifest.csv` into
`data/research/expressive-reference/batch-01/`; then run
`expressive_probe ingest --folder …` (codec gate + pairs) followed by `steer --plan window` and the
speaker-space axis per expression. In parallel, without waiting for the clips: listen to
`s23-hybrid-one-engine` and `s23-whisper-unlocked` in the Listening Lab — their verdicts decide
whether the Hybrid becomes the Lab's default engine and whether steering/axes get a product path.

---

## Previous state — Session 22 (2026-11-15): Voice Lab (Designer Beta) + Listening Lab

### Update after first owner contact (same day, evening)

Owner feedback → fixes and redesign (harvest: `docs/harvest/2026-11-15-session-22.md`):

| Item | State |
|---|---|
| "Not found" / lost sessions | root cause: hot-reloaded page + **stale companion**; fixed with `/lab/version` handshake + restart banner, browser draft mirror with auto-sync, **recovery from History**. Owner's 3 sessions restored (`vl-706c97da2474`, `vl-159507eee738`, `vl-02f22e23087a`) |
| Session reopening | session switcher in the header + "Your sessions" list |
| Entry modes | rebuilt as intents with "what reaches the model": cast from description · discover in that direction (description → gender/age region + script) · evolve a saved voice; Hybrid moved to a Lab flag |
| Lab flags (owner idea) | "Description EN vs 中文" and "VoiceDesign vs Hybrid": one candidate rendered twice (same seed/script), pair vote → blind A/B trials + method evidence. Browser-verified with ChatGPT Chinese twins (`vl-0fd3ce7b0683`) |
| Methods | palette grouped by intent with plain hints; new **Relatives** (sample around a voice, server `sample.around`); "Change something…" takes only the change |
| Experiments run | H4 EN vs ZH briefs (served, 8 takes, experiment `h4-brief-language-20261115-2206`); sibling distance calibration (L-2026-11-25); H20 vector feedback (weak, experiment `h20-vector-feedback`, priority 3) |
| Tests | backend focused 78 passed; Studio 43 contracts, typecheck |

**Restart your Studio now** (the running companion is stale; the page tells you).
After many new German-described takes, relearn the speaker space (compound
labels fixed: Gastwirt, Wirtin). QA sessions created: `vl-0fd3ce7b0683`
(Augsburger Wirtin, EN/中文 pairs, no votes), Discover "Gastwirt" session,
"Emma … variations" (saved-voice entry) — keep or delete as you like.

**Branch:** `feature/voicedesign-studio` (local commits only, not pushed).
Decision: [ADR-0007](docs/adr/0007-voice-lab-and-listening-lab.md). Reference:
[`tools/studio/LAB.md`](tools/studio/LAB.md). Evidence: `LEARNINGS.md` L-2026-11-24.

| Item | State |
|---|---|
| Voice recipes on batch rows + `generations.conditioning` (vector + trace stored) | implemented, tested, **run on ROCm** |
| Learned speaker space (own voices), `/voices/space`, `/voices/analysis`, `/voices/similarity` | implemented, tested, **run on ROCm** (218 vectors, axes age/gender, 54.5 s first fit) |
| VoiceDesign identity anchor (H8) | implemented, tested, run on ROCm; **not listened** |
| `qwen_hybrid` engine (CV→VD merge t = 0.3) | implemented, tested, run on ROCm (403 tensors merged; design + direct); **not listened**, experimental |
| MCP `lab_takes`, `voice_analysis`, `speaker_space` | implemented, **verified live** (agent rendered 6 takes) |
| Studio Lab store (companion) `/studio-control/lab/*`, `data/studio-lab` | implemented, tested, verified over HTTP + browser |
| Voice Lab workspace | implemented; **browser-verified on the real server**: ChatGPT casting (4 takes), wish "younger" → director plan (nudge + anchored + re-describe) → 3 takes, shortlist, reload/resume, blind comparison, mobile width |
| Listening Lab (Research) | implemented; browser-verified incl. keyboard A/B, change of mind, rating, results, report zip (on a QA experiment, removed afterwards) |
| Probe experiments for listening | 7 experiments / 50 trials: hybrid merge (H10B), anchored redesign (H8), discover (H12), axes (H7), directed HQ identity, draft speed (H1c), anchored sampling (H13) |
| Tests | backend: 18 speaker-space + 9 Lab-store tests + related suites green; Studio: 39 contracts, typecheck, Vite build. Full backend suite: 319 passed / 7 skipped / 2 pre-existing environment failures (`test_amd_gpu_detect::test_no_amd_via_wmi`, `test_progress::test_hf_progress_tracker`) |

### Working context

- **Restart your Studio** (`start-studio.bat`) to get the new companion (Lab
  routes). The backend was already restarted gracefully through the companion
  at 21:48 and carries the new routes/DB column. QA used a second Studio on
  `http://127.0.0.1:7861`; it was stopped at the end of the session.
- **Owner data created by QA:** Voice Lab session `vl-29afae7e4c64` ("Kosmos aus
  der Werkstatt", the owner's example idea: 4 cast takes + 3 "younger" takes)
  and the blind comparison `lab-compare-29afae7e4c-202611152059` (no answers) —
  kept for the owner to use. MCP test draft `5a567791` "Voice Lab · agent · Voice
  Lab QA …" with 6 takes (CustomVoice/anchor/Hybrid) — delete on request.
  No feedback was recorded in the owner's experiments.
- Speaker-space cache: `%APPDATA%\sh.voicebox.app\cache\speaker_space` (derived).
  Rebuild after many new design takes (`POST /voices/space/rebuild` or the
  refresh button in the Lab header).

### Corrected assumptions / facts

- `/tasks/active` does not list tensor-batch rows; Studio's activity dock uses
  history status. A cast round looked "stuck" only because three 1.7B models
  were briefly co-resident (L-2026-11-16 effect); it finished at 50 ms/frame.
- Labels from descriptions are skewed in this library (25 female vs 170 male).

### Commands run

```powershell
backendenv\Scripts\python.exe -m pytest backend	ests	est_speaker_space.py backend	ests	est_studio_lab_store.py backend	ests	est_voice_design.py backend	ests	est_expressive_voice.py backend	ests	est_studio_api.py backend	ests	est_agent_voice_tools.py backend	ests	est_tts_model_residency.py backend	ests	est_mcp_speak.py backend	ests	est_voice_prompt_cache.py backend	ests	est_runtime_hygiene.py backend	ests	est_studio_helpers.py -q
backendenv\Scripts\python.exe -m ruff check backend\services\speaker_space.py backend
outesoices.py backendackends\qwen_hybrid_backend.py tools\studio
backendenv\Scripts\python.exe -m backend.benchmarks.research_experiments
cd app; npm run typecheck; npm run test:studio-contracts; npx vite build --outDir ..ackend	ests\.tmp-lab-build
```

### Not run / open

- Owner listening of the seven experiments (everything experimental waits on it).
- Performance qualification of recipe/hybrid paths (single served runs only).
- PyInstaller build with the new modules.
- Podcast per-speaker delivery (open since 2026-11-14).

### Risks

- Experimental methods may sound worse than their automated estimates; the UI
  labels them, but users can still keep such a take (Whisper check applies).
- The gender axis rests on 25 female labelled takes; flip warnings are estimates.
- Hybrid merge reads 3.4 GB of VoiceDesign weights at load and adds a third
  resident 1.7B model; on 16 GB the headroom rule unloads one model.
- `qwen-tts` private helpers (0.1.1) now also drive anchored VoiceDesign.

**Exact next action:** restart Studio, open Research → Listening Lab and listen
to `hypE-merge-hybrid` and `hypD-anchored-redesign` (the two highest
priorities, 18 trials, ≈ 15 min) and record a verdict for each; the verdicts
decide whether the next session builds the Hybrid engine into the default
Design → Direct journey or invests in the anchored "same person, but…" path.
In parallel (no listening needed) the next session can start bet 1 of the
harvest: 2-second previews (H21: seed determinism across batch shapes).

---

## Previous state — Session 21 (2026-11-14/15): expressive voices, voice discovery, agent contract

**Branch:** `feature/voicedesign-studio` (local commits only, not pushed).
`AGENTS.md`/`CLAUDE.md` were rewritten around the product North Star; read
them first. Evidence: `LEARNINGS.md` L-2026-11-09…14. Decisions: ADR-0005
(one identity, faithful/directed renderings), ADR-0006 (engine guides).

| Item | State |
|---|---|
| Agent contract (`AGENTS.md` = `CLAUDE.md`) | rewritten; old ROCm research state moved verbatim to `ROADMAP-STATUS.md` |
| CustomVoice on the shared Qwen core | implemented, unit-tested, **runs on ROCm via the real server** |
| Directed clones (cloned profile → speaker vector → CustomVoice + direction) | implemented; **measured on ROCm** (100 % rank-1 identity, WER ≤ 0.09, directions audible except whisper/German); owner: "works very well in many cases" (weak clone excepted); identity of HQ clones not yet listened |
| Standalone Base speaker encoder | implemented; parity with full Base = cosine 1.000 |
| Runaway guard (text-length `max_new_tokens`) | implemented for all Qwen engines; observed capping a real runaway (49 s instead of >14 min) |
| Engine guides + `/engines/guides` + MCP `voice_guide`/`design_voices`/`keep_voice`/`generation_status`/`speak(instruct)` | implemented, tested, MCP tools listed and `voice_guide` called live |
| Studio: Create/Batch Faithful–Directed, direction presets, "Suggest for this text" | implemented; browser-verified incl. live ChatGPT suggestions and a directed render |
| Studio Design: voice ideas, variation/range/style controls, regenerate description/script, "More like this", duration meter | implemented; ideas browser-verified with live ChatGPT; render path covered by contract tests |
| Studio Voices: "Try deliveries" | implemented; **browser-verified** on the real server (faithful + 3 directions) |
| Studio Design "Surprise me" (grounded/playful/absurd, persona-first) | implemented; browser-verified with live ChatGPT; offline spark path contract-tested |
| Probe listening pages | download per sample with descriptive names; real downloads only via `python -m backend.benchmarks.listen_page --serve` (loopback :8765) |
| Instruct limit 500 → 2,000 (Studio 1,500) | implemented on measured evidence |
| Hypothesis B (blend/bake) | research tooling + measurement; **not productized** |
| Sign in with ChatGPT | **verified end to end** (gpt-6.1-sol) |
| Windows scheduling (1 ms timer, no EcoQoS) | implemented; **measured on ROCm**: served scalar Qwen 1.7–2.8× faster (CustomVoice 310→145, directed 420→147, faithful 255→148 ms/frame) |
| Model unload leak | fixed (`gc.collect()`): unloaded VoiceDesign 4,363 MB → 152 MB allocated |
| MCP agent flow | **verified live**: voice_guide → design_voices → generation_status → keep_voice created a saved voice with provenance |
| Studio browser QA | Design ideas + render + More like this, Create directed + Suggest, Voices Try deliveries all exercised on the real server |
| Tests | backend 287 passed / 7 skipped / 2 pre-existing environment failures (last full run before the runtime fixes; focused suites after); Studio 30 contract tests, typecheck, Vite build |

### Research continuation 2026-11-15 (hypotheses H1–H18)

Research only; no production path changed (probe scripts in
`backend/benchmarks/{hypotheses_probe,weight_delta_probe,gender_axis_probe}.py`).
Full log, status board and ranked recommendation:
`docs/harvest/2026-11-15-session-21.md` §11–13. Verified findings:
`LEARNINGS.md` L-2026-11-20…23.

| Result | Label |
|---|---|
| CV/VD are full, correlated fine-tunes of Base (no low-rank deltas) | verified |
| Gender axis flags flipped design takes; identity fixed within 2 s | verified |
| 12 codebooks + mean fill ≈ −16…−23 %/frame, WER 0, identity 0.77 vs 0.83 | timing verified, quality observed |
| VoiceDesign accepts speaker vectors (identity-anchored redesign) | observed |
| CV↔VD weight merge (t ≈ 0.3) designs from text and directs vectors | observed — most promising |
| Sampled vectors = new intelligible voices; age/gender axes work | observed |
| Vector norm/blend tricks; accent removal by instruction; low-rank deltas | refuted |

Listening pages (viewer `http://127.0.0.1:8765/index.html`): `hypE-20261115`,
`hypD-20261115` are the priority.

### Working context (implicit facts a new session would miss)

- **Services:** Studio `http://127.0.0.1:7860/studio.html` (Vite + companion,
  started by `python tools/studio/app.py` or the owner's `start-studio*.bat`);
  Voicebox server `:17493`. Restart the backend gracefully through the
  companion: `POST http://127.0.0.1:7860/studio-control/restart` (the Vite
  proxy injects the token). Backend log: `%TEMP%\voicebox-studio-backend-*.log`.
  After a server restart MCP clients must reconnect to see changed tool schemas.
- **Assistant:** the owner's ChatGPT account is signed in through the
  companion (`/studio-control/assist/complete`); one 3-idea request ≈ 32 s and
  counts against the owner's plan window — use sparingly in tests.
- **Data:** user data in `%APPDATA%\sh.voicebox.app` (SQLite + profile audio);
  models in `data/models` (standalone probes need `HF_HUB_CACHE=data/models`).
- **Standalone GPU probes:** unload server models first
  (`POST /models/{name}/unload` for `qwen-tts-1.7B`, `qwen-custom-voice-1.7B`,
  `qwen-voice-design-1.7B`, `whisper-small`); never run evaluation (server
  Whisper) while a timed probe runs; cap frames (`qwen_frame_budget`).
- **Test profiles (local only; celebrity clones are never published):**

  | Prefix | Voice | Quality | Used for |
  |---|---|---|---|
  | `55837816` | Emma – Deep German Female (designed) | good | A, B |
  | `658fcad1` | Jakob – Raspy Male (designed) | good | A, B |
  | `80d8ff5a` | Old Curious German Male (designed) | good | A, B |
  | `8af529c3` | Markus – Upper Bavaria (designed) | good | B |
  | `25cf7c25` | Sebastian – Bored (owner's own, conversational) | **weak** — ICL gibberish/artifacts, owner knows | A |
  | `42c5a535` | Patrick Stewart (en) | high | A-hq |
  | `f58db882` | Friedrich Merz 20 s (de profile, tested in English) | high | A-hq, accent control |

- **Probe runs** (`backend/tests/results/expressive/`, ignored; index at the
  viewer): listened by the owner — `hypC-20261114` (L-2026-11-18),
  `accent-aiden-20261115` (L-2026-11-19); not yet listened — `hypA-20261114`
  (partly: "works very well in many cases"), `hypA-hq-en-20261115`,
  `hypC2-graph-vs-upstream`, `hypB-20261114`.
- **Test leftovers in the owner's library** (kept; delete only on request):
  saved voice `Agent test · Ruhige Doku-Erzählerin` (`0de64b40`, from the MCP
  test) with ~19 test renders; design drafts `32b53b25` (agent) and
  `dd76345d` (UI test, ~36 takes incl. timing/churn rounds); ~10 Ryan preset
  timing renders.
- **Branch:** `feature/voicedesign-studio`, 25+ local commits since
  `a3977e9` (tag `baseline/pre-voicedesign-2026-11-13`), not pushed; no new
  backup archive this session (no destructive migration happened).

### Open decisions (owner)

- Quick wins from the harvest (P1 re-baseline, U11 gender check, P5, U3, U8)
  — offered, not started.
- Whether "Directed" loses its experimental label (needs HQ-clone listening).
- Podcast per-speaker delivery task (proposed as a separate session card on
  2026-11-14; cards expire after a week).
- Push / PR strategy for the branch, and a fresh verified backup before it.
- Hypothesis backlog H1–H11 (`docs/harvest/2026-11-15-session-21.md` §8);
  recommended first batch H1, H3, H10-diff, H6.

### Confirmed facts and corrected assumptions

- Base and CustomVoice share the speaker slot: Base's ECAPA vector injected
  into CustomVoice keeps identity in German (rank-1 among 4 voices: 60/60).
- Raw ECAPA cosine is not an identity metric (different speakers 0.92–0.99);
  use mean-centred cosine + rank-1 identification.
- German instructs fail for VoiceDesign (wrong pitch) and barely act on
  directed clones; English everywhere.
- "Sixties" without acoustic descriptors does not age a voice; strong
  acoustic descriptors do (moderate ones only in some takes). Long descriptions (872 chars) are fine — the 500 cap was a
  product choice, now 2,000.
- Base ICL is fragile with a conversational reference (2/3 garbage takes,
  one runaway) while vector conditioning of the same voice was clean.
- ChatGPT access through SIWC works for this account (corrects Session 20's
  "not yet verified").

### Commands run

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_clone_probe generate --profiles 55837816 658fcad1 80d8ff5a 25cf7c25 --batch 4 --name hypA-20261114
backend\venv\Scripts\python.exe -m backend.benchmarks.expressive_clone_probe evaluate --run backend\tests\results\expressive\hypA-20261114
backend\venv\Scripts\python.exe -m backend.benchmarks.expressive_analysis --run backend\tests\results\expressive\hypA-20261114
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.voice_design_probe generate --name hypC-20261114
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.expressive_clone_probe blend --profiles 55837816 658fcad1 8af529c3 80d8ff5a --pairs 55837816+658fcad1 8af529c3+80d8ff5a 658fcad1+ryan --name hypB-20261114
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.voice_design_probe generate --name hypC2-graph-vs-upstream --seed 777 --only age40_short age68_acoustic age85_acoustic bav_detailed_std len_medium --modes upstream graph
backend\venv\Scripts\python.exe -m pytest backend\tests -q --ignore=backend\tests\test_all_models_e2e.py --ignore=backend\tests\test_profile_duplicate_names.py --ignore=backend\tests\results
cd app; npm run typecheck; npm run test:studio-contracts; npx vite build --outDir ..\backend\tests\.tmp-session21-build
```

Listening pages (local, ignored): `backend/tests/results/expressive/<run>/listen.html`.

### Not run / open

- Blind human A/B: directed vs faithful identity; VoiceDesign age/Bavarian
  takes; blends. Automated metrics cannot judge dialect or character.
- Performance qualification of directed rendering (only probe timings, B4
  84–110 ms/frame typical); no 30-request production run for CustomVoice.
- Podcast per-speaker delivery mode with per-line directions (job snapshot
  must persist engine/instruct per row).
- Blending as a product feature (decide after listening).
- `qwen-tts` private helpers are version-guarded (0.1.1); an upgrade must
  re-run `test_expressive_voice.py` and one live directed render.

### Performance facts found this session

- The served path was ~2× slower than standalone because of Windows timer
  resolution/throttling (L-2026-11-17); now fixed. Old production history
  (Base median 282 ms/frame) predates the fix.
- Three co-resident 1.7B Qwen models (12.5 GB) slow design rounds as memory
  fills; the 6 GiB headroom rule then unloads one (L-2026-11-16).

### Risks

- Directed identity is judged by the conditioning encoder itself (optimistic).
- A suspected graph-induced voice-character shift did not reproduce in a
  paired run (L-2026-11-14); graph stays the design default.
- Runaway guard truncates rather than repairs; truncated outputs surface as
  runtime events only.
- Not verified: a PyInstaller build including `backend/engine_guides`
  (`--collect-data`), and whether the stdio MCP shim (`backend/mcp_shim`)
  exposes the new tools; Studio "Try deliveries" and Batch directed rely on
  `/generate/qwen-batch` with `qwen_custom_voice` (tested), not on the shim.

**Opportunities and pitfalls:** `docs/harvest/2026-11-15-session-21.md` (ranked; quick wins P1, P5, U3, U8).

**Owner listening 2026-11-15** (`hypC`, L-2026-11-18): detailed descriptions
best; dialect needs script + accent named; acoustic age excellent;
occasional female takes for male descriptions in both graph and upstream
(sampling, not graph). **Next:** listen to `hypA-20261114` /
`hypA-hq-en-20261115` and judge (accent probe answered: instructions do not
make Aiden/Ryan native German, L-2026-11-19) (1) whether directed clones still sound
like their reference, (2) whether the acoustic "68"/"85" designs sound old and
the Bavarian-script takes sound Bavarian; then decide whether "Directed" loses
its experimental label and whether the Design default mode stays graph.

---

## Previous state — Session 20 (2026-11-13): VoiceDesign end to end

**Branch:** `feature/voicedesign-studio` from `a3977e9` (tag
`baseline/pre-voicedesign-2026-11-13`); not pushed. Verified backup:
`E:\_Backup\Git Backups\VoiceBox\voicebox-backup_2026-11-13_132628_*.zip`.

| Item | State |
|---|---|
| Backup script `scripts/backup-workspace.ps1` | implemented, run, VERIFIED |
| VoiceDesign engine on shared Qwen core, `/profiles/from-generation`, `origin` | implemented, unit/contract-tested, **verified on ROCm** |
| Design workspace (brief, chips, rounds, keep + Whisper check, Speak) | implemented, browser-tested via DOM on the real server; visual screenshot QA incomplete (pane hidden) |
| Reuse in Create / Batch (B2 tensor batch) / MCP speak | **verified on ROCm**, ASR exact; Podcast shares the Batch profile list, not separately rendered |
| graph B4 default for design takes (ADR-0003) | measured 100 takes; Base defaults unchanged |
| Base+VoiceDesign co-residency | verified (9.2 GB allocated with Whisper) |
| Graph key budget 2→4 | **verified on ROCm**: rounds of 4/2/3 takes after a supervisor restart all stayed on graph (no budget fallback; 3-take round 22.9 ms/frame) |
| Studio supervisor | autostart after `/shutdown` and graceful `/restart` both observed healthy on the ROCm 7.14 venv |
| Test status | 20/20 Studio contracts, typecheck, Vite build (temp outDir); backend 269 passed / 7 skipped / 2 failed — both failures pre-existing and environment-bound (`test_amd_gpu_detect::test_no_amd_via_wmi` on a real AMD host, `test_progress::test_hf_progress_tracker`; no file under `backend/utils` changed). Excluded: model-downloading `test_all_models_e2e.py`, broken legacy `test_profile_duplicate_names.py`, vendored code under `results/` |
| Sign in with ChatGPT (companion) | implemented + unit-tested; **real sign-in not performed** (owner login; Cloudflare blocks scripted probes) |

Evidence and numbers: `LEARNINGS.md` L-2026-11-01…08. Decisions:
`docs/adr/0001…0004`. Architecture: `ARCHITECTURE.md`.

Commands:

```powershell
pwsh -File scripts\backup-workspace.ps1                       # verified backup
backend\venv\Scripts\python.exe -m pytest backend\tests\test_voice_design.py backend\tests\test_studio_assist.py backend\tests\test_studio_api.py -q
cd app; npm run typecheck; npm run test:studio-contracts
backend\venv\Scripts\python.exe -m backend.benchmarks.voice_design_http --configs graph:4 upstream:4 --rows 100
```

Risks: graph omission class (~1/100 design takes; kept takes are verified,
candidates are not); listening quality of German designs not judged by a
human; English-vs-German briefs untested; `fast` anti-scales with batches;
pre-existing `/history` limit>100 → 500.

**Exact next action:** add rating capture to the listening viewer, then
have the owner rate `hypE-20261115` and `hypD-20261115` (merged model,
anchored redesign, sampled voices, 12-codebook mode); the ratings decide
whether the next session builds the merged expressive engine (harvest §13,
recommendation 2) or the speaker-space layer first.

---

**Previous header (2026-11-13, before Session 20)**
**Branch:** `codex/windows-amd-rocm` (starting commit `5e17e71`)
**Status:** Canonical roadmap Phase 0 is complete on the local RX 9070 XT.
Canonical Phase 1 is complete for the active Windows scope with an
engine-scoped runtime decision. Linux is deliberately deferred to the backlog.
Canonical Phase 2 is in progress. Upstream scalar CodePredictor remains the
safe product default: N+5 isolated the graph divergence to the substitution of
qwen-tts `DynamicCache` with `StaticCache`, not replay itself. Safe upstream
B1/B2/B4 tensor batching and a four-speaker Podcast Studio are now implemented;
graph and Talker full-graph remain research-only. Production-realistic
evidence and the full ROCm 7.14 feature
audit are in `ROCM-714-EVALUATION.md`; read `ROADMAP-STATUS.md` for the current
requirement mapping.

The Studio release boundary and Priority-A baseline/enhanced negotiation are
implemented; the optional loopback companion and Podcast MCP remain planned in
`tools/studio/SEPARATION-RELEASE-MCP-PLAN.md`. This adds no performance evidence
and does not change the exact Qwen StaticCache investigation. It is a parallel
no-GPU release track that keeps model/runtime work out of Studio.

## Studio preset voices and Qwen model status

The 2026-09-27 Studio changes expose Qwen CustomVoice and Kokoro presets in
Voices and Create. Create sends the compatible engine and supports optional
CustomVoice style instructions. The Qwen model overview reads installed and
loaded status from the server. Podcast, Batch, and Research keep their
reference-clone selection. See `tools/studio/HANDOFF.md` for the loopback API
and browser checks from that session.

On 2026-11-13, the 15 Studio contract tests, TypeScript check, and Vite build
passed via Node. The build reported a bundle-size warning. This verification
did not rerun browser QA, live synthesis, or GPU benchmarks. The change covers
`app/src/studio`, `app/tests/studio-contracts.test.mjs`, the changelogs, and
the Studio and project handoffs. Roadmap evidence is unchanged.

Next Studio action is to define a serial preset-capable job and resume contract
before offering presets in Podcast or Batch. The independent performance
continuation is the Qwen `DynamicCache`/`StaticCache` investigation.

## Session N+13 Studio mixed History and Podcast naming

The Studio History UX is now job-oriented across every persisted generation.
The React Studio—not the ROCm/model server—reconstructs jobs from the core
history ledger's persisted `batch_id`, recent Studio batch metadata, and durable
Podcast snapshots. It orders by latest activity, filters/searches locally, and
loads older core history pages incrementally. The timeline adds full visible
job IDs with copy actions, type/state chips, month headings, Podcast reopen,
Batch output disclosure, and Clip playback/download.

The `generation_exports` capability controls cached 192 kbps MP3 derivatives
plus opening the known persisted audio directory. WAV remains archival.
History grouping and its filters require only the core generation contract;
old/stock servers do not lose Studio job identity because a new route is absent.

Podcast Production step 1 now owns an optional episode title with imported-file
and first-script-words fallback. A durable job can be renamed without changing
its matrix. “Prepare another Podcast” clears episode/script/cast/output identity
while retaining series/format/speaker-brief/production preferences. Long
historic matrices search/filter and initially render 40 rows. Route navigation
resets scroll; Create/Batch follow profile language; Create restores its latest
submitted result; recent Batch cards lead to filtered History; the supported
Studio launcher redirects `/` to `studio.html` without changing the normal app
root.

Evidence: 17 focused Studio API tests and 26 adjacent backend tests pass; 12
frontend Studio contract tests, TypeScript, scoped Ruff, Python compilation,
and an alternate-output multi-entry build pass. In-app browser checks covered
History job IDs and live Podcast/Batch filtering over progressively loaded core
history, plus the earlier responsive, Podcast rename/matrix, and Create checks.
This History correction required no backend restart. No model, GPU,
audio-quality, benchmark, push, or PR work ran; no performance conclusion or
`ROADMAP-STATUS.md` phase changed.

Exact next Studio action: restart the supported backend when convenient only to
activate and verify the separately advertised MP3 derivative and safe-folder
routes. History is already verified against the live 4,000+ record database
through the unchanged core API. The performance roadmap still continues with
the independent Qwen `DynamicCache`/`StaticCache` investigation and
varied-voice listening gate.

This is the context-free continuation point for a new session. `AGENTS.md` and
`CLAUDE.md` are byte-identical and contain the binding contracts and commands.
Read them, then `ROADMAP.md`, `ROADMAP-STATUS.md`, and this file. Benchmark
outputs and user reference data are intentionally ignored by Git.

## Session N+12 Studio Podcast cold-start regression fix

The Priority-A capability work introduced a real frontend regression when the
browser opened directly on `#/podcast` before backend capability negotiation
completed. `studioFeatureAvailability(null)` supplied an unsupported empty
research-mode view, and the Podcast effect responded by creating a fresh
persisted draft object on every render. React reported `Maximum update depth
exceeded`; the console flood could surface as an internal runtime or blank-page
failure. Browser-extension `runtime.lastError`/`css-generic.js` messages in the
reported log were unrelated.

Capability reconciliation now leaves the exact draft object untouched while
capabilities are unknown, applies B1/upstream downgrades only after a server has
proven the enhanced options unsupported, and returns the same object when no
change is needed. The disconnected Podcast cold-start remained rendered and
stable after five seconds with no update-depth warning. TypeScript, nine Node
Studio contract tests, and an alternate-output production build passed. No
backend, model, GPU, audio, benchmark, or performance behavior changed.

The reported final `Vite server connection lost` was a separate lifecycle fact:
port 7860 had closed because the Studio/Vite process ended. Keep the supported
launcher terminal alive; this frontend fix does not turn Vite into a background
service.

A second test began with both `7860` and `17493` closed and ran the supported
launcher with normal Windows AppData access. The shell appeared first, temporary
Vite proxy refusals remained visible during cold import, and the supervisor then
started the preferred ROCm 7.14 Python backend within its 60-second deadline.
Runtime health reported Torch `2.12.0+rocm7.14.0`, HIP `7.14.60850`, and the RX
9070 XT. The model subsequently loaded, `/generate/qwen-batch` returned 200, and
Podcast snapshot PUTs returned 200. The fresh backend log contained neither
`HIPError` nor SQLite/500 failures.

The large earlier backend log did contain `sqlite3.OperationalError: attempt to
write a readonly database`, which explains the user's visible 500/Internal
Server Error. That process had been launched through Codex's restricted runtime
against the real AppData database, so it could read profiles/history but could
not persist generation rows. It is test-environment evidence, not a reproduced
ROCm failure. A separate diagnostic run also inherited an explicit old-venv
`PYTHONPATH` and therefore reported ROCm 7.2.1 despite the 7.14 launcher label;
the clean direct launcher did not reproduce that contamination.

## Session N+11 Studio packaging and documentation audit

### Confirmed facts and corrected assumptions

- The committed checkout was clean at `6cbe967` on
  `codex/windows-amd-rocm`; the local tracking ref
  `origin/codex/windows-amd-rocm` matched it. At audit time `main`,
  `origin/main`, and `upstream/main` all resolved to `51f49de`, while the
  aggregate branch was eleven commits ahead. These are local-ref facts, not a
  claim that a network fetch was performed.
- Baseline/enhanced negotiation is an API-behavior boundary, not a restrictive
  ROCm harness and not a fork/vendor detector. It does not alter the server's
  model or research paths. The current schema advertises server-route support;
  it does not prove that every selected engine/profile supports every route.
- The React Studio is runtime-separated from inference: it is an HTTP client
  and owns no model. It is **not yet a physically standalone distribution**:
  it shares the Voicebox `app` package and Vite multi-entry build, the launcher
  knows repository/backend paths, and durable Podcast/mix/export behavior still
  lives in fork backend routes. Do not use “one build” or “HTTP-only” as proof
  that release extraction is complete.
- Moving every reused feature into React would be the wrong correction. Models,
  profiles, generation, history, queues, runtime telemetry, and engine-specific
  batching remain server responsibilities. Studio-specific editorial state,
  durable orchestration, composition/export, supervision, and MCP belong in a
  future loopback companion that remains a Voicebox HTTP client.
- Studio tests are logically separated but not fully package-separated:
  frontend contracts live under `app/tests`, while Studio API and launcher
  tests remain under `backend/tests`. Move companion-owned tests with the code
  during extraction; keep ROCm/model tests and benchmarks in `backend`.

### Documentation decision and exact continuation

- `AGENTS.md` and `CLAUDE.md` now bind every material session to update the
  relevant handoff and `Changelog_Fork.MD`, assess generated `CHANGELOG.md`
  through the release-notes workflow for user-visible changes, and verify the
  final documentation diff plus byte identity. They also record the behavioral
  capability boundary and the precise meaning of standalone Studio.
- The generated `[Unreleased]` release narrative now includes the committed
  Studio surface and compatibility contracts. `Changelog_Fork.MD`, this file,
  the Studio handoff, separation plan, and next-session prompt record this
  documentation-only audit. The Studio README now distinguishes runtime
  separation from packaging and Baseline scalar Podcast from Enhanced tensor/
  durable production. The stale Priority-A prompt now starts at the companion/
  package boundary. `ROADMAP-STATUS.md` remains unchanged because no performance
  phase or ordering evidence changed.
- No implementation, model, GPU, audio, benchmark, dependency, push, or PR ran.
  Validation is documentation integrity only.

Exact next architecture action: start Priority B with a no-GPU companion
package boundary and ownership tests. First make the React/static serving and
API proxy configurable outside the monorepo, then place durable Podcast
persistence/composition behind companion interfaces while retaining the fork
routes as the enhanced server adapter. Add read-only Podcast MCP only after
that boundary and the existing short lint/stock-server gates are green.

## Session N+10 Studio Priority A compatibility boundary

### Confirmed implementation and decisions

- The fork exposes a stable read-only `/studio/capabilities` schema-v1 document
  with `voicebox-http/1` identity and explicit core/enhanced features. It does
  not load an engine. `true_audio_streaming` is false because the existing
  stream route chunks a completed WAV.
- A 404 enters a conservative baseline adapter that reads only `/health` and
  `/openapi.json`. Exact route/method presence controls core support; no GPU,
  vendor, version, OS, or backend heuristic is used. Missing core routes do not
  invent generation or Podcast support.
- One React build reports Disconnected/Baseline/Enhanced. Baseline preserves
  profiles, samples, Create/history, ordered scalar Batch, and scalar Podcast
  generation through `/generate`; runtime telemetry, tensor batching, durable
  Podcast jobs/remix/export, fork research modes/flagging, and fork-only sample
  maintenance are hidden or disabled. Enhanced retains the prior full flow.
- Runtime schemas now define versioned Format Preset, Series Bible, Guest
  Dossier, Episode Brief, Writer Handoff, Imported Script, and Durable Job
  Snapshot contracts. Stable IDs and portability validation exclude machine
  paths. Editorial writer/import contracts exclude local profile IDs; those
  first enter the local Production Cast. Guided and exploratory topics require
  explicit selection before writer handoff.
- The existing Podcast parser and row types remain authoritative. Legacy format
  presets and backend Podcast snapshots migrate to schema v1. Saved export
  metadata now retains a portable artifact filename rather than a machine path.
- No Podcast MCP was scaffolded. The actual Studio MCP surface remains absent;
  the global frontend lint gate is red on pre-existing repository diagnostics,
  so Priority B did not start.

### Evidence, risks, and exact continuation

- 7 Node contract tests passed; 15 focused Studio backend tests passed using
  bundled Python 3.12.13 plus reference-venv packages. TypeScript passed.
- The normal build failed only when Vite tried to clear the locked
  `app/dist/assets`; the equivalent multi-entry production build passed to the
  ignored `backend/tests/.tmp-priority-a-build` target.
- Required `npm run lint` was executed and failed on existing application-wide
  Biome accessibility/style findings. Scoped Ruff passed for touched route,
  service, and test files; whole-file `backend/models.py` Ruff remains blocked
  by its pre-existing typing/line-length debt. `git diff --check` is part of the
  final handoff gate.
- No browser/stock-server interaction smoke ran. Baseline multi-row submission
  can partially queue if the HTTP connection fails mid-loop; a future companion
  should own idempotent durable orchestration before claiming equivalent job
  guarantees.
- No model, GPU, audio generation, benchmark, push, PR, or external mutation
  ran. No performance conclusion changed and `ROADMAP-STATUS.md` was not
  modified.

Exact next release-track action: resolve or baseline the global Biome gate,
then run one live stock-server Create and small serial Podcast interaction
smoke. After both are green, implement read-only companion MCP resources and
`get_podcast_writer_handoff` against schema v1. Keep script submit and all
render/remix/export mutations out until validation and idempotency are tested.

## Session N+9 Studio separation and MCP release plan

### Confirmed facts and decisions

- The root license is MIT and permits a separate modified/distributed Studio
  repository when the copyright and permission notice are retained. Public
  release still needs a third-party asset/dependency audit and clear unofficial
  attribution/naming.
- The present React Studio is fully compatible with this fork but only partly
  compatible with stock upstream Voicebox. Core health, profiles, individual
  generation, cancellation/retry, history, audio, stats, and active tasks are
  reusable. Runtime telemetry, Qwen tensor batches, durable Podcast jobs,
  research flags, and selected sample maintenance are extensions.
- The selected boundary keeps Voicebox as the only model/API owner. A future
  optional loopback Studio companion remains an HTTP client and may own Studio
  presets/job state, audio composition, local supervision, compatibility
  fallbacks, and Studio MCP without importing a TTS engine.
- A stock server should receive a useful baseline: serial Podcast rows through
  `/generate` and graceful hiding/fallback of unsupported features. The fork
  activates enhanced capabilities through negotiation, not server-name or
  version guesses.
- Podcast MCP starts with one read call for a portable writer handoff and one
  validated script-submit call. Series worldbuilding/format stays reusable;
  guests and topics belong to episode briefs; local Voicebox profile IDs enter
  only during production casting.
- Current `/generate/stream` is completed-WAV response chunking, not true audio
  generation streaming. MCP transport streaming must remain a separate label.

### Exact release-track continuation

1. Add a conservative baseline/enhanced capability contract and client adapter.
2. Define versioned schemas for format preset, series bible, guest dossier,
   episode brief, writer handoff, imported script, and durable job snapshot.
3. Implement read-only Podcast MCP resources plus
   `get_podcast_writer_handoff`, then `submit_podcast_script`.
4. Test against baseline and enhanced mocks before extracting a focused release
   branch. Keep the existing small Podcast/quality smoke as the later GPU gate.

This work is documentation only so far; no server, frontend, or MCP behavior
was changed and no runtime test was claimed.

## Session N+8 durable Podcast jobs and remix workflow

### Confirmed implementation

- A Podcast is now a durable backend job keyed by `batch_id`, not only one
  browser draft plus hundreds of generation rows. Atomic JSON snapshots store
  the exact title, cast/profile mapping, text, row language, pause, B-size,
  execution mode, mix settings, replacement generations, and export revisions.
- Returning to Podcast selects an active job by default. History opens any
  Podcast into the same production matrix. "Prepare another Podcast" preserves
  the selected job while the next draft is prepared; both full jobs and line
  replacements continue through the one existing serial GPU queue.
- Legacy batches are reconstructible from generation history. The UI labels
  the limitation: text/voice/language/order/mode/status/metrics are recovered,
  but original editorial speaker labels and pauses did not exist and therefore
  fall back to profile names and 350 ms.
- Each line exposes its current audio, editable speaker/voice/text/language/
  pause, exact Repeat through the existing generation-version path, and an
  edited Rerender that queues one replacement take while retaining the prior
  generation ID. Original tensor-batch rows remain immutable.
- Podcast export creates an immutable timestamped revision. Alternate Off/
  Normal/Dynamic/Advanced settings recompose the already-generated turn WAVs;
  no TTS/model call is made. The job view can download the ZIP and open the
  constrained job export directory.
- A React crash found during browser QA was caused by validation that could
  throw inside a functional state updater. Validation now runs before the
  setter, and the project contract records that updater callbacks stay pure.
  The shared API client also reads error bodies once before parsing so a
  restart-time non-JSON response cannot produce a misleading consumed-stream
  error.

### Live evidence and validation

- The active 282-turn job was not interrupted. It finished 282/282 with zero
  failed rows, 887.6 s generated audio, 1,684.6 s deduplicated batch inference,
  and aggregate RTF 1.898. This is historical job telemetry, not a new
  performance claim or Graph qualification.
- Only after completion, the Studio supervisor performed a graceful restart
  and reconnected to a healthy ROCm 7.14 backend.
- The in-app browser opened the latest job from History, rendered all 282 rows
  with B4/Graph metadata and remix controls, navigated Research -> Podcast back
  to the selected job, and logged no frontend warnings/errors.
- `13 passed` in `backend/tests/test_studio_api.py`; TypeScript passed; scoped
  Ruff passed; Vite produced both entries in a temporary output directory.
  The normal `app/dist` build directory was locked by the live Vite process,
  so it was deliberately not deleted or overwritten.

### Files and next action

Key additions are `backend/services/podcast_jobs.py`, Podcast job models/routes,
the History/Podcast matrix in `app/src/studio/pages.tsx`, API/type contracts,
responsive CSS, focused tests, and Studio/project handoffs. Exact next action:
run a small safe-upstream varied-voice Podcast, compare retained Off/Normal/
Dynamic/Advanced revisions blind, and add per-row runaway limits before broad
long-form qualification. Keep Graph research-only.

## Session N+7 Podcast post-production, history, and voice maintenance

### Confirmed facts and implementation

- The reported old/new voice mixture was a frontend state-ownership defect,
  not a backend profile collision. Changing a Podcast mapping did not clear
  prepared generation rows, batch/job IDs, or the render step, so the UI could
  continue displaying and exporting generation IDs from the prior cast. Script
  or mapping changes now invalidate every derived render field and prevent
  forward stepper jumps.
- Live inspection before restart found one Vite/Studio listener (PID 1472) and
  one actual ROCm FastAPI model owner (PID 3000). The visible second Python PID
  was a Windows venv launcher shim, not another model server. The backend
  reported one resident Qwen 1.7B model and 4,310 MiB allocated PyTorch VRAM.
- B4 means up to four compatible tensor rows through one resident model and
  one serial GPU slot; it does not load four voices or four models. The active
  282-turn job used three profile IDs consistently. `graph` remains a
  research-only mode with known semantic omissions and can also add capture/
  changing-shape overhead; it is not the recommended production default.
- A manual supervisor restart completed with a new backend PID 24216. After
  restart the ROCm 7.14/Torch 2.12 process reported no loaded model and 0 MiB
  allocated/reserved PyTorch VRAM. The queue was empty and only one process
  listened on the API port.
- Podcast history now clusters rows by persisted `batch_id` and reports one
  job-level throughput RTF. Tensor-batch inference wall is deduplicated by
  group index before division by total generated duration. Existing live data
  showed the latest 282-turn job as 894.96 s audio, 1,422.01 s inference, RTF
  1.5889; this describes that historical job and is not a new benchmark.
- Export-time post-production adds Off/Normal/Dynamic/Advanced transition
  presets, equal-power/S-curve/linear fades, line-length-aware overlap, and
  negative CSV pauses with early entry plus an outgoing-speaker cutoff fade.
  The manifest records resolved transitions. WAV remains default; optional MP3
  uses a capability-gated local FFmpeg executable.
- Existing clone profiles are editable. Samples expose playback, WAV download,
  exact-transcript editing, replacement, and explicit mono conversion. New
  uploads were already canonicalized to 24 kHz mono; the UI now makes this
  visible. Audio mutation keeps a timestamped backup and clears combined and
  prepared-voice caches.
- The Podcast prompt is now a structured writer's-room handoff with reusable
  format contracts and presets. New series return a `PODCAST_FORMAT` block;
  saved series pass it as authoritative context and skip format/worldbuilding
  reconstruction on later episodes.
- Voice Designer was not faked with CustomVoice. It is a distinct qwen-tts
  generation path and remains deferred until the mandatory new-engine
  dependency/model/generation/packaging/hardware gate is completed.

### Validation

- 32 focused backend/Studio tests passed, including dynamic/fixed transitions,
  negative-pause cutoff, manifest metrics, and export composition.
- TypeScript checking and the Vite production build passed. Scoped Ruff passed
  for the new Studio route, profile service, and focused tests; the existing
  legacy profiles route/models still contain unrelated pre-existing Ruff debt.
- Browser QA used the live `http://127.0.0.1:7860/studio.html` shell: graceful
  restart/progress/reconnect, Voice metadata/actions, prompt presets/series,
  Podcast review, clustered History/RTF expansion, 1920x1080 layout, and reload
  persistence were exercised without starting a generation.

### Files changed and unresolved risks

- Studio frontend: `app/src/studio/{api,pages,podcast,types}.ts*` and
  `studio.css`.
- Backend contracts/routes/services/tests: `backend/models.py`,
  `backend/routes/{generations,profiles,studio}.py`,
  `backend/services/profiles.py`, and `backend/tests/test_studio_api.py`.
- Crossfade defaults need retained-audio listening across fast interruptions,
  short banter, long monologues, and varied voices. MP3 export still depends on
  FFmpeg availability. Job RTF is aggregate throughput, not per-turn latency.

### Exact next action

Run a small safe-upstream varied-voice Podcast with retained turn WAVs and
compare Off/Normal/Dynamic/Advanced exports blind for splice naturalness,
interruption behavior, clipping, and loudness. Keep graph out of that product
qualification. Separately add per-row runaway limits before broader long-form
Podcast qualification.

## Session N+6 Studio rebuild

### Confirmed implementation and decisions

- `python tools/studio/app.py` now launches a dedicated React/Vite Studio on
  loopback while preserving the existing HTTP-only backend contract. The old
  Gradio screen is available only through `VOICEBOX_STUDIO_LEGACY_GRADIO=1`.
- The shell has focused Create, Podcast, Batch, Research, Voices, and History
  workspaces, a global backend/activity dock, and an all-time history modal.
  Advanced controls are progressively disclosed. Browser QA covered 1920x1080,
  1280x800, 900x900, and 700x900 layouts.
- Podcast editorial prompting and production are independent. The prompt uses
  portable speaker identities/roles; the returned CSV or labelled text defines
  the production speakers. Each detected speaker is then mapped to a local
  profile and default language, while an optional row language wins per turn.
- Podcast drafts persist their script, cast, step, batch ID, and generation
  IDs. Batch rows now persist `batch_id`/`batch_index`; Studio reloads the
  authoritative backend batch state and shows recent resumable jobs.
- The former 200-item request cap is raised to a bounded 500 rows. A 215-turn
  podcast therefore no longer fails validation. The endpoint divides work by
  the selected tensor batch size; B4 remains the largest qualified size, while
  B6/B8 are explicitly labelled unmeasured experiments.
- Podcast export moved to a backend composition endpoint that validates every
  completed turn and produces a master WAV, turn WAVs, transcript CSV, and
  manifest ZIP. Research exposes batching and chunking independently with
  benchmark-derived speed/risk labels and avoids multiplying unrelated claims.
- The Python launcher now owns a token-protected loopback supervisor on an
  ephemeral port. Vite proxies `/studio-control`; the UI can auto-start a
  missing backend and expose manual status/start/restart even while FastAPI is
  absent. Restart requests graceful `/shutdown`, waits for the API to stop,
  then repeats the preferred ROCm launcher discovery.
- Cold backend discovery now runs behind the already-visible Studio shell;
  Vite becomes usable immediately while the ROCm Python process imports. The
  supervisor serializes lifecycle actions, and polling suppresses automatic
  recovery during a manual restart so its intentional offline interval cannot
  race a second start.
- Windows compatible-Python bridging now includes pywin32 import/DLL paths and
  Torch DLLs. The generic Python probe requires Torch, preventing a system
  Python with only FastAPI/Uvicorn from being selected as a usable backend.
- Corrected validation record: the first claimed launcher test only proved
  reuse because the backend was already running. Autostart was subsequently
  tested separately after confirming ports 17493 and 7862 were closed.

### Validation

- 36 focused backend/Studio tests passed, including the 215-row contract,
  persisted batch restore/recent summaries, and a real podcast export ZIP.
- Scoped Ruff passed for the new route and focused tests; TypeScript checking
  and the Vite multi-entry production build passed.
- The exact `python tools/studio/app.py` launcher started the ROCm 7.14 Python
  backend from a verified stopped state. Browser testing verified workflow
  transitions, reload persistence, offline recovery, restart, and reconnect
  without starting a model generation. The manual restart showed an explicit
  progress state and returned with a different healthy backend PID.
- Studio-specific reasoning, state ownership, supervision design, mistakes,
  and continuation steps are in `tools/studio/HANDOFF.md`.

### Exact next action

Run a retained-audio varied-voice/long-form Podcast batch with per-row runaway
limits and blind splice/prosody/similarity listening. Do not promote B6/B8 or
graph from UI availability alone.

## Session N+5 implementation completion

### Decision summary

- Do not ship `graph` behind the new duration detector. The two N+4 WER-0.960
  omissions had normal actual/expected duration ratios (0.988 and 1.054), so
  that low-cost signal would accept both. It remains a useful guard only for
  obvious truncation and runaway output; upstream stays the default.
- A seed-42 parity harness showed graph replay exactly matches an eager twin
  using the same `StaticCache` for all tested logits/tokens. Upstream
  `DynamicCache` diverges at residual codebook 1. This narrows the next graph
  investigation to cache semantics and removes replay/stale-output buffers as
  the leading hypothesis.
- Safe upstream padded tensor batches now run through one resident Qwen model
  and the existing serial GPU slot. The 13-request maximum bounded screen
  (one warmup, four rows each at B1/B2/B4) completed in about 2.5 minutes:
  B1/B2/B4 were 169.376/94.182/62.844 ms/generated frame, or 1.78x and 2.77x
  aggregate throughput gains. B4 inference RTF was 0.786. All 12 retained WAVs
  passed waveform checks; fixed Whisper-small found no catastrophic omission.
  Four rows per size are mechanism evidence, not a production quality gate.
- Native `enable_gqa=True` lost to the installed repeat-KV SDPA path in every
  masked decode/prefill case (2.3x-4.2x slower), so no GQA product patch was
  made. A C++ mini-library was also rejected for this flight: the dominant
  work is GPU autoregressive model execution/launch behavior, while batching
  already produced a measured high-leverage win without a second runtime.
- The proposed Talker-only graph with upstream CodePredictor is not an existing
  configuration switch. Building another graph mode would exceed this short
  flight and would not resolve the newly proven `StaticCache` semantic risk,
  so it was intentionally skipped.
- Qwen voice cloning remains full ICL by default
  (`x_vector_only_mode=False`). X-vector-only remains an explicit future fast/
  quality trade-off, not an implicit batching optimization.

## Session N+5 standalone Gradio studio

### Confirmed implementation and decisions

- `tools/studio/app.py` is a standalone Gradio 6 application launched with
  Python. It imports only Gradio/httpx plus the standard library and talks HTTP
  to the existing FastAPI backend at the configurable loopback URL. When that
  endpoint is absent, it now starts the backend as a separate child process,
  preferring an installed ROCm binary and working repository Python runtimes.
  The packaged CPU server is a clearly labelled last fallback; non-loopback
  URLs are never auto-started. It never imports an engine, loads a model, owns
  a GPU slot, or creates profile/database state.
- The research tab uses saved cloned profiles and exposes text, language,
  `upstream`/`fast`/`graph`, seed, inline audio, exact request telemetry, and a
  shared flag action. Blind A/B independently randomizes enqueue order and
  playback labels; modes and detailed runtime-event text stay hidden until
  reveal.
- The studio now explains every mode beside the selector with measured warm
  ms/frame ranges and qualification status. A live run monitor separates the
  pre-run hardware/history expectation from final measured telemetry, shows
  queue/model-load/inference/completion stage and elapsed wall time, and states
  explicitly whether backend model batching is active.
- Users can create a cloned voice or append samples to the selected profile
  from uploaded/microphone audio plus an exact transcript. This calls the
  existing profile/sample HTTP routes and rolls back a newly created empty
  profile if sample validation/upload fails.
- `GET /health/runtime` is a lightweight polling endpoint for backend/device,
  model-loaded state, and allocated/reserved/total VRAM. GPU busy percentage is
  nullable with a reason. On the current ROCm environment PyTorch requires the
  absent `amdsmi`, so Studio reports that limitation instead of estimating.
- The templated-batch tab expands named placeholders from a pasted single
  variable, CSV rows, or a manual table. It previews every expansion, estimates
  inference time only when measured ms/frame and frames/character evidence
  exists, queues every scalar request through the existing serial TTS worker,
  reports per-row health/fallback/failure status, supports cancel and failed-
  only retry, and exports successful WAVs plus an all-row JSON manifest in ZIP.
  It now submits compatible rows to the real B1/B2/B4 Qwen tensor endpoint.
- The Podcast tab supports up to four named speakers with roles, selected
  Voicebox profiles and one host. It accepts `order,speaker,text,pause_ms,
  language` CSV or `[Speaker]: text`, chunks oversized turns, renders bounded
  batches, and restores original turn order into a stitched WAV and ZIP. Its
  copy button builds an LLM-ready transcript prompt from the current topic,
  target length, tone, speaker roles and selected voice names.
- Generation rows now persist exact Qwen acoustic-frame count, inference
  ms/frame, inference and total RTF, inference/total seconds, and audio duration
  in one nullable JSON field. The status/history APIs expose it. This is adapter
  instrumentation around Qwen's core generation result; missing/unobservable
  frames remain null rather than estimated.
- `POST /generate/{id}/flag` derives the current profile-reference SHA-256,
  and appends text, seed, reference hash, requested/selected mode, generation
  id, and resolved output path to the shared
  `data/flagged-outputs.jsonl` file under a process lock.
- Voicebox compatibility remains the plan and Gradio remains a dev tool. The
  implementation is easily extracted later as one Python file plus its
  `gradio` and `httpx` dependencies.

### Batching result

Templated generation is the first real target use case for deferred cross-
request batching. The prior statement that batching is throughput-only and
does not improve interactive single-request latency remains true but is not an
objection to an explicit batch job. One prepared voice shared across many
short texts is the ideal shape. Studio now uses the safe upstream batch API,
prepared-voice reuse, compatible-row grouping and original-order stitching.
No streaming or engine switching was added, and graph modes are excluded from
the safe batch endpoint.

### Validation

- Final focused backend/API/graph/helper/cache tests: `68 passed` with 36
  existing deprecation warnings. Gradio 6.17.3 constructed the expanded
  `Blocks` tree successfully. Scoped Ruff and `git diff --check` pass.
- Studio/API helper coverage includes loopback/start selection, custom voice,
  mode guidance, live progress, source visibility, nullable utilization,
  Podcast parsing/chunking, batch API/history rows and mixed-voice frame
  accounting.
- A real auto-start smoke selected the ROCm 7.14 Python backend, reached a
  healthy HTTP endpoint on loopback port 17494, and shut the child process down
  afterward. No model was loaded and no generation was requested.
- The bounded B1/B2/B4 screen above completed with no timeout or fallback.
  Whisper-small B1/B2/B4 median WER was 0.111/0.111/0.194 and median CER was
  0/0/0.013; formatting/model-name normalization accounts for much of the WER.
  Varied-voice blind human listening remains required.
- Browser validation exercised prompt copy, transcript parsing, a real mixed-
  voice B2+B1 Podcast render, stitched playback, ZIP download and live runtime
  telemetry. The backend reported the actual `cuda:0` ROCm tensor device,
  Torch 2.12/ROCm 7.14, one Python model owner and roughly 4.1 GiB Torch
  allocation. AMD Adrenalin showed about 80-85% GPU and 86-88 W during a
  diagnostic generation; Python GPU busy remains null without `amdsmi`.

### Files changed and unresolved risks

- Studio: `tools/studio/app.py`, `tools/studio/requirements.txt`, and its
  README.
- API/persistence: generation ORM/migration/Pydantic/history/routes/services,
  Qwen adapter frame instrumentation, and the frontend response type.
- Tests/benchmarks: `test_studio_api.py`, `test_studio_helpers.py`,
  `test_generation_ui.py`, `test_phase1_benchmark.py`, and the four N+5 Qwen
  graph/GQA/batch screen scripts.
- Records: contracts, roadmap/status, compatibility ledger, changelog, and
  this handoff.
- Reference hashes are resolved when the flag action occurs; changing a
  profile's sample between generation and flagging could make that hash differ
  from the generation-time reference. Normal immediate flagging is exact, but
  a future immutable generation-reference field would remove this race.
- Studio output/ZIP downloads live in OS temporary directories and are not a
  second persistent store. OS cleanup policy controls their lifetime.
- `VOICEBOX_BACKEND_COMMAND` remains the explicit launcher override for unusual
  local environments. Startup diagnostics are written to a named log in the OS
  temporary directory and surfaced in the connection status.

Exact next action is to isolate the qwen-tts `DynamicCache`/`StaticCache`
semantic divergence beginning at residual codebook 1. Keep both graph modes
research-only. In parallel, broaden safe upstream batching with varied voices,
long-form/Podcast rows, per-row runaway limits, and blind human splice/prosody/
similarity listening. Only after a graph fix should its audio-retaining
varying-shape 100-generation promotion gate be repeated.

## Session N+4 current continuation (superseded by N+5 above)

### Decision summary

- The application/backend default is `upstream`. `fast` and `graph` remain
  explicit Qwen modes in the UI and benchmark CLI. Do not re-promote graph
  until the reproduced CodePredictor state/RNG defect is fixed and passes a
  new audio-retaining varying-shape 100-generation gate.
- Talker remains `full-graph` research-only. The crash-free six-request
  reproducer again hit position 2,048 at request 6, then whole-request eager
  retry returned the correct 834 frames. H1 cache-address churn, H2 uncleared
  cache tail, H3 mask-key geometry, H4 upstream direct-copy difference, and H5
  missing request epoch were all eliminated; the defect remains below those
  guards.
- The test UI is built. It reuses persistent custom profiles/sample+transcript
  upload and the serial queue, exposes `upstream`/`fast`/`graph`, persists and
  surfaces fallback/device telemetry, and provides randomized unlabeled
  same-text/seed/reference A/B playback with reveal.
- Batching is still deferred. Section 4 did not come back clean.

### Crash forensics and standing evidence

Windows records contain genuine WATCHDOG dumps at 09:56 (LiveKernelEvent 117)
and 11:03 (141). The older CodePredictor 30-run qualification spans the second
event at request 27 (11:03:26-11:04:29), but that clip was ordinary: WER
0.0118, 78.281 ms/frame. All explicitly N+3-labelled runs began at 12:59 or
later and are after both crashes; none spans one. The 14:18 and 18:00 WER
bursts only re-reported older dump files. The harness now distinguishes the
dump timestamp from the report timestamp.

N+3 run classification (all **after**, none spanning):

| Start | Run | Requests |
|---|---|---:|
| 12:59 | full-graph short smoke | 1 |
| 13:00 | full-graph 512 diagnostic | 1 |
| 13:01 | CodePredictor control | 1 |
| 13:03 | full-graph 512 clean | 1 |
| 13:04 | full-graph long smoke | 1 |
| 13:08 | full-graph production partial | 5 |
| 13:14 | run-6 4096 diagnostic | 1 |
| 13:16 | production partial v2 | 5 |
| 13:28 | RNG reset six | 6 |
| 13:30 | full-graph production 30 | 30 |
| 13:49-13:55 | upstream-sampling controls/repros | 3 x 1 |
| 13:56 | upstream-sampling production 30 | 30 |
| 14:13-14:14 | Chatterbox 7.2.1/7.14 smokes | 2 x 1 |
| 14:32 | seeded CodePredictor production 30 | 30 |
| 14:54 | seed-42 fresh control | 1 |
| 14:56 | corrected-RNG Talker reuse six | 6 |

Therefore the reproduced Talker request-6 failure and rejected-generator
requests 1/7 remain trusted. The WER-0.4235 omitted-middle Talker clip did not
fall in a crash window, but it occurred once; under reproduce-or-discard it is
withdrawn as independent evidence and retained only as unattributed. A single
anomaly is never a finding; reproduce it or label it unattributed. Every long
run must retain per-request start/end checkpoints and be checked against dump
time, not WER report time. Do not use the hardware instability as a universal
explanation.

No captured process crossed a genuine reset, so error-versus-silent-garbage
behavior after reset could not be observed safely. Both graph paths now use a
request-boundary device sentinel, output/replay canary, finite-output check,
cache `data_ptr()` identity assertion, and whole-request RNG-restored eager
retry. Talker additionally enforces request epochs and zero cache tail.

### Corrected Talker arithmetic

The published 39.938/39.372/38.915 ms/frame full-graph result included the
rejected CodePredictor generator and is **superseded for product qualification**.
Using matched per-request records, `full + qualified CP - rejected CP` gives a
modeled clean stack of 54.657/54.089/52.681 ms/frame, 2.86x/2.90x/3.16x over
baseline D, approximate RTF 0.683/0.676/0.659, and only 1.40x/1.36x/1.37x
marginal over the supported CP graph. Talker's standalone speedup remains an
Amdahl estimate of about 1.84x, not a direct clean measurement; that smaller
headroom than CodePredictor's about 4.7x is mechanically plausible because the
1.7B backbone performs substantial token compute.

### Default varying-shape qualification: failed quality

Two crash-free 100-request changing text/seed/reference runs completed with
one capture, zero fallbacks/health failures, zero waveform failures, zero >3x
latency outliers, and only 25.6 KiB live-allocation growth. The caching
allocator reserved an additional 1.275 GiB across new shapes, reaching 6.029
GiB by request 75 and 6.044 GiB at request 100; peak live allocation was 5.282
GiB (5.802 GiB in the first non-audio pass).

The audio-retaining run failed semantic quality despite clean telemetry. WER
median/Q1/Q3/IQR was 0.0702/0.0353/0.0936/0.0583 and CER was
0.0252/0.0148/0.0375/0.0228. Requests 1 and 61 each produced only "Guten
Morgen" (WER/CER 0.960/0.956); both are >3x median, both were crash-free, and
seed-42 reproduced byte-identically in a fresh graph process. All waveform
checks passed, demonstrating why semantic checks are mandatory. Baseline D's
matched 30 had WER 0.0552/0.0400/0.0998/0.0598 and CER
0.0265/0.0182/0.0342/0.0160. On the matched first 30, WER was 12 worse/14
better/4 equal with median delta 0; CER was 10 worse/16 better/4 equal with
median delta -0.0030. Medians hide the catastrophic tail and do not rescue the
graph.

Validation passed 49 focused Python tests (the three N+4 graph/UI/benchmark
files plus generation download/failure routes), scoped Ruff, frontend
TypeScript checking, and an alternate-output Vite production build. The two
repository venv launchers currently point to a removed base Python; use bundled
Python 3.12.13 with `backend/venv-rocm714/Lib/site-packages` on `PYTHONPATH`
until those venvs are repaired. The final frontend build command was
`npm run build -- --outDir '..\backend\tests\.tmp-ui-build-final'`; the normal
`app/dist` directory was locked by another process.

Ignored evidence directories: `phase0/20260810-160431-...soak-100` (state,
no WAVs), `phase0/20260810-171826-...soak-100-audio`,
`phase1/20260810-182508-...varying-shape-quality`,
`phase0/20260810-155506-...full-graph-reuse-6-v2`, and
`phase0/20260810-184047-...graph-seed42-fresh-repro`.

Exact next action: bisect the CodePredictor graph's reproducible semantic
omission (seed-42 fresh WAV hash equals soak request 1; request 61 repeats the
same one-phrase failure at seed 102). Keep upstream default, keep both graph
modes research-only, and do not start batching. After a fix, repeat the
audio-retaining varying-shape 100-generation gate before any promotion.

## Session N+3 historical record (superseded by N+4 above)

### WER decision

Baseline D and CodePredictor graph used identical text/seed/reference triples
for all 30 requests. The missing dispersion caused the prior ambiguity. Long
WER baseline median/Q1/Q3/IQR is 0.0430/0.0301/0.0502/0.0202; graph is
0.0526/0.0206/0.0753/0.0547. The IQRs overlap substantially. Six paired clips
worsened and four improved, with paired median delta +0.0155. Short and medium
paired medians were +0.0100 and -0.0139. The regression is not established.
The product backend now defaults to `graph` when no
`VOICEBOX_QWEN_CODE_PREDICTOR` override is supplied; capability and whole-
request eager fallback remain. The benchmark CLI retains explicit upstream
baseline behavior.

`backend.benchmarks.phase1` now records seed/reference hash and emits WER/CER
median, Q1, Q3, and IQR overall and by bucket. Future quality comparisons must
report these plus paired deltas.

### Talker result and stop condition

The third-party `andimarafioti/faster-qwen3-tts` implementation at commit
`a70afc0` uses one fixed Talker `StaticCache`, position-based masks, eager
prefill copy, and one graph. The local `full-graph` research mode follows that
shape and retains upstream Talker sampling, capability checks, telemetry, and
whole-request eager fallback.

Final production results (`n=10` per exact bucket):

| Bucket | Full graph ms/frame median | IQR | vs baseline D | vs CP graph | Median RTF |
|---|---:|---:|---:|---:|---:|
| 100–400 | 39.938 | 0.682 | 3.91× | 1.92× | 0.509 |
| 400–900 | 39.372 | 0.511 | 3.99× | 1.87× | 0.497 |
| 900–1500 | 38.915 | 0.222 | 4.28× | 1.85× | 0.488 |

All waveform checks passed. CodePredictor/Talker captures were 1/1, fallbacks
0/0, maximum Talker position 1,064, and peak allocated VRAM 5.216 GiB. The
capture-count curve was flat at one. This speed run included an explicit
separate CodePredictor graph generator that was later rejected, so the table is
mechanism evidence rather than a clean marginal Talker qualification.

Quality rejects this design. Full-graph long WER median/Q1/Q3/IQR was
0.0994/0.0309/0.1202/0.0893. Seven clips worsened versus CodePredictor-only;
one matched output omitted a whole middle passage and moved from WER 0.0176 to
0.4235. The exact clip in a fresh graph scored 0.029. Switching from the custom
loop to upstream Talker sampling yielded byte-identical audio on all 30 clips
within that experiment. After restoring the qualified CodePredictor RNG path,
an unconfounded six-request diagnostic again ran request 6 to Talker's 2,048-
position capacity. The graph disabled itself and whole-request upstream retry
returned the correct 834-frame output in 190.802 s. The failure is therefore a
request-history-dependent Talker fixed-cache/position-state defect. Keep
`full-graph` experimental; do not run a soak or add batching to it.

The explicit separate CodePredictor graph-generator/reset experiment is
rejected. Its 30-request reuse run reached 61.944 ms/frame short and 58.315
long, but requests 1 and 7 omitted nearly all content at WER 0.960. The exact
seed-42 request scored WER 0.080 in a fresh process. The qualified original
CodePredictor graph RNG behavior is restored; do not reapply that reset.

Ignored evidence directories under `backend/tests/results/` for continuation:

- Talker 30 production/quality:
  `phase0/20260810-135651-20260810-session-n3-full-graph-upstream-sampling-production-30`
  and
  `phase1/20260810-140837-20260810-session-n3-full-graph-upstream-sampling-quality`.
- Rejected separate-generator production/quality:
  `phase0/20260810-143244-20260810-session-n3-code-predictor-graph-seeded-production-30`
  and
  `phase1/20260810-144949-20260810-session-n3-code-predictor-graph-seeded-quality`.
- Fresh seed-42 control/quality:
  `phase0/20260810-145422-20260810-session-n3-code-predictor-seed42-fresh-repro`
  and
  `phase1/20260810-145518-20260810-session-n3-code-predictor-seed42-fresh-repro-quality`.
- Corrected-RNG Talker reuse failure:
  `phase0/20260810-145629-20260810-session-n3-full-graph-original-rng-reuse-6`.
- Chatterbox smokes:
  `phase0/20260810-141203-20260810-session-n3-chatterbox-rocm721-smoke`
  and
  `phase0/20260810-141343-20260810-session-n3-chatterbox-rocm714-smoke`.

The H-AMD-1 end-to-end gap was scope, not a hardware verdict. Local
CodePredictor-only component speedup is 7.15×; the external, unverified NVIDIA
approximately 6.8× figure covers a different, wider decode path. The final
full-graph speed result reduces the coverage gap, but the comparison remains
non-apples-to-apples.

### Product decisions and obligations

- UI gate: recommend open, but do not build here. Reuse existing FastAPI
  routes, persistent custom voice profiles with sample/transcript upload, and
  serial queue. Add `upstream`/`fast`/`graph` selection, not a ROCm-version
  dropdown.
- Contribution shape: a focused `faster-qwen3-tts` change would carry the
  CodePredictor graph core, generic selection/fallback glue, graph RNG tests,
  ROCm CUDA-namespace capability handling, and tests. Evidence: gfx1201 native
  Windows HIP, 1.7B Base full ICL, 7.15× component, 2.04–2.31× production,
  100-run soak, waveform pass, matched WER dispersion. No PR or outreach.
- Chatterbox smokes: both passed waveform checks. Latest cold `n=1` walls were
  23.208 s on ROCm 7.2.1 and 35.950 s on 7.14 for 4.04 s finite 24 kHz audio
  with zero clipping. These are correctness observations only; retain 7.2.1.
- Validation: the prescribed focused suite passed 28 tests in each local
  runtime and Ruff passed. The remaining practical non-slow backend suite passed
  182 tests with 7 skipped and 1 deselected after excluding ignored benchmark
  artifacts, the known package-context collection defect, and the two unchanged
  failures (`test_no_amd_via_wmi`, `test_hf_progress_tracker`). The unfiltered
  broad tail was stopped after it ceased emitting progress; it is not claimed
  as a completed pass.
- Applicability: graphs help every request length. Chunk batching remains
  long-form/full-text, does not improve TTFA, and is not streaming. Real-time
  translation is no longer speed-blocked; a true streaming endpoint is the
  remaining blocker, followed by real TTFA measurement.

Exact next action: sweep CodePredictor-graph-aware batch sizes 2/4/6/8 across
all buckets with per-row EOS/runaway caps, fixed shape buckets, boundary
metadata, measured peak VRAM, concurrency safety, and eager fallback. Keep
Talker full-graph, UI implementation, streaming, Chatterbox tuning, Linux, and
the retrospective sweep outside that critical path.

> **Historical naming warning:** `Handsoff-Phase1.MD` records valid runtime,
> CodePredictor, quality, voice-switch, and soak evidence from a session named
> before the canonical roadmap was recovered. It does not supersede the phase
> definitions or prove canonical Phase 1/2 completion. Phase-0 evidence below
> is retained rather than rewritten.

## Executive conclusion

Use the isolated ROCm 7.14 / Torch 2.12 stack as the next Qwen3-TTS
optimization baseline on this RX 9070 XT, but keep ROCm 7.2.1 available:

- Qwen 1.7B warm wall latency fell from 58.571 s to 42.905 s median
  (`-26.8%`). Because Torch 2.12 generated fewer acoustic frames for the fixed
  seed, the conservative normalized result is acoustic throughput:
  5.754 to 6.970 frames/s (`+21.1%`).
- Qwen peak allocated VRAM fell from 5.222 to 4.707 GiB (`-9.8%`).
- The same 7.14 stack regressed Chatterbox Turbo from 12.364 s to 16.031 s
  median (`+29.7%`), with identical 660-frame/26.52-second output. Do not make
  this runtime the unconditional process-wide default for every engine.
- The strongest architecture recommendation is therefore an engine-scoped
  worker/runtime contract: Qwen can move to 7.14 now for further qualification,
  while Chatterbox remains on 7.2.1 or gets an aligned Torch 2.11 ROCm 7.14
  experiment before migration.

Automated waveform checks passed for every measured output. This is not a
voice-similarity or naturalness result; listen/ASR quality gates are still
required before changing the shipped default.

## Hardware and qualified runtimes

Host:

- Windows 11 `10.0.26200`
- AMD Radeon RX 9070 XT, `gfx1201`, 15.92 GiB visible VRAM
- Windows driver `32.0.31035.1003`, reported date 2026-07-24
- debug serialization/launch-blocking and allocator overrides unset

Environment A, retained reference:

- `backend/venv`
- Python 3.12.0
- Torch 2.9.1+rocm7.2.1
- HIP `7.2.53211-158bd99533`
- Torchaudio 2.9.1, Torchvision 0.24.1

Environment B, working candidate:

- `backend/venv-rocm714`
- Python 3.12.0
- Torch 2.12.0+rocm7.14.0
- HIP `7.14.60850`
- Torchaudio 2.11.0+rocm7.14.0
- Torchvision 0.27.0+rocm7.14.0
- ROCm packages 7.14.0 plus both `rocm-sdk-device-gfx1201` and
  `amd-torch-device-gfx1201`/`amd-torch-device-gfx12-0`

Shared measured engine packages were Transformers 4.57.3, qwen-tts 0.1.1,
and chatterbox-tts 0.1.7. Both normal environments import real
`torch._dynamo`; the packaged PyInstaller process still has a separate no-op
Dynamo hook.

Pre-existing aggregate-branch behavior was preserved: automatic
`VOICEBOX_QWEN_ATTENTION` selection, one shared TTS GPU slot, structured
request-stage/RTF logging, single-engine model residency by default, and the
existing Windows ROCm build/update integration. This Phase-0 work did not
change Qwen or Chatterbox model semantics; instrumentation wraps their existing
calls only inside the standalone benchmark process.

Official facts were checked on 2026-07-30 against the
[ROCm 7.14 release notes](https://rocm.docs.amd.com/en/docs-7.14.0/about/release-notes.html),
[AMD PyTorch install selector](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/frameworks/pytorch/install.html?fam=radeon&gfx=gfx1201&gpu=rx-9070-xt&i=pip&os=windows&pytorch-ver=2.12.0&w=compute),
and [PyTorch 2.12 release notes](https://pytorch.org/blog/pytorch-2-12-release-blog/).

## Phase-0 protocol

The standalone harness invokes the existing engine adapters without React,
Tauri, FastAPI, SQLite, or PyInstaller. The stable comparison used:

- Qwen3-TTS 1.7B Base, BF16, SDPA, full ICL cloning
- Chatterbox Turbo, repeated conditioning (current Voicebox behavior)
- local sample 1, transcript provenance `asr-draft`
- `short-en-01`, 56 words/441 characters
- fixed seed 42
- one model load, three unmeasured warmups, ten measured generations
- GPU synchronization at measurement boundaries

Records contain runtime identity, reference hash (not transcript), input class,
wall/inference timings, RTF, acoustic frames/throughput, stage timings,
peak/steady memory, waveform checks, median/p90/worst, and variance.
Unavailable TTFA and device-to-host timing are `null` with reasons.

## Stable comparison results

| Engine/runtime | Wall median | p90 | worst | Median RTF | Stability | Audio / frames |
|---|---:|---:|---:|---:|---:|---:|
| Qwen 1.7B, 7.2.1 | 58.571 s | 60.437 s | 64.646 s | 2.173 | 10.37%, narrowly fail | 26.96 s / 337 |
| Qwen 1.7B, 7.14 | 42.905 s | 43.477 s | 44.953 s | 1.794 | 4.77%, pass | 23.92 s / 299 |
| Chatterbox, 7.2.1 | 12.364 s | 12.875 s | 12.949 s | 0.466 | 4.73%, pass | 26.52 s / 660 |
| Chatterbox, 7.14 | 16.031 s | 16.216 s | 16.225 s | 0.604 | 4.14%, pass | 26.52 s / 660 |

Do not describe the Qwen RTF delta alone as the speedup: runtime-version
changes altered the deterministic token path and output length. The
same-work indicators are `+21.1%` acoustic frames/s and the per-frame stage
rates, while the user-visible fixed-input wall reduction is `26.8%`.

Qwen 7.14 top non-overlapping contributors:

1. CodePredictor: 31.563 s median, about 74% of wall time.
2. Talker backbone excluding CodePredictor: 10.631 s, about 25%.
3. Qwen setup outside Talker: 0.533 s.

The Qwen speech-tokenizer decode median improved from 5.938 s on 7.2.1 to
0.085 s on 7.14 for the stable shape. Conversely, first ICL conditioning rose
from 3.36 s to 20.71 s because the first 7.14 process paid large MIOpen
new-shape/solver costs. This one-time/voice-switch path must be optimized or
prewarmed; do not hide it behind warm-only claims.

Chatterbox 7.14 top contributors:

1. T3 autoregressive generation: 13.542 s.
2. S3Gen decode: 2.117 s.
3. repeated voice conditioning: 0.175 s.

The T3 regression dominates; prepared voice conditioning cannot recover it.
On 7.2.1 a separate prepared-conditionals A/B was also slightly slower
(12.895 s median over three runs versus 12.364 s repeated over ten). The
saved conditioning work is too small relative to normal T3 variance for this
model/reference, so caching Chatterbox conditionals is not the next priority.

## Shape, language, and reference coverage

- Qwen 7.14, sample 1, tiny English smoke: 6.999 s, 3.76 s audio, RTF 1.862.
- Qwen 7.14, sample 2, tiny German, one warmup plus three runs:
  7.000 s median, RTF 1.823, 3.11% maximum deviation.
- Chatterbox 7.14, sample 2, tiny German, one warmup plus three runs:
  2.832 s median, RTF 0.668, 2.04% maximum deviation.
- Qwen 7.14, sample 1, cold 166-word medium English shape:
  110.529 s wall, 60.32 s audio, RTF 1.832. This is a single cold-shape
  robustness result, not a stable-series statistic.
- Qwen 7.2.1 tiny English, three warmups plus ten runs:
  8.816 s median, RTF 2.449, 4.35% maximum deviation.
- All automatic finite/non-silent/duration/peak/clipping/sample-rate checks
  passed.

Sample 2's draft transcript is incomplete/uncertain. It proves the path can
run and supplies a difficult shape, but it cannot support a cloning-quality
claim until manually corrected.

The versioned corpus also includes short German, medium German, and 506-word
long English cases. A full long-form and 100-generation soak are Phase 1
qualification gates for shortlisted changes, not required to identify the
Phase-0 bottlenecks.

## ROCm 7.14 installation finding

The first 7.14 environment imported Torch and enumerated the RX 9070 XT but
failed its first matrix multiplication with `hipErrorInvalidImage`. The
initial driver-incompatibility assumption was wrong.

ROCm 7.14's modular packages have two independent device-extra layers:

```text
rocm[libraries,device-gfx1201]  -> ROCm architecture code objects
torch[device-gfx1201]           -> PyTorch architecture code objects
```

Installing only the first layer produces the misleading “device visible,
kernel invalid” state. Installing Torch's extra added
`amd-torch-device-gfx1201` and `amd-torch-device-gfx12-0`; a real FP16 GPU
matrix multiplication then passed. Both setup scripts and
`requirements-rocm.txt` now encode this contract.

## Assumptions retained

- Full Qwen ICL remains the default cloning-quality baseline.
- ROCm 7.14 / Torch 2.12 is worth continuing for Qwen on this hardware.
- Engine-specific environments/processes are acceptable and increasingly
  justified because one runtime is not optimal for both measured engines.
- The mixed Torch 2.12/Torchaudio 2.11 combination is usable for these
  measured engine paths, but remains pinned and explicitly tested.
- Fixed-seed identical-shape series measure best-case throughput; cold shapes,
  voice switches, varied seeds, long-form, and soak tests remain separate.

## Rejected or corrected assumptions

- **Rejected:** ROCm's `device-gfx1201` extra is sufficient. Torch needs its
  own identically named extra.
- **Rejected:** the 7.14 kernel error demonstrated a bad/incompatible driver.
  The same driver passed once the Torch code-object wheels were installed.
- **Rejected:** ROCm 7.14 is an unconditional speedup. Qwen improved;
  Chatterbox regressed materially.
- **Rejected:** matching Torch and Torchaudio 2.12 wheels exist in the AMD
  7.14 index. Torchaudio topped out at 2.11 on the checked date.
- **Rejected:** RTF alone is a fair Qwen cross-runtime comparison. Output
  frame counts changed; report both wall time and normalized throughput.
- **Rejected:** prepared Chatterbox conditionals are a major latency lever for
  this workload. Conditioning is only about 1% of warm wall time.
- **Rejected:** a cached Whisper directory guarantees no network/cache write.
  The first transcription exposed a cache-root mismatch; timed TTS runs now
  set the intended cache root before imports and run offline by default.
- **Corrected:** a `flash-attn` warning does not imply Qwen SDPA fell back.
- **Corrected:** the existing completed-WAV `/generate/stream` path has no
  real incremental time-to-first-audio.

## Implemented files

- `AGENTS.md`: new mission, upstream strategy, runtime/engine/benchmark
  contracts, quality gates, and ROCm modular-wheel guardrail.
- `CLAUDE.md`: concise entry point and exact commands.
- `HANDSOFF.md`: this evidence and continuation record.
- `backend/benchmarks/phase0.py`: standalone direct-engine harness,
  instrumentation, summaries, truthful unsupported metrics, optional
  non-comparable profiler pass.
- `backend/benchmarks/phase0_corpus.json`: fixed EN/DE tiny through long corpus.
- `backend/benchmarks/README.md`: reproducible Windows protocol plus retained
  Linux backport notes.
- `backend/tests/test_phase0_benchmark.py`: unit tests for corpus, summaries,
  quality checks, and helper behavior.
- `scripts/setup-rocm-windows.ps1` and `scripts/setup-rocm-linux.sh`: isolated
  ROCm 7.14 installation, conservative gfx detection/override, both device
  extras, and real kernel validation.
- `backend/requirements-rocm.txt`, `backend/tests/test_rocm_requirements.py`,
  and `justfile`: ROCm 7.14 modular pins/setup routing.
- `.gitignore`: local reference data, generated results, and versioned venv
  patterns remain uncommitted.

Local-only `test data/manifest.local.json` contains hashes and technical
metadata for both samples. Draft transcript files and all raw results stay
ignored.

## Tests and profiler status

Already passed during implementation:

- six focused Phase-0 unit tests;
- Ruff for the new benchmark code/tests;
- PowerShell parser check and automatic RX 9070 XT -> `gfx1201` dry run;
- `bash -n scripts/setup-rocm-linux.sh`;
- pip resolution of the official modular packages;
- real Torch 2.12/HIP 7.14 FP16 GPU matrix multiplication;
- runtime probe plus Qwen and Chatterbox generation in both environments;
- `git diff --check`.

`torch.profiler` completed on this native Windows ROCm runtime but exposed no
ROCm GPU activities (and no usable activity events). `profile.json` records
`available: false`; kernel-launch and synchronization counts remain `null`
with a reason. Use ROCprofiler on a supported platform rather than fabricating
counts or contaminating baseline timings.

Final validation:

- focused suite in environment A: `8 passed, 1 skipped` (the opt-in,
  heavy clean-install test);
- focused suite in environment B: `8 passed, 1 skipped`;
- Ruff: all checks passed;
- broad suite, using a writable repository-local `--basetemp` and excluding
  one independently broken collection module: `170 passed, 7 skipped,
  2 failed`. The two unrelated existing failures are
  `test_amd_gpu_detect.py::test_no_amd_via_wmi` (the real HIP fallback remains
  visible despite the test mocking only WMI) and
  `test_progress.py::test_hf_progress_tracker` (no callback captured).
- Unexcluded broad collection also has an existing import-layout failure in
  `test_profile_duplicate_names.py`: it imports `database` as top-level while
  `database.models` uses a package-parent relative import.

No focused failure was introduced by Phase 0. The three broad-suite issues
were not changed because they are outside this task's benchmark/runtime scope.

## Risks and recommendations

1. Adopt 7.14 for continued Qwen work, not yet as an unqualified release
   default. First perform fixed-model ASR plus blind listening on saved A/B
   outputs because generated frame counts changed.
2. Keep Chatterbox on 7.2.1 for now. Next runtime experiment is an isolated,
   aligned Torch/Torchaudio 2.11 ROCm 7.14 environment; accept it only if the
   10-run T3 regression disappears.
3. The next Qwen optimization target is CodePredictor, then the remaining
   Talker decode. Attention and codec work are no longer the dominant warm
   path on 7.14.
4. Add a second-voice switch inside one resident process and separate first
   global MIOpen initialization from per-voice conditioning. Investigate
   solver cache/prewarm and workspace warnings before calling cold latency
   acceptable.
5. Preserve stage/frame metrics in every future A/B. A nominal wall/RTF gain
   without stable output work and quality evidence is not sufficient.
6. Linux 7.14 setup is implemented and syntax-checked but was not executed on
   Linux hardware in this session.
7. The Radeon power profile was not programmatically captured or pinned in
   the result schema. Stable warm variance is acceptable, but future
   cross-session comparisons should record the selected driver/power profile.

## 2026-08-03 roadmap reconciliation and Phase-2 cache work

### Roadmap audit

- `ROADMAP.md` is now the canonical project plan and is byte-identical to the
  user-provided `Roadmap-Initial.md` import. `ROADMAP-STATUS.md` maps every
  relevant Phase-1/2 requirement to current evidence and open gates.
- At the time of this historical audit, canonical Phase 1 required written
  Windows and Linux compatibility, so Windows produced only an engine-scoped
  partial-adoption decision. The later 2026-08-03 user scope change supersedes
  that gate: Windows Phase 1 is complete and Linux is backlog.
- Model-level Qwen FP16/BF16 and SDPA/eager comparisons were not done. They
  remain Phase-2 actions and also complete the requested Phase-1 runtime
  characterization. Kernel smokes are capability evidence only.
- Both local stacks passed finite FP16/BF16 matrix multiplications and a simple
  `torch.cuda.CUDAGraph` capture plus two replays. Torch 2.12 exposes
  `torch.accelerator.Graph`, but construction failed in native Windows HIP
  with `RuntimeError: Graph is not supported on device type: cuda`.

### Qwen prompt-cache correction

The existing global prompt cache had two concrete Qwen defects:

1. qwen-tts 0.1.1 returns `list[VoiceClonePromptItem]`. Voicebox stored the
   list, but `PyTorchTTSBackend.create_voice_prompt` accepted cached values only
   when they were a dict or legacy tensor. A warm list hit therefore fell
   through and repeated prompt creation.
2. The secure `torch.load(..., weights_only=True)` disk path could not restore
   Qwen's prompt dataclass and deleted the cache file as if it were corrupt.

Implemented behavior:

- cached Qwen prompt-item lists are returned unchanged, preserving reference
  text needed for full-ICL tokenization;
- live prompts use a threadsafe LRU with default limits of 8 entries and 512
  MiB of recursively counted tensor bytes;
- `VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES` and
  `VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES` override those limits; zero disables
  live retention;
- unchanged path/size/mtime/ctime/transcript combinations memoize the existing
  content-based key and avoid rereading the full audio within the process;
- Qwen's installed `VoiceClonePromptItem` is narrowly allowlisted for
  weights-only loading; unrestricted pickle loading remains forbidden;
- Qwen model unload clears live prompt objects before emptying the device
  cache, while persistent disk files remain available;
- Phase-0 runtime records now include both cache-limit overrides.

Actual ROCm 7.14 offline prompt smoke, corrected sample 2:

- first call: cache miss, 45.791 s including lazy 1.7B model load and global
  initialization; do not report this as prompt-only time;
- second call: cache hit in 0.019094 s and the exact same list object;
- live LRU before unload: 1 entry / 32,512 tensor bytes;
- after model unload: 0 entries / 0 tensor bytes;
- separate safe process-style disk round-trips in ROCm 7.2.1/Torch 2.9.1 and
  ROCm 7.14/Torch 2.12 restored `VoiceClonePromptItem` lists and matching
  tensor values.

The smoke did not synthesize audio. Generation parity, multi-profile eviction,
cross-runtime behavior, and peak/steady VRAM still require measurement.

### Tests and checks

- new cache unit suite: `5 passed`;
- cache plus Phase-0/Phase-1 focused suite: `18 passed` in the ROCm 7.2.1
  reference environment and `18 passed` in the ROCm 7.14 candidate;
- Ruff passed for cache, Qwen backend, benchmark, and focused tests;
- `git diff --check` passed before the final documentation update;
- actual qwen-tts in-process list hit/unload accounting passed on ROCm 7.14;
- safe Qwen dataclass disk round-trip passed on ROCm 7.2.1 and 7.14;
- runtime probes were refreshed for ROCm 7.2.1/Torch 2.9.1 and ROCm
  7.14/Torch 2.12 on 2026-08-03.
- broad reference-environment suite, excluding the independently broken
  `test_profile_duplicate_names.py` collection file and the complete heavy
  `test_rocm_build.py` PyInstaller module: `174 passed, 7 skipped, 2 failed`.
  The two failures are the same pre-existing
  `test_amd_gpu_detect.py::TestAmdGpuWindows::test_no_amd_via_wmi` and
  `test_progress.py::test_hf_progress_tracker` failures documented in Phase 0
  and Phase 1.
- An initial broad attempt used a Windows-backslash node ID for `--deselect`;
  it did not exclude the ROCm E2E build, hit the 304-second outer timeout, and
  left the pytest/build processes alive. Both exact command lines/PIDs were
  verified and terminated before the corrected broad rerun. Do not copy that
  deselect form; ignore the module or use a valid pytest node ID.

### Files changed in this session

- `.gitignore`: ignore repository-local Pytest `.tmp*` basetemp directories.
- `ROADMAP.md`: canonical import of the user-provided roadmap (content matches
  `Roadmap-Initial.md`).
- `ROADMAP-STATUS.md`: phase mapping, requirement audit, evidence, and exact
  continuation.
- `AGENTS.md`, `CLAUDE.md`: byte-identical context-free entry point.
- `HANDSOFF.md`, `Handsoff-Phase1.MD`, `Changelog_Fork.MD`: corrected phase
  naming and session continuity.
- `backend/utils/cache.py`: bounded LRU, byte accounting, key memoization,
  safe Qwen disk load, diagnostics, and memory-only invalidation.
- `backend/backends/pytorch_backend.py`: actual Qwen list hits and unload
  invalidation.
- `backend/benchmarks/phase0.py`, `backend/benchmarks/README.md`: cache runtime
  overrides and corrected roadmap terminology/semantics.
- `backend/tests/test_voice_prompt_cache.py`: hash, LRU, budget, disk, and Qwen
  list-hit tests.

### Unresolved risks

1. Tensor-byte accounting is a conservative object traversal, not allocator
   reserved-memory accounting. It must be paired with peak/steady VRAM records.
2. Stable profile/revision IDs are not threaded into the backend yet. The first
   request in a process still hashes reference content; only subsequent
   unchanged references use the memo.
3. The cache is shared across engines. Qwen unload intentionally clears all
   live prompt objects so stale device tensors cannot survive a model/runtime
   switch; disk fallbacks remain.
4. Only Qwen's known installed dataclass is allowlisted. Unknown custom pickle
   globals continue to fail closed and their cache file is removed.
5. No generation output was produced by the cache smoke, so no quality or
   waveform-parity claim follows from it.

## 2026-08-03 production workload and ROCm 7.14 feature evaluation

### Platform decision

- Linux tests, execution, profiler work, packaging, and Linux-specific
  optimization are deliberately deferred to the backlog. Preserve portable
  capability gates and backport later; do not spend current time on Linux.
- Canonical Phase 1 is complete for the active Windows target. Use ROCm
  7.14/Torch 2.12 for Qwen and ROCm 7.2.1/Torch 2.9.1 for Chatterbox.

### Benchmark corrections

The old stable series remains useful as a best-case microbenchmark but was not
production-realistic. `backend.benchmarks.phase0 --workload production` now:

- enforces 100–1500 characters in exact `100-400`, `400-900`, and `900-1500`
  buckets;
- changes text and deterministic seed every request;
- consumes a local manifest with at least two MP3+transcript pairs of different
  durations and alternates them between requests;
- measures reference preparation inside every cold-reference request;
- labels Qwen Base as the 12 Hz pipeline and never pools it with 25 Hz;
- emits seven normalized pipeline stages with wall seconds, request share,
  stage RTF, and truthful null TTFB;
- supports synchronized stage-boundary wall attribution separately from
  deferred-event throughput A/Bs;
- requires 30 measured production requests for ten observations per bucket.

Final focused benchmark/cache tests pass in both environments (`22 passed` on
ROCm 7.2.1 and `22 passed` on ROCm 7.14). Ruff and `git diff --check` pass.
The practical broad reference suite, excluding the known broken collection
module and heavy ROCm PyInstaller build module, reported `178 passed, 7
skipped, 2 failed`. The failures are the same pre-existing AMD-WMI mock and
tqdm progress-callback failures documented above. All generated production
WAVs passed automated waveform checks.

### Measured production bottlenecks

Qwen 7.14 BF16/SDPA synchronized attribution, one request per bucket:

- 322 chars: 33.72 s, RTF 1.833, AR decode + MTP 97.73%;
- 441 chars: 65.45 s, RTF 2.700, AR decode + MTP 95.32%;
- 1119 chars: 165.09 s, RTF 2.677, AR decode + MTP 96.95%.

CodePredictor alone was 24.53 s, 46.03 s, and 118.27 s. Text,
reference decode/encode, and AR prefill were individually below 0.3%.

Chatterbox 7.2.1 production attribution changed the priority:

- 322 chars: T3 84.68%, S3Gen 13.65%;
- 441 chars: T3 38.94%, S3Gen 59.75%;
- 1119 chars: T3 39.28%, S3Gen 60.06%.

Reference conditioning remained below 1%. For medium/long production inputs,
S3Gen—not T3 or prepared conditionals—is the first Chatterbox target.

### ROCm 7.14 feature results

- legacy `torch.cuda.CUDAGraph` capture/replay passes;
- new `torch.accelerator.Graph` fails to construct on native Windows HIP;
- `torch.compile` fails with `TritonMissing`; do not add Linux-only Triton to
  the Windows runtime;
- PyTorch profiler still exposes zero GPU events;
- expandable allocator segments pass a smoke but show no small-test reserved
  memory improvement;
- FP16 semi-structured 2:4 compression access-violates inside
  `torch_hip.dll::_cslt_compress` on gfx1201 and is blacklisted;
- full-model FP16 is mixed/rejected as default: normalized throughput
  `-1.0%`, `+21.1%`, `-7.1%`, with a 24.2% long wall regression and higher
  long peak memory;
- eager attention is decisively worse than SDPA: normalized throughput
  `-32.4%`, `-33.7%`, `-22.2%`.

The realistic 7.14-vs-7.2.1 Qwen comparison favored 7.14 by 19.4%, 148.5%,
and 47.3% normalized throughput across the buckets. The largest result includes
7.2.1 changing-shape codec stalls and is a single observation, not a stable 2×
claim.

### Quality and backend/UI gate

The FP16/BF16 Whisper-small WER pairs were `0.040/0.020`, `0.035/0.035`, and
`0.594/0.588`. These `n=1` dtype results and the non-segmented long WER are now
superseded; Session N+1 identified one-window ASR truncation. Blind listening
for the new clips remains unscored. “Very close” is defined in
`ROCM-714-EVALUATION.md` and the benchmark README.

Voicebox already has custom voice/sample/transcript persistence and a serial
generation queue, but the optimized external ROCm daemon and runtime dispatcher
do not exist. The stable backend has not reached 2×: runtime is about 1.36× on
the stable Qwen series and opt-in Fast CodePredictor adds 1.079×; Chatterbox
7.14 regresses. No new test UI or ROCm version dropdown was built.

### Files changed in this session

- `backend/benchmarks/phase0.py`, `phase0_corpus.json`, `README.md`: production
  workload, reference manifest rotation, synchronized seven-stage schema,
  bucket summaries, truthful stability/TTFB, dtype A/B, and documentation.
- `backend/benchmarks/phase1.py`: preserved voice-switch compatibility with the
  new reference contract.
- `backend/backends/pytorch_backend.py`: opt-in `VOICEBOX_QWEN_DTYPE` with BF16
  default and CPU FP32 fallback.
- `backend/tests/test_phase0_benchmark.py`: production corpus/reference/stage
  and dtype tests.
- `ROCM-714-EVALUATION.md`: official-feature audit, results, hypotheses,
  leverage ranking, quality definition, and UI gate.
- `ROADMAP.md`, `ROADMAP-STATUS.md`, `HANDSOFF.md`, `Changelog_Fork.md`,
  `AGENTS.md`, `CLAUDE.md`: active Windows scope and zero-context continuation.

## Superseded Session-3 exact next action

Session 3 ranked static buffers plus CodePredictor/Talker graph capture first.
Session N+1 invalidated that ordering by measuring a material batching gain and
showing that batching changes graph shapes. Do not execute the old ordering;
use the final exact-next section below.

## 2026-08-03 Session N+1 diagnosis before optimization

### Measurement and evaluator corrections

- `phase0` schema 3 makes inference ms/generated acoustic frame primary,
  reports frames on every request, summarizes median/Q1/Q3/IQR, and enforces
  ten observations per compared bucket with `--comparison-run`.
- `--production-bucket` supports a valid one-bucket comparison. Completed
  requests are checkpointed immediately to `records.jsonl`, protecting a long
  run from later timeout/runaway loss. Wall and RTF are secondary.
- The old FP16/BF16 and ROCm 7.14/7.2.1 `n=1` tables remain as historical
  shape smokes but are explicitly superseded as A/B evidence because output
  frames drifted.
- `phase1 asr-quality` now transcribes in 28-second segments, measures silence
  and pause lengths, checks repeated n-grams and final-tail coverage, estimates
  expected duration/12 Hz frames from good short/medium clips, and writes
  `pause-lengths.csv` plus `pause-length-distribution.svg`.

### Valid Qwen baseline and long-bucket diagnosis

ROCm 7.14/Torch 2.12, Qwen 1.7B Base 12 Hz, BF16, SDPA, full ICL, upstream
CodePredictor, cold references, three warmups, 30 measured production requests:

| Bucket | Median ms/frame | IQR | Median frames | Median wall | Median RTF |
|---|---:|---:|---:|---:|---:|
| 100–400 | 156.140 | 43.272 | 224.5 | 36.748 s | 1.963 |
| 400–900 | 156.882 | 21.031 | 420.5 | 65.854 s | 1.970 |
| 900–1500 | 166.393 | 34.118 | 832.0 | 145.999 s | 2.084 |

The earlier long WER 0.594 was a fixed-ASR evaluator defect: one Whisper
window silently omitted the tail of 60–72 second WAVs. Segmented evaluation of
the ten long baseline clips gives median WER 0.043, zero loop flags, zero
tail-drop flags, and zero estimated missing final words. Generated/expected
duration median is 1.026 (range 0.885–1.111); generated/expected 12 Hz frames
median is 1.068 (0.922–1.157). Median/maximum longest internal pause is
0.56/0.72 seconds. Baseline wall is therefore slow but not mostly unusable
generation.

### CodePredictor classification

Qwen produces codebook 0 in Talker, then CodePredictor serially generates 15
residual codebooks in Python/Transformers. Each acoustic frame triggers 16
CodePredictor completion polls. Residual codebooks are uniform at about
6.7–7.1 ms/call; their summed HIP event spans cover 90.3–90.7% of
CodePredictor wall, leaving about 10.8–11.3 ms/frame outside layer regions.

Classification: **unresolved between compute, memory bandwidth, and launch
overhead**. Layer coverage rules out Python outside the residual forwards as
dominant, but HIP spans include launch gaps inside each forward. Exact launches,
active-kernel time, and compute/memory counters are unavailable because native
Windows PyTorch profiling exposes no GPU activities. Outer HIP event spans are
stream elapsed intervals that include idle gaps; their approximately 1.00
event/wall ratios are not occupancy or an honest GPU busy fraction. Graph work
remains blocked and no graph code was written.

### Batching and process diagnostics

Installed qwen-tts supports batch decode: padding, attention masks, per-row EOS,
finished-row padding, and per-row trimming exist. The Voicebox adapter remains
scalar. A benchmark-local two-chunk padded batch (50 ms crossfade) measured ten
long requests at 119.149 ms/frame median (IQR 29.685), 830.5 median frames,
100.659 s wall, and RTF 1.493. This is 1.40× faster than unchunked. Segmented
Whisper gives median WER 0.040, worst 0.115, and zero loop/tail flags. Human
listening for boundary/prosody continuity remains open, so this is not a
product feature or passed quality gate.

Serial chunking is unsafe: request 7 generated a 677.15-second runaway, about
ten times expected audio and about 29 minutes of unusable work. The run timed
out after nine WAVs and is excluded from comparison. The processes were
verified and stopped. Per-request checkpointing was added afterward.

A tiny fixed-shape ten-request control measured 153.098 ms/frame (IQR 5.739),
6.438 frames/s. Two concurrent ten-request processes measured 192.176 (IQR
33.632) and 189.630 ms/frame (IQR 34.042), but delivered 10.519 frames/s
aggregate: 1.63× control throughput. Reclaimable interleaving exists, but
scaling is sublinear because device contention is material. This supported
bounded batching as an N+1 hypothesis; N+5 now implements it for explicit
batch jobs. It still does not improve interactive single-request latency.

Chatterbox remains held: its S3Gen 60%-of-wall attribution is `n=1` until a
ten-per-bucket median/IQR baseline exists. Later stage pipelining should test
T3 of chunk N+1 overlapping S3Gen of N. Qwen waveform is below 3%, so the same
pipeline is not useful for Qwen.

### Files changed in Session N+1

- `backend/benchmarks/phase0.py`, `backend/benchmarks/README.md`: normalized
  contract, checkpointing, bucket selection, loop HIP-event diagnostics, host
  poll counts, and benchmark-local serial/batch chunk modes.
- `backend/benchmarks/phase1.py`: segmented fixed ASR, pause plot/data,
  expected duration/frame calibration, loop/repetition/tail checks.
- `backend/tests/test_phase0_benchmark.py`,
  `backend/tests/test_phase1_benchmark.py`: contract, checkpoint, chunk, pause,
  duration, and sequence-diagnostic coverage.
- `ROCM-714-EVALUATION.md`, `ROADMAP-STATUS.md`, `HANDSOFF.md`,
  `Changelog_Fork.MD`, `AGENTS.md`, `CLAUDE.md`: corrected evidence and
  zero-context continuation.

### Superseded Session-N+1 exact next action

1. Perform the blinded/human listening gate on saved unchunked versus batched
   long clips, concentrating on the 50 ms splice, prosody reset, speaker
   similarity, pronunciation, and artifacts.
2. If listening passes, design a bounded batch/chunk adapter contract with
   per-row EOS/runaway caps, explicit boundary metadata, fixed shape buckets,
   concurrency safety, and eager scalar fallback. Re-run 30 production and
   100-generation stability/quality gates.
3. Keep graph capture blocked until a valid method separates active-kernel time
   from launch gaps and classifies CodePredictor. If later justified, scope
   legacy `torch.cuda.CUDAGraph` to CodePredictor alone after batch shapes
   settle; never capture Talker in that experiment.
4. Hold Chatterbox until its ten-per-bucket baseline; then diagnose S3Gen and
   consider T3/S3Gen chunk pipelining.
5. Keep UI, Linux, Triton/compile, sparsity, blanket FP16, and runtime dropdown
   work out of scope until a stable median-based cross-bucket 2× passes quality.

## 2026-08-10 Session N+2 graph spike and batching decision

### Purpose and implementation

This project is currently research into the fastest repeatable AMD ROCm TTS
path. Qwen3-TTS is the vehicle, not the permanent abstraction boundary. A later
Voicebox contribution is possible, but this session optimized first and logged
the transfer boundary in `COMPATIBILITY-LEDGER.md`.

The new `--code-predictor graph` mode is Qwen-specific and opt-in. It captures
only the 15-residual-codebook CodePredictor loop using Transformers
`StaticCache`, fixed input/output buffers, and legacy `torch.cuda.CUDAGraph`.
It never captures Talker. Capture is lazy and keyed by scalar sampling shape;
unsupported layouts use the upstream eager path. A runtime capture/replay error
disables graph mode for the model instance, restores request RNG state, and
retries the complete request upstream.

Graph mode supersedes rather than stacks on the prior Fast CodePredictor. It
reuses the direct unrolled structure, but graph replay replaces the forwards.
This avoids maintaining two simultaneously active implementations while
preserving both modes as independent controls.

The third-party `andimarafioti/faster-qwen3-tts` source was inspected from
commit `a70afc0` in the ignored results tree. It supports 0.6B/1.7B Base full
ICL cloning as well as CustomVoice. Its implementation is model-library work,
not a drop-in Voicebox adapter; the local port was deliberately limited to
CodePredictor. External CUDA/NVIDIA performance claims remain external and
unverified on gfx1201.

### Mechanism and production measurements

A real 1.7B Base full-ICL CodePredictor input captured and replayed successfully
on gfx1201. Changed input changed the replay output, ruling out the simplest
stale-input-buffer failure. The fixed-input component microbenchmark measured
138.848 ms upstream versus 19.412 ms graphed, or 7.15×. Token sequences were
not identical because the StaticCache/RNG path differs; this is mechanism
evidence, not a parity claim.

Baseline D is ROCm 7.14/Torch 2.12, BF16, SDPA, upstream scalar
CodePredictor. The production comparison used ten observations in every exact
bucket, changing text/seed/reference, and reports median ms/generated acoustic
frame with IQR:

| Bucket | Baseline D median ms/frame | Graph median ms/frame | Graph IQR | Speedup | Graph median RTF |
|---|---:|---:|---:|---:|---:|
| 100–400 | 156.140 | 76.663 | 5.594 | 2.04× | 0.963 |
| 400–900 | 156.882 | 73.742 | 11.247 | 2.13× | 0.924 |
| 900–1500 | 166.393 | 72.081 | 1.882 | 2.31× | 0.904 |

All 30 waveform checks passed. Capture count stayed at one, no fallback was
recorded, peak allocated VRAM was 5.330 GiB, and steady allocated memory was
4.165 GiB at both the first and last requests. This is a model-library-layer
gain. It is Qwen-specific in its current implementation, not intrinsically
ROCm-specific, and should plausibly work on CUDA after qualification.

The 100-generation fixed-shape soak measured 67.953 median ms/frame, 2.418 IQR,
7.30% maximum deviation, one capture, no fallbacks, and zero allocated or
reserved memory growth. All 100 waveform checks passed. This is stability
evidence, not a production-shape speed result.

### Correctness and quality disposition

Segmented Whisper quality for the 30 graph outputs had overall median WER
0.0609, median CER 0.0281, no loop/tail flags, and plausible duration/frame
ratios. Short and medium bucket comparisons passed. Long median WER was 0.0526
versus baseline 0.0430, a 22.4% relative regression and outside the 5% gate.
The graph path therefore remains an explicit research/fast mode. Blind human
listening and isolation of StaticCache versus RNG/sampling parity are open.

Project RTF is wall time divided by generated audio duration. It is the inverse
of the common Qwen3-TTS ecosystem convention: our RTF 2.0 is their 0.5.

### Batching decision and applicability

Do not implement or sweep batch sizes 2/4/6/8 yet. Graph mode already delivered
the scarce all-bucket measurement and reached median RTF below 1.0, while its
long quality gate is unresolved. Stacking a chunk semantic change now would
obscure the quality cause. The existing two-chunk result remains a 1.40×
long-only diagnostic with listening open; short/medium benefit is unknown.

Graphs reduce decode-step cost and therefore helped every measured request
length. Chunk batching requires full text, completes as a unit, and neither
improves TTFA nor enables streaming. Real-time translation still lacks a true
streaming endpoint and TTFA measurement even though graph-mode median RTF is
now below 1.0.

### Chatterbox regression gate

One generation with waveform checks passed in each environment:

- ROCm 7.2.1/Torch 2.9.1: 28.126 s cold wall, 24 kHz output, all checks pass.
- ROCm 7.14/Torch 2.12: 48.268 s cold wall, 24 kHz output, all checks pass.

These `n=1` cold runs are regression smokes, not performance comparisons.
Continue using 7.2.1 for Chatterbox.

### Portability and successor-model assessment

Keep Qwen-scoped: its 15-codebook CodePredictor structure, 12 Hz multi-codebook
layout, exact predictor heads/embeddings, and full-ICL prompt handling. Extract
later only after a second model proves a shared interface: StaticCache plus
graph capture/fallback mechanics, fixed-buffer graph management, and the
bounded batching contract. Chatterbox has materially different T3/S3Gen stages,
so an abstraction now would be speculative.

To point the benchmark harness at a new model, add a load/generate/voice adapter,
define its acoustic-frame or token normalization, map observable stage hooks,
declare reference/prompt and runaway limits, and provide output sample-rate and
quality expectations. The production corpus, exact buckets, changing seeds,
checkpointing, JSONL/JSON/CSV/Markdown records, waveform gates, segmented ASR,
pause/loop/tail diagnostics, and comparison statistics are reusable.

Upstream readiness: the runtime install contract, BF16/SDPA selection evidence,
benchmark protocol, and capability/fallback pattern are portable. The current
Voicebox flag, telemetry, and private-qwen wrapper are fork-local until quality
passes. The CodePredictor-only StaticCache/CUDAGraph implementation, native
Windows HIP capability handling, 1.7B Base full-ICL result, and eager fallback
would fit a focused `faster-qwen3-tts` contribution; the core also plausibly
belongs in qwen-tts. No vendored dependency fork was committed.

### Files and exact next action

Core files: `backend/backends/qwen_predictor_graph.py`,
`backend/backends/qwen_optimizations.py`, `backend/benchmarks/phase0.py`,
`backend/tests/test_phase1_benchmark.py`, and documentation/ledger files.
Raw audio and records remain under ignored `backend/tests/results/`.

Final validation: Ruff passed; the contract-focused cache/benchmark suite
passed `27 passed` on ROCm 7.14; the benchmark-focused suite passed `22 passed`
in both ROCm environments; and `git diff --check` passed. The practical broad
7.2.1 suite reported `183 passed, 7 skipped, 2 failed`. The failures are the
same pre-existing AMD-WMI mock and tqdm progress-callback tests documented in
earlier sessions. An initial broad collection also entered the ignored
`faster-qwen3-tts` clone; the corrected run explicitly ignored
`backend/tests/results`.

1. Blind-listen matched upstream and graph outputs, emphasizing long-form voice
   similarity, pronunciation, prosody, and artifacts.
2. If the regression is audible or repeatable, isolate StaticCache semantics
   from RNG/sampling parity and rerun the long quality gate.
3. Only after graph quality resolves, decide on a bounded graph-aware batch
   sweep at 2/4/6/8 across all buckets with per-row EOS/runaway caps, fixed
   shapes, boundary metadata, measured peak VRAM, concurrency safety, and eager
   fallback.
4. Keep Talker capture, UI, retrospective A/B/C/D, Chatterbox tuning, Linux,
   Triton/compile, sparsity, blanket FP16, and upstream PR work out of scope.
