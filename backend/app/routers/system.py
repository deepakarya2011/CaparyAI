"""System health, hardware profile, and API key status endpoints."""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.config import ENV_PATH, get_gemini_api_key, get_gemini_model
from app.services.hardware import detect_hardware
from app.services.media import detect_ffmpeg_encoders, find_binary
from app.services.video_capabilities import detect_video_capabilities

router = APIRouter(prefix="/api/system", tags=["system"])


class GeminiKeyPayload(BaseModel):
    api_key: str
    model: str | None = None
    validate_key: bool = True


@router.get("/health")
def system_health():
    """Lightweight readiness probe used by the desktop shell during startup."""
    return {"status": "ok", "version": "2.0.0"}


@router.get("/models")
def model_cache_status():
    """Report which Faster-Whisper models are cached locally in HuggingFace hub."""
    from pathlib import Path

    hf_home = Path(os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface")))
    hub_dir = hf_home / "hub"
    known_models = [
        ("large-v3-turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo"),
        ("large-v3", "Systran/faster-whisper-large-v3"),
        ("medium", "Systran/faster-whisper-medium"),
        ("small", "Systran/faster-whisper-small"),
        ("tiny", "Systran/faster-whisper-tiny"),
    ]
    cached: dict[str, dict] = {}
    for short_name, repo_id in known_models:
        folder = hub_dir / f"models--{repo_id.replace('/', '--')}"
        exists = folder.is_dir() and any(folder.rglob("model.bin"))
        size_mb = 0.0
        if folder.is_dir():
            try:
                size_mb = round(sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / (1024 * 1024), 1)
            except OSError:
                pass
        cached[short_name] = {"repo_id": repo_id, "cached": exists, "size_mb": size_mb}
    return {"hf_hub_dir": str(hub_dir), "models": cached}


@router.get("/status")
def system_status():
    profile = detect_hardware()
    ffmpeg_ok = True
    try:
        find_binary("ffmpeg")
        find_binary("ffprobe")
    except FileNotFoundError:
        ffmpeg_ok = False

    return {
        "status": "ok",
        "version": "2.0.0",
        "hardware": profile.to_dict(),
        "ffmpeg_available": ffmpeg_ok,
        "encoders": detect_ffmpeg_encoders() if ffmpeg_ok else {},
        "video_capabilities": detect_video_capabilities(quick=True) if ffmpeg_ok else {},
        "gemini": {
            "configured": bool(get_gemini_api_key()),
            "model": get_gemini_model(),
        },
    }


@router.get("/video-capabilities")
def video_capabilities(refresh: bool = False):
    """Detected + VERIFIED decoders/encoders (runs real short decode/encode benchmarks)."""
    return detect_video_capabilities(refresh=refresh)


@router.post("/gemini-key")
def save_gemini_key(payload: GeminiKeyPayload):
    key = payload.api_key.strip()
    if not key:
        raise HTTPException(status_code=400, detail="API key cannot be empty")
    model = (payload.model or "").strip() or get_gemini_model()

    # Persist into active .env without exposing key in logs or responses
    env_path = ENV_PATH
    existing_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    updated: list[str] = []
    seen_key, seen_model = False, False
    for line in existing_lines:
        if line.strip().startswith("GEMINI_API_KEY="):
            updated.append(f"GEMINI_API_KEY={key}")
            seen_key = True
        elif line.strip().startswith("GEMINI_MODEL="):
            updated.append(f"GEMINI_MODEL={model}")
            seen_model = True
        else:
            updated.append(line)
    if not seen_key:
        updated.append(f"GEMINI_API_KEY={key}")
    if not seen_model:
        updated.append(f"GEMINI_MODEL={model}")
    env_path.write_text("\n".join(updated) + "\n", encoding="utf-8")

    os.environ["GEMINI_API_KEY"] = key
    os.environ["GEMINI_MODEL"] = model

    if payload.validate_key:
        res = validate_gemini_key()
        return {"saved": True, "configured": True, "model": model, **res}
    return {"saved": True, "configured": True, "model": model, "valid": None}


@router.post("/validate-gemini")
def validate_gemini_key():
    api_key = get_gemini_api_key()
    if not api_key:
        return {"valid": False, "code": "key_missing", "message": "GEMINI_API_KEY is not set in .env."}
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=15_000))
        model = get_gemini_model()
        resp = client.models.generate_content(model=model, contents="Reply with OK")
        return {"valid": True, "model": model, "message": f"Gemini API key verified ({bool(resp.text)})."}
    except Exception as exc:
        msg = str(exc)
        low = msg.lower()
        code = "auth_failed" if any(t in low for t in ("401", "403", "api_key_invalid", "not valid")) else "upstream_error"
        return {"valid": False, "code": code, "message": msg[:200]}
