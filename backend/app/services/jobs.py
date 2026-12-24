"""Thread-safe background job manager with SSE progress, cancellation, and temp-file cleanup."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.config import STORAGE_DIR

logger = logging.getLogger("capary.jobs")

JOBS_DIR = STORAGE_DIR / "jobs"
LOGS_DIR = STORAGE_DIR / "logs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

if not any(isinstance(h, logging.FileHandler) for h in logger.handlers):
    try:
        fh = logging.FileHandler(LOGS_DIR / "capary_jobs.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)
        logger.setLevel(logging.INFO)
    except OSError:
        pass

ACTIVE_JOB_STATES = (
    "queued", "running", "processing", "extracting_audio", "loading_model", "vad",
    "transcribing", "aligning", "converting", "validating", "saving", "recovering",
    "preparing", "decoding", "initializing_renderer", "rendering", "validating_frames", "encoding", "audio", "muxing",
)
TERMINAL_JOB_STATES = ("completed", "failed", "cancelled", "timed_out")
STALE_JOB_SECONDS = 300.0


def _json_default(obj: Any) -> Any:
    """Safely serialize numpy scalars/arrays or Path objects in SSE/status payloads."""
    if hasattr(obj, "item"):
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    return str(obj)


@dataclass
class JobRecord:
    job_id: str
    kind: str  # "asr" | "asr_repair" | "export"
    media_id: str
    status: str = "queued"  # queued | preparing | rendering | encoding | muxing | validating | completed | failed | cancelled
    stage: str = "queued"
    stage_progress: float = 0.0
    progress: float = 0.0
    current_frame: int = 0
    total_frames: int = 0
    rendering_fps: float = 0.0
    encoding_fps: float = 0.0
    init_duration_s: float = 0.0
    audio_duration_s: float = 0.0
    audio_processed_s: float = 0.0
    segments_completed: int = 0
    processing_speed: float = 0.0
    last_operation: str = ""
    last_frame_at: float | None = None
    last_frame_mono: float | None = None
    stage_started_mono: float = field(default_factory=time.monotonic)
    _last_persist_mono: float = field(default_factory=time.monotonic)
    message: str = "Queued..."
    result: Any = None
    error: str | None = None
    pid: int = field(default_factory=os.getpid)
    created_at: float = field(default_factory=time.time)
    started_mono: float = field(default_factory=time.monotonic)
    updated_at: float = field(default_factory=time.monotonic)
    last_heartbeat: float = field(default_factory=time.time)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    active_proc: subprocess.Popen | None = None
    temp_paths: list[Path] = field(default_factory=list)
    updated_cond: threading.Condition = field(default_factory=threading.Condition)

    def to_event_dict(self) -> dict[str, Any]:
        now_m = time.monotonic()
        since_frame = round(max(0.0, now_m - self.last_frame_mono), 1) if self.last_frame_mono is not None else None
        return {
            "job_id": self.job_id,
            "kind": self.kind,
            "media_id": self.media_id,
            "status": self.status,
            "stage": self.stage,
            "stage_progress": round(min(1.0, max(0.0, float(self.stage_progress))), 3),
            "progress": round(min(1.0, max(0.0, float(self.progress))), 3),
            "current_frame": int(self.current_frame),
            "total_frames": int(self.total_frames),
            "rendering_fps": round(float(self.rendering_fps), 2),
            "encoding_fps": round(float(self.encoding_fps), 2),
            "init_duration_s": round(float(self.init_duration_s), 2),
            "audio_duration_s": round(float(self.audio_duration_s), 2),
            "audio_processed_s": round(float(self.audio_processed_s), 2),
            "segments_completed": int(self.segments_completed),
            "processing_speed": round(float(self.processing_speed), 2),
            "last_operation": self.last_operation,
            "stage_elapsed_s": round(max(0.0, now_m - self.stage_started_mono), 1),
            "elapsed_s": round(max(0.0, now_m - self.started_mono), 1),
            "last_frame_at": self.last_frame_at,
            "time_since_last_frame_s": since_frame,
            "message": self.message,
            "error": self.error,
            "pid": self.pid,
            "created_at": self.created_at,
            "last_heartbeat": self.last_heartbeat,
            "result": self.result if self.status == "completed" else None,
        }

    def to_persisted_dict(self) -> dict[str, Any]:
        d = self.to_event_dict()
        d["temp_paths"] = [str(p) for p in self.temp_paths]
        return d


class JobManager:
    def __init__(self, persist_dir: Path | None = JOBS_DIR) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._persist_dir = persist_dir
        if self._persist_dir is not None:
            self._persist_dir.mkdir(parents=True, exist_ok=True)
            self._recover_persisted_jobs()

    def _job_file(self, job_id: str) -> Path | None:
        if self._persist_dir is None:
            return None
        return self._persist_dir / f"{job_id}.json"

    def _persist(self, rec: JobRecord) -> None:
        p = self._job_file(rec.job_id)
        if p is None:
            return
        try:
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(rec.to_persisted_dict(), default=_json_default), encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass

    def _recover_persisted_jobs(self) -> None:
        assert self._persist_dir is not None
        cur_pid = os.getpid()
        logger.info("JobManager startup pid=%d scanning %s", cur_pid, self._persist_dir)
        for fp in sorted(self._persist_dir.glob("*.json")):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                jid = str(data.get("job_id") or fp.stem)
                status = str(data.get("status") or "failed")
                if status in ACTIVE_JOB_STATES and int(data.get("pid") or -1) != cur_pid:
                    status = "failed"
                    data["error"] = "Backend restarted while job was running. Click Retry to run again."
                    data["message"] = "Interrupted by server restart."
                rec = JobRecord(
                    job_id=jid,
                    kind=str(data.get("kind") or "export"),
                    media_id=str(data.get("media_id") or ""),
                    status=status,
                    stage=str(data.get("stage") or status),
                    progress=float(data.get("progress") or 0.0),
                    message=str(data.get("message") or ""),
                    result=data.get("result"),
                    error=data.get("error"),
                    pid=int(data.get("pid") or cur_pid),
                    created_at=float(data.get("created_at") or time.time()),
                    last_heartbeat=float(data.get("last_heartbeat") or time.time()),
                )
                self._jobs[jid] = rec
                if data.get("status") in ACTIVE_JOB_STATES and status == "failed":
                    self._persist(rec)
            except Exception:
                pass

    def start_job(self, kind: str, media_id: str, worker: Callable[[JobRecord], Any]) -> JobRecord:
        now = time.monotonic()
        with self._lock:
            for existing in self._jobs.values():
                if existing.kind == kind and existing.media_id == media_id and existing.status in ACTIVE_JOB_STATES:
                    if now - existing.updated_at > STALE_JOB_SECONDS:
                        existing.cancel_event.set()
                        self.update(existing, status="failed", error="Previous job timed out.", message="Previous job timed out.")
                    else:
                        raise ValueError(f"A {kind} job is already running for this video.")
            job_id = uuid.uuid4().hex[:12]
            rec = JobRecord(job_id=job_id, kind=kind, media_id=media_id)
            self._jobs[job_id] = rec
            self._persist(rec)
        logger.info("Job started job_id=%s kind=%s media_id=%s pid=%d", job_id, kind, media_id, os.getpid())

        def _run() -> None:
            init_status = "preparing" if kind == "export" else "queued"
            init_msg = "Preparing export..." if kind == "export" else "Queued for transcription..."
            self.update(rec, status=init_status, stage=init_status, progress=0.02, message=init_msg, last_operation="queued")
            try:
                res = worker(rec)
                if rec.cancel_event.is_set():
                    self._cleanup_temps(rec)
                    self.update(rec, status="cancelled", stage="cancelled", message="Cancelled by user.")
                else:
                    self.update(rec, status="completed", stage="completed", progress=1.0, message="Done", result=res)
                logger.info("Job finished job_id=%s kind=%s status=%s", rec.job_id, rec.kind, rec.status)
            except Exception as exc:
                logger.exception("Background job %s (%s) failed", rec.job_id, rec.kind)
                self._cleanup_temps(rec)
                if rec.cancel_event.is_set():
                    self.update(rec, status="cancelled", stage="cancelled", message="Cancelled by user.")
                else:
                    self.update(rec, status="failed", stage="failed", error=str(exc), message=f"Failed: {exc}")

        threading.Thread(target=_run, daemon=True, name=f"capary-job-{job_id}").start()
        return rec

    def get(self, job_id: str) -> JobRecord | None:
        with self._lock:
            return self._jobs.get(job_id)

    def update(
        self,
        rec: JobRecord,
        *,
        status: str | None = None,
        stage: str | None = None,
        stage_progress: float | None = None,
        progress: float | None = None,
        current_frame: int | None = None,
        total_frames: int | None = None,
        rendering_fps: float | None = None,
        encoding_fps: float | None = None,
        init_duration_s: float | None = None,
        audio_duration_s: float | None = None,
        audio_processed_s: float | None = None,
        segments_completed: int | None = None,
        processing_speed: float | None = None,
        last_operation: str | None = None,
        frame_completed: bool = False,
        message: str | None = None,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        should_persist = False
        now_m = time.monotonic()
        with rec.updated_cond:
            rec.updated_at = now_m
            rec.last_heartbeat = time.time()
            if status is not None and status != rec.status:
                rec.status = status
                should_persist = True
            next_stage = stage if stage is not None else (status if status is not None else None)
            if next_stage is not None and next_stage != rec.stage:
                rec.stage = next_stage
                rec.stage_started_mono = now_m
                should_persist = True
            if stage_progress is not None:
                rec.stage_progress = stage_progress
            if progress is not None:
                rec.progress = progress
            if current_frame is not None:
                rec.current_frame = current_frame
            if total_frames is not None:
                rec.total_frames = total_frames
            if rendering_fps is not None:
                rec.rendering_fps = rendering_fps
            if encoding_fps is not None:
                rec.encoding_fps = encoding_fps
            if init_duration_s is not None:
                rec.init_duration_s = init_duration_s
            if audio_duration_s is not None:
                rec.audio_duration_s = audio_duration_s
            if audio_processed_s is not None:
                rec.audio_processed_s = audio_processed_s
            if segments_completed is not None:
                rec.segments_completed = segments_completed
            if processing_speed is not None:
                rec.processing_speed = processing_speed
            if last_operation is not None:
                rec.last_operation = last_operation
            if frame_completed:
                rec.last_frame_at = time.time()
                rec.last_frame_mono = now_m
            if message is not None:
                rec.message = message
            if result is not None:
                rec.result = result
                should_persist = True
            if error is not None:
                rec.error = error
                should_persist = True
            if not should_persist and (now_m - rec._last_persist_mono) >= 2.0:
                should_persist = True
            if should_persist:
                rec._last_persist_mono = now_m
            rec.updated_cond.notify_all()
        if should_persist or (rec.status in TERMINAL_JOB_STATES):
            self._persist(rec)

    def cancel(self, job_id: str) -> JobRecord | None:
        rec = self.get(job_id)
        if not rec:
            return None
        rec.cancel_event.set()
        proc = rec.active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._cleanup_temps(rec)
        self.update(rec, status="cancelled", message="Cancelled by user.")
        return rec

    def _cleanup_temps(self, rec: JobRecord) -> None:
        for p in rec.temp_paths:
            try:
                if p.is_file():
                    p.unlink(missing_ok=True)
            except OSError:
                pass

    def iter_sse(self, job_id: str):
        rec = self.get(job_id)
        if not rec:
            yield f"data: {json.dumps({'status': 'failed', 'error': 'Job not found'})}\n\n"
            return
        last_payload = ""
        while True:
            emit_payload: str | None = None
            is_terminal = False
            with rec.updated_cond:
                payload = json.dumps(rec.to_event_dict(), default=_json_default)
                if payload != last_payload:
                    last_payload = payload
                    emit_payload = f"data: {payload}\n\n"
                is_terminal = rec.status in TERMINAL_JOB_STATES
                if not emit_payload and not is_terminal:
                    rec.updated_cond.wait(timeout=1.0)
            if emit_payload:
                yield emit_payload
            else:
                yield ": keepalive\n\n"
            if is_terminal:
                break


job_manager = JobManager()
