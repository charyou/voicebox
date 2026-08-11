# AMD/ROCm roadmap status

**Updated:** 2026-08-10
**Canonical plan:** `ROADMAP.md`  
**Detailed current evidence:** `ROCM-714-EVALUATION.md`
**Imported historical snapshot:** `Roadmap-Initial.md`

`ROADMAP.md` is the canonical plan. `Roadmap-Initial.md` preserves the earlier
import but is no longer byte-identical: the user changed platform scope on
2026-08-03. Linux execution, Linux tests, and Linux-specific optimization are
now a recoverable backlog and do not block active Windows phases. Do not spend
time on Linux until compatible test hardware exists.

The roadmap remains a hypothesis and ordering document, not evidence.
Historical filenames such as `Handsoff-Phase1.MD` do not redefine canonical
phase numbers.

## Phase status

| Canonical phase | Status | Evidence and remaining gate |
|---|---|---|
| Phase 0 — baseline | Complete for the active Windows gate; normalized production series recorded | The harness now makes ms/generated acoustic frame primary, enforces ten observations per compared bucket, reports median/IQR and frames, and checkpoints each request. A 30-request ROCm 7.14 Qwen baseline is complete. Segmented fixed ASR, pause plots, duration/frame expectations, and loop/tail diagnostics replace the defective one-window long-form evaluation. |
| Phase 1 — ROCm 7.14 characterization | Complete for the active Windows scope; engine-scoped adoption | Isolated 7.2.1/2.9.1 and 7.14/2.12 environments, matched realistic workload, dtype/attention A/B, allocator, graph, compiler, profiler, and sparsity probes are recorded. Use 7.14 for Qwen; keep Chatterbox on 7.2.1. Linux is backlog, not an active exit criterion. |
| Phase 2 — low-risk runtime/cache | In progress | Qwen prompt caching is bounded and functional. SDPA is decisively better than eager. Full FP16 is rejected as a default. Stable profile/revision cache keys, reusable output/sampling buffers, and single-GPU `device_map` removal remain open. Chatterbox prepared conditioning is still low leverage. |
| Phase 3+ | Both graph paths research-only; upstream restored as product default | CodePredictor graph retains its 2.04–2.31× mechanism evidence, but a new audio-retaining varying-shape soak reproduced two catastrophic one-phrase omissions at WER 0.960, including a byte-identical fresh-process seed-42 reproduction. Talker request 6 still reaches capacity after H1–H5 guards. Batching remains blocked until state hygiene is clean. |

## Standalone studio and batching target

`tools/studio/app.py` now provides the no-compile HTTP research harness and
templated batch workflow. It reuses the existing FastAPI profiles, history,
audio routes, retry/cancel operations, and serial TTS slot; it does not import
an engine, load a second model, or create another store. Generation rows now
persist exact acoustic frames, inference ms/frame, inference/total RTF, and
wall components for the API, and the shared flag endpoint appends reproducible
records to `data/flagged-outputs.jsonl`.

The studio's batch workflow is orchestration over scalar queued requests, not
cross-request model batching. Templated jobs are now the first real target use
case for the deferred batching work: one prepared voice and many short texts
make throughput the actual product metric. The CodePredictor graph semantic
defect still blocks implementing that batching path; after a fix and a new
100-request audio-retaining gate, evaluate batching against studio batch jobs,
not interactive single-request latency.

## Session N+4 correction and gate result

Crash forensics found real 09:56 (117) and 11:03 (141) WATCHDOG dumps. The
older CodePredictor 30-run spans 11:03 at request 27, whose WER and latency were
ordinary; every explicitly N+3-labelled run is after both events. Later WER
events were old-dump re-reports. The single Talker WER-0.4235 omitted-middle
clip is withdrawn as independent evidence because it did not reproduce, not
because the crash explained it.

The full-graph speed table below is contaminated by the rejected CodePredictor
generator and superseded for qualification. Record-based deconfounding models
the qualified combination at 54.657/54.089/52.681 ms/frame, 2.86×/2.90×/3.16×
over baseline D, approximate RTF 0.683/0.676/0.659, and marginal
1.40×/1.36×/1.37× over CodePredictor graph. Talker alone is an approximately
1.84× Amdahl estimate, not a direct clean measurement.

Talker H4 was eliminated because upstream also calls `StaticCache.update()`.
Permanent pointer assertions and the reproduced run eliminate H1; installed
Transformers resets cache tensors in place and the zero-tail probes eliminate
H2; sequence length is now in the mask key and H3 still reproduces; request
epochs eliminate H5. The crash-free six-request run still hit 2,048 at request
6 and safely retried to 834 frames.

The default graph completed two changing-shape 100-request runs with one
capture, zero fallbacks/health failures, no live-memory growth, and no actual
device event. The audio run nevertheless had two reproduced WER-0.960 semantic
omissions (requests 1 and 61); seed 42 reproduced byte-identically fresh.
Therefore upstream is restored as the application/backend default and graph is
explicit research mode. The UI is now built with the three product-visible
modes, persistent profiles, surfaced runtime events, and blind matched A/B.

Exact next action: debug the CodePredictor graph omission reproducer, then
repeat an audio-retaining varying-shape 100-generation gate. Do not batch while
the shipped graph state class is unresolved.

## Windows ROCm 7.14 decision

Qwen production-shape evidence favors 7.14 over 7.2.1:

| Bucket | Wall reduction | Normalized acoustic-throughput gain | 7.2.1 → 7.14 waveform reconstruction |
|---|---:|---:|---:|
| 100–400 | 18.0% | 19.4% | 4.742 → 0.041 s |
| 400–900 | 58.7% | 148.5% | 92.293 → 0.474 s |
| 900–1500 | 36.6% | 47.3% | 68.848 → 0.905 s |

These are superseded changing-shape single observations with drifting output
length, not A/B evidence. They remain historical shape-smoke records only.
Chatterbox retains its earlier 7.14 regression and stays on 7.2.1.

## ROCm/PyTorch feature result

- FP16 and BF16 SDPA execute, but full-model FP16 normalized throughput was
  `-1.0%`, `+21.1%`, and `-7.1%` across the three buckets; long wall time and
  peak memory regressed. Keep BF16 by default.
- Eager attention reduced throughput by `32.4%`, `33.7%`, and `22.2%` versus
  SDPA. Keep SDPA.
- `torch.cuda.CUDAGraph` capture/replay passes for a real full-ICL 1.7B
  CodePredictor residual loop. The component microbenchmark was 7.15× faster;
  the production graph path was 2.04–2.31× faster end to end.
- `torch.accelerator.Graph` construction fails on native Windows HIP.
- `torch.compile` fails because no working Triton installation exists. Do not
  force Linux-only Triton into Windows.
- PyTorch profiler exposes zero GPU events on this native Windows stack.
- Expandable allocator segments pass a smoke but show no small-test reserved
  memory improvement; treat as a stability experiment.
- FP16 2:4 semi-structured compression access-violates in `torch_hip.dll` on
  gfx1201. Treat it as unsafe and blacklisted.

See `ROCM-714-EVALUATION.md` for commands, exact stage results, official-source
links, quality results, hypotheses, and ranked leverage options.

## Production bottlenecks

Qwen BF16/SDPA on 7.14 spends 95–98% of request wall in AR decode including
MTP/CodePredictor. Baseline D is 156.140, 156.882, and 166.393 median ms/frame
for the three buckets. The residual CodePredictor consists of 15 serial
Python/Transformers codebooks after the Talker's first codebook. A real
CodePredictor-only graph reduced the component microbenchmark from 138.848 to
19.412 ms (7.15×) and production medians to 76.663, 73.742, and 72.081
ms/frame (2.04×, 2.13×, and 2.31×). This is strong functional evidence that
launch overhead is material on gfx1201. It does not supply exact launch counts,
active-kernel time, occupancy, or compute-versus-memory counters.

The Amdahl attribution after CodePredictor-only graph was approximately 34%
CodePredictor, 59% Talker, and 7% other, so Talker was the correct next scope.
A fixed-StaticCache, single-capture Talker experiment measured final medians of
39.938/39.372/38.915 ms/frame (IQR 0.682/0.511/0.222), or
3.91×/3.99×/4.28× versus baseline D and 1.92×/1.87×/1.85× versus
CodePredictor-only. Median RTF was 0.509/0.497/0.488, peak allocation 5.216 GiB,
and all 30 waveform checks passed. That run included a later-rejected separate
graph-generator reset, so it is not a clean marginal Talker qualification. An
unconfounded six-request diagnostic with the qualified CodePredictor RNG path
ran request 6 to Talker's 2,048-position capacity; whole-request fallback then
returned the correct 834-frame output. Together with the reused-clip omission,
this is a model-library/fixed-cache correctness finding.

Chatterbox on 7.2.1 is length dependent: T3 is 84.7% for 100–400 characters,
while S3Gen waveform reconstruction is 59.8–60.1% for 400–1500 characters.
Reference conditioning remains below 1%. This corrects the earlier fixed-shape
assumption that T3 is always the first Chatterbox target.

## Session N+3 historical quality and UI gates (superseded by N+4 above)

All valid baseline WAVs passed finite/non-silent/duration/peak/sample-rate
checks. The apparent long-bucket WER near 0.594 was caused by the old evaluator
using one Whisper window for 60–72 second WAVs. Segmented Whisper-small gives
long-bucket median WER 0.043, no loop or tail-drop flags, and plausible
duration/frame ratios. A two-chunk padded batch measured 119.149 ms/frame
(IQR 29.685) versus 166.393 (IQR 34.118), with median WER 0.040 and zero
loop/tail flags; crossfade/prosody listening is still open. The serial chunk
helper produced one 677-second runaway and is unsafe for this path.

Baseline D and the CodePredictor graph used the same 30 text/seed/reference
triples. Long WER distributions overlap substantially: baseline median/Q1/Q3/
IQR was 0.0430/0.0301/0.0502/0.0202 and graph was
0.0526/0.0206/0.0753/0.0547. Six clips worsened and four improved; the paired
median delta was +0.0155. This does not establish a regression. CodePredictor
graph is therefore the supported product default, with eager fallback.

The UI gate is open: CodePredictor graph is 2.04–2.31× faster than baseline D,
all bucket medians are below RTF 1.0, and the 100-run soak passed. Recommend a
minimal later interface that reuses FastAPI routes, persistent custom voice
profiles with sample/transcript upload, and the serial queue, adding an
`upstream`/`fast`/`graph` selector rather than a ROCm-version dropdown. No UI
was built in this session.

## Session N+3 historical continuation order (superseded by N+4 above)

1. Run the bounded CodePredictor-graph batch sweep at 2/4/6/8 across every
   bucket. Measure peak VRAM and require per-row EOS/runaway caps, boundary
   metadata, fixed shapes, concurrency safety, and eager fallback.
2. Keep `full-graph` research-only. Its one-capture Talker result reached
   39.938/39.372/38.915 ms/frame but failed reused-state quality: long median
   WER 0.0994 and one WER 0.424 content omission versus 0.029 for the exact
   fresh-graph clip. A corrected-RNG six-request diagnostic independently hit
   the 2,048-position capacity on request 6. Do not stack batching onto this
   path.
3. Hold Chatterbox work until a ten-per-bucket median/IQR baseline replaces its
   current `n=1` attribution. Later test T3 of chunk N+1 overlapping S3Gen of N.
4. Finish Fast CodePredictor portability on ROCm 7.2.1 and CPU/non-ROCm. Graph
   mode currently supersedes rather than composes with Fast CodePredictor.
5. Thread stable profile/revision IDs into Qwen cache keys and complete the
   multi-profile parity/VRAM test.
6. Keep all Linux execution, tests, packaging, profiler work, and backporting
   in the backlog until hardware is available.
