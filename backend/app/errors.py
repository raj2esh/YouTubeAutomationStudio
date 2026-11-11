"""Centralised error model. Every user-visible error carries message, category, timestamp, associated video/job,
retryability and a suggested action. Raw stack traces never reach the UI (they go to the local log)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class AppError(Exception):
    message: str
    category: str = "internal"          # validation | not_found | conflict | auth | network | quota | media | metadata | provider | internal
    code: str = "error"
    status_code: int = 400
    retryable: bool = False
    suggested_action: str | None = None
    video_id: str | None = None
    job_id: str | None = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    details: dict = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message

    def to_dict(self) -> dict:
        return {"message": self.message, "category": self.category, "code": self.code, "timestamp": self.timestamp.isoformat(),
                "video_id": self.video_id, "job_id": self.job_id, "retryable": self.retryable, "suggested_action": self.suggested_action, "details": self.details}


def not_found(what: str, **kw) -> AppError:
    return AppError(f"{what} not found.", "not_found", "not_found", 404, **kw)


def validation(msg: str, **kw) -> AppError:
    return AppError(msg, "validation", "validation_error", 422, **kw)


def conflict(msg: str, **kw) -> AppError:
    return AppError(msg, "conflict", "conflict", 409, **kw)
