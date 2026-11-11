from __future__ import annotations

import asyncio
import json
from datetime import timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...database import SessionLocal, get_db, utcnow
from ...dependencies import video_out
from ...models import ActivityLog, Classification, JobStatus, Schedule, UploadJob, Video, VideoStatus
from ...services import scheduling_service, settings_service as ss
from .schedule import sched_json
from .uploads import job_json

router = APIRouter(tags=["dashboard"])


def _count(db: Session, *where) -> int:
    return db.scalar(select(func.count()).select_from(Video).where(*where)) or 0


@router.get("/dashboard/stats")
def stats(db: Session = Depends(get_db)) -> dict:
    now = utcnow(); days = 14
    since = now - timedelta(days=days)
    done = db.scalars(select(ActivityLog.created_at).where(ActivityLog.event_type == "upload.completed", ActivityLog.created_at >= since)).all()
    by_day = {(now - timedelta(days=i)).date().isoformat(): 0 for i in range(days - 1, -1, -1)}
    for d in done:
        k = d.date().isoformat()
        if k in by_day: by_day[k] += 1
    jobs = lambda *st: db.scalar(select(func.count()).select_from(UploadJob).where(UploadJob.status.in_(st))) or 0  # noqa: E731
    recent = db.scalars(select(Video).order_by(Video.created_at.desc()).limit(6)).all()
    pending = db.scalars(select(Video).where(Video.status.in_((VideoStatus.METADATA_READY.value, VideoStatus.PENDING_APPROVAL.value))).order_by(Video.updated_at.desc()).limit(5)).all()
    upcoming = [sched_json(db, s) for s in scheduling_service.list_schedules(db, now)[:5]]
    return {
        "totals": {"videos": _count(db), "shorts": _count(db, Video.classification == Classification.SHORT.value),
                   "pending_approval": _count(db, Video.status.in_((VideoStatus.METADATA_READY.value, VideoStatus.PENDING_APPROVAL.value))),
                   "queued": jobs(JobStatus.QUEUED.value, JobStatus.RETRY_WAIT.value, JobStatus.PAUSED.value), "uploading": jobs(JobStatus.UPLOADING.value, JobStatus.VERIFYING.value),
                   "uploaded": _count(db, Video.status.in_((VideoStatus.UPLOADED.value, VideoStatus.PUBLISHED.value, VideoStatus.SCHEDULED.value))),
                   "failed": jobs(JobStatus.FAILED.value), "scheduled": _count(db, Video.status == VideoStatus.SCHEDULED.value)},
        "upload_activity": [{"date": k, "uploads": v} for k, v in by_day.items()],
        "recent_videos": [video_out(db, v).model_dump(mode="json") for v in recent], "pending_approvals": [video_out(db, v).model_dump(mode="json") for v in pending], "upcoming": upcoming,
        "timezone": ss.get_setting(db, "timezone"),
    }


@router.get("/analytics")
def analytics(db: Session = Depends(get_db)) -> dict:
    """Local analytics only (computed from this app's own records). No YouTube view/watch-time data: that needs an additional OAuth scope we do not request."""
    total_jobs = db.scalar(select(func.count()).select_from(UploadJob)) or 0
    completed = db.scalar(select(func.count()).select_from(UploadJob).where(UploadJob.status == JobStatus.COMPLETED.value)) or 0
    failed = db.scalar(select(func.count()).select_from(UploadJob).where(UploadJob.status == JobStatus.FAILED.value)) or 0
    secs = [(j.completed_at - j.started_at).total_seconds() for j in db.scalars(select(UploadJob).where(UploadJob.status == JobStatus.COMPLETED.value, UploadJob.started_at.is_not(None), UploadJob.completed_at.is_not(None)))]
    by_status = dict(db.execute(select(Video.status, func.count()).group_by(Video.status)).all())
    by_class = dict(db.execute(select(Video.classification, func.count()).group_by(Video.classification)).all())
    bytes_total = db.scalar(select(func.coalesce(func.sum(UploadJob.total_bytes), 0)).where(UploadJob.status == JobStatus.COMPLETED.value)) or 0
    return {"jobs": {"total": total_jobs, "completed": completed, "failed": failed, "success_rate": round(completed / total_jobs, 3) if total_jobs else None},
            "avg_upload_seconds": round(sum(secs) / len(secs), 1) if secs else None, "bytes_uploaded": int(bytes_total), "videos_by_status": by_status, "videos_by_type": by_class,
            "note": "Computed from local records only; YouTube performance analytics are not requested."}


@router.get("/events")
async def events() -> StreamingResponse:
    """Server-Sent Events: live job progress. Emits only when something changed, plus a heartbeat."""
    def snapshot() -> str:
        with SessionLocal() as db:
            jobs = db.scalars(select(UploadJob).where(UploadJob.status.in_((JobStatus.QUEUED.value, JobStatus.UPLOADING.value, JobStatus.RETRY_WAIT.value, JobStatus.PAUSED.value, JobStatus.VERIFYING.value, JobStatus.FAILED.value)))).all()
            return json.dumps([{"id": j.id, "video_id": j.video_id, "status": j.status, "progress": j.progress_percent, "bytes": j.bytes_uploaded, "total": j.total_bytes, "attempt": j.attempt_count, "error": j.last_error} for j in jobs])

    async def gen():
        last, beat = None, 0
        while True:
            snap = await asyncio.to_thread(snapshot)
            if snap != last: last = snap; yield f"event: jobs\ndata: {snap}\n\n"
            elif beat % 15 == 14: yield ": heartbeat\n\n"
            beat += 1
            await asyncio.sleep(1)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
