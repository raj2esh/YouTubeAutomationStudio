from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import BigInteger, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base, TimestampMixin, UTCDateTime, new_id


class JobStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    UPLOADING = "UPLOADING"
    RETRY_WAIT = "RETRY_WAIT"
    PAUSED = "PAUSED"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"            # permanent failure; explicit retry required
    CANCELLED = "CANCELLED"


ACTIVE_JOB_STATES = (JobStatus.QUEUED.value, JobStatus.UPLOADING.value, JobStatus.RETRY_WAIT.value, JobStatus.PAUSED.value, JobStatus.VERIFYING.value)


class UploadJob(Base, TimestampMixin):
    __tablename__ = "upload_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    approval_id: Mapped[str | None] = mapped_column(ForeignKey("approvals.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default=JobStatus.QUEUED.value, index=True)
    priority: Mapped[int] = mapped_column(Integer, default=100)          # lower runs first; reorder rewrites this
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    progress_percent: Mapped[float] = mapped_column(Float, default=0.0)
    bytes_uploaded: Mapped[int] = mapped_column(BigInteger, default=0)
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    youtube_video_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    resumable_session_reference: Mapped[str | None] = mapped_column(Text, nullable=True)   # Fernet-encrypted session URL
    upload_finished: Mapped[bool] = mapped_column(default=False)         # media bytes fully received by YouTube
    thumbnail_status: Mapped[str | None] = mapped_column(String(16), nullable=True)        # None | OK | FAILED | SKIPPED
    thumbnail_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    retryable: Mapped[bool | None] = mapped_column(nullable=True)
    suggested_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    privacy_status: Mapped[str] = mapped_column(String(16), default="private")
    publish_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    youtube_status_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    worker_token: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    pause_requested: Mapped[bool] = mapped_column(default=False)
