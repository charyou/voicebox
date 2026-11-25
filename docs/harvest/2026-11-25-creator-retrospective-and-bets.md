# The Creator after its first day — retrospective, corrections and bets (2026-11-25, session 26, part 3)

Written after the owner listened for the first time and after reading what actually happened in the Creator store
(27 jobs, 6 parts, 180 passages, 267 takes — the owner's own productions included). It does not repeat the two
earlier harvests of this date (`…creator-first-slice.md`, `…creator-expressive-and-product-harvest.md`); it
corrects them where the data disagrees and says what I would decide differently.

Tags: **[K]** checked against data, code or the owner's statement · **[P]** plausible derivation · **[H]** hypothesis
with its cheapest test · **[I]** product idea · **[M]** moonshot. Nothing tagged [P], [H], [I] or [M] is a fact.

## 0. The two facts that change the picture

1. **The owner listened to the expressive part and called it outstanding** ("klingt WAHNSINNIG gut, ich bin komplett
   umgehauen"). [K] This is the first listening evidence for anything the Creator produced. It is one overall
   statement about one part of four expressive lines (presumably the cut with the picks of the third run); it is
   **not** a verdict per take, and **there is still no statement about the three ordinary productions**.
2. **I had judged the same part "not reliable … a draw" from measures.** [K] The pick the owner heard for Alice's
   whisper was the one I had measured as "half-voiced" (voiced share 0.22) with a lost word ("Don't"). Either a
   voiced share of 0.2 is a whisper to a listener, or the lost negation went unnoticed, or both. [P] In either case:
   **my measures were a pessimistic proxy for what is heard, and my hedging was calibrated on them, not on ears.**

Everything below is written with that in mind — including the opposite caution: one enthusiastic reaction to four
lines is not evidence of yield, and the lost "Don't" is still lost.

## 1. What real use showed

### 1.1 Numbers from the store [K]

| Observation | Data |
|---|---|
| Time to first sound in a new work | *Alice* part 1: 203 s interpretation and casting (voice design dominates), then 129 s rendering — **5.5 min before 46 s of audio** |
| A chapter in one step | *Alice* ch. VII: 648 s for 158 s of audio (4.1×); *The Bliss Protocol*: 493 s for 122 s (4.0×) |
| The owner's own episode (*The Bill*, written from a premise) | 434 s for 75 s of audio (5.8×, writing included), then four more *Produce* runs within five minutes (97, 40, 12, 45 s) and one note |
| The owner's first pasted text | **907 s (15 min) for 92 s of audio, and the result was wrong** (80 snippets, no dialogue; my load probes ran at the same time) |
| Takes per picked passage | 267 takes for 180 passages; 20 automatic retakes (7 %); 118 re-renders after a change of cast, path or direction (44 % — inflated by fixes made during development, not separable) |
| Picks marked for the ear or with a warning (ordinary parts) | 8 of 140 — **6 %** |
| Storage | 197 MB of cuts against 72 MB of take audio for about ten minutes of final audio; 15 cuts; one 2:22 video took 393 s to render |
| Voices | 16 of the server's 74 saved voices were created by the Creator in one day |
| A production lost | the owner's re-production failed after 2 of 14 passages with `WinError 5` on the atomic replace of the part file (a reader had it open); fixed in `6beac43` |

### 1.2 What surprised me

- **The best result came from the item I had ranked fifth and labelled "needs a go-ahead".** [K] Forced frames in
  the served engine were half a day of work; the first slice had treated them as a research risk and spent its
  time on seven export formats instead.
- **The owner iterates by editing and re-producing, not by writing notes.** [K, one session] Four *Produce* runs and
  twenty re-rendered passages against one note. The director bar is the feature I was proudest of; the evidence
  so far says the fast loop "change → produce → hear" is the one that gets used.
- **Recurring formats get used.** [K, one case] The owner's first own production was a new episode of an existing
  work from a premise — the work-as-format idea was picked up without explanation.
- **The "fixed cost per batch" was mine.** [K] I first suspected the server's batch path (L-2026-11-50). The larger
  part was the Creator alternating engines per retake round and the server reloading a model each time
  (L-2026-11-52). The orchestration layer created the cost it then measured.
- **All four real defects of the day were found by use, none by the 23 tests.** [K] Pasted text, the runaway laugh,
  the voiced whisper donor, the file replace. The fakes even hid a fifth (pick order depended on one-second
  timestamps). The tests protect the document logic; they say nothing about the product.

### 1.3 Assumptions that were wrong

| I assumed | What the day showed |
|---|---|
| Test texts represent user texts | The first real paste broke at step one [K] |
| Expressive events are unreliable, so they come late | They are the first thing the owner was enthusiastic about [K] |
| Signal measures tell whether an expressive take lands | They told me "half-voiced, a draw"; the listener said "outstanding" [K] |
| "For your ears" will swamp the user (I wrote "a third of the passages" in the previous harvest) | **6 %.** That sentence was unsupported and is withdrawn. The opposite problem is real: 94 % of picks carry no flag and nobody knows how good they are [K/P] |
| One click to a full production is the best first experience | 5.5 minutes of progress bar before the first sound; 15 minutes for the owner's first own text [K] |
| The cost sits in the model | A large part sat in orchestration [K] |
| Screening thresholds can be set from two productions without listening | Every threshold in `screen.py` is still a guess by an agent that cannot hear [K] |
| The assistant's line-by-line direction is what makes a production good | **Unknown.** Nobody has compared a directed line with an undirected one by ear. The chips, intensity dots and direction sentences may be audible craft or may be theatre [H, see 4.3] |

### 1.4 Actual weaknesses, in order of evidence

1. **Robustness of the basics** — a production died of a file being read; the first pasted text failed. [K]
2. **Time to first sound and the blind wait.** [K]
3. **No memory of what the owner hears.** His verdict on the expressive part exists only in a chat message. [K]
4. **Quality of ordinary lines is unverified** and unflagged. [K]
5. **Words:** a lost negation passed the check and, as far as we know, the listener. [K/P]
6. **Model zoo:** four large models and a recogniser on 16 GB; reloads; contention between a running production
   and anything else on the GPU (probes during the owner's run took 137 s and 198 s). [K]
7. **Growth:** cuts, voices, kept codes and History rows accumulate without retention. [K by arithmetic: at
   today's rates a ten-hour book is about 4 GB of takes plus a master of some 90 MB per cut of a half-hour
   chapter — with five cuts per chapter that fills the 13 GB free on the drive]

## 2. Would I build it the same way again?

### 2.1 Keep — these earned their place [K]

- **The work as a document; text as numbered atoms the model annotates; validity derived from the route.** Adding
  events needed one field and one branch; recasts and undos re-render exactly what they must; the owner's own
  iterations ran on it.
- **Fallbacks that say what happened** (method, donor, reason on the take). They made a "draw" shippable.
- **The Creator in the companion, talking HTTP to the server.** The engine work stayed a server change with a
  small additive contract.
- **Plans from notes** — keep, but stop treating it as the centre (1.2).

### 2.2 Simplify — proven excess

- **A cut per production run.** [K] Immutability is right for *exports*; a full master per retake is not. Keep one
  working mix per part (overwritten) and freeze a cut when something is exported or explicitly kept.
- **Features nobody has run for real:** the API-key assistant provider, the *fast* rendering mode, video export
  from the Creator (six and a half minutes per clip). [K: untested] They are surface that looks like capability.
  Label them experimental in the UI or take them out until someone needs them.
- **Seven export formats in slice one.** [K] MP3 and the manifest would have carried the first week.

### 2.3 Decide differently — with today's knowledge

1. **Listening first, then features.** The owner's ears are the only instrument that measures the product, and
   I built two feature rounds without them. A stored verdict per take should have existed before the second
   export format. (Being built next: the listening queue.)
2. **Progressive production instead of one big job.** First sound within a minute: the opening scene, with voices
   that already exist, while the rest is cast and rendered; scene by scene in reading order afterwards. This
   collides with "one engine after the other" (1.2) — which is the real argument for 4.4 (one production model):
   **the model zoo is not an operations detail, it dictates the user experience.**
3. **The engine before the exports.** Code-level control of the speech model was known from four research sessions
   to be the strong lever. I respected the "needs go-ahead" note more than the evidence.
4. **Real input before a second parser version.** Ten texts from the owner's disk on day one.
5. **Performance and voice as two things from the start** (see 3.1). I added `event` as an enum on a direction. The
   mechanism underneath is more general than the field I gave it.
6. **Do not create global voices silently.**

### 2.4 Structural risks — and how proven each one is

| Risk | Evidence | When to act |
|---|---|---|
| Store on files with replace-on-write, no guard against a second process | **proven** (a lost production; my dev instance and my own read scripts shared the owner's store) | done: retry (`6beac43`); next: a single-writer lock file that makes a second Studio read-only |
| Cut and take growth | **proven by arithmetic** at book scale | before the first long production |
| Model residency | **proven** (reloads in the log), size of the effect unmeasured | measure once, then 4.4 or a residency hint |
| Thresholds calibrated without ears | **proven as a method problem**, harm unknown | recalibrate from stored verdicts once fifty exist |
| Private model internals under the best feature (`qwen_expression.py`) | real dependency, no failure yet | pin qwen-tts; a real-model smoke test before any upgrade |
| `production.py` (1,116 lines), `CreatorPage.tsx` (1,453), `app.py` (2,678) | **a smell, not a defect** — nothing broke because of size | split `production.py` into flows / render methods / jobs when a third render method arrives, not before |
| Whole part file rewritten on every take update | **theoretical** at today's sizes (124 kB for 55 passages) | only if a 300-passage chapter is slow |
| JSON files instead of a database | **theoretical**; files are inspectable and backed up | no action |
| UI in English for a German-speaking owner | fact; cost unknown | ask the owner |

A rebuild is not indicated by anything in this table. The two things that would justify deeper change are 2.3.2
and 3.1, and both can grow out of the existing document model.

## 3. Product opportunities that became visible

Ideas already written up (listening queue, range card, visible donor, event position, audition, meaning check,
work-owned voices, book import, residency hint, MCP tools) are in the previous harvest, section 4. New here:

### 3.1 A take is a performance in a voice [I, H]

The engine can now keep the acoustic codes of any take and replay their first two codebooks on another voice.
I used that for three events. It is a general statement about every take: **who acts and who speaks are separable
after the fact.** If that holds for ordinary speech, several things follow that no instruction-driven tool has:

- **Recast without re-acting.** Changing a character's voice today throws away every approved take and every
  minute of direction. With kept codes a recast is a transfer pass: the delivery the owner approved stays, timing
  included, so even the cut's rhythm survives.
- **"Same performance, another voice"** in History and Create, for any take.
- **Voice Lab:** "play it like this" (idea A of the North-Star harvest) with the Creator's takes as the examples.
- **One dial instead of a vocabulary:** how many codebooks follow the performance — loosely, closely, exactly.

*What is unknown [H]:* transfer across gender and age for plain speech (pitch lives in the first codebooks; every
transfer so far was within one gender), and whether a transferred ordinary line is as good as a fresh one. *Test:*
ten approved lines of the *Alice* cast transferred to three other voices (same gender, other gender, child);
words, speaker similarity, and the owner's ears. One afternoon. `keep_codes` for all Creator takes costs a few
kilobytes per take and would start collecting material now.

### 3.2 Progressive production [I]

"Play" lights up when the first scene exists. The job renders in reading order; the listener is the progress
bar. A wrong cast or tone is noticed after one minute and stops the job instead of after ten. Depends on 4.4 or
on accepting reloads; changes nothing in the document model.

### 3.3 The screen as a Studio service [I]

Words, defects, speaker, pace — the Creator's `screen.py` is the only place in Studio where a take is checked
and repaired automatically. Batch, Create and the legacy Podcast still hand every take to the user unchecked.
"Every take in Studio is checked, and says why" is one module away, and it is the migration path for Podcast.

### 3.4 One evidence store for everything the owner hears [I]

Listening Lab verdicts, Voice Lab choices and (next) Creator verdicts are three stores of the same thing: *this
method, on this voice, landed or did not.* Joined, they answer per voice and per method what works — the range
card and the method ranking without a separate system.

### 3.5 The writer should know what the cast can do [I]

The script writer may now ask for a whisper, a laugh or crying "at most two or three times in a piece" — a rule
I guessed. The larger point: the assistant writes and directs without knowing the voices' abilities or the
results of its earlier directions. Feeding it the range card and the verdicts ("this voice ignores 'slow';
whispers land") makes it a director who has heard the cast, and lets it write *for* the cast.

### 3.6 Fewer controls until they are proven audible [I]

Feeling, intensity (five steps) and a direction sentence per passage. If 4.3 shows that intensity 2 and 4 cannot
be told apart by ear, the honest product shows less. Simplification as a result of evidence, not of taste.

## 4. AI, models and research

### 4.1 Where the language model helped and where it did not

- **Helped [K]:** structure (who speaks, what is narration), characters with quoted evidence, casting briefs,
  writing scripts and episodes from a premise, turning a note into a plan. Reliable when its output is short and
  refers to numbered atoms; fast enough when calls run in parallel (L-2026-11-51).
- **Did not help [K]:** it directs blind. It never learns whether a direction was followed, its vocabulary is
  richer than what the speech model obeys, and it knew nothing of what a voice can do. It also cannot be the ear:
  no audio leaves the machine, by rule.
- **Consequence [P]:** the next gain is not a better prompt but a closed loop — outcomes (measures, verdicts) back
  into the director's context.

### 4.2 Where the speech model is strong

**Control at the level of codes beat control at the level of the prompt, by a wide margin** [K: whispering 0/16 by
instruction in session 24, voiceless takes by transfer today; the owner's reaction]. And yield is a draw at every
level (L-2026-11-48, -53). So the product that fits this model family is *sample, select, remember* — not
*describe more precisely*. I built the first two; "remember" is missing everywhere.

### 4.3 Hypotheses worth an afternoon each

| # | Hypothesis | Cheapest test | If true |
|---|---|---|---|
| H1 | Plain performances transfer across voices (3.1) | ten approved lines × three target voices; owner listens | recast without re-acting; performance becomes a first-class object |
| H2 | A microphone recording can be the donor | encode three recorded lines (plain, whispered, laughing) with the model's own tokenizer, replay two codebooks | direction by doing; the author performs, the cast speaks |
| H3 | Per-line direction is audible | twenty lines directed against undirected, blind in the Listening Lab | keep and deepen the director — or simplify the product (3.6) |
| H4 | One checkpoint can serve faithful, directed and expressive lines | the same twenty lines on the Hybrid against today's routing, blind | no reloads, progressive production, a simpler route |
| H5 | A local audio-text model can be the ear for events | zero-shot scores ("a person whispering / laughing / crying") against the owner's stored verdicts; check licences first | a crying measure; donors ranked instead of gated |
| H6 | A voiced share around 0.2 is heard as a whisper | the owner labels the eighteen takes of the expressive part | the gates of today are too strict or right — either way calibrated |

H1 and H2 are the same experiment family and decide the largest ideas here. H3 is uncomfortable and cheap; it
should not be postponed because the answer might be unwelcome. H6 costs the owner five minutes with the queue.

### 4.4 Overlooked combinations [P]

- **Identity transforms × performance transfer:** Voice Lab can make "the same person, older". With kept codes a
  character can age across a book and keep its way of speaking.
- **The small model as a sketch:** the 0.6B variant for a fast table read (cast, pace, pauses), the 1.7B for the
  final pass. Unknown whether voices and deliveries carry over between the two.
- **The recogniser as a timing source:** word timestamps would give captions inside a passage and exact event
  placement ("laugh after *week*"); today both are estimated or unavailable.

### 4.5 Negative results and dead ends of this day (so nobody repeats them)

- An event prefix directly on the cast voice: flips or distorts voices that are not native to the event
  (L-2026-11-43) — the reason for donor-then-transfer.
- A long laugh as prefix (2.7 s): the line keeps laughing; the transcript becomes "Ha ha ha".
- A donor description that also describes the voice: half-voiced "whispers". Lean descriptions did not make the
  draw reliable either (0 of 8 for the old man).
- Transferring a half-voiced donor: ordinary speech in a foreign melody (0.39 → 0.58 / 0.67).
- Speaker similarity on whispers and on takes under 2.5 s: meaningless.
- One assistant call for understanding and direction: 60–104 s.
- Blaming the batch path for latency before reading the server log.
- Ordering takes by timestamp (one-second resolution).
- Reading or serving the same store from two processes on Windows.
- Development hygiene on this machine: no `git stash` (a locked cache directory half-fails it), no shell heredocs
  for patches with backslashes, no load probes while the owner is producing, restart the backend only when idle.

## 5. North Star and moonshots

**Realistic — each rests on one named hypothesis**

- **The author performs, the cast speaks** [M, rests on H2]. Read your book into a phone, roughly, in your own
  voice; the production keeps your timing and intent in every character's voice. The opposite of prompting.
- **A cast you keep** [M, rests on H1]. Characters as lasting assets — voice, range, way of speaking — reused
  across works, recast without loss, aged, lent to another project. Studio becomes a company of actors, not a
  render queue.
- **Characters as a service** [I/M, needs no research]. A work exposed to agents and games: "say this as the
  Hatter, amused" → a checked take in character. The bible, the cast and the screening already exist; the surface
  is MCP.
- **A house ear** [M, rests on H5 and on stored verdicts]. A small evaluator trained on this owner's verdicts that
  ranks takes the way he would — personal, local, improving with every production.

**Speculative research bets**

- **Editing a performance directly** [M]. The first two codebooks as an editable score: stretch a pause, lift the
  end of a question, move a laugh. Needs those codes to be locally editable without wrecking the audio — unknown.
- **Performance across languages** [M]. Dubbing with the original delivery. Replay cannot do it (the first
  codebooks carry the words); it would need a delivery representation without content. A real research problem.
- **Full audio drama** [M]. Rooms, ambience and effects from stage directions with other local models. Product
  work more than research, and far from the core.

## 6. The few next things

**Product**

1. **Listening queue with stored verdicts** — in progress after this document. It turns the owner's ears into
   data, calibrates every threshold (H6), and feeds 3.4.
2. **First sound within a minute** (3.2) — and the measurement that decides how: reload cost, then H4.
3. **The floor:** an intake suite from ten real texts; a meaning check for words; a single-writer guard for the
   store; cut retention. Unglamorous, and each was hit by real use today.

**Research**

1. **H1 + H2** — do plain and recorded performances transfer? One afternoon, decides sections 3.1 and 5.
2. **H3** — is direction audible? One Listening Lab session.
3. **H4** — one production model. Removes the constraint behind the wait.

**Not next:** more events, more export formats, more inspector controls, a rewrite.
