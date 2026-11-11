"""Database-backed job queue: enqueue, reorder, pause/resume, cancel, retry, and atomic claiming."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..database import utcnow
from ..errors import conflict, not_found
from ..models import ACTIVE_JOB_STATES, Approval, JobStatus, UploadJob, Video, VideoStatus
from . import activity_service, settings_service as ss


def enqueue(db: Session, video: Video, approval: Approval, *, commit: bool = True) -> UploadJob:
    if db.scalars(select(UploadJob).where(UploadJob.video_id == video.id, UploadJob.status.in_(ACTIVE_JOB_STATES))).first():
        raise conflict("This video already has an active upload job.", video_id=video.id)
    prio = (db.scalar(select(func.max(UploadJob.priority))) or 0) + 10
    privacy, publish_at = approval.approved_privacy_status, approval.scheduled_publish_at
    if publish_at is not None: privacy = "private"           # YouTube requires private + publishAt
    job = UploadJob(video_id=video.id, approval_id=approval.id, priority=prio, max_attempts=int(ss.get_setting(db, "max_attempts")), total_bytes=video.file_size,
                    privacy_status=privacy, publish_at=publish_at)
    db.add(job); video.status = VideoStatus.QUEUED.value; db.flush()
    activity_service.record(db, "upload.queued", f"Queued upload for {video.original_filename}", video_id=video.id, job_id=job.id, commit=False)
    if commit: db.commit()
    return job


def get_job(db: Session, job_id: str) -> UploadJob:
    j = db.get(UploadJob, job_id)
    if j is None: raise not_found("Upload job")
    return j


def list_queue(db: Session, include_finished: bool = False, limit: int = 100) -> list[UploadJob]:
    q = select(UploadJob).order_by(UploadJob.priority, UploadJob.created_at).limit(limit)
    if not include_finished: q = q.where(UploadJob.status.in_(ACTIVE_JOB_STATES + (JobStatus.FAILED.value,)))
    return list(db.scalars(q))


def reorder(db: Session, ordered_job_ids: list[str]) -> None:
    jobs = {j.id: j for j in db.scalars(select(UploadJob).where(UploadJob.id.in_(ordered_job_ids)))}
    for i, jid in enumerate(ordered_job_ids):
        if jid in jobs and jobs[jid].status in (JobStatus.QUEUED.value, JobStatus.RETRY_WAIT.value, JobStatus.PAUSED.value): jobs[jid].priority = (i + 1) * 10
    db.commit()


def set_queue_paused(db: Session, paused: bool) -> None:
    ss.set_setting(db, "queue_paused", paused)
    activity_service.record(db, "queue.paused" if paused else "queue.resumed", "Upload queue " + ("paused" if paused else "resumed"))


def cancel(db: Session, job: UploadJob) -> UploadJob:
    if job.status in (JobStatus.COMPLETED.value, JobStatus.CANCELLED.value): raise conflict("This job has already finished.", job_id=job.id)
    video = db.get(Video, job.video_id)
    if job.status in (JobStatus.UPLOADING.value, JobStatus.VERIFYING.value):
        job.cancel_requested = True                       # the worker stops at the next chunk boundary
    else:
        job.status, job.completed_at = JobStatus.CANCELLED.value, utcnow()
        if video and video.status in (VideoStatus.QUEUED.value, VideoStatus.UPLOADING.value, VideoStatus.APPROVED.value, VideoStatus.FAILED.value): video.status = VideoStatus.CANCELLED.value
    activity_service.record(db, "upload.cancel_requested", "Upload cancellation requested", video_id=job.video_id, job_id=job.id, commit=False)
    db.commit()
    return job


def pause(db: Session, job: UploadJob) -> UploadJob:
    if job.status == JobStatus.QUEUED.value or job.status == JobStatus.RETRY_WAIT.value: job.status = JobStatus.PAUSED.value
    elif job.status == JobStatus.UPLOADING.value: job.pause_requested = True
    else: raise conflict("Only queued or uploading jobs can be paused.", job_id=job.id)
    db.commit(); return job


def resume(db: Session, job: UploadJob) -> UploadJob:
    if job.status != JobStatus.PAUSED.value: raise conflict("This job is not paused.", job_id=job.id)
    job.status, job.pause_requested, job.next_retry_at = JobStatus.QUEUED.value, False, None
    db.commit(); return job


def retry(db: Session, job: UploadJob) -> UploadJob:
    """Explicit retry for a permanently failed job. Keeps the resumable session + any known YouTube video ID so the worker
    reconciles rather than blindly starting a second upload."""
    if job.status != JobStatus.FAILED.value: raise conflict("Only failed jobs can be retried.", job_id=job.id)
    from .approval_service import verify_for_upload
    verify_for_upload(db, job)                              # raises if approval is no longer valid
    job.status, job.attempt_count, job.next_retry_at, job.last_error, job.error_code, job.cancel_requested = JobStatus.QUEUED.value, 0, None, None, None, False
    video = db.get(Video, job.video_id)
    if video: video.status = VideoStatus.QUEUED.value
    activity_service.record(db, "upload.retry", "Retry requested", video_id=job.video_id, job_id=job.id, commit=False)
    db.commit(); return job


def claim_next(db: Session, concurrency: int) -> UploadJob | None:
    """Atomically move ONE eligible job to UPLOADING. Safe if several workers race: only the UPDATE that matches wins."""
    if ss.get_setting(db, "queue_paused"): return None
    from . import oauth_service
    if not oauth_service.is_connected(db): return None                 # uploading unlocks only after a successful YouTube connection
    blocked = ss.get_setting(db, "quota_blocked_until", default="")
    if blocked and datetime.fromisoformat(blocked) > utcnow(): return None
    running = db.scalar(select(func.count()).select_from(UploadJob).where(UploadJob.status.in_((JobStatus.UPLOADING.value, JobStatus.VERIFYING.value)))) or 0
    if running >= concurrency: return None
    busy_videos = select(UploadJob.video_id).where(UploadJob.status.in_((JobStatus.UPLOADING.value, JobStatus.VERIFYING.value)))
    now = utcnow()
    cand = db.scalars(select(UploadJob).where(
        ((UploadJob.status == JobStatus.QUEUED.value)) | ((UploadJob.status == JobStatus.RETRY_WAIT.value) & (UploadJob.next_retry_at <= now)),
        UploadJob.video_id.not_in(busy_videos)).order_by(UploadJob.priority, UploadJob.created_at).limit(5)).all()
    for j in cand:
        token = secrets.token_hex(8)
        res = db.execute(update(UploadJob).where(UploadJob.id == j.id, UploadJob.status == j.status).values(status=JobStatus.UPLOADING.value, worker_token=token, started_at=j.started_at or now, attempt_count=UploadJob.attempt_count + 1))
        db.commit()
        if res.rowcount == 1:
            db.refresh(j); return j
    return None
