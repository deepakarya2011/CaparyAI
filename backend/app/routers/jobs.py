"""SSE progress and job cancellation endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.services.jobs import job_manager

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.get("/{job_id}")
def get_job_status(job_id: str):
    rec = job_manager.get(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Job not found")
    return rec.to_event_dict()


@router.get("/{job_id}/events")
def stream_job_events(job_id: str):
    if not job_manager.get(job_id):
        raise HTTPException(status_code=404, detail="Job not found")
    return StreamingResponse(job_manager.iter_sse(job_id), media_type="text/event-stream")


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str):
    rec = job_manager.cancel(job_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Job not found")
    return rec.to_event_dict()
