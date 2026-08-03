# AMD/ROCm Performance Handoff

**Updated:** 2026-08-03
**Branch:** `codex/windows-amd-rocm` (starting commit `5e17e71`)
**Status:** Canonical roadmap Phase 0 is complete on the local RX 9070 XT.
Canonical Phase 1 has an engine-scoped Windows decision but remains open for
Linux and model-level dtype/SDPA characterization. Canonical Phase 2 is in
progress; the first bounded Qwen prompt-cache correction landed in this
working tree. Read `ROADMAP-STATUS.md` for the requirement mapping.

This is the context-free continuation point for a new session. `AGENTS.md` and
`CLAUDE.md` are byte-identical and contain the binding contracts and commands.
Read them, then `ROADMAP.md`, `ROADMAP-STATUS.md`, and this file. Benchmark
outputs and user reference data are intentionally ignored by Git.

> **Historical naming warning:** `Handsoff-Phase1.MD` records valid runtime,
> CodePredictor, quality, voice-switch, and soak evidence from a session named
> before the canonical roadmap was recovered. It does not supersede the phase
> definitions or prove canonical Phase 1/2 completion. Phase-0 evidence below
> is retained rather than rewritten.

## Executive conclusion

Use the isolated ROCm 7.14 / Torch 2.12 stack as the next Qwen3-TTS
optimization baseline on this RX 9070 XT, but keep ROCm 7.2.1 available:

- Qwen 1.7B warm wall latency fell from 58.571 s to 42.905 s median
  (`-26.8%`). Because Torch 2.12 generated fewer acoustic frames for the fixed
  seed, the conservative normalized result is acoustic throughput:
  5.754 to 6.970 frames/s (`+21.1%`).
- Qwen peak allocated VRAM fell from 5.222 to 4.707 GiB (`-9.8%`).
- The same 7.14 stack regressed Chatterbox Turbo from 12.364 s to 16.031 s
  median (`+29.7%`), with identical 660-frame/26.52-second output. Do not make
  this runtime the unconditional process-wide default for every engine.
- The strongest architecture recommendation is therefore an engine-scoped
  worker/runtime contract: Qwen can move to 7.14 now for further qualification,
  while Chatterbox remains on 7.2.1 or gets an aligned Torch 2.11 ROCm 7.14
  experiment before migration.

Automated waveform checks passed for every measured output. This is not a
voice-similarity or naturalness result; listen/ASR quality gates are still
required before changing the shipped default.

## Hardware and qualified runtimes

Host:

- Windows 11 `10.0.26200`
- AMD Radeon RX 9070 XT, `gfx1201`, 15.92 GiB visible VRAM
- Windows driver `32.0.31035.1003`, reported date 2026-07-24
- debug serialization/launch-blocking and allocator overrides unset

Environment A, retained reference:

- `backend/venv`
- Python 3.12.0
- Torch 2.9.1+rocm7.2.1
- HIP `7.2.53211-158bd99533`
- Torchaudio 2.9.1, Torchvision 0.24.1

Environment B, working candidate:

- `backend/venv-rocm714`
- Python 3.12.0
- Torch 2.12.0+rocm7.14.0
- HIP `7.14.60850`
- Torchaudio 2.11.0+rocm7.14.0
- Torchvision 0.27.0+rocm7.14.0
- ROCm packages 7.14.0 plus both `rocm-sdk-device-gfx1201` and
  `amd-torch-device-gfx1201`/`amd-torch-device-gfx12-0`

Shared measured engine packages were Transformers 4.57.3, qwen-tts 0.1.1,
and chatterbox-tts 0.1.7. Both normal environments import real
`torch._dynamo`; the packaged PyInstaller process still has a separate no-op
Dynamo hook.

Pre-existing aggregate-branch behavior was preserved: automatic
`VOICEBOX_QWEN_ATTENTION` selection, one shared TTS GPU slot, structured
request-stage/RTF logging, single-engine model residency by default, and the
existing Windows ROCm build/update integration. This Phase-0 work did not
change Qwen or Chatterbox model semantics; instrumentation wraps their existing
calls only inside the standalone benchmark process.

Official facts were checked on 2026-07-30 against the
[ROCm 7.14 release notes](https://rocm.docs.amd.com/en/docs-7.14.0/about/release-notes.html),
[AMD PyTorch install selector](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/frameworks/pytorch/install.html?fam=radeon&gfx=gfx1201&gpu=rx-9070-xt&i=pip&os=windows&pytorch-ver=2.12.0&w=compute),
and [PyTorch 2.12 release notes](https://pytorch.org/blog/pytorch-2-12-release-blog/).

## Phase-0 protocol

The standalone harness invokes the existing engine adapters without React,
Tauri, FastAPI, SQLite, or PyInstaller. The stable comparison used:

- Qwen3-TTS 1.7B Base, BF16, SDPA, full ICL cloning
- Chatterbox Turbo, repeated conditioning (current Voicebox behavior)
- local sample 1, transcript provenance `asr-draft`
- `short-en-01`, 56 words/441 characters
- fixed seed 42
- one model load, three unmeasured warmups, ten measured generations
- GPU synchronization at measurement boundaries

Records contain runtime identity, reference hash (not transcript), input class,
wall/inference timings, RTF, acoustic frames/throughput, stage timings,
peak/steady memory, waveform checks, median/p90/worst, and variance.
Unavailable TTFA and device-to-host timing are `null` with reasons.

## Stable comparison results

| Engine/runtime | Wall median | p90 | worst | Median RTF | Stability | Audio / frames |
|---|---:|---:|---:|---:|---:|---:|
| Qwen 1.7B, 7.2.1 | 58.571 s | 60.437 s | 64.646 s | 2.173 | 10.37%, narrowly fail | 26.96 s / 337 |
| Qwen 1.7B, 7.14 | 42.905 s | 43.477 s | 44.953 s | 1.794 | 4.77%, pass | 23.92 s / 299 |
| Chatterbox, 7.2.1 | 12.364 s | 12.875 s | 12.949 s | 0.466 | 4.73%, pass | 26.52 s / 660 |
| Chatterbox, 7.14 | 16.031 s | 16.216 s | 16.225 s | 0.604 | 4.14%, pass | 26.52 s / 660 |

Do not describe the Qwen RTF delta alone as the speedup: runtime-version
changes altered the deterministic token path and output length. The
same-work indicators are `+21.1%` acoustic frames/s and the per-frame stage
rates, while the user-visible fixed-input wall reduction is `26.8%`.

Qwen 7.14 top non-overlapping contributors:

1. CodePredictor: 31.563 s median, about 74% of wall time.
2. Talker backbone excluding CodePredictor: 10.631 s, about 25%.
3. Qwen setup outside Talker: 0.533 s.

The Qwen speech-tokenizer decode median improved from 5.938 s on 7.2.1 to
0.085 s on 7.14 for the stable shape. Conversely, first ICL conditioning rose
from 3.36 s to 20.71 s because the first 7.14 process paid large MIOpen
new-shape/solver costs. This one-time/voice-switch path must be optimized or
prewarmed; do not hide it behind warm-only claims.

Chatterbox 7.14 top contributors:

1. T3 autoregressive generation: 13.542 s.
2. S3Gen decode: 2.117 s.
3. repeated voice conditioning: 0.175 s.

The T3 regression dominates; prepared voice conditioning cannot recover it.
On 7.2.1 a separate prepared-conditionals A/B was also slightly slower
(12.895 s median over three runs versus 12.364 s repeated over ten). The
saved conditioning work is too small relative to normal T3 variance for this
model/reference, so caching Chatterbox conditionals is not the next priority.

## Shape, language, and reference coverage

- Qwen 7.14, sample 1, tiny English smoke: 6.999 s, 3.76 s audio, RTF 1.862.
- Qwen 7.14, sample 2, tiny German, one warmup plus three runs:
  7.000 s median, RTF 1.823, 3.11% maximum deviation.
- Chatterbox 7.14, sample 2, tiny German, one warmup plus three runs:
  2.832 s median, RTF 0.668, 2.04% maximum deviation.
- Qwen 7.14, sample 1, cold 166-word medium English shape:
  110.529 s wall, 60.32 s audio, RTF 1.832. This is a single cold-shape
  robustness result, not a stable-series statistic.
- Qwen 7.2.1 tiny English, three warmups plus ten runs:
  8.816 s median, RTF 2.449, 4.35% maximum deviation.
- All automatic finite/non-silent/duration/peak/clipping/sample-rate checks
  passed.

Sample 2's draft transcript is incomplete/uncertain. It proves the path can
run and supplies a difficult shape, but it cannot support a cloning-quality
claim until manually corrected.

The versioned corpus also includes short German, medium German, and 506-word
long English cases. A full long-form and 100-generation soak are Phase 1
qualification gates for shortlisted changes, not required to identify the
Phase-0 bottlenecks.

## ROCm 7.14 installation finding

The first 7.14 environment imported Torch and enumerated the RX 9070 XT but
failed its first matrix multiplication with `hipErrorInvalidImage`. The
initial driver-incompatibility assumption was wrong.

ROCm 7.14's modular packages have two independent device-extra layers:

```text
rocm[libraries,device-gfx1201]  -> ROCm architecture code objects
torch[device-gfx1201]           -> PyTorch architecture code objects
```

Installing only the first layer produces the misleading “device visible,
kernel invalid” state. Installing Torch's extra added
`amd-torch-device-gfx1201` and `amd-torch-device-gfx12-0`; a real FP16 GPU
matrix multiplication then passed. Both setup scripts and
`requirements-rocm.txt` now encode this contract.

## Assumptions retained

- Full Qwen ICL remains the default cloning-quality baseline.
- ROCm 7.14 / Torch 2.12 is worth continuing for Qwen on this hardware.
- Engine-specific environments/processes are acceptable and increasingly
  justified because one runtime is not optimal for both measured engines.
- The mixed Torch 2.12/Torchaudio 2.11 combination is usable for these
  measured engine paths, but remains pinned and explicitly tested.
- Fixed-seed identical-shape series measure best-case throughput; cold shapes,
  voice switches, varied seeds, long-form, and soak tests remain separate.

## Rejected or corrected assumptions

- **Rejected:** ROCm's `device-gfx1201` extra is sufficient. Torch needs its
  own identically named extra.
- **Rejected:** the 7.14 kernel error demonstrated a bad/incompatible driver.
  The same driver passed once the Torch code-object wheels were installed.
- **Rejected:** ROCm 7.14 is an unconditional speedup. Qwen improved;
  Chatterbox regressed materially.
- **Rejected:** matching Torch and Torchaudio 2.12 wheels exist in the AMD
  7.14 index. Torchaudio topped out at 2.11 on the checked date.
- **Rejected:** RTF alone is a fair Qwen cross-runtime comparison. Output
  frame counts changed; report both wall time and normalized throughput.
- **Rejected:** prepared Chatterbox conditionals are a major latency lever for
  this workload. Conditioning is only about 1% of warm wall time.
- **Rejected:** a cached Whisper directory guarantees no network/cache write.
  The first transcription exposed a cache-root mismatch; timed TTS runs now
  set the intended cache root before imports and run offline by default.
- **Corrected:** a `flash-attn` warning does not imply Qwen SDPA fell back.
- **Corrected:** the existing completed-WAV `/generate/stream` path has no
  real incremental time-to-first-audio.

## Implemented files

- `AGENTS.md`: new mission, upstream strategy, runtime/engine/benchmark
  contracts, quality gates, and ROCm modular-wheel guardrail.
- `CLAUDE.md`: concise entry point and exact commands.
- `HANDSOFF.md`: this evidence and continuation record.
- `backend/benchmarks/phase0.py`: standalone direct-engine harness,
  instrumentation, summaries, truthful unsupported metrics, optional
  non-comparable profiler pass.
- `backend/benchmarks/phase0_corpus.json`: fixed EN/DE tiny through long corpus.
- `backend/benchmarks/README.md`: reproducible Windows/Linux protocols.
- `backend/tests/test_phase0_benchmark.py`: unit tests for corpus, summaries,
  quality checks, and helper behavior.
- `scripts/setup-rocm-windows.ps1` and `scripts/setup-rocm-linux.sh`: isolated
  ROCm 7.14 installation, conservative gfx detection/override, both device
  extras, and real kernel validation.
- `backend/requirements-rocm.txt`, `backend/tests/test_rocm_requirements.py`,
  and `justfile`: ROCm 7.14 modular pins/setup routing.
- `.gitignore`: local reference data, generated results, and versioned venv
  patterns remain uncommitted.

Local-only `test data/manifest.local.json` contains hashes and technical
metadata for both samples. Draft transcript files and all raw results stay
ignored.

## Tests and profiler status

Already passed during implementation:

- six focused Phase-0 unit tests;
- Ruff for the new benchmark code/tests;
- PowerShell parser check and automatic RX 9070 XT -> `gfx1201` dry run;
- `bash -n scripts/setup-rocm-linux.sh`;
- pip resolution of the official modular packages;
- real Torch 2.12/HIP 7.14 FP16 GPU matrix multiplication;
- runtime probe plus Qwen and Chatterbox generation in both environments;
- `git diff --check`.

`torch.profiler` completed on this native Windows ROCm runtime but exposed no
ROCm GPU activities (and no usable activity events). `profile.json` records
`available: false`; kernel-launch and synchronization counts remain `null`
with a reason. Use ROCprofiler on a supported platform rather than fabricating
counts or contaminating baseline timings.

Final validation:

- focused suite in environment A: `8 passed, 1 skipped` (the opt-in,
  heavy clean-install test);
- focused suite in environment B: `8 passed, 1 skipped`;
- Ruff: all checks passed;
- broad suite, using a writable repository-local `--basetemp` and excluding
  one independently broken collection module: `170 passed, 7 skipped,
  2 failed`. The two unrelated existing failures are
  `test_amd_gpu_detect.py::test_no_amd_via_wmi` (the real HIP fallback remains
  visible despite the test mocking only WMI) and
  `test_progress.py::test_hf_progress_tracker` (no callback captured).
- Unexcluded broad collection also has an existing import-layout failure in
  `test_profile_duplicate_names.py`: it imports `database` as top-level while
  `database.models` uses a package-parent relative import.

No focused failure was introduced by Phase 0. The three broad-suite issues
were not changed because they are outside this task's benchmark/runtime scope.

## Risks and recommendations

1. Adopt 7.14 for continued Qwen work, not yet as an unqualified release
   default. First perform fixed-model ASR plus blind listening on saved A/B
   outputs because generated frame counts changed.
2. Keep Chatterbox on 7.2.1 for now. Next runtime experiment is an isolated,
   aligned Torch/Torchaudio 2.11 ROCm 7.14 environment; accept it only if the
   10-run T3 regression disappears.
3. The next Qwen optimization target is CodePredictor, then the remaining
   Talker decode. Attention and codec work are no longer the dominant warm
   path on 7.14.
4. Add a second-voice switch inside one resident process and separate first
   global MIOpen initialization from per-voice conditioning. Investigate
   solver cache/prewarm and workspace warnings before calling cold latency
   acceptable.
5. Preserve stage/frame metrics in every future A/B. A nominal wall/RTF gain
   without stable output work and quality evidence is not sufficient.
6. Linux 7.14 setup is implemented and syntax-checked but was not executed on
   Linux hardware in this session.
7. The Radeon power profile was not programmatically captured or pinned in
   the result schema. Stable warm variance is acceptable, but future
   cross-session comparisons should record the selected driver/power profile.

## 2026-08-03 roadmap reconciliation and Phase-2 cache work

### Roadmap audit

- `ROADMAP.md` is now the canonical project plan and is byte-identical to the
  user-provided `Roadmap-Initial.md` import. `ROADMAP-STATUS.md` maps every
  relevant Phase-1/2 requirement to current evidence and open gates.
- The older “Phase 1 complete” claim was a naming error. Canonical roadmap
  Phase 1 requires written Windows and Linux compatibility. Windows produced
  an engine-scoped partial-adoption decision; Linux setup remains syntax-only.
- Model-level Qwen FP16/BF16 and SDPA/eager comparisons were not done. They
  remain Phase-2 actions and also complete the requested Phase-1 runtime
  characterization. Kernel smokes are capability evidence only.
- Both local stacks passed finite FP16/BF16 matrix multiplications and a simple
  `torch.cuda.CUDAGraph` capture plus two replays. Torch 2.12 exposes
  `torch.accelerator.Graph`, but construction failed in native Windows HIP
  with `RuntimeError: Graph is not supported on device type: cuda`.

### Qwen prompt-cache correction

The existing global prompt cache had two concrete Qwen defects:

1. qwen-tts 0.1.1 returns `list[VoiceClonePromptItem]`. Voicebox stored the
   list, but `PyTorchTTSBackend.create_voice_prompt` accepted cached values only
   when they were a dict or legacy tensor. A warm list hit therefore fell
   through and repeated prompt creation.
2. The secure `torch.load(..., weights_only=True)` disk path could not restore
   Qwen's prompt dataclass and deleted the cache file as if it were corrupt.

Implemented behavior:

- cached Qwen prompt-item lists are returned unchanged, preserving reference
  text needed for full-ICL tokenization;
- live prompts use a threadsafe LRU with default limits of 8 entries and 512
  MiB of recursively counted tensor bytes;
- `VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES` and
  `VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES` override those limits; zero disables
  live retention;
- unchanged path/size/mtime/ctime/transcript combinations memoize the existing
  content-based key and avoid rereading the full audio within the process;
- Qwen's installed `VoiceClonePromptItem` is narrowly allowlisted for
  weights-only loading; unrestricted pickle loading remains forbidden;
- Qwen model unload clears live prompt objects before emptying the device
  cache, while persistent disk files remain available;
- Phase-0 runtime records now include both cache-limit overrides.

Actual ROCm 7.14 offline prompt smoke, corrected sample 2:

- first call: cache miss, 45.791 s including lazy 1.7B model load and global
  initialization; do not report this as prompt-only time;
- second call: cache hit in 0.019094 s and the exact same list object;
- live LRU before unload: 1 entry / 32,512 tensor bytes;
- after model unload: 0 entries / 0 tensor bytes;
- separate safe process-style disk round-trips in ROCm 7.2.1/Torch 2.9.1 and
  ROCm 7.14/Torch 2.12 restored `VoiceClonePromptItem` lists and matching
  tensor values.

The smoke did not synthesize audio. Generation parity, multi-profile eviction,
cross-runtime behavior, and peak/steady VRAM still require measurement.

### Tests and checks

- new cache unit suite: `5 passed`;
- cache plus Phase-0/Phase-1 focused suite: `18 passed` in the ROCm 7.2.1
  reference environment and `18 passed` in the ROCm 7.14 candidate;
- Ruff passed for cache, Qwen backend, benchmark, and focused tests;
- `git diff --check` passed before the final documentation update;
- actual qwen-tts in-process list hit/unload accounting passed on ROCm 7.14;
- safe Qwen dataclass disk round-trip passed on ROCm 7.2.1 and 7.14;
- runtime probes were refreshed for ROCm 7.2.1/Torch 2.9.1 and ROCm
  7.14/Torch 2.12 on 2026-08-03.
- broad reference-environment suite, excluding the independently broken
  `test_profile_duplicate_names.py` collection file and the complete heavy
  `test_rocm_build.py` PyInstaller module: `174 passed, 7 skipped, 2 failed`.
  The two failures are the same pre-existing
  `test_amd_gpu_detect.py::TestAmdGpuWindows::test_no_amd_via_wmi` and
  `test_progress.py::test_hf_progress_tracker` failures documented in Phase 0
  and Phase 1.
- An initial broad attempt used a Windows-backslash node ID for `--deselect`;
  it did not exclude the ROCm E2E build, hit the 304-second outer timeout, and
  left the pytest/build processes alive. Both exact command lines/PIDs were
  verified and terminated before the corrected broad rerun. Do not copy that
  deselect form; ignore the module or use a valid pytest node ID.

### Files changed in this session

- `.gitignore`: ignore repository-local Pytest `.tmp*` basetemp directories.
- `ROADMAP.md`: canonical import of the user-provided roadmap (content matches
  `Roadmap-Initial.md`).
- `ROADMAP-STATUS.md`: phase mapping, requirement audit, evidence, and exact
  continuation.
- `AGENTS.md`, `CLAUDE.md`: byte-identical context-free entry point.
- `HANDSOFF.md`, `Handsoff-Phase1.MD`, `Changelog_Fork.MD`: corrected phase
  naming and session continuity.
- `backend/utils/cache.py`: bounded LRU, byte accounting, key memoization,
  safe Qwen disk load, diagnostics, and memory-only invalidation.
- `backend/backends/pytorch_backend.py`: actual Qwen list hits and unload
  invalidation.
- `backend/benchmarks/phase0.py`, `backend/benchmarks/README.md`: cache runtime
  overrides and corrected roadmap terminology/semantics.
- `backend/tests/test_voice_prompt_cache.py`: hash, LRU, budget, disk, and Qwen
  list-hit tests.

### Unresolved risks

1. Tensor-byte accounting is a conservative object traversal, not allocator
   reserved-memory accounting. It must be paired with peak/steady VRAM records.
2. Stable profile/revision IDs are not threaded into the backend yet. The first
   request in a process still hashes reference content; only subsequent
   unchanged references use the memo.
3. The cache is shared across engines. Qwen unload intentionally clears all
   live prompt objects so stale device tensors cannot survive a model/runtime
   switch; disk fallbacks remain.
4. Only Qwen's known installed dataclass is allowlisted. Unknown custom pickle
   globals continue to fail closed and their cache file is removed.
5. No generation output was produced by the cache smoke, so no quality or
   waveform-parity claim follows from it.

## Exact next action

1. Add/run a Qwen prompt-cache qualification covering ROCm 7.2.1 and 7.14,
   active hit, process-restart disk hit, two references with LRU eviction,
   generated WAV/acoustic-code parity, fallback status, and first/last VRAM.
2. Run BF16 versus FP16, then SDPA versus eager, as separate matched Qwen
   ten-run plus varied-shape A/Bs. Do not combine factors or infer performance
   from the kernel smoke.
3. Thread a stable profile/revision key from `services/profiles.py` into prompt
   caching so normal requests avoid first-request file hashing.
4. Independently qualify Fast CodePredictor on ROCm 7.2.1 and CPU/non-ROCm.
5. Execute the canonical runtime comparison on Linux hardware when available;
   syntax checks do not satisfy the Phase-1 Linux exit criterion.
