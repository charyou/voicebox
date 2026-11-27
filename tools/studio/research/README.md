# Studio research scripts

Experiments behind findings in `LEARNINGS.md`. Nothing here is imported by Studio, the companion or the server; the
product code stays where it is. Results go to an output folder you name (keep it outside the repo or under an
ignored path).

| Script | Finding | What it does |
|---|---|---|
| `align_eval.py` | L-2026-11-63 | MMS_FA forced alignment vs the energy estimate on real Creator takes: pauses straddled, boundary distance, scores, inserted/removed sentence. `backend\venv\Scripts\python.exe tools\studio\research\align_eval.py . gpu` |
| `video_lab/variants.py` | L-2026-11-64 | Experimental frame renderers as `Audiogram` subclasses: fused numba stage, numba with half-resolution glow, OpenGL fragment shader (moderngl). |
| `video_lab/bench.py` | L-2026-11-64 | Per-frame time, memory and picture difference (PSNR, max) against the numpy renderer: `<python> bench.py <repo> <cut dir> <out> short <numpy|numba|numba-halfglow|gl> [frames]` (run `numpy` first; `gl` needs a Python with moderngl, e.g. the system one). |
| `video_lab/breakdown.py` | L-2026-11-64 | Where a fused frame's time goes (ring, waveform, text, copies). |
| `video_lab/full_export.py` | L-2026-11-64 | Full export with a variant, N worker processes and an encoder (`x264`, `amf`, `ffv1` lossless reference). |
| `video_lab/concurrency.py` | L-2026-11-64 | TTS on a *scratch* server (port 17494, its own data dir) alone and during a render. Starts real GPU work: run only with the owner's consent and never next to another GPU job. |
