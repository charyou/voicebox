# AMD/ROCm roadmap status

**Updated:** 2026-08-03  
**Canonical plan:** `ROADMAP.md`  
**Imported source snapshot:** `Roadmap-Initial.md`

`ROADMAP.md` is the project's canonical AMD/ROCm performance roadmap. It is a
byte-for-byte import of the user-provided `Roadmap-Initial.md` as of this
audit. Keep the imported file as provenance; make future plan edits in
`ROADMAP.md` and record evidence/status here and in `HANDSOFF.md`.

The roadmap is a hypothesis and ordering document, not evidence. A phase is
complete only when its listed exit criteria are met. Historical filenames do
not override that rule. In particular, `Handsoff-Phase1.MD` is the detailed
record of an optimization session that was called “Phase 1” before the
canonical roadmap was recovered; it is not proof that canonical roadmap Phase
1 or Phase 2 is complete.

## Phase status

| Canonical phase | Status | Evidence and remaining gate |
|---|---|---|
| Phase 0 — baseline | Complete on the local Windows RX 9070 XT | The standalone harness, stable Qwen/Chatterbox series, stage attribution, runtime records, quality checks, and top-three contributors are recorded in `HANDSOFF.md`. Linux remains a platform-parity task, not a blocker for the local Phase-0 bottleneck result. |
| Phase 1 — ROCm 7.14 characterization | Partially complete; engine-scoped adoption decision | Windows A/B environments and identical workloads exist. Adopt ROCm 7.14/Torch 2.12 for continued Qwen qualification; postpone it for Chatterbox and retain ROCm 7.2.1/Torch 2.9.1 there. Linux setup is only syntax-checked, not executed. Model-level FP16/BF16 and SDPA-variant A/Bs remain open. Therefore the roadmap's Windows-and-Linux exit criterion is not met. |
| Phase 2 — low-risk runtime/cache | In progress | Attention selection/logging exists. Qwen upstream already uses inference mode for prompt creation and no-grad generation. The 2026-08-03 change makes warm Qwen prompt lists reusable, bounds live prompt objects with an entry/byte LRU, memoizes unchanged reference hashes, safely restores Qwen prompt dataclasses from disk, and invalidates live prompts on model unload. Dtype/SDPA comparisons, single-GPU `device_map` removal, stable profile/revision keys, tokenized reference-text caching, reusable sampling/output tensors, and most Chatterbox items remain open. |
| Phase 3+ | Not started as a canonical phase | The opt-in direct CodePredictor experiment changes loop orchestration and was measured before the canonical phase order was recovered. It remains valid evidence, but does not authorize skipping Phase-1/2 gates or starting graph capture. |

## Canonical Phase-1 audit

Completed on Windows:

- isolated ROCm 7.2.1/Torch 2.9.1 and ROCm 7.14/Torch 2.12 environments;
- identical Qwen and Chatterbox benchmark semantics;
- startup/model, warm RTF, peak/steady memory, kernel stability, profiler
  limitations, dtype capability, SDPA use, and graph API checks;
- written engine-scoped decision: Qwen partially adopts 7.14 for continued
  work; Chatterbox postpones adoption;
- no claim that the runtime upgrade alone delivers 3x.

New runtime checks on 2026-08-03:

- both local stacks completed finite FP16 and BF16 matrix multiplications;
- both completed a simple `torch.cuda.CUDAGraph` capture plus two replays;
- Torch 2.12 exposes `torch.accelerator.Graph`, but constructing it in the
  native Windows HIP process fails with
  `RuntimeError: Graph is not supported on device type: cuda`;
- `torch.profiler` still supplies no usable ROCm GPU activity on this native
  Windows setup, so kernel/synchronization counts remain unsupported.

Still required before canonical Phase 1 can be called complete:

1. Execute the Linux setup and identical benchmark suite on supported Linux
   hardware and write the compatibility result.
2. Run model-level Qwen FP16 versus BF16 and available SDPA/eager A/Bs, changing
   one factor at a time. Kernel capability alone is not a performance result.
3. Record allocator fragmentation/power-profile evidence more explicitly for
   cross-session comparisons.

## Canonical Phase-2 audit

### Qwen

- **Done:** explicitly select/log `auto`, `sdpa`, `eager`, or
  `flash_attention_2`.
- **Upstream-covered:** prompt creation uses `torch.inference_mode()`;
  generation uses `torch.no_grad()`. Do not claim a Voicebox speedup for this.
- **Implemented 2026-08-03:** bounded, threadsafe live-prompt LRU; recursive
  tensor-byte accounting; safe Qwen dataclass disk round-trips in both local
  runtimes; unchanged-file hash memo; model-unload invalidation; actual
  qwen-tts list cache hits.
- **Partial:** cached prompt items contain reference codes, speaker embeddings,
  and reference text. Active objects remain on their existing devices, but a
  cross-runtime/multi-profile residency and eviction benchmark is still needed.
- **Open:** FP16/BF16 model A/B, SDPA implementation A/B, single-GPU
  `device_map` removal, stable profile/revision keys, explicit tokenized
  reference-text cache, and reusable output/sampling tensors.

### Chatterbox

- Prepared-conditionals A/B was measured and did not materially improve the
  tested warm workload because conditioning is about 1% of wall time.
- The canonical changes (prepared immutable/locked conditionals, device/dtype
  residency, watermark split, and listening-gated `top_k`) are not productized.
- T3 runtime regression remains the first Chatterbox performance problem.

### Phase-2 exit criteria

None of the four canonical exit criteria is fully established yet. The Qwen
cache change removes repeated warm prompt encoding for active/persisted cache
hits, but multi-profile residency and output parity still need a benchmark.
Chatterbox warm TTFA is not real/observable in the completed-WAV endpoint and
has not been materially reduced.

## Exact continuation order

1. Validate the Qwen cache change on ROCm 7.2.1 and 7.14 with active hit,
   process-restart disk hit, multi-profile LRU eviction, generation parity, and
   first/last VRAM records.
2. Run Qwen BF16 versus FP16, then SDPA versus eager, using identical standard
   ten-run and varied-shape inputs. Reject any nominal gain without output and
   quality evidence.
3. Add a stable profile/revision cache key through the profile service so
   ordinary requests need no file-content hash lookup at all.
4. Independently finish Fast CodePredictor portability/parity on ROCm 7.2.1
   and CPU/non-ROCm before considering default promotion.
5. Run canonical Phase 1 on Linux when compatible hardware is available. Do
   not relabel syntax checks as Linux qualification.
