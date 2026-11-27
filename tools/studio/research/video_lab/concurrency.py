"""TTS on the test server (port 17494) alone, then while a GPU (OpenGL) video render runs; and the render alone.

Uses a designed profile on the scratch test server (its own data dir), engine qwen_voice_design, B2 batch of four
German sentences. Reports server-measured generation times and wall times; any failure is printed, not hidden.
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:17494"
repo, cut, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
lab = Path(__file__).parent
TEXTS = ["Eine ganze Stadt lang fließen die beiden nebeneinander her.", "Zwischen ihnen Dächer, Türme und Straßenbahnen.",
         "Sie sehen sich nicht, aber Wasser hört gut.", "Am Ende der Stadt treffen sie sich und werden ein Fluss."]


def call(method, path, body=None, timeout=600):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        raise SystemExit(f"{method} {path} -> {error.code}: {error.read()[:300]!r}") from error


profiles = call("GET", "/profiles")
profile = next((p for p in profiles if p["name"] == "lab-concurrency"), None) or call(
    "POST", "/profiles", {"name": "lab-concurrency", "language": "de", "voice_type": "designed",
                          "design_prompt": "A calm, warm male narrator in his forties, clear German diction.",
                          "description": "lab test voice"})


def tts(label, seed):
    start = time.perf_counter()
    job = call("POST", "/generate/qwen-batch", {"engine": "qwen_voice_design", "batch_size": 2, "source": "qwen_batch",
                                                 "items": [{"profile_id": profile["id"], "text": t, "language": "de", "seed": seed}
                                                           for k, t in enumerate(TEXTS)]})
    ids = [g["id"] for g in job.get("generations", job.get("items", []))] if isinstance(job, dict) else []
    deadline = time.time() + 900
    records = {}
    while ids and time.time() < deadline:
        records = {i: call("GET", f"/history/{i}") for i in ids}
        if all(r.get("status") in ("completed", "failed") for r in records.values()):
            break
        time.sleep(0.5)
    wall = time.perf_counter() - start
    status = [r.get("status") for r in records.values()]
    audio = sum(float(r.get("duration") or 0) for r in records.values())
    print(json.dumps({"tts": label, "wall_s": round(wall, 1), "audio_s": round(audio, 1), "status": status,
                      "raw_keys": list(job.keys())[:6] if isinstance(job, dict) else None}), flush=True)
    return wall


def render(label, end_s=60):
    start = time.perf_counter()
    result = subprocess.run(check=False, args=[sys.executable, str(lab / "full_export.py"), str(repo), str(cut), str(out), "short", "gl", "1", "x264", "0", str(end_s)],
                            capture_output=True, text=True)
    print(json.dumps({"render": label, "wall_s": round(time.perf_counter() - start, 1), "rc": result.returncode,
                      "tail": (result.stdout + result.stderr).strip()[-300:]}), flush=True)


VARIANT = sys.argv[4] if len(sys.argv) > 4 else "gl"
WORKERS = sys.argv[5] if len(sys.argv) > 5 else "1"
PY = sys.argv[6] if len(sys.argv) > 6 else sys.executable
tts("alone", 400)
proc = subprocess.Popen([PY, str(lab / "full_export.py"), str(repo), str(cut), str(out), "short", VARIANT, WORKERS, "x264", "0", "60"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(5)
tts(f"during {VARIANT} x{WORKERS} render", 500)
output = proc.communicate()[0]
print(json.dumps({"render": f"{VARIANT} x{WORKERS} during TTS", "rc": proc.returncode, "tail": output.strip()[-200:]}), flush=True)
