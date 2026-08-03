# ROCm 7.14 Windows evaluation

**Checked:** 2026-08-03  
**Host:** Windows 11 `10.0.26200`, Radeon RX 9070 XT (`gfx1201`, 16 GiB)  
**Active decision:** use ROCm 7.14/Torch 2.12 for Qwen; keep Chatterbox on
ROCm 7.2.1/Torch 2.9.1. Linux is deferred to the backlog because it cannot be
tested on available hardware.

Raw WAVs and machine-readable results are intentionally local and ignored
under `backend/tests/results/`. This document records the reproducible facts
needed by a clean session without committing user audio or benchmark output.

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
Voicebox adapter and queue expose only scalar requests today. A benchmark-local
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

## Testable hypotheses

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

## High-leverage options ranked by expected gain versus effort

| Rank | Option | Expected gain | Effort/risk | Evidence-based disposition |
|---:|---|---|---|---|
| 1 | Productize Qwen chunk batching with bounded shapes, crossfade, per-row EOS, and quality gates | Measured 1.40× on the long bucket | Medium; adapter/queue contract plus listening and runaway gates | Next Qwen experiment; batching must settle shapes before graphs |
| 2 | Bounded batching informed by the two-process saturation result | Two workers delivered 1.63× aggregate throughput, proving reclaimable interleaving opportunity | Medium; sublinear scaling shows real contention too | Use as batching evidence; cross-request queue batching remains deferred |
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

The product gate is **not met**. The stable Qwen evidence is about 1.36× from
the runtime plus 1.079× from opt-in Fast CodePredictor, and Chatterbox 7.14 is a
regression. A single 2.42× changing-shape outlier improvement over 7.2.1 is not
a stable cross-bucket 2× backend. Therefore no new UI or ROCm version dropdown
was built. Once a stable 2× result passes quality and 100-generation gates, the
minimal interface can reuse the existing profiles and queue and add an
engine-worker runtime selector (7.14 Qwen, 7.2.1 Chatterbox by default).

## Target framing

The currently observed request-level ranges are roughly RTF 1.8–2.7 for Qwen
and 0.66–1.46 for Chatterbox. A 2× Qwen improvement would therefore land at
approximately RTF 0.9–1.35: broadly the existing Chatterbox range, not an
unprecedented product state. Future readers should judge the 2× gate against
that practical endpoint and the quality gate, not as an abstract multiplier.
