# Voicebox Studio separation, release, and MCP plan

**Status:** Priority A implemented and focused-contract tested, 2026-08-20  
**Scope:** the React Studio, its Python launcher/companion, Voicebox HTTP
compatibility, and an optional Studio MCP surface  
**Non-goal:** moving TTS model code, ROCm optimizations, or research graph paths
into Studio

## Decision

Keep Voicebox and Voicebox Studio separable.

- **Voicebox server** owns models, profiles, generation, transcription, audio,
  history, and the shared inference queue. Upstream-compatible changes stay
  small, capability-gated, and independently useful.
- **Voicebox Studio** is an HTTP client. It owns workflow UI, editorial drafts,
  Podcast presets, and presentation. It must not import a TTS engine or start a
  second model.
- **Studio companion** is an optional local, loopback-only process shipped with
  Studio. It may supervise a local Voicebox process, persist Studio-specific
  Podcast state, compose/download existing WAV assets, and expose Studio MCP.
  It still talks to Voicebox only through HTTP and never loads a model.

This boundary lets Studio work with an unmodified Voicebox server in a useful
baseline mode. Fork-only server capabilities enhance it without becoming a
hard dependency for the entire UI.

```text
Claude / Codex / browser extension
              |
              | MCP (optional)
              v
   Voicebox Studio companion  <---->  React Studio
              |
              | documented Voicebox HTTP API
              v
       Voicebox server + one model owner
```

## Priority A implementation status — 2026-08-20

Priority A is implemented without a second frontend build and without model or
GPU initialization.

- `GET /studio/capabilities` returns schema version `1`, API contract
  `voicebox-http/1`, the server version, and explicit feature fields for core
  generation/cancellation/profile samples plus runtime metrics, tensor batch,
  durable Podcast jobs, research modes, sample maintenance, research-output
  flagging, and true audio streaming. The current server always advertises
  `true_audio_streaming: false`; `/generate/stream` still chunks a completed
  WAV.
- A 404 from that endpoint enters baseline negotiation. Studio then reads
  `/health` and `/openapi.json` and enables only exact core operations present
  in the OpenAPI path/method table. It does not infer capabilities from the
  server version, GPU, vendor, OS, or backend name. A missing `/generate`,
  `/profiles`, or `/history` operation leaves core generation disabled.
- The client adapter labels the connection `Disconnected`, `Voicebox
  baseline`, or `Voicebox enhanced`. Baseline hides runtime/VRAM details,
  fork research modes, research flagging, and fork-only sample-audio actions.
  Batch and Podcast rows safely use ordered scalar `/generate` calls at B1;
  durable Podcast reopen/replacement/remix/export remains disabled with an
  explanation. Enhanced mode retains the existing runtime, tensor-batch,
  durable Podcast, Research, and sample-maintenance routes.
- Runtime-validated schema-v1 contracts now cover Format Preset, Series Bible,
  Guest Dossier, Episode Brief, Writer Handoff, Imported Script, and Durable
  Job Snapshot. They use stable portable IDs, reject machine-local paths, and
  keep local Voicebox profile IDs out of every editorial/writer/import
  contract. Profile IDs first appear in Production Cast inside a durable local
  job. Existing format presets and backend job snapshots have explicit v0-to-v1
  migration; legacy export paths become portable artifact names.
- Guided and exploratory episode briefs cannot create a writer handoff until
  `topicSelection.status` is `selected`. Fixed briefs validate as selected at
  schema entry. Imported scripts reuse the existing CSV/speaker-labelled parser
  and `ScriptRow` shape.

The actual Studio MCP surface remains **absent**. No MCP resource, tool, HTTP
mount, `get_podcast_writer_handoff`, or `submit_podcast_script` was added in
this session. Priority B was not started because the mandatory repository-wide
frontend lint remains red on pre-existing non-Priority-A diagnostics. This is
not presented as an MCP scaffold or release-ready integration.

Focused evidence: 7 Node contract tests passed (404 fallback, missing-core
fail-closed behavior, baseline scalar adapter, enhanced tensor adapter, topic
checkpoints, portable writer handoff, imported-script isolation, migration),
and 15 focused Studio backend tests passed. TypeScript passed. The Vite
multi-entry production build passed to an ignored alternate output directory;
the normal `app/dist` target remains locked by a running process. Scoped Ruff
passed outside the pre-existing `backend/models.py` modernization debt. The
required global `npm run lint` was executed and failed on existing application
accessibility/style diagnostics, so it is an open release gate.

## Post-Priority-A packaging audit — 2026-08-20

Priority A establishes a behavioral boundary, not a completed repository or
installer split.

- Capabilities identify API behavior, never ROCm/CUDA/CPU hardware or fork
  identity, and do not restrict the Enhanced server. The current v1 document is
  route/build-level; a later contract may separately describe selected-engine
  or profile support without vendor heuristics.
- Studio is already model-free at runtime, but the React entry point still
  shares the Voicebox app package/build and the launcher assumes monorepo paths.
  Durable Podcast persistence/composition also remains in fork backend routes.
  Therefore the checkout must not yet be described as a separately packaged
  standalone Studio release.
- The target split is UI plus optional loopback companion plus a separately
  supplied Voicebox-compatible TTS server. Server-owned models/profiles/history/
  queues/runtime/batching must not be duplicated merely to make packaging look
  independent.
- Priority B starts with the companion package/API/static-proxy boundary and
  ownership tests, then moves Studio-specific durable jobs and composition
  behind companion interfaces while retaining Enhanced route adapters. The
  read-only Podcast MCP follows that boundary rather than defining it.
- At audit time the local `main`, `origin/main`, and `upstream/main` refs were
  identical at `51f49de`; the ROCm/Studio aggregate branch was eleven commits
  ahead. This corrects the assumption that fork `main` already contained the
  aggregate ROCm work, but does not replace a future fetch.

## What is compatible today

The current Studio request schema preserves the normal `/generate` route and
adds optional fields with safe defaults. That does not make the complete Studio
compatible with every historical server: several screens call endpoints added
on this fork.

| Capability | Stock upstream server | Current fork | Standalone fallback |
|---|---|---|---|
| Health, profiles, profile samples | Yes | Yes | Use directly |
| Single generation, cancel, retry | Yes | Yes | Use directly |
| History, statistics, audio download | Yes | Yes | Use directly |
| Active task list | Yes | Yes | Merge with persisted history |
| Runtime device/VRAM telemetry | No `/health/runtime` | Yes | Hide detailed metrics; show basic health |
| Qwen tensor batch and batch restore | No | Yes | Queue serial `/generate` calls and preserve order in the companion |
| Durable Podcast matrix, replacement takes, remix/export | No | Yes | Move equivalent orchestration/state into the companion; use downloaded turn audio |
| Flagged research output | No dedicated route | Yes | Disable the action or store a local Studio annotation |
| Sample audio replacement/download/mono conversion | Partial | Yes | Feature-detect and disable unsupported mutations |
| Research `fast`/`graph` modes | No | Yes, research-only | Offer only `upstream` |

Therefore the current checkout is **fully compatible with this fork**, and
**partially compatible with stock Voicebox**. A standalone release should not
claim full generic compatibility until capability negotiation and fallbacks
are implemented.

### Compatibility levels for the UI

The client should expose three truthful states:

1. **Disconnected** — `/health` is unavailable.
2. **Voicebox baseline** — core profile/generation/history routes work.
3. **Voicebox enhanced** — the server advertises batch, runtime, Podcast-job,
   research-mode, or sample-maintenance extensions.

Add a read-only capability document when possible, for example
`GET /capabilities` or `GET /studio/capabilities`. Older servers will return
404; that is the signal to perform a conservative baseline probe. Do not infer
support from a version string alone.

Proposed response fields:

```json
{
  "api_contract": "voicebox-http/1",
  "server_version": "...",
  "features": {
    "single_generation": true,
    "generation_cancel": true,
    "profile_samples": true,
    "runtime_metrics": false,
    "tensor_batch": false,
    "podcast_jobs": false,
    "research_modes": ["upstream"],
    "true_audio_streaming": false
  }
}
```

The current `/generate/stream` sends a completed WAV in HTTP chunks. It is not
real TTS streaming and must not advertise `true_audio_streaming: true`.

## Release strategy

### Now: release branch in the existing fork

Use a focused Studio branch first. This is the lowest-risk option while the
HTTP boundary and Podcast storage contract are still moving. The branch should
contain the React client, launcher/companion, compatibility adapter, docs, and
tests, but no Qwen graph implementation or AMD benchmark artifacts.

Do not publish the aggregate `codex/windows-amd-rocm` branch as one upstream PR.
Any Voicebox-server changes remain separate topic commits/branches from fresh
`upstream/main`.

### Later: separate GitHub repository

A separate repository makes sense after these gates pass:

- the baseline/enhanced capability contract is implemented;
- a stock upstream server completes Create and a small serial Podcast flow;
- fork-only enhancements degrade gracefully;
- Podcast presets/jobs have a migration/export format outside browser-only
  local storage;
- installation, attribution, support status, and minimum server expectations
  are documented;
- CI tests the client against both a baseline mock and an enhanced mock.

The initial separate repository can retain history with a filtered split, or
copy the relevant files with attribution. It should identify itself as an
independent/unofficial companion unless the upstream project explicitly adopts
it.

### License and naming

The repository root uses the MIT License. It explicitly permits use,
modification, publication, distribution, sublicensing, and sale. A separate
Studio repository is therefore permitted provided the existing copyright and
MIT permission notice remain in copies or substantial portions.

References: the [repository license](../../LICENSE), the
[Open Source Initiative MIT text](https://opensource.org/license/MIT), and
[GitHub's repository licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository).

Before a public release:

- include the original `LICENSE` and preserve relevant copyright notices;
- add attribution and a link to the upstream Voicebox project;
- audit third-party code, fonts, icons, sample media, bundled binaries, and
  model weights separately—the repository MIT license does not replace their
  licenses;
- avoid implying official upstream endorsement; use an explicit “unofficial”
  statement or a distinct project name until naming/trademark expectations are
  confirmed.

This is a repository-level license assessment, not legal advice.

## MCP boundary

The existing Voicebox MCP endpoint is upstream code and remains useful for
core operations. It currently exposes speak, transcribe, capture listing, and
profile listing. Studio may display/copy its connection settings without
changing that server.

### Existing server connection (copy/paste)

The current local endpoint is:

```text
http://127.0.0.1:17493/mcp
```

For Claude Code, the correct current command order is:

```powershell
claude mcp add --transport http --scope user --header "X-Voicebox-Client-Id: claude-code" voicebox http://127.0.0.1:17493/mcp
```

For Codex, use the shared Codex/ChatGPT desktop MCP settings UI and choose
Streamable HTTP, or copy this into the user or trusted-project `config.toml`:

```toml
[mcp_servers.voicebox]
url = "http://127.0.0.1:17493/mcp"
http_headers = { "X-Voicebox-Client-Id" = "codex" }
default_tools_approval_mode = "writes"
```

Codex stores user MCP settings in `~/.codex/config.toml`; a trusted project may
use `.codex/config.toml`. Its desktop app, CLI, and IDE extension share the
configuration on the same host. See the
[official OpenAI MCP documentation](https://developers.openai.com/codex/extend/mcp).
Claude Code's HTTP command and scopes are documented in the
[official Claude Code MCP documentation](https://code.claude.com/docs/en/mcp).

The Studio Integrations page should generate these values from the actual
configured API URL and offer **Copy command**, **Copy TOML**, **Copy JSON**, and
**Test connection**. It may offer a one-click settings handoff only when the
target client publishes a supported deep link or install API. It must not edit
another application's configuration files silently. ChatGPT web does not read
local Codex configuration, so a browser-only flow needs a packaged plugin or a
deliberately reachable authenticated remote MCP server; localhost copy/paste
alone is not sufficient.

Studio-specific MCP belongs in the optional companion because Podcast briefs,
series bibles, drafts, job matrices, and remix state are Studio concepts. This
also permits a stock Voicebox backend to gain the workflow without modifying
its model server.

Do not mirror every button as an MCP tool. Use resources for readable context
and tools for explicit state changes.

### Proposed resources

- `voicebox-studio://capabilities`
- `voicebox-studio://podcast/formats`
- `voicebox-studio://podcast/series/{series_id}`
- `voicebox-studio://podcast/episodes/{episode_id}`
- `voicebox-studio://podcast/jobs/{batch_id}`
- `voicebox-studio://voices` (editorial-safe metadata; local IDs only when a
  production tool actually needs them)

### Proposed tools, in delivery order

1. `get_podcast_writer_handoff`
   - one read call returns the reusable series bible, episode brief, guests,
     topic mode, source/context references, continuity notes, and strict script
     output schema;
   - never includes local voice-profile IDs.
2. `submit_podcast_script`
   - parses and validates CSV or speaker-labelled text;
   - creates a draft only; it does not render.
3. `get_podcast_draft` and `validate_podcast_cast`
   - expose detected speakers and missing production mappings.
4. `start_podcast_job`, `get_podcast_job`, `cancel_podcast_job`
   - use enhanced tensor batches when advertised, otherwise serial baseline
     generation through the same Voicebox queue.
5. `replace_podcast_take`, `remix_podcast`, and `export_podcast`
   - operate on durable job snapshots and existing turn assets.
6. Generic Voicebox tools can later cover generation, transcription, profiles,
   history, and capabilities, but must preserve confirmation around destructive
   or expensive actions.

MCP transport streaming and audio-generation streaming are different
capabilities. A streamable MCP connection can report progress or return
resources while the underlying TTS request still completes a full WAV first.

## Podcast information model

Separate durable information by how often it changes:

| Object | Reuse | Contents |
|---|---|---|
| Format preset | Many series | structural template, pacing, output contract |
| Series bible | Every episode | worldbuilding, audience promise, recurring hosts, tone, rules, continuity |
| Guest dossier | Across selected episodes | editorial identity, expertise, worldview, boundaries, speaking traits |
| Episode brief | One episode | goal, topic mode, chosen topic, required facts, guests, language, target length |
| Production cast | Local machine/job | editorial speaker to Voicebox profile and default language mapping |
| Job snapshot | One render | exact rows, settings, generations, replacements, mixes, exports |

Guests belong to the episode brief, not the immutable series bible. A guest
dossier may be reusable, but including a guest in an episode is a per-episode
decision. Local voice-profile IDs belong only to production casting.

### Topic modes

- **Fixed:** the user supplies the topic and constraints.
- **Guided:** the user supplies themes/sources; the model proposes a small set
  of topics before one is selected.
- **Exploratory:** the model analyzes the available approved context and
  proposes a topic plus rationale and evidence references.

Guided and exploratory mode require a topic-selection checkpoint before script
generation. Rendering always requires the later script/cast review checkpoint.

### Target user flow

1. Select a format preset or saved series bible.
2. Select/add guest dossiers for this episode.
3. Choose fixed, guided, or exploratory topic mode and approved context.
4. The LLM calls `get_podcast_writer_handoff` once; no clipboard transfer is
   required.
5. For guided/exploratory mode, review and select the proposed topic.
6. The LLM writes the strict transcript and calls `submit_podcast_script`.
7. Studio opens the imported draft, detects speakers, and asks for local voice
   mapping and default languages.
8. Review rows and start production. The companion selects enhanced batching
   or baseline serial generation from advertised capabilities.
9. Reopen, cancel, replace takes, remix, and export from the durable job.

Browser extensions should call the same narrow API/MCP surface—for example
“Read this article with Voicebox”—instead of depending on Studio DOM details.
They submit article text/URL plus a profile choice and receive a job/audio
result. Authentication and origin allowlists are required before anything is
exposed beyond loopback.

## Implementation sequence

### Priority A — boundary and contracts (no GPU required)

1. Introduce `VoiceboxServerCapabilities` and conservative 404 fallback.
2. Wrap `app/src/studio/api.ts` behind baseline/enhanced adapters.
3. Disable or replace unsupported controls with an explanation rather than
   allowing failed requests.
4. Define versioned JSON schemas for series bible, guest dossier, episode
   brief, writer handoff, imported script, and job snapshot.
5. Add baseline/enhanced mock contract tests.

### Priority B — companion and Podcast MCP (no GPU required)

1. Extract Studio-specific persistence/composition behavior behind companion
   interfaces while retaining the current fork routes as an enhanced adapter.
2. Implement read-only resources and `get_podcast_writer_handoff` first.
3. Implement `submit_podcast_script` with parser/validation tests.
4. Add mutation/render tools only after durable snapshots and idempotency keys
   are defined.
5. **Implemented for the existing Voicebox MCP:** Studio now has an MCP
   integrations page with a configured endpoint/port display, copyable Claude
   Code, Codex, OpenCode, and generic presets, plus a real initialize-handshake
   test. Remote-authenticated deployment guidance and the companion-owned
   Podcast MCP remain deferred; no client configuration is edited silently.

### Priority C — release extraction

1. Create the focused branch from current work without research/model files.
2. Add installation, compatibility, license/attribution, security, and support
   documentation.
3. Run frontend/unit/contract tests against baseline and enhanced mocks.
4. Run one small stock-server Create/Podcast smoke later when test time is
   available.
5. Split to a standalone repository only after the compatibility gates above.

### Work to defer until measured test time is available

- broad ROCm model qualification;
- long retained-audio Podcast generation and listening;
- true TTS audio streaming;
- promotion of `graph` or `full-graph` modes;
- remote server exposure or unattended browser-extension permissions.

## Two-hour reasoning-compute window

Use scarce model/reasoning time on contracts rather than long inference runs:

1. **0–25 min:** settle this boundary, compatibility matrix, and release gates.
2. **25–60 min:** specify the six versioned Podcast schemas and MCP
   resource/tool inputs, outputs, errors, and idempotency rules.
3. **60–100 min:** implement capability negotiation plus baseline/enhanced
   client adapters and mock tests.
4. **100–120 min:** scaffold the read-only Podcast MCP adapter, validate the
   one-call writer handoff, run fast lint/type/unit checks, and make focused
   commits.

If time contracts, stop after schemas and capability negotiation. They remove
the most architectural risk and make every later UI/MCP feature cheaper.

## Release gates and definition of done

Current open gates after Priority A:

- run an interaction-level stock-server Create plus small serial Podcast smoke;
- clear or explicitly baseline the repository-wide Biome failures, then rerun
  the exact `npm run lint` gate;
- build `app/dist` after the process holding it releases the directory (the
  equivalent alternate-output production build already passes);
- implement and test the read-only companion MCP resources and
  `get_podcast_writer_handoff`; there is no MCP surface yet;
- complete release attribution, third-party license inventory, and focused
  branch extraction.

- A stock upstream server can create a profile, generate one clip, browse
  history, and complete a small serial Podcast without console/API errors.
- An enhanced fork activates batch/runtime/Podcast features without a separate
  build of the frontend.
- No Studio or companion process imports a TTS engine or owns model memory.
- The one-call writer handoff round-trips without local profile IDs.
- Topic selection and production casting remain explicit checkpoints.
- MCP mutation tools are idempotent, report progress truthfully, and never call
  completed-WAV chunking “true streaming”.
- MIT attribution and third-party license inventory ship with the release.
- Loopback remains the default; remote access requires deliberate authenticated
  configuration.
