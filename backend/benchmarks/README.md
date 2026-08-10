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

# Production workload: 100-1500 characters, exact length buckets, a new text
# and deterministic seed on every request, and alternating MP3+transcript
# references of different durations. Reference preparation is inside each
# measured request and the GPU is synchronized at every observable timestamp.
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B --workload production `
  --reference-manifest "test data\manifest.local.json" `
  --reference-cache cold --attention sdpa --dtype bf16 `
  --stage-timing synchronized --warmup-runs 3 --runs 30 `
  --save-audio --label rocm721-qwen17b-production

# Best-case microbenchmark retained for historical A/B continuity. It is not
# representative of production because text, seed, and reference stay fixed.
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 `
  --engine qwen --model-size 1.7B `
  --reference-audio "test data\sample1.mp3" `
  --reference-text-file "test data\sample1.txt" `
  --reference-text-provenance user-verified `
  --voice-id sample1-en-clean `
  --text-id short-en-01 `
  --stage-timing deferred --warmup-runs 3 --runs 10 `
  --label rocm721-qwen17b-short-en

# Legacy varied-shape smoke (production mode supersedes this for product claims)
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

For a production Chatterbox run, replace the single reference arguments with
`--workload production --reference-manifest "test data\manifest.local.json"`.
The harness rotates both references and all three character buckets exactly as
it does for Qwen.

Use 30 measured production requests for a qualification series: the
round-robin schedule yields ten requests in each bucket. Smaller three-request
sweeps are smoke/attribution evidence only and must not be labeled stable.
Pass `--comparison-run` for every A/B or product comparison; the harness then
rejects a plan with fewer than ten observations in any selected bucket. Use
`--production-bucket 900-1500 --runs 10 --comparison-run` for a properly sized
single-bucket diagnostic rather than relabeling an `n=1` sweep as a comparison.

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

Linux execution and Linux-specific optimization are deliberately deferred to
the backlog because no testable Linux hardware is available. The existing
setup script and modular-package notes are retained for later backporting, but
syntax checks are not qualification evidence and Linux is not an active gate
for the Windows work.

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

Production records include the seven normalized stages requested for product
work: cold start/ROCm warmup; text prep/tokenization; reference MP3 decode and
codec encode; AR prefill; AR decode including MTP/CodePredictor; waveform
reconstruction; and post-processing/I/O/framework residual. Each observable
stage reports absolute wall time, share of request time, and stage RTF. The
current completed-waveform engines expose neither first audio nor first byte,
so stage TTFB is explicitly `null` with a reason rather than mislabeled.

The primary comparison metric is **inference milliseconds per generated
acoustic frame**. Every console line, JSON/JSONL record, CSV row, and summary
also reports the generated frame count. Per-bucket summaries report median,
Q1, Q3, and IQR for both ms/frame and frame count. Request wall clock, p90,
worst, and RTF remain secondary operational metrics; they cannot establish a
speedup when generated output work drifts.

`--qwen-loop-diagnostics` adds HIP event pairs around the Talker AR loop, every
per-frame CodePredictor call, and each residual-codebook forward, plus counts
of Transformers host completion polls. It is deliberately opt-in because the
nested events and Python wrappers perturb the loop. HIP event spans are stream
timestamps, not an exact kernel trace: they can include idle time between
kernels, and wall-minus-event time is host time outside the covered stream
interval rather than pure launch overhead. Exact kernel counts remain null on
native Windows while PyTorch exposes no GPU activities.

For long-form diagnosis, `--chunk-mode serial` uses Voicebox's existing
sentence splitting and crossfade path. `--chunk-mode batch` sends all chunks in
one padded qwen-tts batch; it is a benchmark diagnostic, not a shipped queue
path. Record `--max-chunk-chars` and `--crossfade-ms`, save the WAVs, and listen
at every join before treating chunking as quality-safe.

`--stage-timing synchronized` calls `torch.cuda.synchronize()` before every
observable stage timestamp. This produces truthful wall attribution but adds
deliberate synchronization overhead, especially around token-level hooks.
Use a separately labeled `--stage-timing deferred` run for matched throughput
A/B comparisons; never mix synchronized and deferred results. Talker decode is
inclusive of CodePredictor/MTP and those nested values must not be added.

The current Voicebox Qwen Base adapters load
`Qwen3-TTS-12Hz-{0.6B,1.7B}-Base`; every record therefore states tokenizer
variant `12hz`. There is no 25 Hz adapter in this harness, and 12 Hz and 25 Hz
results must never be pooled.

The current engines return complete audio. Therefore
`time_to_first_audio_seconds` is `null`;
`completed_response_proxy_seconds` is never real TTFA. Device-to-host transfer
is also `null` when the upstream method performs it internally.

Phase 0 passes only when a ten-run warm series stays within 10% of its median,
the top three non-overlapping contributors are identified, and the result can
be reproduced outside the frontend.

For optimization quality, “very close” means all automated waveform checks
pass; fixed-ASR median WER and CER regress by no more than 5% relative (or one
word on clips too short for a stable percentage); no final words disappear;
and a blinded human comparison finds no consistent degradation in voice
similarity, naturalness, pronunciation, emotional consistency, or artifacts.
An optimization that misses this gate remains an explicitly labeled fast mode
or is rejected.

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

The CodePredictor-only static-cache graph path is the capability-gated product
default. Benchmarks select it explicitly so upstream baseline records remain
unambiguous:

```powershell
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 `
  <same Qwen arguments as the upstream control> `
  --code-predictor graph
```

It lazily captures the scalar 15-residual-codebook loop with Transformers
`StaticCache` and legacy `torch.cuda.CUDAGraph`. The
capture is keyed by input dtype and sampling shape; batch size greater than one
or an unknown call signature uses upstream eager execution. A capture/replay
exception disables graph mode for that model instance, restores request RNG
state, and retries the complete request upstream. Graph mode supersedes rather
than composes with `fast` when selected.

On the local gfx1201 ROCm 7.14 stack, the 30-request production run measured
76.663, 73.742, and 72.081 median ms/generated acoustic frame, or 2.04×,
2.13×, and 2.31× over the upstream scalar control. A 100-generation soak had
no fallback or steady-memory growth. Baseline and graph inputs matched exactly;
the long WER IQRs overlap substantially and paired outcomes were six worse/four
better, so the apparent 0.0430 to 0.0526 regression is not established.

Research-only `--code-predictor full-graph` additionally captures Talker's
single-token transformer forward with one fixed 2,048-position cache. It
measured 39.938/39.372/38.915 median ms/frame, but failed the reused-state
quality gate: one matched long clip omitted a middle passage at WER 0.424 while
the exact fresh-graph clip scored 0.029. Keep this mode experimental; do not use
it as the product default or combine it with batching. A separate graph-safe
CodePredictor generator/reset experiment was also rejected: reused-process
requests 1 and 7 scored WER 0.960 while exact seed 42 passed fresh at WER 0.080.
The qualified original graph RNG behavior remains in use.

RTF in these records is processing wall time divided by generated audio
duration. This is the inverse of the convention often used by Qwen3-TTS
projects: local RTF 2.0 equals 0.5 in that convention.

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
