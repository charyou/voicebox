---
id: voicebox-workflows
title: Voicebox agent playbook - end-to-end workflows over MCP
engine: voicebox
purpose: workflows
models: Qwen/Qwen3-TTS-12Hz-1.7B-Base, Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice, Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign
package: qwen-tts 0.1.1
checked: 2026-11-23
evidence: LEARNINGS L-2026-11-09, -18, -21, -23, -25, -27..-31; ADR-0005, ADR-0007; tools/studio/LAB.md
---
# Voicebox over MCP: what you can do and how

Voicebox is a local voice **production** server, not only text-to-speech. Over
MCP you can design new voices from a description, keep one as a reusable voice,
speak with it faithfully or with a delivery direction, transform voices (older,
blends, relatives, newly sampled speakers) and check takes automatically.

Rules that apply everywhere:

- Tools are registered as `voicebox.<name>`; some clients show `voicebox_<name>`.
- `voicebox.list_takes` finds earlier takes (ids) of a voice or draft.

- Voice **descriptions** and delivery **directions** are written in **English**,
  even for German speech. The spoken `text` is in the target `language`
  (`de`, `en`, ...).
- Rendering is asynchronous. Every render tool returns `generation_ids`; call
  `voicebox.generation_status(generation_id, wait_seconds=60)` until `status` is
  `completed` or `failed`. A batch of 4 takes of ~20 s typically needs 20-60 s,
  plus 10-30 s when a model has to be loaded first.
- You cannot hear. Check takes with `voicebox.voice_analysis` (gender side,
  identity to the source) and `voicebox.transcribe(generation_id=...)` (words).
  These are automated estimates, never a listening judgement - tell the user
  which takes still need their ears.
- At most 4 takes per render call (one GPU batch). Audition scripts for a voice
  that may be kept: 20-25 s (roughly 230-340 German characters).
- `voicebox.speak` plays on the user's speakers and stores the take in History.

## Engines (pass as `engine`)

| `engine` | Use for | Maturity |
|---|---|---|
| `qwen` | faithful rendering of a saved (cloned) voice; ignores `instruct` | stable |
| `qwen_custom_voice` | saved voice or built-in speaker **with** a delivery direction (`instruct`); voice recipes | beta ("Directed") |
| `qwen_voice_design` | a new speaker from a description; with a recipe: "same person, but ..." (identity anchor) | stable / anchored = experimental |
| `qwen_hybrid` | one merged model that designs from a description **and** directs recipe voices | experimental |

`voicebox.capabilities` lists what is installed and loaded right now.

## 1. Design a voice and keep it

```json
voicebox.voice_guide {"purpose": "voice_design"}
voicebox.design_voices {"language": "de", "takes": [
  {"instruct": "A man of about 70 from Upper Bavaria, native German speaker with a strong Bavarian accent. Aged voice: thinner, slightly rough and gravelly, less breath support, slow tempo, warm and good-humoured.",
   "text": "Servus, griaß di! Hock di her, i hob grad a bisserl Zeit. Woaßt, in dera Wirtschaft is scho mei Großvater hinterm Tresen g'standn, und i mog koan Tag davo missn. Heit gibt's an frischen Schweinsbraten mit Knödl, und wennst mogst, a Hoibe dazua. Lass da ruhig Zeit, bei uns pressiert nix."},
  {"instruct": "...variant 2...", "text": "..."}]}
voicebox.generation_status {"generation_id": "<id>", "wait_seconds": 90}
voicebox.voice_analysis {"generation_id": "<id>"}
voicebox.transcribe {"generation_id": "<id>", "language": "de"}
voicebox.keep_voice {"generation_id": "<best id>", "name": "Wirt Sepp", "description": "Elderly Bavarian innkeeper"}
```

Every design take is a **different speaker**, also for identical descriptions.
Vary the description between takes for range, or repeat it for alternatives.
Dialect comes from the *script* (write the dialect) plus naming the accent in
the description. Age needs acoustic words (thin, rough, tremor, slow), not just
a number. Reject takes whose `voice_analysis.gender.flip_suspected` is true.
`keep_voice` turns the take's exact audio and text into a saved voice.

## 2. Speak with a saved voice, faithfully or directed

```json
voicebox.speak {"profile": "Wirt Sepp", "language": "de", "text": "Heit gibt's an Schweinsbraten."}
voicebox.speak {"profile": "Wirt Sepp", "language": "de", "engine": "qwen_custom_voice",
                "text": "Jetzt reicht's mir aber!", "instruct": "Angry and loud, sharp, tense and forceful."}
```

Without `engine` the voice is rendered faithfully from its reference (`qwen`,
no direction). A direction needs `engine: "qwen_custom_voice"` ("directed
clone"). Reliable: angry, joyful, sad, calm, pace. Whispering is hit and miss
(measured 2026-11-23: real voiceless whispering in roughly 1 of 20 takes);
render several takes with `lab_takes` and let the user choose, or say so.
Strong directions (sad, whisper) can pull a voice away from its identity.

## 3. Voice Lab: transform and combine voices (`voicebox.lab_takes`)

A take's speaker is a **recipe**. Sources may be a take (`generation_id`), a
saved voice (`profile_id` from `voicebox.list_profiles`) or a built-in speaker
(`preset`: ryan, aiden, serena, vivian, uncle_fu, dylan, eric, ono_anna, sohee).

| Goal | `speaker` recipe | Engine |
|---|---|---|
| Same voice, new delivery | `{"sources":[{"profile_id":"<id>"}]}` + `instruct` | `qwen_custom_voice` |
| Older / younger | `{"sources":[{"generation_id":"<id>"}],"moves":{"age":1.0}}` | `qwen_custom_voice` |
| More female / male | `... "moves":{"gender":1.0}` (positive = female side) | `qwen_custom_voice` |
| Halfway between two voices | `{"sources":[{"profile_id":"A","weight":1},{"profile_id":"B","weight":1}]}` | `qwen_custom_voice` |
| A relative of a voice | `{"sample":{"seed":7,"spread":1.5,"around":{"profile_id":"<id>"}}}` | `qwen_custom_voice` |
| A brand-new speaker | `{"sample":{"seed":7,"spread":1.0,"gender":"f"}}` | `qwen_custom_voice` |
| "Same person, but ..." by description | `{"sources":[{"generation_id":"<id>"}]}` + `instruct`: "The same voice, but much older: about 80, thinner, slower, slightly trembling." | `qwen_voice_design` or `qwen_hybrid` |

Units: `moves` are in steps of one typical group difference (range -3..3;
`age: 1.0` is roughly "middle-aged to old", so "20 years older" is about +1).
`spread` is in standard deviations: below 0.9 a relative renders like its
source, 1.0-2.0 gives distinct relatives, above 2.5 gender may flip.

```json
voicebox.lab_takes {"engine": "qwen_custom_voice", "language": "de", "brief": "Wirt Sepp, variations",
  "takes": [
    {"text": "Servus beinand, schee dass do seids.", "speaker": {"sources": [{"profile_id": "<sepp id>"}], "moves": {"age": 1.0}}},
    {"text": "Servus beinand, schee dass do seids.", "speaker": {"sample": {"seed": 3, "spread": 1.5, "around": {"profile_id": "<sepp id>"}}}}]}
```

`brief` names a new draft that collects the takes (or pass `draft_profile_id`
from an earlier call to continue it). Keep a good take with `keep_voice`.
A rendered take re-encodes to about 0.6-0.8 similarity of its recipe vector;
that is the engine's normal, not a failure (`voice_analysis.identity`).

## 4. One engine for design and direction (`qwen_hybrid`, experimental)

The Hybrid engine is CustomVoice merged 30 % toward VoiceDesign. It keeps one
4 GB model resident instead of two and avoids model loads (about 10 s each).
A design -> direct -> design -> direct -> "older" session took 99 s on the
Hybrid and 237 s on VoiceDesign + CustomVoice on the reference machine
(2026-11-23, one run each).

```json
voicebox.lab_takes {"engine": "qwen_hybrid", "language": "de", "brief": "Radio host, design + direct in one engine",
  "takes": [{"text": "Guten Morgen, hier ist euer Frühprogramm ...",
             "instruct": "A German man in his forties with a warm, deep baritone voice. Calm, confident, measured pace."}]}
voicebox.lab_takes {"engine": "qwen_hybrid", "language": "de", "draft_profile_id": "<draft from the first call>",
  "takes": [{"text": "Und jetzt: die Nachrichten!", "instruct": "Speak with growing excitement and joy, energetic.",
             "speaker": {"sources": [{"generation_id": "<take id from the first call>"}]}}]}
```

Without `speaker` the `instruct` is a **voice description** (a new speaker);
with `speaker` it is a **delivery direction** or a "same voice, but ..."
description. Automated evidence 2026-11-23 (not listened): designs match the
described gender 12/12, word errors as VoiceDesign; directed identity 0.72 vs
0.74 for CustomVoice; "same voice, but older" keeps identity much better than
VoiceDesign (0.76 vs 0.37). Weaker than CustomVoice under strong directions on
some male voices. Offer it as an experiment and let the user listen.

## 5. Verify a take

```json
voicebox.generation_status {"generation_id": "<id>", "wait_seconds": 60}
voicebox.transcribe {"generation_id": "<id>", "language": "de"}
voicebox.voice_analysis {"generation_id": "<id>"}
```

Compare the transcript with `generation_status.text` (dialect scripts will not
match word for word: Whisper normalises to standard German).
`voice_analysis.gender.side` is the heard side (`f`/`m`), `flip_suspected`
compares it with the description; `identity` lists similarity to the recipe
and its sources.

## 6. Clone a voice from an audio file

```json
voicebox.clone_voice {"name": "Anna", "language": "de", "audio_path": "C:\\samples\\anna.wav",
                      "reference_text": "Exact transcript of the clip."}
```

Loopback callers only. Use 10-30 s of clean, dry speech from one speaker with an
exact transcript (`voicebox.transcribe {"audio_path": ...}` can draft it; have
the user confirm). Only clone voices the user has the right to use.

## Not available over MCP (Studio only, 2026-11-23)

- Podcast production (multi-speaker jobs, mixing, export): Studio -> Podcast.
  Workaround: one `lab_takes`/`speak` call per line; no mixing.
- Short previews and audio streaming: measured in research (eight 2-second
  previews in about 2 s; first audio after about 0.2 s) but not a served route yet.
- Listening experiments and feedback: Studio -> Research (see tools/studio/LAB.md).
