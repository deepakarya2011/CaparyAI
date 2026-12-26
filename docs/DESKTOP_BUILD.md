# CaparyAI V2 — Windows Desktop Application

CaparyAI V2 is packaged as a native Windows desktop application using **Electron** and **electron-builder**. Double-clicking the desktop shortcut (`CaparyAI`) automatically launches the local FastAPI backend on a free `127.0.0.1` port, displays a branded splash screen, waits for `/api/system/health`, and opens the CaparyAI Studio UI with zero visible terminal windows.

## Build Outputs (`release/`)

| File | Description |
| --- | --- |
| `CaparyAI-Setup.exe` | Windows NSIS installer (customizable install directory, Desktop & Start Menu shortcuts, uninstaller that preserves user data). |
| `CaparyAI-Portable.exe` | Portable single-executable version (no installation required). |

## Build Instructions

From the project root (`d:\Projects\CaparyAI v2`):

```powershell
# Build frontend + NSIS installer + Portable EXE
npm run dist:all

# Build only the NSIS installer
npm run dist

# Build only the Portable EXE
npm run dist:portable

# Run Electron locally against the production build
npm run electron:dev
```

## External Runtime Dependencies

To keep the installer fast, small, and compliant with third-party binary redistribution licenses, CaparyAI does **not** bundle multi-GB CUDA toolkits, PyTorch wheels, or FFmpeg binaries inside the EXE:

1. **Python 3.10+** with backend packages installed:
   ```powershell
   pip install -r backend/requirements.txt
   ```
   Optional for browser-based caption overlay export:
   ```powershell
   pip install playwright
   python -m playwright install chromium
   ```
   If multiple Python installations exist, you can pin a specific interpreter in `%LOCALAPPDATA%\CaparyAI\config.json`:
   ```json
   {
     "pythonPath": "C:\\Path\\To\\python.exe"
   }
   ```
2. **FFmpeg & FFprobe**: Must be installed and available on `PATH`, or in `C:\ffmpeg\bin` / `D:\ffmpeg\bin`, or pointed to via the `CAPARY_FFMPEG_DIR` environment variable.

## GPU Compatibility (CUDA / NVENC)

- Automatically detects NVIDIA GPUs via `pynvml`, PyTorch CUDA, and CTranslate2.
- Registers bundled PyTorch/NVIDIA CUDA DLL folders (`torch/lib`, `nvidia/*/bin`, `CUDA_PATH/bin`) at startup.
- Automatically falls back to **CPU (`int8`)** if CUDA initialization fails, and falls back to software encoding (`libx264` / `libx265`) if NVENC is unavailable.

## Model Management

- Reuses the existing HuggingFace cache (`%USERPROFILE%\.cache\huggingface\hub`, or `HF_HOME` / `CAPARY_MODELS_DIR` if configured).
- The `large-v3-turbo` model (~1.5 GB) is **not** bundled inside the installer and is never deleted during app upgrades or uninstall.
- Check local cache status via `GET /api/system/models`.

## Persistent User Data

All user data is stored outside the application install directory under `%LOCALAPPDATA%\CaparyAI\`:

- `data\projects.db` & `data\projects\` — Saved projects, transcripts, SRT files, metadata, thumbnails.
- `storage\uploads\` & `storage\exports\` — Uploaded media and rendered exports.
- `logs\desktop.log` & `logs\backend.log` — Startup and backend diagnostics.
- `.env` — Optional local API credentials (e.g. `GEMINI_API_KEY`).
- `config.json` — Optional desktop runtime overrides (e.g. `pythonPath`).

Reinstalling or upgrading CaparyAI preserves all projects, exports, and downloaded AI models. Uninstalling sets `deleteAppDataOnUninstall: false` so user data is retained.

## Security

- Local backend binds strictly to `127.0.0.1` on an ephemeral available port (never exposed to the public network).
- Electron renderer runs with `nodeIntegration: false`, `contextIsolation: true`, and `sandbox: true`.
- A minimal `contextBridge` (`window.caparyDesktop`) exposes only safe desktop utility actions.
- API keys are never bundled into the installer or exposed in source files.
- On exit, CaparyAI terminates **only** the backend PID it spawned (and its child process tree, such as active FFmpeg jobs).
