---
id: qwen3-tts-cloning
title: Clone references for Qwen3-TTS Base and directed clones
engine: qwen
purpose: cloning
models: Qwen/Qwen3-TTS-12Hz-1.7B-Base, Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice
package: qwen-tts 0.1.1
checked: 2026-11-14
evidence: LEARNINGS L-2026-11-09; Qwen3-TTS README; Alibaba cloning guide (10–20 s recommended)
---
# Qwen3-TTS cloning references

Voicebox can render a saved voice two ways:

| Mode | Engine | Uses | Strength |
|---|---|---|---|
| Faithful | Qwen Base (ICL) | reference audio **and** its exact transcript | closest to the reference: timbre, accent, rhythm, recording character |
| Directed | Qwen CustomVoice | one speaker vector from the reference audio | accepts delivery directions (emotion, pace, style); identity is approximate |

## A good reference
- One speaker, no music or overlapping voices, little room echo.
- 10–20 seconds is ideal; 2 s is the minimum, 30 s the practical maximum.
  Faithful mode decodes the reference with every generation, so longer
  references make every later generation slower.
- The transcript must match the audio word for word (Faithful mode). A
  transcript that skips words weakens the clone; Studio verifies kept takes
  with speech recognition.
- The reference's delivery carries over in Faithful mode: a calm reference
  gives a calm voice. Record (or design) the reference in the style you want
  most often. Use Directed mode for other emotions.
- Cross-language: a voice keeps some accent of its reference language.

## Designed voices
A VoiceDesign take kept with "Keep this voice" becomes a reference like any
recording. Its audition text should therefore show a representative,
natural delivery for the voice's main use, rather than an extreme emotion.
