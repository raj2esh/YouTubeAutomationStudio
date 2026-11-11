from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class RescheduleRequest(BaseModel):
    video_id: str
    scheduled_at: datetime
    timezone: str | None = None
    confirmed: bool = False


class ScheduleOut(BaseModel):
    id: str
    video_id: str
    scheduled_at_utc: datetime
    timezone: str
    publish_privacy: str
    status: str
    title: str | None = None
    thumbnail: bool = False
    video_status: str | None = None
    display_time: str | None = None
