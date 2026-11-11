from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ActivityLog

log = logging.getLogger("studio.activity")
_SECRET_KEYS = {"access_token", "refresh_token", "token", "client_secret", "authorization", "resumable_uri", "session_uri", "upload_url"}


def scrub(d: dict | None) -> dict:
    """Never persist tokens, secrets or complete resumable upload URLs."""
    out = {}
    for k, v in (d or {}).items():
        if k.lower() in _SECRET_KEYS: out[k] = "[redacted]"
        elif isinstance(v, dict): out[k] = scrub(v)
        elif isinstance(v, str) and ("upload_id=" in v or "ya29." in v or "1//" in v[:4]): out[k] = "[redacted]"
        else: out[k] = v
    return out


def record(db: Session, event_type: str, message: str, *, video_id: str | None = None, job_id: str | None = None, details: dict | None = None, commit: bool = True) -> ActivityLog:
    row = ActivityLog(event_type=event_type, message=message, video_id=video_id, upload_job_id=job_id, details_json=scrub(details))
    db.add(row)
    if commit: db.commit()
    log.info("%s %s", event_type, message)
    return row


def list_activity(db: Session, limit: int = 50, offset: int = 0, video_id: str | None = None, event_type: str | None = None) -> list[ActivityLog]:
    q = select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(limit).offset(offset)
    if video_id: q = q.where(ActivityLog.video_id == video_id)
    if event_type: q = q.where(ActivityLog.event_type == event_type)
    return list(db.scalars(q))
