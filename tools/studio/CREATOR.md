# Creator — practical reference

The Creator turns a text or an idea into a finished audio production and keeps every line open for direction
afterwards. Decision record: [ADR-0009](../../docs/adr/0009-creator-work-documents-and-production.md). Export schema:
[`docs/creator/export-format.md`](../../docs/creator/export-format.md). First field report and open questions:
[`docs/harvest/2026-11-25-creator-first-slice.md`](../../docs/harvest/2026-11-25-creator-first-slice.md).

Maturity: **beta** (implemented · technically tested · two real productions run through the UI · not listened to
by the owner yet).

## What a user does

| Situation | Path |
|---|---|
| "Here is a text, voice it." | Creator → *I have a text* → paste → **Produce it**. A work with one part is created; cast, direction and audio follow without further input. |
| "Let me check first." | **Propose first** stops after interpretation and casting. Review *Script* and *Cast & world*, then *Produce*. |
| A book, chapter by chapter | Open the work → *Add a chapter*. Known characters keep their voices and descriptions; new ones are detected, described and cast; what the chapter adds to a known character arrives as a dated note with a quote. |
| An idea | *I have an idea* → premise, length, optional note ("cast Picard with the saved Patrick Stewart voice"). The assistant writes the script; it can be edited or rewritten with a note before or after producing. |
| A recurring show | The work *is* the format: *Cast & world* holds premise, tone, format notes and "what happened so far". *Add an episode* with a one-line premise is enough. |
| A note after production | Select passages (or none: the whole part) → type in the director bar ("not angry, disappointed", "slow escalation, then he shouts", "this is the Hatter"). The plan is shown; *Apply and record* re-renders only its passages; the previous take stays for comparison. |
| Manual control | Click a passage: speaker, feeling, intensity, direction, reading form, pause, split into beats, takes (play, use, another take). |
| Export | *Export* tab: MP3 in one click; WAV, production JSON, subtitles, transcript, raw takes, video on demand. |

## Modules (`tools/studio/creator/`)

| Module | Owns |
|---|---|
| `text.py` | verbatim text → atoms (script lines, quotes, narration, headings, stage directions); coverage check; reading form; language guess |
| `store.py` | files under `data/studio-creator` (works, parts, audio cache, cuts, decision log, jobs); atomic writes, one lock |
| `llm.py` | assistant access: ChatGPT session or an OpenAI-compatible API with a stored key; tolerant JSON with one repair round; call log |
| `director.py` | prompts and validation: `understand`, `direct`, cast, write, revise; evidence and reading-form checks; name matching |
| `document.py` | annotated atoms → segments; cast additions; rendering paths per voice; route + fingerprint → derived state; splits, merges, plans; the part view |
| `voicebox.py` | HTTP client for the server (batches, history, audio, transcription, similarity, design drafts, keep voice) |
| `screen.py` | take measures and verdicts with reasons; ranking |
| `mix.py` | montage: trim, level, gaps, stage-direction pauses, loudness, limiter; cue sheet |
| `production.py` | jobs and flows: write, understand, direct, cast, design voices, produce (render → screen → retake → pick → coherence), cut |
| `exports.py` | MP3/WAV/manifest/SRT/VTT/transcript/takes ZIP; video through `tools/studio/audiogram.py` |
| `service.py` | the operations behind the routes (the same ones the UI uses) |

## Routes (`/studio-control/creator/…`, token-protected loopback companion)

Agents and scripts use the same routes as the UI. Everything that calls the assistant or renders audio returns
`{"job": {...}}`; poll `GET jobs/<id>` until `status` is not `running`.

| Method and path | Does |
|---|---|
| `GET version`, `GET overview` | handshake (features, ffmpeg) · works, assistant state, running jobs |
| `GET/POST assistant` | provider status · settings (`provider`, `models`, `api: {base_url, model, api_key}`) |
| `GET voices` | saved voices usable in a production, with where they are cast |
| `POST create` | `{text | premise, title?, kind?, language?, minutes?, note?, auto}` → new work + part + pipeline job |
| `GET/PATCH/DELETE works/<w>` | the work · title, kind, bible, settings (`speaker_tags`, `pace`, `render`, `disclosure`) · soft delete |
| `POST works/<w>/parts` | add a chapter or episode (same body as `create`) |
| `POST works/<w>/cast` | cast open characters (`characters?`, `note?`, `design?`) |
| `POST/PATCH/DELETE works/<w>/characters[/<c>]` | add · edit (fields, `range`, `voice: {profile_id} | {confirm: true} | null`) · remove |
| `POST works/<w>/characters/<c>/merge` `{into}` | two entries are one person |
| `POST works/<w>/characters/<c>/candidates` · `…/candidates/<gen>/keep` | design two more voice candidates · make one the voice |
| `GET/PATCH/DELETE works/<w>/parts/<p>` | the part with derived states and counts · title, text, scenes, `text_locked` · remove |
| `POST …/parts/<p>/interpret` `{note?}` · `rewrite` `{note}` | interpret again (locked fields and takes of unchanged passages are kept) · write again |
| `POST …/parts/<p>/produce` `{segments?, force?}` | render what is missing or outdated (or retake the given passages), screen, retake failures, mix |
| `POST …/parts/<p>/revise` `{note, segments, scope, apply?}` · `apply` `{plan}` | a note → a plan (job result) · apply a plan and record it |
| `POST …/parts/<p>/segments` `{ids, patch}` · `segments/<s>/split` · `…/merge` | direct edits · beats |
| `POST …/parts/<p>/cut` | mix again (after changing picks or pauses) |
| `GET …/parts/<p>/cuts/<cut|latest>` · `…/files/<name>` | cue sheet + file list · a file (HTTP Range supported) |
| `POST …/parts/<p>/export` `{formats, mp3_kbps?}` · `video` `{format, disclosure?}` | build exports · render a video (job) |
| `GET works/<w>/takes/<generation>.wav` | a take's audio |

## How quality is protected

1. **Words:** the text is never retyped by a model; coverage is checked; every take is transcribed and compared
   (numerals, hyphenation and spelling variants forgiven; very short lines never hard-fail on the recogniser alone).
2. **Defects:** silence, runaways, truncation, holes, sounds the voice added by itself (a laugh before "What?").
3. **Speaker:** similarity to the cast voice, only on takes long enough to measure (≥ 2.5 s); a drifted line is
   sampled again once and the take closest to the speaker wins.
4. **Scene:** a pick far off its voice's usual pace is flagged; levels follow registers (a whisper is mixed quieter,
   a shout louder); pauses follow structure and stage directions.
5. **Ears:** strong deliveries are marked "for your ears" — no measure decides them.

## Known limits (2026-11-25)

- Laughing, crying, real whispering and other events are not producible on demand: the Creator uses the served
  engines only. Scripts written by the assistant avoid them; directions that ask for them are best-effort.
- Production speed is bounded by the served batch path (about 3× the audio length in careful mode on the reference
  machine, dominated by a fixed cost per batch on short lines). *Fast* rendering exists as an experimental setting.
- No word-level timings; captions inside a passage are estimated.
- Voices have no "real person" flag on the server. The caster is told never to use a voice named after a person
  unless the author asks; exports of works with cloned voices show a reminder.
- One user, one companion process: the store has a process lock, not a multi-writer protocol.
- Not yet exposed as MCP tools (the routes are the agent surface today).
