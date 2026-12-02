# Creator — practical reference

The Creator turns a text or an idea into a finished audio production and keeps every line open for direction
afterwards. Decision records: [ADR-0009](../../docs/adr/0009-creator-work-documents-and-production.md) (the Creator),
[ADR-0010](../../docs/adr/0010-forced-frames-and-expressive-events.md) (whisper, laugh, crying),
[ADR-0011](../../docs/adr/0011-creator-telling-intake-timing-music.md) (telling, untidy imports, dialogue timing,
music), [ADR-0012](../../docs/adr/0012-creator-music-sections-and-themes.md) (music as sections and themes),
[ADR-0015](../../docs/adr/0015-played-dialogue-word-anchored-timing.md) (interruptions in full flow, held moments),
[ADR-0017](../../docs/adr/0017-creator-natural-timing.md) (natural timing),
[ADR-0016](../../docs/adr/0016-creator-sound-direction.md) (sound direction: places, sounds, silence),
[ADR-0019](../../docs/adr/0019-creator-moments-and-shorts.md) (moments and shorts: teasers from finished mixes),
[ADR-0014](../../docs/adr/0014-creator-history-versions-undo-restore.md) (versions, undo, selective restore, duplicates; reference
[`docs/creator/versions.md`](../../docs/creator/versions.md)). Export schema:
[`docs/creator/export-format.md`](../../docs/creator/export-format.md). Field reports and open questions:
[first slice](../../docs/harvest/2026-11-25-creator-first-slice.md),
[expressive slice and product harvest](../../docs/harvest/2026-11-25-creator-expressive-and-product-harvest.md).

Maturity: **beta** (implemented · technically tested · two real productions run through the UI · not listened to
by the owner yet). Whisper, laugh and crying are **experimental** (implemented · technically tested · one real part
of four lines, run three times · **heard by the owner once: "outstanding"**, one overall statement, no verdict per
take). Retrospective and bets: [`…creator-retrospective-and-bets.md`](../../docs/harvest/2026-11-25-creator-retrospective-and-bets.md).

## What a user does

| Situation | Path |
|---|---|
| "Here is a text, voice it." | Creator → *I have a text* → paste → **Produce it**. A work with one part is created; cast, direction and audio follow without further input. |
| "Let me check first." | **Propose first** stops after interpretation and casting. Review *Script* and *Cast & world*, then *Produce*. |
| A whole book (EPUB, HTML, Markdown, text) | Creator → **I have a book** → choose the file. The *Book* tab shows how it was understood: chapters (or tales), what was left out and why (contents, imprint, notes), repaired initial letters to confirm, novel or collection. Nothing is read, cast or recorded until you say so. The **Next step** card leads: *Read the book* (a novel: the people and how they develop, once) → *Prepare* chapter 1 (interpretation, proposed voices for its people, a preview of about a minute) → hear the voices and the preview, change what you want → *Produce the chapter* → *Approve* → the next chapter. A collection: pick any tale and prepare it; every tale has its own cast, one storyteller for all (section *Books*). |
| A book, chapter by chapter, from pasted text | Open the work → *Add a chapter*. Known characters keep their voices and descriptions; new ones are detected, described and cast; what the chapter adds to a known character arrives as a dated note with a quote. |
| Something is read wrongly | Select the passages (or none: the whole chapter) and tell the director: "Mrs. Dursley was not recognised, she says these lines", "this is a thought", "this belongs to the narrator", "read this attribution anyway", "the Hatter always speaks British English", "find another voice for the ghost". It can add characters, change what a passage is and whether it is heard, set accents, propose voices and remember a **standing rule** for the whole book. By hand: inspector → *What it is*, *Heard*, *Voiced by*, *Accent in this line*; *Not heard* in the toolbar lists everything that is in the text but not in the audio, with the reason. |
| An idea | *I have an idea* → premise, length, optional note ("cast Picard with the saved Patrick Stewart voice"). The assistant writes the script; it can be edited or rewritten with a note before or after producing. |
| A recurring show | The work *is* the format: *Cast & world* holds premise, tone, format notes and "what happened so far". *Add an episode* with a one-line premise is enough. |
| A note after production | Select passages (or none: the whole part) → type in the director bar ("not angry, disappointed", "slow escalation, then he shouts", "this is the Hatter"). The plan is shown; *Apply and record* re-renders only its passages; the previous take stays for comparison. |
| Listening | *Listen* in the script toolbar: takes one after the other, each after the end of the passage before it. Say **Good** (G), **Again** (A) or **Wrong feeling** (W, with a note); Space replays, the arrow keys move. *To check* holds what the screen doubts or cannot judge and new takes; *Not heard yet* holds everything without a verdict. At the end one button records the "again" passages once more and turns the notes into direction. |
| Manual control | Click a passage: speaker, feeling, intensity, direction, reading form, pause, split into beats, takes (play, use, another take). |
| Brackets | A listener hears no bracket (ADR-0020). An interpretation reads them for new passages: a gloss as an apposition ("die Itsche, eine Kröte,"), an aside between pauses, a direction left out - in the reading form only; the text keeps them. Passages that already have takes: *Script* → **( ) Brackets · N read as written** → heard now, the proposal, what each bracket is; *Ask the assistant* (text only), *Use* (needs a new take). |
| Listening to the mix while editing | Play the mix in the script: the text follows it until you scroll or select something, then it stays where you are (the chip in the player says who speaks; *Back to playback* follows again). A click never moves the audio. **Double-click**, the context menu, *Play the mix from here* in the inspector or **P** play the real mix (music, sound, timing) from a passage. A preview's passages are marked; *To the preview* finds them. |
| A whisper, a laugh, crying (experimental) | Three ways, all the same field: write it in a script (`MIRA (whispering): Is it on?`), say it in a note ("whisper this", "he laughs first"), or choose *Event* in a passage's inspector. The passage shows a chip; the take list says how each take was made ("performed · a designed donor, transferred"). *Cast & world* → *Whisper, laugh, crying* switches the method off for a work. |
| An untidy paste (PDF, e-book) | Nothing to do: page numbers, running heads, split words, broken lines and speakers written as `ANNA` on its own line, `Anna – …` or `[Anna] …` are tidied before the text is read; no word changes. The part overview (*Imported text*) lists what was uncertain, each with a button to undo it, and *Tidy* takes a note ("speakers are in square brackets"). |
| A story told with life | Nothing to do: the director decides how a part is told (*calm · natural · lively · performed*) and shows it in the part overview; fairy tales and children's stories are told lively. Choose another telling there and *Interpret* again to change it. |
| People who interrupt each other | Nothing to do for scripts with dashes (`ANNA: I only wanted–`): the next line cuts in and the line before is performed as broken off. A note works too ("let them talk over each other here"), and the inspector has *Comes in*: after a pause, right on the last word, over the end, cuts the line before off, at the same time. Each scene has a tempo (relaxed · natural · brisk · heated). |
| Dialogue and narration that are timed naturally | Nothing to do in a new work: every pause is the silence you hear, and its length follows the scene (quick in a quarrel, room after a weighty line, a held moment where the director sets one); a line someone interrupts is recorded in full flow and overlapped. An earlier work: *Cast & world* → *Timing* → **Natural** → *Update the mix* (the same takes; *Classic* brings the earlier timing back). Where an exchange changes gear inside a scene: select the line → *Tempo from here*, or say it in a note. Listening comparison: Research → Listening Lab → *Natürliches Timing*. |
| Music | *Music* tab → *Develop a musical idea*. The director lays the part out in **sections** (what the music does where, and why — or why there is none; the script shows where each starts) and **themes** (the pieces of music, written as a family, each with a prompt for a generator such as Gemini and the length it needs). Generate a theme elsewhere and *Import for this theme*, or import your own tracks; they stay with the work for every episode. *Under the voices*: lower the music while someone speaks (on by default) and the music level as a slider in dB; each theme and each section can be quieter or louder on top of it. Try another layout without losing the sections: *One theme throughout*, *A theme per section*, *As the director proposed*, *No music*. Changing music remixes in seconds; no voice is recorded again. |
| Sound (2026-11-29, not listened to by the owner yet) | *Sound* tab → **Develop the sound**. The director reads the text for what should be heard beside the voices: places (a kitchen, a river), the few single sounds the text names (a telephone, three steps), where it stays dry and why - and proposes how much of it should be heard. Recordings are found by themselves in open libraries and checked; the part is mixed again from the same takes. **Amount of sound** (*Director · Voices only · Subtle · Atmospheric · Cinematic*) turns the same plan up, down or off with one click. *Compare by ear* plays the same mix without its sound design, the voices alone, or the sound or music alone; the player says what the mix contains and, when the mix is older than the plan, what it lacks (music imported after the mix is the usual reason a mix "sounds like voices only"; the places sit far under the voices by design and duck under speech). A note changes the design ("only the quiet room, no single sounds", "the steps should be stronger", "this scene without music, keep the rain"); *Scene by scene* shows every place and sound with its reason and a switch; *Sounds of this work* holds the recordings, their alternatives and your own files. A new production can ask for it from the start (*Let the director add places and sounds…*). |
| Changing things safely | **↶ ↷** (Ctrl+Z) undo one logical step; **Versions** saves, names, pins, restores and deletes whole states; *What differs* → *Bring back* returns one decision (a voice, the music, a passage) and keeps everything done since; the Cast card offers earlier voices. Safety points are made before big changes without asking. Takes are never lost; nothing is rendered again that already exists. |
| Two interpretations, or cleaning up | ⋯ → *Duplicate…* makes an independent work (every take, the current mix, a fresh history); ⋯ → *Delete this work…* and *Remove this episode…* show what goes and keep exported files unless told otherwise. |
| Something is worth hearing again | While the mix plays in *Script*, press **M** (or *Moment* in the player, or the context menu): the passage you just heard is kept as a moment and marked in the text; M again on the next lines takes them in. Selected passages work too. The **Moments** tab lists them (this chapter or the whole book), plays each as it would stand alone, and makes a short of one or several. |
| A teaser, a short, a trailer | *Moments* → ask the director (optional words: "the three funniest moments", "a mysterious teaser without spoilers", "introduce Scrooge"; a length) → **Find moments**. It proposes moments (with why, what to listen for, whether it stands alone, spoiler risk, what is proven by ear) and **ideas for shorts** (one moment, or a montage of stretches from anywhere in the book, with transitions, music, a headline and a post text). *Build this short*, or select moments yourself and *Make a short*, or *Make a short from these passages* in the script. The short opens in place: hear it, reorder clips, leave lines out, start or end inside a line (by word), choose how each clip comes in (hard cut · pause · crossfade · dip · through the music) and the silence between the voices, keep or drop the scene's music and sound, put a theme of the work under it, write the headline and end card; every change is heard again in about a second, nothing is recorded again. Export MP3, WAV, subtitles or a video (9:16, 1:1, 16:9). |
| Export | *Export* tab: MP3 in one click; WAV, production JSON, subtitles, transcript, raw takes, video on demand. With music or sound the mix is stereo and the layers are also kept apart (`voice.wav`, `music.wav`, `sound.wav`). A recording that asks for a credit travels with it: `…_credits.txt` is written beside every export. |

## Modules (`tools/studio/creator/`)

| Module | Owns |
|---|---|
| `text.py` | verbatim text → atoms (script lines, quotes, narration, headings, stage directions); coverage check; reading form; language guess |
| `brackets.py` | round brackets read aloud (ADR-0020): find them, what each is (`gloss` · `aside` · `quote` · `direction` · `omit`), the assistant's prompt, the check that keeps the words, the rules' reading; new passages are read after an interpretation (`Flows.read_brackets`), produced ones get an offer (`Creator.brackets`, `POST works/<w>/parts/<p>/brackets` with `{}` · `{"ask": true}` (a job) · `{"use": [ids]}`) |
| `intake.py` | an untidy paste → a tidy text: diagnosis, recipe of six operations (assistant-written or default), word check per operation, review items |
| `store.py` | files under `data/studio-creator` (works, parts, audio cache, cuts, decision log, jobs); atomic writes, one lock |
| `llm.py` | assistant access: ChatGPT session or an OpenAI-compatible API with a stored key; tolerant JSON with one repair round; call log |
| `director.py` | prompts and validation: `understand`, `direct`, cast, write, revise; evidence and reading-form checks; name matching |
| `document.py` | annotated atoms → segments; cast additions; rendering paths per voice; route + fingerprint → derived state; splits, merges, plans; the part view |
| `voicebox.py` | HTTP client for the server (batches, history, audio, transcription, word alignment, similarity, design drafts, keep voice) |
| `screen.py` | take measures and verdicts with reasons; ranking |
| `mix.py` | montage: trim, level, gaps, stage-direction pauses, scene tempo, entries (latch, overlap, interrupt, together), loudness, limiter; cue sheet |
| `music.py` | tracks of a work, the score of a part (sections, themes, mix; the first cue format is read too), quick layouts, the music director's prompt and generator guide, beds (one per run of sections with the same theme: loop, fades, crossfades, ducking, section levels) and the stereo master |
| `sound.py` | the sound world of a work (`work.sounds`), the soundscape of a part (ambiences, events, tiers), the stance as a filter, the sound director's prompt and the checks of its answer (evidence in the text, ids kept), what plays (`plan`), room in the speech (`pauses`), places in the cut (`placements`), the sound layer (`render`), the cue sheet rows and credits |
| `soundlib.py` | the Studio-wide sound library (`<store>/sounds/`: one file per sound, origin, licence, measures), the technical check of a recording (`measure`), ranking search results by their descriptions (`fit`), the Openverse source (`search`, `fetch`), credit lines |
| `production.py` | jobs and flows: write, understand, direct, cast, design voices, produce (render → screen → retake → pick → coherence), cut; the expressive method (`_render_expressive`, `expressive_donor`) |
| `words.py` | word times: the server's forced alignment of each take (`POST /align`, cached in `works/<w>/words/`, found when something needs words), moved onto a cut's timeline; unsure words estimated and marked (ADR-0013); where the speech sits in a take, where a run-on take's text ends, what a mix is heard to do between lines (ADR-0015) |
| `exports.py` | MP3/WAV/manifest/SRT/VTT/transcript/takes ZIP (word times where aligned); video through `tools/studio/audiogram.py` (`docs/creator/video.md`) |
| `history.py` | versions, undo steps and restore: content-addressed JSON states, aspects and their difference, applying an earlier state with merged takes, safety points, kept mixes (ADR-0014) |
| `service.py` | the operations behind the routes (the same ones the UI uses); every edit records an undo step |
| `books.py` | a book file → pieces in reading order (EPUB table of contents and fragments, HTML headings, text chapter lines) → the shared structure: roles with reasons, inclusion, groups, novel or collection, drop-cap letters restored from the book itself, footnotes kept apart (ADR-0018) |
| `bookwork.py` | reading a book (chapter digests, bringing them together, reconciling with the digests, applying it to the cast), choosing a preview, the stage of a chapter |
| `book_service.py` | the book operations of the service (import, the book view, entries, initials, reading, prepare, preview, approvals, standing rules, voice requests from a note) |
| `steps.py` | the undo-step decorator shared by the service and its book operations |
| `moments.py` | moments (anchors to passages, evidence, previews), the teaser editor's prompts and the checks of its answers, candidates from production facts, shorts as documents, sources (stretches of a mix kept layer by layer), what changed in a clip's chapter, and the montage of a short (ADR-0019) |
| `moment_service.py` | the moment and short operations of the service: marking, finding (a job), ideas, creating, editing and rendering shorts, their own undo, refreshing or keeping recordings, exports and video |

## Routes (`/studio-control/creator/…`, token-protected loopback companion)

Agents and scripts use the same routes as the UI. Everything that calls the assistant or renders audio returns
`{"job": {...}}`; poll `GET jobs/<id>` until `status` is not `running`.

| Method and path | Does |
|---|---|
| `GET version`, `GET overview` | handshake (features, ffmpeg) · works, assistant state, running jobs |
| `GET/POST assistant` | provider status · settings (`provider`, `models`, `api: {base_url, model, api_key}`) |
| `GET voices` | saved voices usable in a production, with where they are cast |
| `GET/PATCH settings` | Studio-wide defaults for every work: `video_line` (the small print in a video; `{date}`, `{work}`, `{part}` are filled in) |
| `POST create` | `{text | premise, title?, kind?, language?, minutes?, note?, auto, sound?}` → new work + part + pipeline job (`sound`: the sound is planned and its recordings found before the voices are recorded) |
| `GET/PATCH/DELETE works/<w>` | the work · title, kind, bible (incl. `sound`: how the work sounds), settings (`speaker_tags`, `pace`, `render`, `disclosure`, `expressive: on|off`, `dialogue: natural|classic`, `sound: off|subtle|atmospheric|cinematic|auto`) · soft delete |
| `POST works/<w>/parts` | add a chapter or episode (same body as `create`) |
| `POST works/<w>/cast` | cast open characters (`characters?`, `note?`, `design?`) |
| `POST/PATCH/DELETE works/<w>/characters[/<c>]` | add · edit (fields, `range`, `voice: {profile_id} | {confirm: true} | null`) · remove |
| `POST works/<w>/characters/<c>/merge` `{into}` | two entries are one person |
| `POST works/<w>/characters/<c>/candidates` · `…/candidates/<gen>/keep` | design two more voice candidates · make one the voice |
| `PUT books?name=&title=&form=&language=` (raw file body) | import a whole book (EPUB, HTML, Markdown, text) as a new work of kind `book`: structure only, nothing interpreted, cast or rendered → `{work_id, work, book}` |
| `GET/PATCH works/<w>/book` | the book with every piece, the stage of every chapter, the people and the standing rules · `form`, `meta` (title, creators, translators, publisher, date, source, edition, rights, notes), `settings` (`cast_review: ask|auto`, `thoughts: character|narrator`, `accent_hold: on|off`), `vision` (`{choose: key}` a proposed staging, `{intention: text}` the author's own, `""` back to the proposal) |
| `PATCH works/<w>/book/entries/<e>` `{include?, role?, title?, merge_next?}` · `POST works/<w>/book/initials` `{initials: {image: letter}}` | include or leave out a piece (a chapter is made or, while nothing was prepared from it, removed), name what it is, join it with the next · correct drop-cap letters (unprepared chapters get the text) |
| `POST works/<w>/book/read` `{parts?, intention?}` | read the novel once (job): chapter digests (kept per part, never sent twice), the people with their arc per chapter, places, motifs, premise, telling, two or three stagings; refused for a collection |
| `POST works/<w>/book/auditions` `{keys?}` | hear the stagings (job): each staging's narrator designed once on the same passage, kept as narrator candidates; nothing changes until one is kept |
| `POST …/parts/<p>/prepare` `{note?, preview?: true, sound?, auto?}` · `POST …/parts/<p>/preview` `{segments?}` · `POST …/parts/<p>/approve` `{approved?: true}` | prepare a chapter (job: tidy, interpret, cast its speakers, optional sound, a preview; `auto` produces it at once) · record and mix about a minute (the director's choice or yours) · approve the chapter as its newest mix sounds (or withdraw) |
| `POST works/<w>/cast/approve` `{part?}` | keep the proposed voices (of one chapter's people, or all) |
| `POST works/<w>/rules` `{text}` · `PATCH/DELETE works/<w>/rules/<r>` · `POST works/<w>/rules/apply` `{parts?}` | standing rules for every chapter · edit, switch, remove · bring chapters interpreted before up to date (job; nothing is recorded) |
| `GET/PATCH/DELETE works/<w>/parts/<p>` | the part with derived states and counts · title, text, scenes, `text_locked` · remove |
| `POST …/parts/<p>/interpret` `{note?}` · `rewrite` `{note}` | interpret again (locked fields and takes of unchanged passages are kept) · write again |
| `POST …/parts/<p>/tidy` `{note?, keep?: [item keys], recipe?}` | tidy the imported text again from `part.source` (job); a changed text marks the part for interpretation |
| `PATCH …/parts/<p>` `{telling}` · `{scenes: [{id, tempo}]}` | the author's telling (`calm`, `natural`, `lively`, `performed`; anything else returns it to the director) · a scene's tempo |
| `PUT works/<w>/music?name=&title=&theme=&part=` (raw file body) · `PATCH/DELETE works/<w>/music/<t>` · `GET …/music/<t>/audio` | import a track (as that theme's track when `theme` and `part` are given) · rename, describe, remove from the library (not while a theme uses it; the file stays for earlier versions) · play |
| `POST …/parts/<p>/score` `{section, patch} | {split: {section, at}} | {merge: section} | {theme, patch} | {add_theme} | {remove_theme} | {mix: {duck, level}} | {quick: one|each|proposed|none} | {score} | {restore: true}` · `POST …/parts/<p>/score/idea` `{note?}` | edit the score without losing its structure · the director's musical idea (job; the previous score is kept for `restore`) |
| `POST …/parts/<p>/sound/idea` `{note?, music?, mode?, scenes?}` | the sound director develops or revises the soundscape, recordings are found for what plays, the part is mixed again (job; `music`: a musical idea first; the previous design is kept). `mode` with an existing design: `revise` (default with a note: everything the answer does not mention stays; an item goes only when the answer lists it in `remove`), `add` (only additions), `scenes` (+ `scenes: [ids]`: only those scenes change), `anew` (default without a note) |
| `POST …/parts/<p>/sound` `{event, patch} | {ambience, patch} | {add_event} | {remove_event} | {add_ambience} | {remove_ambience} | {mix: {ambience_db, events_db, duck}} | {restore: true} | {clear: true}` | edit the soundscape by hand; a name that is not a sound of the work yet becomes one (`created`) |
| `PUT works/<w>/sounds?name=&sound=&kind=` (raw file body) · `PATCH/DELETE works/<w>/sounds/<s>` · `POST …/sounds/<s>/use` `{alternative | asset}` · `POST works/<w>/sounds/find` `{sound?, query?, part?}` | the author's own file as a recording · name, description, search words, seconds, level · another recording (an alternative by position, or a library asset) · look for recordings (job): for what `part` plays and has none, or again for one sound |
| `GET sounds` · `GET sounds/<asset>/audio` · `DELETE sounds/<asset>` | the Studio-wide sound library with origin, licence, check and the works that use each sound · play · remove (refused while a work uses it) |
| `POST …/parts/<p>/produce` `{segments?, force?}` | render what is missing or outdated (or retake the given passages), screen, retake failures, mix |
| `POST …/parts/<p>/revise` `{note, segments, scope, apply?}` · `apply` `{plan}` | a note → a plan (job result) · apply a plan and record it |
| `POST …/parts/<p>/segments` `{ids, patch}` · `segments/<s>/split` · `…/merge` | direct edits (`role: speech|thought|narration|tag` with `speaker`; `speak: true` heard against the attribution rule, `null` back to the rule; `thought_voice: character|narrator|null`; a `direction` patch may set `accent` (`""` none, text an imitation, `null` the character's) and `event: whisper|laugh|cry|null`; `entry: latch|overlap|interrupt|together|beat|null`, `entry_ms`; `tempo: relaxed|natural|brisk|heated|null` — from this line on, until the next mark or the end of the scene) · beats |
| `POST …/parts/<p>/heard` `{verdicts: [{segment, take?, verdict: good|again|wrong|null, note?}], apply?}` | store listening verdicts on takes (default: the pick); `apply` starts one job that records "again" passages once more and applies the notes of "wrong" ones |
| `GET works/<w>/heard` | every verdict of the work with how its take was made, what the screen had said and its measures; counts by method — the data for calibrating the screen |
| `POST …/parts/<p>/cut` | mix again (after changing picks or pauses); the mix it supersedes is replaced when nothing keeps it (no export, no version, no running job) |
| `GET …/parts/<p>/cuts/<cut|latest>` · `…/files/<name>` | cue sheet + file list · a file (HTTP Range supported): an export, `master.wav`, the layers `voice.wav` / `music.wav` / `sound.wav`, or `without-sound.wav` (the same mix without its sound design, made on first request) |
| `GET …/parts/<p>/cuts` | every mix of the part, newest first, with the files exported from each |
| `POST …/parts/<p>/export` `{formats, mp3_kbps?, cut?}` · `video` `{format, cut?, disclosure?}` | build exports · render a video (job; drawn by several processes, cancellable; the light ring by a numba kernel when numba is importable, else numpy, and the job log says which; two processes while voices are being rendered; `VOICEBOX_STUDIO_VIDEO_WORKERS` and `VOICEBOX_STUDIO_VIDEO_STAGE=numpy` override). Both default to the newest cut; `cut` exports an earlier one. The video line is `disclosure`, else the work's `settings.disclosure`, else the Studio-wide `video_line` |
| `GET works/<w>/takes/<generation>.wav` | a take's audio as it is heard by itself (a run-on take ends with its written words) |
| `GET works/<w>/history` · `POST …/history/versions` `{name?, pinned?}` · `PATCH/DELETE …/history/versions/<v>` | versions (newest first, with their mixes and exports) and recent undo steps · save · rename/pin · delete (pinned ones refuse) |
| `GET …/history/versions/<v>/diff` · `POST …/history/restore` `{version | step, aspects?}` | what differs from now, item by item · restore all or the given aspects (a safety version first; one undo step; takes merged; refused with 409 while a job edits the work) |
| `POST …/history/undo` · `POST …/history/redo` · `GET …/history/voices` | undo/redo one logical step · earlier voices per character |
| `GET works/<w>/moments[?part=]` · `GET works/<w>/moments?marks=<part>` | every moment (described: passages, seconds, evidence, where it is heard), the director's ideas, the shorts, the work's short style, which chapters have a mix · the kept moments of one chapter for the script |
| `POST works/<w>/moments` `{part, segments | from, to, skip?, title?, extend?, heard_in?}` · `PATCH/DELETE works/<w>/moments/<m>` `{title?, note?, status: saved|dismissed|proposed, grow: {side, by}, from?, to?, skip?}` · `GET works/<w>/moments/<m>/audio` | keep a moment (`extend` grows one marked a moment ago) · rename, keep a proposal, dismiss it (never proposed again), grow or shrink · hear it as it would stand alone (from the newest mix that has it) |
| `POST works/<w>/moments/find` `{parts?, request?, length?: {min, max}}` · `PATCH works/<w>/moments/ideas/<i>` `{status}` · `PATCH works/<w>/moments/style` `{format?, track?, level?, end_card?, target?}` | the director finds moments and proposes shorts (job; production facts without the assistant) · dismiss an idea · what new shorts start with |
| `POST works/<w>/shorts` `{moments? | idea? | clips: [{part, segments | from, to}], title?}` · `GET/PATCH/DELETE works/<w>/shorts/<s>` | a new short, rendered at once · the short with its clips, their state, the newest render (clips and lines on its timeline, files) · edit and hear it again (`title`, `hook`, `caption`, `end_card`, `format`, `target`, `bed`; `clip` + `patch` (`skip`, `start_word`, `end_word`, `keep_music`, `keep_sound`, `layers_db`, `gain_db`, `lead_s`, `tail_s`, `transition`), `move`, `remove`, `add`, `grow`; `render: false` only saves) · delete (exported renders stay) |
| `POST …/shorts/<s>/render` `{force?}` · `undo` · `redo` · `refresh` `{clips?}` · `keep` `{clips?}` · `duplicate` · `export` `{formats, cut?}` · `video` `{format?}` · `GET …/shorts/<s>/clips/<k>/words` · `GET …/shorts/<s>/cuts/<c|latest>/files/<name>` | render · the short's own undo and redo · take the chapters' new recordings · keep the old ones · a copy to try something else · MP3/WAV/SRT/VTT/transcript/production JSON · a video (job) · the words of a clip's first and last lines (aligned on the way when the server can) · a file of a render |
| `GET works/<w>/inventory[?part=]` · `POST works/<w>/duplicate` `{title?, parts?}` | what a work or episode holds on disk · an independent copy (hard links where possible) |
| `DELETE works/<w>?purge=1&exports=keep|delete` · `DELETE …/parts/<p>?purge=1&exports=…&versions=0|1` · `DELETE …/cuts/<c>/files/<name>` | delete a work for good · remove an episode with its mixes (takes stay while versions hold it unless `versions=1`) · delete one export. Without `purge` the old soft delete |

## How quality is protected

1. **Words:** the text is never retyped by a model; coverage is checked; every take is transcribed and compared
   (numerals, hyphenation and spelling variants forgiven; very short lines never hard-fail on the recogniser alone).
2. **Defects:** silence, runaways, truncation, holes, sounds the voice added by itself (a laugh before "What?").
3. **Speaker:** similarity to the cast voice, only on takes long enough to measure (≥ 2.5 s); a drifted line is
   sampled again once and the take closest to the speaker wins.
4. **Scene:** a pick far off its voice's usual pace is flagged; levels follow registers (a whisper is mixed quieter,
   a shout louder); pauses follow structure and stage directions.
5. **Ears:** strong deliveries are marked "for your ears" — no measure decides them.
6. **Verdicts:** what the user hears is stored on the take (`heard: {verdict, note, at}`) and in the decision log
   (`take.heard`, with the method, the donor, the screen's level and reasons). *Good* outranks the screen and
   clears the flag; a take heard as *again* or *wrong* is never proposed again by itself. Only 6 % of picks carried
   a flag in the first productions (L-2026-11-55): the absence of a flag is not a quality statement, which is why
   the queue has a *Not heard yet* round.

## Whisper, laugh, crying (experimental)

A passage whose direction carries an `event` is not spoken by instruction — the served engines cannot do that —
but **performed by a donor and taken over by the cast voice** (ADR-0010):

1. *Donors* (Hybrid engine, codes kept). A whisper: four voices designed on the spot for this character and this
   event, two of them described by nothing but the event. A laugh or a sob: a heard event from the server's asset
   library (`GET /expression/assets`), about 1.7 s long and of the character's gender, replayed in front of a voice
   that is native in the work's language; a designed donor when no such asset exists.
2. *Donor check.* Words and defects as for any take; a whisper donor whose voiced share is above 0.3 is not a
   whisper and is not used. If no new donor qualifies, the donor of an earlier take of the same passage that passed
   is used again; if there is none, the passage is rendered as directed speech and the take says so.
3. *Transfer.* The donor's first two codebooks are replayed on the cast voice, twice; the usual screening picks.
4. *What the take shows.* How it was made, the donor, `not_whispered` when a "whisper" is voiced, and always "for
   your ears": nothing measures whether a laugh is a good laugh or whether someone cries.

Voices that take part: every designed or cloned cast voice. Built-in preset speakers as cast voices are rendered
as directed speech. Languages: the donor is described as a native speaker of the work's language; heard events
exist for German voices and are replayed on a native built-in speaker for English male characters (`ryan`) —
other combinations use designed donors.

Requirements on the server: capability `expressive_frames` (PyTorch backends), the Hybrid engine, and for heard
events the asset library (`backend/benchmarks/export_expression_assets.py --data-dir <data dir>` imports the
research events once). Without them every event falls back to directed speech.

## Telling, timing, intake, music (2026-11-26)

- **Telling.** `part.telling` (with `telling_why`; `telling_locked` when the author chose it). A designed or built-in
  narrator of a lively or performed part renders on the *storyteller* path: undirected lines faithfully, directions
  from intensity 2 on the directed engine. Clones of real recordings keep the identity path.
- **Timing.** `segment.entry` / `entry_ms`; `segment.broken_off` is derived (the next line interrupts it) and adds
  "breaks off abruptly … no falling cadence" to the line's direction. Defaults: latch 40 ms pause, overlap 380 ms,
  interrupt 220 ms (the interrupted voice runs on 140 ms under the new one, then fades in 60 ms), together 0 ms.
  Scene tempo multiplies turn gaps between speakers: relaxed 1.3, brisk 0.7, heated 0.45. Parts interpreted before
  2026-11-26 have no entries and keep their mix until someone sets one.
- **Intake.** `part.source` (the paste), `part.intake` (`recipe`, `shape`, `summary`, `items`, `rejected`, `keep`,
  `by`, `notes`). Runs inside *Produce it* / *Propose first* only when the diagnosis finds something; a tidy text is
  not touched and nobody is asked.
- **Music** (ADR-0012). `work.music` (tracks: `id`, `file`, `title`, `duration_s`, `active_db`, `sha`; for a track
  imported for a theme also `prompt`, `concept`, `theme_name`, `made_for`). `part.score`: `idea`; `sections` (`id`,
  `from` — a section lasts until the next begins —, `title`, `function`, `mood`, `music`, `theme`, `level`
  quieter/normal/louder = −4/0/+4 dB, `lead_in_s` music alone before, `tail_s` after, `fade_s`); `themes` (`id`,
  `name`, `concept`, `prompt`, `track`, `offset_s`, `level` quieter/normal/louder on top of the part's level); `mix` (`duck`, `level_db` low −19 / medium −15 / high −11 relative
  to the speech, `swell_db` 7); `proposed` (the director's assignment). `part.score_previous` for *Previous idea*. The
  view adds `to` and `seconds` to sections and `sections` and `seconds` (how long its music has to run) to themes.
  Consecutive sections with the same theme are one bed; a theme without a track changes nothing in the mix.

## Sound (2026-11-29, ADR-0016)

Maturity: **beta** (implemented · technically tested · run through the UI and the routes on copies of three real
productions with the real assistant and real recordings · **not listened to by the owner**: no level and no
choice of a recording is proven).

- **Three objects.** `work.sounds` — the sound world: entries `{id, kind: ambience|event, name, description, query,
  seconds?, asset, asset_info, alternatives, level, locked?, problem?}`; `work.bible.sound` — the acoustic identity
  in words. `part.soundscape` — `{idea, stance, stance_why, ambiences, events, mix: {ambience_db, events_db, duck},
  by}`; an ambience `{id, from, sound | null, why, tier, level, on, lead_in_s, tail_s}` lasts until the next begins
  (`sound: null` is a dry stretch); an event `{id, at, where: before|under|after, sound, quote, why, tier, level, on,
  offset_ms}`. `part.soundscape_previous` for *Previous design*. The library: `<store>/sounds/library.json` +
  `files/<id>.<ext>`, one asset per content (`title`, `kind`, `tags`, `duration_s`, `active_db`, `span`, `parts`,
  `checks`, `source: {provider, id, via, page, url, creator, license, attribution}`).
- **Stance.** `off` plays nothing; `subtle` the places (−3 dB) and events of tier 1 (−2 dB); `atmospheric` places and
  tiers 1–2; `cinematic` everything (places +3 dB, events +1.5 dB). The author's `settings.sound` outranks the
  director's `soundscape.stance`; an item's `on` (true/false) outranks the tiers, `null` follows them; `off` silences
  everything, whatever an item says. The view adds
  `plays` and `why_not` (`off`, `muted`, `stance`, `dry`, `waiting`, `passage`) to every item.
- **The director** sees the passages that are in the production (muted ones are left out; stage directions are
  passages), the scenes, the sound world, the score's sections, the current design and the note. What it is told:
  sound serves the words, silence is a tool, never illustrate; a stance by what the text is (factual: off; prose a
  narrator carries: subtle; stories told with life: atmospheric; played scenes: cinematic); plan the full design
  with tiers; reuse the ids of the sound world; search words as a recordist would title a file. Checked: an event
  whose quote does not stand in its passage or a neighbour is dropped; ids of repeated items keep what the author
  set; a sound nobody uses is not added to the world.
- **Finding recordings** (`Flows.source_sounds`). Per sound: the library first (reused without a search only when
  every word that names the thing matches; "room tone", "quiet", "ambience" do not count), then the source —
  the phrase, then without describing words, then the thing itself. The assistant orders the list by titles, tags
  and lengths, and proposes other words for an empty list; without the assistant the best match by description is
  taken. Up to three files are fetched per sound: a file that fails the check is dropped, one without a warning is
  preferred. Only what the part plays at its current stance is fetched. What was not chosen stays as
  alternatives; the previous recording of a sound stays among them.
- **The check** (`soundlib.measure`): fails — unreadable, shorter than 0.12 s, silent, more than 2 % clipped
  samples; warns — clipped peaks, DC offset, a very quiet recording, an event longer than 15 s or steady, an
  ambience shorter than 6 s or with moments 14 dB above its background. Nothing checks whether a recording fits.
- **In the mix.** Levels relative to the speech: places −20 dB, events −7 dB (events under a line −4 dB more),
  each ±4 dB by `level`, plus the stance. A place rises 3 dB in pauses when `duck` is on; consecutive stretches of
  the same place are one bed; a bed fades in 1.5 s and out 2.5 s; `lead_in_s` / `tail_s` give a place room alone.
  An event *before* or *after* a line widens that pause (at most 2.2 s; a longer sound carries on under the line,
  4 dB lower); an event is played from where its sound begins to a natural gap near `seconds × 1.6 + 0.3 s`
  (`event_window`), else faded; its peaks are held near −8 dBFS at the default level. An event of a muted passage
  is not heard. `cut.json` gains `sound`, `sound_stance`, `credits`, `stems.sound`.
- **Without the assistant** places and sounds are added by hand (*Add a place or a sound*); the search, the check,
  the mix and the stance work the same. **Without a connection** a sound says so and waits; a file of the author's
  can take its place.
- **Listening comparison:** Research → Listening Lab → *Klangregie: dieselben Takes mit und ohne Sounddesign*
  (`sound-direction`; built by `backend/benchmarks/sound_direction_lab.py` from mixes made through these routes).
- **Limits.** Freesound recordings arrive as 128 kbit/s MP3 previews. Whether a recording is the right one is not
  checked by anything; candidates are chosen from their descriptions. A sound cannot be placed on a word. No room
  acoustics on voices, no stereo placement. A mix with sound adds a file as long as the master (18 min: about
  200 MB). The owner has not listened.

## Natural timing (2026-11-30, ADR-0017; interruptions in full flow: ADR-0015)

- **Switch.** `work.settings.dialogue`: `natural` (every new work) or `classic` (the earlier way: pauses between
  the edges of the takes; bit-identical mixes for the same takes). A work without the setting was made before
  natural timing and stays classic until its author switches (*Cast & world* → *Timing*); `played`, the
  experimental first step, is read as `natural`. Part of the cut's signature; the cue sheet says
  `timing: "natural"`. Switching makes a new mix from the same takes; only lines someone interrupts are recorded
  again with the next *Produce* (in full flow in natural timing, as broken off in classic).
- **What a pause is.** `mix.assemble(timing="natural")` places every line — narration, tags, turns — by its heard
  speech: `mix.speech_span` finds the first and the last stretch within 30 dB of the take's loud level, and the
  pause is the silence between the last audible speech so far and the line's first sound (`cue.speech_start`,
  `speech_end`, `heard_gap_ms`; `gap_ms` is the same number). A mix uses no word times and no server.
- **How long it is** (`mix.natural_pause`, heard ms): scene 1400, heading 1050, paragraph 680, after a tag 600, a
  voice's own new paragraph 520, a turn 500, narration and speech inside a paragraph 420, one voice carrying on
  380, after a tag inside a paragraph 350, a tag 260. A turn between two characters is then shaped by its context:
  the tempo of the exchange (relaxed ×1.25, brisk ×0.85, heated ×0.36; a line directed as quiet inside a quick
  exchange ×0.7 at least), the length of the line before (×0.88–1.12), a reply of one or two words (×0.88), a
  quiet line (×1.12) or a loud one (×0.85), and how fast both lines were spoken against their voices' own medians
  (×0.88–1.15, also for narration); never under 120 ms. After "…" 250 ms more; after a dash at most 90 ms. A pause
  the user set and the work's pace are taken as they are. `cue.pause_why` names the reasons.
- **Entries.** `latch`: 0.35 of the ordinary pause at that spot, 40–200 ms (about 55 ms in a quarrel, 125–165 ms
  elsewhere; on a narrator's tag half the ordinary pause, 60–250 ms). `beat`: 820 ms; 420 ms for a speaker who was
  just cut off and is the next to speak (the director decides between `latch` and `beat` there). `overlap` 380 ms
  and `interrupt` 220 ms into the end of the line before, `together` with its start. `entry_ms` overrides each.
  An entry that reaches back means a line of another character: after a narrator's tag, `together` goes with the
  line the tag belongs to, and an overlap or interruption with nothing to cut into becomes a quick entry.
  A line never starts while a longer line before it is still heard unless its entry says so.
- **Tempo.** A scene has a tempo; `segment.tempo` on a line changes it from that line on, until the next mark or
  the end of the scene (the director's `"p"`, a note's `tempo`, the inspector's *Tempo from here*; shown in the
  script as "⇢ heated from here"). The classic mix knows one tempo per scene.
- **Interruptions.** `segment.runon` (`text`, `for`: the fingerprint of the words it was written for, `by`, `at`)
  is written at the start of *Produce* for lines someone interrupts (`director.continuations`, one assistant call
  per part). Such a line is routed with `text = written words + continuation`, without "breaks off", and its take
  carries `runon` (`words`: how many words are the text, `text_end_s`, `stops`). A take whose text end cannot be
  found fails the screen (`runon_unsure`). In the mix the voice that cuts in starts 220 ms before the end of the
  last written word; the interrupted voice runs on 0.30 s after that and at least 0.08 s past its text while it
  falls to −9 dB, then fades in 50 ms, never past 0.65 s (`mix.RUNON_MAX_S`). `cue.runon_s` says how far it ran
  on. A run-on take that nobody interrupts, or that is mixed the classic way, ends with its written words.
- **Word times.** Found on demand and cached per take: at screening for run-on takes, before a video, subtitles,
  the production JSON or the take archive. A mix never aligns.
- **Notes about timing.** The assistant sees, per line, the pause heard in the current mix
  (`Creator.heard_timing`: from a natural mix always, from a classic mix when its words are known).
- **Without the assistant or without `word_alignment` on the server:** interrupted lines are performed as broken
  off and the job log says so; the timing is unaffected.
- **Evidence.** Measured on nine real productions (L-2026-11-70): no line starts while another is still heard
  unless asked (the played mix: 55 such lines), turns in ordinary conversation near the classic medians, quarrel
  and held moments near the played mix the owner chose. **Not listened to**: Research → Listening Lab →
  *Natürliches Timing* (`dialogue-natural`). The director's new rules were not run with the real assistant.
- **On an existing work:** nothing changes by itself. A classic work: *Cast & world* → *Timing* → *Natural* →
  *Update the mix*. A `played` work shows *Update the mix* and mixes naturally. Latches and tempos of an earlier
  interpretation are kept and read by the new table; tempo changes inside a scene and the more sparing latches of
  the new rules come with *Interpret again*. Held moments exist in parts interpreted since 2026-11-29.
- **Limits.** Usually one word that is not in the script is audible under the voice
  that cuts in. A continuation is written for the line as it is; editing the line's words drops it (a new one is
  written at the next *Produce*). Lines with a whisper, laugh or crying event are never run-on.

## Books (2026-12-01, ADR-0018)

Maturity: **beta** (implemented · technically tested · Dickens' *Weihnachtslied* imported, read and its first chapter
prepared and previewed with the real assistant and the real stack; Grimm's *Kinder- und Hausmärchen* imported and
two tales interpreted · **not listened to by the owner**).

- **Import** (`books.py`). EPUB 2/3 (table of contents from the EPUB 3 nav or the NCX; a target inside a document
  cuts it there; a document the table of contents does not reach is its own piece before the first chapter, a
  continuation after it, unless it opens with a heading), one HTML file (cut at the most frequent top heading),
  Markdown or text (cut at lone chapter lines). Shared: roles by title (`toc`, `colophon` incl. imprint and licence,
  `title`, `dedication`, `preface`, `afterword`, `notes`, `about`) or by content (a page that lists the other
  titles, a Gutenberg header); outside the reading order (`linear="no"`) is `notes`; included by default: the story
  and a dedication. Headings become `# Title` lines (read by the narrator). Footnote references and footnotes are
  not read; the notes are counted in `book.notes`. Drop caps set as pictures are restored (decision 2 of ADR-0018);
  unsure letters are listed on the *Book* tab. The original file and every piece's text are kept in
  `works/<w>/book/` (`source.<ext>`, `entries.json`).
- **Novel or collection** (`book.form`, `form_why`, `form_by`). A collection: a character created in a tale has
  `story` = that tale; `store.visible_cast` and `store.scoped` give every prompt and every name match only the tale's
  people and the narrator; *EARLIER PARTS* are not shown; the caster sees the other tales' voices as `ENSEMBLE`. The
  *Cast* tab shows the open tale's cast (*Every tale* shows all).
- **Reading** (`Flows`-like job in `book_service._read_flow`, `bookwork`): up to four chapter digests in parallel
  (`READ_CHAPTER_INSTRUCTIONS`; a chapter over 90,000 characters is thinned to the beginnings of its paragraphs),
  stored as `part.reading` and the part's summary; then `BRING_TOGETHER_INSTRUCTIONS` → people (`chapters`, `arc`:
  `[{part, note}]`, `relations`, `accent`, `voice_brief` for the main ones), places, motifs, premise, style,
  narration, telling → `reconcile` with the digests → `apply_reading`. `director.work_context` adds per character
  "so far in the book" and "in this part".
- **A chapter's stage** (`bookwork.chapter_state`): `imported` (no passages), `prepared`, `previewed` (its newest
  mix is a preview), `produced` (complete and mixed), `approved` (`part.approved.cut` is the newest mix); open items:
  voices `proposed` and `unvoiced` among its speakers, passages to record, takes marked for the ears.
- **Prepare** (`prepare`): tidy → interpret with cast → optional sound → optional preview (needs the server) or, with
  `auto`, produce. Casting a book (`Flows.cast_scope`): before the lines are directed the narrator and the open people
  of this chapter who carry the book (two chapters or more, or an arc); after them every open speaker of the
  chapter. Nobody else.
- **Preview** (`bookwork.choose_preview`, `Flows.preview`): consecutive heard passages of 700–1400 characters, scored
  by speakers (narrator + up to three), turns, feeling, voiced characters, an exchange heard to its end, not the first
  3 %; recorded with the chapter's own engine paths and screening, mixed alone (`cut.preview`, `part.preview`).
- **What is heard** (`store.silence`): `muted` (`silent`), `stage` (a stage direction), `empty`, `tag-rule` (an
  attribution while `speaker_tags: skip` - unless `speak: true`). The part view counts `muted`, `tag_rule`,
  `exceptions`, `thoughts`.
- **Thoughts**: role `thought` with the thinking character as speaker. `settings.thoughts` (`character` default |
  `narrator`), a passage's `thought_voice`. By the character: the direction starts with `THOUGHT_INSTRUCT` (an
  inner voice; it leaves the faithful path). By the narrator: rendered with the narrator's voice and path.
- **Accents** (`document.accent_of`): the character's `accent`, or a passage's `direction.accent` (`""` none), added
  only to directed takes; `settings.accent_hold: off`. `director.real_accent` drops "standard"/"native"/"no regional
  markers" answers.
- **Staging** (`work.vision`: `options` [{`key`, `name`, `idea`, `narrator`, `telling`, `sound`, `gains`, `risks`}],
  `recommended`, `chosen`, `by: director|author`, `intention`): proposed by the reading (two or three ways to stage
  the book), the recommended one used until the author chooses or writes an intention (`PATCH …/book {vision:
  {choose | intention}}`, `POST …/book/read {intention}`). `work_context` gives every call the chosen staging and the
  intention; `interpret_prompt` proposes its telling for each chapter; the caster follows its narrator persona.
  `POST …/book/auditions {keys?}` (job) designs each staging's narrator once, speaking the same narration passage
  (preview passages first, else the book's opening; 180-330 characters) - candidates of the narrator with
  `staging: <key>`, recorded as `vision.auditions[key] = {generation, brief, at}`; the voice changes only on *Keep*.
- **Moving a production between stores**: `python -m tools.studio.creator.transfer <source store> <target store>
  <work> [--dry-run]` copies one work into a hidden folder, compares every file by SHA-256, adds the sound recordings
  it names to the target library (never replacing one), opens the copy with `transfer.check` and only then renames it
  into place; an existing work id in the target is refused, the source is never touched. Voices are server profiles
  and are shared already. `python -m tools.studio.creator.transfer moments <source store> <target store> <work>
  [--dry-run]` brings only the director's moments, ideas and shorts (and their sources and renders) into the same work
  of another store: every anchor is verified against the target's passages (same ids, same text), ids that are taken
  are renumbered (a renumbered short is listed to be rendered again instead of copying its renders), a moment of
  someone else that an idea or a short needs comes along as a proposal with a note, audio is hard-linked, and
  `moments.json` is written last.
- **Standing rules** (`work.rules`: `{id, text, by: author|director, at, on, from_note}`) are listed in
  `work_context` for every interpretation and note.
- **Limits.** Reading a long novel costs one digest call per chapter. The bring-together answer for ~60 people is
  long and was inconsistent between runs (reconciliation bounds it; minor parts can still be split into two
  entries or named descriptively: "Der Kaufmann mit dem Doppelkinn"). The history captures every part per step: a
  collection of 194 tales makes a book edit take about a second. An accent reminder is not measured. A preview is
  chosen from the interpretation, not from audio. A collection's tale that spans several parts needs `story` set by
  hand (no route yet). The owner's Studio keeps the Python it loaded: restart it for any of this.

## Moments and shorts (2026-12-02, ADR-0019)

Maturity: **beta** (implemented · technically tested · the director run on copies of *Weihnachtslied*, *Castle
Victoria* and *Grand Slams*; shorts built from its ideas and by hand, exported and drawn as video; three briefs of the
teaser editor compared on four works (L-2026-12-76, L-2026-12-77) and rendered into the listening experiment
`moments-director` · **the owner has heard the shorts of the first brief, not yet the comparison**).

- **A moment** (`works/<w>/moments.json`): `{id, part, from, to, skip, title, note, kind, hook, why, listen, standalone
  (1-3), spoiler (none|minor|major), form (beat|scene|arc), strength (1-5), opening, payoff, by: author|director|facts,
  status: saved|proposed|dismissed, run, request, heard_in}`. `form`: a beat works at once (a line or an exchange, to
  about 20 s), a scene is a stretch that holds (to about a minute), an arc is longer because the build-up is the point;
  a model's "beat" over 30 s is stored as what its seconds say. `strength` is the director's own estimate (5: it would
  send it to a friend now - rarely more than two in a chapter); `payoff` is the line that lands, `opening` what a
  stranger hears first, `echo` what it shares with other moments (a motif, a contrast, a trait: what a montage can be
  built on). Described on the fly: its passages, the newest mix that has them, its measured seconds, its evidence
  (`heard` · `mixed` · `text`; strong deliveries, events, doubts). The same file keeps the director's **ideas**
  (`{title, kind, idea, why, clips: [{moment, from?, to?, transition, seconds}], music: none|original|<track>,
  length_s, hook, caption, end_card, use, status: proposed|built|dismissed, short}`; `use` is where the director thinks
  it works best: a story, a short for a feed, a listening sample, ...), its **runs** (request, length,
  chapters, notes, what was set aside and why) and the work's **style** for new shorts.
- **The director** reads each chapter in the scope as it is heard (one call each, three in parallel; numbered passages
  with speaker, seconds, direction, verdicts, strong deliveries; what happens later in the book, so that nothing is
  spoiled) and then turns the candidates - the author's kept moments, undecided proposals of these chapters, new
  ones - into at most three ideas; it may use stretches of a moment. Its brief (`SCOUT_INSTRUCTIONS`, `IDEAS_RULES`):
  find what makes a stranger want to listen - and keep listening. A chapter is read for three kinds of material, equally
  valuable: moments that land at once (a punchline, an absurd exchange, recognition - a famous line or a fairy-tale
  formula where it does not belong -, a delivery), stretches that hold (a scene from an opening that grips to an end
  that pays off, suspense, atmosphere, a portrait; **narration counts as much as dialogue**, and one narrated passage
  can run 20 s), and pieces that could become something new beside others (`echo`). Length is earned, never a goal; a
  strong line inside a stretch is proposed together with the stretch around it; zero is a valid answer. The ideas step
  sees the candidates strongest first (kept by the author, then by strength) and is told that short and long serve
  different uses: without a request it offers the strongest idea for each use the material really serves (a story
  clip, a feed short, a listening sample, a montage) and only for those; a beat is an idea as short as it is (below
  about six seconds it gets the line before it); the strongest hook is not always the strongest teaser; an
  introduction is never the default. **A length the author asks for decides** (the scouting proposes moments of that
  length, an idea more than half again as long is set aside); a use the author names shapes every idea. History: the
  first brief aimed at "30-60 seconds" and summarised; the second ("a beat of 8-15 seconds beats 45 seconds that
  explain") found beats but lost narration; a first third one chose only scenes (L-2026-12-76, L-2026-12-77). Checked: real heard
  passages, 3-240 s measured, strength 3 or more, not kept/dismissed/proposed before and not twice in one answer
  (`same_range`: 60 % of the longer range, so a beat inside a scene stays), one moment per text when chapters are
  versions of one text (`text_key`), known moments, a stretch once, music by name. Without the assistant
  `fact_candidates` proposes up to three stretches per chapter (a question answered short by another voice - a beat -,
  exchanges, strong deliveries, events, takes kept by ear) and says that they are facts. A section break ("* * *", a
  stage passage) is never a passage that must be heard.
- **The director lab** (`backend/benchmarks/moments_director_lab.py run <store> <run folder> <work[:parts]>...
  [--versions v1,v2|name=path] [--request ...] [--length a-b] [--scouts <version>]`; `report <folder>`) runs versions
  of `moments.py` (`v1` = the one on `main`) on the same copies with the Studio's assistant and writes their moments and
  ideas side by side to an ignored run folder; `--scouts` reuses an earlier version's chapter answers so that only the
  ideas step is asked again. `listen <store> <experiment folder> <result.json[@tag] | stored:<work>:<idea>[@tag]>...`
  renders every idea exactly as the Creator renders a short, read-only from the chapter mixes (an older result is
  replayed from its stored answers, no call; the same stretches proposed by two versions are one take), and
  `experiment <folder>` publishes them in Studio → Research → Listening Lab, each take with what the director said about
  it. Nothing is stored in the Creator; a text report is a reading aid, the listening experiment is where it is judged.
- **A short** (`works/<w>/shorts/<id>/short.json`, `steps.json` its undo, `cuts/<c>/` its renders): clips `{part, from,
  to, skip, moment, start_word, end_word, end_fade?, keep_music, keep_sound, layers_db, gain_db, lead_s?, tail_s?,
  transition: {kind, ms}, source}`; `bed {track, level: low|medium|high, intro_s, outro_s}`; `title`, `hook`, `caption`,
  `end_card`, `format` (`short` · `square` · `landscape`), `target {min, max}` or `null` (the material decides; the
  work's style starts there too unless the author chose a length - an old style that still carries the former 30-60 s
  default without `target_set` is read as `null`). `transition.ms` is the silence between
  the last word before and the first word after (cut 250, pause 900, crossfade 1200, dip 1000, through the music
  1600 by default); consecutive passages of one scene follow on with a hard cut, a jump elsewhere gets a pause, or the
  music when there is a bed. A bed replaces the scenes' own music unless the author brings it back.
  **A cut inside a line** (`start_word` / `end_word`, *Start or end inside a line* in the editor) falls where the voice
  is quietest between the kept word and the lost one (`moments.word_cut`, measured in the recording by
  `quiet_finder`; without it, the middle of the gap the word times show), the ramp fitted into that gap - connected
  speech leaves 80 ms or less, and the former fixed 140 ms after a word let the next one begin (measured on a real
  short: 60 ms of the next word at -23 to -29 dB). `end_fade` (1.5 or 3 s in the editor, 0.5-6 accepted) lets the line
  go on after the end word and fade away instead of stopping (a quick fall, then slowly to silence; never past the end
  of that line); the subtitles stop at the word with "…". A cut inside a line is part of a render's signature
  (`"words", 2`): shorts with one are heard again with the new cut, the others keep their render.
- **Sources** (`works/<w>/shorts/sources/<id>/`): the stretch of a chapter mix around a clip's passages (6 s of room
  each side), as `voice.wav` (+ `music.wav`, `sound.wav`) or the master of a mix without layers, and `source.json`
  (the mix, its signature, the lines with times relative to the stretch, what music and sound lay under it, the
  credits). Made once per stretch of a mix, shared, removed with the last short that uses it.
- **The montage** (`moments.render`): voices only on the kept lines, places and music as mixed, holes for left-out
  lines, rooms shaped by the transitions, a bed ducked under the voices (`music.render_bed`), one gain to -17 dB active
  speech (about -14 LUFS), the limiter at -1 dBFS, then lowered by the excess if the true peak (4x oversampled) is
  above -1.1 dBTP. Measured on four real shorts: no voice outside the kept lines (digital silence), the silences
  between clips exactly as set, -14.5 to -14.9 LUFS, true peak -1.0 dBFS, no clipped sample; about 0.6-0.8 s per
  render for 80 s. **Every render measures itself** (`moments.check`): voice outside the kept lines (-60 dBFS), the
  silence heard between clips against the one asked for, loudness (-16.5 to -12.5 LUFS, BS.1770 gated), true peak
  (at most -1 dBTP), clipped samples; `qa {ok, problems, lufs, true_peak_db, leak_db, clipped, silences}` is kept in
  the render's `cut.json` (`short.qa`) and its record, and the editor shows it beside the render (a shield with LUFS ·
  dBTP, or the first problem). It says what a measurement can say, never whether the short works.
- **A clip and its chapter**: `current` (it plays from the newest mix that has it), `same` (mixed again, nothing here
  changed), `changed` (a new take, other pauses, another level, other music or sound under it), `pending` (changes in
  the chapter not produced yet), `gone` (its passages left the chapter; the short keeps playing them). *Use the new
  recordings* re-extracts from the newest mix; *Keep these* marks the clip as kept until the chapter changes again.
- **Video**: the chapter template with the headline above the stage, the chapter label and the shelf of the clip heard
  now, an end card (the work's title and the short's line) in the last seconds; captions word by word where the takes
  are aligned (aligned on the way, then cached). About a minute of drawing for a 80-second short on the reference
  machine.
- **Limits.** Cuts are at words and at passage boundaries (no free cut points, no waveform editor). No spoken intro or
  outro, no per-work visual identity, no stereo placement. A clip from a preview mix plays from the preview. The
  director's judgement is a proposal; whether a short works is the author's ear. Moments of a collection's tale are
  scoped like everything else in it, but the director is not told about other tales.

## Known limits (2026-11-25)

- **Expressive events are a draw, not a guarantee** (first real results, measured, not listened — L-2026-11-53):
  a real voiceless whisper came out on one voice in one run and not in the next (donors differ from draw to draw);
  on a child's voice the best result was half-voiced; a transferred whisper lost a word ("Don't turn around" →
  "Turn around") and still passed the word check; a laugh from a long asset ran on for ten seconds until a shorter
  asset was preferred; a "crying" take is fully voiced and nothing measures whether it cries. Events inside a
  sentence, sighs, shouts-by-example, stacked references and emotional transitions within one line are not built.
- An expressive passage costs six to eight renders on the Hybrid (about 35 s per line, plus loading the model).
- Production speed is bounded by the served batch path (about 3× the audio length in careful mode on the reference
  machine). Part of the cost was the server unloading and reloading a model every time a production alternated
  between the faithful and the directed engine; productions now finish one engine before the next (L-2026-11-52).
  *Fast* rendering exists as an experimental setting.
- Text copied from a PDF or an e-book (lines broken mid-sentence, mixed straight and curly quotes) is read as
  paragraphs since 2026-11-25; a part interpreted before that needs *Interpret again*.
- No word-level timings; captions inside a passage are estimated.
- Voices have no "real person" flag on the server. The caster is told never to use a voice named after a person
  unless the author asks; exports of works with cloned voices show a reminder.
- One user, one companion process: the store has a process lock, not a multi-writer protocol.
- Not yet exposed as MCP tools (the routes are the agent surface today).
- (2026-11-26) Interruptions are cut at the end of the interrupted take, not at a chosen word (no word timings);
  `entry_ms` moves the cut earlier. Music is mixed by the cue sheet, not by measured loudness; no
  music generation inside Studio. (Sound effects exist since 2026-11-29: section *Sound*.) Lively tellings and timing are **not listened to by the owner yet**.
