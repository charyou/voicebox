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
| Phase 3+ | CodePredictor graph spike complete; experimental gate open | A Qwen-specific, opt-in StaticCache plus legacy CUDAGraph implementation measured 2.04–2.31× over baseline D across all buckets and passed a 100-generation no-growth/no-fallback soak. Long-bucket WER regressed beyond the 5% relative gate, so it is not a default. Chunk batching remains a separate long-form diagnostic pending listening. |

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

Chatterbox on 7.2.1 is length dependent: T3 is 84.7% for 100–400 characters,
while S3Gen waveform reconstruction is 59.8–60.1% for 400–1500 characters.
Reference conditioning remains below 1%. This corrects the earlier fixed-shape
assumption that T3 is always the first Chatterbox target.

## Quality and UI gates

All valid baseline WAVs passed finite/non-silent/duration/peak/sample-rate
checks. The apparent long-bucket WER near 0.594 was caused by the old evaluator
using one Whisper window for 60–72 second WAVs. Segmented Whisper-small gives
long-bucket median WER 0.043, no loop or tail-drop flags, and plausible
duration/frame ratios. A two-chunk padded batch measured 119.149 ms/frame
(IQR 29.685) versus 166.393 (IQR 34.118), with median WER 0.040 and zero
loop/tail flags; crossfade/prosody listening is still open. The serial chunk
helper produced one 677-second runaway and is unsafe for this path.

The graph path meets a 2× engineering speed gate against baseline D in all
three buckets and reaches median RTF below 1.0, but it does not pass the full
quality gate. Graph production median WER was 0.0609 overall; short and medium
comparisons passed, while long WER was 0.0526 versus baseline 0.0430. There
were no loop/tail flags and all waveform checks passed. Keep graph mode opt-in
and do not build the new UI or runtime dropdown yet.

## Exact continuation order

1. Blind-listen matched graph and upstream outputs, emphasizing the long bucket.
   If the quality loss is real, isolate StaticCache behavior from RNG/sampling
   parity before extending graph mode.
2. After graph quality is resolved, decide whether to proceed with graph-aware
   chunk batching. If it proceeds, sweep 2/4/6/8 across all buckets and measure
   peak VRAM; require per-row EOS/runaway caps, boundary metadata, fixed shapes,
   concurrency safety, and eager fallback. Do not capture Talker.
3. Hold Chatterbox work until a ten-per-bucket median/IQR baseline replaces its
   current `n=1` attribution. Later test T3 of chunk N+1 overlapping S3Gen of N.
4. Finish Fast CodePredictor portability on ROCm 7.2.1 and CPU/non-ROCm. Graph
   mode currently supersedes rather than composes with Fast CodePredictor.
5. Thread stable profile/revision IDs into Qwen cache keys and complete the
   multi-profile parity/VRAM test.
6. Keep all Linux execution, tests, packaging, profiler work, and backporting
   in the backlog until hardware is available.
