# ADR-0004: Studio assistant — one function, two execution paths

- **Status:** accepted, 2026-11-13 (implementation verified to the authorize
  step; a real ChatGPT sign-in requires the owner's interactive login)

## Context

LLM help is valuable where it removes creative or structural work: turning a
rough idea into a precise VoiceDesign brief, proposing casting variants,
drafting Podcast scripts. The machine has one 16 GB RX 9070 XT and **TTS
performance has priority**. The server ships a local Qwen3 1.7B that can load
onto the same GPU; it is adequate for small, bounded rewrites but not for
creative or long-form work. The owner wants external models only through an
existing ChatGPT subscription — no API keys, no extra billing.

"Sign in with ChatGPT" open-source token sharing (checked 2026-11-13,
developers.openai.com/siwc/token-sharing-open-source): OAuth code + PKCE with
a `127.0.0.1` loopback callback, `client_id=dynamic_agent_client` for first
registration (callback returns the issued `client_id`), required
`ext_agent_host_id`, scope incl. `chatgpt.tokens.use.direct`, resource
`https://api.openai.com/v1`; access token 1 h, rotating 30-day refresh token;
inference only via `POST /v1/responses` with `store=false`, `stream=true`; no
`temperature`/`max_output_tokens`; Plus usage shares a 5-hour window across all
connected apps. One OpenAI page also says SIWC is limited to selected partners;
access may therefore be gated per account.

## Decision

1. **Ownership:** Studio owns prompts (product logic). The loopback Studio
   companion (today the supervisor in `tools/studio/app.py` +
   `tools/studio/assist.py`) owns credentials and execution. The TTS server
   never talks to cloud LLMs.
2. **One operation, `POST /studio-control/assist/complete`, two paths:**
   `chatgpt` (preferred whenever connected) and `local` (server
   `/llm/generate`). `auto` never silently uses the GPU-bound local model while
   ChatGPT is connected; failures surface with a stable code instead of
   switching paths behind the user's back. Without a companion (plain Vite)
   only the local path exists.
3. **Task placement:** creative/long-form → ChatGPT; ASR verification →
   local Whisper (small, short, only on explicit user actions); deterministic
   aids (trait chips, templates) need no model.
4. **Security:** tokens only in the companion process and one DPAPI-encrypted
   file under `%LOCALAPPDATA%\VoiceboxStudio` (outside the repo and outside the
   backup scope); never in browser storage, URLs, logs. ID-token claims (iss,
   aud, exp, nonce) are enforced; the signature check is replaced by TLS to the
   token endpoint per OIDC Core 3.1.3.7(6). Refreshes are serialized.
5. **Data minimization & transparency:** each feature sends only the text it
   needs (for the brief: the description), and the UI states the path and what
   leaves the machine. Audio and reference transcripts are never sent.

## Consequences

- One sign-in per installation; later features reuse the session
  (`assist/complete` with their own prompts) without new credentials.
- Output length cannot be capped on the ChatGPT path; prompts must ask for
  concise output, and long jobs consume the shared plan window.
- If OpenAI gates SIWC for the account, the feature degrades to the local path
  with an explicit message; nothing else in Studio depends on it.

## How to maintain this document

Immutable decision record; supersede with a new ADR for provider changes.
Re-check the official SIWC pages before relying on any constraint above and
record the checked date in `LEARNINGS.md`.
