"""Join Listening Lab feedback with experiment manifests into one readable digest.

Reads the Studio Lab store files directly (no server needed) and prints, per
experiment: question, arms, every trial with the takes' arms / labels / automated
metrics, the latest answer per criterion and every comment in order.

    python -m backend.benchmarks.listening_digest [--out digest.md] [--only s23-]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "studio"))

from lab_store import LabStore, latest_answers, side_swap  # noqa: E402


def _short(value, limit=110):
    text = str(value) if value is not None else ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _metrics(take):
    out = []
    for key, value in (take.get("metrics") or {}).items():
        if isinstance(value, float):
            value = round(value, 3)
        if value is not None and not isinstance(value, (dict, list)):
            out.append(f"{key}={value}")
    return " ".join(out)


def digest(store: LabStore, only: str | None) -> str:
    lines: list[str] = []
    manifests = store._all_manifests()
    for experiment_id in sorted(manifests):
        if only and only not in experiment_id:
            continue
        manifest, _ = manifests[experiment_id]
        events = store.feedback(experiment_id)
        if not events:
            continue
        takes = {t["id"]: t for t in manifest.get("takes", [])}
        arms = {a["id"]: a for a in manifest.get("arms", [])}
        trials = {t["id"]: t for t in manifest.get("trials", [])}
        latest = latest_answers(events)
        lines += [f"\n# {experiment_id} — {manifest.get('title', '')}  [{manifest.get('hypothesis', '')}]",
                  f"Q: {_short(manifest.get('question'), 400)}",
                  f"promising_if: {_short(manifest.get('promising_if'), 300)}",
                  f"automated: {_short((manifest.get('automated') or {}).get('summary'), 400)}",
                  "arms: " + "; ".join(f"{a['id']} ({a.get('role', '')}, {a.get('method', '')}): {_short(a.get('label'), 60)}" for a in arms.values()),
                  f"events: {len(events)}, first {events[0].get('at')}, last {events[-1].get('at')}"]

        def take_line(take_id, takes=takes):
            take = takes.get(take_id) or {}
            return f"{take_id} [{take.get('arm', '?')}] {_short(take.get('label'), 70)} | {_metrics(take)}"

        answered = set()
        for event in events:
            trial_id = event.get("trial_id") or "-"
            if trial_id in answered:
                continue
            answered.add(trial_id)
            trial = trials.get(trial_id, {})
            lines.append(f"\n## trial {trial_id} ({trial.get('kind', '?')}; {trial.get('criterion') or ','.join(trial.get('criteria') or [])}) {_short(trial.get('question'), 160)}")
            # Comments say "A"/"B" as *displayed*: the store swaps sides per trial (blind).
            swapped = trial.get("kind") == "ab" and side_swap(experiment_id, trial_id)
            shown = {"a": "shown B", "b": "shown A"} if swapped else {"a": "shown A", "b": "shown B"}
            for role in ("a", "b", "take", "reference"):
                if trial.get(role):
                    name = shown[role] if trial.get("kind") == "ab" and role in shown else role
                    lines.append(f"   {name}: {take_line(trial[role])}")
            for (tid, criterion, rater), event2 in latest.items():
                if tid != trial_id:
                    continue
                value = event2.get("value")
                if value in takes:
                    value = f"{value} [{takes[value].get('arm')}]"
                lines.append(f"   -> {event2.get('kind')} {criterion or ''}: {value}  ({rater})")
            for event2 in events:
                if (event2.get("trial_id") or "-") == trial_id:
                    if event2.get("comment"):
                        lines.append(f"   \" {event2.get('kind')}/{event2.get('criterion') or ''}={event2.get('value', '')}: {event2['comment']}")
                    if event2.get("kind") in ("flag", "verdict") and not event2.get("comment"):
                        lines.append(f"   ! {event2.get('kind')}: {event2.get('value')} take={event2.get('take_id', '')}")
        unanswered = [t for t in trials if t not in answered]
        if unanswered:
            lines.append(f"\nUNANSWERED trials ({len(unanswered)}): {', '.join(unanswered)}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--only")
    args = parser.parse_args()
    text = digest(LabStore(ROOT / "data" / "studio-lab", [ROOT / "backend" / "tests" / "results" / "expressive"]), args.only)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out} ({len(text)} chars)")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
