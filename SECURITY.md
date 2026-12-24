# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `1.0.x` (current) | Yes |

## Reporting a Vulnerability

If you discover a security vulnerability in **CaparyAI**, please **do not** open a public GitHub issue or publish exploit details publicly.

Instead, report it privately to the maintainer:

- **Contact:** `[YOUR_CONTACT_EMAIL]`
- **Subject line:** `[SECURITY] CaparyAI — <short summary>`

Please include:

1. A clear description of the vulnerability and potential impact.
2. Steps to reproduce (or a minimal proof of concept).
3. Your operating system, Python version, Node.js version, and browser version.
4. Any sanitized logs or screenshots (remove API keys, tokens, and personal media paths).

## Response Expectations

The maintainer will acknowledge reports on a best-effort basis and work with you to verify and address confirmed issues before any public disclosure.

## Security Guidelines for Users

- **Never** commit `.env` files or expose `GEMINI_API_KEY` in frontend code (never prefix backend secrets with `VITE_`).
- Run the FastAPI backend on `127.0.0.1` (localhost) for local personal use; do **not** expose it directly to the public internet without authentication, TLS, and a proper license permitting hosting.
- Obtain FFmpeg, FFprobe, Chromium, and Whisper model weights only from official trusted sources.
