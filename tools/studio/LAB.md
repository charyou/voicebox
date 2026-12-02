# Voice Lab + Listening Lab — operator and agent guide

Decision record: [ADR-0007](../../docs/adr/0007-voice-lab-and-listening-lab.md). This file is the practical reference:
where things live, how to read and write them, and how a probe run becomes a listening experiment.

## Where things live

| What | Owner | Where |
|---|---|---|
| Takes (audio, text, instruct, engine) | server | `/history`, `/audio/{id}` |
| Voice recipe + resolved vector of a take | server | `generations.conditioning` (API strips the raw vector) |
| Learned speaker space | server | `%APPDATA%\sh.voicebox.app\cache\speaker_space\space.pt` (derived, rebuildable) |
| Voice Lab sessions | Studio companion | `data/studio-lab/sessions/<id>.json` |
| Experiments created in Studio/by agents | Studio companion | `data/studio-lab/experiments/<id>/experiment.json` |
| Probe-run experiments | research harness | `backend/tests/results/expressive/<folder>/experiment.json` |
| Listening feedback (append-only) | Studio companion | `data/studio-lab/feedback/<experiment>.jsonl` |
| Exported reports | Studio companion | `data/studio-lab/reports/*.zip` |

`data/` and `backend/tests/results/` are git-ignored; `scripts/backup-workspace.ps1` archives `data/studio-lab/`.

## Reading feedback (agents)

Files are enough: `data/studio-lab/feedback/*.jsonl`, one event per line:

```json
{"id":"9659671b080a","at":"2026-11-15T21:00:36Z","experiment_id":"hypE-merge-hybrid","kind":"choice",
 "trial_id":"ab-cv-t03","criterion":"identity","value":"<take id> | same | both_bad | cannot_judge","comment":"…","rater":"owner"}
```

Kinds: `choice` (A/B), `rating` (1–5 or `cannot_judge`), `comment`, `verdict` (`promising` / `not_promising` /
`inconclusive`), `flag` (`favorite` / `reject` / `interesting` / `problem`). The latest answer per
trial + criterion + rater counts; earlier answers stay as history. Notes speak of "A" and "B" as displayed: since
2026-11-24 every event of an A/B trial carries `context.shown = {"A": <take id>, "B": <take id>}`; for older events the
sides follow from the stable hash `lab_store.side_swap(experiment_id, trial_id)`. One readable digest of all feedback
(question, arms, takes with metrics, displayed sides, latest answers, every note):
`backend\venv\Scripts\python.exe -m backend.benchmarks.listening_digest [--only s24-] [--out digest.md]`.
Aggregated results (per arm wins/losses/means, progress, verdict) and per-method evidence come from the companion:

```text
GET  http://127.0.0.1:7860/studio-control/lab/overview
GET  http://127.0.0.1:7860/studio-control/lab/experiments/<id>
GET  http://127.0.0.1:7860/studio-control/lab/evidence
GET  http://127.0.0.1:7860/studio-control/lab/feedback?since=<ISO timestamp>
POST http://127.0.0.1:7860/studio-control/lab/experiments                 (manifest)
POST http://127.0.0.1:7860/studio-control/lab/experiments/<id>/feedback   ({"events":[…]})
GET  http://127.0.0.1:7860/studio-control/lab/experiments/<id>/report     (zip)
GET|PUT|DELETE http://127.0.0.1:7860/studio-control/lab/sessions/<id>     (PUT carries "revision")
```

The Vite proxy at :7860 injects the companion token; the companion itself listens on a random loopback port.
`GET /studio-control/lab/version` is the handshake: a 404 means the running companion predates the Lab (the page
hot-reloads, the companion does not) — the Lab then keeps sessions as browser drafts (`voicebox-studio-lab-doc:*`)
and syncs them after a restart. Lab drafts in History without a session document can be restored
(`sessionFromHistory`, lineage from stored recipes; titles/wishes/shortlists are not recoverable).

## Experiment manifest (schema v1)

```json
{
  "schema_version": 1, "id": "hypE-merge-hybrid", "title": "…", "hypothesis": "H10B", "priority": 10,
  "question": "…", "why": "…", "baseline": "…", "novelty": "…",
  "listen_for": ["…"], "promising_if": "…", "decision": "…",
  "automated": {"summary": "…"}, "publishable": true,
  "arms":   [{"id": "cv", "label": "…", "role": "baseline|candidate|reference", "method": "direct", "description": "…"}],
  "takes":  [{"id": "t1", "arm": "cv", "label": "…", "audio": {"file": "wav/x.wav", "run": "<sibling run folder>"} ,
              "metrics": {"wer": 0, "gender_score": -1.2}},
             {"id": "<generation id>", "arm": "…", "audio": {"generation_id": "<generation id>"}}],
  "trials": [{"id": "ab1", "kind": "ab", "a": "t1", "b": "t2", "reference": "ref", "criterion": "identity", "question": "…"},
             {"id": "r1", "kind": "rate", "take": "t2", "criteria": ["naturalness", "usability"]},
             {"id": "i1", "kind": "identity", "take": "t2", "reference": "ref"}]
}
```

Criteria: `preference`, `naturalness`, `identity`, `expressiveness`, `fit`, `usability`, `pull` ("Want to keep
listening", for teasers, excerpts and samples) (1–5 except A/B). Blind A/B sides are assigned by the store (stable hash)
and shown as A/B; answers record the *take id*, never the letter. A take may carry `note`: why it exists, in the words of
whoever made it (the director's reasons for a short); it is shown under *Why this take* where the take is not blind (the
take list, a rating trial) and as a tooltip once an A/B answer is revealed. Creator shorts become an experiment with
`backend.benchmarks.moments_director_lab listen` + `experiment` (`tools/studio/CREATOR.md`, *Moments and shorts*).
Arms with a `method` from the Voice Lab catalog feed that method's evidence.

## From probe run to listening experiment

1. Render the probe as usual (`records.json` + `wav/`).
2. Describe it as an experiment: add a builder to `backend/benchmarks/research_experiments.py` (question, why, baseline,
   novelty, listen_for, decision, trials) or call `write_experiment(run_dir, manifest)` from the probe.
3. `backend\venv\Scripts\python.exe -m backend.benchmarks.research_experiments` (copies reference clips into
   `<run>/refs/` from the running server; real-person clones get `publishable: false`).
4. The experiment appears in Studio → Research → Listening Lab, sorted by priority.

Session-23 experiments (`s23-*`) are built by `backend.benchmarks.research_experiments_s23` with the same builder. Ids of
arms, takes and trials may only contain `[A-Za-z0-9._-]`; an invalid id makes the whole experiment "not found".

## Voice Lab methods

| Method | Engine | Maturity | What it does |
|---|---|---|---|
| Describe / Variations / Re-describe | VoiceDesign | stable | new speaker from an English brief |
| Same person, but… (`anchored`) | VoiceDesign + recipe anchor | experimental | brief acts on the parent's identity (H8) |
| Nudge | CustomVoice + recipe moves | experimental | age/gender axis steps (H7) |
| Direct | CustomVoice + recipe | beta | same speaker, new delivery (ADR-0005) |
| Blend | CustomVoice + 2-source recipe | experimental | voice between two takes |
| Discover | CustomVoice + sampled recipe | experimental | new speakers from the learned space (H12); the start page derives gender side + age step from the description |
| Relatives | CustomVoice + `sample.around` | experimental | voices near a take; 1.0–2.0σ (below ≈ 0.9σ renders like the source, L-2026-11-25) |
| Hybrid cast / Hybrid direct | `qwen_hybrid` | experimental | merged model designs and directs (H10B) |

The catalog (labels, maturity, research note) is `app/src/studio/voiceLab.ts`; change maturity only with evidence.

## Lab flags (paired comparisons)

A start round can render each candidate twice with the same seed and script, varying one factor: description
language (`brief-en` / `brief-zh`, ChatGPT writes the Chinese twin) or engine (`engine-vd` / `engine-hybrid`). Takes
carry `variant` and `pair_key`; rounds carry `pairs`. The synthetic `lab-<session>` experiment turns pairs into blind
A/B trials and variant arms (`describe.brief-zh` …), so pair votes in the Lab become method evidence.

## MCP (server capabilities)

`voicebox.lab_takes` (recipe takes on any vector engine), `voicebox.voice_analysis`, `voicebox.speaker_space`, plus the
existing `design_voices`, `keep_voice`, `generation_status`, `voice_guide`. Example recipe:
`{"sources":[{"generation_id":"…"}],"moves":{"age":-1}}` or `{"sample":{"seed":7,"spread":1,"gender":"f"}}`.
