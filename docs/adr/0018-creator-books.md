# ADR-0018: Books — one structure for any book file, layered understanding, one chapter at a time

- **Status:** accepted 2026-12-01 (implemented · technically tested · run with the real assistant and the real
  stack on Dickens' *Weihnachtslied* (import, reading, preparing, preview; see *Evidence*) and Grimm's *Kinder- und
  Hausmärchen* (structure only) · **not listened to by the owner yet**).
- **Builds on** ADR-0009 (works, parts, the cast of a work, derived states, immutable cuts), ADR-0011 (intake,
  telling), ADR-0014 (history: every operation here is an undo step), ADR-0016 (sound). **Changes** ADR-0016's
  iteration of a sound design: what a note keeps is decided in code, not by the director (decision 9).

## Context

The Creator produced single texts and chapters well enough that the owner produced 30–60 minutes of finished
audio at a time. He now wants whole books: import an EPUB, see how it was understood, hear a proposed cast and a
preview before anything big is rendered, produce chapter by chapter, keep cast and direction consistent across the
book - and fix what goes wrong (a character that was not recognised, a thought read as speech, an attribution that
should be heard after all, an accent that comes and goes, a sound design that is overwritten by the next note).
Two real books came with the brief: a novel in five chapters and a collection of 194 fairy tales.

What existed and was kept: a *work* already is a book (`kind: book`, parts = chapters, one cast for the work,
characters that are known keep their voices, new facts arrive as dated notes); *Add a chapter* already used the
cast and the summaries of earlier parts; casting proposes voices (`status: proposed`) that can be heard before
production; every edit is an undo step; takes are kept per passage and re-rendered only when what they were made
from changes. What was missing was everything *above* a chapter: a file with structure, an understanding of the
book before its chapters, an order of work, and a way to correct the interpretation without finding every
passage by hand.

## Decisions

1. **One structure for every book file** (`creator/books.py`). A format only extracts pieces in reading order
   (`read_epub`: the table of contents cuts the reading order, also inside documents at `#fragment`s; `read_html`;
   `read_text` for Markdown and plain text). Everything after that is shared (`structure`): each piece gets a
   **role** (story, title page, contents, dedication, preface, afterword, notes, about the author, imprint) with
   its reason; story pieces (and a dedication) are included, the rest is kept with its text and can be included
   later; a heading-only piece that groups chapters becomes their `group`. Footnote references are not read aloud;
   footnotes are kept as notes. No universal import platform: three readers and one shared second half.
2. **Repairs are listed, not hidden.** An e-book that set drop caps as pictures loses the first letter of every
   tale (`<img/>s war einmal`). Every picture is one letter and two pictures are two letters; the letter is the
   one that turns the most fragments behind that picture into words the book uses elsewhere (word and word-pair
   frequencies of the book itself). Unsure letters are shown for one click of confirmation or correction
   (`POST …/book/initials`), which re-runs the structure with the author's letters.
3. **A book is a novel or a collection** (`book.form`), guessed from the pieces (numbered chapters → novel; many
   titled pieces, a third of them opening like a tale of their own → collection) and changeable by the author. A
   **collection keeps a cast per story**: a character created in a tale belongs to it (`character.story`), names are
   matched within the tale (`store.visible_cast`), the director sees neither the other tales' people nor their
   summaries; the narrator, the settings, the music and the sound library are shared. The voices of other tales are
   offered to the caster as an **ensemble** that may be reused - one storyteller company instead of a new voice for
   every king. A collection is not one work per tale: that would multiply the narrator, the settings and the start
   screen by 194.
4. **Layered understanding: import costs nothing, reading is light, interpretation is per chapter.** Importing
   creates a part per included piece and nothing else - no assistant, no voice, no audio (Grimm: 194 tales in 4 s).
   **Reading the book** (a novel, once; `POST …/book/read`) is one bounded call per chapter (a digest: summary,
   people with what they are like *now*, places, motifs; kept on the part and never sent again) and one call that
   brings them together: the people with their **arc per chapter**, relations, places, motifs, premise and telling.
   The **line-by-line interpretation** happens only when a chapter is prepared, and `director.work_context` gives
   it, per character, where they stand *so far in the book* and *in this part*. Reading everything line by line up
   front was rejected: it is the most expensive layer, and its result goes stale with every decision of the author
   on the earlier chapters. Purely rolling (chapter 1 knows nothing of chapter 3) was rejected: voices would be
   designed without knowing the arc they must carry, and minor people who return could not be anticipated. Long
   novels pay one digest call per chapter; a collection is never read as a whole.
5. **The reading is reconciled with the chapter notes** (`bookwork.reconcile`). One long answer about sixty people
   loses detail - the real reading of *Weihnachtslied* made Jacob Marley an alias of Scrooge (who, in the novel,
   "answered to both names"), dropped Tiny Tim and gave Scrooge one chapter of five. The chapter notes are more
   reliable: nobody they have speaking is lost, an alias that a chapter's notes list as a person of their own goes,
   and the chapters someone speaks in are read from the notes by their name or a name-like, unique alias. People
   of one reading are never merged with each other; reading again replaces what a reading alone created (no voice,
   no line, nothing the author set). "Native standard German" is not an accent (`director.real_accent`).
6. **One chapter at a time, one next step** (`bookwork.chapter_state`, `creator.ts nextBookStep`). A chapter's
   stage is derived, never stored: *imported → prepared → previewed → produced → approved*; only the author's
   approval is stored (`part.approved` with the mix it was given for), and an approved chapter whose newest mix is
   another one says *changed since approval*. **Preparing** a chapter (`POST …/parts/<p>/prepare`) interprets it,
   casts the people who speak in it (before the lines are directed only those who carry the book - several chapters
   or an arc - and the narrator; minor parts once their lines show that they speak), optionally plans its sound and
   records a **preview**. Nobody is designed before the chapter that needs them. Nothing produces more than one
   chapter by itself; `auto: true` prepares and produces one chapter without stopping.
7. **A preview is a mix of its own** (`Flows.preview`, `cut(only=…, preview=…)`). A stretch of about a minute (700–
   1400 characters) chosen from the interpretation: the narrator with at least two characters, an exchange heard
   to its end, some feeling, not the very first sentences; or the author's own passages. Its takes are the
   chapter's own - producing the chapter reuses them. A preview cut never makes a chapter look produced (its
   signature is its own), never replaces a mix of the chapter, and is replaced like a draft by the next mix.
8. **Cast approval is the existing proposal, made visible and collective.** `settings.cast_review: ask` (books
   default) keeps designed voices as *proposed*; *Keep these voices* (`POST …/cast/approve`, per chapter or for the
   work) confirms them for every later chapter. `auto` uses them as they are. There is no separate cast object.
9. **Corrections speak the document's language; the director can do what the UI can.** A revision plan may now
   change what a passage *is* (`role`: speech · **thought** · narration · tag), whether it is **heard** (`speak`:
   an exception to the work's attribution rule, or a mute), who voices a **thought**, add **new characters** the
   interpretation missed (and give them their lines across the whole part), set a character's **accent**, ask for
   **another voice** (`use` a saved voice, or `design` candidates to hear), and propose a **standing rule**. Standing
   rules (`work.rules`) are corrections that hold for the whole work: every interpretation and every note sees them;
   `POST …/rules/apply` brings chapters interpreted earlier up to date without recording anything. A **form of
   address keeps people apart**: `match_character` used to drop "Mr."/"Mrs." like articles, which made "Mrs.
   Dursley" the same person as "Mr. Dursley" - the likely cause of the owner's Harry Potter report.
10. **What is heard is shown with its reason** (`store.silence`: `muted`, `tag-rule`, `stage`). The script has a
    *Not heard* filter, an attribution skipped by the rule says so and offers *speak*, an exception says so and can
    be undone. A thought is its own role: voiced by the character as an inner voice (`THOUGHT_INSTRUCT`) or by the
    narrator (`settings.thoughts`, a passage's `thought_voice`). A word the narrator only quotes is narration and
    stays inside its sentence (one passage, not three).
11. **Accents: a reminder where the voice cannot carry it.** Faithful takes are cloned from the voice's reference
    recording and carry its accent; directed takes are rendered from the speaker vector, and an accent is not in the
    vector (L-2026-11-41/42) - which is why takes with an emotion lost the British accent. A character's `accent`
    is added to the direction of every *directed* take ("Keep the … accent throughout."); a passage can set its own
    (an imitation) or none; `settings.accent_hold: off` switches it off. Whether the directed engine follows the
    reminder is **not measured yet** (a listening question).
12. **Sound iterations keep what they are not about** (`sound.merge`, ADR-0016 changed). A note has a mode:
    *revise* (everything the answer does not mention stays; an item goes only when the answer lists it in `remove`),
    *add* (the design stays, only additions), *scenes* (only the chosen scenes are the answer's), *anew*. Before,
    an item the director forgot to repeat was silently dropped.

13. **Understanding a work and staging it are two decisions** (added the same day, after the owner's observation
    that the director had understood *A Christmas Carol* well but staged it darker and drier than the warm, funny
    tale with a charming old narrator he had in mind - an intention he had given for *Harry Potter* and not for
    Dickens). What the text *is* (people, arcs, summaries, places, motifs, what each line is and who says it) stays
    the director's understanding. **How this production performs it** is `work.vision`: reading a book now also
    proposes two or three legitimate, clearly different stagings (the experience and its balance of warmth,
    humour, suspense and darkness; the narrator as a persona; telling; amount of sound; what each gains and risks)
    in the same call - no extra step, no extra cost. The recommended one is used until the author chooses another
    (`PATCH …/book {vision: {choose}}`) or writes an intention (`{intention}`, also when starting the reading),
    which becomes the staging and is the starting point of every later reading; a reading never replaces the
    author's choice. The chosen staging is in every prompt of the work (`work_context`), proposes the telling of
    each chapter, and shapes the narrator's voice in casting. A staging changed after chapters were prepared guides
    the next interpretation; nothing is re-rendered by itself.

## Consequences

- A book work carries `book` (format, file, metadata, form, entries with role/include/reason/part, repairs, the
  reading), `rules`, settings `cast_review`, `thoughts`, `accent_hold`; the original file and every piece's text
  under `works/<w>/book/`. Characters may carry `story`, `chapters`, `arc`, `relations`, `accent`; segments `speak`,
  `thought_voice`, `direction.accent`; parts `entry`, `group`, `reading`, `preview`, `approved`. All additive:
  existing works are unchanged (no migration). Existing mixes stay current: `silence` keeps the old rule for stage
  roles, and nothing changes a route of an existing passage unless the author sets an accent or a thought.
- Setting an accent on a character marks that character's directed lines for a new take (its direction changed).
- The history captures every part of a work per step: a 194-tale collection makes a book edit cost about a second.
- **Later versions of a work** (alternative stagings, modernised adaptations, translations; to be explored in a
  separate session) find their seams here: understanding (`book.reading`, chapter digests, characters' identity and
  arcs), staging (`work.vision`, tellings, the narrator persona, sound stance) and production decisions (segment
  directions, entries, voices, takes, mixes) are now distinguishable layers. The risk is that a segment still holds
  understanding (`speaker`, `role`) and staging (`direction`, `entry`) side by side, and a character holds identity
  next to `voice` and `delivery`: a new version that keeps the understanding but changes the staging has to copy
  the first and re-derive the second. Segments are anchored to character spans of one text: a translation keeps
  the people, arcs and vision but none of the passages.
- Not built: per-chapter publication metadata, chapter-level exports of a whole book in one file, cross-chapter
  correction plans in one step (a standing rule plus *apply* is the way), a measured accent, MCP tools (the routes
  are the agent surface, as before).
