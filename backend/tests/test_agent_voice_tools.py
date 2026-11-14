"""Agent-facing voice operations: MCP tools and engine guides.

The MCP tools must reuse the same routes/services Studio uses (no second
business-logic path) and expose the model knowledge packs.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import backend.routes.generations as generations
from backend.mcp_server import tools
from backend.services import engine_guides


class _FakeGeneration:
    def __init__(self, gid="gen-test"):
        self.id = gid

    def model_dump(self, mode="json"):
        return {"id": self.id, "status": "generating"}


@pytest.mark.asyncio
async def test_speak_forwards_delivery_instruct(monkeypatch):
    captured = {}

    async def fake_generate_speech(req, db):
        captured["req"] = req
        return _FakeGeneration()

    monkeypatch.setattr(generations, "generate_speech", fake_generate_speech)
    monkeypatch.setattr(tools.mcp_events, "publish", lambda *a, **k: None)
    await tools._speak(
        profile_id="p1", profile_name="Emma", text="Hallo", engine="qwen_custom_voice",
        language="de", personality=False, instruct="Whisper softly.", db=None,
    )
    assert captured["req"].instruct == "Whisper softly."
    assert captured["req"].engine == "qwen_custom_voice"


@pytest.mark.asyncio
async def test_design_voices_reuses_the_batch_route(monkeypatch):
    created = {}
    queued = {}

    async def fake_create_profile(data, db):
        created["data"] = data
        return SimpleNamespace(id="draft-1")

    async def fake_batch(request, db):
        queued["request"] = request
        return SimpleNamespace(batch_id="b1", generations=[_FakeGeneration(f"g{i}") for i in range(len(request.items))])

    monkeypatch.setattr(tools.profiles_service, "create_profile", fake_create_profile)
    monkeypatch.setattr(generations, "generate_qwen_batch", fake_batch)
    result = await tools._design_voices(
        takes=[{"instruct": "Old Bavarian man", "text": "Servus!"}, {"instruct": "Young woman", "text": "Hallo!"}],
        language="de", seed=7, accelerated=True, db=None,
    )
    assert created["data"].voice_type == "designed"
    request = queued["request"]
    assert request.engine == "qwen_voice_design"
    assert request.optimization_mode == "graph"
    assert [item.instruct for item in request.items] == ["Old Bavarian man", "Young woman"]
    assert {item.seed for item in request.items} == {7}
    assert result["generation_ids"] == ["g0", "g1"]


@pytest.mark.asyncio
async def test_design_voices_validates_takes():
    with pytest.raises(ValueError, match="1 to 4"):
        await tools._design_voices(takes=[], language="de", seed=None, accelerated=True, db=None)
    with pytest.raises(ValueError, match="needs both"):
        await tools._design_voices(takes=[{"instruct": "x"}], language="de", seed=None, accelerated=True, db=None)


def test_guide_front_matter_is_parsed():
    guide = engine_guides.parse_guide(
        "---\nid: g1\ntitle: Test\nengine: qwen_voice_design\npurpose: voice_design\nmodels: A, B\nchecked: 2026-11-14\n---\n# Body\n",
        "fallback",
    )
    assert guide.id == "g1"
    assert guide.models == ("A", "B")
    assert guide.body.startswith("# Body")
    assert engine_guides.parse_guide("no front matter", "stem").id == "stem"


def test_shipped_guides_cover_design_delivery_and_cloning():
    engine_guides.reload_guides()
    purposes = {guide.purpose for guide in engine_guides.list_guides()}
    assert {"voice_design", "delivery", "cloning"} <= purposes
    for guide in engine_guides.list_guides():
        assert guide.engine
        assert guide.checked
        assert len(guide.body) > 200
