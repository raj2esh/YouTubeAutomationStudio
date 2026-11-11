from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base, UTCDateTime, new_id, utcnow


class Approval(Base):
    """Bound to an exact metadata version via a fingerprint. Any change to what will be published invalidates it."""
    __tablename__ = "approvals"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    metadata_version: Mapped[int] = mapped_column(Integer)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)       # False = rejected record
    active: Mapped[bool] = mapped_column(Boolean, default=True)          # False once cancelled/invalidated/superseded
    approved_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    approved_privacy_status: Mapped[str] = mapped_column(String(16), default="private")
    scheduled_publish_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    approval_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_fingerprint: Mapped[str] = mapped_column(String(64))
    invalidated_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
