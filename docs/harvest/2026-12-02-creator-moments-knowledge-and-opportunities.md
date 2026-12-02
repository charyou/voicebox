# Harvest 2026-12-02 — Moments & Shorts: knowledge and opportunities

Companion to [the session harvest](2026-12-02-creator-moments.md) (what the brief asked and where it landed) and
[ADR-0019](../adr/0019-creator-moments-and-shorts.md). Measurements are in LEARNINGS L-2026-12-75; this document keeps
what lives in no other place: firsthand observations, pitfalls, challenged directions and opportunities. Immutable;
items graduate to `HANDSOFF.md`, ADRs or LEARNINGS.

Labels: **[F]** verified fact (measured or seen in code/data) · **[D]** decision taken · **[O]** observation (seen,
not measured or n=1) · **[H]** hypothesis. **new** / **reinforces** / **challenges** say how a point relates to what
the project believed before.

## 1. The ten things that matter most

1. **The immutable cut is the production's real API** [F, new]. A cue sheet with heard speech spans per line, plus
   the layers kept apart, made shorts possible with zero changes to production: excerpt, mask, re-level, re-export.
   Any "derived production" (preview, short, sample, recap, listening excerpt, video) should be computed from cuts,
   never from takes. This is the most reusable discovery of the session (section 4.1).
2. **What a thing is anchored to decides whether it survives** [F, reinforces ADR-0009/0014]. Cuts are replaced as
   drafts and times drift; segment ids survive. But a finished derivative needs the exact sound - two anchors for two
   promises (passages for meaning, snapshots for sound).
3. **The director is a strong teaser editor out of the box** [O, n=6 runs on 3 works, new]. Selective, spoiler-aware,
   honest ("too short to stand alone"), with hooks a human would write. It even volunteered a production critique
   ("the mantel-side asides are the least clear in the mix") - an unexploited capability (4.4).
4. **The unit of montage is a stretch of lines, not a moment** [F, challenges my own first design]. Moments are
   bookmarks; trailers need three lines of each place. Ideas that could only take whole moments produced 2:30 for a
   43-second trailer.
5. **LLM contracts fail at the seams, not in judgement** [F]. All three director failures were contract failures: a
   relational field defined from the wrong side ("how the next clip comes in"), a reference format left implicit
   (`2.3` for "line 3 of moment 2"), and a pipeline step not told where it stood ("I cannot see the other texts").
6. **Disk, not compute, is the binding constraint** [F, new as a number]. 30 GB store; 49 masters that sit beside
   their layers take 8.0 GB and are fully re-derivable (master = limit(voice + music + sound)); layers are 18.4 GB of
   16-bit PCM. G: had 11-16 GB free during the session. A short render is 0.7 s; a chapter mix 17 s; storage is what
   runs out.
7. **A word-matching defect hides measured word times exactly where authors cut** [F, new]. `words._norm` keeps
   apostrophes, so in texts quoted with single quotes (`'Your hair…'`) the first and last word of every line never
   match the aligner's words and fall back to estimates - for captions and for clip cut points.
8. **Shorts at -17 dB active speech land at -14.5 to -14.9 LUFS** [F]; a sample-peak limiter at 0.89 still let one
   short reach -0.8 dBTP. The chapter mixes use the same limiter: chapter MP3s may exceed -1 dBTP [H, unmeasured] -
   relevant for any audiobook platform with peak rules.
9. **The weakest link of a short is the picture, not the sound** [O/H, challenges the video plan]. The audio montage
   is clean and measured; the video is one generic template (a light ring on black) - consistent, but not what makes a
   stranger stop scrolling. Visual identity matters more for reach than another audio refinement.
10. **Working in the owner's live checkout keeps costing** [F, reinforces session 32]. UI edits hot-reload into the
    owner's running Studio while its companion runs old Python (the *Moments* tab says "not available" until a
    restart); my own dev companion also kept stale Python - three restarts, and one real-assistant run executed code
    that was already fixed.

## 2. Knowledge preserved

### 2.1 Architecture and data

- [F] **Schema reuse beat a new format.** A short's render uses the chapter cut schema (`part.kind: short`, segment
  ids `<part>/<segment>`); `exports.build`, `words.cut_words`, captions, SRT/VTT and the video worked unchanged. The
  only adaptations: unique segment ids across chapters (the same `s0035` exists in every part) and `take.offset_s`
  shifted to where the line starts in the short, so `words.cue_words` maps aligned words without knowing about shorts.
- [F] **Chapter manifests use bare segment ids, short manifests qualified ones.** A future work-level manifest will
  want qualified ids everywhere; changing chapter ids would break `production/1` consumers. Decide before anyone builds
  on the manifest (section 3.1).
- [F] **`voice.wav` is shorter than `master.wav`** (2522.3 s vs 2525.2 s on *Weihnachtslied* c016): the voice layer
  ends with the last line, the music/sound layers with the tail. Every range reader must pad.
- [F] **Old cut sheets lack `channels`, `stems`, `sample_rate` in places** (Alice p001 c001, 24 kHz mono). Read cut
  sheets with `.get` and treat "no stems" as "the master is the voice".
- [F] **A moment's preview can play from the mix itself** (`Layers` with an offset) - no snapshot is needed until a
  short keeps it. Previews of a 2.2 GB chapter mix read in 0.1 s via `wave.setpos`.
- [F] **Draft-mix replacement and exports interact well with shorts**: renders nobody exported are replaced; exported
  ones stay. The same rule as chapters (ADR-0014) was the right one to copy.
- [D] **Shorts are outside the work's history.** Consequences that are easy to forget: *Duplicate* does not copy them;
  *Delete this work* deletes them; a chapter's undo never touches a short. Revisit when versions of a work become a
  product (the owner's announced "later versions of a work" session).
- [O] **The page's generic `act()` reads `job`, `work`, `part`, `history` from any answer** and applies them. A new API
  that returns a field with one of those names silently changes the page's state (a short's undo info had to be
  renamed `steps`). Tacit contract worth a comment in `CreatorPage.tsx` or a typed wrapper.
- [O] `Jobs.start` cannot carry extra fields; the short-video job got `short` by mutating the returned dict. Small API
  wart; it works because the dict is the live job's data.
- [O] `READ_ONLY_JOBS` now also means "only reads documents" (`moments`), not only "reads an immutable cut". The name
  is narrower than its use.

### 2.2 The director as teaser editor

- [F] Six runs, 19 calls (W×2, CV×1, GS×3). Every proposed passage range was real and heard after validation; nothing
  was dropped as out of range in the real runs (only in fakes). Problems were lengths and references, not judgement.
- [O] It honours "zero is a valid answer": the chapter-2 preview got one moment and a reason why its last exchange does
  not stand alone. A request ("introduce Scrooge") narrowed it to exactly one moment - it did not pad.
- [O] It reads German texts and answers in German without being told twice; hooks are idiomatic.
- [O] It reuses the author's own kept moments in ideas when they serve (the character montage used "my" Fred moment).
- [O] It recommends lengths it then does not keep unless it can see per-line seconds; with them, its trailer landed at
  53 s for 30-60 s.
- [O] *Grand Slams*: p001 and p003 begin with the same text; the director found "Einer ist nicht im Call" twice. Either
  the owner keeps versions of one text as parts, or two slams share an opening [H]. Moments, ideas and any
  book-level feature should know when two parts are versions of each other.
- [F] Without the assistant, `fact_candidates` finds exchanges and strong deliveries; it cannot find a narrator's
  great sentence (no turns, no flags). Facts are a floor, not a substitute.

### 2.3 Lessons for every LLM contract in the Creator

1. Define relational fields from the perspective of the item that carries them, and say so in the prompt.
2. Show the exact reference syntax with an example (`{"moment": 3, "from": "3.2", "to": "3.5"}`), and parse what a
   model plausibly writes anyway (`3.2`, `"3.2"`, `2`).
3. Tell each call where it stands in a pipeline ("this step reads one of three chapters; the montage comes later").
4. Give the model the measurements it needs to keep a constraint (seconds per line), or it will state a length it
   cannot achieve.
5. Validate and *log what was set aside and why* (`runs[].problems`) - it made every contract failure visible within
   one run.

### 2.4 Audio facts and calibrations

- [F] -17 dB active speech → -14.5 to -14.9 LUFS integrated for shorts with layers; chapter mixes at -19 dB active are
  about -16 LUFS. A usable calibration for future destination presets (social -14, podcast -16, audiobook ACX ranges).
- [F] Voice masking to kept lines gives digital silence outside them even when the window reaches into a neighbour's
  tail; masking on the voice layer only (places continue) is what makes transitions sound intended.
- [F] The transition `ms` as "silence between the voices" is exact in renders (to the millisecond) and is the only
  timing number an author needs; the room each clip keeps follows from the transition kind.
- [F] Sample-peak limiting is not true-peak limiting: 0.89 ceiling → one short at -0.8 dBTP; 0.85 → -1.4 dBTP.
- [H] Word-level cut points use +0.14 s after the last word and -0.06 s before the first - guesses, never heard.
- [O] A bed starts at the beginning of its track and fades out at the end of the short; it never ends on a musical
  phrase. With music under a 50-second short, the ending is the moment a listener notices.

### 2.5 Video

- [F] Spec-as-data scaled: headline, per-clip label and speakers, end card were added as optional spec fields; no
  template framework was needed. Chapter videos are unchanged except where they were broken (title overflow, shelf
  overflow) - both defects existed before shorts and were only found because a short has many speakers.
- [F] An 82-second 9:16 short draws in about a minute (numba stage, 8 workers).
- [O] The ring's spikes reach ~1.2 radii; any text above the stage must respect that, and the square format has no
  room for a shelf beside a headline.

### 2.6 Pitfalls of the working environment (all firsthand)

- Restart the dev companion after every Python change before testing with the real assistant - it costs real calls.
- The owner's Studio serves this checkout's UI live; their companion does not reload. A worktree for agent work is
  still the suggestion (session 32); this session again edited live.
- The Bash tool's heredoc breaks on odd apostrophes - twice again (TypeScript and CSS patches). Write patch files.
- The browser pane's `find` does not match buttons by their visible text when they carry a `title`; coordinates or a
  small script were needed.
- `du` counts hard-linked files at full size: the scratch store shows 5.3 GB but costs about 340 MB.
- Test scratch folders (`--basetemp`) of full Studio runs are 2-2.5 GB each; with 11 GB free they matter. Reuse one
  basetemp.

### 2.7 Open questions

- Does any of the eight shorts work for a stranger? (Nothing was heard.)
- Are the cut points inside lines natural, and do left-out lines close up without a hiccup?
- Is -14.5 LUFS right next to other social audio for the owner's ears? Is the bed level *low* right?
- Are *Grand Slams* p001 and p003 versions of one text?
- Should shorts become part of a work's versions when "later versions of a work" are built?

## 3. The upcoming directions, challenged

### 3.1 Structured production exports

What this session showed: the store already *is* structured (plain JSON + WAV, immutable cuts, a documented manifest),
and the shorts reused it without a new format. The missing parts are different from "more structure":

- **Deliverables, not formats.** What platforms reject is loudness, true peak, sample length, file naming and
  metadata - not JSON. A *destination preset* (audiobook retail, podcast, social) that renders the cut to its spec and
  writes a checked report is worth more than another schema. The -17 dB/-14.5 LUFS calibration and the true-peak
  finding are the first data points.
- **References over copies.** Exports copy (`exports.build` copies `master.wav` for a WAV export; the take archive
  zips everything again). Immutable files can be hard-linked or referenced; packaging (zip) can be on demand.
- **One id scheme before anyone builds on it.** Qualified `<part>/<segment>` ids (as shorts have) should be the rule in
  a `production/2` with a work-level index (chapters, shorts, moments, credits) - or never, but decided once.
- Challenge: a "structured export" that is just a bigger JSON dump of internal state would freeze internals into a
  public contract. Export what a consumer needs (what is heard when, by whom, from which file, with which licence).

### 3.2 Agent readiness

- **Agents need verifiers as much as actions.** The most useful thing I wrote for myself was a 60-line checker (leaks
  outside kept lines, silences vs. requested, LUFS, true peak, clipping). An agent making shorts must be able to ask
  "is this render sound?" and get facts back. Make render QA a product function (on every render, cheap) and expose it.
- **Intent-level tools, not route mirrors.** "Find teasers in chapter 3", "build idea i002", "export it as 9:16" -
  three tools cover the flow; mirroring 20 routes as MCP tools is maintenance without capability.
- **The service is already headless.** `Creator(store, assistant, voicebox)` drove every smoke test in-process,
  without HTTP, token or UI (as `transfer.py` does). A small CLI (`python -m tools.studio.creator …`) would make the
  Creator scriptable for pipelines today; MCP can wrap the same calls later.
- **Responses are shaped for the page** (big composite views, the `act()` field coupling). Agents would prefer small,
  stable results plus a "what changed" summary. Worth a thin agent-facing layer only when a real agent consumer exists.
- Challenge: agent readiness is not a separate track - it falls out of three cheap things: verifiers, a CLI, and
  documented intent-level routes. Do those before an MCP surface.

### 3.3 Reusable video pipelines

- The template proved extensible by data; do **not** build a template registry yet (video.md's rule held).
- The gap that matters is **identity and the first frame**: a cover image or a scene illustration as background, two
  colours, a font, a title card that is designed for the first second. The template already precomputes its
  background layer, so an image costs nothing per frame.
- [H] An HTML-composition route (this environment has HyperFrames skills for HTML→video) could make branded title and
  end cards trivial, composited around the existing audiogram middle. Heavy to ship inside Studio; worth one isolated
  experiment for cards only, not for the audio-reactive part.
- Challenge: "reusable video pipeline" should mean *one renderer, parameterised looks*, measured against the audio
  side's standard (a checker, presets) - not a second pipeline.

### 3.4 Optional CTAs

- The director already writes CTAs - the end card ("Eine Weihnachtsgeschichte - Jetzt im Hörbuch") and the post
  text. A CTA is therefore a *field*, not a feature: `work.style.cta = {text, url?}` used by the end card and the
  caption, overridable per short. That is almost what `style.end_card` is today.
- On-screen URLs are not clickable on the major short-video platforms; a URL belongs in the post text, the end card
  says *where* in words. A QR code in a 9:16 end card is a [H] worth nothing until someone asks for it.
- A **spoken** CTA is the interesting variant: render it **once per work** with the narrator's voice ("Die ganze
  Geschichte gibt es als Hörbuch") and reuse it as a clip in every short. That keeps "a short never renders a voice"
  true for the short itself, makes the outro an asset of the book, and is the same mechanism as a spoken title (4.6).
- Challenge: a CTA must never sit over speech and must stay optional per short - the first seconds win or lose the
  viewer; the last two are the cheapest place for it.

## 4. Opportunities

### 4.1 Quick wins (hours; actionable now)

| Opportunity | Why | Effort | Risk |
|---|---|---|---|
| Fix `words._norm` to strip leading/trailing apostrophes (keep inner ones: *it's*) | measured word times for the first and last word of every single-quoted line (captions, cut points; English texts) | small + a test | low; captions of quoted lines change slightly |
| Hard-link the WAV export instead of copying `master.wav` | a WAV export of a chapter is 0.5-1 GB | trivial (`st.link_or_copy`) | none (immutable files) |
| Render QA on every short render (no leaks, silences as asked, LUFS, dBTP, clipping) shown as one line | turns my scratch checker into a product guarantee and an agent verifier | small (numpy, ~50 ms) | none |
| True-peak check of chapter MP3 exports (measure several owner exports with `ebur128`) | may reveal -1 dBTP violations in published chapters | measuring only | none |
| Feed the author's dismissed and kept moments into the scouting prompt as taste examples | the director learns what this author keeps; zero new UI | small | prompt length |
| Comment or type the `act()` field contract in `CreatorPage.tsx` | prevents the next silent state overwrite | trivial | none |

### 4.2 Worth an experiment (days; measurable)

| Opportunity | What it would show | Notes |
|---|---|---|
| **Store layers as FLAC and derive the master** of layered cuts on demand | expected ~8 GB freed today plus ~40-50 % of 18 GB layers [H] | needs ffmpeg or `soundfile` at read time; `_send_file` range requests on a derived file; keep WAV where the owner exports |
| **Scouting cache per mix signature**: keep the per-chapter candidates; a new request runs only the ideas step | a 50-chapter book asked five questions costs 5 calls instead of 250 | candidates go stale with a new mix: same signature rule as everything else |
| **Excerpt engine shared with the Listening Lab** | the lab builders (`sound_direction_lab.py`, `dialogue_natural_lab.py`) cut excerpts from mixes by hand; `moments.from_mix` + `render` already do it with masking and loudness alignment | fewer bespoke scripts; fair A/B excerpts by construction |
| **Musical endings for beds**: pick a track offset so the bed's natural ending (energy drop, last bar) meets the short's end | the ending of a short with music sounds composed, not faded | analyse once per track; fallback to fade |
| **Director production review**: per chapter, passages likely unclear or weak in audio (asides, long narration, interrupted lines) from text + facts, to listen to first | observed unprompted on *Castle Victoria*; could direct the owner's scarce listening | label as inference, never as a verdict |
| **Per-work look in the video** (cover/background image, two colours) | does a short look like the book's own? | the background is already a precomputed layer |

### 4.3 Bigger directions (weeks; strategic)

- **Derived productions as one concept.** Preview (ADR-0018), short, trailer, retail sample (several minutes from
  chapter 1), "previously on" recap for episodic works, cold open, cast reel ("every voice of this book in 60 s"),
  listening-test excerpts: all are *a montage of stretches of finished mixes with a purpose*. One engine (sources,
  masking, transitions, loudness, QA, exports) and a purpose-specific director brief each. The preview today re-mixes
  from takes before a chapter is produced; after production it could become a short of the chapter mix. [H, high
  leverage]
- **Moments as a navigation and taste layer.** For a 40-minute chapter the author reviews by highlights; M is also a
  listening verdict ("worth hearing again") that today feeds nothing but the moment. Taste data (kept, dismissed,
  marked while listening) could calibrate the director, the screen and the preview choice. [H]
- **Recurring shows.** For episodic works, a "previously on" from the last episode's moments and a teaser for the next
  are the two most valuable distribution assets, and both are now a request away. [O: the work type exists; the
  combination was not built]
- **Reusable brand assets per work**: a spoken title, a spoken CTA, a sting from the work's music - rendered once,
  reused by every short and every chapter intro. Keeps "never re-render a voice" true per short. [H]

## 5. North Star reflection

- **Reinforced:** "Simple by default, expressive by design, controllable when needed" fit shorts exactly - one key (M),
  one button (*Build this short*), and word-level control when wanted. "AI-enhanced, not AI-dependent" held: facts
  without the assistant, every operation manual.
- **Expanded:** the North Star speaks of production. This session showed the *finished* production is a platform for
  more products - the step from "audio production environment" to "production and distribution environment" is cheap
  because cuts are immutable and described. Distribution assets (shorts, samples, recaps, trailers) are part of what a
  production *is* for an author who wants listeners.
- **Challenged:** "agent-native" in the North Star tends to be read as "an MCP tool per capability". The firsthand
  lesson is that agents (and I, as one) needed verifiers and a headless entry more than tool wrappers.
- **Challenged:** performance work is framed around GPU inference. For the Creator today the binding constraints are
  disk (layers, masters) and the owner's listening time - not render speed. Both deserve the same engineering care.

## 6. What I would do differently

1. Design ideas around stretches of lines from the start; keep moments as bookmarks.
2. Run the real director on a multi-chapter request on day one - two of three contract failures only appear there.
3. Write the render checker into the repo first and run it after every change, instead of at the end.
4. Work in a worktree; restart the dev companion as part of every Python change.
5. Store sources as FLAC from the start (a short's sources are small, but the pattern will spread).
6. Not change: anchoring moments to passages, snapshots for shorts, reusing the cut schema, shorts with their own undo.

## 7. Recommended next steps

- **Now:** the owner listens to the eight shorts (handoff); the `words._norm` fix; the WAV export hard link; render QA
  on every short; a true-peak measurement of chapter MP3s.
- **Next experiments:** FLAC layers with derived masters (disk); a scouting cache per mix; the excerpt engine for the
  Listening Lab; a per-work look in the video.
- **Later, after listening verdicts:** derived productions as one concept (samples, recaps, cast reels); a spoken CTA
  and title as reusable assets; taste learning from marks and dismissals; a CLI, then intent-level MCP tools.
