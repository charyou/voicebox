# ADR-0005: One voice identity, several renderings (faithful and directed clones)

- **Status:** accepted, 2026-11-14
- **Extends:** ADR-0002 (design, then clone), ADR-0003 (one Qwen core)

## Context

A saved (cloned) voice rendered with Qwen Base ICL reproduces its reference
closely but has no delivery control: emotion, pace and style come from the
reference recording. Qwen3-TTS CustomVoice follows natural-language delivery
directions but speaks only nine built-in speakers through its public API.

Both checkpoints condition the Talker on one speaker vector at the same place
in the codec prefill. Base computes it with an ECAPA speaker encoder from
reference audio; CustomVoice looks up a row of its codec embedding table. The
internal `generate` already accepts an external vector for any checkpoint
(`voice_clone_prompt`, `x_vector_only_mode`). A. Ronacher (2026-10-29) showed
in English that a Base x-vector injected into CustomVoice keeps a recognisable
identity and follows instructions. We reproduced it on ROCm in German
(`LEARNINGS.md` L-2026-11-09).

## Decision

1. **Identity stays the profile.** A cloned profile is rendered either
   **faithfully** (engine `qwen`, ICL with audio + transcript; default) or
   **directed** (engine `qwen_custom_voice`; the reference audio becomes the
   speaker vector, `instruct` directs delivery). No duplicate profiles, no new
   profile type: delivery mode is a per-generation choice of engine.
2. The speaker vector comes from a standalone Base speaker encoder
   (`qwen_speaker.QwenSpeakerEncoder`, only `speaker_encoder.*` tensors,
   same-size Base checkpoint) and is cached per reference file. No full Base
   model is loaded for it.
3. Built-in CustomVoice speakers are the same kind of vector (their table
   row), so batches may mix built-in and cloned speakers; Chinese dialect
   speakers keep the upstream call so their dialect tag is preserved.
4. Faithful stays the default everywhere. Directed is labelled experimental in
   Studio until blind listening qualifies identity retention; the server
   advertises it as `expressive_clone`.
5. Blended or otherwise synthetic vectors are not stored as profiles. A
   synthetic voice becomes durable the same way a design does: render a take
   and keep it with `POST /profiles/from-generation` (ADR-0002).

## Consequences

- Create, Batch, Podcast and MCP can direct any saved voice by choosing
  `qwen_custom_voice` plus an `instruct`; the CustomVoice backend inherits the
  optimized Qwen core (batching, modes, telemetry, runaway guard).
- Directed renderings lose what only ICL carries (recording character, exact
  rhythm/accent of the reference); the measured similarity gap is recorded in
  LEARNINGS, not hidden.
- The private qwen-tts helpers involved are version-guarded and listed in
  `COMPATIBILITY-LEDGER.md`; a public speaker-vector argument upstream would
  remove them.

## How to maintain this document

Immutable decision record. Supersede if directed rendering becomes the
default, if profiles start storing synthetic vectors, or if another engine
provides delivery control for cloned voices.
