"""Media upload, probing, and streaming endpoints."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import UPLOADS_DIR, ensure_storage_dirs
from app.services import proxies as proxy_service
from app.services.media import get_or_create_preview_proxy, probe_media

router = APIRouter(prefix="/api/media", tags=["media"])

ALLOWED_EXTS = {".mp4", ".webm", ".mov", ".m4v", ".mkv"}
MAX_UPLOAD_BYTES = 500 * 1024 * 1024  # 500 MB


def resolve_media_path(media_id: str) -> Path:
    if not media_id.replace("-", "").isalnum():
        raise HTTPException(status_code=400, detail="Invalid media_id")
    matches = list(UPLOADS_DIR.glob(f"{media_id}.*"))
    if not matches:
        raise HTTPException(status_code=404, detail="Media file not found")
    resolved = matches[0].resolve()
    if resolved.parent != UPLOADS_DIR.resolve():
        raise HTTPException(status_code=403, detail="Forbidden media path")
    return resolved


@router.post("/upload")
async def upload_media(file: UploadFile = File(...)):
    ensure_storage_dirs()
    orig_name = file.filename or "video.mp4"
    ext = Path(orig_name).suffix.lower() or ".mp4"
    if ext not in ALLOWED_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported video format: {ext}")

    media_id = uuid.uuid4().hex[:12]
    dest = UPLOADS_DIR / f"{media_id}{ext}"
    total_bytes = 0
    with dest.open("wb") as out_f:
        while chunk := await file.read(1024 * 1024):
            total_bytes += len(chunk)
            if total_bytes > MAX_UPLOAD_BYTES:
                out_f.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="Uploaded video exceeds 500 MB limit")
            out_f.write(chunk)
    if total_bytes == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    try:
        meta = probe_media(dest)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=f"Could not read media file: {exc}") from exc

    # Proxy DECISION is metadata-only (no transcode in the request path); generation starts in the
    # background worker right away so the editor has a proxy before the user presses play.
    status = proxy_service.lookup_proxy(media_id, dest, "auto")
    if status["tier"] != "original" and not status["ready"]:
        proxy_service.proxy_manager.ensure(media_id, dest, "auto")
    from app.services.perf import prewarm_capabilities

    prewarm_capabilities(dest, meta.get("video_codec"))

    return {
        "media_id": media_id,
        "filename": orig_name,
        "stream_url": f"/api/media/{media_id}",
        "preview_url": f"/api/media/{media_id}/preview?quality=auto",
        "proxy": status,
        **meta,
    }


@router.get("/{media_id}/preview")
def stream_preview_proxy(media_id: str, quality: str = "auto", wait: bool = True):
    """Serve the editing proxy for the requested quality tier (proxy-first).

    A high-resolution source is served as its cached proxy (720p/540p) and the proxy is generated on
    first use. `wait=False` returns 202 + `X-Proxy-Status: generating` immediately (used by the UI
    when it wants to poll); the default waits for the transcode so a plain <video src> always works.
    The ORIGINAL media is never decoded for preview when a proxy is available.
    """
    path = resolve_media_path(media_id)
    status = proxy_service.lookup_proxy(media_id, path, quality)
    if status["tier"] == "original":
        return FileResponse(path, filename=path.name, headers={"X-Preview-Quality": "original"})
    if not status["ready"]:
        started = proxy_service.proxy_manager.ensure(media_id, path, quality)
        if not wait:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=202,
                content={"status": "generating", "tier": status["tier"], "plan": status["plan"],
                         "job": started.get("job")},
                headers={"X-Preview-Quality": status["tier"], "X-Proxy-Status": "generating"},
            )
        status = proxy_service.generate_proxy_blocking(path, media_id, quality)
        if not status.get("ready"):
            raise HTTPException(status_code=500, detail="Proxy generation failed; original left untouched")
    proxy_path = Path(status["path"])
    return FileResponse(
        proxy_path,
        filename=proxy_path.name,
        headers={"X-Preview-Quality": status["tier"], "X-Proxy-Status": "ready"},
    )


@router.get("/{media_id}/proxy")
def proxy_status(media_id: str, quality: str = "auto"):
    """Current proxy state for a media item: tier, path, ready flag, generation progress."""
    path = resolve_media_path(media_id)
    status = proxy_service.lookup_proxy(media_id, path, quality)
    job = None
    if status["tier"] != "original":
        job = proxy_service.proxy_manager.ensure(media_id, path, quality).get("job") or status.get("generation")
    return {
        "tier": status["tier"],
        "ready": status["ready"],
        "plan": status["plan"],
        "job": job,
        "preview_url": f"/api/media/{media_id}/preview?quality={quality}",
        "active_media": "original" if status["tier"] == "original" else "proxy",
    }


@router.post("/{media_id}/proxy")
def generate_proxy(media_id: str, force: bool = False, quality: str = "auto"):
    """Start (or restart) proxy generation in the background worker."""
    path = resolve_media_path(media_id)
    status = proxy_service.lookup_proxy(media_id, path, quality)
    if status["tier"] == "original":
        return {"status": "not_needed", **status}
    if force:
        proxy_service.cleanup_stale_proxies(media_ids=[media_id])
    result = proxy_service.proxy_manager.ensure(media_id, path, quality)
    return {"status": "ready" if result.get("ready") else "generating", "tier": status["tier"],
            "job": result.get("job"), "ready": result.get("ready", False)}


@router.post("/{media_id}/proxy/cancel")
def cancel_proxy(media_id: str, quality: str = "auto"):
    path = resolve_media_path(media_id)
    snap = proxy_service.proxy_manager.cancel(media_id, path, quality)
    return {"cancelled": bool(snap), "job": snap}


@router.get("/proxies/status")
def proxies_status():
    return proxy_service.proxies_summary()


@router.post("/proxies/cleanup")
def proxies_cleanup(all: bool = False):
    return proxy_service.cleanup_stale_proxies(remove_all=all)


@router.get("/{media_id}")
def stream_media(media_id: str):
    path = resolve_media_path(media_id)
    return FileResponse(path, filename=path.name)
