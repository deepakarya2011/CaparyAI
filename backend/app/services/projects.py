"""SQLite-indexed persistent project storage for CaparyAI."""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import DATA_DIR, EXPORTS_DIR, PROJECTS_DB_PATH, PROJECTS_DIR, UPLOADS_DIR, ensure_storage_dirs
from app.services.media import find_binary
from app.services.subtitles import to_srt

PROJECT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{6,32}$")
VALID_STATUSES = {"Saved", "Editing", "Exported"}


class ProjectError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def validate_project_id(project_id: str) -> str:
    pid = str(project_id or "").strip()
    if not PROJECT_ID_RE.match(pid):
        raise ProjectError(400, "Invalid project ID")
    return pid


def _safe_project_dir(project_id: str, base_dir: Path) -> Path:
    pid = validate_project_id(project_id)
    pdir = (base_dir / pid).resolve()
    if pdir.parent != base_dir.resolve():
        raise ProjectError(403, "Forbidden project path")
    return pdir


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _atomic_write_json(path: Path, data: Any) -> None:
    _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def generate_thumbnail(video_path: Path, out_jpg: Path, at_sec: float = 0.5) -> bool:
    """Extract a compact JPEG thumbnail using FFmpeg."""
    if not video_path.is_file():
        return False
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    try:
        ffmpeg = find_binary("ffmpeg")
    except Exception:
        return False
    tmp = out_jpg.with_suffix(".tmp.jpg")
    for seek in (at_sec, 0.0):
        cmd = [
            ffmpeg, "-y", "-ss", f"{max(0.0, seek):.2f}", "-i", str(video_path),
            "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(tmp),
        ]
        try:
            proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            if proc.returncode == 0 and tmp.is_file() and tmp.stat().st_size > 0:
                tmp.replace(out_jpg)
                return True
        except Exception:
            pass
    tmp.unlink(missing_ok=True)
    return False


class ProjectStore:
    def __init__(self, base_dir: Path = PROJECTS_DIR, db_path: Path = PROJECTS_DB_PATH) -> None:
        self._base_dir = base_dir
        self._db_path = db_path
        self._lock = threading.RLock()
        self._base_dir.mkdir(parents=True, exist_ok=True)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    media_id TEXT,
                    original_filename TEXT NOT NULL DEFAULT '',
                    source_path TEXT NOT NULL DEFAULT '',
                    duration REAL NOT NULL DEFAULT 0,
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    fps REAL NOT NULL DEFAULT 0,
                    language TEXT NOT NULL DEFAULT 'auto',
                    status TEXT NOT NULL DEFAULT 'Saved',
                    caption_count INTEGER NOT NULL DEFAULT 0,
                    thumbnail_path TEXT NOT NULL DEFAULT '',
                    file_size_bytes INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_projects_updated ON projects(updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_projects_name ON projects(name COLLATE NOCASE);

                CREATE TABLE IF NOT EXISTS project_exports (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    download_url TEXT NOT NULL DEFAULT '',
                    resolution TEXT NOT NULL DEFAULT 'original',
                    fps TEXT NOT NULL DEFAULT 'original',
                    container TEXT NOT NULL DEFAULT 'mp4',
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'Completed',
                    created_at REAL NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_exports_project ON project_exports(project_id, created_at DESC);
                """
            )

    def _ensure_layout(self, pdir: Path) -> None:
        for sub in ("source", "captions", "thumbnails", "exports"):
            (pdir / sub).mkdir(parents=True, exist_ok=True)

    def _row_to_summary(self, row: sqlite3.Row) -> dict[str, Any]:
        pid = str(row["id"])
        src = Path(row["source_path"]) if row["source_path"] else None
        thumb = Path(row["thumbnail_path"]) if row["thumbnail_path"] else None
        return {
            "id": pid,
            "name": str(row["name"]),
            "media_id": str(row["media_id"] or ""),
            "original_filename": str(row["original_filename"] or ""),
            "source_missing": bool(row["source_path"] and (src is None or not src.is_file())),
            "duration": float(row["duration"] or 0.0),
            "width": int(row["width"] or 0),
            "height": int(row["height"] or 0),
            "fps": float(row["fps"] or 0.0),
            "language": str(row["language"] or "auto"),
            "status": str(row["status"] or "Saved"),
            "caption_count": int(row["caption_count"] or 0),
            "has_thumbnail": bool(thumb and thumb.is_file()),
            "thumbnail_url": f"/api/projects/{pid}/thumbnail" if (thumb and thumb.is_file()) else None,
            "file_size_bytes": int(row["file_size_bytes"] or 0),
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def list_projects(self, query: str = "", sort: str = "recent") -> list[dict[str, Any]]:
        order_map = {
            "recent": "updated_at DESC",
            "created": "created_at DESC",
            "name": "name COLLATE NOCASE ASC",
        }
        order_sql = order_map.get(sort, "updated_at DESC")
        q = (query or "").strip().lower()
        with self._lock, self._connect() as conn:
            if q:
                like = f"%{q}%"
                rows = conn.execute(
                    f"SELECT * FROM projects WHERE LOWER(name) LIKE ? OR LOWER(original_filename) LIKE ? OR LOWER(language) LIKE ? ORDER BY {order_sql}",
                    (like, like, like),
                ).fetchall()
            else:
                rows = conn.execute(f"SELECT * FROM projects ORDER BY {order_sql}").fetchall()
        return [self._row_to_summary(r) for r in rows]

    def get_storage_info(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(file_size_bytes), 0) AS total_bytes FROM projects").fetchone()
            export_row = conn.execute("SELECT COUNT(*) AS cnt, COALESCE(SUM(size_bytes), 0) AS total_bytes FROM project_exports").fetchone()
        return {
            "total_projects": int(row["cnt"] if row else 0),
            "total_project_bytes": int(row["total_bytes"] if row else 0),
            "total_exports": int(export_row["cnt"] if export_row else 0),
            "total_export_bytes": int(export_row["total_bytes"] if export_row else 0),
            "storage_path": str(self._base_dir),
        }

    def create_project(self, payload: dict[str, Any], source_path: Path | None = None) -> dict[str, Any]:
        now = time.time()
        pid = uuid.uuid4().hex[:12]
        pdir = _safe_project_dir(pid, self._base_dir)
        self._ensure_layout(pdir)

        orig_filename = str(payload.get("original_filename") or payload.get("filename") or "Untitled Video").strip()
        default_name = Path(orig_filename).stem.replace("_", " ").replace("-", " ").strip() or "Untitled Project"
        name = str(payload.get("name") or default_name).strip()[:120] or "Untitled Project"
        media_id = str(payload.get("media_id") or "").strip()
        status = str(payload.get("status") or "Saved")
        if status not in VALID_STATUSES:
            status = "Saved"

        segments = list(payload.get("segments") or [])
        raw_segments = list(payload.get("raw_segments") if payload.get("raw_segments") is not None else segments)
        language = str(payload.get("language") or "auto")
        duration = float(payload.get("duration") or 0.0)
        width = int(payload.get("width") or 0)
        height = int(payload.get("height") or 0)
        fps = float(payload.get("fps") or 0.0)

        resolved_src = str(source_path.resolve()) if (source_path and source_path.is_file()) else ""
        thumb_path = pdir / "thumbnails" / "thumbnail.jpg"
        has_thumb = False
        if source_path and source_path.is_file():
            has_thumb = generate_thumbnail(source_path, thumb_path, at_sec=min(1.0, max(0.0, duration * 0.1)))

        file_size = (source_path.stat().st_size if (source_path and source_path.is_file()) else 0) + _dir_size_bytes(pdir)

        project_doc = {
            "id": pid,
            "name": name,
            "media_id": media_id,
            "original_filename": orig_filename,
            "source_path": resolved_src,
            "duration": duration,
            "width": width,
            "height": height,
            "fps": fps,
            "video_codec": payload.get("video_codec"),
            "audio_codec": payload.get("audio_codec"),
            "aspect_ratio": payload.get("aspect_ratio") or "original",
            "detected_aspect_ratio": payload.get("detected_aspect_ratio"),
            "orientation": payload.get("orientation"),
            "language": language,
            "detected_language": payload.get("detected_language"),
            "vad_enabled": bool(payload.get("vad_enabled", True)),
            "word_group_mode": payload.get("word_group_mode") or "auto",
            "selected_template_id": payload.get("selected_template_id"),
            "caption_style": payload.get("caption_style"),
            "user_overrides": payload.get("user_overrides"),
            "media_edits": payload.get("media_edits"),
            "captions_visible": bool(payload.get("captions_visible", True)),
            "diagnostics": payload.get("diagnostics"),
            "coverage": payload.get("coverage"),
            "validation_warnings": list(payload.get("validation_warnings") or []),
            "status": status,
            "created_at": now,
            "updated_at": now,
        }

        _atomic_write_json(pdir / "project.json", project_doc)
        _atomic_write_json(pdir / "captions" / "transcript.json", {
            "raw_segments": raw_segments,
            "segments": segments,
            "updated_at": now,
        })
        _atomic_write_text(pdir / "captions" / "subtitles.srt", to_srt(segments) if segments else "")

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    id, name, media_id, original_filename, source_path,
                    duration, width, height, fps, language, status,
                    caption_count, thumbnail_path, file_size_bytes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid, name, media_id, orig_filename, resolved_src,
                    duration, width, height, fps, language, status,
                    len(segments), str(thumb_path) if has_thumb else "", file_size, now, now,
                ),
            )
        return self.get_project(pid)

    def get_project(self, project_id: str) -> dict[str, Any]:
        pid = validate_project_id(project_id)
        pdir = _safe_project_dir(pid, self._base_dir)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
            if not row:
                raise ProjectError(404, "Project not found")
            exports = conn.execute(
                "SELECT * FROM project_exports WHERE project_id = ? ORDER BY created_at DESC",
                (pid,),
            ).fetchall()

        summary = self._row_to_summary(row)
        doc_path = pdir / "project.json"
        doc = json.loads(doc_path.read_text(encoding="utf-8")) if doc_path.is_file() else {}
        tr_path = pdir / "captions" / "transcript.json"
        tr = json.loads(tr_path.read_text(encoding="utf-8")) if tr_path.is_file() else {"raw_segments": [], "segments": []}
        media_id = str(row["media_id"] or "")
        return {
            **summary,
            **doc,
            "id": pid,
            "name": summary["name"],
            "status": summary["status"],
            "source_missing": summary["source_missing"],
            "has_thumbnail": summary["has_thumbnail"],
            "thumbnail_url": summary["thumbnail_url"],
            "stream_url": f"/api/media/{media_id}" if media_id else "",
            "preview_url": f"/api/media/{media_id}/preview?quality=auto" if media_id else "",
            "segments": tr.get("segments") or [],
            "raw_segments": tr.get("raw_segments") or [],
            "has_backup_transcript": (pdir / "captions" / "transcript.backup.json").is_file(),
            "exports": [dict(e) for e in exports],
        }

    def save_project(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        pid = validate_project_id(project_id)
        pdir = _safe_project_dir(pid, self._base_dir)
        self._ensure_layout(pdir)
        now = time.time()

        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
            if not row:
                raise ProjectError(404, "Project not found")

            doc_path = pdir / "project.json"
            doc = json.loads(doc_path.read_text(encoding="utf-8")) if doc_path.is_file() else {}
            tr_path = pdir / "captions" / "transcript.json"
            tr = json.loads(tr_path.read_text(encoding="utf-8")) if tr_path.is_file() else {"raw_segments": [], "segments": []}

            updatable_keys = (
                "name", "language", "detected_language", "vad_enabled", "word_group_mode",
                "selected_template_id", "caption_style", "user_overrides", "media_edits",
                "aspect_ratio", "captions_visible", "diagnostics", "coverage",
                "validation_warnings", "status", "duration", "width", "height", "fps",
            )
            for k in updatable_keys:
                if k in payload and payload[k] is not None:
                    doc[k] = payload[k]

            if "status" in doc and doc["status"] not in VALID_STATUSES:
                doc["status"] = str(row["status"] or "Saved")
            doc["updated_at"] = now

            segments = tr.get("segments") or []
            raw_segments = tr.get("raw_segments") or []
            if "segments" in payload and payload["segments"] is not None:
                segments = list(payload["segments"])
            if "raw_segments" in payload and payload["raw_segments"] is not None:
                raw_segments = list(payload["raw_segments"])
            elif "segments" in payload and not raw_segments:
                raw_segments = list(segments)

            _atomic_write_json(doc_path, doc)
            _atomic_write_json(tr_path, {"raw_segments": raw_segments, "segments": segments, "updated_at": now})
            _atomic_write_text(pdir / "captions" / "subtitles.srt", to_srt(segments) if segments else "")

            src = Path(row["source_path"]) if row["source_path"] else None
            file_size = (src.stat().st_size if (src and src.is_file()) else 0) + _dir_size_bytes(pdir)
            next_name = str(doc.get("name") or row["name"]).strip()[:120] or str(row["name"])
            conn.execute(
                """
                UPDATE projects
                SET name = ?, language = ?, status = ?, caption_count = ?,
                    duration = ?, width = ?, height = ?, fps = ?,
                    file_size_bytes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    next_name,
                    str(doc.get("language") or row["language"]),
                    str(doc.get("status") or row["status"]),
                    len(segments),
                    float(doc.get("duration") if doc.get("duration") is not None else row["duration"]),
                    int(doc.get("width") if doc.get("width") is not None else row["width"]),
                    int(doc.get("height") if doc.get("height") is not None else row["height"]),
                    float(doc.get("fps") if doc.get("fps") is not None else row["fps"]),
                    file_size,
                    now,
                    pid,
                ),
            )
        return self.get_project(pid)

    def rename_project(self, project_id: str, name: str) -> dict[str, Any]:
        cleaned = str(name or "").strip()[:120]
        if not cleaned:
            raise ProjectError(400, "Project name cannot be empty")
        return self.save_project(project_id, {"name": cleaned})

    def duplicate_project(self, project_id: str) -> dict[str, Any]:
        pid = validate_project_id(project_id)
        src_proj = self.get_project(pid)
        src_dir = _safe_project_dir(pid, self._base_dir)
        src_media = Path(src_proj["source_path"]) if src_proj.get("source_path") else None

        copy_payload = {
            **src_proj,
            "name": f"{src_proj['name']} (Copy)",
            "status": "Saved",
        }
        new_proj = self.create_project(copy_payload, source_path=src_media if (src_media and src_media.is_file()) else None)
        new_dir = _safe_project_dir(new_proj["id"], self._base_dir)
        old_thumb = src_dir / "thumbnails" / "thumbnail.jpg"
        new_thumb = new_dir / "thumbnails" / "thumbnail.jpg"
        if old_thumb.is_file() and not new_thumb.is_file():
            shutil.copy2(old_thumb, new_thumb)
        return self.get_project(new_proj["id"])

    def delete_project(self, project_id: str) -> dict[str, Any]:
        pid = validate_project_id(project_id)
        pdir = _safe_project_dir(pid, self._base_dir)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()
            if not row:
                raise ProjectError(404, "Project not found")
            conn.execute("DELETE FROM projects WHERE id = ?", (pid,))
        if pdir.exists():
            shutil.rmtree(pdir, ignore_errors=True)
        return {"deleted": True, "id": pid}

    def replace_with_srt(self, project_id: str, segments: list[dict[str, Any]], srt_text: str) -> dict[str, Any]:
        pid = validate_project_id(project_id)
        pdir = _safe_project_dir(pid, self._base_dir)
        self._ensure_layout(pdir)
        tr_path = pdir / "captions" / "transcript.json"
        if tr_path.is_file():
            shutil.copy2(tr_path, pdir / "captions" / "transcript.backup.json")
        _atomic_write_text(pdir / "captions" / "subtitles.srt", srt_text)
        return self.save_project(pid, {"segments": segments, "raw_segments": segments, "status": "Editing"})

    def get_srt_path(self, project_id: str) -> Path:
        pid = validate_project_id(project_id)
        pdir = _safe_project_dir(pid, self._base_dir)
        srt_path = pdir / "captions" / "subtitles.srt"
        if not srt_path.is_file():
            proj = self.get_project(pid)
            _atomic_write_text(srt_path, to_srt(proj.get("segments") or []))
        return srt_path

    def get_or_generate_thumbnail(self, project_id: str, force: bool = False) -> Path:
        pid = validate_project_id(project_id)
        pdir = _safe_project_dir(pid, self._base_dir)
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT source_path, duration, thumbnail_path FROM projects WHERE id = ?", (pid,)).fetchone()
            if not row:
                raise ProjectError(404, "Project not found")
        thumb_path = pdir / "thumbnails" / "thumbnail.jpg"
        if thumb_path.is_file() and not force:
            return thumb_path
        src = Path(row["source_path"]) if row["source_path"] else None
        if not src or not src.is_file():
            raise ProjectError(404, "Source video missing; cannot generate thumbnail")
        ok = generate_thumbnail(src, thumb_path, at_sec=min(1.0, max(0.0, float(row["duration"] or 0.0) * 0.1)))
        if not ok:
            raise ProjectError(500, "Thumbnail generation failed")
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE projects SET thumbnail_path = ? WHERE id = ?", (str(thumb_path), pid))
        return thumb_path

    def record_export(self, project_id: str, entry: dict[str, Any]) -> dict[str, Any]:
        pid = validate_project_id(project_id)
        now = time.time()
        eid = uuid.uuid4().hex[:12]
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM projects WHERE id = ?", (pid,)).fetchone()
            if not row:
                raise ProjectError(404, "Project not found")
            conn.execute(
                """
                INSERT INTO project_exports (
                    id, project_id, filename, download_url, resolution, fps, container, size_bytes, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eid,
                    pid,
                    str(entry.get("filename") or ""),
                    str(entry.get("download_url") or ""),
                    str(entry.get("resolution") or "original"),
                    str(entry.get("fps") or "original"),
                    str(entry.get("container") or "mp4"),
                    int(entry.get("size_bytes") or 0),
                    str(entry.get("status") or "Completed"),
                    now,
                ),
            )
            conn.execute("UPDATE projects SET status = 'Exported', updated_at = ? WHERE id = ?", (now, pid))
        return {"id": eid, "project_id": pid, "created_at": now, **entry}

    def list_exports(self, project_id: str) -> list[dict[str, Any]]:
        pid = validate_project_id(project_id)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM project_exports WHERE project_id = ? ORDER BY created_at DESC",
                (pid,),
            ).fetchall()
        return [dict(r) for r in rows]


project_store = ProjectStore()
