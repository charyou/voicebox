# ADR-0002: VoiceDesign as "design, then clone" on existing profiles

- **Status:** accepted, 2026-11-13

## Context

Qwen3-TTS VoiceDesign (`Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign`, 1.7B only)
synthesizes speech from `text` + a natural-language `instruct`. It takes no
reference audio and **samples a new speaker on every call**: the same brief with
another seed or text is a different person. A user, however, wants a *stable*
voice they can reuse in Create, Batch, Podcast and MCP.

Qwen documents "Voice Design then Clone": generate a reference with
VoiceDesign, then build a Base clone prompt from that audio + its text.

The upstream schema already reserved `voice_type="designed"` and
`design_prompt` on profiles, but had no engine behind it.

## Decision

1. **Designed profile = brief (draft), not identity.** A `designed` profile
   holds the editable description. It renders only with a design engine
   (`DESIGN_ENGINES = {qwen_voice_design}`); every take records the exact brief
   it used in `generations.instruct`, so editing the brief never rewrites
   history.
2. **Takes are ordinary generations** (queue, history, seeds, telemetry). Takes
   are never chunked — each chunk would be a different speaker — and are
   limited to 1,000 characters (Studio uses ≤350 so a take fits the 2–30 s
   reference window).
3. **Keeping a take creates an ordinary cloned profile** via the generic
   `POST /profiles/from-generation`: the exact waveform becomes the reference
   sample, the exact synthesized text its transcript (no ASR), the untouched
   original is copied beside the profile, and `profiles.origin` (JSON) records
   kind, brief, seed, engine/model, source generation/profile, sample ID and
   time. The operation is all-or-nothing.
4. **Downstream needs no special casing.** A saved voice is a Base clone, so
   Create, tensor-batched Batch/Podcast, prepared-voice caching and MCP work
   unchanged. No second profile store, no second model server.
5. **Verify before keeping.** Because the take text becomes the reference
   transcript, Studio transcribes the take (Whisper) and requires an explicit
   "Save anyway" when the take skips or changes words.

## Consequences

- What carries over to the clone: timbre, accent, pace and speaking style of
  the kept take. What does not: instruct-driven emotion per line (Base has no
  instruct). Re-designing per line would change the speaker.
- `from-generation` is generic (any completed take can become a voice), which
  makes it an upstream candidate independent of VoiceDesign.
- MLX builds do not advertise `voice_design` (the engine uses the PyTorch
  `qwen-tts` package).

## How to maintain this document

Immutable decision record. Supersede with a new ADR if the identity model
changes (for example a future native speaker-embedding export from
VoiceDesign). Measurements live in `LEARNINGS.md`.
