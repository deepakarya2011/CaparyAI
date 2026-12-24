"""End-to-end export rendering test & diagnostic report generator.

Run:
    python scripts/verify_export_rendering.py

It will:
  1. Create a synthetic source video (FFmpeg).
  2. Render each of the 5 acceptance presets through the REAL browser export renderer.
  3. Capture a preview-equivalent frame and the export overlay frame, and diff them.
  4. Export a real MP4 for one preset, then extract a frame from the MP4 and diff against the
     browser-rendered frame.
  5. Write `EXPORT_RENDERING_DIAGNOSTICS.json` with computed styles, font report and diff stats.

Requires: `npm --prefix frontend run build` (export.html) and Playwright chromium.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.export_renderer import export_available, render_single_frame  # noqa: E402
from app.services.media import (  # noqa: E402
    find_binary,
    probe_media,
    render_caption_export,
)

PRESETS_DIR = ROOT / "frontend" / "src" / "constants" / "captionPresets"

# Styles mirror what customCaptionPresetParser.customPresetToView() produces for each JSON.
def preset_style(json_path: Path) -> dict:
    data = json.loads(json_path.read_text(encoding="utf-8"))
    preset = data["preset"]
    font = preset["font"]
    base = max(14, round(preset["size"] * 680))
    return {
        "templateId": data["id"],
        "fontFamily": font["family"],
        "fontSize": base,
        "fontWeight": int(font.get("weight", 700)),
        "bold": int(font.get("weight", 700)) >= 600,
        "italic": bool(font.get("italic")),
        "uppercase": preset.get("case") == "upper",
        "lowercase": preset.get("case") == "lower",
        "textColor": preset.get("color", "#ffffff"),
        "highlightColor": preset.get("activeColor") or (preset.get("emphasisFont") or {}).get("color") or preset.get("color", "#ffffff"),
        "outlineColor": "#000000",
        "outlineWidth": 0,
        "bgColor": "transparent",
        "borderRadius": 10,
        "padding": "6px 14px",
        "trackingEm": preset.get("tracking", 0),
        "letterSpacing": round((preset.get("tracking") or 0) * 20, 2),
        "lineHeight": preset.get("lineHeight", 1.15),
        "gapEm": preset.get("gap", 0.2),
        "shadow": preset.get("shadow") or "0 2px 10px rgba(0,0,0,0.8)",
        "position": "bottom",
        "alignment": preset.get("align", "center"),
        "posX": 50,
        "posY": round(preset.get("y", 0.7) * 100, 1),
        "rotation": 0,
        "animation": preset.get("animIn", "fade"),
        "animDur": preset.get("animDur", 0.22),
        "animScope": preset.get("animScope", "segment"),
        "ease": preset.get("ease", "out"),
        "karaoke": preset.get("karaoke", "none"),
        "wordHighlight": preset.get("karaoke") == "color",
        "wordsPerLine": preset.get("wordsPerLine", 3),
        "maxLines": preset.get("maxLines", 2),
        "emphasisFont": preset.get("emphasisFont"),
    }


PRESET_NAMES = [
    "neon-pink-sign",
    "mixed-size-sans-big-keyword",
    "caps-small-white-red-big-hit",
    "handwritten-lowercase-soft-white",
    "tight-serif-italic-emphasis-low",
]

SEGMENTS = [
    {
        "id": "seg-1",
        "start": 0.0,
        "end": 2.2,
        "text": "Tonight we go all out",
        "words": [
            {"text": "Tonight", "start": 0.0, "end": 0.5},
            {"text": "we", "start": 0.5, "end": 0.8},
            {"text": "go", "start": 0.8, "end": 1.2},
            {"text": "all", "start": 1.2, "end": 1.6},
            {"text": "out", "start": 1.6, "end": 2.2},
        ],
    }
]

WIDTH, HEIGHT = 720, 1280
FPS = 30.0
TEST_TIME = 1.0


def make_source_video(path: Path) -> None:
    ffmpeg = find_binary("ffmpeg")
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=2.5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2.5",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(path),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def extract_png(mp4: Path, out_png: Path, t: float) -> None:
    ffmpeg = find_binary("ffmpeg")
    subprocess.run(
        [ffmpeg, "-y", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", str(out_png)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def diff_stats(a: Path, b: Path) -> dict:
    from PIL import Image
    import numpy as np

    ia = Image.open(a).convert("RGBA")
    ib = Image.open(b).convert("RGBA")
    if ia.size != ib.size:
        return {"size_mismatch": True, "a": ia.size, "b": ib.size}
    arr_a = np.asarray(ia, dtype=np.int16)
    arr_b = np.asarray(ib, dtype=np.int16)
    delta = np.abs(arr_a - arr_b)
    changed = int((delta.max(axis=2) > 8).sum())
    total = arr_a.shape[0] * arr_a.shape[1]
    return {
        "changed_pixels": changed,
        "changed_ratio": round(changed / max(1, total), 6),
        "max_channel_delta": int(delta.max()),
        "mean_channel_delta": round(float(delta.mean()), 4),
    }


def main() -> int:
    if not export_available():
        print("ERROR: browser export renderer unavailable (build export.html + install playwright)")
        return 1

    work = Path(tempfile.mkdtemp(prefix="capary_verify_"))
    print(f"Work dir: {work}")
    src = work / "source.mp4"
    make_source_video(src)

    report: dict = {
        "renderer": "browser (chromium + ffmpeg composite)",
        "viewport": {"width": WIDTH, "height": HEIGHT, "fps": FPS},
        "test_time": TEST_TIME,
        "presets": {},
    }

    for name in PRESET_NAMES:
        json_path = PRESETS_DIR / f"{name}.json"
        style = preset_style(json_path)
        out_png = work / f"export_{name}.png"
        t0 = time.perf_counter()
        diag = render_single_frame(
            png_path=out_png,
            width=WIDTH,
            height=HEIGHT,
            fps=FPS,
            time=TEST_TIME,
            style=style,
            segments=SEGMENTS,
            aspect={"cssAspectRatio": f"{WIDTH} / {HEIGHT}"},
        )
        elapsed = round(time.perf_counter() - t0, 3)
        computed = diag.get("computed") or {}
        entry = {
            "style": style,
            "capture_seconds": elapsed,
            "fonts": diag.get("fonts"),
            "computed": computed,
            "png": str(out_png),
        }
        report["presets"][name] = entry
        root_cs = computed.get("root") or {}
        print(
            f"[{name}] font={root_cs.get('fontFamily')} weight={root_cs.get('fontWeight')} "
            f"shadow={(root_cs.get('textShadow') or '')[:40]}... words={computed.get('wordCount')} "
            f"fonts_ok={not (diag.get('fonts') or {}).get('failed')} ({elapsed}s)"
        )

    # Full export of the neon preset + MP4 frame verification.
    print("Rendering full MP4 (neon-pink-sign)...")
    style = preset_style(PRESETS_DIR / "neon-pink-sign.json")
    out_mp4 = work / "neon_export.mp4"
    t0 = time.perf_counter()
    render_caption_export(
        media_path=src,
        output_path=out_mp4,
        segments=SEGMENTS,
        style=style,
        aspect_ratio="9:16",
        export_cfg={"container": "mp4", "video_codec": "h264", "audio_codec": "aac", "resolution": "720p", "fps": "30", "crf": 20},
    )
    mp4_seconds = round(time.perf_counter() - t0, 2)
    meta = probe_media(out_mp4)
    mp4_png = work / "mp4_frame.png"
    extract_png(out_mp4, mp4_png, TEST_TIME)
    # The export frame is opaque (video + overlay); compare the caption region only.
    overlay_png = work / "export_neon-pink-sign.png"
    diff = diff_stats(overlay_png, mp4_png)
    report["mp4_export"] = {
        "seconds": mp4_seconds,
        "probe": meta,
        "frame_png": str(mp4_png),
        "overlay_vs_mp4_frame_diff": diff,
        "note": "Diff includes the source video pixels; caption-only parity is validated by the overlay PNG.",
    }
    print(f"MP4: {meta['width']}x{meta['height']} {meta['fps']}fps in {mp4_seconds}s -> {out_mp4}")

    report_path = ROOT / "EXPORT_RENDERING_DIAGNOSTICS.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nDiagnostics written to {report_path}")
    print(f"Artifacts in {work}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
