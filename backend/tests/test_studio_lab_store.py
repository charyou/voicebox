"""Studio Lab store: experiments, append-only feedback, evidence, sessions, reports.

The store is Studio-owned (tools/studio/lab_store.py, ADR-0007) and must work
without the TTS server; these tests use temporary folders only.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def lab():
    spec = importlib.util.spec_from_file_location("lab_store_under_test", ROOT / "tools" / "studio" / "lab_store.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _wav(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), np.zeros(2400, dtype="float32"), 24_000)


def _probe_run(results: Path) -> Path:
    run = results / "hypX-20261115"
    for name in ("base.wav", "merged.wav", "ref.wav"):
        _wav(run / "wav" / name)
    manifest = {
        "id": "hypX-merge",
        "title": "One model for design and direction?",
        "question": "Does the merged model keep identity?",
        "hypothesis": "H10B",
        "priority": 5,
        "listen_for": ["Same person as the reference?"],
        "arms": [
            {"id": "cv", "label": "CustomVoice", "role": "baseline", "method": "direct"},
            {"id": "t03", "label": "Merge t=0.3", "role": "candidate", "method": "hybrid"},
            {"id": "ref", "label": "Reference", "role": "reference"},
        ],
        "takes": [
            {"id": "base", "arm": "cv", "audio": {"file": "wav/base.wav"}},
            {"id": "merged", "arm": "t03", "audio": {"file": "wav/merged.wav"}},
            {"id": "ref", "arm": "ref", "audio": {"file": "wav/ref.wav"}},
        ],
        "trials": [
            {"id": "ab1", "kind": "ab", "a": "base", "b": "merged", "reference": "ref", "criterion": "identity"},
            {"id": "r1", "kind": "rate", "take": "merged", "criteria": ["naturalness", "usability"]},
            {"id": "id1", "kind": "identity", "take": "merged", "reference": "ref"},
        ],
    }
    (run / "experiment.json").write_text(json.dumps(manifest), encoding="utf-8")
    return run


@pytest.fixture
def store(lab, tmp_path: Path):
    results = tmp_path / "results"
    _probe_run(results)
    return lab.LabStore(root=tmp_path / "lab", research_roots=[results])


def test_probe_experiments_are_discovered_and_explain_themselves(store) -> None:
    overview = store.overview()
    assert Path(overview["root"]).name == "lab"
    [experiment] = overview["experiments"]
    assert experiment["id"] == "hypX-merge" and experiment["kind"] == "probe-run"
    assert experiment["progress"] == {"answered": 0, "total": 3}
    assert (Path(overview["root"]) / "README.md").is_file(), "agents find the layout next to the data"


def test_feedback_is_append_only_and_the_latest_answer_counts(store) -> None:
    store.add_feedback("hypX-merge", [{"kind": "choice", "trial_id": "ab1", "value": "base"}])
    store.add_feedback("hypX-merge", [{"kind": "choice", "trial_id": "ab1", "value": "merged", "comment": "closer"}])
    store.add_feedback("hypX-merge", [
        {"kind": "rating", "trial_id": "r1", "criterion": "naturalness", "value": 4},
        {"kind": "rating", "trial_id": "r1", "criterion": "usability", "value": "cannot_judge"},
        {"kind": "rating", "trial_id": "id1", "criterion": "identity", "value": 2},
    ])
    data = store.experiment("hypX-merge")
    assert len(data["feedback"]) == 5, "history is kept"
    arms = {arm["id"]: arm for arm in data["results"]["arms"]}
    assert arms["t03"]["wins"] == 1 and arms["cv"]["losses"] == 1, "only the latest choice counts"
    assert arms["t03"]["mean"] == {"naturalness": 4.0, "identity": 2.0}
    assert arms["t03"]["cannot_judge"] == 1
    assert data["results"]["progress"] == {"answered": 3, "total": 3}
    assert any(c.get("comment") == "closer" for c in data["results"]["comments"])
    assert isinstance(data["swap"]["ab1"], bool)
    assert data["criteria"]["pull"]["label"] == "Want to keep listening", "a teaser is rated by whether a stranger stays"


def test_feedback_validation(store, lab) -> None:
    for bad in (
        {"kind": "choice", "trial_id": "ab1", "value": "ref"},
        {"kind": "rating", "trial_id": "r1", "criterion": "identity", "value": 3},
        {"kind": "rating", "trial_id": "r1", "criterion": "naturalness", "value": 7},
        {"kind": "verdict", "value": "great"},
        {"kind": "comment"},
        {"kind": "choice", "trial_id": "nope", "value": "same"},
    ):
        with pytest.raises(lab.LabStoreError):
            store.add_feedback("hypX-merge", [bad])
    store.add_feedback("hypX-merge", [{"kind": "choice", "trial_id": "ab1", "value": "cannot_judge"}])
    store.add_feedback("hypX-merge", [{"kind": "verdict", "value": "promising", "comment": "build it"}])
    overview = store.overview()["experiments"][0]
    assert overview["status"] == "concluded" and overview["verdict"] == "promising"


def test_evidence_aggregates_per_method(store) -> None:
    store.add_feedback("hypX-merge", [
        {"kind": "choice", "trial_id": "ab1", "value": "merged"},
        {"kind": "rating", "trial_id": "r1", "criterion": "naturalness", "value": 5},
        {"kind": "flag", "take_id": "merged", "value": "interesting"},
    ])
    evidence = store.evidence()
    assert evidence["hybrid"]["positive"] == 2 and evidence["hybrid"]["flags"] == {"interesting": 1}
    assert evidence["direct"]["negative"] == 1
    assert evidence["hybrid"]["experiments"] == ["hypX-merge"]


def test_take_audio_stays_inside_the_run_folder(store, lab) -> None:
    assert store.take_audio("hypX-merge", "merged").name == "merged.wav"
    with pytest.raises(lab.LabStoreError):
        store.take_audio("hypX-merge", "unknown")
    with pytest.raises(lab.LabStoreError):
        store.create_experiment({"id": "evil", "title": "x", "takes": [{"id": "a", "audio": {"file": "../secret.wav"}}]})


def test_created_experiments_validate_and_are_editable(store, lab) -> None:
    created = store.create_experiment({
        "id": "lab-compare-1", "title": "Older: anchored vs nudged",
        "arms": [{"id": "anchored", "method": "anchored"}, {"id": "nudge", "method": "nudge"}],
        "takes": [{"id": "g1", "arm": "anchored", "audio": {"generation_id": "g1"}},
                  {"id": "g2", "arm": "nudge", "audio": {"generation_id": "g2"}}],
        "trials": [{"id": "ab", "kind": "ab", "a": "g1", "b": "g2"}],
    })
    assert created["editable"] and created["manifest"]["trials"][0]["blind"] is True
    updated = store.update_experiment("lab-compare-1", {"status": "in-progress", "id": "ignored"})
    assert updated["manifest"]["status"] == "in-progress" and updated["manifest"]["id"] == "lab-compare-1"
    with pytest.raises(lab.LabStoreError) as conflict:
        store.create_experiment({"id": "lab-compare-1", "title": "dup"})
    assert conflict.value.status == 409
    with pytest.raises(lab.LabStoreError):
        store.update_experiment("hypX-merge", {"status": "concluded"})
    with pytest.raises(lab.LabStoreError):
        store.create_experiment({"id": "bad", "title": "x", "trials": [{"id": "t", "kind": "rate", "take": "zzz"}]})


def test_sessions_guard_revisions_and_become_experiments(store, lab) -> None:
    first = store.save_session("s1", {"idea": "An older Bavarian science narrator", "rounds": [
        {"id": "r1", "kind": "describe", "takes": [{"generation_id": "g-a", "method": "describe"}]},
        {"id": "r2", "kind": "refine", "wish": "a bit younger", "takes": [
            {"generation_id": "g-b", "method": "anchored", "parent_ids": ["g-a"]},
            {"generation_id": "g-c", "method": "nudge", "parent_ids": ["g-a"]},
        ]},
    ]})
    assert first["revision"] == 1 and first["title"] == "An older Bavarian science narrator"
    with pytest.raises(lab.LabStoreError) as stale:
        store.save_session("s1", {**first, "revision": 0})
    assert stale.value.status == 409
    second = store.save_session("s1", {**first, "notes": "keep B"})
    assert second["revision"] == 2 and second["created_at"] == first["created_at"]
    experiment = store.experiment("lab-s1")["manifest"]
    assert {arm["id"] for arm in experiment["arms"]} == {"describe", "anchored", "nudge"}
    trial_b = next(t for t in experiment["trials"] if t["take"] == "g-b")
    assert trial_b["criteria"] == ["fit", "naturalness", "identity"] and trial_b["reference"] == "g-a"
    store.add_feedback("lab-s1", [{"kind": "rating", "trial_id": "t-g-b", "criterion": "identity", "value": 5}])
    assert store.evidence()["anchored"]["positive"] == 1
    assert store.list_sessions()[0]["takes"] == 3
    store.delete_session("s1")
    assert store.list_sessions() == []


def test_report_is_a_self_contained_zip(store) -> None:
    store.add_feedback("hypX-merge", [
        {"kind": "verdict", "value": "inconclusive", "comment": "needs <more> takes"},
    ])
    name, payload = store.export_report("hypX-merge")
    assert name.startswith("hypX-merge-") and name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = set(archive.namelist())
        report = archive.read("report.html").decode()
    assert {"report.html", "results.json", "audio/merged.wav"} <= names
    assert "needs &lt;more&gt; takes" in report and "src='audio/merged.wav'" in report
    assert (store.root / "reports" / name).is_file()


def test_companion_serves_lab_routes_behind_the_token(lab, store, tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("studio_app_lab_test", ROOT / "tools" / "studio" / "app.py")
    studio = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = studio
    spec.loader.exec_module(studio)
    handler = studio._backend_control_handler("http://127.0.0.1:9", "secret", lab_store=store)
    server = studio.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    import threading

    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    headers = {"X-Voicebox-Studio-Token": "secret"}
    try:
        assert studio.httpx.get(f"{base}/lab/overview").status_code == 403
        overview = studio.httpx.get(f"{base}/lab/overview", headers=headers).json()
        assert overview["experiments"][0]["id"] == "hypX-merge"
        posted = studio.httpx.post(f"{base}/lab/experiments/hypX-merge/feedback", headers=headers,
                                   json={"kind": "choice", "trial_id": "ab1", "value": "same"})
        assert posted.status_code == 200 and posted.json()["events"][0]["value"] == "same"
        bad = studio.httpx.post(f"{base}/lab/experiments/hypX-merge/feedback", headers=headers,
                                json={"kind": "choice", "trial_id": "ab1", "value": "x"})
        assert bad.status_code == 400
        audio = studio.httpx.get(f"{base}/lab/experiments/hypX-merge/audio/base", headers=headers)
        assert audio.status_code == 200 and audio.content[:4] == b"RIFF"
        assert audio.headers["accept-ranges"] == "bytes"
        # a player that seeks asks for a range: without 206 the browser jumps back to the start
        part = studio.httpx.get(f"{base}/lab/experiments/hypX-merge/audio/base", headers={**headers, "Range": "bytes=4-11"})
        assert part.status_code == 206
        assert part.content == audio.content[4:12]
        saved = studio.httpx.put(f"{base}/lab/sessions/s9", headers=headers, json={"idea": "test"}).json()
        assert saved["revision"] == 1
        assert studio.httpx.put(f"{base}/lab/sessions/s9", headers=headers, json={"idea": "x"}).status_code == 409
        assert studio.httpx.delete(f"{base}/lab/sessions/s9", headers=headers).status_code == 200
        report = studio.httpx.get(f"{base}/lab/experiments/hypX-merge/report", headers=headers)
        assert report.status_code == 200 and report.headers["content-type"] == "application/zip"
        events = studio.httpx.get(f"{base}/lab/feedback", headers=headers).json()["events"]
        assert [event["value"] for event in events] == ["same"]
    finally:
        server.shutdown()
        server.server_close()


def test_lab_flag_pairs_become_blind_ab_trials_with_variant_arms(store) -> None:
    store.save_session("s2", {"idea": "x", "rounds": [{"id": "r", "kind": "cast", "takes": [
        {"generation_id": "en1", "method": "describe", "variant": "brief-en"},
        {"generation_id": "zh1", "method": "describe", "variant": "brief-zh"},
    ], "pairs": [{"a": "en1", "b": "zh1", "factor": "brief language"}]}]})
    manifest = store.experiment("lab-s2")["manifest"]
    assert {arm["id"] for arm in manifest["arms"]} == {"describe.brief-en", "describe.brief-zh"}
    pair = next(trial for trial in manifest["trials"] if trial["kind"] == "ab")
    assert pair["a"] == "en1" and pair["blind"] is True
    store.add_feedback("lab-s2", [{"kind": "choice", "trial_id": pair["id"], "value": "zh1"}])
    assert store.evidence()["describe.brief-zh"]["positive"] == 1


def test_refined_takes_keep_their_reference_when_rounds_are_newest_first(store) -> None:
    """The Lab stores the newest round first: the parent is visited after its child."""
    store.save_session("s3", {"idea": "x", "rounds": [
        {"id": "r2", "kind": "refine", "takes": [
            {"generation_id": "child", "method": "direct", "parent_ids": ["parent"]},
            {"generation_id": "orphan", "method": "direct", "parent_ids": ["not-in-this-session"]},
        ]},
        {"id": "r1", "kind": "describe", "takes": [{"generation_id": "parent", "method": "describe"}]},
    ]})
    trials = {trial["take"]: trial for trial in store.experiment("lab-s3")["manifest"]["trials"]}
    assert trials["child"]["reference"] == "parent"
    assert "identity" in trials["child"]["criteria"]
    # without an audible reference the identity question is not asked at all
    assert "reference" not in trials["orphan"]
    assert trials["orphan"]["criteria"] == ["fit", "naturalness"]

