"""Startup recovery: jobs that were mid-upload when the process stopped go back to the queue (their encrypted resumable session is kept)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import JobStatus, UploadJob, Video, VideoStatus
from . import activity_service


def recover(db: Session) -> int:
    n = 0
    for job in db.scalars(select(UploadJob).where(UploadJob.status.in_((JobStatus.UPLOADING.value, JobStatus.VERIFYING.value)))):
        job.status, job.worker_token = JobStatus.QUEUED.value, None
        v = db.get(Video, job.video_id)
        if v: v.status = VideoStatus.QUEUED.value
        activity_service.record(db, "upload.recovered", "Upload was interrupted by an application restart and was re-queued; it will resume where possible.", video_id=job.video_id, job_id=job.id,
                                details={"bytes_uploaded": job.bytes_uploaded, "has_session": bool(job.resumable_session_reference), "youtube_video_id": job.youtube_video_id}, commit=False)
        n += 1
    db.commit()
    return n
