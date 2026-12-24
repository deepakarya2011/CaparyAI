"""Saved Projects & Project Library REST endpoints."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.routers.media import resolve_media_path
from app.services.projects import ProjectError, project_store
from app.services.subtitles import parse_srt_or_vtt

router = APIRouter(prefix="/api/projects", tags=["projects"])


class CreateProjectRequest(BaseModel):
    name: str | None = None
    media_id: str | None = None
    original_filename: str | None = None
    duration: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_codec: str | None = None
    audio_codec: str | None = None
    aspect_ratio: str = "original"
    detected_aspect_ratio: str | None = None
    orientation: str | None = None
    language: str = "auto"
    detected_language: str | None = None
    vad_enabled: bool = True
    word_group_mode: str = "auto"
    selected_template_id: str | None = None
    caption_style: dict[str, Any] | None = None
    user_overrides: dict[str, Any] | None = None
    media_edits: dict[str, Any] | None = None
    captions_visible: bool = True
    segments: list[dict[str, Any]] = []
    raw_segments: list[dict[str, Any]] | None = None
    diagnostics: dict[str, Any] | None = None
    coverage: dict[str, Any] | None = None
    validation_warnings: list[str] = []
    status: str = "Saved"


class SaveProjectRequest(BaseModel):
    name: str | None = None
    language: str | None = None
    detected_language: str | None = None
    vad_enabled: bool | None = None
    word_group_mode: str | None = None
    selected_template_id: str | None = None
    caption_style: dict[str, Any] | None = None
    user_overrides: dict[str, Any] | None = None
    media_edits: dict[str, Any] | None = None
    aspect_ratio: str | None = None
    captions_visible: bool | None = None
    segments: list[dict[str, Any]] | None = None
    raw_segments: list[dict[str, Any]] | None = None
    diagnostics: dict[str, Any] | None = None
    coverage: dict[str, Any] | None = None
    validation_warnings: list[str] | None = None
    status: str | None = None
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None


class RenameProjectRequest(BaseModel):
    name: str


class ExportRecordRequest(BaseModel):
    filename: str
    download_url: str = ""
    resolution: str = "original"
    fps: str = "original"
    container: str = "mp4"
    size_bytes: int = 0
    status: str = "Completed"


def _handle_project_err(exc: ProjectError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/storage")
def get_projects_storage():
    return project_store.get_storage_info()


@router.get("")
def list_projects(q: str = Query(default=""), sort: str = Query(default="recent")):
    items = project_store.list_projects(query=q, sort=sort)
    storage = project_store.get_storage_info()
    return {"projects": items, "storage": storage}


@router.post("")
def create_project(req: CreateProjectRequest):
    source_path: Path | None = None
    if req.media_id:
        try:
            source_path = resolve_media_path(req.media_id)
        except HTTPException:
            source_path = None
    try:
        return project_store.create_project(req.model_dump(), source_path=source_path)
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.get("/{project_id}")
def get_project(project_id: str):
    try:
        return project_store.get_project(project_id)
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.put("/{project_id}")
def save_project(project_id: str, req: SaveProjectRequest):
    try:
        return project_store.save_project(project_id, req.model_dump(exclude_unset=True))
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.patch("/{project_id}")
def patch_project(project_id: str, req: RenameProjectRequest):
    try:
        return project_store.rename_project(project_id, req.name)
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.post("/{project_id}/duplicate")
def duplicate_project(project_id: str):
    try:
        return project_store.duplicate_project(project_id)
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.delete("/{project_id}")
def delete_project(project_id: str):
    try:
        return project_store.delete_project(project_id)
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.post("/{project_id}/import-srt")
async def import_project_srt(project_id: str, file: UploadFile = File(...)):
    name = (file.filename or "subtitles.srt").lower()
    if not name.endswith(".srt"):
        raise HTTPException(status_code=400, detail="Only .srt subtitle files are supported")
    raw_bytes = await file.read(10 * 1024 * 1024)
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="SRT file is empty")
    text = raw_bytes.decode("utf-8", errors="replace")
    if "-->" not in text:
        raise HTTPException(status_code=400, detail="Malformed SRT file: missing timestamp markers (-->)")
    try:
        segments = parse_srt_or_vtt(text)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid SRT format: {exc}") from exc
    if not segments:
        raise HTTPException(status_code=400, detail="No valid subtitle segments found in SRT file")
    try:
        updated = project_store.replace_with_srt(project_id, segments, text)
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc
    return {"project": updated, "imported_count": len(segments)}


@router.get("/{project_id}/export-srt")
def export_project_srt(project_id: str):
    try:
        srt_path = project_store.get_srt_path(project_id)
        return FileResponse(srt_path, media_type="application/x-subrip", filename=f"{project_id}.srt")
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.get("/{project_id}/thumbnail")
def get_project_thumbnail(project_id: str):
    try:
        thumb_path = project_store.get_or_generate_thumbnail(project_id, force=False)
        return FileResponse(thumb_path, media_type="image/jpeg", filename="thumbnail.jpg")
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.post("/{project_id}/thumbnail")
def regenerate_project_thumbnail(project_id: str):
    try:
        thumb_path = project_store.get_or_generate_thumbnail(project_id, force=True)
        return {"ok": True, "thumbnail_url": f"/api/projects/{project_id}/thumbnail", "size_bytes": thumb_path.stat().st_size}
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.get("/{project_id}/exports")
def list_project_exports(project_id: str):
    try:
        return {"exports": project_store.list_exports(project_id)}
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc


@router.post("/{project_id}/exports")
def record_project_export(project_id: str, req: ExportRecordRequest):
    try:
        return project_store.record_export(project_id, req.model_dump())
    except ProjectError as exc:
        raise _handle_project_err(exc) from exc
