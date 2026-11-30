# Harvest 2026-11-30 (second) — natural timing: what I know first-hand, what I would challenge, what it opens

Session 32, written at its end while the context was warm. The first harvest of the day
(`2026-11-30-natural-timing.md`) says what the regression was and what was built; ADR-0017 holds the decision,
L-2026-11-70 the numbers. **This document does not repeat them.** It holds what is in none of them: things noticed
on the way, decisions I would challenge, defects found in passing, and what the work opens.

Nothing here was listened to. Nothing here was implemented after the last commit of the slice (`280c9cc`).
Tags: **[K]** verified in this session (measured, run or read in the code), **[O]** observed once, not
reproduced, **[P]** plausible and unverified, **[D]** a decision of mine that stands until challenged, **[I]** idea.

## 0. The short version

1. **The unification rests on one unproven assumption: that "style" is a function of tempo.** On 2026-11-29 the
   owner heard classic and played as two *styles* (staged performance against real conversation) and would mix
   them by scene. Natural timing gives a quarrel only the "real" style. If the whole-scene trial goes to classic
   again while *Castle Victoria* goes to natural, that is not a failure of the table: it is the style axis asking
   to exist (section 3.1).
2. **I changed too much at once to attribute a verdict.** Anchors, the table, five context factors, the latch,
   narration values and one bug fix arrive together. The lab can build ablation arms from the same takes in
   minutes; they should be built *when a trial is lost*, before any number is touched (section 3.2).
3. **The most valuable tool of the session was a table, not the engine**: every transition of a piece, three mixes
   side by side, with the reasons (`dialogue_natural_lab detail`). It found the collisions, the narrator talking
   over himself, and the quiet-line error. Its product form is a **montage screen**: an independent check of every
   cut for what a listener would call a mistake (section 4.1). It would have caught played on its first day.
4. **Three ready defects** that are not timing: a part with music whose newest mix folder is missing cannot be
   opened; an ordinary turn can be longer than a held moment (901 ms against 820 ms); tuning the table without
   raising the mix generation leaves stale mixes marked current (section 2.2).
5. **Process:** agent sessions should not work in the checkout the owner's Studio is served from (section 4.4).

## 1. What is genuinely new, what reinforces, what challenges

| Insight | Relation to what was known |
|---|---|
| A word's aligned edge lies about 90 ms inside the audible voice; "heard = asked" was verified against the mix's own inputs | **Challenges** L-2026-11-67 and ADR-0015 (their "heard" pauses); recorded there with a dated note |
| Classic was steady (a turn 325–390 ms of silence); its spread was the aligner's | **Challenges** the diagnosis of 2026-11-29 ("pauses random with respect to the direction") |
| The director's weak point is its vocabulary and its unit of tempo, not its reading | **Refines** "the director was not the weak layer" (twice asserted, twice half true) |
| The timing numbers are folklore until heard in isolation | **Reinforces** the North-Star harvest's self-critique; still true of my numbers |
| Style (staged / real) may be an axis of its own | **Reinforces** the addendum of the North-Star harvest; my unification ignores it |
| A cut needs an independent check, as a take has its screen | **New** |
| The voices' own pauses inside a take could calibrate the table per voice | **New** (first numbers in 2.1) |
| Timing diff between two mixes; blind A/B of two mixes inside a production | **Reinforces** the North-Star priorities S2.3 and C2.3; adds: choose the passages by where the mixes differ |
| The verdict loop (C1 of the North-Star harvest) is still open | **Unchanged**: this session followed a new brief and did nothing for it |

## 2. Knowledge that is in no other document

### 2.1 Facts and observations

- **[K] The two anchors now disagree on purpose in one place.** Ordinary lines are anchored acoustically; a run-on
  take keeps the *aligned* end of its written words (`speech_end_s`). So after an uninterrupted run-on take the
  next line is timed about 60 ms tighter than after any other take, and an interruption reaches 220 ms back from
  the aligned end on a run-on take but from the acoustic end on a broken-off take (60 ms shallower).
- **[P] "A breath past its text" is probably the end of the word.** The run-on stops 0.08 s past the aligned end
  of the last written word (`RUNON_PAST_TEXT_S`, chosen by ear on 2026-11-29); the voice's own decay after an
  aligned word end is 61 ms in the median. The owner's preferred "short" run-on may simply be "let the last word
  finish". Same arithmetic for auditions and classic mixes of run-on takes: they end 30 ms after the aligned end
  and so clip the decay of the last word.
- **[K] Rate-following is not local.** `rel_rate` is a line's letters per second against the *median of its voice
  in this mix*. A retake of one line can move that median and with it, by a few per cent, every pause around that
  voice's other lines. Bounded (×0.88–1.15) and deterministic, but it breaks the intuition "I changed one line".
  Voices with fewer than three lines of 15 letters get no rate-following at all, so short and long parts are timed
  by slightly different rules.
- **[P] One median per voice mixes narration and dialogue.** In a first-person book the narrator also speaks
  lines; in the line-by-line tables his quotes are often "spoken quickly" and his narration "spoken slowly". A
  median per voice *and role* would be the honest reference. Not measured separately.
- **[K] The voices' own pauses, inside takes** (*Castle Victoria (copy)*, cached word times, word to word): at a
  comma in narration 431 ms (median; quartiles 241–508, n = 30), at a comma in speech 261 ms (n = 6), at a sentence
  end inside a narration take 682 ms (n = 4). The takes are mostly one sentence long, hence the small numbers. The
  sentence-end value sits where the paragraph pause of the table is (680 ms heard, about 770 from word to word):
  weak, but it points the same way as the table, and it is a measure the system can take of *each voice* (4.3).
- **[K] Scratch copies made by this and earlier sessions have no mix folders**, and the owner's copy of *Castle
  Victoria* does not share its takes with the original (classic mixes 1112 s against 1033 s): he produced the copy
  again. "The same takes" in every table of this session means the copy's takes.
- **[K] `pace` scales ordinary pauses and a latch (through its share), not a beat, an overlap or an interruption.**
  The owner set 0.75 on a podcast (*PlanetB*): the only timing preference stored anywhere in his works, and it
  says a podcast wants tighter turns than a book.
- **[K] Lines are directed in parallel windows** (`director.direct`, a thread pool). A tempo mark (`"p"`) holds
  "until the next mark", but a window does not see the marks of the window before it. Whether the assistant then
  repeats, contradicts or omits a tempo at a window boundary is unknown; it is the first thing to look at when
  the director check runs.
- **[K] The new director rules apply to classic works too.** *Interpret again* on a classic work will set fewer
  latches (so its quick answers become ordinary 360 ms turns instead of 158 ms) and may set tempo marks the
  classic mix ignores. Not a defect, but not said in ADR-0017's consequences either.
- **[O] The assistant can be gone for hours.** Four interpret calls, in two attempts some time apart, failed with
  "usage limit for connected apps is reached"; the job fails cleanly with that sentence. No API provider is
  configured as a second path. A production from scratch needs the assistant; a re-mix does not.
- **[K] Suite cost.** The six Studio suites take 5 min 54 s; `test_studio_creator_sound` alone 2 min 18 s for 11
  tests (12 s each), `test_studio_creator` about 3.5 min for 71. A full check per commit is a coffee break.

### 2.2 Defects and traps found in passing (none fixed here)

| # | What | Evidence | Size of a fix |
|---|---|---|---|
| D1 | A part that has music or a soundscape cannot be opened when the folder of its newest mix is missing: `Creator.part` catches `OSError` and `ValueError` around `ex.load_cut`, which raises `CreatorError` ("This cut no longer exists") | [K] traceback on the scratch copy of *Castle Victoria*; a part without music opened | one `except` |
| D2 | An ordinary turn can be longer than a held moment: relaxed × long line before × quiet line × spoken slowly = 901 ms; a `beat` is 820 ms. Without a tempo the same line gets 721 ms | [K] `mix.natural_pause`; did not occur in the nine parts (longest turn without a stage direction: 632 ms) | a ceiling on the product of the factors, or a beat defined relative to the ordinary pause |
| D3 | The generation number of the natural montage lives in `document.cut_signature`, the numbers it stands for in `mix.py`. Tuning a constant without raising it leaves existing natural mixes "current" although a new mix would differ | [K] I changed the table several times before the first commit and fixed "together after a tag" after the copy's natural mixes existed, without raising it (no natural mix existed in the owner's store) | a constant beside the table and a test that fingerprints the table against it |
| D4 | The classic montage keeps the defect natural timing fixed: a line marked `together` after a narrator's tag is laid over the tag. It is in the owner's finished *Castle Victoria* at about 10:16 ("Yes," over "James says at last.") | [K] cue sheets of all three mixes | none while classic must stay bit-identical; this is the price of that rule |
| D5 | The inspector shows "automatic" as the default of a latch for classic works too, where it is 40 ms; and *Cast & world* now shows *Pauses: Natural* beside *Timing: Natural* (and a telling and a tempo are called natural as well) | [K] seen in the dev Studio | wording |
| D6 | The Listening experiment has no identical pair and no repeated pair, against the agreed method (a control and a blind repeat) | [K] `dialogue-natural`, 7 A/B trials | one or two trials |
| D7 | The excerpt for the trial against played was chosen where played collides most (7 of its 52 collisions in 75 s) | [K] my own passage finder ranked by turns and collisions | say so when reading the answer: it shows the failure, it overstates the average |

### 2.3 Working in this environment

- **[K] `netstat | grep LISTENING` is blind here** (German Windows prints `ABHÖREN`). I concluded "nothing is
  running" and worked for an hour beside the owner's Studio. Use `Get-NetTCPConnection` and the process list.
- **[K] The owner's Studio serves `app/src` from this working tree.** Every `.tsx` edit reached his open window as
  it was saved; his companion kept the Python it had loaded, or loaded half-patched modules if he opened the
  Creator for the first time during an edit (the package is imported on first use). No harm was found; nothing
  prevents it.
- **[K] Bash heredocs fail on apostrophes** even with a quoted delimiter (twice again today). Write scripts with
  the file tool.
- **[K] A run folder's excerpts must not share a folder with the whole mixes they are cut from**: two excerpt names
  equalled two mix names and overwrote them (now `mix/` and `wav/`).
- **[K] `--basetemp` is wiped at the start of a pytest run**: a second run with the same folder kills a first one
  that is still going. A background run piped through `tail` shows nothing until it ends.
- **[K] `HANDSOFF.md` is 3,236 lines.** The file tool returned 571; I read the top two sessions and worked from
  them, the ADRs and the code. Whatever is still valid below line 571 was not consulted. `LEARNINGS.md`: 2,382.
- **[K] Every session rebuilds the same three scripts in a scratchpad that is gone afterwards**: copy works into a
  scratch store (documents copied, takes hard-linked), start a dev Studio on it, drive the Creator without a
  server. Sessions 27 to 32 each did (4.2).

### 2.4 Leads nobody has followed

- **Three takes whose alignment is off by 0.7–0.9 s** (the lines before `s0130`, `s0314`, `s0366` in *Castle
  Victoria (copy)*: for example "I'm in your cape."). Either the aligner failed on a clean take or the take
  contains something the text does not (a repeated word, a noise) and passed the screen. One listen each settles
  it; if it is the take, "audible sound long after the last sure word" is a screen signal that costs nothing where
  word times exist (15 of 442 takes exceed 250 ms).
- **Classic's long outliers** (narration heard after 1.42 s where 560 ms was asked) come from soft tails the trim
  keeps (−38 dB) and the ear does not count. They remain in every classic mix.
- **Whether a quarrel should touch.** In the played mix the owner called "much better", two of five latches
  overlapped by 33 and 53 ms. Natural timing makes all five 47–53 ms of silence. If the quarrel loses, the latch
  floor in a heated exchange (`NATURAL_LATCH_MS`) is the first suspect, before the tempo factor.

## 3. Decisions of mine I would challenge

### 3.1 One path assumes that style follows tempo [D, unproven]

Natural timing reproduces the classic medians where an exchange is ordinary and the played mix where it is
heated. That turns the owner's two styles into two ends of one tempo scale. But "staged" is not "slow": a staged
quarrel is quick *and clean* — no overlap, the interrupted line broken off and cut, a short clear gap — and that is
what he chose for publishing on the first day ("more pleasant, cleaner, as an audio play"). In natural timing a
heated scene can only be the overlapping kind. If that is missed, the smallest honest form is a **staging of a
scene** set by the director, with two values: voices may overlap (run-on, latches that almost touch) or they never
do (broken-off lines, a floor under every entry). It is one property and a floor in the montage, not a second
montage. Do not build it before the trial `szene` is answered.

### 3.2 Everything at once [D, against the house rule "one major factor at a time"]

A lost trial cannot be attributed. The arms that would attribute it, all mix-only from the same takes:
(a) natural anchors with the classic numbers plus 130 ms (anchor alone); (b) natural without context factors
(the table alone); (c) natural turns with classic narration; (d) natural with latches that may touch. The owner
was content with classic narration, and I changed it anyway (680 instead of about 695 ms, a tag 260 instead of
280, 600 after a tag, rate-following): if the long *Castle Victoria* passage goes to classic, arm (c) comes first.

### 3.3 The default before the verdict [D]

New works are natural although nobody has heard it. I chose it because the brief asked for a better normal path
and the change is one constant and one mix away from undone. The cost if I am wrong is a production the owner
makes this week with timing he did not choose. The handoff says so; it remains the decision I am least sure of.

### 3.4 Fitted to one scene, one listener

`heated` (0.36), the quiet-line floor (0.7) and the latch share (0.35) were set to reproduce *one* quarrel of 21
lines that I wrote on 2026-11-29, as one listener chose it. They are a reproduction, not knowledge.

### 3.5 Keeping classic alive

"Bit-identical" was the safety net of an experiment. As a standing rule it now forbids fixing classic's known
defects (D4, the long outliers) and doubles every montage change. It should end with the verdict, not drift on.

## 4. Opportunities

### 4.1 A montage screen: check every cut the way a take is screened [I · high value · small]

The independent silence measure exists (`dialogue_natural_lab.heard_span`, `gaps`). Run it on every cut, write the
result into the cue sheet and say it in the job log: lines that start while another voice is heard without being
asked to, a pause far from what was asked, a first sound that is cut, a line that ends inside its last word.
What it buys: the played regression (52 collisions) and the narrator over himself (D4) would have been one log
line each on the day they were made; every future change of the montage, of sound or of music gets a regression
net on real productions; and an agent gets a machine-readable "is this mix sound". Rule to keep: it reports and
marks for the ear, it never gates by itself (the history of the take screen, L-2026-11-68).

### 4.2 Quick wins

| Idea | Why | Effort |
|---|---|---|
| Show `pause_why` in the inspector ("374 ms: a turn, brisk, short reply") and let a click turn it into a note or a set pause | the reasons are in every natural cue sheet and shown nowhere; a listening note then names a factor | small |
| Write `rel_rate` and the speech span into the cue | the evidence for "spoken slowly" is computed and thrown away; first fields of the prosody transcript (North-Star A2) | tiny |
| Captions without word times from `speech_start` / `speech_end` instead of the file's edges; extend the last word of a line to the acoustic end | every natural cut has them; subtitles and word highlights end about 60 ms early today | small |
| Sound events anchored to heard speech, not to the edge of a file | "right after the line" is `speech_end`; today it is the end of a file with 100 ms of tail (ADR-0016 × ADR-0017) | small |
| `tools/studio/dev/`: copy works to a scratch store, start a dev Studio on it, a Creator without a server | rebuilt in six sessions (2.3) | small |
| Fixes D1, D2, D3, D5, D6 | section 2.2 | small each |
| `tempo` in the MCP tools and the agent route table | an agent can set a latch but not the tempo of an exchange (the route accepts it; `CREATOR.md` now says so) | tiny |
| Archive all but the newest three blocks of `HANDSOFF.md` | the entry document no longer fits one read | small |
| A timing ladder (the same takes at three tempi), promised in the North-Star harvest | one lab command now; the cheapest way to hear the numbers in isolation | tiny |

### 4.3 Larger

- **A pause table measured from the voices, not written by hand [I · speculative · testable offline].** Each
  voice shows how it pauses inside its own takes: at commas, at sentence ends, before a quote. A production has
  hundreds of such places with word times. Scale the table per voice from them (this narrator's full stop is
  590 ms, so his paragraph is 1.2 times that) instead of one 680 for everybody, and rate-following becomes a
  special case of it. First numbers in 2.1 point the right way and are far too few. Test without rendering: do
  the voices of the nine parts differ in their own pauses by more than the table's context factors? If not, drop
  the idea.
- **A reference from real productions [I · medium].** The table is fitted to one listener on one scene. The same
  detector on a few public-domain full-cast recordings gives a distribution per kind of transition to compare
  with — a prior, not a target, and it needs turn labels. Never a substitute for the owner's ear.
- **Timing by kind of work [I].** `work.kind` exists (story, book, podcast, drama) and the montage ignores it; the
  one stored preference (pace 0.75 on a podcast) says kinds differ. A base table per kind is data, not code, once
  the table is a value and not constants.
- **Difference-guided listening [I · reinforces C2.3].** Given any two cuts of a part, find the passages where
  they differ most and offer exactly those as a blind A/B in the production — for timing, sound, music, a recast.
  Three lab builders (`dialogue_played_lab`, `sound_direction_lab`, `dialogue_natural_lab`) each re-implement
  cutting excerpts at cue boundaries and writing a manifest; I chose today's passages with a throwaway ranking
  script. One module would have made each of them a page shorter and D7 impossible.
- **A director evaluation set [I · needs the assistant].** `dialogue_natural_lab director` re-interprets copies
  and counts timing decisions. With the raw reply of each interpretation kept in the store (today only its
  effects are), a change of the rules could be compared on the same parts every time: latch share, beats per
  scene, tempo marks, marks that repeat the scene's tempo. A cheap lint on an interpretation ("a latch on 44 % of
  the turns outside a quarrel") is the same idea without the model.
- **Overlap where people overlap [P].** In ordinary conversation people overlap all the time; natural timing
  forbids it unless directed. For heated exchanges a small negative floor may be right (2.4). Mix-only trial.

### 4.4 Structure and process

- **Agent sessions in a git worktree [I · removes a class of accidents].** The owner's Studio would serve a
  checkout no agent edits; an agent's worktree has its own (empty) default store, so a scratch store is the
  default instead of a discipline; interpreters can be the main checkout's. Costs: paths to the venvs, a habit.
  Until then: check for a running Studio first, and say in every handoff that a restart is needed.
- **`mix.py` holds two montages** that share trimming, levelling and the interruption cut by copy. When classic
  goes, the pause model (`natural_pause`, the table) deserves its own module with the table as data.
- **The single-writer guard for the store** (L-2026-11-56) is still open and was relevant again today.

### 4.5 Second-order

- **Heard speech bounds on every cue are a timeline contract.** Before today only turns of a played cut had them.
  Video, subtitles, sound events, ducking, and an external agent syncing pictures can all use "where is a voice
  actually heard" — the "honest about slack" half of North-Star thesis S2 at no further cost.
- **Pauses that explain themselves plus stored verdicts make timing learnable.** A listening note attached to a
  line maps to the factors of its pause; twenty such notes say which factor is wrong. It is the verdict loop (C1)
  applied to the montage, and the first place in the Creator where a correction could change a rule instead of a
  line.
- **The montage screen plus the take screen** give a production a statement of what was checked and what a person
  has to hear — the same honesty rule, one level up.

### 4.6 Noticed and deliberately left

Pauses inside a take (North-Star A1 "pause editing"); a breath as part of a pause; an end-of-speech estimate from
voicing instead of energy; the contour of a line's ending as a cue for the reply's delay; a hold *after* a line
as a direction of its own (today: the weight of the line, or a beat on the reply); room tone under dialogue
(North-Star A3), which natural timing neither needs nor replaces.

## 5. If I started again

1. Look for a running Studio with a method that does not depend on the system's language, and work in a worktree.
2. Ask the assistant one question before designing a contract that needs it; it was out of allowance all day.
3. Build the line-by-line table first and the engine second. I built the engine on the aggregate and tuned it
   three times once the table showed single lines.
4. One factor per commit and per listening arm: anchors, then numbers, then context, then the director.
5. Leave narration alone until someone asks.
6. Put a control and a repeat into the experiment, and choose its passages by a rule written down beforehand.

## 6. Recommended next steps

1. The owner's verdict on `dialogue-natural` — read with D7 and 3.1 in mind.
2. Whatever the verdict: the montage screen (4.1) and D1–D3. They are independent of it and cheap.
3. If a trial is lost: the ablation arms of 3.2 before any number changes. If only `szene` is lost: 3.1.
4. When the assistant answers: the director check; look at window boundaries (2.1) and the latch share first.
5. Then: `pause_why` in the inspector and the worktree; remove classic once the verdict allows.
6. Unchanged and still first by value outside timing: the verdict loop (North-Star C1).

## How to maintain this document

Immutable. Items graduate to `HANDSOFF.md`, an ADR or the code; a refuted item is answered in a later harvest,
not edited here.
