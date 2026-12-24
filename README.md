# CaparyAI

> **License Notice:** CaparyAI is **source-available under a restricted personal-use license** ([CAPARYAI PERSONAL USE LICENSE](LICENSE)). Public visibility does **not** grant redistribution, re-upload, commercial hosting, or public fork distribution rights. This project is **not** OSI-approved open source.

**CaparyAI** is a local-first AI video captioning and short-form video studio built with **React + Vite** and **Python + FastAPI + Faster-Whisper + FFmpeg**.

---

## Project Overview

CaparyAI lets you upload local videos, transcribe speech with word-level timestamps using Faster-Whisper (with NVIDIA CUDA acceleration or CPU fallback), optionally convert Devanagari Hindi transcripts into natural Roman Hinglish via the Google Gemini API, customize caption styling and templates in a 3-pane studio editor, and export videos with burned-in captions up to **4K (2160p) at 60 FPS**.

---

## Main Features

- **Local Speech-to-Text (`Faster-Whisper` / `CTranslate2`)**
  - Automatic hardware detection: `NVIDIA CUDA` (`int8_float16` / `large-v3-turbo`) with automatic `CPU` (`int8` / `small`) fallback.
  - 16 kHz mono PCM extraction via FFmpeg, quiet-audio gain normalization, Silero VAD filtering, RMS speech-energy auditing, audio tail recovery, and mid-speech gap alignment.
  - Cached model reuse, cancellable inference queue, explicit job stages, and live progress telemetry.
- **Hindi & Hinglish Workflows**
  - Native Hindi transcription in Devanagari (`hi`).
  - Optional server-side **Google Gemini** conversion (`hinglish` mode or toolbar **Hinglish** button) with batching, transient retry handling, a 45-second per-request timeout, and one-click revert to Hindi.
- **Interactive 3-Pane Studio Editor**
  - Synchronized HTML5 video preview with live styled caption overlays and timeline scrubbing.
  - Transcript editing, split/merge, add/delete, **Repair Transcript**, and undo/redo history.
  - Independent **Font Size**, **Text Scale**, and **Alignment** controls, aspect ratio framing (`original`, `9:16`, `1:1`, `16:9`), and persistent manual overrides across template switches.
- **Caption Template & Font System**
  - Built-in template packs (`categoryPacks.js` + `motionPack50.js`) with CSS animations, shadows, glow, and emphasis styling.
  - 53 bundled Google Font `.ttf` files for FFmpeg export and 100-family frontend font catalog (SIL OFL-1.1 / Apache-2.0).
- **Video & Subtitle Export**
  - Containers: `MP4`, `MKV`, `MOV`, `WebM`
  - Video codecs: `H.264 (AVC)`, `H.265 (HEVC)`, `VP9`, `AV1` (with verified **NVIDIA NVENC** support where available)
  - Resolutions: `Original`, `480p`, `720p`, `1080p`, `1440p`, `2160p (4K UHD)`
  - Frame rates: `Original`, `24`, `25`, `30`, `50`, `60 FPS`
  - Audio codecs: `AAC`, `Opus`, `MP3`, or mute (`192 kbps` configurable bitrate)
  - Subtitle exports: `.srt`, `.vtt`, `.ass`, `.txt` (plus `.srt` / `.vtt` import)

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, Vite 5, Vitest, Testing Library, Lucide React |
| **Backend** | Python 3.10+, FastAPI, Uvicorn, Pydantic |
| **ASR Engine** | Faster-Whisper (`ctranslate2`), Silero VAD, PyTorch (optional CUDA) |
| **Hinglish Conversion** | Google GenAI SDK (`google-genai`, optional `GEMINI_API_KEY`) |
| **Media & Export** | FFmpeg & FFprobe (external CLI), Playwright Chromium (optional frame-accurate caption rendering) |

---

## Architecture Overview

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full details.

```text
Browser (React + Vite :5174)
        │  /api/* (REST + SSE job events)
        ▼
FastAPI Backend (Uvicorn :8000)
   ├── Hardware Profiler (CUDA / CPU detection)
   ├── Media Service (FFprobe metadata, FFmpeg PCM extraction & muxing)
   ├── ASR Service (Faster-Whisper, Silero VAD, tail recovery, alignment)
   ├── Hinglish Service (Optional server-side Gemini transliteration)
   ├── Export Renderer (Playwright Chromium + FFmpeg NVENC/software encode)
   └── Job Manager (Persistent state, SSE streaming, cancellation)
```

---

## System Requirements

- **OS:** Windows 10/11 (primary tested platform; Linux/macOS compatible for core stack)
- **Node.js:** `>= 20` and `npm`
- **Python:** `>= 3.10`
- **FFmpeg & FFprobe:** Installed on system `PATH`
- **GPU (Recommended):** NVIDIA CUDA-capable GPU (6 GB+ VRAM recommended for `large-v3-turbo` `int8_float16`)
- **RAM:** 16 GB recommended for 4K video export

---

## Quick Installation

For full step-by-step instructions (including FFmpeg, CUDA, Playwright, and Whisper model setup), see [docs/INSTALLATION.md](docs/INSTALLATION.md).

### 1. Install Frontend Dependencies

```bash
npm --prefix frontend install
```

### 2. Backend Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root and fill in optional values (never commit `.env`):

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
CAPARY_HOST=127.0.0.1
CAPARY_PORT=8000
```

See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for all environment options.

### 4. Run Locally

```bash
npm run dev
```

- **Frontend:** `http://localhost:5174` (or next available Vite port)
- **Backend API:** `http://127.0.0.1:8000`

---

## FFmpeg, CUDA & Whisper Model Setup

- **FFmpeg & FFprobe:** Not bundled. Download from [ffmpeg.org/download.html](https://ffmpeg.org/download.html) and ensure both `ffmpeg` and `ffprobe` are on your `PATH`.
- **CUDA & GPU:** Install current NVIDIA drivers and a CUDA-enabled PyTorch build matching your driver (e.g., `cu128`). CaparyAI automatically registers CUDA DLL directories on Windows and falls back to CPU (`int8` / `small`) if CUDA is unavailable.
- **Whisper Model Weights:** Not bundled. Faster-Whisper downloads model weights (e.g., `large-v3-turbo` or `small`) from Hugging Face Hub on first transcription.

---

## Supported Languages

From `frontend/src/constants/presets.js`:

- `auto` — Auto-detect language
- `en` — English
- `hi` — Hindi (Devanagari)
- `hinglish` — Hinglish (Hindi → Roman via Gemini)
- `es` — Spanish
- `fr` — French
- `de` — German
- `ja` — Japanese
- `ko` — Korean
- `pt` — Portuguese
- `ar` — Arabic

---

## Hinglish Transcription Workflow

1. Select your video in the dashboard (`.mp4`, `.mov`, `.mkv`, `.webm`, `.m4v`).
2. Choose **Hinglish** (or **Auto-detect** followed by the **Hinglish** button in the editor toolbar).
3. Click **Generate**. The backend extracts 16 kHz audio, runs Faster-Whisper + Silero VAD, aligns word timestamps, and converts Devanagari segments to natural Roman Hinglish via your server-side `GEMINI_API_KEY`.
4. Use **Hindi** (revert button) in the editor to switch back to original Devanagari text at any time.

---

## Video Export Instructions

1. Open the **Export** modal from the top bar once captions are loaded.
2. Select Container (`MP4`/`MKV`/`MOV`/`WebM`), Resolution (`Original` up to `2160p 4K UHD`), FPS (`Original` up to `60 FPS`), Video Codec (`H.264`/`H.265`/`VP9`/`AV1`), Quality (`CRF 17/20/24/28`), Encoder Hardware (`Auto NVIDIA NVENC` or `CPU`), and Audio (`AAC`/`Opus`/`MP3`).
3. Click **Render & Download** and monitor real-time stage progress (`current_frame / total_frames`).
4. Subtitle-only downloads (`.srt`, `.vtt`, `.ass`, `.txt`) are available directly inside the modal.

---

## Supported Resolutions & Frame Rates

- **Resolutions:** `Original`, `480p SD`, `720p HD`, `1080p Full HD`, `1440p QHD`, `2160p 4K UHD` (preserves portrait `2160×3840` or landscape `3840×2160` aspect ratios).
- **Frame Rates:** `Original`, `24`, `25`, `30`, `50`, `60 FPS`.

---

## Screenshots

> Replace or update the placeholders below if you publish fresh screenshots before release. Existing preview assets are located in `docs/images/`.

| Dashboard | Studio Editor | Export Modal |
| --- | --- | --- |
| ![Dashboard](docs/images/dashboard.webp) | ![Studio](docs/images/studio.webp) | ![Export](docs/images/export.webp) |

---

## Testing & Production Build

```bash
npm run test:frontend   # Vitest unit/integration tests
npm run test:backend    # pytest backend test suite
npm run build           # Production Vite bundle in frontend/dist
```

---

## Known Limitations

- **Gemini API key required for Hinglish:** Without `GEMINI_API_KEY` in `.env`, Hindi → Roman Hinglish conversion returns HTTP `503 key_missing`.
- **Mid-batch ASR cancellation:** Cancellation inside CTranslate2's active C++ inference call takes effect at the next yielded segment. Any subsequent job waits cleanly in `queued` state until the GPU lock is released.
- **System-dependent export speed:** 4K 60 FPS exports depend heavily on GPU VRAM, encoder support (NVENC vs. CPU), and available RAM.
- **Draft custom license:** Review [LICENSE](LICENSE) with qualified legal counsel before public release and replace `[YOUR_CONTACT_EMAIL]` and `[APPLICABLE_LAW_AND_JURISDICTION]`.

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System architecture and pipeline overview
- [docs/INSTALLATION.md](docs/INSTALLATION.md) — Detailed setup for Windows, FFmpeg, CUDA, and Playwright
- [docs/CONFIGURATION.md](docs/CONFIGURATION.md) — Environment variables and runtime options
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — Common errors and fixes
- [CONTRIBUTING.md](CONTRIBUTING.md) — Contribution & written-permission policy
- [SECURITY.md](SECURITY.md) — Vulnerability reporting policy
- [TRADEMARKS.md](TRADEMARKS.md) — Project name and branding ownership
- [NOTICE](NOTICE) — Third-party dependency and asset attributions
- [CHANGELOG.md](CHANGELOG.md) — Release history

---

## License & Copyright

**Copyright (c) 2026 Deepak Arya. All rights reserved.**

CaparyAI is source-available under the restricted **[CAPARYAI PERSONAL USE LICENSE](LICENSE)**. Public visibility of this repository does **not** grant redistribution, re-upload, public fork distribution, hosting, or commercial rights.

For permission requests, contact: **[YOUR_CONTACT_EMAIL]**
