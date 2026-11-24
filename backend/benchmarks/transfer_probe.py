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
from backend.benchmarks.laugh_probe import CRY_TEXTS, SAD, TEST_TEXTS, onset_bursts
from backend.benchmarks.real_speaker_probe import NAME as REAL, NEW_TEXTS, AccentMeter, WhisperFeatures

NAME = "x24-transfer-20261124"
LAUGH = "x24-laughter-20261124"
SOURCES = ("at-5a1fe3", "at-bc519f", "ch-4e04de", "ch-ff0100", "viennese-819c34", "bavarian-4908c9", "bavarian-7e1568",
           "saxon-754a76", "saxon-b80c23", "de-1864eb")
ACCENT_SOURCES = ("at-5a1fe3", "ch-4e04de", "viennese-819c34", "bavarian-7e1568", "saxon-b80c23", "de-1864eb")
TARGETS = ("emma", "jakob")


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
    refs = _reference_codes(wrapper, SOURCES)
    done = {r["variant"] for r in run.records}
    for books in args.books:
        for target in (TARGETS if books < 16 else ("replay",)):
            variant = f"b{books}-to-{target}"
            if variant in done:
                continue
            names = list(refs)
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
    done = {r["variant"] for r in run.records}
    plans = [(f"sob-b{books}", sob, CRY_TEXTS, SAD, args.event_voices) for books in args.event_books]
    plans += [(f"giggle-b{books}", giggle, TEST_TEXTS, None, ("emma",)) for books in args.event_books]
    for variant, prefix, texts, instruct, voices in plans:
        books = int(variant.rsplit("b", 1)[1])
        for seed_index in range(args.seeds):
            name = f"{variant}-s{seed_index}"
            if name in done:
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
                 "sources": [r.get("source") for r in rows] if rows[0].get("source") else None}
        summary[key] = entry
        print(key, json.dumps({k: v for k, v in entry.items() if k not in ("sources",)}), flush=True)
    (run.dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    run.page("Session 24 - codebook-0 transfer: re-voiced clips, events on other voices, accent for a saved voice")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["convert", "events", "accent", "evaluate"])
    parser.add_argument("--name", default=NAME)
    parser.add_argument("--seed", type=int, default=2411)
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--books", nargs="*", type=int, default=[1, 2, 4, 8, 16])
    parser.add_argument("--event-books", nargs="*", type=int, default=[1, 2, 4, 16])
    parser.add_argument("--event-voices", nargs="*", default=["emma", "jakob"])
    parser.add_argument("--accent-books", nargs="*", type=int, default=[1, 2])
    args = parser.parse_args()
    {"convert": convert, "events": events, "accent": accent, "evaluate": evaluate}[args.command](args)


if __name__ == "__main__":
    main()
