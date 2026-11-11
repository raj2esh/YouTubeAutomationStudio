"""Timezone-correct scheduling. Internally everything is UTC; users see their configured timezone."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..errors import validation
from ..models import Schedule
from ..utils.validators import get_zone

MIN_LEAD = timedelta(minutes=1)


def to_utc(value: datetime, tz_name: str) -> datetime:
    """Aware values keep their instant. Naive values are interpreted in `tz_name`; nonexistent DST-gap times are rejected
    and ambiguous (repeated) times resolve to the first occurrence."""
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc)
    zone = get_zone(tz_name)
    local = value.replace(tzinfo=zone, fold=0)
    if local.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != value:
        raise validation(f"{value:%Y-%m-%d %H:%M} does not exist in {tz_name} (daylight-saving gap). Choose another time.")
    return local.astimezone(timezone.utc)


def require_future(dt_utc: datetime, now: datetime | None = None) -> datetime:
    if dt_utc <= (now or utcnow()) + MIN_LEAD:
        raise validation("The scheduled time must be in the future.", suggested_action="Pick a later date and time.")
    return dt_utc


def display(dt_utc: datetime, tz_name: str) -> str:
    return dt_utc.astimezone(get_zone(tz_name)).strftime("%Y-%m-%d %H:%M %Z")


def upsert_schedule(db: Session, video_id: str, when_utc: datetime, tz_name: str, publish_privacy: str = "public") -> Schedule:
    """One live schedule per video (prevents duplicate scheduled jobs)."""
    sched = db.scalars(select(Schedule).where(Schedule.video_id == video_id, Schedule.status == "PENDING")).first()
    if sched is None:
        sched = Schedule(video_id=video_id, scheduled_at_utc=when_utc, timezone=tz_name, publish_privacy=publish_privacy)
        db.add(sched)
    else:
        sched.scheduled_at_utc, sched.timezone, sched.publish_privacy = when_utc, tz_name, publish_privacy
    return sched


def cancel_schedule(db: Session, video_id: str) -> int:
    n = 0
    for s in db.scalars(select(Schedule).where(Schedule.video_id == video_id, Schedule.status == "PENDING")):
        s.status = "CANCELLED"; n += 1
    return n


def list_schedules(db: Session, start: datetime | None = None, end: datetime | None = None) -> list[Schedule]:
    q = select(Schedule).where(Schedule.status.in_(("PENDING", "UPLOADED", "PUBLISHED"))).order_by(Schedule.scheduled_at_utc)
    if start: q = q.where(Schedule.scheduled_at_utc >= start)
    if end: q = q.where(Schedule.scheduled_at_utc < end)
    return list(db.scalars(q))
