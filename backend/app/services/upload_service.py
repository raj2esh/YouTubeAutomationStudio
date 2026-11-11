"""The resumable upload engine: a database-backed state machine that processes ONE claimed job.

Guarantees: only approved jobs run (approval + fingerprint re-verified first); source file existence + SHA-256 verified; chunked
streaming with throttled progress writes; the resumable session URL is stored encrypted so the upload survives restarts;
after an uncertain outcome we reconcile (known video ID -> session status -> search recent uploads) before ever starting a second upload."""
from __future__ import annotations

import json
import logging
import time
from datetime import timedelta
from pathlib import Path
from typing import Callable

from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import SessionLocal, utcnow
from ..errors import AppError
from ..models import Approval, JobStatus, Schedule, UploadJob, Video, VideoMetadata, VideoStatus
from ..utils.file_utils import sha256_file
from ..utils.retry import backoff_seconds
from . import activity_service, approval_service, oauth_service, scheduling_service, settings_service as ss
from .youtube_service import AuthExpired, Classified, SessionExpired, YouTubeGateway, build_insert_body, classify, next_quota_reset

log = logging.getLogger("studio.upload")
GatewayFactory = Callable[[Session], YouTubeGateway]


class JobStop(Exception):
    """Cooperative stop (cancel/pause) at a chunk boundary."""
    def __init__(self, kind: str) -> None:
        self.kind = kind


def default_gateway_factory(db: Session) -> YouTubeGateway:
    from .youtube_service import RealGateway
    return RealGateway(oauth_service.get_credentials(db))


def _description(m: VideoMetadata) -> str:
    desc = m.description
    missing = [h for h in m.hashtags_json if h.lower() not in desc.lower()]
    return (desc + ("\n\n" + " ".join(missing) if missing else "")).strip()


def _set(job: UploadJob, **kw) -> None:
    for k, v in kw.items(): setattr(job, k, v)


def run_job(job_id: str, gateway_factory: GatewayFactory = default_gateway_factory, sleep: Callable[[float], None] = time.sleep) -> str:
    """Runs a job that has ALREADY been claimed (status UPLOADING). Returns the resulting job status."""
    db = SessionLocal()
    try:
        job = db.get(UploadJob, job_id)
        if job is None or job.status != JobStatus.UPLOADING.value: return job.status if job else "MISSING"
        video = db.get(Video, job.video_id)
        video.status = VideoStatus.UPLOADING.value; db.commit()
        activity_service.record(db, "upload.started", f"Upload started (attempt {job.attempt_count}) for {video.original_filename}", video_id=video.id, job_id=job.id)
        try:
            _execute(db, job, video, gateway_factory)
        except JobStop as stop:
            _handle_stop(db, job, video, stop.kind)
        except Exception as exc:  # noqa: BLE001
            _handle_failure(db, job, video, exc)
        db.refresh(job)
        return job.status
    finally:
        db.close()


def _execute(db: Session, job: UploadJob, video: Video, gateway_factory: GatewayFactory) -> None:
    s = get_settings()
    chunk = max(256 * 1024, (int(ss.get_setting(db, "chunk_size_mb")) * 1024 * 1024 // (256 * 1024)) * 256 * 1024)       # multiple of 256 KiB
    ap, meta = approval_service.verify_for_upload(db, job)           # 1. approval + fingerprint, before any byte is sent
    path = Path(video.file_path)
    if not path.is_file(): raise FileNotFoundError(str(path))        # 2. source exists
    if path.stat().st_size != video.file_size or sha256_file(path) != video.sha256_hash:      # 3. source is byte-identical to what was approved
        raise AppError("The source video changed on disk after import.", "media", "source_changed", 409, False, "Re-import the video and approve it again.", video.id, job.id)
    if job.publish_at is not None:
        try: scheduling_service.require_future(job.publish_at)
        except AppError:
            raise AppError("The scheduled publish time has passed. The video was NOT uploaded or published.", "metadata", "schedule_in_past", 409, False, "Choose a new time and approve again.", video.id, job.id)
    gw = gateway_factory(db)
    body = build_insert_body(meta.title, _description(meta), meta.tags_json, meta.category_id, meta.language, job.privacy_status, job.publish_at, meta.made_for_kids, meta.contains_synthetic_media)

    if not job.youtube_video_id:
        self_video_id = _upload_media(db, job, video, gw, path, body, chunk, meta)
        _set(job, youtube_video_id=self_video_id, upload_finished=True, bytes_uploaded=job.total_bytes, progress_percent=100.0, resumable_session_reference=None)
        db.commit()
        activity_service.record(db, "upload.transferred", f"Upload finished; YouTube video ID {self_video_id}", video_id=video.id, job_id=job.id, details={"youtube_video_id": self_video_id})
    _finish(db, job, video, gw, meta, ap)


def _upload_media(db: Session, job: UploadJob, video: Video, gw: YouTubeGateway, path: Path, body: dict, chunk: int, meta: VideoMetadata) -> str:
    cipher = ss.get_cipher(False)
    handle = None
    if job.resumable_session_reference:                                  # restart / retry: try to resume the existing session
        try:
            handle = gw.resume_insert(path, body, chunk, cipher.decrypt(job.resumable_session_reference))
            activity_service.record(db, "upload.resumed", "Resumed interrupted upload", video_id=video.id, job_id=job.id)
        except SessionExpired:
            _set(job, resumable_session_reference=None); db.commit()
            activity_service.record(db, "upload.session_expired", "Upload session expired; checking whether YouTube already has the video", video_id=video.id, job_id=job.id)
    if handle is None and (job.attempt_count > 1 or job.bytes_uploaded > 0):
        # Previous outcome may be uncertain (e.g. crash after the final chunk): reconcile BEFORE starting another upload.
        found = gw.find_recent_upload(meta.title, job.started_at or utcnow())
        if found:
            activity_service.record(db, "upload.reconciled", f"Found existing YouTube upload {found}; not uploading again", video_id=video.id, job_id=job.id, details={"youtube_video_id": found})
            return found
        _set(job, bytes_uploaded=0, progress_percent=0.0); db.commit()
    if handle is None: handle = gw.begin_insert(path, body, chunk)
    flushed, stored_ref = 0.0, bool(job.resumable_session_reference)
    while True:
        sent, response = handle.next_chunk()
        if handle.resumable_uri and not stored_ref:
            job.resumable_session_reference = cipher.encrypt(handle.resumable_uri); stored_ref = True; db.commit()   # persist session so a restart can resume
        job.bytes_uploaded, job.progress_percent = sent, round(100.0 * sent / max(1, job.total_bytes), 2)
        if response is not None:
            vid = response.get("id")
            if not vid: raise AppError("YouTube returned no video ID.", "api", "no_video_id", 502, True)
            return vid
        now = time.monotonic()
        db.refresh(job, attribute_names=["cancel_requested", "pause_requested"])
        if job.cancel_requested: raise JobStop("cancel")
        if job.pause_requested: raise JobStop("pause")
        if now - flushed >= get_settings().progress_flush_seconds:       # avoid hammering SQLite
            db.commit(); flushed = now
        else:
            db.flush()


def _finish(db: Session, job: UploadJob, video: Video, gw: YouTubeGateway, meta: VideoMetadata, ap: Approval) -> None:
    job.status = JobStatus.VERIFYING.value; db.commit()
    yt_id = job.youtube_video_id
    if meta.thumbnail_path and job.thumbnail_status != "OK":            # thumbnail failure never discards the uploaded video
        try:
            gw.set_thumbnail(yt_id, Path(meta.thumbnail_path)); job.thumbnail_status, job.thumbnail_error = "OK", None
        except Exception as e:  # noqa: BLE001
            c = classify(e)
            job.thumbnail_status, job.thumbnail_error = "FAILED", f"{c.message}"
            activity_service.record(db, "thumbnail.failed", "Thumbnail upload failed; the video itself was uploaded", video_id=video.id, job_id=job.id, details={"code": c.code}, commit=False)
    elif not meta.thumbnail_path:
        job.thumbnail_status = "SKIPPED"
    db.commit()
    info = None
    try:
        info = gw.get_video(yt_id)
    except Exception as e:  # noqa: BLE001
        activity_service.record(db, "upload.verify_deferred", "Could not verify the upload with YouTube yet", video_id=video.id, job_id=job.id, details={"code": classify(e).code})
    now_status = VideoStatus.UPLOADED.value
    if info is not None:
        st = info.get("status", {})
        job.youtube_status_json = json.dumps({"uploadStatus": st.get("uploadStatus"), "privacyStatus": st.get("privacyStatus"), "publishAt": st.get("publishAt"),
                                              "failureReason": st.get("failureReason"), "rejectionReason": st.get("rejectionReason")})
        if st.get("uploadStatus") in ("failed", "rejected"):
            reason = st.get("failureReason") or st.get("rejectionReason") or "unknown"
            raise AppError(f"YouTube did not accept the video ({reason}).", "media", f"youtube_{st.get('uploadStatus')}", 422, False, "Check the video file and YouTube Studio for details.", video.id, job.id)
        if st.get("publishAt"): now_status = VideoStatus.SCHEDULED.value
        elif st.get("privacyStatus") == "public": now_status = VideoStatus.PUBLISHED.value
    elif job.publish_at: now_status = VideoStatus.SCHEDULED.value      # YouTube accepted the insert with publishAt; verification pending
    video.status = now_status
    job.status, job.completed_at, job.last_error, job.error_code = JobStatus.COMPLETED.value, utcnow(), None, None
    for sch in db.query(Schedule).filter(Schedule.video_id == video.id, Schedule.status == "PENDING"): sch.status = "UPLOADED"
    activity_service.record(db, "upload.completed", f"{video.original_filename} → https://www.youtube.com/watch?v={yt_id} ({now_status})", video_id=video.id, job_id=job.id,
                            details={"youtube_video_id": yt_id, "state": now_status, "verified": info is not None}, commit=False)
    db.commit()


def _handle_stop(db: Session, job: UploadJob, video: Video, kind: str) -> None:
    if kind == "cancel":
        _set(job, status=JobStatus.CANCELLED.value, completed_at=utcnow(), cancel_requested=False, resumable_session_reference=None, last_error="Cancelled by the user.")
        video.status = VideoStatus.CANCELLED.value
        activity_service.record(db, "upload.cancelled", "Upload cancelled", video_id=video.id, job_id=job.id, commit=False)
    else:
        _set(job, status=JobStatus.PAUSED.value, pause_requested=False)
        video.status = VideoStatus.QUEUED.value
        activity_service.record(db, "upload.paused", "Upload paused (progress kept)", video_id=video.id, job_id=job.id, commit=False)
    db.commit()


def _handle_failure(db: Session, job: UploadJob, video: Video, exc: BaseException) -> None:
    db.rollback()
    job = db.get(UploadJob, job.id); video = db.get(Video, video.id)
    c: Classified = classify(exc)
    if c.code in ("unexpected_error",): log.exception("Upload job %s crashed", job.id)
    else: log.warning("Upload job %s failed: %s (%s)", job.id, c.code, type(exc).__name__)
    s = get_settings()
    _set(job, last_error=c.message, error_code=c.code, error_category=c.category, retryable=c.retryable, suggested_action=c.action)
    details = {"code": c.code, "category": c.category, "attempt": job.attempt_count}

    if c.category == "auth" and c.code == "auth_expired":
        oauth_service.mark_status(db, "EXPIRED")                  # queue stays paused until the user reconnects
        _set(job, status=JobStatus.QUEUED.value, attempt_count=max(0, job.attempt_count - 1)); video.status = VideoStatus.QUEUED.value
    elif c.category == "quota":
        ss.set_setting(db, "quota_blocked_until", next_quota_reset().isoformat(), commit=False)
        _set(job, status=JobStatus.QUEUED.value, attempt_count=max(0, job.attempt_count - 1)); video.status = VideoStatus.QUEUED.value
    elif c.code == "session_expired":
        _set(job, resumable_session_reference=None)
        if job.attempt_count >= job.max_attempts: _fail(job, video)
        else: _retry_wait(job, video, db)
    elif c.retryable:
        if job.attempt_count >= job.max_attempts: _fail(job, video, "Retries exhausted. " + c.message)
        else: _retry_wait(job, video, db)
    else:
        _fail(job, video)
    activity_service.record(db, "upload.error", c.message, video_id=video.id, job_id=job.id, details=details, commit=False)
    db.commit()


def _retry_wait(job: UploadJob, video: Video, db: Session) -> None:
    s = get_settings()
    delay = backoff_seconds(job.attempt_count, s.retry_base_seconds, s.retry_max_seconds)
    _set(job, status=JobStatus.RETRY_WAIT.value, next_retry_at=utcnow() + timedelta(seconds=delay)); video.status = VideoStatus.QUEUED.value


def _fail(job: UploadJob, video: Video, msg: str | None = None) -> None:
    _set(job, status=JobStatus.FAILED.value, completed_at=utcnow())
    if msg: job.last_error = msg
    video.status = VideoStatus.FAILED.value
