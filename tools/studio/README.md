# Voicebox Studio

Run:

```powershell
python -m pip install -r tools/studio/requirements.txt
python tools/studio/app.py
```

The studio defaults to `http://127.0.0.1:17493`. Override it with
`VOICEBOX_API_URL` or the field at the top of the page. If that local endpoint
is not active, Studio starts the backend in a separate process. It prefers an
installed ROCm backend, then a working repository Python environment. A
bundled CPU server is the last fallback and is identified clearly in the UI.
Remote URLs are never started.

The studio remains an HTTP client only: it does not import or load a TTS
engine, and it uses Voicebox's existing data directory, saved profiles,
generation rows, shared serial GPU queue, audio routes, retry and cancellation
routes, and flagged-output file. `VOICEBOX_DATA_DIR` can select an existing
data directory, and `VOICEBOX_BACKEND_COMMAND` can select a custom launcher.

## What the execution modes mean

- **Upstream** is the quality-safe original Qwen CodePredictor and comparison
  baseline. Warm medians on the local RX 9070 XT were 156–166 ms/frame.
- **Fast** replaces framework sampling overhead with a direct eager 15-step
  implementation. It measured 7.9% faster in one stable short-text series but
  is not fully qualified.
- **Graph** replays that loop through a fixed CUDA/HIP graph and measured
  72–77 ms/frame (2.0–2.3x faster), but reproduced severe semantic omissions.
  It is research-only.

The UI shows these caveats beside the selector. During a request it separates
the pre-run expectation from final measured ms/frame and RTF, identifies the
queue/model-load/inference stage, and polls a lightweight runtime endpoint for
model state and VRAM. GPU busy utilization is shown when the runtime provider
supports it; otherwise the UI gives the explicit unavailable reason. On the
current Windows ROCm environment, `amdsmi` is absent, so VRAM is observable but
GPU busy percentage is not.

Custom cloned voices can be created from an uploaded or microphone-recorded
sample plus its exact transcript. More samples can be appended to the selected
shared Voicebox profile from the same panel.
