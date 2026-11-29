# Audio slice "played dialogue" — diagnosis, what was built, what to do next (2026-11-29)

Requested by the owner: why do quick dialogue, interruptions and emotional exchanges still sound assembled, and
how far can the existing Creator be improved without replacing it? Decision record: ADR-0015. Numbers:
`LEARNINGS.md` L-2026-11-67. Reference: `tools/studio/CREATOR.md`. Nothing here was heard by the owner yet; the
blind A/B waits in the Listening Lab (`dialogue-played`).

Tags as in the earlier harvests: **[K]** measured or observed, **[P]** plausible and not confirmed, **[I]** product
idea.

## 1. Why dynamic dialogue sounded assembled

Three layers were examined: director, performance (TTS), montage. The director was the strongest: on the test
scene it set five interruptions, six latches, a heated tempo and fitting directions without a note [K]. The loss
happened between the layers.

| # | Cause | Evidence | Layer |
|---|---|---|---|
| 1 | The mix timed file edges, not speech: every pause was 150–270 ms longer than asked and varied with the take, not with the scene | *Castle Victoria*: latch asked 40 ms, heard 273 ms (121–1001); turn asked 230–300 ms, heard 506 ms [K] | montage |
| 2 | An interruption never overlapped: the other voice started when the last word was over | test scene: +7 ms median (−99 … +73) [K] | montage × performance |
| 3 | The interrupted line was a finished performance told to "break off": the voice knows it will stop | by construction; whether it is audible is for the ear [P] | performance |
| 4 | One tempo per scene: the turn of a scene got the pause of the quarrel | "Das hast du mir nie gesagt." after 287 ms [K] | director × montage |
| 5 | Each line is performed alone: nobody hears the partner, so pitch, pace and energy do not answer each other | not measured in this slice [P] | performance |
| 6 | The text has no reactions (mhm, a breath, a laugh over the other's line) | by construction [P] | script × director |

Causes 1, 2 and 4 are removed by construction in `played`; cause 3 is addressed by the run-on take and needs the
ear; causes 5 and 6 are open (section 4).

## 2. What was built and how it was checked

`played` dialogue per work (experimental, classic stays the default): word-to-word timing of turns and entries, the
`beat` entry, calm lines not rushed by a heated scene, interrupted lines performed in full flow and overlapped,
word alignment only on demand, measured timing in the director's prompt for notes. Details: ADR-0015.

Checked on the real stack through the Creator's own routes (dev Studio on an empty store copy
`data/studio-creator-dialogue`, the owner's store only read):

- *Der Umzug* (German, three voices, 21 lines, a quarrel that turns quiet): classic production, then `played`.
- *Auf dem Balkon* (calm narration with a quiet conversation): classic, then the same takes mixed `played`.
- In `played` the heard pause equals the asked pause on every turn (latch 40 ms, beats 700/900 ms, heated turns
  135 ms, calm lines 300 ms); interruptions overlap by 220 ms plus 0.13–0.41 s of running on [K].
- Subtitles and word times against the mixed audio: 167 of 167 words measured in the dynamic scene, 116 of 118 in
  the control (2 estimated and marked); no word start in silence; every heard word on screen at its time; no word
  of a continuation in any caption or manifest [K].
- The classic mix made by today's code is bit-identical to the mix made before any change (same takes, 1,474,920
  samples, with two `beat` entries in the document) [K].

## 3. Quality against effort

| Step | Extra compute | What it changes | Who profits |
|---|---|---|---|
| word-to-word timing, beats, calm lines | none for rendering; one alignment per take around a turn (about 0.3 s, cached) | timing only | every production with dialogue, once chosen |
| interruptions in full flow | one short assistant call per part; the interrupted lines are rendered again with about 8 more words each (5 of 21 lines, 42 s for the test scene) | the interrupted lines | scenes with interruptions |
| alignment on demand | saves about 0.3 s per take and one aligner load (up to a minute, 1.2 GB) per production that exports no words | nothing audible | every plain audio production |

Measured wall times (one run each, reference machine, RX 9070 XT): classic production of the dynamic scene 157 s
for 61 s of audio (first job after a server start, with model loads and the alignment of every take, as the code
did then); the calm control 84 s for 49 s (no alignment); switching the dynamic scene to `played` 42 s; a `played`
re-mix of the control 4 s. One observation each: not a performance claim.

## 4. The next audio capabilities, ranked

| # | Idea | Why | Smallest test |
|---|---|---|---|
| 1 | **Ensemble takes for key scenes** [I, H71]: render two or three takes per line in scenes marked brisk or heated, pick the *sequence* whose neighbours fit (pace, level, pitch relative to each voice's own range) instead of each line's best take | cause 5; the harvest of 2026-11-25 already found line optimum ≠ scene optimum; the cost is bounded to the scenes that need it (2–3× there, nothing elsewhere) | on *Der Umzug*: three takes per line, a transition cost from the measures the screen already has, blind A/B against single takes |
| 2 | **Reactions the text does not contain** [I]: the director proposes short reactions over the other's line (mhm, a sharp breath, "ja, ja") as separate, clearly marked additions the author accepts or rejects | cause 6; overlap as an entry exists, the reactions do not | five proposed reactions in one scene, each rendered as a short take, A/B with and without |
| 3 | **A review pass after rendering** [I, the owner's idea B]: a performance sheet per take (pace against the voice's own median, pauses inside the line, where the last word ends, level) is given to the assistant with the direction; it proposes retakes, a changed direction or a changed entry | the measured timing already reaches the director for notes (ADR-0015, decision 6); a sheet extends it from timing to delivery. Open: whether such measures say anything about acting — pace and pauses do, emotion does not | take 20 heard verdicts ("again", "wrong feeling") of the owner and check whether the sheet separates them from "good" before building anything |
| 4 | **Tempo that changes inside a scene** [I]: the director marks where a scene's tempo turns instead of one value per scene | cause 4 is only softened by the calm-line rule and beats | prompt change and one field; A/B on the turn of *Der Umzug* |
| 5 | **Run-on for overlaps and trailing off** [I]: the same mechanism for a line that fades because the speaker gives up (`…`) | the continuation makes the trail-off real | two lines, A/B |

Recommendation: wait for the verdict on `dialogue-played` first — it decides whether timing or performance is the
larger part of "wooden". If timing wins clearly, make it the default and do 4; if the interruptions win, do 5; in
both cases 1 is the next larger bet because it is the only one that addresses lines being performed alone.

## 5. Negative results and limits

- `beat` after narration is honoured in `played` (a pause after the narrator); nothing checks whether that is wanted.
- A long first word of a continuation ("durchatmen") cannot finish in the window: the voice then stops 0.13 s past
  its text, inside the word. Whether that sounds cut is for the ear.
- One word that is not in the script is usually audible under the voice that cuts in ("… wirklich sehr *schön*").
  It is deliberate, bounded and marked; the A/B asks whether it disturbs (trial `weiterlaufen-laenge`).
- The first attempt at the control put it into the dynamic work, whose author's note called it a radio play: the
  director then read narration as stage directions. An author's note outweighs the text's form.
- No measure in this slice says that anything sounds better.
