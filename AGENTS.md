# Voicebox AMD/ROCm Performance Work

## Mission

Make supported TTS and voice-cloning workloads as fast and reliable as
practical on AMD hardware, with native Windows and Linux as first-class
targets. The primary development system is an RX 9070 XT (`gfx1201`, RDNA 4,
16 GB), and the initial priority engines are Qwen3-TTS 12 Hz Base/CustomVoice
and Chatterbox Turbo.

The current runtime target is ROCm 7.14.0. Adoption is gated by measurements
and correctness; the last known-working Windows reference remains ROCm 7.2.1
with PyTorch 2.9.1 until the 7.14 gate passes.

Preserve Voicebox behavior and upstream compatibility for CPU, CUDA, Intel
XPU, macOS/MLX, Linux, and other engines. An external AMD inference daemon or
alternative UI is allowed when it unlocks material performance, but it must
use a documented engine contract and keep a Voicebox integration path.

## Source of truth and session continuity

- Read this file before changing the repository.
- Read `HANDSOFF.md` before continuing performance work; it contains confirmed
  evidence, rejected assumptions, test results, and the precise next step.
- `CLAUDE.md` is the concise command and repository guide for Claude Code.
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
  Windows/Linux ROCm installation.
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

## Benchmark contract

All performance changes start with the standalone Phase-0 harness, outside the
frontend and preferably outside PyInstaller.

- Use a version-controlled text corpus with Tiny, Short, Medium, and Long
  classes, English and German, punctuation, numbers, abbreviations, dialogue,
  and supported expressive tags.
- Keep reference audio and exact transcripts local unless redistribution is
  explicitly permitted. Record a content hash, duration, sample rate,
  language, transcript provenance, and quality class.
- Standard stable run: one model load, three unmeasured warmups, ten measured
  runs, fixed seed, identical input/configuration. Report median, p90, worst,
  and maximum deviation from the median.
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

- Phase-0 measurements on 2026-07-30 make CodePredictor the first Qwen target:
  it consumes about 74% of ROCm 7.14 warm wall time, followed by the remaining
  Talker decode at about 25%. Dynamic caches, Python control flow, small
  dispatches, and CPU/GPU synchronization are more likely 3x levers than
  attention selection alone.
- Qwen decodes reference plus generated codes in full ICL mode; long
  references can dominate codec time even when prompt extraction is cached.
- Chatterbox Turbo currently repeats reference conditioning because Voicebox
  passes an audio path on every generation, but Phase 0 measured conditioning
  at only about 1% of warm wall time and found no prepared-cache speedup.
  Prioritize its T3/runtime regression before expanding conditionals caching.
- ROCm 7.14/Torch 2.12 improved normalized Qwen throughput but regressed
  Chatterbox materially on the same hardware. Treat engine-specific worker
  runtimes as a serious design candidate; do not force a single runtime merely
  for operational uniformity.
- Static buffers/cache and partial graph capture should precede custom kernels,
  quantization, speculative generation, or retraining.

## Validation before handoff or PR

- Run focused unit tests and Ruff for touched Python.
- Run the broad backend suite where practical.
- Run the standalone smoke benchmark on CPU/non-ROCm when changes are intended
  to be portable.
- For runtime/performance changes, attach cold and warm A/B results plus
  varied-shape coverage, runtime records, quality status, and fallbacks.
- Update `HANDSOFF.md` with confirmed facts, assumptions, rejected assumptions,
  commands/tests, results, files changed, unresolved risks, and the exact next
  action.
- Do not broaden server exposure. Local use defaults to loopback; remote access
  requires deliberate configuration and proper authentication outside this
  optimization work.
