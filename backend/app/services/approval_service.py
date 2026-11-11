"""Human approval, bound to an exact metadata version via a fingerprint. Nothing reaches the upload worker without a valid approval."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..errors import AppError, conflict, validation
from ..models import ACTIVE_JOB_STATES, Approval, JobStatus, UploadJob, Video, VideoMetadata, VideoStatus
from . import activity_service, scheduling_service, settings_service as ss

PRIVACIES = ("private", "unlisted", "public")
INVALIDATABLE = (VideoStatus.APPROVED.value, VideoStatus.QUEUED.value, VideoStatus.PENDING_APPROVAL.value)


def fingerprint(video_id: str, m: VideoMetadata, privacy: str, publish_at: datetime | None) -> str:
    from .metadata_service import thumbnail_hash
    payload = {"video": video_id, "title": m.title, "description": m.description, "tags": m.tags_json, "hashtags": m.hashtags_json, "category": m.category_id,
               "language": m.language, "kids": m.made_for_kids, "synthetic": m.contains_synthetic_media, "thumb": thumbnail_hash(m),
               "privacy": privacy, "publish_at": publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if publish_at else None}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def active_approval(db: Session, video_id: str) -> Approval | None:
    return db.scalars(select(Approval).where(Approval.video_id == video_id, Approval.active.is_(True), Approval.approved.is_(True)).order_by(Approval.approved_at.desc())).first()


def review_snapshot(db: Session, video: Video, privacy: str = "private", publish_at: datetime | None = None) -> dict:
    """What the reviewer is shown, plus the fingerprint they must echo back when approving."""
    from .metadata_service import latest, validate_metadata
    m = latest(db, video.id)
    if m is None: raise validation("Generate or write metadata before requesting approval.", video_id=video.id)
    return {"metadata_version": m.version, "fingerprint": fingerprint(video.id, m, privacy, publish_at), "problems": validate_metadata(m)}


def approve(db: Session, video: Video, *, metadata_version: int, expected_fingerprint: str, privacy: str, publish_at: datetime | None, notes: str | None, confirmed: bool) -> tuple[Approval, UploadJob | None]:
    from .metadata_service import latest, validate_metadata
    from . import queue_service
    if not confirmed:
        raise validation("Approval must be confirmed explicitly.", video_id=video.id)
    if video.status not in (VideoStatus.METADATA_READY.value, VideoStatus.PENDING_APPROVAL.value, VideoStatus.REJECTED.value, VideoStatus.CANCELLED.value, VideoStatus.FAILED.value):
        raise conflict(f"A video in state {video.status} cannot be approved.", video_id=video.id)
    if privacy not in PRIVACIES: raise validation("Privacy must be private, unlisted or public.")
    m = latest(db, video.id)
    if m is None: raise validation("This video has no metadata yet.", video_id=video.id)
    if m.version != metadata_version:
        raise conflict("The metadata changed after you reviewed it. Review the latest version and approve again.", video_id=video.id)
    problems = validate_metadata(m)
    if problems:
        raise AppError("Your video metadata is invalid. Review the highlighted fields.", "metadata", "invalid_metadata", 422, suggested_action="Fix the highlighted fields.", video_id=video.id, details={"fields": problems})
    if publish_at is not None:
        if privacy != "public":
            raise validation("Scheduled publishing makes the video public at the chosen time; select 'public' to schedule.")
        scheduling_service.require_future(publish_at)
    if fingerprint(video.id, m, privacy, publish_at) != expected_fingerprint:
        raise conflict("What you approved no longer matches the current metadata or publishing settings. Review it again.", video_id=video.id)
    for old in db.scalars(select(Approval).where(Approval.video_id == video.id, Approval.active.is_(True))):
        old.active = False; old.invalidated_reason = old.invalidated_reason or "Superseded by a newer decision."
    ap = Approval(video_id=video.id, metadata_version=m.version, approved=True, approved_privacy_status=privacy, scheduled_publish_at=publish_at,
                  approval_notes=notes, approval_fingerprint=expected_fingerprint)
    db.add(ap); video.status = VideoStatus.APPROVED.value
    if publish_at is not None:
        scheduling_service.upsert_schedule(db, video.id, publish_at, ss.get_setting(db, "timezone"), "public")
    activity_service.record(db, "approval.approved", f"Approved '{m.title}' (v{m.version}, {privacy}{', scheduled' if publish_at else ''})", video_id=video.id,
                            details={"metadata_version": m.version, "privacy": privacy, "publish_at": publish_at.isoformat() if publish_at else None}, commit=False)
    db.flush()
    job = None
    if ss.get_setting(db, "auto_upload_after_approval"):
        job = queue_service.enqueue(db, video, ap, commit=False)
    db.commit()
    return ap, job


def reject(db: Session, video: Video, notes: str | None) -> Approval:
    from .metadata_service import latest
    m = latest(db, video.id)
    if video.status in (VideoStatus.UPLOADING.value, VideoStatus.QUEUED.value, VideoStatus.APPROVED.value):
        raise conflict("Cancel the approval before rejecting.", video_id=video.id)
    ap = Approval(video_id=video.id, metadata_version=m.version if m else 0, approved=False, active=False, approval_notes=notes, approval_fingerprint="")
    db.add(ap); video.status = VideoStatus.REJECTED.value
    activity_service.record(db, "approval.rejected", f"Rejected {video.original_filename}", video_id=video.id, details={"notes": notes}, commit=False)
    db.commit()
    return ap


def _cancel_pending_jobs(db: Session, video_id: str, reason: str) -> int:
    n = 0
    for j in db.scalars(select(UploadJob).where(UploadJob.video_id == video_id, UploadJob.status.in_((JobStatus.QUEUED.value, JobStatus.RETRY_WAIT.value, JobStatus.PAUSED.value)))):
        j.status, j.last_error, j.completed_at = JobStatus.CANCELLED.value, reason, utcnow(); n += 1
    return n


def cancel_approval(db: Session, video: Video, reason: str = "Approval cancelled by the user.") -> None:
    running = db.scalars(select(UploadJob).where(UploadJob.video_id == video.id, UploadJob.status.in_((JobStatus.UPLOADING.value, JobStatus.VERIFYING.value)))).first()
    if running: raise conflict("The upload has already started. Cancel the upload job instead.", video_id=video.id, job_id=running.id)
    ap = active_approval(db, video.id)
    if ap is None and video.status not in (VideoStatus.APPROVED.value, VideoStatus.QUEUED.value): raise conflict("This video has no active approval.", video_id=video.id)
    if ap: ap.active, ap.invalidated_reason = False, reason
    _cancel_pending_jobs(db, video.id, reason); scheduling_service.cancel_schedule(db, video.id)
    video.status = VideoStatus.METADATA_READY.value
    activity_service.record(db, "approval.cancelled", reason, video_id=video.id, commit=False)
    db.commit()


def on_metadata_changed(db: Session, video: Video, reason: str) -> bool:
    """Called whenever a new metadata version is saved. Invalidates approval + cancels not-yet-started jobs. Never silent: it is logged."""
    if video.status == VideoStatus.UPLOADING.value:
        raise conflict("This video is uploading right now; metadata cannot be changed until the upload finishes or is cancelled.", video_id=video.id)
    if video.status not in INVALIDATABLE: return False
    ap = active_approval(db, video.id)
    if ap: ap.active, ap.invalidated_reason = False, reason
    _cancel_pending_jobs(db, video.id, reason); scheduling_service.cancel_schedule(db, video.id)
    video.status = VideoStatus.METADATA_READY.value
    activity_service.record(db, "approval.invalidated", reason, video_id=video.id, commit=False)
    return True


def verify_for_upload(db: Session, job: UploadJob) -> tuple[Approval, VideoMetadata]:
    """Gate in front of the upload worker: re-validates the approval and its fingerprint immediately before any byte is sent."""
    from .metadata_service import latest
    ap = db.get(Approval, job.approval_id) if job.approval_id else None
    bad = lambda msg: AppError(msg, "metadata", "approval_invalid", 409, False, "Review and approve the video again.", job.video_id, job.id)  # noqa: E731
    if ap is None or not ap.approved or not ap.active: raise bad("This video is not approved for upload (the approval was removed or invalidated).")
    m = latest(db, job.video_id)
    if m is None or m.version != ap.metadata_version: raise bad("The metadata changed after approval.")
    if fingerprint(job.video_id, m, ap.approved_privacy_status, ap.scheduled_publish_at) != ap.approval_fingerprint:
        raise bad("The approved metadata, thumbnail or publishing settings no longer match what was approved.")
    return ap, m
