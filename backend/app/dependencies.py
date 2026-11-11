"""Shared FastAPI dependencies: DB session, CSRF-style local token, rate limiting, serializers."""
from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .errors import AppError
from .models import ACTIVE_JOB_STATES, UploadJob, Video
from .schemas.video import JobBrief, MetadataOut, VideoOut
from .services import metadata_service

SESSION_TOKEN = secrets.token_urlsafe(32)          # regenerated each start; handed only to allowed origins via GET /api/v1/session
SAFE = {"GET", "HEAD", "OPTIONS"}


def require_token(request: Request, x_studio_token: str | None = Header(default=None)) -> None:
    """CSRF defence for a local app: every state-changing request must carry the per-run token that only the allowed origin can read."""
    if request.method in SAFE: return
    if not x_studio_token or not secrets.compare_digest(x_studio_token, SESSION_TOKEN):
        raise AppError("Missing or invalid session token. Reload the page.", "auth", "bad_session", 403)


def make_rate_limiter(limit: int, per_seconds: float):
    hits: dict = defaultdict(deque)

    def limiter(request: Request) -> None:
        key = (request.client.host if request.client else "?", request.url.path)
        q, now = hits[key], time.monotonic()
        while q and now - q[0] > per_seconds: q.popleft()
        if len(q) >= limit:
            raise AppError("Too many requests. Please wait a moment.", "validation", "rate_limited", 429, True, "Try again shortly.")
        q.append(now)
    return limiter


sensitive_limit = make_rate_limiter(60, 60.0)


def latest_job(db: Session, video_id: str) -> UploadJob | None:
    return db.scalars(select(UploadJob).where(UploadJob.video_id == video_id).order_by(UploadJob.created_at.desc()).limit(1)).first()


def video_out(db: Session, v: Video, *, with_meta: bool = True) -> VideoOut:
    out = VideoOut.model_validate(v)
    m = metadata_service.latest(db, v.id) if with_meta else None
    if m is not None:
        out.meta, out.title = MetadataOut.model_validate(m), m.title
    j = latest_job(db, v.id)
    if j is not None:
        out.job = JobBrief.model_validate(j)
        if j.youtube_video_id: out.youtube_url = f"https://www.youtube.com/watch?v={j.youtube_video_id}"
    out.has_thumbnail = bool(v.thumbnail_path and Path(v.thumbnail_path).exists())
    return out
