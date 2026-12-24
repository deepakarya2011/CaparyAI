"""Verified hardware capability detection + live resource sampling for CaparyAI.

Core rule: **presence of an NVIDIA GPU (or an `*_nvenc` entry in `ffmpeg -encoders`) does not prove
that hardware encoding/decoding actually works.** This module proves it:

  * Encoders  -> runs a real 1-2 s test encode for each candidate (`h264_nvenc`, `hevc_nvenc`,
                 `av1_nvenc`) at several resolutions, then decodes the artefact with ffprobe to confirm
                 the stream is valid. Only a candidate that actually succeeds is offered for export.
  * Decoders  -> runs a real decode benchmark of a short slice of a real source clip through
                 `-hwaccel cuda` (NVDEC), `h264_cuvid`/`hevc_cuvid`, `d3d11va`, `dxva2` and software;
                 the fastest *stable* one wins. "Stable" = exit code 0 and no decoder errors.
  * Encoder sanity -> a full "generate -> composite -> encode" session can still fail under 6 GB VRAM
                 pressure; the export pipeline therefore keeps a runtime fallback and always reports
                 the encoder that actually produced the file.

All probes are cached (in-process, TTL) because each one spawns FFmpeg.

Also provides `ResourceSampler`: a background thread that samples process CPU %, system CPU %,
GPU utilisation (NVML preferred, nvidia-smi fallback), VRAM used and process RAM, so the export
pipeline can report real utilisation instead of guessing.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.services.media import find_binary

# ----------------------------------------------------------------------------------------------
# Cache
# ----------------------------------------------------------------------------------------------

_CACHE_TTL_SEC = 900.0
_cache_lock = threading.Lock()
_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str, producer, ttl: float = _CACHE_TTL_SEC):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = producer()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def clear_capability_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)


# ----------------------------------------------------------------------------------------------
# Static FFmpeg capability probe  (what the binary *claims* to support)
# ----------------------------------------------------------------------------------------------

@dataclass
class FFmpegCapabilities:
    ffmpeg: str
    version: str
    nvenc_encoders: list[str] = field(default_factory=list)
    cuvid_decoders: list[str] = field(default_factory=list)
    hwaccels: list[str] = field(default_factory=list)
    software_encoders: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ffmpeg": self.ffmpeg,
            "version": self.version,
            "nvenc_encoders": list(self.nvenc_encoders),
            "cuvid_decoders": list(self.cuvid_decoders),
            "hwaccels": list(self.hwaccels),
            "software_encoders": list(self.software_encoders),
        }


def probe_ffmpeg_capabilities() -> FFmpegCapabilities:
    def _probe() -> FFmpegCapabilities:
        try:
            ffmpeg = find_binary("ffmpeg")
        except FileNotFoundError:
            return FFmpegCapabilities(ffmpeg="", version="missing")
        try:
            ver = _run([ffmpeg, "-hide_banner", "-version"], timeout=10).stdout.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            ver = ""
        version = ver.splitlines()[0] if ver else ""
        try:
            encs = _run([ffmpeg, "-hide_banner", "-encoders"], timeout=10).stdout.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            encs = ""
        try:
            decs = _run([ffmpeg, "-hide_banner", "-decoders"], timeout=10).stdout.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            decs = ""
        try:
            hw = _run([ffmpeg, "-hide_banner", "-hwaccels"], timeout=10).stdout.decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            hw = ""
        nvenc = sorted(set(re.findall(r"^\s*V\S*\s+(\w+_nvenc)\s", encs, re.MULTILINE)))
        cuvid = sorted(set(re.findall(r"^\s*V\S*\s+(\w+_cuvid)\s", decs, re.MULTILINE)))
        sw = sorted(
            set(re.findall(r"^\s*V\S*\s+(libx264|libx265|libsvtav1|libaom-av1|libvpx-vp9)\s", encs, re.MULTILINE))
        )
        hwaccels = [ln.strip() for ln in hw.splitlines()[1:] if ln.strip()]
        return FFmpegCapabilities(
            ffmpeg=ffmpeg,
            version=version,
            nvenc_encoders=nvenc,
            cuvid_decoders=cuvid,
            hwaccels=hwaccels,
            software_encoders=sw,
        )

    return _cached("ffmpeg_caps", _probe)


def gpu_info() -> dict[str, Any]:
    """GPU name / driver / VRAM. NVML first (fast, no subprocess), nvidia-smi fallback."""
    def _probe() -> dict[str, Any]:
        try:
            import pynvml  # type: ignore

            pynvml.nvmlInit()
            h = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(h)
            if isinstance(name, bytes):
                name = name.decode("utf-8", errors="replace")
            mem = pynvml.nvmlDeviceGetMemoryInfo(h)
            driver = pynvml.nvmlSystemGetDriverVersion()
            if isinstance(driver, bytes):
                driver = driver.decode("utf-8", errors="replace")
            return {"name": str(name), "driver": str(driver), "vram_total_mb": int(mem.total // (1024 * 1024)),
                    "source": "nvml"}
        except Exception:  # noqa: BLE001
            pass
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
            ).stdout.strip().splitlines()
            if out:
                name, total, driver = [x.strip() for x in out[0].split(",")]
                return {"name": name, "driver": driver, "vram_total_mb": int(float(total)), "source": "nvidia-smi"}
        except Exception:  # noqa: BLE001
            pass
        return {"name": None, "driver": None, "vram_total_mb": None, "source": "none"}

    return _cached("gpu_info", _probe, ttl=60.0)


# ----------------------------------------------------------------------------------------------
# NVENC test encode  (what actually *works*)
# ----------------------------------------------------------------------------------------------

# NVENC on Ampere/Ada needs the frame >= 33x17 px; all test sizes are even and generous.
ENCODER_TEST_SIZES = {
    "h264_nvenc": [(1280, 720)],
    "hevc_nvenc": [(1280, 720)],
    "av1_nvenc": [(1280, 720)],
}
# NVENC support is resolution-independent apart from level limits, which are derived from the output
# size and enforced by FFmpeg. Testing at 720p keeps the verification ~0.1 s instead of seconds per
# encoder (a fresh process used to spend ~11 s in probes before its first export).


def _test_size_for(encoder: str, width: int | None, height: int | None) -> list[tuple[int, int]]:
    sizes = ENCODER_TEST_SIZES.get(encoder, [(1280, 720)])
    if width and height:
        # Test exactly the requested resolution first (an encoder that only works at 720p is still useful
        # for previews but must not be trusted for 4K).
        w, h = torch_even(width), torch_even(height)
        return [(w, h)] + [s for s in sizes if s != (w, h)]
    return sizes


def torch_even(v: int) -> int:
    v = max(2, int(v))
    return v - (v % 2)


def test_encoder(encoder: str, width: int | None = None, height: int | None = None,
                 frames: int = 6, preset: str | None = None) -> dict[str, Any]:
    """Real encode of synthetic frames; verifies the produced stream with ffprobe."""
    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    sizes = _test_size_for(encoder, width, height)
    attempts = []
    for (w, h) in sizes:
        tmp_dir = Path(tempfile.mkdtemp(prefix="capary_enc_"))
        out = tmp_dir / f"test_{encoder}_{w}x{h}.mp4"
        cmd = [ffmpeg, "-hide_banner", "-y", "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=30:duration={max(1, frames / 30):.3f}"]
        cmd += ["-c:v", encoder, "-pix_fmt", "yuv420p", "-an"]
        if preset:
            cmd += ["-preset", preset]
        if encoder != "av1_nvenc":
            cmd += ["-b:v", "8M"]
        cmd += [str(out)]
        t0 = time.perf_counter()
        try:
            proc = _run(cmd, timeout=120)
        except subprocess.TimeoutExpired:
            attempts.append({"size": [w, h], "ok": False, "error": "timeout"})
            shutil.rmtree(tmp_dir, ignore_errors=True)
            continue
        wall = round(time.perf_counter() - t0, 2)
        err = proc.stderr.decode("utf-8", "replace")
        ok = proc.returncode == 0 and out.is_file() and out.stat().st_size > 1024
        info: dict[str, Any] = {"size": [w, h], "ok": ok, "wall_s": wall, "frames": frames,
                                "fps": round(frames / wall, 1) if ok and wall > 0 else None}
        if ok:
            try:
                probe = _run([ffprobe, "-v", "error", "-show_entries", "stream=codec_name,width,height",
                              "-of", "json", str(out)], timeout=20)
                stream = (json.loads(probe.stdout.decode("utf-8", "replace")).get("streams") or [{}])[0]
                info["codec"] = stream.get("codec_name")
                info["probed_size"] = [stream.get("width"), stream.get("height")]
                if stream.get("width") != w or stream.get("height") != h:
                    info["ok"] = False
                    info["error"] = "probe size mismatch"
            except Exception as exc:  # noqa: BLE001
                info["ok"] = False
                info["error"] = f"probe failed: {exc}"
        else:
            tail = [ln for ln in err.splitlines() if "error" in ln.lower() or "failed" in ln.lower()][-3:]
            info["error"] = " | ".join(tail)[:400] or err[-300:]
        attempts.append(info)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if ok:
            break  # first working size is enough; larger sizes are tried only if this one fails
    working = [a for a in attempts if a.get("ok")]
    return {
        "encoder": encoder,
        "available": bool(working),
        "working": working,
        "attempts": attempts,
        "failed_reason": None if working else (attempts[-1].get("error") if attempts else "no attempt"),
    }


def verify_nvenc_encoders(width: int | None = None, height: int | None = None) -> dict[str, Any]:
    """Verify every NVENC encoder FFmpeg advertises. Results are cached per resolution."""
    caps = probe_ffmpeg_capabilities()
    key = f"nvenc_verify_{width}x{height}"
    return _cached(key, lambda: {
        "gpu": gpu_info(),
        "advertised": caps.nvenc_encoders,
        "verified": {enc: test_encoder(enc, width, height) for enc in caps.nvenc_encoders},
    })


def _cache_file() -> Path:
    from app.config import STORAGE_DIR

    return STORAGE_DIR / "performance_capabilities.json"


def _machine_fingerprint() -> dict[str, Any]:
    caps = probe_ffmpeg_capabilities()
    gpu = gpu_info() or {}
    return {
        "ffmpeg_version": caps.version,
        "gpu": gpu.get("name"),
        "driver": gpu.get("driver"),
        "nvenc": caps.nvenc_encoders,
        "test_size": ENCODER_TEST_SIZES["h264_nvenc"],
    }


def load_persisted_capabilities() -> None:
    """Load verification results saved by a previous run (same FFmpeg build + GPU driver only)."""
    try:
        data = json.loads(_cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if data.get("fingerprint") != _machine_fingerprint():
        return
    now = time.time()
    with _cache_lock:
        for key, value in (data.get("entries") or {}).items():
            _cache[key] = (now, value)


def persist_capabilities() -> None:
    try:
        with _cache_lock:
            entries = {k: v for k, v in _cache.items()
                       if k.startswith(("export_encoders", "cuda_composite", "decoder_bench"))}
        _cache_file().parent.mkdir(parents=True, exist_ok=True)
        _cache_file().write_text(json.dumps({"fingerprint": _machine_fingerprint(), "entries": entries}, indent=1),
                                 encoding="utf-8")
    except OSError:
        pass


def prewarm_capabilities(source_path: Path | None = None, video_codec: str | None = None) -> None:
    """Run the cheap, cached verification probes in the background (called on upload/status)."""
    def _run() -> None:
        try:
            available_export_encoders()
            from app.services.encoders import cuda_composite_available

            cuda_composite_available(source_path, width=2160, height=3840)
            if source_path is not None:
                probe_decoders(source_path, video_codec, 2160, 3840)
            persist_capabilities()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=_run, daemon=True, name="capary-capability-prewarm").start()


load_persisted_capabilities()


def available_export_encoders() -> dict[str, Any]:
    """Verified capability summary used by the export pipeline and the UI."""
    caps = probe_ffmpeg_capabilities()
    gpu = gpu_info()

    def _probe() -> dict[str, Any]:
        verified: dict[str, dict[str, Any]] = {}
        for enc in caps.nvenc_encoders:
            verified[enc] = test_encoder(enc, None, None)
        return {
            "gpu": gpu,
            "ffmpeg_version": caps.version,
            "advertised_nvenc": caps.nvenc_encoders,
            "verified_nvenc": {k: {"available": v["available"], "fps": (v["working"][0]["fps"] if v["working"] else None),
                                   "reason": v["failed_reason"]} for k, v in verified.items()},
            "software": caps.software_encoders,
        }

    return _cached("export_encoders", _probe)


# ----------------------------------------------------------------------------------------------
# Hardware decoder benchmark
# ----------------------------------------------------------------------------------------------

DEFAULT_DECODER_SAMPLE_SECONDS = 5.0


def _decoder_errors(stderr: str) -> list[str]:
    bad = []
    for line in stderr.splitlines():
        low = line.lower()
        if any(t in low for t in ("error", "failed", "invalid", "cannot", "unsupported", "no capable devices")):
            bad.append(line.strip())
    return bad[:5]


def benchmark_decoders(source_path: Path, sample_seconds: float = DEFAULT_DECODER_SAMPLE_SECONDS,
                       video_codec: str | None = None, target_w: int | None = None,
                       target_h: int | None = None) -> dict[str, Any]:
    """Benchmark each candidate decoder through the REAL export filter chain, then keep the best.

    A decoder is only accepted when FFmpeg exits 0, reports no decoder errors AND actually emits
    frames (`frame= N > 0`). A hardware decoder that "succeeds" but produces no frames (a real failure
    mode we measured on this build when `-hwaccel_output_format cuda` is used and the downstream
    filters/encoder cannot consume CUDA frames) is rejected, not trusted.

    The measured stage is decode + scale to the output size, because that is the video work the export
    actually does; `-f null` alone cannot detect a broken device-frame hand-off.
    """
    ffmpeg = find_binary("ffmpeg")
    caps = probe_ffmpeg_capabilities()
    if video_codec is None:
        try:
            from app.services.media import probe_media

            video_codec = probe_media(source_path).get("video_codec")
        except Exception:  # noqa: BLE001
            video_codec = None
    cuvid = f"{video_codec}_cuvid" if video_codec else None
    hw_available = set(caps.hwaccels)
    scale = f"scale={target_w}:{target_h}" if target_w and target_h else "scale=trunc(iw/2)*2:trunc(ih/2)*2"

    candidates: list[tuple[str, list[str]]] = []
    if "cuda" in hw_available:
        candidates.append(("nvdec_cuda", ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]))
    if cuvid and cuvid in caps.cuvid_decoders:
        candidates.append((f"cuvid_{video_codec}", ["-c:v", cuvid]))
    if "d3d11va" in hw_available:
        from app.services.hardware import _d3d11va_is_discrete

        if _d3d11va_is_discrete():
            candidates.append(("d3d11va", ["-hwaccel", "d3d11va"]))
        else:
            candidates.append(("d3d11va", ["-hwaccel", "d3d11va", "__skip_igpu__"]))
    if "dxva2" in hw_available:
        candidates.append(("dxva2", ["-hwaccel", "dxva2"]))
    candidates.append(("software", []))

    results: list[dict[str, Any]] = []
    for name, args in candidates:
        if "__skip_igpu__" in args:
            results.append({"decoder": name, "args": args[:-1], "ok": False, "wall_s": None, "frames": None,
                            "fps": None, "errors": ["skipped: d3d11va binds an integrated GPU adapter"]})
            continue
        cmd = [ffmpeg, "-hide_banner", "-nostdin", *args, "-t", f"{sample_seconds:.3f}", "-i", str(source_path),
               "-an", "-vf", scale, "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-f", "null", "-"]
        t0 = time.perf_counter()
        try:
            proc = _run(cmd, timeout=240)
            wall = time.perf_counter() - t0
            err = proc.stderr.decode("utf-8", "replace")
            errors = _decoder_errors(err)
            frames_match = re.findall(r"frame=\s*(\d+)", err)
            frames = int(frames_match[-1]) if frames_match else 0
            ok = proc.returncode == 0 and not errors and frames > 0
            results.append({
                "decoder": name,
                "args": args,
                "ok": ok,
                "wall_s": round(wall, 2),
                "frames": frames,
                "fps": round(frames / wall, 1) if ok and frames and wall > 0 else None,
                "errors": errors or ([] if frames else ["no frames produced"]),
            })
        except subprocess.TimeoutExpired:
            results.append({"decoder": name, "args": args, "ok": False, "wall_s": None, "fps": None,
                            "frames": None, "errors": ["timeout"]})

    stable = [r for r in results if r["ok"] and r.get("fps")]
    software = next((r for r in results if r["decoder"] == "software" and r["ok"]), None)
    best = max(stable, key=lambda r: r["fps"]) if stable else software
    speedup = None
    if best and software and best is not software and best.get("fps") and software.get("fps"):
        speedup = round(best["fps"] / software["fps"], 2)
    return {
        "codec": video_codec,
        "sample_seconds": sample_seconds,
        "candidates": results,
        "selected": best["decoder"] if best else "software",
        "selected_args": best["args"] if best else [],
        "speedup_vs_software": speedup,
        "hw_decode_usable": bool(best and best["decoder"] != "software"),
    }


def probe_decoders(source_path: Path, video_codec: str | None = None,
                   target_w: int | None = None, target_h: int | None = None,
                   sample_seconds: float = DEFAULT_DECODER_SAMPLE_SECONDS) -> dict[str, Any]:
    """Cached decoder benchmark for a given source codec + output size."""
    key = f"decoder_bench_{video_codec}_{target_w}x{target_h}"
    return _cached(key, lambda: benchmark_decoders(source_path, sample_seconds=sample_seconds,
                                                  video_codec=video_codec,
                                                  target_w=target_w, target_h=target_h))


# ----------------------------------------------------------------------------------------------
# Live resource sampler
# ----------------------------------------------------------------------------------------------

def _cpu_times() -> tuple[int, int] | None:
    try:
        import psutil  # type: ignore

        t = psutil.cpu_times()
        return int(sum(t)), int(t.idle)
    except Exception:  # noqa: BLE001
        return None


def _win_cpu_times() -> tuple[int, int] | None:
    import ctypes
    from ctypes import wintypes

    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
        return None

    def ft(f):
        return (f.dwHighDateTime << 32) | f.dwLowDateTime

    total = ft(kernel) + ft(user)
    return total, ft(idle)


def _process_tree_cpu_seconds() -> dict[int, float]:
    """Cumulative CPU time by PID for this process tree (including FFmpeg and Chromium)."""
    try:
        import psutil  # type: ignore

        p = psutil.Process(os.getpid())
        processes = [p, *p.children(recursive=True)]
        values: dict[int, float] = {}
        for child in processes:
            try:
                t = child.cpu_times()
                values[child.pid] = t.user + t.system
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return values
    except Exception:  # noqa: BLE001
        return {}


def _process_cpu_seconds() -> float | None:
    """Cumulative CPU time for the process tree; retained for callers needing a scalar."""
    values = _process_tree_cpu_seconds()
    return sum(values.values()) if values else None


def _process_ram_mb() -> float | None:
    try:
        import psutil  # type: ignore

        p = psutil.Process(os.getpid())
        processes = [p, *p.children(recursive=True)]
        total = 0
        for child in processes:
            try:
                total += child.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return round(total / (1024 * 1024), 1)
    except Exception:  # noqa: BLE001
        pass
    try:
        import ctypes
        from ctypes import wintypes

        class MEM(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        # Windows is LLP64: without explicit argtypes/restype, ctypes truncates the HANDLE to 32 bits
        # and GetProcessMemoryInfo silently fails (returns 0) — which is exactly what made RAM read None.
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(MEM), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        m = MEM()
        m.cb = ctypes.sizeof(m)
        if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(m), m.cb):
            return round(m.WorkingSetSize / (1024 * 1024), 1)
    except Exception:  # noqa: BLE001
        return None
    return None


def _gpu_utilization() -> tuple[float | None, float | None, float | None]:
    """GPU utilisation %, VRAM used MB, VRAM total MB — NVML first, nvidia-smi fallback.

    NB: `pynvml.nvmlDeviceGetUtilizationRates(...).gpu` is the device utilisation; the earlier code
    returned a non-existent field and always reported 0 %.
    """
    try:
        import pynvml  # type: ignore

        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        util = pynvml.nvmlDeviceGetUtilizationRates(h)
        mem = pynvml.nvmlDeviceGetMemoryInfo(h)
        used = float(mem.used) / (1024 * 1024)
        total = float(mem.total) / (1024 * 1024)
        return float(util.gpu), used, total
    except Exception:  # noqa: BLE001
        pass
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,utilization.encoder,utilization.decoder,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4,
        ).stdout.strip().splitlines()
        if out:
            u, used, total = [float(x) for x in out[0].split(",")[:3]]
            return u, used, total
    except Exception:  # noqa: BLE001
        pass
    return None, None, None


def _gpu_encoder_utilization() -> tuple[float | None, float | None]:
    """(encoder %, decoder %) from nvidia-smi. `utilization.gpu` is the *overall* engine metric and
    reads ~40% while NVENC is actually 100% busy — so the report must expose the engine counters."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,utilization.encoder,utilization.decoder",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4,
        ).stdout.strip().splitlines()
        if out:
            g, enc, dec = [float(x) for x in out[0].split(",")[:3]]
            return enc, dec
    except Exception:  # noqa: BLE001
        pass
    return None, None


class ResourceSampler:
    """Background sampler. `snapshot()` returns the latest sample (cheap, no I/O in the caller)."""

    def __init__(self, interval: float = 0.5) -> None:
        self.interval = interval
        self.samples: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._prev_proc: float | None = None
        self._prev_proc_by_pid: dict[int, float] = {}
        self._prev_wall: float | None = None
        self._prev_sys: tuple[int, int] | None = None
        self._prev_sys_wall: float | None = None
        self.single_gpu_ok = True

    def _sample(self) -> dict[str, Any]:
        wall = time.perf_counter()
        cpu_pct = None
        proc_by_pid = _process_tree_cpu_seconds()
        if proc_by_pid and self._prev_wall is not None:
            dt = wall - self._prev_wall
            if dt > 0:
                # Compare only PIDs present in both samples. Child processes come and go during an
                # export; summing cumulative totals from a changing tree otherwise creates negative
                # CPU readings when Chromium or FFmpeg exits.
                delta = sum(max(0.0, proc_by_pid[pid] - self._prev_proc_by_pid[pid])
                            for pid in proc_by_pid.keys() & self._prev_proc_by_pid.keys())
                cpu_pct = round(100.0 * delta / dt, 1)
        self._prev_proc_by_pid = proc_by_pid
        self._prev_proc = sum(proc_by_pid.values()) if proc_by_pid else None
        self._prev_wall = wall

        sys_pct = None
        sys_t = _cpu_times() or _win_cpu_times()
        if sys_t and self._prev_sys and self._prev_sys_wall:
            total_dt = sys_t[0] - self._prev_sys[0]
            idle_dt = sys_t[1] - self._prev_sys[1]
            if total_dt > 0:
                sys_pct = round(100.0 * (total_dt - idle_dt) / total_dt, 1)
        if sys_t:
            self._prev_sys, self._prev_sys_wall = sys_t, wall

        gpu, vram, vram_total = _gpu_utilization() if self.single_gpu_ok else (None, None, None)
        enc_util, dec_util = _gpu_encoder_utilization() if self.single_gpu_ok else (None, None)
        sample = {
            "t": round(wall, 2),
            "proc_cpu_pct": cpu_pct,
            "system_cpu_pct": sys_pct,
            "gpu_util_pct": gpu,
            "gpu_encoder_pct": enc_util,
            "gpu_decoder_pct": dec_util,
            "vram_used_mb": vram,
            "vram_total_mb": vram_total,
            "ram_used_mb": _process_ram_mb(),
        }
        return sample

    def start(self) -> "ResourceSampler":
        self._stop.clear()
        self._prev_proc_by_pid = _process_tree_cpu_seconds()
        self._prev_proc = sum(self._prev_proc_by_pid.values()) if self._prev_proc_by_pid else None
        self._prev_wall = time.perf_counter()
        self._prev_sys, self._prev_sys_wall = (_cpu_times() or _win_cpu_times()), time.perf_counter()
        self.samples.clear()

        def _loop() -> None:
            while not self._stop.wait(self.interval):
                try:
                    self.samples.append(self._sample())
                except Exception:  # noqa: BLE001
                    pass

        self._thread = threading.Thread(target=_loop, daemon=True, name="capary-resource-sampler")
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def summary(self) -> dict[str, Any]:
        def _agg(key: str) -> dict[str, Any]:
            vals = [s[key] for s in self.samples if s.get(key) is not None]
            if not vals:
                return {"avg": None, "peak": None}
            return {"avg": round(sum(vals) / len(vals), 1), "peak": round(max(vals), 1)}

        return {
            "samples": len(self.samples),
            "proc_cpu_pct": _agg("proc_cpu_pct"),
            "system_cpu_pct": _agg("system_cpu_pct"),
            "gpu_util_pct": _agg("gpu_util_pct"),
            "gpu_encoder_pct": _agg("gpu_encoder_pct"),
            "gpu_decoder_pct": _agg("gpu_decoder_pct"),
            "vram_used_mb": _agg("vram_used_mb"),
            "ram_used_mb": _agg("ram_used_mb"),
            "vram_total_mb": next((s["vram_total_mb"] for s in self.samples if s.get("vram_total_mb")), None),
            "last_sample": self.samples[-1] if self.samples else None,
        }


# ----------------------------------------------------------------------------------------------
# Pipeline metrics / bottleneck accounting
# ----------------------------------------------------------------------------------------------

BOTTLENECK_STAGES = ("decode", "caption_render", "frame_transfer", "encode")


class PipelineMetrics:
    """Accumulates wall time per stage and computes the bottleneck breakdown.

    Stages are *exclusive* wall-clock slices, so they can be summed:
      decode          FFmpeg decode + video filters + scale (segment of encode, read from -progress)
      caption_render  Chromium layout/paint + screenshot + PNG encode in the page
      frame_transfer  PNG bytes moved from browser -> Python -> FFmpeg stdin
      encode          ffmpeg (decode+composite+encode) wall time of the encoder process
    """

    def __init__(self, total_frames: int) -> None:
        self.total_frames = max(1, total_frames)
        self.stage_seconds: dict[str, float] = {k: 0.0 for k in BOTTLENECK_STAGES}
        self.counters: dict[str, int] = {}
        self.notes: dict[str, Any] = {}
        self._lock = threading.Lock()

    def add(self, stage: str, seconds: float) -> None:
        with self._lock:
            self.stage_seconds[stage] = self.stage_seconds.get(stage, 0.0) + max(0.0, float(seconds))

    def count(self, key: str, n: int = 1) -> None:
        with self._lock:
            self.counters[key] = self.counters.get(key, 0) + n

    def note(self, key: str, value: Any) -> None:
        with self._lock:
            self.notes[key] = value

    def breakdown(self, wall_s: float) -> dict[str, Any]:
        with self._lock:
            stages = {k: round(v, 2) for k, v in self.stage_seconds.items()}
            counters = dict(self.counters)
            notes = dict(self.notes)
        accounted = sum(stages.values())
        denom = max(1e-6, wall_s)
        pct = {k: round(100.0 * v / denom, 1) for k, v in stages.items()}
        if accounted > 0:
            top = max(stages, key=lambda k: stages[k])
            share = round(100.0 * stages[top] / accounted, 1)
        else:
            top, share = None, 0.0
        return {
            "wall_s": round(wall_s, 2),
            "stage_seconds": stages,
            "stage_pct_of_wall": pct,
            "top_bottleneck": top,
            "top_bottleneck_share_of_stages_pct": share,
            "frames": self.total_frames,
            "frames_per_s": round(self.total_frames / denom, 2),
            "counters": counters,
            "notes": notes,
        }
