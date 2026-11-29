# North Star harvest — audio, Creator, production service (2026-11-29)

Requested by the owner at the end of the played-dialogue session: not a session harvest, but theses about what was
actually built, what is still in it, and how Voicebox becomes substantially stronger. Nothing was implemented or
rendered for this document; the facts in the appendix were read from the owner's store and the code.

It does not repeat: ADR-0015 and `2026-11-29-dialogue-played.md` (the slice), `2026-11-25-north-star-production.md`
(method map, H66–H76, M7–M10, ideas A–H, I1–I5), `2026-11-25-creator-retrospective-and-bets.md` (H1–H6). Where an
idea there is the same idea, it is named, not retold.

**Four kinds of statement — never mix them:**

| Tag | Meaning |
|---|---|
| **[K]** | measured or read from code/data (date and source in the appendix) |
| **[H]** | heard and judged by the owner (one listener) |
| **[P]** | plausible hypothesis, not confirmed |
| **[V]** | North-Star vision, speculative |

**Standing caveat — the open gate.** The owner has not heard the played mode: the experiment `dialogue-played` is
unanswered (stated again by the owner on 2026-11-29, while this document was written). Nothing here assumes it
sounds better, and it may sound worse. Every item below says whether it depends on that verdict:
**(independent)** can be judged and built whatever the answer is; **(after the verdict)** must not be started,
ranked or made a default before it. Nothing is to be added to the experiment until the owner has answered it or
asks for more.

---

## 0. What was actually built (a steeper reading)

Not a TTS front end. Three things that are rarer than a voice model:

1. **A compiler with provenance.** Text → atoms → annotated segments → takes → picks → an immutable cut, where every
   state is *derived* (what a take was rendered from decides whether it is current). That is why "change one line"
   re-renders one line [K] and why going back is free [K].
2. **A montage that is a pure function of a document.** The same state mixes to the same bytes [K]. Timing, music
   and now dialogue are layers of the cut, never of the recordings.
3. **A place where judgement is stored**: verdicts on takes, a decision log, listening experiments with blind sides.

The unbequeme part: (3) is the most valuable asset and the least used. Fifty verdicts are stored; not one has ever
changed what the system does (thesis C1). And the newest capability, word times per take, is used for captions and
turn gaps — about a tenth of what it makes possible (thesis A1).

**Keep without discussion:** derived state; immutable cuts as the only source of exports; the user's words never
retyped by a model; reasons instead of scores; note → plan → apply; the classic path; honest labels.

**Would build differently today:** every take should carry a *performance record* (words, pauses, prominence, level,
pace) written once, in idle time, never during a render. Today's on-demand alignment (ADR-0015, decision 5) is right
for cost and wrong as an end state: A1, A2 and C2 all want every take aligned. "Deferred, not skipped" is the fix.

---

## 1. Audio North Star

### A1 — The take is not the line

- **Chance.** One passage = one render = one file is an assumption, not a law. Word alignment makes any span of any
  take addressable [K: the end of the written words was found in 5 of 5 run-on takes; 167 of 167 words measured].
  The run-on interruption is the first member of a family:
  - *run-in*: a short reply rendered inside a longer utterance and cut out ("Nein." is rarely said alone);
  - *comping*: the first clause of take 1 and the rest of take 2, joined at a pause — what every music and dialogue
    editor does, done by hand once in the showcase (split scream line);
  - *surgical retake*: one sentence of a long narration passage re-rendered and spliced, instead of the passage;
  - *pause editing*: lengthen or shorten a pause *inside* a take by milliseconds, without rendering;
  - *trailing off*: a line that gives up (`…`) rendered with its continuation and faded.
- **Need.** Short lines are the weak spot three times over: fragile (4 of 44 with word errors, harvest 11-25),
  expensive (fixed cost per batch, L-2026-11-50), and abrupt — one of the owner's two written notes says of „Ja.":
  "add a little length, not abruptly spoken" [H]. Long narration has the opposite problem: one slip costs a
  paragraph.
- **Why Voicebox.** Per-take word cache, a cut that already places pieces by sample, fingerprints that say what a
  piece was rendered from. Nothing new has to be invented, only allowed: a pick that is a *composite*.
- **Against.** A splice between two takes can differ in pitch, level and noise floor: seams [P, never measured]. A
  carrier phrase changes the prosody of the embedded word (list intonation). Every member that adds words inherits
  the played slice's open question: is audio rendered from words nobody wrote acceptable at all? If the owner
  rejects the run-on in `dialogue-played`, run-in is dead and only the members that add no words remain.
  Provenance gets harder: "which take is this" becomes "which takes".
- **Test.** (1) No rendering: 249 passages in the owner's store have two takes [K]; build comps at the longest
  inner pause for twenty of them, blind A/B comp against the better original — measures seam audibility. (2) Small:
  ten short replies alone against in a carrier, cut by alignment.
- **Verdict.** *Short term* for pause editing and surgical retakes (they add no words and speed up narration;
  independent). Run-in and comping *after the verdict*: they inherit its answer about unwritten words.

### A2 — The director can read a performance without hearing it

- **Chance.** Idea B of the owner, made concrete. No cloud model may receive audio (invariant), and no measure
  hears acting. But a take can be written down as a *prosody transcript*: its words with pauses in milliseconds,
  the word that carries the main accent, the final contour, pace against the voice's own median, level. A language
  model can read that against the direction and the text: "the accent is on *der*", "a statement that rises",
  "no pause before the punchline". Its answer is the same plan object a user's note produces — no new machinery
  downstream.
- **Need.** The owner's one heard complaint about directed narration was odd stress [H, L-2026-11-60]; his other
  note is "zu schnell" [H]. Both are of exactly this kind, and the current screen sees neither.
- **Why Voicebox.** Word times exist; `heard_timing` already carries measured facts into the director's prompt
  [K, tested against fakes]; the revise loop exists.
- **Against.** Pitch trackers are noisy on expressive synthetic speech; acoustic prominence is not perceived
  stress; the history of the selection rule (five revisions, one harmful, harvest 11-25 §1.5) is a warning against
  trusting a new measure. With 7 not-good verdicts in 50 [K] nothing can be validated today. An automatic gate
  built on this would probably hurt.
- **Test.** No rendering: (1) write the transcript for the 50 heard takes and the eight A/B pairs of
  `creator-telling-lively` (the owner's choices and notes exist); does a model that reads only transcripts side
  with the owner more often than chance? (2) Collect labels going forward: one more key in the listening queue
  ("stress") costs nothing.
- **Verdict.** *Prepare* (independent). Build the transcript as an analysis and labelling aid first; let it
  propose, never gate.

### A3 — The scene is the missing unit; a room comes before an ensemble

Self-correction first: the played harvest ranked *ensemble takes* (pick the best sequence among several takes per
line) as the next lever. Three things speak against that ranking. It needs an objective, and our objectives have a
record of misleading [K]. It costs two to three times the rendering. And independent draws cannot contain a
response that no draw has — selection does not make actors listen.

- **Chance, part one (cheap): the acoustic scene.** The montage adds takes into digital silence [K, `mix.assemble`]:
  between two lines there is nothing, and every take switches its own noise floor on and off. Missing room tone is
  the classic tell of assembled dialogue. A continuous room tone, one light shared room, a position per character
  and a little bus glue cost no rendering; the music layer (beds anchored to passages, ducking) can carry an
  ambience per scene almost as it is.
- **Chance, part two (research): conditioned rendering.** The showcase found that the last two seconds of context
  decide a delivery [H, n = 1, harvest 11-25 §2.2.3]. Rendering a reply with the tail of the scene in context —
  the speaker's own previous take, possibly the partner's line — is the nearest thing to hearing each other this
  model family offers.
- **Against.** Part one: room tone under narration may be unwanted; "same room" may not be what "wooden" means.
  Part two: identity bleed, a bad take poisoning the next, sequential rendering that gives up batching, and
  in-context rows on the served path are still open (since session 23).
- **Test.** Part one, mix only: the existing takes of *Der Umzug* and a *Castle Victoria* excerpt with and without
  room tone and room — one more blind trial beside `dialogue-played`. Part two: six lines in the harness, heard.
- **Verdict.** Part one is the cheapest experiment in this document and independent of played (it can be made
  on the classic mix) — but it is another listening task, so it waits until the owner has heard the first one.
  Part two a *research bet after the verdict*. Ensemble selection only where candidates exist anyway — not a
  slice of its own.

### Self-critique of the played slice

- **"The director was not the weak layer" is under-supported.** It rests on one scene that I wrote, with dashes
  where interruptions belong. Whether line directions are *audible* at all is still hypothesis H3 of the
  retrospective. The director writes eighteen words of prose to an instrument that mostly answers in pace and
  energy; the transfer function is unknown. A cheap map (thirty directions × three voices, acoustic deltas against
  the undirected take) would say how many distinguishable deliveries exist — if it is a dozen, a heard *palette*
  per voice beats free text (compare M8, the troupe).
- **The timing numbers are folklore.** 260/300/330/430/560 ms, the tempo factors, 40/380/220/900 were never
  listened to in isolation. Classic hid their errors under 150–270 ms of slop; played makes them exactly audible,
  errors included. 135 ms between heated turns may simply be rushed. A *timing ladder* (the same takes at three
  tempi) is a mix-only A/B and should follow the first verdict.
- **I optimised what I could measure.** Timing is measurable, so timing got fixed. The owner's word was "hölzern",
  which may be about performance. The experiment's trial `streit-nur-timing` exists to tell these apart.
- **One listener, one scene** decides a default. Before played becomes the default, the same trials on one English
  scene and one podcast-style exchange.

---

## 2. Creator North Star

### C1 — The verdict loop is the product's engine, and it is open

- **Finding** [K, 2026-11-29, n = 50, one listener, appendix]. Of 50 stored verdicts 43 are *good*. All 17 heard
  takes the screen had *failed* were judged good; of roughly 35 heard takes carrying a word doubt, 2 were sent
  back. Conversely, of 10 heard takes the screen passed, 3 were not good. The 17 failures are from one work with
  English lines in a German work: the word check transcribes in the work's language, not the line's. The screen's
  level, in this sample, does not predict the ear in either direction.
- **Chance.** Stored judgement, used three ways: (a) *calibration* — thresholds and reasons per code follow
  verdicts (and the line's own language): fewer false retakes (7 % of all takes are automatic retakes [K]) and,
  more important, a listening queue that stops asking about what the owner always accepts; (b) *taste memory per
  work* — what was heard as good or wrong becomes a few lines of text for the director ("in this show Hedwig's dry
  lines work undirected"), so a recurring format gets better with every episode; (c) *good takes as material* —
  examples in context, a palette.
- **Need.** The owner's listening time is the scarcest resource of every production; today it is spent on doubts
  that are mostly false and saved on passes that are sometimes wrong.
- **Why Voicebox.** The verdicts, the measures beside them (`GET works/<w>/heard`) and the decision log exist. The
  handoff has named this as the next action since session 26; it was never done.
- **Against.** The sample is small, dominated by one work, and biased: the queue shows doubted takes, so misses
  are under-counted — relaxing the screen is the easy and possibly the wrong half. A taste memory can freeze early
  accidents into a style.
- **Test.** No rendering: re-run the word check of the 17 takes with the line's language; count what remains.
  Then the table per reason code that the handoff asks for; change a threshold only with ten verdicts behind it.
- **Verdict.** *Short term, first* (independent). Best ratio of value to effort in this document, and it makes
  the standard production faster, not slower.

### C2 — Edit the result, not the settings

- **Chance.** People perceive moments in time; the Creator offers passages in a script and tabs that mirror the
  pipeline. With word times, every instant of a mix resolves to a word, a passage, a take, an entry, a music
  section and a level. North Star: while listening, mark the moment and say what is wrong in plain words; the
  Creator answers with what is measurably there ("this reply starts 287 ms after *gesagt*; the take is 12 % faster
  than this voice's median") and a plan. Tabs become lenses on one timeline. Where the system cannot decide, it
  asks the way the Listening Lab does — a blind A/B of two mixes inside the production — because choosing between
  candidates is the owner's most efficient contribution [H, harvest 11-25 §5.1; compare M10].
- **Need.** "This reaction comes too late" is a statement about a second of audio, and today it has to be
  translated into a passage, a field and a number by the user.
- **Why Voicebox.** Note → plan → apply exists; measured timing reaches the director [K]; versions and draft mixes
  make trying safe; the Lab's blind trials exist as code.
- **Against.** A new surface is a risk to the simplicity that is the product's first rule; the retrospective says
  "not more controls". This has to *replace* controls to be worth it, which only use can show.
- **Test.** No UI: a resolver `time → {word, passage, measured facts}` feeding the existing note flow; ten real
  notes of the owner on one real production, given only a time and a sentence. How many produce the right plan?
- **Verdict.** The resolver *short term* (small, and the service needs it too: "fits the scene change" is a time).
  The surface *mid term*, after the resolver has earned it.

### C3 — Progressive production: sound first, quality behind the playhead [V]

- **Chance.** A production is one pass at one quality today. Rendered in passes ordered by value it becomes
  something else: a fast first pass that is audible almost at once, then refinement only where it pays — flagged
  takes, key moments, what the user is listening to. Compute stops being a setting and becomes a schedule; the
  user can stop at any point with a complete piece. This is also the honest form of "more effort for key scenes".
- **New situations.** The Creator as a *writing instrument*: an author, a dialogue or game writer hears a draft
  while writing and revises the text, not the audio.
- **Against.** The fast mode has never been run on real Creator audio [K, handoff]; two renders of one line cost
  more in total; a draft that sounds bad may poison the judgement of the text.
- **Test.** One part: time to the first audible mix in fast mode without screening against today. Later.
- **Verdict.** *Prepare*; it depends on C1 (knowing where refinement pays).

---

## 3. Voicebox as a production service

### What exists [K]

- **Server MCP** (`backend/mcp_server`, mounted at `/mcp`, upstream-shaped): `speak` (one line, a saved voice, an
  optional direction; plays on the speakers, lands in History; poll `generation_status`), `list_profiles`,
  `list_takes`, `design_voices`, `keep_voice`, `clone_voice`, `lab_takes`, `voice_analysis`, `speaker_space`,
  `voice_guide`, `capabilities`, `transcribe`, `list_captures`. It is an instrument: no script, no context between
  lines, no screening, no mix, no word times (the server has `POST /align`; the MCP does not offer it).
- **Creator operations** (`service.Creator`, the routes of `tools/studio/CREATOR.md`): create from a script,
  cast by note or by voice, produce with screening and retakes, revise by note with a plan, per-passage edits,
  verdicts, cuts, exports (MP3, WAV, production JSON with word times, SRT, VTT, transcript, takes), versions.
  The UI uses nothing else. The agent surface is, in substance, already there — as HTTP on a token-protected
  companion that only runs while Studio runs.

### S1 — A production is a document the agent may hold; Voicebox keeps it

- **Chance.** The video agent's real problem is not synthesis but *state and context*: it re-sends lines without
  the scene, keeps files and timings itself, and cannot say "only the ending". The Creator already solves exactly
  that. A **work is the session**: the agent holds a work id, a part id and a cut id; cast, direction, takes, picks,
  versions and the decision log stay in Voicebox, and the owner can open the same work in Studio and continue by
  hand. One state for UI and agents is the agent-native rule of the contract, here for free.
- **Granularity.** The *part with its scenes* is the unit of production (context for direction and timing); the
  *passage* is the unit of address and revision, with the caller's own reference (a shot or line id) stored on it;
  `speak` stays for single lines. Not one call per film: parts accumulate in a work, so episode two keeps the cast.
- **Who directs.** Two modes behind one validation. *Voicebox directs* (needs the assistant in Studio). Or the
  *calling agent directs*: Voicebox hands out its atoms and its direction rules (the knowledge of what the speech
  model can play is Studio-owned data), the agent returns annotations by atom number, and the same
  `normalise_lines` that checks our own director checks the guest. The text is still never retyped; no second
  director is written; and the service needs no cloud sign-in — which also answers "AI-enhanced, not
  AI-dependent" for the agent path.
- **Artefacts.** What a cut directory already holds, by path for a local agent: master, per-format exports, the
  cue sheet (every passage with start, end, take, direction; words with times; what was estimated), subtitles.
  Missing and worth adding: a stem per speaker on the piece's timeline, and a **timing diff** after a revision —
  the agent must learn which passages moved, or every revision breaks the picture.
- **Against.** The companion is a UI helper today: no headless start, no MCP transport, a process lock instead of
  a multi-writer protocol, and an open page does not refresh after an agent's change [K]. A second MCP endpoint
  beside the server's is a cost for every user who configures it. Agents call tools in loops: a production tool
  that renders is expensive to call wrongly — dry runs and budgets are part of the contract.
- **Compatibility.** The server MCP stays as it is; nothing is renamed. The production tools belong to the Studio
  layer (ownership table of the contract) and are a thin adapter over `service.Creator` — the routes the UI uses,
  not a copy. No engine, no inference, no second store.
- **Test = the first slice** (below).
- **Verdict.** *Short term* (independent: the service defaults to the classic timing; `played` is an option a
  caller may ask for, never the service's default before the verdict). The owner has the consumer today; that
  is rare and decisive.

### S2 — The timeline contract: audio-led, picture-led, and honest about slack

- **Chance.** What a video agent needs from audio is a *contract about time*. Three levels:
  1. *Audio-led* — exists: word times in the production JSON; the agent cuts the picture on words.
  2. *Stable under revision* — the timing diff of S1.
  3. *Picture-led* — new: the agent states windows or anchors ("these three passages inside 12.4–19.0 s", "the
     word *jetzt* at 31.2 s"), and Voicebox answers with a mix that meets them or a **fit report**: "passage 4 is
     0.8 s too long for its shot: allow 8 % faster, shorten the text, or give me 0.8 s". The means are layered by
     cost: pauses and entries (free), choosing among existing takes (takes of one text differ by 20 % in length in
     the median [K, appendix]), a direction for pace and one retake, a small time stretch as an explicit option.
- **Second consumer: localisation.** A production document is language-independent in everything but its words:
  cast, direction, scenes, timing. A dub is the same document with translated passages and the original cut as
  the picture-led constraint. The same solver, a larger market [V]. Unproven: how each saved voice survives a
  change of language; that translations fit (German runs longer than English).
- **Against.** Negotiation by report means more round trips; time stretching costs quality; a solver that silently
  squeezes performances would undo what the Creator is for — so it must refuse rather than degrade.
- **Test.** No rendering: an existing cut and an invented shot list; how much do pauses alone absorb, how much the
  takes already there? Then one real video of the owner with level 2 only.
- **Verdict.** Level 2 *with the first slice*; level 3 *mid term*; localisation *prepare* (one pilot scene).

### The first production slice — small and really useful

Step 0 (tiny, server-owned, no risk): `voicebox.align` in the existing MCP — word times for a take or a file. The
owner's current line-by-line workflow gets captions and cut points the same day, and nothing else changes.

Step 1, three tools over the existing service, on a companion that can start without the page:

| Tool | In | Out |
|---|---|---|
| `studio.produce` | project (work), title, a script or lines `{ref, speaker, text, direction?}`, cast by voice name, a note, timing `classic` or `played`, `dry_run` | a job; with `dry_run` the interpretation and what would be rendered |
| `studio.production` | project, part (or job) | state; when done: paths of master, subtitles and cue sheet; per `ref` start, end, words, take, doubts; what the owner should hear |
| `studio.revise` | project, part, a note, `refs` or a time | the plan, the new cut, the **timing diff**; untouched passages keep their takes |

Acceptance: one real video of the owner. Compare with today's workflow: agent calls, manual assembly steps, wall
time, and what he hears. A revision "the second speaker more determined, only the ending" must render only what
it touches (the mechanism is tested: 1 of 3, 5 of 21 [K]).

Beyond video, the same three tools serve: ad variants (one script × voices × deliveries, delivered with a blind
comparison for the client), e-learning that changes one sentence in forty minutes (A1), game lines by the thousand
with their scene as context, a daily format that keeps its cast and its taste (C1).

**Deliberately not:** editing video; a hosted service; a second engine or store for agents; mirroring every
button as a tool; generating music inside Voicebox.

---

## 4. Quality, speed and what is worth compute

| | Candidates | Label |
|---|---|---|
| **Could lift the standard path at the same speed** (monologues too; unproven) | screen calibrated on verdicts and the line's language (fewer false retakes and doubts); pause editing and surgical retakes; room tone and a scene bus; analysis deferred to idle time | C1 [K → P]; A1, A3 [P] |
| **Worth much more compute, selectively** | conditioned rendering for key scenes; candidates plus comping on the lines verdicts mark as hard; a director's reading pass on scenes the owner marks | A3, A1, A2 [P] |
| **Valuable to other products** | a cue sheet with word times and provenance; revision by note that renders only what changed, with a timing diff; a fit report; a cast that persists across episodes and languages; all of it local | S1, S2 [K for the first two] |

The rule that follows from C1: *spend compute where a verdict says it pays, not where a measure is nervous.*

---

## 5. Priorities — the next vertical slices

**Audio quality**
1. The owner hears `dialogue-played` (open; everything marked *after the verdict* waits for it). Only then, if
   wanted: two mix-only trials, a timing ladder and room tone (A3).
2. Screen calibration from the stored verdicts, word check in the line's language (C1). *Now; CPU only;
   independent.*
3. Addressable takes without new words: pause editing, surgical retake (A1). *Next; independent.*
4. Prosody transcript as an analysis and labelling aid (A2). *Prepare; independent.*
5. Run-in, comping, conditioned rendering, played as a default (A1, A3, ADR-0015). *After the verdict.*
Not now: ensemble selection as its own slice; any measure promoted to a gate without verdicts behind it.

**Creator product**
1. Close the verdict loop: taste memory per work for the director (C1). *Now.*
2. The moment resolver for notes — time in, facts and plan out (C2). *Next.*
3. Blind A/B of two mixes inside a production for decisions the system cannot make (C2). *Next.*
4. Progressive production (C3). *Prepare.*
Not now: new tabs or controls; a new surface before the resolver has proven itself.

**External integrations**
0. `voicebox.align` in the existing MCP. *Now; tiny.*
1. The three-tool production slice on a headless companion, with the owner's video workflow as acceptance (S1).
2. The calling agent as director, validated by our rules (S1). *With or right after 1.*
3. Timing diff, then fit report, then picture-led mixes (S2). *Stepwise.*
4. One localisation pilot scene (S2). *Prepare.*

If only three things happen: **the owner's verdict on `dialogue-played`** (ten minutes; it re-ranks the audio
list and may refute parts of section 1), **C1** (it makes everything else cheaper to judge) and **the production
slice** (a real consumer exists). The last two do not depend on the first.

---

## Addendum — after the owner's verdict on `dialogue-played` (2026-11-29, same day)

Answers and wording: `LEARNINGS.md` L-2026-11-67. Overall *promising*; played won the quarrel, the timing-only trial
and the turn of the scene [H]; the whole scene to publish went to **classic** [H]; the interruption method stayed
undecided, the short run-on was preferred [H]; the calm control was undecided (beginning a little rushed) [H].

What it does to this document:

- **Self-critique confirmed in two points** [H]: the timing numbers do not hold as they are (some turns too fast;
  in a calm scene the classic's accidental room was partly wanted), and "played" is not a default.
- **New, and stronger than anything in section 1:** the owner hears classic and played as two *styles* — a staged
  performance ("als Hörspiel oder Performance", "gespielter, was nicht schlecht sein muss") against a real
  conversation — and would mix them by scene. The product question is therefore not "which is better" but *who
  decides the style of a scene*: a property the director sets per scene (and per interruption), not a switch per work.
- **Held moments are the clearest win** [H] and do not depend on word-to-word timing: a `beat` honoured by the
  classic mix is the smallest change that carries a heard gain into the standard path. It changes the default for
  parts interpreted from then on, so it is the owner's decision.
- **Room wanted, not only removed** [H]: "Aussagen, die im Raum stehen sollen" asks for a hold *after* a line, which
  no entry expresses yet (a `beat` is silence before a reply). Thesis C2's "edit the moment" gets a concrete case.
- **A1 (the take is not the line)** is neither confirmed nor dead: full flow is "more real, definitely" and, as
  built, too long and too soft. Run-in and comping stay behind a repaired interruption.
- **A new hypothesis from the owner** [P]: how long an interrupted voice holds the floor belongs to the character
  (dominance) — a director's decision per interruption, with the short run-on as the default.

Re-ranked audio list: (1) repair played from the notes — short run-on by default and a firmer give-way, a floor
under quick turns, calm and relaxed scenes keep the room the classic mix was heard to have; (2) `beat` in the
classic mix, if the owner agrees; (3) style per scene decided by the director; (4) C1; then the rest as listed.
Item (1) was built the same day at the owner's request (mix only, not heard: experiment `dialogue-played-2`); the
rest is not implemented.

## Appendix — facts gathered for this document (2026-11-29, read only)

- **Verdicts** in `data/studio-creator` (works without copies): 50 — good 43, again 5, wrong 2. By screen level:
  failed → good 17; warned → good 19, again 3, wrong 1; passed → good 7, again 2, wrong 1. Reasons on the 17
  failed-and-good takes: `words` 15, `added_sound` 7 (all from *PlanetB*, a German work with English lines).
  Reasons on warned-and-good: `words` 17, `slow` 2, `pace_outlier` 1. Written notes: two ("nicht wirklich warm,
  zu schnell"; on „Ja.": "add a little length, like.. not abruptly spoken").
- **Takes:** 1,762 in all; 121 automatic retakes (7 %); failing reasons over all takes: `words` 89, `added_sound`
  43, `render` 22, `extra_words` 3. Of 1,207 rendered passages 884 have one take, 249 two.
- **Length of takes of the same text and voice** (89 passages with two or more takes of at least 1.5 s; directions
  may differ): spread median 20 %, quartiles 8 % and 37 %, 90th percentile 73 %.
- **Code:** the montage writes takes into an array of zeros (`mix.assemble`); the server MCP has 14 tools and none
  for alignment, batches of lines, or a mix (`backend/mcp_server/tools.py`).
- Everything about the played mode: `LEARNINGS.md` L-2026-11-67. Not heard.
