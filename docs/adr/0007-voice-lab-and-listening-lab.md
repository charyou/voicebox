# ADR-0007: Voice Lab and Listening Lab on shared foundations

- **Status:** accepted (2026-11-15)
- **Context owner:** Voicebox Studio + Voicebox server
- **Related:** ADR-0001 (boundaries), ADR-0002 (design then clone), ADR-0003 (shared Qwen core), ADR-0004 (assistant), ADR-0005 (one identity, several renderings), ADR-0006 (engine guides)

## Context

The 2026-11 research (LEARNINGS L-2026-11-09…23, harvest `docs/harvest/2026-11-15-session-21.md` §11–13) showed that Qwen3-TTS
is a speaker-vector-conditioned model whose three checkpoints share one speaker space: vectors can be blended, sampled
(H12), moved along learned axes (H7), injected into VoiceDesign as an identity anchor (H8), and CustomVoice can be merged
toward VoiceDesign into one model that designs and directs (H10B). All of this lived in probe scripts. Listening results
lived in static HTML pages; the owner could not see what each page tested, and judgements were not captured.

The owner asked for (1) a creative, AI-first "Designer Beta" that makes these possibilities usable, (2) an interactive
research and feedback experience whose judgements are stored for agents, and (3) both on shared concepts.

## Decision

### 1. One server concept for vector voices: the voice recipe

`QwenBatchItem.speaker` carries a declarative **voice recipe**: 1–4 weighted *sources* (takes, saved voices, built-in
speakers) **or** a *sample* from the learned space, plus optional *moves* along learned axes (`age`, `gender`). The
server resolves it on the CPU speaker encoder immediately before rendering and stores recipe, resolved vector (float16,
base64) and a resolution trace in the new `generations.conditioning` column. Consequences:

- A vector take is reproducible even after the space is relearned; lineage (source takes) is part of its provenance.
- Engines: CustomVoice speaks with the vector; VoiceDesign uses it as an identity anchor (rows split inside the batch);
  the new experimental `qwen_hybrid` engine does both. No new profile type: a recipe take lives under a `designed` draft
  profile and becomes a reusable voice only through `POST /profiles/from-generation` (ADR-0002 unchanged).
- "Continue from a take" prefers the stored conditioning vector for vector-faithful engines (CustomVoice/Hybrid) and
  re-encodes the audio otherwise (`via`).
- API responses never expose the raw vector.

### 2. A learned speaker space owned by the server

`services/speaker_space.py` fits a 24-component Gaussian plus mean-difference axes over this installation's own voices
(completed VoiceDesign takes labelled by the gender/age words of their description, saved cloned voices, built-in
speakers). Endpoints: `GET /voices/space`, `POST /voices/space/rebuild`, `GET /voices/analysis/{id}` (gender-axis side vs
description = flip warning, centred identity vs recipe sources), `POST /voices/similarity`. Everything runs on the CPU
encoder (≈0.07 s/clip) outside the GPU slot, so it cannot disturb graph capture or a running generation. Results are
labelled *automated estimate*.

### 3. Experimental merged engine `qwen_hybrid`

Loads CustomVoice through the shared core and lerps every matching parameter toward the VoiceDesign safetensors
(t = 0.3, `VOICEBOX_HYBRID_MIX`), keeping CustomVoice's speaker table. Designed rows without a recipe design from the
description; vector rows are directed. Opt-in, labelled experimental, co-resident with the other Qwen engines under the
existing headroom rule.

### 4. Studio-owned Lab store for sessions, experiments and feedback

Editorial and evaluation state stays in Studio (ADR-0001): the companion owns `tools/studio/lab_store.py`, plain files
under `data/studio-lab/` (override `VOICEBOX_STUDIO_LAB_DIR`): Voice Lab sessions, experiments, **append-only** feedback
(`feedback/<experiment>.jsonl`, latest answer per trial/criterion counts), exported reports. HTTP: `/studio-control/lab/*`.
Probe runs contribute experiments by writing `experiment.json` next to their audio (`backend/benchmarks/research_experiments.py`);
the store serves their WAVs without copying them. Agents read the files directly (layout in `data/studio-lab/README.md`,
schemas in `tools/studio/LAB.md`).

### 5. One evidence loop between product and research

- Every Voice Lab method carries a maturity (stable / beta / experimental) taken from the research record, shown in the UI
  next to the listening evidence collected so far (`GET /studio-control/lab/evidence`).
- A Voice Lab session is also a synthetic experiment `lab-<session>`: reactions in the Lab (♥, ✕, "same person?") are
  feedback events per take and method. A shortlist becomes a blind pairwise experiment in Research.
- Listening Lab experiments state question, baseline, novelty, what to listen for, the decision they drive; trials are
  blind A/B (with "no audible difference", "both bad", "can't judge"), absolute 1–5 ratings or identity-vs-reference.
- A method graduates only when evidence supports it. This ADR does not graduate any method.

### 6. AI-first only where it pays

The Voice Lab uses ChatGPT as casting director and voice director (model-aware plans from the engine guides and the
method catalog). Without ChatGPT it still works: local Qwen3, the curated idea library, a keyword planner and the manual
method palette. The classic Design workspace and all production workflows are unchanged and assistant-independent.

## Consequences

- New schema column `generations.conditioning` (additive migration, logged in COMPATIBILITY-LEDGER).
- Additive capability flags `speaker_recipes`, `voice_analysis`, `hybrid_engine`; stock servers degrade (Voice Lab hides).
- Three co-resident 1.7B models fit on 16 GB only with headroom; mixed-engine Lab rounds can trigger the unload rule
  (L-2026-11-16). The Lab renders engines sequentially and says so.
- The speaker space is only as good as its labels: this installation's first fit had 25 female vs 170 male labelled takes.
- Reports for publication are explicit exports; experiments with real-person clones are marked `publishable: false`.

## Alternatives rejected

- **A new `vector` profile type** — would create a second identity store and bypass the "keep = exact audio + text"
  rule; recipes on generations give the same power with provenance.
- **Ratings in the server DB / server MCP** — evaluation state is Studio state (ADR-0001); the server stays
  upstream-shaped. Agents use the store's files and HTTP API; server MCP covers the server capabilities
  (`lab_takes`, `voice_analysis`, `speaker_space`).
- **A pre-fitted space file in the repo** — generated binaries are not committed; fitting on the user's own voices is
  cheap and improves with use.
