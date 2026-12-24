"""Subtitle parsing, subtitle export, and FFmpeg video rendering endpoints."""
from __future__ import annotations

import threading
import uuid
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from app.config import EXPORTS_DIR, ensure_storage_dirs
from app.routers.media import resolve_media_path
from app.services.export_renderer import FontVerificationError, export_available
from app.services.jobs import JobRecord, job_manager
from app.services.media import render_burned_video, render_caption_export, validate_export_options
from app.services.subtitles import parse_srt_or_vtt, to_ass, to_srt, to_txt, to_vtt

router = APIRouter(prefix="/api/export", tags=["export"])

# Serialize heavy Chromium + NVENC exports on 6GB VRAM GPUs so concurrent jobs never exhaust VRAM
_EXPORT_RENDER_LOCK = threading.Lock()

MIME_BY_CONTAINER = {
    "mp4": "video/mp4",
    "mkv": "video/x-matroska",
    "mov": "video/quicktime",
    "webm": "video/webm",
}


class SubtitleExportRequest(BaseModel):
    format: str = "srt"
    segments: list[dict[str, Any]]
    style: dict[str, Any] | None = None


class VideoExportRequest(BaseModel):
    media_id: str
    project_id: str | None = None
    segments: list[dict[str, Any]]
    style: dict[str, Any] | None = None
    aspect_ratio: str = "original"
    container: str = "mp4"
    video_codec: str = "h264"
    audio_codec: str = "aac"
    resolution: str = "original"
    fps: str = "original"
    crf: int = 20
    video_bitrate: str | None = None
    audio_bitrate: str = "192k"
    hw_accel: str = "auto"
    media_edits: dict[str, Any] | None = None
    # "browser" (default, full visual fidelity) | "ass" (legacy libass fallback)
    render_mode: str = "auto"
    # "auto" | "fast" | "balanced" | "quality" — encoder presets + pipeline concurrency
    performance: str = "auto"
    # Bounded caption-frame queue depth (producer/consumer back-pressure).
    queue_depth: int = 2
    diagnose: bool = False


def _render_video(req: VideoExportRequest, media_path, out_path, *, progress_cb=None, stage_cb=None, cancel_event=None, proc_cb=None):
    """Render with the browser caption engine when available; fall back to ASS only if unavailable."""
    mode = (req.render_mode or "auto").lower()
    use_browser = mode == "browser" or (mode == "auto" and export_available())
    cfg = _export_cfg(req)
    if use_browser:
        return render_caption_export(
            media_path=media_path,
            output_path=out_path,
            segments=req.segments,
            style=req.style,
            aspect_ratio=req.aspect_ratio,
            export_cfg=cfg,
            media_edits=req.media_edits,
            progress_cb=progress_cb,
            stage_cb=stage_cb,
            cancel_event=cancel_event,
            proc_cb=proc_cb,
            diagnose=req.diagnose,
        )
    return render_burned_video(
        media_path=media_path,
        output_path=out_path,
        segments=req.segments,
        style=req.style,
        aspect_ratio=req.aspect_ratio,
        export_cfg=cfg,
        media_edits=req.media_edits,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
        proc_cb=proc_cb,
    )


@router.get("/performance/capabilities")
def export_performance_capabilities(refresh: bool = False, width: int | None = None, height: int | None = None):
    """Verified encoder/decoder capability report for the export settings UI.

    Every entry here is the result of a REAL test encode/decode on this machine — never a claim based
    on the presence of an NVIDIA GPU or an `*_nvenc` string in `ffmpeg -encoders`.
    """
    from app.services.encoders import cuda_composite_available
    from app.services.perf import (available_export_encoders, clear_capability_cache,
                                   gpu_info, probe_ffmpeg_capabilities)

    if refresh:
        clear_capability_cache()
    caps = probe_ffmpeg_capabilities()
    encoders = available_export_encoders()
    from app.config import UPLOADS_DIR

    try:
        media_sample = max(
            (p for p in UPLOADS_DIR.iterdir() if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}),
            key=lambda p: p.stat().st_mtime_ns,
        )
    except (OSError, ValueError):
        media_sample = None
    device_ok, device_reason = cuda_composite_available(
        media_sample, width=width or 1280, height=height or 720,
    )
    return {
        "gpu": gpu_info(),
        "ffmpeg": caps.to_dict(),
        "encoders": encoders,
        "hardware_composite": {"available": device_ok, "reason": device_reason},
        "profiles": ["fast", "balanced", "quality"],
        "auto_profile": "balanced",
    }


@router.post("/performance/benchmark")
def export_performance_benchmark(media_id: str, seconds: float = 4.0, width: int = 2160, height: int = 3840):
    """Run a real short decode benchmark of this media and report the decoder that would be used."""
    from app.services.encoders import choose_decode_strategy, resolve_encoder
    from app.services.perf import benchmark_decoders

    path = resolve_media_path(media_id)
    from app.services.media import probe_media

    meta = probe_media(path)
    enc = resolve_encoder("h264", hw_accel="auto", quality_profile="balanced", width=width, height=height)
    dec = choose_decode_strategy(path, meta.get("video_codec"), "auto", enc, width, height)
    bench = benchmark_decoders(path, sample_seconds=max(1.0, min(10.0, seconds)),
                              video_codec=meta.get("video_codec"), target_w=width, target_h=height)
    return {"source": {k: meta.get(k) for k in ("width", "height", "fps", "video_codec")},
            "encoder": enc.to_dict(), "decoder_selected": dec.to_dict(), "decode_benchmark": bench}


@router.post("/subtitles")
def export_subtitles(req: SubtitleExportRequest):
    fmt = req.format.lower().strip()
    if fmt == "srt":
        content, media_type = to_srt(req.segments), "application/x-subrip"
    elif fmt == "vtt":
        content, media_type = to_vtt(req.segments), "text/vtt"
    elif fmt == "txt":
        content, media_type = to_txt(req.segments), "text/plain"
    elif fmt == "ass":
        content, media_type = to_ass(req.segments, style=req.style), "text/plain"
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported subtitle format: {fmt}")
    return PlainTextResponse(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="caparyai-captions.{fmt}"'},
    )


@router.post("/parse-subtitles")
async def import_subtitles(file: UploadFile = File(...)):
    raw = (await file.read()).decode("utf-8", errors="replace")
    segments = parse_srt_or_vtt(raw)
    if not segments:
        raise HTTPException(status_code=400, detail="No valid subtitle cues found in file.")
    return {"segments": segments}


def _export_cfg(req: VideoExportRequest) -> dict[str, Any]:
    return {
        "container": req.container.lower().strip(),
        "video_codec": req.video_codec.lower().strip(),
        "audio_codec": req.audio_codec.lower().strip(),
        "resolution": req.resolution,
        "fps": str(req.fps),
        "crf": req.crf,
        "video_bitrate": req.video_bitrate,
        "audio_bitrate": req.audio_bitrate,
        "hw_accel": req.hw_accel,
        "performance": req.performance,
    }


@router.post("/video")
def export_video(req: VideoExportRequest):
    ensure_storage_dirs()
    media_path = resolve_media_path(req.media_id)
    cfg = _export_cfg(req)
    try:
        validate_export_options(cfg["container"], cfg["video_codec"], cfg["audio_codec"], cfg["resolution"], cfg["fps"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ext = cfg["container"]
    out_path = EXPORTS_DIR / f"caparyai-{uuid.uuid4().hex[:8]}.{ext}"
    try:
        _render_video(req, media_path, out_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Video export failed: {exc}") from exc

    return FileResponse(
        out_path,
        media_type=MIME_BY_CONTAINER.get(ext, "application/octet-stream"),
        filename=out_path.name,
    )


@router.post("/video/start")
def start_video_export(req: VideoExportRequest):
    ensure_storage_dirs()
    media_path = resolve_media_path(req.media_id)
    cfg = _export_cfg(req)
    try:
        validate_export_options(cfg["container"], cfg["video_codec"], cfg["audio_codec"], cfg["resolution"], cfg["fps"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ext = cfg["container"]
    out_path = EXPORTS_DIR / f"caparyai-{uuid.uuid4().hex[:8]}.{ext}"

    def _run(job: JobRecord):
        job.temp_paths.append(out_path)
        job.temp_paths.append(out_path.with_suffix(".ass"))

        def _on_stage(st: str, s_frac: float, overall: float, m: str, cur_f: int = 0, tot_f: int = 0, enc_fps: float = 0.0,
                      *, rend_fps: float = 0.0, init_s: float = 0.0, frame_done: bool = False) -> None:
            job_manager.update(
                job,
                status=st,
                stage=st,
                stage_progress=s_frac,
                progress=overall,
                current_frame=cur_f,
                total_frames=tot_f,
                rendering_fps=rend_fps,
                encoding_fps=enc_fps,
                init_duration_s=init_s,
                frame_completed=frame_done,
                message=m,
            )

        if not _EXPORT_RENDER_LOCK.acquire(timeout=0.1):
            job_manager.update(job, status="queued", stage="queued", progress=0.01, message="Waiting for previous render to finish...")
            _EXPORT_RENDER_LOCK.acquire()
        try:
            _render_video(
                req,
                media_path,
                out_path,
                progress_cb=lambda p, m: job_manager.update(job, progress=p, message=m),
                stage_cb=_on_stage,
                cancel_event=job.cancel_event,
                proc_cb=lambda proc: setattr(job, "active_proc", proc),
            )
        finally:
            _EXPORT_RENDER_LOCK.release()
        if out_path in job.temp_paths:
            job.temp_paths.remove(out_path)
        size_bytes = out_path.stat().st_size
        download_url = f"/api/export/video/download/{job.job_id}"
        if req.project_id:
            try:
                from app.services.projects import project_store

                project_store.record_export(
                    req.project_id,
                    {
                        "filename": out_path.name,
                        "download_url": download_url,
                        "resolution": cfg["resolution"],
                        "fps": cfg["fps"],
                        "container": ext,
                        "size_bytes": size_bytes,
                        "status": "Completed",
                    },
                )
            except Exception:
                pass
        return {
            "filename": out_path.name,
            "container": ext,
            "download_url": download_url,
            "size_bytes": size_bytes,
        }

    try:
        rec = job_manager.start_job("export", req.media_id, _run)
        return {"job_id": rec.job_id}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/video/download/{job_id}")
def download_exported_video(job_id: str):
    rec = job_manager.get(job_id)
    if not rec or rec.status != "completed" or not rec.result:
        raise HTTPException(status_code=404, detail="Exported video not ready")
    file_path = (EXPORTS_DIR / str(rec.result["filename"])).resolve()
    if file_path.parent != EXPORTS_DIR.resolve() or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Exported file missing")
    ext = str(rec.result.get("container", file_path.suffix.lstrip(".")))
    return FileResponse(
        file_path,
        media_type=MIME_BY_CONTAINER.get(ext, "application/octet-stream"),
        filename=file_path.name,
    )
