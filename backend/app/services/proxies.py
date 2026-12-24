"""Editing proxy subsystem for CaparyAI.

The editor must NEVER decode a 4K source for normal preview/scrubbing when a proxy exists.
This module owns proxies end-to-end:

  * tier selection       4K/1440p -> 720p, 1080p -> 720p (540p when the machine is slow / source is
                         high bitrate), 720p -> original (no pointless transcode), < 720p -> original
                         (never upscaled).
  * cache identity       a proxy is reused ONLY when it is valid for the current source: media id,
                         source size, source mtime and the proxy spec all hash into the filename, and a
                         small JSON manifest is written next to it. Anything else is regenerated.
  * generation          FFmpeg -> H.264 MP4, yuv420p, +faststart, closed GOP with fixed keyframe
                         interval (instant, frame-accurate seeking), AAC audio preserved, CFR capped so
                         a 60fps 4K source gets a 30fps editor proxy (still matching source timestamps
                         because we keep CFR + exact duration).
  * async worker        runs in a background thread with progress %, cancellation, temp-file cleanup,
                         never blocks the API/UI; concurrent requests for the same proxy share one job.
  * cleanup             removes stale proxies (missing source, wrong size/mtime, orphaned manifests,
                         abandoned .tmp files) on demand.

The ORIGINAL source file is never modified: proxies are derived copies in `backend/storage/proxies`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.config import STORAGE_DIR, UPLOADS_DIR
from app.services.media import find_binary

PROXIES_DIR = STORAGE_DIR / "proxies"
PROXY_SPEC_VERSION = 3

# Editor-friendly proxy heights. 1080p gets 540p on slow machines only.
PROXY_TIER_ORDER = ["540p", "720p"]
TIER_HEIGHTS = {"540p": 540, "720p": 720}

# Sources at/above these heights always get an editing proxy.
HIGH_RES_MIN_HEIGHT = 1080
# A 60fps 4K source is re-timed to this rate for the proxy (playback smoothness in Chromium).
PROXY_MAX_FPS = 30.0

PROXY_AUDIO_BITRATE = "128k"


def _even(v: int) -> int:
    v = max(2, int(v))
    return v - (v % 2)


@dataclass
class ProxyPlan:
    """Decision: original vs. proxy, and which tier."""

    tier: str            # "original" | "540p" | "720p"
    height: int          # proxy output height (0 when original)
    reason: str
    source_height: int
    source_fps: float

    @property
    def is_proxy(self) -> bool:
        return self.tier != "original"

    def to_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "height": self.height,
            "reason": self.reason,
            "source_height": self.source_height,
            "source_fps": self.source_fps,
        }


# ----------------------------------------------------------------------------------------------
# Plan selection
# ----------------------------------------------------------------------------------------------

_PROXY_PLAN_CACHE: dict[str, dict[str, Any]] = {}
_PLAN_LOCK = threading.Lock()


def _machine_budget() -> dict[str, Any]:
    """Cheap machine classification used by the Auto proxy tier decision (cached)."""
    try:
        from app.services.perf import gpu_info

        gpu = gpu_info()
    except Exception:  # noqa: BLE001
        gpu = {"name": None, "vram_total_mb": None}
    cores = os.cpu_count() or 4
    vram = gpu.get("vram_total_mb") or 0
    fast = bool(vram >= 4000 and cores >= 8)
    return {"gpu": gpu.get("name"), "vram_total_mb": gpu.get("vram_total_mb"), "logical_cores": cores,
            "class": "fast" if fast else "standard"}


def choose_proxy_plan(meta: dict[str, Any], quality: str = "auto") -> ProxyPlan:
    """Pick the editing proxy tier for a source.

    quality: "auto" | "720p" | "480p" | "540p" | "original"
    - Auto: 4K/1440p -> 720p; 1080p -> 720p (540p on slow machines or >20 Mbps sources);
      720p -> original; <720p -> original (never upscale).
    - Explicit 720p: high-res sources get 720p; 720p/lower stay original (no upscale/duplicate).
    - Explicit 480p/540p: only applied when the source is taller than the tier.
    - original: never use a proxy.
    """
    q = str(quality or "auto").lower().strip()
    if q == "480p":
        q = "540p"  # legacy tier name; 540p keeps 16:9 at 960x540 and is now the low tier
    src_h = int(meta.get("height") or 0)
    src_w = int(meta.get("width") or 0)
    src_fps = float(meta.get("fps") or 30.0) or 30.0
    bitrate = float(meta.get("bit_rate") or 0) or 0.0
    if q == "original" or src_h <= 0:
        return ProxyPlan("original", 0, "user requested original", src_h, src_fps)

    if src_h < HIGH_RES_MIN_HEIGHT:
        return ProxyPlan("original", 0, f"source is {src_h}p (<1080p): no upscale, original is already light",
                         src_h, src_fps)

    if q in TIER_HEIGHTS:
        tier_h = TIER_HEIGHTS[q]
        if src_h <= tier_h:
            return ProxyPlan("original", 0, f"source {src_h}p <= proxy {tier_h}p: no upscale", src_h, src_fps)
        return ProxyPlan(q, tier_h, f"user selected {q}", src_h, src_fps)

    # Auto
    if src_h >= 1440:
        return ProxyPlan("720p", 720, f"{src_h}p source -> 720p edit proxy", src_h, src_fps)
    # 1080p-class
    budget = _machine_budget()
    slow = budget["class"] != "fast" or bitrate >= 20_000_000
    if slow:
        return ProxyPlan("540p", 540, f"1080p source on {budget['class']} machine ({budget['gpu'] or 'no GPU'}) -> 540p",
                         src_h, src_fps)
    return ProxyPlan("720p", 720, "1080p source -> 720p edit proxy", src_h, src_fps)


# ----------------------------------------------------------------------------------------------
# Identity / cache validation
# ----------------------------------------------------------------------------------------------

def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-")[:60] or "media"


def source_fingerprint(source_path: Path) -> dict[str, Any]:
    st = source_path.stat()
    return {
        "path": str(source_path.resolve()),
        "size": int(st.st_size),
        "mtime_ns": int(st.st_mtime_ns),
    }


def proxy_spec(plan: ProxyPlan, source_fp: dict[str, Any], source_fps: float) -> dict[str, Any]:
    """Everything that, if changed, invalidates a cached proxy."""
    return {
        "spec_version": PROXY_SPEC_VERSION,
        "tier": plan.tier,
        "height": plan.height,
        "fps": min(PROXY_MAX_FPS, float(source_fps or 30.0)),
        "video_codec": "libx264",
        "pix_fmt": "yuv420p",
        "audio": PROXY_AUDIO_BITRATE,
        "faststart": True,
        "source": source_fp,
    }


def _fingerprint_hash(spec: dict[str, Any]) -> str:
    payload = json.dumps(spec, sort_keys=True).encode("utf-8")
    return hashlib.sha1(payload).hexdigest()[:10]


def proxy_paths(media_id: str, plan: ProxyPlan, source_fp: dict[str, Any], source_fps: float) -> tuple[Path, Path, dict[str, Any]]:
    spec = proxy_spec(plan, source_fp, source_fps)
    digest = _fingerprint_hash(spec)
    base = f"{media_id}_{plan.tier}_{digest}"
    return (PROXIES_DIR / f"{base}.mp4", PROXIES_DIR / f"{base}.json", spec)


def _manifest_valid(proxy: Path, manifest: Path, spec: dict[str, Any]) -> bool:
    if not proxy.is_file() or not manifest.is_file():
        return False
    try:
        if proxy.stat().st_size < 4096:
            return False
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    saved = data.get("spec") or {}
    if saved.get("spec_version") != spec["spec_version"]:
        return False
    if saved.get("source") != spec["source"]:
        return False
    if saved.get("tier") != spec["tier"] or saved.get("height") != spec["height"]:
        return False
    if int(data.get("output_size") or 0) != proxy.stat().st_size:
        return False
    return True


def lookup_proxy(media_id: str, source_path: Path, quality: str = "auto") -> dict[str, Any]:
    """Return what a preview would use right now, WITHOUT starting generation."""
    from app.services.media import probe_media

    meta = _probe_cached(source_path)
    plan = choose_proxy_plan(meta, quality)
    if not plan.is_proxy:
        return {"tier": "original", "path": str(source_path), "ready": True, "plan": plan.to_dict()}
    fp = source_fingerprint(source_path)
    proxy, manifest, spec = proxy_paths(media_id, plan, fp, float(meta.get("fps") or 30.0))
    ready = _manifest_valid(proxy, manifest, spec)
    return {
        "tier": plan.tier,
        "path": str(proxy) if ready else None,
        "ready": ready,
        "plan": plan.to_dict(),
        "proxy_name": proxy.name,
        "generation": progress_snapshot(proxy),
    }


_PROBE_MEMO: dict[str, tuple[float, dict[str, Any]]] = {}


def _probe_cached(source_path: Path) -> dict[str, Any]:
    key = str(source_path.resolve())
    st = source_path.stat()
    stamp = float(st.st_mtime_ns) + float(st.st_size)
    hit = _PROBE_MEMO.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    from app.services.media import probe_media

    meta = probe_media(source_path)
    _PROBE_MEMO[key] = (stamp, meta)
    return meta


# ----------------------------------------------------------------------------------------------
# Generation worker
# ----------------------------------------------------------------------------------------------

@dataclass
class ProxyJob:
    key: str
    media_id: str
    source_path: Path
    plan: ProxyPlan
    proxy_path: Path
    manifest_path: Path
    spec: dict[str, Any]
    status: str = "queued"        # queued | running | ready | failed | cancelled
    progress: float = 0.0
    message: str = "Queued"
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    error: str | None = None
    wall_s: float | None = None
    proc: subprocess.Popen | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "progress": round(max(0.0, min(1.0, self.progress)), 3),
            "message": self.message,
            "tier": self.plan.tier,
            "height": self.plan.height,
            "error": self.error,
            "wall_s": self.wall_s,
            "ready": self.status == "ready",
        }


class ProxyManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, ProxyJob] = {}
        self._done: dict[str, ProxyJob] = {}
        self.max_concurrent = 1  # one transcode at a time: never starve the editor / GPU

    def _running_count(self) -> int:
        return sum(1 for j in self._jobs.values() if j.status in ("queued", "running"))

    def job_for(self, media_id: str, source_path: Path, quality: str = "auto") -> ProxyJob | None:
        info = lookup_proxy(media_id, source_path, quality)
        if info["tier"] == "original":
            return None
        with self._lock:
            return self._jobs.get(info["proxy_name"]) or self._done.get(info["proxy_name"])

    def ensure(self, media_id: str, source_path: Path, quality: str = "auto") -> dict[str, Any]:
        """Return a ready proxy path, or start the background generation and return status.

        Never blocks on the transcode itself: the caller gets `{ready: False, ...}` immediately and the
        UI polls `/api/media/{id}/proxy/status`.
        """
        info = lookup_proxy(media_id, source_path, quality)
        if info["tier"] == "original":
            return {**info, "ready": True, "path": str(source_path)}
        if info["ready"]:
            return info

        plan = choose_proxy_plan(_probe_cached(source_path), quality)
        fp = source_fingerprint(source_path)
        proxy, manifest, spec = proxy_paths(media_id, plan, fp, float(_probe_cached(source_path).get("fps") or 30.0))
        key = proxy.name

        with self._lock:
            job = self._jobs.get(key)
            if job and job.status in ("queued", "running"):
                return {**info, "job": job.snapshot()}
            job = ProxyJob(key=key, media_id=media_id, source_path=source_path, plan=plan,
                           proxy_path=proxy, manifest_path=manifest, spec=spec)
            self._jobs[key] = job
        threading.Thread(target=self._run_job, args=(job,), daemon=True, name=f"capary-proxy-{media_id}").start()
        return {**info, "job": job.snapshot()}

    def cancel(self, media_id: str, source_path: Path, quality: str = "auto") -> dict[str, Any] | None:
        job = self.job_for(media_id, source_path, quality)
        if not job:
            return None
        job.cancel_event.set()
        proc = job.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        return job.snapshot()

    # ------------------------------------------------------------------------------------------

    def _proxy_command(self, job: ProxyJob, meta: dict[str, Any], output: Path) -> list[str]:
        ffmpeg = find_binary("ffmpeg")
        plan = job.plan
        src_w = int(meta.get("width") or 0)
        src_h = int(meta.get("height") or 0)
        fps = min(PROXY_MAX_FPS, float(meta.get("fps") or 30.0))
        tier_bps = {"540p": 1_600_000, "720p": 3_200_000}.get(plan.tier, 2_500_000)
        crf = 23 if plan.tier == "540p" else 22
        portrait = src_h >= src_w
        # Short side -> tier height (2160x3840 -> 720x1280 for 720p). -2 keeps the other side even.
        scale = f"scale=-2:{plan.height}:flags=bicubic"
        _ = portrait

        input_args: list[str] = []
        video_args: list[str] = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency"]
        strategy = "libx264/veryfast"
        try:
            from app.services.encoders import resolve_encoder
            from app.services.perf import probe_decoders
            # Proxy encoding is the one place where NVENC is always a win: no overlay, and the output is
            # small. Verified NVENC only (real test encode), with software as the guaranteed fallback.
            enc = resolve_encoder("h264", hw_accel="auto", quality_profile="fast", width=plan.height,
                                  height=int(plan.height * 16 / 9))
            if enc.is_hardware and enc.encoder == "h264_nvenc":
                video_args = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", str(crf),
                              "-b:v", "0", "-maxrate", str(tier_bps), "-bufsize", str(tier_bps * 2),
                              "-profile:v", "main", "-level", "3.1" if plan.tier == "540p" else "3.2"]
                strategy = "h264_nvenc"
                bench = probe_decoders(job.source_path, meta.get("video_codec"), plan.height, plan.height)
                sel = next((c for c in bench.get("candidates", []) if c.get("decoder") == bench.get("selected")), None)
                if sel and sel.get("args"):
                    input_args = list(sel["args"])
                    strategy += f" + {sel['decoder']}"
                    if sel["decoder"].startswith("nvdec"):
                        # Device frames + NVENC: filtering must stay on the GPU.
                        scale = f"scale_cuda=-2:{plan.height}:format=yuv420p"
                        strategy += " (scale_cuda)"
        except Exception:  # noqa: BLE001
            input_args, video_args = [], ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency"]
            strategy = "libx264/veryfast (fallback)"
        job.spec = {**job.spec, "stage": strategy}

        cmd = [
            ffmpeg, "-hide_banner", "-nostdin", "-y",
            *input_args,
            "-i", str(job.source_path),
            "-map", "0:v:0",
            "-vf", f"{scale},fps={fps:.3f},format=yuv420p",
            *video_args,
            "-pix_fmt", "yuv420p",
        ]
        if "libx264" in video_args:
            cmd += ["-crf", str(crf), "-maxrate", str(tier_bps), "-bufsize", str(tier_bps * 2),
                    "-profile:v", "main", "-level", "3.1" if plan.tier == "540p" else "3.2"]
        cmd += ["-g", str(int(fps)), "-keyint_min", str(int(fps)), "-sc_threshold", "0"]
        if meta.get("has_audio"):
            cmd += ["-map", "0:a:0", "-c:a", "aac", "-b:a", PROXY_AUDIO_BITRATE, "-ac", "2"]
        else:
            cmd += ["-an"]
        cmd += ["-movflags", "+faststart", "-f", "mp4", "-progress", "pipe:1", "-nostats", str(output)]
        return cmd

    def _run_job(self, job: ProxyJob) -> None:
        while True:  # simple admission control: wait for a slot
            with self._lock:
                running = [j for j in self._jobs.values() if j.status == "running"]
                if len(running) < self.max_concurrent or job.cancel_event.is_set():
                    break
            time.sleep(0.2)
        if job.cancel_event.is_set():
            job.status, job.message = "cancelled", "Cancelled"
            return

        job.status, job.message = "running", "Generating edit proxy"
        t0 = time.time()
        meta = _probe_cached(job.source_path)
        PROXIES_DIR.mkdir(parents=True, exist_ok=True)
        tmp = job.proxy_path.with_name(job.proxy_path.name + ".tmp.mp4")
        tmp.unlink(missing_ok=True)
        cmd = self._proxy_command(job, meta, tmp)
        duration = max(0.1, float(meta.get("duration") or 1.0))
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            job.proc = proc
            # Read stderr on a thread so the pipe never fills, and keep the tail for error reports.
            err_tail: list[str] = []

            def _drain() -> None:
                assert proc.stderr is not None
                for line in proc.stderr:
                    err_tail.append(line.rstrip())
                    if len(err_tail) > 40:
                        err_tail.pop(0)

            threading.Thread(target=_drain, daemon=True).start()
            assert proc.stdout is not None
            for line in proc.stdout:
                if job.cancel_event.is_set():
                    proc.terminate()
                    break
                line = line.strip()
                if line.startswith("out_time_us="):
                    try:
                        sec = int(line.split("=", 1)[1]) / 1_000_000.0
                        job.progress = min(0.99, max(0.0, sec / duration))
                        job.message = f"Generating edit proxy ({int(job.progress * 100)}%)"
                    except ValueError:
                        pass
            rc = proc.wait(timeout=600)
            if job.cancel_event.is_set():
                tmp.unlink(missing_ok=True)
                job.status, job.message = "cancelled", "Cancelled"
                return
            if rc != 0 or not tmp.is_file() or tmp.stat().st_size < 4096:
                tmp.unlink(missing_ok=True)
                job.status = "failed"
                job.error = (err_tail[-1] if err_tail else f"ffmpeg exit {rc}")[:400]
                job.message = "Proxy generation failed"
                return
            os.replace(tmp, job.proxy_path)
            manifest = {
                "spec": job.spec,
                "source_meta": {k: meta.get(k) for k in ("width", "height", "fps", "duration", "video_codec")},
                "output_size": job.proxy_path.stat().st_size,
                "created_at": time.time(),
            }
            job.manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
            job.wall_s = round(time.time() - t0, 2)
            job.progress = 1.0
            job.status, job.message = "ready", "Edit proxy ready"
        except Exception as exc:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            job.status, job.error = "failed", str(exc)[:400]
            job.message = "Proxy generation failed"
        finally:
            job.finished_at = time.time()
            with self._lock:
                self._jobs.pop(job.key, None)
                self._done[job.key] = job


proxy_manager = ProxyManager()


def progress_snapshot(proxy_path: Path) -> dict[str, Any] | None:
    """Live generation status for a proxy path (running job, finished job, or None)."""
    key = proxy_path.name
    with proxy_manager._lock:
        job = proxy_manager._jobs.get(key) or proxy_manager._done.get(key)
    return job.snapshot() if job else None


# ----------------------------------------------------------------------------------------------
# Synchronous helper (tests, CLI, and the legacy `get_or_create_preview_proxy` contract)
# ----------------------------------------------------------------------------------------------

def generate_proxy_blocking(source_path: Path, media_id: str, quality: str = "auto",
                            timeout: float = 600.0) -> dict[str, Any]:
    """Generate (or reuse) a proxy and wait for it. Returns lookup_proxy()-shaped dict."""
    info = lookup_proxy(media_id, source_path, quality)
    if info["ready"]:
        return info
    meta = _probe_cached(source_path)
    plan = choose_proxy_plan(meta, quality)
    fp = source_fingerprint(source_path)
    proxy, manifest, spec = proxy_paths(media_id, plan, fp, float(meta.get("fps") or 30.0))
    job = ProxyJob(key=proxy.name, media_id=media_id, source_path=source_path, plan=plan,
                   proxy_path=proxy, manifest_path=manifest, spec=spec)
    with proxy_manager._lock:
        proxy_manager._jobs[job.key] = job
    proxy_manager._run_job(job)
    _ = timeout
    info = lookup_proxy(media_id, source_path, quality)
    if not info["ready"]:
        raise RuntimeError(job.error or "proxy generation failed")
    return info


# ----------------------------------------------------------------------------------------------
# Cleanup
# ----------------------------------------------------------------------------------------------

def cleanup_stale_proxies(remove_all: bool = False, media_ids: list[str] | None = None) -> dict[str, Any]:
    """Delete proxies whose source vanished/changed, orphan manifests, and abandoned temp files.

    `media_ids` limits the sweep to those media items (used by "regenerate proxy"); without it every
    stale proxy is removed.
    """
    PROXIES_DIR.mkdir(parents=True, exist_ok=True)
    upload_blocks: dict[str, list[Path]] = {}
    for p in UPLOADS_DIR.glob("*"):
        if p.is_file():
            upload_blocks.setdefault(p.stem, []).append(p)

    removed = {"stale": [], "orphan_manifest": [], "temp": [], "invalid": []}
    kept = 0
    for manifest in list(PROXIES_DIR.glob("*.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest.unlink(missing_ok=True)
            removed["orphan_manifest"].append(manifest.name)
            continue
        spec_source = (data.get("spec") or {}).get("source") or {}
        src_path = Path(spec_source.get("path") or "")
        proxy = manifest.with_suffix(".mp4")
        if media_ids is not None and not any(manifest.stem.startswith(f"{mid}_") for mid in media_ids):
            kept += 1
            continue
        if remove_all or not src_path.is_file() or not src_path.resolve().is_relative_to(STORAGE_DIR.resolve()):
            for f in (proxy, manifest):
                f.unlink(missing_ok=True)
            removed["stale"].append(manifest.stem)
            continue
        st = src_path.stat()
        if int(st.st_size) != int(spec_source.get("size") or -1) or int(st.st_mtime_ns) != int(spec_source.get("mtime_ns") or -1):
            for f in (proxy, manifest):
                f.unlink(missing_ok=True)
            removed["stale"].append(manifest.stem)
            continue
        if not proxy.is_file() or int(data.get("output_size") or 0) != proxy.stat().st_size:
            for f in (proxy, manifest):
                f.unlink(missing_ok=True)
            removed["invalid"].append(manifest.stem)
            continue
        kept += 1

    for f in list(PROXIES_DIR.glob("*.mp4")):
        if f.name.endswith(".tmp.mp4") or not f.with_suffix(".json").is_file():
            try:
                if time.time() - f.stat().st_mtime > 60:
                    f.unlink(missing_ok=True)
                    removed["temp"].append(f.name)
            except OSError:
                pass
    kept_bytes = sum(p.stat().st_size for p in PROXIES_DIR.glob("*.mp4") if p.is_file())
    return {
        "removed": removed,
        "kept": kept,
        "kept_bytes": kept_bytes,
        "kept_mb": round(kept_bytes / 1e6, 1),
        "blocks": len(upload_blocks),
    }


def proxies_summary() -> dict[str, Any]:
    PROXIES_DIR.mkdir(parents=True, exist_ok=True)
    files = [p for p in PROXIES_DIR.glob("*.mp4") if p.is_file()]
    return {
        "count": len(files),
        "total_mb": round(sum(p.stat().st_size for p in files) / 1e6, 1),
        "dir": str(PROXIES_DIR),
        "active_jobs": [j.snapshot() | {"media_id": j.media_id} for j in proxy_manager._jobs.values()],
    }


_ = shutil  # keep import for callers that monkeypatch cleanup
