from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ApproveRequest(BaseModel):
    metadata_version: int
    fingerprint: str = Field(min_length=64, max_length=64)
    privacy: str = "private"
    publish_at: datetime | None = None          # aware ISO, or naive local time interpreted in `timezone`
    timezone: str | None = None
    notes: str | None = Field(None, max_length=2000)
    confirmed: bool = False


class RejectRequest(BaseModel):
    notes: str | None = Field(None, max_length=2000)


class SnapshotQuery(BaseModel):
    privacy: str = "private"
    publish_at: datetime | None = None
    timezone: str | None = None
