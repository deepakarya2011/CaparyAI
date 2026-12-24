"""Export matrix verification tests (resolution, FPS, container, codec, FFprobe verification)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.services.media import find_binary, probe_media  # noqa: E402

client = TestClient(app)
SEGMENTS = [{"id": "seg-1", "start": 0.1, "end": 0.9, "text": "Export Matrix Test"}]


@pytest.fixture(scope="module")
def uploaded_media_id(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("exp_matrix")
    ffmpeg = find_binary("ffmpeg")
    src = tmp / "src_16_9.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    resp = client.post("/api/media/upload", files={"file": ("src_16_9.mp4", src.read_bytes(), "video/mp4")})
    assert resp.status_code == 200
    return resp.json()["media_id"]


@pytest.mark.parametrize(
    "container,video_codec,audio_codec,resolution,fps,exp_w,exp_h,exp_fps,exp_vcodec",
    [
        ("mp4", "h264", "aac", "720p", "30", 1280, 720, 30.0, "h264"),
        ("mp4", "h264", "aac", "1080p", "30", 1920, 1080, 30.0, "h264"),
        ("mp4", "h264", "aac", "1080p", "60", 1920, 1080, 60.0, "h264"),
        ("mp4", "h264", "aac", "2160p", "30", 3840, 2160, 30.0, "h264"),
        ("mp4", "h264", "aac", "2160p", "60", 3840, 2160, 60.0, "h264"),
        ("mkv", "h264", "aac", "720p", "30", 1280, 720, 30.0, "h264"),
        ("mov", "h264", "aac", "720p", "30", 1280, 720, 30.0, "h264"),
        ("webm", "vp9", "opus", "720p", "30", 1280, 720, 30.0, "vp9"),
    ],
)
def test_export_matrix_verified_with_ffprobe(
    tmp_path,
    uploaded_media_id,
    container,
    video_codec,
    audio_codec,
    resolution,
    fps,
    exp_w,
    exp_h,
    exp_fps,
    exp_vcodec,
):
    resp = client.post(
        "/api/export/video",
        json={
            "media_id": uploaded_media_id,
            "segments": SEGMENTS,
            "aspect_ratio": "16:9",
            "container": container,
            "video_codec": video_codec,
            "audio_codec": audio_codec,
            "resolution": resolution,
            "fps": fps,
            "crf": 24,
            # This test validates the FFmpeg resolution/FPS/container/codec matrix (codec probes),
            # not caption visual fidelity, so use the fast legacy ASS path.
            "render_mode": "ass",
        },
    )
    assert resp.status_code == 200, resp.text
    out_file = tmp_path / f"out.{container}"
    out_file.write_bytes(resp.content)
    meta = probe_media(out_file)
    assert meta["width"] == exp_w
    assert meta["height"] == exp_h
    assert abs(meta["fps"] - exp_fps) <= 0.5
    assert meta["video_codec"] == exp_vcodec
    assert meta["has_audio"] is True


def test_incompatible_container_codec_rejected(uploaded_media_id):
    resp = client.post(
        "/api/export/video",
        json={
            "media_id": uploaded_media_id,
            "segments": SEGMENTS,
            "container": "webm",
            "video_codec": "h264",
            "audio_codec": "opus",
            "resolution": "720p",
            "fps": "30",
            "render_mode": "ass",
        },
    )
    assert resp.status_code == 400
    assert "incompatible" in resp.json()["detail"].lower()


def test_ass_vtt_srt_txt_subtitle_exports():
    for fmt in ("srt", "vtt", "ass", "txt"):
        r = client.post("/api/export/subtitles", json={"format": fmt, "segments": SEGMENTS})
        assert r.status_code == 200
        assert "Export Matrix Test" in r.text
