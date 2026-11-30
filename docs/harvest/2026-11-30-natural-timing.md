# Harvest 2026-11-30 — natural timing: what the regression was, what was built, what is open

Session 32. Decision: [ADR-0017](../adr/0017-creator-natural-timing.md). Numbers: `LEARNINGS.md` L-2026-11-70.
Reference: `tools/studio/CREATOR.md` (section *Natural timing*). **Nothing here was listened to by the owner**;
"better" below means measured, never heard. Tags: **[K]** measured or observed, **[P]** plausible and not
confirmed, **[I]** idea.

## 1. What the regression was

The owner's hypotheses and what the measurement says:

| Hypothesis | Finding |
|---|---|
| "Word-aligned precision exposes weak default timing values" | Yes, and more: the values were the classic ones with about 190 ms removed from every turn, and the anchor itself sits about 90 ms inside the audible voice (60 ms at the end, 30 ms at the start) [K] |
| "Classic had incidental silence from take boundaries that made conversations feel natural" | Yes: 130 ms per transition in the median, and it was far steadier than assumed (a turn 325–390 ms). The wide spread reported on 2026-11-29 was the aligner's [K] |
| "Classic pauses were sometimes excessively long or inconsistent" | Outliers exist (narration up to 1.42 s for a 560 ms pause, a tag at 1.05 s): takes with a soft tail the trim keeps [K] |
| "Or the director chooses them badly" | The director's reading was right; its vocabulary was not: `latch` on 44 % of the turns, one tempo for 442 passages. Harmless in classic (a latch was 158 ms), collisions in played [K] |
| "Showcase scenes needed deliberate construction" | The constructed quarrel was marked heated and hand-corrected at three entries; a real chapter gets one coarse tempo and nobody corrects 136 turns [K] |

What nobody had suspected: dialogue and narration were timed by two systems inside one piece (174 ms between
two characters, 695 ms around every narrated line), and 52 lines started while the line before was still audible —
three of them by most of a second [K]. And one defect older than played: a line marked `together` after a
narrator's tag was laid over the tag in every mix, classic included (1.3 s of the narrator over himself in
*Castle Victoria*); found by reading a measurement table line by line, not by a test [K].

## 2. What was built

One montage for every transition (`natural`), acoustic anchors, one table in heard milliseconds, a turn that
reads its context, a latch relative to its exchange, tempo marks inside a scene, pauses that explain themselves,
and a director contract that leaves ordinary turns to the montage. `played` is gone from the product; `classic`
stays per work as the earlier way. Details and numbers: ADR-0017.

How the table was set, since nothing was heard: every regime with a listening verdict is reproduced by
construction — ordinary conversation and narration at the classic medians (the owner: classic sounded better
there), the quarrel, held moments, recovering and interruptions at the repaired played mix he chose (line by line
within about ±50 ms), the calm scene near the played mix that won the control [K]. The parts with no verdict
behind them: the size of every context factor (line length, short reply, loud line), rate-following pauses, the
natural-tempo turn of 500 ms, tag and paragraph values after rounding [P].

## 3. What the session taught

- **A measure can be exact and beside the point.** "Heard pause = asked pause" was verified to the millisecond on
  2026-11-29 — against the same word times the mix was built from. An independent measure (silence in the takes)
  would have shown the overlap the same day. Rule kept in the agent contract: timing claims are made in heard
  silence, measured independently of what a mix says about itself.
- **Removing an accident needs replacing what it did.** The takes' edges were an unintended, steady 130 ms of
  air, plus a low-pass on every instruction of the director. Deleting them was correct and exposed every number
  and every habit that had been calibrated against them.
- **A literal montage needs a sparing director.** A vocabulary written for a forgiving montage ("latch for eager
  answers") is wrong for an exact one. The contract now says what the montage does without being asked.
- **Scene is too coarse a unit for tempo** in prose: one scene held 442 of 452 passages. Stretches inside a scene
  are the unit (the `"p"` mark); whether the assistant uses it well is open.
- **Developing in the owner's checkout while his Studio runs changes his UI live** (Vite) while his companion
  keeps its Python. It happened this session without harm; it belongs in every handoff.

## 4. Open, in order of value

1. **The verdict** on `dialogue-natural` — it decides the default (rule in ADR-0017).
2. **The director's new rules with the real assistant** (`dialogue_natural_lab director <copy> <work> <part>`):
   does it leave ordinary turns alone, keep latches for quarrels, place tempo marks where an exchange changes
   gear? Not run: the assistant's usage limit was reached. Until then the montage is what protects a production
   from an over-eager interpretation — by design.
3. **A review of the pause table by ear, per reason.** The cue sheet says why each pause is as long as it is; a
   listening note ("too quick after a long speech") maps to one factor [I].
4. **Breath and tails.** A pause is silence above −30 dB; a breath is part of a pause for the ear and a soft
   reverberant tail moves an edge by up to 150 ms. A proper end-of-speech estimate (voicing, not energy) would
   steady the last 5 % [P].
5. **What the montage still cannot do** (unchanged from the harvest of 2026-11-29): lines performed alone,
   reactions the text does not contain, a review pass over a performance sheet. Natural timing gives them a
   stable base: a take's pace is now measured per line (`rel_rate`) and could be handed to the director [I].
6. **Remove `classic`** once the verdict allows it: one path, one table.

## 5. Negative results and limits

- Rate-following pauses are bounded to +15 % and −12 % because letters per second is a crude pace: a line with an
  inner pause counts as slow. Unverified by ear.
- A latch on a narrator's tag is half the ordinary pause; nothing was heard for it.
- `gap_ms` set by hand now means heard silence: the five pauses the owner set earlier would be about 130 ms
  shorter in a natural mix than they were in classic.
- Sound events and music use the cue timeline unchanged; nothing was checked by ear for either with natural timing.
- English and German only; no part longer than 18 minutes; no MCP tool exposes the tempo mark yet.
