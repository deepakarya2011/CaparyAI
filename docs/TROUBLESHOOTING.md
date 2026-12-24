# Troubleshooting — CaparyAI

## 1. Transcription Appears Stuck or Shows `Queued`

- Check whether another transcription job is actively running on the GPU. CaparyAI serializes GPU inference so multiple jobs do not exhaust VRAM; queued jobs display `Waiting for active GPU transcription...`.
- Verify backend health at `http://127.0.0.1:8000/api/system/status`.
- Check job logs under `backend/storage/logs/capary_jobs.log`.

## 2. `GEMINI_API_KEY is not configured` (HTTP 503)

- Hinglish conversion requires a valid `GEMINI_API_KEY` in `.env` at the repository root.
- Restart the backend after editing `.env`.
- Note: Standard English and Hindi (Devanagari) transcription do **not** require a Gemini API key.

## 3. FFmpeg / FFprobe Not Found

- Run `ffmpeg -version` and `ffprobe -version` in your terminal.
- If either command fails, install FFmpeg and add its `bin/` directory to your system `PATH`, then restart your terminal.

## 4. CUDA Not Detected / Slow CPU Transcription

- Confirm NVIDIA drivers are installed by running `nvidia-smi`.
- Ensure a CUDA-enabled PyTorch / CTranslate2 environment is installed inside your active Python environment.
- Verify detected hardware via `http://127.0.0.1:8000/api/system/status`.

## 5. 4K Export Is Slow or Uses Software Encoding

- In the **Export** modal, confirm the status line reports `NVENC verified` for NVIDIA hardware encoding.
- On 6 GB VRAM laptops, close other GPU-heavy apps before exporting 4K 60 FPS video.
- Verify Playwright Chromium is installed (`playwright install chromium`) for frame-accurate caption rendering.

## 6. Port Already in Use (`8000` or `5174`)

- Stop leftover `python` / `node` processes from earlier sessions before running `npm run dev`.
