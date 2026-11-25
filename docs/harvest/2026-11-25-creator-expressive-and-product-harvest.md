# Creator, expressive slice — Product & Knowledge Harvest (2026-11-25, session 26, part 2)

What the second half of the session built, what the first real results say, a critical look at the Creator as a
product after its first day, and where product and research should go next. Decision record: ADR-0010 (with
ADR-0009). Reference: `tools/studio/CREATOR.md`. Findings: `LEARNINGS.md` L-2026-11-52…54. Earlier field report:
`2026-11-25-creator-first-slice.md`.

Tags: **[K]** observed and backed · **[P]** plausible, not confirmed · **[I]** product idea · **[R]** research
question with its cheapest test · **[N]** North-Star idea.

**Listening caveat for everything below.** The agent cannot hear. Every statement about audio is a transcript, a
signal measure or a server record. Whether a whisper sounds like a whisper to a person, whether the laugh is
funny or grotesque, whether anyone cries: unknown until the owner listens. The takes are in the Creator, work
*Alice's Adventures in Wonderland*, part *Expressive test (experimental)*.

## 1. What this part delivered

| Item | State |
|---|---|
| Forced frames per batch row in the served engine (performance transfer, event prefix), opt-in, experimental | implemented · 8 tests against fakes · run on the real model |
| Whisper, laugh, crying in the Creator: by the director, by note, by hand; donor-then-transfer; donor gate; donor reuse; honest fallback | implemented · 22 Creator tests · one real part, three runs · **not listened** |
| Cause of the per-batch fixed cost | partly attributed (model reload at every engine change; not polling, not screening); one cause removed in the Creator; effect **not measured** |
| Pasted book text (hard-wrapped, mixed quotation marks) | fixed after the owner's first own text broke at the first step |
| Standard path, projects, weights | unchanged for batches without an expression; no checkpoint written; works and takes of earlier productions untouched |

## 2. The expressive slice, plainly

**How it works.** An event is one field of a passage's direction. Such a passage is not rendered by instruction;
a *donor* performs it and the cast voice takes the performance over: the donor's first two codebooks (melody,
timing, the noise of a whisper, the laugh) are replayed while the remaining fourteen are sampled for the cast
voice (L-2026-11-44). For a whisper the donor is a voice designed for the character and the event; for a laugh or
a sob it is a heard research event replayed in front of a native speaker.

**What the first results say [K]** (L-2026-11-53, four lines, three runs):

- It **can** produce a voiceless whisper on a saved designed voice with the words intact (voiced share 0.06–0.16
  against 0.44–0.96 for speech) — the thing the served engines never did by instruction (0/16 in session 24).
- It is **a draw**. The same line got a voiceless donor in one run and none in eight further draws. The product
  therefore has to keep what worked (it now reuses a proven donor for the passage) and to say when nothing did.
- On a **child's voice** the best whisper was half-voiced (0.22–0.25) and lost "Don't" — the negation.
- The **laugh** kept its words once the event was short (1.7 s instead of 2.7 s); with the long one the model went
  on laughing for ten seconds.
- **Crying** produces a complete, fully voiced line close to the speaker. Nothing in the screen can tell whether
  it cries.

**Verdict.** Usable as an *experimental* feature for a user who listens to the result: it is honest (method,
donor and doubts are on the take), contained (a switch per work, a fallback, no effect on other passages) and
cheap to extend (section 6). It is not reliable: a production with twenty events will contain several that did
not land, and only the whisper is checked by a measure.

**What made it cheap to build [K].** The document model of ADR-0009 held: an event was one field, one branch in
`document.route`, one function in `production`. Fingerprints, retakes, undo, cuts and exports needed no change.
The engine side is one module with two hooks. This is the first evidence that "new methods plug in at the route"
was a real seam and not a hope.

## 3. Critical product retrospective

The brief asked for a Creator a person can give a text or an idea and get a production they then direct. After
one day it exists and runs. This section is about what is wrong or unproven, in the order in which a user meets it.

### 3.1 The front door was tested with clean text only [K]

The owner's first own paste (an e-book chapter) produced 80 snippets and no dialogue. Both test texts had been
prepared by the developer and had blank lines and matching quotation marks. The defect was trivial; the lesson is
not: **every acceptance test so far used input the developer made.** Still untested: PDF text with hyphenation
and page numbers, web pages, German quotation marks and dialogue dashes, a script exported from a word processor,
a text of 30 pages.

### 3.2 Nobody has listened [K]

Two productions, one expressive part, about seven minutes of audio, every quality rule and every threshold — all
set from transcripts and signal measures. The whole ranking of next steps still assumes that the first automatic
pass is acceptable. This is the largest open risk of the product and it costs ten minutes to close. A second day
of building on unheard audio would be building on sand.

### 3.3 The wait [K]

A production takes about three times its audio length; an expressive line about 35 seconds. During that time the
user sees a progress bar. Takes appear as they finish and can be played, but nothing invites it and nothing can be
decided early. For a chapter of twenty minutes this is an hour without a decision point.

### 3.4 "For your ears" does not scale [K/P]

Every strong delivery and every event is marked for the ear — correctly, because no measure decides them. In a
dialogue-heavy part that is a third of the passages. The product hands the user a list and no way through it: no
queue, no "these six first", no one-key verdict, no memory of what the user found good. The flag is honest and
the workflow behind it is missing.

### 3.5 The donor is invisible [K]

An expressive take names its donor in one line of text. The user cannot hear the donor, cannot see that four
were tried and three rejected, cannot ask for another donor, cannot say "this one, again". The product makes the
most consequential choice of the method — who performs — and hides it. The same is true of voice candidates in
casting to a lesser degree.

### 3.6 Events are whole-line and binary [K]

A real direction is "a short laugh, then dry", "starts normally and ends in a whisper", "one sob in the middle".
The field knows `whisper | laugh | cry` for a whole passage. Beats (a line split in three) help for transitions
between passages, not inside a performance. The research harness could place events inside a sentence
(L-2026-11-44); the served contract can (a prefix is just frames) but the Creator does not ask for it.

### 3.7 The word check lets a negation through [K]

"Don't turn around" became "Turn around" and passed, because the check forgives one word in nine. For an
audiobook a missing "not" is worse than a mispronounced name. A measure of word error is not a measure of meaning.

### 3.8 Four large models on one 16 GB card [K]

Casting (VoiceDesign), faithful lines (Base), directed lines (CustomVoice), events (Hybrid), plus the recogniser.
The server keeps models together only while 6 GB are free, so productions reload models (L-2026-11-52). The
Creator now orders its work to reload less; the real answer is fewer models or a residency plan that knows the
production.

### 3.9 Housekeeping debts [K]

- Every cast character with a designed voice creates a saved voice on the server; nothing removes voices a work
  no longer uses. (Donors do not: they are rendered into the work's one design draft and only add history rows.)
- Kept acoustic codes are never deleted, and every donor is a generation in the server's History.
- The store has no retention for unused takes; a book will grow by gigabytes.
- The Creator is not available to agents as MCP tools, against the repo's own agent-native rule.
- The UI is English; the owner works in German.
- The legacy Podcast workspace has no migration path yet; "legacy" is a label, not a plan.

### 3.10 What I would do differently

1. **Dirty input first.** Collect ten real texts from the owner before writing the atomiser's second version.
2. **A listening checkpoint before the second feature.** Ten minutes of the owner's ears after the first slice
   would have ranked today's work with evidence instead of assumption.
3. **The range card before automatic events.** Finding out per passage, per production, whether a voice can
   whisper is the expensive place to find out. It is a property of the voice and belongs to casting (4.2).
4. **Show the donor from the start.** Hiding the method made the UI simpler and the feature less trustworthy.

### 3.11 What held up [K]

The work-as-document model; verbatim text by numbered atoms; derived validity (a recast or a new direction
re-renders exactly what it must); plans from notes; immutable cuts as the only export source; fallbacks that say
what happened. None of these needed rework when events arrived, and the owner's own production ran on them.

## 4. Product approaches

Each as a handoff card: what the user gets, why now, what it needs, how large.

### 4.1 The listening queue [I, small–medium, highest value]

After a production: **"Listen: 7 takes, 1:40"** — a guided playlist of exactly the passages marked for the ear,
each with its context sentence before it, and three keys: *good*, *again*, *wrong feeling* (opens the note field).
*Again* queues a retake while the queue continues; *good* is remembered. Needs nothing new on the server. It
closes 3.2 and 3.4, makes the wait useful (the queue can start while the production runs), and it is the
collection mechanism for 4.2, 5.5 and 6.2: every verdict is a label on a take with a known method.

### 4.2 The range card: what a voice can do, found out once [I, medium]

When a voice is cast, a background job tries the events on three standard lines and keeps what passes: *whispers
✓ (donor kept) · laughs ✓ · cries — unheard*. The cast card shows it; the director's plan can warn ("the script
has four whispers, this voice has none"); a passage with an event starts from the voice's proven material and
draws new donors only on request. Needs: donor codes bound to a voice and an event as assets (the store exists),
and — because a transfer replays content — a method that carries a *delivery* without the *words* (stacked
context, 5.1) to make a kept donor useful for other lines. Without 5.1 the card is still an honest pre-flight.

### 4.3 The donor as a visible, choosable thing [I, small]

In the take list of an expressive passage: *Performed by: a designed donor ▸ play · another donor · keep this
donor for the voice*. Rejected donors are listed with the reason ("voiced"). Small UI work on data that is
already there (`take.donor`, the donor screen); needs the Creator to cache donor audio like take audio.

### 4.4 Events with a position and a strength [I, medium]

`event: {kind, where: before | through | after | at "<words>", strength: light | clear | strong}`. *Before* is a
prefix on the transfer or a separate short take joined by the montage (the montage already places beats and
levels them; a separate laugh can be chosen and retaken on its own and cannot make the line run away). *Through*
is today's method. *At* needs events inside a sentence (served contract ready, routing not). Start with
*before* as a separate take: it needs no forced frames at all once a voice has a laugh in its range card.

### 4.5 An audition before the production [I, small]

"Hear the first scene" — render thirty seconds with the proposed cast and directions before spending ten minutes.
Cast and tone are decided on little audio; today the first chance to disagree is after everything is rendered.

### 4.6 A meaning check for the words [I, small]

For takes whose transcript differs from the text at all: one short assistant call, "does this change what is
said?" (negations, names, numbers), and a hard fail if it does. Text only, a few calls per production. Closes 3.7
without making the word check stricter for harmless differences.

### 4.7 Works own their voices [I, small–medium]

Voices designed for a work stay inside it (hidden from the global list) until the user promotes one; deleting a
work offers to delete them; donors never become voices. Needs a profile field on the server or a naming rule and
a filter in Studio.

### 4.8 Import a book [I, medium]

EPUB, PDF, DOCX and plain text files with chapter detection: a book becomes a work with its parts in one step,
interpreted chapter by chapter in the background, produced on demand. The document model already supports it; the
missing parts are the readers and an intake test suite built from real files (3.1).

### 4.9 Tell the server the plan [I, small, server-side]

The Creator knows when casting is over and which engines a production still needs. A small residency hint
("these engines, in this order", or "release VoiceDesign") removes reloads without guessing in the registry.

### 4.10 Creator operations as MCP tools [I, small]

The routes are already the agent surface; wrap the eight that matter (create, add part, state, revise, produce,
job, export, listen-queue). Then an agent can produce and the owner only listens.

## 5. Research approaches

Bounded questions, each with the cheapest test. None is a "round"; each is an afternoon with a table at the end.

1. **[R] Whisper by re-voiced example in the served engine.** The research found 7/8 (L-2026-11-45) against a
   draw for designed donors here. Needs "stacked context" in the contract (a reference take placed in the row's
   context). *Test:* the eight research lines through the served path; voiced share and words.
2. **[R] Donor yield by description and voice type.** Five whisper descriptions × four voice types (child, woman,
   man, old man) × eight draws, voiced share of each donor. Output: the description table `expressive_donor`
   should use, and whether "old man" is simply a bad whisperer in VoiceDesign.
3. **[R] How many codebooks carry voicing?** A half-voiced donor became fully voiced after the transfer
   (0.39 → 0.58 / 0.67): the row's own speaker in books 2–15 seems to add voice. *Test:* the same donor with 1, 2, 3
   and 4 books on a child's voice and an adult's; voiced share against speaker similarity.
4. **[R] Event length and runaway.** One observation each (2.7 s ran away, 1.7 s did not). *Test:* all five laugh
   assets × three lines × four draws; take length over text length.
5. **[R] A measure for crying — after labels exist.** Candidates: pitch breaks, breath intakes, jitter. Do not
   guess a threshold; collect *landed / did not* from the listening queue first, then fit.
6. **[R] One checkpoint for directed and expressive lines.** The Hybrid serves both. If the owner hears no loss
   on directed lines against CustomVoice, a production needs one model less (3.8). *Test:* twenty directed lines,
   blind A/B in the Listening Lab.
7. **[R] The remainder of the fixed cost.** Per-row stop and a frame budget proportional to the text for rows
   under two seconds; unchanged from L-2026-11-50, now with the reload removed from the picture.
8. **[R] A recorded performance as donor.** Encode a microphone recording into the model's codes (the tokenizer
   that already encodes cloning references) and replay its first two codebooks on a cast voice. *Test:* three
   lines recorded by the owner — plain, whispered, laughing; words kept, voiced share, and the owner's ears. This
   is the gate for 6.1.

## 6. North-Star ideas

### 6.1 "Play it for me" — the user's own performance as direction [N]

Words fail for most of what a director wants; a demonstration does not. The user speaks the line into the
microphone the way it should sound — badly, in the wrong voice, in pyjamas — and the cast voice performs it:
melody, timing, the whisper, the laugh. No vocabulary of emotions, no events list, no prompt. Voicebox already
records (captures), the engine now replays codebooks, the Creator already has the take model. The unknown is
research question 5.8. If it holds, this is the feature no instruction-driven tool has: **direction by doing**.

### 6.2 A product that learns what its voices can do [N]

Every take the user approves is evidence: this voice, this event, this donor, this method — landed. Kept as the
voice's material, it becomes the first choice next time; rejected ones lower a method's rank for that voice. The
range card (4.2) fills itself by use, the screen for events (5.5) is trained by the listening queue (4.1), and
the fiftieth production starts where the forty-ninth ended. The parts exist separately today (take history,
method labels, Listening Lab evidence); the idea is to close the loop.

### 6.3 Two passes: the performance, then the voice [N, P]

Today's expressive method is a special case of a general one: let the model that *acts* best perform the whole
scene — designed voices are the most expressive thing this model family has — and let the cast voices take the
performances over. A production becomes a **table read** (fast, any voices, directed and corrected by the user
at the level of the scene) followed by the **voice pass**. Identity and performance are separated in the product
as they are in the codebooks: casting chooses *who speaks*, an ensemble of donors is *who acts*. The showcase
found that acting by demonstration keeps the words (L-2026-11-47) and that selection beats conditioning
(L-2026-11-48); whether it beats instruction on ordinary directed lines is unmeasured — a listening A/B on twenty
lines would say.

### 6.4 The overnight audiobook [N]

A book in the evening, a listening queue in the morning: "Chapter 1–9 produced, 5:12 h. 41 passages for your
ears, 22 minutes." Needs import (4.8), the queue (4.1), retention, resume after interruption on real audio, and
the reload fix. Nothing in it is new science; it is the first product claim that needs the system to run
unattended for hours, which nothing has tested.

### 6.5 Scenes, not lines [N, P]

Direction as an arc over a scene ("she starts amused and is frightened by the end") compiled into per-line
directions, events and pauses that are consistent with each other — and audible as a curve in the script view.
The director already reads scenes; what is missing is a representation between the scene's mood and a line's
direction, and a way to show it.

## 7. Maturity

| Capability | Maturity |
|---|---|
| Creator core (text or idea → cast → direction → production → notes → exports) | beta · technically tested · two real productions · not listened |
| Pasted real-world text | fixed for one class; intake untested beyond it |
| Whisper | experimental · measurable · worked on one of two voices, by draw |
| Laugh | experimental · words kept after shortening the event (one observation) · quality unmeasured |
| Crying | experimental · complete lines · **no evidence that it cries** |
| Forced frames in the engine | experimental · opt-in · fakes-tested · private model internals |
| Fixed cost | partly attributed · effect of the change unmeasured |

## 8. Next steps, ranked

| # | What | Why | Needs |
|---|---|---|---|
| 1 | The owner listens: both productions and the expressive part (about 8 minutes) | everything is unheard; it re-ranks this whole table | the owner, 15 min |
| 2 | Listening queue (4.1) | turns flags into a workflow; makes step 1 a product feature; feeds 4.2, 5.5, 6.2 | — |
| 3 | Intake suite from ten real texts (3.1) and the meaning check (4.6) | the front door and the words are the product's floor | texts from the owner |
| 4 | Measure the engine order; then residency (L-2026-11-52, 4.9) | the wait | quiet GPU, 30 min |
| 5 | Donor visible and choosable (4.3); events *before* as separate takes (4.4) | trust in the method; fewer runaway laughs | — |
| 6 | Research 5.8 (recorded donor), then 5.1 (whisper by example) and 5.2 (donor yield) | 6.1 is the largest idea here and one afternoon decides whether it lives | owner's microphone, GPU |
| 7 | Range card (4.2) | events become a property of the cast, not a lottery per passage | 5.1 for full value |
| 8 | MCP tools (4.10), voices owned by works (4.7), clean-up of codes and takes | debts | — |
| 9 | Book import and the overnight run (4.8, 6.4) | the audiobook claim | after 2–4 |
