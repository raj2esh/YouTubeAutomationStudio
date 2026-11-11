from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import AppError, conflict, not_found, validation
from ..models import ACTIVE_JOB_STATES, UploadJob, Video, VideoStatus
from ..utils.file_utils import ALLOWED_VIDEO_EXTENSIONS, require_within, safe_filename, sha256_file
from . import activity_service, classification_service, inspection_service, thumbnail_service

log = logging.getLogger("studio.video")
MIME = {".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska", ".webm": "video/webm", ".avi": "video/x-msvideo"}


@dataclass
class ImportOutcome:
    filename: str
    status: str                      # imported | duplicate | rejected
    video: Video | None = None
    duplicate_of: str | None = None
    error: str | None = None


def import_file(db: Session, path: Path, *, original_name: str | None = None, move: bool = False, allow_duplicate: bool = False) -> ImportOutcome:
    """Validate by extension AND by real media content, hash, de-duplicate, copy into the library, classify, thumbnail.
    The original file is never modified (and never deleted unless `move` is set for a temporary upload file)."""
    s = get_settings(); name = original_name or path.name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        return ImportOutcome(name, "rejected", error=f"'{ext or 'no extension'}' is not supported. Use MP4, MOV, MKV, WebM or AVI.")
    if not path.is_file():
        return ImportOutcome(name, "rejected", error="The file could not be found.")
    size = path.stat().st_size
    if size == 0 or size > s.max_import_bytes:
        return ImportOutcome(name, "rejected", error="The file is empty or larger than the configured import limit.")
    try:
        info = inspection_service.inspect(path)
    except AppError as e:
        return ImportOutcome(name, "rejected", error=e.message)
    if not info.has_video:
        return ImportOutcome(name, "rejected", error="This file contains no video stream.")
    digest = sha256_file(path)
    existing = db.scalars(select(Video).where(Video.sha256_hash == digest).order_by(Video.copy_number)).all()
    if existing and not allow_duplicate:
        return ImportOutcome(name, "duplicate", duplicate_of=existing[0].id, video=existing[0])
    if shutil.disk_usage(s.library_dir).free < size + 512 * 1024 ** 2:
        return ImportOutcome(name, "rejected", error="Not enough free disk space to import this file.")

    video = Video(original_filename=safe_filename(name), stored_filename="", file_path="", file_size=size, sha256_hash=digest, mime_type=MIME.get(ext),
                  status=VideoStatus.INSPECTING.value, copy_number=(len(existing) + 1))
    db.add(video); db.flush()
    stored = f"{video.id}_{safe_filename(name)}"
    dest = s.library_dir / stored
    (shutil.move if move else shutil.copyfile)(str(path), str(dest))
    cls = classification_service.classify(info.duration_seconds, info.width, info.height, info.has_video)
    video.stored_filename, video.file_path = stored, str(dest)
    video.duration_seconds, video.width, video.height, video.aspect_ratio, video.frame_rate = info.duration_seconds, info.width, info.height, info.aspect_ratio, info.frame_rate
    video.video_codec, video.audio_codec, video.has_audio, video.resolution = info.video_codec, info.audio_codec, info.has_audio, info.resolution
    video.classification, video.classification_confidence, video.classification_reason = cls.classification.value, cls.confidence, cls.reason
    try:
        out = thumbnail_service.extract_frame(dest, s.thumbnails_dir / f"{video.id}-auto.jpg", thumbnail_service.default_frame_time(info.duration_seconds))
        video.thumbnail_path = str(out)
    except AppError:
        log.warning("thumbnail extraction failed for %s", video.id)
    video.status = VideoStatus.READY_FOR_METADATA.value
    activity_service.record(db, "video.imported", f"Imported {video.original_filename}", video_id=video.id, details={"classification": video.classification, "size": size}, commit=False)
    db.commit()
    return ImportOutcome(name, "imported", video=video)


def import_directory(db: Session, directory: Path, *, recursive: bool = False, roots: list[Path]) -> list[ImportOutcome]:
    d = require_within(directory, roots)
    if not d.is_dir(): raise validation("That directory does not exist.")
    files = sorted((d.rglob("*") if recursive else d.glob("*")))
    return [import_file(db, f) for f in files if f.is_file() and f.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS]


def get_video(db: Session, video_id: str) -> Video:
    v = db.get(Video, video_id)
    if v is None: raise not_found("Video")
    return v


def list_videos(db: Session, *, q: str | None = None, status: str | None = None, classification: str | None = None,
                sort: str = "created_desc", page: int = 1, page_size: int = 24) -> tuple[list[Video], int]:
    stmt = select(Video)
    if q: stmt = stmt.where(or_(Video.original_filename.ilike(f"%{q}%"), Video.topic.ilike(f"%{q}%")))
    if status: stmt = stmt.where(Video.status == status)
    if classification: stmt = stmt.where(Video.classification == classification)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = {"created_desc": Video.created_at.desc(), "created_asc": Video.created_at.asc(), "name": Video.original_filename.asc(),
             "duration_desc": Video.duration_seconds.desc(), "size_desc": Video.file_size.desc()}.get(sort, Video.created_at.desc())
    items = db.scalars(stmt.order_by(order).limit(page_size).offset((page - 1) * page_size)).all()
    return list(items), total


def delete_video(db: Session, video_id: str, *, delete_files: bool = False) -> None:
    """Removes the database record. The library copy is only deleted on explicit request; the user's original is never touched."""
    v = get_video(db, video_id)
    busy = db.scalar(select(func.count()).select_from(UploadJob).where(UploadJob.video_id == v.id, UploadJob.status.in_(ACTIVE_JOB_STATES)))
    if busy: raise conflict("This video has an active upload job. Cancel it first.", video_id=v.id)
    paths = [v.file_path, v.thumbnail_path]
    name = v.original_filename
    db.delete(v); db.commit()
    if delete_files:
        s = get_settings()
        for p in paths:
            if p and Path(p).exists() and any(str(Path(p).resolve()).startswith(str(r.resolve())) for r in (s.library_dir, s.thumbnails_dir)):
                Path(p).unlink(missing_ok=True)
    activity_service.record(db, "video.deleted", f"Removed {name} from the library", details={"files_deleted": delete_files})
