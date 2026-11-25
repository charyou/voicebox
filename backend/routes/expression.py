"""Expression assets (experimental, ADR-0010): events and example performances for forced-frame rendering."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import expression as expression_service

router = APIRouter()


class ExpressionAssetCreate(BaseModel):
    """Cut an asset out of a take that was rendered with ``keep_codes``."""

    generation_id: str
    register: Literal["laugh", "sob", "whisper", "shout", "sigh", "other"]
    kind: Literal["event", "performance"] = "event"
    start_s: float = Field(0.0, ge=0)
    end_s: float | None = Field(None, gt=0)
    label: str = Field("", max_length=120)
    text: str = Field("", max_length=400)
    language: str = Field("", max_length=8)
    gender: Literal["f", "m", ""] = ""
    voice_profile_id: str | None = None
    voice_name: str = Field("", max_length=120)
    heard: str = Field("", max_length=200)


def _status() -> dict:
    from ..backends.qwen_speaker import SUPPORTED_QWEN_TTS_VERSIONS, qwen_tts_version

    version = qwen_tts_version()
    return {
        "maturity": "experimental",
        "engines": ["qwen_hybrid", "qwen_custom_voice"],
        "qwen_tts": version,
        "verified_on": list(SUPPORTED_QWEN_TTS_VERSIONS),
        "supported": version is None or version in SUPPORTED_QWEN_TTS_VERSIONS,
        "codebooks": expression_service.CODEBOOKS,
        "frame_hz": expression_service.FRAME_HZ,
    }


@router.get("/expression/assets")
async def list_expression_assets():
    """Assets by register, plus what the engine supports."""
    return {"assets": expression_service.list_assets(), "status": _status()}


@router.post("/expression/assets")
async def create_expression_asset(data: ExpressionAssetCreate):
    try:
        return expression_service.asset_from_generation(
            data.generation_id, register=data.register, start_s=data.start_s, end_s=data.end_s, kind=data.kind,
            label=data.label, text=data.text, language=data.language, gender=data.gender,
            voice_profile_id=data.voice_profile_id, voice_name=data.voice_name, heard=data.heard,
        )
    except expression_service.ExpressionError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error


@router.delete("/expression/assets/{asset_id}")
async def delete_expression_asset(asset_id: str):
    try:
        expression_service.get_asset(asset_id)
        expression_service.delete_asset(asset_id)
    except expression_service.ExpressionError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error
    return {"deleted": asset_id}


@router.get("/expression/codes/{generation_id}")
async def expression_codes_info(generation_id: str):
    """Whether a take kept its codes (it can then be a performance for another voice)."""
    try:
        kept = expression_service.has_codes(generation_id)
        frames = int(expression_service.load_codes(generation_id).shape[0]) if kept else 0
    except expression_service.ExpressionError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from error
    return {"generation_id": generation_id, "kept": kept, "frames": frames, "seconds": round(frames / expression_service.FRAME_HZ, 2)}
