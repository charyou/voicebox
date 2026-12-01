# Harvest 2026-12-01 — Creator books: what the brief asked, what was decided, what the real books taught

Session 33. Decision record: ADR-0018. Findings: L-2026-12-71, L-2026-12-72. Reference: `tools/studio/CREATOR.md`
(section *Books*). This document is immutable; items graduate to `HANDSOFF.md` or ADRs.

## 1. The brief's needs, and where each one landed

| Need (owner's words, condensed) | What exists now | Label |
|---|---|---|
| Import a whole EPUB, recognise the work, its chapters, front and back matter; not one big text | `books.py` + *Book* tab: pieces with role and reason, include/leave out, join, groups; metadata; novel or collection | implemented · tested · run on both books |
| Do not produce the whole book on import; at most chapter 1 before approval | import creates parts only; *Prepare* / *Produce* per chapter; `auto` produces exactly one chapter | implemented · tested · run |
| A proposed cast to hear and change **before** production | *Prepare* proposes voices for the chapter's speakers and records a preview; *Keep these voices*; *Change* (saved voice or design candidates) works before anything else is rendered | implemented · run (voices and preview not listened to) |
| A representative preview of 60–90 s, chosen automatically or by hand, skippable | `choose_preview` (narrator + characters + an exchange heard to its end); `segments` for the author's own choice; *Prepare* without preview | implemented · run (1:30, narrator + 3 people) |
| Voices stable across chapters | the cast belongs to the work; a confirmed voice is never designed again; chapter 2 casts only its newcomers | implemented · tested (fakes) |
| The whole book understood: people, first appearance, development, places, motifs | *Read the book* (novels): digests per chapter + one synthesis + reconciliation; arcs per chapter in every later prompt | implemented · run (two readings) |
| Book settings / book view | *Book* tab (next step, chapters, people, rules, structure, source and rights) + settings on the Cast tab | implemented · used in the browser |
| "Mrs. Dursley was not recognised" | a note adds the character and moves her lines; root cause found and fixed in name matching (forms of address were dropped) | implemented · tested · run with the real assistant |
| Thoughts vs. speech vs. narration vs. quoted words | role `thought` (voiced by the character inward, or the narrator), cited words stay narration, reclassification by note or inspector | implemented · tested (no thought in chapter 1 to see) |
| Which parts are muted and why; exceptions to a global rule | `store.silence`, *Not heard* filter, *speak* / *undo* per attribution | implemented · used in the browser |
| Recurring misclassifications corrected collectively | standing rules (`work.rules`), proposed from a note, applied to earlier chapters on demand | implemented · tested · a rule proposed by the real assistant |
| Change or reassign voices through the director | plan `characters[].voice` (`use` / `design`) | implemented · tested (not run with the real assistant) |
| Consistent accents, switchable, overridable | character `accent`, reminder on directed takes only, `accent_hold`, per-line override | implemented · tested · **effect not measured** |
| Iterative sound design that keeps what works | modes revise / add / scenes / anew, kept items decided in code | implemented · tested (no real sound run this session) |
| Collections (Grimm): separate tales, no mixing of characters, no up-front analysis | `book.form: collection`, a cast per tale, ensemble voices, nothing read before a tale is prepared | implemented · run (structure; two tales interpreted) |
| Progress, resumption, targeted re-production | stages derived from the documents; producing renders only what is missing or stale (as before); accent and voice changes re-record only affected takes | implemented |
| Rights and metadata, without a rights system | `book.meta` (authors, translators, publisher, date, source, edition, rights, notes) | implemented |
| Video export | untouched (separate project) | - |

## 2. Hypotheses of the brief, checked

- **"The accent is lost because the steering does not repeat it."** Partly. The deeper reason is the engine: directed
  takes are rendered from the speaker vector, which carries no accent (L-2026-11-41); faithful takes carry it. The
  repeated instruction is now there, but only on directed takes - repeating it on faithful takes would move them to
  the directed engine and lose the accent *more*. Whether CustomVoice obeys is a listening question (L-2026-12-72).
- **"Mr. and Mrs. Dursley were not recognised as different speakers."** The interpretation may well have seen both:
  `match_character` treated "Mrs." as an article and folded her into him when the cast was written. Fixed in code;
  a note can now also add a person the interpretation really missed.
- **"Book settings beside chapter settings?"** A separate settings object was not needed. The book-level decisions
  are the work's (cast, bible, rules, settings); what was missing was a *view* of them and an order of work. The
  *Book* tab is that view.
- **"Analyse the whole book first, or chapter by chapter?"** Both, at different depths (ADR-0018 decision 4).
  Line-by-line direction of the whole book up front was rejected (expensive, and stale after the first decisions);
  pure rolling was rejected (voices designed without knowing the arc, minor people not anticipated).

## 3. What the real books taught (details in L-2026-12-71)

1. One synthesis answer about sixty people is not reliable; the per-chapter digests are. Reconcile, never trust the
   long answer alone.
2. E-books hide text in pictures (drop caps). A robust import checks the first letter of every chapter.
3. Generic descriptions ("der Herr", "Vater") are not names. Matching by description spreads minor people over the
   whole book.
4. The director's plans were right more often than the validators that checked them (the new collector, the
   accent). Strictness has to follow intent: a person somebody says is new is new.
5. A note about a character should not trigger blanket retakes; the document knows which takes change.
6. Ten minutes from *Prepare* to a first preview of a 48-minute chapter, most of it voice design. Chapter 2 will be
   faster: most voices exist.

## 4. Defects and risks seen in passing (not fixed)

- A produce job failed once with "The Voicebox server is not reachable" while the backend kept running (probably a
  request timing out while the directed model loaded after a restart). One observation, unattributed. A long book
  production should survive a transient error (retry the batch) - see 5.
- Summaries and scene titles of the interpretation are English while the reading and the book are German.
- The bring-together answer creates descriptive names for minor people ("Der Kaufmann mit dem Doppelkinn") and
  sometimes two entries for one person across runs.
- Characters a reading thinks speak in a chapter but who get no line there stay "open" on the Cast tab (two in
  chapter 1).
- The history captures every part per step: a 194-tale collection makes each book edit cost about a second.
- The owner's Studio, when restarted, loads all of this; until then a running Studio serves the new UI against old
  Python.

## 5. Opportunities

1. **Resilient long productions:** retry a failed batch once, resume per chapter, a *Produce chapters 2–5* queue
   that stops at the first chapter needing the author's ears (flags, unvoiced newcomers).
2. **Whole-book export:** one M4B/MP3 with chapter markers, cover and metadata from `book.meta`; the cue sheets
   already have everything.
3. **Quality review across the book:** a book-level *To check* (unsure speakers, flagged takes, passages whose
   speaker contradicts the reading's chapter list), so the author listens where it matters instead of everything.
4. **Accent measurement:** an accent probe on one designed British voice: faithful vs directed vs directed with the
   reminder; if the reminder fails, keep accented characters on the faithful path (one setting).
5. **Ensemble casting for collections**, made explicit: a recurring company of six to ten voices the caster always
   draws from, with the narrator fixed - cheap and recognisable for 194 tales.
6. **Language consistency:** tell every assistant call the work's language for its own prose (summaries, scene
   titles, names).
7. **MCP:** the book routes are agent-ready; exposing *import*, *read*, *prepare*, *preview*, *approve* as MCP tools
   would let an agent run a book end to end with the same operations.

## 6. Added during the session: understanding vs. staging (the owner's observation on *A Christmas Carol*)

The owner's own Dickens production was understood well but staged darker and drier than the warm, funny tale with
a charming old narrator he had in mind; for *Harry Potter* he had given such an intention up front. Checked against
the architecture: the Creator had no place for a staging at all - `bible.style` and `bible.narration` were filled by
the director from its understanding, the telling was chosen per part from genre, and nothing ever weighed
alternatives. Built (ADR-0018 decision 13): the reading proposes two or three stagings in the same call, the
recommended one is used until the author chooses or writes an intention, and it then guides every prompt, the telling
and the narrator's casting. The first real run proposed three distinct, text-true stagings, the recommended one close
to the owner's wish (L-2026-12-73). Not built: stagings for works that are not read as books (a pasted text, a
collection); the first understanding call could propose them the same way. Versions of a work (alternative stagings,
adaptations, translations) are left to a separate session; the seams and risks are in ADR-0018 *Consequences* and in
HANDSOFF.

## 7. Two defects found by the real chapter, fixed the same day

- Port exhaustion while waiting for hundreds of takes (L-2026-12-73).
- A second reading set "standard German" accents on cast characters and marked 93 recorded takes stale (caught
  before rendering).
