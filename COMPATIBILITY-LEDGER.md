# Compatibility ledger

This ledger records deliberate research divergences from upstream Voicebox so
later contribution decisions do not depend on reconstructing old experiments.

| Date | Area/layer | Divergence | Why | Necessary or convenient | Current disposition |
|---|---|---|---|---|---|
| 2026-08-10 | qwen-tts model library | Added an opt-in CodePredictor-only `StaticCache` plus legacy `torch.cuda.CUDAGraph` implementation that reaches into qwen-tts 0.1.1 model internals. | The public generation API cannot expose fixed buffers or capture the residual loop. | Necessary for the graph mechanism; the Voicebox wrapper location is convenient. | Eager upstream remains default and is the runtime fallback. Long quality gate is open. |
| 2026-08-10 | qwen-tts model library | Graph mode replaces the selected Fast CodePredictor implementation rather than composing two active patches. | Replay already contains the unrolled 15-step residual structure; nesting both would duplicate control and make attribution ambiguous. | Necessary for clear selection; retaining both independent modes is convenient. | `upstream`, `fast`, and `graph` remain separate benchmark controls. |
| 2026-08-10 | qwen-tts model library | Graph mode uses a fixed `StaticCache` instead of upstream's dynamic cache and therefore does not preserve bit-identical stochastic output. | Stable tensor addresses are required for graph capture. | Necessary for this capture design. | Waveform/stability gates pass, but long WER misses the default-quality gate; keep opt-in. |
| 2026-08-10 | Voicebox adapter/backend | Graph capture is scalar-only; batch size greater than one and unknown call shapes select upstream eager execution. | Only the production scalar CodePredictor contract was qualified and every new shape needs its own correctness/VRAM gate. | Necessary robustness constraint for this spike. | A graph-aware 2/4/6/8 sweep is deferred until graph quality is resolved. |
| 2026-08-10 | Voicebox adapter/backend | Capture/replay failure disables graph mode for the model instance, restores request RNG state, and retries the whole request upstream. | Graphs may fail after construction and partial generation cannot be returned safely. | Necessary robustness behavior. | Portable pattern; candidate for later extraction. |
| 2026-08-10 | qwen-tts model library | Talker is deliberately not captured even though the inspected third-party project graphs more of the decode path. | Talker's KV cache grows and the experiment was explicitly scoped to the shape-constant CodePredictor. | Necessary scope and correctness boundary. | No Voicebox behavior divergence for Talker. |
| 2026-08-10 | Research environment | `faster-qwen3-tts` commit `a70afc0` was cloned only under the ignored benchmark-results tree and was not vendored. | Source inspection and a direct mechanism probe were faster than reimplementing from a description. | Convenient. | The tracked implementation is independently isolated and describable; a future contribution can target faster-qwen3-tts or qwen-tts. |

Runtime-layer BF16/SDPA selection and ROCm 7.14 packaging do not intentionally
diverge from Voicebox semantics. They remain capability-gated environment and
configuration choices.
