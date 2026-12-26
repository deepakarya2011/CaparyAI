"""FFmpeg and FFprobe media probing, audio extraction, encoder probing, and full export rendering."""
from __future__ import annotations

import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from app.services.subtitles import to_ass

TARGET_SAMPLE_RATE = 16_000

CONTAINER_VIDEO_CODECS = {
    "mp4": {"h264", "h265", "av1"},
    "mov": {"h264", "h265"},
    "mkv": {"h264", "h265", "vp9", "av1"},
    "webm": {"vp9", "av1"},
}

CONTAINER_AUDIO_CODECS = {
    "mp4": {"aac", "mp3", "none"},
    "mov": {"aac", "mp3", "none"},
    "mkv": {"aac", "opus", "mp3", "none"},
    "webm": {"opus", "none"},
}

RESOLUTION_HEIGHTS = {
    "original": None,
    "480p": 480,
    "720p": 720,
    "1080p": 1080,
    "1440p": 1440,
    "2160p": 2160,
}

ALLOWED_FPS = {"original", "24", "25", "30", "50", "60"}


def find_binary(name: str) -> str:
    custom_dir = os.environ.get("CAPARY_FFMPEG_DIR", "").strip()
    if custom_dir:
        candidate = os.path.join(custom_dir, f"{name}.exe")
        if os.path.isfile(candidate):
            return candidate
        candidate_noext = os.path.join(custom_dir, name)
        if os.path.isfile(candidate_noext):
            return candidate_noext
    found = shutil.which(name)
    if found:
        return found
    for folder in (r"D:\ffmpeg\bin", r"C:\ffmpeg\bin"):
        candidate = os.path.join(folder, f"{name}.exe")
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError(f"{name} binary not found on PATH.")


@lru_cache(maxsize=1)
def detect_ffmpeg_encoders() -> dict[str, bool]:
    """Probe FFmpeg for supported video & audio encoders."""
    wanted = (
        "libx264",
        "h264_nvenc",
        "libx265",
        "hevc_nvenc",
        "libvpx-vp9",
        "libsvtav1",
        "libaom-av1",
        "aac",
        "libopus",
        "libmp3lame",
    )
    try:
        ffmpeg = find_binary("ffmpeg")
        out = subprocess.check_output([ffmpeg, "-hide_banner", "-encoders"], stderr=subprocess.DEVNULL, text=True, timeout=10)
        return {enc: (enc in out) for enc in wanted}
    except Exception:
        return {enc: False for enc in wanted}


def detect_aspect_ratio_label(width: int, height: int) -> tuple[str, str]:
    """Return (ratio_label, orientation) from display width and height."""
    if width <= 0 or height <= 0:
        return "original", "landscape"
    orientation = "square" if width == height else ("portrait" if height > width else "landscape")
    ratio = width / height
    presets = [
        ("9:16", 9 / 16),
        ("4:5", 4 / 5),
        ("1:1", 1.0),
        ("4:3", 4 / 3),
        ("16:9", 16 / 9),
    ]
    for label, target in presets:
        if abs(ratio - target) / target <= 0.025:
            return label, orientation
    g = math.gcd(width, height)
    return f"{width // g}:{height // g}", orientation


def probe_media(media_path: Path) -> dict[str, Any]:
    ffprobe = find_binary("ffprobe")
    out = subprocess.check_output(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(media_path)],
        stderr=subprocess.PIPE,
        text=True,
        timeout=20,
    )
    data = json.loads(out)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fps = 0.0
    width = int(v_stream.get("width", 0)) if v_stream else 0
    height = int(v_stream.get("height", 0)) if v_stream else 0
    if v_stream:
        r_rate = v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "0/1"
        if "/" in str(r_rate):
            num, den = str(r_rate).split("/", 1)
            if float(den) > 0:
                fps = round(float(num) / float(den), 2)
        rot = int(float((v_stream.get("tags") or {}).get("rotate", 0) or 0))
        if not rot:
            for sd in v_stream.get("side_data_list") or []:
                if "rotation" in sd:
                    rot = int(float(sd["rotation"] or 0))
                    break
        if abs(rot) % 180 == 90:
            width, height = height, width
    aspect_ratio, orientation = detect_aspect_ratio_label(width, height)
    return {
        "duration": round(float(fmt.get("duration", 0.0) or 0.0), 3),
        "size_bytes": int(fmt.get("size", media_path.stat().st_size)),
        "width": width,
        "height": height,
        "fps": fps,
        "aspect_ratio": aspect_ratio,
        "orientation": orientation,
        "has_audio": a_stream is not None,
        "video_codec": v_stream.get("codec_name") if v_stream else None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
    }


def get_or_create_preview_proxy(
    media_path: Path,
    media_id: str,
    quality: str = "auto",
) -> tuple[Path, str]:
    """Return (editing proxy path, tier) for live preview — generating it synchronously if needed.

    Delegates to `app.services.proxies`, which owns tier selection (4K/1440p -> 720p, 1080p -> 720p or
    540p on slow machines, <=720p -> original), identity-validated caching (source size/mtime/media id
    + proxy spec) and the FFmpeg recipe. Unlike the previous implementation this never silently returns
    the ORIGINAL 4K file for a high-resolution source, and a failed proxy is surfaced instead of
    falling back to decoding 4K in the browser.

    The tier strings stay backward compatible: "original", "720p" or "540p".
    """
    from app.services import proxies as proxy_svc

    q = str(quality or "auto").lower().strip()
    if q == "480p":
        q = "540p"  # the old 480p tier; 540p keeps 16:9 at 960x540 and is now the low tier
    info = proxy_svc.ensure(media_id, media_path, q)
    if not info.get("ready") or not info.get("path"):
        info = proxy_svc.generate_proxy_blocking(media_path, media_id, q)
    return Path(info["path"]), str(info["tier"])


def extract_pcm_16k_mono(
    media_path: Path,
    work_dir: Path,
    cancel_event: Any = None,
    proc_cb: Any = None,
) -> tuple[np.ndarray, float]:
    ffmpeg = find_binary("ffmpeg")
    pcm_path = work_dir / "audio_16k.f32"
    err_path = work_dir / "ffmpeg_audio.log"
    cmd = [
        ffmpeg, "-y", "-i", str(media_path), "-vn", "-ac", "1", "-ar", str(TARGET_SAMPLE_RATE),
        "-f", "f32le", "-acodec", "pcm_f32le", str(pcm_path),
    ]
    with open(err_path, "wb") as err_f:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=err_f)
        if proc_cb:
            proc_cb(proc)
        try:
            deadline = time.monotonic() + 120.0
            while proc.poll() is None:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    raise RuntimeError("Transcription cancelled during audio extraction")
                if time.monotonic() > deadline:
                    proc.kill()
                    raise RuntimeError("FFmpeg audio extraction timed out after 120s")
                time.sleep(0.05)
        finally:
            if proc_cb:
                proc_cb(None)
    if proc.returncode != 0 or not pcm_path.is_file():
        err = err_path.read_text(encoding="utf-8", errors="replace")[-400:] if err_path.is_file() else ""
        raise RuntimeError(f"FFmpeg audio extraction failed: {err}")
    pcm = np.fromfile(pcm_path, dtype=np.float32)
    return pcm, float(len(pcm)) / float(TARGET_SAMPLE_RATE)


def validate_export_options(
    container: str,
    video_codec: str,
    audio_codec: str,
    resolution: str,
    fps: str,
) -> None:
    c = container.lower().strip()
    vc = video_codec.lower().strip()
    ac = audio_codec.lower().strip()
    if c not in CONTAINER_VIDEO_CODECS:
        raise ValueError(f"Unsupported container '{container}'. Allowed: {sorted(CONTAINER_VIDEO_CODECS)}")
    if vc not in CONTAINER_VIDEO_CODECS[c]:
        raise ValueError(f"Video codec '{vc}' is incompatible with .{c} container (allowed: {sorted(CONTAINER_VIDEO_CODECS[c])}).")
    if ac not in CONTAINER_AUDIO_CODECS[c]:
        raise ValueError(f"Audio codec '{ac}' is incompatible with .{c} container (allowed: {sorted(CONTAINER_AUDIO_CODECS[c])}).")
    if resolution not in RESOLUTION_HEIGHTS:
        raise ValueError(f"Unsupported resolution '{resolution}'.")
    if str(fps) not in ALLOWED_FPS:
        raise ValueError(f"Unsupported frame rate '{fps}'.")


def _resolve_target_dimensions(src_w: int, src_h: int, aspect_ratio: str, resolution: str) -> tuple[int, int]:
    base_h = RESOLUTION_HEIGHTS.get(resolution)
    if aspect_ratio == "9:16":
        h = base_h or 1920
        w = int(round(h * 9 / 16))
        if resolution in ("720p", "1080p", "1440p", "2160p"):
            # For portrait 9:16, 720p means 720x1280, 1080p means 1080x1920, 2160p means 2160x3840
            w = base_h
            h = int(round(w * 16 / 9))
        return w - (w % 2), h - (h % 2)
    if aspect_ratio == "4:5":
        w = base_h or 1080
        h = int(round(w * 5 / 4))
        return w - (w % 2), h - (h % 2)
    if aspect_ratio == "1:1":
        side = base_h or 1080
        return side - (side % 2), side - (side % 2)
    if aspect_ratio == "4:3":
        h = base_h or 1080
        w = int(round(h * 4 / 3))
        return w - (w % 2), h - (h % 2)
    if aspect_ratio == "16:9":
        h = base_h or 1080
        w = int(round(h * 16 / 9))
        return w - (w % 2), h - (h % 2)

    # Original aspect ratio
    if not base_h:
        return src_w - (src_w % 2), src_h - (src_h % 2)
    if src_h >= src_w:
        w = base_h
        h = int(round(w * src_h / max(1, src_w)))
    else:
        h = base_h
        w = int(round(h * src_w / max(1, src_h)))
    return max(2, w - (w % 2)), max(2, h - (h % 2))


def _resolve_video_encoder(
    video_codec: str,
    hw_accel: str,
    crf: int,
    video_bitrate: str | None,
    performance: str = "auto",
    *,
    width: int = 1920,
    height: int = 1080,
) -> tuple[str, list[str]]:
    """Pick the encoder that will ACTUALLY be used for this export.

    Hardware encoders are only selected when a real short test encode succeeded and was verified with
    ffprobe (see `app.services.perf.available_export_encoders`); otherwise a software encoder is used.
    The renderer also re-reads the encoder from FFmpeg's own log, so the report can never claim NVENC
    when the fallback actually produced the file.
    """
    from dataclasses import replace

    from app.services.encoders import resolve_encoder

    res = resolve_encoder(
        video_codec,
        hw_accel=hw_accel,
        quality_profile=performance,
        video_bitrate=video_bitrate,
        width=width,
        height=height,
    )
    if crf:
        res = replace(res, args=_apply_crf_hint(res.args, res.encoder, crf, performance))
    return res.encoder, res.args


def _apply_crf_hint(args: list[str], encoder: str, crf: int, performance: str) -> list[str]:
    """Honour an explicit user CRF (legacy API) without breaking NVENC constant-quality mode."""
    from app.services.encoders import NVENC_CQ, X264_CRF, resolve_quality_profile

    profile = resolve_quality_profile(performance, crf)
    out = list(args)

    def _set(flag: str, value: str) -> None:
        if flag in out:
            out[out.index(flag) + 1] = value
        else:
            out.extend([flag, value])

    if encoder in ("h264_nvenc", "hevc_nvenc", "av1_nvenc"):
        key = "h264" if encoder == "h264_nvenc" else ("h265" if encoder == "hevc_nvenc" else "av1")
        limit = 63 if key == "av1" else 51
        _set("-cq", str(max(1, min(limit, NVENC_CQ[key][profile] + (int(crf) - X264_CRF["balanced"])))))
    elif encoder in ("libx264", "libx265"):
        _set("-crf", str(int(crf)))
    elif encoder == "libsvtav1":
        _set("-crf", str(max(0, min(63, int(crf) + 14))))
    return out


def render_burned_video(
    media_path: Path,
    output_path: Path,
    segments: list[dict[str, Any]],
    style: dict[str, Any] | None = None,
    aspect_ratio: str = "original",
    export_cfg: dict[str, Any] | None = None,
    media_edits: dict[str, Any] | None = None,
    progress_cb: Any = None,
    cancel_event: Any = None,
    proc_cb: Any = None,
) -> Path:
    """Render video with media edits, ASS caption burn-in, resolution, FPS, and codec/container."""
    ffmpeg = find_binary("ffmpeg")
    cfg = export_cfg or {}
    container = str(cfg.get("container", "mp4")).lower()
    video_codec = str(cfg.get("video_codec", "h264")).lower()
    audio_codec = str(cfg.get("audio_codec", "aac")).lower()
    resolution = str(cfg.get("resolution", "original"))
    fps = str(cfg.get("fps", "original"))
    crf = int(cfg.get("crf", 20))
    video_bitrate = str(cfg.get("video_bitrate") or "").strip() or None
    audio_bitrate = str(cfg.get("audio_bitrate") or "192k").strip()
    hw_accel = str(cfg.get("hw_accel", "auto")).lower()

    validate_export_options(container, video_codec, audio_codec, resolution, fps)

    meta = probe_media(media_path)
    src_dur = max(0.1, float(meta.get("duration") or 1.0))
    src_w = meta["width"] or 1080
    src_h = meta["height"] or 1920

    edits = media_edits or {}
    trim_start = max(0.0, float(edits.get("trimStart", 0.0) or 0.0))
    trim_end = float(edits.get("trimEnd", 0.0) or 0.0)
    speed = max(0.5, min(2.0, float(edits.get("speed", 1.0) or 1.0)))
    rotation = int(edits.get("rotation", 0) or 0)
    flip_h = bool(edits.get("flipH", False))
    flip_v = bool(edits.get("flipV", False))
    volume = max(0.0, min(2.0, float(edits.get("volume", 1.0) if edits.get("volume") is not None else 1.0)))
    muted = bool(edits.get("muted", False))
    color_grade = str(edits.get("colorGrade", "none")).lower()

    eff_end = trim_end if trim_end > trim_start else src_dur
    total_duration = max(0.1, (eff_end - trim_start) / speed)

    target_w, target_h = _resolve_target_dimensions(src_w, src_h, aspect_ratio, resolution)

    vf_parts: list[str] = []
    if rotation == 90:
        vf_parts.append("transpose=1")
    elif rotation == 180:
        vf_parts.append("transpose=1,transpose=1")
    elif rotation == 270:
        vf_parts.append("transpose=2")
    if flip_h:
        vf_parts.append("hflip")
    if flip_v:
        vf_parts.append("vflip")
    if speed != 1.0:
        vf_parts.append(f"setpts=PTS/{speed:.4f}")

    if color_grade == "cinema":
        vf_parts.append("eq=contrast=1.12:saturation=0.92:brightness=-0.02")
    elif color_grade == "warm":
        vf_parts.append("colorbalance=rs=0.08:gs=0.02:bs=-0.06")
    elif color_grade == "cool":
        vf_parts.append("colorbalance=rs=-0.06:gs=0.01:bs=0.09")
    elif color_grade == "vivid":
        vf_parts.append("eq=contrast=1.1:saturation=1.28")
    elif color_grade == "noir":
        vf_parts.append("hue=s=0,eq=contrast=1.18")

    # Apply timeline-range clip effects (with FFmpeg enable='between(t,start,end)')
    for fx in edits.get("clipEffects") or []:
        fx_id = str(fx.get("id", "")).lower()
        t0 = max(0.0, float(fx.get("startTime", 0.0) or 0.0))
        t1 = max(t0 + 0.05, float(fx.get("endTime", total_duration) or total_duration))
        inten = max(0.1, min(1.0, float(fx.get("intensity", 0.6) or 0.6)))
        en = f"enable='between(t,{t0:.2f},{t1:.2f})'"
        if fx_id in ("blur", "bg-blur", "motion-blur"):
            vf_parts.append(f"gblur=sigma={round(inten * 8, 1)}:{en}")
        elif fx_id == "bw":
            vf_parts.append(f"hue=s=0:{en}")
        elif fx_id in ("vignette", "spotlight"):
            vf_parts.append(f"vignette=angle={round(0.4 + inten * 0.5, 2)}:{en}")
        elif fx_id == "sharpen":
            vf_parts.append(f"unsharp=5:5:{round(inten * 1.5, 2)}:{en}")
        elif fx_id in ("film-grain", "noise", "vhs"):
            vf_parts.append(f"noise=alls={int(round(inten * 24))}:allf=t+u:{en}")
        elif fx_id in ("color-grading", "vintage-film", "bloom", "glow", "flash"):
            br = round(inten * 0.15, 2) if fx_id in ("bloom", "glow", "flash") else 0.0
            sat = round(1.0 + inten * 0.25, 2) if fx_id != "vintage-film" else round(1.0 - inten * 0.2, 2)
            vf_parts.append(f"eq=brightness={br}:saturation={sat}:{en}")

    # Apply clip-to-clip transition pulses at boundary timestamps
    for tr in edits.get("clipTransitions") or []:
        tr_id = str(tr.get("id", "")).lower()
        at_t = max(0.0, float(tr.get("atTime", 0.0) or 0.0))
        dur = max(0.1, float(tr.get("duration", 0.35) or 0.35))
        half = dur / 2.0
        t0, t1 = max(0.0, at_t - half), at_t + half
        en = f"enable='between(t,{t0:.2f},{t1:.2f})'"
        if tr_id in ("flash", "light-leak", "film-burn"):
            vf_parts.append(f"eq=brightness=0.35:{en}")
        elif tr_id in ("blur", "whip-pan", "zoom-in", "zoom-out"):
            vf_parts.append(f"gblur=sigma=5.0:{en}")
        elif tr_id in ("cross-dissolve", "swipe-left", "swipe-right", "vertical-swipe", "push", "pull"):
            vf_parts.append(f"eq=contrast=0.85:brightness=-0.1:{en}")

    vf_parts.append(f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black")

    # Adjust segment timestamps when trimmed/speed-adjusted so burned captions stay synced
    adj_segments = []
    for seg in segments:
        s = (float(seg["start"]) - trim_start) / speed
        e = (float(seg["end"]) - trim_start) / speed
        if e <= 0:
            continue
        adj_segments.append({**seg, "start": max(0.0, s), "end": max(0.0, e)})

    ass_path = output_path.with_suffix(".ass")
    ass_path.write_text(to_ass(adj_segments, style=style, play_res_x=target_w, play_res_y=target_h), encoding="utf-8")
    escaped_ass = str(ass_path).replace("\\", "/").replace(":", "\\:")
    fonts_dir = Path(__file__).resolve().parents[2] / "assets" / "fonts"
    if fonts_dir.is_dir():
        escaped_fonts = str(fonts_dir).replace("\\", "/").replace(":", "\\:")
        vf_parts.append(f"ass='{escaped_ass}':fontsdir='{escaped_fonts}'")
    else:
        vf_parts.append(f"ass='{escaped_ass}'")
    vf_filter = ",".join(vf_parts)

    enc_name, v_args = _resolve_video_encoder(video_codec, hw_accel, crf, video_bitrate, str(cfg.get("performance", "auto")))

    def _build_cmd(video_args: list[str]) -> list[str]:
        c = [ffmpeg, "-y"]
        if trim_start > 0:
            c.extend(["-ss", f"{trim_start:.3f}"])
        if trim_end > trim_start:
            c.extend(["-to", f"{trim_end:.3f}"])
        c.extend(["-i", str(media_path), "-vf", vf_filter])
        if fps != "original":
            c.extend(["-r", str(fps)])
        c.extend(video_args)
        c.extend(["-pix_fmt", "yuv420p"])

        if not meta.get("has_audio") or audio_codec == "none" or muted or volume == 0.0:
            c.append("-an")
        else:
            af_parts: list[str] = []
            if speed != 1.0:
                af_parts.append(f"atempo={speed:.3f}")
            if volume != 1.0:
                af_parts.append(f"volume={volume:.2f}")
            if af_parts:
                c.extend(["-af", ",".join(af_parts)])
            a_enc = "libopus" if audio_codec == "opus" else ("libmp3lame" if audio_codec == "mp3" else "aac")
            c.extend(["-c:a", a_enc, "-b:a", audio_bitrate])

        if container in ("mp4", "mov"):
            c.extend(["-movflags", "+faststart"])
        c.extend(["-progress", "pipe:1", "-nostats", str(output_path)])
        return c

    def _run_ffmpeg(cmd: list[str]) -> tuple[int, str]:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc_cb:
            proc_cb(proc)
        tail_lines: list[str] = []
        if proc.stdout:
            for raw_line in proc.stdout:
                if cancel_event and cancel_event.is_set():
                    proc.terminate()
                    break
                line = raw_line.strip()
                tail_lines.append(line)
                if len(tail_lines) > 25:
                    tail_lines.pop(0)
                if line.startswith("out_time_us=") and progress_cb:
                    try:
                        out_sec = int(line.split("=", 1)[1]) / 1_000_000.0
                        frac = min(0.98, max(0.05, out_sec / total_duration))
                        progress_cb(frac, f"Rendering {container.upper()} ({int(frac * 100)}%)...")
                    except ValueError:
                        pass
        rc = proc.wait(timeout=300)
        return rc, "\n".join(tail_lines)

    try:
        rc, log_tail = _run_ffmpeg(_build_cmd(v_args))
        # Automatic CPU fallback if NVENC fails on unsupported driver/resolution
        if rc != 0 and "nvenc" in enc_name and not (cancel_event and cancel_event.is_set()):
            _, cpu_v_args = _resolve_video_encoder(video_codec, "cpu", crf, video_bitrate)
            rc, log_tail = _run_ffmpeg(_build_cmd(cpu_v_args))
        if (cancel_event and cancel_event.is_set()) or rc != 0 or not output_path.is_file():
            output_path.unlink(missing_ok=True)
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Render cancelled")
            raise RuntimeError(f"FFmpeg render failed: {log_tail[-400:]}")
        return output_path
    finally:
        ass_path.unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------------
# Browser caption renderer (default export path)
# ------------------------------------------------------------------------------------------------

VIDEO_FILTER_GRADES = {
    "cinema": "eq=contrast=1.12:saturation=0.92:brightness=-0.02",
    "warm": "colorbalance=rs=0.08:gs=0.02:bs=-0.06",
    "cool": "colorbalance=rs=-0.06:gs=0.01:bs=0.09",
    "vivid": "eq=contrast=1.1:saturation=1.28",
    "noir": "hue=s=0,eq=contrast=1.18",
}


def _ffmpeg_video_prefilters(
    rotation: int,
    flip_h: bool,
    flip_v: bool,
    speed: float,
    color_grade: str,
    clip_effects: list[dict[str, Any]],
    total_duration: float,
) -> list[str]:
    """Source-video transforms that must match the live preview's CSS.

    These run on the source BEFORE compositing the caption overlay so caption layout is unaffected.
    """
    parts: list[str] = []
    if rotation == 90:
        parts.append("transpose=1")
    elif rotation == 180:
        parts.append("transpose=1,transpose=1")
    elif rotation == 270:
        parts.append("transpose=2")
    if flip_h:
        parts.append("hflip")
    if flip_v:
        parts.append("vflip")
    if speed != 1.0:
        parts.append(f"setpts=PTS/{speed:.4f}")

    grade = VIDEO_FILTER_GRADES.get(color_grade)
    if grade:
        parts.append(grade)

    for fx in clip_effects or []:
        fx_id = str(fx.get("id", "")).lower()
        t0 = max(0.0, float(fx.get("startTime", 0.0) or 0.0))
        t1 = max(t0 + 0.05, float(fx.get("endTime", total_duration) or total_duration))
        inten = max(0.1, min(1.0, float(fx.get("intensity", 0.6) or 0.6)))
        en = f"enable='between(t,{t0:.2f},{t1:.2f})'"
        if fx_id in ("blur", "bg-blur", "motion-blur"):
            parts.append(f"gblur=sigma={round(inten * 8, 1)}:{en}")
        elif fx_id == "bw":
            parts.append(f"hue=s=0:{en}")
        elif fx_id in ("vignette", "spotlight"):
            parts.append(f"vignette=angle={round(0.4 + inten * 0.5, 2)}:{en}")
        elif fx_id == "sharpen":
            parts.append(f"unsharp=5:5:{round(inten * 1.5, 2)}:{en}")
        elif fx_id in ("film-grain", "noise", "vhs"):
            parts.append(f"noise=alls={int(round(inten * 24))}:allf=t+u:{en}")
        elif fx_id in ("color-grading", "vintage-film", "bloom", "glow", "flash"):
            br = round(inten * 0.15, 2) if fx_id in ("bloom", "glow", "flash") else 0.0
            sat = round(1.0 + inten * 0.25, 2) if fx_id != "vintage-film" else round(1.0 - inten * 0.2, 2)
            parts.append(f"eq=brightness={br}:saturation={sat}:{en}")
    return parts


def _logical_overlay_size(target_w: int, target_h: int, aspect_ratio: str, src_w: int, src_h: int) -> tuple[int, int]:
    """Pixel size the caption overlay is authored at (the canonical composition for this output).

    The composite overlays source + caption at this LOGICAL size and scales once to the output, so at
    2160x3840 the caption layer and the frame that goes through the overlay are 1080x1920 — exact
    relative geometry, and the same output pixels as compositing at full size (comprehensive test).
    A ratio that has no canonical preset falls back to the output size (no resize).
    """
    ratio = target_w / max(1, target_h)
    presets = [
        (9 / 16, (1080, 1920)),
        (16 / 9, (1920, 1080)),
        (1.0, (1080, 1080)),
        (4 / 5, (1080, 1350)),
        (4 / 3, (1440, 1080)),
    ]
    for target, dims in presets:
        if abs(ratio - target) / target < 0.025:
            return dims
    even = lambda v: max(2, int(v) - (int(v) % 2))  # noqa: E731
    return even(target_w), even(target_h)
    _ = src_w, src_h, aspect_ratio


def render_caption_export(
    media_path: Path,
    output_path: Path,
    segments: list[dict[str, Any]],
    style: dict[str, Any] | None = None,
    aspect_ratio: str = "original",
    export_cfg: dict[str, Any] | None = None,
    media_edits: dict[str, Any] | None = None,
    progress_cb: Any = None,
    stage_cb: Any = None,
    cancel_event: Any = None,
    proc_cb: Any = None,
    diagnose: bool = False,
) -> Path:
    """Export via an 8-stage sequential pipeline with bounded per-stage queues:

    1. preparing          - Validate media, settings, disk space, workspace, encoder/decoder.
    2. decoding           - Compute timeline timestamps, segment styles, and FFmpeg filter graph.
    3. rendering          - Run Chromium alone to render deduplicated caption overlays to disk, then close Chromium.
    4. validating_frames  - Verify frame count, existence, and valid WebP/PNG headers in manifest.
    5. encoding           - Encode video-only stream via bounded pipe + NVENC (or software fallback).
    6. audio              - Process trimmed/adjusted audio track separately.
    7. muxing             - Stream-copy video + audio into final container (no video re-encode).
    8. validating         - Run FFprobe on output and clean up temporary workspace.
    """
    import logging
    import shutil
    import tempfile
    from app.services.encoders import build_cuda_filter_complex, choose_decode_strategy, resolve_encoder
    from app.services.export_renderer import BrowserCaptureSession, FontVerificationError
    from app.services.perf import PipelineMetrics, ResourceSampler

    export_logger = logging.getLogger("capary.export")
    ffmpeg = find_binary("ffmpeg")
    cfg = export_cfg or {}
    container = str(cfg.get("container", "mp4")).lower()
    video_codec = str(cfg.get("video_codec", "h264")).lower()
    audio_codec = str(cfg.get("audio_codec", "aac")).lower()
    resolution = str(cfg.get("resolution", "original"))
    fps_req = str(cfg.get("fps", "original"))
    crf = int(cfg.get("crf", 20))
    video_bitrate = str(cfg.get("video_bitrate") or "").strip() or None
    audio_bitrate = str(cfg.get("audio_bitrate") or "192k").strip()
    hw_accel = str(cfg.get("hw_accel", "auto")).lower()
    performance = str(cfg.get("performance", "auto")).lower()
    queue_depth = int(cfg.get("queue_depth") or 2)
    t_pipeline = time.perf_counter()
    stage_timings: dict[str, float] = {}

    def _emit(stage: str, stage_frac: float, overall_frac: float, message: str,
              cur_frame: int = 0, tot_frames: int = 0, enc_fps: float = 0.0,
              rend_fps: float = 0.0, init_s: float = 0.0, frame_done: bool = False) -> None:
        if stage_cb:
            try:
                stage_cb(stage, stage_frac, overall_frac, message, cur_frame, tot_frames, enc_fps,
                         rend_fps=rend_fps, init_s=init_s, frame_done=frame_done)
            except TypeError:
                stage_cb(stage, stage_frac, overall_frac, message, cur_frame, tot_frames, enc_fps)
        elif progress_cb:
            progress_cb(overall_frac, message)

    # ---- STAGE 1: PREPARE ------------------------------------------------------------------
    t_s1 = time.perf_counter()
    _emit("preparing", 0.1, 0.01, "Validating media & export settings...")
    validate_export_options(container, video_codec, audio_codec, resolution, fps_req)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        free_bytes = shutil.disk_usage(output_path.parent).free
        if free_bytes < 256 * 1024 * 1024:
            raise RuntimeError(f"Insufficient disk space for export ({free_bytes / (1024**2):.0f} MB free, need >= 256 MB).")
    except OSError:
        pass

    meta = probe_media(media_path)
    src_dur = max(0.1, float(meta.get("duration") or 1.0))
    src_w = meta["width"] or 1080
    src_h = meta["height"] or 1920
    src_fps = float(meta.get("fps") or 30.0) or 30.0
    has_audio = bool(meta.get("has_audio"))

    edits = media_edits or {}
    trim_start = max(0.0, float(edits.get("trimStart", 0.0) or 0.0))
    trim_end = float(edits.get("trimEnd", 0.0) or 0.0)
    speed = max(0.5, min(2.0, float(edits.get("speed", 1.0) or 1.0)))
    rotation = int(edits.get("rotation", 0) or 0)
    flip_h = bool(edits.get("flipH", False))
    flip_v = bool(edits.get("flipV", False))
    volume = max(0.0, min(2.0, float(edits.get("volume", 1.0) if edits.get("volume") is not None else 1.0)))
    muted = bool(edits.get("muted", False))
    color_grade = str(edits.get("colorGrade", "none")).lower()

    eff_end = trim_end if trim_end > trim_start else src_dur
    total_duration = max(0.1, (eff_end - trim_start) / speed)
    target_w, target_h = _resolve_target_dimensions(src_w, src_h, aspect_ratio, resolution)
    out_fps = src_fps if fps_req == "original" else float(fps_req)
    total_frames = max(1, int(round(total_duration * out_fps)))

    encoder = resolve_encoder(video_codec, hw_accel=hw_accel, quality_profile=performance, crf=crf,
                              video_bitrate=video_bitrate, width=target_w, height=target_h, fps=out_fps)
    v_args = _apply_crf_hint(encoder.args, encoder.encoder, crf, performance) if crf else encoder.args
    decoder = choose_decode_strategy(media_path, meta.get("video_codec"), hw_accel, encoder, target_w, target_h)
    decoder_measured = None
    if "x" in decoder.reason:
        try:
            decoder_measured = decoder.reason.split("(", 1)[1].split("x", 1)[0]
        except Exception:  # noqa: BLE001
            decoder_measured = None

    metrics = PipelineMetrics(total_frames)
    metrics.note("encoder_requested", encoder.encoder)
    metrics.note("encoder_reason", encoder.reason)
    metrics.note("decoder_requested", decoder.name)
    metrics.note("decoder_reason", decoder.reason)
    metrics.note("quality_profile", encoder.quality_profile)
    try:
        from app.services.perf import persist_capabilities
        persist_capabilities()
    except Exception:  # noqa: BLE001
        pass
    stage_timings["preparing"] = round(time.perf_counter() - t_s1, 3)
    export_logger.info("STAGE 1 preparing done in %.2fs (%dx%d @ %gf, %d frames)", stage_timings["preparing"], target_w, target_h, out_fps, total_frames)

    # ---- STAGE 2: DECODE / FRAME PREPARATION -----------------------------------------------
    t_s2 = time.perf_counter()
    _emit("decoding", 0.2, 0.05, f"Preparing {total_frames} frame timestamps & source decode graph...", 0, total_frames)
    timestamps = [i / out_fps for i in range(total_frames)]
    adj_segments: list[dict[str, Any]] = []
    for seg in segments:
        s = (float(seg["start"]) - trim_start) / speed
        e = (float(seg["end"]) - trim_start) / speed
        if e <= 0 or s >= total_duration:
            continue
        words = []
        for w in seg.get("words") or []:
            ws = (float(w.get("start", seg["start"])) - trim_start) / speed
            we = (float(w.get("end", seg["end"])) - trim_start) / speed
            words.append({**w, "start": max(0.0, ws), "end": max(0.0, we)})
        adj_segments.append({**seg, "start": max(0.0, s), "end": min(total_duration, max(0.0, e)), "words": words})

    base_style = style or {}
    seg_styles: dict[str, dict[str, Any]] = {}
    for seg in adj_segments:
        seg_styles[str(seg.get("id"))] = {**base_style, **(seg.get("style") or {})}
    if not seg_styles and adj_segments:
        seg_styles[str(adj_segments[0].get("id"))] = base_style

    pre_filters = _ffmpeg_video_prefilters(
        rotation, flip_h, flip_v, speed, color_grade, list(edits.get("clipEffects") or []), total_duration,
    )
    source_effect_filters = list(pre_filters)
    pre_filters.append(f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease")
    pre_filters.append(f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:black")
    pre_filters.append("setsar=1")
    logical_w, logical_h = _logical_overlay_size(target_w, target_h, aspect_ratio, src_w, src_h)

    filter_complex = (
        f"[0:v]{','.join(pre_filters)}[src];"
        f"[1:v]format=rgba,scale={target_w}:{target_h}:flags=bicubic[overlay];"
        f"[src][overlay]overlay=0:0:eof_action=repeat:shortest=0,format=yuv420p[v]"
    )
    metrics.note("overlay_logical_size", [logical_w, logical_h])
    if decoder.device_frames:
        source_aspect = (src_h / src_w if rotation % 180 else src_w / src_h) if src_h and src_w else 0
        output_aspect = target_w / target_h
        can_scale_on_gpu = (not source_effect_filters and abs(source_aspect - output_aspect) < 0.002)
        filter_complex = build_cuda_filter_complex(
            [] if can_scale_on_gpu else pre_filters,
            target_w, target_h, logical_w, logical_h,
        )
        metrics.note("composite_path", "cuda")
    else:
        metrics.note("composite_path", "cpu")
    overlay_codec = "webp" if str(cfg.get("overlay_format") or "png").lower() == "webp" else "png"
    stage_timings["decoding"] = round(time.perf_counter() - t_s2, 3)
    export_logger.info("STAGE 2 decoding/prep done in %.2fs", stage_timings["decoding"])

    sampler = ResourceSampler(interval=0.5).start()
    tmp_dir_obj = tempfile.TemporaryDirectory(prefix="capary_stage_", dir=str(output_path.parent))
    tmp_dir = Path(tmp_dir_obj.name)
    diagnostics: dict[str, Any] = {}
    rc = 1
    log_tail = ""
    encoder_used = ""
    claimed = encoder.encoder

    try:
        # ---- STAGE 3: CAPTION COMPOSITION (Chromium runs ALONE, then closes) ---------------
        t_s3 = time.perf_counter()
        _emit("initializing_renderer", 0.1, 0.06, "Initializing Chromium renderer & loading fonts...", 0, total_frames)
        overlays_dir = tmp_dir / "overlays"
        overlays_dir.mkdir(parents=True, exist_ok=True)
        manifest: list[Path] = []
        unique_files: list[Path] = []
        last_bytes_id: int | None = None
        last_file_path: Path | None = None

        with BrowserCaptureSession(
            width=logical_w, height=logical_h, fps=out_fps, style=base_style, segments=adj_segments,
            aspect={"cssAspectRatio": f"{logical_w} / {logical_h}",
                    "orientation": "landscape" if logical_w >= logical_h else "portrait"},
            media_edits={**edits, "clipEffects": []}, captions_visible=True,
            style_for_segment=seg_styles,
        ) as session:
            diagnostics = session.diagnostics
            init_s = session.init_duration_s
            stage_timings["initializing_renderer"] = init_s
            t_frames_start = time.perf_counter()
            last_emit_at = t_frames_start
            render_tid = threading.get_ident()
            render_wd_stop = threading.Event()
            render_wd_state = {"last_frame_mono": t_frames_start, "cur_idx": 0, "last_file": None, "stall_msg": None}
            frame_stall_sec = float(cfg.get("frame_stall_timeout_sec") or 20.0)

            def _render_frame_watchdog() -> None:
                import traceback as _tb
                while not render_wd_stop.is_set():
                    time.sleep(1.0)
                    if render_wd_stop.is_set():
                        break
                    if cancel_event and cancel_event.is_set():
                        render_wd_stop.set()
                        try:
                            if session._browser is not None:
                                session._browser.close()
                        except Exception:
                            pass
                        break
                    idle_f = time.monotonic() - render_wd_state["last_frame_mono"]
                    if idle_f >= frame_stall_sec:
                        frames_map = sys._current_frames()
                        stack_txt = "".join(_tb.format_stack(frames_map[render_tid])) if render_tid in frames_map else "unavailable"
                        msg = (
                            f"Caption rendering stalled at frame {render_wd_state['cur_idx']}/{total_frames} "
                            f"(no frame completed for {idle_f:.1f}s; last_file={render_wd_state['last_file']})."
                        )
                        render_wd_state["stall_msg"] = msg
                        export_logger.error("%s\nWorker stack:\n%s", msg, stack_txt)
                        render_wd_stop.set()
                        try:
                            if session._browser is not None:
                                session._browser.close()
                        except Exception:
                            pass
                        break

            render_wd = threading.Thread(target=_render_frame_watchdog, daemon=True, name="capary-render-watchdog")
            render_wd.start()
            _emit("rendering", 0.0, 0.08, f"Renderer ready ({init_s:.1f}s). Capturing frame 1/{total_frames}...", 0, total_frames, init_s=init_s)
            try:
                for idx, frame_bytes in enumerate(
                    session.frame_stream(timestamps, queue_depth=queue_depth, cancel_event=cancel_event, metrics=metrics)
                ):
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("Render cancelled")
                    b_id = id(frame_bytes)
                    if b_id == last_bytes_id and last_file_path is not None:
                        manifest.append(last_file_path)
                    else:
                        fp = overlays_dir / f"u_{len(unique_files):06d}.{overlay_codec}"
                        fp.write_bytes(frame_bytes)
                        unique_files.append(fp)
                        last_bytes_id = b_id
                        last_file_path = fp
                        manifest.append(fp)
                    now_f = time.perf_counter()
                    render_wd_state["last_frame_mono"] = time.monotonic()
                    render_wd_state["cur_idx"] = idx + 1
                    render_wd_state["last_file"] = last_file_path.name if last_file_path else None
                    if idx == 0 or idx % 5 == 0 or idx == total_frames - 1 or (now_f - last_emit_at) >= 0.4:
                        last_emit_at = now_f
                        s_frac = (idx + 1) / max(1, total_frames)
                        r_fps = (idx + 1) / max(1e-6, now_f - t_frames_start)
                        _emit("rendering", s_frac, 0.08 + 0.40 * s_frac,
                              f"Rendering captions ({idx + 1}/{total_frames}) @ {r_fps:.1f} fps...",
                              idx + 1, total_frames, rend_fps=r_fps, init_s=init_s, frame_done=True)
            finally:
                render_wd_stop.set()
                render_wd.join(timeout=2)
            if render_wd_state["stall_msg"]:
                raise RuntimeError(render_wd_state["stall_msg"])
        # BrowserCaptureSession is now closed and VRAM/RAM from Chromium is released!
        stage_timings["rendering"] = round(time.perf_counter() - t_s3, 3)
        export_logger.info("STAGE 3 rendering done in %.2fs (%d total, %d unique files)", stage_timings["rendering"], len(manifest), len(unique_files))

        # ---- STAGE 4: FRAME VALIDATION -------------------------------------------------------
        t_s4 = time.perf_counter()
        _emit("validating_frames", 0.2, 0.49, f"Validating {len(manifest)} rendered caption frames...", len(manifest), total_frames)
        if len(manifest) != total_frames:
            raise RuntimeError(f"Frame validation failed: expected {total_frames} frames, got {len(manifest)}.")
        for uf in unique_files:
            if not uf.is_file() or uf.stat().st_size < 16:
                raise RuntimeError(f"Frame validation failed: missing or empty overlay frame {uf.name}.")
            with uf.open("rb") as f:
                hdr = f.read(12)
            valid_webp = overlay_codec == "webp" and hdr[:4] == b"RIFF" and hdr[8:12] == b"WEBP"
            valid_png = overlay_codec == "png" and hdr[:8] == b"\x89PNG\r\n\x1a\n"
            if not (valid_webp or valid_png):
                raise RuntimeError(f"Frame validation failed: corrupt {overlay_codec} header in {uf.name}.")
        stage_timings["validating_frames"] = round(time.perf_counter() - t_s4, 3)
        export_logger.info("STAGE 4 validating_frames done in %.2fs", stage_timings["validating_frames"])

        # ---- STAGE 5: VIDEO ENCODING (FFmpeg video-only via run-length ffconcat) -------------
        video_only_path = tmp_dir / f"video_only.{container}"
        ffconcat_path = tmp_dir / "overlays.ffconcat"
        # Run-length encode consecutive identical overlay frames so FFmpeg decodes & GPU-uploads
        # ONLY unique caption frames instead of decoding duplicate frames at 60 FPS!
        ff_lines = ["ffconcat version 1.0"]
        run_fp = manifest[0]
        run_cnt = 1
        for fp in manifest[1:]:
            if fp == run_fp:
                run_cnt += 1
            else:
                ff_lines.append(f"file '{run_fp.as_posix()}'")
                ff_lines.append(f"duration {run_cnt / out_fps:.6f}")
                run_fp = fp
                run_cnt = 1
        ff_lines.append(f"file '{run_fp.as_posix()}'")
        ff_lines.append(f"duration {run_cnt / out_fps:.6f}")
        ff_lines.append(f"file '{run_fp.as_posix()}'")  # ffconcat requires trailing file entry
        ffconcat_path.write_text("\n".join(ff_lines), encoding="utf-8")

        def _build_video_cmd(video_args: list[str]) -> list[str]:
            c = [ffmpeg, "-hide_banner", "-loglevel", "info", "-y"]
            c.extend(decoder.input_args)
            if trim_start > 0:
                c.extend(["-ss", f"{trim_start:.3f}"])
            c.extend(["-i", str(media_path)])
            c.extend(["-itsoffset", f"{trim_start:.3f}"])
            c.extend(["-f", "concat", "-safe", "0", "-i", str(ffconcat_path)])
            c.extend(["-filter_complex", filter_complex, "-map", "[v]"])
            if fps_req != "original" and speed == 1.0:
                c.extend(["-r", str(fps_req)])
            c.extend(video_args)
            c.extend(["-pix_fmt", "yuv420p", "-t", f"{total_duration:.3f}", "-an", "-map_metadata", "-1"])
            c.extend(["-progress", "pipe:1", "-nostats", "-f", container, str(video_only_path)])
            return c

        def _run_video_encode(video_args: list[str]) -> tuple[int, str, str]:
            if os.environ.get("CAPARY_PROBE_SPAWN") == "1":
                return 0, "probe", "probe"
            cmd = _build_video_cmd(video_args)
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if proc_cb:
                proc_cb(proc)
            logs: list[str] = []
            problems: list[str] = []
            enc_name = {"value": ""}
            stop_event = threading.Event()
            stall_error: dict[str, str | None] = {"msg": None}
            activity = {"last_at": time.monotonic(), "encoded": 0, "fps": 0.0}

            def _read_stderr() -> None:
                assert proc.stderr is not None
                for raw in iter(proc.stderr.readline, b""):
                    line = raw.decode("utf-8", "replace").rstrip()
                    if not line:
                        continue
                    logs.append(line)
                    if len(logs) > 120:
                        logs.pop(0)
                    m = re.search(r"encoder\s*:\s*([A-Za-z0-9_-]+)", line, re.I)
                    if m:
                        enc_name["value"] = m.group(1)
                    low = line.lower()
                    if ("output file is empty" in low or "nothing was encoded" in low or "no packets" in low
                            or "does not contain any stream" in low):
                        problems.append(line)

            def _read_progress() -> None:
                assert proc.stdout is not None
                for raw in iter(proc.stdout.readline, b""):
                    line = raw.decode("utf-8", "replace").strip()
                    if line.startswith("frame="):
                        try:
                            activity["encoded"] = int(line.split("=", 1)[1])
                            activity["last_at"] = time.monotonic()
                        except ValueError:
                            pass
                    elif line.startswith("fps="):
                        try:
                            activity["fps"] = float(line.split("=", 1)[1])
                        except ValueError:
                            pass
                    elif line.startswith("out_time_us="):
                        try:
                            out_sec = int(line.split("=", 1)[1]) / 1_000_000.0
                            activity["last_at"] = time.monotonic()
                            s_frac = min(1.0, out_sec / max(1e-6, total_duration))
                            _emit("encoding", s_frac, 0.52 + 0.34 * s_frac,
                                  f"Encoding {container.upper()} ({int(100 * s_frac)}%) | {activity['encoded']}/{total_frames} frames @ {activity['fps']:.1f} fps",
                                  activity["encoded"], total_frames, activity["fps"])
                        except ValueError:
                            pass

            def _watchdog() -> None:
                stall_threshold = float(cfg.get("stall_timeout_sec") or 90.0)
                while not stop_event.is_set():
                    time.sleep(1.0)
                    if stop_event.is_set() or proc.poll() is not None:
                        break
                    if cancel_event and cancel_event.is_set():
                        stop_event.set()
                        try:
                            proc.kill()
                        except Exception:
                            pass
                        break
                    idle = time.monotonic() - activity["last_at"]
                    if idle >= stall_threshold:
                        stall_error["msg"] = (
                            f"Video encoding stalled for {idle:.0f}s (encoded={activity['encoded']}/{total_frames})."
                        )
                        stop_event.set()
                        try:
                            proc.kill()
                        except Exception:
                            pass
                        break

            t_err = threading.Thread(target=_read_stderr, daemon=True)
            t_prog = threading.Thread(target=_read_progress, daemon=True)
            watchdog = threading.Thread(target=_watchdog, daemon=True, name="capary-encode-watchdog")
            t_err.start(); t_prog.start(); watchdog.start()
            try:
                rc_val = proc.wait()
            finally:
                stop_event.set()
                watchdog.join(timeout=2); t_prog.join(timeout=5); t_err.join(timeout=5)
            metrics.count("frames_sent", len(unique_files))
            if stall_error["msg"]:
                raise RuntimeError(f"{stall_error['msg']} FFmpeg: {' | '.join(logs[-6:])}")
            if problems:
                rc_val = rc_val or 1
                logs.extend(problems)
            return rc_val, "\n".join(logs[-60:]), enc_name["value"]

        t_s5 = time.perf_counter()
        _emit("encoding", 0.0, 0.52, f"Encoding video ({claimed})...", 0, total_frames)
        rc, log_tail, encoder_used = _run_video_encode(v_args)
        if rc != 0 and encoder.is_hardware and not (cancel_event and cancel_event.is_set()):
            metrics.note("nvenc_fallback_log", log_tail[-500:])
            soft_codec = {"h264_nvenc": "h264", "hevc_nvenc": "h265", "av1_nvenc": "av1"}[claimed]
            soft = resolve_encoder(soft_codec, hw_accel="cpu", quality_profile=performance, crf=crf,
                                   video_bitrate=video_bitrate, width=target_w, height=target_h)
            soft_args = _apply_crf_hint(soft.args, soft.encoder, crf, performance) if crf else soft.args
            metrics.count("encoder_runtime_fallbacks")
            _emit("encoding", 0.1, 0.54, f"{claimed} failed at runtime; falling back to {soft.encoder}...", 0, total_frames)
            rc, log_tail, encoder_used = _run_video_encode(soft_args)
            claimed = soft.encoder
            encoder = soft
        if (cancel_event and cancel_event.is_set()) or rc != 0 or not video_only_path.is_file():
            raise RuntimeError("Render cancelled" if (cancel_event and cancel_event.is_set()) else f"FFmpeg video encode failed: {log_tail[-600:]}")
        stage_timings["encoding"] = round(time.perf_counter() - t_s5, 3)
        metrics.add("encode", stage_timings["encoding"])
        export_logger.info("STAGE 5 encoding done in %.2fs (%s)", stage_timings["encoding"], claimed)

        # ---- STAGE 6: AUDIO PROCESSING -------------------------------------------------------
        t_s6 = time.perf_counter()
        audio_only_path: Path | None = None
        want_audio = has_audio and audio_codec != "none" and not muted and volume != 0.0
        if want_audio:
            _emit("audio", 0.2, 0.87, "Processing audio track...", total_frames, total_frames)
            a_ext = "ogg" if audio_codec == "opus" else ("mp3" if audio_codec == "mp3" else "m4a")
            a_enc = "libopus" if audio_codec == "opus" else ("libmp3lame" if audio_codec == "mp3" else "aac")
            audio_only_path = tmp_dir / f"audio_only.{a_ext}"
            a_cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
            if trim_start > 0:
                a_cmd.extend(["-ss", f"{trim_start:.3f}"])
            a_cmd.extend(["-i", str(media_path), "-vn", "-t", f"{total_duration:.3f}"])
            af_parts: list[str] = []
            if speed != 1.0:
                af_parts.append(f"atempo={speed:.3f}")
            if volume != 1.0:
                af_parts.append(f"volume={volume:.2f}")
            if af_parts:
                a_cmd.extend(["-af", ",".join(af_parts)])
            a_cmd.extend(["-c:a", a_enc, "-b:a", audio_bitrate, str(audio_only_path)])
            aproc = subprocess.run(a_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
            if aproc.returncode != 0 or not audio_only_path.is_file():
                raise RuntimeError(f"Audio processing failed: {aproc.stderr.decode('utf-8', 'replace')[-400:]}")
        else:
            _emit("audio", 1.0, 0.90, "No audio track needed; skipping audio processing...", total_frames, total_frames)
        stage_timings["audio"] = round(time.perf_counter() - t_s6, 3)
        export_logger.info("STAGE 6 audio done in %.2fs (want_audio=%s)", stage_timings["audio"], want_audio)

        # ---- STAGE 7: MUXING -----------------------------------------------------------------
        t_s7 = time.perf_counter()
        _emit("muxing", 0.3, 0.93, f"Muxing final {container.upper()}...", total_frames, total_frames)
        m_cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(video_only_path)]
        if audio_only_path is not None:
            m_cmd.extend(["-i", str(audio_only_path), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy"])
        else:
            m_cmd.extend(["-map", "0:v:0", "-c:v", "copy", "-an"])
        if container in ("mp4", "mov"):
            m_cmd.extend(["-movflags", "+faststart"])
        m_cmd.extend(["-f", container, str(output_path)])
        mproc = subprocess.run(m_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        if mproc.returncode != 0 or not output_path.is_file():
            raise RuntimeError(f"Muxing failed: {mproc.stderr.decode('utf-8', 'replace')[-400:]}")
        stage_timings["muxing"] = round(time.perf_counter() - t_s7, 3)
        export_logger.info("STAGE 7 muxing done in %.2fs", stage_timings["muxing"])

        # ---- STAGE 8: FINAL VALIDATION -------------------------------------------------------
        t_s8 = time.perf_counter()
        _emit("validating", 0.5, 0.98, "Validating exported file with FFprobe...", total_frames, total_frames)
        out_probe = probe_media(output_path)
        if not out_probe.get("width") or not out_probe.get("height") or float(out_probe.get("duration") or 0) <= 0:
            raise RuntimeError("Final FFprobe validation failed: missing or empty video stream.")
        if want_audio and not out_probe.get("has_audio"):
            raise RuntimeError("Final FFprobe validation failed: expected audio stream missing.")
        stage_timings["validating"] = round(time.perf_counter() - t_s8, 3)
        export_logger.info("STAGE 8 validating done in %.2fs (%dx%d dur=%.2fs)", stage_timings["validating"], out_probe["width"], out_probe["height"], out_probe["duration"])

    except FontVerificationError as exc:
        output_path.unlink(missing_ok=True)
        raise RuntimeError(str(exc)) from exc
    except Exception:
        output_path.unlink(missing_ok=True)
        raise
    finally:
        sampler.stop()
        try:
            tmp_dir_obj.cleanup()
        except OSError:
            pass

    wall = time.perf_counter() - t_pipeline
    resources = sampler.summary()
    breakdown = metrics.breakdown(wall)
    perf = {
        "pipeline_architecture": "sequential_8_stage",
        "stage_timings_s": stage_timings,
        "performance_profile": encoder.quality_profile,
        "output": {"width": target_w, "height": target_h, "fps": out_fps, "frames": total_frames, "duration": round(total_duration, 2)},
        "source": {"width": src_w, "height": src_h, "fps": src_fps, "codec": meta.get("video_codec"), "path": str(media_path), "kind": "original"},
        "encoder": claimed,
        "encoder_hardware": encoder.is_hardware,
        "encoder_reason": encoder.reason,
        "encoder_log": encoder_used,
        "decoder": decoder.name,
        "decoder_reason": decoder.reason,
        "decoder_speedup_vs_software": decoder_measured,
        "hardware_decode": decoder.name not in ("software",),
        "export_fps": round(total_frames / max(1e-6, wall), 2),
        "wall_s": round(wall, 2),
        "pipeline_metrics": breakdown,
        "resources": resources,
        "browser": {
            "frames": diagnostics.get("frames"),
            "uniqueFrames": diagnostics.get("uniqueFrames"),
            "reusedFrames": diagnostics.get("reusedFrames"),
            "fonts": diagnostics.get("fonts"),
        },
    }
    diagnostics["performance"] = perf
    try:
        (output_path.parent / f"{output_path.stem}_render_diagnostics.json").write_text(
            json.dumps(diagnostics, indent=2, default=str), encoding="utf-8"
        )
    except OSError:
        pass
    return output_path
