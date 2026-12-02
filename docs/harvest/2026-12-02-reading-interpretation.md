# Harvest 2026-12-02 — Reading interpretation: from brackets to what a text sounds like

Companion to [ADR-0020](../adr/0020-creator-brackets-read-aloud.md) (brackets read aloud) and LEARNINGS
L-2026-12-78/79. Those say what was built and measured. This document keeps what lives nowhere else: what the
bracket work revealed about the Creator's *reading layer*, a challenge to its own premise, quality risks and
opportunities. It is immutable; its items graduate to `HANDSOFF.md`, ADRs or LEARNINGS.

**Labels**
- **[F]**: verified fact, measured or seen in code or data.
- **[D]**: decision taken.
- **[O]**: observation, seen but not measured, or n=1.
- **[H]**: hypothesis.
- **[I]**: idea grounded in what is listed.
- **new** / **reinforces** / **challenges** say how a point relates to what the project believed.

## 1. What matters most

1. **The speech model already paused at brackets.** [F, challenges ADR-0020's premise]
   - Five brackets in four produced passages, from cached word alignments: 0.52-0.72 s of silence going into the
     bracket and 0.24-0.54 s coming out. The median gap between words in the same takes is 0.06-0.08 s, the 90th
     percentile 0.38-0.62 s. Qwen treats "(" like a strong comma.
   - "A narrator's aside ran on without a pause" was an assumption written before any measurement. It is wrong.
   - The audible problem was the gloss. ASR of the Itsche take: "eine große dicke **Itsche, Kröte** sitzen". The
     owner heard exactly that.
   - Consequence (section 3): of the feature, the article in a gloss and leaving out a direction are what change the
     sound. For asides, dashes probably add nothing over "(". [H]
2. **The Creator has a reading layer, but it is scattered.** [F, new as a picture]
   - What is written (text, captions, exports) and what is said (the reading form, aligned, screened) are two
     different strings.
   - Four writers produce the said string, each with its own guard:
     - `text.spoken_text`: deterministic cleanup of quotes, capitals, dashes and verse.
     - The director's per-line `say`: guarded only by `close_reading`, a similarity of ≥ 0.55.
     - The author's *Read as*: no guard.
     - `brackets`: a typed, word-level check.
   - Three readers compare the two strings, each with its own equivalence rules:
     - `words._to_displayed`, which maps aligned words back to shown words for captions and cut points;
     - `screen.text_error`, with number words and spelling folds, which measures WER against the reading;
     - `brackets.check`.
   - None of this is wrong. But "text ≡ speech" is a concept implemented five times with five normalisations.
3. **Reading forms are rare, and they are mostly abbreviations and numbers.** [F, new]
   - 25 of 3,677 passages in the owner's works have one. 24 come from the director, 1 from the author.
   - 16 are numbers or digit strings: "HIP 84051" → "Ha-I-Pe acht vier null fünf eins", "15:12" → "fünfzehn Uhr
     zwölf".
   - 8 are letter-spellings and abbreviations: "VR" → "Vau Er", "UN", "KMI", "Mr" → "Mister", "VII" → "seven".
   - The author set exactly one, "S-Bahn" → "Ess Bahn", in one passage. The duplicate production of the same text
     (Grand Slams p001) still says "S-Bahn".
   - **A reading decision is a property of the work, but it is stored per passage.** [F for the storage; H for how
     much it costs the author]
4. **The director's `say` skips the cleanup that every other text gets.** [F, new]
   - `document.spoken` returns a stored reading form verbatim. `spoken_text`, which removes quote marks ("they carry
     no sound") and lowers capitals ("a speech model spells capitals out or shouts them"), never runs on it.
   - Of the 25 stored reading forms, 6 carry »« and 1 carries a word in capitals.
   - Bracket readings run through the cleanup (`brackets.reading_form`). The `say` path does not. The audible effect
     is unmeasured. [H]
5. **A narrow, typed check is what made the assistant safe to use here.** [F, reinforces ADR-0011]
   - The check is a word diff against the source: kinds of change allowed per bracket kind, everything else
     rejected, with a deterministic reading as fallback.
   - 35 of 35 real bracket sentences: the assistant's reading passed. 3 of 3 Dickens asides were classified
     correctly where the rules said "gloss".
   - The `say` path guards with a 0.55 similarity ratio, which would let a reworded sentence through.
6. **Anything a post-step writes into the document is erased by the next interpretation unless it defends itself.**
   [F, new as a rule]
   - Re-interpretation rewrites every unlocked `spoken` from the new analysis. The bracket reading of a produced
     passage would have vanished and outdated its take silently. A test found it; `brackets.kept` fixed it.
   - Any future enrichment after interpretation hits the same trap: pronunciations, number readings, beats derived
     from text functions.
7. **Making a reading visible beats making it automatic, once takes exist.** [D, reinforces ADR-0009/0019]
   - The pattern: a proposal stored with the source it was made from, applied only by the author, and the take then
     out of date with an honest reason (*Reading changed*, not *Wording changed*).
   - It is the same shape as a short's *Use the new recordings / Keep these*.
   - It is the general answer to "the interpretation got better, the production already exists".

## 2. Firsthand data (not elsewhere)

| What | Result | Label |
|---|---|---|
| Pauses at brackets in existing takes (Qwen, cached alignment) | HP "(‘Shan’t!’)": 0.60 s in. Itsche: 0.52 in / 0.32 out. Schnupfen: 0.62 / 0.24. "betrachtete": – / 0.54. Minister: 0.72 / –. Median word gap 0.06-0.08 s. | [F] n=5 brackets, 4 passages, one voice per work |
| ASR of the takes around brackets | "Itsche, Kröte sitzen"; "und war, Scrooge betrachtete sie sehr genau aus …"; "considering in her own mind, as well as she could, …" | [F] |
| Reading forms in the owner's works | 25 / 3,677 passages: 16 number, 8 letter-spelling/abbreviation, 1 punctuation; 24 director, 1 author | [F] |
| Reading forms that bypass the cleanup | 6 with »«, 1 with capitals | [F] |
| Assistant on all bracket sentences (text only, one call) | 35 / 35 passed the check: 17 gloss, 17 aside, 1 quote. Low German glosses became High German "also"-appositions. | [F] for the check, [O] for quality |

## 3. Challenges to what was just built

- **Asides between dashes probably change nothing audible.** [H, from section 1.1]
  - In produced works the *Brackets* button counts asides as "read as written" and offers retakes. For the three
    Dickens asides that is three retakes for likely no gain.
  - The bracket count should probably mean "would sound different": glosses, directions and omitted notes only.
  - Not changed in this harvest. It is the owner's decision (HANDSOFF).
- **Without the assistant, the feature is nearly a no-op for glosses.** [F/H]
  - "Itsche – Kröte –" sounds like "Itsche, Kröte", which the model already does.
  - The rules earn their place only for directions and omitted notes, and for the classification shown to the
    author.
- **The table run did not test the speech-role rule.** [F] Every passage was sent as narration, so "a gloss inside a
  character's own dialect line" is unexercised.
- **The Low German glosses are a style question, not a correctness question.** [O]
  - "Aaft, also Obst" is correct and checked. A High German "also" inside Plattdeutsch narration is a register break
    some listeners will hear.
  - Open for the owner.
- **The ADR's context had an untested claim.** [F] The asides claim was corrected by an addendum. The decision
  stands; its weight moved to glosses and directions.

## 4. Quality risks worth remembering

- **Inserted words are invisible to captions and to the word picker.** [F by code; effect H]
  - `_to_displayed` matches the shown words to the aligned reading. "eine" in "Itsche, eine Kröte" has no shown
    word.
  - Captions are right: they show the text. But a short that ends at "Itsche" searches the gap up to "Kröte" and
    may keep "eine".
  - A left-out direction ("(lacht)") is shown in captions with an estimated time and is never heard.
- **Number readings that reorder words fail every strict check.** [F] "15:12" → "fünfzehn Uhr zwölf" becomes a
  replace plus an insert. `brackets.check` rejects it, and `words._norm` cannot map it, so those caption words are
  estimated.
- **Punctuation is a prosody control channel.** [F for "(", O for "," and "–"]
  - Every reading form that adds commas or dashes lengthens a passage by pauses the natural-timing montage does not
    see as intended.
  - The reading layer and ADR-0017 timing touch here. Nothing measures the effect yet.
- **Five equivalence implementations will drift.** [H]
  - `words._norm` keeps apostrophes (a defect already found once: moments harvest, item 7).
  - `screen.words` folds hyphens and spellings; `brackets._tokens` does neither.
  - A sixth comparison should be the trigger to unify them, not a reason to build a framework now.
- **Proposals live on segments.** [F] `bracket_proposal` is stored in the part, so it travels into versions
  (ADR-0014). That is harmless and small, but it is document state that is not a decision.

## 5. Opportunities this revealed

- **Reading prep as one surface.** [I, grounded in sections 1.2-1.4]
  - A professional narrator marks up the text before recording: pronunciations, numbers, abbreviations, asides,
    glosses, foreign words, page furniture.
  - The Creator has all the pieces but shows them in four places: *Read as* per passage, the director's `say`
    invisible except as "read as", the *Brackets* panel, and the book import's repair list.
  - One per-chapter list of every place where speech will differ from text, with its reason and who decided, would
    make that preparation reviewable in minutes.
  - It extends the text-QA idea of the books harvest (4.4) from "will a reader stumble" to "here is how it will be
    read".
- **Work-level reading decisions.** [I/H]
  - "S-Bahn → Ess Bahn", "Mr → Mister" and "VR → Vau Er" are decisions about a word in a work, not about a passage.
  - One rule, offered to every produced passage that contains the word (the section 1.7 pattern), would have
    corrected the duplicate chapter too.
  - Evidence: the director already repeats the same respelling per passage ("VR" twice), and the one author fix
    stayed local.
  - Value to the owner is a hypothesis until it recurs.
- **Text functions as delivery.** [H]
  - The assistant classifies what a piece of text *does* (an aside, an explanation, a quotation, a direction)
    reliably on this sample.
  - Delivery could follow: an aside slightly lower and quicker, as human narrators do.
  - The Creator already has beats (directions for stretches inside a passage), so this needs no new structure. It
    needs evidence that the engine renders a beat change inside a sentence cleanly.
- **The screen's ASR already finds reading problems.** [O]
  - "Itschen" was transcribed "Itchen", and the gloss as "Itsche, Kröte".
  - A per-chapter list of words whose transcript differs from the reading is a cheap detector of mispronounced
    names and old words, the raw material for work-level reading decisions.
  - The data exists in every take (`transcript`). Nothing reads it for this purpose.
- **Agents can prepare a reading.** [F for the route] `POST parts/<p>/brackets` is the same operation the panel
  uses. A reading-prep list would be equally agent-callable, which fits "agent-native" without a second
  implementation.

## 6. Deliberately left untouched

- No generic reading-layer framework, rule engine or lexicon store. First get evidence: the owner's verdict on bracket
  readings, and whether reading fixes recur across passages.
- `spoken_text` defaults stay as they are. Changing them would outdate every take that went through them.
- Captions keep showing the written text (accessibility, fidelity). The reading never replaces it.
- No automatic application to produced passages: offers only.
- The `say` path's loose check and raw storage stay until a heard case shows harm. The data above says where to look
  (the 7 forms with quote marks or capitals).
- No unification of the five equivalence normalisations before a sixth appears or a mismatch bug is found.

## 7. Where the items went

- LEARNINGS L-2026-12-78: a correction (the model already paused at brackets) with the measurements.
- LEARNINGS L-2026-12-79: reading forms in practice and the cleanup bypass.
- ADR-0020: an addendum, so the decision's weight is on glosses and directions.
- HANDSOFF: the open decisions (count asides or not; Low German glosses) and the risks.
