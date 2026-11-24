# Knowledge & Hypothesis Harvest — after session 24 (2026-11-24)

Requested by the owner as a harvest with strategic exploration, not a new
experiment series. It consolidates sessions 21–24, records what was learned but
never written down, questions the assumptions the work rested on, reflects on
how we evaluate, and ranks the research bets. Detailed numbers stay in
`LEARNINGS.md` (L-2026-11-…); the session narrative is in
`2026-11-24-session-24.md`. One small probe was run for this harvest because
its criterion is already checked against the owner's ears (section 5, bet B1).

**Three kinds of statement — never mix them:**

| Tag | Meaning |
|---|---|
| **[K]** | secured: measured and replicated, or heard clearly and repeatedly |
| **[T]** | technical knowledge from doing the work, true as observed, not written down before |
| **[P]** | promising hypothesis with a concrete signal |
| **[M]** | moonshot: speculative, exceptionally valuable if it holds |

Listening evidence is one listener, usually one take per cell. Where he was at
his limit (age, dialect, identity) it is called a tendency or inconclusive.

---

## 1. A working model of the model [K]

Four sessions of probes add up to one picture of Qwen3-TTS 12 Hz as we run it.

**1.1 The hierarchy of control.** What the model hears outranks what it is
told:

| Rank | Control | Evidence |
|---|---|---|
| 1 | forced or replayed codec frames | prefix replay reproduces a laugh 8/8; a male sob prefix turns a female voice male in 6/6 takes |
| 2 | in-context reference audio | a reference of speaker B with the vector of A gives B (identity to A ≈ 0, to B 0.66–0.80) |
| 3 | speaker vector | identity, gender, pitch region, "one step older" |
| 4 | text instruction | reaches whispering in 0–1 of 16 takes, crying on 1 of 4 voices, laughing in 4 of 24 |

The instruction is a *weak prior over modes the model already has*. Whispering,
laughing, sobbing and shouting all exist in the weights; the instruction rarely
selects them, an acoustic example nearly always does.

**1.2 The anatomy of a frame.** 16 codebooks at 12.5 Hz:

| Codebooks | Carry | Evidence |
|---|---|---|
| 0–1 | what is said and how: words, non-verbal events, most of the delivery, and what the accent meter responds to | two replayed codebooks keep a sob or giggle 10/10 and keep the row's own voice; one codebook loses the event |
| 2–7 | who speaks | identity switches from the row's voice to the source between 2 and 4 replayed codebooks; at 8 it is the source (0.89) |
| 8–15 | detail | 12 codebooks are an "80–90 %" draft by ear; below 12 quality breaks |

**1.3 The speaker space.** Gender is one clean axis (and flags a hijacked
voice). Real age is a weak direction (r 0.53 with years on 1,157 real speakers)
that produces a compressed shift (≈ 40 %). VoiceDesign's "about eighty" is a
different, *performed* direction (correlation −0.01 with real age). Accent is
almost not linearly present (0.58–0.63). A description can be mapped to a
vector by ridge regression without rendering audio.

**1.4 The checkpoints.** CustomVoice and VoiceDesign are dense, correlated
fine-tunes of Base; a merge at t = 0.3 designs, directs, redesigns and clones
in context. VoiceDesign realises only part of a brief (gender, pitch, "very
old", a few moods): timbre adjectives and fine ages leave no trace.

**1.5 What carried new abilities, and what did not.** Every ability gained in
session 24 came from *conditioning* — replay, partial replay, vector moves —
and none from training. Every training attempt at our data size failed
(section 3). That is the single most important strategic fact of the round.

---

## 2. Technical knowledge not written down before [T]

**Model behaviour**

1. **Instruction and acoustic proof need each other.** The sob prefix alone
   fades ("she sounds normal afterwards"); the sad direction alone reaches
   crying on one voice of four; together 12 of 12. The same in the whisper
   probe: a whispering reference alone works, the instruction adds nothing
   (7/8 with and without). The prefix *sets* a mode; a matching instruction
   *keeps* it; a mismatching context lets it decay within a sentence.
2. **Real speech is almost in-distribution.** Teacher-forced codebook-0 NLL of
   296 lay recordings from Common Voice: 1.60 nats; of the model's own design
   takes: 1.11. The Talker reads real human speech nearly as fluently as its
   own output — real audio is a legitimate source of contexts, activations and
   training targets.
3. **The model resumes its text after non-verbal frames.** An event forced at
   a pause inside a sentence does not cost words (14 of 16); forced inside a
   clause it does (2 of 2: a word lost, a phrase repeated). Text progress is
   tied to what was *spoken*, not to the frame count.
4. **Codebook 0 is not "the phonetic codebook".** Re-voicing whole utterances
   from codebook 0 alone loses words (WER 0.36–0.52 against 0.15 for the
   recordings themselves); intelligibility recovers gradually up to 8
   codebooks. Phonetic detail is spread over the first few codebooks, which is
   why partial replay is good for events and not yet for speech.
5. **Whispering is partly in codebooks 0–1, partly not.** Of two whispering
   donors re-voiced with two codebooks, one stayed voiceless on all four
   target voices and one became voiced on all four. Breath noise has a
   residual component that depends on the donor.
6. **Strong deliveries move the encoder identity far more than the ear.**
   Crying: encoder identity 0.02–0.2, heard "plausibly the same person" (4).
   Whisper: 0.29 by instruction alone. Old age: falls by construction. The
   encoder identity is a *neutral-speech* identity measure.
7. **Instruction reach is voice-dependent.** The sad direction makes Emma cry
   and leaves Jakob "almost neutral"; the whisper axis works on Jakob 2/2 and
   Markus 0/2; the age move works on three men and not on Emma. A control that
   works on one voice says little about the next.
8. **"Old" has two meanings.** The owner hears the performed style (slow, low,
   narrow range) as "credibly old" 3 of 4 times; a ten-year shift of the
   real-speaker regressor is inaudible to him. His free age guesses still
   match the regressor (45–50 vs 49, 55+ vs 54, ≈ 30 vs 24).
9. **Level is an uncontrolled side channel.** Strong vector moves and steering
   lower the level by 10–20 dB; steering collapses the level *inside* a take
   from about 1.5 s. Level-matching hides the first and cannot fix the second.
10. **Class-mean differences of heterogeneous clips are not steering
    directions** — two laughs, 110 clips per accent, 150 labelled takes per
    attribute class all failed or half-worked; twelve *matched pairs* from the
    model's own takes worked for whisper. Matching matters more than count.

**Measurement**

11. **A general audio classifier needs 1 s windows and a neutral baseline.**
    Probabilities of confirmed laughs are 0.008–0.47; 2 s windows give AUC 0.74,
    1 s windows 0.96. "Sigh" and "Gasp" fire on ordinary speech. It is deaf to
    giggles and to the sobbing rated 5/5.
12. **The accent meter is unusable as an absolute number on synthetic
    speech:** takes with no reference at all score 0.05–0.71. It also hears
    room and microphone (the gap it showed between clone types was mostly
    inaudible).
13. **The gender axis reproduces "is male now"** (−1.4 and −1.6 heard male,
    +0.1 accepted). The voicing ratio reproduces "is whispering" (16/16). WER
    catches garbled starts but not reverberant artefacts.
14. **Listening scales saturate.** 64 % of 179 naturalness ratings are 5, 85 %
    are ≥ 4; the "do you hear this accent" scale gave the standard-German
    control a 4. A scale that cannot say "no" measures nothing.
15. **Where the listener cannot decide** (all 1,076 events): expressiveness
    1 % "cannot judge" and A/B always decided; naturalness 4 %; identity 10 %
    (A/B: 25 % undecided); "fit" A/B (age, accent, older/younger) 38 %
    undecided.

**Engineering**

16. Forcing only some residual codebooks must happen *inside* the
    CodePredictor (later codebooks are sampled given earlier ones); a
    `LogitsProcessor` with any extra parameter is rejected by the generation
    loop. `Control.prefix_books` does both, per frame if wanted.
17. Variable batch shapes cost 15× on this runtime (classifier scan 2.4 s →
    0.15 s per take with a fixed batch and half precision) — the same effect
    as the MIOpen search stalls of session 23.
18. Two GPU processes at once coincided with a full system freeze; a research
    process can hang at exit after an exception inside generation hooks.
19. A Listening Lab manifest with "+" or "." in a trial id is silently
    ignored — the experiment never appears and nobody is told.
20. Keyword rules on self-reported labels bite ("Niedersächsisch" ≠ Saxon).
    Mozilla's own Common Voice distribution needs an account; the corpus was
    read from a community mirror at a pinned revision.
21. The fine-tuning loss shipped with qwen-tts 0.1.1 is misaligned by one
    codebook (session 23) — any future training must use the aligned loss in
    `research_train.py`.

---

## 3. What failed, and why [K]

| Approach | Outcome | Cause as far as known |
|---|---|---|
| Steering laughter from two examples | mixed onsets (sob-like, stutter) | a mean of unmatched examples is not a direction |
| Accent steering from 296 real clips | nothing | same; speakers and channels dominate the mean |
| Attribute steering from 960 labelled takes | percept present, level collapses | direction contains the level component; additive push accumulates through the autoregression |
| LoRA and slot offset from 12 pairs | nothing transferable | data size; and at first the misaligned library loss |
| Speaker guidance (CFG) | no identity gain | the identity ceiling is not a sampling effect |
| 0.6B design distillation | metrics up, audio worse | optimised teacher similarity, not audio quality |
| VoiceDesign-label age score as an age meter | uncorrelated with real age | it learned the performed old voice |
| Plain "voice A + reference of B" | output is B | the reference outranks the vector |
| Re-voicing whole utterances | words lost | phonetic detail beyond codebook 0–1 |
| AudioSet classifier for sobs and giggles | misses them | short events inside speech; classes trained on isolated sounds |
| Dialect and timbre by description | not realised | VoiceDesign has no place to put them; accent is not in the vector |
| Fine age steps validated by ear | not orderable | below the listener's threshold |
| Closed-loop age dosing | parked | no way to validate the target |
| Instruction on top of an in-context clone | barely acts | reference outranks instruction |
| Hybrid text design vs VoiceDesign | slightly behind | merge trades design fidelity for the other jobs |

---

## 4. Assumptions worth giving up

**A1 — "The instruction is the control surface."** It is the weakest of four
controls. A product that puts a text box at the centre exposes the least
reliable lever. *An example is the reliable lever; text should choose the
example.*

**A2 — "A voice is a vector."** A voice is a vector for timbre plus whatever
the context supplies for pronunciation and delivery. Dialect, crying and
whispering are not attributes of a stored voice; they are properties of a
*performance*.

**A3 — "New abilities need new weights."** Nothing we trained helped; several
things we merely *replayed* did. Before any fine-tuning, ask whether the
ability already exists in rare takes and can be carried by context.

**A4 — "Identity = encoder cosine."** Only for neutral speech.

**A5 — "A blind A/B by the owner is the gold standard for everything."** It is
excellent for *is the event there* and poor for *which of two subtle things is
more* (section 6).

**A6 — "External reference audio is training data."** With partial replay it
would be a *donor of performances*, usable on any voice without training — a
different order, and a different licence question.

**A7 — "The Talker is where the work is."** The speaker is rendered by the
CodePredictor (codebooks 2–7), and the CodePredictor is also where the frame
time goes (15 sequential codebooks). Identity, quality and speed may all be
cheaper to change there than in the 1.7B Talker.

**A8 — "A take is one generation."** Takes can be *composed and edited*: an
approved beginning replayed exactly, an event inserted, a reference supplying
the delivery. Regenerating the whole take to change one thing is a habit, not
a necessity.

**A9 — "Isolate every variable before building."** For reversible features
whose failure is audible in use, a prototype in a real workflow teaches more
than another listening grid (section 6).

---

## 5. Promising hypotheses with a concrete signal [P]

Each: signal → mechanism → potential → smallest test. IDs continue the
register (H55 …); B-numbers are the ranked bets of section 8.

### B1 · H55 — Delivery by example, in the row's own voice

- **Signal (probe run for this harvest, 2026-11-24):** whisper instruction
  alone 0/16 voiceless takes. A whispering take of another voice as in-context
  reference: 15/16 — in the donor's voice (identity to the target 0.10). The
  same reference *re-voiced as the target with two codebooks*: 7/8 voiceless
  when the re-voiced reference itself stayed voiceless (1/8 when it did not),
  identity as with the instruction alone, the female voice stays female.
  Criterion: voicing ratio < 0.3, which agreed 16/16 with the owner.
- **Mechanism:** the reference outranks the instruction (1.1); two-codebook
  re-voicing removes the donor's voice from the reference (1.2); the mode
  latches (2.1).
- **Potential:** one mechanism for *every* delivery the model has but the
  instruction cannot reach — whisper without a steering hook, crying, laughing
  speech, tired, old, sing-song — using the in-context path that already
  exists in the engine. A library of example takes becomes the control
  surface (A1).
- **Smallest test:** (a) four codebooks for the donor that lost its whisper;
  (b) the same recipe with a crying take as reference and the gender axis +
  onset rule as checks; (c) one listening round of eight takes.

### B2 · H52/H50/H56 — An event grammar: `[laugh]`, `[sob]`, `[sigh]` at any position, on any voice

- **Signal:** two-codebook events keep voice and event (10/10 by axis and
  onset rule); events at a pause inside a sentence complete the text 14/16;
  the laugh score in the insertion window rises 8/8. Heard: prefix laughs 8/8,
  own laughs 4/4, crying 12/12.
- **Mechanism:** forced frames outrank everything; codebooks 0–1 carry the
  event; the model resumes its text after non-verbal frames.
- **Potential:** markup in the script compiled to forced frames — the
  capability the reference system sells as audio tags, but deterministic,
  placeable and repeatable. Removes the need for external "laughing speech"
  clips.
- **Smallest test:** place events at word boundaries from an ASR alignment of
  the first pass instead of an energy minimum; count lost words on 32 takes.
  Then the pending listening round (`s24d-events-and-accent`).

### B3 · H57 — The model as its own quality gate (likelihood)

- **Signal:** real speech scores 1.60 nats, own takes 1.11 (2.2); the takes
  the owner called "defective" have a garbled or reverberant stretch that WER
  only sometimes sees (2.13).
- **Mechanism:** a stretch the Talker would not have predicted from its own
  context — babble, a second language, a click — should show as a run of
  high per-frame NLL when the finished take is teacher-forced.
- **Potential:** an artefact detector with no external model, per frame,
  usable to reject takes before the owner hears them and to locate the seam of
  an edit. Complements the gender axis and WER as an automatic casting gate
  (H22).
- **Smallest test:** frame NLL on takes with a known defect (the target-80
  take with "foreign language" at the start, the direction take with a
  defective first three seconds, the anchor takes with noise from second 12,
  the 0.6B takes) against clean takes of the same voices; AUC of the maximum
  windowed NLL. All data exists; minutes of compute.

### B4 · H58 — Edit, don't regenerate (replay + inpainting)

- **Signal:** exact replay of the first frames of a take followed by free
  generation is how the previews (session 23) and the insertions work.
- **Mechanism:** replay prefix → generate the changed middle → *force the
  original tail* and let B3's likelihood say whether the seam is plausible;
  retry with another seed if not.
- **Potential:** fix one word in a three-minute narration without touching
  the rest; keep the approved opening of a take and try five endings. This is
  the Studio capability that changes how long productions are made.
- **Smallest test:** replace one clause in the middle of ten takes; seam NLL
  and WER; listen to the three best and three worst seams.

### B5 · H59 — A faster CodePredictor from what the codebooks carry

- **Signal:** 12 codebooks are a usable draft (−16 … −23 % per frame); the
  codebooks have separable roles (1.2); the CodePredictor runs 15 sequential
  steps per frame and the "fast" variant anti-scales with batch size.
- **Mechanism:** codebooks 8–15 are detail given codebooks 0–7 and the Talker
  state — a small parallel head could predict them in one step. Training data
  is unlimited and free: the model's own takes, teacher-forced, with the
  aligned loss.
- **Potential:** the largest remaining share of frame time on the AMD stack;
  directly on the performance North Star, with a quality gate that is
  measurable (the full predictor is the reference).
- **Smallest test:** time per codebook on the served path; train a
  two-layer head for codebooks 12–15 on 2,000 own takes; agreement with the
  full predictor, WER, identity; one listening pair.

### B6 · H60 — Rare modes become reliable through mined-at-scale self-distillation

- **Signal:** B1 turns a 0/16 instruction into 7/8 by context. Earlier LoRAs
  failed on 12 pairs (and on a misaligned loss).
- **Mechanism:** use B1 to render hundreds of validated examples of a mode
  per voice, then train the *instruction* to select what context already
  selects — with the aligned loss and an automatic acceptance criterion.
- **Potential:** the weak instruction (A1) becomes strong for the modes we
  care about; no example needed at run time; the product's text box starts to
  mean something.
- **Smallest test:** 400 whisper takes by B1 (accepted by voicing), LoRA on
  the Hybrid Talker, instruction-only whisper rate before and after on
  held-out voices. A training run: **needs the owner's go-ahead**.

### B7 · H61 — The listener model

- **Signal:** three automatic measures already reproduce verdicts (voicing,
  gender axis, the age regressor against free guesses); 1,076 judged events
  exist; undecided rates differ sharply by question type (2.15).
- **Mechanism:** fit simple predictors of *this listener's* answers from the
  measures we have, with honest uncertainty; ask him only where the predictor
  is unsure or the decision is expensive.
- **Potential:** fewer listening rounds, and a principled answer to "is this
  worth asking". Also the label source for rating-driven axes (H24).
- **Smallest test:** leave-one-experiment-out prediction of "event present"
  (expressiveness ≥ 4) from classifier, onset rule, voicing and WER on the
  existing feedback.

### Further signals, lower priority

- **H62 — Voice from the CodePredictor side.** If codebooks 2–7 are the
  speaker, an identity ceiling (session 22) may be a CodePredictor limit, not
  a Talker limit: compare identity when the Talker row uses vector A and the
  predictor is conditioned as now. No test design yet.
- **H63 — Accent through the text channel plus a re-voiced reference.**
  Dialect spelling changed pronunciation by ear in session 21 (H5); a
  re-voiced dialect reference did not clearly add accent. Together they have
  not been tried. Low expectation, cheap.
- **H64 — Delivery memory across rows.** Mode latching suggests a long
  production stays in character if each row starts from the last second of the
  previous one (re-voiced or own): continuity for dialogue and narration.
- **H65 — Magnitude estimation instead of A/B for graded attributes.** The
  owner's free age guesses agreed with the regressor where his A/B choices did
  not resolve.

---

## 6. Evaluation and strategy: what our method can and cannot tell us

### 6.1 Where the evidence is solid

| Question type | Reliability | Basis |
|---|---|---|
| Is a salient event there? (whisper, laugh, sob, shout) | **high** | 1 % "cannot judge"; A/B always decided; crying replicated on 4 voices, 4 texts, 3 seeds; verdicts reproduced by simple measures |
| Is the take broken? Is the text complete? Wrong gender? | **high** | spontaneous, consistent comments; WER and gender axis agree |
| Is it natural? | **saturated** | 85 % of ratings ≥ 4 — it only flags failures |
| Same person under a changed delivery? | **low** | 10 % "cannot judge", 25 % of A/B undecided, and he says so |
| Which of two is older / more accented? | **low** | 38 % undecided; one step is heard, a gradation is not |
| Subtle quality differences (12 vs 16 codebooks, streaming seams) | **adequate for "good enough"**, not for ranking | "80–90 %", "same" |

### 6.2 Where we misled ourselves

1. **Counting single A/B answers as effect sizes** ("3 of 4") in exactly the
   question types where a quarter to a third of the answers are undecided.
2. **Metrics we trusted before checking them:** encoder identity under a
   changed delivery, teacher similarity in the distillation, the label-trained
   age score, the accent meter's absolute value, classifier probabilities.
   Each looked like a result and was partly an artefact.
3. **Screening then reporting:** takes were pre-selected by the feature that
   was then reported; thresholds were read off the takes they were tested on.
4. **Scales without a "no":** the accent question, naturalness.
5. **Growing rounds:** 61 trials in one afternoon for questions of which a
   third were at the listener's limit — and one experiment that was never
   visible because of an invalid id.
6. **Level and recording quality as hidden variables** in several comparisons.

### 6.3 How to handle uncertainty from here on

- **Ask presence, not degree.** "Do you hear X — yes / no / unsure" for events
  and modes. Keep A/B for the rare case where two candidates must be ranked
  and the difference is expected to be large.
- **Every round carries its own noise measurement:** two blind repeats and one
  control (a take that should get "no"). If the repeats disagree, the round
  says so before any conclusion is drawn.
- **Report three states:** clear / tendency / inconclusive. An undecided or
  "hardly any difference" answer is recorded as inconclusive, never as a small
  effect.
- **Validate a measure once against clear verdicts, then let it stand in**
  (voicing, gender axis, WER, onset rule). Do not ask again what a validated
  measure can answer; do not trust a measure that has not been validated.
- **Free estimates for graded attributes** ("how old is this voice?") instead
  of ordering two takes.
- **Stop rule:** a question is closed when the next answer could not change a
  decision, or when the listener marks it as beyond him. Closed is not
  "refuted"; it is "not decidable here".

### 6.4 When to experiment, when to build

| Situation | What to do | Examples now |
|---|---|---|
| **Irreversible or expensive**: training runs, defaults of the served engine, removing an engine, performance claims, anything that changes weights or stored data | controlled experiment, measurement, quality gate — as the agent contract already demands | B5, B6; Hybrid ICL in the served path |
| **Reversible and failure is audible in use** | first positive signal → experimental method in the Voice Lab (maturity "experimental", ADR-0007) behind the existing recipe/method plumbing; learn from use | event prefixes, delivery by example, "older / very old", clones of dialect speakers |
| **About flow, consistency, fatigue, pacing, long form** | make a real piece and review it in context | the audio showcase; a two-voice dialogue with events |
| **Below the listener's threshold or decision-irrelevant** | close provisionally with a one-line note | fine age steps, in-context vs vector accent gap, reference-system benchmarks, 12 vs 16 codebooks as a ranking |

The honest reading of session 24: the isolated listening grids were the right
tool for *discovering* that crying, laughing and whispering can be reached,
and the wrong tool for *refining* age and accent. Three results (events,
delivery by example, coarse age) are past the point where another grid teaches
more than a prototype.

### 6.5 What is practically relevant and audible

Relevant in every production: the event is there; nothing is broken; the right
person and gender; every word; consistent level; timing that fits. Not
relevant at the precision we were chasing: ten years of apparent age, the last
increment of accent strength, an identity nuance under crying, codebook counts
above 12. Research effort should follow the first list.

### 6.6 Technical opportunities this opens

- **An automatic gate before the owner listens** (H22 with B3): gender axis,
  WER, level, voicing, frame likelihood. He hears candidates, not failures.
- **Use as the label source:** which takes he keeps, re-rolls or trims in real
  workflows is a cheaper and more honest signal than a rating grid — the Lab
  store already records sessions and kept takes.
- **The listener model (B7)** decides what is worth asking.
- **Showcase-driven research:** a long piece exposes the failures that matter
  (level jumps between rows, an event that repeats identically, a voice that
  drifts) without anyone designing an experiment for them.

---

## 7. Moonshots [M]

### M1 — Voice acting by demonstration

*Speak the line the way you want it; any voice in the cast says it that way.*

- **Signal:** codebooks 0–1 carry what and how, 2–7 carry who (1.2); delivery
  by example works for whisper through a re-voiced reference (B1); real
  speech is almost in-distribution (2.2).
- **Mechanism:** encode the director's own recording, keep codebooks 0–1,
  render the rest for the cast voice. Today whole utterances lose words
  (WER +0.1 … +0.4) — the gap between "works for events" and "works for
  speech" is the research.
- **Potential:** the director's microphone becomes the control surface;
  timing, emphasis and emotion are *performed* instead of described. It also
  turns any reference system or actor into a donor of performances rather
  than training data.
- **First test:** re-voice the model's *own* expressive takes (clean,
  in-distribution, text known) to another voice with 2, 3 and 4 codebooks —
  the cleanest case; if words survive there, the remaining problem is the
  noise of real recordings. Then the owner speaks five lines.

### M2 — A four-layer production format

Score (text, events, timing) · Performance (codebooks 0–1) · Voice
(codebooks 2–7 from a speaker) · Detail (8–15). A take stored as layers can be
re-cast, re-directed or re-timed without starting over; a production becomes a
document, not a pile of WAVs.

- **Signal:** the codebook ladder; replay and insertion; 12-codebook drafts.
- **Risk:** the layers are not cleanly separable (2.4, 2.5).
- **First test:** M1's first test is also this one.

### M3 — A dialect dial that is independent of the voice

- **Signal:** accent is in pronunciation (0.89–0.91), not in the vector; the
  Talker produces codebook 0 from text; real Austrian and Swiss speech is
  almost in-distribution; 230 labelled speakers exist locally.
- **Mechanism:** a small adapter on the Talker only (text → codebooks 0–1),
  trained on real accented speech with the aligned loss; speaker rendering
  untouched.
- **Potential:** "this voice, Viennese" — the one request no path can
  currently serve.
- **First test:** LoRA on ≈ 1,000 Austrian clips; strong-accent check by ear on
  two saved voices against the control. A training run — owner's go-ahead.

### M4 — Live directing

Streaming (first audio ≈ 0.2 s in the harness) plus forcing at run time: an
event, a mode change or a re-take of the next clause while the take is
speaking. An instrument rather than a renderer.

- **Signal:** streaming verified in the harness; insertion at pauses works.
- **First test:** in the streaming harness, trigger a laugh at the next
  detected pause from a key press; measure the delay to the event.

### M5 — The model that listens to itself

Activation probes decode what a take *is* (age 0.81, mood, pace from the
Talker's own activations); likelihood says where it is implausible. Together:
an internal critic that scores a running take and resamples a frame window
before it is ever decoded — sample-and-select inside one take.

- **Signal:** attribute decodability from activations (session 24); B3.
- **First test:** B3; then resample only the flagged window by replaying
  around it (B4).

### M6 — A voice that learns from its own best takes

Every kept take becomes a potential reference; retrieval by description picks
the example for the next line (A1). The product improves with use and without
a single weight update — and what it has learned is inspectable and
deletable.

- **Signal:** B1; the Lab store already holds kept takes and their briefs.
- **First test:** for ten directed lines, retrieve the nearest kept expressive
  take of the same voice as reference; compare with the instruction alone by
  the validated measures.

---

## 8. The bets, ranked

Potential and evidence 1–5; effort = time to a first decisive signal.

| # | Bet | Potential | Evidence | Effort to first insight | Needs |
|---|---|---:|---:|---|---|
| **B1** | Delivery by example in the own voice (H55) | 5 | 4 — whisper 7/8 vs 0/16 by a validated measure | hours: crying and laughing references, 4 codebooks, 8 takes to hear | — |
| **B2** | Event grammar at any position, any voice (H52/H50/H56) | 4 | 4 — heard for start events; measured for two-codebook and mid-sentence | hours: alignment-based placement; pending listening round | owner's go-ahead for the product field |
| **B3** | Likelihood as the model's own quality gate (H57) | 4 | 2 — one indirect signal | minutes to hours: data exists | — |
| **B4** | Edit, don't regenerate (H58) | 5 | 3 — replay and insertion work; the seam is untested | a day | B3 helps |
| **M1** | Voice acting by demonstration | 5 | 2 — works for events and whisper, loses words for speech | a day for the clean-case test | — |
| **B5** | Parallel head for the late codebooks (H59) | 4 | 3 — 12-codebook draft, role split | days; a (small) training run | go-ahead; served-path timing first |
| **B6** | Rare modes reliable by self-distillation (H60) | 4 | 2 — depends on B1 at scale | days; training | go-ahead |
| **B7** | The listener model (H61) | 3 | 3 — three measures already reproduce verdicts | hours, CPU only | — |
| **M3** | Voice-independent dialect dial | 4 | 2 | days; training | go-ahead |
| **M6** | Learning from kept takes by retrieval | 4 | 2 — follows from B1 | a day after B1 | — |
| **M4** | Live directing | 3 | 2 | a day in the harness | streaming route |
| **M2 / M5** | Layered format; self-listening | 5 / 4 | 1–2 | follow from M1 / B3 | — |

**Recommended order:** B1 and B3 first (cheap, and each unlocks others), then
B2 into an experimental Voice Lab method while the showcase is produced, B4
as the first Studio-level capability, M1's clean-case test alongside. B5 is
the performance bet and should start with a served-path timing, as the
contract requires. Training bets (B5, B6, M3) wait for the owner's go-ahead.

**Provisionally closed:** fine age gradation; closed-loop age dose; accent
steering; speaker guidance; tiny-data adapters; the label-trained age score
as a meter; external benchmarks of abilities we already have.

---

## 9. Hypothesis register, consolidated

Earlier ids keep their meaning (session 21 §8 and §13, session 22 §4,
session 23 §2, session 24 §3, §7.3, §8.3). Overlapping hypotheses are merged
into themes; the state is the latest.

| Theme | Ids | State |
|---|---|---|
| One engine for every job | H10B, H25, H19 | supported; Hybrid text design slightly behind VoiceDesign; served ICL path open |
| Fewer codebooks / faster predictor | H1, H1c, **H59** | 12 codebooks usable as draft; parallel head for late codebooks = bet B5 |
| Host-sync and runtime hygiene | H2, MIOpen findings | open (served A/B outstanding) |
| Sampling control | H3, H30, H31 | weak / refuted |
| Instruction language, tags, thinking mode | H4, H14, H15 | open, low priority — the instruction is the weak lever (A1) |
| Spelling as pronunciation control | H5, **H63** | supported by ear for Bavarian; untested with a re-voiced reference |
| Speaker space: axes, sampling, feedback | H7, H11, H12, H20, H43, H45 | gender axis verified; age: one step by ear, gradation not decidable; real-speaker regressor matches free guesses |
| Dosing by a score in a loop | H44 | parked |
| Anchored redesign | H8, H13 | ages with artefacts |
| Description → vector | H23 | supported |
| Previews, streaming | H18, H21, **M4** | verified in the harness; routes open |
| Casting gates and maps | H22, H26, H28, **H57** | H22 gains the gender axis and (bet B3) likelihood |
| Rating-driven axes; listener model | H24, **H61**, **H65** | bet B7 |
| Delivery by example | H16, H17, H29, H34a, H48, **H55**, **H64** | plain reference overrides the voice (refuted as a voice-keeping method); **re-voiced reference supported for whisper (B1)** |
| Steering | H32, H39, H41, H49 | works from matched pairs (whisper); fails from unmatched means; level collapse open |
| Tiny-data training | H34, H36, H35, **H60** | refuted at 12 pairs / by ear for 0.6B; revisit only with mined data (B6) |
| What a brief realises | H37, H40 | verified / answered |
| Non-verbal events | H38, H38b, H42, H42b, H50, H52, H53, **H56** | start events heard; crying heard 12/12; two-codebook and mid-sentence measured; grammar = bet B2 |
| Screens and classifiers | H46 | partly: whisper and breathy laughs only |
| Real speakers | H45, H47, H51, **M3** | accent carried by clones (tendency); not transferable to another voice so far |
| Re-voicing, layers, demonstration | H52, H54, **H62**, **M1**, **M2** | events yes; whole utterances lose words |
| Editing by replay | H9, **H58** | bet B4 |
| Self-evaluation inside the model | **H57**, **M5** | bet B3 |
| Learning from use | **M6** | follows B1 |
