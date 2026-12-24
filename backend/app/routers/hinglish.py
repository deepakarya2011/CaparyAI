"""Hindi to Roman Hinglish conversion endpoint."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.hinglish import HinglishError, convert_segments_to_hinglish

router = APIRouter(prefix="/api/hinglish", tags=["hinglish"])


class ConvertRequest(BaseModel):
    segments: list[dict[str, Any]]


@router.post("/convert")
def convert_to_hinglish(req: ConvertRequest):
    if not req.segments:
        raise HTTPException(status_code=400, detail="segments cannot be empty")
    try:
        converted = convert_segments_to_hinglish(req.segments)
        return {"segments": converted}
    except HinglishError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)}) from exc
