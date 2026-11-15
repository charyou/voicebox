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

## How to maintain this document

- **Purpose:** findings that should change future decisions, including what
  did *not* work.
- **Add** an entry when a measurement, failed experiment or external fact
  would otherwise have to be rediscovered. Use the next `L-YYYY-MM-NN` id.
- **Update** the Status line when evidence changes; never silently rewrite
  numbers — add a dated note or supersede with a new entry.
- **Not here:** decisions (ADRs), architecture (ARCHITECTURE.md), session
  narrative (HANDSOFF.md, Changelog_Fork.MD).
