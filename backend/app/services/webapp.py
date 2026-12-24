"""Tiny static file server used to load the built export renderer in headless Chromium.

We serve `frontend/dist` on an ephemeral localhost port (never the user's dev server) and map
`/assets/media/<path>` to the real media file on disk so the renderer can seek it without copying
large videos. Everything is local; the renderer performs zero network requests.
"""
from __future__ import annotations

import functools
import mimetypes
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable


class _QuietHandler(SimpleHTTPRequestHandler):
    media_roots: list[Path] = []

    def log_message(self, fmt: str, *args) -> None:  # noqa: D401 - silence request logging
        return

    def translate_path(self, path: str) -> str:  # noqa: D401 - custom /assets/media mapping
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean.startswith("/assets/media/"):
            rel = clean[len("/assets/media/") :]
            for root in self.media_roots:
                candidate = (root / rel).resolve()
                if candidate.is_file():
                    return str(candidate)
        return super().translate_path(path)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()


def start_static_server(dist_dir: Path, media_roots: list[Path] | None = None) -> tuple[Callable[[], None], str]:
    """Start a threaded static server rooted at `dist_dir`; returns (release, base_url)."""
    dist_dir = Path(dist_dir).resolve()

    mimetypes.add_type("font/woff2", ".woff2")
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")

    _QuietHandler.media_roots = [Path(p).resolve() for p in (media_roots or [])]

    handler = functools.partial(_QuietHandler, directory=str(dist_dir))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    def release() -> None:
        try:
            httpd.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            httpd.server_close()
        except Exception:  # noqa: BLE001
            pass

    return release, f"http://127.0.0.1:{port}"
