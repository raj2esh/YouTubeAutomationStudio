from __future__ import annotations

from pydantic import BaseModel, Field


class MetadataUpdate(BaseModel):
    title: str | None = Field(None, max_length=300)
    description: str | None = Field(None, max_length=20000)
    tags: list[str] | None = Field(None, max_length=60)
    hashtags: list[str] | None = Field(None, max_length=30)
    category_id: str | None = Field(None, max_length=8)
    language: str | None = Field(None, max_length=16)
    made_for_kids: bool | None = None
    contains_synthetic_media: bool | None = None


class FrameRequest(BaseModel):
    at_seconds: float = Field(ge=0)
