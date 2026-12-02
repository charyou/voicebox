"""Creator moments and shorts (ADR-0019): moments marked while listening and anchored to passages, the director as
teaser editor (its answers checked), shorts made from moments of anywhere in the work - their montage, transitions,
cut points inside a passage, passages left out, a bed of the work's music -, a short that never changes when its
chapter is mixed again, its own undo, exports and the video's headline. End to end against fakes (no GPU, no network).
"""

from __future__ import annotations

import importlib
import itertools
import json
import re
import wave
from pathlib import Path

import numpy as np
import pytest

from . import test_studio_creator as base

C = base.C
st, ex, mu = C["store"], C["exports"], C["music"]
mo = importlib.import_module("voicebox_studio_creator.moments")
wait_for = base.wait_for


class MomentAssistant(base.FakeAssistant):
    """The fake assistant, also as teaser editor: it answers from the numbered passages of the prompt."""

    def json(self, task, instructions, prompt, required=()):
        if task == "moments" and "CANDIDATE MOMENTS" in prompt:
            self.calls.append((task, prompt))
            numbers = [int(n) for n in re.findall(r"^M(\d+) \|", prompt, flags=re.M)]
            return {"ideas": [
                {"title": "Rude guests", "kind": "montage", "idea": "Two rudenesses, back to back.", "why": "Comedy by contrast.",
                 "clips": [{"moment": numbers[0], "from": 1, "to": 2, "transition": "cut"}, {"moment": numbers[-1]}], "music": "Tea waltz", "length": 30,
                 "hook": "Never insult a hatter", "caption": "A tea party nobody survives politely.", "end_card": "Alice in Wonderland - the full chapter"},
                {"title": "Nonsense", "kind": "standalone", "clips": [{"moment": 99}]},  # not a candidate: dropped
            ], "notes": "One good montage."}
        if task == "moments":
            self.calls.append((task, prompt))
            lines = {text: int(n) for n, text in re.findall(r"^\[(\d+)\] [^|]+\| (.+)$", prompt, flags=re.M)}

            def at(start: str) -> int:
                return next(n for text, n in lines.items() if text.startswith(start))

            return {"moments": [
                {"from": at("'Your hair wants cutting"), "to": at("'it's very rude.'"), "skip": [at("Alice said with some severity")],
                 "title": "Your hair wants cutting", "kind": "funny", "hook": "a rude hatter", "why": "Rudeness answered with manners.",
                 "standalone": 3, "spoiler": "none"},
                {"from": at("'No room! No room!'"), "to": at("'There's PLENTY of room!'"), "title": "No room!", "kind": "absurd",
                 "why": "A crowded table with empty chairs.", "standalone": 3},
                {"from": 999, "to": 1000, "title": "Out of range"},  # not a passage: dropped
                {"from": at("'The fourth.'"), "to": at("'The fourth.'"), "title": "Too short"},  # under three seconds: dropped
                {"from": at("'Two days wrong!'"), "to": at("'I told you butter"), "title": "Weak", "strength": 2},  # its own verdict: not worth it
            ], "notes": "Rude and funny."}
        return super().json(task, instructions, prompt, required)


@pytest.fixture
def creator(tmp_path):
    return C["service"].Creator(st.CreatorStore(tmp_path / "creator"), MomentAssistant(), base.FakeVoicebox())


def produced(creator) -> tuple[str, str, dict]:
    made = creator.create({"title": "Tea", "text": base.FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    part = creator.part(made["work_id"], made["part_id"])["part"]
    return made["work_id"], made["part_id"], part


def seg_id(part: dict, start: str) -> str:
    return next(s["id"] for s in part["segments"] if s["text"].startswith(start))


def read(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        data = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        return data.reshape(-1, handle.getnchannels()), handle.getframerate()


def test_a_moment_marked_while_listening_is_kept_by_its_passages_and_heard_alone(creator):
    work_id, part_id, part = produced(creator)
    hair, rude = seg_id(part, "'Your hair wants cutting"), seg_id(part, "'You should learn")
    said = seg_id(part, "said the Hatter. He had been")
    # selecting two passages with one between them keeps the range and leaves the unselected one out
    made = creator.add_moment(work_id, {"part": part_id, "segments": [rude, hair], "heard_in": {"cut": "c001", "at": 84.0}})
    moment = made["moment"]
    assert (moment["from"], moment["to"], moment["skip"]) == (hair, rude, [said])
    assert moment["title"].startswith("Your hair wants cutting")
    assert moment["evidence"]["level"] == "mixed"
    assert moment["measured"]
    assert moment["seconds"] > 5
    assert moment["heard_in"] == {"cut": "c001", "at": 84.0}
    # M again while the next passage plays: the same moment grows
    severity = seg_id(part, "Alice said with some severity")
    grown = creator.add_moment(work_id, {"part": part_id, "segments": [severity], "extend": moment["id"]})["moment"]
    assert grown["id"] == moment["id"]
    assert grown["to"] == severity
    assert grown["skip"] == [said]
    assert creator.moment_marks(work_id, part_id)["marks"][0]["segments"] == [hair, rude, severity]

    # heard alone: from the newest mix, with room around it, and the line before it never leaks in
    audio, rate = read(creator.moment_audio(work_id, moment["id"]))
    cut = creator.cut(work_id, part_id)["cut"]
    cues = {c["segment"]: c for c in cut["cues"]}
    heard = cues[hair]["end"] - cues[hair]["start"] + cues[rude]["end"] - cues[rude]["start"] + cues[severity]["end"] - cues[severity]["start"]
    assert heard < len(audio) / rate < (cues[severity]["end"] - cues[hair]["start"]) + mo.LEAD_S + mo.TAIL_S + 0.5
    assert np.abs(audio[: int(0.1 * rate)]).max() == 0.0  # the room before is the place; this mix has none, so it is silent
    assert creator.moment_audio(work_id, moment["id"]) == creator.moment_audio(work_id, moment["id"])  # kept for replays

    # renamed, then dismissed: gone from the view, never proposed again
    creator.update_moment(work_id, moment["id"], {"title": "Personal remarks"})
    view = creator.moments_view(work_id)
    assert [m["title"] for m in view["moments"]] == ["Personal remarks"]
    creator.update_moment(work_id, moment["id"], {"status": "dismissed"})
    assert creator.moments_view(work_id)["moments"] == []
    assert creator.moments_view(work_id)["dismissed"] == 1


def test_the_director_proposes_moments_and_shorts_and_its_answer_is_checked(creator, monkeypatch):
    monkeypatch.setattr(mu, "ffmpeg", lambda: None)
    work_id, _part_id, part = produced(creator)
    creator.import_music(work_id, base.music_file(12.0), "Tea Waltz.wav", "Tea waltz")
    job = wait_for(creator, creator.find_moments(work_id, {"request": "the rudest exchanges", "length": {"min": 20, "max": 45}})["job"])
    scout = next(prompt for task, prompt in creator.assistant.calls if task == "moments" and "PASSAGES:" in prompt)
    assert "THE AUTHOR ASKS: the rudest exchanges" in scout
    assert "LENGTH: the author wants shorts of about 20-45 seconds." in scout
    assert "30-60" not in mo.SCOUT_INSTRUCTIONS  # no length anchors the director unless the author asks
    assert "30-60" not in scout
    assert re.search(r"^\[\d+\] Hatter · speech · \d+\.\ds", scout, flags=re.M)  # measured lengths of what is heard
    view = creator.moments_view(work_id)
    titles = {m["title"]: m for m in view["moments"]}
    assert set(titles) == {"Your hair wants cutting", "No room!"}  # out of range and too short were set aside
    assert all(m["by"] == "director" and m["status"] == "proposed" and m["evidence"]["level"] == "mixed" for m in view["moments"])
    assert titles["Your hair wants cutting"]["skip"] == [seg_id(part, "Alice said with some severity")]
    assert len(job["result"]["moments"]) == 2
    assert len(view["runs"]) == 1
    assert "out of range" not in json.dumps(view["runs"])
    [idea] = view["ideas"]  # the idea with an unknown moment is dropped
    assert idea["music"] == next(t["id"] for t in view["tracks"])
    assert [c["transition"] for c in idea["clips"]] == ["pause", "cut"]  # the director said: cut into the next clip
    assert idea["clips"][0]["partial"]  # the first two lines of the moment only
    assert re.search(r"^    1\.2 \[\d+\.\d+s\] ", next(p for t, p in creator.assistant.calls if "CANDIDATE MOMENTS" in p), flags=re.M)
    assert idea["playable"]
    assert idea["seconds"] > 5

    # kept one, dismissed the other; a second run proposes neither again
    creator.update_moment(work_id, titles["Your hair wants cutting"]["id"], {"status": "saved"})
    creator.update_moment(work_id, titles["No room!"]["id"], {"status": "dismissed"})
    wait_for(creator, creator.find_moments(work_id, {})["job"])
    again = creator.moments_view(work_id)
    assert [m["status"] for m in again["moments"]] == ["saved"]

    # the idea becomes a short: its order, transitions, music, headline, end card - rendered at once
    short = creator.create_short(work_id, {"idea": idea["id"]})
    assert short["short"]["hook"] == "Never insult a hatter"
    assert short["short"]["bed"]["track"] == idea["music"]
    assert short["render"]
    assert short["render"]["current"]
    assert not short["problems"]
    assert all(not clip["keep_music"] for clip in short["short"]["clips"])  # the bed replaces the scenes' own music
    first = short["short"]["clips"][0]
    assert first["to"] == idea["clips"][0]["to"]
    assert first["to"] != titles["Your hair wants cutting"]["to"]
    assert creator.moments_view(work_id)["shorts"][0]["id"] == short["short"]["id"]


def _three_words(gap_s: float = 0.08):
    """A source with one line of three words (tones), the next word beginning ``gap_s`` after the second ends."""
    rate = mo.MASTER_RATE
    t = np.arange(int(3.0 * rate)) / rate
    voice = np.zeros(len(t), dtype=np.float32)
    spans = [(0.50, 0.80), (0.85, 1.10), (1.10 + gap_s, 1.60)]
    for a, b in spans:
        inside = (t >= a) & (t < b)
        voice[inside] = 0.3 * np.sin(2 * np.pi * 220 * t[inside])
    source = {"id": "src-test", "part": "p001", "cut": "c001", "start": 0.0, "end": 3.0,
              "cues": [{"segment": "s0001", "start": 0.45, "end": 1.65, "speech_start": 0.5, "speech_end": 1.6, "text": "Ich hätte gerne", "inside": True}]}
    layers = mo.Layers.__new__(mo.Layers)
    layers.source, layers.data = source, {"voice": voice}
    words = [{"text": w, "start": a, "end": b} for w, (a, b) in zip(["Ich", "hätte", "gerne"], spans, strict=True)]
    return source, layers, words


def _level_db(samples) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.asarray(samples, dtype=np.float64) ** 2)) + 1e-12))


def test_a_cut_inside_a_line_falls_between_two_words_and_may_fade_out_instead(creator):
    source, layers, words = _three_words(0.08)
    clip = {**mo.new_clip({"part": "p001", "from": "s0001", "to": "s0001"}, 1), "end_word": 1, "source": "src-test"}
    short = {"clips": [clip], "bed": {}}

    # the next word begins 80 ms after the kept one: the voice stops in that gap, never in "gerne"
    made = mo.render(short, {"src-test": source}, {"src-test": layers}, words_of=lambda cue: words)
    row, cue = made["clips"][0], made["cues"][0]
    assert cue["text"] == "Ich hätte"
    rate = made["rate"]
    kept_end = row["voice_start"] + (1.10 - 0.50)  # where "hätte" ends on the short's timeline
    assert _level_db(made["voice"][int((kept_end - 0.05) * rate): int((kept_end - 0.01) * rate)]) > -20  # the word itself is whole
    assert _level_db(made["voice"][int((kept_end + 0.08) * rate): int((kept_end + 0.3) * rate)]) < -90  # nothing of the next word
    assert made["qa"]["leak_db"] < -100  # (two tones are not social audio: only the leak check applies here)
    # the plan alone (no recording to measure) still stops before the next word: the middle of the gap
    plan = mo.clip_plan(clip, source, lambda cue: words)
    assert 1.10 < plan["lines"][0]["end"] < 1.18
    # with the recording: the quietest moment, as late as possible in the gap
    plan = mo.clip_plan(clip, source, lambda cue: words, mo.quiet_finder(layers))
    assert 1.12 < plan["lines"][0]["end"] <= 1.18
    # a start inside the line: the word before never leaks in
    start = {**clip, "start_word": 1, "end_word": None}
    plan = mo.clip_plan(start, source, lambda cue: words, mo.quiet_finder(layers))
    assert 0.80 <= plan["lines"][0]["start"] < 0.85

    # fading out from the word instead: the voice goes on, falls away within the time asked, the words stop at the fade
    faded = mo.normalise_short({"clips": [{**clip, "end_fade": 1.5}], "bed": {}}, {}, {"music": []})
    assert faded["clips"][0]["end_fade"] == 1.5
    made = mo.render({**faded, "clips": [{**faded["clips"][0], "source": "src-test"}]}, {"src-test": source}, {"src-test": layers},
                     words_of=lambda cue: words)
    row, cue = made["clips"][0], made["cues"][0]
    assert cue["text"] == "Ich hätte …"
    fade_from = row["voice_start"] + (1.10 - 0.50)
    early = _level_db(made["voice"][int((fade_from + 0.15) * rate): int((fade_from + 0.25) * rate)])
    late = _level_db(made["voice"][int((fade_from + 0.40) * rate): int((fade_from + 0.48) * rate)])
    assert -60 < late < early - 6  # "gerne" is heard, fading (over what is left of its line: 0.55 s here)
    assert _level_db(made["voice"][int((fade_from + 0.58) * rate): int((fade_from + 1.0) * rate)]) < -90  # its line ended: silence
    # no fade without a word to fade from; whole lines again drop it
    assert "end_fade" not in mo.normalise_short({"clips": [{**clip, "end_word": None, "end_fade": 3}], "bed": {}}, {}, {"music": []})["clips"][0]
    # a short without a cut inside a line keeps its signature; one with a cut is heard again with the new cut
    whole = {"clips": [{**clip, "end_word": None}], "bed": {}}
    assert mo.signature(whole, {"src-test": source}, {"music": []}) == st.fingerprint(
        [{**{k: v for k, v in whole["clips"][0].items() if k not in {"moment", "acknowledged"}}, "recording": "src-test"}], {}, None, None, None, None, "reel", 3)


def test_without_the_assistant_the_production_facts_point_at_exchanges(creator):
    work_id, _part_id, _part = produced(creator)
    creator.assistant.ready = False
    job = wait_for(creator, creator.find_moments(work_id, {})["job"])
    view = creator.moments_view(work_id)
    assert view["moments"]
    assert all(m["by"] == "facts" for m in view["moments"])
    assert all("Found by production facts" in m["why"] for m in view["moments"])
    # stretches of 12-60 s, and a beat where a question is answered short by another voice (setup and payoff)
    assert all(12 <= m["seconds"] <= 61 or (m.get("form") == "beat" and m["seconds"] <= 20) for m in view["moments"])
    assert view["ideas"]
    assert all(i["by"] == "facts" for i in view["ideas"])
    assert any("not by understanding the story" in entry["message"] for entry in job["log"])


def montage(creator, work_id, part_id, part) -> dict:
    first = creator.add_moment(work_id, {"part": part_id, "from": seg_id(part, "'Your hair wants cutting"), "to": seg_id(part, "'it's very rude.'")})["moment"]
    second = creator.add_moment(work_id, {"part": part_id, "from": seg_id(part, "'Have some wine"), "to": seg_id(part, "'I don't see any wine")})["moment"]
    return creator.create_short(work_id, {"moments": [first["id"], second["id"]]})


def test_a_montage_keeps_its_transitions_its_cut_points_and_its_own_undo(creator):
    work_id, part_id, part = produced(creator)
    view = montage(creator, work_id, part_id, part)
    short_id = view["short"]["id"]
    first, second = view["render"]["clips"]
    # two places: a breath of silence between the voices, exactly as long as the transition says
    assert view["short"]["clips"][1]["transition"] == {"kind": "pause", "ms": 900}
    assert abs((second["voice_start"] - first["voice_end"]) - 0.9) < 0.02
    cues = view["render"]["cues"]
    assert [c["segment"] for c in cues][:2] == [f"{part_id}/{seg_id(part, chr(39) + 'Your hair')}", f"{part_id}/{seg_id(part, 'said the Hatter. He had')}"]
    assert all(a["start"] <= b["start"] for a, b in itertools.pairwise(cues))

    # a hard cut, a passage left out, a start inside the first passage, an end inside the last
    said = seg_id(part, "said the Hatter. He had")
    view = creator.update_short(work_id, short_id, {"clip": "k2", "patch": {"transition": {"kind": "cut", "ms": 250}}})
    first, second = view["render"]["clips"]
    assert abs((second["voice_start"] - first["voice_end"]) - 0.25) < 0.02
    before = view["render"]["duration"]
    view = creator.update_short(work_id, short_id, {"clip": "k1", "patch": {"skip": [said]}})
    assert view["render"]["duration"] < before - 5  # the long narration is gone
    assert said not in {c["passage"] for c in view["render"]["cues"]}
    view = creator.update_short(work_id, short_id, {"clip": "k1", "patch": {"start_word": 2}})
    assert view["render"]["cues"][0]["text"] == "wants cutting,'"
    view = creator.update_short(work_id, short_id, {"clip": "k2", "patch": {"end_word": 1}})
    assert view["render"]["cues"][-1]["text"].split() == view["short"]["clips"][1]["passages"][-1]["text"].split()[:2]
    words = creator.clip_words(work_id, short_id, "k1")["passages"]
    assert words[0]["words"][:3] == ["'Your", "hair", "wants"]
    assert not words[0]["estimated"]  # aligned on the way
    assert all(words[0]["measured"])  # 'Your and cutting,' match the aligned words although quote marks stick to them

    # order, growth, removal; and its own undo
    view = creator.update_short(work_id, short_id, {"move": {"clip": "k2", "to": 0}})
    assert [c["id"] for c in view["short"]["clips"]] == ["k2", "k1"]
    view = creator.update_short(work_id, short_id, {"grow": {"clip": "k1", "side": "after", "by": 1}})
    assert view["short"]["clips"][1]["to"] == seg_id(part, "The Hatter opened his eyes")
    assert view["steps"]["undo"] == "Passages of a clip"
    view = creator.undo_short(work_id, short_id)
    assert view["short"]["clips"][1]["to"] == seg_id(part, "'it's very rude.'")
    assert view["steps"]["redo"] == "Passages of a clip"
    view = creator.undo_short(work_id, short_id)
    assert [c["id"] for c in view["short"]["clips"]] == ["k1", "k2"]
    view = creator.undo_short(work_id, short_id, "redo")
    assert [c["id"] for c in view["short"]["clips"]] == ["k2", "k1"]
    view = creator.update_short(work_id, short_id, {"remove": "k1"})
    assert [c["id"] for c in view["short"]["clips"]] == ["k2"]
    # renders nobody exported are replaced: only the newest is kept
    assert len(view["renders"]) == 1
    # every render is checked: no voice outside the kept lines, the silences heard, loudness, true peak
    qa = view["render"]["qa"]
    assert qa["leak_db"] < -100
    assert qa["true_peak_db"] <= -1.0
    assert qa["lufs"] is not None
    assert qa["clipped"] == 0


def test_a_bed_of_the_works_music_lies_under_a_short_and_starts_before_the_voices(creator, monkeypatch):
    monkeypatch.setattr(mu, "ffmpeg", lambda: None)
    work_id, part_id, part = produced(creator)
    track = creator.import_music(work_id, base.music_file(8.0), "Theme.wav", "Theme")["track"]
    view = montage(creator, work_id, part_id, part)
    view = creator.update_short(work_id, view["short"]["id"], {"bed": {"track": track["id"], "intro_s": 2.0, "outro_s": 3.0}})
    assert view["render"]["bed"]["track"] == track["id"]
    assert view["short"]["clips"][1]["transition"]["kind"] == "pause"  # chosen before: kept
    directory = mo.short_dir(creator.store, work_id, view["short"]["id"]) / "cuts" / view["render"]["id"]
    master, rate = read(directory / "master.wav")
    voice, _ = read(directory / "voice.wav")
    assert master.shape[1] == 2
    assert rate == mo.MASTER_RATE
    intro = slice(int(0.8 * rate), int(1.8 * rate))
    assert np.abs(voice[intro]).max() == 0.0
    assert np.abs(master[intro]).max() > 0.01  # the music alone first
    assert view["render"]["clips"][0]["voice_start"] >= 2.0
    sheet = json.loads((directory / "cut.json").read_text(encoding="utf-8"))
    assert sheet["music"][0]["title"] == "Theme"
    assert sheet["part"]["kind"] == "short"


def test_a_short_never_changes_when_its_chapter_is_mixed_again(creator):
    work_id, part_id, part = produced(creator)
    hair = seg_id(part, "'Your hair wants cutting")
    view = creator.create_short(work_id, {"clips": [{"part": part_id, "from": hair, "to": seg_id(part, "'it's very rude.'")}]})
    short_id = view["short"]["id"]
    directory = mo.short_dir(creator.store, work_id, short_id) / "cuts"
    first_render = (directory / view["render"]["id"] / "master.wav").read_bytes()
    assert view["short"]["clips"][0]["state"]["state"] == "current"

    # the chapter gets a new take of a line in the clip and a new mix; the old mix was a draft and is gone
    wait_for(creator, creator.produce(work_id, part_id, {"segments": [hair], "force": True})["job"])
    assert not creator.store.cut_dir(work_id, part_id, "c001").exists()
    view = creator.short_view(work_id, short_id)
    state = view["short"]["clips"][0]["state"]
    assert state["state"] == "changed"
    assert "a new take" in state["reasons"][0]
    assert state["cut"] == "c002"
    assert creator.moments_view(work_id)["shorts"][0]["changed"] == 1
    # it still plays exactly what it was made with
    again = creator.render_view(work_id, short_id, {"force": True})
    assert (directory / again["render"]["id"] / "master.wav").read_bytes() == first_render
    # keep it: said once, not asked again
    kept = creator.keep_short_recordings(work_id, short_id, {})
    assert kept["short"]["clips"][0]["state"].get("kept")
    assert creator.moments_view(work_id)["shorts"][0]["changed"] == 0
    # or take the chapter's new recording
    fresh = creator.refresh_short(work_id, short_id, {})
    assert fresh["refreshed"] == 1
    assert fresh["short"]["clips"][0]["state"]["state"] == "current"
    assert fresh["short"]["clips"][0]["recording"]["cut"] == "c002"
    assert fresh["short"]["clips"][0]["source"] != view["short"]["clips"][0]["source"]


def test_a_short_exports_audio_subtitles_and_a_production_file_and_its_video_has_a_headline(creator):
    work_id, part_id, part = produced(creator)
    view = montage(creator, work_id, part_id, part)
    short_id = view["short"]["id"]
    view = creator.update_short(work_id, short_id, {"hook": "Never insult a hatter", "end_card": "Tea · the whole chapter"})
    made = creator.export_short(work_id, short_id, {"formats": ["wav", "srt", "manifest"]})
    kinds = {f["kind"]: f for f in made["files"]}
    folder = Path(made["folder"])
    manifest = json.loads((folder / kinds["manifest"]["name"]).read_text(encoding="utf-8"))
    assert manifest["part"]["kind"] == "short"
    assert manifest["segments"][0]["id"].startswith(f"{part_id}/")
    assert manifest["timing"]["word_times"].startswith("forced alignment for")
    srt = (folder / kinds["srt"]["name"]).read_text(encoding="utf-8")
    assert "Your hair wants cutting" in srt
    assert srt.startswith("1\n00:00:00,")
    sheet = ex.load_cut(folder.parent)
    spec = ex.video_spec(sheet, words=C["words"].cut_words(creator.store, work_id, sheet))
    assert spec["hook"] == "Never insult a hatter"
    assert spec["end_card"]["text"] == "Tea · the whole chapter"
    assert spec["end_card"]["start"] > max(c["end"] for c in spec["cues"]) - 0.5
    assert spec["cues"][0].get("words")  # measured word times on the short's timeline
    # an exported render is kept when the next one replaces the draft renders
    view = creator.update_short(work_id, short_id, {"title": "Rude guests"})
    assert [r["id"] for r in view["renders"]] == ["c" + f"{int(view['render']['id'][1:]):03d}", made["cut"]]


def test_deleting_a_short_frees_what_only_it_kept(creator):
    work_id, part_id, part = produced(creator)
    view = montage(creator, work_id, part_id, part)
    other = creator.duplicate_short(work_id, view["short"]["id"])
    assert other["short"]["title"].endswith("(2)")
    assert other["render"]
    sources = mo.sources_dir(creator.store, work_id)
    assert len(list(sources.iterdir())) == 2
    creator.delete_short(work_id, view["short"]["id"])
    assert len(list(sources.iterdir())) == 2  # the copy still uses them
    result = creator.delete_short(work_id, other["short"]["id"])
    assert result["freed_bytes"] > 0
    assert list(sources.iterdir()) == []
    assert creator.moments_view(work_id)["shorts"] == []


def test_ideas_find_the_works_music_by_its_name():
    tracks = [{"id": "m01", "title": "Kalter Kamin"}, {"id": "m02", "title": "Verirrtes Haus"}]
    candidates = [{"id": "m005", "seconds": 20}, {"id": "m006", "seconds": 12}]
    ideas, problems = mo.read_ideas({"ideas": [
        {"title": "A", "clips": [{"moment": 1}, {"moment": "M2", "transition": "dip"}], "music": "kalter kamin"},
        {"title": "B", "clips": [{"moment": 2}], "music": "original"},
        {"title": "C", "clips": [{"moment": 3}]},
    ]}, candidates, tracks)
    assert [i["music"] for i in ideas] == ["m01", "original"]
    assert ideas[0]["kind"] == "montage"
    assert [c["transition"] for c in ideas[0]["clips"]] == ["pause", "pause"]
    assert problems == ["idea 3: moment {'moment': 3} is not one of the candidates"]
    ideas, _ = mo.read_ideas({"ideas": [{"title": "D", "clips": [{"moment": 1, "transition": "dip"}, {"moment": 2, "transition": "cut"}]}]}, candidates, tracks)
    assert [c["transition"] for c in ideas[0]["clips"]] == ["pause", "dip"]  # "dip" was how the second one comes in
    # part of a moment, named the way the lines are listed ("1.2" is line 2 of moment 1); the same stretch twice is once
    lines = [{"id": f"s{k}", "heard": True, "seconds": 2.0, "role": "speech", "text": "x"} for k in range(1, 6)]
    with_lines = [{**candidates[0], "passages": lines}, {**candidates[1], "passages": lines}]
    ideas, problems = mo.read_ideas({"ideas": [{"title": "E", "clips": [{"moment": 1, "from": "1.2", "to": "1.4"}, {"moment": 2, "from": 2.3, "to": 2.3},
                                                                         {"moment": "M1", "from": "1.2", "to": "1.4"}]}]}, with_lines, tracks)
    assert [(c.get("from"), c.get("to"), c["seconds"]) for c in ideas[0]["clips"]] == [("s2", "s4", 6.0), ("s3", "s3", 2.0)]
    assert problems == ["idea 1: the same stretch twice"]


def test_a_length_the_author_asks_for_decides_and_ideas_say_what_they_are_for():
    """Without a wish the material decides; with one, nobody asking for a minute gets four (L-2026-12-77)."""
    tracks = []
    candidates = [{"id": "m001", "seconds": 237.0, "passages": [{"id": f"s{k}", "heard": True, "seconds": 18.0} for k in range(1, 14)]},
                  {"id": "m002", "seconds": 11.0, "echo": "Rotkäppchen"}]
    reply = {"ideas": [{"title": "All of it", "clips": [{"moment": 1}]},
                       {"title": "The portrait", "use": "a listening sample", "clips": [{"moment": 1, "from": "1.1", "to": "1.3"}]},
                       {"title": "Ears", "use": "a story", "clips": [{"moment": 2}]}]}
    ideas, problems = mo.read_ideas(reply, candidates, tracks, length={"min": 30, "max": 60})
    assert [i["title"] for i in ideas] == ["The portrait", "Ears"]
    assert problems == ["idea 1: 237 s, where the author asked for 30-60 s"]
    assert [i["use"] for i in ideas] == ["a listening sample", "a story"]
    ideas, problems = mo.read_ideas(reply, candidates, tracks)  # no wish: four minutes may be what the material is
    assert len(ideas) == 3
    assert problems == []
    wish = " ".join(mo.wish_lines("Stell Scrooge vor", {"min": 30, "max": 60}, [], {"id": "p001"}, []))
    assert "That decides" in wish
    assert "a 45-second scene" in mo.SCOUT_INSTRUCTIONS  # neither length is the default
    assert "10-second joke" in mo.SCOUT_INSTRUCTIONS
    assert "M2" in mo.ideas_prompt("", [{"id": "m002", "title": "Ears", "seconds": 11.0, "echo": "Rotkäppchen", "part_title": "x"},
                                        {"id": "m003", "title": "Fox", "seconds": 9.0, "part_title": "x"}])
    assert "echo: Rotkäppchen" in mo.ideas_prompt("", [{"id": "m002", "title": "Ears", "seconds": 11.0, "echo": "Rotkäppchen", "part_title": "x"}])


def test_the_directors_moments_and_shorts_move_into_the_same_work_of_another_store(creator, tmp_path):
    transfer = importlib.import_module("voicebox_studio_creator.transfer")
    work_id, part_id, part = produced(creator)
    other_root = tmp_path / "other"
    transfer.copy_work(creator.store.root, other_root, work_id)
    other = C["service"].Creator(st.CreatorStore(other_root), MomentAssistant(), base.FakeVoicebox())
    # the target has moments and a short of its own: their ids are taken
    own = other.add_moment(work_id, {"part": part_id, "from": seg_id(part, "'Have some wine"), "to": seg_id(part, "'I don't see any wine")})["moment"]
    other.create_short(work_id, {"moments": [own["id"]]})
    # in the source: a moment kept by hand (a test), the director's proposals and an idea built into a short
    creator.add_moment(work_id, {"part": part_id, "from": seg_id(part, "'The fourth."), "to": seg_id(part, "'Two days wrong!'")})
    wait_for(creator, creator.find_moments(work_id, {})["job"])
    idea = creator.moments_view(work_id)["ideas"][0]
    built = creator.create_short(work_id, {"idea": idea["id"]})
    report = transfer.copy_moments(creator.store.root, other_root, work_id)
    assert report["problems"] == []
    assert report["skipped"] == []
    view = other.moments_view(work_id)
    by_title = {m["title"]: m for m in view["moments"]}
    assert by_title["Have some wine"]["id"] == own["id"]  # the target's own moment stays as it was
    # kept by hand in the source and used by the director's idea: brought along, but only offered
    assert by_title["The fourth."]["status"] == "proposed"
    assert "Brought along" in by_title["The fourth."]["note"]
    assert by_title["No room!"]["by"] == "director"
    brought = view["ideas"][0]
    assert brought["id"] == idea["id"]
    assert all(not clip["missing"] for clip in brought["clips"])
    assert report["renamed"]["moment"]  # m001 was the target's: the director's first moment got another id
    assert report["rerender"] == [report["renamed"]["short"][built["short"]["id"]]]  # its id was taken: rendered again there
    moved = other.render_view(work_id, report["rerender"][0])
    assert moved["render"]["current"]
    assert moved["short"]["clips"][0]["recording"]["cut"] == built["short"]["clips"][0]["recording"]["cut"]
    assert brought["short"] == moved["short"]["id"]
    again = transfer.copy_moments(creator.store.root, other_root, work_id, dry_run=True)
    assert again["moments"]  # a second transfer would add copies: the command is for moving once


def test_a_section_break_inside_a_moment_is_not_a_passage_that_must_be_heard():
    # "* * *" is a stage passage without a voice: no mix has it, so it must not make a moment look unproduced
    work = {"settings": {}, "characters": []}
    part = {"segments": [{"id": "s1", "role": "speech", "text": "Hello."}, {"id": "s2", "role": "stage", "kind": "prose", "text": "*  *  *"},
                         {"id": "s3", "role": "narration", "text": "Later."}]}
    assert mo.heard_ids(work, part, "s1", "s3") == ["s1", "s3"]


def test_a_wav_export_is_the_mix_itself_and_an_mp3_keeps_its_true_peak_under_one_db(creator, tmp_path):
    import os

    work_id, part_id, _part = produced(creator)
    made = creator.export(work_id, part_id, {"formats": ["wav"]})
    folder = Path(made["folder"])
    assert os.path.samefile(folder / made["files"][0]["name"], folder.parent / "master.wav")  # a link, not a 0.5-1 GB copy
    # a master over -1 dBTP (an older mix) is encoded a little quieter; one under it is encoded as it is
    rate = 48000
    t = np.arange(rate) / rate
    for name, level in (("hot", 0.885), ("calm", 0.5)):
        cut = tmp_path / name
        cut.mkdir()
        # a tone at a quarter of the rate, sampled off its crests: the samples stay at ``level``, the wave between them does not
        tone = (level * np.sin(2 * np.pi * (rate / 4) * t + np.pi / 4) / np.sin(np.pi / 4) * np.sin(np.pi / 4)).astype(np.float32)
        (cut / "master.wav").write_bytes(mo.wav_bytes(np.stack([tone, tone], axis=1), rate))
        trim = ex.mp3_trim_db(cut)
        peak = json.loads((cut / "measured.json").read_text(encoding="utf-8"))["true_peak_db"]
        if name == "hot":
            assert peak > -1.0
            assert trim == -round(peak + 1.0 + ex.TRUE_PEAK_MARGIN_DB, 2)
        else:
            assert trim == 0.0


def test_a_beat_is_a_beat_and_a_new_work_does_not_aim_its_shorts_at_thirty_seconds(creator):
    work_id, part_id, part = produced(creator)
    assert mo.load(creator.store, work_id)["style"]["target"] is None
    moment = creator.add_moment(work_id, {"part": part_id, "from": seg_id(part, "'Your hair wants cutting"), "to": seg_id(part, "'Your hair wants cutting")})["moment"]
    view = creator.create_short(work_id, {"moments": [moment["id"]]})
    assert view["short"]["target"] is None  # a line that lands in two seconds is not "too short"
    assert mo.form_of(9.0) == "beat"
    assert mo.form_of(40.0) == "scene"
    assert mo.form_of(95.0) == "arc"
    creator.update_style(work_id, {"target": {"min": 30, "max": 60}})
    assert mo.load(creator.store, work_id)["style"]["target"] == {"min": 30, "max": 60}  # chosen by the author: kept
