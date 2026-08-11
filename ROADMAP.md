# Voicebox AMD/ROCm TTS Performance Roadmap

**Status:** Engineering plan  
**Target hardware:** AMD Radeon RX 9070 XT, RDNA 4, `gfx1201`, 16 GB VRAM  
**Primary platform:** Windows 11. Linux-specific work and execution are deferred to a recoverable backlog until test hardware is available.
**Primary workloads:** Voice cloning with Qwen3-TTS 12 Hz 1.7B Base and Chatterbox Turbo  
**Candidate runtime:** ROCm 7.14 / PyTorch 2.12  
**Last updated:** 2026-08-10

---

## 1. Objective

The immediate objective is to reduce stable warm-generation latency by at least **3×**, while preserving voice-cloning quality and operational reliability.

The practical performance targets are:

| Engine | Current observed result | Minimum target | Stretch target |
|---|---:|---:|---:|
| Qwen3-TTS 1.7B Base | RTF up to ~4.0 | RTF ≤ 1.3 | RTF ≤ 0.8 |
| Chatterbox Turbo | RTF ~1.2 | RTF ≤ 0.6 | RTF ≤ 0.4 |
| Time to first audio | Long and inconsistent | < 2.0 s warm | < 1.0 s warm |

RTF in this document means:

```text
RTF = processing time / generated audio duration
```

An RTF below 1.0 is faster than real time.

This roadmap does not assume that a ROCm upgrade alone will solve the problem. The main hypothesis is that the workload is dominated by sequential autoregressive execution, small kernel dispatches, dynamic caches, Python control flow, CPU/GPU synchronisation and repeated voice-conditioning work.

---

## 2. Guiding principles

1. **Measure before changing architecture.**  
   Every optimization must be tied to a stage-level profile and an A/B benchmark.

2. **Optimize the generation loop, not only attention.**  
   SDPA is useful, but Flash Attention is unlikely to be the central 3× lever for single-token autoregressive decoding.

3. **Keep performance-critical inference outside the PyInstaller bundle.**  
   Voicebox currently stubs `torch._dynamo` in its packaged backend. This prevents meaningful `torch.compile` use and complicates modern PyTorch graph optimization.

4. **Qualify the testable Windows target and preserve a portable engine contract.**
   Linux execution and Linux-specific optimization are backlog work while no compatible test system is available. Record skipped work so it can be backported later; do not let an untestable platform block Windows evidence.

5. **Preserve output quality and determinism.**  
   Performance regressions are easy to detect; subtle voice-quality regressions require a repeatable listening and signal-analysis process.

6. **Prefer changes that benefit multiple engines.**  
   Shared improvements should include persistent model processes, GPU-resident voice caches, instrumentation, streaming, memory pools and endpoint-level observability.

---

## 3. Current architectural findings

### 3.1 Voicebox is already split into UI and backend

Voicebox uses:

- Tauri desktop shell
- React frontend
- FastAPI backend
- SQLite persistence
- Pluggable TTS engine registry
- REST and MCP interfaces
- A serial generation queue

The frontend communicates with a Python backend over HTTP. In packaged builds, the backend runs as a PyInstaller sidecar.

This is favorable for optimization because the inference process can be replaced or separated without rewriting the complete product.

### 3.2 Packaged builds disable Dynamo

The PyInstaller runtime hook replaces `torch._dynamo` with a no-op implementation because normal Dynamo imports currently break inside the bundle.

Consequences:

- `torch.compile` cannot be relied on in the packaged backend.
- TorchInductor-based experiments may silently do nothing or fail indirectly.
- New PyTorch compiler and graph features are difficult to validate in the shipped binary.
- A normal Python inference environment is the preferred performance laboratory.

### 3.3 Qwen prompt caching exists, but should become GPU-resident

Voicebox calls Qwen's voice-clone prompt creation and caches the resulting prompt. This is useful, but the optimized design should additionally keep recently used prompt tensors resident on the GPU and avoid repeatedly:

- reading the reference file,
- hashing its full contents,
- restoring tensors through CPU serialization,
- moving reference tensors to the GPU,
- rebuilding static prefill inputs.

### 3.4 Chatterbox voice conditioning is repeated

The current Chatterbox Turbo backend stores only the reference audio path in the voice prompt. The upstream model then processes the reference audio again during generation.

The optimized backend should cache the model-ready conditionals rather than only the path.

This is likely one of the fastest meaningful Chatterbox improvements.

---

## 4. Target architecture

The recommended architecture is a persistent inference service that remains compatible with Voicebox.

```text
┌──────────────────────────────────────────────┐
│ Voicebox UI / alternative UI                 │
│ React + Tauri or browser                     │
└──────────────────────┬───────────────────────┘
                       │ REST / MCP
┌──────────────────────▼───────────────────────┐
│ Voice API and orchestration                  │
│ Profiles, history, queue, auth, streaming    │
└──────────────────────┬───────────────────────┘
                       │ internal engine API
┌──────────────────────▼───────────────────────┐
│ Persistent AMD inference daemon              │
│ Normal Python environment, not PyInstaller   │
│                                              │
│  ├─ Runtime capability detection             │
│  ├─ Qwen optimized engine                    │
│  ├─ Chatterbox optimized engine              │
│  ├─ GPU voice-prompt LRU cache               │
│  ├─ Static buffer and graph manager           │
│  ├─ Streaming codec/audio pipeline           │
│  └─ Benchmark/profiling endpoints            │
└──────────────────────────────────────────────┘
```

The service should expose a stable engine contract such as:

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

A prepared voice must be model-ready and may contain GPU-resident tensors. It should not merely contain a file path.

---

## 5. Roadmap

## Phase 0 — Establish a trustworthy baseline

**Goal:** Determine where time is actually spent and remove measurement ambiguity.

### Actions

- Confirm exact versions:
  - Windows build
  - AMD driver
  - Python
  - ROCm/HIP
  - PyTorch
  - Transformers
  - Qwen TTS package
  - Chatterbox package
- Confirm selected GPU and architecture:
  - `torch.cuda.get_device_name(0)`
  - `torch.version.hip`
  - `hipinfo`
  - `HIP_VISIBLE_DEVICES`
- Verify whether the process uses the real `torch._dynamo` module or the Voicebox stub.
- Record model dtype, attention implementation and cache implementation.
- Disable debug-only environment variables such as kernel serialization.
- Pin GPU power mode and avoid running unrelated GPU workloads during tests.
- Implement a benchmark command that can run outside the UI.

### Required measurements

For every generation:

- model-load time,
- voice-conditioning time,
- text and audio preprocessing,
- Talker prefill,
- Talker autoregressive decode,
- CodePredictor time,
- codec decode,
- transfer to CPU,
- post-processing and watermarking,
- file encoding,
- total wall time,
- generated duration,
- RTF,
- peak and steady VRAM,
- number of kernel launches where available,
- number of explicit synchronisations,
- time to first audio,
- tokens or acoustic frames per second.

### Exit criteria

- Ten repeatable warm runs vary by no more than 10% around the median.
- The top three latency contributors are identified.
- Results can be reproduced without the Voicebox frontend.

---

## Phase 1 — Upgrade and characterize ROCm 7.14

**Goal:** Test the new runtime without mixing it with model-code changes.

### Actions

Create isolated environments:

```text
env-a: current known-working ROCm/PyTorch stack
env-b: ROCm 7.14 + PyTorch 2.12
```

Run the identical benchmark suite in each environment.

Evaluate:

- startup and model-load time,
- warm RTF,
- memory fragmentation,
- kernel stability,
- profiler correctness,
- graph-capture availability,
- dtype behavior,
- SDPA backend availability.

PyTorch 2.12 introduces `torch.accelerator.Graph`, a device-agnostic graph API. Test this in addition to the legacy `torch.cuda.CUDAGraph` interface, which PyTorch also uses for ROCm-facing APIs.

### Exit criteria

- A written compatibility result for the active Windows target. Linux remains an explicit backlog item until test hardware is available.
- A decision to adopt, postpone or partially adopt ROCm 7.14.
- No unsupported claim that the upgrade itself provides the required 3× gain.

---

## Phase 2 — Low-risk runtime and cache improvements

**Goal:** Remove duplicated work before rewriting generation loops.

### Qwen changes

- Explicitly select and log attention implementation.
- Compare FP16 and BF16.
- Compare available ROCm SDPA implementations.
- Remove unnecessary `device_map` dispatch for a single GPU.
- Use inference mode:

```python
with torch.inference_mode():
    ...
```

- Keep active voice prompts in a GPU-resident LRU cache.
- Store stable profile IDs and avoid hashing the entire reference file on every request.
- Cache tokenized reference text.
- Cache speaker embeddings and encoded reference codes.
- Preallocate reusable output and sampling tensors.

### Chatterbox changes

- Call reference conditioning once.
- Cache the prepared `Conditionals` object.
- Move cached conditionals to the chosen device and dtype once.
- Avoid reloading and resampling reference audio for every generation.
- Add a lock or immutable-per-request conditionals interface because upstream model state is mutable.
- Benchmark watermark and post-processing separately.
- Test smaller `top_k` values with a listening-quality gate.

### Expected impact

- Qwen: generally incremental, potentially 10–50% depending on current duplication.
- Chatterbox: potentially substantial improvement in fixed waiting time, especially for short prompts.

### Exit criteria

- No repeated voice-reference encoding on warm requests.
- Active prepared voices remain GPU-ready.
- Chatterbox warm time-to-first-audio is materially reduced.
- Output quality remains acceptable.

---

## Phase 3 — Static-cache conversion

**Goal:** Replace dynamic allocations and shape changes inside autoregressive generation.

### Actions

- Replace dynamic KV cache behavior with `transformers.StaticCache` or an equivalent custom cache.
- Preallocate:
  - KV caches,
  - token buffers,
  - position IDs,
  - attention masks,
  - logits buffers,
  - sampling workspaces.
- Use sequence-length buckets such as:
  - 256,
  - 512,
  - 1,024,
  - optional 2,048.
- Select the smallest compatible bucket per request.
- Keep tensor shapes stable during decoding.
- Remove repeated tensor concatenation in generation loops.
- Replace growing token histories with indexed writes into preallocated buffers.

### Exit criteria

- Stable allocations after warm-up.
- No per-token growth of the token or KV-cache tensors.
- Lower kernel-launch and allocator overhead.
- Static-cache output matches the eager baseline within defined tolerances.

### Deferred batching use case

Templated batch generation is the first real use case for cross-request
batching. The earlier deferral remains correct for interactive work: batching
is throughput-only and does not improve single-request latency. That objection
is irrelevant to an explicit batch job. One prepared voice prompt shared by
many short texts with the same reference is the ideal workload to evaluate.
When batching is reconsidered, measure it against this templated-batch use case,
including per-row EOS/runaway caps, health status, failure isolation, VRAM, and
manifest correctness, rather than against interactive latency or TTFA.

---

## Phase 4 — Qwen graph capture

**Goal:** Capture the small sequential operations that dominate Qwen inference.

### Main targets

1. **Talker single-token decode**
2. **Complete 15-step CodePredictor loop**
3. Where safe, sampling and cache writes

### Approach

- Start with manual graph capture rather than depending on full TorchInductor support.
- Use fixed input and output buffers.
- Copy new input values into captured buffers before replay.
- Use one graph per:
  - model,
  - dtype,
  - sequence bucket,
  - sampling configuration class.
- Warm up all kernels before capture.
- Add a clean eager fallback for unsupported operations.
- Validate graph output against eager output.

### Blockwise generation

Avoid synchronising the CPU after every acoustic frame.

Instead:

- replay the graph for blocks of 4–8 frames,
- keep EOS state on the GPU,
- check EOS only at block boundaries,
- trim overgenerated frames afterward.

### Exit criteria

- Graph replay is stable for at least 100 consecutive generations.
- No memory growth across repeated requests.
- Qwen warm RTF improves by at least 2× over the Phase 2 result.
- Combined improvement approaches or exceeds the 3× project target.

---

## Phase 5 — Chatterbox decode-loop rewrite

**Goal:** Remove Python and dynamic-cache overhead from Chatterbox Turbo.

### Actions

- Preallocate the generated-token buffer.
- Use static KV caches where the upstream architecture permits.
- Replace repeated concatenation with indexed writes.
- Avoid reconstructing the complete token history for logits processing.
- Maintain repetition state incrementally on the GPU.
- Capture the one-token transformer step.
- Generate in small blocks before checking EOS.
- Separate T3 generation, S3Gen and watermark timing.
- Test one versus two CFM steps with a strict quality comparison.
- Profile and optionally disable progress updates in production generation.

### Exit criteria

- Chatterbox reaches RTF ≤ 0.6 on the RX 9070 XT for the standard benchmark set.
- Voice similarity and intelligibility remain acceptable.
- The implementation has a safe eager fallback.

---

## Phase 6 — Streaming and pipeline overlap

**Goal:** Improve perceived latency and hide codec/post-processing time.

### Actions

- Add a streaming synthesis endpoint.
- Emit audio after the first validated chunk.
- Double-buffer acoustic frame batches.
- Use separate GPU streams where safe:
  - Stream A generates upcoming acoustic frames.
  - Stream B decodes the prior frame batch.
- Perform CPU encoding or playback of the previous chunk concurrently.
- Avoid full-waveform transfer until generation is complete.
- Add backpressure so slow clients do not stall the inference loop.

### Exit criteria

- Warm time to first audio below 2 seconds.
- Streaming output is artifact-free at chunk boundaries.
- Total RTF does not regress materially.
- REST and MCP callers can request streaming or complete-file output.

---

## Phase 7 — Packaging and platform integration

**Goal:** Make optimized inference installable and supportable.

### Windows

- Keep inference in a normal Python environment or dedicated runtime directory.
- Provide an installer/bootstrapper that:
  - detects the GPU,
  - detects `gfx1201`,
  - installs the correct architecture packages,
  - creates the environment,
  - validates a test kernel,
  - records diagnostics.
- Do not depend on PyInstaller for the optimized engine.
- Provide clear fallback paths:
  - ROCm,
  - DirectML where compatible,
  - CPU.

### Linux

- **Deferred backlog:** build the same engine interface against full ROCm,
  reuse identical configuration/fixtures, and backport qualified Windows work.
- Do not spend active engineering time or claim qualification until compatible
  Linux hardware is available.

### Voicebox integration

Option A:

```text
Voicebox backend calls the external AMD inference daemon.
```

Option B:

```text
Voicebox offers an "external engine" adapter compatible with any HTTP inference service.
```

Option B is preferable upstream because it is useful beyond AMD and avoids coupling Voicebox releases to a specific ROCm environment.

### Exit criteria

- One-command or guided installation.
- Automatic health check.
- Version and capability endpoint.
- Logs identify runtime, GPU, dtype, attention backend, cache mode and graph status.
- Uninstall and environment reset are supported.

---

## Phase 8 — Advanced and research-grade optimization

These items should begin only after graph capture and static caching are exhausted.

### Candidates

- FP8 where supported and quality-safe.
- Per-module mixed precision.
- Weight-only quantization.
- Quantizing Talker and CodePredictor independently.
- Custom Triton or HIP kernels for dominant operations.
- Vulkan or GGML backend.
- 0.6B draft model with 1.7B speculative verification.
- Distillation of 1.7B quality into a smaller model.
- Partially parallel CodePredictor replacement.
- Fine-tuning a smaller model for a small set of recurring cloned voices.

### Decision rule

Do not start custom-kernel or retraining work until profiling shows that graph replay and cache optimizations are no longer the dominant available gains.

---

## 6. Test approach

## 6.1 Benchmark corpus

Use a fixed, version-controlled corpus.

### Reference voices

At least three profiles:

1. clean male voice,
2. clean female voice,
3. difficult sample with room noise or expressive delivery.

For each profile retain:

- original WAV,
- exact transcript,
- duration,
- sample rate,
- loudness,
- hash,
- expected language.

Production performance runs use MP3 inputs of varying duration with an exact
transcript for every sample. The reference changes between consecutive
requests; a separate cache-reuse experiment may revisit saved voices.

### Text sets

Use the following production character buckets. Text changes on every request;
fixed repeated text remains a separately labeled best-case microbenchmark.

| Bucket | Exact size | Purpose |
|---|---:|---|
| Short | 100–399 characters | Fixed-cost and interactive latency |
| Medium | 400–899 characters | Normal production generation |
| Long | 900–1,500 characters | Decode throughput, memory, and changing shapes |

Include:

- English and German,
- punctuation,
- numbers,
- abbreviations,
- dialogue,
- expressive tags where supported,
- a fixed seed where deterministic behavior is available.

---

## 6.2 Run protocol

For each test configuration:

1. Restart the inference process for cold-start measurements.
2. Load the model once.
3. Run three unmeasured warm-ups.
4. Run ten measured warm generations per production character bucket (30
   total) while rotating text, seed, and reference sample.
5. Report median, p90 and worst run.
6. Repeat after switching voices.
7. Repeat after switching engines.
8. Run a 100-generation stability test for shortlisted configurations.
9. Run a long-form generation to test memory growth and chunking.

Record both:

- model-only time,
- end-to-end API time.

---

## 6.3 Test matrix

Minimum matrix:

| Dimension | Values |
|---|---|
| OS | Windows 11 (active); Linux (deferred backlog) |
| Runtime | Current stack, ROCm 7.14 |
| Engine | Qwen 0.6B, Qwen 1.7B, Chatterbox Turbo |
| Dtype | FP16, BF16 |
| Attention | Eager, SDPA variants available on the runtime |
| Cache | Dynamic, static |
| Execution | Eager, graph |
| Voice mode | Full ICL, x-vector-only where supported |
| Request | Cold, first warm, stable warm |
| Output | Complete, streaming |

Only change one major factor at a time until interactions are intentionally tested.

---

## 6.4 Performance metrics

Primary:

- conventional RTF,
- time to first audio,
- warm request latency,
- acoustic frames per second,
- p90 latency.

Secondary:

- model-load time,
- prompt-preparation time,
- GPU utilization,
- VRAM peak,
- VRAM after repeated requests,
- CPU utilization,
- kernel count,
- synchronization count,
- audio encoding time.

Stability:

- crash rate,
- failed generation rate,
- memory growth,
- graph invalidation rate,
- fallback rate.

---

## 6.5 Quality validation

Performance changes must pass three layers.

### Automated signal checks

- sample rate,
- duration,
- clipping,
- NaN or silent output,
- loudness range,
- unexpected truncation,
- excessive leading or trailing silence.

### ASR intelligibility check

Transcribe generated audio with one fixed STT model and calculate:

- word error rate,
- missing final words,
- repeated phrases,
- number pronunciation errors.

ASR is not a voice-quality metric, but it catches intelligibility regressions.

### Human listening test

Use blind A/B comparisons for:

- voice similarity,
- naturalness,
- pronunciation,
- emotional consistency,
- artifacts,
- preference.

For any risky optimization, use at least five repeated prompt comparisons across the three reference voices.

A speed improvement should be rejected if it produces a clearly noticeable quality loss unless it is exposed as an explicit fast mode.

---

## 6.6 Result format

Every experiment should produce one machine-readable record:

```json
{
  "timestamp": "2026-07-30T10:00:00+02:00",
  "git_commit": "abc123",
  "os": "windows-11",
  "gpu": "AMD Radeon RX 9070 XT",
  "gfx": "gfx1201",
  "rocm": "7.14.0",
  "pytorch": "2.12.0+rocm7.14.0",
  "engine": "qwen3-tts",
  "model": "1.7B-base",
  "dtype": "fp16",
  "attention": "sdpa-ck",
  "cache": "static",
  "graph": true,
  "voice_id": "benchmark-male-clean",
  "text_id": "short-de-01",
  "seed": 1234,
  "audio_seconds": 12.8,
  "total_seconds": 7.1,
  "rtf": 0.555,
  "ttfa_seconds": 1.2,
  "peak_vram_mb": 9320,
  "quality_status": "pass"
}
```

Generate Markdown and CSV summaries from these records.

---

## 7. Prioritized implementation backlog

### Priority 0

- Reliable benchmark harness
- Stage timers
- Version and capability logging
- Current versus ROCm 7.14 comparison
- Real Dynamo detection
- Chatterbox prepared-conditionals cache

### Priority 1

- FP16 versus BF16
- GPU-resident Qwen voice cache
- Static token buffers
- Static KV caches
- Remove per-frame CPU synchronisation

### Priority 2

- Qwen Talker graph
- Qwen full CodePredictor graph
- Blockwise EOS
- Chatterbox decode-step graph

### Priority 3

- Streaming
- Overlapped codec decode
- External AMD inference daemon packaging
- Voicebox external-engine adapter

### Priority 4

- Quantization
- Custom kernels
- Vulkan/GGML
- Speculative generation
- Distillation

---

## 8. Success gates

### Gate A — Runtime viability

Proceed with ROCm 7.14 when:

- Qwen and Chatterbox run without correctness failures,
- profiling is usable,
- graph capture works for representative operations,
- performance is no worse than the current stack.

### Gate B — Architecture viability

Proceed with the external inference daemon when:

- it preserves Voicebox API compatibility,
- it enables real graph/compiler experimentation,
- installation can be automated.

### Gate C — Qwen target

The project meets its minimum Qwen objective when:

- median warm RTF is ≤ 1.3,
- p90 is ≤ 1.5,
- no material voice-quality regression is detected,
- 100 repeated generations complete without memory growth or failure.

### Gate D — Product viability

The optimized backend is ready for normal use when:

- installation and diagnostics are repeatable,
- unsupported configurations fail clearly,
- eager fallback works,
- REST and MCP behavior remain stable,
- results are reproducible on the active Windows target. Linux reproduction is
  a later backlog gate once it becomes testable.

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| Windows ROCm supports only part of the Linux stack | Capability detection, explicit support matrix and eager fallbacks |
| Graph capture fails on dynamic operations | Fixed-shape buckets, manual buffers and partial graph capture |
| PyInstaller blocks compiler features | External normal-Python inference process |
| Upstream packages change internal APIs | Pin versions and isolate engine adapters |
| Fast mode reduces voice quality | Blind A/B tests and explicit quality modes |
| GPU cache consumes too much VRAM | Bounded LRU cache with per-profile size accounting |
| Upstream Voicebox rejects invasive changes | Keep engine service independently usable and submit small PRs |
| Benchmarks optimize one prompt only | Fixed multi-voice, multi-length corpus |
| Deferred Windows work later needs Linux backporting | Preserve capability gates, fixtures, and skipped-work notes; qualify on Linux only when hardware exists |

---

## 10. Recommended PR strategy

Do not submit one large "AMD optimization" pull request.

Prefer a sequence of independently useful changes:

1. Add benchmark and stage instrumentation.
2. Add explicit runtime capability reporting.
3. Cache Chatterbox prepared conditionals.
4. Improve Qwen prompt-cache residency.
5. Add an external inference-engine adapter.
6. Add optional static-cache support.
7. Add optional graph execution behind capability flags.
8. Add ROCm Windows documentation and automated validation.

This increases the chance of upstream acceptance and keeps the optimization work usable in a fork if later PRs are rejected.

---

## 11. Recommended immediate next steps

1. Build a standalone benchmark script around the existing Voicebox backends.
2. Record the current Windows baseline.
3. Create a clean ROCm 7.14 / PyTorch 2.12 environment.
4. Compare FP16 and BF16 before any deeper rewrite.
5. Implement Chatterbox prepared-conditionals caching.
6. Prove a minimal HIP/PyTorch graph replay on the RX 9070 XT.
7. Port Qwen static caches.
8. Capture the Talker and CodePredictor loops.
9. Add blockwise EOS and streaming.
10. Integrate the optimized daemon through a stable HTTP engine adapter.

---

## 12. References

- Voicebox repository: https://github.com/jamiepine/voicebox
- Voicebox architecture: https://github.com/jamiepine/voicebox/blob/main/docs/content/docs/developer/architecture.mdx
- Voicebox PyInstaller Dynamo stub: https://github.com/jamiepine/voicebox/blob/main/backend/pyi_rth_torch_compiler_disable.py
- ROCm 7.14 release notes: https://rocm.docs.amd.com/en/docs-7.14.0/about/release-notes.html
- PyTorch 2.12 release: https://pytorch.org/blog/pytorch-2-12-release-blog/
- PyTorch accelerator graph API: https://docs.pytorch.org/docs/2.12/generated/torch.accelerator.Graph.html
- AMD Radeon and Ryzen compatibility documentation: https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/
