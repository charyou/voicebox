---
id: qwen3-tts-custom-voice-delivery
title: Directing delivery with Qwen3-TTS CustomVoice
engine: qwen_custom_voice
purpose: delivery
models: Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice
package: qwen-tts 0.1.1
checked: 2026-11-23
evidence: LEARNINGS L-2026-11-09; Qwen3-TTS README; InstructTTSEval (arXiv 2506.16381)
---
# Qwen3-TTS CustomVoice: delivery directions

CustomVoice speaks with a fixed speaker and follows an `instruct` that
directs *how* a line is spoken. In Voicebox the speaker is either a built-in
voice or a saved (cloned) voice ("directed clone": its reference audio is
turned into the speaker vector). The 0.6B model ignores instructions.

## What to put in a direction
- **English**, one or two short sentences, even for German text.
- Emotion and its intensity: "quietly sad, close to tears", "growing
  excitement and joy".
- Prosody: pace (slow, fast), loudness (soft, loud), pitch movement
  (rising, flat), pauses, breathiness, whispering.
- Style or role: "like a late-night radio host", "dry deadpan irony",
  "dramatic trailer narrator".
- An arc is possible within one line: "starts calm, becomes urgent".

## What it does not change
- It does not change *who* speaks. For a different age, gender or accent use
  VoiceDesign or another voice. Strong directions can still pull a cloned
  voice away from its reference identity; prefer moderate wording when
  identity matters.
- No inline tags (`[laughs]`, SSML); they are read aloud or dropped.
- Non-verbal events (sighs, laughter) are unreliable on all current models.

## Reliability (measured on German, LEARNINGS L-2026-11-09)
- Works on built-in and cloned voices: angry/loud (+37 to +61 Hz pitch,
  faster), joyful/excited (higher, wider pitch, louder), sad and dry/ironic
  (flatter intonation).
- Whispering works on built-in speakers (about −10 dB) but is **unreliable on
  cloned voices**: most takes are only quieter or breathier, and real voiceless
  whispering appeared in roughly 1 of 20 takes (measured 2026-11-23, 12 voices,
  L-2026-11-29). Do not rely on it for directed clones; render several takes
  and let the user choose, or say that it may fail.
- German-language directions barely act on cloned voices; always write the
  direction in English.
- Strong directions move a cloned voice further from its reference identity
  than neutral rendering; moderate wording keeps it recognisable.
- Directions cannot remove a built-in speaker's accent. Asking the English
  speakers (Aiden, Ryan) to sound like native German speakers at best made
  them over-articulated, phonetic detail left an English tinge, and a German
  direction was worse (listening, LEARNINGS L-2026-11-19). For native German,
  use a German cloned or designed voice.
- Subtle attitudes (irony, sarcasm) depend on the text carrying the attitude
  too: write the line so it already sounds ironic.

## Text matters
The model reads emotion from the words as well as from the direction. A line
that contradicts its direction (a cheerful text with "speak sadly") gives a
weaker, mixed result. Punctuation shapes delivery: "…" for hesitation, "!" for
energy, short sentences for tension.
