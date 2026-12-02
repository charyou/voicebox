# Voicebox Studio + Voicebox ROCm — agent contract

`AGENTS.md` and `CLAUDE.md` are byte-identical. They are the one
context-free entry point for Codex and Claude sessions. They hold **durable
rules only**: North Star, working principles, ownership boundaries,
invariants and the documentation map. Measurements live in `LEARNINGS.md` and
`ROADMAP-STATUS.md`, decisions in `docs/adr/`, the current state and the next
action in `HANDSOFF.md`. Change these two files only for a new durable rule,
then make them byte-identical again.

## 1. North Star

**Build an exceptionally fast, capable and intuitive, local-first,
agent-native voice production platform.**

Voicebox Studio turns creative ideas into professional audio productions with
maximum control over voices, expression, quality and production speed. The
goal is not a better TTS form but a production environment for simple speech,
voice design, cloning, expressive synthesis, complex voice-overs, podcasts,
YouTube videos and automated audio workflows.

**Product and workflow excellence.** Build complete, intuitive, high-quality
production workflows, not isolated model features. Different methods may
coexist when they offer different strengths (VoiceDesign → Base cloning,
direct cloning, expressive CustomVoice delivery, future methods). Simple tasks
work immediately and time-efficiently; complex productions stay powerful,
clear, reproducible and comfortable. *Simple by default, expressive by
design, controllable when needed.*

**Model-agnostic orchestration, model-aware execution.** Support different TTS
models without flattening their specific strengths behind an overly generic
interface. Qwen is the current primary consumer and optimization focus, not a
permanent architectural boundary.

**Performance as a product capability.** Pursue excellent performance across
the whole system: GPU inference, model management, caching, memory, batching,
scheduling, audio processing, APIs and UI.

### AMD/ROCm performance research and innovation

AMD/ROCm is the primary hardware focus. Practical NVIDIA parity or better on
comparable workloads is an ambitious research goal, not an unproven promise.

**Do not assume established methods are already the technical optimum.**
Study relevant NVIDIA optimizations, CUDA-specific libraries, current research
and especially fast reference implementations. Examine not only *which*
technologies they use but **why they are faster**: algorithms, memory access,
kernel structure, parallelization, synchronization and other performance
drivers. Derive your own hypotheses for transferring those mechanisms to
AMD/ROCm or reaching/exceeding them by other means. A missing CUDA library
does not bound the solution space; creative alternative implementations,
native GPU kernels, other runtime mechanisms and targeted low-level work are
explicitly welcome.

**Treat unexplored hardware and runtime capabilities as research
opportunities, not as proven performance gaps.** For runtime upgrades and new
performance research, check current ROCm, PyTorch and GPU-stack developments:
new features, optimization options, profiling tools and their effect on
existing accelerators. Actively question whether model libraries and reference
implementations already use modern AMD hardware efficiently — as a hypothesis
to verify, not as a fact. Do not limit research to Qwen3-TTS; related model
families, other inference systems, CUDA implementations and adjacent GPU
research can supply the answer.

**Research broadly, implement purposefully.** Turn promising findings early
into executable implementations and reproducible measurements
(build-to-learn), then integrate positive results into the real architecture.
Keep finding where the actual bottlenecks are and how they shift after each
optimization. Prioritize by measurable potential, effort, reusability and
product-quality impact. Compare methods under reproducible conditions covering
latency, throughput, memory, initialization cost and actual audio quality;
judge NVIDIA parity only on genuinely comparable workloads and hardware.

**Optimization is not merely adapting existing implementations. It is
understanding the underlying mechanisms well enough to discover better ones.**
Rust, C++ or specialized GPU kernels are welcome when they deliver measurable
benefit; they are never ends in themselves. Performance, quality and
correctness are always evaluated together.

### AI-enhanced, not AI-dependent

Studio must remain an excellent product without a ChatGPT sign-in, cloud
service or API key. An authorized ChatGPT connection may unlock substantial
additional creative capability, intelligent tools and adapted workflows. AI
must genuinely improve and simplify production tasks, not be an extra chatbot.

### Agent-native by design

Every essential production capability is reachable by authorized software
agents: developing voices, orchestrating productions, monitoring jobs,
retrieving results and combining capabilities. UI and agents use the same
domain operations and the same authoritative state wherever possible. Choose
MCP, existing APIs or other interfaces by the actual architecture; never
implement business logic a second time only for agents.

### Architectural independence and upstream compatibility

Voicebox Studio becomes an independently maintainable product. Voicebox ROCm
stays a fast, enhanced, upstream-compatible inference server. Studio must not
depend on ROCm implementation details; accelerators must not depend on Studio.
Keep practical Voicebox API compatibility, sensible upstream update ability
and the option to contribute or extract independent optimizations later.
Shared acceleration lives at the right architectural seams; do not force a
separate accelerator library or repositories before a concrete technical
benefit justifies it. **Establish clean boundaries before enforcing physical
separation.** The architecture must absorb more models, workflows,
integrations and load without a redesign for every extension.

## 2. Engineering philosophy and working principles

**Build is cheap. Architecture is expensive.**

**Build to learn. Build the real thing where practical.**

You are architecture and implementation owner. The task is not to implement a
proposed architecture but to derive the best solution from product goals,
existing code, technical findings and real tests. Treat proposed module
boundaries, repository structures, workflows and implementation orders as
strong starting hypotheses, not fixed requirements. Binding are: product
goals, quality requirements, security boundaries, protection of existing data,
traceable technical evidence and real end-to-end functionality. If you find a
substantially better solution: use it.

- Optimize for a coherent, durably valuable solution, not minimal diff size.
- Isolated throwaway experiments are fine in research; successful experiments
  must not remain as provisional product architecture.
- Avoid speculative abstractions without a concrete consumer or a usage
  perspective derivable, at least mid-term, from the North Star.
- When a vertical slice, benchmark or runtime test resolves an unknown faster
  than more analysis, implement and test.
- Work iteratively:

  **Understand enough → Build → Measure → Learn → Improve architecture → Continue.**

- Prioritize dynamically by insight gained, product value, dependencies, risk
  and the chance to turn infrastructure into real product functionality early.
  Start with executable code early; architecture and documentation improve the
  implementation, they do not replace it.

**Architectural awareness** — before a substantial new component, briefly ask:
Which real problem does it solve? Which existing layer should own it? Does it
create a second source of truth? Is it generic, engine-, model- or
hardware-specific? How are correctness and performance verified? Does it
create a durable decision or finding (→ ADR / `LEARNINGS.md`)? These questions
support fast good decisions, not meetings.

Use focused subagents when they accelerate research, implementation or
independent review; keep final architecture, integration and quality
responsibility yourself.

## 3. Ownership boundaries

Detailed in `ARCHITECTURE.md` and ADR-0001.

| Layer | Owns | Must not own |
|---|---|---|
| Voicebox server (`backend/`, upstream-shaped) | engines, model residency, profiles/samples, generation + history, the serial GPU queue, capability reporting, engine-level batching, speaker conditioning, speaker space + voice recipes (`generations.conditioning`) | workflow drafts, editorial state, exports/mixing, cloud LLM calls |
| ROCm acceleration (`backend/backends/qwen_*`, `benchmarks/`, runtimes) | CodePredictor/Talker modes, graph capture, runtime selection, qualification harnesses | product workflows, Studio state |
| Voicebox Studio (`app/src/studio`, `tools/studio`) + companion | workflow UI, drafts, the Creator (works, interpretation, casting, production documents, cuts, music, sound direction and the sound library, exports, moments and shorts; ADR-0009, ADR-0011, ADR-0016, ADR-0019), Podcast jobs/mixing/export (legacy), assistant prompts and model knowledge packs, supervision, Studio MCP, Lab store (Voice Lab sessions, experiments, listening feedback) | model loading, inference, a second profile store |

- The only Studio→server dependency is the versioned HTTP contract plus the
  capability document. Capability negotiation describes observable API
  behavior, never fork name, GPU vendor or runtime. Route availability and an
  engine/profile's support are distinct.
- New capabilities go to the layer that owns the concept, regardless of which
  consumer needs them first.
- Tag every optimization as model-library, Voicebox adapter/backend, or
  runtime/environment work; log every deliberate divergence from upstream in
  `COMPATIBILITY-LEDGER.md`.

## 4. Durable invariants

### Data, security and git

- Protect user data: profiles, reference audio, transcripts, history. Run
  `pwsh -File scripts/backup-workspace.ps1` (must report `VERIFIED`) before
  destructive migrations. Never commit models, caches, generated binaries,
  benchmark output, user audio/transcripts, secrets or machine-specific
  absolute paths.
- Local use defaults to loopback. Do not broaden server exposure.
- Assistant credentials (Sign in with ChatGPT) live only in the Studio
  companion and its DPAPI-encrypted file; never in browser storage, URLs, logs
  or the TTS server. Each assistant feature sends only the text it needs;
  never send audio or reference transcripts to a cloud LLM.
- `upstream` (`jamiepine/voicebox`) is fetch-only; `origin` is the fork
  `charyou/voicebox`. Local `main` is the fork's integration line (since
  2026-12-02, at the owner's request): finished feature branches are
  fast-forwarded or merged into it; it no longer mirrors upstream. Upstream
  contributions are focused topic branches from `upstream/main` itself;
  aggregate branches are never one upstream PR. Commit locally in coherent
  steps; no push, PR or irreversible external action without the owner's
  request.

### Runtime

1. PyTorch's `cuda` namespace is valid for CUDA and ROCm; use
   `torch.version.hip` only where behavior genuinely differs.
2. Detect capabilities, not vendor strings. Every optimized path has an eager
   fallback and logs why it was selected.
3. Runtime identity in every measurement: OS/build, driver, Python, ROCm/HIP,
   PyTorch, Transformers, engine package, GPU/arch, dtype, attention, cache
   and graph mode, process type (PyInstaller stubs `torch._dynamo`), relevant
   environment overrides.
4. Keep the last known-working environment intact; upgrade in isolated A/B
   environments with identical corpus/configuration. ROCm 7.14 needs matching
   device extras on both layers (`rocm[libraries,device-gfx1201]` and
   `torch[device-gfx1201]`); installing only the ROCm extra enumerates the GPU
   but fails the first kernel with `hipErrorInvalidImage`. Auto-detect the
   `gfx` target, allow an explicit override, fall back to `device-all` rather
   than guessing. Never assume matching ecosystem wheels (Torch vs Torchaudio)
   exist. Engine-specific runtimes are allowed (today:
   Qwen on ROCm 7.14/Torch 2.12, Chatterbox on 7.2.1/Torch 2.9.1).
5. Keep optional Linux-only dependencies (Triton, vLLM, FlashAttention, …) out
   of the default Windows build; capability-gate them. Linux work is a
   recoverable backlog until compatible hardware exists.
6. Known native-Windows gfx1201 constraints and their evidence are in
   `ROADMAP-STATUS.md`; re-verify after runtime upgrades instead of assuming
   either the old failure or a fix.
7. Qwen decoding is launch-bound and host-wait sensitive. On Windows the
   server opts out of background power throttling and requests 1 ms timer
   resolution (`backend/utils/windows_scheduling.py`, 1.7–2.8× on served
   scalar paths); record the process type (server, harness, packaged) for
   every measurement because they differ by this much.
8. Unloading a model must free it: collect reference cycles before releasing
   device memory (`empty_device_cache`), and verify allocated memory returns
   after unload when touching model lifecycle code.

### Engines and voices

- Converge on the semantic engine contract: `load`, `prepare_voice`,
  `synthesize`, `synthesize_stream`, `unload`, `capabilities`.
  `PreparedVoice` is model-ready conditioning; prepared-voice caches have
  stable keys, byte accounting, a bound, LRU eviction, unload invalidation and
  thread safety.
- Qwen checkpoints share `PyTorchTTSBackend` (ADR-0003); a new checkpoint
  overrides class attributes and `_synthesize[_batch]` only. Never pair the
  `fast` CodePredictor with tensor batches.
- Separate concepts: **voice identity** (profile), **spoken text**,
  **delivery direction** (instruct/style), **model-specific control**. One
  identity may be rendered by several compatible engines/delivery methods
  without duplicating profiles.
- A `designed` profile is a brief (draft), never an identity: every
  VoiceDesign take is a new speaker; takes store their exact brief and are
  never chunked. A reusable voice is created only via
  `POST /profiles/from-generation` (exact audio + exact text + `origin`).
- Preserve full Qwen ICL cloning quality by default. Trade-offs (x-vector only,
  bounded reference, lower steps, quantization, graph modes on production
  paths) are explicit modes with quality gates.
- `/generate/stream` must not bypass the shared inference slot. A completed
  WAV is not streaming; never claim time-to-first-audio from it.

### Measurement and quality

- Performance work starts outside the frontend with a standalone or HTTP
  harness. Production claims use changing text/seed/reference across the exact
  `100-400`/`400-900`/`900-1500` character buckets (≥10 observations each) and
  report median/Q1/Q3/IQR of server-measured **ms per generated acoustic
  frame**; wall time and RTF are secondary. Fixed-input runs are best-case
  microbenchmarks only. Change one major factor at a time.
- **RTF = processing wall time / generated audio duration** (inverse of the
  Qwen-ecosystem convention; convert before comparing).
- Every measured generation emits a machine-readable record under the ignored
  `backend/tests/results/`. Unobservable metrics are `null` with a reason;
  never encode an estimate as a measurement. Synchronize at boundaries.
  Debug/launch-blocking variables are off for performance runs.
- Quality gates: automated waveform checks; fixed-model ASR (segmented for long
  audio); blind human A/B for risky changes. A graph/static-cache path must
  match eager within tolerance and survive an audio-retaining 100-generation
  varying-shape run without omissions, memory growth or fallback churn. Reject
  speedups with material quality loss unless they are an explicit fast mode.
- One anomalous observation is unattributed, not a finding: reproduce or
  discard it. Check the system event log around long runs; the host has
  hours-scale driver timeouts.
- Probe runs that need human listening publish an `experiment.json`
  (question, baseline, what is new, what to listen for, the decision it
  drives; `backend/benchmarks/research_experiments.py`). Listening feedback
  lives only in the Studio Lab store (append-only), never in run folders.
- Label every result: **implemented · technically tested · measured on ROCm
  · subjectively qualified · experimental**. Automated scores never stand in
  for human judgement of voice character, naturalness and expression.

### Studio

- `python tools/studio/app.py` is the supported entry point: React/Vite UI plus
  a token-protected loopback supervisor/companion that stays reachable while
  FastAPI is down, may start/restart only a loopback backend (prefers ROCm
  launchers, graceful `/shutdown` first), and never imports an engine.
- Workflow-first IA (Creator, Create, Design, Voice Lab, Podcast (legacy), Batch, Research,
  Voices, History, MCP) with progressive disclosure; global activity reachable from
  every workflow; Windows full-HD quality and responsive breakpoints.
- Backend history is authoritative for jobs; browser storage holds drafts and
  preferences only. React state updaters are pure.
- Podcast editorial prompting and production casting stay independent; the
  imported script owns speakers/order/text/row language.
- B1/B2/B4 tensor batching is the measured family; batching and chunking are
  orthogonal — never multiply their speedups.
- Assistant prompts and model knowledge (prompting best practices per model
  version) are Studio-owned, data-driven and replaceable; the companion owns
  execution paths. Without ChatGPT every workflow keeps a local or manual path.
- In the Creator the user's text is never retyped by a model (atoms annotated by number, coverage checked; an
  untidy import is tidied only by recipe operations that are each checked against the words, ADR-0011),
  whether a take is current is derived from what it was rendered from (never a stored flag), a cut is
  immutable and the only source of exports, and every take or decision of the user survives a
  re-interpretation, a recast and a retake (ADR-0009). Music and dialogue timing are layers of the cut: changing
  them makes a new cut from the same takes and never renders a voice again (ADR-0011).
  History (ADR-0014): a restore or an undo never overwrites — it applies aspects of an earlier state as one
  undoable step, merges takes instead of replacing them, and is refused while a job edits the work; versions are
  JSON states, never audio copies; the only automatic removal is a draft mix superseded by a newer one (nothing
  exported from it, no version naming it); deleting a version never frees files by itself.
- Sound direction (ADR-0016) is a layer of the cut, like music: a change of sound, of the amount of sound or of a
  recording makes a new cut from the same takes and never renders a voice; a part without sound, or with the sound
  switched off, takes the unchanged path and keeps its mix signature. A sound belongs to a passage and names the
  words it comes from; a recording is stored once for all works with its origin and licence, and a licence that
  asks for a credit carries it into the cue sheet and the exports. No check claims that a recording fits a scene:
  that is the author's ear. Sources that cost money per call are never called without the owner's approval.
- Books (ADR-0018): importing a book is structure only - nothing is read by the assistant, cast or rendered until the
  author prepares a chapter (or asks for `auto`, which produces one chapter, never a whole book); every piece left out
  keeps its text, and every repair of the text is listed for the author. A chapter's stage is derived, only the
  author's approval is stored. In a collection a character belongs to its story: casts and names never cross tales.
  What a passage is and whether it is heard always shows its reason; a note can do what the inspector can.
- Timing (ADR-0017, natural timing; not confirmed by ear yet): a pause is the silence that is heard, found in the takes
  themselves - a mix never needs the aligner or a server - and every pause can say why it is as long as it is. What
  belongs to a scene or a character (the tempo of an exchange, a held moment, firing back or collecting oneself) is a
  direction, never a constant of the montage; the montage carries ordinary turns without one. A work keeps the timing
  it was mixed with until its author switches, a change of the montage shows as a mix that is out of date and never
  changes one silently, and the classic montage stays bit-identical for the same takes while it exists. Timing claims
  are made in heard silence, measured independently of what a mix says about itself, and are not a listening verdict.
- Interruptions in full flow (ADR-0015): words a model wrote so that an interrupted line can be performed in full
  flow are never text of the work - not shown, not exported as words, never heard past `mix.RUNON_MAX_S` after the
  written words, in any mix or audition. Word alignment runs when something needs words (a run-on take, an export
  with words), is cached per take, and is never repeated for a mix change.
- Moments and shorts (ADR-0019): a moment names passages of a chapter, never a time in a mix; a short plays from
  the stretches of the mixes it was made from and never changes by itself - when its chapter changes it says what
  changed and the author takes the new recording or keeps the old one. Making or shaping a short never renders a
  voice; what a moment is known to be is evidence (heard by the author, in a mix, text only), never a score.
- Forced frames (`expression` on a batch row, ADR-0010) are experimental and opt-in per row: a batch without
  one must take the unchanged path, hooks never outlive a batch, no checkpoint is modified. In the Creator an
  expressive take always says how it was made, is always marked for the ear, and falls back to directed speech
  with a visible reason — never silently.
- Generation methods carry an honest maturity (stable / beta / experimental)
  in the Voice Lab catalog; a method graduates only on listening evidence
  (ADR-0007).
- Launcher evidence distinguishes reuse of a healthy backend from startup with
  a verified closed port; browser QA exercises interactions and reload/resume,
  not only screenshots.

## 5. Session protocol and documentation

Read order for a new session: this file → `HANDSOFF.md` (current state, exact
next action) → `ARCHITECTURE.md` → relevant ADRs → `LEARNINGS.md`. For Studio
UX, persistence, supervision or its HTTP contracts also read
`tools/studio/HANDOFF.md`. For ROCm performance phases read `ROADMAP.md`
(canonical user plan; never renumber its phases) and `ROADMAP-STATUS.md`.

| Document | Home of |
|---|---|
| `ARCHITECTURE.md` | current architecture and ownership |
| `docs/adr/` | durable decisions (immutable; supersede) |
| `LEARNINGS.md` | findings incl. negative results (new entries here) |
| `HANDSOFF.md` | current state, risks, one exact next action |
| `Changelog_Fork.MD` | session log (newest three detailed) |
| `COMPATIBILITY-LEDGER.md` | divergences from upstream and private-API use |
| `ROADMAP.md` / `ROADMAP-STATUS.md` | ROCm research plan / phase evidence |
| `tools/studio/HANDOFF.md` | Studio product reasoning and failure lessons |
| `tools/studio/LAB.md` | Voice Lab / Listening Lab files, schemas, agent access |
| `tools/studio/CREATOR.md` | Creator: modules, routes for agents, quality policy, sound direction, natural timing, books, limits; export schema in `docs/creator/export-format.md`; versions and undo in `docs/creator/versions.md` |
| `docs/harvest/` | dated session harvests: pitfalls, opportunities, retrospectives (immutable; items graduate to `HANDSOFF.md`/ADRs) |
| `docs/research/` | research work orders for the owner and `model-artifacts.json`, the manifest that pins checkpoints, the Hybrid recipe and learned artefacts (ADR-0008) |
| `CHANGELOG.md` | generated release notes; edit only `[Unreleased]` |

Each fact has one home; link instead of copying. Verify changing external
facts (AMD, PyTorch, model docs, OpenAI SIWC) against official sources and
record the checked date. A roadmap estimate is never a performance claim.

**Before a material handoff or PR:** focused tests + Ruff for touched Python;
the broad backend suite where practical; Studio typecheck + contract tests for
touched Studio code; CPU/non-ROCm smoke for portable changes; cold/warm A/B
with runtime records and quality status for performance changes. Update
`HANDSOFF.md` (facts, corrected assumptions, commands run and not run,
results, files, risks, one exact next action), `Changelog_Fork.MD`, the narrower
component handoff when its boundary changed, `ARCHITECTURE.md`/ADRs/
`LEARNINGS.md` where their content changed. Inspect the documentation diff,
and verify `AGENTS.md` and `CLAUDE.md` are byte-identical.

## 6. Useful commands

```powershell
pwsh -File scripts\backup-workspace.ps1                     # verified backup
python tools\studio\app.py                                  # Studio + supervisor
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only
backend\venv\Scripts\python.exe -m pytest backend\tests -q --basetemp backend\tests\.tmp-run
backend\venv\Scripts\python.exe -m ruff check backend
cd app; npm run typecheck; npm run test:studio-contracts
```
