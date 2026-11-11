from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base, TimestampMixin, UTCDateTime, new_id


class Schedule(Base, TimestampMixin):
    __tablename__ = "schedules"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    scheduled_at_utc: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    publish_privacy: Mapped[str] = mapped_column(String(16), default="public")   # privacy after publishAt
    status: Mapped[str] = mapped_column(String(16), default="PENDING")           # PENDING | UPLOADED | PUBLISHED | CANCELLED | MISSED
