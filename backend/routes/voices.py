"""Speaker-space endpoints: learned space, take analysis, voice similarity (ADR-0007).

Rendering with voice recipes uses the regular ``/generate/qwen-batch`` route
(``items[].speaker``); these endpoints expose the space itself and automated
estimates. Everything here runs on the CPU speaker encoder, outside the GPU
generation slot.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..services.speaker_space import SourceRef, get_speaker_space

router = APIRouter()


def _source_ref(source: models.SpeakerRecipeSource) -> SourceRef:
    if source.generation_id:
        return SourceRef("generation", source.generation_id, source.weight, source.via)
    if source.profile_id:
        return SourceRef("profile", source.profile_id, source.weight)
    if source.preset:
        return SourceRef("preset", source.preset.lower(), source.weight)
    raise HTTPException(status_code=400, detail="A voice reference needs generation_id, profile_id or preset")


@router.get("/voices/space")
async def speaker_space_status() -> dict:
    """What the learned speaker space knows (vectors, axes, labelled counts)."""
    return await asyncio.to_thread(get_speaker_space().status)


@router.post("/voices/space/rebuild")
async def rebuild_speaker_space(db: Session = Depends(get_db)) -> dict:
    """Relearn the space from this installation's design takes and saved voices."""
    try:
        return await asyncio.to_thread(get_speaker_space().rebuild, db)
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/voices/analysis/{generation_id}")
async def analyze_take(generation_id: str, db: Session = Depends(get_db)) -> dict:
    """Automated estimates for one take: gender side vs description, identity vs sources."""
    try:
        return await asyncio.to_thread(get_speaker_space().analyze_generation, generation_id, db)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/voices/similarity")
async def voice_similarity(data: models.SpeakerSimilarityRequest, db: Session = Depends(get_db)) -> dict:
    """Mean-centred speaker-vector similarity of two voices (automated estimate)."""
    try:
        return await asyncio.to_thread(get_speaker_space().similarity, _source_ref(data.a), _source_ref(data.b), db)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
