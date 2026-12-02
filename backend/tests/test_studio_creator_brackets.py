"""Round brackets read aloud: what each bracket is, how its passage is read, the check that keeps the words, and that
passages with takes are only ever offered a reading. End to end against fakes (no GPU, no network)."""
# ruff: noqa: RUF001 - German and English typography (dashes, quotes) is what this tests

from __future__ import annotations

import importlib

import pytest

from . import test_studio_creator as base

C = base.C
st, doc = C["store"], C["document"]
br = importlib.import_module("voicebox_studio_creator.brackets")
wait_for = base.wait_for

TALE = ("Der Dummling stieg die Treppe hinab (sie war sehr lang) und kam vor eine Türe.\n\n"
        "Die Türe tat sich auf, und er sah eine große, dicke Itsche (Kröte) sitzen.\n\n"
        "Die Itsche fragte ihn, was er wolle, und er sagte, er wolle einen Teppich.")


@pytest.fixture
def creator(tmp_path):
    return C["service"].Creator(st.CreatorStore(tmp_path / "creator"), base.FakeAssistant(), base.FakeVoicebox())


def test_each_kind_of_bracket_is_read_by_rule_and_the_check_keeps_the_words():
    gloss = "Die Türe tat sich auf, und er sah eine große, dicke Itsche (Kröte) sitzen."
    aside = "Jeder trug eine Kette; einige waren zusammengeschmiedet (wahrscheinlich schlechte Minister), keiner war frei."
    assert [br.guess(gloss, b) for b in br.find(gloss)] == ["gloss"]
    assert [br.guess("Haferschleim (Scrooge hatte den Schnupfen) auf dem Feuer.", b) for b in br.find("Haferschleim (Scrooge hatte den Schnupfen) auf dem Feuer.")] == ["aside"]
    assert [br.guess("a new word (‘Shan’t!’).", b) for b in br.find("a new word (‘Shan’t!’).")] == ["quote"]
    assert [br.guess("»Na gut (lacht), dann nicht.«", b) for b in br.find("»Na gut (lacht), dann nicht.«")] == ["direction"]
    # by rule: a kept bracket between pauses, the closing pause before a comma folds into it, a direction is gone
    assert br.render(gloss, ["gloss"]) == "Die Türe tat sich auf, und er sah eine große, dicke Itsche – Kröte – sitzen."
    assert br.render(aside, ["aside"]) == "Jeder trug eine Kette; einige waren zusammengeschmiedet – wahrscheinlich schlechte Minister, keiner war frei."
    assert br.render("»Na gut (lacht), dann nicht.«", ["direction"]) == "»Na gut, dann nicht.«"
    assert br.render("a new word (‘Shan’t!’).", ["quote"]) == "a new word – ‘Shan’t!’."
    # the check: an apposition may add an article; nothing may be reworded, dropped or kept that should go
    assert br.check(gloss, "Die Türe tat sich auf, und er sah eine große, dicke Itsche, eine Kröte, sitzen.", ["gloss"])
    assert not br.check(gloss, "Die Türe ging auf, und er sah eine dicke Kröte sitzen.", ["gloss"])
    assert not br.check(gloss, "Die Türe tat sich auf, und er sah eine große, dicke Itsche sitzen.", ["gloss"])  # the gloss lost
    assert br.check("»Na gut (lacht), dann nicht.«", "»Na gut, dann nicht.«", ["direction"])
    assert not br.check("»Na gut (lacht), dann nicht.«", "»Na gut, lacht, dann nicht.«", ["direction"])
    assert not br.check(aside, br.render(aside, ["aside"]), ["gloss", "aside"])  # one kind per bracket
    assert not br.check(gloss, "Die Türe tat sich auf, und er sah eine große, dicke Itsche (Kröte) sitzen.", ["gloss"])  # still a bracket
    assert br.check("um 15 Uhr (pünktlich).", "um fünfzehn Uhr – pünktlich.", ["aside"])  # a number may be spelled out


def test_the_assistant_reads_brackets_and_a_reading_that_rewrites_is_replaced_by_the_rules():
    items = [{"id": "s0001", "text": "Die Türe tat sich auf, und er sah eine große, dicke Itsche (Kröte) sitzen.", "kind": "prose", "role": "narration"},
             {"id": "s0002", "text": "Er stieg die Treppe hinab (sie war sehr lang) und kam vor eine Türe.", "kind": "prose", "role": "narration"}]
    readings = br.propose(base.FakeAssistant(), {"title": "Märchen", "language": "de"}, items)
    assert readings["s0001"]["by"] == "assistant"
    assert readings["s0001"]["spoken"] == "Die Türe tat sich auf, und er sah eine große, dicke Itsche, eine Kröte, sitzen."
    assert readings["s0002"]["by"] == "rules"  # the assistant's answer reworded the passage
    assert readings["s0002"]["kinds"] == ["aside"]  # its kinds still count
    assert readings["s0002"]["spoken"] == "Er stieg die Treppe hinab – sie war sehr lang – und kam vor eine Türe."
    # no assistant: the rules alone
    assert br.propose(base.FakeAssistant(ready=False), {}, items)["s0001"] == {
        "kinds": ["gloss"], "reading": "Die Türe tat sich auf, und er sah eine große, dicke Itsche – Kröte – sitzen.",
        "spoken": "Die Türe tat sich auf, und er sah eine große, dicke Itsche – Kröte – sitzen.", "by": "rules"}


def tale(creator) -> tuple[str, str]:
    made = creator.create({"title": "Die drei Federn", "text": TALE, "language": "de", "auto": True})
    wait_for(creator, made["job"])
    return made["work_id"], made["part_id"]


def test_a_new_interpretation_reads_its_brackets_and_a_produced_passage_is_only_offered_a_reading(creator):
    work_id, part_id = tale(creator)
    part = creator.part(work_id, part_id)["part"]
    with_brackets = [s for s in part["segments"] if "(" in s["text"]]
    assert with_brackets
    assert part["counts"]["brackets"] == 0  # read the way a narrator would, before any take was made
    itsche = next(s for s in with_brackets if "Itsche (Kröte)" in s["text"])
    assert "eine Kröte" in itsche["spoken_text"]
    assert "(" not in itsche["spoken_text"]
    assert itsche["text"].count("(Kröte)") == 1  # the text keeps its bracket
    assert itsche["brackets"]["kinds"] == ["gloss"]
    aside = next(s for s in with_brackets if "(sie war sehr lang)" in s["text"])
    assert "– sie war sehr lang –" in aside["spoken_text"]  # the assistant reworded it: the rules read it

    # an older production: the passage was recorded reading its bracket as written, and its take is current
    work = creator.store.work(work_id)

    def older(target: dict) -> None:
        for seg in target["segments"]:
            if seg["id"] == itsche["id"]:
                seg["spoken"] = None
                seg.pop("brackets", None)
                plan = doc.route(work, seg, target.get("paths"))
                for take in seg.get("takes") or []:
                    take["text"], take["fingerprint"] = plan["text"], doc.route_fingerprint(plan)

    creator.store.update_part(work_id, part_id, older)
    current = next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == itsche["id"])
    assert not current["takes"] or current["state"]["state"] == "ok"  # nothing outdated it: only an offer follows
    view = creator.brackets(work_id, part_id)
    row = next(r for r in view["brackets"] if r["id"] == itsche["id"])
    assert row["literal"]
    assert row["proposal"]["by"] == "rules"
    assert "(" in row["heard"]  # heard as written until the author takes the reading
    assert creator.part(work_id, part_id)["part"]["counts"]["brackets"] == 1
    # a new interpretation does not touch a passage that has takes
    if any(t.get("status") == "ok" for t in next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == itsche["id"])["takes"]):
        wait_for(creator, creator.interpret(work_id, part_id, {})["job"])
        assert next(s for s in creator.part(work_id, part_id)["part"]["segments"] if s["id"] == itsche["id"])["spoken"] is None
    # asking the assistant keeps its reading as a proposal; nothing changes in the passage
    job = wait_for(creator, creator.brackets(work_id, part_id, {"ask": True})["job"])
    assert job["status"] == "done"
    row = next(r for r in creator.brackets(work_id, part_id)["brackets"] if r["id"] == itsche["id"])
    assert row["proposal"]["by"] == "assistant"
    assert row["literal"]
    # taken: the passage reads the apposition, the reading is the author's (a new interpretation keeps it)
    used = creator.brackets(work_id, part_id, {"use": [itsche["id"]]})
    seg = next(s for s in used["part"]["segments"] if s["id"] == itsche["id"])
    assert seg["text"].count("(Kröte)") == 1
    assert seg["spoken_text"] == "Die Türe tat sich auf, und er sah eine große, dicke Itsche, eine Kröte, sitzen."
    assert "spoken" in seg["locked"]
    if seg["takes"]:
        assert seg["state"]["state"] == "stale", seg["state"]
        assert seg["state"]["why"] == "reading", seg["state"]  # the same words, read differently: a new take, said as such
    assert used["part"]["counts"]["brackets"] == 0
    assert "history" in used
    row = next(r for r in used["brackets"] if r["id"] == itsche["id"])
    assert not row["literal"]
    assert row["kinds"] == ["gloss"]
