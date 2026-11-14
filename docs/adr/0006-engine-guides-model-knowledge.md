# ADR-0006: Model knowledge packs are engine-owned data ("engine guides")

- **Status:** accepted, 2026-11-14
- **Refines:** ADR-0004 (Studio owns prompts, companion owns execution)

## Context

Writing good inputs for a TTS model is model-specific knowledge: Qwen3-TTS
VoiceDesign wants English, concrete acoustic descriptions; CustomVoice follows
loudness/pace/emotion directions but not identity changes; a Base clone wants a
10–20 s clean reference with an exact transcript. Other or future engines have
other conventions. Three consumers need this knowledge:

1. the Studio assistant (ChatGPT or local LLM) as context for writing voice
   descriptions, audition scripts and delivery directions;
2. software agents over MCP, which are LLMs themselves and need the knowledge,
   not another LLM call;
3. humans reading documentation.

Embedding it in the assistant prompts (Studio TypeScript) would hide it from
agents and couple model knowledge to one client and one LLM provider.

## Decision

1. Model knowledge lives as versioned Markdown "engine guides" in
   `backend/engine_guides/*.md`, with front matter: `id`, `engine`, `purpose`
   (`voice_design` | `delivery` | `cloning` | …), `models`, `package`,
   `checked` date and `evidence` (LEARNINGS ids, sources).
2. The server serves them read-only (`GET /engines/guides`,
   `GET /engines/guides/{id}`) and through MCP (`voicebox.voice_guide`). They
   describe engine behavior, so the engine owner (the server) owns them; the
   server still never calls an LLM.
3. Studio keeps owning task prompts (what to ask: "write 3 distinct voice
   ideas with 22-second scripts") and inserts the relevant guide as context.
   Against a stock server without guides it degrades to a one-line default.
4. A guide is updated as data when evidence changes (new measurement, new
   model version). Claims carry their evidence id; unmeasured community
   advice is labelled as such.

## Consequences

- Agents and the Studio assistant use the same knowledge; correcting a guide
  improves both without a code change.
- Adding an engine means adding its guides next to its backend.
- Guides are bundled into the PyInstaller build (`--collect-data
  backend.engine_guides`).

## How to maintain this document

Immutable decision record; supersede with a new ADR if knowledge moves (for
example into model cards shipped with checkpoints).
