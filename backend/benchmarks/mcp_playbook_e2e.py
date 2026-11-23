"""Run the MCP playbook examples end to end against the live server (session 23).

Executes what `voicebox.voice_guide(purpose="workflows")` tells an agent to do,
through a real MCP client: capabilities -> design two takes -> wait -> analysis ->
transcribe by take id -> Hybrid design -> Hybrid direction on that take ->
"older" recipe on CustomVoice -> list_takes -> keep_voice. Nothing is played on
the speakers (`speak` is not called). Everything the run creates (drafts, takes,
the kept voice) is deleted afterwards unless ``--keep``.

    backend\\venv\\Scripts\\python.exe -m backend.benchmarks.mcp_playbook_e2e
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import time
import urllib.error
from pathlib import Path

from backend.benchmarks.voice_design_http import _request

RESULTS = Path(__file__).resolve().parents[2] / "backend" / "tests" / "results" / "expressive" / "u23-served-20261123"
SCRIPT = ("Guten Abend und herzlich willkommen. Schön, dass Sie heute bei uns sind. Nehmen Sie sich ruhig Zeit, "
          "schauen Sie sich um, und wenn Sie eine Frage haben, bin ich gleich für Sie da.")


async def run(args) -> dict:
    from fastmcp import Client

    log: list[dict] = []
    created_profiles: list[str] = []
    takes: list[str] = []

    async with Client(f"{args.base_url}/mcp") as client:
        async def call(tool: str, **arguments):
            started = time.perf_counter()
            result = await client.call_tool(tool, arguments)
            data = result.data
            log.append({"tool": tool, "seconds": round(time.perf_counter() - started, 2),
                        "arguments": json.loads(json.dumps(arguments, ensure_ascii=False))})
            return data

        async def wait(ids: list[str]) -> list[dict]:
            await call("voicebox.generation_status", generation_id=ids[-1], wait_seconds=120)
            return [await call("voicebox.generation_status", generation_id=gid, wait_seconds=60) for gid in ids]

        capabilities = await call("voicebox.capabilities")
        guide = await call("voicebox.voice_guide", purpose="workflows")
        design = await call("voicebox.design_voices", language="de", takes=[
            {"instruct": "A woman around fifty, native German speaker. Warm, slightly husky alto voice, calm measured pace, friendly.",
             "text": SCRIPT},
            {"instruct": "A man in his late sixties, native German speaker. Aged voice: thinner, slightly rough, slow tempo, gentle.",
             "text": SCRIPT}])
        created_profiles.append(design["draft_profile_id"])
        takes += design["generation_ids"]
        design_status = await wait(design["generation_ids"])
        analysis = [await call("voicebox.voice_analysis", generation_id=gid) for gid in design["generation_ids"]]
        transcript = await call("voicebox.transcribe", generation_id=design["generation_ids"][0], language="de")

        hybrid = await call("voicebox.lab_takes", engine="qwen_hybrid", language="de", brief="MCP playbook check: hybrid",
                            takes=[{"text": SCRIPT, "instruct": "A German man in his forties with a warm, deep baritone voice. Calm, confident."}])
        created_profiles.append(hybrid["draft_profile_id"])
        takes += hybrid["generation_ids"]
        hybrid_status = await wait(hybrid["generation_ids"])
        directed = await call("voicebox.lab_takes", engine="qwen_hybrid", language="de", draft_profile_id=hybrid["draft_profile_id"],
                              takes=[{"text": "Und jetzt: die Nachrichten des Tages!", "instruct": "Speak with growing excitement and joy, energetic.",
                                      "speaker": {"sources": [{"generation_id": hybrid["generation_ids"][0]}]}}])
        takes += directed["generation_ids"]
        directed_status = await wait(directed["generation_ids"])
        older = await call("voicebox.lab_takes", engine="qwen_custom_voice", language="de", draft_profile_id=hybrid["draft_profile_id"],
                           takes=[{"text": "Früher war hier alles ein bisschen ruhiger.",
                                   "speaker": {"sources": [{"generation_id": hybrid["generation_ids"][0]}], "moves": {"age": 1.0}}}])
        takes += older["generation_ids"]
        older_status = await wait(older["generation_ids"])
        directed_analysis = await call("voicebox.voice_analysis", generation_id=directed["generation_ids"][0])
        listing = await call("voicebox.list_takes", profile=hybrid["draft_profile_id"], limit=10)
        kept = await call("voicebox.keep_voice", generation_id=design["generation_ids"][0], name=f"MCP playbook check {int(time.time())}",
                          description="Created by backend.benchmarks.mcp_playbook_e2e; safe to delete.")
        created_profiles.append(kept["profile_id"])
        saved = await call("voicebox.list_profiles", kind="saved")

    from backend.benchmarks.voice_design_http import word_error_rate

    report = {
        "engines": {e["engine"]: {"maturity": e["maturity"], "downloaded": e["downloaded"]} for e in capabilities["engines"]},
        "guides": [g["id"] for g in guide["guides"]],
        "design": [{"status": s["status"], "duration": s["duration"], "gender": a.get("gender", {}).get("side"),
                    "flip_suspected": a.get("gender", {}).get("flip_suspected")} for s, a in zip(design_status, analysis, strict=True)],
        "transcript_wer": round(word_error_rate(transcript["intended_text"], transcript["text"]), 3),
        "hybrid_design": {"status": hybrid_status[0]["status"], "duration": hybrid_status[0]["duration"], "engine": hybrid_status[0]["engine"]},
        "hybrid_directed": {"status": directed_status[0]["status"], "duration": directed_status[0]["duration"],
                            "identity": directed_analysis.get("identity")},
        "older_recipe": {"status": older_status[0]["status"], "duration": older_status[0]["duration"]},
        "list_takes": len(listing["takes"]), "kept_voice_listed": any(p["id"] == kept["profile_id"] for p in saved["profiles"]),
        "tool_calls": len(log), "seconds_total": round(sum(entry["seconds"] for entry in log), 1), "calls": log,
    }
    if not args.keep:
        for gid in takes:
            with contextlib.suppress(urllib.error.URLError):
                _request(args.base_url, "DELETE", f"/history/{gid}")
        for pid in created_profiles:
            with contextlib.suppress(urllib.error.URLError):
                _request(args.base_url, "DELETE", f"/profiles/{pid}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:17493")
    parser.add_argument("--keep", action="store_true", help="keep the drafts, takes and the saved voice")
    args = parser.parse_args()
    report = asyncio.run(run(args))
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "mcp-playbook-e2e.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "calls"}, indent=1, ensure_ascii=False))
    for entry in report["calls"]:
        print(f"  {entry['tool']:<28} {entry['seconds']:>6.1f} s")


if __name__ == "__main__":
    main()
