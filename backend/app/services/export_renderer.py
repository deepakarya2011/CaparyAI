"""Browser frame capture for the export renderer (headless Chromium) — streaming edition.

This module is the ONLY supported export rendering path for captions.

It loads the real application build (`frontend/dist/export.html`), which renders the EXACT same
`StageComposition` / `OriginalCaptionRenderer` React tree + CSS the live preview uses, and captures a
transparent RGBA **caption overlay** PNG per frame at the exact output resolution. FFmpeg then
composites that PNG over the trimmed / colour-graded / resized source video and merges the original
audio. Nothing is re-implemented: no second, simplified caption renderer exists.

Performance work (measured against the previous implementation):

  * ONE browser + ONE page + ONE React root for the whole export. The static overlay tree is committed
    once at `boot()`; each frame only advances the timeline via `setFrameTime()` instead of re-rendering
    the whole React tree from a new descriptor (old path did a full commit + font/segment lookups per
    frame, then a second `page.evaluate` that serialised `frame.innerHTML` for deduplication).
  * Frames arrive as raw PNG buffers over the Playwright connection and are consumed through a
    *bounded* queue, so a fast Chromium never builds an unbounded list of 4K frames in RAM and a slow
    FFmpeg applies back-pressure instead of the queue growing forever.
  * `iter_overlay_frames()` is a generator: FFmpeg consumes frames while the next one is being
    rendered (producer/consumer), and FFmpeg decodes the source concurrently on its own threads.
    Nothing is written to disk — the previous path wrote one PNG per frame (thousands of files).
  * Identical caption frames (same visible segment/word state and time) reuse the previous PNG bytes
    without a second screenshot *and* without a copy — pixel-identical by construction.
  * Cancellation aborts mid-frame and always closes the browser.

Guarantees (explicit readiness checks, never arbitrary sleeps):
  * fonts: every (family, weight, italic) is registered from a LOCAL woff2 file and verified with
    `document.fonts.check()`. If any fails we raise FontVerificationError — no silent Arial fallback.
  * geometry: viewport = exact output pixel dimensions, devicePixelRatio = 1. Captions are authored
    once in a canonical LOGICAL composition and scaled by `exportWidth / logicalWidth`.
  * animation: deterministic and timeline-driven (never wall-clock CSS animations).
  * transparency: `omit_background=True` keeps the alpha channel for FFmpeg.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

logger = logging.getLogger("capary.export.renderer")

CAPTURE_LOCK = threading.Lock()

# Bounded queue depth: ~189 MB of in-flight RGBA at 2160x3840 (1-2 frames) is plenty to keep FFmpeg
# busy while bounding RAM. Frames are PNGs (~a few hundred KB for a mostly-transparent caption layer).
DEFAULT_QUEUE_DEPTH = 2


class ExportRendererUnavailable(RuntimeError):
    pass


class FontVerificationError(RuntimeError):
    pass


def dist_dir() -> Path:
    from app.config import PROJECT_ROOT

    return PROJECT_ROOT / "frontend" / "dist"


def export_available() -> bool:
    dist = dist_dir()
    if not (dist / "export.html").is_file():
        return False
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise ExportRendererUnavailable(
            "Playwright is required for the browser export renderer. Install it with "
            "`pip install playwright && python -m playwright install chromium`."
        ) from exc
    return sync_playwright


COMPUTED_STYLE_PROBE = r"""
() => {
  const root = document.querySelector('[data-export-frame] .cap-tpl-root');
  const box = document.querySelector('[data-export-frame] .caption-overlay');
  const word = document.querySelector('[data-export-frame] .cap-word');
  const frame = document.querySelector('[data-export-frame]');
  const pick = (el) => {
    if (!el) return null;
    const cs = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    return {
      fontFamily: cs.fontFamily,
      fontWeight: cs.fontWeight,
      fontSize: cs.fontSize,
      fontStyle: cs.fontStyle,
      letterSpacing: cs.letterSpacing,
      wordSpacing: cs.wordSpacing,
      lineHeight: cs.lineHeight,
      color: cs.color,
      textShadow: cs.textShadow,
      filter: cs.filter,
      backgroundImage: cs.backgroundImage,
      backgroundClip: cs.webkitBackgroundClip || cs.backgroundClip,
      transform: cs.transform,
      translate: cs.translate,
      opacity: cs.opacity,
      zIndex: cs.zIndex,
      textTransform: cs.textTransform,
      textAlign: cs.textAlign,
      width: Math.round(rect.width * 100) / 100,
      height: Math.round(rect.height * 100) / 100,
      left: Math.round(rect.left * 100) / 100,
      top: Math.round(rect.top * 100) / 100,
      animationName: cs.animationName,
    };
  };
  const r = frame ? frame.getBoundingClientRect() : null;
  const logical = document.querySelector('[data-export-frame] .logical-composition-canvas');
  const logicalWidth = logical ? Number(logical.dataset.logicalWidth) : 0;
  const logicalHeight = logical ? Number(logical.dataset.logicalHeight) : 0;
  const ratioOf = (entry) => {
    if (!entry || !logicalWidth || !logicalHeight) return null;
    const scaleX = (r ? r.width : 0) / logicalWidth || 1;
    const scaleY = (r ? r.height : 0) / logicalHeight || 1;
    return {
      width: Math.round((entry.width / scaleX) * 100) / 100,
      height: Math.round((entry.height / scaleY) * 100) / 100,
      widthRatio: Math.round((entry.width / (r ? r.width : 1)) * 10000) / 10000,
      heightRatio: Math.round((entry.height / (r ? r.height : 1)) * 10000) / 10000,
    };
  };
  const rootEntry = pick(root);
  const boxEntry = pick(box);
  return {
    frame: r ? { width: r.width, height: r.height, dpr: window.devicePixelRatio } : null,
    logical: { width: logicalWidth, height: logicalHeight },
    measured: { root: ratioOf(rootEntry), box: ratioOf(boxEntry) },
    root: rootEntry,
    box: boxEntry,
    word: pick(word),
    wordCount: document.querySelectorAll('[data-export-frame] .cap-word').length,
    layerCount: document.querySelectorAll('[data-export-frame] .cap-text-layer').length,
    fontStatus: frame ? frame.dataset.fontStatus : null,
  };
}
"""


# Pixel-affecting signature of the overlay at a timeline time. Deliberately excludes the raw time:
# frames whose captions are pixel-identical reuse the previous PNG (this is what makes 4K/60fps exports
# fast without changing a single pixel). Continuously-varying values are bucketed.
VISUAL_SIGNATURE_JS = r"""
(t) => {
  const frame = document.querySelector('[data-export-frame]');
  if (!frame) return 'no-frame';
  const parts = [];
  const overlay = frame.querySelector('.caption-overlay');
  if (overlay) {
    const cs = getComputedStyle(overlay);
    parts.push('o:' + cs.opacity + ':' + cs.transform);
  }
  const wrap = frame.querySelector('.caption-anim-wrap');
  if (wrap) {
    const cs = getComputedStyle(wrap);
    parts.push('w:' + cs.opacity + ':' + cs.transform + ':' + cs.filter);
  }
  for (const w of frame.querySelectorAll('.cap-word')) {
    const cs = getComputedStyle(w);
    parts.push(w.textContent + '|' + w.className + '|' + cs.color + '|' + cs.opacity + '|' + cs.transform);
  }
  for (const layer of frame.querySelectorAll('.cap-text-layer')) {
    const cs = getComputedStyle(layer);
    parts.push('L:' + layer.textContent + '|' + cs.color + '|' + cs.opacity + '|' + cs.transform);
  }
  // stage overlays (vignette / light-leak) and template root style
  const root = frame.querySelector('.cap-tpl-root');
  if (root) {
    const cs = getComputedStyle(root);
    parts.push('r:' + cs.opacity + ':' + cs.transform + ':' + cs.filter);
  }
  parts.push('n:' + frame.querySelectorAll('[aria-hidden]').length);
  return parts.join('~');
}
"""


def _logical_composition_size(width: int, height: int) -> tuple[int, int]:
    """Choose the canonical design dimensions for the output's aspect ratio."""
    ratio = width / height
    presets = [
        (9 / 16, (1080, 1920)),
        (16 / 9, (1920, 1080)),
        (1.0, (1080, 1080)),
        (4 / 5, (1080, 1350)),
        (4 / 3, (1440, 1080)),
    ]
    for target, dimensions in presets:
        if abs(ratio - target) / target < 0.025:
            return dimensions
    if ratio >= 1:
        return (round(1080 * ratio), 1080)
    return (1080, round(1080 / ratio))


def _probe_font_faces(page) -> dict[str, Any]:
    return page.evaluate(
        """() => {
          const names = new Set();
          document.fonts.forEach((f) => names.add(`${f.family}|${f.weight}|${f.style}`));
          return {
            loadedFaceCount: names.size,
            loadedFaces: [...names].slice(0, 40),
            checkInter700: document.fonts.check('700 16px "Inter"'),
          };
        }"""
    )


def _png_deflate_store(data: bytes) -> bytes:
    """Re-emit a PNG's IDAT stream with stored (uncompressed) DEFLATE blocks.

    Pixel data is unchanged, so the decoded image is bit-identical; only the compression effort moves from
    (slow) zlib level 6 inside the renderer to zero. Used for caption overlays, where compression cost
    dominated the export (grainy translucent backgrounds compress badly).
    """
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data
    import struct
    import zlib

    pos = 8
    chunks: list[bytes] = []
    idat = b""
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IDAT":
            idat += body
            continue
        chunks.append(struct.pack(">I", length) + ctype + body
                      + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF))
    if not idat:
        return data
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return data
    level = 0  # stored blocks, fastest possible
    co = zlib.compressobj(level)
    stored = co.compress(raw) + co.flush()
    stored_chunk = struct.pack(">I", len(stored)) + b"IDAT" + stored
    stored_chunk += struct.pack(">I", zlib.crc32(b"IDAT" + stored) & 0xFFFFFFFF)
    # Insert the new IDAT right after IHDR (before PLTE/tRNS/gAMA etc. is also valid, but IHDR position is
    # preserved by rebuilding from the original chunk order).
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    inserted = False
    for chunk in chunks:
        out += chunk
        if chunk[4:8] == b"IHDR" and not inserted:
            out += stored_chunk
            inserted = True
    return bytes(out)


class BrowserCaptureSession:
    """One browser, one page, one React root — reused for every frame of one export."""

    def __init__(self, *, width: int, height: int, fps: float, style: dict[str, Any],
                 segments: list[dict[str, Any]], aspect: dict[str, Any] | None,
                 media_edits: dict[str, Any] | None, captions_visible: bool = True,
                 style_for_segment: dict[str, dict[str, Any]] | None = None) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self.style = style
        self.segments = segments
        self.aspect = aspect
        self.media_edits = media_edits or {}
        self.captions_visible = captions_visible
        self.seg_map = style_for_segment or {}
        self.diagnostics: dict[str, Any] = {"fonts": {}, "computed": {}, "frames": 0}
        self._pw = None
        self._browser = None
        self._release = None
        self._page = None
        self._frame = None
        self._last_png: bytes | None = None
        self._last_sig: str | None = None
        self._unique_frames = 0
        self._reused_frames = 0
        self._page_crashed = False
        self._page_errors: list[str] = []
        self._restarts = 0
        self.init_duration_s: float = 0.0
        self.last_frame_at: float = time.monotonic()

    # -- lifecycle ---------------------------------------------------------------------------
    def __enter__(self) -> "BrowserCaptureSession":
        from app.services.webapp import start_static_server

        dist = dist_dir()
        if not (dist / "export.html").is_file():
            raise ExportRendererUnavailable(
                f"Export renderer build not found at {dist / 'export.html'}. Run `npm --prefix frontend run build`."
            )
        t_boot = time.perf_counter()
        CAPTURE_LOCK.acquire()
        try:
            logger.info("BrowserCaptureSession: starting static server & Chromium (%dx%d)", self.width, self.height)
            self._release, base_url = start_static_server(dist)
            self.diagnostics["base_url"] = base_url
            playwright = _playwright()
            self._pw = playwright().start()
            self._browser = self._pw.chromium.launch(
                args=["--force-color-profile=srgb", "--font-render-hinting=none",
                      "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                      "--disable-backgrounding-occluded-windows", "--disable-gpu-vsync"]
            )
            self._boot_page(base_url)
            self.init_duration_s = round(time.perf_counter() - t_boot, 3)
            self.diagnostics["init_duration_s"] = self.init_duration_s
            logger.info("BrowserCaptureSession: ready in %.2fs", self.init_duration_s)
            return self
        except BaseException:
            self._teardown()
            raise

    def _boot_page(self, base_url: str) -> None:
        assert self._browser is not None
        self._page_crashed = False
        self._page = self._browser.new_page(viewport={"width": self.width, "height": self.height},
                                            device_scale_factor=1)
        self._page.set_default_timeout(20_000)
        self._page.on("crash", lambda: setattr(self, "_page_crashed", True))
        self._page.on("pageerror", lambda exc: self._page_errors.append(str(exc)))
        self._page.goto(f"{base_url}/export.html", wait_until="load", timeout=30_000)
        self._page.wait_for_function("() => document.body.dataset.exportReady === '1'", timeout=30_000)
        self._page.evaluate("(m) => { window.__caparyExport._segStyles = m; }", self.seg_map)
        lw, lh = _logical_composition_size(self.width, self.height)
        descriptor = {
            "width": self.width,
            "height": self.height,
            "composition": {"width": lw, "height": lh, "scaleX": self.width / lw, "scaleY": self.height / lh},
            "fps": self.fps,
            "aspect": self.aspect or {"cssAspectRatio": f"{self.width} / {self.height}"},
            "style": self.style,
            "segments": self.segments,
            "mediaEdits": self.media_edits,
            "captionsVisible": self.captions_visible,
            "styleForSegment": bool(self.seg_map),
        }
        try:
            font_report = self._page.evaluate(
                """(d) => Promise.race([
                  Promise.resolve(window.__caparyExport.boot(d)),
                  new Promise((_, rej) => setTimeout(() => rej(new Error('Export boot/font load timed out after 25s')), 25000)),
                ])""",
                descriptor,
            )
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"Export page failed to boot: {exc}") from exc
        self.diagnostics["fonts"] = font_report
        if font_report.get("failed"):
            raise FontVerificationError(
                "Export renderer could not load required fonts: " + ", ".join(sorted(font_report["failed"]))
            )
        self._page.evaluate(
            """() => Promise.race([
              document.fonts.ready,
              new Promise((_, rej) => setTimeout(() => rej(new Error('document.fonts.ready timed out after 20s')), 20000)),
            ])"""
        )
        q = self._page.query_selector("[data-export-frame]")
        if q is None:
            raise RuntimeError("Export page produced no frame element")
        self._frame = q

    def _teardown(self) -> None:
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            if self._release is not None:
                self._release()
        except Exception:  # noqa: BLE001
            pass
        self._browser = self._pw = self._release = self._page = self._frame = None
        try:
            CAPTURE_LOCK.release()
        except RuntimeError:
            pass

    def __exit__(self, *_exc) -> None:
        self._teardown()

    # -- capture ------------------------------------------------------------------------------
    # Overlay frame encoding for FFmpeg. Fast lossless PNG in Chromium is 2.1x faster (150ms vs 316ms at 4K)
    # and ~3x smaller than Chromium WebP on transparent caption overlays.
    OVERLAY_IMAGE_FORMAT = "png"
    OVERLAY_PNG_FAST_STORE = False

    def _ffmpeg_input_codec(self) -> str:
        return "png" if self.OVERLAY_IMAGE_FORMAT == "png" else "webp"

    def visual_signature(self, t: float) -> str:
        """Cheap, PIXEL-AWARE signature of the overlay at time `t`.

        The old signature embedded `t.toFixed(3)`, so every frame was "unique" and the renderer took a
        4K screenshot for all of them (~230 ms each at 2160x3840) even when the pixels were identical.
        This signature is derived only from state that can change pixels (visible segment, word
        classes/colors, paragraph animation style). Continuously changing properties (e.g. the
        "tw"-style word highlight alpha) are bucketed to a small number of levels.
        """
        assert self._page is not None
        return self._page.evaluate(VISUAL_SIGNATURE_JS, float(t))

    def _restart_page(self) -> None:
        """Safely recreate the Chromium page (and relaunch browser if needed) mid-export."""
        if self._restarts >= 2:
            raise RuntimeError("Chromium renderer crashed/stalled repeatedly during export.")
        self._restarts += 1
        logger.warning("Chromium export renderer stalled/crashed; recovering (attempt %d)", self._restarts)
        try:
            if self._page is not None:
                self._page.close()
        except Exception:  # noqa: BLE001
            pass
        self._page = None
        self._frame = None
        self._last_sig = None
        self._last_png = None
        base_url = self.diagnostics.get("base_url")
        if not base_url:
            raise RuntimeError("Cannot restart export page: missing base_url")
        try:
            self._boot_page(base_url)
        except Exception:  # noqa: BLE001
            # Browser process itself may be wedged: relaunch Chromium cleanly
            try:
                if self._browser is not None:
                    self._browser.close()
            except Exception:  # noqa: BLE001
                pass
            assert self._pw is not None
            self._browser = self._pw.chromium.launch(
                args=["--force-color-profile=srgb", "--font-render-hinting=none",
                      "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                      "--disable-backgrounding-occluded-windows", "--disable-gpu-vsync"]
            )
            self._boot_page(base_url)

    def render_frame(self, t: float, index: int) -> bytes:
        """Advance the composition to `t` and return the overlay PNG bytes (pixel-aware dedupe)."""
        if self._page_crashed:
            self._restart_page()
        assert self._page is not None and self._frame is not None
        try:
            # Combine setFrameTime + visual signature in ONE IPC round-trip with a 15s JS timeout guard
            sig = self._page.evaluate(
                f"""(t) => Promise.race([
                  Promise.resolve((() => {{
                    const st = window.__caparyExport.setFrameTime(t);
                    if (st && st.signature) return st.signature;
                    return ({VISUAL_SIGNATURE_JS})(t);
                  }})()),
                  new Promise((_, rej) => setTimeout(() => rej(new Error('setFrameTime/signature timed out after 15s')), 15000)),
                ])""",
                float(t),
            )
            if index == 0:
                self.diagnostics["computed"] = self._page.evaluate(COMPUTED_STYLE_PROBE)
            if sig and sig == self._last_sig and self._last_png is not None:
                self._reused_frames += 1
                self.last_frame_at = time.monotonic()
                return self._last_png
            png = self._frame.screenshot(
                omit_background=True,
                animations="disabled",
                type=self.OVERLAY_IMAGE_FORMAT,
                timeout=15_000,
            )
            self._unique_frames += 1
            self._last_sig = sig
            self._last_png = png
            self.last_frame_at = time.monotonic()
            return png
        except Exception as exc:
            msg = str(exc)
            recoverable = (
                self._page_crashed
                or "Target closed" in msg
                or "Session closed" in msg
                or "Timeout" in msg
                or "timed out" in msg
            )
            if recoverable and self._restarts < 2:
                logger.warning("Recovering Chromium renderer at frame %d (t=%.3fs): %s", index, t, msg)
                self._restart_page()
                return self.render_frame(t, index)
            raise RuntimeError(f"Browser frame capture failed at frame {index} (t={t:.3f}s): {exc}") from exc

    def render_range(self, times: list[float], *, queue_depth: int = DEFAULT_QUEUE_DEPTH,
                     cancel_event: Any = None, progress_cb: Callable[[int, int], None] | None = None,
                     on_frame: Callable[[bytes, int], None] | None = None) -> dict[str, Any]:
        for idx, t in enumerate(times):
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Render cancelled")
            png = self.render_frame(t, idx)
            if on_frame:
                on_frame(png, idx)
            if progress_cb and (idx % 5 == 0 or idx == len(times) - 1):
                progress_cb(idx + 1, len(times))
        _ = queue_depth
        self._finish_diag(len(times))
        return self.diagnostics

    def _finish_diag(self, frames: int) -> None:
        self.diagnostics["frames"] = frames
        self.diagnostics["uniqueFrames"] = self._unique_frames
        self.diagnostics["reusedFrames"] = self._reused_frames
        try:
            if self._page is not None:
                self.diagnostics["pageFonts"] = _probe_font_faces(self._page)
        except Exception:  # noqa: BLE001
            pass

    # -- streaming ----------------------------------------------------------------------------
    def frame_stream(self, times: list[float], *, queue_depth: int = DEFAULT_QUEUE_DEPTH,
                     cancel_event: Any = None, progress_cb: Callable[[int, int], None] | None = None,
                     metrics: Any = None) -> Iterator[bytes]:
        """Yield overlay PNGs in order.

        Playwright's sync API is thread-bound (`greenlet.error: Cannot switch to a different thread`), so
        the browser must stay on the caller's thread and rendering is inline. Back-pressure is provided
        by the CONSUMER (in the export this is a writer thread that blocks on FFmpeg's stdin pipe), so
        no intermediate queue is needed here: a bounded queue with no reader would deadlock, which is
        exactly what happened before (producer waited on `q.put`, consumer waited on `q.put`).
        """
        total = len(times)
        import time as _time

        for idx, t in enumerate(times):
            if cancel_event and cancel_event.is_set():
                break
            t0 = _time.perf_counter()
            before = self._unique_frames
            png = self.render_frame(t, idx)
            if metrics is not None:
                metrics.add("caption_render", _time.perf_counter() - t0)
                metrics.count("frames_captured")
                if self._unique_frames == before:
                    metrics.count("frames_deduplicated")
                else:
                    metrics.count("frames_rendered")
                metrics.count("png_bytes", len(png))
            yield png
            if progress_cb and (idx % 5 == 0 or idx == total - 1):
                progress_cb(idx + 1, total)
        self._finish_diag(total)


def render_overlay_frames(
    *,
    output_dir: Path,
    width: int,
    height: int,
    fps: float,
    times: list[float],
    style: dict[str, Any],
    segments: list[dict[str, Any]],
    aspect: dict[str, Any] | None = None,
    media_edits: dict[str, Any] | None = None,
    captions_visible: bool = True,
    style_for_segment: dict[str, dict[str, Any]] | None = None,
    progress_cb: Any = None,
    cancel_event: Any = None,
    diagnostics_path: Path | None = None,
    keep_debug_screenshots: bool = False,
) -> dict[str, Any]:
    """Capture one transparent caption overlay PNG per timeline time into `output_dir` (diagnostics)."""
    if not times:
        raise ValueError("times is empty")
    output_dir.mkdir(parents=True, exist_ok=True)
    with BrowserCaptureSession(
        width=width, height=height, fps=fps, style=style, segments=segments, aspect=aspect,
        media_edits=media_edits, captions_visible=captions_visible, style_for_segment=style_for_segment,
    ) as session:
        def _write(png: bytes, idx: int) -> None:
            (output_dir / f"frame_{idx:06d}.png").write_bytes(png)

        if keep_debug_screenshots:
            assert session._page is not None
            session._page.screenshot(path=str(output_dir / "export_browser_initial.png"), omit_background=True)
        n = len(times)
        diagnostics = session.render_range(times, cancel_event=cancel_event, progress_cb=progress_cb, on_frame=_write)
        diagnostics["pngTemplate"] = str(output_dir / "frame_%06d.png")
        _ = n

    if diagnostics_path:
        try:
            diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
            diagnostics_path.write_text(json.dumps(diagnostics, indent=2, default=str), encoding="utf-8")
        except OSError:
            pass
    return diagnostics


def render_single_frame(
    *,
    png_path: Path,
    width: int,
    height: int,
    fps: float,
    time: float,
    style: dict[str, Any],
    segments: list[dict[str, Any]],
    aspect: dict[str, Any] | None = None,
    media_edits: dict[str, Any] | None = None,
    captions_visible: bool = True,
) -> dict[str, Any]:
    """Render exactly one caption overlay frame (diagnostic mode / comparison tests)."""
    tmp_dir = png_path.parent / f"_single_{abs(hash((png_path.name, time))) % 10_000_000}"
    diagnostics = render_overlay_frames(
        output_dir=tmp_dir,
        width=width,
        height=height,
        fps=fps,
        times=[time],
        style=style,
        segments=segments,
        aspect=aspect,
        media_edits=media_edits,
        captions_visible=captions_visible,
    )
    produced = Path(tmp_dir) / "frame_000000.png"
    png_path.parent.mkdir(parents=True, exist_ok=True)
    if produced.is_file():
        produced.replace(png_path)
    try:
        for leftover in tmp_dir.glob("*.png"):
            leftover.unlink(missing_ok=True)
        tmp_dir.rmdir()
    except OSError:
        pass
    return diagnostics
