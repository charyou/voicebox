"""Session 24 — who speaks: codebook 0 or the residual codebooks? (H52)

A codec frame has 16 codebooks. The Talker samples codebook 0; the CodePredictor
adds 15 residual codebooks given the Talker state — and the Talker state knows
the row's speaker. If codebook 0 carries *what and how* something is said and
the residuals carry *who* says it, then replaying only codebook 0 of a recording
re-voices it:

    convert   real accented clips re-voiced as a saved voice, for 1/2/4/8/16 replayed codebooks
    events    the sob prefix (male source) and a foreign giggle on other voices, partial replay
    accent    "my voice with that accent": saved voice + in-context reference of an accented
              speaker, original or re-voiced
    example   delivery by example in the row's own voice: a whispered take of another voice, re-voiced
              with two codebooks, as in-context reference (whisper has a listening-checked criterion)
    insert    an event in the middle of a sentence: the first frames of a take are replayed,
              the event follows at a pause, the rest is generated freely (H50)
    evaluate  identity to target and to source, gender axis, accent meter, WER, onset rule

Owner verdicts this builds on (2026-11-24): crying with the sob prefix is convincing
(12/12) but turns the female voice male; in-context clones carry accents; a vector
clone often carries them too. The gender axis reproduces "is now male" on the three
takes the owner rated (-1.4, -1.6 heard male; +0.1 accepted).
"""

from __future__ import annotations

import argparse
import json

from backend.benchmarks import research_lab as lab
from backend.benchmarks.laugh_probe import CRY_TEXTS, INSTRUCTS, SAD, TEST_TEXTS, onset_bursts
from backend.benchmarks.real_speaker_probe import NAME as REAL, NEW_TEXTS, AccentMeter, WhisperFeatures

NAME = "x24-transfer-20261124"
LAUGH = "x24-laughter-20261124"
SOURCES = ("at-5a1fe3", "at-bc519f", "ch-4e04de", "ch-ff0100", "viennese-819c34", "bavarian-4908c9", "bavarian-7e1568",
           "saxon-754a76", "saxon-b80c23", "de-1864eb")
ACCENT_SOURCES = ("at-5a1fe3", "ch-4e04de", "viennese-819c34", "bavarian-7e1568", "saxon-b80c23", "de-1864eb")
# replication: references the meter hears as accented vs references it hears as standard German
ACCENTED = ("at-5a1fe3", "at-bc519f", "ch-4e04de", "ch-ff0100", "viennese-819c34", "bavarian-7e1568")
CONTROLS = ("de-1864eb", "de-2e86dc", "ruhr-1bb398", "hessian-3a2ce2", "rhine-3161af", "franconian-3aabf9")
ACCENT_TEXTS = [NEW_TEXTS[0], NEW_TEXTS[1], "Morgen früh gehe ich zuerst zum Bäcker und danach mit dem Hund in den Wald."]
TARGETS = ("emma", "jakob")
VOICES = ("emma", "jakob", "old", "markus")
INSERT_TEXTS = {
    "laugh": ("Das glaubst du mir nie, was heute passiert ist, er ist einfach ins Wasser gefallen!", INSTRUCTS["joy"]),
    "sob": ("Ich kann einfach nicht mehr, es ist alles zu viel. Ich habe so lange gewartet, und jetzt ist alles vorbei.", SAD),
}


def _sources() -> dict[str, dict]:
    records = json.loads((lab.RESULTS / REAL / "records.json").read_text(encoding="utf-8"))
    return {r["voice"]: r for r in records if r["variant"] == "clone-icl" and r["take"] == 0}


def _setup(args):
    lab.setup()
    import torch

    run = lab.Run(args.name, seed=args.seed)
    vectors = torch.load(lab.RESULTS / REAL / "reference_vectors.pt")
    torch.save(vectors, run.dir / "reference_vectors.pt")
    wrapper = lab.load("cv", hybrid_t=0.3)
    wrapper.model.requires_grad_(False)
    lab.generate(wrapper, [{"text": "Kurzer Aufwärmsatz.", "instruct": "A calm man."}], cap=48)
    return run, vectors, wrapper


def _reference_codes(wrapper, names) -> dict:
    sources = _sources()
    return {name: {"codes": lab.encode_reference(wrapper, lab.RESULTS / REAL / sources[name]["ref_wav"]).long(),
                   "text": sources[name]["ref_text"], "class": sources[name]["class"]} for name in names}


def convert(args) -> None:
    """Replay the first ``k`` codebooks of real clips on a saved voice's row; the rest is sampled for that voice."""
    import torch

    run, vectors, wrapper = _setup(args)
    refs = _reference_codes(wrapper, args.sources or SOURCES)
    done = {(r["variant"], r["voice"]) for r in run.records}
    for books in args.books:
        for target in (TARGETS if books < 16 else ("replay",)):
            variant = f"b{books}-to-{target}"
            names = [name for name in refs if (variant, name) not in done]
            if not names:
                continue
            rows = [{"text": refs[n]["text"], "vector": vectors[target if books < 16 else n]} for n in names]
            control = lab.Control(prefix=[refs[n]["codes"].to("cuda") for n in names], prefix_books=books)
            result = lab.generate(wrapper, rows, seed=args.seed, control=control, cap=max(int(refs[n]["codes"].shape[0]) for n in names))
            codes = [c[: int(refs[n]["codes"].shape[0])] for c, n in zip(result["codes"], names, strict=True)]
            wavs, sr = lab.decode(wrapper, codes)
            for name, wav, code, row in zip(names, wavs, codes, rows, strict=True):
                record = run.add("convert", variant, name, wav, sr, text=row["text"], take=0, books=books, target=target, source=name,
                                 identity_ref=target if books < 16 else name, source_class=refs[name]["class"])
                torch.save(code.to(torch.int16).cpu(), run.dir / "wav" / f"{record['id']}.codes.pt")
            run.save()
            print(f"convert/{variant}: {result['wall_s']:.1f}s", flush=True)


def events(args) -> None:
    """The male sob prefix and Jakob's giggle on other voices with partial replay."""
    import torch

    run, vectors, wrapper = _setup(args)
    sob = torch.load(lab.RESULTS / LAUGH / "prefix-sob.pt")["codes"].long().to("cuda")
    giggle = torch.load(lab.RESULTS / LAUGH / "prefix-giggle.pt")["codes"].long().to("cuda")
    done = {(r["variant"], r["voice"]) for r in run.records}
    plans = [(f"sob-b{books}", sob, CRY_TEXTS, SAD, args.event_voices) for books in args.event_books]
    if not args.skip_giggle:
        plans += [(f"giggle-b{books}", giggle, TEST_TEXTS, None, ("emma",)) for books in args.event_books]
    for variant, prefix, texts, instruct, voices in plans:
        books = int(variant.rsplit("b", 1)[1])
        for seed_index in range(args.seeds):
            name = f"{variant}-s{seed_index}"
            voices = [voice for voice in voices if (name, voice) not in done]
            if not voices:
                continue
            rows = [{"text": text, "vector": vectors[voice], "instruct": instruct} for voice in voices for text in texts]
            control = lab.Control(prefix=[prefix for _ in rows], prefix_books=books)
            result = lab.generate(wrapper, rows, seed=args.seed + 104729 * (seed_index + 1), control=control)
            wavs, sr = lab.decode(wrapper, result["codes"])
            index = 0
            for voice in voices:
                for take in range(len(texts)):
                    run.add("events", name, voice, wavs[index], sr, text=rows[index]["text"], instruct=instruct, take=take, books=books,
                            identity_ref=voice, target=voice, event=variant.split("-")[0])
                    index += 1
            run.save()
            print(f"events/{name}: {result['wall_s']:.1f}s", flush=True)


def accent(args) -> None:
    """A saved voice with an in-context reference of an accented speaker (original or re-voiced)."""
    import torch

    run, vectors, wrapper = _setup(args)
    refs = _reference_codes(wrapper, ACCENT_SOURCES)
    done = {(r["variant"], r["voice"]) for r in run.records}
    text = NEW_TEXTS[0]
    for target in TARGETS:
        if ("own-none", target) not in done:
            result = lab.generate(wrapper, [{"text": text, "vector": vectors[target]} for _ in range(2)], seed=args.seed)
            wavs, sr = lab.decode(wrapper, result["codes"])
            for take, wav in enumerate(wavs):
                run.add("accent", "own-none", target, wav, sr, text=text, take=take, target=target, identity_ref=target)
        for kind in ("orig", *[f"conv{books}" for books in args.accent_books]):
            variant = f"own-ref-{kind}"
            if (variant, target) in done:
                continue
            names, rows, ref_codes = [], [], []
            for name in refs:
                if kind == "orig":
                    codes = refs[name]["codes"]
                else:
                    path = run.dir / "wav" / f"convert-b{kind[4:]}-to-{target}-{name}-0.codes.pt"
                    if not path.exists():
                        continue
                    codes = torch.load(path).long()
                names.append(name)
                ref_codes.append(codes.to("cuda"))
                rows.append({"text": text, "vector": vectors[target], "ref_code": ref_codes[-1], "ref_text": refs[name]["text"]})
            if not rows:
                continue
            result = lab.generate(wrapper, rows, seed=args.seed)
            wavs, sr = lab.decode(wrapper, result["codes"], ref_codes)
            for name, wav in zip(names, wavs, strict=True):
                run.add("accent", variant, target, wav, sr, text=text, take=names.index(name), target=target, source=name, identity_ref=target,
                        source_class=refs[name]["class"])
            print(f"accent/{variant}-{target}: {result['wall_s']:.1f}s", flush=True)
        run.save()


def accent2(args) -> None:
    """Replication: a saved voice with re-voiced (two-codebook) references, accented vs standard, several texts and seeds."""
    import torch

    run, vectors, wrapper = _setup(args)
    done = {r["id"] for r in run.records}
    sources = [(name, "accented") for name in ACCENTED] + [(name, "control") for name in CONTROLS]
    info = _sources()
    for target in TARGETS:
        loaded = []
        for name, group in sources:
            path = run.dir / "wav" / f"convert-b2-to-{target}-{name}-0.codes.pt"
            if path.exists():
                loaded.append((name, group, torch.load(path).long().to("cuda")))
        for seed_index in range(args.seeds):
            for text_index, text in enumerate(ACCENT_TEXTS):
                take = seed_index * 10 + text_index
                if f"accent2-conv2-{target}-{take + 100 * len(loaded)}" in done:
                    continue
                rows = [{"text": text, "vector": vectors[target], "ref_code": codes, "ref_text": info[name]["ref_text"]} for name, _g, codes in loaded]
                rows.append({"text": text, "vector": vectors[target]})
                result = lab.generate(wrapper, rows, seed=args.seed + 104729 * (seed_index + 1))
                wavs, sr = lab.decode(wrapper, result["codes"], [codes for _n, _g, codes in loaded] + [None])
                for index, ((name, group, _codes), wav) in enumerate(zip(loaded, wavs, strict=False)):
                    run.add("accent2", "conv2", target, wav, sr, text=text, take=take + 100 * (index + 1), target=target, source=name,
                            group=group, identity_ref=target, source_class=info[name]["class"])
                run.add("accent2", "none", target, wavs[-1], sr, text=text, take=take, target=target, group="none", identity_ref=target)
                run.save()
                print(f"accent2/{target} seed {seed_index} text {text_index}: {result['wall_s']:.1f}s", flush=True)


WHISPER = "Whisper softly and secretively, very quiet and breathy."
WHISPER_PAIRS = lab.RESULTS / "x23-expressive-20261123" / "pairs-whisper-self.pt"


def example(args) -> None:
    """Does a re-voiced whispering reference make a saved voice whisper while it stays that voice?

    Criterion: voiced ratio < 0.3 (16/16 agreement with the owner's ears, L-2026-11-33)."""
    import torch

    run, vectors, wrapper = _setup(args)
    pairs = sorted((p for p in torch.load(WHISPER_PAIRS) if p["selected"]), key=lambda p: p["score"])
    done = {(r["variant"], r["voice"]) for r in run.records}
    for target in VOICES:
        donors = [p for p in pairs if p["voice"] != target][: args.donors]
        if ("ex-instruct", target) not in done:
            rows = [{"text": text, "vector": vectors[target], "instruct": WHISPER} for text in NEW_TEXTS for _ in range(2)]
            result = lab.generate(wrapper, rows, seed=args.seed)
            wavs, sr = lab.decode(wrapper, result["codes"])
            for take, (row, wav) in enumerate(zip(rows, wavs, strict=True)):
                run.add("example", "ex-instruct", target, wav, sr, text=row["text"], instruct=WHISPER, take=take, target=target, identity_ref=target)
        if ("ex-ref-b2", target) in done:
            continue
        # re-voice the donors as the target (two codebooks)
        rows = [{"text": d["text"], "vector": vectors[target]} for d in donors]
        control = lab.Control(prefix=[d["expressive"].long().to("cuda") for d in donors], prefix_books=2)
        result = lab.generate(wrapper, rows, seed=args.seed, control=control, cap=max(int(d["expressive"].shape[0]) for d in donors))
        converted = [c[: int(d["expressive"].shape[0])] for c, d in zip(result["codes"], donors, strict=True)]
        wavs, sr = lab.decode(wrapper, converted)
        for take, (d, wav) in enumerate(zip(donors, wavs, strict=True)):
            run.add("example", "ex-conv-b2", target, wav, sr, text=d["text"], take=take, target=target, identity_ref=target, donor=d["voice"])
        for variant, refs, instruct in (("ex-ref-orig", [d["expressive"].long().to("cuda") for d in donors], None),
                                        ("ex-ref-b2", converted, None), ("ex-ref-b2+instruct", converted, WHISPER)):
            rows, ref_codes = [], []
            for d, codes in zip(donors, refs, strict=True):
                for text in NEW_TEXTS:
                    rows.append({"text": text, "vector": vectors[target], "ref_code": codes, "ref_text": d["text"], "instruct": instruct})
                    ref_codes.append(codes)
            result = lab.generate(wrapper, rows, seed=args.seed)
            wavs, sr = lab.decode(wrapper, result["codes"], ref_codes)
            for take, (row, wav) in enumerate(zip(rows, wavs, strict=True)):
                run.add("example", variant, target, wav, sr, text=row["text"], instruct=instruct, take=take, target=target, identity_ref=target,
                        donor=donors[take // len(NEW_TEXTS)]["voice"])
        run.save()
        print(f"example/{target}: donors {[d['voice'] for d in donors]}", flush=True)


def pause_frame(wav, sr: int, frames: int, ratio: float) -> int:
    """The quietest frame near ``ratio`` of the take (a comma or sentence break in the text)."""
    import numpy as np

    hop = len(wav) / max(frames, 1)
    level = np.array([20 * np.log10(np.sqrt(np.mean(np.square(wav[int(i * hop) : int((i + 1) * hop)])) + 1e-12)) for i in range(frames)])
    low, high = max(int((ratio - 0.15) * frames), 6), min(int((ratio + 0.15) * frames), frames - 8)
    return low + int(np.argmin(level[low:high])) if high > low else max(frames // 2, 1)


def insert(args) -> None:
    """An own-voice laugh, or the sob (two codebooks), inserted at a pause inside a sentence."""
    import torch

    run, vectors, wrapper = _setup(args)
    sob = torch.load(lab.RESULTS / LAUGH / "prefix-sob.pt")["codes"].long().to("cuda")
    done = {r["variant"] for r in run.records}
    for event, (text, instruct) in INSERT_TEXTS.items():
        ratio = (text.index(",") + 1) / len(text) if event == "laugh" else (text.index(".") + 1) / len(text)
        for seed_index in range(args.seeds):
            name = f"{event}-s{seed_index}"
            if f"insert-{name}" in done:
                continue
            seed = args.seed + 104729 * (seed_index + 1)
            rows = [{"text": text, "vector": vectors[voice], "instruct": instruct} for voice in VOICES]
            first = lab.generate(wrapper, rows, seed=seed)
            wavs, sr = lab.decode(wrapper, first["codes"])
            prefixes, books, cuts = [], [], []
            for voice, codes, wav in zip(VOICES, first["codes"], wavs, strict=True):
                at = pause_frame(wav, sr, int(codes.shape[0]), ratio)
                if event == "laugh":  # the voice's own laugh: exact replay
                    piece = torch.load(lab.RESULTS / LAUGH / f"prefix-own-{voice}.pt")["codes"].long().to("cuda")[: args.max_event_frames]
                    piece_books = 16
                else:
                    piece, piece_books = sob, args.sob_books
                prefixes.append(torch.cat([codes[:at].long(), piece]))
                books.append(torch.cat([torch.full((at,), 16), torch.full((int(piece.shape[0]),), piece_books)]))
                cuts.append((at, int(piece.shape[0])))
                run.add("insert", f"plain-{name}", voice, wav, sr, text=text, instruct=instruct, take=0, target=voice, identity_ref=voice,
                        event=event, insert_at_s=round(at / lab.FRAME_HZ, 2), event_s=round(int(piece.shape[0]) / lab.FRAME_HZ, 2))
            second = lab.generate(wrapper, rows, seed=seed, control=lab.Control(prefix=prefixes, prefix_books=books))
            wavs, sr = lab.decode(wrapper, second["codes"])
            for voice, wav, (at, length) in zip(VOICES, wavs, cuts, strict=True):
                run.add("insert", f"insert-{name}", voice, wav, sr, text=text, instruct=instruct, take=0, target=voice, identity_ref=voice,
                        event=event, insert_at_s=round(at / lab.FRAME_HZ, 2), event_s=round(length / lab.FRAME_HZ, 2))
            run.save()
            print(f"insert/{name}: cuts {cuts} frames {first['frames']} -> {second['frames']}", flush=True)


def evaluate(args) -> None:
    lab.setup()
    import torch

    run = lab.Run(args.name)
    vectors = torch.load(run.dir / "reference_vectors.pt")
    asr = lab.Asr()
    scorer = lab.Scorer()
    lab.evaluate_run(run, scorer=scorer, asr=asr, reference_vectors={k: v for k, v in vectors.items() if k in TARGETS or k in SOURCES})
    take_vectors = torch.load(run.dir / "take_vectors.pt")
    meter = AccentMeter(WhisperFeatures(asr))
    from backend.benchmarks.event_screen import Events

    events_model = Events()
    for row in run.records:
        vector = take_vectors[row["id"]]
        if row.get("source"):
            row["source_identity"] = scorer.similarity(vector, vectors[row["source"]])
        if row.get("target") in vectors:
            row["target_identity"] = scorer.similarity(vector, vectors[row["target"]])
        if "accent_meter" not in row or "onset_event" not in row:
            wav, sr = run.audio(row)
            row["accent_meter"] = meter(wav, sr)
            row.update(onset_bursts(wav, sr))
            if row.get("insert_at_s") is not None:
                start = int(row["insert_at_s"] * sr)
                window = wav[max(start - sr // 4, 0) : start + int((row["event_s"] + 0.5) * sr)]
                row["window_events"] = events_model.score(window, sr).get("peak", {}) if len(window) > sr // 2 else {}
    run.save()
    summary: dict[str, dict] = {}
    groups: dict[str, list[dict]] = {}
    for row in run.records:
        key = f"{row['experiment']}/{row['variant']}" + (f"/{row['voice']}" if row["experiment"] != "convert" else "")
        groups.setdefault(key, []).append(row)
    for key in sorted(groups):
        rows = groups[key]
        entry = {"n": len(rows), "wer": lab.median([r.get("wer") for r in rows]), "wer_max": max((r.get("wer") or 0) for r in rows),
                 "target_identity": lab.median([r.get("target_identity") for r in rows]),
                 "source_identity": lab.median([r.get("source_identity") for r in rows]),
                 "gender": lab.median([r.get("gender_score") for r in rows]), "gender_all": [r.get("gender_score") for r in rows],
                 "f0": lab.median([r.get("f0_median") for r in rows]), "onset_events": sum(bool(r.get("onset_event")) for r in rows),
                 "p_at": [r["accent_meter"]["at"] for r in rows], "p_ch": [r["accent_meter"]["ch"] for r in rows],
                 "sources": [r.get("source") for r in rows] if rows[0].get("source") else None,
                 "voiced": [r.get("voiced_ratio") for r in rows], "whisper": sum(r.get("voiced_ratio") is not None and r["voiced_ratio"] < 0.3 for r in rows)}
        if rows[0].get("insert_at_s") is not None:
            entry["window_laugh"] = [r.get("window_events", {}).get("laugh") for r in rows]
            entry["window_cry"] = [r.get("window_events", {}).get("cry") for r in rows]
            entry["insert_at_s"] = [r["insert_at_s"] for r in rows]
        summary[key] = entry
        print(key, json.dumps({k: v for k, v in entry.items() if k not in ("sources",)}), flush=True)
    replication = [r for r in run.records if r["experiment"] == "accent2"]
    if replication:
        from backend.benchmarks.event_screen import auc

        for target in TARGETS:
            part = [r for r in replication if r["voice"] == target]
            score = {group: [max(r["accent_meter"]["at"], r["accent_meter"]["ch"]) for r in part if r["group"] == group]
                     for group in ("accented", "control", "none")}
            entry = {"n": {g: len(v) for g, v in score.items()}, "median_accent": {g: lab.median(v) for g, v in score.items()},
                     "auc_accented_vs_control": auc(score["accented"], score["control"]),
                     "auc_accented_vs_none": auc(score["accented"], score["none"]), "auc_control_vs_none": auc(score["control"], score["none"]),
                     "target_identity": {g: lab.median([r.get("target_identity") for r in part if r["group"] == g]) for g in score},
                     "wer": {g: lab.median([r.get("wer") for r in part if r["group"] == g]) for g in score},
                     "by_source": {name: lab.median([max(r["accent_meter"]["at"], r["accent_meter"]["ch"]) for r in part if r.get("source") == name])
                                   for name in (*ACCENTED, *CONTROLS)}}
            summary[f"accent2-stats/{target}"] = entry
            print(f"accent2-stats/{target}", json.dumps(entry), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Session 24 - codebook-0 transfer: re-voiced clips, events on other voices, accent for a saved voice")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["convert", "events", "accent", "accent2", "insert", "example", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2411)
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--books", nargs="*", type=int, default=[1, 2, 4, 8, 16])
    parser.add_argument("--event-books", nargs="*", type=int, default=[1, 2, 4, 16])
    parser.add_argument("--event-voices", nargs="*", default=["emma", "jakob"])
    parser.add_argument("--accent-books", nargs="*", type=int, default=[1, 2])
    parser.add_argument("--skip-giggle", action="store_true")
    parser.add_argument("--donors", type=int, default=2, help="example: whispering donor takes per target voice")
    parser.add_argument("--sources", nargs="*", help="convert: reference speakers (default: the ten of the first run)")
    parser.add_argument("--sob-books", type=int, default=2)
    parser.add_argument("--max-event-frames", type=int, default=16, help="insert: cap an own laugh at this many frames (1.3 s)")
    args = parser.parse_args()
    {"convert": convert, "events": events, "accent": accent, "insert": insert, "accent2": accent2, "example": example, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
