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


# ── discoverability of the MCP surface (session 23 baseline test) ──────────


async def _surface():
    from fastmcp import Client

    from backend.mcp_server.server import build_mcp_server

    async with Client(build_mcp_server()) as client:
        return client.initialize_result.instructions, {tool.name: tool for tool in await client.list_tools()}


@pytest.mark.asyncio
async def test_server_instructions_describe_production_capabilities():
    instructions, tools_by_name = await _surface()
    for word in ("design", "keep", "direction", "Hybrid", "voicebox.capabilities", "purpose='workflows'"):
        assert word in instructions
    assert {"voicebox.capabilities", "voicebox.clone_voice", "voicebox.lab_takes", "voicebox.list_takes"} <= set(tools_by_name)
    for name in ("voicebox.design_voices", "voicebox.lab_takes", "voicebox.keep_voice", "voicebox.voice_analysis"):
        assert "Returns {" in tools_by_name[name].description, name


@pytest.mark.asyncio
async def test_take_schemas_are_typed_and_carry_examples():
    _, tools_by_name = await _surface()
    lab = tools_by_name["voicebox.lab_takes"]
    schema = str(lab.inputSchema)
    for key in ("speaker", "sources", "moves", "sample", "around", "spread"):
        assert key in schema, key
    for example in ("'moves':{'age':1.0}", "qwen_hybrid", "'around'"):
        assert example in lab.description
    design = str(tools_by_name["voicebox.design_voices"].inputSchema)
    assert "instruct" in design and "text" in design
    status = tools_by_name["voicebox.generation_status"]
    assert "wait_seconds" in str(status.inputSchema) and "completed" in status.description
    assert "generation_id" in str(tools_by_name["voicebox.transcribe"].inputSchema)


def test_design_take_accepts_description_alias():
    take = tools.DesignTake.model_validate({"description": "An old man.", "text": "Servus."})
    assert tools._as_dict(take) == {"instruct": "An old man.", "text": "Servus."}
    recipe = tools.LabTake.model_validate({"text": "Hallo", "speaker": {"sources": [{"profile_id": "p"}], "moves": {"age": 1}}})
    assert tools._as_dict(recipe)["speaker"]["moves"]["age"] == 1


def test_workflow_and_hybrid_guides_are_shipped():
    engine_guides.reload_guides()
    workflows = engine_guides.list_guides(purpose="workflows")
    assert {guide.engine for guide in workflows} >= {"voicebox", "qwen_hybrid"}
    playbook = engine_guides.get_guide("voicebox-workflows")
    for needle in ("voicebox.lab_takes", "qwen_hybrid", "wait_seconds", "voicebox.clone_voice", "Not available over MCP"):
        assert needle in playbook.body


@pytest.mark.asyncio
async def test_capabilities_reuses_the_server_capability_document(monkeypatch):
    import backend.routes.models as model_routes

    async def fake_status():
        return SimpleNamespace(models=[SimpleNamespace(model_name="qwen-hybrid-1.7B", downloaded=True, loaded=False)])

    monkeypatch.setattr(model_routes, "get_model_status", fake_status)
    result = await tools._capabilities()
    hybrid = next(engine for engine in result["engines"] if engine["engine"] == "qwen_hybrid")
    assert hybrid["maturity"] == "experimental" and hybrid["downloaded"] is True
    assert result["server_features"]["hybrid_engine"] in (True, False)
    assert result["limits"]["takes_per_call"] == 4
    assert result["start_here"].startswith("voicebox.voice_guide")
