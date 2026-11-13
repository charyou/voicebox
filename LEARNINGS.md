# Learnings

Durable technical findings, including negative results. Each entry:
**Finding · Evidence · Scope · Implication · Status.** The ROCm Phase-0…N+5
research record (CodePredictor/Talker graphs, StaticCache divergence, GQA,
ROCm 7.14 vs 7.2.1, batching B1–B4 for Base) is **not duplicated here**; it lives
in [`ROADMAP-STATUS.md`](ROADMAP-STATUS.md), [`HANDSOFF.md`](HANDSOFF.md) and
[`COMPATIBILITY-LEDGER.md`](COMPATIBILITY-LEDGER.md). New findings go here.

Hardware for all entries unless noted: RX 9070 XT (gfx1201, 16 GB), Windows,
ROCm 7.14 / Torch 2.12 (`backend/venv-rocm714`), BF16 + SDPA, qwen-tts 0.1.1.
Primary metric: server-measured inference ms per generated acoustic frame
(tensor batches: aggregate). Raw records: `backend/tests/results/voice-design/`
(ignored). Harness: `backend/benchmarks/voice_design_http.py`.

## L-2026-11-01 · VoiceDesign inherits the Qwen acceleration stack

- **Finding:** VoiceDesign shares Base's Talker + CodePredictor architecture;
  the model-generic CodePredictor modes and padded tensor batching apply
  unchanged. Batching is the dominant win; `graph` compounds with it.
- **Evidence (2026-11-13, changing texts/seeds/briefs, 8 measured takes per
  config unless noted, Whisper-small WER screen):**

  | Config | ms/frame | × vs upstream B1 | RTF (wall) | WER median / max |
  |---|---:|---:|---:|---|
  | upstream B1 (2 takes) | 161.6 | 1.0 | 2.09 | 0.086 / 0.130 |
  | fast B1 | 149.6 | 1.08 | 1.96 | 0 / 0.174 |
  | graph B1 | 129.0 (bimodal 87–217) | 1.25 | 1.93 | 0 / 0.130 |
  | upstream B4 | 45.8 | 3.5 | 0.59 | 0 / 0.091 |
  | fast B4 | 64.8 | 2.5 | 0.83 | 0 / 0.130 |
  | graph B4 | 21.5 | 7.5 | 0.29 | 0 / 0.130 |
  | **graph B4, 100 takes** | **20.2** | **8.0** | **0.32** | 0 / 0.609 (1 take > 0.2) |
  | upstream B4, 100 takes (control) | 46.1 | 3.5 | 0.63 | 0.038 / 0.227 (1 take > 0.2, no omission) |

- **Scope:** VoiceDesign 1.7B, German lines of 146–153 chars (≈8–17 s audio).
- **Implication:** Studio renders candidate rounds as one B4 batch. 4 takes of
  ~10 s complete in ~12 s wall on graph, ~24 s on upstream.
- **Status:** measured; graph default decision in L-2026-11-03.

## L-2026-11-02 · Fast CodePredictor anti-scales with batch size

- **Finding:** the direct residual loop (`fast`) is 7.5 % faster at B1 but 41 %
  slower than upstream at B4 (64.8 vs 45.8 ms/frame).
- **Evidence:** L-2026-11-01 table (same session, same corpus).
- **Scope:** VoiceDesign; Base B4 with `fast` was never measured before — expect
  the same mechanism (per-step Python loop does not amortize over rows).
- **Implication:** never pair `fast` with tensor batches; the batch endpoint
  accepts it only as an explicit research mode.
- **Status:** measured (n = 2 groups per batch config).

## L-2026-11-03 · Graph omission class reproduces in VoiceDesign (~1 %)

- **Finding:** graph B4 produced one duration-normal omission in 100 takes
  (WER 0.61; second half of the sentence missing, duration ratio 0.87 — inside
  the health envelope) and one runaway (24.6 s for ~9.4 s expected) that the
  duration health check caught; the whole batch retried eager and all four
  takes were correct.
- **Evidence:** 100-take screen 2026-11-13 (`graph:4`, group 8 and group 23).
- **Scope:** VoiceDesign candidates. Same defect class as Base N+4
  (StaticCache vs DynamicCache divergence, not yet fixed).
- **Implication:** a candidate omission costs the user one discarded take, but
  a kept take's text becomes the clone's reference transcript — hence Studio
  verifies every kept take with Whisper before saving (mismatch → "Save
  anyway"). With that guard, graph is acceptable as the *candidate* default
  if the upstream control shows the omission rate is not materially lower.
- **Control:** upstream B4 over the same 100-take protocol had no severe
  omission (max WER 0.227, a recognition-level deviation) and no fallbacks.
  1/100 vs 0/100 is not statistically separable but matches the known class.
- **Status:** decided in ADR-0003 — graph B4 is the default for design takes
  only; Base production paths stay upstream.

## L-2026-11-04 · VoiceDesign takes must never be chunked

- **Finding:** VoiceDesign samples a new speaker per call; chunked long text
  would switch speakers mid-take.
- **Evidence:** API semantics (no speaker/ref input); confirmed by distinct
  voices across rows sharing one brief and seed.
- **Implication:** server forces single-pass synthesis for design engines
  (scalar, stream and batch paths) and caps text at 1,000 chars.
- **Status:** implemented and contract-tested.

## L-2026-11-05 · Model switching cost and co-residency

- **Finding:** first VoiceDesign round including load: 50.7 s wall vs ~20 s for
  the same work warm → ~30 s load. VoiceDesign + graph buffers + Whisper-small
  resident: 6.8 GB allocated / 10.6 GB reserved of 16.3 GB.
- **Implication:** Base (~4.3 GB) fits beside VoiceDesign; co-residency is
  enabled for that pair with a 6 GiB headroom check.
- **Status:** policy implemented and unit-tested; on-device co-resident VRAM
  and generation timing still to be recorded.

## L-2026-11-06 · Sign in with ChatGPT constraints (checked 2026-11-13)

- **Finding:** OAuth code + PKCE via `127.0.0.1` loopback; `dynamic_agent_client`
  only for first registration (callback returns the issued `client_id`, used
  for the exchange); 1 h access / rotating 30-day refresh; Responses API only
  with `store=false`, `stream=true`; no `temperature`/`max_output_tokens`; Plus
  shares a 5-hour window across apps; one page says access is partner-gated.
  `auth.openai.com/api/accounts/authorize` sits behind a Cloudflare browser
  challenge — non-browser probes get HTTP 403.
- **Implication:** sign-in must run in the user's real browser; programmatic
  E2E verification of the flow is impossible without the owner's login.
- **Status:** implemented and unit-tested up to the authorize URL; real
  sign-in not yet performed.

## L-2026-11-07 · Backup scope facts

- **Finding:** `voicebox.db` contains `cloud_settings.api_key` (empty on this
  host); Studio drafts and Podcast series presets exist only in browser
  localStorage.
- **Implication:** the backup script redacts secret-like columns with
  `secure_delete` + `VACUUM` and lists localStorage as not covered.
- **Status:** implemented; first verified archive 1.2 GB.

## L-2026-11-08 · Upstream history/profile deletion pitfalls

- **Finding:** `GET /history` rejects `limit > 100` with HTTP 500 (pydantic
  validation inside the handler, not a 422), and `DELETE /profiles/{id}` keeps
  the profile's generations; they become orphans that `/history?profile_id=`
  no longer returns.
- **Evidence:** 2026-11-13 cleanup of benchmark drafts: `limit=200/1000` → 500;
  265 orphaned takes found only via read-only SQLite, removed through
  `DELETE /history/{id}`.
- **Implication:** clients page in steps of 100 and delete takes before their
  profile (Studio "Delete draft" and the VoiceDesign harness do this).
- **Status:** worked around client-side; upstream fix candidates.

## How to maintain this document

- **Purpose:** findings that should change future decisions, including what
  did *not* work.
- **Add** an entry when a measurement, failed experiment or external fact
  would otherwise have to be rediscovered. Use the next `L-YYYY-MM-NN` id.
- **Update** the Status line when evidence changes; never silently rewrite
  numbers — add a dated note or supersede with a new entry.
- **Not here:** decisions (ADRs), architecture (ARCHITECTURE.md), session
  narrative (HANDSOFF.md, Changelog_Fork.MD).
