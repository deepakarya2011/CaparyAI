"""Main FastAPI application entry point for CaparyAI."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import ensure_storage_dirs, load_env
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
