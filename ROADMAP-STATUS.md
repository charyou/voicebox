# AMD/ROCm roadmap status

**Updated:** 2026-08-12
**Canonical plan:** `ROADMAP.md`  
**Detailed current evidence:** `ROCM-714-EVALUATION.md`
**Imported historical snapshot:** `Roadmap-Initial.md`

`ROADMAP.md` is the canonical plan. `Roadmap-Initial.md` preserves the earlier
import but is no longer byte-identical: the user changed platform scope on
2026-08-03. Linux execution, Linux tests, and Linux-specific optimization are
now a recoverable backlog and do not block active Windows phases. Do not spend
time on Linux until compatible test hardware exists.

The roadmap remains a hypothesis and ordering document, not evidence.

**2026-11-13 evidence addendum (Phases 2/4, no phase renumbering):** the
CodePredictor graph and tensor batching transfer to Qwen VoiceDesign; graph B4
measured 20.2 ms/frame over 100 takes with one duration-normal omission, so it
is the default only for VoiceDesign candidate rounds (ADR-0003). Base product
defaults are unchanged; the StaticCache divergence remains the Phase-4 blocker.
Details: `LEARNINGS.md` L-2026-11-01…03.
Historical filenames such as `Handsoff-Phase1.MD` do not redefine canonical
phase numbers.

## Phase status

| Canonical phase | Status | Evidence and remaining gate |
|---|---|---|
| Phase 0 — baseline | Complete for the active Windows gate; normalized production series recorded | The harness now makes ms/generated acoustic frame primary, enforces ten observations per compared bucket, reports median/IQR and frames, and checkpoints each request. A 30-request ROCm 7.14 Qwen baseline is complete. Segmented fixed ASR, pause plots, duration/frame expectations, and loop/tail diagnostics replace the defective one-window long-form evaluation. |
| Phase 1 — ROCm 7.14 characterization | Complete for the active Windows scope; engine-scoped adoption | Isolated 7.2.1/2.9.1 and 7.14/2.12 environments, matched realistic workload, dtype/attention A/B, allocator, graph, compiler, profiler, and sparsity probes are recorded. Use 7.14 for Qwen; keep Chatterbox on 7.2.1. Linux is backlog, not an active exit criterion. |
| Phase 2 — low-risk runtime/cache | In progress | Qwen prompt caching is bounded and functional. SDPA is decisively better than eager. Full FP16 is rejected as a default. Stable profile/revision cache keys, reusable output/sampling buffers, and single-GPU `device_map` removal remain open. Chatterbox prepared conditioning is still low leverage. |
| Phase 3+ | Safe upstream batching implemented; both graph paths remain research-only | CodePredictor graph retains its 2.04–2.31× mechanism evidence, but N+5 parity testing isolates semantic divergence to replacing upstream `DynamicCache` with `StaticCache`, beginning at residual codebook 1. Talker request 6 still reaches capacity after H1–H5 guards. Independent upstream B1/B2/B4 batching is available without composing either graph. |

## Session N+8 durable Podcast jobs and remix workflow

This session made no new model-performance claim. Podcast production now has a
durable backend job snapshot keyed by the generation `batch_id`, in addition to
authoritative generation history. New jobs persist the exact speaker/profile/
text/language/pause matrix, B-size/mode, mix settings, replacement takes, and
immutable export revisions. Existing pre-snapshot batches remain openable via
explicitly labelled inference from their generation rows.

Podcast prefers the active job when the user returns from another workspace;
History opens any old job into the same editable matrix. The shared serial GPU
queue already supports preparing and queuing another job without loading a
second model. Active work can be cancelled from the job view. Completed turn
assets can be recomposed under alternate Crossfade settings without new TTS;
exact Repeat uses generation versions, while edited lines enqueue only a new
replacement take and retain the previous generation reference.

The live 282-turn Graph job finished 282/282 with no failed rows and aggregate
inference RTF 1.898. This is a historical job observation, not a benchmark or
Graph qualification. After it completed, browser-driven graceful restart
returned one healthy ROCm 7.14 backend. In-app browser QA reopened that job,
verified its matrix/metrics/remix controls, and confirmed navigation away and
back returns to the selected job. The new work passed 13 focused API tests,
TypeScript, scoped Ruff, and a Vite build.

The next evidence gate remains retained-audio, varied-voice listening across
transition presets plus per-row runaway limits. Graph remains research-only.

## Session N+7 Studio production reliability

This session made no new model-performance claim. Live diagnosis found one
actual ROCm backend/model owner; the second visible Python process was the
Windows virtual-environment launcher shim. B4 remains one resident model with
up to four tensor rows, not four loaded models or voices. After a graceful
Studio restart, one new ROCm backend process was healthy with the model
unloaded and PyTorch VRAM at zero.

The apparent Podcast cast mixture was traced to stale frontend-derived state:
mapping changes did not invalidate old prepared rows and generation IDs.
Script/cast edits now clear render identity and the stepper forbids jumping
forward into stale output. Podcast history groups persisted rows by job and
computes aggregate throughput RTF using unique batch-group inference wall over
total generated audio duration.

Podcast export now supports optional fixed or line-length-aware transitions,
negative-pause interruption cutoffs, multiple fade curves, manifest evidence,
and capability-gated MP3. Voice profiles and canonical reference samples are
editable/downloadable/replaceable, with an explicit mono conversion action and
cache invalidation. New uploads remain canonical 24 kHz mono. The editorial
prompt builder now emits a detailed writer's-room handoff plus reusable series
format contracts; it remains independent of local casting.

The next evidence gate is retained-audio, varied-voice listening across the
transition presets, followed by the existing long-form/runaway qualification.
Graph remains excluded from product qualification because its known omissions
are unchanged.

## Session N+6 Studio productization

The standalone Studio is now a React/Vite application launched by the existing
`python tools/studio/app.py` command. Its information architecture is organized
around Create, Podcast, Batch, Research, Voices, and History rather than a
single always-expanded developer panel. Global activity and all-time generation
statistics remain accessible in every workflow, and responsive browser checks
passed from 1920x1080 down to a 700-pixel compact navigation layout.

Podcast prompt creation no longer captures local voice setup. Production starts
from an imported script, detects its cast, then assigns a local profile and
default language per speaker; optional row language remains authoritative. The
script/cast/step persists locally while `batch_id` and `batch_index` persist in
backend history, allowing reload and resume from backend truth. The request
limit is now 500 rows, eliminating the observed 215-over-200 validation failure.

Research and production expose B1/B2/B4 plus explicit B6/B8 experiments. B4 is
the largest measured/qualified configuration, not a proven implementation
maximum. Chunking is independently selectable and carries the exact 1.40x
long-form diagnostic boundary; Graph retains its known severe-omission warning.
No new performance claim was made in this session.

Operationally, the Python launcher now owns a token-protected loopback
supervisor that remains reachable while FastAPI is down. Studio health failure
triggers a cooldown-bounded start request, and the connection modal supports
manual start plus graceful restart through `/shutdown` followed by the same
preferred ROCm discovery path. A stopped-port test selected the ROCm 7.14
Python backend. The shell now starts before cold backend import completes, and
automatic recovery is suppressed while a serialized manual lifecycle action
is active. Browser QA observed the explicit restart state and a new healthy
backend PID after reconnect. This is reliability evidence, not performance evidence. See
`tools/studio/HANDOFF.md` for the UX/state reasoning and failure lessons.

## Session N+5 batching, graph diagnosis, and Studio result

`tools/studio/app.py` now provides the no-compile HTTP research harness, real
bounded Qwen tensor batching, and a four-speaker Podcast workflow. It reuses
the existing FastAPI profiles, history, audio routes, retry/cancel operations,
and one serial TTS slot; it does not import an engine, load a second model, or
create another store. CSV or speaker-labelled text is chunked, compatible rows
are grouped at B1/B2/B4, and outputs are restored to transcript order for a
stitched WAV/manifest ZIP. The UI can copy an LLM-ready transcript prompt from
the selected topic, target length, tone, host, speaker roles and voice names.

A bounded same-voice screen used at most 13 requests and completed in about
2.5 minutes. B1/B2/B4 measured 169.376/94.182/62.844 ms/generated frame;
B2 and B4 therefore delivered 1.78x and 2.77x aggregate throughput. B4
inference RTF was 0.786. All retained waveforms passed and fixed Whisper-small
found no catastrophic omission. This small same-voice screen does not close
varied-voice, long-form, splice/prosody, similarity or per-row runaway gates.

Graph promotion remains separately blocked. Replay was bit-exact against an
eager `StaticCache` twin, while upstream `DynamicCache` diverged already at
residual codebook 1. A duration detector cannot make graph safe: both known
WER-0.960 clips had normal duration ratios. Native masked `enable_gqa=True`
was also 2.3x-4.2x slower than repeat-KV SDPA and was rejected.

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

Exact next action: isolate the qwen-tts `DynamicCache`/`StaticCache` difference,
then repeat the graph audio-retaining varying-shape 100-generation gate only
after a fix. Independently extend safe upstream batching to varied voices and
long Podcast rows with per-row caps and blind human listening.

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

## Research state moved from the agent contract (2026-11-14)

The 2026-11-13 `AGENTS.md`/`CLAUDE.md` carried the ROCm research state below
verbatim. The agent contract was rewritten around the product North Star and
now holds only durable rules; this text is preserved here unchanged as the
phase-evidence record (headings demoted one level). Newer findings live in
`LEARNINGS.md`; current continuation in `HANDSOFF.md`.

### Current hypotheses, not permissions to optimize blindly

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

### Current verified state and continuation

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

### Applicability and exact continuation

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

