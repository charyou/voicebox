# ADR-0010: Forced frames in the served engine, and expressive events as a Creator method

- **Status:** accepted as **experimental**, 2026-11-25 (implemented · technically tested · run on the real server in
  one Creator part · **not listened**). The standard paths are unchanged when no row asks for an expression.
- **Extends** ADR-0003 (shared Qwen engine core), ADR-0008 (research variants) and ADR-0009 (the Creator; its
  consequence "forced-frame methods are not in the Creator" is superseded by this record).
- **Evidence it builds on:** `LEARNINGS.md` L-2026-11-44 (the speaker sits in residual codebooks 2–7), L-2026-11-45
  (delivery by example), L-2026-11-47/48 (acting by demonstration; selection beats conditioning),
  `docs/harvest/2026-11-25-north-star-production.md` (ideas A and D). First field results: L-2026-11-53.

## Context

Sessions 21–25 found three things the served engines cannot do by instruction and the research harness can do by
controlling acoustic frames: a heard laugh or sob in front of a line, a real voiceless whisper, and a performance
taken over from another voice. All of it lived in `backend/benchmarks/research_lab.py` — a process of its own that
loads its own model. The Creator (ADR-0009) therefore could not produce any of it, and wrote in its limits that
events are "best-effort".

The owner released an experimental integration into the server with three conditions: the working standard path,
existing projects and model weights are protected; no new research round; a usable, tested vertical slice matters
more than mastering every event.

## Decision

1. **One mechanism in the engine: forced frames per row.** `backend/backends/qwen_expression.py` owns it. A row of
   a tensor batch may carry a `RowExpression(codes, books, replay)`:
   - `replay=True` (**performance transfer**): the first `books` codebooks of every frame are taken from `codes`,
     the remaining ones are sampled for the row's own speaker. With `books=2` the delivery (melody, timing, the
     noise of a whisper, a laugh) is the donor's and the voice is the row's (L-2026-11-44).
   - `replay=False` (**event prefix**): the frames of `codes` are played with all codebooks at the start of the
     row, then the row continues freely with its text.
   The context manager `forced_frames(model, control)` patches `talker.generate` (a logits processor for codebook
   0) and `talker.code_predictor.generate` (the residual codebooks) for the duration of one batch and restores
   both in a `finally`. Nothing is patched when no row has an expression. `frame_budget` and `cut_replays` keep
   budgets and lengths right (a replayed row ends with its performance; a prefixed row gets its frames on top).
2. **Where it is allowed.** Only on the vector-conditioned path: engines `qwen_custom_voice` and `qwen_hybrid`
   (`EXPRESSION_ENGINES`), only in `optimization_mode: upstream`, never on MLX (capability
   `expressive_frames`). The faithful in-context engine, the Fast/graph modes and VoiceDesign rows reject an
   expression with a 4xx; scalar generation has no such field. Hybrid design rows may *produce* codes, never
   consume them.
3. **The contract is small and additive** (`voicebox-http/1` stays compatible):
   - `QwenBatchItem.expression`: `{generation_id | asset, books: 1..16 (default 2), mode: "replay" | "prefix",
     max_frames?}` — exactly one source.
   - `QwenBatchRequest.keep_codes`: store the generated codes of every row as `generations/<id>.codes.npy` so a
     later row can replay them. Off by default; nothing is written otherwise.
   - `GET/POST/DELETE /expression/assets`, `GET /expression/codes/{generation_id}`: a small library of heard
     events (`<data dir>/expression-assets`), each with kind, register, gender, language, frames, seconds and the
     voice it came from.
   - Every take made this way records it in `runtime_events` ("Expression (experimental): …").
4. **Assets are data, not weights.** Codes of heard research events are imported by
   `backend/benchmarks/export_expression_assets.py` into the user's data directory. No checkpoint is modified, no
   model is merged, nothing is committed that was generated.
5. **In the Creator an event is a field of the direction, not a new mode.** `direction.event ∈ {whisper, laugh,
   cry}` is set by the director (script asides `NAME (whispering):`, prose that says so), by a note ("whisper
   this"), or by hand in the inspector. `document.route` sends such a passage to the expressive method:
   1. **donor pass** on the Hybrid with kept codes — for a whisper several *designed donors* (a voice described
      for this character and this event; half of them with a lean description that names nothing but the event);
      for a laugh or a sob a *heard event* of the right gender replayed in front of a voice native in the work's
      language (the asset's own voice or a built-in native speaker), or a designed donor when no such asset exists;
   2. **screening of donors** — words, defects, and for a whisper the voiced share: a donor above 0.3 is not a
      whisper and is not transferred;
   3. **transfer pass** — the best donor's first two codebooks replayed on the cast voice, twice;
   4. **take screening** as for every take, plus `not_whispered` (voiced share above 0.4) and an unconditional "for
      your ears" mark — no measure decides whether a laugh is a good laugh.
   Where the server has no expressive method, or no donor qualifies, the passage is rendered as directed speech
   with the event named in the direction, and the take says so (`method: directed-fallback`, reason
   `expressive_unavailable`). A work can switch the method off (`settings.expressive: "off"`).
6. **Extension point.** A new event is: a register name, a description for a designed donor, optionally assets
   with that register, and a screening rule if a measure exists. Nothing else in the Creator knows about events.
   Methods that are not donor-then-transfer (events inside a sentence, stacked references) plug in at the same
   place — `production._render_expressive` — and use the same engine contract.

## Consequences

- The Creator can now ask for whisper, laughter and crying on any designed or cloned cast voice, automatically,
  by note and per retake. It is **experimental**: first measured results (one part, four lines) are a real
  voiceless whisper on one of two voices, a laugh that kept its words on one of two takes, and a "crying" line for
  which no measure exists. See `tools/studio/CREATOR.md` (limits) and the harvest of 2026-11-25 (expressive slice).
- An expressive passage costs about six to eight renders instead of one or two, on the Hybrid, which has to be
  loaded (about 3 minutes for four lines on the reference machine, model load included).
- `qwen_expression.py` reaches into qwen-tts internals (`talker.generate`, `talker.code_predictor.generate`,
  the codebook layout). It is recorded in `COMPATIBILITY-LEDGER.md`; a qwen-tts update can break it without
  touching the standard path, and the 8 tests in `backend/tests/test_qwen_expression.py` run against fakes, not
  against the real model.
- Kept codes and assets are small NumPy files in the data directory. Codes of a take are deleted with nothing yet:
  a clean-up with the generation is open.
- Built-in preset speakers are still not usable as cast voices for an event (the route excludes them); the
  research harness remains the place for experiments (`research_lab.py` is unchanged).

## Alternatives considered

- **Keep it in the research harness and call that from the Creator.** A second model in a second process on one
  GPU; rejected (the serial GPU slot is the server's).
- **A separate "expressive engine".** It would duplicate the vector path for one hook; an expression is a property
  of a row, so it belongs to the row.
- **Event prefix directly on the cast voice.** Works for native voices of the asset's gender; flips or distorts
  others (L-2026-11-43). The donor-then-transfer detour keeps one method for every cast voice.
- **Fine-tuning or steering vectors.** Out of scope by the owner's condition (no new research round, weights
  protected).

## How to maintain this document

Immutable decision record. Supersede it when the mechanism leaves the experimental state, when the contract
changes incompatibly, or when a different method replaces donor-then-transfer in the Creator.
