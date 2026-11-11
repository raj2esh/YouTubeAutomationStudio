from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MetadataOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    version: int
    title: str
    description: str
    tags: list[str] = Field(alias="tags_json")
    hashtags: list[str] = Field(alias="hashtags_json")
    category_id: str
    language: str
    thumbnail_path: str | None = None
    made_for_kids: bool
    contains_synthetic_media: bool
    ai_provider: str | None
    ai_model: str | None
    ai_generated: bool
    manually_edited: bool
    generation_timestamp: datetime | None
    suggestions: dict = Field(alias="suggestions_json", default_factory=dict)
    created_at: datetime


class JobBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    status: str
    progress_percent: float
    bytes_uploaded: int
    total_bytes: int
    attempt_count: int
    max_attempts: int
    youtube_video_id: str | None
    last_error: str | None
    error_code: str | None
    suggested_action: str | None
    retryable: bool | None
    thumbnail_status: str | None
    thumbnail_error: str | None
    privacy_status: str
    publish_at: datetime | None
    next_retry_at: datetime | None
    completed_at: datetime | None


class VideoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    original_filename: str
    file_size: int
    sha256_hash: str
    duration_seconds: float | None
    width: int | None
    height: int | None
    aspect_ratio: float | None
    frame_rate: float | None
    video_codec: str | None
    audio_codec: str | None
    has_audio: bool
    resolution: str | None
    classification: str
    classification_confidence: float | None
    classification_reason: str | None
    thumbnail_path: str | None
    status: str
    topic: str | None
    transcript: str | None
    summary: str | None
    copy_number: int
    created_at: datetime
    updated_at: datetime
    title: str | None = None            # latest metadata title (convenience for cards)
    meta: MetadataOut | None = None
    job: JobBrief | None = None
    has_thumbnail: bool = False
    youtube_url: str | None = None


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int


class ImportRequestDir(BaseModel):
    path: str
    recursive: bool = False


class VideoContextUpdate(BaseModel):
    topic: str | None = Field(None, max_length=2000)
    summary: str | None = Field(None, max_length=8000)
    transcript: str | None = Field(None, max_length=200_000)
