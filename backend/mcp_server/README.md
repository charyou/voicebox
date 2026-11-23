# Voicebox MCP server

Local **Model Context Protocol** server — lets any MCP-aware agent
(Claude Code, Cursor, Windsurf, VS Code MCP extensions, etc.) use Voicebox as a
voice **production** tool: design voices from a description, keep them, speak
faithfully or with a delivery direction, transform and combine voices, clone
from a file, verify takes, transcribe audio and browse captures.

The server runs inside the same `uvicorn` process as the rest of Voicebox
and is mounted at `/mcp` (Streamable HTTP transport).

## Install into your agent

Preferred — direct HTTP:

```json
{
  "mcpServers": {
    "voicebox": {
      "url": "http://127.0.0.1:17493/mcp",
      "headers": { "X-Voicebox-Client-Id": "claude-code" }
    }
  }
}
```

Fallback — stdio shim (when the client doesn't speak HTTP MCP). The
`voicebox-mcp` binary ships inside the Voicebox.app bundle:

```json
{
  "mcpServers": {
    "voicebox": {
      "command": "/Applications/Voicebox.app/Contents/MacOS/voicebox-mcp",
      "env": { "VOICEBOX_CLIENT_ID": "claude-code" }
    }
  }
}
```

Claude Code one-liner:

```
claude mcp add voicebox \
  --transport http \
  --url http://127.0.0.1:17493/mcp \
  --header "X-Voicebox-Client-Id: claude-code"
```

After a server restart, MCP clients must reconnect to see changed tool schemas.

## Where an agent should start

1. `voicebox.capabilities` — engines (purpose, maturity, installed/loaded),
   feature flags, limits, workflow index, what is Studio-only.
2. `voicebox.voice_guide(purpose="workflows")` — the agent playbook with
   end-to-end examples (`backend/engine_guides/voicebox_workflows.md`), including
   the experimental Hybrid single-engine path.

The server `instructions` say the same. Knowledge lives in the engine guides
(`backend/engine_guides/*.md`, one home for Studio, agents and humans); the
tools are thin wrappers over the routes and services Studio uses.

## Tools

| Name | Purpose |
|---|---|
| `voicebox.capabilities` | What this server can do right now (engines, maturity, limits, workflow index). |
| `voicebox.voice_guide` | Playbook (`workflows`) and model knowledge (`voice_design`, `delivery`, `cloning`). |
| `voicebox.design_voices` | 1–4 VoiceDesign takes `{instruct, text}`; every take is a new speaker. |
| `voicebox.lab_takes` | 1–4 takes whose speaker is a voice recipe (same voice + direction, older/younger, blend, relative, new sampled speaker, "same person, but …"); engines CustomVoice, VoiceDesign (anchor) or Hybrid. |
| `voicebox.generation_status` | Status of a take; `wait_seconds` blocks until it finishes; `audio_path` for loopback callers. |
| `voicebox.voice_analysis` | Automated estimates: heard gender side, flip warning, identity to recipe/sources. |
| `voicebox.transcribe` | Whisper transcription of a take (`generation_id`), a base64 blob or an absolute local path. |
| `voicebox.keep_voice` | Save a completed take as a reusable voice (exact audio + text). |
| `voicebox.clone_voice` | Create a saved voice from a local audio file + transcript (loopback only). |
| `voicebox.speak` | Speak text in a saved voice; `engine="qwen_custom_voice"` + `instruct` for a delivery direction. |
| `voicebox.speaker_space` | Status / rebuild of the learned speaker space (axes for recipes). |
| `voicebox.list_profiles` | Voice profiles; `kind="saved"` hides design drafts. |
| `voicebox.list_captures` | Recent captures (dictation / recording / file) with transcripts. |

Not available over MCP (Studio only): podcast production, listening experiments,
short previews and audio streaming (research state, see the playbook).

`voicebox.speak` resolves voice profiles in this precedence:

1. Explicit `profile` arg (name or id — case-insensitive)
2. Per-client binding keyed by `X-Voicebox-Client-Id`
3. `capture_settings.default_playback_voice_id` (global default)

Bindings are managed via `GET|PUT /mcp/bindings` or in the app under
Settings → MCP.

## Discoverability is tested

`backend/tests/test_agent_voice_tools.py` asserts what a fresh agent needs to
see: production capabilities in the server instructions, typed take/recipe
schemas with examples in the tool descriptions, the shipped workflow and Hybrid
guides, and that `capabilities` reuses the server's capability document. The
baseline that motivated this (an agent with no project knowledge planned nine
tasks from the MCP surface alone) is recorded in `LEARNINGS.md` L-2026-11-31.

FastMCP exposes only the `description=` text and the parameter schema — Python
docstrings of tool functions are **not** visible to agents. Put parameter
semantics, units and one example into the description or the field
descriptions.

## Debug with MCP Inspector

```
npx @modelcontextprotocol/inspector http://127.0.0.1:17493/mcp
```

Point it at the URL, hit "List tools," call `voicebox.capabilities`
first to confirm wiring, then `voicebox.speak` for end-to-end.

## Non-MCP REST surface

`POST /speak` is a thin wrapper on the same code path for callers that
don't speak MCP (shell scripts, ACP, A2A):

```
curl -X POST http://127.0.0.1:17493/speak \
  -H 'Content-Type: application/json' \
  -H 'X-Voicebox-Client-Id: claude-code' \
  -d '{"text":"Build complete.","profile":"Morgan"}'
```

## Code layout

```
backend/mcp_server/
├── __init__.py      # re-export mount_into
├── server.py        # build_mcp_server() + mount_into(app)
├── tools.py         # @mcp.tool() implementations
├── context.py       # ClientIdMiddleware + current_client_id ContextVar
├── resolve.py       # profile resolution precedence
├── events.py        # pub/sub queue for /events/speak pill SSE
└── README.md        # you are here

backend/mcp_shim/    # stdio ↔ Streamable-HTTP proxy (see its README)
```

The package is **`mcp_server`**, not `mcp`, to avoid shadowing the
installed `mcp` PyPI package that FastMCP imports internally.
