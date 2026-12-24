# Installation Guide — CaparyAI

## Prerequisites

1. **Node.js `>= 20`** and `npm`
2. **Python `>= 3.10`**
3. **FFmpeg & FFprobe** installed and available on your system `PATH`
   - Windows: Download from [ffmpeg.org/download.html](https://ffmpeg.org/download.html) (or install via `winget install Gyan.FFmpeg`) and confirm `ffmpeg -version` and `ffprobe -version` work in a new terminal.
4. **Optional NVIDIA GPU (Recommended):** Recent NVIDIA drivers and a CUDA-enabled PyTorch build for GPU-accelerated Faster-Whisper (`large-v3-turbo` `int8_float16`).

## Step-by-Step Setup

### 1. Install Frontend Dependencies

```bash
npm --prefix frontend install
```

### 2. Create Python Virtual Environment & Install Backend Dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

### 3. Optional: Install CUDA-Enabled PyTorch

If you have an NVIDIA GPU and want CUDA acceleration verified with PyTorch:

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cu128
```

### 4. Optional: Install Playwright Chromium for Frame-Accurate Caption Exports

```powershell
pip install playwright
playwright install chromium
```

*(Chromium binaries are downloaded locally to your machine and are not bundled with the repository.)*

### 5. Configure Environment

Copy `.env.example` to `.env` in the repository root and configure optional keys (see [CONFIGURATION.md](CONFIGURATION.md)).

### 6. Start the Application

```bash
npm run dev
```

This launches:
- **FastAPI Backend:** `http://127.0.0.1:8000`
- **Vite Frontend:** `http://localhost:5174` (or the next free port reported by Vite)

## Verifying the Installation

```bash
npm run test:frontend
npm run test:backend
npm run build
```
