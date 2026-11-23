---
id: qwen3-tts-hybrid
title: Qwen3-TTS Hybrid (CustomVoice merged toward VoiceDesign) - experimental
engine: qwen_hybrid
purpose: workflows
models: Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice, Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign
package: qwen-tts 0.1.1
checked: 2026-11-23
evidence: LEARNINGS L-2026-11-23, L-2026-11-27; harvest 2026-11-23 session 23; backend/backends/qwen_hybrid_backend.py
---
# Qwen3-TTS Hybrid: one model for design and direction

**Maturity: experimental.** Automated measurements only; no listening verdict
yet. Use it when model switches or VRAM matter, and say so to the user.

## What it is

The CustomVoice weights are interpolated 30 % toward VoiceDesign in memory when
the engine loads (`w = 0.7·CustomVoice + 0.3·VoiceDesign`, CustomVoice speaker
table kept). Nothing is written to disk; both source checkpoints must be
downloaded. `VOICEBOX_HYBRID_MIX` changes the mix (server setting).

## How rows are interpreted

| Row | `instruct` means | Result |
|---|---|---|
| no `speaker` recipe | a **voice description** (English) | a new speaker, like VoiceDesign |
| `speaker` recipe (take, saved voice, blend, sample, moves) | a **delivery direction** or "the same voice, but ..." | that voice with the direction |
| built-in speaker (`preset`) | a delivery direction | the built-in speaker |

Use it through `voicebox.lab_takes` with `engine: "qwen_hybrid"` (see the
`voicebox-workflows` guide, section 4).

## Measured behaviour (2026-11-23, standalone harness, German, n = 2-12 per cell)

- Design from text: described gender 12/12, word error median 0 (max 0.09) -
  on par with VoiceDesign.
- Directed saved voices: identity 0.72 neutral (CustomVoice 0.74); joy, anger
  comparable; under "sad" and "whisper" some male voices lose identity
  (0.14-0.48) where CustomVoice keeps more.
- "Same voice, but much older" on a recipe voice: identity 0.76 (VoiceDesign
  anchor 0.37) while the delivery becomes slower.
- Speed and memory equal to one 1.7B Qwen model (about 4.0 GB loaded). A design
  -> direct -> design -> direct -> "older" session on the server: 99 s and
  4.3 GB with the Hybrid, 237 s and 8.5 GB with VoiceDesign + CustomVoice (one
  run each).
- Whispering: real voiceless whispering appears in a minority of takes.

## When not to use it

- Reference-faithful production renders of a saved voice: use `qwen`.
- When identity under strong emotional directions matters: `qwen_custom_voice`.
