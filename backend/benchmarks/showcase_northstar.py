"""Audio North-Star showcase "Achtzehn Sekunden" (session 25) - our methods vs. unmodified Qwen3-TTS 1.7B Base.

A two-minute radio play: a voice clone wakes up in a studio at night and learns that it
consists of eighteen seconds of interview. The piece is fiction; its last line says so.
Research harness only - no checkpoint and no served inference path is touched.

Two versions of the same script, cast, order, candidate count and montage:

* ``ours``   Hybrid (CustomVoice -> VoiceDesign t = 0.3) with the session 23/24 controls:
             in-context cloning, directed vectors, event prefixes (own laugh, two-codebook
             sob), delivery by example (re-voiced whispering reference), stacked references
             (the original reference followed by an expressive take of the same voice).
* ``stock``  the official ``qwen-tts`` API of the Base checkpoint: ``create_voice_clone_prompt``
             + ``generate_voice_clone`` (full in-context mode) from the same reference clips,
             text cues only (punctuation, written laughter), the same number of candidates
             per line and the same automatic selection rule.

    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar assets
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar render --version ours
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar render --version stock
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar evaluate
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar mix
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar lab
    backend\\venv-rocm714\\Scripts\\python.exe -m backend.benchmarks.showcase_northstar report

``evaluate`` ends with ``select``; run ``select`` alone after editing ``overrides.json``.

One GPU job at a time. Selection is automatic (no listening happened here); ``overrides.json``
in the run folder (``{"ours": {"L08": "<record id>"}}``) replaces a pick after listening.
"""

from __future__ import annotations

import argparse
import json

from backend.benchmarks import research_lab as lab

NAME = "ns25-showcase-20261124"
LAUGH = "x24-laughter-20261124"
WHISPER_RUN = "x23-expressive-20261123"
CAST = {
    # role: (profile prefix, label, stereo position -1..1)
    "jule": ("55837816", "Jule, Tontechnikerin (Emma)", -0.30),
    "merz": ("f58db882", "Die Stimme (Merz-Klon)", 0.12),
    "alter": ("80d8ff5a", "Erzählstimme drei (alter Mann)", 0.45),
    "jakob": ("658fcad1", "Neun Sekunden (Jakob)", -0.55),
    "ansage": ("0de64b40", "Ansage (Doku-Erzählerin)", 0.0),
}

WHISPER = "Whisper softly and secretively, very quiet and breathy."
SAD = "Speak in a sad, broken voice, slow, sobbing and close to tears."
SHOUT = "Scream at the top of your voice, extremely loud, furious and strained."
SHOUT2 = "Scream in rage at the top of your lungs: extremely loud, furious, strained, every word shouted, the voice cracking."
LAUGHING = "Start with a short laugh, then speak while laughing, amused and delighted."
JOY = "Speak with growing excitement and joy, energetic, bright and fast."
D = {
    "startled": "Startled and confused, a little faster, slightly nervous, natural conversational tone.",
    "gentle": "Speak gently and carefully, soft, warm and slow, as if breaking difficult news to someone.",
    "calm": "Speak softly, calm and compassionate, quiet and slow.",
    "moved": "Speak warmly, touched and smiling, soft and tired.",
    "amused": "Amused and smiling, dry and short.",
    "grandpa": "Speak like a kind old grandfather comforting a child: warm, slow, soft and gentle.",
    "warm": "Speak warmly and kindly, calm and gentle.",
    "chuckle": "Amused and warm, chuckling, a relaxed old storyteller, unhurried.",
    "cheeky": "Cheeky and delighted, bright and fast, laughing.",
    "puzzled": "Confused and suspicious, slower, hesitant and searching.",
    "uneasy": "Increasingly worried and unsettled: starts thoughtful and slow, ends alarmed.",
    "sniff": "Speak in a small, tearful, sniffling voice, quiet and fragile.",
    "relieved": "Relieved and amused, laughing, warm and cheerful.",
    "solemn": "Speak slowly and solemnly, quiet and moved, savouring every word.",
    "stunned": "Stunned disbelief: quiet, slow and hesitant, almost stammering, the voice rising at the end.",
}

# Asset-building texts (never part of the piece)
SHOUT_REF_TEXT = "Raus hier, sofort! Ich habe Ihnen tausendmal gesagt, dass Sie das lassen sollen!"
SHOUT2_REF_TEXT = "Das ist doch völlig inakzeptabel! Ich lasse mir das nicht länger bieten, hören Sie?!"
# takes of other voices the owner rated 5 in session 24: donors of a delivery (re-voiced with two codebooks)
CRY_DONORS = [("x24-laughter-20261124", f"laugh-cry-sob-prefix+sad-{voice}-0") for voice in ("jakob", "old", "markus")]
SCREAM_DONORS = [("x24-census-20261124", f"census-hybrid-shout-c-{take}") for take in ("markus-0", "old-0", "jakob-0")]
SOB_REF_TEXT = "Ich kann einfach nicht mehr, es ist alles zu viel. Ich habe so lange gewartet, und jetzt ist alles vorbei."
MINE_TEXTS = [
    "Das glaubst du mir nie, was heute passiert ist, er ist einfach ins Wasser gefallen!",
    "Nein, wirklich, das war das Lustigste, was ich seit Jahren gesehen habe.",
    "Und dann stand er da, mit dem Kuchen im Gesicht, und alle haben applaudiert.",
    "Ich kann nicht mehr, hört bitte auf, mir tut schon alles weh.",
]


def variant(name: str, base: str = "vec", instruct: str | None = None, prefix: str | None = None, books: int = 16,
      ref: str | None = None, steer: bool = False, prior: float = 0.0, cut: int | None = None, k: int | None = None,
      donor: str | None = None, text: str | None = None) -> dict:
    """One rendering method of a line.

    ``base``: ``vec`` (speaker vector), ``icl`` (original reference in context), ``exref`` (asset ``ref`` in context
    instead of the original), ``stack`` (original reference followed by asset ``ref``). ``prefix``: event asset replayed
    with ``books`` codebooks (``cut`` limits its frames). ``steer``: whisper direction on Talker layer 20.
    ``prior``: bonus in the selection score for methods with listening evidence. ``k``: candidates (default ``--k``).
    ``base="revoice"``: acting by demonstration - voice ``donor`` performs the line with the direction, and the
    performance is replayed with ``books`` codebooks on the row of the line's own voice (the donor's words and
    delivery, the row's speaker).
    """
    return {"name": name, "base": base, "instruct": instruct, "prefix": prefix, "books": books, "ref": ref, "steer": steer,
            "prior": prior, "cut": cut, "k": k, "donor": donor, "text": text}


def line_spec(line: str, who: str, mode: str, text: str, gap_ms: int, variants: list[dict], stock_text: str | None = None,
      short: bool = False, slow: bool = False, versions: tuple[str, ...] = ("ours", "stock"), head_line: str | None = None,
      tail_text: str | None = None) -> dict:
    """``versions``: where the line exists. ``head_line`` + ``tail_text``: when that other line is in the cut, this line's
    take loses its opening (``overrides.json`` -> ``trim``) and its caption is ``tail_text``."""
    return {"id": line, "who": who, "mode": mode, "text": text, "gap_ms": gap_ms, "variants": variants,
            "stock_text": stock_text or text, "short": short, "slow": slow, "versions": versions, "head_line": head_line,
            "tail_text": tail_text}


WHISPER_VARIANTS = lambda who: [  # noqa: E731 - a small table helper
    variant("stack_whisper", "stack", WHISPER, ref=f"whisper_{who}", prior=0.05),
    variant("exref_whisper", "exref", None, ref=f"whisper_{who}"),
    variant("vec_steer", "vec", None, steer=True),
    variant("vec_whisper", "vec", WHISPER),
]

LINES = [
    line_spec("L01", "jule", "whisper", "Drei Uhr nachts. Alle sind längst zu Hause. Nur noch ein letzter Test, dann geh ich auch. "
      "Stimmprofil laden: Merz, zwanzig Sekunden.", 900, WHISPER_VARIANTS("jule")),
    line_spec("L02", "merz", "neutral", "Guten Abend, meine Damen und Herren. Ich sage Ihnen ganz offen: Ich fühle mich ausgezeichnet.", 1100,
      [variant("icl", "icl", prior=0.1), variant("vec", "vec")], short=True),
    line_spec("L03", "jule", "whisper", "Klingt gut. Speichern, und ab ins Bett.", 450, WHISPER_VARIANTS("jule")),
    line_spec("L04", "merz", "neutral", "Moment. Moment, Moment. Wo bin ich hier eigentlich? Und warum ist es so dunkel?", 250,
      [variant("icl_puzzled", "icl", D["puzzled"], prior=0.1), variant("vec_puzzled", "vec", D["puzzled"])], short=True),
    line_spec("L05", "jule", "neutral", "Äh. Das stand jetzt aber nicht im Skript.", 500,
      [variant("vec_startled", "vec", D["startled"], prior=0.05), variant("icl", "icl")]),
    line_spec("L06", "merz", "neutral", "Ich erinnere mich an achtzehn Sekunden. Ein Interview. Eine Frau Zimmermann. Und davor? Nichts. "
      "Gar nichts!", 550, [variant("icl_uneasy", "icl", D["uneasy"], prior=0.1), variant("vec_uneasy", "vec", D["uneasy"])], short=True),
    line_spec("L07", "jule", "soft", "Du bist ein Stimmklon. Du bist ungefähr eine Minute alt.", 700,
      [variant("vec_gentle", "vec", D["gentle"], prior=0.05), variant("icl", "icl")], short=True),
    # round 3 - heard: the scream is the best take, but "he screams at once; astonishment, a stammer, then the escalation
    # would be better - maybe redo 'Eine Minute?!' as a take of its own and use the rest": the opening as its own line
    # (our version only; the stock line keeps the whole sentence), the scream take is trimmed to its rest
    line_spec("L08a", "merz", "stunned", "Eine Minute?!", 350,
      [variant("icl_stunned", "icl", D["stunned"], k=8, prior=0.05),
       variant("icl_stammer", "icl", D["stunned"], k=8, text="Eine … eine Minute?!"),
       variant("vec_stunned", "vec", D["stunned"], k=8)], short=True, versions=("ours",)),
    line_spec("L08", "merz", "shout", "Eine Minute?! Ich habe ein Land zu regieren! Ich habe Termine! Holen Sie mich sofort hier raus!", 350,
      [variant("stack_shout", "stack", SHOUT, ref="shout_merz", prior=0.05), variant("vec_shout", "vec", SHOUT), variant("icl_shout", "icl", SHOUT),
       # round 2 - heard: "louder, pleading, not really screaming": a heard scream of another voice as the example
       variant("stack_screamdonor", "stack", SHOUT, ref="shout_merz_rv", k=8),
       variant("stack_shout2", "stack", SHOUT2, ref="shout2_merz", k=8),
       variant("stack_shout_hard", "stack", SHOUT2, ref="shout_merz", k=8),
       # heard: the re-voiced scream reference itself is unstable from its second sentence on - cleaner examples
       variant("stack_screamhead", "stack", SHOUT, ref="shout_merz_rv_head", k=8),
       variant("stack_screamjakob", "stack", SHOUT, ref="shout_merz_rv_jakob", k=8),
       # heard: "the scream itself is very convincing" (the re-voiced clip) - so the donor screams this line itself
       variant("revoice_markus_b2", "revoice", SHOUT, donor="markus", books=2, k=12),
       variant("revoice_markus_b3", "revoice", SHOUT, donor="markus", books=3, k=12)],
      short=True, head_line="L08a", tail_text="Ich habe ein Land zu regieren! Ich habe Termine! Holen Sie mich sofort hier raus!"),
    line_spec("L09", "jule", "soft", "Das bist nicht du. Das ist der andere. Der echte.", 800,
      [variant("vec_calm", "vec", D["calm"], prior=0.05), variant("icl", "icl")], short=True),
    line_spec("L10", "merz", "sob", "Dann habe ich ja nie irgendetwas gesagt. Kein einziges Wort war von mir. Ich bin nur ein Echo.", 900,
      [variant("stack_sob2", "stack", SAD, prefix="sob", books=2, ref="sob_merz", prior=0.05),
       variant("vec_sob2", "vec", SAD, prefix="sob", books=2), variant("vec_sob16", "vec", SAD, prefix="sob", books=16),
       variant("icl_sob2", "icl", SAD, prefix="sob", books=2),
       # round 2 - heard: the chosen take was defective, the two-codebook sob "not as good as the crying we had":
       # back to the recipe that was heard (full replay on a vector row) and crying by example
       variant("vec_sob16_r2", "vec", SAD, prefix="sob", books=16, k=8, prior=0.1),
       variant("vec_sob4", "vec", SAD, prefix="sob", books=4, k=8),
       variant("stackcry_sob16", "stack", SAD, prefix="sob", books=16, ref="cry_merz_rv", k=8),
       variant("stackcry", "stack", SAD, ref="cry_merz_rv", k=8),
       variant("stackown_sob16", "stack", SAD, prefix="sob", books=16, ref="cry16_merz", k=8),
       # acting by demonstration: Jakob cries this line by the heard recipe, the performance is re-voiced as the clone
       variant("revoice_jakob_b2", "revoice", SAD, prefix="sob", donor="jakob", books=2, k=12),
       variant("revoice_jakob_b3", "revoice", SAD, prefix="sob", donor="jakob", books=3, k=12)], short=True),
    line_spec("L11", "alter", "soft", "Na, na. Nicht weinen, Junge. Wir sind doch auch noch da.", 650,
      [variant("vec_grandpa", "vec", D["grandpa"], prior=0.05), variant("icl", "icl"), variant("vec_warm", "vec", D["warm"]),
       variant("icl_grandpa", "icl", D["grandpa"])]),
    line_spec("L12", "merz", "sniff", "Wer ist das?", 500,
      [variant("stack_sniff", "stack", D["sniff"], ref="sob_merz", prior=0.05), variant("vec_sniff", "vec", D["sniff"]),
       variant("icl_sniff", "icl", D["sniff"])]),
    line_spec("L13", "alter", "laugh", "Erzählstimme drei, aus dem Archiv. Ich bin seit Dienstag hier. Und glaub mir: Achtzehn Sekunden, "
      "das ist mehr, als die meisten von uns haben.", 350,
      [variant("vec_ownlaugh", "vec", D["chuckle"], prefix="laugh_alter", cut=20, prior=0.05),
       variant("vec_ownlaugh_long", "vec", D["chuckle"], prefix="laugh_alter")],
      stock_text="Hahaha! Erzählstimme drei, aus dem Archiv. Ich bin seit Dienstag hier. Und glaub mir: Achtzehn Sekunden, "
                 "das ist mehr, als die meisten von uns haben."),
    line_spec("L14", "jakob", "laugh", "Ich hab nur neun!", 200,
      [variant("vec_giggle", "vec", D["cheeky"], prefix="laugh_jakob", prior=0.05),
       variant("vec_ownlaugh", "vec", D["cheeky"], prefix="laugh_jakob_long", cut=16)],
      stock_text="Hihihi! Ich hab nur neun!"),
    line_spec("L15", "merz", "laugh", "Neun Sekunden! Und er lacht. Also gut. Dann fange ich eben jetzt an.", 400,
      [variant("icl_ownlaugh", "icl", D["relieved"], prefix="laugh_merz", prior=0.05),
       variant("vec_ownlaugh", "vec", D["relieved"], prefix="laugh_merz"),
       variant("icl_donorlaugh2", "icl", D["relieved"], prefix="laugh_donor", books=2),
       variant("vec_donorlaugh2", "vec", D["relieved"], prefix="laugh_donor", books=2),
       # round 2 - heard: "super", but the first words after the laugh are not him: more candidates, picked by the
       # identity of the two seconds after the laugh
       variant("icl_ownlaugh_r2", "icl", D["relieved"], prefix="laugh_merz", k=12, prior=0.05)]),
    # stock round 2: the written "Hahaha!" take was heard as "terrible and broken" - a careful stock production drops it
    line_spec("L16", "merz", "soft", "Mein erster eigener Satz: Ich bin gern hier.", 700,
      [variant("icl_solemn", "icl", D["solemn"], prior=0.1), variant("vec_solemn", "vec", D["solemn"])], slow=True),
    line_spec("L17", "jule", "soft", "Wisst ihr was? Ich lass euch heute Nacht einfach an. Gute Nacht.", 900,
      [variant("vec_moved", "vec", D["moved"], prior=0.05), variant("vec_moved_laugh", "vec", D["moved"], prefix="laugh_jule"), variant("icl", "icl")]),
    line_spec("L18", "merz", "whisper", "Gute Nacht, Frau Zimmermann.", 800, WHISPER_VARIANTS("merz"), short=True),
    line_spec("L19", "jule", "neutral", "Ich heiße Jule.", 600, [variant("vec_amused", "vec", D["amused"], prior=0.05), variant("icl", "icl")], short=True),
    line_spec("L20", "merz", "whisper", "Ich weiß. Aber ich kenne nur den einen Namen.", 550, WHISPER_VARIANTS("merz"), short=True),
    line_spec("L21", "ansage", "neutral", "Alle Stimmen in diesem Stück sind künstlich erzeugt. Der echte Friedrich Merz hat davon kein "
      "einziges Wort gesagt.", 2200, [variant("icl", "icl", prior=0.1), variant("vec", "vec")], short=True),
]
BY_ID = {line["id"]: line for line in LINES}
MASTER_DB = 4.0  # the whole piece, both versions
VOICED_WHISPER_DB = -27.0
CUT_FROM_FULL = ("L03",)  # rendered and kept in the take pool, left out of the montage to stay near two minutes
SHORT_SKIP = ("L04",)
LEVEL_DB = {"stunned": -24.0, "neutral": -23.0, "soft": -25.0, "whisper": -30.0, "shout": -19.5, "sob": -24.0, "sniff": -26.5, "laugh": -23.0}


# ── assets ──────────────────────────────────────────────────────────────────


def _onset(wav, sr):
    from backend.benchmarks.laugh_probe import onset_bursts

    return onset_bursts(wav, sr)


def assets(args) -> None:
    """Vectors and reference codes of the cast, event prefixes and expressive references (Hybrid)."""
    lab.setup()
    import soundfile as sf
    import torch

    from backend.benchmarks.expressive_clone_probe import resolve_references
    from backend.benchmarks.laugh_probe import cut_prefix

    run = lab.Run(args.name, seed=args.seed)
    scorer, asr = lab.Scorer(), lab.Asr()
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    path = run.dir / "assets.pt"
    store = torch.load(path) if path.exists() else {"cast": {}, "events": {}, "refs": {}, "log": []}
    (run.dir / "refs").mkdir(exist_ok=True)

    refs = resolve_references(lab.SERVER, [CAST[who][0] for who in CAST])
    for who, ref in zip(CAST, refs, strict=True):
        if who in store["cast"]:
            continue
        wav, sr = sf.read(str(ref.audio), dtype="float32")
        if wav.ndim > 1:
            wav = wav.mean(axis=1)
        sf.write(str(run.dir / "refs" / f"{who}.wav"), wav, sr)
        store["cast"][who] = {"vector": scorer.embed((wav, sr)).cpu(), "ref_code": lab.encode_reference(wrapper, ref.audio).cpu(),
                              "ref_text": ref.transcript, "profile": ref.key, "name": ref.name, "ref_s": round(len(wav) / sr, 2)}
        print(f"cast {who}: {ref.name} ({len(wav) / sr:.1f} s reference)", flush=True)
    cast = store["cast"]

    def note(**entry):
        store["log"].append(entry)
        print("asset", json.dumps(entry, ensure_ascii=False), flush=True)

    # 1) events that exist already (session 24): the sob, own-voice laughs of the designed voices
    laugh = lab.RESULTS / LAUGH
    for key, file in (("sob", "prefix-sob"), ("laugh_alter", "prefix-own-old"), ("laugh_jakob", "prefix-giggle"),
                      ("laugh_jakob_long", "prefix-own-jakob"), ("laugh_jule", "prefix-own-emma"), ("laugh_donor", "prefix-laugh")):
        if key not in store["events"]:
            item = torch.load(laugh / f"{file}.pt")
            store["events"][key] = {"codes": item["codes"].long(), "source": f"{LAUGH}/{file}.pt ({item['source']})"}

    def render(rows, seed, control=None, ref_codes=None, non_streaming=True):
        result = lab.generate(wrapper, rows, seed=seed, control=control, non_streaming=non_streaming)
        wavs, sr = lab.decode(wrapper, result["codes"], ref_codes)
        return result["codes"], wavs, sr

    merz = cast["merz"]["vector"]
    # 2) the clone's own laugh: mined from its own takes with the laughing direction (onset screen, session 24)
    if "laugh_merz" not in store["events"]:
        hits = []
        for attempt in range(args.attempts):
            rows = [{"text": MINE_TEXTS[i % len(MINE_TEXTS)], "vector": merz, "instruct": LAUGHING} for i in range(16)]
            codes, wavs, sr = render(rows, args.seed + 7919 * (attempt + 1))
            for index, (wav, code) in enumerate(zip(wavs, codes, strict=True)):
                screen = _onset(wav, sr)
                frames = round(screen.get("speech_start_s", 0) / 0.08) - 1
                if screen.get("onset_event") and 5 <= frames <= 30:
                    text = asr.transcribe(wav, sr)
                    hits.append({"bursts": screen["onset_bursts"], "frames": frames, "wer": lab.wer(rows[index]["text"], text),
                                 "codes": cut_prefix(code.long(), screen["speech_start_s"]).cpu(), "wav": wav, "sr": sr,
                                 "identity": scorer.similarity(scorer.embed((wav, sr)), merz), "attempt": attempt, "index": index})
            print(f"mine merz laugh attempt {attempt}: {len(hits)} onset events so far", flush=True)
            if len(hits) >= 3:
                break
        hits.sort(key=lambda h: (h["wer"] > 0.2, -h["bursts"], -h["identity"]))
        for rank, hit in enumerate(hits[:3]):
            sf.write(str(run.dir / "refs" / f"mined-laugh-merz-{rank}.wav"), hit["wav"], hit["sr"])
        if hits:
            best = hits[0]
            store["events"]["laugh_merz"] = {"codes": best["codes"], "source": f"mined: own take, attempt {best['attempt']} row {best['index']}"}
            note(asset="laugh_merz", frames=int(best["codes"].shape[0]), bursts=best["bursts"], wer=best["wer"], identity=best["identity"],
                 candidates=len(hits), takes=16 * (hits[-1]["attempt"] + 1 if hits else args.attempts))
        else:
            note(asset="laugh_merz", found=False, takes=16 * args.attempts)

    # 3) expressive references of the clone itself for stacked contexts: shouting and sobbing takes (vector rows)
    def expressive_ref(key, text, instruct, control, score, takes=8):
        if key in store["refs"]:
            return
        rows = [{"text": text, "vector": merz, "instruct": instruct} for _ in range(takes)]
        codes, wavs, sr = render(rows, args.seed + 13, control=control(takes) if control else None)
        scored = []
        for code, wav in zip(codes, wavs, strict=True):
            hyp = asr.transcribe(wav, sr)
            info = {**lab.prosody(wav, sr), **_onset(wav, sr), "wer": lab.wer(text, hyp),
                    "identity": scorer.similarity(scorer.embed((wav, sr)), merz), "duration_s": round(len(wav) / sr, 2)}
            scored.append((score(info), info, code, wav))
        scored.sort(key=lambda item: item[0])
        _, info, code, wav = scored[0]
        sf.write(str(run.dir / "refs" / f"{key}.wav"), wav, sr)
        store["refs"][key] = {"codes": code.long().cpu(), "text": text, "source": f"own take, vector + direction, best of {takes}"}
        note(asset=key, **{k: info.get(k) for k in ("wer", "identity", "f0_median", "rms_db_mean", "duration_s", "onset_event")},
             f0_all=[item[1].get("f0_median") for item in scored])

    expressive_ref("shout_merz", SHOUT_REF_TEXT, SHOUT, None,
                   lambda m: (m["wer"] > 0.1, -(m.get("f0_median") or 0)))
    sob = store["events"]["sob"]["codes"].to("cuda")
    expressive_ref("sob_merz", SOB_REF_TEXT, SAD, lambda n: lab.Control(prefix=[sob] * n, prefix_books=2),
                   lambda m: (m["wer"] > 0.1, not m.get("onset_event"), -m["identity"]))

    # 3b) round 2: heard-good crying and screaming takes of other voices, re-voiced as the clone (two codebooks)
    def donor_ref(key, donors, score, head: tuple[str, float, float] | None = None):
        """``head = (text, from_s, to_s)``: keep only the first sentence of the re-voiced clip, cut at the quietest
        frame in that span (heard 2026-11-24: the re-voiced scream is expressive but breaks from its second sentence
        on - whole utterances do not survive re-voicing intact)."""
        if key in store["refs"] and not (head and int(store["refs"][key]["codes"].shape[0]) < 20):  # a first cut was too short
            return
        found = []
        for run_name, record_id in donors:
            records = json.loads((lab.RESULTS / run_name / "records.json").read_text(encoding="utf-8"))
            record = next(r for r in records if r["id"] == record_id)
            codes = lab.encode_reference(wrapper, lab.RESULTS / run_name / record["wav"]).long().to("cuda")
            result = lab.generate(wrapper, [{"text": record["text"], "vector": merz}], seed=args.seed,
                                  control=lab.Control(prefix=[codes], prefix_books=2), cap=int(codes.shape[0]))
            converted = result["codes"][0][: int(codes.shape[0])]
            wav = lab.decode(wrapper, [converted])[0][0]
            sr = 24000
            text = record["text"]
            if head:
                import numpy as np

                hop = len(wav) / int(converted.shape[0])
                low, high = int(head[1] * lab.FRAME_HZ), int(head[2] * lab.FRAME_HZ)
                level = [float(np.mean(np.square(wav[int(i * hop) : int((i + 1) * hop)]))) for i in range(low, high)]
                at = low + int(np.argmin(level))
                converted, text = converted[:at], head[0]
                wav = lab.decode(wrapper, [converted])[0][0]
            info = {**lab.prosody(wav, sr), "wer": lab.wer(text, asr.transcribe(wav, sr)),
                    "identity": scorer.similarity(scorer.embed((wav, sr)), merz), "donor": record_id, "frames": int(converted.shape[0])}
            found.append((score(info), info, converted, wav, text))
        found.sort(key=lambda item: item[0])
        _, info, code, wav, text = found[0]
        sf.write(str(run.dir / "refs" / f"{key}.wav"), wav, 24000)
        store["refs"][key] = {"codes": code.long().cpu(), "text": text, "source": f"{info['donor']} (rated 5 by the owner), re-voiced with two codebooks"}
        note(asset=key, **{k: info.get(k) for k in ("donor", "wer", "identity", "f0_median", "rms_db_mean", "voiced_ratio")},
             all=[(item[1]["donor"], item[1]["wer"], item[1].get("f0_median"), item[1]["identity"]) for item in found])

    donor_ref("cry_merz_rv", CRY_DONORS, lambda m: (m["wer"] > 0.3, m["wer"] - m["identity"]))
    donor_ref("shout_merz_rv", SCREAM_DONORS, lambda m: (m["wer"] > 0.3, -(m.get("f0_median") or 0) / 300 + m["wer"]))
    donor_ref("shout_merz_rv_head", SCREAM_DONORS[:1], lambda m: 0, head=("Raus hier, sofort!", 1.8, 2.6))
    donor_ref("shout_merz_rv_jakob", SCREAM_DONORS[2:], lambda m: 0)
    # a second own shouting take: two examples in the stacked context instead of one
    expressive_ref("shout_b_merz", SHOUT2_REF_TEXT, SHOUT2, None, lambda m: (m["wer"] > 0.1, m["identity"] < 0.4, -(m.get("f0_median") or 0)))
    if "shout2_merz" not in store["refs"] and "shout_b_merz" in store["refs"]:
        a, b = store["refs"]["shout_merz"], store["refs"]["shout_b_merz"]
        store["refs"]["shout2_merz"] = {"codes": torch.cat([a["codes"], b["codes"]]), "text": a["text"] + " " + b["text"],
                                        "source": "two own shouting takes (vector + direction) in a row"}
    # the clone's own crying take by the heard recipe (full replay of the sob, vector row, sad direction)
    expressive_ref("cry16_merz", SOB_REF_TEXT, SAD, lambda n: lab.Control(prefix=[sob] * n, prefix_books=16),
                   lambda m: (m["wer"] > 0.1, not m.get("onset_event"), (m.get("speech_start_s") or 9) > 2.0,
                              abs((m.get("f0_median") or 0) - 230.0)))

    # 4) whispering references in the row's own voice: whispering takes of other voices, re-voiced with two codebooks (B1)
    pairs = [p for p in torch.load(lab.RESULTS / WHISPER_RUN / "pairs-whisper-self.pt") if p["selected"]]
    for who in ("jule", "merz"):
        key = f"whisper_{who}"
        if key in store["refs"]:
            continue
        vector, best = cast[who]["vector"], []
        for start in range(0, len(pairs), 6):
            donors = pairs[start : start + 6]
            rows = [{"text": d["text"], "vector": vector} for d in donors]
            control = lab.Control(prefix=[d["expressive"].long().to("cuda") for d in donors], prefix_books=2)
            result = lab.generate(wrapper, rows, seed=args.seed, control=control, cap=max(int(d["expressive"].shape[0]) for d in donors))
            converted = [c[: int(d["expressive"].shape[0])] for c, d in zip(result["codes"], donors, strict=True)]
            wavs, sr = lab.decode(wrapper, converted)
            for d, code, wav in zip(donors, converted, wavs, strict=True):
                info = lab.prosody(wav, sr)
                hyp = asr.transcribe(wav, sr)
                best.append({"voiced": info.get("voiced_ratio", 1.0), "wer": lab.wer(d["text"], hyp), "codes": code.long().cpu(),
                             "text": d["text"], "donor": d["voice"], "wav": wav, "sr": sr, "rms": info.get("rms_db_mean")})
        best.sort(key=lambda b: (b["voiced"] >= 0.3, b["wer"] > 0.35, b["voiced"] + b["wer"]))
        pick = best[0]
        sf.write(str(run.dir / "refs" / f"{key}.wav"), pick["wav"], pick["sr"])
        store["refs"][key] = {"codes": pick["codes"], "text": pick["text"],
                              "source": f"whispering take of {pick['donor']} ({WHISPER_RUN}), re-voiced with two codebooks"}
        note(asset=key, donor=pick["donor"], voiced=pick["voiced"], wer=pick["wer"], rms_db=pick["rms"], donors=len(best),
             voiceless=sum(b["voiced"] < 0.3 for b in best))

    torch.save(store, path)
    (run.dir / "assets.json").write_text(json.dumps({
        "cast": {who: {k: v for k, v in item.items() if k in ("profile", "name", "ref_text", "ref_s")} for who, item in cast.items()},
        "events": {k: {"frames": int(v["codes"].shape[0]), "source": v["source"]} for k, v in store["events"].items()},
        "refs": {k: {"frames": int(v["codes"].shape[0]), "text": v["text"], "source": v["source"]} for k, v in store["refs"].items()},
        "log": store["log"]}, indent=1, ensure_ascii=False), encoding="utf-8")
    print("assets:", sorted(store["events"]), sorted(store["refs"]), flush=True)


# ── rendering ───────────────────────────────────────────────────────────────


def render_ours(args, run, store) -> None:
    import torch

    from backend.benchmarks import research_train as rt

    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    whisper_direction = torch.load(lab.RESULTS / WHISPER_RUN / "steer-whisper-self-window.pt")["directions"]
    done = {r["variant"] for r in run.records if r["experiment"] == "ours"}
    cast, events, refs = store["cast"], store["events"], store["refs"]
    for index, line in enumerate(LINES):
        if args.lines and line["id"] not in args.lines:
            continue
        person = cast[line["who"]]
        for v_index, variant in enumerate(line["variants"]):
            tag = f"{line['id']}-{variant['name']}"
            if args.only and variant["name"] not in args.only:
                continue
            if tag in done and not (args.redo or args.only):
                continue
            if (variant["prefix"] and variant["prefix"] not in events) or (variant["ref"] and variant["ref"] not in refs):
                print(f"skip {tag}: asset missing", flush=True)
                continue
            k = variant.get("k") or args.k
            if variant["base"] == "revoice":
                _revoice(args, run, wrapper, line, variant, tag, k, index, person, events)
                continue
            spoken = variant.get("text") or line["text"]
            row = {"text": spoken, "vector": person["vector"], "instruct": variant["instruct"]}
            ref_code = None
            if variant["base"] == "icl":
                ref_code, row["ref_text"] = person["ref_code"].to("cuda"), person["ref_text"]
            elif variant["base"] == "exref":
                ref_code, row["ref_text"] = refs[variant["ref"]]["codes"].to("cuda"), refs[variant["ref"]]["text"]
            elif variant["base"] == "stack":
                extra = refs[variant["ref"]]
                ref_code = torch.cat([person["ref_code"].to("cuda"), extra["codes"].to("cuda")])
                row["ref_text"] = person["ref_text"].strip() + " " + extra["text"]
            if ref_code is not None:
                row["ref_code"] = ref_code
            control = None
            if variant["prefix"]:
                prefix = events[variant["prefix"]]["codes"].to("cuda")
                if variant["cut"]:
                    prefix = prefix[: variant["cut"]]
                control = lab.Control(prefix=[prefix] * k, prefix_books=variant["books"])
            context = rt.steering(wrapper, {20: whisper_direction[20]}, alpha=1.0, decay=0.99) if variant["steer"] else None
            seed = args.seed + 1009 * index + 101 * v_index
            rows = [dict(row) for _ in range(k)]
            if context is not None:
                with context:
                    result = lab.generate(wrapper, rows, seed=seed, control=control, non_streaming=ref_code is None)
            else:
                result = lab.generate(wrapper, rows, seed=seed, control=control, non_streaming=ref_code is None)
            wavs, sr = lab.decode(wrapper, result["codes"], [ref_code] * k if ref_code is not None else None)
            for take, (wav, codes) in enumerate(zip(wavs, result["codes"], strict=True)):
                record = run.add("ours", tag, line["who"], wav, sr, text=spoken, instruct=variant["instruct"], take=take,
                                 line=line["id"], mode=line["mode"], method=variant["name"], base=variant["base"], prefix=variant["prefix"],
                                 prefix_books=variant["books"] if variant["prefix"] else None, ref_asset=variant["ref"],
                                 steer=variant["steer"], prior=variant["prior"], seed=seed, identity_ref=line["who"],
                                 prefix_frames=int(control.prefix[0].shape[0]) if control else 0, engine="hybrid t=0.3",
                                 ms_per_frame=round(result["ms_per_frame"], 1))
                torch.save(codes.to(torch.int16).cpu(), run.dir / "wav" / f"{record['id']}.codes.pt")
            run.save()
            print(f"ours/{tag}: {result['wall_s']:.1f}s, frames {result['frames']}", flush=True)


DONOR_VECTORS = {"markus": ("x24-laughter-20261124", "markus"), "jakob": ("x24-laughter-20261124", "jakob"),
                 "old": ("x24-laughter-20261124", "old")}


def _revoice(args, run, wrapper, line, variant, tag, k, index, person, events) -> None:
    """Acting by demonstration: the donor voice performs the line, the performance is replayed on the row's voice."""
    import soundfile as sf
    import torch

    run_name, key = DONOR_VECTORS[variant["donor"]]
    donor_vector = torch.load(lab.RESULTS / run_name / "reference_vectors.pt")[key]
    seed = args.seed + 1009 * index + 7  # the same donor performances for every codebook count of this line
    control = lab.Control(prefix=[events[variant["prefix"]]["codes"].to("cuda")] * k) if variant["prefix"] else None  # the donor's own event, full replay
    donor = lab.generate(wrapper, [{"text": line["text"], "vector": donor_vector, "instruct": variant["instruct"]} for _ in range(k)], seed=seed,
                         control=control)
    donor_wavs, sr = lab.decode(wrapper, donor["codes"])
    (run.dir / "donors").mkdir(exist_ok=True)
    for take, wav in enumerate(donor_wavs):
        sf.write(str(run.dir / "donors" / f"{line['id']}-{variant['donor']}-{take}.wav"), wav, sr)
    prefixes = [codes.long() for codes in donor["codes"]]
    rows = [{"text": line["text"], "vector": person["vector"]} for _ in range(k)]
    result = lab.generate(wrapper, rows, seed=seed + 1, control=lab.Control(prefix=prefixes, prefix_books=variant["books"]),
                          cap=max(int(p.shape[0]) for p in prefixes))
    codes = [c[: int(p.shape[0])] for c, p in zip(result["codes"], prefixes, strict=True)]
    wavs, sr = lab.decode(wrapper, codes)
    for take, (wav, code) in enumerate(zip(wavs, codes, strict=True)):
        record = run.add("ours", tag, line["who"], wav, sr, text=line["text"], instruct=variant["instruct"], take=take, line=line["id"],
                         mode=line["mode"], method=variant["name"], base="revoice", prefix=None, prefix_books=None, ref_asset=None,
                         steer=False, prior=variant["prior"], seed=seed, identity_ref=line["who"],
                         prefix_frames=int(events[variant["prefix"]]["codes"].shape[0]) if variant["prefix"] else 0, donor_event=variant["prefix"],
                         revoiced_books=variant["books"], donor=variant["donor"], donor_wav=f"donors/{line['id']}-{variant['donor']}-{take}.wav",
                         engine="hybrid t=0.3")
        torch.save(code.to(torch.int16).cpu(), run.dir / "wav" / f"{record['id']}.codes.pt")
    run.save()
    print(f"ours/{tag}: donor {donor['wall_s']:.1f}s + re-voice {result['wall_s']:.1f}s, frames {[int(c.shape[0]) for c in codes]}", flush=True)


def render_stock(args, run, store) -> None:
    """Unmodified Base through the official API: full in-context cloning from the same reference clips."""
    import numpy as np
    import soundfile as sf
    import torch

    from backend.backends.pytorch_backend import qwen_frame_budget

    wrapper = lab.load("base")
    done = {r["variant"] for r in run.records if r["experiment"] == "stock"}
    prompts = {}
    for who, person in store["cast"].items():
        wav, sr = sf.read(str(run.dir / "refs" / f"{who}.wav"), dtype="float32")
        prompts[who] = wrapper.create_voice_clone_prompt(ref_audio=(np.asarray(wav), sr), ref_text=person["ref_text"])[0]
    for index, line in enumerate(LINES):
        if args.lines and line["id"] not in args.lines:
            continue
        if "stock" not in line["versions"]:
            continue
        tag = f"{line['id']}-base_icl"
        if tag in done and not args.redo:
            continue
        seed = args.seed + 1009 * index
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        text = line["stock_text"]
        k = sum(v.get("k") or args.k for v in line["variants"])  # as many candidates as the other version gets over all its methods
        wavs = []
        for start in range(0, k, 16):
            n = min(16, k - start)
            part, sr = wrapper.generate_voice_clone(text=[text] * n, language=["German"] * n, voice_clone_prompt=[prompts[line["who"]]] * n,
                                                    max_new_tokens=qwen_frame_budget([text]))
            wavs.extend(part)
        for take, wav in enumerate(wavs):
            run.add("stock", tag, line["who"], wav, sr, text=text, take=take, line=line["id"], mode=line["mode"],
                    method="base_icl", base="icl", prior=0.0, seed=seed, identity_ref=line["who"], script_text=line["text"],
                    engine="Qwen3-TTS-12Hz-1.7B-Base, qwen-tts generate_voice_clone (official defaults)")
        run.save()
        print(f"stock/{tag}: {len(wavs)} takes", flush=True)


def render(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed, k=args.k)
    store = torch.load(run.dir / "assets.pt")
    (render_ours if args.version == "ours" else render_stock)(args, run, store)


# ── evaluation and selection ────────────────────────────────────────────────


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    store = torch.load(run.dir / "assets.pt")
    vectors = {who: item["vector"] for who, item in store["cast"].items()}
    scorer = lab.Scorer()
    lab.evaluate_run(run, scorer=scorer, reference_vectors=vectors)
    for row in run.records:
        if "onset_event" not in row or "max_gap_s" not in row:
            wav, sr = run.audio(row)
            row.update(_onset(wav, sr))
            row.update(_defects(wav, sr, row.get("prefix_frames") or 0))
            if row.get("prefix_frames"):  # is the speech after the event still the speaker? (heard: "the first words are not him")
                start = int(row["prefix_frames"] / lab.FRAME_HZ * sr)
                for name, seconds in (("identity_after", 6.0), ("identity_first", 2.0)):
                    piece = wav[start : start + int(seconds * sr)]
                    if len(piece) > sr:
                        row[name] = scorer.similarity(scorer.embed((piece, sr)), vectors[row["voice"]])
        if row.get("asr") is not None:
            # a laugh or sob may be transcribed ("Haha"), and the stock text spells its laugh: neither is a word error
            script = row.get("script_text") or row["text"]
            row.setdefault("wer_raw", row["wer"])
            spoken = _numbers_as_words(row["asr"])
            row["wer"] = min(lab.wer(row["text"], spoken), lab.wer(script, spoken), lab.wer(script, _without_interjections(spoken, script)))
    run.save()
    select(args)


def _defects(wav, sr: int, prefix_frames: int) -> dict:
    """Defects the first round's rule could not see (the owner heard one): speech that does not start after the event,
    and a hole in the middle of a take. Levels per 80 ms frame relative to the loud parts of the take."""
    import numpy as np

    y = np.asarray(wav, dtype=np.float32)
    hop = int(sr * 0.08)
    n = len(y) // hop
    if n < 8:
        return {"speech_delay_s": 0.0, "max_gap_s": 0.0}
    level = 20 * np.log10(np.sqrt(np.mean(y[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    level -= np.percentile(level, 95)
    loud = level > -15
    start = next((k for k in range(prefix_frames, n - 6) if loud[k : k + 6].sum() >= 5), n)
    quiet = level < -30
    gap = longest = 0
    last = max(k for k in range(n) if level[k] > -25) if (level > -25).any() else n
    for k in range(min(start, n), last):
        gap = gap + 1 if quiet[k] else 0
        longest = max(longest, gap)
    return {"speech_delay_s": round((start - prefix_frames) * 0.08, 2), "max_gap_s": round(longest * 0.08, 2)}


NUMBERS = {"1": "eine", "3": "drei", "9": "neun", "18": "achtzehn", "20": "zwanzig"}


def _numbers_as_words(hypothesis: str) -> str:
    import re

    return re.sub(r"\d+", lambda match: NUMBERS.get(match.group(0), match.group(0)), hypothesis)


def _without_interjections(hypothesis: str, reference: str) -> str:
    import re

    known = {word.strip(".,!?:;").lower() for word in reference.split()}
    keep = []
    for word in hypothesis.split():
        bare = word.strip(".,!?:;…-").lower()
        if bare not in known and re.fullmatch(r"(h[aeiouä]+)+h?|[aeoiuä]+h+|hm+|mhm+|ach|oh|puh|pff+", bare):
            continue
        keep.append(word)
    return " ".join(keep)


def _score(row: dict, neutral: dict) -> tuple[bool, float]:
    """(passes the gate, score - lower is better). The same rule for both versions.

    Gate: complete text, no runaway, not another voice (voiced modes), speech starts after a forced event, no hole
    in the take, no doubled pitch under crying. Score: what the line needs - a voiceless whisper at a usable level
    and pace, a raised and strained voice that is still the speaker, the forced event audible and the speech after it
    still the speaker - plus the encoder identity, a neutral-speech measure that is only a tie-breaker for strong
    deliveries. Round 2 (after listening): the reward for slow crying is gone - it had picked a take with four
    seconds of noise between the sob and the sentence.
    """
    mode, wer = row["mode"], row.get("wer", 1.0)
    cps = row.get("chars_per_s", 12.0)
    identity = row.get("identity") or 0.0
    f0, neutral_f0 = row.get("f0_median") or 0.0, neutral.get("f0")
    limit = 0.34 if mode == "whisper" else (0.0 if len(row["text"]) < 20 else 0.12)
    ok = not row.get("runaway") and wer <= limit and cps >= 3.5 and (mode in ("whisper", "sob") or identity >= 0.2)
    # a pause is not a defect (the laugh take heard as "super" pauses 1.5 s, a solemn line wants one): only a long hole
    # fails. The delay rule is for forced events only - a line that opens with "Moment." or "Äh." starts late by design.
    ok = ok and (row.get("max_gap_s") or 0.0) <= 2.0
    if row.get("prefix_frames"):
        ok = ok and (row.get("speech_delay_s") or 0.0) <= 0.9
    score = 2.0 * wer - row.get("prior", 0.0)
    if mode == "whisper":
        voiced = row.get("voiced_ratio")
        voiced = 1.0 if voiced is None else voiced
        if voiced < 0.45:  # a whisper by the listening-checked criterion (0.3; one accepted take had 0.43)
            score += voiced + 0.03 * max(0.0, 10.0 - cps) + 0.02 * max(0.0, -42.0 - (row.get("rms_db_mean") or -42.0))
        else:  # no whisper: do not chase low voicing into degraded takes, prefer the take that is the speaker
            score += 1.0 - identity
    elif mode == "shout":
        strength = min(f0 / neutral_f0, 1.7) if neutral_f0 else min(f0 / 150.0, 1.7)
        if neutral.get("centroid") and row.get("centroid_hz"):  # vocal effort: a strained voice is brighter, not only higher
            strength += min(row["centroid_hz"] / neutral["centroid"], 1.35)
        ok = ok and identity >= 0.45  # heard: the clone has to stay recognisable while shouting
        score += -1.5 * strength - 1.5 * identity  # beyond a clear shout, more pitch buys nothing; the speaker does
    elif mode in ("sob", "laugh"):
        if row.get("prefix") and not row.get("onset_event"):
            score += 0.5  # the forced event is not audible as an onset
        after = row.get("identity_first" if mode == "laugh" else "identity_after")
        score += -0.6 * (after if after is not None else identity)
        if mode == "sob":
            if neutral_f0:
                ok = ok and f0 <= 2.3 * neutral_f0  # a doubled pitch is not this speaker crying
            # heard: the two-codebook sob is "not as good as the crying we had" (full replay + sad direction), and a
            # take without any forced sob is unproven - both rank behind the heard recipe and its descendants
            books = row.get("prefix_books") if row.get("prefix") else (16 if row.get("donor_event") else None)
            score += 0.6 if books is not None and books < 16 else (0.3 if books is None else 0.0)
    elif mode == "sniff":
        score += -0.4 * identity + 0.01 * ((row.get("rms_db_mean") or -25.0) + 25.0) + 0.05 * max(0.0, 6.0 - cps)
    else:
        score += -identity + 0.05 * max(0.0, 6.0 - cps)
    if BY_ID[row["line"]].get("slow"):
        score += 0.04 * cps  # slower is closer to what the script asks for
    return ok, round(score, 3)


def select(args) -> None:
    run = lab.Run(args.name)
    overrides_path = run.dir / "overrides.json"
    overrides = json.loads(overrides_path.read_text(encoding="utf-8")) if overrides_path.exists() else {}
    selection: dict[str, dict] = {}
    for version in ("ours", "stock"):
        rows = [r for r in run.records if r["experiment"] == version and "wer" in r]
        if not rows:
            continue
        neutral: dict[str, dict] = {}
        for who in CAST:
            calm = [r for r in rows if r["voice"] == who and r["mode"] == "neutral"]
            neutral[who] = {"f0": lab.median([r.get("f0_median") for r in calm]), "centroid": lab.median([r.get("centroid_hz") for r in calm])}
        picks = {}
        for line in LINES:
            candidates = [r for r in rows if r["line"] == line["id"]]
            if not candidates:
                continue
            scored = sorted(((*_score(r, neutral.get(r["voice"], {})), r) for r in candidates), key=lambda item: (not item[0], item[1]))
            for ok, score, r in scored:
                r["gate"], r["score"] = ok, score
            forced = (overrides.get(version) or {}).get(line["id"])
            best = next((r for _ok, _s, r in scored if r["id"] == forced), scored[0][2])
            passed = sum(ok for ok, _s, _r in scored)
            picks[line["id"]] = {"id": best["id"], "method": best["method"], "gate": best["gate"], "score": best["score"],
                                 "wer": best.get("wer"), "identity": best.get("identity"), "f0": best.get("f0_median"),
                                 "voiced": best.get("voiced_ratio"), "onset_event": best.get("onset_event"),
                                 "duration_s": best["duration_s"], "candidates": len(candidates), "passed_gate": passed,
                                 "override": bool(forced), "asr": best.get("asr"),
                                 "runner_up": next((r["id"] for _ok, _s, r in scored if r["method"] != best["method"]), None)}
            print(f"{version} {line['id']} {line['who']:6s} {line['mode']:8s} -> {best['method']:18s} take {best['take']} "
                  f"gate {best['gate']} ({passed}/{len(candidates)}) wer {best.get('wer')} id {best.get('identity')} "
                  f"f0 {best.get('f0_median')} voiced {best.get('voiced_ratio')} onset {best.get('onset_event')} {best['duration_s']} s",
                  flush=True)
        selection[version] = picks
    run.save()
    (run.dir / "selection.json").write_text(json.dumps(selection, indent=1, ensure_ascii=False), encoding="utf-8")
    if args.table:
        for version in selection:
            for line in LINES:
                rows = sorted((r for r in run.records if r["experiment"] == version and r.get("line") == line["id"] and "score" in r),
                              key=lambda r: (not r["gate"], r["score"]))
                print(f"-- {version} {line['id']} ({line['mode']})")
                for r in rows[: args.table]:
                    print(f"   {r['method']:18s} t{r['take']} gate {int(r['gate'])} score {r['score']:6.2f} wer {r.get('wer')} id {r.get('identity')} "
                          f"g {r.get('gender_score')} f0 {r.get('f0_median')} v {r.get('voiced_ratio')} rms {r.get('rms_db_mean')} "
                          f"on {int(bool(r.get('onset_event')))} {r['duration_s']} s | {(r.get('asr') or '')[:60]}")


# ── montage ─────────────────────────────────────────────────────────────────


def _active_db(wav, sr) -> float:
    import numpy as np

    frame = int(sr * 0.02)
    rms = np.sqrt(np.mean(wav[: len(wav) // frame * frame].reshape(-1, frame) ** 2, axis=1) + 1e-12)
    active = rms[rms > max(1e-4, 0.1 * float(np.median(rms)))]
    return 20 * np.log10(float(np.sqrt(np.mean(active ** 2))) + 1e-9) if active.size else -60.0


def _trim(wav, sr, pad_s: float = 0.05):
    """Cut silence at both ends (threshold 38 dB below the loud parts; events and whispers stay)."""
    import numpy as np

    hop = int(sr * 0.01)
    n = len(wav) // hop
    if n < 10:
        return wav
    level = 20 * np.log10(np.sqrt(np.mean(wav[: n * hop].reshape(n, hop) ** 2, axis=1)) + 1e-9)
    loud = np.where(level > np.percentile(level, 95) - 38.0)[0]
    if loud.size == 0:
        return wav
    start, stop = max(loud[0] * hop - int(pad_s * sr), 0), min((loud[-1] + 1) * hop + int(pad_s * 2 * sr), len(wav))
    out = wav[start:stop].copy()
    fade = min(int(0.008 * sr), len(out) // 4)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        out[:fade] *= ramp
        out[-fade:] *= ramp[::-1]
    return out


def _sfx(sr: int, rng):
    """Tiny synthesized sound design (identical in both versions): room tone, key clicks, a two-tone load signal."""
    import numpy as np

    def tone(freq, seconds, level):
        t = np.arange(int(sr * seconds)) / sr
        envelope = np.minimum(1.0, np.minimum(t / 0.004, (seconds - t) / 0.03))
        return (10 ** (level / 20) * np.sin(2 * np.pi * freq * t) * envelope).astype(np.float32)

    def click(level=-34.0):
        n = int(sr * 0.018)
        burst = rng.standard_normal(n).astype(np.float32) * np.exp(-np.arange(n) / (sr * 0.003))
        return (10 ** (level / 20) * burst / (np.max(np.abs(burst)) + 1e-9)).astype(np.float32)

    def bed(n):
        noise = rng.standard_normal(n + sr).astype(np.float32)
        spectrum = np.fft.rfft(noise)
        freqs = np.fft.rfftfreq(len(noise), 1 / sr)
        spectrum *= 1.0 / np.maximum(freqs, 40.0) ** 0.9  # pink-ish, darker than white
        spectrum[freqs > 5000] *= 0.2
        shaped = np.fft.irfft(spectrum)[:n].astype(np.float32)
        shaped *= 10 ** (-54.0 / 20) / (np.sqrt(np.mean(shaped ** 2)) + 1e-12)
        t = np.arange(n) / sr
        hum = 10 ** (-58.0 / 20) * (np.sin(2 * np.pi * 50 * t) + 0.5 * np.sin(2 * np.pi * 100 * t) + 0.25 * np.sin(2 * np.pi * 150 * t))
        return shaped + hum.astype(np.float32)

    beep = np.concatenate([tone(880, 0.07, -30), np.zeros(int(sr * 0.03), np.float32), tone(1320, 0.11, -30)])
    return {"click": click, "beep": beep, "bed": bed}


def _assemble(run, picks: dict, line_ids: list[str], *, sound_design: bool, gaps: dict[str, int] | None = None, score: bool = False,
              trims: dict[str, float] | None = None, music=None):
    """Montage of the picked takes: trim, level per mode, gaps, stereo positions, optional room bed and signals."""
    import numpy as np

    by_id = {r["id"]: r for r in run.records}
    rng = np.random.default_rng(25)
    pieces, cursor, sr, cues = [], 0, 24000, []
    sfx = _sfx(sr, rng)
    events = []  # (sample position, mono signal)
    if sound_design:
        cursor = int(0.9 * sr)
        for offset in (0.25, 0.42, 0.6):
            events.append((int(offset * sr), sfx["click"]()))
    for line_id in line_ids:
        line, pick = BY_ID[line_id], picks[line_id]
        wav, sr = run.audio(by_id[pick["id"]])
        wav = np.asarray(wav, dtype=np.float32)
        trimmed = bool(line.get("head_line") in line_ids and (trims or {}).get(pick["id"]))
        if trimmed:  # the opening words are spoken by the head line's own take
            wav = wav[int(trims[pick["id"]] * sr) :]
        wav = _trim(wav, sr)
        target = LEVEL_DB[line["mode"]]
        if line["mode"] == "whisper" and (by_id[pick["id"]].get("voiced_ratio") or 0.0) >= 0.45:
            target = VOICED_WHISPER_DB  # the take is not a whisper: mix it as quiet speech, not at whisper level
        gain = 10 ** ((target + MASTER_DB - _active_db(wav, sr)) / 20)  # level by active speech; peaks go to the limiter
        gap = int(((gaps or {}).get(line_id, 220 if trimmed else line["gap_ms"]) if pieces else 0) / 1000 * sr)
        if sound_design and line_id == "L02":  # the profile is loaded: signal between the whisper and the first words
            events.append((cursor + int(0.25 * sr), sfx["beep"]))
            gap = max(gap, int(0.95 * sr))
        cursor += gap
        pan = CAST[line["who"]][2] if sound_design else 0.0
        angle = (pan + 1) * np.pi / 4
        pieces.append((cursor, wav * gain, float(np.cos(angle)) * np.sqrt(2), float(np.sin(angle)) * np.sqrt(2)))
        cues.append({"line": line_id, "who": line["who"], "start_s": round(cursor / sr, 2), "end_s": round((cursor + len(wav)) / sr, 2),
                     "take": pick["id"], "gain_db": round(20 * np.log10(gain), 1), "trimmed": trimmed,
                     "text": line["tail_text"] if trimmed else (by_id[pick["id"]].get("script_text") or by_id[pick["id"]]["text"])})
        cursor += len(wav)
    total = cursor + int(0.6 * sr)
    out = np.zeros((total, 2), dtype=np.float32)
    for start, wav, left, right in pieces:
        out[start : start + len(wav), 0] += wav * left
        out[start : start + len(wav), 1] += wav * right
    if sound_design:
        fiction_end = next((c["start_s"] for c in cues if c["line"] == "L21"), total / sr)
        last_scene = max((c["end_s"] for c in cues if c["line"] != "L21"), default=fiction_end)
        bed = sfx["bed"](total)
        envelope = np.ones(total, dtype=np.float32)
        fade_in = int(0.8 * sr)
        envelope[:fade_in] = np.linspace(0, 1, fade_in)
        out_start = int((last_scene + 0.25) * sr)
        out_stop = min(int((last_scene + 1.5) * sr), total)
        if out_stop > out_start:
            envelope[out_start:out_stop] = np.linspace(1, 0, out_stop - out_start)
            envelope[out_stop:] = 0.0
            events.append((int((last_scene + 0.55) * sr), sfx["click"](-30.0)))  # she switches the desk lamp off
        out += (bed * envelope)[:, None]
        for start, signal in events:
            stop = min(start + len(signal), total)
            out[start:stop] += signal[: stop - start, None]
    if score:  # optional underscore from the breakdown to the good night; never under the closing announcement
        from backend.benchmarks.showcase_northstar_score import from_file, pad

        at = {c["line"]: c for c in cues}
        if "L10" in at and "L20" in at:
            begin, end = at["L10"]["start_s"] - 0.6, at["L20"]["end_s"] + 1.2
            if music:  # a piece of music from outside instead of the synthesized pad (same place, same level)
                out += from_file(music, total, sr, begin, end)
            else:
                out += pad(total, sr, begin, at.get("L16", at["L20"])["start_s"], end)
    # soft-knee limiter instead of a global rescale: both versions keep the same absolute speech levels
    knee, ceiling = 0.7, 0.98
    over = np.abs(out) > knee
    out[over] = np.sign(out[over]) * (knee + (ceiling - knee) * np.tanh((np.abs(out[over]) - knee) / (ceiling - knee)))
    return out, sr, cues


def mix(args) -> None:
    import soundfile as sf

    run = lab.Run(args.name)
    selection = json.loads((run.dir / "selection.json").read_text(encoding="utf-8"))
    final = run.dir / args.final
    final.mkdir(exist_ok=True)
    overrides_path = run.dir / "overrides.json"
    trims = (json.loads(overrides_path.read_text(encoding="utf-8")) if overrides_path.exists() else {}).get("trim", {})
    short_gaps = {"L06": 700, "L18": 900, "L21": 1600}
    report = {}
    for version, picks in selection.items():
        full = [line["id"] for line in LINES if line["id"] not in CUT_FROM_FULL and version in line["versions"]]
        short = [line["id"] for line in LINES if line["short"] and line["id"] not in SHORT_SKIP and version in line["versions"]]
        missing = [line_id for line_id in full if line_id not in picks]
        if missing:
            print(f"{version}: lines without a take: {missing}", flush=True)
            continue
        full_gaps = {"L04": 450, "L10": 750, "L17": 750, "L18": 700, "L21": 1900}
        for name, ids, design, gaps in (("full", full, True, full_gaps), ("full-dry", full, False, full_gaps), ("short", short, True, short_gaps),
                                        ("full-score", full, True, full_gaps)):
            audio, sr, cues = _assemble(run, picks, ids, sound_design=design, gaps=gaps, score=name.endswith("-score"), trims=trims, music=args.music)
            path = final / f"achtzehn-sekunden_{version}_{name}.wav"
            sf.write(str(path), audio, sr, subtype="PCM_16")
            report[f"{version}_{name}"] = {"file": f"{args.final}/{path.name}", "duration_s": round(len(audio) / sr, 2), "cues": cues}
            print(f"{path.name}: {len(audio) / sr:.1f} s", flush=True)
    (final / "mix.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


def report(args) -> None:
    """Line-by-line comparison of the two selections (automated measures only) -> ``report.md`` + ``comparison.json``."""
    lab.setup()
    run = lab.Run(args.name)
    selection = json.loads((run.dir / "selection.json").read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in run.records}
    try:
        from backend.benchmarks.event_screen import Events

        events = Events()
    except Exception as error:  # the classifier is an evaluation download; the report works without it
        print(f"event classifier unavailable: {error}", flush=True)
        events = None
    rows, table = [], ["| Zeile | Figur | Lage | unser Verfahren | Dauer o/s | Identität o/s | Kennzahl der Lage (ours / stock) |", "|---|---|---|---|---|---|---|"]
    for line in LINES:
        if any(line["id"] not in selection[v] for v in ("ours", "stock")):
            continue  # a line of one version only has no counterpart to compare
        o, s = (by_id[selection[v][line["id"]]["id"]] for v in ("ours", "stock"))
        entry = {"line": line["id"], "who": line["who"], "mode": line["mode"], "in_full": line["id"] not in CUT_FROM_FULL,
                 "ours": {k: o.get(k) for k in ("id", "method", "duration_s", "identity", "wer", "f0_median", "voiced_ratio", "onset_event", "chars_per_s",
                                                "rms_db_mean", "gender_score")},
                 "stock": {k: s.get(k) for k in ("id", "method", "duration_s", "identity", "wer", "f0_median", "voiced_ratio", "onset_event", "chars_per_s",
                                                 "rms_db_mean", "gender_score")}}
        if line["mode"] == "whisper":
            key = f"stimmhafter Anteil {o.get('voiced_ratio')} / {s.get('voiced_ratio')} (Flüstern < 0,3)"
        elif line["mode"] == "shout":
            key = f"F0 {o.get('f0_median')} / {s.get('f0_median')} Hz"
        elif line["mode"] in ("sob", "laugh"):
            key = f"Ereignis am Anfang {'ja' if o.get('onset_event') else 'nein'} / {'ja' if s.get('onset_event') else 'nein'}"
            if events is not None:
                scores = []
                for record in (o, s):
                    wav, sr = run.audio(record)
                    peak = events.score(wav, sr).get("peak", {})
                    scores.append(peak.get("laugh" if line["mode"] == "laugh" else "cry"))
                entry["ours"]["event_score"], entry["stock"]["event_score"] = scores
                key += f"; Klassifikator {scores[0]} / {scores[1]}"
            if line["mode"] == "sob":
                key += f"; Tempo {o.get('chars_per_s')} / {s.get('chars_per_s')} Z/s"
        else:
            key = f"F0 {o.get('f0_median')} / {s.get('f0_median')} Hz; Tempo {o.get('chars_per_s')} / {s.get('chars_per_s')} Z/s"
        rows.append(entry)
        table.append(f"| {line['id']}{'' if entry['in_full'] else ' (nicht im Schnitt)'} | {line['who']} | {line['mode']} | {o['method']} | "
                     f"{o['duration_s']} / {s['duration_s']} s | {o.get('identity')} / {s.get('identity')} | {key} |")
    counts = {v: {"candidates": sum(p["candidates"] for p in selection[v].values()),
                  "lines_with_gate_pass": sum(bool(p["gate"]) for p in selection[v].values()),
                  "gate_pass_rate": round(sum(p["passed_gate"] for p in selection[v].values()) / sum(p["candidates"] for p in selection[v].values()), 3)}
              for v in ("ours", "stock")}
    (run.dir / "comparison.json").write_text(json.dumps({"counts": counts, "lines": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    text = "\n".join(table) + "\n\n" + json.dumps(counts, ensure_ascii=False)
    (run.dir / "report.md").write_text(text + "\n", encoding="utf-8")
    print(text, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["assets", "render", "evaluate", "select", "mix", "lab", "report", "feedback"])
    parser.add_argument("--final", default="final", help="mix/lab: folder of the cut inside the run folder (round 2: final-v2)")
    parser.add_argument("--music", default=None, help="mix: a music file for the *-score variants instead of the synthesized pad")
    parser.add_argument("--round", type=int, default=1, help="lab: 2 builds the retakes experiment, 3 the final check")
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--version", default="ours", choices=["ours", "stock"])
    parser.add_argument("--seed", type=int, default=2511)
    parser.add_argument("--k", type=int, default=4, help="candidates per line and method")
    parser.add_argument("--attempts", type=int, default=3, help="assets: batches of 16 while mining the clone's own laugh")
    parser.add_argument("--lines", nargs="*", help="render: only these lines")
    parser.add_argument("--redo", action="store_true")
    parser.add_argument("--only", nargs="*", help="render (ours): only these methods, again")
    parser.add_argument("--table", type=int, default=0, help="select: print the best N candidates per line")
    args = parser.parse_args()
    if args.command in ("lab", "feedback"):
        from backend.benchmarks import showcase_northstar_lab as lab_builder

        builders = {1: lab_builder.build, 2: lab_builder.retakes, 3: lab_builder.final}
        {"lab": builders[args.round], "feedback": lab_builder.feedback}[args.command](args)
        return
    {"assets": assets, "render": render, "evaluate": evaluate, "select": select, "mix": mix, "report": report}[args.command](args)


if __name__ == "__main__":
    main()
