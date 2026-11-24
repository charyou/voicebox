# Production-to-Product & Research Harvest — the North-Star showcase "Achtzehn Sekunden" (2026-11-25)

Requested by the owner after the showcase was closed. It reflects on the first complete audio production made
with our methods: what the production taught us about the model, the algorithms, the tools and possible Studio
functions. It is a harvest and a handoff, not a new experiment series. One small paired probe was run because it
answers the first question of the top research bet (section 2.4); two reusable pieces of the production were
secured as tested modules (section 7).

Sources: the production itself (session 25, three rounds), `docs/research/showcase-achtzehn-sekunden.md`
(script, methods, effort — not repeated here), `LEARNINGS.md` L-2026-11-46…48 (numbers — linked, not repeated),
the Listening Lab feedback of `ns25-showcase-lines`, `ns25-showcase`, `ns25b-showcase-retakes`, and the working
context of the session that is written down here for the first time.

**Four kinds of statement — never mix them:**

| Tag | Meaning |
|---|---|
| **[K]** | observed and backed: measured on the candidate pool, or heard by the owner (one listener, one or two takes per cell) |
| **[P]** | plausible derivation or hypothesis with a concrete signal from the production — not confirmed |
| **[I]** | concrete product idea |
| **[M]** | larger, speculative North-Star or moonshot possibility |

The production in one paragraph: a 21-line German radio play (five figures, a real-speaker clone in five
registers), rendered twice — Hybrid with our controls and unmodified Base 1.7B — from 776 stored candidate takes
(ours 400, stock 376; 69 minutes of audio), three cuts, three listening rounds (about 25 minutes of the owner's
time in total), a reusable video tool. Final artefacts: run folder `ns25-showcase-20261124/final-v3/`,
`video-v3/`. The last check experiment `ns25c-showcase-final` (split scream line, quieter underscore) was not
answered in the Lab; the owner closed the showcase.

---

## 1. What the production taught us

### 1.1 What worked better than expected [K]

| What | Evidence | Why it matters |
|---|---|---|
| Whispering by a re-voiced reference, stacked behind the original reference | heard 5 / 5 / 5 on the clone, "clearly better" than steering; pool 15 of 16 | the first *automatic* pick was right; no rework at all |
| Own-voice laugh as a prefix | mined in the first 16 takes; heard "super" | a reusable asset per voice, created once |
| Text integrity | no missing or wrong word reached the owner in any cut | frame cap + ASR gate + numeral/laugh normalisation are enough for words |
| Calm lines of the clone (Hybrid in context) | identity 0.86–0.89, never reworked | the boring 60 % of a production is solved |
| Reuse of session-24 material | sob prefix, three own laughs, whisper pairs, two heard screams, three heard crying takes were all used | an asset library pays back in the next production — this one had no casting work at all |
| Rating a handful of candidates per line | 10 candidates, ~16 minutes, final decisions for both hard lines | the most efficient human step of the whole production |
| The montage | no complaint about level, seams or timing in three rounds | trim + level per register + gaps is enough for a first cut (dramaturgy is another matter, 1.4) |
| The video tool | built in one evening, three formats | reusable beyond the showcase |

### 1.2 What was harder than expected [K]

1. **Crying on a real-speaker clone.** Every known recipe trades the speaker for the crying: full sob replay
   + vector was heard 5 / 5 / **3** (identity), the two-codebook sob keeps the speaker and "is not a great sob".
   It took a new method (acting by demonstration) to get 4 / 5 / 5 — and its second take was not clean.
2. **Screaming.** "Shouting needs no research: the instruction is enough" (L-2026-11-36) held for designed voices
   on vector rows. On the in-context clone the first cut was "louder, rather pleading". What moved it was a
   *heard scream as the example in context*, not a stronger instruction.
3. **Selecting takes without ears.** The selection rule was revised five times; one revision picked a broken
   take, three checks had to be withdrawn again (1.5). There is no measure here for "is this crying", "is this a
   scream", "is this broken", and none at all for a whispering voice's identity (encoder −0.16, heard 5).
4. **One character through four rendering paths.** The clone's lines use in-context cloning (calm), vector +
   direction (solemn, stunned), stacked references (shout, sniff, whisper), prefix replay (laugh) and re-voicing
   (crying). The owner did not flag a drift between lines, but the path changes are why "und er lacht" is "not
   quite him" — every path renders the speaker with a different strength.
5. **Pace.** The in-context clone inherits the reference's pace (19–26 characters/s for this interview clip).
   Slow lines had to leave the in-context path.
6. **The stock comparison as bookkeeping.** "The same number of candidates per line" meant re-rendering stock
   lines four times as our methods grew (L08: 12 → 36 → 52 → 76), and every rule change had to be checked on both
   versions.

### 1.3 Where the manual work went [K]

All of this was done by hand (by the agent) and is exactly what a product would have to carry:

- the **method table** — which of 2–12 methods to try for which line (`LINES` in `showcase_northstar.py`);
- thirteen **direction strings**, one per delivery;
- the **selection rule** and its five revisions;
- the **asset pipeline**: mining a laugh, building shouting / sobbing / whispering references, encoding donors;
- **montage constants**: a gap per line, a level per register, a stereo position per figure;
- three **listening experiments** written as code (~450 lines of builders);
- the **cut point** of the split line (a script: quietest frame in a span, then ASR on both halves);
- **parity re-renders** for stock.

### 1.4 Single bad takes, systematic weaknesses, interaction effects

| Problem | Kind | Note |
|---|---|---|
| crying take with 4.8 s of noise after the sob | single take **× wrong rule** | the take is a 1-in-6 failure (16 of 96 prefix takes start late); the rule's reward for slowness selected it |
| acting-by-demonstration take 2: naturalness 2 | single take | take 5 of the same batch: 5 — the method needs candidates |
| stock take with written "Hahaha!": "terrible and broken" | systematic (stock technique) | identity median 0.21 with the written laugh |
| two-codebook sob weaker than full replay | systematic (method) | heard twice |
| full sob replay costs the speaker (identity 3) | systematic (method) | encoder −0.1 … 0.2 |
| re-voicing a *foreign, heard* scream breaks from its second sentence | systematic for that clip class | 23 % word errors; the model's own takes survive (L-2026-11-47) |
| laughing voice carries over ~2 s after a laugh prefix | systematic (mild) | encoder identity of the first two seconds 0.39, then 0.71 |
| a strong persona direction replaces a designed voice | systematic | "kind old grandfather": identity −0.02 … 0.23 |
| Base loses the speaker under exclamations | systematic (stock) | 4 of 12 below 0.1; only 24 % of 76 stock shout candidates pass the gate (ours 63 %) |
| raw take levels span 28 dB | systematic | picked takes −44 … −16 dB; the montage applies −6 … +13 dB — unusable without per-take levelling |
| the best scream "too abrupt, he screams at once" | **interaction: line-level optimum ≠ scene-level optimum** | fixed by splitting the line into two takes, not by a better take |
| speech-delay gate rejected "Moment." and "Äh." lines | interaction: a check derived from one defect, applied to everything | withdrawn |
| pause penalty flipped the solemn line to a fast take | same | withdrawn |
| a file emptied by a failed write; a background render reading a mix that was being rewritten | interaction: tooling | new files staged early; cuts are immutable folders (`final`, `final-v2`, `final-v3`) since |

### 1.5 The history of the selection rule (what not to repeat) [K]

| Step | Change | Outcome |
|---|---|---|
| 1 | numerals and transcribed laughs are not word errors; identity floor; whisper pace and level | kept |
| 2 | a shout is pitch first; if no candidate whispers, pick the take that is the speaker | kept (stock no longer picks collapsed takes) |
| — | *"slower is closer to crying"* | **picked the broken take**; removed |
| 3 | speech must start within 0.9 s after a forced event; no long hole; no doubled pitch under crying; identity of the first two seconds after a laugh; vocal effort (spectral centroid) for shouts | kept |
| 4 | *speech-delay gate on every line*, *hole > 1.2 s fails*, *pause penalty* | **withdrawn**: lines opening with an interjection start late by design; the laugh heard as "super" pauses 1.5 s |
| 5 | listening evidence as a term: two-codebook sob ranks behind full replay | kept |

The lesson is procedural: every new check has to be run against the takes that were already *heard* before it
is trusted (section 5.3, the golden-verdict set).

### 1.6 What I would do differently in a second production

1. **Pre-flight the registers, not the lines.** Before any line is rendered: one take per register and voice by
   the best known method, a five-minute listening pass. The crying and screaming problems would have surfaced
   before the first cut instead of after it.
2. **Plan beats, not lines.** A strong delivery needs a ramp. Split lines at beats by default and direct each
   beat (the split scream line was the owner's idea in round 2; it should be the script format).
3. **Build the voice kit first** (own laugh, whisper reference, shout and crying examples per voice), then render.
4. **Use acting by demonstration for strong registers of a clone**, in-context cloning for calm lines, and no
   two-codebook event prefixes on clones.
5. **Ask for ratings of candidates early**, on the lines the screen cannot judge — not a comparison with stock
   first. The stock A/B confirmed the claim (9 of 9) but taught the methods nothing; the comments did.
6. **Fix the fairness protocol up front**: a fixed candidate budget per line for both versions.
7. **Treat the cut as a document from the first minute** (picks, trims, gaps, overrides) — it grew into one
   anyway (`selection.json`, `overrides.json`, `mix.json`).

---

## 2. What we learned about the algorithms

Numbers: L-2026-11-46 (candidate pool, first cut), L-2026-11-47 (listened ratings, acting by demonstration),
L-2026-11-48 (the harvest probe). This section is the synthesis.

### 2.1 Which method for which register — the production's method map [K]

For a real-speaker clone; "heard" = owner's rating expressiveness / naturalness / identity.

| Register | Use | Heard | Do not use |
|---|---|---|---|
| calm, puzzled, uneasy | Hybrid in-context clone (+ direction for pace) | preferred to stock; identity 0.86–0.89 | vector row (0.72), unless the line must be slow |
| slow, solemn, stunned | vector + direction | not rated separately | in-context (keeps the reference's pace) |
| whisper | original reference + **re-voiced whispering example** stacked, + direction | 5 / 5 / 5 | steering (quiet, slow; heard worse), instruction alone (1 of 8) |
| laugh | in-context + **own laugh prefix**, pick by identity of the first two seconds | "super"; "clearly better" after re-pick | a donor laugh at two codebooks (onset often not audible) |
| scream | original reference + **head of a heard scream** (re-voiced) stacked, + direction | 5 / 4 / 4, "the best" | own moderate shouting take as example ("pleading"); a whole re-voiced scream as reference (unstable) |
| crying | **acting by demonstration**: a voice that cries well performs the line (full sob prefix + sad direction), re-voiced with two codebooks | 4 / 5 / 5 | two-codebook sob prefix (weak); full replay on the vector row (identity 3) unless expression matters more than the speaker |
| stock Base | in-context, plain text | calm lines on par | written laughter, heavy exclamation marks (speaker lost) |

### 2.2 New observations from using the methods together [K]

1. **A whole performance transfers between speakers when it is the model's own take.** 42 of 48 re-voiced
   performances keep every word (two or three codebooks); real recordings lost 10–40 %. The speaker switches
   between two and three codebooks (identity 0.38–0.45 vs 0.11–0.21).
2. **An event prefix sets a mode, an example in context keeps the speaker — together they beat either.**
   Example + full sob prefix: 5 / 5 / 4. Sob prefix without example (vector): 5 / 5 / 3. Example without prefix:
   3 / 3 / 4 — "an example alone does not make him cry".
3. **The last seconds of the context decide the delivery, and two seconds are enough.** The first sentence of a
   scream (about two seconds) as the last context segment gave F0 362 Hz and a spectral centroid +36 %; a full own shouting take
   gave 246 Hz.
4. **Within one register the encoder identity orders takes as the ear does** (three crying takes: 0.02 → 3,
   0.20 → 4, 0.64 → 5; the laugh: 0.39 "not him" vs 0.71 "clearly him"). Across registers it does not (whisper).
5. **The Hybrid is the steadier cloner.** Clone identity over all candidates of the calm lines: Hybrid in
   context 0.80, Base in context 0.50. Stock's best takes are as good as ours; its *yield* is not.
6. **Directions act on pace even where they do not act on timbre** (in-context "puzzled": 11 vs 19 characters/s).
7. **Short lines are fragile**: 4 of 44 of our takes of lines under 20 characters had word errors; for a
   three-word line the frame cap leaves 10 s of room for nonsense.

### 2.3 Did we attack some problems in too complicated a way? [K/P]

Yes — the production suggests a simple ordering of effort:

| Problem | What we researched | What solved it in the production |
|---|---|---|
| whisper on a saved voice | steering directions, speaker-space axes, slot offsets, LoRA | an example in context, re-voiced (15 of 16) |
| crying on a saved voice | prefix variants, codebook ladders, steering | let a voice that *can* cry perform the line and transfer the performance |
| "is this take good" | classifiers, likelihood ideas, identity metrics | three cheap screens + ten minutes of rating five candidates |
| laugh identity | — | twelve more candidates and a two-second identity window |
| stock fairness | — | candidates + the same rule |

**[P] Working rule:** before model research on an ability, try in this order — (1) an *example* of the ability
in context, (2) a *performance* by a voice that has the ability, transferred, (3) *more candidates* with a
screen and a short human rating. Only what survives all three is a research problem. What did **not** yield to
"more takes": the scream (needed a better example) and the crying identity (needed a new method).

### 2.4 The harvest probe: does the clone's own reference in context improve a re-voiced performance? [K]

The obvious next idea for acting by demonstration was to replay the performance on an *in-context* row (the
clone's reference in context) instead of a vector row. Same twelve crying performances, paired
(`revoice_jakob_b{2,3}_icl`, experiment `probe`, not candidates of the piece):

| Replay | vector row | + own reference in context |
|---|---:|---:|
| 2 codebooks: identity after the sob (median) | 0.476 | 0.473 |
| 2 codebooks: text complete | 11 / 12 | 8 / 12 |
| 3 codebooks: identity after the sob | 0.135 | 0.240 (higher in 11 of 12) |
| 3 codebooks: text complete | 12 / 12 | 10 / 12 |

**Refuted at two codebooks** — no identity gain and more word errors. A small gain at three, far below the
two-codebook level. What the pairs show instead: the identity of one and the same method ranges from 0.17 to
0.73 across takes. **The spread between samples is larger than any effect of the context.** The cheap lever is
therefore not conditioning but *selection*: re-voice the same good performance several times and keep the one
that is most the speaker (hypothesis H67).

### 2.5 Hypotheses the production suggests

IDs continue the register of `2026-11-24-knowledge-and-bets.md` (H55–H65, M1–M6).

| ID | Hypothesis | Signal | Smallest test |
|---|---|---|---|
| **H66** | Acting by demonstration is a general carrier for strong registers on any voice — not only crying | heard 4 / 5 / 5 crying, 4 / 4 / 4 scream; 42 of 48 text-complete | laugh-speech, tired, old, sing-song: one donor each, 8 performances, the two screens, six takes to hear |
| **H67** | Several re-voicings of one performance + pick by within-register identity raises the heard identity to 5 reliably | spread 0.17–0.73 for one method; ordering matched the ear on three takes | 4 re-voicing seeds × 4 performances; hear best vs median |
| **H68** | A small **troupe** of designed voices, each the best performer of one register, serves every cast voice | Jakob cries "extremely good", Markus screams 5 / 5; donors mattered more than settings | rank the saved voices per register by validated measures; one donor per register |
| **H69** | ~~own reference in context improves the re-voiced speaker~~ | — | **refuted** at two codebooks (2.4) |
| **H70** | Beat-level direction beats line-level direction for strong deliveries | best scream "too abrupt"; the split was the remedy | `ns25c-showcase-final` trial `ab-L08-split` (unanswered) — or the next production |
| **H71** | Choosing takes *jointly* over a scene (continuity of level, pitch, pace between neighbours) beats choosing each line's best | line optimum ≠ scene optimum (1.4) | on the existing pool: a transition cost between adjacent picks; does it avoid the abrupt scream without the owner? |
| **H72** | A register pre-flight per voice predicts which lines of a production will need rework | both reworked lines were strong registers of the clone | next production |
| **H73** | The noise after a forced event, the unclean re-voiced take and the broken stock take are separable by the model's own frame likelihood (B3 / H57) | three heard-defective takes now exist with ids (section 6) | teacher-force them and their clean siblings; AUC of windowed NLL — minutes of compute |
| **H74** | Real recordings can be made transferable by first turning them into the model's own take ("laundering") | own takes transfer, real clips do not | re-synthesise a real clip by replaying *eight* codebooks on the same speaker's vector, then re-voice that with two; compare WER with direct re-voicing |
| **H75** | Hybrid in-context cloning gives a higher *yield* than Base on varied text, measurable without listening | pool identity 0.80 vs 0.50; stock shout gate 24 % vs 63 % | the 30-request varied run that is open since session 23, with identity spread and gate rate as outcomes |
| **H76** | After a laugh prefix the voice needs about two seconds to return; a short filler or a hand-over to an in-context take hides it | 0.39 → 0.71 | put the laugh before a throwaway word; or cross-fade into the in-context take after 2 s |

### 2.6 Moonshots [M]

- **M7 — The director's microphone, for real.** Speak a line; any cast voice performs it that way. Today this
  works when the "director" is one of the model's own voices (2.2.1) and fails for real recordings. H74 is the
  bridge. If it holds, expressive direction stops being a description problem.
- **M8 — A self-casting troupe.** The system searches its designed voices for the best performer of each
  register by validated measures, keeps their best performances, and offers "play it like this" on any voice —
  a performance library that grows with use and needs no training.
- **M9 — The scene compiler.** A script with beats and delivery marks compiles to an edit decision list, the
  list to audio and video; a rating or an edit is a change to the list and the piece rebuilds deterministically.
  This production already ran on a crude version of it (section 3, idea C).
- **M10 — Production by ten questions.** The system renders, screens, and asks the user only what no measure
  can decide ("which of these three is crying?"). Three rounds and 25 minutes made this piece; a product could
  aim at one round.

---

## 3. Product ideas — handoff cards

Ordered by value. Each card: the observation behind it, why, how, what exists, a first step and its success
criterion. Ownership follows `ARCHITECTURE.md` / the agent contract (server: engines, generation, history,
speaker conditioning, recipes; Studio + companion: workflows, editorial state, mixing, export, Lab store).

### A. "Play it like this" — acting by demonstration as a Voice Lab method [I, experimental]

- **Observation.** No recipe made the clone cry *and* stay himself; a donor voice performing the line, re-voiced
  with two codebooks, was heard 4 / 5 / 5. Scream 4 / 4 / 4. One of two heard takes was not clean.
- **Why.** It turns every ability that *some* voice has into an ability of *every* voice, with no training and
  no instruction engineering. It is also the first control whose input is a performance, which is what a
  director thinks in.
- **How.** Two generation passes on one engine: (1) the donor row renders the line with the recipe that works
  for the donor (direction, optional event prefix); (2) the target row replays codebooks 0–1 of that take and
  samples the rest (`research_lab.Control(prefix=…, prefix_books=2)`, row = target vector, frame cap = donor
  length). Implementation of record: `_revoice` in `backend/benchmarks/showcase_northstar.py`.
  As a recipe on a batch row it could read:

  ```json
  {"performance": {"donor": {"profile_id": "…", "instruct": "…", "event": "sob"}, "books": 2, "candidates": 4}}
  ```

  or `{"performance": {"generation_id": "<an existing take>", "books": 2}}` to reuse a take as the performance.
- **Exists.** The harness path, 48 measured takes, three heard takes, donor audio in `donors/`.
- **Does not exist.** Forced or partial replay in the served engine (idea D); a screen that catches the unclean
  take (take 2, naturalness 2, passed every automatic check); evidence beyond one voice and two registers.
- **Alternatives / limits.** Full replay keeps the expression and loses the speaker; three codebooks lose the
  speaker (0.11–0.21); the clone's own reference in context does not help (2.4). Real recordings do not
  transfer yet (H74).
- **First step.** Harness only: H67 + H66 on four saved voices (4 performances × 4 re-voicings, three
  registers). **Success:** per voice and register at least one take that the owner rates naturalness ≥ 4 and
  identity ≥ 4, found by the automatic pick in at least three of four cases.

### B. Take screening and an explained auto-pick [I, small]

- **Observation.** Words were never the problem; noise after an event, holes, a lost speaker and "is the event
  there" were. Each screen below exists because a take without it reached the owner.
- **How.** `backend/benchmarks/take_screen.py` (tested): `defects` (speech delay after a forced event, longest
  hole), `spoken_wer` (numerals, transcribed and spelled laughs), `passes`. Plus, from the showcase's `_score`:
  voicing for whispers, identity within a register, identity of the first seconds after an event, pitch and
  spectral centroid for shouts. A product version returns *reasons*, not a number:
  `{"ok": false, "reasons": ["speech starts 4.8 s after the sob"], "measures": {…}}`.
- **Where.** The server already runs a Whisper check when a voice is kept; a take-level `quality` block on
  generation results (computed on request, never blocking) is the natural home. Studio shows a badge and sorts
  candidates.
- **First step.** A `quality` block for batch rows behind a request flag, with the two tested checks.
  **Success:** on the showcase pool it reproduces the stored gate decisions (they are in `records.json`).
- **Limit.** A screen removes failures; it does not find the best take. That stays with the listener (idea C).

### C. The production as a document: candidates, picks, trims — and a "retake round" [I, larger]

- **Observation.** The piece became a small data model without being designed as one: `selection.json` (pick
  per line with runner-up), `overrides.json` (the owner's picks, a trim), `mix.json` (cues with times, gains,
  texts), immutable cuts. The owner's most effective contribution was rating five candidates of a line
  (`ns25b-showcase-retakes` → `feedback` → new cut): 16 minutes for both hard lines.
- **Why.** "Regenerate the line and hope" is today's workflow. A production needs: several candidates per
  line, a quick way to hear them in context, a pick, and a rebuild that changes nothing else.
- **How.** Podcast jobs are already durable snapshots with per-line replace and re-render. Extend a row with

  ```json
  {"candidates": ["<generation id>", "…"], "pick": "<generation id>", "screen": {"<generation id>": {"ok": true}},
   "trim": {"start_s": 1.73}, "beats": [{"text": "Eine Minute?!", "direction": "stunned"}, {"text": "…", "direction": "scream"}]}
  ```

  and add a "Retake" action: render N candidates for one line, screen them, show them in a rating drawer (the
  Lab store's rate trials are this UI), take over the best, re-mix. History stays authoritative for the takes;
  the job owns the picks.
- **Exists.** The harness loop end to end (`select`, `feedback`, `mix`, `lab --round 2`), the Lab store's
  rating trials, Podcast job snapshots and per-line re-render.
- **First step.** In the Podcast matrix: "render 4 alternatives for this line" + pick. **Success:** a line can
  be replaced by the best of four without leaving the job and without touching the other lines' audio.
- **Design note.** Splitting a line into beats (H70) belongs here: a beat is a row with its own direction that
  shares a speaker turn; the montage joins beats with a short gap (220 ms worked).

### D. One engine contract for forced frames: prefix, partial replay, stacked context [I, foundation]

- **Observation.** Every strong delivery in the piece needed something the served engines cannot do: an event
  prefix, a partial replay, a second reference segment, in-context cloning on the Hybrid. The harness does it
  by patching `qwen-tts` 0.1.1 internals (`research_lab.controlled`: a logits processor on the Talker and a
  replaced `code_predictor.generate`).
- **Why.** A, the voice kit (E), event markup and "whisper" as a product feature all wait on this one thing.
- **How.** Extend the semantic engine contract rather than add routes: `prepare_voice` returns a
  `PreparedVoice` today; add a sibling for *what is performed* —

  ```python
  @dataclass
  class PreparedPerformance:
      context: list[CodeSegment]      # extra in-context segments after the voice's reference (text + codes)
      prefix: Codes | None            # frames replayed at the start
      prefix_books: int | Tensor      # 16 = exact, 2 = the event/performance in the row's own voice; per frame allowed
  ```

  `synthesize(text, voice, performance=None, …)`. Engines that cannot do it report so in `capabilities`.
  Cache rules as for prepared voices (stable keys, byte accounting, bound, LRU, unload invalidation).
- **Exists.** The mechanism (`Control`), its measurements (L-2026-11-44…47), the Hybrid merge as a served
  engine without in-context rows.
- **Risks.** Private-API use (log in `COMPATIBILITY-LEDGER.md`); the graph CodePredictor path must fall back to
  eager when frames are forced; `/generate/stream` must not bypass the inference slot.
- **First step.** Hybrid in-context rows + exact prefix replay on the served path, eager only, behind the
  experimental maturity flag. **Success:** the showcase's whisper and laugh lines render through HTTP with the
  same screens passing; unloading frees memory.
- **Needs the owner's go-ahead** (a production inference path).

### E. The voice kit — expressive assets that belong to a voice [I, medium]

- **Observation.** The laugh mined once from the clone, its whisper example, its scream example were built at
  the start and used in every round. Session 24's assets were used again here.
- **How.** Per profile, a small set of typed, provenance-carrying assets:

  ```json
  {"kind": "event|example", "register": "laugh|sob|whisper|shout|cry", "codes": "<blob id>", "text": "…",
   "frames": 22, "source": {"generation_id": "…", "method": "mined|revoiced|recorded", "donor": "…"},
   "heard": {"rating": "5/5/4", "by": "owner", "at": "2026-11-24"}}
  ```

  Server-owned (speaker conditioning and recipes are). A "build kit" job mines the laugh, re-voices the whisper
  and shout examples, screens them, and marks what was heard. Delivery presets (Whisper, Laugh, Shout, Cry,
  Solemn) then compile to recipes that use the kit — **the text field chooses an example instead of being the
  control** (assumption A1 of the knowledge harvest, confirmed by section 2.1).
- **Exists.** `assets.pt` / `assets.json` of the run (untyped), the builders in `showcase_northstar.assets`.
- **First step.** After D. Until then: keep `assets.json` as the schema draft.

### F. Audiogram export for Podcast jobs and takes [I, quick]

- **Exists.** `tools/studio/audiogram.py` (7 tests): audio + cue sheet → MP4 in three formats, word-by-word
  captions, speaker shelf, register-dependent rings, counters, always-visible disclosure, `.srt` sidecar.
  `showcase_northstar_video.py` is the first cue-sheet producer.
- **Missing.** An adapter from a Podcast job snapshot (speaker, text, order, pauses are stored; per-row audio
  durations give the cue times), a companion route, a button. Captions break by character count, not by
  clause ("dann geh / ich auch"). 0.08 s per frame: a 2-minute video takes about five minutes.
- **First step.** `cues_from_podcast_job(snapshot, durations) -> spec` + a companion route that renders in the
  background. **Success:** a finished Podcast job exports a captioned MP4 with one click and no manual cue sheet.
- **Design notes kept from the build.** One stage, not a speaker grid; a person in the room (bars) against
  voices in a machine (rings) reads immediately; normalising the audio features per cue is what makes a whisper
  move as much as a shout; the lowest fifth of a short stays empty for the platform's controls.

### G. Responsible export for cloned real voices [I, quick]

- **Observation.** The piece carries its disclosure twice: spoken as the last line and on screen for the whole
  video. Both were design decisions of this production, not product behaviour.
- **Idea.** A profile flag "real person"; exports of productions that use such a profile offer (default on) a
  visible label in video and a metadata tag in audio; Lab experiments are `publishable: false` automatically
  (today the builder sets it by hand).

### H. The showcase as a regression production [I, quick, for the runtime work]

- **Observation.** The run is 776 takes with fixed seeds, stored measures and a deterministic montage.
- **Idea.** A reduced "golden production" (one candidate per method, ~60 takes, a few minutes) as an
  integration test for runtime or model upgrades: text integrity, gate rates per register, identity spread,
  ms per frame — a quality *and* speed regression on a real workload, which the AMD/ROCm upgrade procedure
  (invariant 4) lacks today. Standalone harness numbers only; not a served-path claim.

### Further ideas, shorter

- **I1 — Register pre-flight / "range card" per voice** [I]: one take per register by the best method, screened,
  shown as "whispers ✓, laughs ✓ (own), cries: needs a donor". Casting help and H72 in one.
- **I2 — Event markup in scripts** (`[lacht]`, `[schluchzt]`) [I]: bet B2 of the knowledge harvest; the
  production confirms start-of-line events on a clone and the video already labels them.
- **I3 — Scene-aware levelling in the Podcast mix** [I]: level by active speech per row with a register offset
  (raw levels span 28 dB). To verify first: what the existing Podcast mix normalises.
- **I4 — Agent operations for production** [I]: the agent needed the harness because the served surface has no
  candidates, screens, picks or mix. `render_candidates`, `screen`, `pick`, `mix`, `export` as MCP tools over
  the same job document (idea C) would make this production possible through the product.
- **I5 — Underscore / music bed** [I, low]: `mix --music <file>` places any music under a span at a fixed level;
  the synthesized pad was "good, but must be further in the background". Low priority; a real tool would duck
  under speech and follow scene beats.

---

## 4. What a reliable product environment has to do differently

### 4.1 What only worked because an agent was steering [K]

| In the harness | Why it would fail in a product | What a robust version needs |
|---|---|---|
| hooks into `qwen-tts` internals for forced frames | breaks silently on a library upgrade | a first-class engine API (idea D), a version guard and a test with a known prefix |
| assets as untyped tensors in one `.pt` file | no identity, no bound, no invalidation | typed assets with stable keys and provenance (idea E) |
| seeds tied to the *position* of a line | inserting a line would have changed every later take on a re-run | seeds from stable ids (fixed during the harvest: `_seed_index`); the stored take, not the seed, is the truth |
| "re-render the same take" | sampling depends on the batch composition; stock lines re-rendered with other counts are different takes | never regenerate what was approved — reference stored generations (the codes of our takes are stored) |
| the rule tuned by looking at numbers | five revisions, one harmful | a regression set of heard verdicts (5.3) |
| cuts rebuilt in place | a render read a mix while it was rewritten | immutable cut versions; content-addressed artefacts |
| one GPU job at a time by discipline | two processes froze the machine in session 24 | the server's serial queue for *everything* that touches the GPU, including evaluation models |
| ASR as the word check | "Stimmprofiladen. März" for "Stimmprofil laden: Merz"; "hab" for "habe"; numerals | text normalisation, a tolerance for names, never a hard gate on a single recogniser for short lines |
| whispers at −44 dB | +13 dB of gain lifts the codec's floor | level targets at render time or a noise check after gain |
| 776 takes kept | 800 MB for one two-minute piece; the drive has 10 GB left | retention: keep picks and runner-ups, expire the rest |
| listening experiments written as code | every round needed a builder | "rate these candidates" as a generic action on any set of takes |
| a browser automation for music | exposed an account's sidebar, returned no audio | no third-party automation in a product path |

### 4.2 Failure modes a product must expect [K]

Per take: speech does not start after a forced event (1 in 6); a hole; the speaker replaced (full replay,
strong persona directions, Base under exclamations); an unclean re-voiced take that passes every check; word
errors on very short lines; a runaway (1 of 400, bounded by the frame cap); a level 28 dB off. Per scene: the
right take in the wrong place (abruptness); a carried-over laughing voice; path changes inside one character.
Per run: model switches (Hybrid, Base, ASR, classifier), disk, a job that hangs at exit after an exception
inside generation hooks.

### 4.3 Maturity [K, judgement]

| Approach | State | Ready for an experimental product path? |
|---|---|---|
| Hybrid in-context cloning | heard at least as close as Base (session 23), preferred on the calm line here, steadier pool | **yes** — after the varied run (H75) |
| take screening (`take_screen`) | tested, reproduces the stored decisions | **yes** |
| own-voice laugh prefix | heard on five voices incl. the clone | yes, with D |
| whisper by re-voiced, stacked example | heard 5 / 5 / 5; 15 of 16 | yes, with D |
| heard example stacked for screams | heard on one line, one voice | experimental only |
| acting by demonstration | heard on one voice, two registers; 1 of 2 crying takes clean | **experimental, with candidates + rating**; not as a one-shot button |
| audiogram | tool + tests, stills inspected; the rendered videos were not watched by the agent | yes, as an export |
| full sob replay on a vector row | heard 5 / 5 / 3 | only where the speaker may change |
| two-codebook event prefix on a clone | heard weak | no |
| re-voicing real recordings | word loss | no |
| steering | level collapse, slow | no |
| synthesized underscore | "too loud" at −37 dB; unheard at −44 dB | no (toy) |

---

## 5. Evaluation and development strategy

### 5.1 Where measures and listening actually helped [K]

| Question | What answered it | Verdict |
|---|---|---|
| are all the words there? | ASR with normalisation | measure is sufficient; never needed ears |
| is it a whisper? | voicing ratio | sufficient (validated in session 24, held again) |
| is the forced event there? | onset rule | sufficient for presence; says nothing about quality |
| is it broken? | nothing, until the owner heard it; then a delay screen for that one class | measures follow defects, they do not anticipate them |
| is it crying / a scream? | the owner | no measure; F0 called our scream and stock's equal, the ear did not |
| is it still him? | encoder within a register (ordering), the owner across registers | usable for ranking candidates, not as a number |
| does the scene work? | the owner, in one comment | no measure; not even a line-level listening test finds it |
| ours vs stock | 9 of 9 lines, both pieces | decided — and nearly useless for development (no variance) |

Two observations about *how* the owner's time paid off:

- **The comments carried the information, not the choices.** Round 1: nine identical choices and five defects,
  every one of them in a free-text note.
- **Rating candidates beat A/B against a baseline** by a wide margin: round 2 produced the final decisions for
  both hard lines, an ordering of five methods, and the split-line idea in 16 minutes.

### 5.2 What only a production could find [K]

Abruptness and the need for beats; the carried-over laughing voice; the harm of a plausible selection rule;
the instability of the stock clone; the level spread; pace inheritance; the method map of 2.1; and acting by
demonstration itself, which was invented under the pressure of a line that had to work. None of the session-24
grids could have produced any of these — they vary one factor on neutral sentences. Conversely the grids were
what made the production possible: every asset and recipe came from them.

### 5.3 Recommendations

1. **Alternate, do not choose:** a research block ends in an *étude* — a 30-second scene that uses the new
   ability in context — and a production block feeds its failures back as the next research questions.
   The North Star is re-run as the integration piece after larger changes (idea H).
2. **A golden-verdict set.** About 35 takes of this production carry an explicit verdict from the owner (ratings,
   "broken", "super"), several hundred more sit in the Lab store from sessions 22-24. Store them as a regression file (take id, expected: pass / fail / rank) and run every change of a
   screen or score against it before use. This would have prevented both harmful rule changes. CPU only.
3. **Two listening rounds per production, at most fifteen trials each**, shaped as: (a) a register pre-flight,
   (b) candidates of the lines the screens cannot decide. Stock comparisons only for milestone claims.
4. **Always ask "what bothered you?"** — a free-text field per trial, and read it before the numbers.
5. **Prototype-first for reversible features** (unchanged from the knowledge harvest, now with a case): acting
   by demonstration should enter the Voice Lab as an experimental method with candidates and rating rather than
   go through another isolated grid.
6. **Keep the controlled gate where the contract demands it**: served defaults, training runs, performance
   claims, anything that touches stored data.

Caveat for everything heard: one listener, one or two takes per cell, one voice, one script.

---

## 6. Knowledge secured: workarounds, negative results, pointers

**Negative results (do not retry without a new idea)**

- Two-codebook event prefixes on a clone: weak crying (heard twice).
- A whole re-voiced *heard* scream as an in-context reference: unstable; use its clean head.
- The clone's own reference in context while re-voicing: no identity gain at two codebooks, more word errors (2.4).
- Three codebooks for a performance: the donor speaks.
- An example in context without an event prefix: no crying (3 / 3 / 4).
- A stronger shouting instruction with the same example: "a laugh in the middle, weak towards the end".
- Written laughter for Base; a strong persona direction on a designed voice.
- Rewarding slowness, gating every line on speech delay, penalising pauses (1.5).
- Gemini "Musik erstellen" (tried once, 2026-11-24): returned text, no audio.

**Workarounds that work**

- Cut point inside a take: quietest 20 ms frame in an expected span, then ASR on both halves (`overrides.json` → `trim`).
- Laugh carry-over: pick by the encoder identity of the first two seconds after the prefix.
- Stock without a spelled laugh; stock picks the take that is most the speaker when no candidate has the register.
- Mix a line that is not a whisper as quiet speech (−27 dB), not at whisper level.
- A soft-knee limiter instead of rescaling the mix: both versions keep the same absolute speech level.
- A manifest id may only contain `[A-Za-z0-9._-]`; pieces are copied next to the experiment, not level-matched.
- On this machine: write scripts with the file tool (heredocs break on apostrophes and backslashes); never pass
  an invalid `newline=` to `Path.write_text` (it truncates the file before raising); stage new files early;
  do not edit a module while a chain of processes that imports it is running.

**Takes with a verdict (for H73 and the golden set)** — run `ns25-showcase-20261124`:

| Take | Verdict |
|---|---|
| `ours-L10-icl_sob2-merz-1` | broken: 4.8 s noise after the sob (naturalness 1) |
| `ours-L10-revoice_jakob_b2-merz-2` | not clean (naturalness 2) — passes every automatic check |
| `stock-L15-base_icl-merz-12` | "terrible and broken" (written laugh) |
| `ours-L15-icl_ownlaugh-merz-0` | "super", later "has artefacts"; first words not the speaker |
| `refs/shout_merz_rv.wav` | convincing scream, unstable from the second sentence |
| `ours-L18-stack_whisper-merz-1` | 5 / 5 / 5 |
| `ours-L10-revoice_jakob_b2-merz-5` | 4 / 5 / 5 (in the piece) |
| `ours-L10-stackcry_sob16-merz-0`, `ours-L10-vec_sob16_r2-merz-6` | 5 / 5 / 4 and 5 / 5 / 3 |
| `ours-L08-stack_screamhead-merz-6` | 5 / 4 / 4 (in the piece, trimmed) |

**Where things are**

| What | Where |
|---|---|
| script, methods, effort, commands of all three rounds | `docs/research/showcase-achtzehn-sekunden.md` |
| numbers | `LEARNINGS.md` L-2026-11-46, 47, 48 |
| production harness | `backend/benchmarks/showcase_northstar{,_lab,_video,_score}.py` |
| reusable screens | `backend/benchmarks/take_screen.py`, `backend/tests/test_take_screen.py` |
| video tool | `tools/studio/audiogram.py`, `tools/studio/README.md`, `backend/tests/test_studio_audiogram.py` |
| all takes, picks, cuts, videos (git-ignored) | `backend/tests/results/expressive/ns25-showcase-20261124/` |
| feedback | `data/studio-lab/feedback/ns25*.jsonl`; `python -m backend.benchmarks.listening_digest --only ns25` |

---

## 7. Implemented during this harvest (separate from the proposals above)

| Quick win | What | Verification |
|---|---|---|
| `take_screen.py` | the defect and word-error checks of the production as a reusable, engine-free module; the showcase harness uses it | 9 tests; reproduces the stored word-error rates of all 776 takes and the stored defect measures (sample); selection byte-identical |
| audiogram `.srt` | captions as a SubRip sidecar (`Audiogram.subtitles()`, `--srt`); written next to every showcase video | 1 test; sidecars written for the three final videos |
| stable seeds | take seeds follow the line's number, not its list position | every stored take was rendered with these values; inserting a line no longer shifts later lines |
| probe variants | `variant(probe=True)`: rendered and measured, never a candidate, not counted for stock | used for the H69 probe (24 takes, experiment `probe`) |

Not implemented, by intent: everything in section 3.

---

## 8. Priorities

Value and evidence 1–5; effort = time to a first decisive signal.

**Quick wins**

| # | What | Value | Evidence | Effort | Needs |
|---|---|---:|---:|---|---|
| Q1 | H67 + H66: re-voicing seeds × performances × registers on four voices (idea A, first step) | 5 | 4 | hours, harness; six to eight takes to hear | — |
| Q2 | golden-verdict regression file + test for screens and scores (5.3) | 4 | 5 | hours, CPU | — |
| Q3 | H73: frame likelihood on the three heard-defective takes | 4 | 2 | minutes to hours | — |
| Q4 | audiogram export for Podcast jobs (idea F) | 3 | 5 | a day | go-ahead (Studio code) |
| Q5 | `quality` block for batch rows from `take_screen` (idea B) | 3 | 4 | a day | go-ahead (server code) |

**Larger product developments**

| # | What | Value | Evidence | Effort | Needs |
|---|---|---:|---:|---|---|
| P1 | forced-frame engine contract + Hybrid in-context rows on the served path (idea D) | 5 | 4 | days; unblocks A, E, I2 | go-ahead; the varied run (H75) as the gate |
| P2 | production document with candidates, picks, trims and a retake round (idea C) | 5 | 4 | days | go-ahead |
| P3 | voice kit + delivery presets (idea E) | 4 | 4 | days, after P1 | go-ahead |

**Research bets**

| # | What | Value | Evidence | Effort |
|---|---|---:|---:|---|
| R1 | acting by demonstration to reliability: troupe (H68), selection (H67), a screen for unclean takes (H73), then real recordings (H74 → M7) | 5 | 4 | days; every step is harness-only |
| R2 | scene-level selection and beat-level direction (H70, H71) | 4 | 2 | a day on the existing pool |
| R3 | Hybrid yield vs Base on varied text (H75) | 4 | 3 | the open 30-request run |

**Recommended order:** Q2 (it protects everything else), Q1 and Q3 in the same harness session, then the
owner's decision on P1 — it is the one product step that turns three heard results (whisper, laugh, acting by
demonstration) into Studio features. P2 can start in parallel in Studio code; it does not depend on P1.

**Assumptions worth giving up** (in addition to A1–A9 of the knowledge harvest)

- **A10 — "A line is the unit of direction."** A beat is. (1.4, H70)
- **A11 — "Pick the best take per line."** Pick the best *sequence*. (H71)
- **A12 — "A delivery belongs to a voice."** A delivery is a performance that can be borrowed. (2.2.1)
- **A13 — "A better metric will choose the take."** Screens remove failures; a person choosing among five
  screened candidates is faster and better than any metric we have. (5.1)
- **A14 — "The stock comparison drives development."** It certifies; candidate ratings drive. (5.1)
