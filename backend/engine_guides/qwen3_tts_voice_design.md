---
id: qwen3-tts-voice-design
title: Writing Qwen3-TTS VoiceDesign descriptions
engine: qwen_voice_design
purpose: voice_design
models: Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign
package: qwen-tts 0.1.1
checked: 2026-11-14
evidence: LEARNINGS L-2026-11-10, L-2026-11-11; Alibaba Model Studio voice-design guide; QwenLM discussions #230, issue #134
---
# Qwen3-TTS VoiceDesign: how to describe a voice

The model invents a new speaker from a natural-language description (`instruct`)
while speaking `text`. Every call samples a new person, even with the same
description: generate several takes and keep the best.

## Write the description like this
- **Language: English**, even when the voice speaks German or another language.
  A German description of an old man produced a high-pitched (~182 Hz),
  inconsistent voice where the English one gave ~91 Hz (LEARNINGS L-2026-11-10).
- **Order:** who speaks → acoustic qualities → delivery → personality/use case.
  1. identity: gender, age band in words *and* a number ("a man in his late
     sixties, about 68"), native language ("native German speaker").
  2. acoustics: pitch/register, timbre and texture (deep, resonant, husky,
     gravelly, breathy, nasal, thin, bright, warm, raspy), loudness.
  3. delivery: pace, rhythm, pauses, articulation, energy, emotion.
  4. personality / context: curious, dry, authoritative; documentary,
     audiobook, podcast host, character.
- **Concrete physical words beat vague praise.** "slightly hoarse, low and
  slow, with audible breaths" beats "nice mature voice".
- Combine several dimensions; "male voice" alone yields a generic speaker.
- Avoid contradictions (high-pitched *and* deep bass) and stacked synonyms.
- **Prefer detailed descriptions (about 40–150 words).** In listening tests
  an ~870-character description sounded best, ~200 characters good, and a
  one-line description produced an exaggerated pitch range. Every sentence
  should add a distinct, audible attribute, never a contradiction.
- Never ask to imitate a real person.

## Known model limits
- **Age:** "a man in his sixties" sounds barely different from "in his
  forties" (listening: "too young"). Name age-related acoustics explicitly — thinner or rougher
  timbre, less breath support, slower tempo, slight tremor, lower energy.
  Measured: a strong description (about 85, frail, quavering, slow) slowed
  speech consistently (7.5–11 chars/s vs ~14); a moderate one (68, slightly
  rough) only in some takes. Design several takes and pick by ear; very frail
  voices lose some intelligibility (LEARNINGS L-2026-11-10).
- **Accents and dialects:** only Chinese dialects are trained, yet German
  dialect works when **both** hold: the *script* is written in dialect
  ("Servus", "a bisserl", "ned", "i hob") **and** the description names the
  regional accent. Listening: a detailed English description or a German
  description, each with a Bavarian script, gave a very convincing dialect; a
  Bavarian script without the accent in the description sounded slightly
  English; a Bavarian description with a standard-German script was not
  Bavarian at all. Dialect is the one case where a German description is fine.
- **Variety:** takes for one description share its core traits; to explore,
  vary the description itself (age, temperament, texture, context), not just
  the seed.
- No inline tags: `[laughs]`, `<sigh>` or SSML are read aloud or dropped.

## Audition scripts (text)
- The text shapes the delivery as much as the description. Give the voice
  something characterful to say that matches its personality (a dry remark
  for a dry voice, a discovery for a curious one, a turn of emotion for an
  expressive one).
- Write for speaking: natural sentences, contractions, a question, a pause
  via punctuation. Write numbers out. Avoid lists, brackets and stage
  directions.
- German lines shorter than ~80 characters are unreliable; keep auditions
  around 20–25 seconds (≈260–330 German characters at normal pace, fewer for
  slow voices) and never above 30 seconds, because a kept take becomes the
  saved voice's reference recording.

## Example
"A man in his late sixties from Upper Bavaria, native German speaker with a
noticeable Bavarian accent. Low, slightly gravelly voice with a warm
chesty resonance, a little breathy. Slow, relaxed rhythm with long pauses,
dry humor, never in a hurry."
