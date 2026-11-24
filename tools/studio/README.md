# Voicebox Studio

Run:

```powershell
python -m pip install -r tools/studio/requirements.txt
python tools/studio/app.py
```

The command launches the React Studio at `http://127.0.0.1:7860/studio.html`
and connects it to the backend at `http://127.0.0.1:17493`. Override either
endpoint with `VOICEBOX_STUDIO_PORT` or `VOICEBOX_API_URL`. If the local backend
is not active, Studio starts it in a separate process. It prefers an installed
ROCm backend, then a working repository Python environment. Remote URLs are
never started. The former Gradio screen remains available temporarily with
`VOICEBOX_STUDIO_LEGACY_GRADIO=1`.

The Studio shell starts immediately while cold backend discovery/import runs
in the background. The connection state shows progress until the ROCm API is
healthy; manual backend actions are serialized with automatic recovery.

The connection chip opens Backend control. Studio automatically retries the
preferred ROCm launcher when a health poll finds the API offline; the same
panel can start or gracefully restart it. Restart unloads the model and
interrupts active generations, while persisted history and Podcast batch state
remain available. This control plane is loopback-only and protected by a
per-launch random token injected by the Vite proxy.

The studio remains an HTTP client only: it does not import or load a TTS
engine, and it uses Voicebox's existing data directory, saved profiles,
generation rows, shared serial GPU queue, audio routes, retry and cancellation
routes, and flagged-output file. `VOICEBOX_DATA_DIR` can select an existing
data directory, and `VOICEBOX_BACKEND_COMMAND` can select a custom launcher.

HTTP-only describes the runtime boundary, not a completed standalone package.
The React entry point currently shares Voicebox's `app` package and Vite build,
the launcher still discovers repository/backend paths, and Enhanced durable
Podcast composition remains in fork backend routes. The planned companion will
own Studio-specific persistence/composition and packaging support without
loading a model; Voicebox remains the TTS server.

The connection label reports `Voicebox baseline` for a stock/older compatible
API and `Voicebox enhanced` when the server advertises fork extensions. This is
capability negotiation, not ROCm/CUDA/CPU or fork-name detection. A route-level
capability does not imply support by every selected engine/profile.

## What the execution modes mean

- **Upstream** is the quality-safe original Qwen CodePredictor and comparison
  baseline. Warm medians on the local RX 9070 XT were 156–166 ms/frame.
- **Fast** replaces framework sampling overhead with a direct eager 15-step
  implementation. It measured 7.9% faster in one stable short-text series but
  is not fully qualified.
- **Graph** replays that loop through a fixed CUDA/HIP graph and measured
  72–77 ms/frame (2.0–2.3x faster), but reproduced severe semantic omissions.
  It is research-only.

Enhanced mode shows these caveats beside the selector; Baseline exposes only
the safe upstream mode. During a request the UI separates
the pre-run expectation from final measured ms/frame and RTF, identifies the
queue/model-load/inference stage, and polls a lightweight runtime endpoint for
model state and VRAM. GPU busy utilization is shown when the runtime provider
supports it; otherwise the UI gives the explicit unavailable reason. On the
current Windows ROCm environment, `amdsmi` is absent, so VRAM is observable but
GPU busy percentage is not.

Custom cloned voices can be created from an uploaded or microphone-recorded
sample plus its exact transcript. More samples can be appended to the selected
shared Voicebox profile from the same panel.

## Podcast and tensor batches

Podcast creation is deliberately split into two independent workflows:

1. **Prompt brief** creates a portable LLM prompt from editorial identities,
   roles, topic, tone, and length. It contains no local profile IDs.
2. **Produce script** imports the returned script, detects its speakers, and
   maps every speaker to a local voice clone and default language.

The imported script is therefore authoritative for speaker names, turn order,
text, optional pauses, and optional per-row language. A row language overrides
the speaker default. Input can be either:

- CSV with `order,speaker,text,pause_ms,language`, or
- pasted lines such as `[Maya]: Willkommen zur Sendung.`

Oversized turns are sentence-chunked. Enhanced mode submits compatible rows
through the Qwen tensor endpoint and restores WAVs to transcript order; its API
accepts up to 500 render rows. Baseline queues ordered scalar `/generate`
requests and keeps the draft plus generation IDs in the browser, but does not
claim durable job, replacement, remix, or export support. Enhanced Studio
exports a ZIP containing the stitched master WAV, individual turns,
`transcript.csv`, and a machine-readable manifest.

Script, cast, current step, batch ID, and generation IDs persist across reloads.
The UI re-reads the batch rows from backend history, so the backend remains
authoritative while work is running or after the browser restarts.

Batching improves aggregate throughput, not streaming or time-to-first-audio.
On the local RX 9070 XT bounded same-voice screening measured 1.78x for B2 and
2.77x for B4 versus B1. B4 is the largest qualified configuration, not a hard
implementation maximum. Studio exposes B6/B8 as clearly labelled, unmeasured
experiments. Graph modes remain research-only because their `StaticCache`
semantics are not quality-qualified.

History is a chronological job feed across Podcasts, explicit batches, and
standalone clips. Studio groups the core history response by persisted batch
identity, shows each full job ID, and filters/searches the resulting jobs while
incrementally loading older `/history` pages. This works independently of a
ROCm/model-server grouping extension. Completed clips keep WAV and may add an
advertised 192 kbps MP3 derivative plus safe local-folder opening. Podcast
titles are captured during import and remain renameable from the durable job
workspace.

## Persistent shell

The global activity dock is visible from every workflow. It combines live task
state with persisted generating history rows, and the all-time statistics modal
uses backend history totals. Create, Podcast, Batch, Research, Voices, History,
and MCP use progressive disclosure rather than showing every developer control
at once. The MCP workspace derives its endpoint from the configured backend URL
and provides copy-ready Claude Code, Codex, OpenCode, and generic presets plus
a live initialize-handshake test. The layout targets Windows widescreen use and
collapses to a compact icon rail and bottom navigation at narrow breakpoints.

The detailed workflow and architectural rationale live in
[`tools/studio/HANDOFF.md`](HANDOFF.md).

The implemented compatibility boundary and the still-planned physical
separation into a standalone client, optional local companion, and Podcast MCP
surface are documented in
[`tools/studio/SEPARATION-RELEASE-MCP-PLAN.md`](SEPARATION-RELEASE-MCP-PLAN.md).

A context-free prompt for the next implementation session is available in
[`tools/studio/NEXT-SESSION-PROMPT.md`](NEXT-SESSION-PROMPT.md).

## Audiogram: a finished audio file as a captioned video

`tools/studio/audiogram.py` is a standalone export tool (numpy, Pillow and the
`ffmpeg` binary; no engine, no server). It turns an audio file plus a cue
sheet into an MP4 for short-form (1080x1920), landscape or square video: one
stage on which the active speaker is a ring of light shaped by the live
spectrum (or a row of bars for a speaker marked as a person in the room),
captions in short chunks that light up word by word, the cast on a shelf with
the active speaker lit, and an optional always-visible disclosure line.

```powershell
python tools\studio\audiogram.py --audio piece.wav --spec piece.audiogram.json --out piece.mp4 --format short
python tools\studio\audiogram.py --audio take.wav --text "One sentence." --speaker "Emma" --out take.mp4
python tools\studio\audiogram.py --audio piece.wav --spec piece.audiogram.json --still 12.5 --out frame.png
```

The spec is the whole interface (`title`, `subtitle`, `disclosure`,
`speakers` with `label` / `color` / `style`, `cues` with `start` / `end` /
`speaker` / `text` and optionally `mood`, `text_start`, `event`, and
`counters`); the module docstring has the schema. Word times are estimated
from the energy inside each cue, so a cue sheet with line times is enough.
Any producer of cue sheets can use it - the first one is the showcase montage
(`backend/benchmarks/showcase_northstar_video.py`); Podcast jobs already hold
the same information (speaker, text, order, pauses) and are the natural next
adapter. Rendering takes about 0.08 s per frame at 1080x1920.
