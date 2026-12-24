# Changelog

All notable changes to **CaparyAI** will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] — 2026-12-24 (First Public Source-Available Release Preparation)

### Added
- Local-first AI video captioning studio with **React 18 + Vite 5** frontend and **FastAPI + Faster-Whisper + FFmpeg** backend.
- Automatic hardware detection (`NVIDIA CUDA int8_float16` with `large-v3-turbo`, or `CPU int8` with `small` fallback).
- Chunked video upload support (`.mp4`, `.mov`, `.mkv`, `.webm`, `.m4v`), `ffprobe` metadata inspection, and 16 kHz mono PCM extraction.
- Silero VAD filtering, RMS speech energy auditing, automatic audio tail recovery, and mid-speech gap alignment.
- Hindi (Devanagari) transcription and optional server-side **Google Gemini** transliteration to Roman Hinglish with batching, retries, and one-click revert to Hindi.
- Interactive 3-pane studio editor with timeline scrubbing, segment editing, split/merge, undo/redo history, aspect ratios (`original`, `9:16`, `1:1`, `16:9`), and independent Font Size / Text Scale / Alignment controls.
- Caption template library (`categoryPacks.js` + `motionPack50.js`) with locally bundled Google Fonts (`backend/assets/fonts/` and `frontend/src/templates/fonts/`).
- Export pipeline supporting `.mp4`, `.mkv`, `.mov`, `.webm` (H.264/H.265/VP9/AV1, up to `2160p 4K UHD`, up to `60 FPS`, NVIDIA NVENC when verified, AAC/Opus/MP3 audio) plus `.srt`, `.vtt`, `.ass`, and `.txt` subtitle exports.
- Explicit ASR job stages (`queued`, `extracting_audio`, `preparing`, `loading_model`, `vad`, `transcribing`, `aligning`, `converting`, `validating`, `saving`, `completed`), telemetry (duration processed, segments, speed), heartbeat loop, cancellable FFmpeg extraction, and CUDA model recovery.
- Public release legal and documentation suite: `LICENSE` (`CAPARYAI PERSONAL USE LICENSE`), `COPYRIGHT`, `NOTICE`, `TRADEMARKS.md`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, and `docs/`.

### Fixed
- Fixed SSE streaming deadlock (`RuntimeError: cannot wait on un-acquired lock`) in `backend/app/services/jobs.py` by never holding `rec.updated_cond` across `yield`.
- Fixed FFmpeg `stderr` pipe deadlock during PCM audio extraction by redirecting FFmpeg stderr to a temp log file.
- Fixed indefinite Gemini Hinglish hangs by wrapping `generate_content` with a hard 45-second request timeout and cancellation checks.
- Fixed Chromium 4K compositor VSync stalls (`--disable-gpu-vsync`) and added clean browser relaunch recovery during 4K export.
- Fixed misleading `50%` progress indicator before inference lock acquisition.
