# ADR-0003: One optimized Qwen engine core; graph B4 default for design takes only

- **Status:** accepted, 2026-11-13

## Context

Qwen Base, CustomVoice and VoiceDesign checkpoints share the Talker +
CodePredictor architecture. Before this session only Base used the ROCm work
(BF16 selection, CodePredictor `fast`/`graph`/`full-graph` with eager
fallback, semantic duration health check, frame telemetry, tensor batching);
CustomVoice had a separate, unoptimized class. The CodePredictor graph had been
demoted to research-only after reproducible duration-normal omissions on Base
(N+4, ~2/100).

## Decision

1. **Single core:** `PyTorchTTSBackend` is the Qwen engine core. Checkpoints
   subclass it and override `MODEL_REPOS`, `MODEL_NAME_PREFIX`,
   `OWNS_VOICE_PROMPT_CACHE` and `_synthesize` / `_synthesize_batch`. VoiceDesign
   is the first subclass; CustomVoice should follow (next step).
2. **Mode policy is per use case, not global:**
   - VoiceDesign candidate rounds default to **`graph` at B4**. Evidence
     (`LEARNINGS.md` L-2026-11-01/03, 100 takes each): graph 20.2 vs upstream
     46.1 ms/frame (2.3×; 8× vs scalar upstream), median WER 0.000 vs 0.038,
     one severe omission vs none, one runaway caught by the health check and
     retried eagerly. A candidate omission costs a discarded take; kept takes
     are ASR-verified before becoming references.
   - Base production paths (Create, Batch, Podcast) keep **`upstream`** as the
     default: an omission there lands in the deliverable. `graph` stays an
     explicit choice until the StaticCache divergence is fixed.
   - `fast` is never paired with tensor batches (anti-scales: 64.8 vs 45.8
     ms/frame at B4).
3. `full-graph` (Talker capture) stays research-only and scalar-only; it is
   not accepted by the batch endpoint.

## Consequences

- Fixing the StaticCache divergence benefits every Qwen checkpoint at once and
  is the highest-leverage remaining ROCm task.
- Studio exposes design modes as "Accelerated (graph)" and "Safe (upstream)".

## How to maintain this document

Immutable. If the graph defect is fixed and re-qualified on Base (100-request
audio gate), record a new ADR that changes the Base default.
