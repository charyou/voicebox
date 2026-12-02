# ADR-0020: Round brackets read aloud - what each bracket is decides how its passage is read

- **Status:** accepted 2026-12-02 (implemented · technically tested · used in the dev Studio on a copy of
  *Weihnachtslied*, with the real assistant on three passages · **not listened to by the owner yet**).
- **Builds on** ADR-0009 (whether a take is current is derived from what it was rendered from), ADR-0011 (the text is
  never retyped by a model; changes are checked against the words), ADR-0018 (books: every repair is listed for the
  author). **Changes nothing** in the text, subtitles, transcripts or exports: they keep every bracket.

## Context

A listener cannot hear a bracket. The speech model was given prose brackets as written, so "er sah eine große, dicke
Itsche (Kröte) sitzen" became "Itsche Kröte" and a narrator's aside ran on without a pause. The owner noticed it while
making a short from Grimm's tales and asked whether brackets should go through the director or through rules, and
whether it is only about one- and two-word glosses.

Evidence from the owner's works (2026-12-02, script labels excluded): 40 brackets in running text - 17 of one or two
words, 16 of three to eight, 7 longer. They do different jobs:
- glosses of old and dialect words, mostly in *Kinder- und Hausmärchen* ("Itsche (Kröte)", "Placken (wie man die
  Güter nannte)", "Aaft (Obst)" in Low German narration);
- the narrator's asides, mostly Dickens and Alice ("Haferschleim (Scrooge hatte den Schnupfen) auf dem Feuer");
- a quoted word ("a new word (‘Shan’t!’)");
- stage directions - in scripts, where atoms already treat them as directions and never read them.
Six produced passages had takes reading their bracket as written.

## Decisions

1. **Kinds, not lengths.** A bracket is a `gloss` (read as an apposition: "die Itsche, eine Kröte,"), an `aside` (its
   words kept, between pauses: "Haferschleim – Scrooge hatte den Schnupfen – auf dem Feuer"), a `quote` (part of the
   sentence, set off by a pause), a `direction` (never read) or `omit` (an editor's note a listener does not need, a
   gloss inside a character's own dialect line whose meaning the context makes clear). Length is no rule: a
   three-word bracket may be a gloss or a joke.
2. **Only the reading form changes** (`seg["spoken"]`, shown in the script as *read as*, editable as *Read as*). The
   text keeps the bracket; so do subtitles, transcripts and exports.
3. **Rules find, the assistant decides, a check guards.** `brackets.find` finds every round bracket of a heard,
   non-script passage. The assistant receives only the passages with brackets (text) and answers per bracket with a
   kind and the whole passage as read. `brackets.check` lets a reading through only when it changes exactly what its
   kinds allow: every word outside the brackets as written and in order; a gloss, an aside and a quote keep their
   words, a gloss may add up to three small words (an article, "also", "that is"); a direction and an omitted note are
   gone; a number may be spelled out. A reading that fails is replaced by the rules' reading with the assistant's
   kinds. Without the assistant the rules classify (`guess`: a quoted word, a known direction, a short gloss right
   after a word, otherwise an aside) and read every kept bracket between pauses.
4. **New passages are read at once; produced passages only get an offer.** After an interpretation, passages with
   brackets and without takes get their reading (`Flows.read_brackets`; the job log says how many and of which kinds).
   A passage that has takes is never changed by itself - its takes were made reading the bracket as written: the
   script shows *Brackets · N read as written*, a panel lists each passage (heard now · proposal · kinds · whether it
   needs a new take), *Ask the assistant* proposes better readings (a job; nothing changes), *Use* takes them. A taken
   reading is the author's (`spoken` locked) and its take is out of date as *Reading changed*.
5. **A reading of the same words survives a new interpretation** (`brackets.kept`): its takes were made from it.

## Consequences

- The owner's produced passages with brackets are visible as offers after a Studio restart and change only when taken.
- A bracket's kind is recorded (`seg.brackets {kinds, by, of}`) and shown; a later reader of the text can see why a
  passage reads as it does.
- Square brackets are unchanged: the reading form drops them as editorial (since ADR-0011's text rules).
- Not decided by evidence yet: whether a gloss inside a character's dialect line should be read as an aside or
  omitted. The assistant chooses per passage; the author sees the choice and can change it.
- Not heard yet: whether the pauses of an aside and the appositions sound natural in the voices the owner uses.

## Addendum (2026-12-02, measured after the decision)

The context above says an aside "ran on without a pause". That was assumed, not measured, and it is wrong. The owner's
existing takes already pause at a bracket: 0.52-0.72 s into it and 0.24-0.54 s out of it, against a median gap between
words of 0.06-0.08 s (five brackets in four passages, cached word alignments; L-2026-12-78). What the listener heard
was the gloss ("Itsche, Kröte"). The decisions stand, but their weight is on glosses (the apposition needs the
assistant) and on directions and omitted notes (never read). Reading an aside between dashes probably sounds like the
bracket did; offering produced asides a new take is likely of little value (harvest
`docs/harvest/2026-12-02-reading-interpretation.md`, section 3).
