"""Speech-to-text transcription endpoint."""
from __future__ import annotations

import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.routers.media import resolve_media_path
from app.services.asr import repair_pcm, transcribe_pcm
from app.services.hinglish import HinglishError, convert_segments_to_hinglish
from app.services.jobs import JobRecord, job_manager
from app.services.media import extract_pcm_16k_mono

router = APIRouter(prefix="/api/asr", tags=["asr"])

_PCM_CACHE_LOCK = threading.Lock()
_PCM_CACHE: dict[str, Any] = {"key": None, "pcm": None}


def _get_or_extract_pcm(media_id: str, media_path: Path, job: JobRecord | None = None):
    st = media_path.stat()
    key = (media_id, st.st_mtime_ns, st.st_size)
    with _PCM_CACHE_LOCK:
        if _PCM_CACHE["key"] == key and _PCM_CACHE["pcm"] is not None:
            return _PCM_CACHE["pcm"], True

    def _set_proc(p: Any) -> None:
        if job is not None:
            job.active_proc = p

    with tempfile.TemporaryDirectory(prefix="capary2_pcm_") as tmp:
        pcm, _ = extract_pcm_16k_mono(
            media_path,
            Path(tmp),
            cancel_event=job.cancel_event if job else None,
            proc_cb=_set_proc if job else None,
        )
    if pcm.nbytes <= 150 * 1024 * 1024:
        with _PCM_CACHE_LOCK:
            _PCM_CACHE["key"] = key
            _PCM_CACHE["pcm"] = pcm
    return pcm, False


class TranscribeRequest(BaseModel):
    media_id: str
    language: str | None = None
    model: str | None = None
    vad: bool = True


def _execute_asr(req: TranscribeRequest, job: JobRecord | None = None, is_repair: bool = False) -> dict:
    media_path = resolve_media_path(req.media_id)
    if job:
        job_manager.update(
            job,
            status="extracting_audio",
            stage="extracting_audio",
            progress=0.08,
            message="Extracting 16 kHz mono audio via FFmpeg...",
            last_operation="extracting_audio",
        )
    t_ext0 = time.perf_counter()
    try:
        pcm, cached_pcm = _get_or_extract_pcm(req.media_id, media_path, job=job)
        if cached_pcm and job:
            job_manager.update(
                job,
                status="extracting_audio",
                stage="extracting_audio",
                progress=0.14,
                message="Using cached 16 kHz audio...",
                last_operation="cached_audio",
            )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Audio extraction failed: {exc}") from exc
    extract_s = round(time.perf_counter() - t_ext0, 3)

    fn = repair_pcm if is_repair else transcribe_pcm
    result = fn(
        pcm=pcm,
        language=req.language,
        requested_model=req.model,
        vad_enabled=req.vad,
        progress_cb=(lambda p, m: job_manager.update(job, progress=p, message=m)) if job else None,
        stage_cb=(lambda st, p, m: job_manager.update(job, status=st, stage=st, progress=p, message=m)) if job else None,
        telemetry_cb=(lambda **kw: job_manager.update(job, **kw)) if job else None,
        cancel_event=job.cancel_event if job else None,
    )

    hinglish_warning: str | None = None
    hinglish_s = 0.0
    if req.language and req.language.strip().lower() == "hinglish" and result["segments"]:
        if job:
            job_manager.update(
                job,
                status="converting",
                stage="converting",
                progress=0.96,
                message="Converting Hindi captions to Roman Hinglish...",
                last_operation="hinglish_start",
            )
        t_hg0 = time.perf_counter()
        try:
            result["segments"] = convert_segments_to_hinglish(
                result["segments"],
                cancel_event=job.cancel_event if job else None,
                progress_cb=(
                    lambda done, total: job_manager.update(
                        job,
                        status="converting",
                        stage="converting",
                        progress=0.96 + 0.02 * (done / max(1, total)),
                        message=f"Converting Hindi captions to Roman Hinglish (batch {done}/{total})...",
                        last_operation=f"hinglish_batch_{done}_{total}",
                    )
                ) if job else None,
            )
        except HinglishError as exc:
            hinglish_warning = str(exc)
        hinglish_s = round(time.perf_counter() - t_hg0, 3)

    if job:
        job_manager.update(
            job,
            status="saving",
            stage="saving",
            progress=0.99,
            message="Saving transcript...",
            last_operation="saving",
        )
    if isinstance(result.get("diagnostics"), dict):
        result["diagnostics"]["audio_extract_seconds"] = extract_s
        result["diagnostics"]["audio_cached"] = cached_pcm
        result["diagnostics"]["hinglish_seconds"] = hinglish_s

    result["hinglish_warning"] = hinglish_warning
    result["repaired"] = is_repair
    return result


@router.post("/transcribe")
def transcribe_media(req: TranscribeRequest):
    return _execute_asr(req)


@router.post("/start")
def start_asr_job(req: TranscribeRequest):
    resolve_media_path(req.media_id)
    try:
        rec = job_manager.start_job("asr", req.media_id, lambda job: _execute_asr(req, job))
        return {"job_id": rec.job_id}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/repair")
def repair_media_transcript(req: TranscribeRequest):
    return _execute_asr(req, is_repair=True)


@router.post("/repair/start")
def start_repair_asr_job(req: TranscribeRequest):
    resolve_media_path(req.media_id)
    try:
        rec = job_manager.start_job("asr_repair", req.media_id, lambda job: _execute_asr(req, job, is_repair=True))
        return {"job_id": rec.job_id}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
