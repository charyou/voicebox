# Claude Code Guide: Voicebox AMD/ROCm

Read `AGENTS.md` first, then `HANDSOFF.md`, then `Handsoff-Phase1.MD`.
`AGENTS.md` contains the binding performance, compatibility, benchmark, and
quality contracts. `Handsoff-Phase1.MD` is the current continuation point;
the older Phase-0 evidence remains in `HANDSOFF.md`.

## Repository

- Upstream: `jamiepine/voicebox` (`upstream`, fetch-only)
- Fork: `charyou/voicebox` (`origin`)
- Keep `main` aligned with `upstream/main`.
- The aggregate work branch is `codex/windows-amd-rocm`; make focused upstream
  topic branches from `upstream/main`.
- Preserve unrelated or untracked user work. Never commit `test data/`, model
  caches, benchmark outputs, generated binaries, or absolute local paths.

## Runtime strategy

- Last known-working Windows reference: ROCm 7.2.1, PyTorch 2.9.1, Python 3.12.
- Qualified Qwen candidate: isolated ROCm 7.14.0 / Torch 2.12 environment on
  `gfx1201`. It is faster. A fixed Whisper check differed from 7.2.1, but the
  user found all six randomized runtime clips indistinguishably high quality.
  Portability and broader parity, not the completed blind set, now gate a
  shipped default.
- Keep Chatterbox on ROCm 7.2.1 / Torch 2.9.1. The aligned Torch 2.11 /
  ROCm 7.14 experiment remained about 27% slower than 7.2.1.
- ROCm 7.14 requires matching extras at both layers:
  `rocm[libraries,device-gfx1201]` and `torch[device-gfx1201]`.
- PyTorch's `cuda` API is also the ROCm API. Distinguish with
  `torch.version.hip`.
- Normal Python has real Dynamo; the PyInstaller sidecar stubs it. Record which
  runtime was measured.
- Prefer capability detection, explicit overrides, eager fallbacks, and
  machine-readable evidence.
- Qwen's experimental direct CodePredictor loop is selected only with
  `VOICEBOX_QWEN_CODE_PREDICTOR=fast` or benchmark
  `--code-predictor fast`. The default is `upstream`. Phase 1 measured it
  bit-identical to upstream for the fixed Tiny German case and, in the final
  request-fallback implementation, 7.9% faster on the stable Short English
  series. Portable/non-ROCm qualification is still required before promotion.
- A fast-loop runtime error disables the optimization for that model instance,
  restores RNG state captured once at the complete request boundary, and
  retries the full request upstream. Do not move RNG capture into the
  per-acoustic-frame predictor call; that approach was measured and regressed
  Tiny performance materially.
- Sample 2's transcript was manually corrected by the user after Phase 0. Its
  local manifest provenance is `user-corrected-after-phase0`; never commit the
  transcript or reference audio.

## Key commands

```powershell
# Reference runtime verification
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only

# Create/update the isolated ROCm 7.14 environment
powershell -ExecutionPolicy Bypass -File scripts\setup-rocm-windows.ps1

# Recreate the aligned Chatterbox experiment (not recommended as its runtime)
powershell -ExecutionPolicy Bypass -File scripts\setup-rocm-windows.ps1 `
  -VenvPath backend\venv-rocm714-torch211 -TorchLine 2.11

# Candidate runtime verification
backend\venv-rocm714\Scripts\python.exe -m backend.benchmarks.phase0 --probe-only

# Focused tests and lint
backend\venv\Scripts\python.exe -m pytest `
  backend\tests\test_phase0_benchmark.py `
  backend\tests\test_phase1_benchmark.py -q `
  --basetemp backend\tests\.tmp-phase1
backend\venv\Scripts\python.exe -m ruff check `
  backend\backends\qwen_optimizations.py `
  backend\benchmarks backend\tests\test_phase0_benchmark.py `
  backend\tests\test_phase1_benchmark.py

# See all standalone benchmark options
backend\venv\Scripts\python.exe -m backend.benchmarks.phase0 --help
backend\venv\Scripts\python.exe -m backend.benchmarks.phase1 --help
```

Local benchmark artifacts belong under `backend/tests/results/`. Reference
audio/transcript metadata belongs in an untracked local manifest. Never claim
real streaming TTFA from the completed-WAV Voicebox endpoint.

Before ending a performance session:

1. update the current handoff with evidence, assumptions, rejected
   assumptions, exact tests/results, changed files, open risks, and the next
   executable step;
2. add the session to `Changelog_Fork.MD`, including every changed committed
   file;
3. keep at most three detailed changelog sessions, compacting older entries to
   only their most important changes and changed-file list.
