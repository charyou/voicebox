"""Creator (tools/studio/creator): text coverage, interpretation, casting, production with screening and retakes,
revision, cuts and exports - end to end against a fake assistant and a fake Voicebox server (no GPU, no network).
"""

from __future__ import annotations

import importlib
import importlib.util
import io
import json
import re
import sys
import time
import wave
import zipfile
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).parent / "fixtures" / "creator" / "alice_ch7_opening.txt"


def _package():
    name = "voicebox_studio_creator"
    if name not in sys.modules:
        directory = ROOT / "tools" / "studio" / "creator"
        spec = importlib.util.spec_from_file_location(name, directory / "__init__.py", submodule_search_locations=[str(directory)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return {part: importlib.import_module(f"{name}.{part}") for part in
            ("text", "store", "document", "director", "screen", "mix", "exports", "service", "production", "llm", "voicebox", "intake", "music", "words")}


C = _package()
tx, st, doc, director, sc, mx, ex = C["text"], C["store"], C["document"], C["director"], C["screen"], C["mix"], C["exports"]


# ── fakes ────────────────────────────────────────────────────────────────


def speech(text: str, rate: int = 24000, lead: float = 0.2, level: float = 0.2, silent: bool = False, tone: bool = False) -> bytes:
    """A stand-in take: syllable-like noise bursts (``tone``: a pitched voice instead), about 15 characters per second."""
    seconds = max(0.4, len(text) / 15.0)
    rng = np.random.default_rng(len(text))
    t = np.arange(int(seconds * rate)) / rate
    source = np.sign(np.sin(2 * np.pi * 140 * t)) if tone else rng.standard_normal(len(t))
    body = source.astype(np.float32) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t)) * level
    if silent:
        body *= 0.0
    samples = np.concatenate([np.zeros(int(lead * rate), np.float32), body.astype(np.float32), np.zeros(int(0.3 * rate), np.float32)])
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
    return buffer.getvalue()


class FakeVoicebox:
    def __init__(self) -> None:
        self.generations: dict[str, dict] = {}
        self.saved = [
            {"id": "v-narrator", "name": "Calm Storyteller", "language": "en", "voice_type": "cloned", "description": "A calm male narrator."},
            {"id": "v-girl", "name": "Bright Girl", "language": "en", "voice_type": "cloned", "description": "A bright young girl."},
            {"id": "v-de", "name": "Deutsche Stimme", "language": "de", "voice_type": "cloned", "description": ""},
            {"id": "v-draft", "name": "Some draft", "language": "en", "voice_type": "designed"},
        ]
        self.batches: list[dict] = []
        self.break_first = ""  # the first take of a text containing this is silent (a damaged take)
        self.expressive = True
        self.voiced_donors = False  # designed donors speak with a pitched voice: no whisper to hand over
        self.assets = [{"id": "laugh-m", "kind": "event", "register": "laugh", "gender": "m", "frames": 24, "seconds": 1.9,
                        "label": "Laugh", "voice_profile_id": "v-de"}]
        self.broken: set[str] = set()
        self.counter = 0
        self.aligns = True  # the server can align words
        self.aligned = 0

    def healthy(self):
        return True

    def capabilities(self):
        return {"voice_design": True, "expressive_frames": self.expressive, "hybrid_engine": True, "word_alignment": self.aligns}

    def expression_assets(self):
        return list(self.assets)

    def has_codes(self, generation_id):
        return bool(self.generations.get(generation_id, {}).get("codes"))

    def profiles(self):
        return list(self.saved)

    def profile(self, profile_id):
        return next((p for p in self.saved if p["id"] == profile_id), None)

    def create_design_draft(self, name, language, brief):
        draft = {"id": f"draft-{len(self.saved)}", "name": name, "language": language, "voice_type": "designed", "design_prompt": brief}
        self.saved.append(draft)
        return draft

    def keep_voice(self, generation_id, name, description="", language=None):
        assert name not in {p["name"] for p in self.saved}
        profile = {"id": f"kept-{generation_id}", "name": name, "language": language or "en", "voice_type": "cloned", "description": description,
                   "origin": {"kind": "voice_design", "source_generation_id": generation_id}}
        self.saved.append(profile)
        return profile

    def model_status(self):
        return [{"model_name": "whisper-small", "downloaded": True}]

    def batch(self, items, engine, *, batch_size=4, seed=None, language=None, mode="upstream", keep_codes=False):
        self.batches.append({"engine": engine, "items": items, "mode": mode, "keep_codes": keep_codes})
        generations = []
        for item in items:
            self.counter += 1
            generation_id = f"g{self.counter:04d}"
            broken = bool(self.break_first) and self.break_first in item["text"] and item["text"] not in self.broken
            if broken:
                self.broken.add(item["text"])
            self.generations[generation_id] = {"id": generation_id, "status": "completed", "text": item["text"], "engine": engine,
                                               "profile_id": item["profile_id"], "instruct": item.get("instruct"), "seed": seed, "silent": broken,
                                               "tone": self.voiced_donors and str(item["profile_id"]).startswith("draft-"), "runtime_events": [],
                                               "codes": keep_codes}
            generations.append({"id": generation_id, "seed": seed})
        return {"batch_id": f"b{len(self.batches)}", "generations": generations}

    def generation(self, generation_id):
        return self.generations[generation_id]

    def wait(self, generation_ids, *, timeout=0, poll=0, cancelled=lambda: False, on_progress=None):
        out = {}
        for generation_id in generation_ids:
            out[generation_id] = self.generations[generation_id]
            if on_progress:
                on_progress(self.generations[generation_id])
        return out

    def cancel_batch(self, batch_id, generation_ids):
        pass

    def audio(self, generation_id):
        record = self.generations[generation_id]
        return speech(record["text"], silent=record["silent"], tone=record["tone"])

    def transcribe(self, wav, language, model="small"):
        for record in self.generations.values():
            if speech(record["text"], silent=record["silent"], tone=record["tone"]) == wav:
                return "" if record["silent"] else record["text"]
        return ""

    def align(self, wav, text):
        """Forced alignment stand-in: the fake take speaks 15 characters per second after a 0.2 s lead."""
        if not self.aligns:
            return None
        self.aligned += 1
        words, cursor = [], 0.2
        for word in text.split():
            words.append({"text": word, "start": round(cursor, 3), "end": round(cursor + len(word) / 15.0, 3), "score": 0.95, "reliable": True})
            cursor += (len(word) + 1) / 15.0
        return {"model": "fake_fa", "duration": cursor, "words": words}

    def similarity(self, generation_id, profile_id):
        return 0.8

    def analysis(self, generation_id):
        return {"gender": {"flip_suspected": False}}


class FakeAssistant:
    """Answers each task the way the real assistant is asked to, from the prompt alone."""

    def __init__(self, ready: bool = True) -> None:
        self.ready = ready
        self.calls: list[tuple[str, str]] = []
        self.cast_mode = "mixed"

    def status(self):
        return {"ready": self.ready, "active": "chatgpt" if self.ready else None, "chatgpt": {"signed_in": self.ready, "email": None},
                "api": {}, "models": {}, "tasks": [], "recent": []}

    def configure(self, payload):
        return self.status()

    def json(self, task, instructions, prompt, required=()):
        self.calls.append((task, prompt))
        if task in {"understand", "direct"}:
            return self._interpret(prompt, "summary" in instructions)
        if task == "quick" and "cut off by the next speaker" in instructions:
            return {"lines": [{"id": line, "more": "you should listen to me for once"} for line in re.findall(r"^LINE (s\d{4}):", prompt, flags=re.M)]}
        if task == "cast":
            wanted = re.findall(r"^- (\w+) \| ", prompt.split("CHARACTERS THAT NEED A VOICE")[1].split("SAVED VOICES")[0], flags=re.M)
            voices = re.findall(r"^(\d+) \| ([^|]+) \|", prompt.split("SAVED VOICES")[1], flags=re.M)
            cast = []
            for character in wanted:
                match = next((n for n, name in voices if (character == "narrator" and "Storyteller" in name) or (character == "alice" and "Girl" in name)), None)
                if match and self.cast_mode == "mixed":
                    cast.append({"character": character, "use": int(match), "why": "fits"})
                else:
                    cast.append({"character": character, "use": None, "design": {"brief": f"A distinct voice for {character}, about forty, warm and dry.",
                                                                                 "audition": "Well now, this is a line long enough to become a voice, said with some character and a pause."}, "why": "new"})
            return {"cast": cast}
        if task == "music":
            passages = re.findall(r"^(s\d{4}) \|", prompt, flags=re.M)
            return {"idea": "A whimsical waltz opens the table; the quarrel at the end stays dry.",
                    "sections": [{"from": passages[0], "title": "At the table", "function": "Opens the world before the first words.",
                                  "mood": "whimsical, light", "music": True, "theme": "A", "level": "normal", "lead_in_s": 3},
                                 {"from": passages[len(passages) // 2], "title": "The quarrel", "function": "No music: the rudeness lands dry.",
                                  "music": False, "theme": None}],
                    "themes": [{"key": "A", "name": "Tea waltz", "concept": "A light waltz for the endless tea.",
                                "prompt": "Whimsical Victorian chamber waltz, 96 BPM, pizzicato strings and celesta, instrumental, no vocals.", "track": None}],
                    "mix": {"duck": True, "level": "medium"}}
        if task == "tidy":
            self.tidy_prompts = [*getattr(self, "tidy_prompts", []), prompt]
            if "PROBLEMS" in prompt:  # the repair round: the word-changing rule is gone
                return {"recipe": [{"op": "drop_lines", "pattern": r"^\s*\d+\s*$", "why": "page numbers"}, {"op": "drop_lines", "pattern": "^The Queen's Garden$", "why": "running head"}, {"op": "join_hyphenated"},
                                   {"op": "unwrap"}], "shape": "prose", "notes": "Removed page numbers and joined split words."}
            return {"recipe": [{"op": "drop_lines", "pattern": r"^\s*\d+\s*$"}, {"op": "replace", "pattern": "Queen", "with": "King"},
                               {"op": "join_hyphenated"}, {"op": "unwrap"}], "shape": "prose"}
        if task == "brackets":
            # a gloss after a word becomes an apposition with an article; a longer remark an aside; one answer rewrites
            passages = []
            for n, text in re.findall(r"^\[(\d+)\] [^|]+\| (.+)$", prompt, flags=re.M):
                kinds = ["gloss" if len(inner.split()) == 1 else "aside" for inner in re.findall(r"\(([^()]+)\)", text)]
                say = re.sub(r" \((\w+)\)", r", eine \1,", text)
                say = re.sub(r" \(([^()]+)\)", " \u2013 \\1 \u2013", say)  # an aside between pauses (en dashes)
                if "Treppe" in text:
                    say = "Er stieg die Treppe hinunter."  # not the text any more: the rules read this one
                passages.append({"n": int(n), "brackets": kinds, "say": say})
            return {"passages": passages}
        if task == "write":
            return {"title": "The Kettle", "kind": "podcast", "notes": "Kept it short.",
                    "text": "# Cold open\n\nHOST: Welcome back to Small Hours. Tonight, a kettle.\n(the kettle starts to whistle)\nMIRA: Is it supposed to do that?\nHOST: It has opinions, Mira. Let it speak."}
        if task == "revise":
            selected = re.findall(r"^> (s\d{4}) \|", prompt, flags=re.M)
            note = prompt.rsplit("THE AUTHOR'S NOTE:", 1)[1].strip()
            if "beats" in note:
                line = re.search(rf"^> {selected[0]} \|.*\| (.+)$", prompt, flags=re.M).group(1)
                middle = line.split(" ", 3)[3][:12]
                return {"understanding": "Two beats.", "changes": [{"id": selected[0], "beats": [
                    {"start": line[:8], "direction": {"emotion": "angry", "intensity": 4, "instruct": "Sharp and angry."}},
                    {"start": middle, "direction": {"emotion": "tearful", "intensity": 4, "instruct": "Voice breaking, close to tears."}}]}]}
            if "whisper" in note:
                return {"understanding": "Whispered.", "changes": [{"id": selected[0], "direction": {
                    "emotion": "secretive", "intensity": 2, "instruct": "Secretive and close.", "event": "whisper"}}]}
            if "who" in note:
                return {"understanding": "Reassigned.", "changes": [{"id": selected[0], "speaker": "hatter"}]}
            return {"understanding": "Made it disappointed instead of angry.", "changes": [
                {"id": selected[0], "direction": {"emotion": "disappointed", "intensity": 3, "instruct": "Quiet, let down, slower."}},
                {"id": "s9999", "direction": {"emotion": "x", "intensity": 1, "instruct": "ignored"}}]}
        raise AssertionError(task)

    def _interpret(self, prompt: str, understand: bool) -> dict:
        block = prompt.split("ATOMS TO ANNOTATE")[-1] if "ATOMS TO ANNOTATE" in prompt else prompt.split("TEXT IN ATOMS:")[-1]
        lines = []
        known = "alice |" in prompt.split("TEXT IN ATOMS")[0]
        for index, code, hint, body in re.findall(r"^\[(\d+)\|(\w)\](?: <([^>]+)>)? (.*)$", block, flags=re.M):
            if code == "Q":
                speaker = "Hatter" if "raven" in body or "hair" in body else ("March Hare" if "wine" in body or "civil of you to sit" in body else "Alice")
                entry = {"i": int(index), "s": "alice" if (speaker == "Alice" and known) else speaker, "r": "speech", "e": "indignant" if "PLENTY" in body else "curious",
                         "n": 4 if "PLENTY" in body else 2, "d": "Indignant, sharp." if "PLENTY" in body else ("" if "Exactly so" in body else "Lightly curious.")}
                if "No room" in body:
                    entry.update({"c": 0.5, "alt": "Hatter"})
                lines.append(entry)
            elif code == "L":
                entry = {"i": int(index), "s": hint.split(" / ")[0].title(), "r": "speech", "e": "dry", "n": 2, "d": "Dry and warm."}
                aside = hint.split(" / ")[1] if " / " in hint else ""
                if aside in {"whispering", "laughing", "crying"}:
                    entry["x"] = {"whispering": "whisper", "laughing": "laugh", "crying": "cry"}[aside]
                lines.append(entry)
            elif code == "H":
                lines.append({"i": int(index), "s": "narrator", "r": "heading", "say": "Chapter seven: A Mad Tea-Party" if "VII" in body else ""})
            elif code == "D":
                lines.append({"i": int(index), "r": "stage"})
            else:
                tag = bool(re.fullmatch(r"(said|thought|added|replied) [\w ]+[.;,]?|she remarked\.", body.strip()))
                lines.append({"i": int(index), "s": "narrator", "r": "tag" if tag else "narration", "n": 1})
        reply = {"lines": lines}
        if understand:
            names = {entry["s"] for entry in lines if entry.get("r") == "speech"}
            reply.update({
                "title": "", "summary": "Alice joins a tea party.", "arc": "Polite, then prickly.",
                "work": {"premise": "A girl in a nonsense world.", "style": "Dry Victorian whimsy.", "narration": "A wry storyteller."},
                "characters": [{"name": name, "role": "host" if name == "Host" else "character", "gender": "f" if name in {"Alice", "Mira"} else "m", "age": "adult",
                                "description": f"{name} is at the table.", "delivery": "Brisk.", "voice_brief": f"A voice for {name}.",
                                "evidence": "Your hair wants cutting" if name == "Hatter" else "this quote is not in the text"} for name in sorted(names) if name != "alice"],
                "updates": [{"id": "alice", "note": "She sits down uninvited.", "evidence": "she sat down in a large arm"},
                            {"id": "alice", "note": "She can fly.", "evidence": "Alice flew over the table"}] if known else [],
                "scenes": [{"start": 0, "title": "The table", "mood": "odd, prickly", "direction": "Brisk ping-pong."}],
            })
        return reply


def wait_for(creator, job: dict, seconds: float = 20.0) -> dict:
    deadline = time.time() + seconds
    while time.time() < deadline:
        current = creator.job(job["id"])["job"]
        if current["status"] != "running":
            assert current["status"] == "done", current
            return current
        time.sleep(0.02)
    raise AssertionError("job did not finish")


@pytest.fixture
def creator(tmp_path):
    return C["service"].Creator(st.CreatorStore(tmp_path / "creator"), FakeAssistant(), FakeVoicebox())


# ── text ─────────────────────────────────────────────────────────────────


def test_every_character_of_a_text_is_in_exactly_one_atom():
    source = FIXTURE.read_text(encoding="utf-8")
    text, atoms = tx.atomize(source)
    assert tx.primary_quote_style(text) == "single"
    assert tx.check_coverage(text, [(a.start, a.end) for a in atoms]) == {"ok": True, "missing": [], "overlap": 0}
    assert all(text[a.start: a.end] == a.text for a in atoms)
    assert max(len(a.text) for a in atoms) <= tx.MAX_ATOM_CHARS
    kinds = [a.kind for a in atoms[:5]]
    assert kinds == ["heading", "prose", "quote", "prose", "quote"]
    assert "it's asleep" in atoms[4].text  # an apostrophe does not end a quotation


def test_scripts_keep_speaker_names_out_of_the_spoken_text():
    text, atoms = tx.atomize("# Episode 3\n\nHOST: Welcome back.\n(music fades)\nMIRA (whispering): Is it on?\nHost: It's ON.")
    assert [(a.kind, a.speaker_hint, a.text) for a in atoms] == [
        ("heading", "", "# Episode 3"), ("line", "HOST", "Welcome back."), ("direction", "", "(music fades)"),
        ("line", "MIRA", "Is it on?"), ("line", "Host", "It's ON.")]
    assert atoms[3].aside == "whispering"
    assert tx.check_coverage(text, [(a.start, a.end) for a in atoms])["ok"]


def test_long_narration_is_cut_at_sentences():
    sentence = "The road went on and on under a low grey sky, and nobody spoke. "
    text, atoms = tx.atomize(sentence * 14)
    assert len(atoms) > 2
    assert all(len(a.text) <= tx.MAX_ATOM_CHARS for a in atoms)
    assert all(a.text.endswith(".") for a in atoms)
    assert tx.check_coverage(text, [(a.start, a.end) for a in atoms])["ok"]


def test_reading_form_keeps_the_words_and_drops_what_is_not_spoken():
    assert tx.spoken_text("'There's PLENTY of room!'", "quote") == "There's plenty of room!"
    assert tx.spoken_text("'Have some wine,'", "quote") == "Have some wine."
    assert tx.spoken_text("a large arm\u2013chair at one end", "prose") == "a large arm-chair at one end"
    assert tx.spoken_text("'I do,' at least—at least I mean", "prose").count("\u2013") == 1
    assert tx.spoken_text("CHAPTER VII: A MAD TEA-PARTY", "heading") == "Chapter VII: A Mad Tea-Party"
    assert tx.emphasised_words("It was the BEST butter, said the BBC on TV") == ["BEST", "BBC"]
    assert tx.detect_language("Das ist nicht der Weg, und er weiß es.") == "de"


def test_a_write_waits_for_a_reader_instead_of_failing(tmp_path, monkeypatch):
    """Windows refuses to replace a file that is open elsewhere; a production must not die of a page reload."""
    import os

    target = tmp_path / "part.json"
    st.atomic_write(target, "{}")
    real, calls = os.replace, {"n": 0}

    def busy(source, destination):
        calls["n"] += 1
        if calls["n"] <= 3:
            raise PermissionError(5, "Zugriff verweigert")
        real(source, destination)

    monkeypatch.setattr(st.os, "replace", busy)
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)
    st.atomic_write(target, '{"ok": true}')
    assert st.read_json(target) == {"ok": True}
    assert list(tmp_path.iterdir()) == [target]  # no temporary file left behind

    calls["n"] = -100  # busy for good: the error surfaces and the temporary file is removed
    monkeypatch.setattr(st.os, "replace", lambda _a, _b: (_ for _ in ()).throw(PermissionError(5, "busy")))
    with pytest.raises(PermissionError):
        st.atomic_write(target, "{}")
    assert list(tmp_path.iterdir()) == [target]


def test_hard_wrapped_text_with_untidy_quotes_is_read_as_paragraphs():
    """A page copied from a PDF: lines broken mid-sentence, no blank lines, straight opening and curly closing marks."""
    import textwrap

    paragraphs = [
        "Chapter 1 \u2013 The Lamp.",
        "Mr. Hale lived at number nine, and he was proud to say that nothing unusual had ever happened there, thank you very much.",
        'One evening the lamp in the hall went out. "Not again,” said Mr. Hale, who disliked surprises. "It was new in March.”',
        "“Then it is not the lamp,” said his wife. She had been waiting for this for some time, and she was not at all sorry.",
    ]
    newline = chr(10)
    wrapped = newline.join(newline.join(textwrap.wrap(p, 46)) for p in paragraphs)
    assert newline * 2 not in wrapped
    text, atoms = tx.atomize(wrapped)
    assert tx.check_coverage(text, [(a.start, a.end) for a in atoms])["ok"]
    assert [a.kind for a in atoms] == ["heading", "prose", "prose", "quote", "prose", "quote", "quote", "prose"]
    assert len({a.paragraph for a in atoms}) == 4  # four paragraphs, not one per line
    narration = atoms[1]
    assert newline in narration.text  # the source stays as it was pasted ...
    assert tx.spoken_text(narration.text) == paragraphs[1]  # ... and is read as one flowing sentence
    assert tx.spoken_text(atoms[3].text, "quote") == "Not again."  # mixed marks still close a quotation
    assert tx.spoken_text(atoms[6].text, "quote") == "Then it is not the lamp."
    assert all('"' not in tx.spoken_text(a.text, a.kind) and "”" not in tx.spoken_text(a.text, a.kind) for a in atoms)
    verse = newline.join(["Roses are red", "Violets are blue", "Sugar is sweet", "And so are you"])
    assert [tx.spoken_text(a.text) for a in tx.atomize(verse)[1]] == ["Roses are red, Violets are blue, Sugar is sweet, And so are you"]
    lines = newline.join(["First sentence here.", "Second sentence here.", "Third one follows.", "And a fourth."])
    assert len(tx.atomize(lines)[1]) == 4


def test_german_quotes_are_found():
    _text, atoms = tx.atomize("„Guten Morgen“, sagte Anna. „Ich hab’s gewusst.“")  # noqa: RUF001 - the typographic character is the test input
    assert [a.kind for a in atoms] == ["quote", "prose", "quote"]


# ── screening ────────────────────────────────────────────────────────────


def test_screen_reports_reasons_not_scores():
    samples, rate = sc.read_wav(speech("There is plenty of room at this table for everyone."))
    good = sc.judge(sc.measure(samples, rate), "There is plenty of room at this table for everyone.",
                    "There is plenty of room at this table for everyone", "en")
    assert good["level"] == "ok"
    assert good["reasons"] == []
    silent = sc.judge(sc.measure(*sc.read_wav(speech("Hello there", silent=True))), "Hello there", "", "en")
    assert silent["level"] == "fail"
    assert silent["reasons"][0]["code"] == "silent"
    wrong = sc.judge(sc.measure(samples, rate), "There is plenty of room at this table for everyone.", "There is twenty brooms and a cable for anyone", "en")
    assert wrong["level"] == "fail"
    assert any(r["code"] == "words" for r in wrong["reasons"])
    runaway = sc.judge(sc.measure(*sc.read_wav(speech("x" * 400))), "No room!", "No room", "en")
    assert any(r["code"] == "runaway" for r in runaway["reasons"])


def test_words_check_forgives_what_is_not_an_error():
    assert sc.text_error("a large arm-chair, the colour of honey", "a large armchair the color of honey")["cer"] < 0.05
    assert sc.text_error("It took nine seconds", "It took 9 seconds")["wer"] == 0
    laugh = sc.text_error("I knew it", "Haha, I knew it")
    assert laugh["wer"] == 0
    assert laugh["added_sounds"] == 1
    assert sc.judge({"speech_s": 1.0, "finite": True}, "What?", "Haha, what?", "en")["reasons"][0]["code"] == "added_sound"
    short = sc.judge({"speech_s": 0.6, "finite": True}, "Nor I,", "Nor eye", "en")
    assert short["level"] != "fail"  # never a hard gate on a very short line
    strong = sc.judge({"speech_s": 2.0, "finite": True}, "Get out of my house right now!", "Get out of my house right now", "en", strong=True)
    assert strong["level"] == "ok"
    assert strong["reasons"][0]["level"] == "ear"


def test_montage_levels_takes_and_places_them_by_structure():
    loud, rate = sc.read_wav(speech("A fairly long line of narration to place first.", level=0.4))
    quiet, _ = sc.read_wav(speech("And a much quieter answer after it.", level=0.02))
    items = [{"id": "a", "samples": loud, "rate": rate, "speaker": "n", "role": "narration", "paragraph": 0, "scene": "sc01", "text": "x" * 80},
             {"id": "b", "samples": quiet, "rate": rate, "speaker": "x", "role": "speech", "paragraph": 1, "scene": "sc01", "text": "y" * 80},
             {"id": "c", "samples": quiet, "rate": rate, "speaker": "x", "role": "speech", "paragraph": 2, "scene": "sc02", "text": "z" * 80}]
    audio, rate, cues = mx.assemble(items)
    assert [c["id"] for c in cues] == ["a", "b", "c"]
    assert cues[1]["gap_ms"] == 560
    assert cues[2]["gap_ms"] == 1300  # a new paragraph, then a new scene
    assert cues[1]["gain_db"] - cues[0]["gain_db"] > 15  # the quiet take was lifted to the same speech level
    assert abs(cues[1]["start"] - cues[0]["end"] - 0.56) < 0.01
    assert float(np.max(np.abs(audio))) <= 0.9
    assert mx.gap_ms({"paragraph": 1, "scene": "s", "speaker": "a", "role": "speech", "text": "'Have some wine,'"},
                     {"paragraph": 1, "scene": "s", "speaker": "n", "role": "tag", "text": "said the Hare."}) == 150


# ── the whole flow ───────────────────────────────────────────────────────


def test_a_book_grows_chapter_by_chapter_and_keeps_its_cast(creator):
    fake = creator.vb
    first = creator.create({"title": "Alice", "kind": "book", "text": "Alice was beginning to get very tired. 'What is the use of a book,' thought Alice, 'without pictures?'",
                            "auto": True})
    wait_for(creator, first["job"])
    work = creator.work(first["work_id"])["work"]
    cast = {c["id"]: c for c in work["characters"]}
    assert set(cast) == {"narrator", "alice"}
    assert cast["narrator"]["voice"]["profile_id"] == "v-narrator"
    assert cast["alice"]["voice"]["profile_id"] == "v-girl"
    assert cast["alice"]["voice"]["status"] == "proposed"
    creator.update_character(work["id"], "alice", {"voice": {"confirm": True}, "description": "A curious, well-mannered girl of seven."})
    assert work["bible"]["style"] == "Dry Victorian whimsy."

    second = creator.create({"work_id": work["id"], "text": FIXTURE.read_text(encoding="utf-8"), "auto": False})
    job = wait_for(creator, second["job"])
    work = creator.work(work["id"])["work"]
    cast = {c["id"]: c for c in work["characters"]}
    assert set(cast) == {"narrator", "alice", "hatter", "march_hare"}  # no second Alice
    assert sorted(job["result"]["new_characters"]) == ["hatter", "march_hare"]
    assert cast["alice"]["voice"] == {**cast["alice"]["voice"], "profile_id": "v-girl", "status": "confirmed"}  # untouched
    assert cast["alice"]["description"] == "A curious, well-mannered girl of seven."  # the user's words are kept
    assert [h["note"] for h in cast["alice"]["history"]] == ["She sits down uninvited."]  # the invented fact had no evidence
    assert cast["hatter"]["evidence"]
    assert not cast["march_hare"]["evidence"]
    assert cast["hatter"]["voice"]["source"] == "designed"
    assert cast["hatter"]["voice"]["profile_id"].startswith("kept-")
    assert len(cast["hatter"]["voice"]["candidates"]) == 2
    assert cast["hatter"]["voice"]["profile_id"] != cast["march_hare"]["voice"]["profile_id"]
    assert work["parts"][1]["title"] == "Chapter VII: A Mad Tea-Party"

    part = creator.part(work["id"], second["part_id"])["part"]
    assert part["coverage"]["ok"]
    assert part["text_locked"]
    assert part["counts"]["missing"] == part["counts"]["spoken"] > 40
    assert part["counts"]["uncertain"] == 1
    heading = part["segments"][0]
    assert heading["role"] == "heading"
    assert heading["spoken_text"] == "Chapter seven: A Mad Tea-Party"
    plenty = next(s for s in part["segments"] if "PLENTY" in s["text"])
    assert plenty["speaker"] == "alice"
    assert plenty["state"]["directed"]
    assert plenty["direction"]["intensity"] == 4
    assert any(s["role"] == "tag" for s in part["segments"])

    fake.break_first = "wants cutting"
    produced = wait_for(creator, creator.produce(work["id"], part["id"], {})["job"])
    part = creator.part(work["id"], part["id"])["part"]
    assert part["counts"]["ok"] == part["counts"]["spoken"]
    assert part["counts"]["missing"] == 0
    assert part["cut_current"]
    assert part["complete"]
    hair = next(s for s in part["segments"] if "wants cutting" in s["text"])
    assert [t["status"] for t in hair["takes"]] == ["ok", "ok"]
    assert hair["takes"][0]["screen"]["level"] == "fail"
    assert hair["pick"] == hair["takes"][1]["id"]
    assert hair["takes"][1]["reason"] == "auto-retake"  # repaired before the user ever heard it
    assert len(plenty["takes"]) == 1 or True
    plenty = next(s for s in part["segments"] if "PLENTY" in s["text"])
    assert len(plenty["takes"]) == 2  # a strong line gets two candidates
    assert "Stress 'plenty'" in plenty["takes"][0]["instruct"]
    engines = {b["engine"] for b in fake.batches}
    assert engines == {"qwen_voice_design", "qwen", "qwen_custom_voice"}
    assert produced["result"]["cut"] == "c001"

    # nothing is rendered twice
    before = fake.counter
    wait_for(creator, creator.produce(work["id"], part["id"], {})["job"])
    assert fake.counter == before

    # recast one character: exactly their lines are redone, the old takes stay
    hatter_lines = [s["id"] for s in part["segments"] if s["speaker"] == "hatter"]
    creator.update_character(work["id"], "hatter", {"voice": {"profile_id": "v-narrator"}})
    part = creator.part(work["id"], part["id"])["part"]
    assert sorted(s["id"] for s in part["segments"] if s["state"]["state"] == "stale") == sorted(hatter_lines)
    assert all(s["state"]["why"] == "voice" for s in part["segments"] if s["state"]["state"] == "stale")
    assert not part["complete"]
    wait_for(creator, creator.produce(work["id"], part["id"], {})["job"])
    part = creator.part(work["id"], part["id"])["part"]
    assert fake.counter - before == len(hatter_lines)
    redone = next(s for s in part["segments"] if s["id"] == hatter_lines[0])
    assert redone["previous_pick"]
    assert redone["previous_pick"] != redone["pick"]
    # the mix before the recast was a draft (no export, no version names it): the new mix replaces it (ADR-0014)
    assert [c["id"] for c in part["cuts"]] == ["c002"]

    # the stored documents survive a restart
    again = C["service"].Creator(st.CreatorStore(creator.store.root), FakeAssistant(), fake)
    assert again.part(work["id"], part["id"])["part"]["segments"] == part["segments"]
    assert again.overview()["works"][0]["id"] == work["id"]


def test_a_note_changes_only_what_it_is_about_and_keeps_the_old_take(creator):
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    part = creator.part(work_id, part_id)["part"]
    target = next(s for s in part["segments"] if "civil of you to offer" in s["text"])
    rendered = creator.vb.counter
    job = wait_for(creator, creator.revise(work_id, part_id, {"note": "She is not angry here, she is disappointed.", "segments": [target["id"]]})["job"])
    plan = job["result"]["plan"]
    assert [c["id"] for c in plan["changes"]] == [target["id"]]  # the unknown id was dropped
    assert creator.vb.counter == rendered  # a plan is a proposal: nothing rendered yet
    applied = creator.apply_revision(work_id, part_id, {"plan": plan})
    assert applied["touched"] == [target["id"]]
    wait_for(creator, applied["job"])
    assert creator.vb.counter == rendered + 1
    part = creator.part(work_id, part_id)["part"]
    after = next(s for s in part["segments"] if s["id"] == target["id"])
    assert after["direction"]["emotion"] == "disappointed"
    assert "direction" in after["locked"]
    assert after["previous_pick"] == target["pick"]
    assert after["pick"] != target["pick"]
    assert after["state"]["state"] == "ok"
    assert st.take(after, after["pick"])["instruct"] == "Quiet, let down, slower."
    assert st.take(after, after["pick"])["reason"] == "revise"

    # the user prefers the old take: it is restored and stays, even though the direction is newer
    creator.update_segments(work_id, part_id, {"ids": [target["id"]], "patch": {"pick": target["pick"]}})
    kept = next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == target["id"])
    assert kept["pick"] == target["pick"]
    assert kept["state"]["state"] == "ok"

    # a re-interpretation does not undo the user's direction
    wait_for(creator, creator.interpret(work_id, part_id, {})["job"])
    kept = next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == target["id"])
    assert kept["direction"]["emotion"] == "disappointed"
    assert kept["pick"] == target["pick"]
    assert len(kept["takes"]) == 2

    # a correction of the speaker by note, and a line split into two beats
    other = next(s for s in part["segments"] if "PLENTY" in s["text"])
    job = wait_for(creator, creator.revise(work_id, part_id, {"note": "who: that is the Hatter", "segments": [other["id"]], "apply": True})["job"])
    moved = next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == other["id"])
    assert moved["speaker"] == "hatter"
    assert moved["state"]["state"] == "ok"
    assert job["result"]["touched"] == [other["id"]]
    long_line = next(s for s in part["segments"] if "sit down without being invited" in s["text"])
    count = len(creator.part(work_id, part_id)["part"]["segments"])
    wait_for(creator, creator.revise(work_id, part_id, {"note": "two beats: first angry, then tearful", "segments": [long_line["id"]], "apply": True})["job"])
    part = creator.part(work_id, part_id)["part"]
    assert len(part["segments"]) == count + 1
    index = next(k for k, s in enumerate(part["segments"]) if s["id"] == long_line["id"])
    first, second = part["segments"][index], part["segments"][index + 1]
    assert first["text"] + " " + second["text"] == long_line["text"] or first["text"] + second["text"] == long_line["text"].replace(" ", "", 0)
    assert first["direction"]["emotion"] == "angry"
    assert second["direction"]["emotion"] == "tearful"
    assert first["state"]["state"] == second["state"]["state"] == "ok"
    assert tx.check_coverage(part["text"], [(s["start"], s["end"]) for s in part["segments"]])["ok"]


def test_exports_describe_exactly_the_audio_they_come_with(creator):
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    result = creator.export(work_id, part_id, {"formats": ["wav", "manifest", "srt", "vtt", "transcript", "stems"]})
    kinds = {f["kind"]: f for f in result["files"]}
    assert set(kinds) == {"wav", "manifest", "srt", "vtt", "transcript", "stems"}
    folder = Path(result["folder"])
    manifest = json.loads((folder / kinds["manifest"]["name"]).read_text(encoding="utf-8"))
    assert manifest["schema"] == "voicebox-creator-production/1"
    assert manifest["cut"]["id"] == "c001"
    part = creator.part(work_id, part_id)["part"]
    spoken = [s for s in part["segments"] if s["state"]["state"] != "silent"]
    assert [s["id"] for s in manifest["segments"]] == [s["id"] for s in spoken]
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(manifest["segments"], manifest["segments"][1:], strict=False))
    with wave.open(str(folder / kinds["wav"]["name"])) as handle:
        duration = handle.getnframes() / handle.getframerate()
    assert abs(duration - manifest["cut"]["duration"]) < 0.01
    assert manifest["segments"][-1]["end"] < duration
    assert all(seg["text"] == part["text"][seg["source_span"][0]: seg["source_span"][1]] for seg in manifest["segments"])
    assert manifest["timing"]["word_times"] == f"forced alignment for {len(manifest['segments'])} of {len(manifest['segments'])} segments"
    with zipfile.ZipFile(folder / kinds["stems"]["name"]) as archive:
        names = set(archive.namelist())
    assert {"production.json", "master.wav", "README.txt"} <= names
    assert all(seg["take"]["file"] in names for seg in manifest["segments"])
    srt = (folder / kinds["srt"]["name"]).read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:00,250 --> ")
    assert "Alice: " in srt
    assert all(len(line) <= ex.CAPTION_CHARS + 20 for line in srt.splitlines())

    # a retake makes a new cut; the old cut and its exports stay as they were
    first_manifest = (folder / kinds["manifest"]["name"]).read_bytes()
    target = spoken[5]["id"]
    wait_for(creator, creator.produce(work_id, part_id, {"segments": [target], "force": True})["job"])
    second = creator.export(work_id, part_id, {"formats": ["manifest"]})
    assert second["cut"] == "c002"
    assert (folder / kinds["manifest"]["name"]).read_bytes() == first_manifest
    new_manifest = json.loads((Path(second["folder"]) / second["files"][0]["name"]).read_text(encoding="utf-8"))
    changed = [a["id"] for a, b in zip(manifest["segments"], new_manifest["segments"], strict=True) if a["take"]["id"] != b["take"]["id"]]
    assert changed == [target]
    assert json.loads((folder.parent.parent / "latest.json").read_text(encoding="utf-8"))["cut"] == "c002"
    with pytest.raises(st.CreatorError):
        creator.cut_file(work_id, part_id, "latest", "..\\..\\work.json")
    # every mix stays reachable, newest first, with what was exported from it; an earlier one can still be exported
    history = creator.cuts(work_id, part_id)["cuts"]
    assert [cut["id"] for cut in history] == ["c002", "c001"]
    assert {f["kind"] for f in history[1]["files"]} >= {"wav", "manifest", "stems"}
    assert "signature" not in history[0]
    again = creator.export(work_id, part_id, {"formats": ["transcript"], "cut": "c001"})
    assert again["cut"] == "c001"
    assert (folder / kinds["manifest"]["name"]).read_bytes() == first_manifest


def test_the_video_line_is_the_works_own_or_the_studio_default(creator):
    sheet = {"created_at": "2026-11-27T10:00:00Z", "work": {"title": "Tea"}, "part": {"title": "Chapter VII"}}
    assert ex.video_line("Voicebox Studio · {date} · @me", sheet, "de") == "Voicebox Studio · 27.11.26 · @me"
    assert ex.video_line("{work} - {part}, {date}", sheet, "en") == "Tea - Chapter VII, 27 Nov 2026"
    assert ex.video_line("{nothing} stays", sheet, "fr") == "{nothing} stays"
    assert creator.settings()["settings"]["video_line"] == ex.DEFAULT_VIDEO_LINE
    work = st.CreatorStore(creator.store.root).create_work("Tea")
    assert creator.video_line_template(work) == ex.DEFAULT_VIDEO_LINE
    assert creator.update_settings({"video_line": "Studio · {date} · @me"})["settings"]["video_line"] == "Studio · {date} · @me"
    assert creator.video_line_template(creator.store.work(work["id"])) == "Studio · {date} · @me"
    creator.update_work(work["id"], {"settings": {"disclosure": "Only for this work"}})
    assert creator.video_line_template(creator.store.work(work["id"])) == "Only for this work"
    creator.update_work(work["id"], {"settings": {"disclosure": ""}})  # back to the default
    assert creator.video_line_template(creator.store.work(work["id"])) == "Studio · {date} · @me"
    assert creator.update_settings({"video_line": ""})["settings"]["video_line"] == ex.DEFAULT_VIDEO_LINE


def test_from_an_idea_to_a_script_with_its_own_cast(creator):
    creator.assistant.cast_mode = "design"
    made = creator.create({"premise": "A late-night radio host and a producer argue about a haunted kettle.", "kind": "podcast", "auto": True, "minutes": 1})
    wait_for(creator, made["job"])
    work = creator.work(made["work_id"])["work"]
    part = creator.part(made["work_id"], made["part_id"])["part"]
    assert work["kind"] == "podcast"
    assert part["origin"] == "written"
    assert not part["text_locked"]
    assert part["title"] == "The Kettle"
    assert [c["id"] for c in work["characters"]] == ["host", "mira"]  # a script has no narrator unless it writes one
    assert [(s["role"], s["speaker"]) for s in part["segments"]] == [("heading", "narrator"), ("speech", "host"), ("stage", None), ("speech", "mira"), ("speech", "host")] or \
        [s["role"] for s in part["segments"]] == ["heading", "speech", "stage", "speech", "speech"]
    stage = next(s for s in part["segments"] if s["role"] == "stage")
    assert stage["state"]["state"] == "silent"
    assert part["counts"]["ok"] >= 3
    assert part["cuts"]
    # the wording of a written piece may be edited; the edited line is re-rendered, nothing else
    line = next(s for s in part["segments"] if s["speaker"] == "mira")
    before = creator.vb.counter
    creator.update_segments(made["work_id"], made["part_id"], {"ids": [line["id"]], "patch": {"text": "Is it... supposed to scream like that?"}})
    wait_for(creator, creator.produce(made["work_id"], made["part_id"], {})["job"])
    assert creator.vb.counter == before + 1


def test_without_an_assistant_a_script_still_becomes_audio(tmp_path):
    creator = C["service"].Creator(st.CreatorStore(tmp_path / "creator"), FakeAssistant(ready=False), FakeVoicebox())
    with pytest.raises(st.CreatorError) as error:
        creator.create({"premise": "An idea only."})
    assert error.value.code == "assistant_required"
    made = creator.create({"title": "Plain", "text": "ANNA: Good morning, Ben.\nBEN: Is it? I had not noticed.\nANNA: It is. Look outside.", "auto": False})
    wait_for(creator, made["job"])
    work = creator.work(made["work_id"])["work"]
    assert [c["name"] for c in work["characters"]] == ["ANNA", "BEN"]
    assert all((c["voice"] or {}).get("profile_id") for c in work["characters"])  # designed from the names alone
    wait_for(creator, creator.produce(made["work_id"], made["part_id"], {})["job"])
    assert creator.part(made["work_id"], made["part_id"])["part"]["counts"]["ok"] == 3


def test_imported_wording_is_protected(creator):
    made = creator.create({"title": "Tea", "text": "'Have some wine,' the March Hare said.", "auto": False})
    wait_for(creator, made["job"])
    part = creator.part(made["work_id"], made["part_id"])["part"]
    with pytest.raises(st.CreatorError):
        creator.update_segments(made["work_id"], made["part_id"], {"ids": [part["segments"][0]["id"]], "patch": {"text": "Have some tea."}})
    creator.update_segments(made["work_id"], made["part_id"], {"ids": [part["segments"][0]["id"]], "patch": {"spoken": "Have some wiiine."}})
    seg = creator.part(made["work_id"], made["part_id"])["part"]["segments"][0]
    assert seg["text"] == "'Have some wine,'"
    assert seg["spoken_text"] == "Have some wiiine."


# ── assistant plumbing ───────────────────────────────────────────────────


def test_json_replies_are_extracted_and_repaired():
    llm = C["llm"]
    assert llm.extract_json('Sure!\n```json\n{"a": [1, 2,], }\n```') == {"a": [1, 2]}
    assert llm.extract_json('{"a": 1} trailing words') == {"a": 1}

    class Session:
        store = type("S", (), {"directory": Path(".")})()

        def __init__(self):
            self.replies = ["not json at all", '{"lines": []}']

        def status(self):
            return {"signed_in": True, "email": "x"}

        def models(self):
            return ["m1"]

        def respond(self, instructions, text, model=None):
            return self.replies.pop(0), model or "m1"

    studio = type("Studio", (), {"chatgpt": Session()})()
    assistant = llm.Assistant(studio, object(), Path("unused-settings.json"))
    assert assistant.json("direct", "rules", "prompt", ("lines",)) == {"lines": []}
    assert [call["task"] for call in assistant.status()["recent"]] == ["direct", "direct"]


def test_evidence_and_reading_forms_are_checked():
    assert director._quote_occurs("she sat down in a large arm", "and she sat down in a large arm\u2013chair")
    assert not director._quote_occurs("Alice flew away", "Alice sat down")
    assert director.close_reading("CHAPTER VII: A MAD TEA-PARTY", "Chapter seven: A Mad Tea-Party")
    assert not director.close_reading("'Have some wine,'", "Would you care for a glass of something stronger, my dear?")
    assert director.split_points("Get out! I mean it. Please.", ["Get", "I mean", "Please"]) == [0, 9, 20]
    assert director.split_points("Get out!", ["Get", "never said"]) is None


# ── listening ────────────────────────────────────────────────────────────


def test_what_the_user_hears_is_stored_and_followed_up(creator):
    """Good clears a flag; again and wrong stay open, are never proposed again, and one job follows them up."""
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    part = creator.part(work_id, part_id)["part"]
    speech = [s for s in part["segments"] if s["role"] == "speech" and s["state"]["state"] == "ok"]
    good, again, wrong, untouched = speech[0], speech[1], next(s for s in speech if "civil of you to offer" in s["text"]), speech[-1]
    assert len({good["id"], again["id"], wrong["id"], untouched["id"]}) == 4

    def doubt(target: dict) -> None:  # the screen had a doubt about the first one
        st.take(st.segment(target, good["id"]), good["pick"])["screen"] = {"level": "warn", "reasons": [{"level": "warn", "code": "speaker", "message": "x"}], "measures": {}}

    creator.store.update_part(work_id, part_id, doubt)
    doubted = creator.part(work_id, part_id)["part"]
    assert next(s for s in doubted["segments"] if s["id"] == good["id"])["state"]["level"] == "warn"

    rendered = creator.vb.counter
    view = creator.heard(work_id, part_id, {"verdicts": [
        {"segment": good["id"], "verdict": "good"},
        {"segment": again["id"], "verdict": "again"},
        {"segment": wrong["id"], "verdict": "wrong", "note": "She is not angry here, she is disappointed."}]})["part"]
    assert creator.vb.counter == rendered  # a verdict renders nothing
    states = {s["id"]: s["state"] for s in view["segments"]}
    assert (states[good["id"]]["heard"], states[good["id"]]["level"]) == ("good", "ok")  # the ears outrank the screen
    assert (states[again["id"]]["heard"], states[again["id"]]["level"]) == ("again", "warn")
    assert (view["counts"]["heard"], view["counts"]["follow_up"]) == (3, 2)

    logged = [e for e in creator.store.events(work_id) if e["kind"] == "take.heard"]
    assert [e["verdict"] for e in logged] == ["good", "again", "wrong"]
    assert (logged[0]["screen"], logged[0]["reasons"]) == ("warn", ["speaker"])  # what the screen had said goes into the evidence
    assert logged[0]["how"] in {"faithful", "directed"}
    summary = creator.heard_summary(work_id)
    assert summary["total"] == 3
    assert sum(sum(bucket.values()) for bucket in summary["by_method"].values()) == 3
    assert all(record["picked"] for record in summary["verdicts"])

    with pytest.raises(st.CreatorError):
        creator.heard(work_id, part_id, {"verdicts": [{"segment": good["id"], "verdict": "meh"}]})

    job = wait_for(creator, creator.heard(work_id, part_id, {"apply": True})["job"])
    assert job["result"]["retaken"] == [again["id"]]
    assert job["result"]["directed"] == [wrong["id"]]
    after = {s["id"]: s for s in creator.part(work_id, part_id)["part"]["segments"]}
    retaken = after[again["id"]]
    assert retaken["pick"] != again["pick"]
    assert st.take(retaken, retaken["pick"])["reason"] == "retake"
    assert st.take(retaken, again["pick"])["heard"]["verdict"] == "again"  # the rejected take stays, with its verdict
    directed = after[wrong["id"]]
    assert directed["direction"]["emotion"] == "disappointed"
    assert st.take(directed, directed["pick"])["reason"] == "revise"
    assert after[good["id"]]["pick"] == good["pick"]
    assert after[untouched["id"]]["pick"] == untouched["pick"]
    counts = creator.part(work_id, part_id)["part"]["counts"]
    assert (counts["heard"], counts["follow_up"]) == (1, 0)  # the new takes are unheard

    # going back to the old direction does not bring the rejected take back
    creator.update_segments(work_id, part_id, {"ids": [wrong["id"]], "patch": {"direction": wrong.get("direction") or {"emotion": "", "instruct": ""}}})
    before = creator.vb.counter
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    back = next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == wrong["id"])
    assert back["pick"] != wrong["pick"]
    assert creator.vb.counter > before

    with pytest.raises(st.CreatorError) as nothing:
        creator.heard(work_id, part_id, {"apply": True})
    assert nothing.value.code == "nothing_to_follow_up"


def test_notes_without_the_assistant_become_another_take(creator):
    made = creator.create({"title": "On air", "text": SCRIPT, "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    last = creator.part(work_id, part_id)["part"]["segments"][2]
    creator.assistant.ready = False
    job = wait_for(creator, creator.heard(work_id, part_id, {"verdicts": [{"segment": last["id"], "verdict": "wrong", "note": "more tired"}], "apply": True})["job"])
    assert job["result"] == {**job["result"], "retaken": [last["id"]], "directed": []}
    again = creator.part(work_id, part_id)["part"]["segments"][2]
    assert again["pick"] != last["pick"]
    assert st.take(again, last["pick"])["heard"]["note"] == "more tired"  # the note is kept on the take


# ── expressive events (experimental) ─────────────────────────────────────

SCRIPT = "ANNA (whispering): Is it on?\nBEN (laughing): It has been on for an hour, Anna.\nANNA: Oh no. Then they heard everything."


def test_an_event_is_performed_by_a_donor_and_taken_over_by_the_cast_voice(creator):
    made = creator.create({"title": "On air", "text": SCRIPT, "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    part = creator.part(work_id, part_id)["part"]
    whisper, laugh, plain = part["segments"]
    assert (whisper["direction"]["event"], laugh["direction"]["event"], plain["direction"].get("event")) == ("whisper", "laugh", None)
    assert whisper["state"]["engine"] == "qwen_hybrid"
    assert whisper["state"]["event"] == "whisper"
    assert part["counts"]["ok"] == 3

    hybrid = [b for b in creator.vb.batches if b["engine"] == "qwen_hybrid"]
    donors, transfers = hybrid
    assert donors["keep_codes"] is True  # a donor take is kept as a performance
    assert transfers["keep_codes"] is False
    assert len(donors["items"]) == 6  # four donor candidates for a whisper, two for a laugh
    whisper_donor, laugh_donor = donors["items"][0], donors["items"][4]
    assert whisper_donor["profile_id"].startswith("draft-")  # a whisper: a voice designed for the line
    assert "voiceless whisper" in whisper_donor["instruct"]
    assert "expression" not in whisper_donor
    assert laugh_donor["expression"] == {"asset": "laugh-m", "books": 16, "mode": "prefix"}  # a laugh: a heard event in front
    assert laugh_donor["speaker"] == {"sources": [{"preset": "ryan"}]}  # ... on a native speaker of the work's language
    donor_ids = {g for g in creator.vb.generations if creator.vb.generations[g]["text"] == whisper["spoken_text"] and creator.vb.generations[g]["engine"] == "qwen_hybrid"}
    for item in transfers["items"]:
        assert item["expression"]["books"] == 2
        assert item["expression"]["mode"] == "replay"
    assert transfers["items"][0]["expression"]["generation_id"] in donor_ids
    assert transfers["items"][0]["profile_id"] == whisper["takes"][0]["profile_id"]  # on the cast voice

    take = st.take(whisper, whisper["pick"])
    assert take["method"] == "performance"
    assert take["event"] == "whisper"
    assert take["donor"]["kind"] == "designed"
    assert any(r["code"] == "expressive" and r["level"] == "ear" for r in take["screen"]["reasons"])  # always for the user's ears
    assert st.take(laugh, laugh["pick"])["donor"]["kind"] == "event"
    assert st.take(plain, plain["pick"]).get("method") is None

    # nothing is performed twice, and an event can be taken away again: only that line is re-rendered
    before = creator.vb.counter
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    assert creator.vb.counter == before
    creator.update_segments(work_id, part_id, {"ids": [whisper["id"]], "patch": {"direction": {"event": None}}})
    part = creator.part(work_id, part_id)["part"]
    assert [s["state"]["state"] for s in part["segments"]] == ["stale", "ok", "ok"]
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    assert creator.vb.counter == before + 2  # a very short line gets two candidates
    assert creator.vb.batches[-1]["engine"] == "qwen_custom_voice"

    # a note can ask for an event
    wait_for(creator, creator.revise(work_id, part_id, {"note": "whisper this", "segments": [plain["id"]], "apply": True})["job"])
    last = creator.part(work_id, part_id)["part"]["segments"][2]
    assert last["direction"]["event"] == "whisper"
    assert st.take(last, last["pick"])["method"] == "performance"


def test_without_the_expressive_method_the_line_is_directed_speech_and_says_so(creator):
    creator.vb.expressive = False
    made = creator.create({"title": "On air", "text": SCRIPT, "auto": True})
    wait_for(creator, made["job"])
    part = creator.part(made["work_id"], made["part_id"])["part"]
    whisper = part["segments"][0]
    take = st.take(whisper, whisper["pick"])
    assert take["method"] == "directed-fallback"
    assert take["engine"] == "qwen_custom_voice"
    assert take["instruct"].startswith("Whisper softly")
    assert any(r["code"] == "expressive_unavailable" for r in take["screen"]["reasons"])
    assert whisper["state"]["state"] == "ok"  # rendered, flagged - not left in limbo
    assert not any(b["engine"] == "qwen_hybrid" for b in creator.vb.batches)

    # the work can switch the method off: the event is then simply not used
    creator.update_work(made["work_id"], {"settings": {"expressive": "off"}})
    whisper = creator.part(made["work_id"], made["part_id"])["part"]["segments"][0]
    assert whisper["state"]["engine"] == "qwen_custom_voice"
    assert whisper["state"]["event"] == ""


def test_a_donor_that_does_not_whisper_is_not_transferred(creator):
    """First real run: a half-voiced donor, transferred, came out as ordinary speech. Such a line is directed instead."""
    creator.vb.voiced_donors = True
    made = creator.create({"title": "On air", "text": SCRIPT, "auto": True})
    wait_for(creator, made["job"])
    whisper, laugh, _plain = creator.part(made["work_id"], made["part_id"])["part"]["segments"]
    take = st.take(whisper, whisper["pick"])
    assert take["method"] == "directed-fallback"
    reason = next(r for r in take["screen"]["reasons"] if r["code"] == "expressive_unavailable")
    assert "really whispered" in reason["message"]
    assert not any(item.get("expression", {}).get("generation_id") and item["text"] == whisper["spoken_text"]
                   for batch in creator.vb.batches for item in batch["items"])  # nothing was transferred for the whisper
    assert st.take(laugh, laugh["pick"])["method"] == "performance"  # the laugh beside it is still performed


def test_another_take_falls_back_on_a_donor_that_worked_before(creator):
    """Donors are a draw. When a retake finds none, the donor of the earlier good take performs again - not directed speech."""
    made = creator.create({"title": "On air", "text": SCRIPT, "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    whisper = creator.part(work_id, part_id)["part"]["segments"][0]
    first = st.take(whisper, whisper["pick"])
    creator.vb.voiced_donors = True
    wait_for(creator, creator.produce(work_id, part_id, {"segments": [whisper["id"]], "force": True})["job"])
    whisper = creator.part(work_id, part_id)["part"]["segments"][0]
    again = st.take(whisper, whisper["pick"])
    assert again["id"] != first["id"]
    assert again["method"] == "performance"
    assert again["donor"]["take"] == first["donor"]["take"]


def test_whispers_are_told_from_quiet_speech():
    rate = 24000
    t = np.arange(rate * 2) / rate
    voiced = (0.3 * np.sin(2 * np.pi * 140 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))).astype(np.float32)
    whisper = (np.random.default_rng(3).standard_normal(rate * 2) * 0.05).astype(np.float32)
    assert sc.voiced_ratio(voiced, rate) > 0.8
    assert sc.voiced_ratio(whisper, rate) < 0.1
    spoken = sc.judge({"speech_s": 2.0, "finite": True}, "Is it on?", "Is it on?", "en", event="whisper", voiced=0.7)
    assert any(r["code"] == "not_whispered" for r in spoken["reasons"])
    real = sc.judge({"speech_s": 2.0, "finite": True}, "Is it on?", "Is it on?", "en", event="whisper", voiced=0.05)
    assert [r["code"] for r in real["reasons"]] == ["expressive"]
    laughed = sc.judge({"speech_s": 3.0, "finite": True}, "It has been on for an hour.", "Haha, it has been on for an hour.", "en", event="laugh")
    assert not any(r["code"] == "added_sound" for r in laughed["reasons"])  # the laugh was asked for
    assert mx.register_of({"event": "whisper", "instruct": "Secretive."}) == "whisper"


# ── telling and dialogue timing (ADR-0011) ───────────────────────────────


def _timing_work(narrator_kind: str = "designed") -> dict:
    return {"id": "w", "language": "en", "settings": {}, "bible": {}, "characters": [
        {"id": "narrator", "name": "Narrator", "role": "narrator", "voice": {"profile_id": "pn", "kind": narrator_kind}},
        {"id": "ann", "name": "Ann", "role": "character", "voice": {"profile_id": "pa", "kind": "designed"}},
        {"id": "ben", "name": "Ben", "role": "character", "voice": {"profile_id": "pb", "kind": "designed"}}]}


def _seg(sid: str, speaker: str, role: str, text: str, **extra) -> dict:
    return {"id": sid, "kind": "quote" if role == "speech" else "prose", "role": role, "speaker": speaker, "text": text,
            "scene": "sc01", "paragraph": int(sid[1:]), "takes": [], "pick": None, **extra}


def test_a_lively_telling_lets_the_narration_move():
    work = _timing_work()
    narration = _seg("s1", "narrator", "narration", "The wolf crept closer and closer to the little house.",
                     direction={"emotion": "suspense", "intensity": 2, "instruct": "Hushed and slow, holding the suspense."})
    part = {"segments": [narration], "telling": ""}
    part["paths"] = doc.voice_paths(work, part)
    assert part["paths"]["narrator"] == "identity"
    assert doc.route(work, narration, part["paths"])["engine"] == doc.FAITHFUL_ENGINE  # light colour stays faithful
    part["telling"] = "lively"
    part["paths"] = doc.voice_paths(work, part, part["paths"])
    assert part["paths"]["narrator"] == "storyteller"
    plan = doc.route(work, narration, part["paths"])
    assert plan["engine"] == doc.DIRECTED_ENGINE
    assert "suspense" in plan["instruct"]
    # a clone of a real recording keeps its identity path whatever the telling
    cloned = _timing_work("cloned")
    assert doc.voice_paths(cloned, part)["narrator"] == "identity"


def test_the_director_decides_the_telling_and_the_timing():
    reply = {"summary": "A fairy tale.", "telling": {"mode": "lively", "why": "A fairy tale read aloud."},
             "scenes": [{"start": 0, "title": "At the door", "mood": "tense", "direction": "", "tempo": "heated"},
                        {"start": 2, "title": "", "tempo": "frantic"}]}
    understanding = director.normalise_understanding(reply, {"characters": []}, "text")
    assert understanding["telling"] == "lively"
    assert understanding["telling_why"]
    assert understanding["scenes"][0]["tempo"] == "heated"
    assert "tempo" not in understanding["scenes"][1]
    atoms = [{"index": 0, "kind": "quote", "text": "“I only wanted—”"}, {"index": 1, "kind": "quote", "text": "“No!”"}]
    lines = director.normalise_lines({"lines": [{"i": 0, "s": "ann", "r": "speech"}, {"i": 1, "s": "ben", "r": "speech", "t": "interrupt"},
                                                {"i": 0, "t": "bogus"}]}, atoms, lambda name: name or None)
    assert lines[1]["entry"] == "interrupt"
    assert "entry" not in lines[0]
    assert "telling" in director.interpret_instructions(True, True)
    assert "\"t\"" in director.interpret_instructions(True, False)


def test_an_interrupted_line_is_performed_as_broken_off():
    work = _timing_work()
    first = _seg("s1", "ann", "speech", "I only wanted to tell you that—")
    second = _seg("s2", "ben", "speech", "Not now!")
    third = _seg("s3", "ann", "speech", "Fine.")
    part = {"segments": [first, second, third], "paths": {"ann": "directed", "ben": "directed"}}
    before = doc.route(work, first, part["paths"])["instruct"]
    assert doc.infer_interruptions(work, part) == 1
    assert second["entry"] == "interrupt"
    doc.sync_timing(work, part)
    assert "broken_off" not in first  # an older part without timing keeps its takes
    part["timing"] = 1
    doc.sync_timing(work, part)
    assert first["broken_off"]
    assert not second.get("broken_off")
    plan = doc.route(work, first, part["paths"])
    assert plan["instruct"] != before
    assert "breaks off" in plan["instruct"]


def test_lines_come_in_on_over_and_into_each_other():
    rate = 24000
    long_take, _ = sc.read_wav(speech("A fairly long line that somebody will cut off in the middle."))
    short_take, _ = sc.read_wav(speech("Wait!"))

    def items(entry=None, entry_ms=None, tempo=None):
        return [{"id": "a", "samples": long_take, "rate": rate, "speaker": "ann", "role": "speech", "paragraph": 0, "scene": "sc01", "text": "x" * 80},
                {"id": "b", "samples": short_take, "rate": rate, "speaker": "ben", "role": "speech", "paragraph": 1, "scene": "sc01", "text": "Wait!",
                 "entry": entry, "entry_ms": entry_ms, "tempo": tempo}]

    _, _, plain = mx.assemble(items())
    assert plain[1]["gap_ms"] > 300
    assert "entry" not in plain[1]
    _, _, heated = mx.assemble(items(tempo="heated"))
    assert heated[1]["gap_ms"] < plain[1]["gap_ms"]
    _, _, latch = mx.assemble(items("latch"))
    assert latch[1]["gap_ms"] == 40
    _, _, overlap = mx.assemble(items("overlap"))
    assert overlap[1]["start"] < overlap[0]["end"]
    assert overlap[1]["gap_ms"] < 0
    assert not overlap[0].get("cut_off")
    audio_cut, _, interrupt = mx.assemble(items("interrupt", 900))
    assert interrupt[0]["cut_off"]
    assert interrupt[0]["end"] < plain[0]["end"]
    assert abs(interrupt[0]["end"] - interrupt[1]["start"] - mx.INTERRUPT_HOLD_S) < 0.01
    _, _, together = mx.assemble(items("together"))
    assert together[1]["start"] == together[0]["start"]
    assert len(audio_cut) < len(mx.assemble(items())[0])


def test_older_parts_keep_their_mix_signature():
    work = _timing_work()
    seg = _seg("s1", "ann", "speech", "Hello.", pick="g1")
    part = {"segments": [seg], "scenes": [{"id": "sc01"}]}
    old = st.fingerprint([("s1", "g1", None, None, None)], 1.0)
    assert doc.cut_signature(work, part) == old
    seg["entry"] = "latch"
    assert doc.cut_signature(work, part) != old


# ── intake: untidy imported text (ADR-0011) ──────────────────────────────

ik = C["intake"]

PDF_PASTE = """THE QUEEN'S GARDEN
It was a fine morning in the garden, and the Queen had decided that every
rose would be painted before noon, whatever the gardeners said about the weath-
er or the paint. The gardeners, who had painted roses before, did not ar-
gue. They had learned that arguing took longer than painting.
12
The Queen's Garden
"Who planted white roses?" asked the Queen, and nobody answered her for a
long time. Then the smallest gardener stepped forward.
13
The Queen's Garden
"We did, Your Majesty," he said. "We meant well."
"Meaning well," said the Queen, "is not a colour."
14
The Queen's Garden
"""


def test_an_untidy_paste_is_tidied_without_changing_a_word():
    diagnosis = ik.diagnose(PDF_PASTE)
    codes = {issue["code"] for issue in diagnosis["issues"]}
    assert {"page_numbers", "running_lines", "hyphenation"} <= codes
    record = ik.tidy(PDF_PASTE)
    text = record["text"]
    assert "weather" in text
    assert "argue" in text
    assert "12" not in text
    assert text.count("The Queen's Garden") == 0
    assert "every rose" in text  # a line broken mid-sentence runs on
    assert text.startswith("THE QUEEN'S GARDEN\n\n")  # the title is its own paragraph
    # the words of the text are exactly the words of the paste, minus the page furniture
    furniture = {"12", "13", "14", "The Queen's Garden"}
    kept_lines = "\n".join(line for line in PDF_PASTE.split("\n") if line.strip() not in furniture)
    assert ik.letters(text) == ik.letters(kept_lines)
    # running heads hold words: they are listed for review; a split word without evidence too
    assert any(item["op"] == "drop_lines" and not item["sure"] for item in record["items"])
    _, atoms = tx.atomize(text)
    assert [a.text for a in atoms if a.kind == "quote"][:2] == ["\"Who planted white roses?\"", "\"We did, Your Majesty,\""]


def test_a_rule_that_would_change_a_word_is_rejected():
    result = ik.run("The Queen said no.\nThe King said yes.", [{"op": "replace", "pattern": "Queen", "with": "King"}])
    assert result["text"] == "The Queen said no.\nThe King said yes."
    assert "would change the words" in result["rejected"][0]["reason"]
    greedy = ik.run("A line.\nAnother line of the story.\n", [{"op": "drop_lines", "pattern": "line"}])
    assert greedy["rejected"]
    assert "Another line" in greedy["text"]
    recipe, problems = ik.normalise_recipe([{"op": "speaker_lines", "pattern": "^(\\w+):"}, {"op": "format_disk"}, {"op": "drop_lines", "pattern": "("}])
    assert recipe == []
    assert len(problems) == 3


def test_speakers_written_another_way_become_script_lines():
    screenplay = "ANNA\nDid you hear that?\n\nBEN (whispering)\nIt was the wind.\nOnly the wind.\n\nANNA\nThe wind does not knock.\n\nBEN\nSometimes it does.\n"
    record = ik.tidy(screenplay)
    assert record["shape"] == "script"
    _, atoms = tx.atomize(record["text"], "script")
    lines = [(a.speaker_hint, a.aside, a.text) for a in atoms if a.kind == "line"]
    assert lines[1] == ("BEN", "whispering", "It was the wind. Only the wind.")
    assert len(lines) == 4
    dashed = ik.tidy("Anna \u2013 Where were you?\nBen \u2013 Outside.\nAnna \u2013 All night?\nBen \u2013 All night.\n")
    assert dashed["text"].split("\n")[0] == "Anna: Where were you?"
    # a hyphen before a new speaker is an interruption, not a split word
    interrupted = ik.run("ANNA: I only wanted-\nBEN: No.", [{"op": "join_hyphenated"}])
    assert interrupted["text"] == "ANNA: I only wanted-\nBEN: No."


def test_the_assistant_writes_the_recipe_and_repairs_it(creator):
    created = creator.create({"text": PDF_PASTE, "auto": False})
    wait_for(creator, created["job"])
    part = creator.part(created["work_id"], created["part_id"])["part"]
    intake = part["intake"]
    assert intake["by"] == "assistant"
    assert intake["notes"]
    assert part["source"] == PDF_PASTE
    assert "PROBLEMS" in creator.assistant.tidy_prompts[-1]  # the rejected rule went back with the program's reason
    assert "King" not in part["text"]
    assert part["coverage"]["ok"]
    assert "weath-" not in " ".join(s["text"] for s in part["segments"])
    # the author keeps a removed line: the recipe runs again with that exception, words unchanged otherwise
    item = next(i for i in intake["items"] if i["op"] == "drop_lines")
    wait_for(creator, creator.tidy(created["work_id"], created["part_id"], {"keep": [item["key"]]})["job"])
    again = creator.part(created["work_id"], created["part_id"])["part"]
    assert again["text"].count("The Queen's Garden") == 1
    assert again["needs_interpretation"]
    assert any(i["kept"] for i in again["intake"]["items"])


def test_a_tidy_text_is_left_alone(creator):
    created = creator.create({"text": "ALICE: Hello there.\nHATTER: No room! No room!\nALICE: There's plenty of room.", "auto": False})
    wait_for(creator, created["job"])
    part = creator.part(created["work_id"], created["part_id"])["part"]
    assert "intake" not in part
    assert not getattr(creator.assistant, "tidy_prompts", [])


# ── music (ADR-0011) ─────────────────────────────────────────────────────

mu = C["music"]


def music_file(seconds: float = 6.0, rate: int = 44100) -> bytes:
    """A stand-in track: a soft stereo chord, 16-bit WAV."""
    t = np.arange(int(seconds * rate)) / rate
    left = 0.2 * (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 330 * t))
    right = 0.2 * (np.sin(2 * np.pi * 277 * t) + 0.5 * np.sin(2 * np.pi * 440 * t))
    pcm = (np.clip(np.stack([left, right], axis=1), -1, 1) * 32767).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


def test_a_score_mixes_music_under_the_voices_without_rendering_them_again(creator, monkeypatch):
    monkeypatch.setattr(mu, "ffmpeg", lambda: None)  # the plain WAV path; ffmpeg is not needed for WAV
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    renders = len(creator.vb.batches)
    first_cut = creator.part(work_id, part_id)["part"]["cuts"][-1]["id"]

    # the director lays out the dramaturgy: sections over the whole part (one without music) and a theme with a prompt
    wait_for(creator, creator.score_idea(work_id, part_id, {})["job"])
    part = creator.part(work_id, part_id)["part"]
    score = part["score"]
    sections, theme = score["sections"], score["themes"][0]
    assert sections[0]["from"] == part["segments"][0]["id"]
    assert [s["music"] for s in sections] == [True, False]
    assert sections[1]["function"]  # why there is no music here
    assert theme["prompt"]
    assert theme["track"] is None
    assert theme["sections"] == [sections[0]["id"]]
    assert theme["seconds"] > 5
    assert score["mix"]["duck"] is True
    assert part["cut_current"]  # a theme without a track changes nothing in the mix

    # the author imports the generated file into the theme
    result = creator.import_music(work_id, music_file(), "Tea Party Theme.wav", theme=theme["id"], part_id=part_id)
    track = result["track"]
    assert track["title"] == "Tea Party Theme"
    assert track["prompt"] == theme["prompt"]
    assert track["theme_name"] == theme["name"]
    assert 5.9 < track["duration_s"] < 6.1
    again = creator.import_music(work_id, music_file(), "copy.wav")
    assert again["track"]["id"] == track["id"]  # the same file is one track
    part = creator.part(work_id, part_id)["part"]
    assert part["score"]["themes"][0]["track"] == track["id"]
    assert not part["cut_current"]

    wait_for(creator, creator.recut(work_id, part_id)["job"])
    assert len(creator.vb.batches) == renders  # not one voice rendered again
    sheet = creator.cut(work_id, part_id)["cut"]
    assert sheet["cut"] != first_cut
    assert sheet["channels"] == 2
    assert sheet["sample_rate"] == mu.MASTER_RATE
    folder = Path(creator.cut(work_id, part_id)["folder"])
    assert {"master.wav", "voice.wav", "music.wav"} <= {p.name for p in folder.iterdir()}
    [placed] = sheet["music"]
    assert placed["track"] == track["id"]
    first_words = min(c["start"] for c in sheet["cues"])
    assert first_words >= 3.2  # the opening plays alone before the first words (lead_in 3 s)
    silent_from = next(c["start"] for c in sheet["cues"] if c["segment"] == sections[1]["from"])
    assert placed["end"] <= silent_from  # the music stops where the section without music begins

    # the bed is ducked under speech and lifted where nobody speaks; the 6 s track is looped to cover its section
    samples, rate = sc.read_wav((folder / "music.wav").read_bytes())
    level = lambda a, b: float(np.sqrt(np.mean(samples[int(a * rate): int(b * rate)] ** 2)))  # noqa: E731
    speech = next(c for c in sheet["cues"] if c["start"] > 4 and c["end"] - c["start"] > 1.5 and c["end"] < placed["end"] - 1)
    assert level(1.0, 2.0) > 1.6 * level(speech["start"] + 0.5, max(speech["start"] + 0.6, speech["end"] - 0.5))
    assert placed["end"] - placed["start"] > 6.0

    # ducking off: one switch for the part, and the bed stays at one level
    creator.update_score(work_id, part_id, {"mix": {"duck": False, "level": "low"}})
    assert creator.part(work_id, part_id)["part"]["score"]["mix"]["level_db"] == mu.MIX_LEVELS["low"]
    assert not creator.part(work_id, part_id)["part"]["cut_current"]

    # quick changes keep the structure: no music, back to the proposal, one theme throughout
    creator.update_score(work_id, part_id, {"quick": "none"})
    assert not any(s["music"] for s in creator.part(work_id, part_id)["part"]["score"]["sections"])
    creator.update_score(work_id, part_id, {"quick": "proposed"})
    assert [s["music"] for s in creator.part(work_id, part_id)["part"]["score"]["sections"]] == [True, False]
    creator.update_score(work_id, part_id, {"section": sections[1]["id"], "patch": {"music": True}})
    after = creator.part(work_id, part_id)["part"]["score"]
    assert after["sections"][1]["theme"] == theme["id"]  # music on: the part's theme, no new structure
    assert after["themes"][0]["sections"] == [s["id"] for s in after["sections"]]
    creator.update_score(work_id, part_id, {"quick": "each"})
    each = creator.part(work_id, part_id)["part"]["score"]
    assert len({s["theme"] for s in each["sections"]}) == 2
    assert len(each["themes"]) == 2

    # the track is in use: it cannot be deleted until no theme uses it
    with pytest.raises(st.CreatorError):
        creator.delete_music(work_id, track["id"])
    creator.update_score(work_id, part_id, {"theme": theme["id"], "patch": {"track": None}})
    creator.delete_music(work_id, track["id"])
    assert creator.work(work_id)["work"]["music"] == []


def test_score_sections_cover_the_part_and_older_scores_are_read():
    part = {"segments": [{"id": "s1", "scene": "sc01", "text": "One."}, {"id": "s2", "scene": "sc01", "text": "Two."},
                         {"id": "s3", "scene": "sc02", "text": "Three."}, {"id": "s4", "scene": "sc02", "text": "Four."}],
            "scenes": [{"id": "sc01"}, {"id": "sc02"}]}
    tracks = {"m01": {"id": "m01", "active_db": -20.0}}
    score = mu.from_assistant({"idea": "x", "sections": [
        {"from": "s2", "title": "Pulse", "music": True, "theme": "A", "lead_in_s": 99, "level": "quieter"},
        {"from": "s3", "title": "Same pulse", "music": True, "theme": "A"},
        {"from": "s9", "title": "nowhere", "music": True, "theme": "A"}],
        "themes": [{"key": "A", "name": "Pulse", "track": "m01", "prompt": "p"}], "mix": {"level": "low"}}, part, tracks)
    sections = score["sections"]
    assert [s["from"] for s in sections] == ["s1", "s2", "s3"]  # the gap before the first section is a section without music
    assert sections[0]["music"] is False
    assert sections[1]["lead_in_s"] == 20.0
    assert score["mix"]["level_db"] == mu.MIX_LEVELS["low"]
    assert score["proposed"][sections[1]["id"]] == {"music": True, "theme": "t01"}
    [bed] = mu.beds(score, part, tracks)  # one theme over two sections is one continuous bed
    assert (bed["from"], bed["to"]) == ("s2", "s4")
    assert bed["levels"][0][2] == mu.SECTION_LEVELS["quieter"]
    assert bed["level_db"] == mu.MIX_LEVELS["low"]
    score["themes"][0]["level"] = "louder"  # a track that sits too low: the theme is raised, the sections keep their steps
    assert mu.beds(score, part, tracks)[0]["level_db"] == mu.MIX_LEVELS["low"] + mu.SECTION_LEVELS["louder"]
    assert mu.normalise_score(score, part, tracks)["themes"][0]["level"] == "louder"
    extra, head, tail = mu.pauses(score, part, tracks)
    assert extra == {"s2": 20000}
    assert head == 0.0
    assert tail == 0.0
    timeline = [{"id": "s1", "start": 0.25, "end": 1.0}, {"id": "s2", "start": 21.0, "end": 22.0}, {"id": "s4", "start": 23.0, "end": 24.0}]
    [placed] = mu.placements(score, part, tracks, timeline)
    assert placed["start"] == 1.0
    assert placed["end"] == 24.0
    # the cue format of the first version is read as sections and themes
    legacy = mu.normalise_score({"cues": [{"from": "s2", "to": "s3", "role": "underscore", "mood": "dry", "track": "m01", "prompt": "p",
                                           "level_db": -21, "duck": True}]}, part, tracks)
    assert [(s["from"], s["music"]) for s in legacy["sections"]] == [("s1", False), ("s2", True), ("s4", False)]
    assert legacy["themes"][0]["track"] == "m01"
    assert legacy["mix"]["level_db"] == -21
    up = mu.upsample(np.sin(np.arange(2400) / 10).astype(np.float32), 24000)
    assert len(up) == 4800
    assert abs(float(np.max(np.abs(up[200:-200]))) - 1.0) < 0.05


# ── word times ───────────────────────────────────────────────────────────

wd = C["words"]


def _cue(text, start=10.0, end=12.0, offset=0.05, spoken=None):
    return {"segment": "s1", "text": text, "spoken": spoken or text, "start": start, "end": end, "take": {"id": "t1", "offset_s": offset}}


def _doc(*words):
    return {"words": [{"text": w, "start": a, "end": b, "reliable": ok} for w, a, b, ok in words]}


def test_word_times_move_onto_the_cut_and_unsure_words_are_estimated():
    words = wd.cue_words(_cue("Eins zwei drei vier."), _doc(("Eins", 0.25, 0.5, True), ("zwei", 0.6, 0.8, False),
                                                              ("drei", None, None, False), ("vier.", 1.25, 1.6, True)))
    assert [w["text"] for w in words] == ["Eins", "zwei", "drei", "vier."]
    assert words[0] == {"text": "Eins", "start": 10.2, "end": 10.45, "estimated": False}  # 10.0 + 0.25 - 0.05
    assert words[3]["start"] == 11.2
    assert not words[3]["estimated"]
    assert words[1]["estimated"]  # unsure ...
    assert words[2]["estimated"]  # ... and unplaced: shared out between sure neighbours
    assert 10.45 <= words[1]["start"] < words[1]["end"] <= words[2]["start"] < words[2]["end"] <= 11.2


def test_an_interruption_cuts_words_that_were_never_heard():
    words = wd.cue_words(_cue("Ich wollte gerade sagen", end=11.0, offset=0.0),
                         _doc(("Ich", 0.1, 0.3, True), ("wollte", 0.35, 0.7, True), ("gerade", 0.8, 1.2, True), ("sagen", 1.3, 1.7, True)))
    assert [w.get("cut", False) for w in words] == [False, False, False, True]  # "gerade" begins before the cut
    assert words[2]["end"] == 11.0  # ... and is heard only up to it
    assert words[3]["start"] is None


def test_words_spoken_differently_from_the_caption_are_matched_or_estimated():
    words = wd.cue_words(_cue("Es ist 3 Uhr.", spoken="Es ist drei Uhr."),
                         _doc(("Es", 0.1, 0.2, True), ("ist", 0.25, 0.4, True), ("drei", 0.45, 0.8, True), ("Uhr.", 0.85, 1.1, True)))
    assert [w["text"] for w in words] == ["Es", "ist", "3", "Uhr."]
    assert words[2]["estimated"]
    assert not words[3]["estimated"]
    assert words[1]["end"] <= words[2]["start"] < words[2]["end"] <= words[3]["start"]


def test_word_times_are_found_when_an_export_needs_them_and_then_reused(creator):
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    assert creator.vb.aligned == 0  # a plain audio production never asks the aligner (ADR-0015)
    assert not list((creator.store.work_dir(work_id) / "words").glob("*.json"))
    creator.export(work_id, part_id, {"formats": ["srt"]})
    first = creator.vb.aligned
    assert first > 0  # the first export that shows words aligns each take once ...
    assert list((creator.store.work_dir(work_id) / "words").glob("*.json"))
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    result = creator.export(work_id, part_id, {"formats": ["manifest", "srt"]})
    assert creator.vb.aligned == first  # ... and it is cached per take: another mix and another export align nothing again
    folder = Path(result["folder"])
    manifest = json.loads((folder / next(f["name"] for f in result["files"] if f["kind"] == "manifest")).read_text(encoding="utf-8"))
    assert manifest["timing"]["word_times"].startswith("forced alignment for")
    segment = next(seg for seg in manifest["segments"] if seg.get("words"))
    assert [w["text"] for w in segment["words"]] == segment["text"].split()
    assert segment["start"] <= segment["words"][0]["start"] < segment["words"][-1]["end"] <= segment["end"] + 1e-6
    srt = (folder / next(f["name"] for f in result["files"] if f["kind"] == "srt")).read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:00,")


def test_without_the_aligner_word_times_stay_estimated_and_say_so(creator):
    creator.vb.aligns = False
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    result = creator.export(made["work_id"], made["part_id"], {"formats": ["manifest"]})
    manifest = json.loads((Path(result["folder"]) / result["files"][0]["name"]).read_text(encoding="utf-8"))
    assert manifest["timing"]["word_times"] is None
    assert not any("words" in seg for seg in manifest["segments"])
    assert "not provided" in manifest["timing"]["word_times_note"]


# ── natural timing: heard pauses, context, beats, run-on interruptions (ADR-0015, ADR-0017) ──

pr = C["production"]


def _spoken_items(first: str = "A fairly long line that somebody will answer.", second: str = "Wait a moment, please!", **second_fields) -> list[dict]:
    """Two takes by two speakers; the fake take speaks from 0.2 s to len(text) / 15 s later."""
    rate = 24000
    a, _ = sc.read_wav(speech(first))
    b, _ = sc.read_wav(speech(second))
    return [{"id": "a", "samples": a, "rate": rate, "speaker": "ann", "role": "speech", "paragraph": 0, "scene": "sc01", "text": first},
            {"id": "b", "samples": b, "rate": rate, "speaker": "ben", "role": "speech", "paragraph": 1, "scene": "sc01", "text": second, **second_fields}]


def _heard(cues: list[dict], index: int = 1) -> int:
    return cues[index]["heard_gap_ms"]


def _silence_between(audio, rate: int, cues: list[dict], index: int = 1) -> float:
    """The silence really in the mixed audio before cue ``index``: measured on the samples, not read from the cues."""
    level = np.abs(audio)
    loud = np.where(level > 0.02 * level.max())[0]
    middle = int((cues[index - 1]["speech_end"] + cues[index]["speech_start"]) / 2 * rate)
    return (loud[loud > middle][0] - loud[loud < middle][-1]) / rate * 1000


def test_the_classic_mix_does_not_change_and_ignores_what_only_natural_timing_knows():
    plain = mx.assemble(_spoken_items())
    explicit = mx.assemble(_spoken_items(), timing="classic")
    with_beat = mx.assemble(_spoken_items(entry="beat"))  # a beat is an ordinary turn in the classic mix
    assert np.array_equal(plain[0], explicit[0])
    assert plain[2] == explicit[2]
    assert np.array_equal(plain[0], with_beat[0])
    assert plain[2] == with_beat[2]
    assert "speech_start" not in plain[2][0]
    assert "heard_gap_ms" not in plain[2][1]
    # the classic montage is the function it was: these numbers were made by the montage before natural timing existed
    # (commit 26b4342; on nine real productions the two are bit-identical, backend/benchmarks/dialogue_natural_lab.py)
    assert len(plain[0]) == 142800
    assert plain[2] == [{"id": "a", "start": 0.25, "end": 3.4, "gap_ms": 0, "gain_db": -1.4, "take_offset_s": 0.15},
                        {"id": "b", "start": 3.73, "end": 5.35, "gap_ms": 330, "gain_db": -1.4, "take_offset_s": 0.15}]
    assert float(np.abs(plain[0]).sum()) == pytest.approx(8700.4, rel=1e-4)


def test_where_the_heard_speech_sits_in_a_take():
    rate = 24000
    take, _ = sc.read_wav(speech("A line of some length."))
    lead, end = mx.speech_span(take, rate)
    assert abs(lead / rate - 0.2) < 0.012
    assert abs(end / rate - (0.2 + 22 / 15)) < 0.012
    clicked = take.copy()
    clicked[int(0.05 * rate): int(0.05 * rate) + 60] = 0.2  # a click in the silence before is not speech
    assert abs(mx.speech_span(clicked, rate)[0] / rate - 0.2) < 0.012
    soft = np.concatenate([take[: int((0.2 + 22 / 15) * rate)], take[int(0.2 * rate): int(0.6 * rate)] * 0.02])  # a tail 34 dB down
    assert abs(mx.speech_span(soft, rate)[1] / rate - (0.2 + 22 / 15)) < 0.012  # is not heard as speech either


def test_natural_timing_asks_for_the_pause_that_is_heard():
    rows = _spoken_items()
    asked, why = mx.natural_pause(rows[0], rows[1])
    assert why == ["turn"]
    audio, rate, cues = mx.assemble(_spoken_items(), timing="natural")
    assert _heard(cues) == cues[1]["gap_ms"] == asked
    assert abs(_silence_between(audio, rate, cues) - asked) < 12  # and it is the silence in the audio itself
    assert cues[1]["pause_why"] == ["turn"]
    _, _, classic = mx.assemble(_spoken_items())
    edges = (classic[1]["start"] - classic[0]["end"]) * 1000
    assert round(edges) == classic[1]["gap_ms"]  # the classic way asks between file edges and never says what is heard
    _, _, own = mx.assemble(_spoken_items(gap_ms=120), timing="natural")
    assert _heard(own) == 120
    assert own[1]["pause_why"] == ["set"]


def test_a_soft_tail_no_longer_adds_to_the_pause():
    def items(tail: bool):
        rows = _spoken_items()
        rows[0].update(role="narration", speaker="narrator")
        rows[1].update(role="narration", speaker="narrator")
        if tail:  # the same line with a breathy tail 34 dB down: kept by the trim, not heard as speech
            body = rows[0]["samples"]
            end = int((0.2 + len(rows[0]["text"]) / 15) * 24000)
            rows[0]["samples"] = np.concatenate([body[:end], body[int(0.2 * 24000): int(0.2 * 24000) + 7200] * 0.02, body[end:]])
        return rows

    def silence(timing: str, tail: bool) -> float:
        natural = mx.assemble(items(tail), timing="natural")[2]  # where the heard speech sits inside each take
        inside = [(cue["speech_start"] - cue["start"], cue["speech_end"] - cue["start"]) for cue in natural]
        cues = natural if timing == "natural" else mx.assemble(items(tail), timing=timing)[2]
        return ((cues[1]["start"] + inside[1][0]) - (cues[0]["start"] + inside[0][1])) * 1000

    assert abs(silence("natural", True) - silence("natural", False)) < 3  # narration is placed by heard speech too
    assert silence("classic", True) - silence("classic", False) > 250  # the earlier way let the take's edge decide


def test_a_turn_is_shaped_by_its_context():
    def pause(first="A fairly long line that somebody will answer.", second="Wait a moment, please!", **fields):
        rows = _spoken_items(first, second, **fields)
        return mx.natural_pause(rows[0], rows[1])

    plain = pause()[0]
    tempos = [pause(tempo=tempo)[0] for tempo in ("heated", "brisk", "natural", "relaxed")]
    assert tempos == sorted(tempos)
    assert len(set(tempos)) == 4
    assert tempos[2] == plain
    assert tempos[0] >= mx.NATURAL_TURN_FLOOR_MS  # quick, never a collision
    assert 250 <= plain <= 600  # an ordinary answer is neither a latch nor a silence
    quiet, why = pause(tempo="heated", register="soft")
    assert tempos[0] < quiet < plain
    assert "quiet line" in why
    assert pause(register="sad")[0] > plain > pause(register="shout")[0]
    assert pause(second="No.")[0] < plain  # a short reply comes sooner
    assert pause(first="Fine.")[0] < plain < pause(first="A statement that takes its time. " * 6)[0]  # the weight of the line before
    assert pause(first="I thought that maybe…")[0] > plain + 200  # a line that trails off is left hanging
    assert pause(first="I only wanted to—")[0] <= 90  # cut off mid-sentence: the next voice is there at once
    rows = _spoken_items()
    slow = mx.natural_pause({**rows[0], "rel_rate": 0.7}, {**rows[1], "rel_rate": 0.8})
    fast = mx.natural_pause({**rows[0], "rel_rate": 1.4}, rows[1])
    assert fast[0] < plain < slow[0] <= plain * 1.16
    assert "spoken slowly" in slow[1]
    assert "spoken quickly" in fast[1]
    narration = [{**row, "role": "narration", "speaker": "narrator"} for row in rows]
    told = mx.natural_pause(narration[0], narration[1])[0]
    assert told == mx.natural_pause(narration[0], {**narration[1], "tempo": "heated", "register": "shout"})[0]  # only turns are shaped
    assert told > plain


def test_how_fast_a_line_was_spoken_is_measured_against_its_own_voice():
    rate = 24000
    text = "A line of ordinary length here."

    def take(seconds_of: str):
        return sc.read_wav(speech(seconds_of))[0]

    def items(slow: bool):
        rows = []
        for k in range(4):
            spoken = text * 2 if (slow and k == 2) else text  # the third line takes twice as long for the same words
            rows.append({"id": f"a{k}", "samples": take(spoken), "rate": rate, "speaker": "ann", "role": "speech", "paragraph": 2 * k, "scene": "sc01", "text": text})
            rows.append({"id": f"b{k}", "samples": take(text), "rate": rate, "speaker": "ben", "role": "speech", "paragraph": 2 * k + 1, "scene": "sc01", "text": text})
        return rows

    _, _, even = mx.assemble(items(False), timing="natural")
    _, _, uneven = mx.assemble(items(True), timing="natural")
    assert len({cue["heard_gap_ms"] for cue in even[1:]}) == 1  # the same lines at the same pace: the same pause
    after_slow = next(cue for cue in uneven if cue["id"] == "b2")
    assert "spoken slowly" in after_slow["pause_why"]
    assert even[5]["heard_gap_ms"] < after_slow["heard_gap_ms"] <= even[5]["heard_gap_ms"] * 1.16  # room after a slow line, bounded


def test_a_latch_is_quick_for_the_exchange_it_is_in():
    plain = _heard(mx.assemble(_spoken_items(), timing="natural")[2])
    latch = _heard(mx.assemble(_spoken_items(entry="latch"), timing="natural")[2])
    heated = _heard(mx.assemble(_spoken_items(entry="latch", tempo="heated"), timing="natural")[2])
    assert mx.NATURAL_LATCH_MS[0] <= heated < latch <= mx.NATURAL_LATCH_MS[1] < plain  # almost touching in a quarrel, prompt elsewhere
    audio, rate, cues = mx.assemble(_spoken_items(entry="latch", tempo="heated"), timing="natural")
    assert _silence_between(audio, rate, cues) > 20  # and never a collision
    assert cues[1]["pause_why"][0] == "latch"
    assert _heard(mx.assemble(_spoken_items(entry="latch", entry_ms=10), timing="natural")[2]) == 10  # unless a length is given
    tagged = _spoken_items(entry="latch")
    tagged[0].update(role="tag", speaker="narrator")
    assert _heard(mx.assemble(tagged, timing="natural")[2]) >= mx.NATURAL_TAG_LATCH_MS[0]  # right on a narrator's tag: the tag must be over


def test_a_held_moment_and_collecting_oneself_after_being_cut_off():
    rate = 24000
    assert _heard(mx.assemble(_spoken_items(entry="beat"), timing="natural")[2]) == mx.NATURAL_ENTRY_MS["beat"]
    assert _heard(mx.assemble(_spoken_items(entry="beat", entry_ms=1500), timing="natural")[2]) == 1500

    def scene(third_speaker="ann", **third):
        rows = _spoken_items("I only wanted to say that the flat is really very", "No.", entry="interrupt", tempo="heated")
        sample, _ = sc.read_wav(speech("I only wanted to say one thing."))
        rows.append({"id": "c", "samples": sample, "rate": rate, "speaker": third_speaker, "role": "speech", "paragraph": 2, "scene": "sc01",
                     "text": "I only wanted to say one thing.", "tempo": "heated", **third})
        return rows

    _, _, cues = mx.assemble(scene(), timing="natural")
    assert cues[0]["cut_off"]
    assert _heard(cues, 2) < mx.NATURAL_RECOVER_MS  # no standing rule: in an exchange of blows nobody collects himself
    _, _, collects = mx.assemble(scene(entry="beat"), timing="natural")
    assert _heard(collects, 2) == mx.NATURAL_RECOVER_MS  # the director's beat on the one who was cut off is a short moment
    assert collects[2]["pause_why"] == ["recovers"]
    assert _heard(mx.assemble(scene(entry="beat", entry_ms=1200), timing="natural")[2], 2) == 1200  # unless a length is given
    assert _heard(mx.assemble(scene("cat", entry="beat"), timing="natural")[2], 2) == mx.NATURAL_ENTRY_MS["beat"]  # somebody else's held moment
    assert _heard(mx.assemble(scene(entry="latch"), timing="natural")[2], 2) <= mx.NATURAL_LATCH_MS[1]
    assert np.array_equal(mx.assemble(scene(entry="beat"))[0], mx.assemble(scene())[0])  # the classic mix knows nothing of it


def test_nobody_starts_while_a_longer_line_is_still_heard():
    rate = 24000
    rows = _spoken_items("A long line that keeps going for quite a while and then some more.", "Yes!", entry="together")
    sample, _ = sc.read_wav(speech("And then the third one answers."))
    rows.append({"id": "c", "samples": sample, "rate": rate, "speaker": "cat", "role": "speech", "paragraph": 2, "scene": "sc01", "text": "And then the third one answers."})
    _, _, cues = mx.assemble(rows, timing="natural")
    assert cues[1]["speech_end"] < cues[0]["speech_end"]  # the short reaction is over long before the long line
    assert cues[2]["speech_start"] - cues[0]["speech_end"] == pytest.approx(cues[2]["heard_gap_ms"] / 1000, abs=0.002)
    assert cues[2]["heard_gap_ms"] >= mx.NATURAL_TURN_FLOOR_MS  # the third waits for the line that is still heard
    _, _, overlap = mx.assemble(_spoken_items(entry="overlap"), timing="natural")
    assert overlap[1]["heard_gap_ms"] == -mx.NATURAL_ENTRY_MS["overlap"]
    assert not overlap[0].get("cut_off")


def test_nobody_talks_over_the_narrator():
    rate = 24000

    def scene(entry: str) -> list[dict]:
        rows = _spoken_items("No, not at all, I am afraid,", "Yes, of course, why not,", entry=entry, paragraph=2)
        tag, _ = sc.read_wav(speech("James says at last."))
        rows.insert(1, {"id": "t", "samples": tag, "rate": rate, "speaker": "narrator", "role": "tag", "paragraph": 0, "scene": "sc01", "text": "James says at last."})
        return rows

    _, _, cues = mx.assemble(scene("together"), timing="natural")
    line, tag, other = cues
    assert abs(other["speech_start"] - line["speech_start"]) < 0.003  # together with the line the tag belongs to
    assert tag["speech_start"] > line["speech_end"]
    assert other["entry"] == "together"
    _, _, cues = mx.assemble(scene("interrupt"), timing="natural")
    line, tag, other = cues
    assert not tag.get("cut_off")
    assert not line.get("cut_off")
    assert other["speech_start"] > tag["speech_end"]  # nothing to cut into: the line comes in quickly after the tag instead
    assert other["entry"] == "latch"
    _, _, classic = mx.assemble(scene("together"))
    assert classic[2]["start"] == classic[1]["start"]  # the earlier way lays the line over the narrator's tag


def test_a_run_on_take_gives_way_under_the_voice_that_cuts_in_and_never_runs_on_alone():
    text, more = "I only wanted to tell you that", "you should listen to me for once."
    end = 0.2 + len(text) / 15.0
    stops, cursor = [], end + 1 / 15.0
    for word in more.split():
        stops.append(round(cursor + len(word) / 15.0, 3))
        cursor += (len(word) + 1) / 15.0

    def items(entry=None, runon=None):
        rows = _spoken_items(f"{text} {more}", "Not now!", **({"entry": entry} if entry else {}))
        rows[0].update(speech_end_s=end, runon=runon if runon is not None else {"stops": stops})
        return rows

    _, _, alone = mx.assemble(items(), timing="natural")
    assert alone[0]["end"] - alone[0]["speech_end"] <= mx.RUNON_SAFE_FADE_S + 0.005  # nobody cuts in: it ends with its text
    assert "runon_s" not in alone[0]
    assert alone[1]["heard_gap_ms"] > 0  # and the next line is timed from the end of the written words
    _, _, cut = mx.assemble(items("interrupt"), timing="natural")
    assert cut[0]["cut_off"]
    assert 0 < cut[0]["runon_s"] <= mx.RUNON_MAX_S + 0.001
    assert cut[1]["heard_gap_ms"] == -mx.NATURAL_ENTRY_MS["interrupt"]  # the other voice starts inside the last written word
    assert cut[0]["end"] - cut[1]["speech_start"] >= mx.RUNON_AFTER_ENTRY_S - 0.005  # and both are heard together for a moment
    assert abs(cut[0]["runon_s"] - mx.RUNON_PAST_TEXT_S) < 0.005  # by default it stops a breath past its text (heard 2026-11-29)
    _, _, holds = mx.assemble(items("interrupt", {"stops": stops, "hold": "word"}), timing="natural")
    assert cut[0]["runon_s"] < holds[0]["runon_s"] <= mx.RUNON_MAX_S + 0.001  # a voice that holds the floor: to the end of a word
    _, _, unsure = mx.assemble(items("interrupt", {"stops": [], "unsure": True}), timing="natural")
    assert "runon_s" not in unsure[0]
    assert unsure[0]["end"] <= unsure[0]["speech_end"] + mx.RUNON_SAFE_FADE_S + 0.005


def test_where_the_speech_sits_in_a_take_and_where_a_run_on_take_ends():
    doc_words = _doc(("I", 0.3, 0.4, True), ("only", 0.45, 0.7, True), ("wanted", 0.75, 1.1, True), ("to", 1.15, 1.3, True), ("go", 1.35, 1.6, True))
    assert wd.speech_bounds(doc_words) == {"start": 0.3, "end": 1.6, "stops": []}
    assert wd.speech_bounds(doc_words, 3) == {"start": 0.3, "end": 1.1, "stops": [1.3, 1.6]}
    unsure = _doc(("I", 0.3, 0.4, True), ("only", 0.45, 0.7, True), ("wanted", 0.75, 1.1, False), ("to", 1.15, 1.3, True))
    assert wd.speech_bounds(unsure, 3)["end"] == 1.15  # the last written word is unsure: the next sure word bounds it
    lost = _doc(("I", 0.3, 0.4, True), ("only", 0.45, 0.7, False), ("wanted", 0.75, 1.1, False), ("to", 1.15, 1.3, False))
    assert wd.speech_bounds(lost, 2)["end"] is None  # nobody guesses where an unheard continuation begins
    assert wd.speech_bounds(_doc(("x", 0.1, 0.2, False))) is None
    assert pr.runon_end({"text": "I only wanted to go", "runon": {"words": 3, "text_end_s": 1.1}}, 2.0) == (1.1, True)
    estimate, sure = pr.runon_end({"text": "I only wanted to go", "runon": {"words": 3}}, 2.0)
    assert not sure
    assert estimate < 2.0 * 11 / 15


def test_which_timing_a_work_has_and_what_it_means_for_an_interrupted_line():
    assert doc.dialogue_timing({"settings": {}}) == "classic"  # a work made before natural timing keeps its way
    assert doc.dialogue_timing({"settings": {"dialogue": "classic"}}) == "classic"
    assert doc.dialogue_timing({"settings": {"dialogue": "natural"}}) == "natural"
    assert doc.dialogue_timing({"settings": {"dialogue": "played"}}) == "natural"  # the experimental first step is natural now
    work = _timing_work()
    first = _seg("s1", "ann", "speech", "I only wanted to tell you that—")
    second = _seg("s2", "ben", "speech", "Not now!", entry="interrupt")
    part = {"segments": [first, second], "paths": {"ann": "directed", "ben": "directed"}, "timing": 1}
    doc.sync_timing(work, part)
    first["direction"] = {"instruct": "Gently insistent.", "intensity": 2}
    first["runon"] = {"text": "you should listen to me for once.", "for": st.fingerprint(doc.spoken(first))}
    classic = doc.route(work, first, part["paths"])
    assert "runon" not in classic
    assert "breaks off" in classic["instruct"]
    work["settings"]["dialogue"] = "natural"
    natural = doc.route(work, first, part["paths"])
    assert natural["text"] == "I only wanted to tell you that you should listen to me for once."
    assert natural["runon"] == {"words": 7}
    assert "breaks off" not in natural["instruct"]
    assert doc.route_fingerprint(natural) != doc.route_fingerprint(classic)
    signature = doc.cut_signature(work, part)
    assert signature != doc.cut_signature({**work, "settings": {}}, part)  # another way of timing is another mix
    second["tempo"] = "heated"
    assert doc.cut_signature(work, part) != signature  # and so is another tempo from a line on
    assert doc.cut_signature({**work, "settings": {}}, part) == doc.cut_signature({**work, "settings": {}}, {**part, "segments": [first, {**second, "tempo": "brisk"}]})
    first["text"] = "I only wanted to ask you whether—"  # other words: the continuation no longer belongs to them
    stale = doc.route(work, first, part["paths"])
    assert "runon" not in stale
    assert "breaks off" in stale["instruct"]
    second["entry"] = None
    doc.sync_timing(work, part)
    first["runon"]["for"] = st.fingerprint(doc.spoken(first))
    assert "runon" not in doc.route(work, first, part["paths"])  # nobody interrupts: nothing is added


def test_the_director_may_hold_a_moment_change_the_tempo_and_continuations_are_plain_words():
    atoms = [{"index": 0, "kind": "line", "text": "I am afraid for you.", "paragraph": 0}, {"index": 1, "kind": "line", "text": "You never said.", "paragraph": 1},
             {"index": 2, "kind": "prose", "text": "Nobody moved.", "paragraph": 2}]
    lines = director.normalise_lines({"lines": [{"i": 0, "s": "ann", "r": "speech", "p": "heated"}, {"i": 1, "s": "ben", "r": "speech", "t": "beat", "p": "calm"},
                                                {"i": 2, "r": "narration", "p": "relaxed"}]}, atoms, lambda name: name)
    assert lines[1]["entry"] == "beat"
    assert lines[0]["tempo"] == "heated"
    assert "tempo" not in lines[1]
    assert "tempo" not in lines[2]
    rules = director.interpret_instructions(True, True)
    assert "the mix times every ordinary turn by itself" in rules
    assert '"p"' in rules
    more = director.normalise_continuations({"lines": [
        {"id": "s0001", "more": "“you should listen to me — for once”…"}, {"id": "s0002", "more": "no"},
        {"id": "s0003", "more": "(sighs) " + "word " * 20}, {"id": "s0009", "more": "this one was never asked for at all"}]}, ["s0001", "s0002", "s0003"])
    assert more == {"s0001": "you should listen to me for once."}
    work = _timing_work()
    part = {"segments": [_seg("s0001", "ann", "speech", "I only wanted—"), _seg("s0002", "ben", "speech", "Not now!")]}
    prompt = director.continuation_prompt(work, part, ["s0001"])
    assert "CUT OFF | Ann: I only wanted—" in prompt
    assert "cuts in | Ben: Not now!" in prompt
    plan = director.normalise_revision({"changes": [{"id": "s0002", "tempo": "heated"}, {"id": "s0001", "tempo": "scene"}]}, work, part)
    assert [change.get("tempo", "-") for change in plan["changes"]] == ["heated", None]
    part["segments"][0]["tempo"] = "brisk"
    doc.apply_plan(work, part, plan)
    assert "tempo" not in part["segments"][0]
    assert part["segments"][1]["tempo"] == "heated"
    assert "tempo" in part["segments"][1]["locked"]  # the author's mark survives a re-interpretation


INTERRUPTED = "ANN: I only wanted to tell you that—\nBEN: Not now, Ann, I am busy.\nANN: Fine. Then I will say it tomorrow."


def test_a_new_work_is_timed_naturally_and_can_go_back_to_classic(creator):
    made = creator.create({"title": "Kitchen", "text": INTERRUPTED, "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    assert creator.work(work_id)["work"]["settings"]["dialogue"] == "natural"
    first = _segs(creator, work_id, part_id)["s0001"]
    take = st.take(first, first["pick"])
    assert first["broken_off"]
    assert take["text"] == "I only wanted to tell you that you should listen to me for once."  # performed in full flow from the start
    assert take["runon"]["words"] == 7
    assert take["runon"]["text_end_s"] > 0
    assert take["runon"]["stops"]
    assert "breaks off" not in take["instruct"]
    assert creator.vb.aligned == 1  # only the run-on take needed its words; the mix found the speech in the takes itself
    part = creator.part(work_id, part_id)["part"]
    sheet = st.read_json(creator.store.cut_dir(work_id, part_id, part["cuts"][-1]["id"]) / "cut.json")
    cue, cutter, answer = sheet["cues"]
    assert sheet["timing"] == "natural"
    assert cue["cut_off"]
    assert 0 < cue["runon_s"] <= mx.RUNON_MAX_S + 0.001
    assert cutter["heard_gap_ms"] < 0
    assert cue["take"]["runon_words"] == 7
    assert answer["heard_gap_ms"] == answer["gap_ms"] >= mx.NATURAL_TURN_FLOOR_MS  # an ordinary turn: what is asked is what is heard
    assert answer["pause_why"][0] == "turn"
    assert abs((answer["speech_start"] - cutter["speech_end"]) * 1000 - answer["heard_gap_ms"]) <= 2

    result = creator.export(work_id, part_id, {"formats": ["manifest", "srt"]})
    folder = Path(result["folder"])
    manifest = json.loads((folder / next(f["name"] for f in result["files"] if f["kind"] == "manifest")).read_text(encoding="utf-8"))
    shown = manifest["segments"][0]["words"]
    assert [w["text"] for w in shown] == ["I", "only", "wanted", "to", "tell", "you", "that—"]  # the continuation is never shown
    assert all(not w.get("cut") for w in shown)
    assert shown[-1]["end"] <= cue["end"]
    srt = (folder / next(f["name"] for f in result["files"] if f["kind"] == "srt")).read_text(encoding="utf-8")
    assert "listen to me" not in srt
    # played by itself (script, take list, listening queue) a run-on take ends with its written words
    alone, alone_rate = sc.read_wav(creator.audition_path(work_id, take["id"]).read_bytes())
    whole, _ = sc.read_wav(creator.take_path(work_id, take["id"]).read_bytes())
    assert len(alone) / alone_rate <= take["runon"]["text_end_s"] + mx.RUNON_SAFE_FADE_S + 0.01 < len(whole) / alone_rate

    # the earlier way stays reachable: another mix from the same takes, the continuation stays out of it
    creator.update_work(work_id, {"settings": {"dialogue": "classic"}})
    assert not creator.part(work_id, part_id)["part"]["cut_current"]  # another way of timing is another mix
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    part = creator.part(work_id, part_id)["part"]
    sheet = st.read_json(creator.store.cut_dir(work_id, part_id, part["cuts"][-1]["id"]) / "cut.json")
    cue = sheet["cues"][0]
    assert "timing" not in sheet
    assert all("speech_start" not in row for row in sheet["cues"])
    assert cue["end"] - cue["start"] <= take["runon"]["text_end_s"] - cue["take"]["offset_s"] + 0.21
    # producing in the classic way performs the interrupted line as broken off; going back to natural is then free
    batches = len(creator.vb.batches)
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    assert sum(len(batch["items"]) for batch in creator.vb.batches[batches:]) == 1  # only the interrupted line is recorded again
    broken = _segs(creator, work_id, part_id)["s0001"]
    assert broken["pick"] != take["id"]
    assert "breaks off" in st.take(broken, broken["pick"])["instruct"]
    creator.update_work(work_id, {"settings": {"dialogue": "played"}})  # the experimental name of the first step still works
    assert creator.work(work_id)["work"]["settings"]["dialogue"] == "natural"
    batches = len(creator.vb.batches)
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    assert len(creator.vb.batches) == batches
    assert _segs(creator, work_id, part_id)["s0001"]["pick"] == take["id"]


def test_an_existing_work_keeps_its_timing_until_its_author_switches(creator):
    made = creator.create({"title": "Kitchen", "text": INTERRUPTED, "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]

    def earlier(work: dict) -> None:  # a work as it was stored before natural timing existed
        work["settings"].pop("dialogue", None)

    creator.store.update_work(work_id, earlier)
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    part = creator.part(work_id, part_id)["part"]
    classic_cut = part["cuts"][-1]["id"]
    assert "timing" not in st.read_json(creator.store.cut_dir(work_id, part_id, classic_cut) / "cut.json")
    assert part["cut_current"]  # nothing shows as out of date by itself
    creator.update_work(work_id, {"settings": {"dialogue": "natural"}})
    assert not creator.part(work_id, part_id)["part"]["cut_current"]
    batches = len(creator.vb.batches)
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    assert len(creator.vb.batches) == batches  # a new mix from the same takes: no voice is rendered
    part = creator.part(work_id, part_id)["part"]
    assert st.read_json(creator.store.cut_dir(work_id, part_id, part["cuts"][-1]["id"]) / "cut.json")["timing"] == "natural"
    creator.undo(work_id)
    assert doc.dialogue_timing(creator.work(work_id)["work"]) == "classic"  # the switch is one undoable step


def test_natural_timing_without_the_assistant_or_the_aligner_falls_back_and_says_so(creator):
    creator.vb.aligns = False
    made = creator.create({"title": "Kitchen", "text": INTERRUPTED, "auto": True})
    job = wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    assert any("performed as broken off" in entry["message"] for entry in job["log"])
    first = _segs(creator, work_id, part_id)["s0001"]
    assert "runon" not in first
    assert "runon" not in st.take(first, first["pick"])
    part = creator.part(work_id, part_id)["part"]
    sheet = st.read_json(creator.store.cut_dir(work_id, part_id, part["cuts"][-1]["id"]) / "cut.json")
    assert sheet["timing"] == "natural"  # the timing needs neither: only the interruption in full flow does
    assert sheet["cues"][0]["cut_off"]
    assert sheet["cues"][2]["heard_gap_ms"] >= mx.NATURAL_TURN_FLOOR_MS


def test_the_tempo_of_an_exchange_can_change_inside_a_scene(creator):
    made = creator.create({"title": "Kitchen", "text": INTERRUPTED + "\nBEN: Do that.\nANN: I will.", "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    before = creator.part(work_id, part_id)["part"]
    creator.update_segments(work_id, part_id, {"ids": ["s0004"], "patch": {"tempo": "heated"}})
    part = creator.part(work_id, part_id)["part"]
    assert not part["cut_current"]
    assert before["cut_current"]
    work = creator.work(work_id)["work"]
    items, _ = creator.flows.mix_items(work, creator.store.part(work_id, part_id))
    assert [item["tempo"] for item in items] == ["", "", "", "heated", "heated"]  # from that line on, to the end of the scene
    classic, _ = creator.flows.mix_items(work, creator.store.part(work_id, part_id), timing="classic")
    assert {item["tempo"] for item in classic} == {None}  # the earlier way knows one tempo per scene
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    part = creator.part(work_id, part_id)["part"]
    sheet = st.read_json(creator.store.cut_dir(work_id, part_id, part["cuts"][-1]["id"]) / "cut.json")
    assert "heated" in sheet["cues"][3]["pause_why"]
    assert "heated" not in sheet["cues"][2]["pause_why"]
    assert sheet["cues"][3]["heard_gap_ms"] < sheet["cues"][2]["heard_gap_ms"]


def test_the_director_is_told_what_a_mix_actually_does(creator):
    made = creator.create({"title": "Kitchen", "text": INTERRUPTED, "auto": True})
    wait_for(creator, made["job"])
    work_id, part_id = made["work_id"], made["part_id"]
    part = creator.part(work_id, part_id)["part"]
    heard = creator.heard_timing(work_id, part)  # a natural mix knows what is heard: no word times are needed
    assert set(heard) == {"s0002", "s0003"}
    assert heard["s0002"]["heard_ms"] < 0 < heard["s0003"]["heard_ms"]
    prompt = director.revise_prompt(creator.work(work_id)["work"], part, "this answer comes too late", ["s0003"], "selection", heard)
    assert f"heard {heard['s0003']['heard_ms']} ms after the line before" in prompt
    creator.update_work(work_id, {"settings": {"dialogue": "classic"}})
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    part = creator.part(work_id, part_id)["part"]
    assert creator.heard_timing(work_id, part) == {}  # the classic mix: nothing is claimed without word times
    creator.export(work_id, part_id, {"formats": ["srt"]})
    assert set(creator.heard_timing(work_id, part)) == {"s0002", "s0003"}


def test_fewer_video_workers_while_voices_render(monkeypatch):
    monkeypatch.delenv("VOICEBOX_STUDIO_VIDEO_WORKERS", raising=False)
    monkeypatch.setattr("os.cpu_count", lambda: 16)
    assert ex.video_workers() == 8
    assert ex.video_workers(voices_busy=True) == ex.VOICES_BUSY_WORKERS
    monkeypatch.setenv("VOICEBOX_STUDIO_VIDEO_WORKERS", "5")
    assert ex.video_workers(voices_busy=True) == 5  # an explicit setting wins


# ── history: versions, undo, selective restore, duplicates (ADR-0014) ───


def _produced(creator) -> tuple[str, str]:
    made = creator.create({"title": "Tea", "text": FIXTURE.read_text(encoding="utf-8"), "auto": True})
    wait_for(creator, made["job"])
    return made["work_id"], made["part_id"]


def _segs(creator, work_id: str, part_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in creator.part(work_id, part_id)["part"]["segments"]}


def _voice(creator, work_id: str, character_id: str) -> str:
    return st.character(creator.work(work_id)["work"], character_id)["voice"]["profile_id"]


def _spoken_ok(segments: dict[str, dict], **match) -> list[str]:
    return [sid for sid, s in segments.items() if s["state"]["state"] == "ok" and all(s.get(k) == v for k, v in match.items())]


def test_a_good_state_comes_back_whole_and_later_work_is_not_lost(creator):
    work_id, part_id = _produced(creator)
    good_cut = creator.part(work_id, part_id)["part"]["cuts"][-1]["id"]
    saved = creator.save_version(work_id, {"name": "Good", "pinned": True})["version"]
    assert saved["cuts"] == {part_id: good_cut}  # the version keeps its mix
    before = _segs(creator, work_id, part_id)
    alice = _spoken_ok(before, speaker="alice")
    narration = _spoken_ok(before, role="narration")[0]

    # recast, redirect, retake, then timing and music several times over
    creator.update_character(work_id, "alice", {"voice": {"profile_id": "v-de"}})
    creator.update_segments(work_id, part_id, {"ids": [narration], "patch": {"direction": {"instruct": "Slow and grave.", "intensity": 3}}})
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    wait_for(creator, creator.produce(work_id, part_id, {"segments": [narration], "force": True})["job"])
    for gap in (300, 600, 900):
        creator.update_segments(work_id, part_id, {"ids": [alice[0]], "patch": {"gap_ms": gap}})
    for level in (-19, -15, -11):
        creator.update_score(work_id, part_id, {"mix": {"level_db": level}})
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    later = _segs(creator, work_id, part_id)
    later_takes = {sid: {t["id"] for t in s["takes"]} for sid, s in later.items()}
    rendered = creator.vb.counter

    result = creator.restore(work_id, {"version": saved["id"]})
    after = _segs(creator, work_id, part_id)
    assert _voice(creator, work_id, "alice") == "v-girl"
    assert all(after[sid]["pick"] == before[sid]["pick"] for sid in before)
    assert after[narration]["direction"] == before[narration]["direction"]
    assert after[alice[0]]["gap_ms"] == before[alice[0]]["gap_ms"]
    assert all({t["id"] for t in after[sid]["takes"]} >= later_takes[sid] for sid in after)  # every take made since is still there
    assert result["report"]["outdated"] == 0
    part = creator.part(work_id, part_id)["part"]
    assert part["cut_current"]
    assert part["cuts"][-1]["id"] == good_cut
    assert creator.vb.counter == rendered

    # the restore is safe and reversible: a version holds what was there, and one undo brings it back
    view = creator.history_view(work_id)
    assert view["versions"][0]["label"] == "Before restoring “Good”"
    assert view["versions"][1]["current"] is False
    assert view["undo"]["label"] == "Restore “Good”"
    creator.undo(work_id)
    assert _voice(creator, work_id, "alice") == "v-de"
    assert {sid: s["pick"] for sid, s in _segs(creator, work_id, part_id).items()} == {sid: s["pick"] for sid, s in later.items()}
    assert creator.part(work_id, part_id)["part"]["cut_current"]  # the newer mix is current again too
    creator.undo(work_id, "redo")
    assert _voice(creator, work_id, "alice") == "v-girl"

    # all of it after a restart
    again = C["service"].Creator(st.CreatorStore(creator.store.root), FakeAssistant(), creator.vb)
    assert again.history_brief(work_id)["undo"]["label"] == "Restore “Good”"
    assert [v["name"] for v in again.history_view(work_id)["versions"] if v["name"]] == ["Good"]
    assert again.restore(work_id, {"version": view["versions"][0]["id"]})["report"]["applied"]
    assert _voice(again, work_id, "alice") == "v-de"


def test_one_decision_comes_back_and_everything_done_since_stays(creator):
    work_id, part_id = _produced(creator)
    saved = creator.save_version(work_id, {"name": "Bright Girl"})["version"]
    before = _segs(creator, work_id, part_id)
    alice = _spoken_ok(before, speaker="alice")
    narration = _spoken_ok(before, role="narration")[0]
    creator.update_character(work_id, "alice", {"voice": {"profile_id": "v-de"}})
    redirected = alice[0]  # directed differently after the recast: there is no take of the old voice with this direction
    creator.update_segments(work_id, part_id, {"ids": [redirected], "patch": {"direction": {"instruct": "Conspiratorial, very low.", "intensity": 2}}})
    creator.update_segments(work_id, part_id, {"ids": [narration], "patch": {"gap_ms": 1200}})
    creator.update_score(work_id, part_id, {"mix": {"level_db": -11}})
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    rendered = creator.vb.counter

    items = {item["key"]: item for item in creator.version_diff(work_id, saved["id"])["items"]}
    assert items["voice:alice"]["then"] == "Bright Girl"
    assert items["voice:alice"]["now"] == "Deutsche Stimme"
    assert f"music:{part_id}" in items
    assert f"segment:{part_id}:{narration}" in items
    assert "pause" in items[f"segment:{part_id}:{narration}"]["fields"]

    result = creator.restore(work_id, {"version": saved["id"], "aspects": ["voice:alice"]})
    assert result["report"]["applied"] == ["voice:alice"]
    after = _segs(creator, work_id, part_id)
    assert _voice(creator, work_id, "alice") == "v-girl"
    girl_takes = {sid: {t["id"] for t in before[sid]["takes"]} for sid in alice}
    for sid in alice[1:]:
        assert after[sid]["state"]["state"] == "ok"
        assert after[sid]["pick"] in girl_takes[sid]
    assert after[redirected]["state"]["state"] == "stale"  # the dependency is honest: this one needs a new take
    assert after[redirected]["direction"]["instruct"] == "Conspiratorial, very low."
    assert after[narration]["gap_ms"] == 1200
    assert creator.part(work_id, part_id)["part"]["score"]["mix"]["level_db"] == -11
    assert result["report"]["outdated"] == 1
    assert creator.vb.counter == rendered
    wait_for(creator, creator.produce(work_id, part_id, {})["job"])
    assert creator.vb.counter == rendered + 1  # exactly that passage

    # the voice can also be brought back right where it is chosen
    creator.update_character(work_id, "alice", {"voice": {"profile_id": "v-de"}})
    earlier = creator.earlier_voices(work_id)["voices"]["alice"]
    assert earlier[0]["profile_id"] == "v-girl"
    source = {k: v for k, v in earlier[0].items() if k in {"version", "step"}}
    creator.restore(work_id, {**source, "aspects": ["voice:alice"]})
    assert _voice(creator, work_id, "alice") == "v-girl"


def test_undo_takes_back_logical_steps_and_survives_a_restart(creator):
    work_id, part_id = _produced(creator)
    seg = _spoken_ok(_segs(creator, work_id, part_id))[0]
    original = _segs(creator, work_id, part_id)[seg]["direction"]
    for level in (-19, -17, -13, -11):
        creator.update_score(work_id, part_id, {"mix": {"level_db": level}})
    brief = creator.history_brief(work_id)
    assert brief["undo"]["label"] == "Music level"
    assert brief["undo"]["count"] == 4
    creator.update_segments(work_id, part_id, {"ids": [seg], "patch": {"direction": {"instruct": "Brisk."}}})
    creator.update_segments(work_id, part_id, {"ids": [seg], "patch": {"direction": {"instruct": "Brisk and amused."}}})
    assert creator.history_brief(work_id)["undo"]["label"] == "Direction"
    assert creator.history_brief(work_id)["undo"]["count"] == 2

    creator.undo(work_id)  # both direction edits at once
    assert _segs(creator, work_id, part_id)[seg]["direction"] == original
    creator.undo(work_id)  # the four level moves at once
    assert creator.part(work_id, part_id)["part"].get("score") in (None, {})
    with pytest.raises(st.CreatorError) as nothing:
        creator.undo(work_id)
    assert nothing.value.code == "nothing_to_undo"

    again = C["service"].Creator(st.CreatorStore(creator.store.root), FakeAssistant(), creator.vb)
    assert again.history_brief(work_id)["redo"]["label"] == "Music level"
    again.undo(work_id, "redo")
    assert again.part(work_id, part_id)["part"]["score"]["mix"]["level_db"] == -11
    again.update_segments(work_id, part_id, {"ids": [seg], "patch": {"gap_ms": 500}})
    assert again.history_brief(work_id)["redo"] is None  # a new edit after undo starts a new branch
    # each session keeps the state it started from (the companion was restarted in between)
    assert [v["label"] for v in again.history_view(work_id)["versions"]] == ["Before editing", "Before editing"]


def test_running_or_stopped_jobs_never_overwrite_a_restored_state(creator):
    import threading

    work_id, part_id = _produced(creator)
    saved = creator.save_version(work_id, {"name": "Before the retake"})["version"]
    seg = _spoken_ok(_segs(creator, work_id, part_id))[0]
    picked = _segs(creator, work_id, part_id)[seg]["pick"]
    gate, waiting = threading.Event(), threading.Event()
    real_wait = creator.vb.wait

    def slow_wait(ids, *, cancelled=lambda: False, **kwargs):
        waiting.set()
        gate.wait(10)
        return {} if cancelled() else real_wait(ids, cancelled=cancelled, **kwargs)

    creator.vb.wait = slow_wait
    job = creator.produce(work_id, part_id, {"segments": [seg], "force": True})["job"]
    assert waiting.wait(10)
    for attempt in (lambda: creator.restore(work_id, {"version": saved["id"]}), lambda: creator.undo(work_id)):
        with pytest.raises(st.CreatorError) as refused:
            attempt()
        assert refused.value.status == 409
        assert refused.value.code == "busy"
    creator.cancel_job(job["id"])
    gate.set()
    deadline = time.time() + 10
    while creator.job(job["id"])["job"]["status"] == "running" and time.time() < deadline:
        time.sleep(0.02)
    assert creator.job(job["id"])["job"]["status"] == "cancelled"
    pending = [t["id"] for t in _segs(creator, work_id, part_id)[seg]["takes"] if t["status"] == "pending"]
    assert pending  # the stopped job left its take in the document

    creator.vb.wait = real_wait
    creator.restore(work_id, {"version": saved["id"]})
    after = _segs(creator, work_id, part_id)[seg]
    assert after["pick"] == picked
    assert not after.get("retake")
    assert set(pending) <= {t["id"] for t in after["takes"]}  # kept with its passage: a later production can still collect it


def test_draft_mixes_are_replaced_and_kept_mixes_stay(creator):
    work_id, part_id = _produced(creator)
    seg = _spoken_ok(_segs(creator, work_id, part_id))[0]
    root = creator.store.work_dir(work_id) / "cuts" / part_id
    for gap in (200, 400, 600):  # three timing changes, three mixes
        creator.update_segments(work_id, part_id, {"ids": [seg], "patch": {"gap_ms": gap}})
        wait_for(creator, creator.recut(work_id, part_id)["job"])
    assert [c["id"] for c in creator.cuts(work_id, part_id)["cuts"]] == ["c004", "c001"]  # c001: the state before editing
    assert not (root / "c002").exists()
    assert not (root / "c003").exists()

    creator.export(work_id, part_id, {"formats": ["wav"]})  # an export keeps its mix and is a version
    assert any(v["kind"] == "export" and v["cuts"] == {part_id: "c004"} for v in creator.history_view(work_id)["versions"])
    for gap in (800, 1000):
        creator.update_segments(work_id, part_id, {"ids": [seg], "patch": {"gap_ms": gap}})
        wait_for(creator, creator.recut(work_id, part_id)["job"])
    assert [c["id"] for c in creator.cuts(work_id, part_id)["cuts"]] == ["c006", "c004", "c001"]

    # a draft can always be made again: the same state mixes to the same audio
    master = (root / "c006" / "master.wav").read_bytes()
    wait_for(creator, creator.recut(work_id, part_id)["job"])
    assert (root / "c007" / "master.wav").read_bytes() == master
    assert [c["id"] for c in creator.cuts(work_id, part_id)["cuts"]] == ["c007", "c004", "c001"]

    # undoing a timing change finds the kept mix of that state: current again without a new mix
    creator.restore(work_id, {"version": next(v["id"] for v in creator.history_view(work_id)["versions"] if v["kind"] == "export")})
    part = creator.part(work_id, part_id)["part"]
    assert part["cut_current"]
    assert part["cuts"][-1]["id"] == "c004"


def test_versions_are_deleted_one_by_one_and_pinned_ones_are_protected(creator):
    work_id, part_id = _produced(creator)
    seg = _spoken_ok(_segs(creator, work_id, part_id))[0]
    versions = {}
    for name, gap in (("A", 100), ("B", 200), ("C", 300)):
        creator.update_segments(work_id, part_id, {"ids": [seg], "patch": {"gap_ms": gap}})
        versions[name] = creator.save_version(work_id, {"name": name, "pinned": name == "A"})["version"]["id"]
    objects = len(list((creator.store.work_dir(work_id) / "history" / "objects").iterdir()))
    with pytest.raises(st.CreatorError) as pinned:
        creator.delete_version(work_id, versions["A"])
    assert pinned.value.code == "pinned"
    view = creator.delete_version(work_id, versions["B"])
    assert [v["name"] for v in view["versions"] if v["name"]] == ["C", "A"]
    assert _segs(creator, work_id, part_id)[seg]["gap_ms"] == 300  # the working state is untouched
    assert len(list((creator.store.work_dir(work_id) / "history" / "objects").iterdir())) == objects  # nothing freed yet
    creator.restore(work_id, {"version": versions["A"]})
    assert _segs(creator, work_id, part_id)[seg]["gap_ms"] == 100
    creator.update_version(work_id, versions["A"], {"pinned": False, "name": "First timing"})
    creator.delete_version(work_id, versions["A"])
    assert "First timing" not in [v["name"] for v in creator.history_view(work_id)["versions"]]


def test_a_duplicate_is_independent_and_the_original_can_be_deleted(creator):
    work_id, part_id = _produced(creator)
    creator.export(work_id, part_id, {"formats": ["wav"]})
    rendered = creator.vb.counter
    made = creator.duplicate_work(work_id, {"title": "Tea, second reading"})
    copy_id = made["work_id"]
    assert copy_id != work_id
    assert made["work"]["title"] == "Tea, second reading"
    assert [(v["kind"], v["label"]) for v in creator.history_view(copy_id)["versions"]] == [("initial", "Duplicated from “Tea”")]
    part = creator.part(copy_id, part_id)["part"]
    assert part["complete"]
    assert part["cut_current"]
    assert creator.cuts(copy_id, part_id)["cuts"][0]["files"] == []  # exports stay with the original
    wait_for(creator, creator.produce(copy_id, part_id, {})["job"])
    assert creator.vb.counter == rendered  # nothing rendered again

    creator.update_character(copy_id, "alice", {"voice": {"profile_id": "v-de"}})
    assert _voice(creator, work_id, "alice") == "v-girl"  # the original keeps its cast

    inventory = creator.inventory(work_id)
    assert inventory["exports"]
    assert inventory["takes"]["count"] > 0
    assert inventory["mixes"]["count"] >= 1
    result = creator.delete_work(work_id, {"purge": "1"})  # exported files are kept unless asked otherwise
    assert not creator.store.work_dir(work_id).exists()
    assert any(Path(result["kept_exports"]).rglob("*.wav"))
    assert work_id not in [w["id"] for w in creator.overview()["works"]]
    for seg in creator.part(copy_id, part_id)["part"]["segments"]:
        if seg.get("pick"):
            assert creator.store.audio_path(copy_id, seg["pick"]).is_file()
    creator.export(copy_id, part_id, {"formats": ["wav"]})  # the copy still plays and exports


def test_an_episode_goes_with_its_mixes_and_its_takes_only_when_asked(creator):
    work_id, first = _produced(creator)
    second = creator.create({"work_id": work_id, "text": "'Is it supposed to do that?' asked Alice. The kettle whistled on.", "auto": True})
    wait_for(creator, second["job"])
    part_id = second["part_id"]
    takes = [t["id"] for s in creator.part(work_id, part_id)["part"]["segments"] for t in s.get("takes", [])]
    creator.save_version(work_id, {"name": "Both"})
    assert creator.inventory(work_id, part_id)["in_versions"]

    result = creator.delete_part(work_id, part_id, {"purge": "1", "exports": "delete"})
    assert result["takes_kept"]
    assert [p["id"] for p in result["work"]["parts"]] == [first]
    assert not (creator.store.work_dir(work_id) / "cuts" / part_id).exists()
    assert all(creator.store.audio_path(work_id, t).is_file() for t in takes)  # versions still hold the episode

    # brought back from the safety version, with its takes; a mix is one click away
    safety = creator.history_view(work_id)["versions"][0]
    assert safety["name"] == "Both"  # the safety point would hold the same state: it is not made twice
    assert part_id in safety["parts"]
    items = {i["key"]: i for i in creator.version_diff(work_id, safety["id"])["items"]}
    assert items[f"script:{part_id}"]["now"] == "removed"
    creator.restore(work_id, {"version": safety["id"], "aspects": [f"script:{part_id}"]})
    back = creator.part(work_id, part_id)["part"]
    assert back["counts"]["ok"] == back["counts"]["spoken"]
    assert back["cuts"] == []

    creator.delete_part(work_id, part_id, {"purge": "1", "versions": "1"})
    assert not any(creator.store.audio_path(work_id, t).is_file() for t in takes)
    assert part_id not in creator.history.parts_in_versions(work_id)
    assert creator.part(work_id, first)["part"]["complete"]  # the other episode is untouched
