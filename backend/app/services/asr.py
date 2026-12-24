"""Faster-Whisper ASR service with coverage validation and tail recovery."""
from __future__ import annotations

import gc
import re
import threading
import time
from typing import Any

import numpy as np

from app.services.hardware import HardwareProfile, detect_hardware, register_cuda_dlls
from app.services.media import TARGET_SAMPLE_RATE

_MODEL_LOCK = threading.Lock()
_ASR_INFER_LOCK = threading.Lock()
_MODELS: dict[tuple[str, str, str, int], Any] = {}

RMS_SPEECH_FLOOR = 0.003
PEAK_SPEECH_FLOOR = 0.015
TAIL_MIN_GAP_SEC = 0.75
TAIL_CONTEXT_SEC = 1.5


def resolve_whisper_language(code: str | None) -> str | None:
    if not code:
        return None
    c = code.strip().lower()
    if not c or c == "auto":
        return None
    if c == "hinglish":
        return "hi"
    return c


def _release_cuda_cache() -> None:
    """Release unreferenced tensors/buffers and free PyTorch CUDA allocator cache."""
    gc.collect()
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def evict_cached_model(model_name: str, device: str, ctype: str, threads: int) -> None:
    """Remove a potentially corrupted or wedged WhisperModel from the cache."""
    key = (model_name, device, ctype, threads)
    with _MODEL_LOCK:
        _MODELS.pop(key, None)
    _release_cuda_cache()


def get_cached_model(model_name: str, profile: HardwareProfile) -> tuple[Any, str, str, str | None, bool]:
    register_cuda_dlls()
    from faster_whisper import WhisperModel  # type: ignore

    device = profile.device
    ctype = profile.compute_type
    threads = profile.cpu_threads
    fallback_reason = profile.fallback_reason
    key = (model_name, device, ctype, threads)

    with _MODEL_LOCK:
        if key in _MODELS:
            return _MODELS[key], device, ctype, fallback_reason, True
        try:
            model = WhisperModel(model_name, device=device, compute_type=ctype, cpu_threads=threads, num_workers=1)
            _MODELS[key] = model
            return model, device, ctype, fallback_reason, False
        except Exception as exc:
            if device == "cuda":
                fallback_reason = f"CUDA init failed ({type(exc).__name__}: {exc})"
                cpu_key = (model_name, "cpu", "int8", max(4, profile.logical_cores // 2))
                was_cached = cpu_key in _MODELS
                if not was_cached:
                    _MODELS[cpu_key] = WhisperModel(
                        model_name,
                        device="cpu",
                        compute_type="int8",
                        cpu_threads=cpu_key[3],
                        num_workers=1,
                    )
                return _MODELS[cpu_key], "cpu", "int8", fallback_reason, was_cached
            raise


def boost_quiet_audio(pcm: np.ndarray) -> tuple[np.ndarray, float]:
    if len(pcm) == 0:
        return pcm, 1.0
    peak = float(np.max(np.abs(pcm)))
    if peak <= 1e-4 or peak >= 0.25:
        return pcm, 1.0
    gain = min(8.0, 0.5 / peak)
    return np.clip(pcm * gain, -1.0, 1.0).astype(np.float32, copy=False), gain


def interval_has_speech_energy(pcm: np.ndarray, start_sec: float, end_sec: float) -> bool:
    s_idx = max(0, int(round(start_sec * TARGET_SAMPLE_RATE)))
    e_idx = min(len(pcm), int(round(end_sec * TARGET_SAMPLE_RATE)))
    if e_idx <= s_idx:
        return False
    chunk = pcm[s_idx:e_idx]
    frame_len = int(0.1 * TARGET_SAMPLE_RATE)
    max_rms = 0.0
    max_peak = float(np.max(np.abs(chunk)))
    for i in range(0, len(chunk), frame_len):
        frame = chunk[i : i + frame_len]
        if len(frame) < 160:
            continue
        rms = float(np.sqrt(np.mean(frame * frame)))
        if rms > max_rms:
            max_rms = rms
    return max_rms >= RMS_SPEECH_FLOOR and max_peak >= PEAK_SPEECH_FLOOR


def _norm_tok(word: str) -> str:
    return re.sub(r"[^\w\u0900-\u097F]+", "", word.lower())


def _rms_envelope(pcm: np.ndarray, hop_sec: float = 0.01) -> tuple[np.ndarray, float]:
    """Compute short-window RMS energy envelope and adaptive speech threshold."""
    hop = max(1, int(round(hop_sec * TARGET_SAMPLE_RATE)))
    n_frames = len(pcm) // hop
    if n_frames <= 0:
        return np.zeros(0, dtype=np.float32), 0.01
    trimmed = pcm[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(trimmed * trimmed, axis=1) + 1e-12)
    noise_floor = float(np.percentile(rms, 15)) if n_frames >= 10 else float(np.min(rms))
    speech_thresh = max(0.008, noise_floor * 3.0)
    return rms, speech_thresh


def _active_speech_bounds(
    rms: np.ndarray,
    speech_thresh: float,
    start_sec: float,
    end_sec: float,
    hop_sec: float = 0.01,
    pad_sec: float = 0.08,
) -> tuple[float, float] | None:
    """Find tightest speech-active [start, end] within [start_sec, end_sec]."""
    if len(rms) == 0 or end_sec <= start_sec:
        return None
    i0 = max(0, int(start_sec / hop_sec))
    i1 = min(len(rms), int(np.ceil(end_sec / hop_sec)))
    if i1 <= i0:
        return None
    active = np.where(rms[i0:i1] >= speech_thresh)[0]
    if len(active) == 0:
        return None
    s = max(start_sec, (i0 + int(active[0])) * hop_sec - pad_sec)
    e = min(end_sec, (i0 + int(active[-1]) + 1) * hop_sec + pad_sec)
    if e <= s:
        return None
    return round(s, 3), round(e, 3)


def _trim_word_to_speech(
    word: dict[str, Any],
    rms: np.ndarray,
    speech_thresh: float,
    max_word_sec: float = 1.6,
    hop_sec: float = 0.01,
) -> dict[str, Any]:
    """Tighten a word whose duration is inflated by leading/trailing silence."""
    ws = float(word["start"])
    we = float(word["end"])
    if we - ws <= max_word_sec:
        return word
    bounds = _active_speech_bounds(rms, speech_thresh, ws, we, hop_sec=hop_sec, pad_sec=0.06)
    if not bounds:
        return word
    ns, ne = bounds
    if ne - ns < we - ws:
        return {**word, "start": ns, "end": ne}
    return word


def _align_missing_words_to_speech(
    text: str,
    start_sec: float,
    end_sec: float,
    rms: np.ndarray,
    speech_thresh: float,
    hop_sec: float = 0.01,
) -> list[dict[str, Any]]:
    """Fallback alignment: distribute words across actual active speech frames (not silence)."""
    tokens = [t.strip() for t in text.split() if t.strip()]
    if not tokens:
        return []
    i0 = max(0, int(start_sec / hop_sec))
    i1 = min(len(rms), int(np.ceil(end_sec / hop_sec)))
    active_idx = np.where(rms[i0:i1] >= speech_thresh)[0] + i0 if i1 > i0 else np.array([], dtype=int)
    if len(active_idx) == 0:
        bounds = (start_sec, min(end_sec, start_sec + max(0.35, 0.28 * len(tokens))))
        span = max(0.05, bounds[1] - bounds[0])
        weights = [max(1, len(t)) for t in tokens]
        total_w = sum(weights)
        words = []
        cur = bounds[0]
        for tok, w in zip(tokens, weights):
            dur = span * (w / total_w)
            words.append({"text": tok, "start": round(cur, 3), "end": round(cur + dur, 3)})
            cur += dur
        return words

    # Map cumulative character weights onto active speech frame timestamps
    weights = [max(1, len(t)) for t in tokens]
    total_w = sum(weights)
    n_active = len(active_idx)
    words = []
    cum = 0
    for tok, w in zip(tokens, weights):
        f_start = min(n_active - 1, int((cum / total_w) * n_active))
        cum += w
        f_end = max(f_start, min(n_active - 1, int((cum / total_w) * n_active) - 1))
        ws = round(max(start_sec, active_idx[f_start] * hop_sec), 3)
        we = round(min(end_sec, (active_idx[f_end] + 1) * hop_sec), 3)
        if we <= ws:
            we = round(ws + 0.05, 3)
        words.append({"text": tok, "start": ws, "end": we})
    return words


def _split_and_align_segments(
    segments: list[dict[str, Any]],
    pcm: np.ndarray,
    duration: float,
    silence_split_sec: float = 0.65,
    hard_split_sec: float = 0.90,
) -> list[dict[str, Any]]:
    """Split segments across genuine silence gaps and clamp bounds to real speech."""
    # Selective alignment: only compute the full PCM RMS envelope if any segment actually needs it
    needs_rms = False
    for seg in segments:
        words = seg.get("words") or []
        if not words:
            needs_rms = True
            break
        for i, w in enumerate(words):
            if float(w["end"]) - float(w["start"]) > 1.6:
                needs_rms = True
                break
            if i > 0:
                gap = float(w["start"]) - float(words[i - 1]["end"])
                if silence_split_sec <= gap < hard_split_sec:
                    needs_rms = True
                    break
        if needs_rms:
            break

    rms, speech_thresh = _rms_envelope(pcm) if needs_rms else (np.zeros(0, dtype=np.float32), 0.01)
    hop_sec = 0.01
    result: list[dict[str, Any]] = []
    idx = 1

    for seg in segments:
        words = list(seg.get("words") or [])
        s = max(0.0, min(duration, float(seg["start"])))
        e = max(s, min(duration, float(seg["end"])))
        if not words:
            words = _align_missing_words_to_speech(seg.get("text", ""), s, e, rms, speech_thresh, hop_sec)
        if not words:
            continue

        # Trim inflated word bounds & ensure monotonic ordering
        cleaned_words: list[dict[str, Any]] = []
        prev_end = 0.0
        for w in words:
            tw = _trim_word_to_speech(w, rms, speech_thresh, hop_sec=hop_sec)
            ws = max(prev_end, max(0.0, min(duration, float(tw["start"]))))
            we = max(ws, min(duration, float(tw["end"])))
            cleaned_words.append({"text": tw["text"], "start": round(ws, 3), "end": round(we, 3)})
            prev_end = we

        # Split whenever there is a genuine pause/silence between consecutive words
        groups: list[list[dict[str, Any]]] = [[cleaned_words[0]]]
        for w in cleaned_words[1:]:
            prev_w = groups[-1][-1]
            gap = w["start"] - prev_w["end"]
            should_split = gap >= hard_split_sec
            if not should_split and gap >= silence_split_sec:
                # Split if the gap is mostly silent
                active = _active_speech_bounds(rms, speech_thresh, prev_w["end"] + 0.05, w["start"] - 0.05, hop_sec=hop_sec, pad_sec=0.0)
                should_split = active is None
            if should_split:
                groups.append([w])
            else:
                groups[-1].append(w)

        for grp in groups:
            # Break overly long continuous-speech blocks (>5.5s or >14 words) at micro-pauses or punctuation
            sub_groups: list[list[dict[str, Any]]] = [[]]
            for w in grp:
                sub_groups[-1].append(w)
                cur = sub_groups[-1]
                cur_dur = float(cur[-1]["end"]) - float(cur[0]["start"])
                ends_punct = w["text"].endswith((".", "?", "!", "।"))
                if (ends_punct and len(cur) >= 4) or len(cur) >= 14 or cur_dur >= 5.5:
                    sub_groups.append([])
            if not sub_groups[-1]:
                sub_groups.pop()

            for sg in sub_groups:
                gs = sg[0]["start"]
                ge = sg[-1]["end"]
                if ge <= gs:
                    ge = round(min(duration, gs + 0.08), 3)
                    sg[-1]["end"] = ge
                result.append({
                    "id": f"seg-{idx}",
                    "start": round(gs, 3),
                    "end": round(ge, 3),
                    "text": " ".join(w["text"] for w in sg),
                    "words": sg,
                })
                idx += 1

    return result


def validate_transcript(
    segments: list[dict[str, Any]],
    duration: float,
    pcm: np.ndarray | None = None,
) -> dict[str, Any]:
    """Validate transcript timing, order, and suspiciously long short phrases."""
    warnings: list[str] = []
    suspicious_ids: list[str] = []
    needs_rms = pcm is not None and len(pcm) > 0 and any(float(s.get("end", 0)) - float(s.get("start", 0)) >= 3.0 for s in segments)
    rms, speech_thresh = _rms_envelope(pcm) if needs_rms else (None, 0.01)

    prev_start = -1.0
    prev_text = ""
    for seg in segments:
        sid = seg.get("id", "?")
        s = float(seg.get("start", 0.0))
        e = float(seg.get("end", 0.0))
        text = (seg.get("text") or "").strip()
        words = [t for t in text.split() if t]
        dur = e - s

        if e <= s:
            warnings.append(f"{sid}: non-positive duration ({s:.2f}s -> {e:.2f}s)")
            suspicious_ids.append(sid)
        if s < -0.01 or (duration > 0 and e > duration + 0.25):
            warnings.append(f"{sid}: timestamp out of media bounds ({s:.2f}s -> {e:.2f}s vs {duration:.2f}s)")
            suspicious_ids.append(sid)
        if s < prev_start - 0.05:
            warnings.append(f"{sid}: out of chronological order ({s:.2f}s < {prev_start:.2f}s)")
            suspicious_ids.append(sid)
        if words and ((len(words) <= 3 and dur >= 4.0) or (dur / len(words) >= 2.2 and dur >= 3.5)):
            warnings.append(f"{sid}: short phrase '{text}' spans suspiciously long duration ({dur:.2f}s)")
            suspicious_ids.append(sid)
        elif any((float(w.get("end", 0)) - float(w.get("start", 0))) >= 2.5 for w in (seg.get("words") or [])):
            long_w = next(w for w in (seg.get("words") or []) if (float(w.get("end", 0)) - float(w.get("start", 0))) >= 2.5)
            warnings.append(f"{sid}: word '{long_w.get('text', '')}' spans suspiciously long duration ({float(long_w['end']) - float(long_w['start']):.2f}s)")
            suspicious_ids.append(sid)
        elif rms is not None and dur >= 3.0:
            i0 = max(0, int(s / 0.01))
            i1 = min(len(rms), int(np.ceil(e / 0.01)))
            if i1 > i0:
                speech_ratio = float(np.mean(rms[i0:i1] >= speech_thresh))
                if speech_ratio < 0.20:
                    warnings.append(f"{sid}: '{text}' spans mostly silence ({speech_ratio:.0%} speech over {dur:.2f}s)")
                    suspicious_ids.append(sid)
        if text and text.lower() == prev_text.lower():
            warnings.append(f"{sid}: duplicate consecutive text '{text}'")

        prev_start = s
        prev_text = text

    return {
        "valid": len(warnings) == 0,
        "warnings": warnings,
        "suspicious_segment_ids": list(dict.fromkeys(suspicious_ids)),
    }


def _recover_mid_speech_gaps(
    segments: list[dict[str, Any]],
    model: Any,
    norm_pcm: np.ndarray,
    duration: float,
    eff_lang: str | None,
    detected_lang: str | None,
    cancel_event: Any = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Re-transcribe anomalous >=2.2s word/gap intervals that actually contain speech energy."""
    if not segments:
        return segments, False

    # Collect anomalous intervals where Whisper stretched a word or skipped speech
    anomalies: list[tuple[float, float]] = []
    for seg in segments:
        for w in seg.get("words") or []:
            ws, we = float(w["start"]), float(w["end"])
            if we - ws >= 2.2 and interval_has_speech_energy(norm_pcm, ws + 0.35, we - 0.15):
                anomalies.append((ws, we))

    for k in range(len(segments) - 1):
        gs, ge = float(segments[k]["end"]), float(segments[k + 1]["start"])
        if ge - gs >= 2.2 and interval_has_speech_energy(norm_pcm, gs + 0.15, ge - 0.15):
            anomalies.append((gs, ge))

    if not anomalies:
        return segments, False

    # Merge overlapping anomaly windows
    anomalies.sort()
    merged: list[list[float]] = []
    for s, e in anomalies:
        if not merged or s > merged[-1][1] + 0.2:
            merged.append([s, e])
        else:
            merged[-1][1] = max(merged[-1][1], e)

    # Flatten existing words, dropping words inside the jumped tail [a_s+0.35, a_e+0.8] so recovered speech replaces them cleanly
    kept_words: list[dict[str, Any]] = []
    for seg in segments:
        for w in seg.get("words") or []:
            ws, we = float(w["start"]), float(w["end"])
            overlaps_anom = any(ws >= a_s - 0.05 and we <= a_e + 0.05 and (we - ws) >= 2.2 for a_s, a_e in merged)
            in_jumped_tail = any(ws >= a_e - 0.05 and we <= a_e + 0.9 for a_s, a_e in merged)
            if overlaps_anom:
                kept_words.append({"text": w["text"], "start": ws, "end": round(min(we, ws + 0.45), 3)})
            elif not in_jumped_tail:
                kept_words.append(w)

    recovered_words: list[dict[str, Any]] = []
    for a_s, a_e in merged:
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Transcription cancelled")
        slice_start = max(0.0, a_s - 0.1)
        slice_end = min(duration, a_e + 1.0)
        sub_pcm = norm_pcm[int(round(slice_start * TARGET_SAMPLE_RATE)) : int(round(slice_end * TARGET_SAMPLE_RATE))]
        if len(sub_pcm) < int(0.4 * TARGET_SAMPLE_RATE):
            continue
        rec_iter, _ = model.transcribe(
            sub_pcm,
            language=eff_lang or detected_lang,
            task="transcribe",
            beam_size=5,
            temperature=(0.0, 0.2, 0.4),
            word_timestamps=True,
            vad_filter=False,
            condition_on_previous_text=False,
        )
        rec_segs = _collect_segments(rec_iter, slice_start, slice_end, start_id=1)
        for rs in rec_segs:
            for rw in rs.get("words") or []:
                # Avoid duplicating the onset word already in kept_words
                if any(
                    abs(float(kw["start"]) - float(rw["start"])) <= 0.40
                    and _norm_tok(kw["text"]) == _norm_tok(rw["text"])
                    for kw in kept_words
                ):
                    continue
                recovered_words.append(rw)

    if not recovered_words:
        return segments, False

    all_words = sorted(kept_words + recovered_words, key=lambda w: (float(w["start"]), float(w["end"])))
    rebuilt = [{
        "id": "seg-1",
        "start": float(all_words[0]["start"]),
        "end": float(all_words[-1]["end"]),
        "text": " ".join(w["text"] for w in all_words),
        "words": all_words,
    }]
    return rebuilt, True


def _collect_segments(
    segs_iter: Any,
    offset_sec: float,
    max_sec: float,
    start_id: int = 1,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    idx = start_id
    for seg in segs_iter:
        if (getattr(seg, "no_speech_prob", 0.0) or 0.0) > 0.80 and (getattr(seg, "avg_logprob", 0.0) or 0.0) < -1.1:
            continue
        text = (seg.text or "").strip()
        if not text:
            continue
        s = round(max(0.0, min(max_sec, float(seg.start) + offset_sec)), 3)
        e = round(max(s, min(max_sec, float(seg.end) + offset_sec)), 3)
        words = []
        for w in getattr(seg, "words", None) or []:
            wt = (w.word or "").strip()
            if not wt:
                continue
            ws = round(max(0.0, min(max_sec, float(w.start) + offset_sec)), 3)
            we = round(max(ws, min(max_sec, float(w.end) + offset_sec)), 3)
            words.append({"text": wt, "start": ws, "end": we})
        out.append({"id": f"seg-{idx}", "start": s, "end": e, "text": text, "words": words})
        idx += 1
    return out


def _acquire_infer_lock(cancel_event: Any = None, on_wait: Any = None) -> None:
    """Acquire the global ASR inference lock while honoring cancellation."""
    last_notify = 0.0
    while not _ASR_INFER_LOCK.acquire(timeout=0.25):
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Transcription cancelled")
        now = time.monotonic()
        if on_wait and (last_notify == 0.0 or now - last_notify >= 2.0):
            last_notify = now
            on_wait()


def transcribe_pcm(
    pcm: np.ndarray,
    language: str | None = None,
    requested_model: str | None = None,
    vad_enabled: bool = True,
    progress_cb: Any = None,
    cancel_event: Any = None,
    stage_cb: Any = None,
    telemetry_cb: Any = None,
) -> dict[str, Any]:
    duration = float(len(pcm)) / float(TARGET_SAMPLE_RATE)
    profile = detect_hardware()
    model_name = requested_model or profile.default_model
    if profile.device == "cpu" and model_name in ("large-v3-turbo", "large-v3"):
        model_name = "small"

    if duration <= 0.0:
        return {
            "segments": [],
            "detected_language": None,
            "validation": {"valid": True, "warnings": [], "suspicious_segment_ids": []},
            "diagnostics": {**profile.to_dict(), "model": model_name, "audio_duration": 0.0, "inference_seconds": 0.0},
            "coverage": {"audio_duration": 0.0, "transcript_end": 0.0, "tail_recovery": False},
        }

    def _emit(stage: str, prog: float, msg: str, **kw: Any) -> None:
        if stage_cb:
            stage_cb(stage, prog, msg)
        elif progress_cb:
            progress_cb(prog, msg)
        if telemetry_cb:
            telemetry_cb(audio_duration_s=duration, **kw)

    _emit("preparing", 0.16, "Preparing 16 kHz audio...", last_operation="preparing_audio")
    norm_pcm, gain = boost_quiet_audio(pcm)
    eff_lang = resolve_whisper_language(language)

    _emit("loading_model", 0.20, f"Loading {model_name} ({profile.device})...", last_operation="loading_model")
    t_load0 = time.perf_counter()
    loaded = get_cached_model(model_name, profile)
    model, device, ctype, fallback_reason = loaded[:4]
    model_cached = bool(loaded[4]) if len(loaded) > 4 else False
    model_load_s = round(time.perf_counter() - t_load0, 3)
    if cancel_event and cancel_event.is_set():
        raise RuntimeError("Transcription cancelled")

    vad_params = {"threshold": 0.35, "min_speech_duration_ms": 120, "min_silence_duration_ms": 450, "speech_pad_ms": 180}

    _acquire_infer_lock(
        cancel_event=cancel_event,
        on_wait=lambda: _emit("queued", 0.22, "Waiting for active GPU transcription...", last_operation="waiting_for_gpu"),
    )

    hb_stop = threading.Event()
    hb_state: dict[str, Any] = {"stage": "vad" if vad_enabled else "transcribing", "prog": 0.26, "msg": "Running Silero VAD..." if vad_enabled else f"Transcribing audio ({duration:.1f}s)..."}

    def _heartbeat_loop() -> None:
        while not hb_stop.wait(2.0):
            if telemetry_cb:
                telemetry_cb(last_operation=f"heartbeat:{hb_state['stage']}")

    hb_thread = threading.Thread(target=_heartbeat_loop, daemon=True, name="capary-asr-heartbeat")
    hb_thread.start()

    t0 = time.perf_counter()
    vad_s = 0.0
    align_s = 0.0
    tail_recovered = False
    mid_recovered = False
    initial_end = 0.0
    segments: list[dict[str, Any]] = []
    info: Any = None

    try:
        for attempt in range(2):
            try:
                if vad_enabled:
                    _emit("vad", 0.25, "Running Silero VAD...", last_operation="silero_vad")
                    hb_state.update(stage="vad", prog=0.25, msg="Running Silero VAD...")
                else:
                    _emit("transcribing", 0.30, f"Transcribing audio ({duration:.1f}s)...", last_operation="transcribe_start")
                    hb_state.update(stage="transcribing", prog=0.30, msg=f"Transcribing audio ({duration:.1f}s)...")

                t_vad0 = time.perf_counter()
                segs_iter, info = model.transcribe(
                    norm_pcm,
                    language=eff_lang,
                    task="transcribe",
                    beam_size=3,
                    temperature=(0.0, 0.2),
                    word_timestamps=True,
                    vad_filter=vad_enabled,
                    vad_parameters=vad_params if vad_enabled else None,
                    condition_on_previous_text=False,
                    repetition_penalty=1.1,
                    no_speech_threshold=0.6,
                    log_prob_threshold=-1.0,
                    compression_ratio_threshold=2.4,
                )
                vad_s = round(time.perf_counter() - t_vad0, 3)

                _emit("transcribing", 0.32, f"Transcribing 0.0s / {duration:.1f}s...", last_operation="transcribing")
                hb_state.update(stage="transcribing", prog=0.32)

                segments = []
                for seg in segs_iter:
                    if cancel_event and cancel_event.is_set():
                        raise RuntimeError("Transcription cancelled")
                    collected = _collect_segments([seg], 0.0, duration, start_id=len(segments) + 1)
                    if collected:
                        segments.extend(collected)
                        if duration > 0:
                            processed_s = collected[-1]["end"]
                            elapsed_infer = max(0.1, time.perf_counter() - t0)
                            speed_x = round(processed_s / elapsed_infer, 2)
                            frac = 0.32 + 0.56 * min(1.0, processed_s / duration)
                            _emit(
                                "transcribing",
                                frac,
                                f"Transcribing {processed_s:.1f}s / {duration:.1f}s ({len(segments)} segments, {speed_x:.1f}x)...",
                                audio_processed_s=processed_s,
                                segments_completed=len(segments),
                                processing_speed=speed_x,
                                last_operation=f"segment_{len(segments)}",
                            )

                # If VAD filtered out quiet/noisy speech completely, retry once without VAD
                if vad_enabled and not segments and interval_has_speech_energy(norm_pcm, 0.0, duration):
                    _emit("vad", 0.30, "VAD found 0 segments on active audio; retrying without VAD...", last_operation="vad_fallback")
                    segs_iter, info = model.transcribe(
                        norm_pcm,
                        language=eff_lang,
                        task="transcribe",
                        beam_size=3,
                        temperature=(0.0, 0.2),
                        word_timestamps=True,
                        vad_filter=False,
                        condition_on_previous_text=False,
                        repetition_penalty=1.1,
                        no_speech_threshold=0.6,
                        log_prob_threshold=-1.0,
                        compression_ratio_threshold=2.4,
                    )
                    for seg in segs_iter:
                        if cancel_event and cancel_event.is_set():
                            raise RuntimeError("Transcription cancelled")
                        collected = _collect_segments([seg], 0.0, duration, start_id=len(segments) + 1)
                        if collected:
                            segments.extend(collected)
                break
            except Exception as exc:
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("Transcription cancelled") from exc
                if attempt == 0 and "cancelled" not in str(exc).lower():
                    _emit("recovering", 0.25, f"Recovering ASR model after {type(exc).__name__}...", last_operation="model_recovery")
                    evict_cached_model(model_name, device, ctype, profile.cpu_threads)
                    loaded = get_cached_model(model_name, profile)
                    model, device, ctype, fallback_reason = loaded[:4]
                    model_cached = bool(loaded[4]) if len(loaded) > 4 else False
                    continue
                raise

        initial_end = max((s["end"] for s in segments), default=0.0)
        if duration - initial_end > TAIL_MIN_GAP_SEC and interval_has_speech_energy(norm_pcm, initial_end, duration):
            _emit("aligning", 0.90, "Recovering audio tail speech...", last_operation="tail_recovery")
            tail_recovered = True
            slice_start = max(0.0, initial_end - TAIL_CONTEXT_SEC)
            tail_pcm = norm_pcm[int(round(slice_start * TARGET_SAMPLE_RATE)) :]
            rec_iter, _ = model.transcribe(
                tail_pcm,
                language=eff_lang or getattr(info, "language", None),
                task="transcribe",
                beam_size=3,
                word_timestamps=True,
                vad_filter=False,
                condition_on_previous_text=False,
            )
            rec_segs = _collect_segments(rec_iter, slice_start, duration, start_id=len(segments) + 1)
            existing_tail_tokens = {
                _norm_tok(tok)
                for s in segments
                if s["end"] >= initial_end - 2.0
                for tok in s["text"].split()
            }
            for rs in rec_segs:
                if rs["end"] <= initial_end + 0.15:
                    continue
                if rs["start"] < initial_end:
                    filtered_words = [
                        w for w in rs.get("words", [])
                        if w["start"] >= initial_end - 0.1 or _norm_tok(w["text"]) not in existing_tail_tokens
                    ]
                    if filtered_words:
                        rs["words"] = filtered_words
                        rs["text"] = " ".join(w["text"] for w in filtered_words)
                        rs["start"] = filtered_words[0]["start"]
                segments.append(rs)

        t_align0 = time.perf_counter()
        _emit("aligning", 0.92, "Aligning word timestamps & recovering skipped speech...", last_operation="mid_gap_alignment")
        segments, mid_recovered = _recover_mid_speech_gaps(
            segments, model, norm_pcm, duration, eff_lang, getattr(info, "language", None), cancel_event=cancel_event
        )
        segments = _split_and_align_segments(segments, norm_pcm, duration)
        align_s = round(time.perf_counter() - t_align0, 3)
    finally:
        hb_stop.set()
        hb_thread.join(timeout=1.0)
        _ASR_INFER_LOCK.release()
        if device == "cuda":
            _release_cuda_cache()

    _emit(
        "validating",
        0.95,
        "Validating transcript timing...",
        audio_processed_s=duration,
        segments_completed=len(segments),
        last_operation="validating",
    )
    validation = validate_transcript(segments, duration, norm_pcm)

    infer_s = round(time.perf_counter() - t0, 3)
    final_end = max((s["end"] for s in segments), default=0.0)
    print(
        f"[CaparyAI ASR] device={device} compute={ctype} model={model_name} cached={model_cached} "
        f"audio={duration:.2f}s load={model_load_s:.2f}s vad={vad_s:.2f}s align={align_s:.2f}s infer={infer_s:.2f}s "
        f"end={final_end:.2f}s tail_recovery={tail_recovered}"
        + (f" fallback='{fallback_reason}'" if fallback_reason else "")
    )

    return {
        "segments": segments,
        "detected_language": getattr(info, "language", None),
        "validation": validation,
        "diagnostics": {
            "profile": profile.profile,
            "cpu_name": profile.cpu_name,
            "gpu_name": profile.gpu_name,
            "device": device,
            "compute_type": ctype,
            "model": model_name,
            "model_cached": model_cached,
            "model_load_seconds": model_load_s,
            "vad_seconds": vad_s,
            "alignment_seconds": align_s,
            "gain_applied": round(gain, 2),
            "audio_duration": round(duration, 3),
            "inference_seconds": infer_s,
            "fallback_reason": fallback_reason,
        },
        "coverage": {
            "audio_duration": round(duration, 3),
            "initial_transcript_end": round(initial_end, 3),
            "transcript_end": round(final_end, 3),
            "tail_recovery": tail_recovered,
            "mid_gap_recovery": mid_recovered,
        },
    }


def repair_pcm(
    pcm: np.ndarray,
    language: str | None = None,
    requested_model: str | None = None,
    vad_enabled: bool = True,
    progress_cb: Any = None,
    cancel_event: Any = None,
    stage_cb: Any = None,
    telemetry_cb: Any = None,
) -> dict[str, Any]:
    """Reprocess complete original audio to repair segmentation and word timestamps."""
    return transcribe_pcm(
        pcm=pcm,
        language=language,
        requested_model=requested_model,
        vad_enabled=vad_enabled,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
        stage_cb=stage_cb,
        telemetry_cb=telemetry_cb,
    )
