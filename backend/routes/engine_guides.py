"""Read-only model knowledge packs (see services/engine_guides.py, ADR-0005)."""

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse

from ..services import engine_guides

router = APIRouter()


@router.get("/engines/guides")
async def list_engine_guides(
    engine: str | None = Query(None, max_length=64),
    purpose: str | None = Query(None, max_length=64),
) -> dict:
    """List prompting guides, optionally for one engine or purpose."""
    return {"guides": [guide.summary() for guide in engine_guides.list_guides(engine, purpose)]}


@router.get("/engines/guides/{guide_id}")
async def get_engine_guide(
    guide_id: str,
    output: str = Query("json", alias="format", pattern="^(json|markdown)$"),
):
    guide = engine_guides.get_guide(guide_id)
    if guide is None:
        raise HTTPException(status_code=404, detail=f"No engine guide {guide_id!r}")
    if output == "markdown":
        return PlainTextResponse(guide.body, media_type="text/markdown; charset=utf-8")
    return {**guide.summary(), "body": guide.body}
