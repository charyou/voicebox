"""Studio audiogram export (tools/studio/audiogram.py): cue sheet + audio -> frames.

The tool is Studio-owned and must work without the TTS server or an engine; these tests use a synthetic signal
and temporary folders only. Encoding (ffmpeg) is not exercised here.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def audiogram():
    spec = importlib.util.spec_from_file_location("audiogram_under_test", ROOT / "tools" / "studio" / "audiogram.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def piece(tmp_path_factory):
    """Four seconds: a tone, a pause, a louder tone."""
    sr = 24000
    t = np.arange(4 * sr) / sr
    audio = np.zeros(4 * sr, dtype=np.float32)
    audio[: int(1.5 * sr)] = 0.2 * np.sin(2 * np.pi * 180 * t[: int(1.5 * sr)])
    audio[2 * sr :] = 0.5 * np.sin(2 * np.pi * 320 * t[2 * sr :])
    path = tmp_path_factory.mktemp("audiogram") / "piece.wav"
    sf.write(str(path), audio, sr)
    spec = {"title": "Test", "disclosure": "synthetic",
            "speakers": {"a": {"label": "Anna", "style": "line"}, "b": {"label": "Die Stimme", "style": "orb"}},
            "cues": [{"start": 0.0, "end": 1.5, "speaker": "a", "text": "Eins zwei drei."},
                     {"start": 2.0, "end": 4.0, "speaker": "b", "text": "Vier fünf sechs sieben.", "mood": "shout", "text_start": 2.4, "event": "lacht"}],
            "counters": [{"label": "ZEIT", "start": 0.5}]}
    return path, spec


def test_word_times_follow_the_cue_and_stay_ordered(audiogram, piece):
    path, spec = piece
    gram = audiogram.Audiogram(path, spec, "square")
    first, second = gram.cues
    words = first["_words"]
    assert [word for word, _a, _b in words] == ["Eins", "zwei", "drei."]
    assert all(a <= b for _w, a, b in words)
    assert all(words[i][2] <= words[i + 1][1] + 1e-6 for i in range(len(words) - 1))
    assert words[0][1] >= first["start"]
    assert words[-1][2] <= first["end"] + 1e-6
    assert second["_words"][0][1] >= second["text_start"]  # speech begins after the non-verbal event


def test_chunks_split_long_lines_at_sentence_ends(audiogram):
    timed = [(word, i * 0.1, i * 0.1 + 0.1) for i, word in enumerate(["Das", "ist", "ein", "Satz.", "Und", "noch", "ein", "deutlich", "längerer", "zweiter", "Satz", "hier."])]
    parts = audiogram.chunks(timed, 20)
    assert len(parts) >= 2
    assert [word for part in parts for word, _a, _b in part] == [word for word, _a, _b in timed]
    assert parts[0][-1][0].endswith(".")


@pytest.mark.parametrize("fmt", ["short", "landscape", "square"])
def test_frames_have_the_format_size_and_react_to_the_audio(audiogram, piece, fmt):
    path, spec = piece
    gram = audiogram.Audiogram(path, spec, fmt)
    silent, loud = np.asarray(gram.frame(1.75)), np.asarray(gram.frame(3.0))
    assert loud.shape == (audiogram.FORMATS[fmt][1], audiogram.FORMATS[fmt][0], 3)
    assert loud.astype(np.int64).sum() > silent.astype(np.int64).sum()  # the stage lights up while a voice speaks


def test_a_take_without_a_spec_is_one_cue(audiogram, piece):
    path, _spec = piece
    gram = audiogram.Audiogram(path, {"speakers": {"voice": {"label": "Emma"}}, "cues": []}, "square")
    gram.cues[0]["text"] = "Ein einzelner Satz."
    gram.set_texts()
    assert len(gram.cues) == 1
    assert len(gram.cues[0]["_words"]) == 3
    assert np.asarray(gram.frame(0.5)).shape == (1080, 1080, 3)


def test_subtitles_are_subrip_with_speakers_and_events(audiogram, piece):
    path, spec = piece
    text = audiogram.Audiogram(path, spec, "square").subtitles()
    blocks = [block.splitlines() for block in text.strip().split("\n\n")]
    assert [block[0] for block in blocks] == [str(n) for n in range(1, len(blocks) + 1)]
    assert blocks[0][1].startswith("00:00:00,")
    assert " --> " in blocks[0][1]
    assert blocks[0][2] == "Anna: Eins zwei drei."
    assert "Die Stimme: [lacht]" in text  # the non-verbal event before the second speaker's words
    starts = [block[1].split(" --> ")[0] for block in blocks]
    assert starts == sorted(starts)


def test_a_frame_depends_only_on_its_time(audiogram, piece):
    """Parallel workers draw stretches of one video: a frame must not depend on what was drawn before it."""
    path, spec = piece
    one, other = audiogram.Audiogram(path, spec, "square"), audiogram.Audiogram(path, spec, "square")
    for t in (0.2, 2.6, 3.1):  # the shouted cue shakes the stage and jitters the ring: both use noise
        one.frame(t)
    for t in (3.1, 2.6):
        assert np.array_equal(np.asarray(one.frame(t)), np.asarray(other.frame(t)))
    assert one.frame_range(1.0, 2.0) == (30, 60)


def test_a_worker_gets_the_spec_as_used_without_derived_fields(audiogram, piece):
    path, _spec = piece
    gram = audiogram.Audiogram(path, {"speakers": {"voice": {"label": "Emma"}}, "cues": []}, "square")
    gram.cues[0]["text"] = "Set after loading."
    gram.set_texts()
    spec = gram.worker_spec()
    assert spec["cues"][0]["text"] == "Set after loading."
    assert not [key for cue in spec["cues"] for key in cue if key.startswith("_")]
    json.dumps(spec)  # it travels to the worker as a file


def test_measured_word_times_replace_the_estimate(audiogram, piece):
    path, spec = piece
    spec = {**spec, "cues": [dict(cue) for cue in spec["cues"]]}
    spec["cues"][0]["words"] = [["Eins", 0.1, 0.3], ["zwei", 0.5, 0.7], ["drei.", 1.0, 1.4]]
    gram = audiogram.Audiogram(path, spec, "square")
    assert gram.cues[0]["_words"] == [("Eins", 0.1, 0.3), ("zwei", 0.5, 0.7), ("drei.", 1.0, 1.4)]
    spec["cues"][0]["words"] = [["Eins", 0.1, 0.3]]  # does not fit the text: the estimate is used
    assert len(audiogram.Audiogram(path, spec, "square").cues[0]["_words"]) == 3


def _fresh_stage(audiogram, monkeypatch, wanted):
    monkeypatch.setenv("VOICEBOX_STUDIO_VIDEO_STAGE", wanted)
    monkeypatch.setitem(audiogram._STAGE, "kernel", None)
    monkeypatch.setitem(audiogram._STAGE, "name", None)
    monkeypatch.setitem(audiogram._STAGE, "why", "")


@pytest.mark.parametrize("fmt", ["short", "landscape"])
def test_the_fused_stage_draws_the_numpy_picture(audiogram, piece, monkeypatch, fmt):
    pytest.importorskip("numba")
    path, spec = piece
    spec = {**spec, "cues": [dict(cue) for cue in spec["cues"]]}
    spec["speakers"] = {**spec["speakers"], "a": {**spec["speakers"]["a"], "style": "orb"}}
    spec["cues"][0]["mood"] = "whisper"  # dashed rings; the second cue shouts (jitter, shake)
    times = (0.6, 1.2, 1.75, 2.5, 3.1)
    _fresh_stage(audiogram, monkeypatch, "numpy")
    gram = audiogram.Audiogram(path, spec, fmt)
    reference = [np.asarray(gram.frame(t)).astype(np.int16) for t in times]
    assert audiogram.stage_name() == "numpy"
    _fresh_stage(audiogram, monkeypatch, "auto")
    assert audiogram.stage_name() == "numba"
    fused = [np.asarray(gram.frame(t)).astype(np.int16) for t in times]
    for a, b in zip(reference, fused, strict=True):
        assert np.abs(a - b).max() <= 2  # float rounding only
    assert np.abs(reference[3] - reference[1]).max() > 50  # and the frames do differ over time


def test_a_failing_kernel_falls_back_to_numpy_and_says_so(audiogram, piece, monkeypatch, capsys):
    path, spec = piece
    _fresh_stage(audiogram, monkeypatch, "numpy")
    gram = audiogram.Audiogram(path, spec, "square")
    reference = np.asarray(gram.frame(3.0))

    def broken(*args):
        raise RuntimeError("no kernel today")

    monkeypatch.setitem(audiogram._STAGE, "kernel", broken)
    monkeypatch.setitem(audiogram._STAGE, "name", "numba")
    assert np.array_equal(np.asarray(gram.frame(3.0)), reference)
    assert audiogram.stage_name() == "numpy"
    assert "numba stage failed" in capsys.readouterr().err


def test_a_worker_process_draws_with_the_fused_stage(audiogram, piece, tmp_path, monkeypatch):
    """Workers run this file as a script (``__main__``): the optimized path must work there too, not silently fall back."""
    pytest.importorskip("numba")
    if shutil.which("ffmpeg") is None:
        pytest.skip("needs ffmpeg")
    path, spec = piece
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    env = {**os.environ, "VOICEBOX_STUDIO_VIDEO_STAGE": "auto"}
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "studio" / "audiogram.py"), "--audio", str(path), "--spec", str(spec_path),
                             "--format", "square", "--frames", "0:3", "--out", str(tmp_path / "part.mp4")],
                            capture_output=True, text=True, env=env, timeout=300, check=False)
    assert result.returncode == 0, result.stderr
    assert "audiogram: stage numba" in result.stderr
    assert (tmp_path / "part.mp4").stat().st_size > 0
