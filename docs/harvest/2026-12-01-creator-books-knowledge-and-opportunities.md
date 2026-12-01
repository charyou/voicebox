# Harvest 2026-12-01 (second) — books: what a real book taught about the product, what I would decide differently, what it opens

Session 33, written at its end. The technical harvest of the day (`2026-12-01-creator-books.md`), ADR-0018,
L-2026-12-71…73 and HANDSOFF say what was built, what broke and what was fixed. **This document does not repeat
them.** It holds what a first-hand production of a real book taught about Voicebox Studio as a product, the
decisions of mine I would challenge, and what the work opens - with an emphasis on product development.

**Nothing was listened to.** Every statement about how something *sounds* is a hypothesis. Tags: **[K]** verified
in this session (measured, run, read in the code), **[O]** observed once, **[P]** plausible and unverified,
**[D]** a decision of mine that stands until challenged, **[I]** idea, **[S]** speculative (needs validation before
anyone builds on it).

## 0. The short version

1. **An audiobook is a narrator with guests.** In the produced chapter the narrator speaks **1,745 of 2,475 s of
   speech (70 %)** [K]; Scrooge, the next, 297 s. Yet the narrator is cast like any minor part - two candidates, no
   audition against the staging, cast *before* a staging existed. The single highest-leverage quality decision of a
   book is treated as one decision among sixty (§2.1, §4.1).
2. **The staging silently decides the engine.** A lively telling put **77–80 % of the passages on the directed
   path** [K] (278 of 363; 255 of 319) - the path that renders from a speaker vector, is several times slower per
   take than the faithful one in this run [O], and carries no accent (L-2026-12-72). "Tell it with life" is also
   "render most of it on the less faithful, slower engine". Nobody choosing a staging can see that (§2.2).
3. **Half the takes are fragments.** **169 of 363 passages are shorter than 40 characters** [K] - attributions
   ("sagte Scrooge", 72 cues, 1.25 s on average), short replies. Each is its own generation, its own seam, its own
   screening that "never hard-fails on very short lines". The unit of production is too small for prose (§2.3).
4. **The model was rarely the problem; the glue was.** Of the defects this session met, almost none was a wrong
   creative judgement. Validators threw away correct intent twice, a merge confused aliases, a filter knew one
   language, a polling loop exhausted the ports, a second reading overwrote decided state. The quality of the
   product is decided in deterministic code between model calls - and that code is the least tested against real
   scale (§1, §3).
5. **The book wants a production line, not a sequence of wizard steps.** Chapter 1 waited for approval while chapter
   2 was already prepared and could have rendered. With ~45 minutes of audio per chapter and ~45 marked takes, the
   human is the bottleneck; the machine should always be one chapter ahead, and listening should be *planned*, not
   exhaustive (§4.2).
6. **I would not create sixty characters at reading time again.** A reading should produce a *dramatis personae*
   that the cast is matched against when a chapter is prepared, not characters. Three workarounds of this session
   exist only because I did (§3.1).

## 1. Tacit product insights

**Where Voicebox Studio excels [K].**
- *Derived state and immutable takes are the product's safety net.* The 93-take accent incident cost nothing: takes
  are never deleted, "stale" is computed, clearing the accent made all 263 takes current again. The chapter stages
  of the Book tab needed no state machine for the same reason. Nothing of today's work could have been as safe with
  stored flags.
- *The director understands literature.* Three stagings of *Weihnachtslied* that a dramaturg would sign, the right
  people with arcs from a German translation, a correction note turned into exactly the right plan. Creative
  judgement was the strongest layer of the stack again (third session in a row).
- *The routes are a real agent surface.* I ran a whole book production from import to a produced chapter through
  the same routes the UI uses; the UI and the scripted path never diverged.

**Where it struggles [K].**
- *Identity across calls.* Each reading produced a different list (45, 61, 65 people; "Der Weihnachtssänger am
  Schlüsselloch" became "Der Weihnachtssänger"); ids derived from names changed with them. An LLM is a good
  proposer and a poor registry. Identity has to be minted once and then referenced.
- *Silent dropping.* A validator that drops what it does not understand is invisible: the plan card said "I will
  create the second collector" while the plan held no new person. The user would have applied a plan that
  contradicted its own summary.
- *Scale assumptions.* Per-take polling, whole-work history capture (194 parts per edit), whole-part revise prompts
  (363 lines), a cast tab that lists every character - all fine for a 3-minute text, each a defect or a cost at
  book scale.

**What users actually need (inferred).**
- *Intent before analysis.* The owner's Dickens complaint (understood well, staged wrong) is the general case: a
  user cannot say what they want until they hear what they did not want. The product should make the first
  hearing cheap and comparative (§4.1), not ask for intention up front - though it must take it when given.
- *Trust by sampling, not by total listening.* Nobody will hear 3.5 hours to approve a book. The question a user
  needs answered is "where must I listen?" (§4.2).

## 2. Product, UX and creative-production discoveries

### 2.1 The narrator is the production [K numbers · P consequence]
70 % of the speech, the voice that carries the staging, the identity the listener lives with for hours. Today:
designed in the same batch as a one-line coachman, before the staging existed (the vision was added after chapter 1
was cast), with two candidates. A wrong narrator cannot be fixed by direction - "how much a voice moves is part of
the voice" (CAST_INSTRUCTIONS). The staging proposed "a sociable, dry narrator around fifty"; the cast narrator was
designed from the reading's narration note. Whether they match is unheard.

### 2.2 Staging has technical consequences nobody sees [K]
Telling → path → engine: `lively` makes the narrator `storyteller` (directed from intensity 2), most characters
`directed`; the result is 3/4 of a chapter on CustomVoice. In this run the directed rounds rendered roughly 3–8
takes a minute against ~18 a minute on the faithful path in the same chapter [O]. A staging is therefore also a cost, a speed and an identity
decision. Showing it ("this staging records about 80 % with direction: slower, accents need reminding") would make
the trade-off a choice; today it is an accident of genre.

### 2.3 The passage is the wrong unit for prose [K facts · P cure]
Atoms are cut at quotes, so prose becomes quote / "sagte er," / quote. 72 attributions in one chapter, each a 1.25 s
take of the narrator, each a seam between two takes of the same character's sentence. A human narrator reads
"»Bah«, sagte Scrooge, »Dummes Zeug!«" as one gesture. Candidates: render an attribution together with the narration
it touches; or (bolder) let the *narrator* perform short dialogue inside narration in single-narrator stagings
(§4.5). Fewer, longer takes would also be faster per second of audio (fewer generations, better batching).

### 2.4 One next step was right; one *chapter* in the next step was not [K]
The *Next step* card turned a sprawling tab into an obvious path - the most successful UX element of the session.
But it is linear: with chapter 1 produced and chapter 2 previewed, it shows only chapter 1. Real work is two
chapters in flight. The card should become a short queue: "listen to ch. 1 (45 marked), approve; ch. 2 preview
ready; ch. 3 can be prepared now".

### 2.5 Controls before evidence [D, self-critique]
I added per-passage *Accent in this line*, *Voiced by* for thoughts, *Heard* for attributions, a sound *mode*
switch - none proven audible or needed, and the inspector is now long. The note path ("this is a thought",
"read this attribution anyway") already reaches all of them. The earlier harvest warned: fewer controls until
proven audible. The *Not heard* filter and the *speak* chip earned their place (they answer the owner's
transparency question in place); the rest could live behind *More*.

### 2.6 A preview answers one question; the user has three [P]
The 90-second stretch is chosen for "narrator + characters + an exchange". But the decisions before production are:
does the narrator persona fit (needs plain narration), do the voices separate in dialogue (needs an exchange), does
the staging carry the darkest moment (needs the climax). One stretch cannot answer all three. Three 30-second clips,
each labelled by its question, cost the same and would make a verdict specific.

### 2.7 Library pollution and accidental reuse [K]
Two chapters added 13 profiles to the owner's global voice library ("Fred · Weihnachtslied…"); the caster reused
"Der Mann · Die Frau, die für alle einen Platz fand" for Bob Cratchit and "Curious German Male Voice" for Belle's
husband. A full book will add dozens; ten books, hundreds. The same voice can now play leads in two audiobooks
without anyone deciding it. The library has no notion of *role*, *work* or *repertory*.

### 2.8 Collections are a different product [P]
Grimm is not a long book; it is 194 short productions with a shared host. Economically it is the best-case format:
once a narrator and an ensemble of six to ten voices exist, a tale is interpretation + render with no new decisions.
Product-wise it is episodic (a feed, a series, the future video templates), not a book with chapters.

## 3. Critical self-review: decisions I would reconsider

### 3.1 Characters at reading time [D → reconsider]
Creating every person of the reading as a character gave the cast its arcs early, but caused: `laterInTheBook` (hide
54 people from the cast tab), "reading again replaces what a reading alone made" (id churn), the accent-overwrite
incident (a reading touching cast characters), the "2 open voices" of people the reading thought speak in chapter 1
and who have no line. Better: `book.reading.people` as a *dramatis personae*, matched against when a chapter is
interpreted; a character exists from the first line it speaks. The arcs would be read from the personae by name.
Same knowledge, no workarounds, stable ids.

### 3.2 The synthesis as authority [D → reconsider]
One answer for sixty people was reconciled afterwards with four heuristics. A sturdier design inverts it: the
chapter digests are the data; code merges people by name and alias deterministically; the model is asked only what
code cannot do (arcs, relations, stagings) about a fixed list. Fewer surprises between runs.

### 3.3 Implementing the accent reminder before measuring it [D → would do differently]
The owner explicitly warned against over-steering. A probe (one designed British voice, six lines, faithful /
directed / directed + reminder) would have taken ten minutes of GPU and answered the hypothesis. I built first.
"Build to learn" means the cheapest build that answers the question.

### 3.4 Load-testing the contract late [D]
Port exhaustion appeared after 40 minutes of real rendering. A fake 500-take batch against the real `Voicebox`
client would have shown it in seconds. Book scale should have been simulated before the first real chapter.

### 3.5 Kept and still right [D]
Collections as one work with scoped casts (not a work per tale); derived stages; a preview that is a mix of its own
from the chapter's own takes; corrections as plans in the document's vocabulary; staging as a separate decision.

## 4. Opportunities

### 4.1 Staging auditions: hear the book three ways before choosing [I · grounded · high value · small]
The reading already proposes three stagings. Render the *same* 60-second passage three times - each with its
staging's narrator persona (a designed voice per persona) and telling - and let the author choose by ear. Cost: three
narrator designs and ~3 minutes of rendering. It answers the owner's Dickens experience directly (understood right,
staged wrong) at the only moment it is cheap to change, and it makes the narrator decision (§2.1) deliberate.
Narrator-first: the narrator gets more candidates and is cast *from the chosen staging*.

### 4.2 A production line with a listening plan [I · grounded · high value · medium]
The machine stays one chapter ahead (prepare and render chapter N+1 while N is being heard); the user gets a
**listening plan** per chapter instead of the whole chapter: the first lines of every new voice, every take the
screen doubts, every line whose speaker contradicts the reading's chapter list, the passages the reading marked as
the chapter's turning points, and a random 5 % as a control. 45 marked of 363 takes is already a plan; ordering and
justifying it is the product. Target hypothesis [S]: from ≥ 1 hour of human listening per hour of audio to ~10
minutes, with the verdicts flowing back into the screen (the open loop of the North-Star harvest, C1).

### 4.3 Cast economics: doubling, utility voices, a repertory [I · grounded]
61 speaking people do not need 61 voices; radio plays double minor parts. A small pool of utility voices per work
(distinct from each other, never two in one scene) would cover every part with one chapter or a few lines - no
design per coachman, no library pollution. Across works, a curated **repertory** (voices with the roles they have
played, the works they belong to, "lead in work X: do not reuse as a lead") would make reuse a decision instead of an
accident (§2.7).

### 4.4 A text-QA pass before speech [I · grounded]
The drop-cap defect would have cost every Grimm tale its first word, and nothing downstream would have noticed until
someone listened. A cheap pre-speech check per chapter - first and last sentence against the book's own vocabulary,
footnote markers, page furniture, unknown glyphs, numbers, abbreviations that need a reading form - generalises the
intake and the import repairs into one "would a reader stumble here?" list. Valuable for PDFs, which are the format
most real users will bring [P].

### 4.5 Single-narrator staging [S · needs a probe]
Most commercial audiobooks are one narrator voicing everybody. As a fourth staging option it would be cheaper (one
voice, longer takes, attribution and quote in one breath, no 60-voice cast), more classical, and maybe more
expressive (one identity, consistently directed). The open question is technical: can one speaker vector, directed,
voice an old miser, a girl and a ghost distinguishably without losing itself? A 20-line probe decides it.

### 4.6 Staging made visible as a cost [I · small]
Show per staging and per chapter: share of directed takes, expected render time, accent risk. Lets the author trade
"lively everywhere" against speed and fidelity knowingly; also feeds agent budgets (§4.8).

### 4.7 A book screen [I]
What the take screen does for a line, done for a book: the same character's voice similarity across chapters,
narrator tempo and loudness per chapter, a character speaking in a chapter where the reading says they are absent,
a chapter whose directed share jumps. Continuity is the book-level quality risk; nothing measures it yet.

### 4.8 Agent-run productions with budgets [I]
The agent surface exists; what is missing is a single status of a production, push progress instead of polling (the
same root as the port exhaustion), and an estimate per operation (GPU minutes, assistant calls) with a budget an
owner can set. "Produce the rest of the book" is hours of GPU and should be an approved budget, not a click.

### 4.9 Series out of collections [I]
A collection with a fixed narrator and ensemble is a series generator: one tale per episode, metadata from the book,
a recap ("in the last tale…") is pointless here but a series intro/outro and a consistent sonic brand are not. It is
the natural first customer of the future video-template work.

### 4.10 Versions and translations — hooks only (owner's separate session)
Seen in practice: the reading (people, arcs, motifs), the staging and the production decisions are separable; the
staging auditions of §4.1 *are* the first form of versions (same understanding, different staging). The cast
survives a translation better than the passages do (Qwen voices are multilingual [P]); passages are span-anchored and
do not. Everything else is in HANDSOFF.

## 5. Production economics and quality — numbers from the run [K unless tagged]

| | |
|---|---|
| Import (structure, no assistant) | Dickens 2 s, Grimm 194 tales 4 s |
| Reading a novel (5 digests + synthesis) | ~3 min; a re-reading only the synthesis |
| Prepare chapter 1 → first audio | ~10 min (interpretation 1.5, 6 voice designs 4, preview 3) |
| Produce chapter 1 (43:35) | ~60 min of rendering in two runs (one broken by port exhaustion, resumed without re-rendering); 14 takes failed the screen and were retaken, 45 marked for the ears |
| Directed share | 77 % (ch. 1), 80 % (ch. 2) |
| Passages < 40 characters | 47 % (ch. 1), 44 % (ch. 2) |
| Narrator share of speech | 70 % (ch. 1) |
| Voices after two chapters | 15 cast of 65 people known; chapter 2 designed only its newcomers |

The machine is not the bottleneck at book scale; the listening human and the decisions are. The largest levers are
therefore §4.2 (plan the listening), §4.1 (decide the staging and the narrator early and by ear), §2.3 (fewer,
longer takes) and §4.3 (no design for minor parts). Perceptual quality of any of it: **unknown**.

## 6. Recommended next steps

1. **Listen** (owner): chapter 1's 45 marked takes, the narrator against the chosen staging, Marley's accent lines.
   Everything below depends on whether the voices and the staging work at all.
2. **Staging auditions** (§4.1) — smallest step with the largest effect on the owner's actual complaint.
3. **Two probes before anything else is built:** accent reminder (§3.3) and single-narrator voicing (§4.5); each
   under an hour, each decides a branch.
4. **Production line with a listening plan** (§4.2), starting with the plan alone (ordering the marked takes with
   reasons) - useful even without the pipeline.
5. **Dramatis personae instead of characters at reading time** (§3.1) before many books exist in stores.

## How to maintain this document

Immutable. Items graduate to `HANDSOFF.md`, an ADR or the code; a refuted item is answered in a later harvest, not
edited here.
