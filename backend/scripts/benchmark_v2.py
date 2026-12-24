"""Reproducible ASR WER/CER, VRAM, and latency benchmark for CaparyAI v1."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.services import asr as asr_svc  # noqa: E402
from app.services.hardware import HardwareProfile, detect_hardware  # noqa: E402
from app.services.media import extract_pcm_16k_mono, find_binary  # noqa: E402


def _norm_words(text: str) -> list[str]:
    return [w for w in re.sub(r"[^\w\s]", "", text.lower()).split() if w]


def word_error_rate(ref: str, hyp: str) -> float:
    r, h = _norm_words(ref), _norm_words(hyp)
    if not r:
        return 0.0 if not h else 1.0
    dp = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        dp[i][0] = i
    for j in range(len(h) + 1):
        dp[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return round(dp[-1][-1] / len(r), 4)


def char_error_rate(ref: str, hyp: str) -> float:
    r = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", ref.lower())).strip()
    h = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", hyp.lower())).strip()
    if not r:
        return 0.0 if not h else 1.0
    dp = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        dp[i][0] = i
    for j in range(len(h) + 1):
        dp[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            cost = 0 if r[i - 1] == h[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return round(dp[-1][-1] / len(r), 4)


def get_vram_mb() -> int | None:
    try:
        import pynvml  # type: ignore

        pynvml.nvmlInit()
        mem = pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0))
        return int(mem.used // (1024 * 1024))
    except Exception:
        return None


def get_ram_mb() -> float | None:
    try:
        import ctypes
        from ctypes import wintypes

        class MEM_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        c = MEM_COUNTERS()
        c.cb = ctypes.sizeof(c)
        if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return round(c.WorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    return None


def synth_speech_wav(text: str, out_wav: Path) -> None:
    escaped = str(out_wav).replace("'", "''")
    text_esc = text.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{escaped}'); "
        f"$s.Speak('{text_esc}'); "
        "$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def run() -> None:
    ffmpeg = find_binary("ffmpeg")
    base_hw = detect_hardware()
    print("Hardware:", json.dumps(base_hw.to_dict(), indent=2))

    ref_short = "Hello welcome to our video editor. Today we are testing automatic speech recognition."
    ref_tail = "First sentence at the start. Final words spoken near the end."

    with tempfile.TemporaryDirectory(prefix="capary2_bench_") as tmp:
        tmp_dir = Path(tmp)
        short_wav = tmp_dir / "short.wav"
        synth_speech_wav(ref_short, short_wav)

        # Build 25s clip with speech at start and final 5 seconds
        start_wav = tmp_dir / "start.wav"
        tail_wav = tmp_dir / "tail.wav"
        synth_speech_wav("First sentence at the start.", start_wav)
        synth_speech_wav("Final words spoken near the end.", tail_wav)
        tail_25s = tmp_dir / "tail_25s.wav"
        subprocess.run(
            [
                ffmpeg, "-y",
                "-i", str(start_wav),
                "-f", "lavfi", "-t", "17", "-i", "anullsrc=r=16000:cl=mono",
                "-i", str(tail_wav),
                "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[a]",
                "-map", "[a]",
                str(tail_25s),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Build 60s long clip by concatenating short_wav 6 times
        long_60s = tmp_dir / "long_60s.wav"
        subprocess.run(
            [
                ffmpeg, "-y",
                "-stream_loop", "5", "-i", str(short_wav),
                "-t", "60",
                str(long_60s),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Build noisy/background-music mixed English clip
        noisy_wav = tmp_dir / "noisy_bgm.wav"
        subprocess.run(
            [
                ffmpeg, "-y",
                "-i", str(short_wav),
                "-f", "lavfi", "-t", "7", "-i", "sine=frequency=220:sample_rate=16000",
                "-filter_complex", "[1:a]volume=0.05[bg];[0:a][bg]amix=inputs=2:duration=first[a]",
                "-map", "[a]",
                str(noisy_wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        clips = [
            ("short_english", short_wav, ref_short),
            ("noisy_bgm_english", noisy_wav, ref_short),
            ("tail_25s_speech", tail_25s, ref_tail),
            ("long_60s_loop", long_60s, None),
        ]

        configs = [
            ("cuda", "float16", "large-v3-turbo"),
            ("cuda", "float16", "small"),
            ("cpu", "int8", "small"),
        ]

        rows = []
        for clip_name, wav_path, ref_text in clips:
            pcm, dur = extract_pcm_16k_mono(wav_path, tmp_dir)
            for dev, ctype, model in configs:
                if dev == "cuda" and not base_hw.cuda_verified:
                    continue
                prof = HardwareProfile(
                    profile=f"bench-{dev}",
                    cpu_name=base_hw.cpu_name,
                    logical_cores=base_hw.logical_cores,
                    cpu_threads=0 if dev == "cuda" else 4,
                    gpu_name=base_hw.gpu_name,
                    vram_total_mb=base_hw.vram_total_mb,
                    device=dev,
                    compute_type=ctype,
                    default_model=model,
                    cuda_verified=(dev == "cuda"),
                )
                with patch.object(asr_svc, "detect_hardware", return_value=prof):
                    t0 = time.perf_counter()
                    res = asr_svc.transcribe_pcm(pcm, language="en", requested_model=model, vad_enabled=True)
                    wall = round(time.perf_counter() - t0, 3)
                hyp = " ".join(s["text"] for s in res["segments"])
                rows.append({
                    "clip": clip_name,
                    "audio_s": round(dur, 2),
                    "model": model,
                    "device": dev,
                    "compute": ctype,
                    "wall_s": wall,
                    "speed_x": round(dur / wall, 2) if wall > 0 else 0,
                    "wer": word_error_rate(ref_text, hyp) if ref_text else None,
                    "cer": char_error_rate(ref_text, hyp) if ref_text else None,
                    "transcript_end_s": res["coverage"]["transcript_end"],
                    "tail_recovery": res["coverage"]["tail_recovery"],
                    "vram_used_mb": get_vram_mb() if dev == "cuda" else None,
                    "ram_mb": get_ram_mb(),
                    "hyp_preview": hyp[:80],
                })

        print("\n=== CaparyAI v1 BENCHMARK ===")
        print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    run()
