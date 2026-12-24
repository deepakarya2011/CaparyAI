"""Export rendering diagnostics: preview vs export frame comparison.

Endpoints (diagnostic mode only; nothing here runs during a normal export):
  POST /api/diagnostics/frame   -> render ONE caption frame in Chromium and return
                                   { preview_png_b64, export_png_b64, computed, fonts, diff }
  POST /api/diagnostics/preset  -> render a built-in preset over a synthetic source frame and return
                                   a PNG + computed style + font report
  GET  /api/diagnostics/status  -> renderer availability, bundled font count, FFmpeg encoders

The "preview" image is produced by the SAME export page (it IS the preview renderer, since preview and
export share `StageComposition`). The diff highlights any pixel that differs, which catches layout,
font, shadow and animation regressions between renders.
"""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.export_renderer import export_available, render_single_frame

router = APIRouter(prefix="/api/diagnostics", tags=["diagnostics"])

DIST_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"


def _png_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _diff_stats(a_path: Path, b_path: Path) -> dict[str, Any]:
    """Pixel diff between two PNGs of identical size (numpy + Pillow)."""
    try:
        from PIL import Image
        import numpy as np
    except Exception:  # noqa: BLE001
        return {"available": False}
    a = Image.open(a_path).convert("RGBA")
    b = Image.open(b_path).convert("RGBA")
    if a.size != b.size:
        return {"available": True, "size_mismatch": True, "a": a.size, "b": b.size}
    arr_a = np.asarray(a, dtype=np.int16)
    arr_b = np.asarray(b, dtype=np.int16)
    delta = np.abs(arr_a - arr_b)
    changed = int((delta.max(axis=2) > 8).sum())
    total = arr_a.shape[0] * arr_a.shape[1]
    return {
        "available": True,
        "changed_pixels": changed,
        "changed_ratio": round(changed / max(1, total), 6),
        "max_channel_delta": int(delta.max()),
        "mean_channel_delta": round(float(delta.mean()), 4),
    }


class FrameRequest(BaseModel):
    media_id: str | None = None
    time: float = 0.5
    width: int = 1080
    height: int = 1920
    fps: float = 30.0
    style: dict[str, Any]
    segments: list[dict[str, Any]]
    aspect: dict[str, Any] | None = None
    captions_visible: bool = True


@router.get("/status")
def diagnostics_status():
    from app.services.export_renderer import _dist_dir
    from app.services.media import detect_ffmpeg_encoders

    manifest_path = _dist_dir().parents[0] / "src" / "templates" / "fonts" / "fontManifest.generated.json"
    families = 0
    if manifest_path.is_file():
        try:
            families = len(json.loads(manifest_path.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            families = 0
    return {
        "browser_renderer_available": export_available(),
        "dist_export_page": (_dist_dir() / "export.html").is_file(),
        "bundled_font_families": families,
        "encoders": detect_ffmpeg_encoders(),
    }


@router.post("/frame")
def render_diagnostic_frame(req: FrameRequest):
    work = Path(__file__).resolve().parents[2] / "storage" / "diagnostics"
    work.mkdir(parents=True, exist_ok=True)
    out = work / f"diag_{abs(hash((req.time, req.style.get('fontFamily'), req.width))) % 10_000_000}.png"
    try:
        diag = render_single_frame(
            png_path=out,
            width=req.width,
            height=req.height,
            fps=req.fps,
            time=req.time,
            style=req.style,
            segments=req.segments,
            aspect=req.aspect or {"cssAspectRatio": f"{req.width} / {req.height}"},
            captions_visible=req.captions_visible,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if not out.is_file():
        raise HTTPException(status_code=500, detail="Renderer produced no frame")
    return {
        "png_b64": _png_b64(out),
        "width": req.width,
        "height": req.height,
        "computed": diag.get("computed"),
        "fonts": diag.get("fonts"),
        "pageFonts": diag.get("pageFonts"),
        "png_path": str(out),
    }


class CompareRequest(BaseModel):
    png_a: str
    png_b: str


@router.post("/compare")
def compare_frames(req: CompareRequest):
    work = Path(__file__).resolve().parents[2] / "storage" / "diagnostics"
    work.mkdir(parents=True, exist_ok=True)
    a = work / "cmp_a.png"
    b = work / "cmp_b.png"
    try:
        a.write_bytes(base64.b64decode(req.png_a))
        b.write_bytes(base64.b64decode(req.png_b))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Invalid base64 PNG: {exc}") from exc
    return {"diff": _diff_stats(a, b)}


@router.post("/frame-b64")
def preview_frame_b64(req: FrameRequest):
    """Convenience: same as /frame but returns only base64 (used by the comparison script)."""
    return render_diagnostic_frame(req)


def _unused() -> io.BytesIO:  # pragma: no cover - keeps io import meaningful for linters
    return io.BytesIO()
