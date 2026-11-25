# Creator, first vertical slice — field report and harvest (2026-11-25, session 26)

What was built, how two real productions went through the product, what was measured, what stays open.
Decision record: ADR-0009. Reference: `tools/studio/CREATOR.md`. Tags as in the North-Star harvest:
**[K]** observed and backed · **[P]** plausible, not confirmed · **[I]** product idea.

**Listening caveat for everything below:** the agent cannot hear. "Checked" means transcripts, signal measures
(pitch, pace, level, pauses), speaker similarity and the stored screen verdicts. Whether a delivery *lands*,
whether Picard sounds like his voice, whether the comedy timing works — only the owner's ears decide. Both
productions are in the Creator for that (`Alice's Adventures in Wonderland`, `The Bliss Protocol`).

## 1. What exists now

A Creator workspace in Studio (the landing page; every earlier workspace is unchanged, Podcast is labelled
*legacy*): start from a text or an idea, a work document with cast and world, hierarchical interpretation, casting
from saved voices or newly designed ones, production with screening and automatic retakes, a script view with
speaker colours and visible direction, direction by natural-language note with a reviewable plan, beats inside a
line, take history with compare and restore, immutable cuts, exports (MP3, WAV, manifest, SRT, VTT, transcript, raw
takes, video). 16 backend tests end to end against fakes, 6 UI contract tests.

## 2. Test A — a book that grows (Alice, chapter I opening, then chapter VII opening) [K]

Done through the product UI on a second Studio instance (port 7861).

| Step | Result |
|---|---|
| Paste the opening of chapter I, *Propose first* | 7 passages; narrator, Alice, White Rabbit found; bible filled (premise, tone, narration); three voices designed (the caster judged no saved English voice a fit); ~3 min incl. 6 design candidates |
| Confirm voices, *Produce* | 0:48 from 7 takes, all words right, ~2 min |
| *Add a chapter*: chapter VII opening (2:51), **Produce it** | 55 passages, every character of the source in exactly one passage; March Hare, Hatter, Dormouse found and cast with new voices; **narrator and Alice untouched** (same profiles, confirmed status kept); Alice got one dated development note with a quote; the shouted "No room! No room!" (two speakers in the text) flagged *speaker unsure*; heading read as "Chapter Seven"; Dormouse given a narrow expressive range. Interpretation 45 s, voice design 1:50 (in parallel with direction), rendering ~8 min. Total 10:48 from paste to cut. |
| Note: "This is shouted by the Hatter, not the March Hare." | plan with exactly one change; one passage re-recorded in the Hatter's voice; new cut |
| Note: "not really angry … disappointed and a little hurt … the Hare's answer a bit smug" | plan with the selected line and the Hare's reply; two passages re-recorded (~25 s); measured: narrower pitch range, slower pace on the new take; old takes kept for comparison |
| Change the March Hare's voice, produce | exactly his 7 passages outdated ("voice changed") and re-rendered; changing back reused the earlier takes without rendering (after a fix, see 4) |
| Restart Studio, reopen | everything consistent: text, cast, direction, takes, cuts |
| Export all formats | manifest duration = WAV duration (171.37 s), 55 segments in order without overlap, 55 take files in the ZIP |

Measured voice separation (median pitch of picked takes): Alice 265–411 Hz, narrator 160–230, March Hare
158–259, Hatter 82–115, Dormouse 91–95 with a 30 Hz range (the "talking in his sleep" flatness).

## 3. Test B — "The Bliss Protocol", an audio play from a three-sentence idea [K]

| Step | Result |
|---|---|
| Idea + note ("Cast Picard with the saved Patrick Stewart voice…"), *Propose first* | 2 min: a 436-word script (51 passages, three figures, stage directions kept silent), Picard cast with the saved clone as asked, Bliss and Computer designed; Computer given range 0.3 |
| *Produce* | 2:23 from 47 takes in 8:13; two takes retaken automatically; pauses from "(A pause.)" and "(A longer pause.)" in the mix (1.3 s, 2.0 s) |
| Note: "slow escalation … icy and dangerously quiet, then … really shouts 'Open the door!'. Bliss's 'No.' … completely unimpressed." | plan: Picard's line split into **three beats** (icy restraint → controlled anger → anger) + Bliss's reply; 4 passages re-recorded. Measured: beat 1 at 6.9 characters/s and mixed 5 dB down, beat 3 at 358 Hz (from ~90) and mixed 4 dB up |
| *Retake* on "What?" (the first take carried a laugh the model added) | clean take; with the new screen such takes are now caught before the user hears them |
| Export | MP3, WAV, manifest, SRT, transcript, raw takes; landscape video rendered as a job |

## 4. Defects found by the tests and fixed in the same session [K]

| Found | Fix |
|---|---|
| a direction "…rather than a shout" was levelled and flagged as a shout | negations are removed before register detection (`mix.register_of`) |
| speaker similarity warned on most short lines and triggered pointless retakes | measured: the encoder reads 0.30–0.48 on 1–2 s takes of voices that read 0.61–0.71 on 4 s lines, **equally on the faithful and the directed path** (4 voices × 3 lines × 2 paths); the check now needs ≥ 2.5 s of speech |
| the first understanding call took 69 s because it also wrote line directions | rules split per task; understanding is short, directions run in parallel windows (total ~45–60 s for a 55–70 passage part) |
| directions were word-by-word acting notes ("land on 'three'") | prompt: emotion first, then overall prosody, ≤ 18 words; one stress hint only for capitals in the text |
| the plan card appeared at the end of a long script | it lives in the sticky director bar |
| after a cast change the script view still said "up to date" | the part is re-read whenever the work changes |
| changing back to an earlier voice rendered again | a matching earlier take is reused |
| the creation note (casting wish) never reached the caster | it is stored as the work's note; writer, director and caster read it |
| a laugh before "What?" passed the words check | transcribed sounds that are not in the text are a failure (`added_sound`) |
| stage directions asking for a pause had no effect | "(a pause)", "(a longer pause)", "(he settles…)" add 1.0 / 1.7 / 0.6 s |
| a real-voice clone rendered every lightly coloured line on the vector path | clones of recordings and narrators keep the faithful path below intensity 3 |
| jobs listed from disk looked stuck | the job list overlays the live state |

## 5. Findings worth keeping

1. **[K] Deterministic atoms + annotation by number works.** No coverage error in either production; the reading
   form covered "Chapter VII", capitals for stress and typographic hyphens without touching the text.
2. **[K] Evidence-gated memory holds.** Known characters were never redescribed; the one development note for
   Alice carries a quote from chapter VII. The validator drops any note whose quote is not in the text.
3. **[K] The served batch path is the speed limit, and short lines are the worst case.** Server records of the
   Bliss production: batches whose longest row is 0.7–2.6 s took 10.9–25.1 s of inference (aggregate 310–725 ms per
   generated frame); batches of 10–12 s rows 67–73 s (184–218 ms/frame). A fixed cost of roughly 8–20 s per tensor
   batch dominates dialogue. Wall time ≈ 3.4× audio in careful mode. **[P]** the batch loop runs toward the
   text-length frame cap (10 s of slack) when one row does not stop; not verified. *This is the single largest UX
   cost of the Creator today and it is server-side.* Smallest test: log generated steps per batch against the
   longest row for 20 dialogue batches in the HTTP harness; then try a slack proportional to the text for short
   lines, and B8 for rows under 2 s.
4. **[K] Voice design is the slow part of a first production** (about 1:50–2:45 for three characters, two candidates
   each). Running it while the lines are directed hides most of it.
5. **[K] Designed voices differ in how well any path holds them** (March Hare, Hatter, White Rabbit 0.5–0.7 on
   long lines; Alice, narrator, Dormouse 0.75–0.88). **[P]** choose among design candidates by a short audition on
   the production path, not only by the screen of the design take — the cheapest lever for a steadier ensemble.
6. **[K] The assistant casts conservatively.** With the rule "never use a voice named after a person unless asked"
   it designed all Alice voices and used the named clone exactly where the author asked for it.
7. **[K] Latency of the assistant** (ChatGPT, account default model): understanding 18–34 s, a direction window of
   24 atoms 18–23 s, a revision plan ~8 s, a 436-word script ~22 s. Output length, not model choice, decides
   (four models within ±30 % on the same call).

## 6. Expressive events as ordinary Creator abilities — proposal [I]

The owner's question: how do crying, laughing, whispering and complex emotional transitions become regular,
reliable Creator features rather than research tricks?

**What the Creator already does toward it.** It recognises the register a direction asks for (`mix.register_of`),
gives strong lines two candidates, levels by register, marks them "for your ears", splits a line into beats when a
delivery has to develop (the Picard line: three beats from one sentence of direction), and keeps all takes for
comparison. That covers *transitions* with the served engines.

**What it cannot do yet** is produce the event itself (a laugh, a sob, voiceless whispering). The harvest of the
North-Star production names the method for each (2.1) and the blocker: forced frames and stacked context are not
in the served engine (idea D). The proposal is to add events at three seams that exist now:

1. **Recognition (no new model work).** The director already reads the scene; let it return an optional
   `event` per line or beat from a closed list (`laugh`, `sob`, `whisper`, `shout`, `sigh`) with a position
   (`before`, `after`, `throughout`) — derived from the text ("she laughed", "(whispering)", "he sobbed") or from a
   note. Until an engine can perform it, the UI shows it honestly ("needs an expressive method — not available
   yet") instead of silently rendering a plain line. This also gives every production a list of the events it
   needed: the demand signal for what to build first.
2. **A voice kit per cast voice, built by the product (harvest idea E).** When a character with events is cast,
   a background job builds what its lines need: an own-voice laugh (mined from candidates), a whisper example and
   a shout example (re-voiced), each screened and marked *heard / unheard*. The cast card shows a **range card**:
   "whispers ✓ · laughs ✓ · cries: needs a donor". This is the register pre-flight the harvest asked for (1.6.1),
   and it is casting information: a voice that cannot do what the script needs is a casting problem to see early.
3. **Method routing in `document.route`.** A route today is `{voice, engine, text, direction}`. With the engine
   contract of idea D it becomes `{…, performance: {context: [...], prefix: …, books: …}}`, compiled from the
   event and the kit by the harvest's method map: laugh → own laugh prefix; whisper → stacked re-voiced example;
   scream → head of a shout example; crying → acting by demonstration with a donor from a small troupe (H68),
   several re-voicings picked by within-register identity (H67). The fingerprint already covers anything put into
   the route, so retakes, reuse and exports work unchanged.

**Quality control specific to events** (each exists as a measured rule in the harness): speech must start within
0.9 s after a forced event; voicing ratio for whispers; identity of the first two seconds after a laugh; never the
speaker measure across registers. They become `screen.judge` reasons for takes whose route carries an event; the
*added_sound* check introduced today is the mirror image (an event nobody asked for).

**Better than automating the workarounds [P].** Two ideas the production data suggests: (a) events as *separate
short takes* joined by the montage (a laugh take, then the line) — the montage already places beats 260 ms apart
and levels them, and a separate take can be chosen and retaken on its own; this needs no forced frames for
start-of-line events, only the kit; (b) *a performance library that grows with use*: every take the owner marks as
good for a register is a candidate example for that voice — the Creator's take history and the "for your ears"
flag are exactly the collection mechanism.

**Order.** (1) is a day of Studio work and needs no decision. (2) and (3) need the owner's go-ahead on the engine
contract (harvest P1), unchanged from the North-Star handoff.

## 7. UX observations [K]

- Works: one field to start; the mode cards explain the two entries; a job banner with progress and stop; the
  script reads like a script (speaker colour, feeling chip with intensity, direction in plain words); *To check*
  filter; plan review before recording; the export tab's single primary action.
- Friction: a production takes minutes with only a progress bar (takes appear as they finish and can be played, but
  nothing invites it); the voice picker lists the work's own designed voices first and other languages are hidden
  behind a checkbox; the director's understanding once named a line by its id (prompt corrected); the inspector
  only shows the direction editor for one passage at a time.
- Not tried by a person yet: all listening-dependent judgements, the video's look, the German UI path (the UI
  copy is English like the rest of Studio; German text works, the caster only offers voices of the work's language).

## 8. Next steps, ranked

| # | What | Why | Needs |
|---|---|---|---|
| 1 | The owner listens to both productions and marks what is wrong | everything heard is still unheard | 10 min |
| 2 | Find the per-batch fixed cost on short lines (5.3) | largest UX cost; server-side | HTTP harness, measurement protocol |
| 3 | Events: recognition and honest display (6.1) | demand signal; no engine work | — |
| 4 | Candidate choice by audition on the production path (5.5) | steadier ensembles | — |
| 5 | Engine contract for forced frames, then voice kit and event routing (6.2, 6.3) | laughter, crying, whispering as features | owner's go-ahead (P1) |
| 6 | Creator operations as MCP tools | agent-native rule | — |
| 7 | Chapter-scale check: a full chapter (150+ passages), resume after an interrupted job, disk retention of unused takes | the audiobook claim | GPU time |
| 8 | Retire the legacy Podcast workspace once the owner's scripts have gone through the Creator | consolidation | owner's decision |
