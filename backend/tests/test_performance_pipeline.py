"""Tests for verified hardware capability detection, encoder selection, proxy planning and perf endpoints."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.services import encoders as enc_svc  # noqa: E402
from app.services import perf as perf_svc  # noqa: E402
from app.services import proxies as proxy_svc  # noqa: E402

client = TestClient(app)


# ------------------------------------------------------------------------------------------------
# Proxy planning (tier rules from the spec)
# ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    "meta,quality,expected_tier",
    [
        ({"width": 3840, "height": 2160, "fps": 30}, "auto", "720p"),   # 4K -> 720p
        ({"width": 2160, "height": 3840, "fps": 60}, "auto", "720p"),   # portrait 4K -> 720p
        ({"width": 2560, "height": 1440, "fps": 30}, "auto", "720p"),   # 1440p -> 720p
        ({"width": 1920, "height": 1080, "fps": 30}, "auto", "720p"),   # 1080p -> 720p or 540p
        ({"width": 1280, "height": 720, "fps": 30}, "auto", "original"),  # 720p -> original
        ({"width": 854, "height": 480, "fps": 30}, "auto", "original"),   # low res -> no upscale
        ({"width": 3840, "height": 2160, "fps": 30}, "original", "original"),
        ({"width": 3840, "height": 2160, "fps": 30}, "720p", "720p"),
        ({"width": 1280, "height": 720, "fps": 30}, "720p", "original"),  # explicit 720p on 720p source
        ({"width": 3840, "height": 2160, "fps": 30}, "540p", "540p"),
    ],
)
def test_proxy_plan_tiers(meta, quality, expected_tier):
    plan = proxy_svc.choose_proxy_plan(meta, quality)
    assert plan.tier == expected_tier
    if expected_tier != "original":
        assert plan.height in (540, 720)
        assert plan.height < meta["height"]


def test_proxy_plan_1080p_uses_540p_on_slow_machines(monkeypatch):
    monkeypatch.setattr(proxy_svc, "_machine_budget", lambda: {"class": "standard", "gpu": None,
                                                               "vram_total_mb": None, "logical_cores": 4})
    plan = proxy_svc.choose_proxy_plan({"width": 1920, "height": 1080, "fps": 30}, "auto")
    assert plan.tier == "540p"


# ------------------------------------------------------------------------------------------------
# Encoder verification: NVENC is only used when a real test encode succeeds
# ------------------------------------------------------------------------------------------------

def test_encoder_falls_back_to_software_when_nvenc_not_verified(monkeypatch):
    monkeypatch.setattr(enc_svc, "_capability_summary", lambda: {"verified_nvenc": {
        "h264_nvenc": {"available": False, "reason": "test encode failed: no NVENC capable devices"}}})
    res = enc_svc.resolve_encoder("h264", hw_accel="auto", quality_profile="balanced", width=2160, height=3840)
    assert res.encoder == "libx264"
    assert res.is_hardware is False
    assert "NVENC not used" in res.reason


def test_encoder_uses_nvenc_only_when_verified(monkeypatch):
    monkeypatch.setattr(enc_svc, "_capability_summary", lambda: {
        "gpu": {"name": "NVIDIA GeForce RTX 4050 Laptop GPU"},
        "verified_nvenc": {"h264_nvenc": {"available": True}, "hevc_nvenc": {"available": True}},
    })
    h264 = enc_svc.resolve_encoder("h264", hw_accel="auto", quality_profile="balanced", width=2160, height=3840)
    assert h264.encoder == "h264_nvenc" and h264.is_hardware
    assert "-cq" in h264.args and "-preset" in h264.args
    assert h264.args[h264.args.index("-preset") + 1] in ("p3", "p4", "p5", "p6")
    assert h264.args[h264.args.index("-profile:v") + 1] == "high"
    hevc = enc_svc.resolve_encoder("h265", hw_accel="auto", quality_profile="quality", width=2160, height=3840)
    assert hevc.encoder == "hevc_nvenc"
    assert "hvc1" in hevc.args


def test_quality_profiles_change_presets(monkeypatch):
    monkeypatch.setattr(enc_svc, "_capability_summary", lambda: {
        "verified_nvenc": {"h264_nvenc": {"available": True}}})
    fast = enc_svc.resolve_encoder("h264", quality_profile="fast", width=1920, height=1080)
    quality = enc_svc.resolve_encoder("h264", quality_profile="quality", width=1920, height=1080)
    cq = lambda r: int(r.args[r.args.index("-cq") + 1])  # noqa: E731
    assert fast.args[fast.args.index("-preset") + 1] == "p3"
    assert quality.args[quality.args.index("-preset") + 1] == "p6"
    assert cq(quality) < cq(fast)  # lower CQ = better quality


# ------------------------------------------------------------------------------------------------
# System CPU / GPU sampling (no claims without measurement)
# ------------------------------------------------------------------------------------------------

def test_resource_sampler_returns_values():
    sampler = perf_svc.ResourceSampler(interval=0.1).start()
    try:
        for _ in range(30):
            if len(sampler.samples) >= 2:
                break
            import time

            time.sleep(0.1)
    finally:
        sampler.stop()
    summary = sampler.summary()
    assert summary["samples"] >= 1
    assert summary["proc_cpu_pct"]["peak"] is not None
    snap = summary["last_sample"]
    assert snap["system_cpu_pct"] is not None
    assert snap["ram_used_mb"] is not None


def test_pipeline_metrics_breakdown_top_bottleneck():
    m = perf_svc.PipelineMetrics(total_frames=120)
    m.add("caption_render", 1.0)
    m.add("encode", 3.0)
    m.add("frame_transfer", 0.2)
    m.count("frames_rendered", 120)
    b = m.breakdown(5.0)
    assert b["top_bottleneck"] == "encode"
    assert b["stage_pct_of_wall"]["encode"] == 60.0
    assert b["frames_per_s"] == 24.0


# ------------------------------------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------------------------------------

def test_performance_capabilities_endpoint(monkeypatch):
    monkeypatch.setattr(perf_svc, "_cache", {})
    resp = client.get("/api/export/performance/capabilities")
    assert resp.status_code == 200
    data = resp.json()
    assert "gpu" in data and "encoders" in data and "hardware_composite" in data
    assert data["auto_profile"] == "balanced"
    # Every advertised NVENC encoder must carry a verification verdict (not just "advertised")
    for name, entry in (data["encoders"]["verified_nvenc"] or {}).items():
        assert "available" in entry
    json.dumps(data)


def test_proxies_status_and_cleanup_endpoints():
    s = client.get("/api/media/proxies/status")
    assert s.status_code == 200
    assert "count" in s.json() and "total_mb" in s.json()
    c = client.post("/api/media/proxies/cleanup")
    assert c.status_code == 200
    assert "removed" in c.json()


def test_proxy_status_endpoint_for_media(tmp_path):
    import subprocess

    from app.services.media import find_binary

    src = tmp_path / "clip.mp4"
    subprocess.run(
        [find_binary("ffmpeg"), "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=0.5",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    up = client.post("/api/media/upload", files={"file": ("clip.mp4", src.read_bytes(), "video/mp4")})
    assert up.status_code == 200
    body = up.json()
    media_id = body["media_id"]
    # Upload reports the proxy plan and starts background generation (request path stays fast).
    assert body["proxy"]["tier"] in ("720p", "540p")
    st = client.get(f"/api/media/{media_id}/proxy?quality=auto")
    assert st.status_code == 200
    data = st.json()
    assert data["active_media"] in ("proxy", "original")
    # The 202 path must not block or fail while the worker generates.
    # While the proxy is still generating, a non-blocking preview request answers 202 (never 4K decode).
    fast = client.get(f"/api/media/{media_id}/preview?quality=auto&wait=false")
    assert fast.status_code in (200, 202)
    assert fast.headers.get("X-Preview-Quality") in ("720p", "540p")
    assert fast.headers.get("X-Proxy-Status") in ("ready", "generating")
    # Blocking (default) preview always resolves to a playable proxy file.
    ready = client.get(f"/api/media/{media_id}/preview?quality=auto")
    assert ready.status_code == 200
    assert ready.headers.get("X-Proxy-Status") == "ready"
