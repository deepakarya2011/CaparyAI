# Configuration Guide — CaparyAI

Copy `.env.example` to `.env` in the repository root. Never commit `.env` or expose server-side secrets to the frontend (do not prefix private keys with `VITE_`).

## Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `GEMINI_API_KEY` | Optional | *(empty)* | Server-side Google Gemini API key used only for Hindi → Roman Hinglish conversion. |
| `GEMINI_MODEL` | Optional | `gemini-2.5-flash` | Gemini model ID used by `backend/app/services/hinglish.py`. |
| `CAPARY_HOST` | Optional | `127.0.0.1` | Host interface for the backend server. Keep `127.0.0.1` for local personal use. |
| `CAPARY_PORT` | Optional | `8000` | Port for the FastAPI backend server. |

## Hardware & Model Selection

CaparyAI automatically detects hardware at startup via `backend/app/services/hardware.py`:

- **NVIDIA GPU (CUDA verified):** Uses `device=cuda`, `compute_type=int8_float16` (or verified CUDA type), and `default_model=large-v3-turbo`.
- **CPU fallback:** Uses `device=cpu`, `compute_type=int8`, and `default_model=small`.

Whisper model weights are downloaded from Hugging Face Hub on first use and cached locally on your machine.
