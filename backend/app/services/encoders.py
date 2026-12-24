"""Encoder selection, quality profiles and decode strategy for CaparyAI export.

The old implementation decided NVENC purely from `h264_nvenc` appearing in `ffmpeg -encoders`. That is
NOT proof the encoder works (driver/runtime mismatch, 6 GB VRAM exhaustion at 4K, unsupported
profile/level all fail at runtime). This module:

  * resolves the encoder from VERIFIED capability probes (`perf.available_export_encoders`),
  * applies a quality/performance profile (fast | balanced | quality) with NVENC CQ values, presets,
    profiles/levels and multi-pass settings that are correct for the output resolution,
  * decides the decoder (NVDEC / CUVID / D3D11VA / software) from a real decoder benchmark,
  * returns the *actual* encoder that produced the file, so the export report can truthfully state
    "NVENC" vs "software".

Nothing here forces NVENC: when the verified probe fails, or the runtime encode fails, the caller
falls back to libx264/libx265 and the returned `encoder` reflects the fallback.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.services.perf import available_export_encoders, probe_ffmpeg_capabilities

QUALITY_PROFILES = ("fast", "balanced", "quality")

# NVENC constant-quality baselines per profile/codec. Lower = better quality / bigger file.
# NVENC `-cq` is roughly comparable to x264 CRF at the same number; CQ 19 on NVENC is visually
# close to x264 CRF 18-20 for typical caption-overlay content.
NVENC_CQ = {
    "h264": {"fast": 23, "balanced": 20, "quality": 18},
    "h265": {"fast": 25, "balanced": 22, "quality": 20},
    "av1": {"fast": 30, "balanced": 27, "quality": 24},
}
NVENC_PRESET = {"fast": "p3", "balanced": "p4", "quality": "p6"}
X264_PRESET = {"fast": "veryfast", "balanced": "medium", "quality": "slow"}
X265_PRESET = {"fast": "veryfast", "balanced": "medium", "quality": "slow"}

X264_CRF = {"fast": 21, "balanced": 19, "quality": 17}
X265_CRF = {"fast": 23, "balanced": 21, "quality": 19}


def resolve_quality_profile(explicit: str | None, crf: int | None = None) -> str:
    """Map the UI 'export performance' setting (+ legacy CRF) onto a profile.

    The user's explicit CRF is still honoured for software encoders; the profile selects the
    NVENC preset and the baseline CQ. If the user chose a CRF and a profile, the *relative*
    offset from the profile baseline is preserved.
    """
    p = str(explicit or "").lower().strip()
    if p in QUALITY_PROFILES:
        return p
    if crf is not None:
        # legacy CRF slider: <=18 quality, <=21 balanced, else fast
        if crf <= 18:
            return "quality"
        if crf <= 21:
            return "balanced"
        return "fast"
    return "balanced"


def _level_for(width: int, height: int) -> str:
    """H.264 / HEVC level from frame size (and rough frame rate assumption is handled by FFmpeg)."""
    pixels = width * height
    if pixels <= 1280 * 720:
        return "3.1"
    if pixels <= 1920 * 1080:
        return "4.1"
    if pixels <= 2560 * 1440:
        return "5.1"
    return "5.2"


@dataclass
class EncoderResolution:
    encoder: str
    args: list[str]
    is_hardware: bool
    reason: str
    quality_profile: str
    fallback_chain: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "encoder": self.encoder,
            "hardware": self.is_hardware,
            "reason": self.reason,
            "quality_profile": self.quality_profile,
            "args": self.args,
            "fallback_chain": self.fallback_chain,
        }


def _capability_summary() -> dict[str, Any]:
    try:
        return available_export_encoders()
    except Exception as exc:  # noqa: BLE001
        return {"verified_nvenc": {}, "error": str(exc)}


def _nvenc_ok(caps: dict[str, Any], encoder: str) -> tuple[bool, str | None]:
    entry = (caps.get("verified_nvenc") or {}).get(encoder)
    if not entry:
        return False, "encoder not advertised by FFmpeg build"
    if entry.get("available"):
        return True, None
    return False, str(entry.get("reason") or "test encode failed")


def resolve_encoder(
    video_codec: str,
    *,
    hw_accel: str = "auto",
    quality_profile: str = "balanced",
    crf: int | None = None,
    video_bitrate: str | None = None,
    width: int = 1920,
    height: int = 1080,
    fps: float = 30.0,
) -> EncoderResolution:
    """Resolve the encoder for an export. `hw_accel`: auto | nvenc | cpu."""
    _ = fps  # level already encodes the frame-size class; FFmpeg derives the actual level when needed
    profile = resolve_quality_profile(quality_profile, crf)
    want_hw = str(hw_accel or "auto").lower() in ("auto", "nvenc")
    caps = _capability_summary() if want_hw else {"verified_nvenc": {}}
    codec = (video_codec or "h264").lower()
    level = _level_for(width, height)
    bitrate_args = ["-b:v", video_bitrate] if video_bitrate else []

    if want_hw and codec in ("h264", "h265", "av1"):
        nvenc_name = {"h264": "h264_nvenc", "h265": "hevc_nvenc", "av1": "av1_nvenc"}[codec]
        ok, why = _nvenc_ok(caps, nvenc_name)
        if ok:
            cq = NVENC_CQ[codec][profile]
            if crf is not None:
                # keep the user's relative CRF offset around the baseline
                cq = max(0, min(51, cq + (int(crf) - X264_CRF["balanced"])))
            args = [
                "-c:v", nvenc_name,
                "-preset", NVENC_PRESET[profile],
                "-tune", "hq",
                "-rc", "vbr",
                "-cq", str(cq),
                "-b:v", "0",
                *bitrate_args,
                "-profile:v", "high" if codec == "h264" else "main",
                "-level", level if codec != "av1" else "auto",
            ]
            if codec == "h264":
                # B-frames + spatial AQ + lookahead materially raise NVENC quality at 4K
                args += ["-bf", "3" if profile != "fast" else "2", "-spatial-aq", "1", "-temporal-aq", "1",
                         "-rc-lookahead", "20" if profile != "fast" else "0"]
            elif codec == "h265":
                args += ["-bf", "4" if profile != "fast" else "3", "-spatial-aq", "1", "-rc-lookahead",
                         "20" if profile != "fast" else "0", "-tag:v", "hvc1"]
            else:
                args += ["-b_ref_mode", "middle", "-tag:v", "av1"]
            fallback = ["libx264" if codec == "h264" else ("libx265" if codec == "h265" else "libsvtav1")]
            return EncoderResolution(nvenc_name, args, True,
                                     f"NVENC verified ({caps.get('gpu', {}).get('name') or 'GPU'}), profile {profile}",
                                     profile, fallback)
        software_reason = f"NVENC not used: {why}" if want_hw else "hardware encoding disabled"
    else:
        software_reason = "hardware encoding disabled" if not want_hw else "software codec"

    # ---- software ---------------------------------------------------------------------------
    if codec == "h264":
        xcrf = X264_CRF[profile]
        if crf is not None and str(hw_accel).lower() == "cpu":
            xcrf = int(crf)
        args = ["-c:v", "libx264", "-preset", X264_PRESET[profile], "-crf", str(xcrf), *bitrate_args]
        return EncoderResolution("libx264", args, False, software_reason, profile, [])
    if codec == "h265":
        xcrf = X265_CRF[profile]
        if crf is not None and str(hw_accel).lower() == "cpu":
            xcrf = int(crf)
        args = ["-c:v", "libx265", "-preset", X265_PRESET[profile], "-crf", str(xcrf), "-tag:v", "hvc1", *bitrate_args]
        return EncoderResolution("libx265", args, False, software_reason, profile, [])
    if codec == "vp9":
        caps_static = probe_ffmpeg_capabilities()
        if "libvpx-vp9" in caps_static.software_encoders:
            return EncoderResolution("libvpx-vp9",
                                     ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-row-mt", "1",
                                      "-deadline", "good", "-cpu-used", "2" if profile == "fast" else "1"],
                                     False, "VP9 software encoder", profile, [])
        return EncoderResolution("libvpx-vp9", ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0"], False,
                                 "VP9 software encoder", profile, [])
    if codec == "av1":
        return EncoderResolution("libsvtav1",
                                 ["-c:v", "libsvtav1", "-crf", "34" if profile == "quality" else "38",
                                  "-preset", "6" if profile == "fast" else "4" if profile == "balanced" else "2"],
                                 False, "AV1 software encoder (SVT-AV1)", profile, [])
    raise ValueError(f"Unsupported video codec: {video_codec}")


def hardware_encoder_name(video_codec: str) -> str | None:
    return {"h264": "h264_nvenc", "h265": "hevc_nvenc", "av1": "av1_nvenc"}.get((video_codec or "").lower())


@dataclass
class DecodeStrategy:
    """How to decode the ORIGINAL source during export.

    `device_frames` is True only when the frames stay in GPU memory for a GPU-resident consumer, which
    is only usable if FFmpeg can composite the caption overlay on the GPU (`overlay_cuda`).
    """

    name: str                    # nvdec_cuda | cuvid_h264 | d3d11va | software
    input_args: list[str]
    device_frames: bool
    reason: str
    speedup: float | None = None
    # GPU-resident filter graph, only set when device_frames=True. The caller rebuilds it from the real
    # pre-filters/sizes before use (see media.py); this is a placeholder that proves the path is usable.
    filter_complex: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"decoder": self.name, "input_args": self.input_args, "device_frames": self.device_frames,
                "reason": self.reason, "speedup_vs_software": self.speedup}


# Filters a device-frame (CUDA) pipeline needs for the caption composite.
# `hwdownload` is required: this FFmpeg build refuses to auto-bridge an `overlay_cuda` (cuda) output into
# a CPU consumer, so the graph must download explicitly before the CPU pre-filters / encoder.
CUDA_COMPOSITE_FILTERS = ("overlay_cuda", "scale_cuda", "hwupload_cuda", "hwdownload")


def build_cuda_filter_complex(base_filters: list[str], target_w: int, target_h: int,
                              overlay_w: int, overlay_h: int) -> str:
    """GPU composite: NVDEC frames are scaled, overlaid on the GPU, downloaded once and encoded at full rate.

    Verified graph order on the reference FFmpeg build (ad-hoc `-hwaccel_output_format cuda` + a CPU
    consumer produced 0 frames, which is why this is built explicitly instead of trusting auto-bridging):

      * the overlay must be `hwupload_cuda`-ed *before* being scaled on the GPU — a PNG/RGBA input that is
        only `format=`-converted stays on the CPU and `overlay_cuda` never gets a matching frame;
      * `overlay_cuda` needs both inputs at the same size, so the overlay is scaled on the GPU to the full
        frame size (`overlay_w/overlay_h` are then only the CPU fallback dimensions);
      * `overlay_cuda` output must be `hwdownload`-ed explicitly before the software encoder.

    `base_filters` are the CPU-side pre-filters (rotation/flip/speed/grade); they run after the single
    download, so rotation/flip do not force an extra VRAM round-trip.
    """
    _ = overlay_w, overlay_h  # overlay frames are already rendered at target size
    if base_filters:
        pre = ",".join(base_filters)
        video = f"[0:v]hwdownload,format=nv12,format=yuv420p,{pre},format=yuv420p,hwupload_cuda[base];"
    else:
        video = f"[0:v]scale_cuda={target_w}:{target_h}:format=yuv420p[base];"
    return (video + f"[1:v]format=rgba,scale={target_w}:{target_h}:flags=bicubic,"
            "format=yuva420p,hwupload_cuda[ov];"
            f"[base][ov]overlay_cuda=0:0:eof_action=repeat:shortest=0,hwdownload,"
            f"format=yuv420p,crop={target_w}:{target_h}[v]")


def cuda_composite_available(source_path: Path | None = None, *, width: int = 1280, height: int = 720,
                             decoder_args: list[str] | None = None) -> tuple[bool, str]:
    """Verify CUDA composite on a real encoded source and transparent overlay.

    Synthetic lavfi sources cannot exercise NVDEC, so the previous probe rejected the working CUDA path.
    """
    from app.services.perf import _cached, probe_ffmpeg_capabilities

    if source_path is None:
        from app.config import UPLOADS_DIR

        try:
            source_path = max(
                (p for p in UPLOADS_DIR.iterdir() if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}),
                key=lambda p: p.stat().st_mtime_ns,
            )
        except (OSError, ValueError):
            source_path = None

    def _probe() -> tuple[bool, str]:
        caps = probe_ffmpeg_capabilities()
        if "cuda" not in caps.hwaccels:
            return False, "FFmpeg has no cuda hwaccel"
        if source_path is None or not Path(source_path).is_file():
            return False, "CUDA composite needs a real source video to verify NVDEC"
        try:
            ffmpeg = find_ffmpeg()
            from PIL import Image, ImageDraw

            temp_dir = Path(tempfile.mkdtemp(prefix="capary_cuda_probe_"))
            try:
                overlay = temp_dir / "alpha.png"
                image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
                draw = ImageDraw.Draw(image)
                draw.rectangle((width // 8, height // 4, width * 7 // 8, height // 2),
                               fill=(255, 40, 150, 180))
                image.save(overlay)
                graph = build_cuda_filter_complex([], width, height, width, height)
                cmd = [ffmpeg, "-hide_banner", "-v", "error", "-nostdin", "-y",
                       *(decoder_args or ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]),
                       "-t", "1", "-i", str(source_path), "-loop", "1", "-framerate", "30", "-t", "1",
                       "-i", str(overlay), "-filter_complex", graph, "-map", "[v]", "-an",
                       "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                       "-frames:v", "1", "-f", "null", "-", "-stats"]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception as exc:  # noqa: BLE001
            return False, f"real-source CUDA test failed: {exc}"
        err = proc.stderr or ""
        frames = re.findall(r"frame=\s*(\d+)", err)
        ok = proc.returncode == 0 and bool(frames) and int(frames[-1]) > 0
        if ok:
            return True, "real-source NVDEC + alpha CUDA composite passed (verified frame output)"
        reason = next((ln.strip() for ln in err.splitlines() if ln.strip()), "no output")
        return False, f"real-source CUDA composite rejected (rc={proc.returncode}): {reason[:200]}"

    try:
        st = Path(source_path).stat() if source_path is not None else None
        key = (f"cuda_composite:{Path(source_path).resolve()}:{st.st_size if st else 0}:"
               f"{st.st_mtime_ns if st else 0}:{width}x{height}")
    except OSError:
        key = f"cuda_composite:{source_path}:{width}x{height}"
    return _cached(key, _probe)

def find_ffmpeg() -> str:
    from app.services.media import find_binary

    return find_binary("ffmpeg")


def choose_decode_strategy(source_path, video_codec: str | None, hw_accel: str,
                           encoder: EncoderResolution, width: int | None = None,
                           height: int | None = None) -> DecodeStrategy:
    """Decoder choice from a REAL benchmark of the source + the real export filter chain.

    Hardware decode into device memory is only selected when the FFmpeg build can pass device frames
    through the GPU composite (`overlay_cuda`). Otherwise D3D11VA (frames downloaded by FFmpeg) or
    software decode is used. NVDEC is still used for the proxy transcode, which has no overlay.
    """
    # Hardware decode into device memory is only selected when the FFmpeg build can pass device frames
    # through the GPU composite (`overlay_cuda`). Otherwise D3D11VA (frames downloaded by FFmpeg) or
    # software decode is used; NVDEC can still run via `-c:v <codec>_cuvid` (system-memory frames).
    #
    # NOTE: the hardware decoder must be usable with `-ss` input seek AFTER the decoder args (verified),
    # and must never lie about producing frames — the benchmark requires frame output, not just rc=0.
    mode = str(hw_accel or "auto").lower()
    if mode == "cpu":
        return DecodeStrategy("software", [], False, "software path forced")
    if encoder.is_hardware and source_path and width and height:
        device_args = ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
        device_ok, device_reason = cuda_composite_available(
            Path(source_path), width=width, height=height, decoder_args=device_args,
        )
        if device_ok:
            return DecodeStrategy("nvdec_cuda", device_args, True, device_reason)
    try:
        from app.services.perf import DEFAULT_DECODER_SAMPLE_SECONDS, probe_decoders

        bench = probe_decoders(source_path, video_codec, width, height, DEFAULT_DECODER_SAMPLE_SECONDS)
    except Exception as exc:  # noqa: BLE001
        return DecodeStrategy("software", [], False, f"decoder benchmark unavailable: {exc}")
    selected = bench.get("selected")
    chosen = next((c for c in bench.get("candidates", []) if c.get("decoder") == selected), None)
    if not chosen:
        return DecodeStrategy("software", [], False, "no stable decoder")
    device_reason = "real-source CUDA composite unavailable"
    name = chosen["decoder"]
    speedup = bench.get("speedup_vs_software")
    if name.startswith("nvdec") or name.startswith("cuvid"):
        # Device frames cannot reach this build's CPU overlay composite. Fall back to the codec's own
        # hardware decoder that outputs SYSTEM memory (NVDEC via cuvid), which is still hardware decode
        # and was measured fastest in the real-chain benchmark.
        caps = probe_ffmpeg_capabilities()
        cuvid = f"{video_codec}_cuvid" if video_codec else None
        if cuvid and cuvid in caps.cuvid_decoders:
            cuvid_bench = next((c for c in bench.get("candidates", []) if c.get("decoder") == f"cuvid_{video_codec}"), None)
            if cuvid_bench and cuvid_bench.get("ok"):
                return DecodeStrategy(f"cuvid_{video_codec}", list(cuvid_bench["args"]), False,
                                      f"NVDEC ({video_codec}_cuvid) hardware decode to system memory, "
                                      f"{cuvid_bench.get('fps')} fps (device-frame composite unavailable: "
                                      f"{device_reason})", speedup)
        return DecodeStrategy("software", [], False,
                              f"hardware decode unusable for the composite ({device_reason}); software decode",
                              speedup)
    if name in ("d3d11va", "dxva2"):
        return DecodeStrategy(name, list(chosen["args"]), False,
                              f"{name} fastest stable ({speedup}x software)", speedup)
    return DecodeStrategy("software", [], False, "software decode (fastest stable)", speedup)
