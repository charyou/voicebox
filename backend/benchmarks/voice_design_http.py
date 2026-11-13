"""HTTP-level VoiceDesign qualification harness.

Drives a running Voicebox server through the same public API Studio uses, so
it measures the real serving path (queue, persistence, model residency, mode
switching) rather than a model-only microbenchmark.

For each configuration ``mode:batch`` it submits changing German texts and
seeds for one designed profile, waits for completion, then records:

- primary metric: inference ms per generated acoustic frame (batch aggregate
  for tensor batches, exactly as the server measures it);
- RTF (processing wall / generated audio), audio duration, fallbacks/events;
- waveform checks (finite, non-silent, peak, leading/trailing silence);
- an ASR omission screen: Whisper transcript vs. intended text (WER).

ASR WER is a screen for catastrophic omissions, not a naturalness score. Human
listening remains required for voice quality, prosody and pronunciation.

Usage (server must already run)::

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.voice_design_http \
        --configs upstream:1 upstream:4 graph:1 graph:4 --rows 8

Raw records go to ``backend/tests/results/voice-design/<timestamp>/``.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import statistics
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

import numpy as np
import soundfile as sf

BRIEFS = [
    "Ein warmer, neugieriger deutscher Erzähler Mitte vierzig, muttersprachliches Hochdeutsch, "
    "ruhiges Tempo, leicht rauchige Mittellage, freundlich und aufmerksam.",
    "Female, early thirties, native German speaker, bright and clear timbre, lively but precise "
    "delivery like a science podcast host.",
    "Älterer Mann, tiefe, sonore Stimme, langsam und bedächtig, wie ein Hörbuchsprecher am Kamin.",
]

TEXTS = [
    "Guten Abend. Heute erzähle ich Ihnen die Geschichte einer kleinen Stadt am Fluss, in der seit hundert Jahren niemand mehr die Uhr am Rathaus gestellt hat.",
    "Wissen Sie, was mich an Sternen am meisten fasziniert? Dass ihr Licht so alt ist, dass manche von ihnen vielleicht gar nicht mehr existieren.",
    "Die Messung war eindeutig: Zwischen sieben und neun Uhr morgens steigt der Verkehr um fast vierzig Prozent, danach flacht die Kurve deutlich ab.",
    "Nehmen Sie sich einen Moment Zeit. Atmen Sie tief ein, halten Sie kurz inne, und lassen Sie die Luft ganz langsam wieder entweichen.",
    "Als der Zug endlich in den Bahnhof einfuhr, war es schon dunkel. Auf dem Bahnsteig stand nur eine einzige Frau mit einem roten Regenschirm.",
    "Unser Rezept für heute ist einfach: frische Tomaten, etwas Olivenöl, eine Prise Salz und ein paar Blätter Basilikum. Mehr braucht es wirklich nicht.",
    "Im Jahr achtzehnhundertzweiundsiebzig begann der Bau der Brücke. Niemand ahnte damals, dass sie zweimal einstürzen würde, bevor sie endlich stand.",
    "Und jetzt die Frage, auf die alle warten: Hat sich der Aufwand gelohnt? Die ehrliche Antwort lautet: Ja, aber anders, als wir es erwartet hatten.",
    "Die Bibliothek öffnet morgen ausnahmsweise erst um elf Uhr. Bitte bringen Sie ausgeliehene Bücher bis Freitag zurück, damit andere sie lesen können.",
    "Manchmal genügt ein einziger Satz, um einen ganzen Tag zu verändern. Heute war es der Satz meiner Nachbarin: Komm doch einfach auf einen Kaffee vorbei.",
    "Der Algorithmus prüft zuerst, ob die Eingabe gültig ist. Erst danach werden die Daten sortiert, gefiltert und in einer übersichtlichen Tabelle angezeigt.",
    "Draußen begann es leise zu schneien. Die Kinder drückten ihre Nasen an die Fensterscheibe und zählten die Flocken, bis ihnen die Zahlen ausgingen.",
]


# ── HTTP helpers ─────────────────────────────────────────────────────────


def _request(base: str, method: str, path: str, payload: dict | None = None, timeout: float = 60.0):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(f"{base}{path}", data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        body = response.read()
        ctype = response.headers.get("Content-Type", "")
    return json.loads(body) if "json" in ctype else body


def _transcribe(base: str, wav_bytes: bytes, language: str, model: str) -> str:
    boundary = uuid.uuid4().hex
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\n{language}\r\n".encode(),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{model}\r\n".encode(),
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"take.wav\"\r\n"
            "Content-Type: audio/wav\r\n\r\n"
        ).encode()
        + wav_bytes
        + b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ]
    req = urllib.request.Request(
        f"{base}/transcribe",
        data=b"".join(parts),
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=600) as response:
        return json.loads(response.read())["text"]


def _wait(base: str, generation_ids: list[str], timeout_s: float) -> list[dict]:
    deadline = time.monotonic() + timeout_s
    done: dict[str, dict] = {}
    while time.monotonic() < deadline:
        for gid in generation_ids:
            if gid in done:
                continue
            row = _request(base, "GET", f"/history/{gid}")
            if row.get("status") in {"completed", "failed"}:
                done[gid] = row
        if len(done) == len(generation_ids):
            return [done[gid] for gid in generation_ids]
        time.sleep(1.0)
    raise TimeoutError(f"Generations did not finish within {timeout_s:.0f}s: {set(generation_ids) - set(done)}")


# ── quality screens ─────────────────────────────────────────────────────


def _normalize_words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return [word for word in text.split() if word]


def word_error_rate(reference: str, hypothesis: str) -> float:
    ref, hyp = _normalize_words(reference), _normalize_words(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        current = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, start=1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (r != h))
        previous = current
    return previous[-1] / len(ref)


def waveform_checks(audio: np.ndarray, sample_rate: int) -> dict:
    mono = audio if audio.ndim == 1 else audio.mean(axis=1)
    finite = bool(np.isfinite(mono).all())
    peak = float(np.max(np.abs(mono))) if mono.size else 0.0
    rms = float(np.sqrt(np.mean(mono**2))) if mono.size else 0.0
    threshold = max(1e-3, 0.02 * peak)
    voiced = np.flatnonzero(np.abs(mono) > threshold)
    lead = float(voiced[0] / sample_rate) if voiced.size else None
    tail = float((mono.size - voiced[-1]) / sample_rate) if voiced.size else None
    return {
        "finite": finite,
        "peak": round(peak, 4),
        "rms": round(rms, 4),
        "leading_silence_s": None if lead is None else round(lead, 3),
        "trailing_silence_s": None if tail is None else round(tail, 3),
        "passed": finite and rms > 0.005 and peak < 0.999 and (lead or 0) < 1.5 and (tail or 0) < 2.5,
    }


# ── main ────────────────────────────────────────────────────────────────


def _ensure_designed_profile(base: str, brief: str) -> str:
    name = "VD qualification · " + brief[:40].rstrip()
    for profile in _request(base, "GET", "/profiles"):
        if profile["name"] == name:
            return profile["id"]
    created = _request(
        base,
        "POST",
        "/profiles",
        {"name": name, "language": "de", "voice_type": "designed", "design_prompt": brief,
         "description": "Created by backend.benchmarks.voice_design_http"},
    )
    return created["id"]


def run(args: argparse.Namespace) -> Path:
    base = args.base_url.rstrip("/")
    out_dir = Path(args.output) / datetime.now().strftime("%Y%m%d-%H%M%S")
    (out_dir / "audio").mkdir(parents=True, exist_ok=True)
    records_path = out_dir / "records.jsonl"
    profile_ids = [_ensure_designed_profile(base, brief) for brief in BRIEFS]
    rng = np.random.default_rng(args.seed)
    text_cursor = 0
    summary: list[dict] = []

    for config in args.configs:
        mode, batch_text = config.split(":")
        batch_size = int(batch_text)
        rows = []
        for index in range(args.rows + batch_size):  # first group is a warmup
            brief_index = index % len(BRIEFS)
            rows.append(
                {
                    "profile_id": profile_ids[brief_index],
                    "text": TEXTS[text_cursor % len(TEXTS)],
                    "language": "de",
                    "brief_index": brief_index,
                }
            )
            text_cursor += 1
        warmup, measured = rows[:batch_size], rows[batch_size:]
        groups = [warmup] + [measured[i : i + batch_size] for i in range(0, len(measured), batch_size)]
        config_records: list[dict] = []
        print(f"\n=== {config}: {len(measured)} measured rows (+{len(warmup)} warmup) ===", flush=True)
        for group_index, group in enumerate(groups):
            seed = int(rng.integers(0, 2**31 - 1))
            submitted = time.perf_counter()
            response = _request(
                base,
                "POST",
                "/generate/qwen-batch",
                {
                    "engine": "qwen_voice_design",
                    "batch_size": batch_size,
                    "optimization_mode": mode,
                    "source": "studio_voice_design",
                    "sort_by_length": False,
                    "items": [
                        {"profile_id": row["profile_id"], "text": row["text"], "language": "de", "seed": seed}
                        for row in group
                    ],
                },
            )
            ids = [g["id"] for g in response["generations"]]
            finished = _wait(base, ids, args.timeout)
            wall = time.perf_counter() - submitted
            for row, generation in zip(group, finished, strict=True):
                record = {
                    "config": config,
                    "mode": mode,
                    "batch_size": batch_size,
                    "warmup": group_index == 0,
                    "group_index": group_index,
                    "generation_id": generation["id"],
                    "status": generation["status"],
                    "error": generation.get("error"),
                    "seed": seed,
                    "brief_index": row["brief_index"],
                    "text_chars": len(row["text"]),
                    "text": row["text"],
                    "duration_s": generation.get("duration"),
                    "optimization_selected": generation.get("optimization_selected"),
                    "runtime_events": generation.get("runtime_events") or [],
                    "performance": generation.get("performance") or {},
                    "group_wall_s": round(wall, 3),
                }
                if generation["status"] == "completed":
                    wav = _request(base, "GET", f"/audio/{generation['id']}", timeout=120)
                    (out_dir / "audio" / f"{config.replace(':', '-B')}-{generation['id']}.wav").write_bytes(wav)
                    audio, sr = sf.read(io.BytesIO(wav), dtype="float32")
                    record["waveform"] = waveform_checks(audio, sr)
                    record["_wav"] = wav
                config_records.append(record)
            print(
                f"  group {group_index} ({'warmup' if group_index == 0 else 'measured'}): "
                f"{[r['status'] for r in config_records[-len(group):]]} wall={wall:.1f}s",
                flush=True,
            )

        # ASR after timing so Whisper never overlaps measured TTS work.
        for record in config_records:
            wav = record.pop("_wav", None)
            if wav is None or record["warmup"]:
                continue
            try:
                hypothesis = _transcribe(base, wav, "de", args.asr_model)
                record["asr_text"] = hypothesis
                record["wer"] = round(word_error_rate(record["text"], hypothesis), 4)
            except (urllib.error.URLError, KeyError, TimeoutError) as error:
                record["asr_error"] = str(error)
        with records_path.open("a", encoding="utf-8") as handle:
            for record in config_records:
                record.pop("_wav", None)
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        if not args.keep_history:
            # Audio is already copied under out_dir; keep the user's History clean.
            for record in config_records:
                with contextlib.suppress(urllib.error.URLError):
                    _request(base, "DELETE", f"/history/{record['generation_id']}")

        measured_records = [r for r in config_records if not r["warmup"]]
        completed = [r for r in measured_records if r["status"] == "completed"]
        per_frame = []
        seen_groups = set()
        for r in completed:
            perf = r["performance"]
            if batch_size == 1 and perf.get("batch_inference_ms_per_frame") is None:
                value = perf.get("inference_ms_per_frame")
            else:
                value = perf.get("batch_inference_ms_per_frame")
            if value is not None and r["group_index"] not in seen_groups:
                per_frame.append(value)
                seen_groups.add(r["group_index"])
        audio_seconds = sum(r["duration_s"] or 0 for r in completed)
        group_walls = {r["group_index"]: r["group_wall_s"] for r in completed}
        wall_seconds = sum(group_walls.values())
        wers = [r["wer"] for r in completed if "wer" in r]
        summary_row = {
            "config": config,
            "rows": len(measured_records),
            "completed": len(completed),
            "failed": len(measured_records) - len(completed),
            "median_ms_per_frame": round(statistics.median(per_frame), 3) if per_frame else None,
            "ms_per_frame_groups": [round(v, 3) for v in per_frame],
            "aggregate_rtf_wall": round(wall_seconds / audio_seconds, 3) if audio_seconds else None,
            "audio_seconds": round(audio_seconds, 2),
            "median_wer": round(statistics.median(wers), 4) if wers else None,
            "max_wer": round(max(wers), 4) if wers else None,
            "wer_over_0_2": sum(1 for w in wers if w > 0.2),
            "waveform_failures": sum(1 for r in completed if not r.get("waveform", {}).get("passed", False)),
            "fallback_events": sum(1 for r in completed for e in r["runtime_events"] if "allback" in e),
            "selected_modes": sorted({str(r["optimization_selected"]) for r in completed}),
        }
        summary.append(summary_row)
        print(json.dumps(summary_row, ensure_ascii=False), flush=True)

    if not args.keep_history:
        for profile_id in profile_ids:
            with contextlib.suppress(urllib.error.URLError):
                _request(base, "DELETE", f"/profiles/{profile_id}")
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [
        "# VoiceDesign HTTP qualification",
        "",
        f"- server: {base}",
        f"- rows per config: {args.rows} measured (+1 warmup group); ASR: whisper-{args.asr_model}",
        "- ms/frame: server-measured inference per generated acoustic frame (tensor batches: aggregate).",
        "- RTF here = summed group wall (submit→complete, incl. queue/persist) / generated audio.",
        "",
        "| config | ok/rows | median ms/frame | RTF (wall) | median WER | max WER | WER>0.2 | wave fails | fallbacks | selected |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in summary:
        lines.append(
            f"| {row['config']} | {row['completed']}/{row['rows']} | {row['median_ms_per_frame']} | "
            f"{row['aggregate_rtf_wall']} | {row['median_wer']} | {row['max_wer']} | {row['wer_over_0_2']} | "
            f"{row['waveform_failures']} | {row['fallback_events']} | {', '.join(row['selected_modes'])} |"
        )
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nResults: {out_dir}")
    return out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:17493")
    parser.add_argument("--configs", nargs="+", default=["upstream:1", "upstream:4"])
    parser.add_argument("--rows", type=int, default=8, help="measured rows per config")
    parser.add_argument("--seed", type=int, default=20261113)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--asr-model", default="small")
    parser.add_argument("--output", default="backend/tests/results/voice-design")
    parser.add_argument(
        "--keep-history",
        action="store_true",
        help="keep benchmark takes and draft profiles in Voicebox history (default: delete after recording)",
    )
    run(parser.parse_args())


if __name__ == "__main__":
    main()
