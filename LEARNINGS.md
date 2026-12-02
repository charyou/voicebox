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
- **Status:** implemented; real sign-in verified 2026-11-14 (L-2026-11-13).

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

## L-2026-11-09 · Directed clones: a Base speaker vector drives CustomVoice in German

- **Finding:** injecting a cloned voice's Base speaker vector into Qwen
  CustomVoice (`x_vector_only_mode` slot, ADR-0005) keeps the voice
  identifiable and follows English delivery directions. German directions
  barely act on clones. Whisper-style directions do not transfer to clones.
- **Evidence (2026-11-14, `hypA-20261114`, 4 cloned German voices = 3
  designed + the owner's own conversational recording, 3 texts, 6 directions,
  natives Ryan/Aiden as control, 78 clips, seed 1234, B4 upstream, frame cap):**
  - Identity: raw ECAPA cosine is *not* discriminative (different real
    speakers 0.92–0.99, a female and a male design 0.964). With mean-centred
    cosine and rank-1 identification among the 4 references, every condition
    identified 100 %: Base ICL 12/12 (centred 0.679), Base x-vector 12/12
    (0.617), directed neutral 12/12 (0.694), directed with directions 24/24
    (0.58–0.66). Caveat: the metric uses the encoder that conditions
    CustomVoice, so directed rows are favoured; blind listening is pending.
  - Delivery, paired per voice/text vs the same voice's neutral take
    (median deltas, clones n=4 / natives n=2): angry +37.5 Hz F0, +2.1 chars/s
    (natives +61 Hz); joy (English) +18 Hz, +34 Hz F0-IQR, +3.2 dB; sad and
    ironic flatten intonation (IQR −22 / −29 Hz); whisper −0.6 dB on clones vs
    −10.2 dB on natives; joy in German −16 Hz IQR on clones vs +34 Hz English.
  - Intelligibility: directed rows WER median 0.000, max 0.087 (Whisper-small).
  - The owner's conversational reference failed twice in Base ICL (WER 12.9
    and 14.9, one runaway) but rendered cleanly as x-vector and as directed
    clone: vector conditioning is robust where ICL is fragile.
  - Speed (B4, aggregate ms/frame, mixed lengths): Base ICL 94–99, Base
    x-vector 63–73, directed 84–110 (two batches ~200), natives 64–70.
  - Standalone speaker encoder (CPU fp32, `speaker_encoder.*` only) vs the
    full Base model (GPU bf16): cosine 1.000 for all four references.
- **Scope:** Qwen3-TTS 1.7B Base/CustomVoice, German, qwen-tts 0.1.1.
- **Implication:** ship "Directed" as an experimental delivery mode beside
  the faithful default; English directions only; do not offer whisper as a
  clone preset; use it as the robust path for difficult references.
- **Status:** implemented and measured on ROCm. **Owner listening
  2026-11-15 (partial, not blind):** "the technique works very well in many
  cases"; the owner's own conversational reference (`25cf7c25`) is a weak clone
  with artifacts in some takes and mostly gibberish in Base ICL, as expected
  from the reference. HQ-clone identity (`hypA-hq-en-20261115`) not yet
  judged.

## L-2026-11-10 · VoiceDesign controllability: age needs acoustics, English only, long briefs fine

- **Finding:** "a man in his sixties" barely differs from "in his forties";
  naming age *acoustics* (thinner rough timbre, less breath support, slower,
  tremor) changes delivery measurably. German-language descriptions fail.
  Descriptions of 872 characters render cleanly and slightly *more*
  consistently; the 500-character cap had no technical basis (raised to
  2,000 server / 1,500 Studio).
- **Evidence (2026-11-14, `hypC-20261114`, 4 takes per condition, seed 2026,
  same German script; timings not comparable — Whisper ran concurrently):**
  - age 40 short / 60s short / 68 acoustic / 85 acoustic: pace 13.55 / 13.7
    / 10.35 / 7.45 chars/s, F0 101 / 117 / 91 / 131 Hz, F0-IQR 29 / 33 / 32
    / 46; 85-year-old WER median 0.097 (frail speech costs intelligibility).
  - the 68-year-old in German: F0 182 Hz, within-brief similarity 0.934,
    WER max 0.452 (vs English: 91 Hz, 0.974, 0.000).
  - length 45 / 204 / 872 chars: within-brief similarity 0.982 / 0.989 /
    0.987, WER max 0.065 / 0.065 / 0.032.
  - Bavarian: description alone does not change the standard-German script
    audibly by metrics; with dialect spelling in the script Whisper scores
    WER 0.71–0.89 against the dialect text (expected: it normalises to
    standard German) and F0 rises to 193–259 Hz. Dialect quality needs
    listening; metrics cannot judge it.
- **Implication:** guide and Studio trait chips must describe age acoustics,
  stay English, and carry dialect in the script (Hypothesis E).
- **Status:** measured (n=4 per condition). **Dated note 2026-11-14
  (`hypC2`, seed 777):** the 68-year-old acoustic slowdown did not repeat
  (13.35 chars/s vs 14.55 for the 40-year-old), while the 85-year-old stayed
  slower in both runs (11.0 / 9.3 vs 7.45 before). Age control is real for
  strong descriptions but seed-dependent for moderate ones; judge by
  listening, design several takes.

## L-2026-11-11 · Paired description + script generation works with ChatGPT

- **Finding:** generating the VoiceDesign description and the audition script
  together yields characterful, mutually fitting pairs (dialect words in the
  script for a Bavarian voice, an ironic-then-excited arc for a curious
  narrator). The model also chooses the voice's pace, so a single character
  budget overshoots for slow voices.
- **Evidence (2026-11-14, `ideas-live-20261114.json`, gpt-6.1-sol via Sign in
  with ChatGPT, 3 requests × 3 ideas):** ~32 s per request; descriptions
  356–418 chars; scripts 269–307 chars; estimated 21–29 s with the first
  prompt. Fix: per-pace targets in the prompt (slow ≈ 231, normal ≈ 297,
  fast ≈ 341 German chars for 22 s) plus sentence-safe trimming.
- **Status:** implemented; real-audio duration of assistant scripts still to
  be measured across voices.

## L-2026-11-12 · Runaway rows block whole Qwen batches; bound frames by text

- **Finding:** Qwen checkpoints allow `max_new_tokens=8192` (~11 min). One
  runaway row (Base ICL, conversational reference) held its B4 batch for more
  than 14 minutes before the probe was stopped. With a text-length cap
  (4 chars/s Latin, 1.5 CJK, +10 s) the same row ended at 49.4 s (618 of 625
  frames) and the batch took 191 s.
- **Implication:** the cap is now the default for every Qwen engine
  (`VOICEBOX_QWEN_FRAME_CAP=0` disables) and cap hits surface as runtime
  events. It bounds cost; it does not repair the output.
- **Status:** implemented and observed on ROCm.

## L-2026-11-13 · Sign in with ChatGPT works for this account

- **Finding:** the companion's SIWC flow completed and `/v1/responses`
  answers with model `gpt-6.1-sol` (checked 2026-11-14). Supersedes the
  "real sign-in not yet performed" status of L-2026-11-06.
- **Status:** verified end to end through the Studio proxy.

## L-2026-11-14 · Graph CodePredictor does not change VoiceDesign voice character (paired check)

- **Finding:** in `hypC` the graph run of one description came out at
  F0 168 Hz vs 91 Hz upstream — possibly the numerical-path drift reported for
  a C++ port (audio.cpp #1244). A paired re-run did not reproduce it.
- **Evidence (2026-11-14, `hypC2-graph-vs-upstream`, 5 descriptions × upstream
  and graph × 4 takes, seed 777):** same-description centroid similarity
  upstream↔graph 0.995–0.999; F0 medians within 3–8 Hz (68-year-old 101 vs
  109); within-description similarity equal (0.965–0.983); WER max 0.226
  (graph, 85-year-old) vs 0.065. Timings in this run are not comparable
  (concurrent server work).
- **Implication:** the first observation is unattributed and withdrawn; graph
  stays the default for design candidates (ADR-0003).
- **Status:** measured, n=4 per cell. **Dated note 2026-11-15:** the owner
  heard a female take among the 4 graph takes of the first run, and female
  outliers in upstream sets too (L-2026-11-18): not graph-specific.

## L-2026-11-15 · Speaker-vector blends interpolate smoothly; baking preserves them

- **Finding:** norm-preserving linear blends of two speaker vectors rendered
  through CustomVoice move monotonically from one voice to the other, and
  "baking" (render the 0.5 blend, re-extract its vector, render again) keeps
  the blend closely. Whether the in-between voices are distinct, natural and
  reusable is a listening question the metrics cannot answer.
- **Evidence (2026-11-14, `hypB-20261114`, t = 0/0.25/0.5/0.75/1, one German
  text, seed 1234; raw ECAPA cosine, which compresses distances):** female ×
  male design: similarity to A 0.988 → 0.962 while to B 0.966 → 0.993; two
  similar male designs: flat (endpoints already 0.988 apart); design × native
  Ryan: to Ryan 0.911 → 0.945. Baked vector vs blend 0.986–0.995. Native
  speaker rows render at only ~0.945 to their own row (table rows are close
  to, not inside, the encoder's output space). One t=0.25 render ran 18.4 s
  vs ~13 s for its neighbours (unattributed single observation).
- **Implication:** blending is technically sound and cheap (no new model);
  product value depends on listening. Not exposed in Studio yet; probe
  tooling (`expressive_clone_probe blend`) stays.
- **Status:** measured; subjectively unqualified.

## L-2026-11-16 · "Unloaded" Qwen models stayed allocated until a GC pass

- **Finding:** after `POST /models/{name}/unload` the server still reported
  4,363 MB `torch.cuda.memory_allocated` for an unloaded VoiceDesign model
  (patched methods, captured graphs and static caches form reference cycles;
  `del model` + `empty_cache()` frees nothing until the cyclic GC runs). With
  co-residency and engine switching, ghost models squeeze free VRAM.
- **Evidence (2026-11-14):** same unload, before 4,363 MB → after the fix
  (`gc.collect()` in `empty_device_cache`) 152 MB.
- **Status:** fixed and unit-tested; a churn run with three co-resident
  Qwen models still slowed design rounds 37.7 → 54.5 ms/frame as memory filled
  (co-residency of three 1.7B models is tight on 16 GB).

## L-2026-11-17 · Windows background throttling halved served Qwen speed

- **Finding:** the same CustomVoice request took 16 s standalone but ~35 s in
  the server process — not polling, not configuration (bf16/SDPA/upstream
  identical), not extra decode steps (115 Talker steps for 114 frames in both).
  Qwen decoding is launch-bound with ~16 host synchronisations per frame; the
  detached server process ran with the default 15.6 ms Windows timer
  resolution and EcoQoS power throttling. Requesting 1 ms timer resolution and
  opting out of power throttling (`backend/utils/windows_scheduling.py`) at
  server start restored standalone speed.
- **Evidence (2026-11-14, same text/seed, warm scalar renders, sequential
  server restarts, RX 9070 XT, ROCm 7.14):**

  | Path | before (ms/frame) | after (ms/frame) | speedup |
  |---|---:|---:|---:|
  | CustomVoice native (114 frames) | 307–319 | 142–145 | ~2.1× |
  | Directed clone (99 frames) | 408–444 | 144–150 | ~2.8× |
  | Faithful Base ICL (95 frames) | 242–272 | 146–149 | ~1.7× |
  | VoiceDesign graph B3 round | 38–42 | 30–40 | small (replay has few host waits) |

  The timer alone gave the full gain (142–145); adding the throttling opt-out
  did not change it measurably. Real-world Base history before the fix:
  median 282 ms/frame over 311 renders vs 156 in the Phase-0 harness, so this
  gap likely explains most of "production slower than benchmark".
- **Scope:** native Windows only; the effect depends on process type, so
  benchmarks must record whether they ran in the server process.
- **Implication:** default on (`VOICEBOX_WINDOWS_SCHEDULING=0` disables);
  upstream PR candidate (runtime/environment). A clean same-build A/B with the
  switch off and a 30-request production run are still to do.
- **Status:** implemented, measured (n = 2–3 warm runs per cell).

## L-2026-11-18 · Owner listening of the VoiceDesign probe (`hypC-20261114`)

- **Finding (human judgement, owner, 2026-11-15; first subjective
  qualification in this repo for VoiceDesign):**
  - **Description length:** 872-char description "very good", 204-char
    "good", 45-char short description has an exaggerated pitch range. Longer,
    detailed descriptions are better, not just tolerated.
  - **Bavarian:** the dialect comes from the script. Detailed English
    description + Bavarian script and **German description + Bavarian script**
    both very good ("very good dialect"; detailed English possibly slightly
    better). Bavarian script with a description that does not mention the
    accent has an English tinge. Standard-German script + Bavarian description
    is not Bavarian (short description worst).
  - **Age:** acoustic 68-year-old description "excellent"; "in his sixties"
    too young; German-language age description mostly fails.
  - **Gender flips:** acoustic 68-year-old on graph "hit and miss, some
    really good", one take came out as a **female voice**. The owner then
    noted female outliers in *other* (upstream) male sets as well: occasional
    gender flips are a VoiceDesign sampling property, not attributable to
    graph.
- **Evidence limits:** n=4 takes per condition; F0 (YIN) cannot detect gender
  flips here (male Bavarian takes measured 200–316 Hz from lively delivery and
  octave errors), so gender correctness needs listening or a speaker-vector
  gender check. The paired `hypC2` run (L-2026-11-14) showed no median shift
  but has not been listened to.
- **Implication:** recommend detailed descriptions; carry dialect in the script
  *and* name it in the description (English detailed or German both work for
  dialect, unlike age); graph stays the design default; an automatic
  speaker-vector gender check could flag flipped takes (harvest U11).
- **Status:** subjectively qualified for length, dialect and age; gender
  flips observed in both modes (rate unmeasured).

## L-2026-11-19 · High-quality clones in English; built-in speakers' German accent

- **Finding:** with clean, high-quality references (two male clones, English
  texts) every path is intelligible, including Base ICL, which failed on the
  weak conversational reference (L-2026-11-09). Directions act on these clones
  in English, **including whisper** (unlike the German weak clones). Whether a
  CustomVoice built-in speaker (Aiden, Ryan) can be made to sound like a native
  German speaker by instruction cannot be judged by ASR.
- **Evidence (2026-11-15):**
  - `hypA-hq-en-20261115` (Patrick Stewart, Friedrich Merz 20 s clones; local
    test profiles only; 48 clips, seed 1234, standalone with Windows
    scheduling): WER median 0.000 for Base ICL, Base x-vector, directed and
    native (max 0.087). Paired direction deltas on clones (n=2 each): joy
    +61 Hz F0, +1.8 dB; sad −22 Hz, −4.0 dB, −2.3 chars/s; whisper −21 Hz,
    −2.7 dB, −2.2 chars/s; angry +35 Hz F0-IQR. German-language joy did not
    act (−17 Hz IQR) — same as for German clones. Identity: rank-1 6/6
    directed neutral, 5/6 Base ICL; with only two references the centred
    metric is unstable (joy 0.18 centred similarity): judge identity by ear.
  - `accent-aiden-20261115` (German texts × no / English short / English
    phonetic / German accent instructions for Aiden; Ryan and a German clone
    as controls): Whisper-small WER median 0.000 in every condition (one
    phonetic-instruction take 0.312). ASR transcribes accented German
    correctly, so it is no accent metric.
- **Implication:** the weak-clone problems were reference quality, not the
  method. Accent removal for built-in speakers is a listening question
  (`accent-aiden-20261115/listen.html`).
- **Status:** measured. **Owner listening 2026-11-15 (accent probe):** no
  instruction makes an English built-in speaker sound native German. The short
  English "native German speaker, standard High German" direction helped Aiden
  somewhat but made him *too* clear and over-articulated; for Ryan the
  no-direction take was better than with it. The detailed phonetic direction
  kept an English tinge; the German-language direction had a strong English
  accent. For native-sounding German use a German voice (clone or design),
  not an accent instruction on Aiden/Ryan.

## L-2026-11-20 · CustomVoice and VoiceDesign are full, correlated fine-tunes of Base

- **Finding:** both checkpoints differ from Base in every Talker tensor
  (relative delta norm: CustomVoice ~0.06–0.07, VoiceDesign ~0.12–0.14,
  CustomVoice↔VoiceDesign ~0.11–0.13; ~3 % bit-identical weights), with
  high-rank deltas (rank for 90 % energy 353–1,420 of 2,048). The two deltas
  are correlated (cosine 0.30 attention, 0.40 MLP, 0.65 CodePredictor): a
  shared fine-tuning component. Text embeddings are 97.5 % unchanged in
  CustomVoice; its codec table carries the speaker rows (delta 1.31× the table).
- **Evidence:** `weight_delta_probe.py`, `weight-deltas-20261115.json` (CPU,
  2026-11-15).
- **Implication:** low-rank/sparse delta storage is not viable; weight
  interpolation between the two is plausible and was tried (harvest §11,
  H10B: a 50/50 merge designed from text *and* accepted speaker vectors —
  observation, listening pending).
- **Status:** measured.

## L-2026-11-21 · A speaker-vector gender axis flags flipped design takes; identity sets in within ~2 s

- **Finding:** axis = mean(female designs) − mean(male designs) of Base
  speaker-encoder vectors separates 84 VoiceDesign takes (female ≥ +1.30, male
  core ≤ −0.68) and flags 5 male-described takes at +0.44…+0.92, including the
  owner-reported female take. The gender side measured on the first 1 s agrees
  with the full take in 96 %, on the first 2 s in 100 % (centred identity
  first-2 s vs full 0.76).
- **Evidence:** `gender_axis_probe.py`, `gender-axis-20261115.{json,pt}`.
- **Implication:** cheap automatic flip flagging (CPU encoder per take) and a
  screen-then-finish design loop are feasible. The four other flagged takes
  still need owner confirmation.
- **Status:** measured; partially owner-confirmed.

## L-2026-11-22 · Generating fewer residual codebooks is much faster; zero-filling breaks below 12

- **Finding:** CustomVoice scalar, clean GPU: generating 12 instead of 16
  codebooks costs 133 vs 158 ms/frame (−16 %), 8 codebooks 96 ms/frame (−39 %).
  With the skipped embeddings zero-filled in the Talker input, k = 12 stayed
  intelligible (WER 0, identity 0.74 vs 0.78) but k = 8 produced content errors
  (WER 0.35–0.52) and k = 4 broke down. Decode-only truncation shows codebooks
  13–16 carry little (log-mel L1 0.22) and ~5–12 carry speaker detail.
- **Evidence:** `hypD-20261115` H1a/H1b (n = 1 per cell) and the clean timing
  run (`hypotheses_probe h1 --timing-only`, 3 runs per k).
- **Implication:** a "draft speed" mode with 12 codebooks is a candidate; the
  Talker needs a better substitute than zeros for k ≤ 8. Quality needs
  listening.
- **Status:** timing measured; quality observed (n = 1). **Update 2026-11-15
  (`hypE`):** filling skipped codebooks with each codebook's *mean embedding*
  keeps k = 8 intelligible (WER ≤ 0.087) but identity still falls below k = 12
  (centred 0.83 → 0.77 k12 → 0.39 k8); best candidate: k = 12 + mean fill.

## L-2026-11-23 · VoiceDesign accepts speaker vectors; a CV↔VD weight merge does both jobs (observations)

- **Finding (observational, n = 2–4 per cell, not yet listened):**
  - VoiceDesign conditioned on an injected speaker vector keeps part of the
    identity (centred 0.48–0.67 for a designed female voice, 0.19–0.37 for a
    male one, vs ≈ −0.1…−0.2 without vector) while its description still acts
    ("much older" slower; "young woman" on a male vector → F0 ≈ 224 Hz).
  - Linear interpolation of CustomVoice weights toward VoiceDesign (keeping
    CustomVoice's speaker table) yields one model that designs from text alone
    (female brief → F0 260–332 Hz) and still takes speaker vectors with
    directions; identity falls with the mix (0.83 pure CustomVoice → 0.63 at
    t = 0.3 → 0.62 at 0.5 → 0.43 at 0.7).
  - Vector arithmetic works directionally: a gender axis moved a male clone to
    the female side (−1.11 → +1.99); an age axis slowed and lowered a voice
    while keeping most identity (0.82 → 0.74).
  - Vectors sampled from a 24-component Gaussian over 243 takes are
    intelligible new voices of both genders.
- **Evidence:** `hypD-20261115`, `hypE-20261115`; harvest §11.
- **Implication:** identity-anchored redesign, a merged single-model engine
  (≈ 4.3 GB less VRAM) and a controllable speaker space are realistic research
  directions; none is qualified for product use.
- **Status:** observed on ROCm; listening pending. 2026-11-15: productized as
  experimental Voice Lab methods (ADR-0007) — still not listened.

## L-2026-11-24 · Recipe takes, anchors and the merged engine run on the served path

- **Finding (served ROCm 7.14 server, one run each, not a performance claim):**
  - The speaker space fitted on this installation's own voices: 218 vectors
    (175 VoiceDesign takes, 34 saved voices, 9 built-in speakers) in 54.5 s on
    the CPU encoder, first fit (encodes are cached afterwards). Labels from
    descriptions are skewed: 25 female vs 170 male, 56 old vs 61 young — the
    gender axis rests on few female takes.
  - CustomVoice recipe takes (direct, age −1 nudge, 1σ male sample) rendered as
    one B4 tensor batch: 127.6 ms/frame aggregate (scalar-equivalent rows,
    upstream mode). Stored conditioning traces matched the requests;
    analysis put all three on the male side.
  - Automated identity to the source take: directed 0.63, VoiceDesign anchor
    "twenty years younger" 0.45 (consistent with H8's 0.19–0.67), Hybrid
    t = 0.3 directed "joy" 0.58. Hybrid merged 403 tensors (same as the probe)
    and designed a male voice from a brief alone.
  - A Voice Lab cast of four VoiceDesign takes ran at 50.0 ms/frame aggregate
    after a co-residency phase with three 1.7B models (CustomVoice, VoiceDesign,
    Hybrid); the headroom rule then unloaded CustomVoice.
  - ChatGPT as voice director answered "a bit younger" with exactly the intended
    mix: two identity-keeping experimental moves (nudge −0.5, anchored brief
    with acoustic changes) plus one stable re-describe, reasons in German.
- **Evidence:** HTTP/MCP/browser QA 2026-11-15 (session `vl-29afae7e4c64`,
  draft `5a567791` from the MCP test); backend log `voicebox-studio-backend-12880.log`.
- **Implication:** the foundations work end to end; quality is unjudged. Mixed-
  engine rounds pay model switches — group rounds by engine when speed matters.
- **Status:** implemented · technically tested · run on ROCm · not subjectively qualified.

## L-2026-11-25 · CustomVoice renders identity with a ceiling; "relatives" need ≥ 1σ

- **Finding (served ROCm path, one source voice, same seed/text):** a
  CustomVoice take re-encodes to only ≈ 0.6–0.7 centred similarity of the vector
  it was rendered from. Sampling around a voice ("relatives") with spread
  0.2–0.9σ stays inside that ceiling (identity to source 0.55–0.65, not distinct);
  1.2σ → 0.52, 1.8σ → 0.40, 2.5σ → 0.37 (weak gender flip), 3.0σ → 0.35.
  Closed-loop input correction (`v += α·(target − enc(render(v)))`, standalone,
  2 seeds) gained only +0.04…0.07 at α = 0.5 and overshot at α = 1 — within seed
  noise.
- **Evidence:** HTTP runs 2026-11-15 (draft `5a567791`), probe
  `backend/benchmarks/vector_feedback_probe.py` → `h20-vector-feedback-20261115`.
- **Implication:** sibling defaults 1.0/1.5/2.0σ (slider 0.6–2.4); identity
  estimates near 0.6 for directed takes are the engine's normal, not a failure;
  vector feedback is not a cheap fidelity fix (H20 weak).
- **Status:** measured on ROCm (encoder estimates) · not listened.

## L-2026-11-26 · Hot-reloaded Studio page + stale companion lost Voice Lab sessions

- **Finding:** Vite updated the Studio page live while the owner's companion
  process kept old code; the Lab rendered (server routes) but every session save
  returned `Not found`. Three sessions survived only as server History.
- **Evidence:** owner report 2026-11-15; `/studio-control/lab/sessions` → 404 on :7860.
- **Implication:** every new companion capability needs a version handshake
  (`/lab/version`) and a client fallback (browser draft mirror + recovery from
  History). Telling users "restart Studio" is necessary but not sufficient.
- **Status:** fixed and browser-verified (stale banner on :7860, recovery on :7861).

## L-2026-11-27 · One merged model covers design, direction, anchored redesign and ICL cloning (H25, H19)

- **Finding (standalone harness, eager CodePredictor, German, same text/seed per
  cell, automated metrics, not listened):** the served Hybrid (CustomVoice→
  VoiceDesign t = 0.3) was rendered against the specialised checkpoints on one
  workflow matrix.

  | Workflow | Specialist | Hybrid t = 0.3 |
  |---|---|---|
  | Design from text (6 briefs × 2) | VoiceDesign: gender 12/12, WER median 0 (max 0.04) | gender 12/12, WER median 0 (max 0.09) |
  | Directed saved voice, neutral (4 voices) | CustomVoice: identity 0.74 | 0.72 |
  | … joy / angry | 0.73 / 0.73 | 0.65 / 0.68 |
  | … sad / whisper | 0.58 / 0.69 | 0.52 / 0.39 (male voices 0.14–0.48) |
  | "Same voice, but much older" (vector + description, 2 voices) | VoiceDesign anchor: identity 0.37, −32 dB, 16.4 s | identity 0.76, −24 dB, 13.0 s (neutral 10.5 s) |
  | ICL cloning from the reference (4 voices) | Base: identity 0.73, rank-1 3/4 | 0.80, rank-1 4/4 (CustomVoice 0.78, 4/4) |
  | Built-in speakers | CustomVoice: WER ≤ 0.05 | WER 0 |

  Identity = centred cosine against the **fixed** 243-take probe centre
  (`research_lab.Scorer`; earlier probes centred per run, so absolute values
  differ from L-2026-11-23/25). Speed is the same for every engine (131–148
  ms/step at B4 eager, ≈ 36–46 ms/frame aggregate); each model holds 4.0 GB
  after load (peak 5.7–7.0 GB at B4).
- **Surprises:** (1) CustomVoice and the Hybrid do **ICL cloning** at least as
  faithfully as Base by the encoder metric — the ICL ability survives both
  fine-tunes, so a reference-faithful path does not need the Base Talker.
  (2) The Hybrid keeps identity far better than the VoiceDesign anchor for
  "same voice, but older". (3) An instruction barely acts on top of an ICL
  prompt in any engine (joy/whisper: no pitch or level change) — the reference
  dominates delivery. (4) VoiceDesign ignores "whispering" in a brief
  (voiced ratio 0.80–0.86, as normal speech). (5) A three-way merge
  (Base + 0.4·ΔCV + 0.3·ΔVD) brought no advantage: design 11/12, lower identity
  under directions.
- **Weak spot:** strong directions (sad, whisper) cost the Hybrid more identity
  than CustomVoice on male voices.
- **Evidence:** `backend/benchmarks/unified_probe.py`, run `u23-unified-20261123`
  (`summary.json`, `engines.json`, listening page), 2026-11-23, RX 9070 XT, ROCm
  7.14, Torch 2.12, qwen-tts 0.1.1, bf16/SDPA. n = 2–12 per cell.
- **Implication:** "one resident 1.7B model for every Qwen workflow" is
  technically plausible (4 GB instead of 8–12 GB, no model switches). It is not
  qualified: listening experiments `s23-hybrid-one-engine` and
  `s23-faithful-without-base`, then a 30-request varied run for Hybrid ICL.
- **Served path (2026-11-23, Studio-managed ROCm server, HTTP `/generate/qwen-batch`,
  one Voice-Lab-style session per engine set: design 4 → direct 4 → design 4 →
  direct 4 → "older" 2; ≈ 125 s of audio; `served_unified.py`, one run each):**

  | Engine set | session wall | rounds 3–5 | peak VRAM | server ms/frame (design / direct) |
  |---|---:|---:|---:|---|
  | Hybrid, upstream | 99 s | 55 s | 4.3 GB | 50–59 / 46–52 |
  | VoiceDesign + CustomVoice, upstream | 237 s | 134 s | 8.5 GB | 121–133 / 99–100 |
  | Hybrid, graph (anchored row upstream) | 69 s | 44 s | 4.7 GB | 24–25 / 21–23 |
  | VoiceDesign graph + CustomVoice upstream (today's defaults) | 172 s | 110 s | 8.7 GB | 22–24 / 114–120 |

  The Hybrid ran in graph mode for design *and* recipe rows without fallback
  in this session (not a qualification: graph has a known ≈ 1 % omission class).
  Model loads cost ≈ 8–12 s each; they explain only a small part of the gap.
  **Open, reproduced but unattributed:** on the server, VoiceDesign and
  CustomVoice *upstream* B4 batches cost 229–314 ms per step where the Hybrid
  costs 148 (standalone all three: ≈ 135–145). Same batch path in code, no
  runtime events, graph mode unaffected. Until attributed, read the session
  ratio as "this workload on this server", not as a property of the merge.
- **Status:** technically tested · measured on ROCm (probe and one served session per set) · experimental.
  **Listened 2026-11-24 (L-2026-11-33):** ICL confirmed (Hybrid closer than Base in 3/4 voices); Hybrid direction preferred over
  CustomVoice; Hybrid *design* slightly behind VoiceDesign; the "older" advantage is withdrawn (the Hybrid take did not sound older).

## L-2026-11-28 · Two-second previews with exact continuation; real streaming is within reach; MIOpen search stalls decodes

- **Previews (H21):** eight design candidates of 25 frames (2 s) render as one
  batch in 3.5 s eager / **1.9 s with the graph CodePredictor** (Hybrid). A
  chosen preview is finished by *replaying its codes as a forced prefix*
  (`research_lab.Control(prefix=…)`; the CodePredictor is skipped during the
  prefix): the finished take starts with bit-identical codes
  (`prefix_exact: true`), so seed determinism across batch shapes — the open
  question of H21 — is not needed. Finishing two chosen takes: 7.8 s (graph);
  eight full takes from scratch: 10.7 s. Preview vs finished take (n = 8):
  gender side agrees 8/8, centred identity 0.70–0.86 (median ≈ 0.80).
- **Streaming (H18), scalar Hybrid stream, standalone:**

  | CodePredictor | first frame | 4-frame packet ready + decode = first audio | steady ms/frame | real-time factor |
  |---|---:|---:|---:|---:|
  | upstream (eager) | 135 ms | ≈ 550 ms | 127–135 | 1.6–1.7 (too slow) |
  | graph (production mode, unchanged) | 58 ms | ≈ 240 ms | 50–52 | 0.62–0.65 |
  | full-graph (scalar research mode) | 60 ms | ≈ 205 ms | 36–39 | 0.45–0.49 |

  RTF = wall / audio (< 1 is faster than real time). The first 4-frame packet
  decoded alone differs from the one-shot decode by ≤ 0.014 peak (causal codec).
  The first request after capture pays ≈ 5 s (graph capture).
- **Streaming end to end in the harness (`streamdemo`):** 18 s takes handed out
  in 4-frame packets *while the Talker is still generating* (decode inline
  between steps, fixed warmed shapes): first audio after 223–229 ms, real-time
  factor 0.68, **0 underruns** against a real-time playback clock, codes
  identical to the one-shot result (graph CodePredictor; 2 cases × 3 packet
  settings, one run each). 8-frame packets: 430–437 ms to first audio.
  full-graph re-captured for every new prefill shape (≈ 5 s before the first
  packet of each request) — the CodePredictor-only graph is the robust choice.
  **Caveat:** decoding packets with a truncated left context is *not*
  sample-equivalent to the one-shot decode (SNR 14 dB with 8 frames of context,
  18–19 dB with 24): the codec decoder contains a transformer over the whole
  past. Whether that is audible is a listening question
  (`s23-streaming-seams`); an exact stream needs a stateful decoder or a longer
  context.
- **Codec cold starts (runtime/environment):** the first decode of a process
  costs ≈ 12.5 s regardless of settings; after that every *new tensor shape*
  triggers a MIOpen search: with the default find mode 2.6 s (8 frames) and
  5.0 s (8 × 25 frames), with `MIOPEN_FIND_MODE=2` (FAST) 0.07 s and 0.40 s;
  warm decodes are unchanged (26–78 ms). One run per mode
  (`codec_cold_probe.py`, `codec-cold-findmode-*.json`).
- **Guidance (H30/H31), classifier-free guidance on codebook-0 logits:**
  speaker guidance (twin row with the population-mean speaker) does **not**
  raise identity (0.74/0.71/0.74/0.72 for s = 1/1.5/2/3 on CustomVoice; Hybrid
  alike) — the identity ceiling is not a sampling effect: **refuted**.
  Instruction guidance amplifies "sad" monotonically on the Hybrid (duration
  7.1 → 8.9 → 10.2 s, level −29 → −34 → −36 dB for s = 1/2/3) at an identity
  cost (0.73 → 0.60); whisper, joy and anger show no consistent gain. It
  doubles the batch. n = 2 voices: **weak**.
- **Evidence:** `control_probe.py` (`cfg`, `preview`, `stream`, `streamdemo`),
  run `c23-control-20261123` (`h21-timing-*.json`, `h18-stream-*.json`).
- **Implication:** an "eight voices in two seconds, finish the one you like"
  loop and a real streaming route are implementation work, not research; both
  need fixed decode shapes warmed at load and are candidates for
  `MIOPEN_FIND_MODE=2` in the server (to be A/B-tested on the served path
  before changing it).
- **Status:** measured on ROCm (standalone probe, n = 3 per streaming cell) · not on the served path · not listened.

## L-2026-11-29 · Real whispering is latent but rare; steering and a speaker-space axis make it available without changing weights

- **Finding 1 — the ability exists, the instruction rarely reaches it.** On the
  Hybrid, "Whisper softly and secretively, very quiet and breathy." produces
  *real voiceless* whispering (voiced-frame ratio < 0.3; neutral speech ≈ 0.75)
  in only **14 of 96** best-of-3 selections (12 voices × 8 texts, i.e. roughly
  1 take in 20), for almost every voice at least once. Most takes are merely
  quieter. CustomVoice gives a breathy half-whisper (voiced 0.40–0.43 on two of
  four voices); VoiceDesign ignores "whispering" in a brief. The codec therefore
  *can* represent whispering — the gap is in conditioning, not in the decoder.
- **Finding 2 — filtered self-distillation.** Keeping the rare hits (selected by
  the automated voicing criterion) gave 12 training pairs (expressive, neutral;
  same voice and text) from 10 voices. Ways to use them, all leaving the merged
  weights untouched, tested on **held-out voices** (Jakob, Markus — both male,
  never used for extraction) and held-out texts, 8 takes each, no instruction:

  | Method | real + intelligible whisper (voiced < 0.3, WER ≤ 0.15) | notes |
  |---|---:|---|
  | none | 0 / 8 | voiced 0.79 |
  | instruction only | 0 / 8 | voiced 0.75; identity drops 0.70 → 0.37 without whispering |
  | **Activation steering, one layer** (H32): mean Talker activation difference of frames 4–60, weight 1 with decay 0.99 per frame — layer 12 / 16 / 20 | **6 / 8 · 5 / 8 · 6 / 8** | all takes voiceless or nearly (0.00–0.28); durations 5.7–13 s (neutral 5.2–7 s), one 25 s outlier at layer 20; weight 2 breaks (0–1 / 8) |
  | … same, direction from *all* frames, no decay (first attempt), layer 12 | 5 / 8 | about twice as long, 3 takes with word errors |
  | **Speaker-space axis** (H34a/H17): speaker vector + mean(enc(whisper take) − enc(neutral take)) | **4 / 8** | Jakob 4/4 with WER ≤ 0.06 at normal pace; Markus 0/4; ×2 and ×4 are worse (non-monotonic) |
  | Learned slot offset (H34): 2,048 trainable numbers in the speaker slot, backprop through the frozen model | 0 / 8 (×1.5: 1 / 8) | overfits 12 pairs: train NLL 2.14 → 1.90, held-out 2.02 → 2.07 |
  | Inline-tag LoRA (H36): rank 16, layers 14–27, 8.7 M parameters, 300 steps, lr 1e-4 | 0 / 8 | speech intact (WER 0, identity 0.64–0.76) but no whisper; train 2.0 → 0.9, held-out 2.03 → 2.74; the tag is no longer read aloud |

  The instruction itself hardly changes the likelihood of real whisper codes
  (held-out NLL 2.02 without, 2.00 with the instruction).
- **Finding 3 — the library's fine-tuning loss is misaligned (qwen-tts 0.1.1).**
  `forward_sub_talker_finetune` returns a CodePredictor loss whose labels are
  shifted by one codebook (`forward_finetune` aligns logits and labels, then the
  generic causal-LM loss shifts again): 12.5 nats on the model's own sample
  where the aligned cross-entropy is 3.6. The first offset/LoRA/distillation
  runs of this session trained on it — the LoRA "destroyed speech" (WER 1.0) and
  a 0.6B student collapsed while their losses fell. `research_train.teacher_force`
  now aligns the labels itself; the corrupted runs are kept under
  `shifted-loss-runs/`. Upstream's repository has a later "fix finetuning bug"
  commit (2026-03-17, not verified to be this one).
- **Pitfalls:** (1) Steering with the mean difference on several layers at once,
  or with weight ≥ 2, runs takes into the frame cap: a deeper layer's difference
  already contains the shallower ones, and takes of different length put "not
  at the end yet" into the difference, which suppresses end-of-speech — extract
  from a fixed early frame window and let the weight decay. (2) Encoder identity
  is meaningless for voiceless speech; judge identity by ear. (3) A forward
  hook that *returns* a value replaces the module output. (4) A falling
  training loss with collapsing free-running output is a reason to check the
  loss against a hand-computed value before blaming the data.
- **Evidence:** `expressive_probe.py` (`pairs`, `steer --plan wide|single|window`,
  `offset`, `lora`), run `x23-expressive-20261123` (`summary.json`,
  `pairs-whisper-self.json`, `h32-wide-steering-overshoot.json`), 2026-11-23,
  standalone, eager, seed 2311.
- **Implication:** the cheapest, most composable carriers of a new delivery are
  a **steering direction** and a **speaker-space axis** (already the shape of
  recipe `moves`); both need only a handful of pairs of the same voice and text
  and no training. Gradient-trained structures need far more than 12 pairs.
  This is the pipeline prepared for the owner's reference clips (scream, cry,
  laugh; `docs/research/expressive-reference-spec.md`), where pairs come from
  real audio instead of rare self-hits.
- **Status:** measured on ROCm (probe, n = 8 per method, automated criterion) · experimental.
  **Listened 2026-11-24 (L-2026-11-33):** steering 4/4 real whisper, axis 2/4 (one voice), instruction and offset none; the
  voicing criterion matched the ear in 16/16 takes. Open quality issues: very low level, long takes, a loud start.

## L-2026-11-30 · Speaker vectors can be predicted from a description without rendering VoiceDesign audio (H23)

- **Finding:** a ridge regression from a brief to the speaker vector, trained on
  VoiceDesign's own short takes, proposes a vector that renders (Hybrid, no
  description at render time) as a voice with the described gender and pitch
  region. The vector does not carry pace; adding the brief as text restores it.
- **Data:** 480 generated English briefs (gender × age × pitch × timbre × pace ×
  mood, German speech) × 2 VoiceDesign takes of 49 frames (≈ 4 s), rendered as
  B16 batches at 135 ms/step (16 takes in 6.6 s). Stored per take: codes,
  encoder vector, and three brief representations taken from the model itself.
- **Fit (384 train / 96 held-out briefs, target = mean of the two takes in a
  32-component PCA space; centred cosine):**

  | Quantity | Value |
  |---|---:|
  | two VoiceDesign takes of the *same* brief (how one-to-many design is) | 0.45 |
  | two takes of different briefs | 0.03 |
  | prediction → a real take: attribute one-hot | 0.66 |
  | … mean-pooled text embedding of the brief (no Talker pass) | 0.65 |
  | … Talker state at the last prefill position | 0.68 |
  | gender side of the predicted vector | 95-96 of 96 for the best settings (≥ 0.96 for every feature set) |
  | retrieval of the right brief among 96, top-1 / top-5: one-hot | 0.04 / 0.22 |
  | … Talker last prefill state | 0.15 / 0.43 (chance 0.01 / 0.05) |

  The prediction is a conditional *mean*: closer to any real take than a second
  sample is, but less individual. The model's own prefill state carries more
  brief-specific information than the attributes that generated the brief.
- **Rendered check (16 held-out briefs, Hybrid, same text and seed):**

  | Variant | gender | WER max | similarity to the teacher's takes of that brief | F0 male low / mid / high | chars/s slow / mid / fast |
  |---|---|---:|---:|---|---|
  | predicted vector, no description | 16/16 | 0.03 | 0.63 | 87 / 124 / 171 Hz | 15.1 / 14.4 / 14.5 |
  | predicted vector + brief as text | 16/16 | 0.06 | 0.60 | 108 / 124 / 154 Hz | 12.4 / 12.8 / 15.6 |
  | prediction + sampled residual (variety) | 15/16 | 0.00 | 0.44 | 83 / 149 / 170 Hz | 15.3 / 13.6 / 15.8 |
  | Hybrid design from the brief (no vector) | 16/16 | 0.00 | 0.46 | 94 / 106 / 147 Hz | 13.6 / 13.8 / 15.9 |

- **Evidence:** `text_to_vector_probe.py`, run `v23-text-to-vector-20261123`
  (`fit-vd.json`, `summary.json`, `predictor-vd.pt`), 2026-11-23, standalone.
- **Limits:** briefs come from one template family (in-distribution test);
  free-form and German-described briefs are untested; the "last state" feature
  needs a prefill pass of VoiceDesign (tens of ms), the pooled text embedding
  needs only the embedding table; timbre/mood words are not measured; nothing
  listened. A mean predictor cannot produce a strikingly individual voice —
  variety needs the residual sampler or a generative head.
- **Implication:** "describe → instant vector proposals → 2-second previews on
  the vector engine" is feasible without loading VoiceDesign for rendering, and
  proposals are reproducible, blendable recipe vectors with delivery control.
  The 960 short takes are also direct distillation targets (L-2026-11-32).
- **Status:** measured on ROCm (probe, n = 16 rendered / 96 fitted) · experimental.
  **Listened 2026-11-24 (L-2026-11-33):** preferred over the Hybrid's text design in 9 of 16 comparisons, never worse; level
  difference of 3-5 dB not controlled.

## L-2026-11-31 · A fresh agent could not discover Voicebox's production capabilities over MCP; descriptions and a playbook fix most of it

- **Finding:** an agent with no project knowledge, restricted to the MCP surface
  (server instructions, tool names/descriptions/schemas, informational calls),
  planned nine production tasks. **Before:** it concluded "a TTS/STT utility"
  from the server instructions; confidence 3/5 for design-and-keep, 1/5 for
  "same person, but older", blends and relatives (the recipe format was
  unguessable: `takes` was an untyped `dict`), 2/5 for the Hybrid (visible only
  as an enum value, no guide, no maturity); it found no way to wait for or
  verify a take, and no cloning from a file. **After** (new instructions,
  `voicebox.capabilities`, a `workflows` playbook guide and a Hybrid guide,
  typed take/recipe schemas with examples, `generation_status(wait_seconds)`,
  `transcribe(generation_id)`, `clone_voice`): it could plan every task after
  three calls (capabilities, playbook, profiles); confidence 4 for design,
  blends/relatives, Hybrid (with its experimental maturity) and verification,
  5 for cloning, and it reported podcast/previews/streaming as *explicitly*
  Studio-only instead of guessing.
- **Root cause worth remembering:** FastMCP publishes only the `description=`
  string and the parameter schema. The tools' Python **docstrings — where the
  take keys and recipe examples were documented — are invisible to agents.**
- **Caveat of the retest:** the client cached the old schemas of the eleven
  existing tools across the server restart (only the two new tools were
  loaded fresh), so the "after" run still saw stale `speak`/`design_voices`
  descriptions; the guides and instructions carried the improvement. The typed
  schemas are covered by tests instead (`test_agent_voice_tools.py`).
- **Second round from the retest:** `voicebox.list_takes` (no way to find an
  earlier take's id), "Returns {…}" in descriptions, reconciled whisper
  guidance between the delivery guide and the playbook, feature flags separated
  from the MCP surface in `capabilities`.
- **Evidence:** two sub-agent runs 2026-11-23 (planning level, no rendering);
  live check of the restarted server with a FastMCP client (13 tools, new
  instructions, guides `voicebox-workflows` 9.3 k chars and `qwen3-tts-hybrid`).
- **Implication:** every new agent-reachable capability needs (1) a line in the
  server instructions or `capabilities`, (2) typed parameters with one example
  in the description, (3) a playbook section. Not available to agents yet:
  podcast production, previews/streaming, listening experiments.
- **End to end:** `mcp_playbook_e2e.py` runs the playbook's examples through a
  real MCP client against the live server: capabilities → design 2 takes →
  wait → analysis → transcribe by take id (WER 0) → Hybrid design → Hybrid
  direction on that take → "older" recipe → list_takes → keep_voice; 22 tool
  calls, 96 s including two model loads, everything completed, test data
  removed afterwards.
- **Status:** implemented · technically tested (focused tests) · verified live (planning by a fresh agent; scripted end-to-end render through MCP). A fresh agent rendering end to end on its own is still open.

## L-2026-11-32 · The 0.6B model saves memory, not time; it can learn voice design from the 1.7B teacher

- **Runtime facts (standalone, eager CodePredictor, built-in speaker, 3 runs per
  cell):** 0.6B CustomVoice holds **2.05 GB** after load (1.7B: 4.06 GB) but
  runs at **the same speed**: 132 vs 130 ms/step at B1 and 134 vs 136 ms/step
  at B4. Both Talkers have 28 layers (hidden 1,024 vs 2,048); the eager loop is
  bound by kernel launches and host waits, not by layer width
  (L-2026-11-17). A smaller model becomes a *speed* lever only after the launch
  overhead is removed (graph modes; untested on 0.6B).
- **Out of the box (not documented upstream):** the 0.6B CustomVoice without a
  speaker row and with an English description already yields the described
  gender in 26/32 held-out briefs with intelligible speech (WER median 0) —
  "0.6B has no instruction control" is not the whole story.
- **Distillation pilot (H35):** the 12 Hz codec is shared across sizes, so codes
  rendered by the 1.7B VoiceDesign teacher are direct targets. LoRA (rank 32,
  all 28 Talker layers, 20.2 M parameters, lr 2e-4, 1,500 steps ≈ 7 min) on 896
  short teacher takes (448 briefs × 2, 49 frames each ≈ 1 h of audio), no
  speaker slot, no end-of-speech label:

  | 32 held-out briefs | before | after |
  |---|---:|---:|
  | described gender | 26/32 | **31/32** |
  | WER median | 0.0 | 0.0 |
  | similarity to the teacher's takes of the same brief | 0.31 | **0.41** (teacher take-to-take: 0.45) |
  | … to the teacher's takes of other briefs | 0.15 | 0.19 |
  | teacher-forced held-out loss | 2.49 | 2.43 |

  Pitch and pace attributes do not order cleanly yet (male low/mid/high 95 /
  113 / 102 Hz). A first run with the library's misaligned CodePredictor loss
  (L-2026-11-29) collapsed completely (WER 1.0) while its loss fell 4.72 → 3.66.
- **Evidence:** `distill_probe.py` (`facts`, `train --suffix fixed`, `evaluate`),
  run `d23-distill-06b-20261123` (`facts.json`, `train-fixed.json`,
  `summary.json`; corrupted first run under `shifted-loss-runs/`), 2026-11-23.
- **Implication:** a design-capable 0.6B engine (2 GB) is a data and training
  question, not an architecture question: the next step is 10–20× the data with
  full-length takes (end-of-speech), German-only briefs for specialisation, and
  a listening comparison against the Hybrid. Direction and speaker-vector use
  on 0.6B need the 0.6B Base encoder (1,024-d vectors; not compatible with the
  1.7B space).
- **Status:** measured on ROCm (probe, n = 32) · experimental.
  **Listened 2026-11-24 (L-2026-11-33):** the distilled student is *worse* (artefacts, one gender flip; before 6, after 1) - the
  automated improvement did not survive listening. Not usable in this form.

## L-2026-11-33 · First listening round: where the session-23 metrics held and where they misled

- **Evidence base:** 651 Listening Lab events (one rater, the owner; 13 probe
  experiments and 12 Voice Lab sessions, 2026-11-15…24). Every comment mapped
  to its take with `python -m backend.benchmarks.listening_digest`; full table
  in `docs/harvest/2026-11-24-session-24.md` §1. Everything below is n = 1
  listener and 1–2 takes per cell.
- **Held (ear agrees with the metric):** Hybrid and CustomVoice ICL are at
  least as close to the reference as Base ICL (3/4 voices each; L-2026-11-27).
  Whisper: steering gave real whisper in 4/4 listened takes, the speaker-space
  axis in 2/4 (one voice), instruction and slot offset in none — and the
  voicing criterion (voiced ratio < 0.3) agreed with the ear in **16/16**
  takes, so it is a usable detector (L-2026-11-29). Packet-wise decoding is not
  heard (2/2 "same"). 12 codebooks are "80–90 %", 8 are unusable.
- **Misled — corrections:**
  1. *"Same voice, but older" on the Hybrid is not better than the VoiceDesign
     anchor.* Identity 0.76 vs 0.37 was read as an advantage; by ear the Hybrid
     take "does not sound older" (both voices, plus the 2026-11-15 t = 0.3
     take: fit 2, identity 5). The identity stayed high because nothing
     changed. The anchored VoiceDesign takes do sound older (fit 4–5) and were
     still rated identity 3–4 while the encoder gave 0.15–0.50: **encoder
     identity counts ageing as a different speaker.** Never score a
     transformation by identity alone; pair it with a measure of the intended
     change.
  2. *Hybrid design is not "on par" with VoiceDesign.* Gender 12/12 and WER 0
     do not measure description fit: 0 wins, 2 losses, 2 ties, 1 undecided;
     VoiceDesign follows pace and energy words harder.
  3. *The 0.6B design distillation is worse, not better* (before 6, after 1,
     tie 1): artefacts, "robotic" stress, one gender flip — while gender
     accuracy and teacher similarity rose (L-2026-11-32). None of our
     automated metrics hears artefacts.
  4. *The Hybrid is the better director by ear* (expression 3:1, identity 2:1
     with 2 ties) although its encoder identity is lower; CustomVoice rendered
     "neutral" and "joy" as audibly *angry* in two of four takes.
- **Exceeded:** vectors predicted from the description (L-2026-11-30) beat the
  Hybrid's own text design in 9 of 16 comparisons and lost none; the notes say
  "older", "frail", "more character", "less studio". Confound: those takes are
  3–5 dB quieter.
- **Method:** (1) A/B takes differed in level by 3–10 dB in several
  experiments; session-24 experiments are level-matched
  (`research_experiments_s24.level_match`). (2) Notes say "A"/"B" as displayed;
  the side is a stable hash, now also stored in each event
  (`context.shown`). (3) An automated metric earns trust only after it has been
  compared with listening once — the whisper criterion has, identity under
  transformations and "design fit" have not.
- **Status:** subjectively qualified by one listener (qualitative, n = 1) · automated numbers unchanged.

## L-2026-11-34 · VoiceDesign realises few of the attributes a brief names: gender, pitch, "very old", some moods — not timbre words

- **Finding:** in the 960 labelled VoiceDesign takes of L-2026-11-30 (random
  factorial briefs: gender, age, pitch, timbre, pace, mood; 4-s takes) only
  part of the description is recoverable from the audio. One-vs-rest AUC of a
  linear classifier, 5-fold grouped by brief, from (a) the take's speaker
  vector and (b) the mean Talker activation of the Hybrid when the take's codes
  are teacher-forced as a plain vector row **without the description in
  context** (layers 4–24 agree within ±0.03, layer 16 shown):

  | Attribute | AUC vector | AUC activations L16 |
  |---|---:|---:|
  | gender | 0.99 | 0.99 |
  | pitch high / low / mid | 0.84 / 0.83 / 0.56 | 0.85 / 0.83 / 0.61 |
  | age "about eighty" | 0.81 | 0.81 |
  | age 20s / 30s / 40s / 50s / late sixties | 0.52 / 0.54 / 0.56 / 0.63 / 0.56 | 0.55 / 0.56 / 0.56 / 0.64 / 0.56 |
  | mood shy / energetic / tired / cheerful | 0.71 / 0.65 / 0.66 / 0.62 | 0.69 / 0.67 / 0.64 / 0.60 |
  | pace fast / slow | 0.66 / 0.63 | 0.65 / 0.64 |
  | timbre raspy | 0.62 | 0.61 |
  | timbre nasal / breathy / husky / warm / smooth / clear / resonant | 0.47–0.55 | 0.49–0.53 |

  A ridge regression of age in years from the vector reaches Spearman 0.32–0.39
  (mean absolute error ≈ 15 years); the fitted mean moves only from 47 to 61
  years between "twenties" and "eighty".
- **Reading:** two independent representations agree that a single timbre word
  inside a multi-attribute brief leaves no systematic trace, and that age is
  rendered only at the extreme with explicit acoustic descriptors
  (consistent with L-2026-11-10 and with the owner's "the range you can prompt
  is not very wide", "age is hit by chance"). "Nasal" is not a controllable
  property of this model through the brief.
- **Limits:** 4-second takes; one template family; mean-pooled features (a
  property carried only by short events would be missed); the Hybrid, not
  VoiceDesign, produced the activations.
- **Evidence:** `backend/benchmarks/capability_probe.py` (`acts`, `decode`), run
  `x24-capabilities-20261124` (`decode.json`, `acts-vd-dataset.pt`), 2026-11-24,
  standalone, Hybrid t = 0.3, teacher-forced NLL 1.10.
- **Implication:** (1) Design chips and the assistant's briefs should lean on
  what is realised (pitch, pace, energy, strong age descriptors) and stop
  promising timbre adjectives. (2) An accurate age control cannot be learned
  from VoiceDesign's own output — it needs speakers with known age (a public
  corpus with age metadata) or listening labels (H24). (3) Attribute axes from
  description labels exist only for gender, pitch, "very old" and a few moods.
- **Status:** measured on ROCm (probe, n = 960 takes) · consistent with owner listening · not a listening result itself.

## L-2026-11-35 · Spontaneous laughter can be replayed as a code prefix on any voice; two examples are not enough to steer it

- **Observation (owner, 2026-11-24):** two takes start with a laugh —
  `direct-hybrid_joy-jakob-0` (Hybrid, joy direction, a giggle of ≈ 0.6 s) and
  `H13-anchored_male-short_man-1` (VoiceDesign + anchor, breathy laughter of
  ≈ 0.8 s). In the first 13 codec frames both show short loud bursts separated
  by gaps before speech begins.
- **Screening criterion ("onset event"):** ≥ 2 bursts and sustained speech
  starting ≥ 0.6 s after the start. True for both confirmed takes, false for
  0/24 neutral takes of the probe. It is calibrated on two positives and not a
  laughter classifier; two earlier detector ideas failed (rhythm/spectral
  repetition ranked the positives 59th and 195th of 204; Whisper token
  timestamps put the first token at 0.0 s for every take).
- **Results (Hybrid, 4 saved voices × 2 neutral texts, vector rows):**

  | Method | onset events | text after the laugh | encoder identity |
  |---|---:|---|---:|
  | neutral | 0 / 24 | — | 0.68 |
  | instruction "joy" | 0 / 24 | — | 0.59 |
  | instruction "start with a short laugh, then speak while laughing" | 4 / 24 | intact | 0.53 |
  | **prefix: the giggle's first 8 frames forced, then free generation** | **8 / 8** (by construction) | WER 0, complete | 0.67 (0.60–0.72 per voice) |
  | prefix: the breathy laugh's first 11 frames (foreign voice) | 8 / 8 | WER 0, complete | 0.38 |
  | onset steering (mean activation of the laugh frames − first frames of neutral takes, decay 0.85), layers 12/16/20, weight 1–2, one seed | 0–3 / 8 | intact | 0.47–0.59 |

  The prefix is the wav re-encoded by the codec and replayed with
  `research_lab.Control(prefix=…)`; the model then speaks the *whole* text.
  Steering mostly delays the start of speech instead of laughing (weight 2 at
  layer 12: 1.9 s of silence, 0 events).
- **Evidence:** `backend/benchmarks/laugh_probe.py`, run `x24-laughter-20261124`
  (`summary.json`, `steer-laugh-onset.pt`), seed 2411, 2026-11-24.
- **Listened (owner, 2026-11-24, `s24-laughter`, level-matched, n = 1 listener):**
  both prefixes are heard as a real laugh with a natural transition in **8/8**
  takes (expression 5 in all, naturalness 5 in 7, 4 in 1). Identity after the
  prefix: 4–5 on the three male voices for both prefixes; on the female voice
  2 (the male giggle) and 3 (the breathy laugh) — "sounds completely different
  in delivery". The encoder's 0.38 for the breathy laugh was again too
  pessimistic (heard 4–5 on male voices). The four instruction takes
  pre-selected by the onset-event screen are real laughs too (**4/4**,
  expression 5, naturalness 5): the screen had no false positive among the
  takes listened to. The five pre-selected steering takes were rated expressive
  but are not laughs in the two cases with a note: "rather like crying or
  sobbing at the start" (layer 16 + joy instruction, Markus) and "a slight
  stutter, very natural" (layer 16, Emma).
- **Follow-up, measured, not listened (`laugh_probe own`):** each voice gets a
  prefix cut from *its own* screened take. The male voices had hits in the first
  24 instruction takes (4 in 18); the female voice needed mining: **1 onset
  event in 32 takes**. Own prefixes: text complete (WER 0, one take 0.08),
  encoder identity Emma 0.75/0.73 (male giggle on Emma: 0.65); the men's own
  laughs are long (1.0–2.7 s). The sob-like onset replayed as a 13-frame prefix
  with a sad instruction: text complete, the pitch of the male voices rises
  strongly (Jakob 112 → 241 Hz), encoder identity 0.02–0.61 — crying or a
  different voice is a listening question (`s24b-own-laugh-and-sob`).
- **Implication:** non-verbal events at the start of a take can be a *library of
  code prefixes* (laugh, giggle, sigh, breath) mined once and replayed exactly —
  no training, no weights, and composable with every engine row type. Whether
  a giggle recorded on one voice is acceptable on another was the listening
  question: yes within the same gender, no across genders.
  Laughter *inside* speech has no local positive example.
- **Status:** measured on ROCm (probe, n = 8 per method) · prefixes and screened instruction takes subjectively qualified by one listener · own-voice and sob prefixes not listened · experimental.

## L-2026-11-36 · Census by instruction: whispering, shouting, a blocked nose and sing-song are reachable; crying is not

- **Setup:** the same request on VoiceDesign (a strongly worded clause in the
  brief, two personas) and on the Hybrid (four saved voices + instruction), on a
  neutral text and on a text that fits the ability, 8 takes per cell
  (`capability_census.py`, run `x24-census-20261124`, 304 takes, seed 2411).
  The owner rated two takes per engine and ability on the fitting text,
  pre-selected by a screening feature and level-matched
  (`s24-capability-census`, 24 trials, 2026-11-24).

  | Ability | VoiceDesign | Hybrid | Heard (expression / naturalness, 1–5) |
  |---|---|---|---|
  | whisper | 5/16 voiceless (voiced ratio < 0.3) | 1/16 | VoiceDesign 5/5, 5/5 · Hybrid 5/5, 5/5 (one of them with voiced ratio 0.43) |
  | shout | F0 +53 %, spectral centroid +32 % vs the neutral take of the same text, WER 0.08 | F0 +22 %, centroid +11 %, WER 0 | VoiceDesign 4/3, 5/3 · **Hybrid 5/5, 5/5** |
  | cry | F0 +40 %, slower, 5 dB quieter | F0 +29 %, slower | VoiceDesign 3/5, 3/5 · Hybrid 3/5, 2/3 — "sad, but no sobbing or voice breaks" |
  | sing (lullaby text) | held-note ratio 0.36 (neutral 0.07), 7.8 chars/s | 0.16 (0.03) | VoiceDesign 5/4 "sing-song, not pretty, but there", 4/3 · Hybrid 3/3, 2/4 "no singing" |
  | a cold | — | — | VoiceDesign 3/4 "more nasal than usual", **5/5 "like a blocked nose, very good"** · Hybrid 2/4, 3/4 |
  | slurred | WER median 0 | WER median 0, slower | VoiceDesign 4/5 "slightly unclear, not really slurring", 3/3 · Hybrid 4/4, 3/3 "no slurring" |

- **Corrections:** (1) "VoiceDesign ignores whispering in a brief"
  (L-2026-11-27) held for a weak clause; a dedicated strong clause gives real
  whispering in about a third of the takes — for a *new* speaker, not for a
  saved identity. (2) L-2026-11-34 is about one adjective among six attributes;
  a dedicated clause for a blocked nose worked in one of the two takes heard.
  (3) Shouting needs no research on the Hybrid: the instruction is enough.
  (4) The whisper criterion is conservative: a take with voiced ratio 0.43 was
  also accepted as whispering.
- **Clarity is hard to reduce:** every one of the 32 "slurred" takes stays fully
  intelligible to the ASR, and by ear the best is "slightly unclear" — in line
  with the owner's "everything is very clear" for the innkeeper session.
- **Unlistened lead:** with the crying instruction on the *neutral* text, 2 of 8
  takes on each engine begin with an onset event before the sentence (up to
  2.3 s); none of the fitting-text takes the owner heard did. They are in
  `s24b-own-laugh-and-sob`.
- **Implication:** crying (sobbing, voice breaks) is the one requested ability
  without a single local positive example — it is the core of the Eleven v4
  pilot. Whisper, shout, a blocked nose and sing-song have positives that can be
  mined; for a blocked nose and singing there is no automated criterion yet.
- **Status:** measured on ROCm (probe, n = 8 per cell) · subjectively qualified by one listener on 2 pre-selected takes per cell · experimental.

- **Corrected 2026-11-24 (same day):** crying *is* reachable — not by instruction but with a sob prefix plus the sad
  direction (rated 5/5 on four voices), see L-2026-11-39.

## L-2026-11-37 · An "apparent old age" score that agrees with listening; a dosed vector move ages every test voice by that score

- **Score:** P("about eighty") from a logistic regression on the speaker
  vectors of the 960 labelled design takes (64 principal components;
  `capability_probe.OldAge`). On the twelve existing takes the owner had judged
  for "sounds older" (axis nudges, VoiceDesign anchor, Hybrid instructions at
  t = 0.3/0.5), the change of the score against the unchanged voice separates
  the judgements completely: **all 5 "not older" takes ≤ +0.03, all 7 "older"
  takes ≥ +0.10** (`agecheck.json`). The threshold was read off the same twelve
  takes (in-sample, one listener).
- **Dosed move** (Hybrid, 4 saved voices × 2 texts, same seed): the vector is
  moved along the gender's "very old" direction until *its own* score reaches a
  target, norm kept.

  | Variant | score of the rendered audio (median; Emma / Jakob / Markus / old man) | encoder identity | chars/s |
  |---|---|---:|---:|
  | unchanged | 0.02 (0.09 / 0.02 / 0.00 / 0.03) | 0.72 | 15.1 |
  | instruction "very old voice …" only | 0.09 (0.37 / 0.03 / 0.05 / 0.19) | 0.47 | 11.1 |
  | vector to 0.5 | 0.08 (0.10 / 0.08 / 0.01 / 0.05) | 0.60 | 15.8 |
  | **vector to 0.9** | **0.45 (0.53 / 0.29 / 0.19 / 0.50)** | 0.41 | 14.5 |
  | vector to 0.99 | 0.43 (0.72 / 0.12 / 0.12 / 0.68) | 0.38 | 14.1 |
  | **vector to 0.9 + instruction** | **0.65 (0.65 / 0.83 / 0.57 / 0.31)** | 0.05 | 10.3 |
  | activation steering "age 80", layer 20, half whisper strength | 0.63 (0.93 / 0.74 / 0.09 / 0.63) | 0.22 | 9.2 |

  At target 0.9 all four voices pass the +0.10 threshold; the instruction alone
  passes it only for the two voices that were already closest (which matches
  "the Hybrid does not make Jakob older"). The rendered score stays far below
  the vector's (0.9 → 0.45) and is not monotonic for two voices at 0.99: the
  dose must be closed-loop per voice (render, measure, re-dose), as in the
  vector-feedback probe (H20). Encoder identity falls with the score by
  construction (L-2026-11-33, correction 1) and says nothing here.
- **Attribute steering from labelled activations (H41):** class-mean
  differences of the Talker activations (960 takes, projected onto the 64
  leading components, scaled to the norm of the whisper direction) move the
  output into the class region of the activation classifier at half strength
  (age 0.07 → 0.54, raspy → 0.95, tired → 0.65 at layer 20; WER ≤ 0.07) but the
  takes become 10–15 dB quieter and encoder identity drops to ≈ 0.2; at full
  strength 1–3 of 8 takes run into the frame cap (the raw class difference is
  seven times smaller than the whisper direction, so "whisper strength" is a
  large multiple of it). The self-check uses the classifier the direction came
  from — it is a consistency check, not evidence of the percept.
- **Evidence:** `capability_probe.py` (`agecheck`, `age`, `steer`, `evaluate`), run
  `x24-capabilities-20261124` (`agecheck.json`, `summary-steer.json`), seed 2411.
- **Status:** score checked against 12 owner judgements (in-sample) · dosed move measured on ROCm (n = 2 takes per voice and variant) · not listened (`s24-age-dial`) · experimental.

- **Listened and re-measured 2026-11-24:** the move was heard as older in 3 of 4 voices and failed on the female voice;
  with the direction 4 of 4 (L-2026-11-39). The score does not measure real age: correlation −0.01 with the age of
  1,157 real speakers (L-2026-11-41). Use the real-speaker regressor for dosing; keep this score only as a marker of the
  *performed* old voice.

## L-2026-11-38 · Eleven v4 as a reference system: facts that shape the order (checked 2026-11-24)

- Verified against the official documentation, help centre, pricing and policy
  pages on 2026-11-24; the facts and the resulting clip order live in
  [`docs/research/expressive-reference-spec.md`](docs/research/expressive-reference-spec.md).
  Those that changed the plan: audio tags are free-form and **count as billed
  characters**; German is supported but no German dialect is documented and
  accent tags are marked experimental; instant clones reproduce the delivery of
  their sample and react less to expressions it lacks; two regenerations are
  free in the web interface; the public Prohibited Use Policy (section 12,
  2026-10-09) restricts using output to train or improve models unless the
  governing terms allow it — the owner's clearance has to cover exactly that.
- **Status:** external facts, checked once · re-check before a second batch.

## L-2026-11-39 · Second listening round: crying is reachable with a sob prefix plus direction; own-voice laughs keep the person; the age dial needs the instruction

Owner verdicts of 2026-11-24 on `s24-age-dial` (53 events) and
`s24b-own-laugh-and-sob` (complete). One listener, one take per cell.

- **Crying (H42) — corrects L-2026-11-36 ("crying is not reachable").** The
  0.9 s onset the owner had called "more like crying or sobbing" (a laughter
  steering take), replayed as a code prefix and followed by the direction
  "sad, broken voice, slow, sobbing and close to tears" on a sad text:

  | Voice | A/B against the direction alone | Rated: expressiveness / naturalness / identity | Owner note |
  |---|---|---|---|
  | Emma | direction alone preferred | 5 / 5 / 4 | "B shows real sobbing at the start, fluttering voice later. A is also VERY convincing"; sobbing audible mid-take (second 11) |
  | Jakob | prefix + direction | 5 / 5 / 4 | "clear sobbing, extremely good. B [direction alone] is almost neutral" |
  | old man | prefix + direction | 5 / 5 / 4 | "extremely strong"; direction alone "really sad, no breaking voice" |
  | Markus | prefix + direction | 5 / 5 / cannot judge | "direction alone: sad, not sobbing, not convincing" |

  The prefix **without** the direction is not a building block (Emma 3/3:
  "afterwards she sounds normal, the transition is unnatural"; Jakob 4/4 "the
  voice catches itself"). The direction alone reaches crying on one voice of
  four. Male pitch rises strongly with the prefix (Jakob 112 → 241 Hz) and the
  encoder identity is 0.02–0.61 — the owner still rated "plausibly the same
  person" (4) three times. That was one text and one seed.
  **Robustness run (not listened):** three
  new texts (sad, apology, matter-of-fact) × 2 seeds × 4 voices = 24 takes per
  arm: text complete (median WER 0, maximum 0.18), the prefix is reproduced in
  23 of 24 takes (onset rule), encoder identity 0.16–0.19 against 0.41 for the
  direction alone. Whether these are crying is for `s24c-crying-robust`.
- **Own-voice laugh prefixes (H38b): 4/4** real laughs with a natural
  transition (expressiveness 5, naturalness 5), identity 5 / 5 / 4 / 5; on Emma
  her own laugh beats Jakob's giggle for identity (was 2). A laugh must come
  from the voice itself; then the prefix keeps the person.
- **"Crying" census takes picked by the onset screen** were heard as an
  inward laugh with an intake of breath, a short breath, or a desperate voice
  without sobbing — expressive (5) but not crying. The onset screen finds
  *events*, not their kind.
- **Age dial (H43):**

  | Comparison | Result |
  |---|---|
  | vector moved to score 0.9 vs unchanged | older in 3 of 4 voices; **Emma: the unchanged take was chosen as older** although the score said 0.53 |
  | identity / naturalness of the moved take | 4 / 5 (Jakob), 4 / 5 (Markus), 2 / 5 (old man), cannot judge / 4 (Emma) |
  | moved + "very old" direction vs moved | **4 of 4** more credible as very old; naturalness 5, 5, 4, 5; identity 5 (Emma), 3, 3, cannot judge ("sounds 50–60 years older; conceivably the same person") |
  | direction alone vs unchanged | 1 of 2 (Markus older, Jakob same) |

  Owner: the older version is "less expressive … less variance or emotion"
  (Jakob's F0 spread falls from 54 to 16 Hz). The score trained on VoiceDesign
  labels failed on the female voice; see L-2026-11-41 for a score from real
  speakers that gets this case right.
- **Attribute steering (H41):** five of six comparisons "both bad" or "cannot
  judge" for one reason — the steered take "starts normal and becomes quiet
  from about second 1.5". Where the level held, the percept was there: "tired"
  on Jakob won clearly ("almost falls asleep while talking"), on Emma "as if she
  fell asleep, a bit too extreme", "raspy" on Emma "is rougher". Owner verdict
  on the experiment: "promising, but there are apparently still bugs". The
  level loss is not removed by level-matching (it happens inside the take).
- **Evidence:** Lab store feedback (`listening_digest --only s24`), runs
  `x24-capabilities-20261124`, `x24-laughter-20261124`.
- **Status:** subjectively qualified (n = 1, one take per cell) · crying and own laughs: robustness not yet listened · experimental.

## L-2026-11-40 · An AudioSet classifier as an independent ear: usable for whispering and breathy laughs, deaf to giggles and to the sobbing the owner heard

- **Setup:** AST fine-tuned on AudioSet (527 classes; revision pinned in
  `docs/research/model-artifacts.json`), evaluation only. 1,995 research takes
  scored in 1 s windows (every 0.5 s in the first three seconds), event groups =
  maximum over related classes (`event_screen.py`).
- **Window length decides.** Against the 19 takes the owner confirmed as real
  laughs, the laugh score of the first second separates them from 40 neutral
  takes with AUC 0.96 (16 of 19 above the neutral maximum); a 2 s window gives
  0.74, tiling a short window to ten seconds is worse. A 0.6–0.9 s event
  drowns in the sentence that follows.
- **Probabilities are tiny; only the comparison with neutral takes means
  something.** Confirmed laughs score 0.008–0.47 (median 0.04); neutral takes
  ≤ 0.02. A threshold of 0.5 would find nothing.
- **By event kind** (peak over the take; neutral maximum in brackets):

  | Heard by the owner | Classifier |
  |---|---|
  | breathy laugh prefix: 8/8 real laughs | 0.18 median, 8/8 above neutral (0.02) |
  | Jakob's giggle prefix: 8/8 real laughs | 0.01 median, **0/8** above neutral |
  | own-voice laughs: 4/4 | 4 of 8 takes above neutral |
  | whispering (4 takes) | 0.32, 0.40, 0.68 and one miss at 0.004 (0.004) |
  | shouting (4 takes) | 0.010–0.117 (0.024): ranked, margins small |
  | **crying, rated 5/5 on four voices** (sob prefix + direction) | cry score 0.01, **below the neutral maximum** (0.06); 24 robustness takes: median 0.009, maximum 0.036 |
  | "Sigh", "Gasp" | fire on neutral speech (95th percentile 0.67 / 0.58): unusable |

- **Consequence:** it is a screen for sustained voice qualities (whispering,
  possibly singing: one unlistened VoiceDesign take scores 0.70) and for one
  laugh type. It cannot stand in for listening on crying, and it does not
  replace the hand-made onset rule (which finds events but not their kind,
  L-2026-11-39). Its strongest finds across the archive are mostly runaway and
  degenerate takes; six plausible ones are queued for listening
  (`s24c-classifier-finds`).
- **Throughput note:** variable batch sizes made the scan 15× slower on this
  runtime (≈ 2.4 s per take against 0.15 s with a fixed batch of 16 and
  half-precision autocast).
- **Evidence:** `event_screen.py` (`scan`, `validate`, `finds`), run
  `x24-events-20261124` (`scan.json`, `validate.json`, `finds.json`; `scan-2s.json`
  keeps the 2 s scores).
- **Status:** technically tested against 35 owner verdicts (n = 1 listener) · finds not listened · experimental.

## L-2026-11-41 · Real speakers: age is partly in the speaker vector, accent is not; VoiceDesign's "very old" is unrelated to real ageing

Common Voice German 22.0 (CC0; three archives, 2.1 GB, community mirror at a
pinned revision — see `docs/research/model-artifacts.json`): 4,445 clips of
1,676 speakers with a self-reported age, accent or region. Speaker vectors from
the Qwen Base encoder; phonetic features = mean Whisper-small encoder states.
Five-fold cross-validation over speakers, 64 principal components.

| Question | Speaker vector | Whisper layer 6 |
|---|---:|---:|
| Age in years, correlation / mean error (baseline 12.1 y; 1,157 speakers) | 0.53 / 10.2 y | 0.65 / 9.1 y |
| Men 60+ vs ≤ 35 (77 vs 635) | 0.88 | 0.95 |
| Men in their forties vs twenties (159 vs 312) | 0.76 | 0.82 |
| Women 60+ vs ≤ 35 (**18** vs 125) | 0.71 | 0.75 |
| Austrian vs German accent (150 vs 1,080 speakers) | **0.63** | **0.91** |
| Swiss vs German accent (85 vs 1,080) | **0.58** | **0.89** |

- **Accent is not a property of the speaker vector** (near chance) but of the
  pronunciation (0.9). A saved voice — a vector — cannot carry a dialect; a
  design brief that names one has nowhere to put it either (L-2026-11-34).
- **Age is in both**, more in the pronunciation. Decades are separable on
  average, not per speaker (error ≈ 10 years).
- **The session-24 "old age" score does not measure real age:** its logit has
  correlation −0.01 with the age of real speakers (mean P ≈ 0.05 in every
  decade, including 75), and its direction is orthogonal to the real
  old-minus-young direction (cosine 0.06 men, 0.09 women). VoiceDesign's
  "about eighty" is a *performed* old voice. It agreed with the owner on
  twelve synthetic takes (L-2026-11-37) and failed on Emma (L-2026-11-39).
- **A regressor trained on the real speakers agrees with the owner's
  age-dial verdicts without having seen them** (`RealAge`, predicted years of
  the rendered takes):

  | Take (two per voice) | Emma | Jakob | old man | Markus | Heard |
  |---|---:|---:|---:|---:|---|
  | unchanged | 28.1 | 36.6 | 39.0 | 38.3 | |
  | "very old" direction only | 22.8 | 35.4 | 38.8 | 37.3 | Jakob same ✓, Markus older ✗ |
  | VoiceDesign-label vector move (0.9) | 26.6 | 43.2 | 41.5 | 47.7 | men older ✓✓✓, **Emma not older ✓** |
  | the same + direction | 21.1 | 53.0 | 54.0 | 56.1 | men clearly older ✓✓✓; Emma chosen as older ✗ |

  Seven of nine comparisons agree; both misses involve the weakest part of the
  regressor (women: 18 older speakers) or a margin of one year.
- **Dosed move in years** (vector moved along the real old-minus-young
  direction of its gender until the regressor predicts a target age; Hybrid,
  4 voices × 2 texts, seed 2411):

  | Target | predicted years, vector / phonetic (median) | per voice (Emma / Jakob / Markus / old man) | encoder identity | F0 spread |
  |---|---:|---|---:|---:|
  | unchanged | 32.5 / 37.7 | 27 / 32 / 37 / 39 | 0.67 | 53 Hz |
  | 25 | 29.1 / 32.4 | 21 / 31 / 27 / 35 | 0.62 | 51 |
  | 45 | 37.9 / 38.4 | 37 / 38 / 38 / 37 | 0.66 | 62 |
  | 65 | 41.8 / 45.7 | 38 / 48 / 42 / 39 | 0.62 | 46 |
  | 80 | 50.7 / 51.6 | 46 / 56 / 55 / 49 | 0.53 | 36 |
  | 80 + "very old" direction | 44.3 / 49.8 | 44 / 49 / 46 / 39 | 0.31 | 20 |

  The rendered age rises monotonically with the target in all four voices and
  in two independent feature sets, but compressed (about 40 % of the requested
  shift) — the same compression as in L-2026-11-37, so a closed loop is still
  needed for an exact target. Identity and liveliness (F0 spread) fall less
  than with the VoiceDesign-label move (identity 0.41 there). The direction on
  top adds no years but the performed-old markers (the label score rises from
  0.02 to 0.35, F0 spread 20 Hz): two different things are called "old".
- **Caveats:** self-reported labels; lay recordings (age may correlate with
  equipment); the regressor is applied to clean synthetic speech, where only
  differences between takes of one experiment mean something.
- **Evidence:** `real_speaker_probe.py` (`vectors`, `decode`, `render --parts age`,
  `evaluate`), run `x24-real-speakers-20261124` (`decode.json`, `summary.json`,
  `real-age.pt`).
- **Status:** measured on ROCm · the agreement with nine owner verdicts is out-of-sample for the regressor · age steps not listened (`s24c-real-age-steps`) · experimental.

- **Listened 2026-11-24 (evening):** one step older is heard (3 of 4), 65 against 80 is not orderable by ear; the owner's
  free age guesses match the regressor in three cases. See L-2026-11-43.

## L-2026-11-42 · Dialect: in-context clones carry a reference's accent by the meter, vector clones do not; steering from real clips shows nothing

- **Clones from accented real speakers** (Hybrid; a new standard-German
  sentence; 25 reference speakers, 2 texts): accent meter = logistic regression
  on Whisper layer-6 features, Austrian or Swiss against German-labelled
  speakers.

  | Reference class | meter on in-context clone | meter on vector-only clone | WER |
  |---|---:|---:|---:|
  | Austrian (2 speakers) | P(AT) 0.98 | 0.67 | 0.03 / 0.0 |
  | Viennese (2) | P(AT) 0.91 | 0.07 | 0.0 |
  | Swiss (2) | P(CH) 0.99 | 0.31 | 0.0 |
  | German control (2) | P(AT) 0.01, P(CH) 0.10 | 0.02, 0.45 | 0.0 |

  Encoder identity to the reference: 0.82 in context, 0.76 vector only. The
  text is still read correctly, so what transfers is pronunciation colour, not
  dialect words. **Bias to keep in mind:** the Austrian and Swiss references
  were picked as the clearest by this same meter, and an in-context clone also
  copies the room and microphone of its reference, which the meter may have
  learned. The numbers say "worth listening to", not "works"
  (`s24c-accent-clones`).
- **Accent steering:** class-mean activation differences Austrian − German and
  Swiss − German from 296 teacher-forced real clips (mean NLL 1.60), layers 12
  and 20, 0.3 and 0.6 whisper units, three saved voices: the meter does not
  move toward the target (Austrian: 0.31–0.57 against 0.67 unsteered; Swiss:
  0.05–0.29 against 0.26); WER stays 0, level shifts by ±7 dB. No effect at this
  data size — consistent with laughter (L-2026-11-35): a mean difference of
  heterogeneous clips is not a steering direction.
- **A less biased hint:** Bavarian-labelled speakers counted as *German* when
  the meter was trained. Their in-context clones still score Austrian-like
  (Upper Bavarian 0.98, two "Bayrisch" speakers 0.46 and 0.45) while their
  vector-only clones do not (0.53, 0.01, 0.11) — the direction one would expect
  from the dialect continuum, on references the meter had learned as negatives.
- **Labels:** the keyword rule first filed "Niedersächsisch" under Saxon
  (fixed); true Saxon (2 speakers), Bavarian (8) and one speaker who describes
  himself as "erkältet, nasal" were rendered in a second pass. The corpus
  splits used contain no larger dialect groups than Austrian (147 speakers) and
  Swiss (84).
- **Evidence:** `real_speaker_probe.py` (`acts`, `render --parts clone steer`,
  `evaluate`), run `x24-real-speakers-20261124`.
- **Status:** measured on ROCm (meter in-sample for the references) · not listened · experimental.

- **Listened 2026-11-24 (evening):** by ear the gap between in-context and vector clones is small (2 : 1 with 5 ties);
  the meter's gap is partly room and microphone. See L-2026-11-43.

## L-2026-11-43 · Third listening round: crying holds on new texts but a foreign-gender prefix flips the voice; age steps beyond one notch and clone-type accent differences are at the limit of this listener

Owner verdicts of 2026-11-24 (evening) on `s24c-crying-robust` (complete),
`s24c-real-age-steps` (complete) and `s24c-accent-clones` (complete);
`s24c-classifier-finds` was not answered. The owner states that age, dialect
and speaker identity are now at the edge of what he can judge ("only a
tendency", verdict on the age experiment: "inconclusive … a very hard task for
me, I certainly answered imprecisely"). Read every count below as a tendency of
one listener, not as a measurement.

- **Crying (H42b) — holds.** Sob prefix + sad direction on three new texts and
  two seeds: 4 of 4 comparisons against the direction alone on a matter-of-fact
  sentence, and 8 of 8 ratings with expressiveness and naturalness ≥ 4 (seven
  of them 5/5). Owner: "sounds very convincing so far, definitely build on it".
  This is the clearest result of the round; it needs no hedging.
- **…but the prefix can replace the speaker.** Both rated takes of the female
  voice: identity 1, "is male now". The speaker-vector gender axis says the
  same without being asked: −1.39 and −1.58 on these two takes, +0.13 on the
  first-round take the owner had accepted (identity 4); five of the six female
  takes of the robustness run are below zero. The axis is therefore used as the
  automated check for this failure from here on (three agreeing cases — a
  check, not a proof). Male voices: identity 4 / 4 / 4 / 4, the old man twice
  "cannot judge". The prefix came from a male take.
- **Age steps (H45) — one notch is heard, a gradation is not.**

  | Comparison (one take each) | Heard | Regressor, vector / phonetic |
  |---|---|---|
  | unchanged → target 65 | older in 3 of 4 (not the female voice) | vector 2 of 4 agree, phonetic 4 of 4 |
  | target 65 → target 80 | **0 of 4** chose 80 (three chose 65, one "hardly any difference") | both say 80 is older in 4 of 4 (+5 to +12 years) |
  | target 80 → the same + "very old" direction | 3 of 4 the direction, one cannot judge | the *performed-old* score rises (0.02 → 0.43–0.50 in three voices) |
  | unchanged → target 25 | one clearly younger ("16 to 20"), one same | vector −11 / −10 years |

  The owner's free age guesses match the vector regressor where he gave them:
  target-80 take of the female voice "45–50" (regressor 49), of Jakob "55+"
  (54), the female reference "about 30" (24). So the regressor is not
  contradicted — but ten estimated years between two takes are below what this
  listener can order, and what he hears as "credibly old" is the performed
  style of the direction (slow, low, narrow pitch range), not the real-speaker
  direction. One of eight target-80 takes was defective (garbled first three
  seconds; WER 0.25 flags it), one more had an artefact that WER does not see.
  **Consequence:** further age refinement cannot be validated by this listener;
  the closed-loop dose (H44) is parked. Usable today: "older" (vector move,
  identity 4, naturalness 4–5) and "very old" (move + direction).
- **Accent clones (H47) — accents are carried; the advantage of the in-context
  clone is only clear where the accent is strong.** Thirteen in-context clones
  of real speakers: "do you hear this accent" ≥ 4 in 11, identity 5 in 13,
  naturalness 5 in 12. The scale is not specific, though: the standard-German
  control also got 4, and the owner notes that several references barely have
  an accent. Nine comparisons in-context vs vector-only: in-context 2, same 5,
  vector 1, cannot judge 1. The two wins are the two strongest accents
  (Austrian: vector "accent less clear, but present"; Swiss: vector "hardly any
  accent"); the vector clones are described as cleaner recordings. The meter of
  L-2026-11-42 had shown a large gap (0.98 vs 0.67, 0.99 vs 0.31): by ear the
  gap is much smaller, which fits the caveat that the meter also hears the
  room and microphone an in-context clone copies. "A vector cannot carry an
  accent" was too strong — it carries less of a strong accent.
- **Accent steering:** one of two heard as more Austrian (with the pitch nearly
  doubled, i.e. another voice), one "same". No evidence of a usable effect.
- **Evidence:** Lab store feedback (`listening_digest --only s24c`), runs
  `x24-laughter-20261124` (`cry2-*`), `x24-real-speakers-20261124`.
- **Status:** crying: subjectively qualified on 4 voices, 4 texts, 3 seeds · age and accent: tendencies at the listener's limit, explicitly inconclusive beyond the first step · experimental.

## L-2026-11-44 · The speaker sits in residual codebooks 2–7: replaying only the first two keeps an event and the row's own voice; events can be placed inside a sentence

- **Question:** the sob prefix (cut from a male take) turned the female voice
  male (L-2026-11-43). A frame has 16 codebooks; the Talker samples codebook 0
  and the CodePredictor adds 15 residual codebooks from the Talker state, which
  knows the row's speaker. Which codebooks carry *who*, which carry *what*?
- **Method:** `research_lab.Control(prefix_books=k)` replays only the first `k`
  codebooks of a prefix (forced inside the CodePredictor, since later
  codebooks are sampled given earlier ones) and lets the model sample the rest
  for the row's own speaker vector. Default 16 is the unchanged exact replay.
- **Ladder on ten real clips** (re-voiced as two saved voices; Hybrid, seed 2411):

  | Replayed codebooks | identity to the saved voice (Emma / Jakob) | identity to the source speaker | WER vs transcript |
  |---|---:|---:|---:|
  | 1 | 0.65 / 0.56 | −0.06 / −0.01 | 0.36 / 0.52 |
  | 2 | 0.48 / 0.33 | 0.13 / 0.16 | 0.37 / 0.26 |
  | 4 | 0.17 / 0.02 | 0.67 / 0.71 | 0.32 / 0.15 |
  | 8 | −0.06 / −0.07 | 0.89 | 0.18 / 0.11 |
  | 16 (decode of the clip) | — | 0.95 | 0.15 |

  With one codebook the output is the saved voice (its own unreferenced takes
  score 0.69 / 0.53) and nothing of the source speaker; all ten are female for
  Emma although eight sources are male. Identity switches between two and four
  codebooks. Whole utterances lose intelligibility when re-voiced (WER +0.1 to
  +0.4 over the 0.15 of these lay recordings): this is **not** a usable voice
  converter for speech. The accent meter stays high on re-voiced Austrian and
  Swiss clips (0.69–0.99 at one or two codebooks; German control 0.02–0.04)
  although the speaker is replaced — the first hint that the meter does not
  only hear the speaker, with the room and microphone still a possible carrier.
- **Events (the use it is good for).** Sob prefix + sad direction, 3 texts ×
  2 seeds per voice; giggle prefix on the female voice, 2 texts × 2 seeds:

  | Replayed | female voice: female by the axis | identity (encoder) | event at the start (onset rule) | WER (median; maximum) |
  |---|---:|---:|---:|---:|
  | sob, 16 | **0 / 6** (−0.5, −1.0) | 0.34–0.47 | 6 / 6 | 0; 0 |
  | sob, 4 | 6 / 6 (+0.8, +0.15) | 0.58–0.72 | 6 / 6 | 0; 0 |
  | **sob, 2** | **6 / 6** (+0.9, +1.2) | **0.69–0.77** | **6 / 6** | 0; 0.07 |
  | sob, 1 | 6 / 6 | 0.71–0.79 | **0 / 6** | 0; 0.08 |
  | giggle, 16 | 3 / 4 | 0.47–0.64 | 4 / 4 | 0.04–0.18; 0.35 |
  | **giggle, 2** | 4 / 4 | 0.71–0.80 | 4 / 4 | 0–0.07; 0.08 |
  | giggle, 1 | 4 / 4 | 0.64–0.77 | 0 / 4 | 0; 0 |

  Codebook 0 alone loses the event; two codebooks keep it and keep the voice
  (identity as in the voice's ordinary takes). On the three male voices two
  codebooks reproduce the onset in 18 of 18 takes and lower the pitch jump
  (Jakob 157 / 122 Hz against 182 / 227 Hz at full replay). Whether the
  two-codebook takes are still *crying* is a listening question
  (`s24d-events-and-accent`); the onset rule only says an event is there.
- **Events inside a sentence (H50):** the first frames of a take are replayed
  exactly, the event follows at the quietest frame near a comma or sentence
  break (per-frame `prefix_books`: 16 for the replayed frames, 16 for an
  own-voice laugh, 2 for the sob), the rest is generated freely. 16 takes
  (4 voices × laugh/sob × 2 seeds): the text is completed in 14 (WER 0–0.05);
  the two failures are the laugh on Jakob, placed mid-clause, where two words
  were lost or repeated. The laugh score of the classifier in the insertion
  window is above the same window of the take without insertion in 8 of 8
  (0.016–0.34 against 0.002–0.006), above the neutral maximum in 5 of 8.
  Encoder identity equals the plain take. Sobs cannot be scored (L-2026-11-40).
- **"My voice with that accent" (H48):** (a) saved voice + in-context reference
  of an accented speaker gives the *reference's* voice (identity to the saved
  voice ≈ 0, to the source 0.66–0.80): the reference overrides the vector.
  (b) With the reference re-voiced first (two codebooks), the saved voice
  stays (0.60 / 0.38 against 0.69 / 0.62 unreferenced). Replication with six
  accented and six standard references, 3 texts × 2 seeds (36 takes per group
  and voice): meter median 0.70 / 0.77 with accented references, 0.47 / 0.32
  with standard ones (AUC 0.70 / 0.68) — but 0.71 / 0.48 with **no reference at
  all**. A group difference of this size next to that baseline is not
  evidence of an accent. Inconclusive; four takes are in the listening
  experiment with "same" as an expected answer.
- **Evidence:** `research_lab.py` (`Control.prefix_books`), `transfer_probe.py`
  (`convert`, `events`, `insert`, `accent`, `accent2`, `evaluate`), run
  `x24-transfer-20261124` (`summary.json`).
- **Status:** measured on ROCm (identity, gender axis, onset rule, WER, classifier) · not listened · experimental.

## L-2026-11-45 · Delivery by example in the row's own voice: a re-voiced whispering reference makes saved voices whisper (7/8) where the instruction does not (0/16)

- **Probe** (Hybrid, four saved voices, two new sentences, seed 2411;
  criterion: voicing ratio < 0.3, which agreed 16/16 with the owner's ears in
  L-2026-11-33). Donors: two whispering takes of *other* voices from the
  session-23 pairs.

  | Row | voiceless takes | identity to the saved voice (median) |
  |---|---:|---:|
  | whisper instruction only | 0 / 16 | 0.29 |
  | saved voice + donor's whispering take as in-context reference | 15 / 16 | 0.10 — the donor speaks (the female voice scores −1.4 on the gender axis) |
  | saved voice + the same take **re-voiced as the saved voice** (two codebooks), no instruction | 8 / 16 | 0.33 |
  | … where the re-voiced reference itself stayed voiceless (one donor, 4 voices) | **7 / 8** | female voice: 0.65, gender +0.85 |
  | … where the re-voiced reference became voiced (the other donor) | 1 / 8 | |
  | re-voiced reference + whisper instruction | 7 / 16 (7 / 8 and 0 / 8) | 0.25 |

- **Reading:** the reference decides the delivery, the instruction adds
  nothing here; re-voicing with two codebooks removes the donor's voice from
  the reference while (for one donor of two) keeping the whisper. Whether a
  donor survives re-voicing is measurable on the re-voiced clip before it is
  used. This is a second carrier for whispering next to steering — and one that
  uses the in-context path the engine already has.
- **Limits:** two donors, two texts, one seed; whisper only; not listened.
  Breath noise is partly in the residual codebooks (one donor lost it).
- **Evidence:** `transfer_probe.py example`, run `x24-transfer-20261124`.
- **Status:** measured on ROCm with a listening-checked criterion · not listened · experimental.

## L-2026-11-46 · First integrated production ("Achtzehn Sekunden"): the controls compose in one piece; against stock Base the measured gap is in whispering, events and pace — not in shouting

- **Setup:** one 21-line German radio play rendered twice — Hybrid with the
  session 23/24 controls, and unmodified Base 1.7B through the official
  `generate_voice_clone` API (full in-context mode, same reference clips, text
  cues only). 236 candidates per version (the same number per line), one
  automatic selection rule for both, identical montage. Production sheet with
  script, methods, effort and limits: `docs/research/showcase-achtzehn-sekunden.md`.
  **Nothing was listened to**; every number is an automated measure on the
  candidate pool (n = 4–32 per cell, one seed, one script).
- **Whispering** (voiced share < 0.3 and text complete), a designed voice /
  the real-speaker clone, 8 candidates per method over two lines each:

  | Method | designed voice | clone |
  |---|---:|---:|
  | re-voiced whispering reference in context (B1) | 7 / 8 | 8 / 8 |
  | original reference + re-voiced whispering reference stacked, + instruction | 8 / 8 | 5 / 8 (7 voiceless, 2 with word errors) |
  | steering, layer 20 | 8 / 8, but 10–12 dB quieter and slower (7.8 characters/s) | 8 / 8 |
  | instruction only | 2 / 8 | 1 / 8 |
  | stock Base in context | 0 / 32 | 0 / 32 |

  Eleven of fourteen whispering donors stay voiceless after two-codebook
  re-voicing, for both targets. This replicates L-2026-11-45 on two new
  voices, four new texts and a real-speaker clone.
- **Events:** a forced prefix is audible as an onset in 45 of 48 takes (three
  voices, four lines), with the text complete in 43; stock shows an
  onset pattern in 2 of 48 takes of the same lines (written "Hahaha"). The
  laughter classifier gives 0.47 / 0.18 for our two breathy laughs in the cut
  and 0.02 / 0.006 for the stock takes. The clone's own laugh was found in
  the first 16 takes with the laughing direction (3 onset events). The sob at
  full replay replaces the clone (identity −0.10, gender axis −2.0), at two
  codebooks it does not (0.62–0.75) — L-2026-11-44 on a fifth voice.
- **A stacked reference** (original reference followed by an expressive take
  of the same voice) is a third way to direct an in-context clone: shouting
  candidates F0 231 Hz / identity 0.69, between the in-context clone with the
  instruction (198 Hz / 0.74) and the vector with the instruction
  (243 Hz / 0.52). n = 4 each; unheard.
- **Shouting is not a measured differentiator.** Base raises its voice from
  "?!" with this reference: median F0 236 Hz over 12 candidates, 249 Hz in the
  chosen take against 246 Hz in ours (neutral ≈ 150 Hz).
- **The stock clone is less stable than its best take suggests:** encoder
  identity of the clone over the four composed and solemn lines — Hybrid in context 0.80
  (n = 16), Hybrid vector 0.72 (n = 16), Base in context 0.50 (n = 32); under
  exclamations 4 of 12 Base candidates fall below 0.1, and with a written
  "Hahaha!" the median is 0.21. The selection hides this (chosen stock takes:
  0.70–0.91), at the price of needing the candidates.
- **Pace:** the in-context clone inherits the reference's pace (19–26
  characters/s for this fast interview clip). A direction slowed the Hybrid's
  in-context take on one line (11 against 19 characters/s); a slow, solemn
  line needed the vector path (9 against 20).
- **A strong role direction can replace a designed voice:** "kind old
  grandfather" on the vector row gave identity −0.02 … 0.23 (4 takes), a plain
  "warm and kind" 0.41 … 0.51. Check identity when a direction names a persona.
- **Method:** selecting "the least voiced take" or "the highest pitch" picks
  degraded takes when no candidate has the property; the rule needs a
  fallback to the take that is most the speaker, and an identity floor.
- **Evidence:** `showcase_northstar.py`, run `ns25-showcase-20261124`
  (`records.json`, `selection.json`, `comparison.json`, `assets.json`), seed 2511.
- **Status:** implemented · technically tested · measured on ROCm (automated, candidate pool) · not listened · experimental.

## L-2026-11-47 · The showcase heard: where the controls hold, what the selection rule missed, and acting by demonstration keeps the words on the model's own takes

Owner verdicts of 2026-11-24 (night) on `ns25-showcase-lines` (16 trials, complete; verdict "promising") and two
spoken notes on the retake material. One listener, one take per cell.

- **Heard, clear:** all nine line comparisons went to our version. Whispering by a re-voiced reference stacked
  behind the original reference: identity 5, expressiveness 5, naturalness 5 on the real-speaker clone, and "clearly
  better" than steering. The clone's own laugh as a prefix: 5 / 5 / 4, "super". Jule's whisper "very good". The
  stacked shouting reference was preferred to the vector take (identity 4, expressiveness 5, naturalness 4) —
  "louder, rather pleading, not really screaming".
- **Heard, defects:**
  1. The chosen crying take (in-context clone + two-codebook sob) was "technically broken, not sobbing, an
     artefact" (naturalness 1). Frame analysis: 4.8 s of low-level noise between the forced sob and the sentence.
     The round-1 rule had *rewarded* it — "slower is closer to crying" preferred the 10.3 s take. A forced event
     needs the check "speech starts within 0.9 s after the prefix"; 16 of 96 prefix takes fail it.
  2. The alternative with the two-codebook sob on the vector row: "not a great sob; we had clearly more convincing
     crying" — the open question of `s24d` is answered for this voice: two codebooks keep the speaker and weaken
     the crying. The heard recipe stays full replay + sad direction.
  3. "The first words after the laugh are not him, then clearly him": the encoder identity of the first two
     seconds after the prefix is 0.39 on that take against 0.71 over six seconds — a measure that reproduces the
     remark and is now the laugh criterion.
  4. The stock take with a written "Hahaha!" was "terrible and broken"; the stock version now speaks that line
     without it (L-2026-11-46: identity median 0.21 with the written laugh).
  5. A two-codebook re-voicing of a heard scream (as a reference clip): "much more expressive, the scream itself
     is very convincing, but unstable and with artefacts from the second sentence on" — matching its 23 % word
     errors.
- **Acting by demonstration on the model's own takes (M1, clean case):** another voice performs the *line itself*
  with the heard recipe (Markus screams it, Jakob cries it with the full sob prefix); the performance is replayed
  on the clone's row with two or three codebooks.

  | | text complete (WER 0) | identity to the clone, median (encoder) |
  |---|---:|---:|
  | scream, 2 codebooks | 9 / 12 | 0.38 |
  | scream, 3 codebooks | 10 / 12 | 0.21 |
  | crying, 2 codebooks | 11 / 12 | 0.45 (after the sob: 0.48; best take 0.64) |
  | crying, 3 codebooks | 12 / 12 | 0.11 |

  42 of 48 performances keep every word — against WER +0.1 … +0.4 for re-voiced real recordings (L-2026-11-44).
  The speaker switches between two and three codebooks, earlier than the "between two and four" of the real-clip
  ladder. For crying, this is the only method that gives the clone a non-trivial identity (0.48 against −0.1 … 0.2
  for every full-replay sob). **Unheard:** whether the performance survives as crying and screaming is in
  `ns25b-showcase-retakes`.
- **Selection rules that did harm:** rewarding slowness (defect 1); a speech-delay gate on lines that open with
  "Moment." or "Äh." (they start late by design — the gate is for forced events only); a pause penalty (the laugh
  heard as "super" pauses 1.5 s, a solemn line wants one). A rule derived from one defect must be checked against
  the takes that were heard as good before it is applied to everything.
- **Evidence:** Lab feedback (`listening_digest --only ns25`), `showcase_northstar.py` (`_defects`, `_revoice`,
  `_score`), run `ns25-showcase-20261124` (`records.json`, `selection-v1.json`, `selection.json`).
- **Listened 2026-11-24/25** (`ns25b-showcase-retakes`, 13 trials complete, verdict "promising"; ratings are
  expressiveness / naturalness / identity against the reference clip):

  | Take | Rating | Encoder identity | Note |
  |---|---|---:|---|
  | crying, acting by demonstration (2 codebooks), take 5 | **4 / 5 / 5** | 0.64 after the sob | chosen for the piece |
  | crying, acting by demonstration, take 2 | 4 / 2 / 4 | 0.56 | one of two takes is not clean: the method needs candidates |
  | crying, heard example in context + full sob prefix | 5 / 5 / 4 | 0.20 | |
  | crying, heard recipe (vector + full sob prefix) | 5 / 5 / 3 | 0.02 | the strongest crying, the least the speaker |
  | crying, heard example in context, no prefix | 3 / 3 / 4 | 0.33 (whole take) | an example alone does not make him cry |
  | scream, acting by demonstration, two takes | 4 / 4 / 4 twice | 0.57, 0.47 | "could be stronger than the current take" |
  | scream, head of a heard scream as example | **5 / 4 / 4** | 0.67 | "actually the best" — but "he screams at once" |
  | scream, own take as example, sharper direction | 3 / 4 / 5 | 0.78 | "a laugh in the middle, weak towards the end" |
  | scream, first cut | 3 / 4 / 5 | 0.64 | "no screaming" |

  Acting by demonstration is therefore **heard to work**: clean, natural crying that is clearly the cloned
  speaker, which no other method reached (the alternatives trade identity for expression). On the three crying
  takes with a sob the encoder identity orders them as the ear does (0.02 → 3, 0.20 → 4, 0.64 → 5) — three takes,
  a hint. The new laugh was preferred ("clearly better"; the old one "has artefacts"). The underscore was
  preferred with the note "must be further in the background" (now −44 dB instead of −37 dB). Pieces: ours
  "strong", stock "rather lame, monotonous by comparison"; first-cut pieces: full and short to ours.
- **A dramaturgical finding, not a technical one:** the best scream was "too abrupt" in the piece. The owner's
  remedy — the stunned opening as a take of its own, then the scream — is a montage of two takes of one line
  (one cut at a −53 dB pause). Strong deliveries need a ramp; a line is not the smallest unit of direction.
- **Status:** heard items subjectively qualified (n = 1, one or two takes per cell) · experimental.

## L-2026-11-48 · Harvest of the showcase production: selection beats conditioning for a re-voiced performance; what the pool says about yield, level and stock stability

Facts found while harvesting the production (reflection, product ideas and priorities:
`docs/harvest/2026-11-25-north-star-production.md`). Candidate pool of run `ns25-showcase-20261124`: 400 takes
with our methods, 376 with stock Base, 69 minutes of audio, seed 2511.

- **Probe (H69, refuted at two codebooks):** the twelve crying performances of L-2026-11-47 replayed again,
  this time on a row that also has the clone's own reference in context (paired, same donor takes).

  | Replay | vector row | + own reference in context |
  |---|---:|---:|
  | 2 codebooks: identity after the sob (median) / text complete | 0.476 / 11 of 12 | 0.473 / 8 of 12 |
  | 3 codebooks | 0.135 / 12 of 12 | 0.240 (higher in 11 of 12) / 10 of 12 |

  No identity gain at two codebooks and more word errors; a small gain at three that stays far below two. The
  identity of one method ranges from 0.17 to 0.73 over the twelve takes: **the spread between samples is larger
  than the effect of the context.** The lever for a re-voiced performance is selection among several
  re-voicings, not more conditioning. Not listened.
- **Yield (share of candidates passing the automatic gate), ours / stock:** calm lines 83 % / 77 %, whisper
  97 % / 97 % (stock: by the fallback "most the speaker", none of its 64 takes whispers), laugh 68 % / 64 %,
  shout **63 % / 24 %** — the stock clone loses the speaker under exclamation marks in three of four
  candidates. By rendering path (ours): stacked reference 88 %, vector 81 %, in-context 73 %, re-voiced
  performance 56 % (identity floor on shouts).
- **Level is not controlled by any method:** the takes picked for the final cut have raw levels from −44 dB
  (whisper) to −16 dB; the montage applies −6 … +13 dB. A production cannot be assembled without per-take
  levelling by active speech and a target per register.
- **Short lines:** 4 of 44 takes of lines under 20 characters had word errors (stock 1 of 20); the frame cap
  leaves ten seconds for a three-word line.
- **Reproducibility defect, fixed:** take seeds were derived from a line's *position* in the script; inserting
  a line (the split scream line) would have changed every later line on a re-run. Seeds now follow the line's
  number (`_seed_index`); all stored takes were rendered with those values. Stock lines that were re-rendered
  with a growing candidate count are different takes each time — the stored take is the truth, not the seed.
- **Human time:** the whole production needed about 25 minutes of listening in two answered rounds (16 + 13
  trials). Nine identical A/B choices against stock carried no information for the methods; five defects were
  found in free-text notes; rating ten candidates settled both hard lines.
- **Reusable from the production:** `backend/benchmarks/take_screen.py` (speech delay after a forced event,
  longest hole, a word-error rate that ignores numerals and transcribed or spelled laughs; 9 tests; reproduces
  the stored values of all 776 takes) and `tools/studio/audiogram.py` (now with a `.srt` sidecar).
- **Evidence:** `showcase_northstar.py` (`probe` variants `revoice_jakob_b{2,3}_icl`), `records.json`,
  `comparison.json` of the run.
- **Status:** measured on ROCm (automated, candidate pool) · probe not listened · experimental.

## L-2026-11-49 · Creator production: the speaker measure is blind below about 2.5 s, and the faithful and directed paths hold a designed voice equally

**Finding.** The centred speaker similarity (`POST /voices/similarity`, take against its saved voice) depends on the
length of the take far more than on the rendering path. For four designed voices of one production, three lines
each (1.0 s, 1.5 s, 4 s), the 1–2 s takes read 0.30–0.48 where the 4 s take of the same voice reads 0.61–0.71
(Alice: 0.71–0.79 against 0.88). Base in-context (`qwen`) and the directed vector path (`qwen_custom_voice`, neutral
direction) differ by at most 0.07 per cell, in both directions.

**Evidence.** `probe_paths` in session 26 (12 lines × 2 paths, one seed, same batch composition per path); the
chapter VII production (55 passages): every "may not sound like the cast voice" warning sat on a take under 2 s,
and seven identity retakes changed nothing.

**Scope.** Designed voices (VoiceDesign → `profiles/from-generation`), English, one seed per cell, not listened.
The North-Star pool numbers (in-context 0.80–0.86 against vector 0.72) were for a real-speaker clone on the Hybrid
and are not contradicted.

**Implication.** A speaker check needs a minimum of speech (the Creator uses 2.5 s); short dialogue lines cannot
be screened for identity by this encoder at all. Choosing the rendering path per line to protect identity is not
supported for designed voices; consistency of path per voice is the better rule.

**Status.** measured · not listened.

## L-2026-11-50 · Creator production: tensor batches of short lines carry a fixed cost of about 8–20 s; dialogue renders at about 3× its length

**Finding.** On the served batch path (`/generate/qwen-batch`, B4, `upstream`, rows of several voices, scheduled by
length) the inference time of a batch does not follow its generated frames when the rows are short: batches whose
longest row is 0.7–2.6 s took 10.9–25.1 s (aggregate 310–725 ms per generated frame); batches with 10–12 s rows
took 67–73 s (184–218 ms/frame, near the known 156–166 ms baseline). A 47-passage audio play (2:23 of audio, 61
takes incl. candidates and retakes) took 8:13; a 55-passage chapter (2:51, 75 takes) about 8 min of rendering.

**Evidence.** `performance.batch_inference_seconds` / `batch_acoustic_frames` of the history rows of the two
Creator productions (17 batch groups listed in the session; server-measured, served process, one run each).
Screening is not the cost: transcription 0.3–0.6 s and similarity 0.05–0.3 s per take on the idle server.

**Scope.** Served process (ROCm 7.14 Python backend started by Studio), mixed engines in one job, model loads
included in the first batch of each engine, other Studio activity not excluded. One run; unattributed until
reproduced in the HTTP harness under the measurement rules of `AGENTS.md`.

**Implication.** Hypothesis to test first: a batch runs toward its text-length frame cap (10 s of slack) when one
row does not stop. Candidates: a slack proportional to the text for short rows, B8 for rows under 2 s, a per-row
stop. Until then dialogue-heavy productions cost about 3× their audio length in wall time.

**Status.** measured on the served path, one run · cause not established.

## L-2026-11-51 · Creator: annotating numbered atoms keeps a text verbatim; output length, not the model, sets the assistant's latency

**Finding.** Cutting a text deterministically into numbered atoms (quotes, narration, script lines, headings, stage
directions) and letting the assistant annotate atoms by number gave complete coverage with no word changed on
every run (Alice chapter VII opening: 55–71 atoms; a 51-line script), including straight single quotes with
apostrophes inside. A wrong cut is repaired because neighbouring atoms of one speaker are joined again. Evidence
quotes for new character facts are checked against the source, and facts without a real quote are dropped.

Latency through ChatGPT sign-in (Responses API, no output cap): one call that understands *and* directs 71 atoms
took 60–104 s across four models (10–13 k characters out); understanding alone 18–34 s (2–6 k out); a direction
window of 24 atoms 18–23 s (2.5 k out); a revision plan about 8 s; a 436-word script about 22 s. Splitting into
one understanding call plus parallel direction windows brought a chapter opening to 45–60 s.

**Evidence.** `creator/llm.py` call log in session 26; `probe_interpret` runs with `gpt-6.2-sol`, `gpt-6-luna`,
`gpt-6.2-astra`, `gpt-6.1-terra`; `backend/tests/test_studio_creator.py` (coverage, evidence).

**Scope.** English prose and scripts; one account; one run per model.

**Implication.** Keep assistant outputs short and parallel; never ask one call for both a summary and per-line
work. Word-by-word acting notes are long and unusable by the speech model: directions are capped at about 18 words.

**Status.** implemented · technically tested · measured once.

## L-2026-11-52 · The per-batch "fixed cost" (L-2026-11-50): not polling, not screening; a model reload at every engine change is part of it

**Finding.** Follow-up to L-2026-11-50, on the served process, short and without the HTTP harness. (1) **Status
polling is not the cost**: the same four-row batch took 10.2 s with the Creator's polling and 10.4 s without.
(2) **Screening is not the cost on an idle server**, but transcription running *while* the next batch renders
slows that batch by about 20 %. (3) **A quiet B4 batch on the vector path costs about 0.42 s per generation
step**, which is about 165 ms per aggregate frame when the four rows are equally long — the known baseline. A
batch runs as many steps as its longest row needs, so a batch that mixes one long row with three short ones shows
a high aggregate ms/frame without anything being wrong. (4) **The server unloads and reloads a model at every
change between the faithful and the directed engine**: the backend log of the Creator productions shows
`Unloading resident TTS engine qwen before loading qwen_custom_voice`, followed by `Loading TTS model
qwen-tts-1.7B` at the next faithful group, once per alternation — and a production that renders engine by engine
*per retake round* alternates several times.

**Change.** `production.produce` now finishes one engine, retake rounds included, before the next (faithful →
directed → expressive), so a production changes the model at most twice.

**Evidence.** `probe_poll`, `probe_screen_load`, `probe_sim_load` runs in the session (served process, one run
each); backend log lines quoted above; 22 Creator tests (order of batches against fakes).

**Scope and limits.** One run per probe, on the served ROCm 7.14 process, not under the measurement rules of
`AGENTS.md`. Two probes were disturbed by a production the owner ran at the same time (walls of 137 s and 198 s)
and were discarded. **The reload was seen in the log, not timed** (the registry's own comment says about 30 s per
1.7B checkpoint on this GPU); the effect of the new order on a whole production was **not measured**. A remainder
of the 8–20 s on groups of very short rows is still unattributed.

**Why the server unloads (read in source, `backends/__init__.py::load_engine_model`).** Qwen engines may stay
resident together only while at least 6 GB of device memory are free
(`TTS_CORESIDENCY_MIN_FREE_BYTES`). A Creator production uses up to four 1.7B models (VoiceDesign for casting,
Base, CustomVoice, the Hybrid for events) plus the recogniser on a 16 GB card: the first two fit, the next request
finds less than 6 GB free and evicts one, and from then on every change of engine is a reload.

**Implication.** Next measurement, narrower than the handoff of session 26 asked for: time a production of about
40 short lines before and after the engine order. Then decide between (a) unloading VoiceDesign as soon as casting
is done (the Creator knows when), (b) evicting the least recently used model instead of the first one found, and
(c) one checkpoint for directed and expressive rows (the Hybrid serves both; whether it may replace CustomVoice
for directed lines is a listening question).

**Status.** partly attributed · one cause removed in the Creator · effect not measured.

## L-2026-11-53 · Expressive events through the served engine: donor-then-transfer works end to end; the donor is a draw and the screen can only judge whispers

**Finding.** Forced frames per batch row (ADR-0010) reproduce the research methods on the served engine, and the
Creator's donor-then-transfer method ran end to end on a real part (four lines: two whispers, a laugh, a crying
line; *Alice* voices designed by the Creator). Three runs, measured, **not listened**:

| Line | Run 1 (2 donors per line, longest asset) | Run 2 (4 whisper donors, 2 lean; compact asset; donor gate 0.3) | Run 3 (donor reuse) |
|---|---|---|---|
| Hatter, whisper, "Then we must be very, very quiet." | donor voiced 0.08 → takes 0.06 / 0.08; words right on the pick | none of four donors below 0.3 → directed fallback, voiced 0.54 | again none of four → earlier donor used: takes 0.11 / 0.16, words right, 25 s |
| Alice (child), whisper, "Don't turn around. Someone is listening at the door." | donor 0.39 → takes 0.58 / 0.67, flagged `not_whispered` | takes 0.22 / 0.25; "Don't" lost on both (WER 0.11 and 0.22; the pick passed) | — |
| Hatter, laugh, "Oh, that is the best thing I have heard all week!" | 2.7 s laugh asset → takes of 10.5 s; one take only laughter ("Ha ha ha…", failed), the pick lost "Oh," | 1.7 s asset → takes of 5.8 s, all words on the pick | — |
| Alice, crying, "I waited for you. …" | voiced 0.95, words right, speaker 0.79–0.82 | the same picture (voiced 0.95, speaker 0.84) | — |

Voiced share is the autocorrelation measure of `screen.voiced_ratio` (research whispers 0.06–0.07, speech
0.44–0.96). Time: about 3 min for the four lines in run 1 (Hybrid load included), 2:15 in run 2 (12 donors, 6
transfers, 1 fallback).

What follows from it:

1. **The transfer keeps what the donor has and nothing more.** A voiceless donor gives voiceless takes; a
   half-voiced donor gives ordinary speech in a foreign melody (0.39 → 0.58 / 0.67). The donor has to be gated,
   not the take.
2. **A designed whisper donor is a draw with a low and voice-dependent yield.** For the old man's description: a
   voiceless donor in run 1, none in eight further draws. A description that names only the event did not fix it.
3. **The event's length sets the take's length.** After a 2.7 s laugh the model kept laughing; after 1.7 s it
   spoke. Compact assets first.
4. **A whisper costs words.** The transferred whisper dropped "Don't" twice — a negation — and one take passed
   the word check, which forgives one word in nine.
5. **Nothing measures crying.** The "crying" takes are fully voiced, complete and close to the speaker; whether
   they cry is unknown. The same holds for whether a laugh is a good laugh.
6. **The speaker measure is meaningless on a whisper** (0.26–0.35 on takes that are the cast voice by
   construction of the method), as the showcase rule "never the speaker measure across registers" said.

**Evidence.** Part `p003` of the work *Alice's Adventures in Wonderland* in the Creator store (takes with
`method: performance`, donor, screen); server history rows with the runtime event "Expression (experimental): …";
`backend/tests/test_qwen_expression.py`, `backend/tests/test_studio_creator.py`.

**Scope.** One part, four lines, English, two designed voices, one machine, three runs. Donor voicing of run 2
and 3 is known only as "above or below the gate" (donor candidates are not stored in the part).

**Implication.** (a) Keep donors that worked: the Creator now reuses the donor of an earlier good take of the
same passage; the next step is a per-voice *range card* built once (harvest of this date). (b) A stricter word
check for negations and for expressive takes. (c) A crying measure is research (breath and voice breaks), not a
threshold to guess. (d) Whisper by a re-voiced *example* in the row's own voice (L-2026-11-45, 7/8) is the method
with the better measured yield and is not built into the served engine yet (stacked context).

**Status.** implemented · technically tested · measured on one part · not listened.

*Note 2026-11-25, later the same day:* the owner listened to the part and called it outstanding (one overall
statement, no verdict per take). The measures above stand; their reading as "not reliable" was too pessimistic
for what is heard — see L-2026-11-55.

## L-2026-11-54 · Creator: pasted book text is hard-wrapped and its quotation marks do not pair

**Finding.** The first text a user pasted on their own (a chapter opening copied from an e-book) had no blank
lines, lines broken mid-sentence at a fixed width, and quotations that open with a straight mark and close with a
curly one. The atomiser took every line for a paragraph and found no speech: 80 snippets, one voice. Both
assumptions — "a line break without a blank line separates paragraphs" and "quotation marks come in matching
pairs" — were true for the two test texts and false for the first real one.

**Change.** `text._paragraphs` unwraps a text without blank lines when a quarter or more of its lines do not end a
sentence; a paragraph ends where a line ends a sentence although the next line's first word would still have
fitted (the classic unwrap test), or before a heading. Quotation marks are scanned by family (double or single)
and what opens or closes is decided by position. The spoken form joins wrapped lines and drops stray marks. The
same text is now 27 passages in 7 paragraphs with 8 quotations.

**Evidence.** `backend/tests/test_studio_creator.py::test_hard_wrapped_text_with_untidy_quotes_is_read_as_paragraphs`
(a synthetic page, no book text in the repository); the owner's part re-atomised in the session.

**Scope.** English prose. Verse without punctuation and scripts are kept line by line (covered by the earlier
tests). Hyphenation at line ends ("some-\nthing") is not rejoined.

**Implication.** Test fixtures written by the developer inherit the developer's formatting. The next text classes
to try before a user does: PDF with hyphenation and page numbers, a web page with navigation debris, German
»quotes« and dialogue dashes.

**Status.** implemented · technically tested.

## L-2026-11-55 · First listening verdict and the first day's usage data: measures were a pessimistic proxy, flags are rare, the wait is the product's largest cost

**Finding.** (1) The owner listened to the expressive part (four lines, the picks of the third run) and called it
outstanding. The pick for one whisper was a take measured as "half-voiced" (voiced share 0.22) that had lost a
word. Signal measures therefore under-predicted what a listener hears, and a lost negation was not reported by the
listener either. (2) The Creator store after one day (27 jobs, 180 passages, 267 takes, the owner's own
productions included): time to first sound in a new work 5.5 min (203 s interpretation and voice design, 129 s
rendering, for 46 s of audio); chapters and episodes at 4.0–5.8× their audio length; the owner's first pasted
text took 15 min and was wrong; 7 % of takes were automatic retakes; **6 % of picks in ordinary parts carry a
warning or an ear mark** (8 of 140) — not "a third", as the harvest of the same day claimed without counting;
cuts take 197 MB against 72 MB of take audio for about ten minutes of final audio; the owner iterated by editing
and producing again (four runs, twenty re-rendered passages) far more than by notes (one).

**Evidence.** The owner's statement in the session; `data/studio-creator` (part files, jobs) read with a one-off
report script; nothing of it is in git.

**Scope.** One listener, one overall statement on four lines; no verdict per take; **no listening statement on the
ordinary productions**. Usage data of one day, development changes mixed in (44 % of takes are re-renders after a
change, not separable from fixes).

**Implication.** Thresholds and rankings set from measures need calibration against stored listening verdicts
(the listening queue stores them from now on). The absence of a flag says nothing about quality: 94 % of picks
are unflagged and unheard. Time to first sound and robustness of the basics outrank new abilities. Details and
the decisions I would change: `docs/harvest/2026-11-25-creator-retrospective-and-bets.md`.

**Status.** observed once · one listener.

## L-2026-11-56 · Windows: replacing a file that is being read fails — a store that polls and writes must wait

**Finding.** A Creator production failed after 2 of 14 passages with `[WinError 5] Zugriff verweigert` on
`os.replace(<part>.tmp, <part>.json)`. On Windows a file cannot be replaced while any handle has it open without
delete sharing — and Python's `open` does not share. Readers at that moment: the page polling the part from
another thread of the companion (reads were not under the store's lock), a second Studio instance on the same
store (the development instance) and one-off scripts reading the store. The same collision made a read return
"this part does not exist".

**Change.** `store._replace` retries for about 2.8 s and removes its temporary file when it gives up;
`store.read_json` retries briefly on `PermissionError` (commit `6beac43`).

**Evidence.** The failed job record of the owner's production; `test_a_write_waits_for_a_reader_instead_of_failing`.

**Scope.** Windows. The cause was not reproduced live; the reader that held the file was not identified (three
candidates, see above).

**Implication.** Do not read a live store from scripts or a second Studio while a production runs. A
single-writer lock file (a second instance opens read-only) is the structural fix and is not built. Atomic
replace-on-write is not atomic enough on Windows for anything that is also polled.

**Status.** fixed by waiting · cause plausible, not reproduced.

## L-2026-11-57 · Monotone stories: the narration was not directed — the voice is the smaller lever

**Finding.** In the owner's fairy tale (*Die Frau, die für alle einen Platz fand*) the same narrator voice was
directed in 5 of 28 narration passages without a note (part 1) and in 26 of 38 with the owner's note asking for a
lively telling (part 2), which the owner heard as "really good". Measured on the picked takes (pyin F0, 16 kHz):
the narration did **not** become more melodic inside a sentence (F0 standard deviation within a take 2.51 → 2.57
semitones on the directed takes) — it moved **between** passages: the spread of the passages' median pitch rose
from 1.43 to 1.81 semitones (+27 %), the mean pace fell from 12.5 to 10.4 characters per second (−17 %) and its
variation rose (coefficient of variation 0.21 → 0.25). *Rotkäppchen hat keine Zeit* (no note) was the flattest
narration in the store (between-passage spread 0.98 semitones, 13.8 characters per second). Three causes in the
code, all deliberate at the time: narration was undirected by rule unless intensity ≥ 3; the narrator's identity
path dropped every direction below intensity 3; the caster was told the narrator is "a calm, clear storytelling
voice" and wrote briefs with "narrow pitch range", "nearly level pitch", "steady volume" for four of seven
characters, with auditions "in the tone the character mostly speaks in". The voice matters too, but less: the
manually chosen narrator of the fairy tale was the flattest narrator voice measured (2.5 against 3.2–3.5 semitones
within a take for the other works' narrators), and the same voice became lively with direction.

**Change.** A part has a telling (ADR-0011): the director decides it before casting; *lively* directs the
narration that moves the story; a designed narrator of a lively part renders on a storyteller path (directed from
intensity 2); casting describes expressive range and gives auditions life. Re-interpreting *Rotkäppchen* on a copy
with the new director and **no note**: telling *lively* ("the slam rhythm and fairy-tale reversals need audible
changes of pace, not bigger reactions"), narration directed in 39 of 42 passages (was 7), mean intensity 1.33 →
2.19, latches in the wolf's question-and-answer, scene tempo *brisk*. Produced on the same copy (careful mode, about 25 min for 3:36 on the owner's server, idle at the time): the narration's between-passage pitch spread rose from 0.98 to 1.44 semitones (+47 %), its pace fell from 13.8 to 11.8 characters per second, the pitch variation inside a take rose from 3.44 to 3.70 semitones; words warnings on picks 7 (before: 8), all of them recogniser errors on names and numerals.

**Evidence.** Store snapshot of 2026-11-26 (`data/studio-creator`, read once, copied); a one-off prosody script on
the cached takes (not in git); the re-interpretation and production on a copy (`VOICEBOX_STUDIO_CREATOR_DIR`).

**Scope.** One work per comparison; part 2 of the fairy tale also has other text, so the comparison is confounded
by content; F0 and pace are proxies, not liveliness. **Not listened to by the owner yet** — a blind A/B experiment
(`creator-telling-lively`) waits in the Listening Lab.

**Status.** measured · cause attributed in code · effect of the change measured on one part · not listened.

## L-2026-11-58 · A music director needs passage anchors, not scene anchors

**Finding.** Asked for a musical idea for *Rotkäppchen hat keine Zeit* (one scene, 65 passages), the real assistant
wrote "when Hedwig reveals the library-card number, the music is already gone … the last lines stay without
music" — and then, limited to scenes, could only return one cue for the whole part, which contradicts its own idea.
With passages as anchors the same assistant returned two cues that start and stop where the idea says (a pulse under
Rike's checklist that stops before the phone rings, a thinner return in the kitchen that withdraws before the
punchline) and generator prompts that follow the guide (genre, BPM, instruments, "instrumental, no vocals", sparse
under speech, how it ends).

**Evidence.** Two `score/idea` calls on a copy of the work (dev Studio, real ChatGPT).

**Scope.** One part, two calls. Whether the music sounds right is untested (a synthetic test track was used).

**Implication.** Musical decisions live at sentence level: the score anchors cues to passages (`from`/`to`), with
scenes as a shortcut in the UI.

**Status.** observed · implemented.

## L-2026-11-59 · Tidying a paste: three heuristics that looked right and were not

**Finding.** Writing `intake.py` against a constructed PDF paste: (1) joining a split word by merging the two lines
destroyed the line lengths that tell a wrapped line from a paragraph end — the word moves up and the rest of the
next line stays; (2) a compound split at the line end ("Nord-" / "Süd-Verkehr") needs the whole hyphenated
continuation, or "-Verkehr" starts a new line; (3) a hyphen at the end of a script line followed by a new speaker is
an interruption, not a split word ("ANNA: I only wanted-" / "BEN: No."). Running heads usually carry the page
number, so lines are compared with digits masked. A bound on removed text must be relative for long texts and
absolute-capped for short ones, or a greedy pattern can empty a short text.

**Evidence.** `backend/tests/test_studio_creator.py` (intake tests); the constructed samples in the tests.

**Scope.** Constructed texts and the owner's formats described in words; no real PDF paste of the owner was
available (his first pasted text is in L-2026-11-54).

**Status.** implemented · technically tested.

## L-2026-11-60 · The owner heard the lively telling: better as a whole, overdone in places — pitch shapes read as odd stress

**Finding.** Blind A/B `creator-telling-lively` (the owner, 2026-11-26): the first minute as a whole went to the
new *lively* interpretation; single narration passages 5 of 8 to *lively*. Overall verdict "promising — definitely
better, partly a bit overdone". Notes: one lively take "seems broken, oddly stressed"; another "oddly stressed in
places, much more dynamic, a bit too much, but the better direction". The three lost passages are short factual
narration sentences directed at intensity 2 whose direction prescribed a melody ("easing into a plain downward
finish", "lightly lilting, with the cadence of a fairy tale", "room at the end").

**Change.** `TELLINGS["lively"]`: leave short factual sentences undirected; direct attitude, tempo and energy, not
pitch shapes. The storyteller path and the decision for *lively* stay.

**Evidence.** `data/studio-lab/feedback/creator-telling-lively.jsonl` (13 events, sides recorded);
`backend/tests/results/expressive/creator-telling-20261126/experiment.json` (the directions of every take).

**Scope.** One listener, one part, eight passages; the melody hypothesis is a reading of three losses, not tested.
The change has not been rendered or heard yet.

**Status.** heard once · direction kept · refinement not listened.

## L-2026-11-61 · Music in the Creator: one object for four things confused the owner — structure, pieces and mix are separate

**Finding.** After using the first music workflow (cues) the owner could not tell how the idea, its roles (intro,
underscore, transition, outro), the cues, the tracks and the mix fit together, felt he set similar things in
several places, missed the structure in the script, wanted several themes that develop as a whole and could not find
ducking (it was on by default, hidden in each cue's details). The cause: a cue was a stretch of the story, a role, a
piece of music and a mix setting at once.

**Change.** ADR-0012: sections (dramaturgy, covering the part, with a reason, shown in the script), themes (pieces,
written as a family, reused across sections and episodes), one visible mix setting, quick layouts that keep the
structure. With the new prompt the real assistant laid *Rotkäppchen hat keine Zeit* out in four sections — music,
none before the phone rings, the same pulse returning quieter, none from Grandma's reply to the end — with one theme,
reusing the work's track and explaining why in the theme's concept.

**Evidence.** The owner's written feedback (2026-11-26); one `score/idea` call and a remix on a copy of the work.

**Scope.** One part, one call; the new layout is not used by the owner yet; no real generated track.

**Status.** implemented · technically tested · exercised on a copy.

## L-2026-11-62 · The video export was CPU-bound in one Python process: the light ring, not the encoder

**Finding.** Fourteen Creator video jobs took 1.7-3.8x the audio's length (median about 3.4x; a 3:17 short took
753 s). Profiled on a real cut (*Eine Stadt lang* c025, short 1080x1920, served companion Python 3.12, numpy +
Pillow, ffmpeg 8.1 libx264, Ryzen 7 5800X3D 8 cores / 16 threads): 127 ms per frame to draw, of which 90 ms are the
orb's light field (three rings, two `exp` per pixel over a 1092x1092 float32 region), 8 ms the waveform strip,
21 ms background copy and PIL, 5 ms `tobytes`. x264 `medium` costs 7 ms per frame and already ran in parallel in its
own process. The frame was a pure function of its time except for two stateful random draws (ring jitter, shake).

**Change.** Noise is seeded per frame, so a frame depends only on its time; the renderer is split into drawing
(`Audiogram.frame`) and encoding (`encode_video`, `encode_parallel`, `mux`, which know nothing about the picture).
A video is drawn by N worker processes (the tool's own CLI, `--frames A:B`, below-normal priority on Windows), each
writing a silent H.264 segment; the segments are joined without re-encoding and the sound is added once. Any eager
failure of the parallel path falls back to drawing in-process and says why.

**Evidence.** Same 30 s stretch: 1 process 113.8 s (3.79x) vs 8 workers 33.6 s (1.12x), 900/900 frames, equal
duration; the full 196.6 s cut in 196.6 s (1.00x, was 753 s in the job log), 5898/5898 frames, AAC + metadata
present. Frames drawn in a different order are bit-identical (test). 12 or 16 workers were not faster on 8 cores
(measured while the test suite ran, so only directional); the default is half the logical CPUs, at most 8.
Decoded pixels of serial and parallel files differ slightly after the first segment boundary (x264 GOP placement,
mean 0.7/255), not in drawing.

**Scope.** One machine, one format measured at full length; landscape and square not timed after the change. The
ring itself is untouched: computing it only in a band around the rings, or on the GPU, is the next lever.

**Status.** implemented · technically tested · measured (CPU, not ROCm).

## L-2026-11-63 · Word times: forced alignment puts every pause between words; the energy estimate put 71 of 74 inside one

**Finding.** The owner saw the lit word run ahead of or behind the voice in Creator videos. The video renderer
estimated word times from the energy inside a passage. On 56 real takes (262 s; German *Eine Stadt lang*, *Nicht
stumm*; English *A Mad Tea-Party*, *The Bill*) with MMS_FA forced alignment (torchaudio 2.9.1, ROCm 7.2.1 venv,
RX 9070 XT): of 74 clear pauses inside takes (>= 150 ms, 40 dB below the take's loud level) the estimate placed a
word across 71, forced alignment across 0; a word boundary fell inside the pause for 59 % (estimate 4 %), otherwise
46 ms away (estimate 118 ms). 7 of 674 words scored below 0.25 (p5 0.61, median 0.99).

**Robustness.** A sentence in the text that was never spoken: its words and their neighbours score low (8 flagged in
German and English). A sentence spoken but missing from the text is *not* flagged by the score: it is swallowed by
a neighbouring word (a two-letter word became 2.1 s long; as spoken p95 is 0.07 s per character) — hence the
length rule (longer than 0.45 s + 0.12 s per letter is unreliable).

**Cost.** GPU 0.28 s per take median (54 ms per audio second), first call after start 3-5 s (MIOpen); in the served
path 30 takes including model load about 60 s once, then cached per take. **Negative:** CPU inference in the
Windows ROCm torch wheel took 61 s for 14 s of audio (the wheel's CPU path is not usable for wav2vec2): the aligner
runs on the GPU inside the inference slot. Visual check: in the aligned video the word is white 120 ms before its
measured start and lit 60 ms after.

**Status.** implemented (ADR-0013) · technically tested · measured on ROCm · one aligned video rendered, not yet
judged by the owner. Proxies, not ground truth: no hand-labelled word times exist.

## L-2026-11-64 · Video renderer research: fused CPU 2.6x, GPU stage 70x on the ring; the CPU-bound renderer halves TTS meanwhile

**Question.** How would one render the Creator video today, allowing approximation instead of pixel parity?
Isolated prototypes against the product renderer (numpy + Pillow, 8 worker processes), one real cut (3:16, short
1080x1920), full exports with sound. Machine: Ryzen 7 5800X3D 8C/16T, RX 9070 XT, Windows 11, ffmpeg 8.1.

| Renderer | Per frame | Full export | Picture vs product |
|---|---|---|---|
| numpy (product), 8 processes | 109 ms | 197 s (1.00x) | - |
| fused numba kernel (one pass, only where light can be, straight to 8 bit), 8 processes | 42 ms | 75 s (0.38x) | max 1/255 |
| numba + glow at half resolution | 43 ms | - | 61 dB; **no gain** |
| OpenGL fragment shader (moderngl 5.12), 1 process | 19 ms; ring + readback 1.3 ms | 133 s x264, 124 s AMF | 51 dB, max 21/255 on 0.001 % of pixels |
| OpenGL, 4 processes | - | 66 s x264, **53 s AMF (0.27x)** | as above |

Breakdown after fusion (numba): ring 24 ms, waveform strip 5, chrome 3, captions 1, copies 7. With the shader the
ring is 1.3 ms and **2D compositing in Pillow and buffer copies (about 16 ms) become the whole cost**. AMD AMF H.264
matched x264 CRF 19 (40.5 vs 40.8 dB PSNR against lossless) with 35 % smaller files.

**Concurrency with TTS** (scratch server on the same GPU, VoiceDesign B2, four German sentences; one observation
each, so unattributed): TTS alone 1.15-1.49 s per audio second (two runs); during the shader render (1 process)
1.64; during the product renderer (8 CPU processes, below-normal priority) 2.92. The shader render itself was not
slowed (45.8 s vs 50.3 s alone) and its file was byte-identical. No errors, no driver events noticed. Hypothesis:
Qwen decoding is host-launch bound (invariant 7), so CPU saturation, not GPU sharing, is what slows TTS.

**Recommendation.** (1) Numba fused stage as optimized path with numpy fallback: safe, identical picture, 2.6x.
(2) For a video product line: GPU stage in one process with cached caption layers and AMF, which also leaves the
CPU to TTS and makes interactive preview possible. (3) Not worth it: half-resolution glow on the CPU, native
CPU code for the ring. Meanwhile, consider fewer video workers while a render (TTS) job runs.

**Status.** experimental (prototypes in `tools/studio/research/video_lab`, not imported by the product) · measured · the product
renderer is unchanged.

## L-2026-11-65 · Numba stage in the product: 2.75x faster videos, same picture; a disk cache silently broke it; two workers while voices render

**Change.** The light ring of the Creator video is drawn by one fused numba pass straight into the 8-bit frame
when numba is importable (`audiogram.stage_kernel`), by the unchanged numpy path otherwise or on any kernel error;
each process logs its choice. A video started while the Creator renders voices uses two worker processes.

**Evidence** (served product code, fresh processes, Ryzen 7 5800X3D, real cut *Eine Stadt lang* c025, 3:16, short):

| Workers | numpy | numba |
|---|---|---|
| 8 | 186-188 s (0.95x) | **68 s (0.35x)** |
| 4 | 209 s | 85 s |
| 2 | - | 141 s (0.72x) |
| 1 | - | 241 s |

Picture: 3 real works x 3 formats x 24 frames, numba vs numpy max difference 1/255, no pixel off by more.
Compile cost 0.8 s per process (numba import + JIT). TTS on a scratch server (VoiceDesign B2, same seeds, two runs
each): alone 1.21-1.32 s per audio second; during an 8-worker numba render 1.86-1.93 (+48 %); during a 2-worker
render 1.47-1.50 (+17 %), the video still at 0.76x real time.

**Negative.** With `cache=True` numba stored the kernel under the module name it was compiled in (the tests load
the file as `audiogram_under_test`, the companion as `voicebox_studio_audiogram`, workers as `__main__`); another
process then failed to load the cache (`No module named 'audiogram_under_test'`) and fell back to numpy - correct
picture, gain silently lost. The kernel is now compiled per process without a disk cache, and a test starts a real
worker process and asserts it draws with numba.

**Limits.** The worker count is chosen when a video starts: voices rendered later, or by other clients (Voice
Lab, Batch, MCP), do not reduce it. numba must be importable in the Python that runs the companion (it is in the
backend venvs); otherwise videos keep today's speed and the job log says `numpy`.

**Status.** implemented · technically tested · measured (CPU; TTS on ROCm).

## L-2026-11-66 · Creator history: whole-work JSON states cost kilobytes, mixes were the space problem, and "restore" must re-pick takes the screen had rejected

**Change.** Versions, logical undo and restore by aspect for Creator works (ADR-0014, `creator/history.py`).

**Evidence** (owner's store read only; UI run on a copy of *Die Frau, die für alle einen Platz fand*, 2 episodes,
music, 25 earlier mixes; audio hard-linked into the copy, documents copied):

- Where the space was: one part had 25 mixes = 832 MB (`master.wav` 38 MB + `music.wav` 38 MB + `voice.wav` 19 MB per
  mix); its part document is 243 KB, the work's documents together ~360 KB. A whole-work state gzipped is a few tens
  of KB, and an unchanged episode is shared between states. Snapshotting documents is cheap; keeping every mix is not.
- The acceptance run on the copy: save, recast one character (6 lines), redirect one narration line, render 7 takes
  on ROCm, retake one line, move the music slider 5 times, change a pause twice, mix 5 times. Afterwards **one**
  undo step "Music level" (5 changes) and one "Pause" (2), **two** mixes of that part on disk instead of six
  (c026-c029 were drafts and were replaced; c025 kept: exported and saved). Restore of the saved state: voice,
  takes, pause and level back, 30/30 passages current, the exported mix c025 current again — **no job, no render**.
  Switching to the second saved version and back: the same, mix c030. Bringing back only the earlier voice: 6
  passages took their earlier takes back, the new direction, pause and level stayed, 0 renders, one quick mix due.
  After a companion restart Ctrl+Z / Ctrl+Shift+Z undid and redid that step (and made the matching mix current).
  The owner's store was unchanged afterwards (document timestamps from before the session).
- The same state mixes to byte-identical `master.wav` (test): a replaced draft mix can always be made again.

**Negative / surprises.**
- A selective voice restore first left 8 of a character's lines out of date in the test production: those passages'
  only takes had *failed* the (fake) screen and were the least-bad picks; the generic "reuse a matching take" skips
  failed takes. A restore now first re-picks the exact take the restored state had picked when it fits the current
  route, then falls back to any matching take.
- The first interpretation of a new episode was recorded as an undo step — undoing it emptied the episode. Jobs are
  steps only when there was something before.
- An automatic safety point duplicated a saved version of the same state (only the newest version was compared).
  Any version holding the exact state now counts.
- A dialog effect that depended on a callback created on every render reset the user's checkbox at once (the "also
  remove from versions" option could not be ticked). Found only by clicking through the real UI.
- "146 MB freed" after deleting a duplicate counted files the original still held through hard links; only files
  with no other link are counted now (`st_nlink` works on Windows/NTFS).
- An open page does not notice a change made by an agent or a second window until reload (seen when a restore was
  made through the API during the UI test).

**Status.** implemented · technically tested · exercised through the UI on a real copy · not used by the owner.

## L-2026-11-67 · Dialogue sounded assembled because the mix timed file edges: a 40 ms latch was heard after 273 ms, and an interruption never overlapped

**Question.** Why do quick exchanges and interruptions in Creator productions sound like takes put next to each
other, even with tight timing (owner, 2026-11-29)?

**Evidence** (the owner's store read only; word times from the cached forced alignment, ADR-0013):

- *Castle Victoria*, one cut, 452 aligned takes. Time from the last word of a line to the first word of the next
  against the pause the mix asked for: `latch` (n = 55) asked 40 ms, heard median 273 ms (min 121, q1 214, q3 357,
  max 1001); ordinary turns between characters (n = 67) asked 230–301 ms, heard median 506 ms (q1 428, q3 571). The
  difference is the take's own edges: silence before the first word median about 100 ms (sd about 100), audio after
  the last word median about 140 ms (sd about 110); `mix.trim` pads 50 ms and 100 ms by design.
- Test scene *Der Umzug* (German, three designed voices, 21 lines; the director set 5 interruptions, 6 latches and a
  heated tempo by itself), classic mix: the five interruptions were heard at −99 … +73 ms, median +7 ms — the voice
  that cuts in starts when the last word is over; latches 101–303 ms (median 151); heated turns asked 135 ms,
  heard 287 ms; the line after the turn of the scene ("Das hast du mir nie gesagt.") after 287 ms.

**Change** (ADR-0015, experimental, per work): `played` dialogue places turns and entries from word to word, adds
the entry `beat`, keeps a heated tempo away from lines directed as quiet, and renders an interrupted line with an
unheard continuation that is cut where the other voice comes in.

**Result on the same scene** (real stack, the Creator's own routes, a scratch store): heard pause = asked pause on
every turn (latch 40 ms, beats 700 and 900 ms, heated turns 135 ms, quiet lines 300 ms); interruptions overlap
the last written word by 220 ms and the interrupted voice runs on 0.13–0.41 s past its text (in four of five lines
to the end of one continuation word). Word times against the mixed audio: 167 of 167 words measured, none starting
in silence, every heard word on screen at its time, no word of a continuation in captions or manifest; control
scene 116 of 118 measured, 2 estimated and marked. The classic mix made by the changed code is bit-identical to
the mix made before the change (same takes, 1,474,920 samples).

**Cost** (one run each): switching the scene to `played` 42 s (one assistant call, 5 of 21 lines rendered again and
aligned, mix); a `played` re-mix of the calm control 4 s (6 takes aligned). Word alignment on demand: 8 takes in
2.7 s at the first subtitle export, 0.5 s for the next export; a plain audio production aligns nothing.

**Not shown.** That it sounds better. No measure here hears acting; the blind A/B `dialogue-played` (8 trials) is
unanswered. One listener-independent risk is known: one word that is not in the script is usually audible under
the voice that cuts in.

**Status.** implemented · technically tested · produced on ROCm through the product path · **heard by the owner
once (2026-11-29, below): promising, not ready as a default**.
*2026-11-30:* superseded as a montage by natural timing (ADR-0017, L-2026-11-70): the pauses "heard" in this entry are
from word to word; the silence a listener gets is about 90 ms shorter.

**Heard, 2026-11-29** (`dialogue-played`, 7 blind A/B trials and one rating, one listener, one scene and one control;
overall verdict *promising*: "im Kern sehr gut und eine deutliche Weiterentwicklung"):

| Trial | Choice | In the owner's words (shortened) |
|---|---|---|
| the quarrel, classic against played | **played** | definitely better; timings still unclean; interruptions should be stronger in places; the interrupted voice talks on too long under the other; some turns are now too fast |
| the same takes, timing only | **played** | definitely better, not everywhere; clearly more dynamic and real; deliberate pauses would sometimes have been right |
| interruption: broken off and cut, against full flow | **undecided** | full flow is more real; the abrupt change is sometimes better and cleaner, "more acted, which need not be bad"; full flow sometimes too soft, talks on too long; a mix of both by scene |
| how long the voice runs on | **short** (0.13 s) | the extra word is sometimes almost better (a heated debate), but short is easier to listen to; hypothesis: a less dominant character is interrupted sooner than one who holds the floor |
| the turn of the scene | **played** | clearly better, "den Raum braucht es" |
| the whole scene, which to publish | **classic** | more pleasant, as an audio play or performance; played is not as clean; some places in played are good |
| calm control | **undecided** | the beginning of played is a little rushed: statements that should "stand in the room" want more room; from the middle on played is better |
| played by itself | 4 / 5 / 4 (naturalness / expressiveness / usability) | "sehr sehr gut ... mit den Anpassungen" |

What this supports: held moments and room at a turn (the clearest win; it does not depend on word-to-word timing);
word-to-word timing inside a quick exchange. What it refutes or limits: the timing numbers as they are — a heated
turn of 135 ms from word to word is too fast in places, and in a calm scene the pauses the classic mix happened to
produce were partly *wanted*; the run-on as built (too long, too soft); played as a default (the whole scene went
to classic). What it adds: classic and played are heard as two *styles* (a staged performance against a real
conversation), not as worse and better; how long an interrupted voice holds on may belong to the character
(dominance). The decision rule of ADR-0015 gives no default: classic stays, played stays experimental.

**Changed after this listening, 2026-11-29** (played only, mix only; the classic mix is still bit-identical on the
real scene; **not heard**, experiment `dialogue-played-2`): the interrupted voice stops 0.08 s past its text
(0.30 s of overlap; to the end of the next word only with `runon.hold = "word"`, kept for the dominance
hypothesis) and gives way to -9 dB; a latch is 80 ms instead of 40; ordinary turns use a tempo table of their own
(relaxed 1.5, natural 1.2, brisk 0.8, heated 0.6 of the classic table) with a floor of 200 ms from word to word;
a latch on a narrator's tag keeps the classic placement; the director may hold a moment where the line before
should stand in the room. On copies of both scenes the real assistant then set the beats by itself at the turn of
the quarrel (both lines the first mix had by hand) and before "Und jetzt?" in the calm scene (one run each).
Heard pauses of the repaired mix: latch 80 ms, quick turns 200 ms, tentative lines 360 ms, the turn 700/900 ms;
calm scene 645 ms, 495 ms and beats of 900 ms. These numbers are guesses to be judged, not findings.

**Heard again, 2026-11-29** (`dialogue-played-2`, the repaired mix, the same takes; one listener, one scene, one
control):

| Trial | Choice | In the owner's words (shortened) |
|---|---|---|
| the quarrel, played as first heard against repaired | **repaired** | "viel besser"; after Hedwig's "Nein." the next line needs a pause, room — "a small thing, not a matter of the build" |
| the whole scene, classic against repaired, which to publish | **repaired, hesitantly** (chosen, changed to classic, changed back) | "not really decidable": some things better in classic, some in played; "ich muss das mal in meinen Produktionen testen" |
| calm control, classic against repaired | **repaired** | — |
| repaired by itself | 4 / 5 / 5 (naturalness / expressiveness / usability; first round 4 / 5 / 4) | "sehr sehr gut"; only the "Nein" wants more room: the one who was cut off would collect himself before he answers; "wirkt noch etwas zu schnell" |

Reading: the repair fixed what the first round named (run-on too long, turns too fast, the calm opening) — the
repaired mix won against the first and won the control that was undecided before. The whole scene is no longer
lost to classic but is not a clear win either; the owner wants to judge it in his own productions. One new
observation, named twice: **a speaker who has just been cut off does not answer at the pace of the quarrel** (in
the mix: Jäger's "Ich wollte nur sagen ..." 200 ms after the "Nein." that cut him off). Nothing was changed after
this round. Status of played: experimental and opt-in, heard twice, **promising and usable for trial in real
productions; not a default**.

**Changed after the second listening, 2026-11-29** (at the owner's request; played only, mix only; classic still
bit-identical on the real scene; **not heard**, one-trial experiment `dialogue-played-3`): a speaker whose line
was just cut off and who is the next to speak comes in after at least 500 ms from word to word
(`mix.PLAYED_RECOVER_MS`), unless the direction or the user sets how the line comes in. In the test scene this
changes exactly one pause (Jäger after "Nein.": 200 → 500 ms). 500 ms is a guess.

**Heard and corrected, 2026-11-29.** `dialogue-played-3` (one blind trial): the owner chose the version in which
Jäger collects himself (500 ms) [H, one trial]. Before that he objected to the rule as such: right for this
scene, wrong as a standing rule for a real exchange of blows. The standing rule was therefore removed the same
day. It is now the director's decision: its rules say that a speaker who was just cut off either fires back
(`latch`) or, if hesitant or thrown, collects himself (`beat`); the mix only makes such a beat short
(`PLAYED_RECOVER_MS`, 500 ms instead of 900). On a copy of the scene the real assistant made exactly that
distinction in two interpretations: `beat` on Jäger's line after "Nein.", `latch` on Rike's retort after Hedwig
cut her off. With that beat the mix is byte-identical to the one the owner chose. General lesson: a timing habit
that belongs to a character is a direction, not a constant of the montage.

## L-2026-11-68 · Stored listening verdicts against the screen: every heard take the screen had failed was judged good; the word check uses the work's language

**Evidence** (owner's store read only, 2026-11-29; works without copies; n = 50 verdicts, one listener):
good 43, again 5, wrong 2. By the screen's level: failed → good 17 of 17; warned → good 19, again 3, wrong 1;
passed → good 7, again 2, wrong 1. Reasons on the 17 failed-and-good takes: `words` 15, `added_sound` 7 — all in
*PlanetB*, a German work whose lines are English: the word check transcribes in the work's language. Of about 35
heard takes with a word doubt, 2 were sent back. Over all 1,762 takes: 121 automatic retakes (7 %); failing
reasons `words` 89, `added_sound` 43, `render` 22, `extra_words` 3. Takes of the same text and voice differ in
length by 20 % in the median (quartiles 8 % and 37 %, n = 89 passages with two or more takes).

**Reading.** In this sample the screen's level does not predict the ear in either direction; a known cause is
the language of the word check. **Limits:** small, one work carries the failures, and the listening queue shows
doubted takes first, so takes the screen passed and the owner would reject are under-counted (3 of 10 heard).

**Status.** measured (counts) · no change made. Consequences and tests: `docs/harvest/2026-11-29-north-star-audio-product-service.md`, thesis C1.

## L-2026-11-69 · Sound direction on three real productions: the plan was good from the first call; lengths, reuse, search and levels were not

**Setup** (2026-11-29; copies of *Rotkäppchen hat keine Zeit* (spoken-word thriller, 65 passages, 3:32, with music),
*Castle Victoria (copy)* (first-person account, 452 passages, 18:08, played dialogue, music in two sections) and
*Eine Stadt lang* (fairy tale, 30 of 88 passages in the production, 3:16, with music) in a scratch store; the
originals were only read; every mix from the existing takes, no voice rendered; assistant: ChatGPT; source:
Openverse → Freesound; mixes measured with a script, **nothing listened to**).

**The plan.** First calls: all three got `subtle`, 2–4 places and 0–4 events, each event with words of the text,
dry stretches with reasons; no event was dropped by the evidence check in any real run. With the stance described
by what a text is, the fairy tale went to `atmospheric`, the other two stayed `subtle`. A second plan from scratch
named the same places and kept their recordings (29–32 s instead of 86–155 s for the job).

**What was wrong after the plan, as measured.**
- Levels: places at −50 dBFS with the voices at −19 (31 dB under): `subtle` −4, the director's `quieter` −5 and a
  default of −22 stacked. Now default −20, steps of 4, `subtle` −3: −41 to −46 dBFS in the final mixes.
- Length: "one short ring" got a 10.1 s recording and played 8 s under three lines. With the wanted length from
  the director and the stretches of sound in the file: 1.07 s (one ring); a click 0.62 s from a 13.9 s file; a
  5.2 s handling noise 1.1 s.
- Reuse: "ballroom room tone" took "Interior sparse cafe with soda machines room tone" from the library (2 of 3
  words matched). Words that only describe a recording no longer count.
- Search: "distant reception hall murmur" had no results and the place stayed silent; retried without the
  describing words it had results.
- Peaks: a dog lapping (level −32.6 dBFS over 2.5 s) peaked at 0.70 against a master peak of 0.85; held to 0.40.
- Muted passages: 58 of 88 passages of *Eine Stadt lang* are muted by the author; the director had planned steps
  and a page turn for them and the mix had moved both behind the last spoken line.
- A note asking for another character of three places returned the same three recordings.

**Cost.** First sound job 2:05–2:35 (plan, choice among candidates, up to three fetches per sound, mix); the mix of
the 18-minute part is about 90 s of it. A stance change on the 3:32 part: about 3 s. A cut with sound of 18 minutes
is about 200 MB more (`sound.wav`). Openverse: anonymous, 100 requests a minute, 1000 a day (checked 2026-11-29);
Freesound files arrive as 128 kbit/s MP3 previews; licences fetched: CC0, public domain, CC BY.

**Reading.** The assistant can read a sound design out of a text and is restrained without being told twice; what
decides quality is everything between the plan and the mix, and none of that was visible without measuring a real
mix. **Limits:** three works, one assistant, one day; every number is a level or a duration — whether a recording
is the right one, and whether these levels are "a room" or "nothing", is unheard.

**Status.** implemented · technically tested · measured (levels, durations) · **not listened**. Listening:
`sound-direction` (9 trials). Decision: ADR-0016.

## L-2026-11-70 · Played dialogue was exact on a measure nobody hears: 174 ms of silence at a turn, 38 % of the turns overlapping; classic was steadier than it looked

**Question.** Why does `played` sound rushed and mechanical in ordinary audiobook passages (owner, 2026-11-30),
when it asks for the pauses the classic mix asked for and was preferred in a constructed quarrel?

**Method.** Nine parts of real productions (copies; the owner's store read only), their picked takes mixed three
ways, voices only: `classic` (today's code, bit-identical to the code before on all nine: 26,691,914 samples for
the longest), `played` (the montage of commit `26b4342` with the word cache it used) and `natural` (ADR-0017).
The silence between two lines is measured in the takes themselves — first and last audio within 30 dB of the
take's loud level, 5 ms frames — and mapped to the mix; it is not read from what a mix says about itself.
`backend/benchmarks/dialogue_natural_lab.py` (`mix`, `measure`, `detail`).

**Evidence.**

- *Castle Victoria (copy)*, 452 takes, 136 turns between characters (60 of them `latch`), one scene of 442
  passages marked brisk:

  | silence, median (quartiles) | classic | played | natural |
  |---|---|---|---|
  | ordinary turn (n = 76) | 365 (325–390) | 174 (71–246; min −877) | 374 (336–398) |
  | latch (n = 60) | 158 (130–189) | −38 (−113–25; min −785) | 124 (115–138) |
  | around narration (n = 277) | 695 (655–725; max 1420) | 695 | 680 (654–712; max 781) |
  | lines starting while another is still heard, not asked for | 0 | 52 | 0 |
  | length of the piece | 1112 s | 1081 s | 1105 s |

  In `played`, 82 of 136 turns left under 100 ms of silence; three turns started 0.7–0.9 s before the line before
  them was over. From word to word 80, 264 and 324 ms cover 82 % of its turns.
- The aligned word boundary against the audio (442 takes with a sure word): the voice is still audible 61 ms after
  the end of the last sure word (median; quartiles 31 and 97; over 250 ms in 15 takes, over 400 ms in 4) and
  audible 31 ms before the start of the first (quartiles 6 and 65). The last word is unsure in 18 of 452 takes,
  the first in 15: the played mix then timed from another word.
- L-2026-11-67 read the classic mix as "latch asked 40 ms, heard 273 ms (121–1001)" from word to word. The same
  latches leave 158 ms of silence (130–189): two thirds of that spread was the aligner's, not the mix's.
- Works never mixed otherwise (no tempo, no entries), silence at a turn, classic / played / natural: *Rotkäppchen*
  398 / 308 / 466, *Die Frau …* 402 / 312 / 454, *Mad Tea-Party* 515 / 451 / 464, *The Bill* 570 / 496 / 467 ms.
  Played is 60–90 ms tighter than classic there and collides nowhere: the regression is carried by `latch` and by
  quick tempos, that is, by productions interpreted since 2026-11-26.
- The quarrel the owner chose (*Der Umzug*, the repaired played mix with Jäger collecting himself), line by line,
  played → natural: latches 94, 74, 89, −53, −33 → 50, 47, 53, 50, 51 ms; heated turns 200, 123 → 163, 151; quiet
  lines inside the quarrel 324, 319, 373, 293 → 354, 335, 332, 380; the beat after "Nein." 412 → 420; held moments
  594 (set to 700 by hand), 853 → 700, 820; interruptions −311…−342 → −300. Calm control: turns 589, 339 → 601, 472;
  beats 872, 827 → 820, 820.
- Director (interpretations of 2026-11-26 to 29, old rules): `latch` on 60 of 136 turns in *Castle Victoria*, 5 of
  9 in *Nicht stumm*, 5 of 14 in the quarrel; no `beat` in parts interpreted before 2026-11-29.
- One line marked `together` after a narrator's tag (`“No,” James says at last. “Yes,” I say simultaneously.`) was
  laid over the tag by the classic and the played mix: the narrator's voice over itself for 1.3 s, in the owner's
  finished production. Natural timing starts it with the line the tag belongs to.

**Reading.** Three causes in three layers (ADR-0017): the anchor (a word's aligned edge is not the edge of the
voice), the numbers (the classic table minus the takes' edges, made identical), and a director vocabulary written
for a montage that softened it (a latch on almost every second turn, one tempo for 442 passages). The played mix
did what it was asked; nobody had measured what a listener gets. Classic's "randomness" was mostly an artefact of
measuring it with the aligner.

**Limits.** One long production carries the main table; the other eight are short. "Silence" is an energy
measure: a breath under the threshold counts as silence, a reverberant tail around it moves an edge by up to
about 150 ms (two detectors disagreed by 80–125 ms on such takes). None of this says what sounds good: the
natural table is fitted to verdicts given on other mixes, not heard itself.

**Status.** measured (silence, collisions) · natural timing implemented and technically tested · **not
listened** (`dialogue-natural`, 7 A/B trials and a rating) · director rules **not run with the real assistant**.

## How to maintain this document

- **Purpose:** findings that should change future decisions, including what
  did *not* work.
- **Add** an entry when a measurement, failed experiment or external fact
  would otherwise have to be rediscovered. Use the next `L-YYYY-MM-NN` id.
- **Update** the Status line when evidence changes; never silently rewrite
  numbers — add a dated note or supersede with a new entry.
- **Not here:** decisions (ADRs), architecture (ARCHITECTURE.md), session
  narrative (HANDSOFF.md, Changelog_Fork.MD).

## L-2026-12-71 · Books: one answer about sixty people loses some of them; the chapter notes keep them - and name matching had merged Mrs. into Mr.

**Setup** (2026-12-01; Dickens, *Weihnachtslied. Eine Gespenstergeschichte* (German EPUB, 5 chapters, 168,000
characters) and Grimm, *Kinder- und Hausmärchen* (194 tales, 1.45 M characters) imported into a scratch store
through the companion's routes; assistant: ChatGPT; a dev Studio on its own port with the ROCm backend).

**Structure (no assistant).** Dickens: 5 chapters, novel, 2 s with the first version. Grimm: 194 tales, collection
("51 % open like a tale of their own"), 4 s. The Grimm EPUB sets the first letter of every tale as a GIF (`s war
einmal`); 13 pictures, 187 tales: the letter found from the book's own word and word-pair frequencies, with two
pictures never the same letter, was right for 12 of 13; the 13th (`age niemand` → *Sage*, guessed *Tage*) and four
others with little evidence were flagged as unsure and confirmed or corrected in one click.

**Reading (one digest per chapter + one answer for the book).** First answer: Jacob Marley became an *alias of
Scrooge* (the novel says Scrooge "answered to both names"), Tiny Tim and Fezziwig were missing, Scrooge spoke in one
chapter of five, every accent was "Native standard German"; the cast had 45 entries for 60 people. Reconciled with
the chapter notes (nobody they have speaking is lost; an alias that a chapter lists as its own person goes;
chapters by name or a unique, name-like alias; standard accents are no accents): 61 people, Marley, Tiny Tim,
Fezziwig and the Cratchit children present, Scrooge in all five chapters, Marley only in the first. A first
reconciliation that also used descriptive aliases ("der Herr", "Vater", "der Junge") spread minor people over every
chapter; only unique, capitalised aliases without an article are evidence. Cost: 5 + 1 calls, about 3 minutes; a
second reading sends only the bringing-together call (digests are kept per chapter).

**Matching names.** `match_character` removed "Mr."/"Mrs." like articles: "Mrs. Dursley" *was* "Mr. Dursley" - the
likely cause of the owner's Harry Potter report (Mrs. Dursley not recognised, her lines on him). And a loose word
overlap made "Der zweite Spendensammler" (a person the director had just been told to create) "Der Spendensammler":
the director's plan was right, the validator threw the new person away. Forms of address now must agree, and a
person somebody says is new is matched strictly.

**Preparing chapter 1** (39,000 characters): interpretation 363 passages in about 1.5 minutes; 6 voices designed
(12 candidates) and 1 taken from the library in about 4 minutes; a preview of 1:30 (19 takes: the narrator, Scrooge,
Fred and the collector in an exchange) in about 3 minutes - 10 minutes from *Prepare* to something to hear.

**Status.** implemented · technically tested · run on the real stack · **not listened to** (neither the voices nor
the preview). Decision: ADR-0018.

## L-2026-12-72 · Accents are lost on directed takes because the directed engine never sees the reference recording

The owner heard British accents in designed voices disappear in some takes of a production. The Creator renders
undirected lines *faithfully* (Base in-context cloning from the voice's reference recording) and directed lines on
CustomVoice from the profile's **speaker vector** (`qwen_custom_voice_backend`: `speaker_embedding` prompts). An
accent is a property of pronunciation, not of the speaker vector (L-2026-11-41: accent near chance from the vector,
0.9 from Whisper features; L-2026-11-42/43: in-context clones carry an accent, vector clones much less). So the
takes that lose the accent are exactly the directed ones, and the more a part is directed (a lively telling, an
emotional scene), the more it loses. The instruct of a directed take said nothing about the accent. Now a
character's accent is added to every directed take's direction; faithful takes are unchanged. **Hypothesis, not
measured:** whether CustomVoice follows "Keep the British English accent throughout." on a vector voice is a
listening question (L-2026-11-19 showed that an accent instruction could not *remove* a built-in speaker's accent;
adding one is untested). If it does not, the next lever is the path: keep characters with an accent on the faithful
path for all but strong lines (`voice_paths`), at a cost in expressiveness.

## L-2026-12-73 · A chapter of hundreds of takes exhausted the local ports; a reading gave every cast character a "standard German" accent; three stagings of one book

- **Ports.** Producing *Weihnachtslied* chapter 1 (264 directed takes in one round) failed twice with "The Voicebox
  server is not reachable" while the backend kept running. The system log said why (Tcpip 4227 at the moment of the
  failure: no outgoing connection, the local endpoint was recently used): `Voicebox.wait` asked `/history/<id>` for
  every pending take every 1.2 s over a new connection - thousands of connections a minute into TIME_WAIT. Short
  texts never reached it; a book chapter does. Waiting now asks `/generate/qwen-batch/<batch>` once per batch per
  round (300 takes: 2 requests in the test), with 3 minutes of grace for a server that answers late.
- **Accents from a reading.** A second reading answered "Unmarkiertes Standarddeutsch" for eight people; the filter
  knew only English phrasings, the reading set it on characters that already had voices, and 93 recorded takes of
  Scrooge, Fred and others turned stale (caught before they were rendered again; the accents were cleared, every take
  was current again). Now: a standard in any words is no accent, and a reading never gives a cast character an
  accent - that changes recorded takes and is the author's decision.
- **Staging.** Asked in the same call for two or three ways to stage the book, the director proposed for
  *Weihnachtslied*: *Am Kamin, mit kaltem Zug* (a winter reading among people; a sociable, dry narrator around
  fifty; warmth from the voices, a few sounds at the thresholds; risk: Scrooge becomes harmless) - recommended;
  *Mitternacht in der City* (London at night, a sharp narrator in her sixties, atmospheric sound; risk: sound
  explains the supernatural); *Was von einer Stimme bleibt* (no sound, a narrator in his thirties speaking to one
  listener; risk: the end gets smaller than Dickens built it). Distinct, true to the text, each with its cost - the
  capability was there; it had not been asked for. Not listened to.
- **Rolling cast.** Chapter 2 prepared after chapter 1: 319 passages, no new characters (all known from the
  reading), voices only for its newcomers (two ghosts, Fanny, Belle, the schoolmaster; Fezziwig and Belle's husband
  from the library); a preview of 1:37 (Belle, her husband and Scrooge).

## L-2026-12-74 · "The mix sounds like voices only": an old mix and a quiet layer, not a wrong file; a long smooth scroll is dropped; an unspecified gender is no voice

- **Sound tab.** The owner heard no difference between the comparison variants of *Weihnachtslied* chapter 1. The
  buttons were right (each loads its own file of the same mix). Two real causes: the newest mix (c003) was made
  before the two music tracks were imported, so it had no music at all - the only sign was a grey "does not include
  your latest changes"; and the sound design sits on average ~24 dB under the voices (master − voice −43.9 dBFS
  against voice −20.2 dBFS, stance *atmospheric*, places at −20 dB relative to speech and ducked under it), so *Full
  mix* and *Voices only* are close during speech. After *Update the mix* (17 s for 43:53) the new mix is exactly
  voice + sound + music (the residue after removing voice and sound equals the music layer, −47.7 dBFS). The player
  now names its contents, an outdated mix names what it lacks, and *Sound alone* / *Music alone* let the ear find
  the layers. Whether the places are loud enough remains an ear decision (`sound.DEFAULT_MIX` was set "one step
  up" from the first mixes without listening).
- **Following the text.** `scrollIntoView({behavior: 'smooth'})` over ~140 passages did nothing in the Chromium of
  the app's browser pane (short distances worked); a far line is now reached instantly, a near one glides.
- **Auditions.** Asked for "the narrator of this staging", the caster wrote "of unspecified gender" or
  "gender-neutral" for two of three stagings whose German text said *Ein Erzähler* (a generic masculine). VoiceDesign
  needs one concrete voice; the request now says so, and the re-run answered "a man of about fifty". Three narrator
  auditions took ~1 min each including model load. Not listened to.

## L-2026-12-75 · Moments and shorts on real productions: the director is a good teaser editor once it may cut inside a moment; a short at -17 dB active speech lands at -14.5 LUFS

Measured and run on copies of *Weihnachtslied* (chapter 1 mix c016 with music and sound, chapter 2 a preview),
*Castle Victoria*, *Grand Slams* (three texts) and *Alice* (an old mono mix without layers); dev Studio on the scratch
store, the owner's backend only for health; assistant: the owner's ChatGPT session, six runs with 19 calls in all. Not listened.

- **The director as teaser editor.** First run on the whole *Weihnachtslied* (2 calls + 1): five moments, every one
  "stands alone", none a spoiler, each with a hook, a reason and what to listen for (the narrator's mock-serious
  doornail, Fred's invitation, the chain on the stairs, Marley's "business", Belle's guessing game in the chapter-2
  preview); it judged the preview's last request to the ghost "too short to stand alone". Three ideas, distinct
  (suspense standalone, absurd opening, a character montage that used one of the author's own moments). A request
  ("introduce Scrooge without prior knowledge", 30-60 s) gave exactly one moment (the narrator's portrait, 58 s) and
  one idea with the scenes' own music. *Castle Victoria*: three moments (comic, eerie, a performance) and a note that
  the mantel-side asides are the least clear in the mix - a production remark nobody asked for.
- **Trailers need parts of moments.** On *Grand Slams* ("a trailer over all three texts", 30-60 s) the ideas wanted
  "M1, about 15 s" of 45-60 s moments, but could only reference whole ones: 2:30 for a 43-second idea. Ideas now see
  every line of every candidate with its measured seconds and name stretches; the first answer wrote `2.3` where an
  integer was asked and got single lines (parsed now as "line 3 of moment 2", with the form shown in the prompt).
  After that: five stretches from three texts, 49 s of lines, rendered 56.2 s for 30-60 s, transitions pause - cut -
  dip - pause as proposed. Each chapter call of a multi-chapter run also complained that it could not see the other
  texts; it is now told that the montage comes in a later step.
- **The director's transition semantics.** It says how the *next* clip comes in; storing that on the clip itself turned
  its "dip" into a "cut". Read ideas shift it by one.
- **The montage, measured** on four shorts (2-5 clips, with and without a bed, mono and layered sources): voice outside
  the kept lines is digital silence (no neighbouring line leaks in, although rooms reach into neighbours' tails);
  silences between clips equal the transition's `ms` to the millisecond; -14.5 to -14.9 LUFS integrated with speech
  at -17 dB active, true peak -1.0 dBFS, no clipped sample (the voice layer alone touched full scale before it was
  limited too). A render of 80 s takes 0.6-0.8 s; a moment preview 0.1 s; an 80-second 9:16 video about a minute.
- **Video template.** Long work titles ran into the small print, and eight speakers overflowed the shelf's two
  balanced rows in 9:16 - both also true of chapter videos; fixed without changing one-row or balanced two-row
  layouts. A headline needed room: the ring's spikes reach ~1.2 radii, so the stage moves down in 9:16 and 1:1.
- **Marking while listening.** M on a 9-second line pressed twice said "grows: 1 passages"; it now says the line is in
  the moment already, and only lines within 15 s of the moment grow it.

## L-2026-12-76 · The teaser editor summarised because its brief aimed it at 30-60 s; told to let the material decide it finds beats ("Sie haben aber große Ohren", 11 s, 5/5)

Run with `backend/benchmarks/moments_director_lab.py` on the scratch copies (`data/studio-creator-moments`), the Studio's
assistant (the owner's ChatGPT session), text only: nothing rendered, nothing heard. v1 = the brief on `main` (Session
34), v2 = the editor's brief, v2b/v2c = v2 with the dedupe and length fixes below. Raw answers and a side-by-side report:
`backend/tests/results/moments-director/20261202/` and `…-trailer/` (ignored). About 32 assistant calls in the session.

- **Where the conventional introduction came from.** Two causes, one of them ours: the *Grand Slams* runs that produced
  the trailer *Einer hört mit* were asked for "Ein Trailer über alle drei Texte", 30-60 s - a request written by the
  agent on the copies, not by the owner. But v1 aimed every answer there anyway: "no preference - recommend what the
  material needs (30-60 seconds is usual)", a style default of 30-60 s for every new short, kinds from a closed list,
  no notion of payoff or strength. Without any request v1 found 15 moments in four works, one of them 20 s or shorter
  (medians 0:23-0:58). It saw the Little Red Riding Hood exchange and framed it inside a 24-25 s "Dass ich höflich
  war?" (p001 s0020-s0028, again in p003) - never on its own.
- **v2, no request** (beats = 20 s or less):

  | Work | v1 moments · beats · median | v2 moments · beats · median | v2 ideas |
  |---|---|---|---|
  | *Grand Slams* (3 texts) | 6 · 1 · 0:23 | 8 · 6-7 · 0:11-0:12 | 0:09, 0:11 (both runs: the "große Ohren" beat alone) |
  | *Castle Victoria* | 2 · 0 · 0:58 | 4 · 2 · 0:19 | 0:06, 0:28, 0:24 |
  | *Weihnachtslied* ch. 1 | 4 · 0 · 0:51 | 6 · 2 · 0:27 | 0:14, 0:36, 0:34 |
  | *Alice* ch. 2 | 3 · 0 · 0:35 | 3-4 · 1-2 · 0:17-0:25 | 0:16, 0:40 (v2c) |

  It found what a stranger recognises: "Sie haben aber große Ohren" (p001 s0022-s0028, 11 s, strength 5, payoff
  „Davon lebe ich.“ – „Ich auch.“), "Heute folgt er dir" (9 s), the pudding curse, the "Unterleib statt Unterwelt"
  pun, "Der Mensch wäre mein Geschäft", "Have Some Wine" (16 s). *Somewhere They Visit* shrank from 54 to 28 s. It lost
  the "Tot wie ein Türnagel" opening that v1 and Session 34 liked - whether that matters is the ear's call.
- **A request is still followed.** The same trailer request on *Grand Slams* with v2c: one idea, a trailer of 57 s,
  four stretches from the three texts - and it ends on the "große Ohren" beat whole, as the payoff (v1's trailer had
  no such ending). The change is what the material is ranked by, not what the author may ask for.
- **What the brief alone did not fix** (each fixed in code, tested):
  - The 60 % overlap against earlier proposals was measured on the shorter range, so a beat inside a scene was
    "proposed before" and dropped - the very beat we wanted. Now the share of the longer range (`same_range`), also
    within one answer.
  - *Grand Slams* has three versions of one text: both p001 and p003 got the same exchange. One moment per text now
    (`text_key`: the words of the range without its skips). Ranges that only overlap in text (p001 s0001-s0004 vs p003
    s0003-s0011, both "Einer ist nicht im Call") still both pass.
  - Ideas of 0:04 (*Alice*, a slice of a beat) and 0:06 (*Castle Victoria*, a beat of 5.5 s): a short that is over before a stranger
    has arrived. "Below about six seconds, give the beat the line before it": the re-run used the beat whole (0:16).
  - The model calls 24-25 s exchanges "beat"; kept up to 30 s, above that the seconds decide (`form_of`).
  - The ideas step saw candidates in chapter order and built from the first ones: the pool is now sorted (the
    author's kept moments, then strength).
- **Open.** Without a request every v2 idea was a standalone clip (v1's were too, mostly): no montage unasked in four
  works. Strength is self-reported and was 4-5 for nearly everything proposed - a ranking within one answer, not a
  calibrated scale. Two runs on one work agree on the strongest beat and differ in the rest. None of it is heard.
- **The four harvest quick wins.** (1) `words._norm` kept quote marks around words, so in single-quoted dialogue the
  first and last word of every line never matched the aligner and fell back to estimated times (captions, cut
  points); the typographic apostrophe is folded too. (2) The WAV export is a hard link of `master.wav` (0.5-1 GB per
  chapter); both files are never written in place, so it is safe. (3) Every short render measures itself (leaks,
  silences, LUFS, dBTP, clipping); synthetic test voices reached -0.89 dBTP after the sample-peak limiter, so a render
  is lowered by the excess above -1.1 dBTP. (4) True peaks of the owner's 12 chapter MP3s (ffmpeg ebur128, 4x): one
  above -1 dBTP, *Castle Victoria* c003 at -0.6 (master -0.2); current masters measure -1.0 to -1.2 and their MP3s
  less. Existing exports are left as they are; a new MP3 is encoded lower only when its master's true peak is above
  -1 dBTP (`measured.json`). `mix.loudness_lufs` and `mix.true_peak_db` agree with ffmpeg within 0.1.
- **A section break is not a passage.** A stage passage ("* * *", no take) inside a moment made it look unproduced
  ("text only", no mix has it): `heard_ids` counted it. Fixed with `moments.is_heard`.

## L-2026-12-77 · Short and long: the brief swung the director twice; the scouting finds both kinds once asked to, the choice of ideas decides which survives - and an asked length must win

Same harness and copies as L-2026-12-76 (`backend/benchmarks/moments_director_lab.py`, scratch store, the owner's
ChatGPT session, text for the director). New: every idea is rendered from the chapter mixes exactly as the Creator
renders a short and published as the listening experiment `moments-director` (Studio → Research; 33 shorts, 21
minutes, 8 trials). About 18 assistant calls. The owner's verdict so far: the 11 s "große Ohren" beat (text) and a
one-minute narrated portrait of Scrooge (heard, made by v1 on the owner's request) are both what a teaser editor should
find. **Not heard yet: everything below is text and measurement.**

| Version (no request, four works) | Moments · mostly narration · ≤20 s · median | Ideas (seconds) |
|---|---|---|
| v1 (Session 34) | 15 · 3 · 1 · 0:40 | 19, 19, 20, 24, 25, 26, 35, 40, 47, 51, 51 |
| v2 (Session 35) | 22 · 2 · 12 · 0:16 | 6, 9, 11, 14, 16, 24, 28, 34, 36, 40 |
| v3, first ideas step | 26 · 10 · 7 · 0:31 | 24, 25, 35, 37, 42, 49, 51, 54, 54, 82 (one montage) |
| v3b (now in the product) | same scouting | 13, 16, 20, 24, 37, 42, 51, 54, 54, 82 |

- **What v2 lost was narration, not length as such.** Its moments were dialogue: 2 of 22 mostly narration (v1: 3 of
  15). The portrait of Scrooge and the "Türnagel" opening are narration, and a narrated passage runs 15-25 s, so a brief
  that says "a beat of 8-15 seconds beats 45 seconds that explain" cannot even express them - moments end at passage
  boundaries. v1 was not "better at long teasers" either: its ideas sat in a 19-51 s band, and the portrait came from the
  owner's request, not from its own reading (neither v1 nor v2 found it unasked).
- **The scouting step, asked for three kinds of material as equals** (moments that land at once, stretches that hold -
  narration as much as dialogue -, pieces that could become something new beside others), finds both: 7 beats and 10
  narration-led moments in four works, often the beat and the scene around it as two candidates. It re-found v1's long
  pieces ("Türnagel", the chain on the stairs) and v2's beats ("Vampires Live in Castles", "Have Some Wine").
- **The ideas step decides which survives - and swings with its wording.** v2's "lead with strength... a beat is an
  idea by itself" gave only short ideas; v3's "choose by what would hold a stranger best" gave only scenes (24-82 s; the
  5/5 beats were candidates and were passed over). What worked (v3b): short and long serve different uses; without a
  request offer the strongest idea for each use the material really serves (a story clip, a feed short, a listening
  sample, a montage), each idea says what it is for. Same scouting answers, only the ideas step changed (`--scouts`).
- **Strength is relative now** ("5: the best of this chapter, rarely more than two"). It ranks better and has a cost: the
  "große Ohren" beat became 4 next to a 73 s arc rated 5, and v3b chose the 44 s scene that contains it rather than the
  beat alone. That pair is the first listening trial.
- **An asked length must win.** v3's "length is earned" made the director answer "introduce Scrooge, 30-60 s" with a
  237 s stretch (the portrait and everything after it). The wish now says that the length decides, and an idea more
  than half again as long as asked is set aside: the same request then gave exactly v1's 58 s portrait. A use in the
  request works as intended: "a listening sample for a bookshop" gave 51-97 s of calm, characteristic passages.
- **Montages stay rare** without a request (one in four works, from the v3 ideas step); `echo` gives the ideas step what
  moments share, but whether a montage is worth more than its clips is open (trial `wl-montage`).
- **Run to run.** Two runs on one work agree on the strongest material and differ in the rest; one run per version is
  a reading, not a distribution.

**Heard (2026-12-02, the owner, all 8 trials once; verdict "inconclusive"; tendencies of one listener).**
- Length is not the axis. Long carries: the 85 s door (usable 5, pull 4), the 99 s bookshop sample (pull 4, fit 4).
  Short is usable but pulls less: 8 s (usable 5, pull 3); Alice 12 s "nice, but a bit random" (A/B: cannot judge).
  The 30 s ballroom core beat the 56 s whole. "Length is earned" stays.
- The strongest reactions are to character and mystery, not to a length: the director's one montage (pull 5, the
  highest of the test), the narrator's "Oh, er war ein wahrer Blutsauger, dieser Scrooge!" ("I stick to it at once";
  found by v1 and v3c only on the owner's request, by no version unasked), and a montage on the Marley thread.
- That Marley montage (*Scrooge und Marley, glaube ich*, scratch store sh001) was **not a director proposal**: it was
  built by script in Session 34 to test the hand path (four moments saved in one second, no run, no idea). It shows
  what a montage can be: a thread that tells nothing and makes curious, with one bed of the work's music under all of
  it and the scenes' music off. The director's montage had chosen no music, so each clip brought its own sound design
  across a 0.9 s pause: "you clearly hear it is a montage, it takes me out".
- Two trials were confounded by the material, not the brief: *Grand Slams* holds the same text twice (p001, an older
  production with "S-Bahn" and almost no sound design; p003 *Nicht stumm*, current, "Ess Bahn", music and nine
  sounds). The director read both as texts of their own: the 14 s beat came from p001 and the 44 s scene from p003, so
  "B has much more sound, it feels like the piece" is the production; the trailer's "errors" are p001's. Nothing was
  voiced again - every short is cut from existing mixes. The owner accepts older-version material.
- The trials were built around length questions; the funniest and most mysterious takes (Türnagel, Blutsauger) were in
  the experiment but in no trial - "nothing surprisingly funny or absurd" is partly the trial design.
- Afterwards, in the Creator itself, the owner found the director working "very well" and wants to validate it on
  their own works before anything changes. Open ideas, none decided: more moments and ideas to pick from, a bed under a
  montage of different places, reading only the newest production of a text twice present.

## L-2026-12-78 · Brackets in running text are four jobs, not a length: 40 in the owner's works, read by kind

Counted 2026-12-02 in the owner's store (`data/studio-creator`, running text, script labels excluded): 40 round
brackets in five works - 17 of one or two words, 16 of three to eight, 7 longer. Length does not say what a bracket
is: glosses of old and dialect words (Grimm: "Itsche (Kröte)", but also "Placken (wie man die Güter nannte)"), the
narrator's asides (Dickens: "(Scrooge hatte den Schnupfen)", "(wahrscheinlich schlechte Minister)" - three words, a
joke, not a gloss), a quoted word (Harry Potter: "(‘Shan’t!’)"), and stage directions (in scripts, already left out).
Before ADR-0020 the speech model got every prose bracket as written; six produced passages had takes made that way
(Weihnachtslied 3, Alice, Harry Potter, the Itsche).

- **Rules alone** find every bracket and read them acceptably (each kept bracket between pauses: "Itsche – Kröte –
  sitzen"), but misclassify short asides as glosses and cannot inflect an apposition ("eine Kröte", "einer Kröte").
- **The assistant** (owner's ChatGPT, text only, three Dickens passages in the dev Studio on a copy) classified all
  three as asides, including "wahrscheinlich schlechte Minister", and its readings passed the word check (kept
  words, dashes only).
- **The check is what makes the assistant safe here:** a reading may add at most three small words per gloss, never
  reword, drop or keep what should go; a failed reading falls back to the rules with the assistant's kinds. A number
  respelled in a different order ("15:12" -> "fünfzehn Uhr zwölf") does not pass and gets the rules' reading.
- **Re-interpretation would have undone an automatic reading** and outdated its takes (the test found it): a reading
  of the same words now survives a new interpretation.

- **Measured afterwards: the speech model already paused at brackets.** Cached word alignments of the owner's takes
  (Qwen; five brackets in four passages): 0.52-0.72 s of silence into a bracket, 0.24-0.54 s out of it, against a
  median gap between words of 0.06-0.08 s (90th percentile 0.38-0.62 s). ASR hears "Itsche, Kröte sitzen", "und
  war, Scrooge betrachtete sie sehr genau aus". The assumption that asides "ran on without a pause" was wrong; the
  audible problem was the gloss without its article. Dashes for asides probably sound like the bracket did, and the
  rules alone ("Itsche – Kröte –") sound like what the model already did - the gain is the assistant's apposition and
  leaving directions out (ADR-0020 addendum).

Not heard yet: whether asides between pauses and appositions sound natural in the owner's voices.

## L-2026-12-79 · Reading forms in practice: rare, mostly numbers and abbreviations, per passage - and the director's skip the cleanup

Census of the owner's store (2026-12-02, read-only): 25 of 3,677 passages have a reading form (`seg.spoken`); 24 come
from the director's `say`, 1 from the author ("S-Bahn" -> "Ess Bahn"). 16 are numbers or digit strings ("HIP 84051" ->
"Ha-I-Pe acht vier null fünf eins", "15:12" -> "fünfzehn Uhr zwölf"), 8 letter-spellings and abbreviations ("VR" ->
"Vau Er", "Mr" -> "Mister", "VII" -> "seven"), 1 punctuation only.

- **A reading decision is a property of a word in a work, stored per passage.** The director repeats a respelling per
  passage ("VR" twice); the author's one fix stayed in one passage, and the earlier production of the same text
  (*Grand Slams* p001) still says "S-Bahn".
- **Stored reading forms go to the speech model as they are.** `document.spoken` returns `seg.spoken` verbatim;
  `text.spoken_text` - which removes quote marks and lowers capitals because the model spells or shouts them - never
  runs on it. 6 of the 25 carry »«, 1 a word in capitals. Bracket readings are cleaned (`brackets.reading_form`); the
  `say` path is not. Audible effect unmeasured.
- **The `say` check is loose.** `director.close_reading` accepts a similarity ratio of 0.55: a reworded sentence can
  pass. The typed word-diff of `brackets.check` is the first strict guard on a reading form.
- **Five places compare written and spoken words, each with its own normalisation** (`text.spoken_text`,
  `director.close_reading`, `brackets.check`, `words._to_displayed`, `screen.text_error` with its number words) - one
  drift defect is known already (`words._norm` and apostrophes, L-2026-12-75).

Details and what was deliberately left alone: `docs/harvest/2026-12-02-reading-interpretation.md`.
