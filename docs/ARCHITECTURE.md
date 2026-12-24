# Architecture — CaparyAI

CaparyAI is a local-first AI video captioning studio structured as two decoupled services: a **React + Vite frontend** and a **Python + FastAPI backend**.

## High-Level Components

### 1. Frontend (`frontend/`)

- **Framework:** React 18 + Vite 5 (pure JavaScript/JSX).
- **API Proxy:** Proxies `/api/*` requests to `http://127.0.0.1:8000` in development (`frontend/vite.config.js`).
- **Key Areas:**
  - `src/components/DashboardView.jsx` — Independent video & SRT uploads, language selector, VAD toggle, and stage-specific transcription progress.
  - `src/components/TranscriptEditor.jsx` — Segment editing, word-level timing, Hinglish conversion/revert, and **Repair Transcript** controls.
  - `src/components/VideoStage.jsx` & `StageComposition.jsx` — Synchronized HTML5 video preview and caption overlay composition shared with browser export rendering.
  - `src/components/ExportPanel.jsx` — Container/codec/resolution/FPS/CRF/NVENC configuration and live export progress telemetry.
  - `src/templates/` — Template registry (`categoryPacks.js`, `motionPack50.js`), renderer, animations, effects, and font catalog (`fontManifest.generated.json`).
  - `src/api/client.js` — Upload, job start, SSE event subscription with resilient polling fallback and monotonic heartbeat guard.

### 2. Backend (`backend/`)

- **Framework:** FastAPI + Uvicorn serving on `127.0.0.1:8000`.
- **Routers (`backend/app/routers/`):**
  - `media.py` — Upload, probing, streaming, proxy generation, and media asset resolution.
  - `asr.py` — `/api/asr/transcribe`, `/api/asr/start`, `/api/asr/repair`, `/api/asr/repair/start`.
  - `hinglish.py` — Server-side Hindi → Roman Hinglish conversion endpoint.
  - `export.py` — Video export jobs, capabilities probe, subtitle downloads, and file downloads.
  - `jobs.py` — Job status polling, SSE stream (`/api/jobs/{job_id}/events`), and cancellation.
  - `diagnostics.py` & `system.py` — Hardware/encoder status and frame rendering diagnostics.
- **Services (`backend/app/services/`):**
  - `hardware.py` — Windows CUDA/cuBLAS DLL registration, GPU detection, and `cuda`/`cpu` profile selection.
  - `media.py` — `ffprobe` metadata extraction, cancellable 16 kHz mono PCM extraction (stderr redirected to log file to prevent pipe deadlocks), and FFmpeg export/muxing.
  - `asr.py` — Faster-Whisper model caching, serialized inference lock with cancellation polling, 2.0s heartbeat thread, Silero VAD, tail recovery, mid-speech gap alignment, and one-shot CUDA error recovery.
  - `hinglish.py` — Batched Gemini API transliteration with cache, retry logic, cancellation checks, and 45s per-request timeout.
  - `export_renderer.py` — Optional Playwright Chromium transparent caption renderer (`--disable-gpu-vsync`, automatic browser relaunch on 4K compositor stall).
  - `jobs.py` — Thread-safe job manager with persistent JSON state under `backend/storage/jobs/`, explicit ASR/export stages, and lock-safe SSE generator (`iter_sse` never holds `updated_cond` across `yield`).
  - `subtitles.py` — SRT, VTT, ASS, and TXT parser/generator.
