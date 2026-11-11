from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base, TimestampMixin, UTCDateTime, new_id


class Classification(str, enum.Enum):
    LONG_FORM = "LONG_FORM"
    SHORT = "SHORT"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class VideoStatus(str, enum.Enum):
    IMPORTED = "IMPORTED"
    INSPECTING = "INSPECTING"
    READY_FOR_METADATA = "READY_FOR_METADATA"
    METADATA_READY = "METADATA_READY"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    QUEUED = "QUEUED"
    UPLOADING = "UPLOADING"
    UPLOADED = "UPLOADED"
    SCHEDULED = "SCHEDULED"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Video(Base, TimestampMixin):
    __tablename__ = "videos"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    original_filename: Mapped[str] = mapped_column(String(512))
    stored_filename: Mapped[str] = mapped_column(String(512))
    file_path: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(BigInteger)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aspect_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    frame_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=False)
    resolution: Mapped[str | None] = mapped_column(String(32), nullable=True)
    classification: Mapped[str] = mapped_column(String(32), default=Classification.REVIEW_REQUIRED.value)
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    classification_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=VideoStatus.IMPORTED.value, index=True)
    topic: Mapped[str | None] = mapped_column(Text, nullable=True)          # creator-provided context for AI
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    copy_number: Mapped[int] = mapped_column(Integer, default=1)            # >1 when the user explicitly re-imports a duplicate

    metadata_versions: Mapped[list["VideoMetadata"]] = relationship(back_populates="video", cascade="all, delete-orphan", order_by="VideoMetadata.version")
    __table_args__ = (Index("ix_videos_created", "created_at"),)


class VideoMetadata(Base, TimestampMixin):
    """One row per metadata VERSION. Editing always inserts a new row so the history is auditable."""
    __tablename__ = "video_metadata"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(100), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    tags_json: Mapped[list] = mapped_column(JSON, default=list)
    hashtags_json: Mapped[list] = mapped_column(JSON, default=list)
    category_id: Mapped[str] = mapped_column(String(8), default="22")
    language: Mapped[str] = mapped_column(String(16), default="en")
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    made_for_kids: Mapped[bool] = mapped_column(Boolean, default=False)
    contains_synthetic_media: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    generation_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    generation_timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)       # False for fallback/manual drafts
    manually_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    suggestions_json: Mapped[dict] = mapped_column(JSON, default=dict)       # title alternatives, pinned comment, thumbnail ideas
    video: Mapped[Video] = relationship(back_populates="metadata_versions")
    __table_args__ = (UniqueConstraint("video_id", "version", name="uq_metadata_video_version"),)
