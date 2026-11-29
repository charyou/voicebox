"""Creator sound direction (ADR-0016): the technical check of a sound, the director's plan with evidence, sourcing
through a fake source into the shared library, the sound layer of a cut made from the same takes, the stance as a
filter, edits by hand, history and exports - end to end against fakes (no GPU, no network).
"""

from __future__ import annotations

import importlib
import io
import json
import re
import wave
import zipfile
from pathlib import Path

import numpy as np
import pytest

from . import test_studio_creator as base

C = base.C
st, doc, ex, mu, sc = C["store"], C["document"], C["exports"], C["music"], C["screen"]
sd = importlib.import_module("voicebox_studio_creator.sound")
sl = importlib.import_module("voicebox_studio_creator.soundlib")
wait_for, FIXTURE = base.wait_for, base.FIXTURE
RATE = 44100


def wav(samples: np.ndarray, rate: int = RATE) -> bytes:
    data = samples if samples.ndim == 2 else np.stack([samples, samples], axis=1)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


def ambience(seconds: float = 12.0, seed: int = 1, level: float = 0.05) -> np.ndarray:
    """A steady background: filtered noise."""
    noise = np.random.default_rng(seed).standard_normal(int(seconds * RATE)).astype(np.float32)
    return np.convolve(noise, np.ones(40, dtype=np.float32) / 40, mode="same") * level * 6


def knock(lead: float = 0.4, seed: int = 2) -> np.ndarray:
    """A single event after some silence: a decaying burst."""
    t = np.arange(int(0.5 * RATE)) / RATE
    burst = (np.random.default_rng(seed).standard_normal(len(t)) * np.exp(-t * 14) * 0.5).astype(np.float32)
    return np.concatenate([np.zeros(int(lead * RATE), np.float32), burst, np.zeros(int(0.3 * RATE), np.float32)])


class FakeSource:
    """A sound source: answers every search with three results, the first of which is what was asked for."""

    name, label = "fake", "A fake library"

    def __init__(self) -> None:
        self.searches: list[tuple[str, str]] = []
        self.fetched: list[str] = []
        self.broken: set[str] = set()   # result ids whose file is silent
        self.offline = False

    def search(self, query: str, kind: str = "event", limit: int = 12) -> list[dict]:
        if self.offline:
            raise sl.SourceError("The sound source is not reachable (no connection?).")
        self.searches.append((query, kind))
        slug = st.slug(query)
        return [{"provider": "fake", "id": f"{slug}-{n}", "via": "test", "title": f"{query} {n}", "tags": query.split(), "suffix": ".wav",
                 "duration_s": 12.0 if kind == "ambience" else 1.2, "bytes": 1000, "url": f"https://example.invalid/{slug}-{n}.wav",
                 "page": f"https://example.invalid/sounds/{slug}-{n}", "creator": "A. Recordist", "creator_url": "", "license": "by" if n == 1 else "cc0",
                 "license_version": "4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
                 "attribution": f"\"{query} {n}\" by A. Recordist is licensed under CC BY 4.0." if n == 1 else "", "kind": kind} for n in (1, 2, 3)]

    def fetch(self, candidate: dict) -> bytes:
        self.fetched.append(candidate["id"])
        seed = sum(candidate["id"].encode())
        if candidate["id"] in self.broken:
            return wav(np.zeros(RATE, np.float32))
        return wav(ambience(seed=seed) if candidate["kind"] == "ambience" else knock(seed=seed))


class SoundAssistant(base.FakeAssistant):
    """Plans the sound of the tea party the way the real director is asked to."""

    def __init__(self) -> None:
        super().__init__()
        self.stance = "atmospheric"

    def json(self, task, instructions, prompt, required=()):
        if task == "sound":
            self.calls.append((task, prompt))
            passages = re.findall(r"^(s\d{4}) \| \S+ \| ([^|]+) \| (.*)$", prompt, flags=re.M)
            by_text = lambda words: next(sid for sid, _who, text in passages if words in text)  # noqa: E731
            note = prompt.rsplit("THE AUTHOR'S NOTE:", 1)[1].strip() if "THE AUTHOR'S NOTE:" in prompt else ""
            garden = re.search(r"^- (fx\d+) \| ambience \| Garden", prompt, flags=re.M)
            if note:
                current = re.findall(r"^- event (e\d+) \| (\w+) (s\d{4}) \| sound (fx\d+) \| tier (\d)", prompt, flags=re.M)
                ambiences = re.findall(r"^- ambience (m\d+) \| from (s\d{4}) \| sound (\S+)", prompt, flags=re.M)
                return {"stance": "subtle", "stance_why": "As asked.", "idea": "Only the garden.", "style": "",
                        "sounds": [], "ambiences": [{"id": i, "from": f, "sound": None if s == "none" else s, "tier": 1} for i, f, s in ambiences],
                        "events": [{"id": i, "at": at, "where": where, "sound": sound, "tier": int(tier), "on": False} for i, where, at, sound, tier in current],
                        "music": {"level": "quieter"}}
            return {
                "stance": self.stance, "stance_why": "A fairy-tale garden carries a little world.", "idea": "The garden hums; the table clinks.",
                "style": "Storybook: soft, a little stylised.",
                "sounds": [{"key": "G", "id": garden.group(1) if garden else None, "kind": "ambience", "name": "Garden", "description": "A summer garden, birds far off.",
                            "query": "summer garden birds ambience"},
                           {"key": "C", "kind": "event", "name": "Teacup", "description": "A cup set down on a saucer.", "query": "teacup saucer clink"},
                           {"key": "K", "kind": "event", "name": "Chair", "description": "A heavy chair pulled up.", "query": "wooden chair drag"},
                           {"key": "X", "kind": "event", "name": "Dragon", "description": "A dragon roars.", "query": "dragon roar"}],
                "ambiences": [{"from": passages[0][0], "sound": "G", "why": "The garden opens the scene.", "tier": 1, "lead_in_s": 2}],
                "events": [{"at": by_text("she sat down in a large arm"), "where": "after", "sound": "K", "quote": "she sat down in a large arm", "why": "She takes her seat.", "tier": 1},
                           {"at": by_text("nothing on it but tea"), "where": "under", "sound": "C", "quote": "nothing on it but tea", "why": "The table is alive.", "tier": 2},
                           {"at": by_text("Your hair wants cutting"), "where": "before", "sound": "C", "quote": "He had been looking at Alice", "why": "Ornament.", "tier": 3},
                           {"at": passages[3][0], "where": "before", "sound": "X", "quote": "a dragon roared overhead", "why": "Invented.", "tier": 1}]}
        if task == "quick" and "search results of a sound library" in instructions:
            self.calls.append((task, prompt))
            choices = []
            for block in prompt.split("SOUND ")[1:]:  # prefers the result called "... 2", then "... 1"
                numbers = {title.strip()[-1]: int(number) for number, title in re.findall(r"^  (\d+) \| ([^|]+) \|", block, flags=re.M)}
                choices.append({"sound": block.split(" ", 1)[0], "order": [numbers[k] for k in ("2", "1") if k in numbers]})
            return {"choices": choices}
        return super().json(task, instructions, prompt, required)


@pytest.fixture
def creator(tmp_path, monkeypatch):
    monkeypatch.setattr(mu, "ffmpeg", lambda: None)  # the plain WAV path
    made = C["service"].Creator(st.CreatorStore(tmp_path / "creator"), SoundAssistant(), base.FakeVoicebox())
    made.flows.sources = [FakeSource()]
    return made


def produced(creator, title: str = "Tea") -> tuple[str, str]:
    made = creator.create({"title": title, "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    return made["work_id"], made["part_id"]


def test_a_sound_is_checked_when_it_arrives():
    silent = sl.measure(np.zeros(RATE, np.float32), RATE, "event")
    assert silent["checks"]["level"] == "fail"
    event = sl.measure(knock(lead=0.4), RATE, "event")
    assert event["checks"]["level"] == "ok"
    assert 0.3 < event["span"][0] < 0.42
    assert event["span"][1] < 1.05
    clipped = sl.measure(np.clip(ambience(level=3.0), -1, 1), RATE, "ambience")
    assert [r["code"] for r in clipped["checks"]["reasons"]] == ["clipped"]
    assert clipped["checks"]["level"] == "fail"
    bang = ambience(seconds=10)
    bang[5 * RATE: 6 * RATE] *= 12
    assert "jumps" in [r["code"] for r in sl.measure(bang, RATE, "ambience")["checks"]["reasons"]]
    assert "short" in [r["code"] for r in sl.measure(ambience(seconds=3), RATE, "ambience")["checks"]["reasons"]]
    # what fits is read from descriptions, not heard: music and voices are not sounds, an ambience is long, an event short
    hits = [{"title": "Door creak", "tags": ["door", "wood"], "duration_s": 1.5, "license": "cc0"},
            {"title": "Door creak song", "tags": ["music"], "duration_s": 1.5, "license": "cc0"},
            {"title": "Door creaking for a minute", "tags": ["ambience"], "duration_s": 70, "license": "by"}]
    assert next(c["title"] for c in sl.ranked(hits, "wooden door creak", "event")) == "Door creak"


def test_the_director_plans_the_sound_and_the_part_is_mixed_again_from_the_same_takes(creator):
    work_id, part_id = produced(creator)
    renders = len(creator.vb.batches)
    before = creator.part(work_id, part_id)["part"]
    first_cut = before["cuts"][-1]
    source = creator.flows.sources[0]

    wait_for(creator, creator.sound_idea(work_id, part_id, {})["job"])
    work, part = creator.work(work_id)["work"], creator.part(work_id, part_id)["part"]
    scape = part["soundscape"]
    assert scape["stance"] == "atmospheric"
    assert scape["effective_stance"] == "atmospheric"
    assert scape["stance_by"] == "director"
    assert work["bible"]["sound"].startswith("Storybook")
    sounds = {e["name"]: e for e in work["sounds"]}
    assert set(sounds) == {"Garden", "Teacup", "Chair"}  # the dragon is not in the text: no event, no sound of the work
    assert len(scape["events"]) == 3
    assert all(e["quote"] for e in scape["events"])
    # every sound got a recording: searched once each, the assistant's first choice fetched, the rest kept as alternatives
    assert sorted(q for q, _kind in source.searches) == ["summer garden birds ambience", "teacup saucer clink", "wooden chair drag"]
    assert all(e["asset"] and e["asset_info"]["title"].endswith(" 2") for e in work["sounds"])
    assert len(source.fetched) == 3
    assert [a["title"][-1] for a in sounds["Garden"]["alternatives"]] == ["1", "3"]
    assert sounds["Garden"]["asset_info"]["license"] == "cc0"
    # heard at this stance: the place and the events of tier 1 and 2; the ornament waits for "cinematic"
    assert [(e["tier"], e["plays"], e["why_not"]) for e in scape["events"]] == [(1, True, None), (2, True, None), (3, False, "stance")]
    assert scape["ambiences"][0]["plays"]

    # the job mixed again: the same takes, one more layer, kept apart
    assert len(creator.vb.batches) == renders
    assert part["cut_current"]
    assert part["cuts"][-1]["id"] != first_cut["id"]
    reply = creator.cut(work_id, part_id)
    sheet, folder = reply["cut"], Path(reply["folder"])
    assert {"master.wav", "voice.wav", "sound.wav"} <= {p.name for p in folder.iterdir()}
    assert not (folder / "music.wav").exists()
    assert sheet["channels"] == 2
    assert sheet["stems"] == {"voice": "voice.wav", "sound": "sound.wav"}
    assert sheet["sound_stance"] == "atmospheric"
    kinds = [row["kind"] for row in sheet["sound"]]
    assert kinds.count("ambience") == 1
    assert kinds.count("event") == 2
    bed = next(row for row in sheet["sound"] if row["kind"] == "ambience")
    first_words = min(c["start"] for c in sheet["cues"])
    assert bed["start"] == 0.0
    assert first_words >= 2.2
    cues = {c["segment"]: c for c in sheet["cues"]}
    order = [c["segment"] for c in sheet["cues"]]
    chair = next(row for row in sheet["sound"] if row["name"] == "Chair")
    sat, following = cues[chair["segment"]], cues[order[order.index(chair["segment"]) + 1]]
    assert sat["end"] < chair["start"]
    assert chair["end"] <= following["start"]
    cup = next(row for row in sheet["sound"] if row["name"] == "Teacup")
    assert cup["where"] == "under"
    assert abs(cup["start"] - cues[cup["segment"]]["start"]) < 0.01
    samples, rate = sc.read_wav((folder / "sound.wav").read_bytes())
    at = int((chair["start"] + 0.05) * rate)
    assert float(np.abs(samples[at: at + int(0.2 * rate)]).max()) > 4 * float(np.abs(samples[int(1.0 * rate): int(1.5 * rate)]).max())  # an event stands out of the bed
    assert [c["credit"] for c in sheet["credits"]] == [None, None, None]

    # the amount of sound is a filter over the same plan: no assistant, no search, no voice
    calls, searches = len(creator.assistant.calls), len(source.searches)
    creator.update_work(work_id, {"settings": {"sound": "subtle"}})
    part = creator.part(work_id, part_id)["part"]
    assert not part["cut_current"]
    assert part["soundscape"]["stance_by"] == "author"
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    subtle = creator.cut(work_id, part_id)["cut"]
    assert [row["name"] for row in subtle["sound"] if row["kind"] == "event"] == ["Chair"]
    assert next(r for r in subtle["sound"] if r["kind"] == "ambience")["level_db"] == bed["level_db"] + sd.STANCE["subtle"]["ambience_db"]
    creator.update_work(work_id, {"settings": {"sound": "cinematic"}})
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    assert len([row for row in creator.cut(work_id, part_id)["cut"]["sound"] if row["kind"] == "event"]) == 3
    # off: exactly the piece it was before there was any sound
    creator.update_work(work_id, {"settings": {"sound": "off"}})
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    off = creator.cut(work_id, part_id)
    assert "sound" not in off["cut"]
    assert off["cut"]["channels"] == 1
    assert not (Path(off["folder"]) / "sound.wav").exists()
    assert creator.part(work_id, part_id)["part"]["cuts"][-1]["signature"] == first_cut["signature"]
    assert (len(creator.assistant.calls), len(source.searches), len(creator.vb.batches)) == (calls, searches, renders)
    # the choice goes back to the director
    creator.update_work(work_id, {"settings": {"sound": "auto"}})
    assert creator.part(work_id, part_id)["part"]["soundscape"]["effective_stance"] == "atmospheric"


def test_a_sound_found_once_is_reused_and_a_place_keeps_its_sound(creator):
    work_id, part_id = produced(creator)
    source = creator.flows.sources[0]
    wait_for(creator, creator.sound_idea(work_id, part_id, {})["job"])
    garden = next(e for e in creator.work(work_id)["work"]["sounds"] if e["name"] == "Garden")
    fetched = len(source.fetched)

    # the next chapter of the same work names the same place: the same entry, the same recording, nothing looked for
    second = creator.add_part(work_id, {"text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, second["job"])
    wait_for(creator, creator.sound_idea(work_id, second["part_id"], {})["job"])
    work = creator.work(work_id)["work"]
    assert [e["name"] for e in work["sounds"]].count("Garden") == 1
    assert creator.part(work_id, second["part_id"])["part"]["soundscape"]["ambiences"][0]["sound"] == garden["id"]
    assert len(source.fetched) == fetched

    # another work asks for the same things: they come from the library, not from the source again
    other, other_part = produced(creator, "Tea again")
    wait_for(creator, creator.sound_idea(other, other_part, {})["job"])
    assert len(source.fetched) == fetched
    assert next(e for e in creator.work(other)["work"]["sounds"] if e["name"] == "Garden")["asset"] == garden["asset"]
    library = creator.sound_library()
    assert len(library["assets"]) == 3
    assert {u["title"] for u in next(a for a in library["assets"] if a["id"] == garden["asset"])["used_in"]} == {"Tea", "Tea again"}
    assert next(a for a in library["assets"] if a["id"] == garden["asset"])["source"]["page"].startswith("https://example.invalid/sounds/")
    with pytest.raises(st.CreatorError):
        creator.delete_library_sound(garden["asset"])  # a work uses it


def test_sounds_are_changed_by_hand_and_by_note_without_losing_the_plan(creator):
    work_id, part_id = produced(creator)
    source = creator.flows.sources[0]
    wait_for(creator, creator.sound_idea(work_id, part_id, {})["job"])
    renders = len(creator.vb.batches)
    part = creator.part(work_id, part_id)["part"]
    chair_event = part["soundscape"]["events"][0]
    chair = next(e for e in creator.work(work_id)["work"]["sounds"] if e["name"] == "Chair")

    # one event off, the ornament on: the author outranks the stance
    creator.update_soundscape(work_id, part_id, {"event": chair_event["id"], "patch": {"on": False}})
    ornament = part["soundscape"]["events"][2]
    creator.update_soundscape(work_id, part_id, {"event": ornament["id"], "patch": {"on": True, "level": "louder"}})
    events = creator.part(work_id, part_id)["part"]["soundscape"]["events"]
    assert [(e["plays"], e["why_not"]) for e in events] == [(False, "muted"), (True, None), (True, None)]

    # another recording: an alternative is fetched when it is chosen, and the one before stays a click away
    fetched = len(source.fetched)
    creator.use_sound(work_id, chair["id"], {"alternative": 0})
    after = next(e for e in creator.work(work_id)["work"]["sounds"] if e["id"] == chair["id"])
    assert after["asset"] != chair["asset"]
    assert after["locked"]
    assert len(source.fetched) == fetched + 1
    assert after["alternatives"][0]["asset"] == chair["asset"]
    creator.use_sound(work_id, chair["id"], {"alternative": 0})
    assert next(e for e in creator.work(work_id)["work"]["sounds"] if e["id"] == chair["id"])["asset"] == chair["asset"]
    assert len(source.fetched) == fetched + 1  # back to the first: it is in the library

    # the author's own file, and a sound of their own at a passage
    imported = creator.import_sound(work_id, wav(knock(seed=9)), "My chair.wav", sound_id=chair["id"])
    assert imported["asset"]["source"]["license"] == "own"
    assert imported["asset"]["title"] == "My chair"
    passage = part["segments"][4]["id"]
    made = creator.update_soundscape(work_id, part_id, {"add_event": {"at": passage, "where": "before", "name": "Spoon", "query": "spoon stir cup"}})
    [spoon] = made["created"]
    added = next(e for e in made["part"]["soundscape"]["events"] if e["sound"] == spoon)
    assert added["why_not"] == "waiting"
    assert added["on"] is True
    wait_for(creator, creator.find_sounds(work_id, {"part": part_id})["job"])
    part = creator.part(work_id, part_id)["part"]
    assert next(e for e in part["soundscape"]["events"] if e["sound"] == spoon)["plays"]
    assert part["cut_current"]

    # looking again for one sound keeps the one it had
    wait_for(creator, creator.find_sounds(work_id, {"sound": spoon, "query": "teaspoon stirring"})["job"])
    entry = next(e for e in creator.work(work_id)["work"]["sounds"] if e["id"] == spoon)
    assert entry["query"] == "teaspoon stirring"
    assert entry["alternatives"][0].get("asset")

    # a note: the director keeps the design and changes what was asked ("only the garden, and the music lower")
    creator.update_work(work_id, {"settings": {"sound": "auto"}})
    wait_for(creator, creator.sound_idea(work_id, part_id, {"note": "Only the garden, no single sounds."})["job"])
    part = creator.part(work_id, part_id)["part"]
    assert part["soundscape"]["stance"] == "subtle"
    assert all(e["on"] is False and not e["plays"] for e in part["soundscape"]["events"])
    assert len(part["soundscape"]["events"]) == 4
    assert part["soundscape"]["ambiences"][0]["plays"]
    assert part["soundscape_previous"]["stance"] == "atmospheric"
    sheet = creator.cut(work_id, part_id)["cut"]
    assert [row["kind"] for row in sheet["sound"]] == ["ambience"]
    assert len(creator.vb.batches) == renders  # nothing of all this rendered a voice

    # undo brings the design before the note back; the previous design is also one click away
    creator.undo(work_id)
    assert creator.part(work_id, part_id)["part"]["soundscape"]["stance"] == "atmospheric"
    creator.update_soundscape(work_id, part_id, {"clear": True})
    assert "soundscape" not in creator.part(work_id, part_id)["part"]
    creator.update_soundscape(work_id, part_id, {"restore": True})
    assert creator.part(work_id, part_id)["part"]["soundscape"]["ambiences"][0]["sound"]


def test_a_damaged_file_is_not_used_and_no_connection_is_said_plainly(creator):
    work_id, part_id = produced(creator)
    source = creator.flows.sources[0]
    source.broken = {"teacup-saucer-clink-2"}
    wait_for(creator, creator.sound_idea(work_id, part_id, {})["job"])
    cup = next(e for e in creator.work(work_id)["work"]["sounds"] if e["name"] == "Teacup")
    assert cup["asset_info"]["title"].endswith(" 1")
    assert len(cup["rejected"]) == 1
    assert len(creator.sound_library()["assets"]) == 3

    source.offline = True
    made = creator.update_soundscape(work_id, part_id, {"add_event": {"at": creator.part(work_id, part_id)["part"]["segments"][2]["id"], "name": "Bell", "query": "small bell ring"}})
    job = wait_for(creator, creator.find_sounds(work_id, {})["job"])
    bell = next(e for e in creator.work(work_id)["work"]["sounds"] if e["id"] == made["created"][0])
    assert bell["asset"] is None
    assert "not reachable" in bell["problem"]
    assert any("No recording yet for: Bell" in line["message"] if isinstance(line, dict) else "No recording yet for: Bell" in line for line in job["log"])


def test_sound_and_music_share_a_mix_and_exports_carry_the_credits(creator):
    work_id, part_id = produced(creator)
    source = creator.flows.sources[0]
    wait_for(creator, creator.sound_idea(work_id, part_id, {"music": True})["job"])
    part = creator.part(work_id, part_id)["part"]
    assert part["score"]["sections"]
    assert part["soundscape"]["ambiences"]
    assert "MUSIC OF THIS PART (section id" in next(prompt for task, prompt in creator.assistant.calls if task == "sound")
    theme = part["score"]["themes"][0]
    creator.import_music(work_id, base.music_file(), "Tea Party Theme.wav", theme=theme["id"], part_id=part_id)
    # a recording under an attribution licence
    garden = next(e for e in creator.work(work_id)["work"]["sounds"] if e["name"] == "Garden")
    creator.use_sound(work_id, garden["id"], {"alternative": 0})
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    reply = creator.cut(work_id, part_id)
    sheet, folder = reply["cut"], Path(reply["folder"])
    assert {"master.wav", "voice.wav", "music.wav", "sound.wav"} <= {p.name for p in folder.iterdir()}
    assert sheet["stems"] == {"voice": "voice.wav", "music": "music.wav", "sound": "sound.wav"}
    lengths = {name: len(sc.read_wav((folder / name).read_bytes())[0]) for name in ("master.wav", "voice.wav", "music.wav", "sound.wav")}
    assert lengths["music.wav"] == lengths["sound.wav"]
    assert abs(lengths["master.wav"] - lengths["sound.wav"]) <= 1
    assert sum(1 for c in sheet["credits"] if c["credit"]) == 1

    files = creator.export(work_id, part_id, {"formats": ["wav", "manifest", "stems"]})["files"]
    names = {f["kind"]: f["name"] for f in files}
    assert "credits" in names  # written beside every export when a licence asks for a credit
    out = folder / "exports"
    text = (out / names["credits"]).read_text(encoding="utf-8")
    assert "by A. Recordist is licensed under CC BY 4.0" in text
    assert "No credit required" in text
    manifest = json.loads((out / names["manifest"]).read_text(encoding="utf-8"))
    assert [row["kind"] for row in manifest["sound"]].count("ambience") == 1
    assert manifest["credits"] == sheet["credits"]
    assert all(row["start"] < row["end"] <= sheet["duration"] + 3 for row in manifest["sound"])
    with zipfile.ZipFile(out / names["stems"]) as archive:
        assert {"voice.wav", "music.wav", "sound.wav"} <= set(archive.namelist())

    # a version remembers the sound; restoring it brings the design and its sounds back
    version = creator.save_version(work_id, {"name": "With sound"})["version"]
    creator.update_soundscape(work_id, part_id, {"clear": True})
    diff = creator.version_diff(work_id, version["id"])
    assert any(item["kind"] == "sound" for item in diff["items"])
    creator.restore(work_id, {"version": version["id"], "aspects": [f"sound:{part_id}"]})
    assert creator.part(work_id, part_id)["part"]["soundscape"]["ambiences"][0]["sound"] == garden["id"]
    assert source.fetched  # and nothing of the above asked the server for a voice


def test_an_event_is_as_long_as_its_moment_and_only_what_is_heard_is_looked_for(creator):
    # a telephone that rings four times: one ring is one part of the file, and an event stops at a gap near its length
    ring = np.concatenate([np.concatenate([knock(lead=0.0)[: int(0.9 * RATE)], np.zeros(int(1.1 * RATE), np.float32)]) for _ in range(4)])
    measured = sl.measure(ring, RATE, "event")
    assert len(measured["parts"]) == 4
    start, length, cut = sd.event_window(measured, 1.0)
    assert start < 0.02
    assert length < 1.0
    assert not cut
    assert sd.event_window(measured, 3.0)[1] > 2.0     # two rings fit a three-second moment
    steady = sl.measure(ambience(seconds=6), RATE, "event")
    start, length, cut = sd.event_window(steady, 1.0)
    assert (start, round(length, 2), cut) == (0.0, 1.9, True)  # nothing to stop at: faded out
    assert sl.fit({"title": "phone ring", "duration_s": 2.0}, "phone ring", "event", 2.0) > sl.fit({"title": "phone ring", "duration_s": 11.0}, "phone ring", "event", 2.0)

    # a sound nobody hears at the current stance is not fetched; turning the amount up asks for it
    work_id, part_id = produced(creator)
    source = creator.flows.sources[0]
    creator.assistant.stance = "subtle"
    wait_for(creator, creator.sound_idea(work_id, part_id, {})["job"])
    sounds = {e["name"]: e for e in creator.work(work_id)["work"]["sounds"]}
    assert sounds["Garden"]["asset"]
    assert sounds["Chair"]["asset"]
    assert sounds["Teacup"]["asset"] is None
    assert len(source.fetched) == 2
    creator.update_work(work_id, {"settings": {"sound": "atmospheric"}})
    events = creator.part(work_id, part_id)["part"]["soundscape"]["events"]
    assert [e["why_not"] for e in events] == [None, "waiting", "stance"]
    wait_for(creator, creator.find_sounds(work_id, {"part": part_id})["job"])
    part = creator.part(work_id, part_id)["part"]
    assert [e["plays"] for e in part["soundscape"]["events"]] == [True, True, False]
    assert part["cut_current"]
    # a cafe is not a ballroom: words every room tone shares do not make two recordings the same sound
    library = creator.flows.library
    asset = library.add(wav(ambience(seed=5)), "Interior sparse cafe room tone.wav", kind="ambience", found_for="cafe interior room tone")
    assert library.find("ballroom room tone", "ambience") == []
    assert library.find("quiet cafe ambience", "ambience")[0] == (1.0, asset)


def test_a_new_production_can_ask_for_sound_and_gets_it_in_its_first_mix(creator):
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True, "sound": True})
    wait_for(creator, made["job"])
    part = creator.part(made["work_id"], made["part_id"])["part"]
    assert len(part["cuts"]) == 1  # planned before the voices were recorded: one mix, and it has the sound
    assert part["cut_current"]
    assert part["mix_layers"] == {"music": False, "sound": True, "stance": "atmospheric"}
    tasks = [task for task, _prompt in creator.assistant.calls]
    assert tasks.index("sound") > tasks.index("cast")
    # without the option a production is what it always was
    plain = creator.create({"title": "Tea, plain", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, plain["job"])
    assert "soundscape" not in creator.part(plain["work_id"], plain["part_id"])["part"]
    assert not creator.work(plain["work_id"])["work"].get("sounds")


def test_another_character_for_a_sound_means_another_recording():
    work = {"sounds": [{"id": "fx01", "kind": "ambience", "name": "River", "description": "A real river.", "query": "river gravel", "level": "normal",
                        "asset": "a1", "asset_info": {"id": "a1", "title": "Stream 2", "duration_s": 50, "span": [0, 50], "active_db": -30}},
                       {"id": "fx02", "kind": "event", "name": "Steps", "description": "", "query": "footsteps", "level": "normal", "asset": "a2",
                        "asset_info": {"id": "a2", "title": "Steps", "duration_s": 2, "span": [0, 2], "active_db": -30}}]}
    part = {"segments": [{"id": "s0001", "text": "The river ran."}, {"id": "s0002", "text": "She took three steps."}],
            "soundscape": {"stance": "atmospheric", "ambiences": [{"id": "m01", "from": "s0001", "sound": "fx01"}],
                           "events": [{"id": "e01", "at": "s0002", "where": "after", "sound": "fx02", "tier": 2, "on": None},
                                      {"id": "e02", "at": "s0001", "where": "under", "sound": "fx02", "tier": 2, "on": False}]}}
    reply = {"stance": "atmospheric", "sounds": [{"id": "fx01", "kind": "ambience", "name": "River", "description": "A storybook river.", "query": "gentle brook", "change": True}],
             "ambiences": [{"id": "m01", "from": "s0001", "sound": "fx01"}],
             "events": [{"id": "e01", "at": "s0002", "where": "after", "sound": "fx02", "tier": 2, "on": True, "level": "louder"},
                        {"id": "e02", "at": "s0001", "where": "under", "sound": "fx02", "tier": 2, "on": True}]}
    result = sd.from_assistant(reply, work, part, note="More like a fairy tale, and the steps stronger.")
    river = next(e for e in result["sounds"] if e["id"] == "fx01")
    assert result["changed"] == ["fx01"]
    assert river["asset"] is None
    assert river["query"] == "gentle brook"
    assert river["rejected"] == ["a1"]       # the search will not hand the same recording back
    assert river["was"]["asset"] == "a1"     # and it stays among the alternatives
    events = {e["id"]: e for e in result["soundscape"]["events"]}
    assert (events["e01"]["on"], events["e01"]["level"]) == (None, "louder")  # repeated with "on": it still follows the amount of sound
    assert events["e02"]["on"] is True       # it was silenced: "on" brings it back
    assert next(e for e in result["sounds"] if e["id"] == "fx02")["asset"] == "a2"  # a sound the note did not touch keeps its recording


def test_a_sound_of_a_muted_passage_is_not_heard_somewhere_else():
    info = {"id": "a1", "title": "Steps", "duration_s": 2, "span": [0, 2], "active_db": -30}
    work = {"settings": {}, "sounds": [{"id": "fx01", "kind": "event", "name": "Steps", "query": "footsteps", "level": "normal", "asset": "a1", "asset_info": info}]}
    part = {"segments": [{"id": "s0001", "text": "The river ran.", "role": "narration"}, {"id": "s0002", "text": "She took three steps.", "role": "narration", "silent": True}],
            "soundscape": {"stance": "cinematic", "events": [{"id": "e01", "at": "s0002", "where": "after", "sound": "fx01", "tier": 1}]}}
    assert sd.plan(work, part)["events"] == []       # not moved behind the last passage that is spoken
    assert sd.needed(work, part) == set()            # and nothing is fetched for it
    assert sd.annotate(work, part)["events"][0]["why_not"] == "passage"
    listed = [line.split(" | ")[0] for line in sd.sound_prompt("WORK", work, part).split("PASSAGES")[1].split("SOUNDS OF THIS WORK")[0].splitlines()]
    assert "s0001" in listed
    assert "s0002" not in listed  # the director plans for what is in the production
    part["segments"][1]["silent"] = False
    assert [e["id"] for e in sd.plan(work, part)["events"]] == ["e01"]


def test_a_part_without_sound_keeps_its_signature_and_its_path():
    work = {"id": "w", "settings": {}, "characters": [{"id": "narrator", "voice": {"profile_id": "v", "kind": "cloned"}}], "sounds": []}
    part = {"id": "p", "segments": [{"id": "s0001", "text": "One.", "role": "narration", "speaker": "narrator", "pick": "t1", "takes": []}], "scenes": []}
    plain = doc.cut_signature(work, part)
    part["soundscape"] = sd.normalise({"stance": "cinematic", "ambiences": [{"from": "s0001", "sound": "fx01"}]}, part, {})
    assert doc.cut_signature(work, part) == plain  # a place without a recording plays nothing
    work["sounds"] = [{"id": "fx01", "kind": "ambience", "name": "Room", "asset": "abc", "asset_info": {"id": "abc", "duration_s": 20, "span": [0, 20], "active_db": -30}}]
    part["soundscape"] = sd.normalise({"stance": "cinematic", "ambiences": [{"from": "s0001", "sound": "fx01"}]}, part, sd.palette(work))
    with_sound = doc.cut_signature(work, part)
    assert with_sound != plain
    work["settings"]["sound"] = "off"
    assert doc.cut_signature(work, part) == plain
    work["settings"]["sound"] = "subtle"
    assert doc.cut_signature(work, part) not in {plain, with_sound}  # quieter is another mix
