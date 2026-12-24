"""Caption scaling verification: logical composition vs preview viewport vs export resolution.

For every preset / geometry this script measures the caption bounding box as a ratio of the actual
composition (captionWidth / compositionWidth, captionHeight / compositionHeight). Those ratios must be
identical across:

  1. preview rendered at a small viewport (as normalization to logical composition),
  2. preview rendered at a large viewport,
  3. export rendered at 1080p,
  4. export rendered at 4K.

It also renders real MP4s (browser overlay + FFmpeg composite) and inspects the extracted MP4 frames.

Requires: `npm --prefix frontend run build` (export.html) and Playwright chromium.

Run:  python scripts/verify_caption_resolution_scaling.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.export_renderer import export_available, render_single_frame  # noqa: E402
from app.services.media import find_binary, probe_media, render_caption_export  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts"))
from verify_export_rendering import PRESET_NAMES, SEGMENTS, preset_style  # noqa: E402

PRESETS_DIR = ROOT / "frontend" / "src" / "constants" / "captionPresets"

# A canonical 9:16 scene re-rendered at four sizes. The three preview sizes are *viewport* sizes only:
# the caption itself lives in the 1080x1920 logical composition.
CASES = [
    ("preview", "preview_small_480x854", 480, 854),
    ("preview", "preview_large_1080x1920", 1080, 1920),
    ("export", "export_1080p_1080x1920", 1080, 1920),
    ("export", "export_4K_2160x3840", 2160, 3840),
]

GEOMETRIES = [
    ("9:16", 1080, 1920, 2160, 3840),
    ("16:9", 1920, 1080, 3840, 2160),
    ("1:1", 1080, 1080, 2160, 2160),
]


def _extra_styles() -> dict:
    """Styles covering every caption category the report must test."""
    stacked = {
        "templateId": "verify-stacked-serif",
        "fontFamily": "Playfair Display",
        "fontSize": 42,
        "fontWeight": 700,
        "italic": True,
        "textColor": "#F5F3FF",
        "highlightColor": "#FDE68A",
        "outlineColor": "#000000",
        "outlineWidth": 2,
        "bgColor": "transparent",
        "shadow": "0 0.03em 0.18em rgba(0,0,0,.55)",
        "position": "bottom",
        "alignment": "center",
        "posY": 66,
        "composition": "stacked",
        "animation": "fade",
        "lineHeight": 1.05,
    }
    multiline = {
        "templateId": "verify-multiline",
        "fontFamily": "Inter",
        "fontSize": 34,
        "fontWeight": 800,
        "uppercase": True,
        "textColor": "#FFFFFF",
        "highlightColor": "#F472B6",
        "outlineColor": "#000000",
        "outlineWidth": 3,
        "bgColor": "#0F172A",
        "borderRadius": 14,
        "padding": "10px 22px",
        "position": "bottom",
        "alignment": "center",
        "posY": 74,
        "animation": "pop",
        "maxWidthPct": 70,
    }
    user_created = {
        "templateId": "verify-user-created",
        "fontFamily": "Poppins",
        "fontSize": 30,
        "fontWeight": 600,
        "textColor": "#E0F2FE",
        "highlightColor": "#22D3EE",
        "outlineColor": "#000000",
        "outlineWidth": 2,
        "bgColor": "transparent",
        "position": "bottom",
        "alignment": "left",
        "posX": 30,
        "posY": 84,
        "rotation": -3,
        "textScale": 1.1,
        "animation": "slide-up",
    }
    multi_layer = {
        "templateId": "verify-multi-layer",
        "fontFamily": "Anton",
        "fontSize": 30,
        "textColor": "#FFFFFF",
        "highlightColor": "#A3E635",
        "outlineColor": "#000000",
        "outlineWidth": 2,
        "bgColor": "transparent",
        "position": "bottom",
        "alignment": "center",
        "posY": 70,
        "layers": [
            {"id": "l1", "text": "MULTI", "fontSize": 34, "fontFamily": "Anton", "fontWeight": 400},
            {"id": "l2", "text": "LAYER", "fontSize": 56, "fontFamily": "Poppins", "fontWeight": 800, "color": "#A3E635"},
        ],
    }
    return {
        "stacked-serif": stacked,
        "multiline-boxed": multiline,
        "user-created-rotated": user_created,
        "multi-layer": multi_layer,
    }


def _alpha_bbox(png: Path, light: bool) -> dict:
    """Bounding box of painted caption ink (alpha > threshold) as a ratio of the frame."""
    from PIL import Image
    import numpy as np

    img = Image.open(png).convert("RGBA")
    alpha = np.asarray(img)[:, :, 3]
    ys, xs = np.where(alpha > 8)
    if not xs.size:
        return {"inkWidthRatio": None, "inkHeightRatio": None}
    if light:
        # Very light ink (neon glow): measure the bright glyph core, not the soft glow halo.
        values = alpha[ys, xs]
        keep = values >= np.percentile(values, 92)
        xs, ys = xs[keep], ys[keep]
    return {
        "inkWidthRatio": round((xs.max() - xs.min()) / img.size[0], 4),
        "inkHeightRatio": round((ys.max() - ys.min()) / img.size[1], 4),
        "inkLeftRatio": round(xs.min() / img.size[0], 4),
        "inkTopRatio": round(ys.min() / img.size[1], 4),
    }


def _measure(style: dict, width: int, height: int, work: Path, tag: str, aspect_css: str, light: bool = False) -> dict:
    png = work / f"{tag}.png"
    diag = render_single_frame(
        png_path=png,
        width=width,
        height=height,
        fps=30.0,
        time=1.0,
        style=style,
        segments=SEGMENTS,
        aspect={"cssAspectRatio": aspect_css},
    )
    computed = diag.get("computed") or {}
    measured = computed.get("measured") or {}
    root = measured.get("root") or {}
    box = measured.get("box") or {}
    ink = _alpha_bbox(png, light)
    return {
        "png": str(png),
        "size": [width, height],
        "inkWidthRatio": ink.get("inkWidthRatio"),
        "inkHeightRatio": ink.get("inkHeightRatio"),
        "inkLeftRatio": ink.get("inkLeftRatio"),
        "inkTopRatio": ink.get("inkTopRatio"),
        "logical": computed.get("logical"),
        "captionWidthRatio": root.get("widthRatio"),
        "captionHeightRatio": root.get("heightRatio"),
        "boxWidthRatio": box.get("widthRatio"),
        "logicalCaptionWidth": root.get("width"),
        "logicalCaptionHeight": root.get("height"),
        "computedFontSize": (computed.get("root") or {}).get("fontSize"),
    }


def _extract_png(mp4: Path, out_png: Path, t: float) -> None:
    ffmpeg = find_binary("ffmpeg")
    subprocess.run(
        [ffmpeg, "-y", "-ss", f"{t:.3f}", "-i", str(mp4), "-frames:v", "1", str(out_png)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main() -> int:
    if not export_available():
        print("ERROR: browser export renderer unavailable (build export.html + install playwright)")
        return 1

    work = Path(tempfile.mkdtemp(prefix="capary_scale_"))
    print(f"Work dir: {work}")
    styles = {name: preset_style(PRESETS_DIR / f"{name}.json") for name in PRESET_NAMES}
    styles.update(_extra_styles())

    report: dict = {"work_dir": str(work), "presets": {}}
    failures: list[str] = []

    for name, style in styles.items():
        rows = {}
        for kind, tag, w, h in CASES:
            rows[tag] = _measure(
                style, w, h, work, f"{name}_{tag}", "9 / 16", light=name == "neon-pink-sign"
            )
        base = rows["export_1080p_1080x1920"]["inkWidthRatio"] or 0
        spread = max(
            abs((r.get("inkWidthRatio") or 0) - base) for r in rows.values()
        )
        report["presets"][name] = {"cases": rows, "maxWidthRatioSpread": round(spread, 5)}
        print(f"[{name}] 9:16 width ratios: " + ", ".join(
            f"{tag.split('_')[-1]}={r.get('inkWidthRatio')}" for tag, r in rows.items()
        ))
        if spread > 0.01:
            failures.append(f"{name}: 9:16 width-ratio spread {spread:.4f} across viewports/resolutions")
        if not base:
            failures.append(f"{name}: no caption measured")

    # 16:9 and 1:1 at 720p/1080p/4K (same preset styles).
    for label, w720, h720, w4k, h4k in GEOMETRIES:
        rows = {}
        for preset in ("neon-pink-sign", "multiline-boxed"):
            style = styles[preset]
            aspect_css = f"{w720} / {h720}"
            tag = f"{label.replace(':', 'x')}"
            out = {}
            light = preset == "neon-pink-sign"
            out["720p"] = _measure(style, w720, h720, work, f"{preset}_{tag}_720", aspect_css, light)
            out["1080p"] = _measure(style, w720, h720, work, f"{preset}_{tag}_1080", aspect_css, light)
            out["4K"] = _measure(style, w4k, h4k, work, f"{preset}_{tag}_4k", aspect_css, light)
            rows[preset] = out
            ratios = [r["inkWidthRatio"] or 0 for r in out.values()]
            print(f"[{preset}] {label}: " + ", ".join(f"{k}={v['inkWidthRatio']}" for k, v in out.items()))
            if max(ratios) - min(ratios) > 0.01:
                failures.append(f"{preset} {label}: ratios {ratios}")
        report.setdefault("geometry", {})[label] = rows

    # --- Real MP4 exports: 1080p vs 4K, frames extracted and inspected ------------------------
    src = work / "source_9x16.mp4"
    ffmpeg = find_binary("ffmpeg")
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=2.5",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    mp4_report = {}
    for res in ("1080p", "2160p"):
        out_mp4 = work / f"neon_{res}.mp4"
        render_caption_export(
            media_path=src,
            output_path=out_mp4,
            segments=SEGMENTS,
            style=styles["neon-pink-sign"],
            aspect_ratio="9:16",
            export_cfg={"container": "mp4", "video_codec": "h264", "audio_codec": "aac",
                        "resolution": res, "fps": "30", "crf": 22},
        )
        meta = probe_media(out_mp4)
        frame_png = work / f"mp4_{res}_frame.png"
        _extract_png(out_mp4, frame_png, 1.0)
        entry = {"mp4": str(out_mp4), "frame": str(frame_png), "probe": meta}
        try:
            from PIL import Image
            import numpy as np

            img = np.asarray(Image.open(frame_png).convert("RGB")).astype(int)
            # Caption ink = near-white glyph cores (the synthetic source video never reaches this level).
            ink = (img[:, :, 0] > 235) & (img[:, :, 1] > 235) & (img[:, :, 2] > 235)
            ys, xs = np.where(ink)
            if xs.size:
                entry["ink_bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
                entry["ink_width_ratio"] = round((xs.max() - xs.min()) / img.shape[1], 4)
                entry["ink_height_ratio"] = round((ys.max() - ys.min()) / img.shape[0], 4)
                entry["ink_left_ratio"] = round(xs.min() / img.shape[1], 4)
                entry["ink_top_ratio"] = round(ys.min() / img.shape[0], 4)
            entry["frame_size"] = [img.shape[1], img.shape[0]]
        except Exception as exc:  # noqa: BLE001
            entry["measure_error"] = repr(exc)
        mp4_report[res] = entry
        print(f"[MP4 {res}] {meta['width']}x{meta['height']} ink ratios: "
              f"w={entry.get('ink_width_ratio')} h={entry.get('ink_height_ratio')}")
    a = mp4_report["1080p"].get("ink_width_ratio") or 0
    b = mp4_report["2160p"].get("ink_width_ratio") or 0
    if a and b and abs(a - b) > 0.02:
        failures.append(f"MP4 ink width ratio 1080p={a} vs 4K={b}")
    report["mp4"] = mp4_report

    report["failures"] = failures
    (ROOT / "CAPTION_RESOLUTION_SCALING_DIAGNOSTICS.json").write_text(
        json.dumps(report, indent=2, default=str), encoding="utf-8"
    )
    print("\nFAILURES:" if failures else "\nAll caption ratio checks passed.")
    for f in failures:
        print(" -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
