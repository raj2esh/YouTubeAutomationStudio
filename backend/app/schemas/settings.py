from __future__ import annotations

from pydantic import BaseModel, Field


class SettingsUpdate(BaseModel):
    default_language: str | None = Field(None, max_length=16)
    default_privacy: str | None = Field(None, pattern="^(private|unlisted|public)$")
    timezone: str | None = Field(None, max_length=64)
    upload_concurrency: int | None = Field(None, ge=1, le=4)
    chunk_size_mb: int | None = Field(None, ge=1, le=256)
    max_attempts: int | None = Field(None, ge=1, le=20)
    auto_upload_after_approval: bool | None = None
    ai_provider: str | None = Field(None, pattern="^(fallback|ollama|llama_cpp)$")
    ai_endpoint: str | None = Field(None, max_length=300)
    ai_model: str | None = Field(None, max_length=200)
    ai_temperature: float | None = Field(None, ge=0, le=2)
    ai_max_tokens: int | None = Field(None, ge=64, le=8192)
    ai_timeout_seconds: int | None = Field(None, ge=5, le=1800)
    creator_tone: str | None = Field(None, max_length=300)
    title_style: str | None = Field(None, max_length=300)
    creator_name: str | None = Field(None, max_length=100)
    onboarding_complete: bool | None = None
    import_roots: list[str] | None = None
