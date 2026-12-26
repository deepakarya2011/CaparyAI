"""Main FastAPI application entry point for CaparyAI."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIST_DIR, ensure_storage_dirs, load_env
from app.routers import asr, diagnostics, export, hinglish, jobs, media, projects, system

load_env()
ensure_storage_dirs()

app = FastAPI(title="CaparyAI API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(system.router)
app.include_router(media.router)
app.include_router(asr.router)
app.include_router(hinglish.router)
app.include_router(export.router)
app.include_router(jobs.router)
app.include_router(diagnostics.router)
app.include_router(projects.router)


def _mount_frontend_if_enabled() -> None:
    if os.environ.get("CAPARY_SERVE_FRONTEND", "").strip() not in ("1", "true", "yes"):
        return
    dist = Path(FRONTEND_DIST_DIR)
    if not (dist / "index.html").is_file():
        return
    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        if full_path.startswith("api/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (dist / full_path).resolve()
            if dist.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(str(candidate))
        return FileResponse(str(dist / "index.html"))


_mount_frontend_if_enabled()
