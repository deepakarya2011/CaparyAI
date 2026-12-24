"""Benchmark the corrected CUDA-resident composite path (hwupload before scale_cuda)."""
import json
import subprocess
import time
from pathlib import Path

SRC = Path(r"d:\Projects\caparyAi\CaparyAI v1\backend\storage\uploads\c2a2563f5fde.mov")
OV = Path(r"d:\Projects\caparyAi\CaparyAI v1\backend\storage\cache\bench\ov1080x1920.png")
OV.parent.mkdir(parents=True, exist_ok=True)

if not OV.is_file():
    from PIL import Image
    Image.new("RGBA", (1080, 1920), (255, 64, 128, 180)).save(OV)


def probe(path):
    q = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,pix_fmt",
         "-of", "json", str(path)], capture_output=True, text=True)
    return json.loads(q.stdout)["streams"][0]


def run(label, cmd, out):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, capture_output=True, text=True)
    dt = time.perf_counter() - t0
    last = [l for l in (p.stdout or "").splitlines() if l.startswith("frame=")]
    frames = last[-1].split("=")[1].strip() if last else "?"
    print(f"{label:34s} rc={p.returncode} frames={frames} wall={dt:.2f}s")
    if p.returncode != 0:
        print("   ", (p.stderr or "").strip().splitlines()[-1:])
    elif out.is_file():
        s = probe(out)
        print(f"   out: {s['width']}x{s['height']} {s['codec_name'] if 'codec_name' in s else ''}")
    return p.returncode


meta = probe(SRC)
print(f"source: {meta['width']}x{meta['height']} {meta['r_frame_rate']} {meta['pix_fmt']}")
W, H = meta["width"], meta["height"]
DUR = 6
bench = Path(r"d:\Projects\caparyAi\CaparyAI v1\backend\storage\cache\bench")

common_tail = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "20", "-pix_fmt", "yuv420p",
               "-fps_mode", "passthrough", "-nostats"]

# A) GPU-resident composite with NVDEC input
gpu = ["ffmpeg", "-hide_banner", "-v", "error", "-y",
       "-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-t", str(DUR), "-i", str(SRC),
       "-loop", "1", "-t", str(DUR), "-i", str(OV),
       "-filter_complex",
       "[0:v]scale_cuda=%d:%d:format=yuv420p[base];"
       "[1:v]format=yuv420p,hwupload_cuda[c];"
       "[base][c]overlay_cuda=0:0,hwdownload,format=yuv420p[v]" % (W, H),
       "-map", "[v]", "-map", "0:a?", "-progress", "pipe:1"] + common_tail + \
       [str(bench / "gpu_resident.mp4")]

# B) baseline: software decode -> CPU overlay -> software scale -> NVENC (current CPU path)
cpu = ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-t", str(DUR), "-i", str(SRC),
       "-loop", "1", "-t", str(DUR), "-i", str(OV),
       "-filter_complex",
       "[0:v]scale=%d:%d[base];[1:v]format=yuv420p[c];[base][c]overlay=0:0,format=yuv420p[v]" % (W, H),
       "-map", "[v]", "-map", "0:a?", "-progress", "pipe:1"] + common_tail + \
       [str(bench / "cpu_path.mp4")]

run("CPU decode+overlay+NVENC", cpu, bench / "cpu_path.mp4")
run("NVDEC+GPU overlay+NVENC", gpu, bench / "gpu_resident.mp4")
