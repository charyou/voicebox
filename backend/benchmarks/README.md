# TTS Phase-0 benchmark

`python -m backend.benchmarks.phase0` runs Voicebox engine adapters directly in
a normal Python process. It does not need the React/Tauri frontend, FastAPI,
SQLite, or the PyInstaller sidecar.

## Reference data

Keep voice audio and exact transcripts outside Git. A local manifest should
record:

- stable voice ID;
- relative audio/transcript filenames;
- SHA-256;
- duration and sample rate;
- expected language;
- clean/difficult classification;
- transcript provenance (`user-verified`, ASR draft, and so on).

Do not use an ASR draft for voice-quality claims. It is acceptable for an
explicitly labeled performance-only ICL baseline.

## Standard Windows protocol

Close unrelated GPU workloads and select a stable Radeon power profile before
the run. Confirm that debug serialization/launch-blocking variables are not
set.

```powershell
# Environment A: last known-working stack
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only

# Stable Qwen series: 3 warmups + 10 measured identical runs
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B `
  --reference-audio "test data\sample1.mp3" `
  --reference-text-file "test data\sample1.txt" `
  --reference-text-provenance user-verified `
  --voice-id sample1-en-clean `
  --text-id short-en-01 `
  --warmup-runs 3 --runs 10 `
  --label rocm721-qwen17b-short-en

# Varied-shape coverage (keep separate from the stable series)
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B `
  --reference-audio "test data\sample1.mp3" `
  --reference-text-file "test data\sample1.txt" `
  --text-id tiny-en-01 --text-id short-de-01 --text-id medium-en-01 `
  --warmup-runs 1 --runs 1 `
  --label rocm721-qwen17b-shapes

# One extra profiled generation; profiler time is excluded from the measured
# series and written to profile.json.
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B `
  --reference-audio "test data\sample1.mp3" `
  --reference-text-file "test data\sample1.txt" `
  --text-id tiny-en-01 --warmup-runs 1 --runs 1 `
  --profile-kernels --label rocm721-qwen17b-profile
```

Chatterbox Turbo uses the same corpus and reference argument. Its current
Voicebox baseline repeats voice conditioning:

```powershell
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine chatterbox-turbo `
  --reference-audio "test data\sample1.mp3" `
  --reference-text-file "test data\sample1.txt" `
  --conditioning-mode repeated `
  --text-id short-en-01 --warmup-runs 3 --runs 10 `
  --label rocm721-chatterbox-turbo-repeated
```

Use `--conditioning-mode prepared` only as a separately labeled A/B
experiment. It is not the current Voicebox behavior.

## ROCm 7.14 environment B

Create an isolated environment; do not overwrite environment A:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-rocm-windows.ps1
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only
```

The setup script detects common Radeon architectures and permits
`-GfxTarget`. Unknown GPUs use the larger `device-all` package. The default
candidate uses Torch 2.12.0, Torchaudio 2.11.0, and Torchvision 0.27.0 because
AMD had not published Torchaudio 2.12.0 on 2026-07-30. If the mixed stack
fails, create an aligned alternative:

ROCm 7.14's packages are modular at two distinct layers. A working
architecture-specific install needs both
`rocm[libraries,device-gfx1201]` and `torch[device-gfx1201]`. Installing only
the ROCm device extra can make GPU enumeration succeed while the first real
kernel fails with `hipErrorInvalidImage`. The setup scripts enforce both
extras and validate with a real GPU matrix multiplication.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-rocm-windows.ps1 `
  -VenvPath backend\venv-rocm714-torch211 -TorchLine 2.11
```

Linux uses the same modular package contract:

```bash
bash scripts/setup-rocm-linux.sh --venv backend/venv-rocm714
backend/venv-rocm714/bin/python -m backend.benchmarks.phase0 --probe-only
```

The Linux script prefers `rocminfo`, then a conservative PCI-name mapping, and
finally `device-all`. Override with `--gfx gfx1201` when detection is
insufficient.

Run identical benchmark arguments in A and B. Do not change model code,
reference data, seed, or corpus while evaluating the runtime.

## Outputs and semantics

Default outputs are under the ignored `backend/tests/results/phase0/` tree:

- `runtime.json`: versions, GPU/architecture, driver, Dynamo status, relevant
  environment variables, and Git state;
- `records.jsonl`: one machine-readable record per measured generation;
- `records.csv`: compact rows for comparison;
- `results.json`: complete combined artifact;
- `summary.md`: median, p90, worst, variance gate, and top contributors;
- `profile.json`: optional non-comparable profiler counts.

GPU-event timings are nested. Talker prefill/decode are inclusive and
CodePredictor is a measured subset. The summary subtracts that subset before
ranking non-overlapping contributors.

The current engines return complete audio. Therefore
`time_to_first_audio_seconds` is `null`;
`completed_response_proxy_seconds` is never real TTFA. Device-to-host transfer
is also `null` when the upstream method performs it internally.

Phase 0 passes only when a ten-run warm series stays within 10% of its median,
the top three non-overlapping contributors are identified, and the result can
be reproduced outside the frontend.

## Legacy Phase-1 experiment tooling

This heading predates recovery of the canonical `ROADMAP.md`. The tools and
measurements remain valid, but their historical “Phase 1” name does not mean
canonical roadmap Phase 1 is complete. Use `ROADMAP-STATUS.md` for the current
requirement mapping.

Save measured WAVs only when a quality comparison needs them:

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B `
  --reference-audio "test data\sample 2.mp3" `
  --reference-text-file "test data\sample 2.txt" `
  --reference-text-provenance user-corrected-after-phase0 `
  --voice-id sample2-de-difficult `
  --text-id tiny-de-01 --warmup-runs 1 --runs 3 `
  --save-audio --label phase1-qwen-quality
```

Run fixed-model ASR in one environment, after both runtime result directories
exist. The command writes WER/CER records plus randomized `blind/` clips.
Do not expose `blind-key.json` to listeners until scoring is complete.

```powershell
backend\venv\Scripts\python.exe -m backend.benchmarks.phase1 asr-quality `
  --results-dir <rocm721-result-dir> `
  --results-dir <rocm714-result-dir> `
  --asr-model small --blind-seed 42 `
  --label qwen721-vs-714
```

Measure first global conditioning, warm same-reference conditioning, warm
second-reference conditioning, and a primary/secondary/primary generation
sequence in one resident Qwen process:

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase1 voice-switch `
  --primary-reference-audio "test data\sample1.mp3" `
  --primary-reference-text-file "test data\sample1.txt" `
  --primary-voice-id sample1-en-clean `
  --primary-provenance whisper-small-asr-draft `
  --secondary-reference-audio "test data\sample 2.mp3" `
  --secondary-reference-text-file "test data\sample 2.txt" `
  --secondary-voice-id sample2-de-difficult `
  --secondary-provenance user-corrected-after-phase0 `
  --text-id tiny-de-01 --warmup-runs 1 --runs 3
```

The direct Qwen CodePredictor loop is experimental and opt-in:

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 `
  <same Qwen arguments as the upstream control> `
  --code-predictor fast
```

It bypasses Transformers `GenerationMixin` only for the known fixed
residual-codebook call shape. Unknown layouts and call signatures retain the
upstream path. Sampling logits are promoted to FP32 exactly like upstream;
BF16 sampling was measured during development and rejected because it changed
the fixed-seed output. Before a fast request, Voicebox clones the CPU and
active-device RNG generators once. If the direct loop raises, it is disabled
for that model instance, the request RNG state is restored, and the complete
request is retried through upstream. JSON/JSONL records and CSV include the
cumulative fallback count, per-run fallback delta, last reason, and disabled
status.

## Phase-2 prompt-cache semantics

The in-process prompt cache is an LRU bounded by both entry count and recursive
tensor bytes. Defaults are 8 live prompts and 512 MiB. Override with:

```powershell
$env:VOICEBOX_VOICE_PROMPT_CACHE_MAX_ENTRIES = "8"
$env:VOICEBOX_VOICE_PROMPT_CACHE_MAX_BYTES = "536870912"
```

Set either value to zero to disable live prompt retention. Evicted prompts may
still be restored from the persistent disk cache. Qwen's installed
`VoiceClonePromptItem` dataclass is loaded through a narrow Torch
`weights_only` allowlist; Voicebox does not fall back to unrestricted pickle
loading. Unloading the Qwen model clears live prompt objects before emptying
the device cache. Runtime records include both cache-limit overrides.

The cache key retains the existing audio-content-plus-transcript digest for
disk compatibility. Within a process, an unchanged path/size/mtime/ctime/text
combination reuses the computed key and avoids reading the whole reference file
again. A future stable profile/revision key is still required to eliminate
content hashing from the first request in a process.
