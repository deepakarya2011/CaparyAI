"""Integration and unit tests for CaparyAI FastAPI backend."""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.services import asr as asr_svc  # noqa: E402
from app.services.media import find_binary  # noqa: E402

client = TestClient(app)


def test_system_status_does_not_leak_secrets():
    resp = client.get("/api/system/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "hardware" in data
    assert "gemini" in data
    assert "configured" in data["gemini"]
    assert "api_key" not in str(data).lower()


def test_subtitle_export_and_parse_roundtrip():
    segments = [
        {"id": "seg-1", "start": 0.5, "end": 2.25, "text": "Hello CaparyAI"},
        {"id": "seg-2", "start": 2.5, "end": 4.0, "text": "Clean-room studio"},
    ]
    srt_resp = client.post("/api/export/subtitles", json={"format": "srt", "segments": segments})
    assert srt_resp.status_code == 200
    assert "00:00:00,500 --> 00:00:02,250" in srt_resp.text

    parse_resp = client.post(
        "/api/export/parse-subtitles",
        files={"file": ("captions.srt", srt_resp.text.encode("utf-8"), "text/plain")},
    )
    assert parse_resp.status_code == 200
    parsed = parse_resp.json()["segments"]
    assert len(parsed) == 2
    assert parsed[0]["text"] == "Hello CaparyAI"


def test_media_upload_probe_and_stream(tmp_path):
    ffmpeg = find_binary("ffmpeg")
    mp4 = tmp_path / "clip.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=15:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    up = client.post("/api/media/upload", files={"file": ("clip.mp4", mp4.read_bytes(), "video/mp4")})
    assert up.status_code == 200
    info = up.json()
    assert info["width"] == 320
    assert info["height"] == 240
    assert info["has_audio"] is True
    assert info["duration"] > 1.5

    stream = client.get(info["stream_url"])
    assert stream.status_code == 200
    assert len(stream.content) > 500


def test_hinglish_missing_key_returns_503(monkeypatch):
    monkeypatch.setattr("app.services.hinglish.get_gemini_api_key", lambda: "")
    resp = client.post("/api/hinglish/convert", json={"segments": [{"id": "seg-1", "text": "नमस्ते"}]})
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "key_missing"


def test_asr_tail_recovery_handles_end_speech_and_skips_silence():
    pcm_speech = np.zeros(16000 * 25, dtype=np.float32)
    t = np.arange(3 * 16000, dtype=np.float32) / 16000.0
    pcm_speech[21 * 16000 : 24 * 16000] = 0.08 * np.sin(2 * math.pi * 440.0 * t)

    calls = {"n": 0}

    class StubModel:
        def transcribe(self, audio, **kwargs):
            calls["n"] += 1
            info = SimpleNamespace(language="hi")
            if calls["n"] == 1:
                return [
                    SimpleNamespace(
                        start=1.0,
                        end=19.5,
                        text="Aaj ka video",
                        no_speech_prob=0.05,
                        avg_logprob=-0.2,
                        words=[SimpleNamespace(word="Aaj", start=1.0, end=2.0), SimpleNamespace(word="video", start=18.5, end=19.5)],
                    )
                ], info
            return [
                SimpleNamespace(
                    start=2.0,
                    end=5.5,
                    text="subscribe now",
                    no_speech_prob=0.05,
                    avg_logprob=-0.2,
                    words=[SimpleNamespace(word="subscribe", start=2.0, end=3.5), SimpleNamespace(word="now", start=3.6, end=5.5)],
                )
            ], info

    fake_prof = asr_svc.HardwareProfile(
        profile="cpu-int8",
        cpu_name="Test",
        logical_cores=8,
        cpu_threads=4,
        gpu_name=None,
        vram_total_mb=None,
        device="cpu",
        compute_type="int8",
        default_model="small",
        cuda_verified=False,
    )
    with patch.object(asr_svc, "detect_hardware", return_value=fake_prof), patch.object(
        asr_svc, "get_cached_model", return_value=(StubModel(), "cpu", "int8", None)
    ):
        res = asr_svc.transcribe_pcm(pcm_speech, language="hi")
    assert res["coverage"]["tail_recovery"] is True
    assert res["coverage"]["transcript_end"] > 23.0


def test_real_cuda_asr_and_ffmpeg_mp4_burnin_export(tmp_path):
    ffmpeg = find_binary("ffmpeg")
    mp4 = tmp_path / "real_test.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=640x360:rate=24:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    up = client.post("/api/media/upload", files={"file": ("real_test.mp4", mp4.read_bytes(), "video/mp4")})
    assert up.status_code == 200
    media_id = up.json()["media_id"]

    # Real Faster-Whisper inference on local hardware (RTX 4050 CUDA expected here)
    asr_resp = client.post("/api/asr/transcribe", json={"media_id": media_id, "language": "en", "vad": True})
    assert asr_resp.status_code == 200
    asr_data = asr_resp.json()
    assert asr_data["diagnostics"]["device"] == "cuda"
    assert asr_data["diagnostics"]["compute_type"] in ("int8_float16", "float16")
    assert asr_data["coverage"]["audio_duration"] > 2.5

    # Real FFmpeg ASS burn-in MP4 export
    exp_resp = client.post(
        "/api/export/video",
        json={
            "media_id": media_id,
            "segments": [{"id": "seg-1", "start": 0.2, "end": 2.5, "text": "CaparyAI Real Render"}],
            "style": {"fontFamily": "Inter", "fontSize": 32, "textColor": "#22D3EE", "outlineColor": "#000000", "bgColor": "#0A0F1C", "position": "bottom", "bold": True},
            "aspect_ratio": "9:16",
            "render_mode": "ass",
        },
    )
    assert exp_resp.status_code == 200
    assert exp_resp.headers["content-type"] == "video/mp4"
    assert b"ftyp" in exp_resp.content[:16]
    assert len(exp_resp.content) > 5000


def test_unsupported_format_and_empty_upload_errors():
    bad_ext = client.post("/api/media/upload", files={"file": ("bad.txt", b"hello", "text/plain")})
    assert bad_ext.status_code == 400

    empty_mp4 = client.post("/api/media/upload", files={"file": ("empty.mp4", b"", "video/mp4")})
    assert empty_mp4.status_code == 400


def test_hinglish_batching_and_retry_on_429(monkeypatch):
    from app.services import hinglish as hing_svc

    monkeypatch.setattr(hing_svc, "get_gemini_api_key", lambda: "fake-test-key")
    monkeypatch.setattr(hing_svc, "RETRY_DELAYS_SEC", (0.0, 0.0))
    monkeypatch.setattr(hing_svc, "BATCH_SIZE", 2)

    attempts = {"n": 0}

    class FakeModels:
        def generate_content(self, model, contents, config):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise RuntimeError("429 Resource Exhausted")
            import json
            # Extract ids from the prompt's Segments JSON
            marker = "Segments: "
            seg_json = contents[contents.index(marker) + len(marker) :]
            segs = json.loads(seg_json)
            return SimpleNamespace(text=json.dumps([{"id": s["id"], "text": f"roman-{s['id']}"} for s in segs]))

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr("google.genai.Client", lambda **kwargs: FakeClient())
    inp = [
        {
            "id": "1",
            "start": 0.0,
            "end": 1.0,
            "text": "नमस्ते दोस्तों",
            "words": [
                {"text": "नमस्ते", "start": 0.0, "end": 0.5},
                {"text": "दोस्तों", "start": 0.5, "end": 1.0},
            ],
        },
        {"id": "2", "start": 1.0, "end": 2.0, "text": "दोस्तों"},
        {"id": "3", "start": 2.0, "end": 3.0, "text": "स्वागत"},
    ]
    out = hing_svc.convert_segments_to_hinglish(inp)
    assert [s["text"] for s in out] == ["roman-1", "roman-2", "roman-3"]
    assert [s["original_text"] for s in out] == ["नमस्ते दोस्तों", "दोस्तों", "स्वागत"]
    assert [w["text"] for w in out[0]["words"]] == ["roman-1"]
    assert [w["text"] for w in out[0]["original_words"]] == ["नमस्ते", "दोस्तों"]
    assert attempts["n"] == 3  # 1 failed 429 + 2 successful batches


def test_sse_job_progress_and_cancellation(tmp_path):
    from app.services.jobs import job_manager

    temp_artifact = tmp_path / "partial.mp4"
    temp_artifact.write_bytes(b"partial-bytes")

    import time

    def slow_worker(job):
        job.temp_paths.append(temp_artifact)
        for i in range(10):
            if job.cancel_event.is_set():
                return None
            job_manager.update(job, progress=0.1 * (i + 1), message=f"Step {i}")
            time.sleep(0.05)
        return {"ok": True}

    rec = job_manager.start_job("export", "testmedia123", slow_worker)
    # Duplicate active job for same kind+media_id must raise ValueError
    try:
        job_manager.start_job("export", "testmedia123", slow_worker)
        assert False, "Expected duplicate job ValueError"
    except ValueError:
        pass

    cancel_resp = client.post(f"/api/jobs/{rec.job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
    assert not temp_artifact.exists()


def test_save_gemini_key_persists_without_leaking(tmp_path, monkeypatch):
    import os
    from app.routers import system as sys_router

    monkeypatch.setattr(sys_router, "PROJECT_ROOT", tmp_path)
    orig_key = os.environ.get("GEMINI_API_KEY")
    orig_model = os.environ.get("GEMINI_MODEL")
    try:
        resp = client.post(
            "/api/system/gemini-key",
            json={"api_key": "dummy-secret-value-123", "model": "gemini-2.5-flash", "validate_key": False},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["saved"] is True
        assert body["configured"] is True
        assert "dummy-secret-value-123" not in str(body)
        env_text = (tmp_path / ".env").read_text(encoding="utf-8")
        assert "GEMINI_API_KEY=dummy-secret-value-123" in env_text
    finally:
        if orig_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = orig_key
        if orig_model is None:
            os.environ.pop("GEMINI_MODEL", None)
        else:
            os.environ["GEMINI_MODEL"] = orig_model


def test_aspect_ratio_detection_and_ass_position_sync():
    from app.services.media import detect_aspect_ratio_label
    from app.services.subtitles import to_ass

    assert detect_aspect_ratio_label(1080, 1920) == ("9:16", "portrait")
    assert detect_aspect_ratio_label(1920, 1080) == ("16:9", "landscape")
    assert detect_aspect_ratio_label(1080, 1080) == ("1:1", "square")
    assert detect_aspect_ratio_label(1440, 1080) == ("4:3", "landscape")
    assert detect_aspect_ratio_label(2560, 1080) == ("64:27", "landscape")

    ass = to_ass(
        [
            {
                "start": 0.0,
                "end": 2.0,
                "text": "Hello Capary",
                "words": [
                    {"text": "Hello", "start": 0.0, "end": 1.0},
                    {"text": "Capary", "start": 1.0, "end": 2.0},
                ],
            }
        ],
        style={
            "fontFamily": "Anton",
            "fontSize": 42,
            "posX": 25.0,
            "posY": 30.0,
            "letterSpacing": 1.5,
            "shadow": False,
            "animation": "pop",
            "textColor": "#FFFFFF",
            "highlightColor": "#FFFF00",
        },
        play_res_x=1080,
        play_res_y=1920,
    )
    assert "{\\an5\\pos(270.0,576.0)}" in ass
    assert "\\fscx88\\fscy88" in ass
    assert "\\1c&H0000FFFF" in ass
    assert "Style: Default,Anton," in ass

    from pathlib import Path
    fonts_dir = Path(__file__).resolve().parents[1] / "assets" / "fonts"
    assert fonts_dir.is_dir()
    assert len(list(fonts_dir.glob("*.ttf"))) >= 20


def test_all_50_original_templates_generate_valid_ass():
    import re
    from pathlib import Path
    from app.services.subtitles import to_ass

    js_path = Path(__file__).resolve().parents[2] / "frontend" / "src" / "templates" / "definitions" / "categoryPacks.js"
    raw = js_path.read_text(encoding="utf-8")
    fonts = re.findall(r"fontFamily:\s*'([^']+)'", raw)
    ids = re.findall(r"id:\s*'(cap-[^']+)'", raw)
    assert len(ids) == 50
    assert len(fonts) == 51  # 1 default in defineTemplate + 50 templates

    sample_segs = [
        {
            "start": 0.0,
            "end": 2.0,
            "text": "Style you want.",
            "words": [
                {"text": "Style", "start": 0.0, "end": 0.9},
                {"text": "you", "start": 0.9, "end": 1.4},
                {"text": "want.", "start": 1.4, "end": 2.0},
            ],
        }
    ]
    for ff in set(fonts):
        ass = to_ass(
            sample_segs,
            style={"fontFamily": ff, "fontSize": 32, "rotation": -2, "posX": 50, "posY": 80},
            play_res_x=1080,
            play_res_y=1920,
        )
        assert f"Style: Default,{ff}," in ass
        assert "{\\frz2.0}" in ass
        assert "Dialogue: 0," in ass


def test_preview_proxy_480p_720p_and_original_export(tmp_path):
    from app.services.media import find_binary, probe_media

    ffmpeg = find_binary("ffmpeg")
    src = tmp_path / "src_1080p_60.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=60:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    up = client.post("/api/media/upload", files={"file": ("src_1080p_60.mp4", src.read_bytes(), "video/mp4")})
    assert up.status_code == 200
    media_id = up.json()["media_id"]
    assert up.json()["preview_url"] == f"/api/media/{media_id}/preview?quality=auto"

    p720 = client.get(f"/api/media/{media_id}/preview?quality=720p")
    assert p720.status_code == 200
    out720 = tmp_path / "proxy720.mp4"
    out720.write_bytes(p720.content)
    m720 = probe_media(out720)
    assert m720["height"] == 720
    assert m720["width"] == 1280
    assert m720["has_audio"] is True
    assert m720["fps"] <= 30.5

    # Low tier: 540p (replaces the old 480p tier; 16:9 stays 960x540)
    p540 = client.get(f"/api/media/{media_id}/preview?quality=540p")
    assert p540.status_code == 200
    out540 = tmp_path / "proxy540.mp4"
    out540.write_bytes(p540.content)
    m540 = probe_media(out540)
    assert m540["height"] == 540
    assert m540["width"] == 960

    # Legacy "480p" requests map to the 540p tier (no upscale games, same proxy family)
    p480 = client.get(f"/api/media/{media_id}/preview?quality=480p")
    assert p480.status_code == 200
    assert p480.headers.get("X-Preview-Quality") == "540p"

    orig = client.get(f"/api/media/{media_id}")
    assert orig.status_code == 200
    out_orig = tmp_path / "orig.mp4"
    out_orig.write_bytes(orig.content)
    m_orig = probe_media(out_orig)
    assert m_orig["height"] == 1080
    assert m_orig["width"] == 1920


def test_proxy_is_reused_only_when_source_identity_is_unchanged(tmp_path):
    """Cache validation: a proxy is reused only for the same source size+mtime, else regenerated."""
    from app.services import proxies as proxy_svc

    src = tmp_path / "uploaded.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=1",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    first = proxy_svc.generate_proxy_blocking(src, "identitytest", "auto")
    assert first["ready"] and Path(first["path"]).is_file()
    reused = proxy_svc.lookup_proxy("identitytest", src, "auto")
    assert reused["ready"] and reused["path"] == first["path"]

    # Touch the source mtime -> the cached proxy must be considered stale
    import os

    before_files = {p.name for p in proxy_svc.PROXIES_DIR.glob("identitytest_*")}
    os.utime(src, (src.stat().st_atime, src.stat().st_mtime + 5))
    stale = proxy_svc.lookup_proxy("identitytest", src, "auto")
    assert stale["ready"] is False
    # A different spec fingerprint means a different cache file; the old one is the cleanup target.
    assert stale["proxy_name"] not in before_files

    proxy_svc.cleanup_stale_proxies()
    assert not any(p.name in before_files for p in proxy_svc.PROXIES_DIR.glob("identitytest_*"))


def test_4k_video_auto_preview_proxy_uses_720p_while_export_uses_4k(tmp_path):
    from app.services.media import find_binary, probe_media

    ffmpeg = find_binary("ffmpeg")
    src = tmp_path / "src_4k.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=3840x2160:rate=30:duration=0.5",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            str(src),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    up = client.post("/api/media/upload", files={"file": ("src_4k.mp4", src.read_bytes(), "video/mp4")})
    assert up.status_code == 200
    media_id = up.json()["media_id"]

    auto_proxy = client.get(f"/api/media/{media_id}/preview?quality=auto")
    assert auto_proxy.status_code == 200
    # Auto proxy-first for 4K: the preview never decodes the original (720p edit proxy)
    assert auto_proxy.headers.get("X-Preview-Quality") in ("720p", "540p")
    p_path = tmp_path / "auto4k.mp4"
    p_path.write_bytes(auto_proxy.content)
    m_proxy = probe_media(p_path)
    assert m_proxy["height"] in (720, 540)
    assert m_proxy["width"] < 3840

    # Original remains 4K
    orig = client.get(f"/api/media/{media_id}")
    o_path = tmp_path / "orig4k.mp4"
    o_path.write_bytes(orig.content)
    assert probe_media(o_path)["height"] == 2160


def test_asr_silence_split_and_alignment_prevents_stretched_short_phrases():
    import numpy as np
    from app.services.asr import _split_and_align_segments, validate_transcript

    sr = 16000
    dur = 28.0
    pcm = np.zeros(int(dur * sr), dtype=np.float32)
    # Speech energy only at 8.90..9.54, 9.54..10.15 ("aur bhai"), and 24.46..25.72 ("iss developer ne ise")
    t = np.linspace(0, 2, 2 * sr, endpoint=False, dtype=np.float32)
    tone = 0.25 * np.sin(2 * np.pi * 220 * t)
    for s, e in [(8.90, 9.54), (9.54, 10.15), (24.46, 25.72)]:
        i0, i1 = int(s * sr), int(e * sr)
        pcm[i0:i1] = tone[: i1 - i0]

    # Simulate Whisper stretching "aur bhai" across 14.92s of silence (9.54 -> 24.46)
    raw = [
        {
            "id": "seg-1",
            "start": 8.90,
            "end": 25.72,
            "text": "kar sakte ho aur bhai iss developer ne ise",
            "words": [
                {"text": "kar", "start": 8.90, "end": 9.10},
                {"text": "sakte", "start": 9.10, "end": 9.32},
                {"text": "ho", "start": 9.32, "end": 9.54},
                {"text": "aur", "start": 9.54, "end": 9.80},
                {"text": "bhai", "start": 9.80, "end": 24.46},
                {"text": "iss", "start": 24.46, "end": 24.70},
                {"text": "developer", "start": 24.70, "end": 25.10},
                {"text": "ne", "start": 25.10, "end": 25.35},
                {"text": "ise", "start": 25.35, "end": 25.72},
            ],
        }
    ]
    fixed = _split_and_align_segments(raw, pcm, dur)
    assert len(fixed) == 2
    assert "aur bhai" in fixed[0]["text"]
    assert fixed[0]["end"] < 10.5
    assert fixed[1]["start"] >= 24.4
    assert fixed[1]["end"] <= 25.8
    val = validate_transcript(fixed, dur, pcm)
    assert val["valid"] is True


def test_asr_missing_word_timestamps_aligned_to_speech_energy_not_silence():
    import numpy as np
    from app.services.asr import _split_and_align_segments

    sr = 16000
    dur = 12.0
    pcm = np.zeros(int(dur * sr), dtype=np.float32)
    t = np.linspace(0, 2.0, 2 * sr, endpoint=False, dtype=np.float32)
    pcm[int(1.0 * sr) : int(2.2 * sr)] = 0.25 * np.sin(2 * np.pi * 240 * t[: int(1.2 * sr)])

    raw = [{"id": "seg-1", "start": 1.0, "end": 11.5, "text": "aur bhai", "words": []}]
    fixed = _split_and_align_segments(raw, pcm, dur)
    assert len(fixed) == 1
    assert fixed[0]["end"] <= 2.3


def test_validate_transcript_flags_suspicious_segments_without_discarding():
    from app.services.asr import validate_transcript

    segs = [
        {"id": "seg-1", "start": 9.54, "end": 24.46, "text": "aur bhai"},
        {"id": "seg-2", "start": 24.46, "end": 25.72, "text": "iss developer ne ise"},
    ]
    res = validate_transcript(segs, 30.0)
    assert res["valid"] is False
    assert "seg-1" in res["suspicious_segment_ids"]
    assert any("aur bhai" in w for w in res["warnings"])


def test_hinglish_sync_words_preserves_speech_bounds_on_token_count_mismatch():
    from app.services.hinglish import _sync_words_to_text

    orig = {
        "start": 9.54,
        "end": 24.46,
        "text": "और भाई",
        "words": [
            {"text": "और", "start": 9.54, "end": 9.80},
            {"text": "भाई", "start": 9.80, "end": 10.15},
        ],
    }
    words = _sync_words_to_text(orig, "aur mere bhai")
    assert len(words) == 3
    assert words[0]["start"] == 9.54
    assert words[-1]["end"] <= 10.20


def test_asr_repair_endpoints_exist(tmp_path, monkeypatch):
    from app.routers import asr as asr_router
    from app.services.media import find_binary

    ffmpeg = find_binary("ffmpeg")
    mp4 = tmp_path / "sample.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30:d=1.0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=16000:duration=1.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest",
            str(mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    up = client.post("/api/media/upload", files={"file": ("sample.mp4", mp4.read_bytes(), "video/mp4")})
    assert up.status_code == 200
    media_id = up.json()["media_id"]

    monkeypatch.setattr(
        asr_router,
        "repair_pcm",
        lambda **kwargs: {
            "segments": [{"id": "seg-1", "start": 0.1, "end": 0.9, "text": "Aur bhai", "words": [{"text": "Aur", "start": 0.1, "end": 0.45}, {"text": "bhai", "start": 0.45, "end": 0.9}]}],
            "detected_language": "hi",
            "validation": {"valid": True, "warnings": [], "suspicious_segment_ids": []},
            "diagnostics": {"device": "cuda", "model": "large-v3-turbo"},
            "coverage": {"audio_duration": 1.0, "transcript_end": 0.9, "tail_recovery": False},
        },
    )
    res = client.post("/api/asr/repair", json={"media_id": media_id, "language": "hi", "vad": True})
    assert res.status_code == 200
    body = res.json()
    assert body["repaired"] is True
    assert body["validation"]["valid"] is True
    assert body["segments"][0]["text"] == "Aur bhai"

    # Background repair job transitions cleanly to completed, and a second repair job can start afterwards
    import time as _time
    start1 = client.post("/api/asr/repair/start", json={"media_id": media_id, "language": "hi", "vad": True})
    assert start1.status_code == 200
    jid1 = start1.json()["job_id"]
    state1 = None
    for _ in range(40):
        st = client.get(f"/api/jobs/{jid1}").json()
        if st["status"] in ("completed", "failed", "cancelled"):
            state1 = st
            break
        _time.sleep(0.05)
    assert state1 is not None and state1["status"] == "completed"

    start2 = client.post("/api/asr/repair/start", json={"media_id": media_id, "language": "hi", "vad": True})
    assert start2.status_code == 200
    jid2 = start2.json()["job_id"]
    assert jid2 != jid1
    for _ in range(40):
        st = client.get(f"/api/jobs/{jid2}").json()
        if st["status"] in ("completed", "failed", "cancelled"):
            break
        _time.sleep(0.05)
    assert st["status"] == "completed"


def test_job_manager_recovers_stale_job_and_handles_failure():
    import time as _time
    from app.services.jobs import JobManager

    jm = JobManager()
    rec = jm.start_job("asr_repair", "m1", lambda j: (_ for _ in ()).throw(RuntimeError("boom")))
    for _ in range(30):
        if rec.status == "failed":
            break
        _time.sleep(0.02)
    assert rec.status == "failed"
    assert "boom" in (rec.error or "")
    # A new job can start immediately after failure
    rec2 = jm.start_job("asr_repair", "m1", lambda j: {"ok": True})
    for _ in range(30):
        if rec2.status == "completed":
            break
        _time.sleep(0.02)
    assert rec2.status == "completed"


def test_job_manager_persists_jobs_and_recovers_after_server_restart(tmp_path):
    import json
    from app.services.jobs import JobManager

    persist_dir = tmp_path / "jobs"
    persist_dir.mkdir()
    # Simulate an active job from a dead PID before restart
    (persist_dir / "deadjob123.json").write_text(
        json.dumps({
            "job_id": "deadjob123",
            "kind": "export",
            "media_id": "m1",
            "status": "encoding",
            "stage": "encoding",
            "progress": 0.42,
            "message": "Encoding MP4...",
            "pid": 99999999,
        }),
        encoding="utf-8",
    )
    jm = JobManager(persist_dir=persist_dir)
    rec = jm.get("deadjob123")
    assert rec is not None
    assert rec.status == "failed"
    assert "restarted" in (rec.error or "").lower()
    # A new export job for the same media_id can start immediately after recovery
    new_rec = jm.start_job("export", "m1", lambda j: {"filename": "ok.mp4"})
    import time as _time
    for _ in range(30):
        if new_rec.status == "completed":
            break
        _time.sleep(0.02)
    assert new_rec.status == "completed"
    assert (persist_dir / f"{new_rec.job_id}.json").is_file()


def test_asr_model_reuse_and_cuda_recovery(monkeypatch):
    import numpy as np
    from types import SimpleNamespace
    from app.services import asr as asr_svc

    calls = {"transcribe": 0, "evict": 0}

    class _FakeModel:
        def __init__(self, fail_first: bool = False):
            self.fail_first = fail_first

        def transcribe(self, pcm, **kwargs):
            calls["transcribe"] += 1
            if self.fail_first:
                raise RuntimeError("CUDA error: CUBLAS_STATUS_EXECUTION_FAILED")
            seg = SimpleNamespace(
                start=0.1,
                end=1.2,
                text="hello world",
                no_speech_prob=0.05,
                avg_logprob=-0.2,
                words=[
                    SimpleNamespace(word="hello", start=0.1, end=0.5),
                    SimpleNamespace(word="world", start=0.6, end=1.2),
                ],
            )
            return iter([seg]), SimpleNamespace(language="en")

    models = [_FakeModel(fail_first=True), _FakeModel(fail_first=False)]
    monkeypatch.setattr(asr_svc, "get_cached_model", lambda m, p: (models[0], "cuda", "int8_float16", None, False))

    def _fake_evict(*args):
        calls["evict"] += 1
        models[0] = models[1]

    monkeypatch.setattr(asr_svc, "evict_cached_model", _fake_evict)
    pcm = np.ones(16000 * 2, dtype=np.float32) * 0.1
    res1 = asr_svc.transcribe_pcm(pcm, language="en", vad_enabled=False)
    assert calls["evict"] == 1
    assert len(res1["segments"]) == 1
    assert res1["segments"][0]["text"] == "hello world"

    # Consecutive second run reuses recovered model cleanly
    res2 = asr_svc.transcribe_pcm(pcm, language="en", vad_enabled=False)
    assert len(res2["segments"]) == 1
    assert not asr_svc._ASR_INFER_LOCK.locked()


def test_asr_job_after_cancel_and_failure(tmp_path):
    import threading
    import time as _time
    from app.services.jobs import JobManager

    jm = JobManager(persist_dir=tmp_path / "asr_jobs")
    started = threading.Event()

    def _cancellable_worker(rec):
        jm.update(rec, status="transcribing", stage="transcribing", audio_duration_s=10.0, audio_processed_s=2.0, segments_completed=1, processing_speed=1.5)
        started.set()
        for _ in range(40):
            if rec.cancel_event.is_set():
                return None
            _time.sleep(0.02)
        return {"segments": []}

    r1 = jm.start_job("asr", "m1", _cancellable_worker)
    assert started.wait(timeout=2.0)
    jm.cancel(r1.job_id)
    for _ in range(30):
        if r1.status == "cancelled":
            break
        _time.sleep(0.02)
    assert r1.status == "cancelled"

    r2 = jm.start_job("asr", "m1", lambda rec: (_ for _ in ()).throw(RuntimeError("simulated asr failure")))
    for _ in range(30):
        if r2.status == "failed":
            break
        _time.sleep(0.02)
    assert r2.status == "failed"

    r3 = jm.start_job("asr", "m1", lambda rec: {"segments": [{"id": "seg-1", "start": 0.0, "end": 1.0, "text": "ok", "words": []}]})
    for _ in range(30):
        if r3.status == "completed":
            break
        _time.sleep(0.02)
    assert r3.status == "completed"
    assert r3.result["segments"][0]["text"] == "ok"


def test_hinglish_timeout_error_classification():
    from app.services.hinglish import _classify_error

    err = _classify_error(TimeoutError("timed out"))
    assert err.status_code == 504
    assert err.code == "upstream_timeout"
    assert err.retryable is True


def test_project_store_persistence_crud_srt_and_exports(tmp_path):
    from app.services.projects import ProjectError, ProjectStore

    base_dir = tmp_path / "projects"
    db_path = tmp_path / "projects.db"
    store1 = ProjectStore(base_dir=base_dir, db_path=db_path)

    # Create
    created = store1.create_project(
        {
            "name": "My First Video",
            "original_filename": "demo.mp4",
            "duration": 12.5,
            "width": 1080,
            "height": 1920,
            "fps": 30.0,
            "language": "hinglish",
            "segments": [{"id": "s1", "start": 0.0, "end": 2.0, "text": "hello dosto", "words": []}],
            "selected_template_id": "tpl-1",
            "caption_style": {"fontSize": 36},
        }
    )
    pid = created["id"]
    assert created["caption_count"] == 1
    assert (base_dir / pid / "project.json").is_file()
    assert (base_dir / pid / "captions" / "transcript.json").is_file()
    assert (base_dir / pid / "captions" / "subtitles.srt").is_file()

    # Save edits
    store1.save_project(
        pid,
        {
            "segments": [
                {"id": "s1", "start": 0.0, "end": 1.5, "text": "edited line 1", "words": []},
                {"id": "s2", "start": 1.6, "end": 3.0, "text": "edited line 2", "words": []},
            ],
            "caption_style": {"fontSize": 42},
            "status": "Editing",
        },
    )

    # Simulate backend restart with fresh ProjectStore instance
    store2 = ProjectStore(base_dir=base_dir, db_path=db_path)
    loaded = store2.get_project(pid)
    assert loaded["caption_count"] == 2
    assert loaded["segments"][0]["text"] == "edited line 1"
    assert loaded["caption_style"]["fontSize"] == 42

    # Rename & Duplicate
    renamed = store2.rename_project(pid, "Renamed Project")
    assert renamed["name"] == "Renamed Project"
    dup = store2.duplicate_project(pid)
    assert dup["id"] != pid
    assert "(Copy)" in dup["name"]
    assert dup["caption_count"] == 2

    # SRT replace backs up original transcript
    replaced = store2.replace_with_srt(
        pid,
        [{"id": "srt-1", "start": 0.0, "end": 2.2, "text": "Imported caption", "words": []}],
        "1\n00:00:00,000 --> 00:00:02,200\nImported caption\n",
    )
    assert replaced["caption_count"] == 1
    assert replaced["has_backup_transcript"] is True

    # Record export marks project Exported
    store2.record_export(pid, {"filename": "out.mp4", "resolution": "2160p", "fps": "60", "container": "mp4", "size_bytes": 12345})
    assert store2.get_project(pid)["status"] == "Exported"
    assert len(store2.list_exports(pid)) == 1

    # Path traversal protection
    try:
        store2.get_project("../escape")
        assert False, "Expected ProjectError for invalid project ID"
    except ProjectError as exc:
        assert exc.status_code == 400

    # Delete
    store2.delete_project(dup["id"])
    store2.delete_project(pid)
    assert len(store2.list_projects()) == 0









