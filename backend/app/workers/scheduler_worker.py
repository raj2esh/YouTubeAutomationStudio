"""Periodic housekeeping: marks scheduled videos PUBLISHED once YouTube confirms they are public, and flags missed schedules."""
from __future__ import annotations

import logging
import threading

from sqlalchemy import select

from ..config import get_settings
from ..database import SessionLocal, utcnow
from ..models import Schedule, Video, VideoStatus
from ..services import activity_service, oauth_service, upload_service
from ..models import UploadJob, JobStatus

log = logging.getLogger("studio.scheduler")


def tick(gateway_factory=upload_service.default_gateway_factory) -> int:
    changed = 0
    with SessionLocal() as db:
        now = utcnow()
        due = db.scalars(select(Schedule).where(Schedule.status == "UPLOADED", Schedule.scheduled_at_utc <= now)).all()
        if due and oauth_service.is_connected(db):
            try: gw = gateway_factory(db)
            except Exception: gw = None  # noqa: BLE001
            for sch in due:
                v = db.get(Video, sch.video_id); job = db.scalars(select(UploadJob).where(UploadJob.video_id == sch.video_id, UploadJob.status == JobStatus.COMPLETED.value)).first()
                if not (gw and v and job and job.youtube_video_id): continue
                try: info = gw.get_video(job.youtube_video_id)
                except Exception: continue  # noqa: BLE001
                if info and info.get("status", {}).get("privacyStatus") == "public":
                    sch.status, v.status = "PUBLISHED", VideoStatus.PUBLISHED.value; changed += 1
                    activity_service.record(db, "video.published", f"{v.original_filename} is now public on YouTube", video_id=v.id, commit=False)
            db.commit()
        for sch in db.scalars(select(Schedule).where(Schedule.status == "PENDING", Schedule.scheduled_at_utc <= now)):
            sch.status = "MISSED"; changed += 1                       # never uploaded in time; nothing is silently published
            activity_service.record(db, "schedule.missed", "A scheduled publish time passed before the upload finished; the video was not published.", video_id=sch.video_id, commit=False)
        db.commit()
    return changed


class SchedulerWorker(threading.Thread):
    def __init__(self, interval: float = 30.0) -> None:
        super().__init__(daemon=True, name="scheduler-worker"); self.interval, self._halt = interval, threading.Event()

    def stop(self) -> None: self._halt.set()

    def run(self) -> None:
        while not self._halt.wait(self.interval):
            try: tick()
            except Exception: log.exception("scheduler tick failed")  # noqa: BLE001
