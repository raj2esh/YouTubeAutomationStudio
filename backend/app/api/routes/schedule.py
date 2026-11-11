from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...database import get_db
from ...dependencies import require_token, video_out
from ...errors import conflict, validation
from ...models import JobStatus, Schedule, UploadJob, Video, VideoStatus
from ...schemas.schedule import RescheduleRequest, ScheduleOut
from ...services import activity_service, approval_service, metadata_service, scheduling_service, settings_service as ss, video_service
from ...services.upload_service import default_gateway_factory
from ...services.youtube_service import classify

router = APIRouter(prefix="/schedules", tags=["schedule"])


def sched_json(db: Session, s: Schedule) -> dict:
    v = db.get(Video, s.video_id); m = metadata_service.latest(db, s.video_id)
    return ScheduleOut(id=s.id, video_id=s.video_id, scheduled_at_utc=s.scheduled_at_utc, timezone=s.timezone, publish_privacy=s.publish_privacy, status=s.status,
                       title=(m.title if m else None) or (v.original_filename if v else None), thumbnail=bool(v and v.thumbnail_path), video_status=v.status if v else None,
                       display_time=scheduling_service.display(s.scheduled_at_utc, ss.get_setting(db, "timezone"))).model_dump(mode="json")


@router.get("")
def list_schedules(start: datetime | None = Query(None), end: datetime | None = Query(None), db: Session = Depends(get_db)) -> dict:
    tz = ss.get_setting(db, "timezone")
    return {"timezone": tz, "items": [sched_json(db, s) for s in scheduling_service.list_schedules(db, start, end)]}


@router.post("", dependencies=[Depends(require_token)])
def reschedule(body: RescheduleRequest, db: Session = Depends(get_db)) -> dict:
    """Change the publish time of a video. Not-yet-uploaded: the approval is invalidated (publishing settings changed) and the
    video must be approved again. Already uploaded as scheduled: the time is updated on YouTube via videos.update (explicit confirmation required)."""
    if not body.confirmed: raise validation("Rescheduling must be confirmed explicitly.")
    v = video_service.get_video(db, body.video_id)
    when = scheduling_service.require_future(scheduling_service.to_utc(body.scheduled_at, body.timezone or ss.get_setting(db, "timezone")))
    tz = body.timezone or ss.get_setting(db, "timezone")
    if v.status == VideoStatus.SCHEDULED.value:
        job = db.scalars(select(UploadJob).where(UploadJob.video_id == v.id, UploadJob.status == JobStatus.COMPLETED.value, UploadJob.youtube_video_id.is_not(None)).order_by(UploadJob.created_at.desc())).first()
        if job is None: raise conflict("No completed upload found for this video.", video_id=v.id)
        m = metadata_service.latest(db, v.id)
        try:
            default_gateway_factory(db).set_publish_at(job.youtube_video_id, when, bool(m and m.made_for_kids))
        except Exception as e:  # noqa: BLE001
            c = classify(e)
            from ...errors import AppError
            raise AppError(c.message, c.category, c.code, 502, c.retryable, c.action, v.id, job.id)
        job.publish_at = when
        s = scheduling_service.upsert_schedule(db, v.id, when, tz, "public")
        s.status = "UPLOADED"
        activity_service.record(db, "schedule.changed", f"Rescheduled on YouTube to {scheduling_service.display(when, tz)}", video_id=v.id, commit=False)
        db.commit()
        return sched_json(db, s)
    if v.status in (VideoStatus.APPROVED.value, VideoStatus.QUEUED.value, VideoStatus.METADATA_READY.value, VideoStatus.PENDING_APPROVAL.value):
        approval_service.on_metadata_changed(db, v, reason=f"Publish time changed to {scheduling_service.display(when, tz)}; approval must be given again.")
        s = scheduling_service.upsert_schedule(db, v.id, when, tz, "public")
        s.status = "PENDING"
        db.commit()
        return {**sched_json(db, s), "requires_reapproval": True}
    raise conflict(f"A video in state {v.status} cannot be rescheduled.", video_id=v.id)


@router.delete("/{schedule_id}", dependencies=[Depends(require_token)])
def delete_schedule(schedule_id: str, db: Session = Depends(get_db)) -> dict:
    s = db.get(Schedule, schedule_id)
    if s is None:
        from ...errors import not_found
        raise not_found("Schedule")
    if s.status == "UPLOADED": raise conflict("This video is already uploaded and scheduled on YouTube; change its time instead.")
    s.status = "CANCELLED"
    v = db.get(Video, s.video_id)
    if v and v.status in (VideoStatus.APPROVED.value, VideoStatus.QUEUED.value):
        approval_service.on_metadata_changed(db, v, reason="Schedule removed; approval must be given again.")
    db.commit()
    return {"deleted": True}
