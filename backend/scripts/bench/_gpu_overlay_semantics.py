"""Probe overlay_cuda semantics that the export graph depends on.

The export draws captions authored at the LOGICAL composition size (e.g. 1080x1920)
over the source, then scales/pads to the output. Two questions must be answered by
measurement, not assumption:

  Q1  sizes: can overlay_cuda composite an overlay SMALLER than the base frame
      (top-left anchored, like `overlay=0:0`)? Does `eof_action=repeat` work?
  Q2  alpha: does overlay_cuda ACTUALLY blend yuva420p alpha, or does it ignore it?

Method: a known 2-colour base (red left / blue right) and a 50%-white overlay verify
that pixels OUTSIDE the overlay stay exact, and INSIDE the overlay are blended.
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

tmp = Path(tempfile.gettempdir())
SRC = Path(r"d:\Projects\caparyAi\CaparyAI v1\backend\storage\uploads\c2a2563f5fde.mov")
BASE_W, BASE_H = 1280, 720
OV_W, OV_H = 640, 360          # smaller than the base, like 1080x1920 over 2160x3840

# base: red 0-640, blue 640-1280 (yuv420p-safe pure colours)
base = Image.new("RGB", (BASE_W, BASE_H), (255, 0, 0))
base.paste((0, 0, 255), (640, 0, 1280, 720))
base_png = tmp / "sem_base.png"
base.save(base_png)

# overlay: half opaque white on the left, fully transparent on the right
ov = Image.new("RGBA", (OV_W, OV_H), (0, 0, 0, 0))
ov.paste((255, 255, 255, 128), (0, 0, OV_W // 2, OV_H))
ov_png = tmp / "sem_ov.png"
ov.save(ov_png)

raw = tmp / "sem_ov.raw"
subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-y", "-i", str(ov_png),
                "-vf", "format=yuva420p", "-f", "rawvideo", "-pix_fmt", "yuva420p", str(raw)],
               check=True, capture_output=True)


def probe(label, graph):
    out = tmp / f"sem_{label}.png"
    cmd = [
        "ffmpeg", "-hide_banner", "-v", "error", "-y",
        # a real cuda-decoded video input so scale_cuda initialises AND provides timestamps
        "-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-t", "1", "-i", str(SRC),
        "-i", str(ov_png),
        "-filter_complex", graph, "-map", "[v]", "-frames:v", "1", "-update", "1", str(out),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        err = [ln for ln in p.stderr.splitlines() if ln.strip()][-1:] or ["?"]
        print(f"[{label}] FAILED rc={p.returncode}: {err[0][:220]}")
        return None
    img = Image.open(out).convert("RGB")
    px = img.load()
    size = img.size
    samples = {
        "inside_opaque(100,100)": px[100, 100],    # overlay white a=0.5 over red -> pink
        "inside_transparent(500,100)": px[500, 100],  # overlay a=0 over red -> red
        "outside(700,100)": px[700, 100],          # outside overlay -> blue
        "bottom_outside(100,700)": px[100, 700],   # below overlay (base taller) -> red
    }
    print(f"[{label}] size={size}")
    for k, v in samples.items():
        print(f"        {k}: {v}")
    return samples


print("== CPU reference: overlay=0:0 (eof_action=repeat), then scale+pad ==")
probe("cpu", (
    "[0:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,format=yuv420p,setsar=1[src];"
    "[1:v]format=rgba,scale=640:360:flags=bicubic[png];"
    "[src][png]overlay=0:0:eof_action=repeat:shortest=0,"
    "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2:black,"
    "setsar=1,format=yuv420p[v]"
).replace("[v]", "[v]"))

# graph above defines [v]; the probe reads the last emitted video by default, so name it explicitly
print("\n== GPU: overlay_cuda with a SMALLER overlay (no pre-scale) ==")
probe("gpu_small", (
    "[0:v]scale_cuda=1280:720:format=yuv420p[base];"
    "[1:v]format=yuva420p,hwupload_cuda[ov];"
    "[base][ov]overlay_cuda=0:0:eof_action=repeat:shortest=0,hwdownload,format=yuv420p[v]"
))

print("\n== GPU: overlay_cuda with the overlay pre-sized to the base (current export graph) ==")
probe("gpu_sized", (
    "[0:v]scale_cuda=1280:720:format=yuv420p[base];"
    "[1:v]format=yuva420p,hwupload_cuda,scale_cuda=1280:720:format=yuva420p[ov];"
    "[base][ov]overlay_cuda=0:0:eof_action=repeat:shortest=0,hwdownload,format=yuv420p[v]"
))

print("\n== GPU: overlay_cuda, overlay pre-sized, alpha forced to yuv420p (alpha test) ==")
probe("gpu_noalpha", (
    "[0:v]scale_cuda=1280:720:format=yuv420p[base];"
    "[1:v]format=yuva420p,hwupload_cuda,scale_cuda=1280:720:format=yuv420p[ov];"
    "[base][ov]overlay_cuda=0:0:eof_action=repeat:shortest=0,hwdownload,format=yuv420p[v]"
))
