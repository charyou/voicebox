"""Graduate the heard event prefixes of research sessions 24-25 into the server's expression-asset store.

The laughs and the sob that the North-Star production used (LEARNINGS L-2026-11-36..48) live as ``.pt`` files in the
ignored research results. This copies them - codes plus provenance - into ``<data dir>/expression-assets`` so the
served engine (ADR-0010) and the Creator can use them. Assets of cloned real voices are not exported.

    python -m backend.benchmarks.export_expression_assets --data-dir "%APPDATA%\\sh.voicebox.app"

Idempotent: asset ids are fixed, an existing asset is overwritten with the same content. CPU only.
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "tests" / "results" / "expressive"
LAUGH_RUN = "x24-laughter-20261124"
SHOWCASE_RUN = "ns25-showcase-20261124"

# file, asset id, register, kind, label, voice key, gender, what the owner heard
EVENTS = [
    ("prefix-sob.pt", "sob-markus", "sob", "event", "Sob (Markus)", "markus", "m",
     "session 24: crying with this prefix heard 5/5 for expression; the speaker changes under full replay"),
    ("prefix-own-old.pt", "laugh-old-long", "laugh", "event", "Long laugh (old man)", "old", "m", "session 24: own laughs heard as real laughter"),
    ("prefix-own-jakob.pt", "laugh-jakob-long", "laugh", "event", "Laugh (Jakob)", "jakob", "m", "session 24: own laughs heard as real laughter"),
    ("prefix-giggle.pt", "laugh-jakob-giggle", "laugh", "event", "Short giggle (Jakob)", "jakob", "m", "session 24"),
    ("prefix-own-emma.pt", "laugh-emma", "laugh", "event", "Laugh (Emma)", "emma", "f", "session 24: mined own laugh"),
    ("prefix-laugh.pt", "laugh-man-short", "laugh", "event", "Short laugh (designed man)", "", "m", "session 24: donor laugh"),
]
VOICE_PREFIX = {"emma": "55837816", "jakob": "658fcad1", "old": "80d8ff5a", "markus": "8af529c3"}


def _profiles(api: str | None) -> dict[str, dict]:
    if not api:
        return {}
    try:
        with urllib.request.urlopen(f"{api.rstrip('/')}/profiles", timeout=10) as response:
            return {p["id"]: p for p in json.loads(response.read())}
    except OSError:
        return {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, help="the Voicebox server's data directory")
    parser.add_argument("--api", default="http://127.0.0.1:17493", help="server URL to resolve the donors' voice profiles (optional)")
    args = parser.parse_args()

    import torch

    from backend import config
    from backend.services import expression

    config.set_data_dir(args.data_dir)
    profiles = _profiles(args.api)

    def voice(key: str) -> tuple[str | None, str]:
        prefix = VOICE_PREFIX.get(key)
        match = next((p for pid, p in profiles.items() if prefix and pid.startswith(prefix)), None)
        return (match["id"], match["name"]) if match else (None, key)

    written = []
    for file, asset_id, register, kind, label, voice_key, gender, heard in EVENTS:
        path = RESULTS / LAUGH_RUN / file
        if not path.is_file():
            print(f"skip {asset_id}: {path} is missing")
            continue
        item = torch.load(path, map_location="cpu")
        profile_id, name = voice(voice_key)
        meta = expression.save_asset(
            item["codes"].numpy(), register=register, kind=kind, label=label, language="de", gender=gender,
            voice_profile_id=profile_id, voice_name=name, heard=heard, asset_id=asset_id,
            source={"run": LAUGH_RUN, "file": file, "take": str(item.get("source", "")), "engine": "hybrid t=0.3", "method": "research harness"},
        )
        written.append(meta)
        print(f"{asset_id}: {meta['frames']} frames ({meta['seconds']} s), voice {name}")

    assets = RESULTS / SHOWCASE_RUN / "assets.pt"
    if assets.is_file():
        store = torch.load(assets, map_location="cpu")
        whisper = store.get("refs", {}).get("whisper_jule")
        if whisper is not None:
            profile_id, name = voice("emma")
            meta = expression.save_asset(
                whisper["codes"].numpy(), register="whisper", kind="performance", label="Whispered sentence (Emma)", text=whisper["text"],
                language="de", gender="f", voice_profile_id=profile_id, voice_name=name, asset_id="whisper-emma-example",
                heard="session 25: whispering by this re-voiced reference heard 5/5/5 on the clone",
                source={"run": SHOWCASE_RUN, "key": "whisper_jule", "note": str(whisper.get("source", "")), "engine": "hybrid t=0.3"},
            )
            written.append(meta)
            print(f"whisper-emma-example: {meta['frames']} frames")
    print(f"{len(written)} assets in {expression.assets_dir()}")


if __name__ == "__main__":
    main()
