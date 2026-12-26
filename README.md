<p align="center">
  <img src="frontend/assets/logo.webp" alt="CaparyAI Logo" width="120" />
</p>

<h1 align="center">CaparyAI</h1>

<p align="center">
  <strong>AI-Powered Video Captioning &amp; Editing Studio</strong>
</p>

<p align="center">
  <em>"Create. Caption. Customize. Export."</em>
</p>

<p align="center">
  <a href="https://github.com/deepakarya2011">GitHub</a> &middot;
  <a href="https://www.linkedin.com/in/deepak-arya-860881276/">LinkedIn</a> &middot;
  <a href="https://aboutarya.vercel.app/">Portfolio</a> &middot;
  <a href="LICENSE">License</a>
</p>

> **License Notice:** CaparyAI is **source-available under a restricted personal-use license** ([CAPARYAI PERSONAL USE LICENSE](LICENSE)). Public visibility does **not** grant redistribution, re-upload, commercial hosting, or public fork distribution rights. This project is **not** OSI-approved open source.

---

## Application Screenshots

| Upload / Dashboard | Studio Editor |
| :---: | :---: |
| ![CaparyAI Upload and Dashboard](docs/images/dashboard.png) | ![CaparyAI Studio Editor](docs/images/studio-editor.png) |

---

## Download CaparyAI for Windows

**Get CaparyAI Desktop for Windows 10/11 (64-bit)**

<p align="center">
  <a href="https://github.com/deepakarya2011/CaparyAI/releases/download/v2.0.0/CaparyAI-Setup.exe">
    <img src="https://img.shields.io/badge/Download_CaparyAI_for_Windows-(.exe)-ff8a1f?style=for-the-badge&logo=windows&logoColor=white" alt="Download CaparyAI for Windows (.exe)" />
  </a>
</p>

- **Primary (Installer):** [Download CaparyAI for Windows (.exe)](https://github.com/deepakarya2011/CaparyAI/releases/download/v2.0.0/CaparyAI-Setup.exe) — `CaparyAI-Setup.exe` (~126.93 MB)
- **Alternative (Portable):** [Download CaparyAI Portable (.exe)](https://github.com/deepakarya2011/CaparyAI/releases/download/v2.0.0/CaparyAI-Portable.exe) — `CaparyAI-Portable.exe` (~115.70 MB, run without installing)
- **All Releases:** [GitHub Releases (`v2.0.0`)](https://github.com/deepakarya2011/CaparyAI/releases/tag/v2.0.0)

### How to Install

1. Click **Download CaparyAI for Windows**.
2. Download `CaparyAI-Setup.exe`.
3. Double-click the downloaded file.
4. Follow the installation wizard (you can choose your installation directory).
5. Launch **CaparyAI** from the Desktop shortcut or Start Menu.

> **Automatic Startup:** CaparyAI starts its local FastAPI backend automatically on a secure `127.0.0.1` port when you open the app — no terminal, PowerShell, or manual server commands required. *(If Windows SmartScreen appears, click **More info → Run anyway**, as this build is currently unsigned.)*

### Installation Requirements

> **Important:** The Windows installer is **not** fully standalone. External runtime dependencies below are required so the installer stays compact and complies with third-party binary redistribution licenses.

- **OS:** Windows 10 or Windows 11 (64-bit)
- **Python 3.10+ & Backend Packages:** Required on the system (`pip install -r backend/requirements.txt`). Optional Playwright Chromium is needed for frame-accurate caption overlay exports (`pip install playwright && python -m playwright install chromium`).
- **FFmpeg & FFprobe:** Must be installed and available on system `PATH` (or in `C:\ffmpeg\bin` / `D:\ffmpeg\bin`, or pointed to via `CAPARY_FFMPEG_DIR`).
- **NVIDIA GPU / CUDA (Optional):** Accelerated transcription (`large-v3-turbo` `int8_float16`) and NVENC export are used automatically when supported hardware and drivers are present. Otherwise, CaparyAI falls back to CPU (`int8`) and software video encoding (`libx264` / `libx265`).
- **Whisper Model Cache:** The `large-v3-turbo` model (~1.5 GB) is **not** bundled in the installer. CaparyAI reuses your existing HuggingFace cache (`%USERPROFILE%\.cache\huggingface\hub`, or `HF_HOME` / `CAPARY_MODELS_DIR`) and downloads models only when missing.
- **Persistent User Data:** Projects, transcripts, exports, logs, and optional `.env` are stored in `%LOCALAPPDATA%\CaparyAI\` and are preserved across updates and uninstalls.

---

## About CaparyAI

**CaparyAI** is a local-first AI video captioning and editing studio built with **React + Vite** and **Python + FastAPI + Faster-Whisper + FFmpeg**. It lets creators transcribe local videos with word-level timestamps, convert Devanagari Hindi transcripts into natural Roman Hinglish via the Google Gemini API, save and reopen projects persistently via SQLite, customize styled caption templates, and export videos up to **4K (2160p) at 60 FPS**.

---

## Key Features

- **Local Speech-to-Text (`Faster-Whisper` / `CTranslate2`)**
  - Automatic hardware detection: `NVIDIA CUDA` (`int8_float16` / `large-v3-turbo`) with automatic `CPU` (`int8` / `small`) fallback.
  - 16 kHz mono PCM extraction via FFmpeg, quiet-audio gain normalization, Silero VAD filtering, RMS speech-energy auditing, audio tail recovery, and mid-speech gap alignment.
  - Cached model reuse, cancellable inference queue, explicit job stages, live progress telemetry, and automatic CUDA recovery.
- **Hindi & Hinglish Workflows**
  - Native Hindi transcription in Devanagari (`hi`).
  - Optional server-side **Google Gemini** conversion (`hinglish` mode or toolbar **Hinglish** button) with batching, transient retry handling, a 45-second per-request timeout, and one-click revert to Hindi.
- **Persistent Saved Projects**
  - SQLite-indexed project library (`data/projects.db`) with per-project folders storing metadata, transcript JSON, synced SRT, FFmpeg thumbnails, and export history.
  - Debounced auto-save, manual **Save**, **Back**-button flush, **Open / Edit / Rename / Duplicate / Delete** (with confirmation), search, and sorting.
- **Interactive 3-Pane Studio Editor**
  - Synchronized HTML5 video preview with live styled caption overlays and a multi-track timeline.
  - Transcript editing, split/merge, add/delete, **Repair Transcript**, `.srt` import/export, and undo/redo history.
  - Independent **Font Size**, **Text Scale**, and **Alignment** controls, aspect ratio framing (`original`, `9:16`, `1:1`, `16:9`), and persistent manual overrides across template switches.
- **Caption Template & Font System**
  - 105 built-in caption templates (`categoryPacks.js` + `motionPack50.js`) with CSS animations, shadows, glow, and keyword emphasis styling.
  - 53 bundled Google Font `.ttf` files for FFmpeg export and a 100-family frontend font catalog (SIL OFL-1.1 / Apache-2.0).
- **Video & Subtitle Export**
  - Containers: `MP4`, `MKV`, `MOV`, `WebM`
  - Video codecs: `H.264 (AVC)`, `H.265 (HEVC)`, `VP9`, `AV1` (with verified **NVIDIA NVENC** support where available)
  - Resolutions: `Original`, `480p`, `720p`, `1080p`, `1440p`, `2160p (4K UHD)`
  - Frame rates: `Original`, `24`, `25`, `30`, `50`, `60 FPS`
  - Audio codecs: `AAC`, `Opus`, `MP3`, or mute (configurable bitrate, e.g., `192 kbps`)
  - Subtitle exports: `.srt`, `.vtt`, `.ass`, `.txt`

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

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 18, Vite 5, Vitest, Testing Library, Lucide React |
| **Backend** | Python 3.10+, FastAPI, Uvicorn, Pydantic, SQLite |
| **ASR Engine** | Faster-Whisper (`ctranslate2`), Silero VAD, PyTorch (optional CUDA) |
| **Hinglish Conversion** | Google GenAI SDK (`google-genai`, optional `GEMINI_API_KEY`) |
| **Media & Export** | FFmpeg & FFprobe (external CLI), Playwright Chromium (optional frame-accurate caption rendering) |

---

## System Requirements

- **OS:** Windows 10/11 (primary tested platform; Linux/macOS compatible for core stack)
- **Node.js:** `>= 20` and `npm`
- **Python:** `>= 3.10`
- **FFmpeg & FFprobe:** Installed on system `PATH`
- **GPU (Recommended):** NVIDIA CUDA-capable GPU (6 GB+ VRAM recommended for `large-v3-turbo` `int8_float16`)
- **RAM:** 16 GB recommended for 4K video export

---

## Developer Setup (Run From Source)

For desktop packaging details (`npm run dist:all`), GPU compatibility, and build instructions, see [docs/DESKTOP_BUILD.md](docs/DESKTOP_BUILD.md). For detailed dev setup (including FFmpeg, CUDA, and Playwright Chromium), see [docs/INSTALLATION.md](docs/INSTALLATION.md).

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

### 3. Optional: CUDA PyTorch & Playwright Chromium

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cu128
pip install playwright
playwright install chromium
```

---

## Configuration

Copy `.env.example` to `.env` in the project root and set optional values (never commit `.env`):

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
CAPARY_HOST=127.0.0.1
CAPARY_PORT=8000
```

See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for details and [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for common fixes.

---

## How to Run

```bash
npm run dev
```

- **Frontend:** `http://localhost:5174` (or the next free port reported by Vite)
- **Backend API:** `http://127.0.0.1:8000`

### Tests & Production Build

```bash
npm run test:frontend   # Vitest unit/integration tests
npm run test:backend    # pytest backend test suite
npm run build           # Production Vite bundle in frontend/dist
```

---

## Project Structure

```text
CaparyAI/
├── README.md
├── LICENSE
├── COPYRIGHT
├── NOTICE
├── CONTRIBUTING.md
├── SECURITY.md
├── CODE_OF_CONDUCT.md
├── CHANGELOG.md
├── TRADEMARKS.md
├── package.json
├── .env.example
├── .gitignore
├── .github/
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── ISSUE_TEMPLATE/
├── docs/
│   ├── ARCHITECTURE.md
│   ├── INSTALLATION.md
│   ├── CONFIGURATION.md
│   ├── TROUBLESHOOTING.md
│   └── images/
│       ├── dashboard.png
│       └── studio-editor.png
├── frontend/
│   ├── assets/logo.webp
│   ├── public/
│   └── src/
├── backend/
│   ├── app/
│   ├── assets/fonts/
│   ├── requirements.txt
│   └── tests/
└── scripts/
```

---

## License

**Copyright (c) 2026 Deepak Arya. All rights reserved.**

CaparyAI is source-available under the restricted **[CAPARYAI PERSONAL USE LICENSE](LICENSE)**. Public visibility of this repository does **not** grant redistribution, re-upload, public fork distribution, hosting, or commercial rights.

For third-party dependencies, models, fonts, and external binaries, see [NOTICE](NOTICE).

---

## Author / Contact

**By Deepak Arya**

- **GitHub:** [github.com/deepakarya2011](https://github.com/deepakarya2011)
- **LinkedIn:** [linkedin.com/in/deepak-arya-860881276](https://www.linkedin.com/in/deepak-arya-860881276/)
- **Portfolio:** [aboutarya.vercel.app](https://aboutarya.vercel.app/)
- **Permissions / Commercial Inquiries:** `[YOUR_CONTACT_EMAIL]`
