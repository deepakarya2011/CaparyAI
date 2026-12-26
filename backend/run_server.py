"""Desktop launcher for the CaparyAI FastAPI backend.

Invoked by the Electron main process with no visible console window.
Binds strictly to 127.0.0.1 and configures persistent user-data paths via env vars.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Ensure backend directory is importable regardless of cwd
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(description="CaparyAI desktop backend launcher")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    # Keep backend strictly localhost-only
    host = args.host if args.host in ("127.0.0.1", "localhost") else "127.0.0.1"

    # Optionally redirect HuggingFace cache if CAPARY_MODELS_DIR is explicitly set
    models_dir = os.environ.get("CAPARY_MODELS_DIR", "").strip()
    if models_dir:
        os.environ.setdefault("HF_HOME", models_dir)

    os.environ.setdefault("CAPARY_SERVE_FRONTEND", "1")
    os.environ.setdefault("PYTHONUNBUFFERED", "1")

    import uvicorn

    print(f"CAPARY_STARTING host={host} port={args.port}", flush=True)
    uvicorn.run(
        "app.main:app",
        host=host,
        port=args.port,
        log_level="warning",
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
