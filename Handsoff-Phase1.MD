# AMD/ROCm Performance Handoff — Phase 1

**Updated:** 2026-07-30
**Branch:** `codex/windows-amd-rocm`
**Status:** Phase 1 implemented and measured on the RX 9070 XT. The Qwen fast
CodePredictor is a qualified opt-in candidate with its matched human blind
gate passed, but is not yet the shipped default.

> **Naming correction (2026-08-03):** this file predates recovery of the
> canonical user-provided `ROADMAP.md`. “Phase 1” here is a historical session
> label, not the canonical phase definition. Keep this file as detailed
> evidence; use `ROADMAP-STATUS.md` and the end of `HANDSOFF.md` for current
> phase status and the exact continuation.

Read `AGENTS.md` first, then `HANDSOFF.md` for the Phase-0 baseline. This file
is the current, context-free continuation point. Raw results, environments,
models, reference audio, transcripts, and blind keys remain ignored by Git.

## Executive conclusion

Phase 1 produced one useful optimization and three important boundary results:

1. The direct Qwen CodePredictor loop is bit-identical to upstream for the
   fixed Tiny German A/B after preserving upstream FP32 sampling. On the
   standard ROCm 7.14 Short English series it reduced median wall time from
   42.905 s to 39.514 s (`-7.9%`) after adding request-level deterministic
   fallback, with the same 299 frames and a passed ten-run stability gate.
2. Qwen's apparent 16–21 second “voice conditioning” problem is almost entirely
   one-time global/new-shape initialization. In one resident process, first
   conditioning was 16.714 s, recomputing the same voice was 0.081 s, and a new
   second voice was 0.249 s. Prewarm global shapes; do not build a large
   prepared-voice cache to solve the wrong cost.
3. Aligned Torch 2.11 / Torchaudio 2.11 / ROCm 7.14 did not fix Chatterbox.
   Its 15.749 s median remained about 27.4% slower than the ROCm 7.2.1 /
   Torch 2.9.1 reference (12.364 s). Keep Chatterbox on 7.2.1.
4. Fixed Whisper Small transcribed the matched runtime outputs differently:
   Qwen 7.2.1 median WER 0.273 versus Qwen 7.14 median WER 0.545 on the one
   Tiny German sentence. This is a warning, not a broad quality conclusion.
   The user detected no quality difference in the randomized blind set; all
   six clips were judged indistinguishably high quality.

The fast CodePredictor is not a claimed 3x end-to-end result. The final
request-fallback implementation measured 7.9% faster on the standard Short
case and 13.4% faster on Tiny. The remaining dominant cost after removing
GenerationMixin overhead is the Talker backbone/control path, so
graph/static-buffer work belongs after portability qualification.

## User data correction

After Phase 0, the user manually corrected `test data/sample 2.txt`. The local
manifest now records `user-corrected-after-phase0`. Sample 2 is valid for the
Phase-1 quality/reference work. Sample 1 remains a Whisper Small draft.

Never commit either sample, transcript, or the local manifest.

## Implemented behavior

### Direct CodePredictor

`backend/backends/qwen_optimizations.py` implements the known fixed
residual-codebook call without Transformers `GenerationMixin`:

- prefill the two input embeddings once;
- retain the upstream dynamic KV cache;
- generate exactly `num_code_groups - 1` residual code tokens;
- apply upstream temperature, top-k, and top-p processors;
- clone/promote logits to FP32 before sampling, exactly as
  `GenerationMixin._sample` does;
- return the sequence shape expected by the installed qwen-tts Talker.

Selection:

```text
default / VOICEBOX_QWEN_CODE_PREDICTOR=upstream -> upstream qwen-tts
VOICEBOX_QWEN_CODE_PREDICTOR=fast               -> Voicebox direct loop
benchmark --code-predictor fast                 -> same opt-in direct loop
```

Capability checks retain upstream for unknown modes, missing model attributes,
incompatible group/head counts, or unsupported call shapes. The backend logs
the selected implementation and reason. The default is unchanged.

At the complete synthesis-request boundary, Voicebox clones the CPU and active
device RNG generators once. If the fast loop raises, it is disabled for that
model instance, the RNG state is restored, and the full request is retried
through upstream. Per-Predictor RNG snapshots were measured and rejected
because they synchronized/serialized the hot path. Benchmark JSON/JSONL/CSV
records include cumulative and per-run fallback counts, the last reason, and
runtime-disabled status.

The implementation concept was cross-checked against the public Qwen issue
about slow inference and the Apache-2.0
[Qwen3-TTS-streaming fork](https://github.com/dffdeeq/Qwen3-TTS-streaming).
No CUDA/Triton-only dependency or graph capture was added.

### Saved audio and quality tooling

`backend.benchmarks.phase0 --save-audio` writes measured WAVs beneath the
ignored result directory and records relative paths plus SHA-256 hashes.

`backend.benchmarks.phase1 asr-quality`:

- reads one or more Phase-0 result directories;
- requires saved WAVs rather than silently skipping missing artifacts;
- transcribes every file with one fixed Whisper model/runtime;
- records the local snapshot revision, normalized WER, and CER;
- creates randomized `blind/clip-NNN.wav` files;
- writes `blind-key.json`, which must stay hidden until human scoring ends.

`backend.benchmarks.phase1 voice-switch`:

- loads Qwen once;
- measures primary cold/global conditioning;
- recomputes the same primary reference warm without the Voicebox prompt cache;
- prepares a different secondary reference warm;
- runs primary → secondary → primary in repeated measured cycles;
- saves audio and stage/memory/quality records.

## Measurements

All runs used the same RX 9070 XT, Windows driver, offline model cache, SDPA,
BF16 Qwen model, fixed seed 42, and Phase-0 corpus semantics unless noted.

### CodePredictor Tiny A/B

Reference: corrected sample 2, `tiny-de-01`, one warmup, three measured runs.

| ROCm 7.14 / Torch 2.12 path | Median wall | Audio | Frames | Max deviation |
|---|---:|---:|---:|---:|
| Upstream GenerationMixin | 7.244 s | 3.68 s | 46 | 4.91% |
| Direct loop before runtime fallback | 6.076 s | 3.68 s | 46 | 3.44% |
| Final request-level fallback | 6.270 s | 3.68 s | 46 | 2.99% |

Final end-to-end improvement: `13.4%`. All three final records reported zero
fallbacks and `runtime_disabled=false`.

Every corrected fast WAV SHA-256 matched its corresponding upstream WAV
exactly. The first experimental version sampled BF16 logits, produced 3.76 s /
different audio, and was rejected. Its superficially better Whisper result is
not evidence for the final implementation.

### CodePredictor standard stable series

Reference: sample 1, `short-en-01`, three warmups, ten measured runs.

| Path | Median | p90 | Worst | RTF | Frames | Max deviation |
|---|---:|---:|---:|---:|---:|---:|
| Phase-0 upstream | 42.905 s | 43.477 s | 44.953 s | 1.794 | 299 | 4.77% |
| Initial direct loop | 38.092 s | 38.975 s | 40.199 s | 1.592 | 299 | 5.53% |
| Final request-level fallback | 39.514 s | 41.818 s | 42.274 s | 1.652 | 299 | 6.98% |

Final end-to-end improvement: `7.9%`. All ten quality checks passed, every run
produced 299 frames, first/last steady allocated and reserved VRAM were equal,
and no fallback occurred. The faster 38.092 s development series remains valid
evidence for the loop itself, but the conservative claim follows the final
committed request-fallback implementation.

Stage attribution changes when the Python loop moves inside the measured
Talker call: do not interpret the apparent drop of the nested
`code_predictor_gpu_seconds` to about 1.2 s as the full saved wall time.
End-to-end wall and identical frame/output work are the reliable measures.

### 100-generation soak

Corrected sample 2, `tiny-de-01`, three warmups, 100 consecutive measured
generations:

- median 6.093 s, p90 6.297 s, worst 6.791 s;
- exactly 46 acoustic frames and 3.68 s audio for every run;
- every automated audio check passed;
- allocated VRAM first/last: 4,312,292,352 / 4,312,292,352 bytes;
- reserved VRAM first/last: 5,307,891,712 / 5,307,891,712 bytes;
- zero allocated or reserved growth and no fallback;
- one timing outlier made the global max deviation 11.46%, narrowly failing
  the Phase-0 ≤10% statistic. This is recorded as a timing-stability warning,
  not hidden as a pass.

The correctness/memory “survive 100 consecutive generations” gate passed.

### Long form

Sample 1, `long-en-01` (506 words), one separate cold-shape robustness run:

- wall 316.377 s;
- generated audio 194.24 s;
- RTF 1.629;
- 2,428 acoustic frames;
- peak allocated VRAM 5,134,789,632 bytes;
- automated audio checks passed.

This is not a stable-series statistic and has no matched upstream long result.

### In-process voice switch

ROCm 7.14 / Torch 2.12, upstream CodePredictor, `tiny-de-01`:

| Conditioning event | Wall |
|---|---:|
| sample 1 cold/global plus first voice | 16.714 s |
| sample 1 warm recompute | 0.081 s |
| sample 2 warm new voice | 0.249 s |

Three measured cycles:

| Transition | Median wall | Median RTF |
|---|---:|---:|
| cycle start → sample 1 | 8.351 s | 1.769 |
| sample 1 → sample 2 | 6.617 s | 1.798 |
| sample 2 → sample 1 | 8.383 s | 1.776 |

The voice-dependent wall difference follows output work (sample 1 produced a
longer utterance). Returning to sample 1 did not add a switch penalty.

### Fixed-model ASR and blind set

Matched corrected-sample-2 Tiny German outputs were transcribed in the ROCm
7.2.1 reference environment with:

```text
openai/whisper-small
snapshot 973afd24965f72e36ca33b3055d56a652f456b4d
```

Expected text:

```text
Voicebox ist bereit. Der nächste Test startet um 10:30 Uhr.
```

| Qwen runtime | Whisper transcript | Median WER | Median CER |
|---|---|---:|---:|
| ROCm 7.2.1 / Torch 2.9.1 | “Der nächste Test startet um 10.30 Uhr.” | 0.273 | 0.362 |
| ROCm 7.14 / Torch 2.12 | “Die nächste Teststartet um 10.30 Uhr.” | 0.545 | 0.383 |

All three fixed-seed WAVs within each runtime were identical. This one short
sentence produced an automated ASR warning, but the human blind test did not
reproduce a perceptible quality regression.

Blind result directory:

```text
backend/tests/results/phase1/20260730-154837-qwen721-vs-714-tiny-de
```

The user scored clips 001–006 before opening the key. Minor differences in
emphasis and speaking rate were audible, but quality was indistinguishably high
with no artifacts or preference. Unblinding mapped ROCm 7.14 to clips
001/004/006 and ROCm 7.2.1 to clips 002/003/005. The local ignored `report.md`
contains the verbatim result summary.

### Aligned Chatterbox runtime

New isolated environment:

```text
backend/venv-rocm714-torch211
Python 3.12
Torch 2.11.0+rocm7.14.0
Torchaudio 2.11.0+rocm7.14.0
Torchvision 0.26.0+rocm7.14.0
HIP 7.14.60850
```

The setup script installed both ROCm and Torch `device-gfx1201` layers and a
real FP16 matrix multiplication passed.

Chatterbox standard series (sample 1, Short English, three warmups, ten runs):

| Runtime | Median | p90 | Worst | RTF | Max deviation |
|---|---:|---:|---:|---:|---:|
| ROCm 7.2.1 / Torch 2.9.1 | 12.364 s | 12.875 s | 12.949 s | 0.466 | 4.73% |
| ROCm 7.14 / Torch 2.12 | 16.031 s | 16.216 s | 16.225 s | 0.604 | 4.14% |
| ROCm 7.14 / Torch 2.11 | 15.749 s | 15.965 s | 16.642 s | 0.594 | 5.67% |

Torch 2.11 improves 2.12 by only 1.8% and remains 27.4% behind 7.2.1. Its
median contributors were T3 13.337 s, S3Gen 2.024 s, and conditioning 0.197 s.
The aligned-runtime hypothesis is rejected.

## Tests and checks

Passed:

- final focused fallback rerun: `13 passed` across Phase-0 and Phase-1 tests;
- Phase-1-only rerun after FP32 correction: `5 passed`;
- Ruff on all touched Python benchmark/backend/test files;
- `git diff --check`;
- real Torch 2.11/HIP 7.14 FP16 GPU matrix multiplication;
- Chatterbox ten-run stable series in the new aligned environment;
- Qwen upstream/fast Tiny A/B with bit-identical WAV hashes;
- Qwen fast standard ten-run series;
- Qwen fast 100-generation soak;
- Qwen fast single long-form run;
- fixed Whisper Small analysis and blind-set generation;
- two-reference in-process switch.

The final broad-suite rerun, with the known independently broken
`test_profile_duplicate_names.py` collection module excluded and the
PyInstaller slow test deselected, reported
`176 passed, 7 skipped, 1 deselected, 2 failed`. Both failures are the
pre-existing Phase-0 issues:

- `test_amd_gpu_detect.py::TestAmdGpuWindows::test_no_amd_via_wmi`: the real
  HIP fallback remains visible although the test mocks only WMI;
- `test_progress.py::test_hf_progress_tracker`: no tqdm callback is captured.

An earlier unfiltered rerun also exercised
`test_rocm_build.py::TestRocmBuildE2E::test_rocm_binary_compiles_and_runs`
and failed because the experimental `venv-rocm714-torch211` cannot copy
metadata for the absent `rocm-sdk-libraries-custom` distribution. It is not a
Phase-1 inference-code regression; that environment was created to compare the
aligned Torch 2.11 runtime and is not a complete PyInstaller build environment.

## Assumptions retained

- Full ICL remains the cloning-quality default.
- ROCm 7.14 / Torch 2.12 remains the Qwen optimization runtime. Its matched
  human blind gate passed; broader portability/parity still gates promotion.
- The fast CodePredictor changes orchestration, not model math or sampling.
  Bit-identical Tiny evidence supports this, but portability still needs tests.
- Chatterbox should remain engine-scoped on ROCm 7.2.1.
- One-time Qwen global conditioning can be handled by explicit prewarm rather
  than a complex prepared-voice cache.

## Rejected or corrected assumptions

- **Rejected:** aligned Torch 2.11 removes the ROCm 7.14 Chatterbox regression.
- **Rejected:** every new Qwen voice pays the 16–21 second conditioning cost.
  The new voice cost after global initialization was 0.249 s.
- **Rejected:** a prepared-voice cache is the primary fix for cold Qwen
  conditioning. Global shape/solver initialization dominates.
- **Rejected:** BF16 sampling is an acceptable implementation detail for the
  direct loop. It changed the fixed-seed output.
- **Corrected:** removing GenerationMixin does not yield the apparent 5-second
  nested-stage reduction end-to-end. The final reliable standard gain is
  3.391 s / 7.9%; nested GPU-event attribution changes with the Python
  boundary and run-to-run clocks varied.
- **Rejected:** snapshotting RNG state inside every CodePredictor call. Even
  graph-safe per-frame cloning regressed Tiny to 6.814 s and early Standard
  runs to about 41 s. Capturing once per complete request retained a 6.270 s
  Tiny median and deterministic retry semantics.
- **Corrected:** the 100-run candidate is memory-stable but does not meet the
  strict all-runs-within-10% timing statistic because of one outlier.
- **Not established:** ROCm 7.14 worsens Qwen quality generally. One fixed
  Whisper sentence differed, but the user could not distinguish quality after
  blinded listening. Broader corpus gates remain pending.

## Files changed in Phase 1

- `backend/backends/qwen_optimizations.py`: opt-in direct CodePredictor loop,
  upstream-equivalent FP32 sampling, capability fallback/status.
- `backend/backends/pytorch_backend.py`: apply/log selected CodePredictor path.
- `backend/benchmarks/phase0.py`: record CodePredictor identity and optionally
  save measured audio plus SHA-256.
- `backend/benchmarks/phase1.py`: fixed-model ASR/blind sets and in-process
  two-reference switching.
- `backend/benchmarks/README.md`: reproducible Phase-1 commands and semantics.
- `backend/tests/test_phase1_benchmark.py`: text/error-rate, switch summary,
  artifact validation, sampling, and fallback tests.
- `CLAUDE.md`: context-free current commands, runtime decisions, and session
  documentation rules.
- `HANDSOFF.md`: Phase-1 pointer and superseded Phase-0 next action.
- `Changelog_Fork.MD`: per-session fork changelog and three-session compaction
  rule.
- `Handsoff-Phase1.MD`: this handoff.

Local-only ignored change: `test data/manifest.local.json` provenance for the
user-corrected sample 2 transcript.

## Unresolved risks

1. Fast CodePredictor was measured only on native Windows ROCm. CPU, CUDA,
   Intel XPU, Linux ROCm, and packaged PyInstaller paths need proportional
   qualification before default promotion.
2. Only one fixed seed/shape has bit-identical WAV proof. Add varied seeds and
   text/reference shapes, comparing acoustic codes or final WAV hashes.
3. The 100-run timing series had one >10% outlier. Capture the Radeon power
   profile and thermals/clocks in a future cross-session stability record.
4. StageRecorder's nested CodePredictor GPU-event attribution becomes
   misleading with the direct loop. End-to-end wall is correct; future
   instrumentation should time direct-loop model substeps explicitly.
5. Linux ROCm remains syntax-only tested.

## Historical next action

The Fast CodePredictor portability matrix below remains open, but it is no
longer the sole project continuation. The canonical roadmap audit added
Phase-1 Linux/runtime gates and Phase-2 cache/dtype/SDPA work. Follow the exact
order at the end of `HANDSOFF.md` and in `ROADMAP-STATUS.md`.

The retained Fast CodePredictor task is: ROCm 7.2.1 and 7.14, at least two
seeds, Tiny/Short, both references, and CPU smoke; record WAV/acoustic-code
equality and fallback status before considering default promotion.

Useful commands:

```powershell
backend\venv\Scripts\python.exe -m pytest `
  backend\tests\test_phase0_benchmark.py `
  backend\tests\test_phase1_benchmark.py -q `
  --basetemp backend\tests\.tmp-phase1

backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 --help
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase1 --help
```
