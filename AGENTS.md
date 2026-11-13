# Voicebox AMD/ROCm Performance Work

## Mission

Make supported TTS and voice-cloning workloads as fast and reliable as
practical on AMD hardware, with native Windows as the active target. Linux
tests and Linux-specific work are deferred to a recoverable backlog until
compatible hardware is available; do not spend current time on them. The
primary development system is an RX 9070 XT (`gfx1201`, RDNA 4, 16 GB), and
the initial priority engines are Qwen3-TTS 12 Hz Base/CustomVoice and
Chatterbox Turbo.

The current runtime target is ROCm 7.14.0. Adoption is gated by measurements
and correctness; the last known-working Windows reference remains ROCm 7.2.1
with PyTorch 2.9.1 until the 7.14 gate passes.

Preserve Voicebox behavior and upstream compatibility for CPU, CUDA, Intel
XPU, macOS/MLX, Linux, and other engines. An external AMD inference daemon or
alternative UI is allowed when it unlocks material performance, but it must
use a documented engine contract and keep a Voicebox integration path.

The current phase is research: determine what is actually fastest for TTS
inference on AMD ROCm. Qwen3-TTS is the priority vehicle, but the durable goal
is a repeatable answer for successor models and other engines. Aggressive
rewrites, isolated forks, and throwaway experiments are acceptable. A possible
later goal is an upstream Voicebox ROCm engine; do not pursue that goal in the
same phase or preserve Voicebox compatibility at the cost of measured speed.
Tag every measured optimization as model-library, Voicebox adapter/backend, or
runtime/environment work, and log every deliberate divergence in
`COMPATIBILITY-LEDGER.md` so findings remain transferable.

## Source of truth and session continuity

- Read this file before changing the repository.
- `AGENTS.md` and `CLAUDE.md` must remain byte-identical. They are the same
  context-free entry point so a session can switch between Codex and Claude.
- Read `ROADMAP.md`, then `ROADMAP-STATUS.md`, then `HANDSOFF.md` before
  continuing performance work. `ROADMAP.md` is the canonical user-provided
  plan; status and evidence never silently redefine its phase numbers.
- Read `tools/studio/HANDOFF.md` before changing Studio UX, workflow boundaries,
  persistence, backend supervision, or its React/FastAPI contracts. It records
  the product reasoning and failure lessons that do not belong in the
  performance roadmap.
- Treat documentation as part of completion, not optional cleanup. Before every
  material handoff, reconcile the durable contracts, current evidence,
  changelogs, and exact continuation as specified in the validation section.
- `Roadmap-Initial.md` is the historical imported snapshot; `ROADMAP.md` now
  includes the user's Windows-only active-scope update. `Handsoff-Phase1.MD`
  is a legacy-named optimization record, not proof that canonical roadmap
  Phase 1 is complete.
- The research roadmap is a hypothesis/backlog, not evidence. Verify changing
  runtime facts against official AMD, PyTorch, and model documentation and
  record the checked date.
- Never turn an unmeasured roadmap estimate into a performance claim.

## Repository and PR strategy

- `upstream` is `jamiepine/voicebox` and is fetch-only locally.
- `origin` is the public fork `charyou/voicebox`.
- Keep local `main` aligned with `upstream/main`.
- `codex/windows-amd-rocm` is an aggregate backup branch. Do not submit it as
  one upstream PR.
- Build upstream contributions on fresh topic branches from `upstream/main`,
  copying only the relevant change. Push to `origin`, then open focused PRs
  against `jamiepine/voicebox:main`.
- Prefer independently useful PRs: baseline tooling/instrumentation, runtime
  capability reporting, Chatterbox prepared conditionals, Qwen prompt
  residency, external-engine adapter, static cache, graph execution, and
  Windows ROCm installation. Preserve Linux backport notes without doing active
  Linux-specific work.
- Do not commit models, caches, generated binaries/installers, local benchmark
  output, user audio/transcripts, secrets, or machine-specific absolute paths.

## Runtime contract

1. Treat PyTorch's `cuda` device namespace as valid for both CUDA and ROCm.
   Use `torch.version.hip` only when behavior genuinely differs.
2. Detect capabilities, not only vendor/model strings. Every optimized path
   requires an eager fallback and must log why a fallback was selected.
3. Runtime identity must include OS/build, driver, Python, ROCm/HIP, PyTorch,
   Transformers, engine package, GPU name/architecture, dtype, attention,
   cache mode, graph mode, real/stub Dynamo status, and relevant environment
   overrides.
4. Keep the last known-working environment intact. Create isolated A/B
   environments for runtime upgrades and run identical corpus/configuration
   records in each.
5. ROCm 7.14 uses modular multi-architecture packages. Auto-detect a supported
   target where possible, permit an explicit `gfx` override, and fall back to
   `device-all` rather than guessing.
   Both package layers need the matching extra:
   `rocm[libraries,device-gfx1201]` supplies ROCm code objects and
   `torch[device-gfx1201]` supplies PyTorch code objects. Installing only the
   ROCm extra can enumerate the GPU but fail on the first kernel with
   `hipErrorInvalidImage`.
6. Do not assume matching ecosystem wheels exist. On 2026-07-30 the official
   index exposed Torch 2.12.0 but Torchaudio only through 2.11.0; this mixed
   stack is experimental until import, operator, Qwen, Chatterbox, and broad
   backend tests pass.
7. Do not force Linux-only Triton, vLLM, SGLang, FlashAttention, or profiling
   dependencies into the default Windows build. Keep optional features
   capability-gated.
8. The packaged PyInstaller backend stubs `torch._dynamo`; a normal Python
   environment does not. Compiler/graph claims must record which process type
   was measured. Prefer a normal Python inference process for compiler work.
9. Debug serialization or launch-blocking variables must be off for performance
   measurements unless the experiment explicitly studies them and labels the
   result non-performance-comparable.
10. On this native Windows gfx1201 stack, legacy `torch.cuda.CUDAGraph` works,
    `torch.accelerator.Graph` construction fails, `torch.compile` is blocked by
    missing Triton, PyTorch profiler exposes no GPU events, and FP16 2:4
    semi-structured compression access-violates in `torch_hip.dll`. Do not
    retry the sparsity path in a model process or add Linux-only Triton.

## Engine contract

Performance work should converge on the following semantic operations even if
the current in-process backends implement them differently:

```python
class TTSEngine(Protocol):
    def load(self, configuration: EngineConfiguration) -> None: ...
    def prepare_voice(self, voice: VoiceReference) -> PreparedVoice: ...
    def synthesize(
        self,
        request: SynthesisRequest,
        prepared_voice: PreparedVoice,
    ) -> SynthesisResult: ...
    def synthesize_stream(...) -> Iterator[AudioChunk]: ...
    def unload(self) -> None: ...
    def capabilities(self) -> EngineCapabilities: ...
```

- `PreparedVoice` is model-ready. It may hold bounded GPU-resident tensors and
  must not be only a reference file path when the model can precompute
  conditioning.
- Prepared-voice caches need stable profile/revision keys, byte accounting,
  an explicit VRAM budget, LRU eviction, unload invalidation, and concurrency
  safety.
- Preserve full Qwen ICL cloning quality by default. X-vector-only, bounded
  reference context, lower CFM steps, quantization, and similar trade-offs are
  explicit experimental/fast modes with quality gates.
- Do not let `/generate/stream` bypass the shared inference slot. Do not call a
  completed-WAV response streaming or claim time-to-first-audio from it.

## Studio contract

- `python tools/studio/app.py` is the supported Studio entry point. It launches
  the React/Vite app and remains an HTTP client/supervisor; it must not import a
  TTS engine or own a second model. The old Gradio surface is temporary and
  opt-in through `VOICEBOX_STUDIO_LEGACY_GRADIO=1`.
- Capability negotiation describes observable API behavior, never fork name,
  GPU vendor, or ROCm/CUDA/CPU identity. Server-route availability and the
  selected engine/profile's support are distinct; do not claim every engine
  supports a server extension merely because its route exists.
- "Standalone Studio" means a separately shippable UI plus optional HTTP-only
  companion that still depends on a Voicebox-compatible TTS server. Do not
  duplicate model ownership or move TTS inference into Studio to achieve that
  packaging boundary.
- Studio information architecture is workflow-first: Create, Podcast, Batch,
  Research, Voices, and History. Keep advanced/research details progressively
  disclosed. Keep global activity and all-time statistics reachable from every
  workflow. Preserve Windows/full-HD quality and responsive breakpoints.
- Podcast prompt creation and production are independent. The portable LLM
  prompt contains editorial identities/roles, never local profile IDs. The
  imported script owns speaker names/order/text/optional pause and row language;
  production separately maps each detected speaker to a profile and default
  language. A row language overrides the speaker default.
- Browser state may persist drafts, mappings, and the current step. Backend
  history is authoritative for jobs. Persist `batch_id` and `batch_index`, and
  merge persisted generating rows with `/tasks/active`; the in-memory task
  manager alone does not represent all batch work.
- Persist the exact Podcast production matrix and mix settings as a backend job
  snapshot keyed by `batch_id`. Podcast and History must reopen that job,
  prefer the active job by default, cancel active work, re-export alternate
  mixes from existing turn assets, and support queued per-line replacement
  takes without mutating the original batch rows. Legacy jobs may be inferred
  from generation history only when unavailable fields are labelled as such.
- React functional state updaters must be pure. Parse, validate, and perform any
  operation that may throw before calling a setter; development replay of an
  updater must never repeat side effects or crash a workflow after hot reload.
- B1/B2/B4 are the measured family. B4 is the largest qualified configuration,
  not a hard model maximum. B6/B8 may remain explicit unmeasured experiments.
  Batching and chunking are orthogonal; never multiply their published speedups.
- The Studio supervisor is a separate token-protected loopback control plane so
  it remains reachable while FastAPI is down. It may start/restart only a
  loopback backend, must prefer ROCm launchers, and must request graceful
  `/shutdown` before restart. Direct plain Vite has no supervisor by design.
- Launch the Studio shell before cold backend discovery/import completes so the
  user sees a truthful starting state instead of a blocked launcher. Serialize
  supervisor lifecycle actions, and suppress polling-triggered recovery while
  a manual start/restart is active; its intentional offline interval must not
  race another start request.
- On Windows, a compatible-Python bridge into a detached venv needs
  `site-packages`, `win32`, and `win32/lib` on `PYTHONPATH`, plus
  `pywin32_system32` and `torch/lib` on `PATH`. A launcher probe must import
  Torch as well as FastAPI/Uvicorn; a shallow web-only probe can select a Python
  that cannot start Voicebox.
- Autostart evidence requires confirming the backend port is closed before the
  Studio command begins. A successful launch while an API is already running
  proves only reuse, not autostart. Browser QA must exercise interactions and
  reload/resume, not only screenshots. Manual restart evidence should include
  the progress state and a newly healthy backend process after reconnect.

## Voice design contract

- A `designed` profile is a brief (draft), never an identity: every
  VoiceDesign take is a new speaker. Designed profiles render only with
  `DESIGN_ENGINES`; every take stores its exact brief in `instruct`.
- VoiceDesign text is never chunked (scalar, stream and batch paths) and is
  capped at 1,000 characters.
- A reusable designed voice is created only through
  `POST /profiles/from-generation`, which makes an ordinary cloned profile from
  the exact take audio + exact text and records `profiles.origin`. Do not add a
  second profile store, a VoiceDesign-specific profile type downstream, or a
  separate model server. Studio verifies a kept take with ASR first.
- Qwen checkpoints share `PyTorchTTSBackend`; new checkpoints subclass it and
  override only `MODEL_REPOS` and `_synthesize[_batch]`. Never pair `fast`
  CodePredictor with tensor batches (it anti-scales).
- Studio assistant credentials (Sign in with ChatGPT) live only in the Studio
  companion and its DPAPI-encrypted file; the TTS server never calls cloud
  LLMs. Studio owns prompts; the companion owns execution paths.

## Documentation map

`ARCHITECTURE.md` (current architecture/ownership), `docs/adr/` (durable
decisions), `LEARNINGS.md` (findings incl. negative results, new entries go
here), `HANDSOFF.md` (current state + next action), `Changelog_Fork.MD`
(session log), `COMPATIBILITY-LEDGER.md` (divergences), `ROADMAP*.md`
(direction/phase evidence). Each fact has one home; link instead of copying.
Run `pwsh -File scripts/backup-workspace.ps1` before destructive migrations;
it must report `VERIFIED`.

## Benchmark contract

All performance changes start with the standalone Phase-0 harness, outside the
frontend and preferably outside PyInstaller.

- Production claims use 100–1500 characters split into exact `100-400`,
  `400-900`, and `900-1500` buckets. Text and deterministic seed change every
  request; local MP3+transcript references of varying duration alternate
  between requests. Fixed text/seed/reference runs are best-case
  microbenchmarks only.
- Keep reference audio and exact transcripts local unless redistribution is
  explicitly permitted. Record a content hash, duration, sample rate,
  language, transcript provenance, and quality class.
- Standard production run: one model load, three unmeasured warmups, and 30
  measured requests so each character bucket receives ten observations.
  Report median, p90, worst, and maximum deviation per bucket.
- Add a varied-shape sweep, a voice-switch run, a long-form run, and a
  100-generation stability run for shortlisted configurations. Fixed-seed,
  repeated-shape measurements are best-case evidence, not a complete result.
- Change one major factor at a time. A/B comparisons must use the same corpus,
  reference, seed, model revision, output path, and measurement semantics.
- Every measured generation emits a machine-readable record. Raw outputs go
  under the ignored `backend/tests/results/` tree. Generate JSONL, JSON, CSV,
  and Markdown summaries from the same records.
- Required stages, when the engine exposes them: model load, voice
  conditioning, text/audio preprocessing, Talker prefill, Talker decode,
  CodePredictor, codec/S3Gen decode, transfer to CPU, post-processing,
  watermark, file encoding, total wall time, generated duration, RTF, real
  time-to-first-audio, frames/tokens per second, peak/steady VRAM, kernel
  launches, and explicit synchronizations.
- Unsupported/unobservable metrics must be `null` with a reason. Never encode
  an estimate as a measurement. A completed-response latency may be recorded
  as a proxy but never labeled real TTFA.
- Synchronize the GPU at measurement boundaries. Stage instrumentation must
  document whether GPU events are inclusive/nested and whether profiling
  overhead makes a run non-comparable.
- Phase 0 exits only when ten stable warm runs are within 10% of their median,
  the top three non-overlapping latency contributors are identified, and the
  result is reproducible without the frontend.

RTF is always:

```text
RTF = processing wall time / generated audio duration
```

This is the inverse of the convention commonly used in the Qwen3-TTS
ecosystem. Here, RTF 2.0 is twice as slow as real time; in that convention it
is 0.5. Convert before making any external comparison.

## Quality and correctness gates

- Automated audio checks: sample rate, duration, finite samples, non-silence,
  clipping/peak, loudness, truncation, and excessive leading/trailing silence.
- Risky optimizations require fixed-model ASR checks plus blind human A/B
  listening for similarity, naturalness, pronunciation, emotional consistency,
  artifacts, and preference.
- Reject a speedup with material quality loss unless it is an explicit fast
  mode.
- A graph/static-cache result must match eager behavior within defined
  tolerances, survive at least 100 consecutive generations, and show no memory
  growth or fallback churn.
- Verify CPU and non-ROCm paths in proportion to touched code. Defaults remain
  platform-agnostic and public API semantics do not change only for benchmark
  gains.

## Current hypotheses, not permissions to optimize blindly

- Phase-0 measurements make CodePredictor the first Qwen target: it consumes
  about 74% of ROCm 7.14 warm wall time and serially generates 15 residual
  codebooks after Talker's first codebook. A real CodePredictor legacy graph
  replay measured 7.15× faster than the upstream component microbenchmark and
  the full opt-in graph path measured 2.04–2.31× faster across production
  buckets. This classifies the path as materially launch-overhead-sensitive on
  gfx1201, but does not establish an exact kernel count or GPU busy fraction.
- Qwen decodes reference plus generated codes in full ICL mode; long
  references can dominate codec time even when prompt extraction is cached.
- Chatterbox Turbo reference conditioning remains below 1%. Production-shape
  attribution shows T3 dominates 100–400 characters, but S3Gen waveform
  reconstruction dominates 400–1500 characters at about 60%. Prioritize
  S3Gen changing-shape/workspace behavior before expanding conditionals cache.
- ROCm 7.14/Torch 2.12 improved normalized Qwen throughput but regressed
  Chatterbox materially on the same hardware. Treat engine-specific worker
  runtimes as a serious design candidate; do not force a single runtime merely
  for operational uniformity.
- The earlier CodePredictor graph 30-run did not establish a median/IQR
  regression, but Session N+4 supersedes its promotion: a 100-request
  audio-retaining varying-shape soak reproduced two WER-0.960 one-phrase
  omissions, including a byte-identical fresh-process seed-42 reproduction.
  Upstream scalar CodePredictor is the safe product default; graph is explicit
  research mode with capability-gated eager fallback.

## Current verified state and continuation

- The host has intermittent GPU driver timeouts on an hours-scale interval,
  correlated with changing work tasks. Genuine WATCHDOG dumps occurred at
  09:56 (117) and 11:03 (141) on 2026-08-10. Windows Error Reporting can
  re-submit an old dump later, so correlate the embedded dump timestamp, not
  only event report time. The old graph 30-run spans the 11:03 dump at request
  27, whose clip and latency were ordinary; no matching Display/TDR reset or
  observed compute-context loss is present in the System log. Every
  N+3-labelled run is after both dumps.
- Standing evidence rule: one anomalous observation is unattributed, not a
  finding. Reproduce it or discard it from conclusions; do not use the crash as
  a universal explanation. Every reported benchmark checkpoints request
  start/end and checks the system event log. Schedule long runs while the
  machine is otherwise idle.
- Both graph paths permanently assert all-layer cache `data_ptr()` identity and
  use request-boundary device sentinels, replay/output canaries, finite checks,
  and RNG-restored whole-request eager retry. Talker additionally checks zero
  reset tail, sequence length in the mask key, and a per-request load epoch.
- Talker H1-H5 are eliminated for the bounded reproducer, but crash-free
  request 6 still reaches the fixed 2,048-position capacity before the eager
  retry returns 834 frames. The limit is preallocated KV/mask capacity; longer
  text requires selecting a higher limit before capture and more memory.
- The former full-graph 39.938/39.372/38.915 ms/frame figures are contaminated
  by the rejected CodePredictor generator and superseded for qualification.
  Record-based deconfounding models 54.657/54.089/52.681 ms/frame,
  2.86x/2.90x/3.16x over baseline D, approximate RTF 0.683/0.676/0.659, and
  marginal 1.40x/1.36x/1.37x over qualified CP graph. Talker-only about 1.84x
  is an Amdahl estimate, not a clean direct measurement.
- The formerly default graph completed two varying-shape 100-request runs with
  one capture, zero fallbacks/health failures, and negligible live-memory
  growth, yet the audio run produced WER/CER 0.960/0.956 omissions at requests
  1 and 61. Waveform checks passed. Upstream is therefore the default;
  `graph` and `full-graph` are research-only. A duration plausibility guard is
  retained for obvious truncations/runaways, but it does not catch these known
  omissions: both failed clips had normal duration ratios (0.988 and 1.054).
- The test UI is built: it reuses persistent profiles/sample+transcript upload
  and the serial queue; exposes `upstream`/`fast`/`graph`; persists and surfaces
  fallback/device events; and provides randomized unlabeled matched A/B with
  back-to-back playback and reveal. It adds no batching, streaming, or engine
  switching.
- The standalone Studio is now a React/Vite app launched by
  `tools/studio/app.py`. It is an HTTP-only client of the existing FastAPI
  backend, reuses profiles/history/the serial GPU queue, and provides focused
  Create, Podcast, Batch, Research, Voices, and History workflows. Podcast
  editorial prompting is independent from production casting; imported CSV or
  speaker-labelled text defines the cast, then each speaker gets a local profile
  and default language. Batch rows persist identity/order for reload/resume,
  Podcast accepts up to 500 render rows, and export produces a master WAV,
  individual turns, transcript CSV, and manifest ZIP.
- Studio backend supervision is now available while FastAPI is absent through a
  token-protected loopback control server owned by the Python launcher. Health
  failure triggers a cooldown-bounded start attempt; the connection modal can
  start or gracefully restart the preferred ROCm backend. Restart interrupts
  active work but preserves history and resumable Podcast state.
- Canonical Phase 0 is complete on the local Windows RX 9070 XT.
- Canonical Phase 1 is complete for the active Windows scope: continue Qwen on
  ROCm 7.14/Torch 2.12 and keep Chatterbox on ROCm 7.2.1/Torch 2.9.1. Linux is
  an explicit backlog, not an active phase gate.
- Both local stacks pass FP16/BF16 kernel smokes and simple
  `torch.cuda.CUDAGraph` replay. Torch 2.12's `torch.accelerator.Graph` exists
  but failed to construct in native Windows HIP on 2026-08-03. This does not
  block later legacy partial-graph experiments, but it is not graph viability
  for the model loop.
- The opt-in Fast CodePredictor is bit-identical for the fixed Tiny case and
  measured 7.9% faster on the stable Short series. It remains opt-in pending
  ROCm 7.2.1 plus CPU/non-ROCm portability.
- Phase-2 prompt caching now accepts qwen-tts 0.1.1 prompt-item lists, uses a
  threadsafe LRU bounded by entry count and recursive tensor bytes, memoizes
  unchanged reference file/text keys, safely allowlists only Qwen's installed
  prompt dataclass for weights-only disk loads, and clears live prompts on Qwen
  model unload. Defaults are 8 entries and 512 MiB, configurable with
  `VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES` and
  `VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES` (zero disables live caching).
- A real ROCm 7.14 prompt smoke measured a second in-process hit in 0.019 s,
  retained 32,512 tensor bytes, and returned to zero entries/bytes on unload.
  The first 45.791 s included model load/global initialization and is not a
  prompt-only latency claim. A safe process-restart dataclass round-trip also
  passed.
- The production harness now rotates changing texts, seeds, and two local MP3
  references across exact character buckets and reports seven synchronized
  pipeline stages. Qwen AR decode including MTP consumes 95–98% of request
  wall. Eager attention and blanket FP16 were rejected; keep BF16 + SDPA.
- The comparison contract is now ms/generated acoustic frame, frames per run,
  at least ten observations per compared bucket, and median/Q1/Q3/IQR. Wall
  and RTF are secondary. The valid 30-request Qwen baseline is 156.140,
  156.882, and 166.393 median ms/frame across the exact buckets.
- The old long WER near 0.594 was an ASR evaluator defect: one Whisper window
  truncated 60–72 second inputs. Segmented Whisper gives long-bucket median WER
  0.043, plausible duration/frame ratios, and no loop or tail-drop flags.
- Installed qwen-tts supports padded batched AR with per-row EOS. A
  benchmark-local two-chunk long batch measured 119.149 ms/frame versus
  166.393 unchunked (1.40×) and median WER 0.040, but human splice/prosody
  listening is open. Serial chunking produced a 677-second runaway and must not
  be used without per-row runaway caps.
- Two concurrent model processes delivered 1.63× aggregate throughput. This
  supports bounded batching while showing sublinear device contention.
- Session N+5 added safe upstream padded tensor batching behind one resident
  model and one serial GPU slot. A bounded same-voice screen (one warmup plus
  four rows, no more than 20 requests/20 minutes) measured B1 169.376,
  B2 94.182, and B4 62.844 ms/generated frame: 1.78x and 2.77x aggregate
  throughput gains. B4 inference RTF was 0.786. All 12 WAV checks passed;
  Whisper-small found no catastrophic omission, but the four-row-per-size
  sample and automated transcripts do not replace varied-voice human
  splice/prosody/similarity listening.
- A seed-42 CodePredictor parity probe found graph replay bit-exact against an
  eager twin using the same `StaticCache`, across every tested frame/head and
  24 stochastic cases. Divergence begins when replacing upstream
  `DynamicCache` with `StaticCache` (already at residual codebook 1), so replay
  or stale output buffers are not the current root cause. Keep graph research-
  only until that semantic difference is fixed.
- Native PyTorch `enable_gqa=True` was 2.3x-4.2x slower than the installed
  repeat-KV SDPA path on gfx1201 across decode/prefill microcases. Keep the
  existing masked-attention repeat-KV implementation.
- Serving telemetry now reports the actual model tensor device, process id,
  Torch/HIP versions, and PyTorch VRAM. Windows process counters and AMD
  Adrenalin confirmed one Python model owner and active inference load; Python
  GPU-utilization remains null because `amdsmi` is unavailable.
- A Qwen-specific, CodePredictor-only legacy CUDAGraph path now uses
  Transformers `StaticCache`, fixed input/output buffers, and an eager scalar
  fallback. It measured 76.663, 73.742, and 72.081 median ms/frame across the
  exact buckets: 2.04×, 2.13×, and 2.31× over baseline D. Median RTF was 0.963,
  0.924, and 0.904. All 30 waveform checks passed.
- The CodePredictor graph survived 100 consecutive fixed-shape generations with
  one capture, no fallbacks, no allocated/reserved-memory growth, and 7.30%
  maximum deviation. Its matched ASR evidence does not establish a regression:
  report WER/CER median, Q1, Q3, IQR, and paired deltas for future comparisons.
- The CodePredictor graph implementation supersedes the selected Fast
  CodePredictor path rather than composing two patches: it reuses the direct
  15-step structure but replaces each request's forwards with replay. Graph
  mechanics can now key bounded B1/B2/B4 shapes, but this is research-only and
  is not selected by the safe upstream batch endpoint.
- A research-only `full-graph` mode also captures the Talker backbone with one
  fixed 2,048-position `StaticCache`; capture count stayed one through position
  1,064. It measured 39.938/39.372/38.915 median ms/frame (IQR
  0.682/0.511/0.222), 3.91x/3.99x/4.28x over baseline D and
  1.92x/1.87x/1.85x over CodePredictor-only, with median RTF
  0.509/0.497/0.488, zero fallbacks, all waveform checks passing, and 5.216 GiB
  peak allocation. That 30-request speed run also included a subsequently
  rejected explicit graph-generator reset, so it is mechanism evidence rather
  than a clean marginal Talker qualification. It is not product-safe:
  reused-graph long WER was 0.0994. One matched clip omitted a middle passage
  (WER 0.424) but passed fresh at WER 0.029; this unreproduced observation is
  unattributed and withdrawn as independent evidence. Upstream Talker sampling
  produced byte-identical outputs. After restoring the original CodePredictor RNG path,
  a six-request reuse diagnostic independently ran request 6 to the 2,048-token
  Talker capacity; the full-request fallback then returned the correct 834-frame
  output in 190.802 s. This isolates a request-history-dependent Talker
  fixed-cache/position-state defect. Do not promote or stack batching onto
  full-graph.
- Reject the explicit separate CodePredictor graph-generator experiment. Its
  30-request run was fast (61.944 ms/frame short and 58.315 long) but produced
  catastrophic repeated-process omissions at runs 1 and 7 (WER 0.960); the
  exact seed-42 request passed in a fresh process at WER 0.080. The original
  graph RNG behavior was restored, but N+4 separately found reproduced
  omissions in that path too; neither graph RNG path is product-qualified.
- The pre-CodePredictor and post-CodePredictor Amdahl attribution remains useful
  context, not direct measurement of the full-graph result:

  | Stage | Baseline D share | After CodePredictor graph (modeled) |
  |---|---:|---:|
  | CodePredictor | about 72% | about 34% |
  | Talker | about 25.5% | about 59% |
  | Other | about 2.5% | about 7% |
- Chatterbox one-generation waveform smokes passed in both environments on
  2026-08-10. The latest cold `n=1` walls were 23.208 s on ROCm 7.2.1 and
  35.950 s on ROCm 7.14; these are correctness observations, not performance
  comparisons. Continue using ROCm 7.2.1 for Chatterbox.

## Applicability and exact continuation

- CodePredictor graph replay reduces per-decode-step cost and measured gains in
  all three buckets, including short requests. It does not create streaming or
  real TTFA; the current endpoint still returns a completed WAV.
- Bounded upstream Qwen B1/B2/B4 batching is available to explicit Studio
  batch and Podcast jobs. It requires complete rows, returns each tensor group
  as a unit, does not improve TTFA, and is not streaming or real-time
  translation. Long-form and varied-voice splice/prosody quality remain open.
- Templated batch generation is the first real target use case for deferred
  cross-request batching. The earlier throughput-only objection remains true
  for interactive latency but is irrelevant to an explicit batch job; one
  prepared voice shared by many short texts is the ideal evaluation shape.
  The current Studio uses true tensor batches, groups compatible rows, reuses
  prepared voices, and restores original transcript order for stitching.
- Explicit graph research runs have median RTF below 1.0, but the safe upstream
  default is slower and the graph failed semantic quality. Do not claim the
  product is real-time until the state defect is fixed and streaming exists.
- Engineering optimization is scored against baseline D: ROCm 7.14/Torch 2.12,
  BF16, SDPA, upstream scalar CodePredictor, at 156.140/156.882/166.393 median
  ms/frame. The user's product gate is 2× versus the old CPU/eager Voicebox and
  is met by a wide practical margin, but the retrospective A/B/C/D sweep has
  not run, so do not invent a precise old-Voicebox multiplier. The
  accumulated 2.2–2.9× GPU+eager chain is only a projection from partly `n=1`
  components and must not be quoted as a measured result.
- The test UI described above is implemented. Keep optimization modes separate
  from engine-scoped ROCm runtime choice.
- Exact next action: isolate why qwen-tts `StaticCache` diverges from upstream
  `DynamicCache` beginning at residual codebook 1. Keep upstream default and
  both graph paths research-only. Independently broaden upstream batching with
  varied voices, long-form/podcast rows, per-row runaway limits, and blind
  human splice/prosody/similarity listening before treating it as a production
  default. After a graph fix, repeat the audio-retaining varying-shape
  100-generation quality gate before promotion.

Useful commands:

```powershell
# Runtime records
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only

# Production qualification (ten requests per character bucket)
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B --workload production `
  --reference-manifest "test data\manifest.local.json" `
  --reference-cache cold --attention sdpa --dtype bf16 `
  --stage-timing deferred --warmup-runs 3 --runs 30

# Focused cache/benchmark validation
backend\venv\Scripts\python.exe -m pytest `
  backend\tests\test_voice_prompt_cache.py `
  backend\tests\test_phase0_benchmark.py `
  backend\tests\test_phase1_benchmark.py -q `
  --basetemp backend\tests\.tmp-phase2

backend\venv\Scripts\python.exe -m ruff check `
  backend\utils\cache.py backend\backends\pytorch_backend.py `
  backend\benchmarks backend\tests\test_voice_prompt_cache.py `
  backend\tests\test_phase0_benchmark.py backend\tests\test_phase1_benchmark.py
```

## Validation before handoff or PR

- Run focused unit tests and Ruff for touched Python.
- Run the broad backend suite where practical.
- Run the standalone smoke benchmark on CPU/non-ROCm when changes are intended
  to be portable.
- For runtime/performance changes, attach cold and warm A/B results plus
  varied-shape coverage, runtime records, quality status, and fallbacks.
- Update `HANDSOFF.md` for every material session with confirmed facts,
  assumptions and corrected assumptions, commands/tests run and not run,
  results, files changed, unresolved risks, and one exact next action. Update
  the narrower component handoff too when its product boundary or failure
  lessons changed.
- Add every material fork session to `Changelog_Fork.MD`; keep only the newest
  three sessions detailed. Assess `CHANGELOG.md` whenever user-visible release
  behavior changed. It is generated: use the `draft-release-notes` workflow and
  modify only `[Unreleased]`, or record why no release-note change is warranted.
- Update `ROADMAP-STATUS.md` only when phase evidence or ordering changes.
- Change `AGENTS.md`/`CLAUDE.md` only for a new durable project rule, then make
  the files byte-identical. Before the final response, inspect the documentation
  diff rather than assuming an earlier handoff entry is still accurate.
- Verify `AGENTS.md` and `CLAUDE.md` are byte-identical before handoff.
- For Studio launcher work, test two distinct cases: reuse of a healthy backend
  and startup from a verified closed backend port. Then exercise offline/start/
  restart/reconnect through the Browser UI. Do not report one case as evidence
  for the other.
- Do not broaden server exposure. Local use defaults to loopback; remote access
  requires deliberate configuration and proper authentication outside this
  optimization work.
