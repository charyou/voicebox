# ROCm 7.14 Windows evaluation

**Checked:** 2026-08-11
**Host:** Windows 11 `10.0.26200`, Radeon RX 9070 XT (`gfx1201`, 16 GiB)  
**Active decision:** use ROCm 7.14/Torch 2.12 for Qwen; keep Chatterbox on
ROCm 7.2.1/Torch 2.9.1. Linux is deferred to the backlog because it cannot be
tested on available hardware.

Raw WAVs and machine-readable results are intentionally local and ignored
under `backend/tests/results/`. This document records the reproducible facts
needed by a clean session without committing user audio or benchmark output.

## Session N+5: bounded upstream batching and graph root-cause narrowing

The product-safe implementation now batches complete Qwen rows with upstream
generation, independently of both unsafe graph modes. One resident 1.7B model,
one serial GPU slot, prepared-voice reuse, per-row EOS and compatible-shape
grouping support B1/B2/B4. A bounded screen used one warmup plus four rows per
batch size (13 requests maximum, about 2.5 minutes):

| Size | Tensor calls | Audio | Inference | RTF | ms/frame | Throughput vs B1 |
|---|---:|---:|---:|---:|---:|---:|
| B1 | 4 | 17.680 s | 37.432 s | 2.117 | 169.376 | 1.00x |
| B2 | 2 | 17.840 s | 21.003 s | 1.177 | 94.182 | 1.78x |
| B4 | 1 | 17.200 s | 13.511 s | 0.786 | 62.844 | 2.77x |

All 12 retained WAVs were finite, non-silent, non-clipped mono 24 kHz PCM16.
Fixed Whisper-small B1/B2/B4 median WER was 0.111/0.111/0.194 and median CER
was 0/0/0.013. Paired median WER deltas for B2-B1 and B4-B1 were both zero;
model-name and punctuation normalization explains much of the residual WER.
This is a small same-voice throughput screen, not a varied-voice or long-form
quality qualification. Human splice, prosody and voice-similarity listening
remain open, as do stricter per-row runaway caps.

The seed-42 graph probe compared the existing graph with an eager execution
using exactly the same `StaticCache`: every tested frame/head logit comparison,
deterministic token case and 24 stochastic cases matched exactly. Comparing
that path to upstream `DynamicCache` diverged at residual codebook 1, with
logit differences already at frame 0. The current defect is therefore the
cache substitution, not graph replay or a stale captured output buffer. A
duration-only guard cannot qualify graph: the two N+4 WER-0.960 failures had
normal actual/expected ratios of 0.988 and 1.054. Upstream remains the default.

Native PyTorch masked SDPA with `enable_gqa=True` was slower than explicit
repeat-KV in every tested serving-representative case: 0.238x/0.376x/0.436x at
decode lengths 64/256/1024 and 0.353x for prefill 128. BF16 numerical deltas
were small, but performance rejects the change. Keep the installed repeat-KV
masked-attention path.

Serving verification reported Torch 2.12 + ROCm/HIP 7.14, actual model tensor
device `cuda:0` (the PyTorch ROCm namespace), roughly 4.1 GiB allocated, and
one Python model owner. AMD Adrenalin showed roughly 80-85% GPU activity and
86-88 W board power during a diagnostic generation. The HTTP metric remains
truthfully null for GPU busy because `amdsmi` is absent. Both repository venvs
resolve to an existing Python 3.12 runtime and executed the focused tests.

## What ROCm 7.14 adds, and what works here

Official facts were rechecked against the
[ROCm 7.14 release notes](https://rocm.docs.amd.com/en/docs-7.14.0/about/release-notes.html),
[PyTorch 2.12 release notes](https://pytorch.org/blog/pytorch-2-12-release-blog/),
and the
[Radeon/Ryzen Windows requirements](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/shared/hipsdk/reference/system-requirements.html).
ROCm 7.14 moves to modular TheRock packages, adds PyTorch 2.12, expands HIP and
profiling APIs, and brings PyTorch ROCm features including expandable allocator
segments and hipSPARSELt enablement. Availability in a release note is not
proof that a feature works on native Windows gfx1201.

| Feature | Local result | Decision |
|---|---|---|
| Modular `gfx1201` packages | Passed after installing both `rocm[libraries,device-gfx1201]` and `torch[device-gfx1201]` extras | Required installation contract |
| FP16/BF16 kernels and SDPA | Finite outputs in both dtypes; 100-call SDPA microcheck averaged 0.033 ms FP16 and 0.818 ms BF16 after warmup | Capability only; model A/B overrides the microcheck |
| `torch.cuda.CUDAGraph` | Capture and replay passed | Viable basis for later partial manual graph work |
| `torch.accelerator.Graph` | Constructor failed: `Graph is not supported on device type: cuda` | Do not use on this native Windows HIP stack |
| `torch.compile`/Inductor | Failed with `TritonMissing`; no working Windows Triton is installed | Do not force Linux-only Triton into the Windows runtime |
| PyTorch profiler ROCm backend | Simple GPU matmul produced 2 CPU events and 0 GPU events | No usable native-Windows kernel trace; counts remain null |
| Expandable allocator segments | Allocation smoke passed with `PYTORCH_ALLOC_CONF=expandable_segments:True`; the small fragmentation smoke reserved the same 40 MiB as default | Low-risk stability experiment, no measured latency/memory win yet |
| FP16 2:4 semi-structured sparsity | Access violation in `torch_hip.dll` at `_cslt_compress` | Unsafe/unsupported on gfx1201; do not retry in a model process |
| ROCprofiler 7.14 enhancements | Official component matrix still lists profiler components as Linux-only for Radeon; native PyTorch profiler exposed no GPU events | Backlog with Linux; not an active Windows option |

The semi-structured sparsity failure was a process-level crash, not a clean
capability exception. Treat that path as blacklisted until AMD documents and
tests gfx1201 support.

## Production benchmark contract added this session

The earlier stable series repeated one 441-character text, one reference, and
one seed. The new `--workload production` mode instead:

- uses texts from 100–1500 characters and reports exact buckets `100-400`,
  `400-900`, and `900-1500`;
- changes text and deterministic seed on every request;
- alternates local MP3 references of 9.618 s and 17.718 s, each with its own
  transcript and provenance;
- measures reference preparation inside every cold-reference request;
- identifies Qwen as the 12 Hz tokenizer pipeline and never pools it with a
  hypothetical 25 Hz pipeline;
- reports the seven requested normalized pipeline stages with wall time,
  request share, stage RTF, and truthful null TTFB;
- supports synchronized wall attribution and a separate deferred-event mode
  for throughput comparisons.

The existing engines return completed waveforms. Real first byte/audio is not
observable and remains null. A three-request sweep covers every bucket once but
is not a stability series. Production qualification requires 30 requests so
each bucket receives ten observations.

## Qwen stage attribution on ROCm 7.14

Configuration: Qwen3-TTS 12 Hz 1.7B Base, BF16, SDPA, full ICL, upstream
CodePredictor, cold reference preparation, one synchronized request per bucket.
All waveform checks passed.

| Bucket | Chars | Wall | RTF | Cold process load + first warmup | Text | Reference | AR prefill | AR decode + MTP | Waveform | Post/I/O/framework |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 100–400 | 322 | 33.72 s | 1.833 | 63.09 s | <0.01% | 0.22% | 0.13% | **97.73%** | 0.35% | 1.56% |
| 400–900 | 441 | 65.45 s | 2.700 | 63.09 s | <0.01% | 0.30% | 0.08% | **95.32%** | 2.91% | 1.38% |
| 900–1500 | 1119 | 165.09 s | 2.677 | 63.09 s | <0.01% | 0.08% | 0.03% | **96.95%** | 1.54% | 1.40% |

Within AR decode, CodePredictor was 24.53 s, 46.03 s, and 118.27 s. The
remaining Talker backbone was 8.58 s, 16.61 s, and 42.34 s. Reference caching,
tokenization, and attention prefill cannot provide the missing 2× while this
distribution holds.

## Session N+1 diagnosis: normalized baseline, quality, and loop structure

> **Historical decision record:** the unresolved/blocked graph statements in
> this section describe the 2026-08-03 evidence state. The 2026-08-10 graph
> experiment later in this document supersedes their ordering without changing
> the raw measurements.

The comparison contract is now enforced by the harness: inference
milliseconds per generated acoustic frame is primary; every comparison needs
at least ten observations in each selected bucket and reports median, Q1, Q3,
and IQR. Generated frames accompany every run. Request wall time and RTF remain
secondary. Records are checkpointed after every completed request so an
interrupted or runaway long-form run cannot erase earlier observations.

The first valid ROCm 7.14 BF16/SDPA production series used 30 measured requests
(ten per bucket):

| Bucket | Median ms/frame | IQR | Median frames | Frame IQR | Median wall | Median RTF |
|---|---:|---:|---:|---:|---:|---:|
| 100–400 | 156.140 | 43.272 | 224.5 | 50.2 | 36.748 s | 1.963 |
| 400–900 | 156.882 | 21.031 | 420.5 | 201.5 | 65.854 s | 1.970 |
| 900–1500 | 166.393 | 34.118 | 832.0 | 45.2 | 145.999 s | 2.084 |

The reported long-bucket WER near 0.594 was an evaluator defect, not a Qwen
generation defect. The old evaluator passed an entire 60–72 second WAV through
one Whisper window and silently omitted audio after the model's roughly
30-second context. Fixed 28-second segmented Whisper-small evaluation gives
long-bucket median WER 0.043, no loop flags, no tail-drop flags, and zero
estimated missing final words. Median generated/expected duration ratio is
1.026 (range 0.885–1.111), and median generated/expected 12 Hz frame ratio is
1.068 (range 0.922–1.157). Median longest internal pause is 0.56 s and the
maximum is 0.72 s. The pause distribution is saved with the ignored local
quality results. Therefore the 145.999-second baseline median is slow but is
not mostly time spent generating unusable output.

The CodePredictor diagnosis distinguishes one Talker-produced first codebook
from 15 residual CodePredictor codebooks. The residual dimension is serial
Python/Transformers generation, not batched: every acoustic frame performs 15
residual model forwards and 16 CodePredictor completion polls. Across the 30
requests, each residual layer is nearly uniform at about 6.7–7.1 ms/call.
Summed residual-layer HIP event spans cover 90.3–90.7% of CodePredictor wall;
only about 10.8–11.3 ms per acoustic-frame call remains outside those layer
regions. This rules out Python work *outside* the residual forwards as the
dominant cost, but it does not separate kernel execution from launch gaps
*inside* each forward. The required compute-bound versus memory-bandwidth-bound
versus launch-overhead-bound classification is therefore **unresolved on this
stack**. Native Windows profiling cannot provide exact launches, active-kernel
time, or compute/memory counters because the PyTorch profiler exposes no GPU
activities. Graph work remains blocked rather than being justified by an
invented classification.

Outer HIP event spans divided by wall are approximately 1.00 for AR and can
slightly exceed 1.00 for nested CodePredictor measurements. These are elapsed
stream intervals, not active-kernel occupancy: HIP events include idle gaps
between kernels. Consequently they are retained as raw event-span coverage but
are not reported as a GPU busy fraction, and wall minus event span is not
misrepresented as pure launch overhead.

| Bucket | AR event span / wall | CodePredictor event span / wall | Valid GPU busy fraction |
|---|---:|---:|---|
| 100–400 | 1.000006 | 1.002310 | Unobservable with elapsed HIP event pairs |
| 400–900 | 1.000011 | 1.002474 | Unobservable with elapsed HIP event pairs |
| 900–1500 | 1.000019 | 1.002362 | Unobservable with elapsed HIP event pairs |

Values above one are sufficient proof that this estimator cannot be active GPU
busy time. Task Manager/Adrenalin engine-busy readings were not used as
occupancy evidence.

Installed qwen-tts is not hardcoded to batch one. Its public clone API accepts
lists, left-pads embeddings, builds attention masks, keeps per-row unfinished
sequence state, pads finished rows, and trims each row at its stop token. The
At the time of this N+1 measurement the Voicebox adapter and queue exposed only
scalar requests; N+5 supersedes that limitation. A benchmark-local
two-chunk padded batch with 50 ms crossfade produced the following matched
long-bucket result:

| Mode | Runs | Median ms/frame | IQR | Median frames | Median wall | Median RTF | Automated quality |
|---|---:|---:|---:|---:|---:|---:|---|
| Unchunked | 10 | 166.393 | 34.118 | 832.0 | 145.999 s | 2.084 | median WER 0.043; 0 loop/tail flags |
| Two chunks, one padded batch | 10 | 119.149 | 29.685 | 830.5 | 100.659 s | 1.493 | median WER 0.040, worst 0.115; 0 loop/tail flags |

That is a 28.4% reduction in normalized latency, or 1.40× speedup, before any
graph work. It is diagnostic evidence, not a product-ready feature: a human
listening check for prosody discontinuity and crossfade artifacts is still
open. The existing serial chunk helper is unsafe for this workload: an
attempted ten-run comparison produced a 677.15-second runaway on request 7
(about ten times the expected audio and about 29 minutes of unusable
generation), timed out at nine completed WAVs, and is excluded from the A/B.

A matched tiny-shape process diagnostic then compared one ten-request worker
with two identical concurrent ten-request workers. The single worker measured
153.098 ms/frame (IQR 5.739) and 6.438 generated frames/s. Concurrent workers
measured 192.176 (IQR 33.632) and 189.630 ms/frame (IQR 34.042), but aggregate
throughput was 10.519 frames/s: **1.63× the single-worker throughput**. Scaling
is useful but sublinear. Idle/interleaving opportunity is reclaimable, while
device contention is also material; this supports building bounded batching
before graph capture. Cross-request queue batching remains throughput-only and
is deferred.

## Realistic ROCm 7.14 versus 7.2.1

> **Superseded for comparison on 2026-08-03:** the table below is retained as
> historical shape-smoke evidence, but every cell is `n=1` and generated frame
> counts drifted. It must not be used as an A/B. Replacement runs require at
> least ten observations per bucket and use median inference ms per generated
> acoustic frame plus IQR; wall and RTF are secondary.

Matched deferred-event BF16/SDPA runs used identical text/reference/seed pairs.
Output frame counts changed, so both wall time and normalized acoustic
frames/second are reported. These are one-request-per-bucket shape sweeps, not
stable medians.

| Bucket | 7.2.1 wall | 7.14 wall | Wall reduction | 7.14 normalized throughput gain | 7.2.1 → 7.14 waveform stage |
|---|---:|---:|---:|---:|---:|
| 100–400 | 57.79 s | 47.38 s | 18.0% | 19.4% | 4.742 → 0.041 s |
| 400–900 | 152.25 s | 62.90 s | 58.7% | 148.5% | 92.293 → 0.474 s |
| 900–1500 | 252.12 s | 159.83 s | 36.6% | 47.3% | 68.848 → 0.905 s |

The large 7.2.1 codec stalls are production-relevant changing-shape results,
but single observations. They must not be generalized into a stable 2× product
claim. They do strengthen the engine-scoped 7.14 adoption for Qwen.

## Dtype and attention experiments

> **FP16-versus-BF16 numbers superseded for comparison on 2026-08-03:** these
> `n=1` results are retained so the failed experiment is not lost, but output
> length drift makes them non-comparable. BF16 + SDPA remains the conservative
> operating choice pending a median/IQR replacement; this notice does not turn
> the historical values into evidence for or against a speedup.

Full-model FP16 versus BF16 on ROCm 7.14 was mixed despite the favorable SDPA
microcheck:

| Bucket | FP16 normalized throughput vs BF16 | FP16 wall vs BF16 | Output-frame change | Peak allocation |
|---|---:|---:|---:|---:|
| 100–400 | -1.0% | +0.6% | -0.4% | 4.71 GiB both |
| 400–900 | +21.1% | -14.4% | +1.7% | 4.71 → 5.04 GiB |
| 900–1500 | -7.1% | +24.2% | +15.4% | 4.77 → 5.33 GiB |

Fixed Whisper-small WER was reported as BF16/FP16 `0.040/0.020`,
`0.035/0.035`, and `0.594/0.588`, but those non-segmented values are
superseded with the rest of the `n=1` dtype comparison. The apparent long-form
failure was the evaluator's one-window truncation; the valid BF16 baseline is
documented above. FP16 is rejected as a blanket default because performance and
memory regressed on the long bucket and the token path changed. The new
`VOICEBOX_QWEN_DTYPE=fp16`/`--dtype fp16` switch remains opt-in for reproducible
experiments; CPU falls back to FP32.

Eager attention versus SDPA reduced normalized throughput by 32.4%, 33.7%, and
22.2%, and increased wall time by 46–66%. Keep SDPA. This directly contradicts
any model-card-derived assumption that eager/manual attention might be better
on this AMD Windows workload.

## Chatterbox production attribution

> **Attribution only, not an optimization A/B:** each bucket below is `n=1`.
> Chatterbox work is held until a ten-per-bucket median/IQR baseline exists.

ROCm 7.2.1 remains the selected Chatterbox runtime. One synchronized request
per bucket produced:

| Bucket | Wall | RTF | Reference | T3 AR | S3Gen waveform | Residual |
|---|---:|---:|---:|---:|---:|---:|
| 100–400 | 21.67 s | 0.662 | 0.84% | **84.68%** | 13.65% | 0.83% |
| 400–900 | 46.62 s | 1.461 | 0.94% | 38.94% | **59.75%** | 0.36% |
| 900–1500 | 57.64 s | 1.435 | 0.28% | 39.28% | **60.06%** | 0.43% |

This contradicts the old fixed 441-character series, where T3 looked dominant.
On changing medium/long production shapes, S3Gen is the first Chatterbox target.
Prepared-conditionals caching remains low leverage because reference work is
below 1%.

## Historical testable hypotheses (superseded 2026-08-10)

1. Qwen's dynamic CodePredictor loop and remaining single-token Talker decode,
   not attention prefill or reference preparation, are the only measured stages
   large enough to support a 2× target.
2. Chunk batching is a measured 1.40× long-bucket diagnostic and changes the
   shape strategy; settle its quality and production integration before graph
   capture. Static buffers/cache plus partial legacy CUDAGraph remains a later
   candidate because Inductor lacks Triton and accelerator Graph fails.
3. The model-card precision expectation does not transfer cleanly from NVIDIA:
   full FP16 changes output work and is not consistently faster on gfx1201.
4. ROCm 7.2.1 has severe changing-shape codec/workspace stalls that fixed-shape
   warm benchmarks hide; ROCm 7.14 largely removes them for these samples.
5. Chatterbox optimization priority is input-length dependent: T3 for short
   input, S3Gen for medium/long input. A single aggregate ranking is wrong.
6. Repeated MIOpen “workspace required, smaller workspace provided” warnings
   may explain cold/new-shape variance. A controlled workspace/solver-cache
   experiment is warranted before graph work is blamed for every stall.

## Historical leverage ranking (superseded 2026-08-10)

| Rank | Option | Expected gain | Effort/risk | Evidence-based disposition |
|---:|---|---|---|---|
| 1 | Productize Qwen chunk batching with bounded shapes, crossfade, per-row EOS, and quality gates | Measured 1.40× on the long bucket | Medium; adapter/queue contract plus listening and runaway gates | Next Qwen experiment; batching must settle shapes before graphs |
| 2 | Bounded batching informed by the two-process saturation result | Two workers delivered 1.63× aggregate throughput, proving reclaimable interleaving opportunity | Medium; sublinear scaling shows real contention too | Superseded by the N+5 upstream B1/B2/B4 implementation |
| 3 | Qwen static buffers plus manual legacy CUDAGraph for CodePredictor only | Potential incremental gain after batching; bottleneck class is still unresolved | High; every batch shape needs a graph, EOS/RNG/cache parity, 100-run gate | Blocked until batching settles and valid launch-vs-active-kernel evidence exists; never capture Talker this round |
| 4 | Productize/extend direct Fast CodePredictor and reduce serial host control | Proven 7.9% stable-short gain alone | Medium; portability and fallback work remains | Finish 7.2.1 and CPU/non-ROCm qualification |
| 5 | Diagnose Chatterbox S3Gen changing-shape decode/workspaces on 7.2.1 | Potentially high for 400–1500 chars, but current 60% figure is `n=1` | Medium-high; needs ten-per-bucket baseline first | Hold; later consider T3(N+1)/S3Gen(N) pipeline |
| 6 | True streaming with chunked codec overlap | Large perceived TTFB gain, limited total-wall gain for Qwen | High; endpoint and engine contract work | After generation-loop speedup; current endpoint is not streaming |
| 7 | Per-module precision experiment (CodePredictor/Talker only), keeping BF16 default | Low-to-medium, perhaps 0–15% | Medium quality/numerical risk | Full FP16 rejected; only revisit narrowly |
| 8 | Full eager attention, full FP16, full `torch.compile`, or 2:4 sparsity | Negative, blocked, or unsafe here | High/unsafe | Eager and FP16 rejected; compile blocked; sparsity blacklisted |

## Quality definition

“Very close” means: all automated waveform checks pass; fixed-ASR median WER
and CER regress by no more than 5% relative (or one word on clips too short for
a stable percentage); no final words disappear; and blinded listeners find no
consistent loss in voice similarity, naturalness, pronunciation, emotional
consistency, or artifacts. A faster change that misses the gate stays an
explicit fast mode or is rejected.

## Backend and test-interface gate

Voicebox already has FastAPI routes, persistent custom voice profiles with
sample/transcript upload, and a serial generation queue. The AMD work is still
inside the existing Python backend; there is no separate optimized ROCm daemon,
engine-scoped runtime dispatcher, or safe live 7.14/7.2 process switch.

Session N+4 built the test UI on these existing profiles, routes, and queue. It
adds request-scoped `upstream`/`fast`/`graph` selection and blind matched A/B,
not a ROCm-version dropdown or engine-worker switch. The reproduced graph
semantic defect keeps `upstream` as the application default.

## Target framing

The currently observed request-level ranges are roughly RTF 1.8–2.7 for Qwen
and 0.66–1.46 for Chatterbox. A 2× Qwen improvement would therefore land at
approximately RTF 0.9–1.35: broadly the existing Chatterbox range, not an
unprecedented product state. Future readers should judge the 2× gate against
that practical endpoint and the quality gate, not as an abstract multiplier.

## Session N+2 historical record: CodePredictor graph result (superseded by N+4)

### Scope and external evidence boundary

The current goal is research into the fastest AMD ROCm TTS path. Qwen3-TTS is
the priority vehicle; a later Voicebox or standalone-engine contribution is a
separate phase. Every measured gain is tagged by layer and every deliberate
Voicebox divergence is recorded in `COMPATIBILITY-LEDGER.md`.

`andimarafioti/faster-qwen3-tts` commit `a70afc0` was inspected from an ignored
local clone. It supports 0.6B and 1.7B Base full-ICL cloning as well as
CustomVoice. Its StaticCache/CUDAGraph work is a model-library change and is
not a drop-in Voicebox adapter. Its NVIDIA/CUDA performance reports remain
external, unverified hypotheses; none are restated as gfx1201 measurements.

The local implementation captures CodePredictor only. It never captures
Talker, which has a growing KV cache. It uses Transformers `StaticCache`, fixed
buffers, lazy shape-keyed capture, cloned output, capability checks, and an
eager scalar fallback. Graph mode supersedes rather than composes with Fast
CodePredictor: it reuses the unrolled 15-step structure while graph replay
replaces the forward calls.

### Mechanism proof

A real CodePredictor residual input intercepted from Qwen 1.7B Base full-ICL
generation captured and replayed on gfx1201. Changed input changed replayed
tokens, rejecting the simplest stale-input-buffer failure. The fixed-input
component microbenchmark was:

| Path | Median CodePredictor call |
|---|---:|
| Upstream Transformers GenerationMixin | 138.848 ms |
| StaticCache plus legacy CUDAGraph | 19.412 ms |
| Speedup | 7.15× |

The token sequences were not identical because StaticCache and replay consume
the stochastic path differently. This is mechanism evidence, not production
quality or bit-parity evidence. It strongly supports material host-launch
overhead on gfx1201, but cannot establish the external claim of an exact number
of kernels, device utilization, or active-kernel time.

### Production result against baseline D

Baseline D is ROCm 7.14/Torch 2.12, BF16, SDPA, upstream CodePredictor,
scalar, with medians 156.140/156.882/166.393 ms/generated acoustic frame. The
graph run used 30 changing text/seed/reference requests, ten in every exact
bucket:

| Bucket | Graph median ms/frame | Q1 | Q3 | IQR | Speedup vs D | Median RTF |
|---|---:|---:|---:|---:|---:|---:|
| 100–400 | 76.663 | 72.472 | 78.066 | 5.594 | 2.04× | 0.963 |
| 400–900 | 73.742 | 70.753 | 82.000 | 11.247 | 2.13× | 0.924 |
| 900–1500 | 72.081 | 70.728 | 72.610 | 1.882 | 2.31× | 0.904 |

All waveform checks passed. Graph capture count remained one, fallback count
remained zero, peak allocated VRAM was 5.330 GiB, and first/last steady
allocation was 4.165 GiB. These figures confirm a meaningful graph gain on
gfx1201 and close the null-result branch of H-EXT-1. They do not validate any
external NVIDIA speedup or occupancy assertion. H-AMD-1 is supported for the
optimized unit of work: the local 7.15× CodePredictor component result slightly
exceeds the external, unverified approximately 6.8× whole-decode report. The
2.04–2.31× end-to-end result reflects narrower graph coverage, not a silicon
verdict. Treat the remaining gap as a coverage to-do list; the comparison is
not apples-to-apples hardware evidence.

The 100-generation fixed-shape soak measured 67.953 median ms/frame, 2.418 IQR,
7.30% maximum deviation, one capture, no fallbacks, and zero allocated or
reserved-memory growth. All outputs passed waveform checks. It is stability
evidence only, not a production workload claim.

### Quality and batching decision

Segmented Whisper over the 30 graph outputs produced overall median WER 0.0609
and CER 0.0281, with no loop or tail flags. Short WER improved from 0.0744 to
0.0633 and medium from 0.0763 to 0.0572. Long WER regressed from 0.0430 to
0.0526 (22.4% relative), exceeding the defined 5% gate; long CER was 0.0244
versus 0.0209. Graph mode stays opt-in pending blind listening and a controlled
StaticCache-versus-sampling/RNG isolation.

Batch sizes 2/4/6/8 were deliberately not implemented or swept. Graph mode
already supplied all-bucket performance evidence and reached median RTF below
1.0, while its long quality result is unresolved. Stacking chunk semantics now
would confound the cause. The earlier 1.40× two-chunk result remains long-only,
with splice/prosody listening and short/medium performance open.

Project RTF is `generation wall / audio duration`; RTF 2.0 means twice as slow
as real time. The Qwen3-TTS ecosystem often uses the inverse, so our 2.0 is its
0.5. Convert before external comparisons.

### Applicability and successor-model answers

Qwen-specific and best kept scoped: the 15-residual CodePredictor layout, 12 Hz
multi-codebook organization, exact predictor heads/embeddings, and ICL prompt
handling. General autoregressive-TTS candidates for later extraction: the
StaticCache/fixed-buffer graph capture and fallback pattern, graph telemetry,
and the bounded batch contract (per-row EOS/runaway caps, fixed buckets,
concurrency safety). Do not extract until a second model demonstrates a shared
shape; Chatterbox's T3/S3Gen pipeline is different.

For a new model, the benchmark harness needs a model load/generate/voice
adapter, a definition of acoustic-frame or token normalization, observable
stage-hook mappings, reference/prompt/runaway limits, output sample-rate rules,
and model-specific quality expectations. Its production corpus, exact character
buckets, changing seeds/references, per-request checkpointing, JSONL/JSON/CSV/
Markdown outputs, waveform checks, segmented ASR, pause/loop/tail diagnostics,
and median/IQR comparison logic are reusable. A model without 12 Hz acoustic
frames must define an honest equivalent normalization rather than inherit
Qwen's frame semantics.

Upstream readiness by layer:

- Portable: ROCm runtime/install contract, BF16 plus SDPA selection evidence,
  benchmark protocol, capability checks, RNG-safe eager fallback pattern.
- Fork-local for now: Voicebox CLI selection, telemetry wiring, and the wrapper
  around qwen-tts private internals; quality has not passed for a default.
- Suitable for `faster-qwen3-tts` or qwen-tts: CodePredictor-only StaticCache/
  CUDAGraph, native Windows HIP capability handling through the CUDA namespace,
  1.7B Base full-ICL evidence, and scalar fallback. No dependency fork was
  vendored or committed.

Chatterbox one-generation waveform smokes passed in both runtimes: 28.126 s
cold wall on ROCm 7.2.1 and 48.268 s on ROCm 7.14. These `n=1` runs are
correctness checks only; keep Chatterbox on 7.2.1.

Exact next action: blind-listen graph versus upstream long outputs. If the loss
is real, isolate StaticCache from sampling/RNG behavior and repeat the long
quality gate. Only then decide whether to sweep graph-aware batches 2/4/6/8
across all buckets with measured VRAM and bounded per-row behavior.

## Session N+3 historical record: WER resolution and Talker capture (superseded by N+4)

### CodePredictor WER resolution

The baseline D and CodePredictor-graph phase-0 records match exactly on all 30
text IDs, seeds, reference hashes, and character buckets. This was a paired
comparison; the prior reports simply omitted that fact and omitted dispersion.
Segmented Whisper-small distributions were:

| Bucket/path | WER median | WER Q1 | WER Q3 | WER IQR | CER median | CER Q1 | CER Q3 | CER IQR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 100–400 baseline D | 0.0744 | 0.0400 | 0.1111 | 0.0711 | 0.0333 | 0.0050 | 0.0597 | 0.0547 |
| 100–400 CodePredictor graph | 0.0633 | 0.0300 | 0.1333 | 0.1033 | 0.0318 | 0.0129 | 0.0560 | 0.0431 |
| 400–900 baseline D | 0.0763 | 0.0570 | 0.1108 | 0.0538 | 0.0300 | 0.0264 | 0.0342 | 0.0078 |
| 400–900 CodePredictor graph | 0.0572 | 0.0526 | 0.1108 | 0.0582 | 0.0312 | 0.0268 | 0.0322 | 0.0054 |
| 900–1500 baseline D | 0.0430 | 0.0301 | 0.0502 | 0.0202 | 0.0209 | 0.0185 | 0.0265 | 0.0080 |
| 900–1500 CodePredictor graph | 0.0526 | 0.0206 | 0.0753 | 0.0547 | 0.0244 | 0.0134 | 0.0320 | 0.0186 |

Paired WER outcomes (graph minus baseline) were: short 5 worse/2 better/3
tied, median delta +0.0100; medium 1 worse/6 better/3 tied, median delta
-0.0139; long 6 worse/4 better/0 tied, median delta +0.0155. The long IQRs
overlap substantially and the split is weak. The previously claimed long
regression is therefore not established. Blind listening remains useful
confirmation, not a promotion gate. The capability-gated CodePredictor graph
is now the Voicebox product default; benchmark baseline D remains explicit
upstream mode.

`backend.benchmarks.phase1` now emits WER/CER median, Q1, Q3, and IQR overall
and by bucket, and records seed/reference hash in each analysis so future paired
checks do not depend on reconstructing phase-0 identity.

### Talker mechanism and production result

Layer tag: qwen-tts model-library research. The inspected
`andimarafioti/faster-qwen3-tts` commit `a70afc0` uses one fixed Transformers
`StaticCache`, eager prefill copied into that cache, a position-indexed causal
mask table, and one position-independent single-token Talker graph. It does not
use length buckets. The local implementation followed that design, retained
the existing CodePredictor capability/fallback mechanics, and added Talker
capture/replay telemetry plus whole-request fallback.

An initial six-request diagnostic exposed a deterministic request-6 runaway;
the exact request completed normally in a fresh process. A separate registered
CodePredictor graph generator appeared to suppress it in one rerun, but the
generator experiment was later rejected on quality and removed (details
below). After restoring the qualified CodePredictor RNG behavior, a new bounded
six-request diagnostic again ran request 6 to Talker's 2,048-position capacity.
The safety path disabled graph mode, restored request RNG, and retried the whole
request upstream, returning the correct 834 frames in 190.802 s. This is direct
evidence of request-history-dependent Talker fixed-cache/position corruption.

The final 30-request path kept upstream Hugging Face Talker sampling and graphed
only the Talker transformer forward. Results versus baseline D and the current
CodePredictor-only graph were:

| Bucket | Full graph median ms/frame | Q1 | Q3 | IQR | vs baseline D | vs CP graph | Median RTF |
|---|---:|---:|---:|---:|---:|---:|---:|
| 100–400 | 39.938 | 39.534 | 40.216 | 0.682 | 3.91× | 1.92× | 0.509 |
| 400–900 | 39.372 | 39.190 | 39.701 | 0.511 | 3.99× | 1.87× | 0.497 |
| 900–1500 | 38.915 | 38.779 | 39.002 | 0.222 | 4.28× | 1.85× | 0.488 |

All 30 waveform checks passed. CodePredictor and Talker capture counts were
one, both fallback counts were zero, maximum observed Talker decode position
was 1,064, and peak allocated VRAM was 5.216 GiB. The requested capture-count
curve is flat at one; there was no recapture churn. The projected VRAM increase
did not occur in this measurement. The run included the later-rejected separate
CodePredictor generator, so these speed figures are mechanism evidence, not a
clean marginal Talker qualification against the supported graph path.

### Talker quality null result

The Talker path is rejected despite its speed. Its long WER was median/Q1/Q3/
IQR 0.0994/0.0309/0.1202/0.0893. Against CodePredictor-only, seven long clips
worsened and three improved; paired median delta was +0.0152. One matched long
clip jumped from WER 0.0176 to 0.4235 and omitted a complete middle passage,
although it retained the final sentence. The exact text/seed/reference clip in
a fresh full-graph process had WER 0.029. Replacing the custom Talker sampler
with upstream GenerationMixin produced byte-identical audio for all 30 requests
within that experiment. The corrected-RNG six-request capacity failure above
independently isolates the remaining defect to reusable Talker fixed-cache/
position state.

`full-graph` remains an explicit research mode. It is not the product default,
was not subjected to a 100-generation soak after failing quality, and must not
be combined with batching. This is the requested evidence-backed infeasibility
finding for the current Talker design.

### Rejected CodePredictor RNG experiment

Layer tag: runtime/environment. A separately registered CUDAGraph-safe
CodePredictor generator was reset from the default device generator at each
request boundary. Its 30-request production run was fast—short median/Q1/Q3/
IQR 61.944/58.524/62.655/4.131 ms/frame and long
58.315/57.837/59.072/1.235—but failed quality catastrophically under reuse.
Requests 1 and 7 both transcribed only “Guten Morgen” and scored WER/CER about
0.960/0.956. Later occurrences of the same text scored WER 0.060 and 0.020.
The exact seed-42 request in a fresh process scored WER 0.080. This proves a
reused graph-generator-state defect rather than an intrinsically bad seed. The
experiment was removed and the previously qualified CodePredictor graph RNG
behavior restored. Its speed must not replace the supported 76.663/73.742/
72.081 ms/frame evidence.

### Product and contribution decisions

The UI gate is open. The supported CodePredictor graph is 2.04–2.31× faster
than baseline D, every bucket is below RTF 1.0, and its 100-run stability gate
passed. The old CPU/eager Voicebox denominator was not rerun, so no fabricated
exact multiplier is attached. Recommended minimum UI: reuse the existing
FastAPI routes, persistent custom voice profiles with sample/transcript upload,
and serial queue; add `upstream`/`fast`/`graph` mode selection instead of a
ROCm-version dropdown. No UI was built.

A focused `faster-qwen3-tts` contribution would contain the CodePredictor graph
core from `backend/backends/qwen_predictor_graph.py`, a small genericized
selection/fallback integration derived from `qwen_optimizations.py`, and tests
for changed-input replay, repeated-process RNG behavior, scalar fallback, and ROCm's CUDA
namespace. Voicebox environment-variable/configuration and benchmark telemetry
would need to become project-native options. Evidence would include gfx1201,
native Windows HIP, 1.7B Base full-ICL, 7.15× fixed-component, 2.04–2.31×
production, 100-run soak, waveform checks, and the matched WER dispersion above.
No PR, outreach, branch, or dependency vendoring was performed.

Chatterbox `n=1` waveform smokes passed in both environments: 23.208 s on ROCm
7.2.1 and 35.950 s on ROCm 7.14, each producing 4.04 s of finite 24 kHz audio
with zero clipping. These are correctness observations, not performance
comparisons; Chatterbox remains on ROCm 7.2.1.

Exact next action: sweep CodePredictor-graph-aware batch sizes 2/4/6/8 across
all buckets with per-row EOS/runaway caps, fixed shape buckets, boundary
metadata, measured peak VRAM, concurrency safety, and eager fallback. Keep
Talker `full-graph`, UI building, streaming, Chatterbox tuning, and Linux out of
that critical path.

## Session N+4: crash forensics, graph state hygiene, and UI (2026-08-10)

### Hardware event timeline

The event log contains genuine `WATCHDOG-20260810-0956.dmp` (LiveKernelEvent
117) and `WATCHDOG-20260810-1103.dmp` (141). The supported-graph 30-run at
10:45 spans the latter during request 27, 11:03:26-11:04:29. That request was
not anomalous: WER 0.0118 and 78.281 ms/frame. Every N+3-labelled run starts
after 12:59 and therefore falls after the crash window. Events at 14:18 and
18:00 were Windows Error Reporting re-submissions whose messages pointed to
the old 09:56/11:03 dumps; they were not resets at report time. The harness now
records per-request start/completion checkpoints and filters re-reports by the
embedded dump timestamp.

The Talker request-6 capacity failure and separate-generator requests 1/7 are
unaffected. The Talker WER-0.4235 omitted-middle clip was after the reset and
cannot be blamed on it, but it occurred once and is withdrawn as independent
evidence under the reproduce-or-discard rule. Talker rejection rests on the
reproduced capacity failure.

No live captured process crossed a genuine reset, so this stack's exact
raise-versus-silent-garbage behavior could not be observed without inducing an
unsafe TDR. Both graph paths now validate a request-boundary device sentinel,
an output/replay canary, finite outputs, and cache tensor addresses, routing
any failure into the existing RNG-restored whole-request eager retry.

### Corrected Talker performance record

The former table's 39.938/39.372/38.915 ms/frame, 3.91×/3.99×/4.28×, and
0.509/0.497/0.488 RTF figures include the rejected CodePredictor generator.
They are **superseded as product qualification** and retained only as
contaminated mechanism evidence. Matched record arithmetic removes that
confound:

| Bucket | Modeled qualified full stack ms/frame | vs baseline D | Approx. RTF | Marginal vs qualified CP graph |
|---|---:|---:|---:|---:|
| 100–400 | 54.657 | 2.86× | 0.683 | 1.40× |
| 400–900 | 54.089 | 2.90× | 0.676 | 1.36× |
| 900–1500 | 52.681 | 3.16× | 0.659 | 1.37× |

These are deconfounded models (`contaminated full + qualified CP - rejected
CP`), not a clean rerun. Baseline stage shares imply about 1.84× Talker-only
speedup. That is mechanically plausible beside CodePredictor's about 4.7×:
the 1.7B backbone has real token compute and less launch-starved headroom.

### Talker bounded-debug result

Inspection of `faster-qwen3-tts` commit `a70afc0` eliminated H4: upstream also
loads prefill through `StaticCache.update()`, not direct key/value copying.
Permanent all-layer `data_ptr()` assertions stayed stable (H1); installed
Transformers resets tensors in place and all L+10 key/value probes stayed zero
(H2); sequence length was added to the mask key and failure persisted (H3);
and request epochs prove prefill belongs to the current request (H5). The
crash-free six-request reproduction still ran request 6 to position 2,048;
whole-request eager retry returned 834 frames. The 2,048 limit is the
preallocated Talker `StaticCache`/mask capacity selected before capture;
longer input needs a higher pre-capture limit and linearly more KV/mask memory.
The underlying Talker defect therefore remains unresolved below H1-H5, and no
30-run or Talker soak was performed.

### CodePredictor varying-shape result and demotion

Two 100-request changing text/seed/reference runs completed with one capture,
zero fallbacks, zero health failures, zero waveform failures, zero >3× latency
outliers, and 25.6 KiB live allocation growth. Reserved allocator memory grew
1.275 GiB as new shapes appeared (6.029 GiB at request 75, 6.044 GiB at 100),
while peak live allocation was 5.282 GiB in the audio pass and 5.802 GiB in
the first pass. The audio pass measured 74.668/74.569/74.107 median ms/frame
and RTF 0.944/0.937/0.929 across the three buckets.

Those clean operational metrics concealed a semantic failure. Overall WER
median/Q1/Q3/IQR was 0.0702/0.0353/0.0936/0.0583; CER was
0.0252/0.0148/0.0375/0.0228. Requests 1 and 61 each transcribed only "Guten
Morgen" at WER/CER 0.960/0.956 and triggered the only two tail-drop flags.
They were crash-free and above 3× median WER. Seed 42 then produced the exact
same WAV hash in a fresh graph process. Baseline D's matched 30 dispersion was
WER 0.0552/0.0400/0.0998/0.0598 and CER
0.0265/0.0182/0.0342/0.0160. Matched first-30 outcomes were WER 12 worse/14
better/4 equal, median delta 0; CER 10 worse/16 better/4 equal, median delta
-0.0030. The catastrophic tail overrides favorable medians.

This is a reproduced semantic defect in the formerly shipped graph path.
`upstream` is restored as the product/application default; `graph` and
`full-graph` are explicit research modes. N+5 later proved safe upstream
batching can proceed independently.

### UI and validation

The original frontend UI reuses existing profiles, sample/transcript uploads, routes, and the
serial queue. Normal generation exposes `upstream`/`fast`/`graph`; persisted
history and SSE expose requested/selected mode plus fallback/device events.
Blind A/B generates identical text/seed/profile under two modes, randomizes
execution and unlabeled playback order, supports back-to-back playback, and
reveals labels only on request. It adds no batching, streaming, or engine
switching. N+5 separately added true tensor batching and Podcast composition to
the standalone Studio.

Focused Python validation passed 49 tests and scoped Ruff. Frontend type-check and a
Vite production build passed (the normal `dist` path was locked, so the final
build used an ignored alternate output directory). The earlier base-Python
diagnosis was stale; N+5 confirmed both repository venv launchers resolve and
execute normally.

Exact next action: isolate why qwen-tts `StaticCache` diverges from upstream
`DynamicCache` beginning at residual codebook 1. Keep upstream default and both
graph modes research-only; after a fix, repeat the audio-retaining varying-
shape 100-generation gate. Independently qualify safe upstream batching with
varied voices, long-form Podcast input and blind human listening.
