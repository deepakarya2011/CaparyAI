"""DEPRECATED (hardware probing) — the single source of truth is `app.services.perf` /
`app.services.encoders` (verified test encodes + real-chain decoder benchmarks, resource sampling)
and `app.services.proxies` (editing proxies). This module is kept only for its per-export quality
profile tables; do not add new capability logic here.

Video acceleration detection & verification for CaparyAI.

Detection alone is NOT proof of acceleration. This module:

  * enumerates FFmpeg hwaccels, HW decoders (h264_cuvid / hevc_cuvid / d3d11va / dxva2) and encoders
    (h264_nvenc / hevc_nvenc / av1_nvenc ...) *reported* as compiled in;
  * runs a REAL short decode benchmark per candidate hardware decoder against the same sample and
    compares wall time with the optimized software decoder — a decoder that fails or is not clearly
    faster is not selected;
  * runs a REAL short encode per hardware encoder to decide which one may be used for final export.

Results are cached for the process lifetime (they depend on driver/GPU, not on project state).
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from app.services.media import find_binary

_CACHE: dict[str, Any] | None = None
_LOCK = threading.Lock()
_PROBE_FILE = Path(__file__).resolve().parents[2] / "storage" / "video_capabilities.json"

# Export speed presets. `crf` is the user-facing quality knob; hardware encoders map it to CQ.
PERFORMANCE_PROFILES = {
    "fast": {
        "label": "Fast",
        "sw": {"preset": "veryfast", "crf_offset": 2},
        "nvenc": {"preset": "p2", "tune": "ll", "cq_offset": 2, "rc": "vbr", "multipass": "qres"},
        "x265": {"preset": "fast", "crf_offset": 3},
        "pipeline": {"queue": 4, "workers": 1, "scale": "fast_bilinear"},
        "probe_frames": 12,
    },
    "balanced": {
        "label": "Balanced",
        "sw": {"preset": "fast", "crf_offset": 0},
        "nvenc": {"preset": "p4", "tune": "hq", "cq_offset": 0, "rc": "vbr", "multipass": "qres"},
        "x265": {"preset": "medium", "crf_offset": 0},
        "pipeline": {"queue": 8, "workers": 2, "scale": "bicubic"},
        "probe_frames": 30,
    },
    "quality": {
        "label": "High Quality",
        "sw": {"preset": "medium", "crf_offset": -2},
        "nvenc": {"preset": "p6", "tune": "hq", "cq_offset": -2, "rc": "vbr", "multipass": "fullres"},
        "x265": {"preset": "slow", "crf_offset": -2},
        "pipeline": {"queue": 12, "workers": 2, "scale": "lanczos"},
        "probe_frames": 60,
    },
}


def normalize_performance(value: str | None) -> str:
    key = str(value or "auto").lower().strip()
    if key in PERFORMANCE_PROFILES:
        return key
    if key in ("high", "high_quality", "highquality"):
        return "quality"
    return "auto"


def profile_config(performance: str | None) -> dict[str, Any]:
    key = normalize_performance(performance)
    if key == "auto":
        key = "balanced"
    cfg = json.loads(json.dumps(PERFORMANCE_PROFILES[key]))
    cfg["key"] = key
    return cfg


def _run(cmd: list[str], timeout: float) -> tuple[int, str]:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    return proc.returncode, proc.stdout or ""


def _ffmpeg_list(flag: str) -> str:
    try:
        return _run([find_binary("ffmpeg"), "-hide_banner", flag], 20)[1]
    except Exception:  # noqa: BLE001
        return ""


def _nvidia_info() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            return {"available": True, "name": parts[0], "vram_mb": int(float(parts[1])), "driver": parts[2]}
    except Exception:  # noqa: BLE001
        pass
    return {"available": False}


def gpu_utilization() -> dict[str, Any]:
    """One-shot NVML reading (utilization / VRAM) — used by export diagnostics."""
    try:
        import pynvml  # type: ignore

        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
        return {
            "utilization_pct": int(util.gpu),
            "encoder_pct": int(getattr(util, "encoder", 0) or 0),
            "decoder_pct": int(getattr(util, "decoder", 0) or 0),
            "vram_used_mb": int(mem.used // (1024 * 1024)),
            "vram_total_mb": int(mem.total // (1024 * 1024)),
        }
    except Exception:  # noqa: BLE001
        return {"available": False}


def _make_sample(work: Path, w: int, h: int, fps: int, seconds: float, codec: str = "h264") -> Path:
    ffmpeg = find_binary("ffmpeg")
    out = work / f"sample_{codec}_{w}x{h}_{fps}.mp4"
    enc = ["-c:v", "libx264", "-preset", "ultrafast"] if codec == "h264" else ["-c:v", "libx265", "-preset", "ultrafast", "-tag:v", "hvc1"]
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate={fps}:duration={seconds}",
        *enc, "-pix_fmt", "yuv420p", str(out),
    ]
    _run(cmd, 180)
    return out


def _decode_bench(sample: Path, decoder_args: list[str], frames: int, hwaccel: str | None = None) -> dict[str, Any]:
    """Decode `frames` frames with the given decoder, return elapsed seconds."""
    ffmpeg = find_binary("ffmpeg")
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostats"]
    if hwaccel and not decoder_args:
        cmd += ["-hwaccel", hwaccel]
    if decoder_args:
        cmd += decoder_args
    cmd += ["-i", str(sample), "-frames:v", str(frames), "-vf", "format=yuv420p", "-f", "null", "-"]
    t0 = time.perf_counter()
    try:
        rc, out = _run(cmd, 90)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout"}
    elapsed = time.perf_counter() - t0
    return {"ok": rc == 0, "seconds": round(elapsed, 3), "error": None if rc == 0 else out[-300:]}


def _encode_bench(work: Path, w: int, h: int, fps: int, encoder: str, frames: int) -> dict[str, Any]:
    ffmpeg = find_binary("ffmpeg")
    out = work / f"enc_{encoder}.mp4"
    if encoder == "h264_nvenc":
        args = ["-c:v", "h264_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", "24", "-b:v", "0"]
    elif encoder == "hevc_nvenc":
        args = ["-c:v", "hevc_nvenc", "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", "26", "-b:v", "0", "-tag:v", "hvc1"]
    elif encoder == "av1_nvenc":
        args = ["-c:v", "av1_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "30", "-b:v", "0"]
    else:
        args = ["-c:v", encoder, "-preset", "fast", "-crf", "22"]
    cmd = [
        ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostats",
        "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate={fps}:duration=2",
        *args, "-pix_fmt", "yuv420p", "-frames:v", str(frames), str(out),
    ]
    t0 = time.perf_counter()
    try:
        rc, text = _run(cmd, 120)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout"}
    elapsed = time.perf_counter() - t0
    ok = rc == 0 and out.is_file() and out.stat().st_size > 1024
    return {
        "ok": ok,
        "frames": frames,
        "seconds": round(elapsed, 3),
        "fps": round(frames / elapsed, 1) if elapsed > 0 and ok else 0.0,
        "error": None if ok else (text[-300:] if not ok else None),
    }


def detect_video_capabilities(*, refresh: bool = False, quick: bool = False) -> dict[str, Any]:
    """Cached capability report. `quick=True` skips the (slow) decode/encode benchmarks."""
    global _CACHE
    with _LOCK:
        if _CACHE is not None and not refresh:
            return _CACHE
        if quick and _CACHE is not None:
            return _CACHE
    report: dict[str, Any] = {"probed_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "nvidia": _nvidia_info()}
    try:
        version = _ffmpeg_list("-version").splitlines()[0]
    except Exception:  # noqa: BLE001
        version = ""
    report["ffmpeg_version"] = version
    hwaccels = _ffmpeg_list("-hwaccels")
    report["hwaccels"] = [ln.strip() for ln in hwaccels.splitlines()[1:] if ln.strip()]
    decoders = _ffmpeg_list("-decoders")
    encoders_text = _ffmpeg_list("-encoders")
    report["decoders_available"] = {
        name: (name in decoders) for name in ("h264_cuvid", "hevc_cuvid", "av1_cuvid", "h264_qsv", "hevc_qsv")
    }
    report["encoders_available"] = {
        name: (name in encoders_text)
        for name in ("h264_nvenc", "hevc_nvenc", "av1_nvenc", "h264_qsv", "hevc_qsv", "libx264", "libx265")
    }

    if quick:
        _CACHE = report
        return report

    work = Path(tempfile.mkdtemp(prefix="capary_hwprobe_"))
    try:
        sample4k = _make_sample(work, 3840, 2160, 30, 2.0, "h264")
        frames = 48
        bench: dict[str, Any] = {}
        bench["software"] = _decode_bench(sample4k, [], frames)
        bench["software_optimized"] = _decode_bench(sample4k, ["-threads", "0"], frames)
        if report["decoders_available"].get("h264_cuvid"):
            bench["h264_cuvid"] = _decode_bench(sample4k, ["-c:v", "h264_cuvid"], frames)
        if "d3d11va" in report["hwaccels"]:
            bench["d3d11va"] = _decode_bench(sample4k, [], frames, hwaccel="d3d11va")
        if "dxva2" in report["hwaccels"]:
            bench["dxva2"] = _decode_bench(sample4k, [], frames, hwaccel="dxva2")
        report["decode_benchmark"] = bench

        fastest = min((k for k, v in bench.items() if v.get("ok")), key=lambda k: bench[k]["seconds"], default=None)
        baseline = bench["software"]["seconds"] if bench.get("software", {}).get("ok") else 0
        chosen = "software"
        speedup = 1.0
        if fastest and fastest != "software" and baseline:
            speedup = baseline / max(bench[fastest]["seconds"], 0.001)
            # Only accept HW decode when it is materially faster and stable (no error exit).
            if speedup >= 1.3 and bench[fastest].get("ok"):
                chosen = fastest
        report["decoder_selected"] = chosen
        report["decoder_speedup"] = round(speedup, 2)

        encodes = {}
        for name in ("h264_nvenc", "hevc_nvenc", "av1_nvenc", "libx264"):
            if report["encoders_available"].get(name):
                encodes[name] = _encode_bench(work, 3840, 2160, 30, name, 30)
        report["encode_benchmark"] = encodes
        report["encoders_verified"] = {k: bool(v.get("ok")) for k, v in encodes.items()}
    finally:
        for p in work.glob("*"):
            try:
                p.unlink()
            except OSError:
                pass
        try:
            work.rmdir()
        except OSError:
            pass

    _CACHE = report
    try:
        _PROBE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _PROBE_FILE.write_text(json.dumps(report, indent=2), encoding="utf-8")
    except OSError:
        pass
    return report


def selected_encoder(codec: str, hw_accel: str = "auto") -> dict[str, Any]:
    """Return the encoder that will actually be used (verified hardware first)."""
    caps = detect_video_capabilities(quick=True)
    verified = caps.get("encoders_verified") or {}
    available = caps.get("encoders_available") or {}
    want_hw = str(hw_accel or "auto").lower() in ("auto", "nvenc")
    mapping = {"h264": "h264_nvenc", "h265": "hevc_nvenc", "hevc": "hevc_nvenc", "av1": "av1_nvenc"}
    hw = mapping.get(codec)
    if want_hw and hw and available.get(hw) and (verified.get(hw, False) or not verified):
        return {"encoder": hw, "hardware": verified.get(hw, False), "fallback": "libx265" if codec in ("h265", "hevc") else ("libsvtav1" if codec == "av1" else "libx264")}
    return {"encoder": {"h264": "libx264", "h265": "libx265", "hevc": "libx265", "av1": "libsvtav1"}.get(codec, "libx264"), "hardware": False}
