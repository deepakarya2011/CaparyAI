"""Configuration loader for CaparyAI backend."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _env_path(var: str, default: Path) -> Path:
    val = os.environ.get(var, "").strip()
    return Path(val).expanduser().resolve() if val else default


STORAGE_DIR = _env_path("CAPARY_STORAGE_DIR", BACKEND_ROOT / "storage")
UPLOADS_DIR = STORAGE_DIR / "uploads"
EXPORTS_DIR = STORAGE_DIR / "exports"
DATA_DIR = _env_path("CAPARY_DATA_DIR", PROJECT_ROOT / "data")
PROJECTS_DIR = DATA_DIR / "projects"
PROJECTS_DB_PATH = DATA_DIR / "projects.db"
ENV_PATH = _env_path("CAPARY_ENV_PATH", PROJECT_ROOT / ".env")
FRONTEND_DIST_DIR = _env_path("CAPARY_FRONTEND_DIST", PROJECT_ROOT / "frontend" / "dist")

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


def ensure_storage_dirs() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)


def load_env() -> None:
    candidates = [ENV_PATH, PROJECT_ROOT / ".env", BACKEND_ROOT / ".env"]
    seen: set[Path] = set()
    for candidate in candidates:
        if candidate in seen or not candidate.is_file():
            continue
        seen.add(candidate)
        try:
            for line in candidate.read_text(encoding="utf-8").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and value:
                    os.environ.setdefault(key, value)
        except OSError:
            continue


def get_gemini_api_key() -> str:
    load_env()
    return os.environ.get("GEMINI_API_KEY", "").strip()


def get_gemini_model() -> str:
    load_env()
    return os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
