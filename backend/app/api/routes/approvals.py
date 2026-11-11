from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...database import get_db
from ...dependencies import require_token, sensitive_limit, video_out
from ...models import Approval, Video, VideoStatus
from ...schemas.approval import ApproveRequest, RejectRequest
from ...services import approval_service, scheduling_service, settings_service as ss, video_service

router = APIRouter(tags=["approvals"])


def _when(db: Session, publish_at: datetime | None, tz: str | None) -> datetime | None:
    return scheduling_service.to_utc(publish_at, tz or ss.get_setting(db, "timezone")) if publish_at else None


@router.get("/approvals")
def approvals(db: Session = Depends(get_db)) -> dict:
    needs = db.scalars(select(Video).where(Video.status.in_((VideoStatus.METADATA_READY.value, VideoStatus.PENDING_APPROVAL.value))).order_by(Video.updated_at.desc())).all()
    approved = db.scalars(select(Video).where(Video.status.in_((VideoStatus.APPROVED.value, VideoStatus.QUEUED.value, VideoStatus.UPLOADING.value, VideoStatus.UPLOADED.value, VideoStatus.SCHEDULED.value, VideoStatus.PUBLISHED.value))).order_by(Video.updated_at.desc()).limit(50)).all()
    rejected = db.scalars(select(Video).where(Video.status == VideoStatus.REJECTED.value).order_by(Video.updated_at.desc()).limit(50)).all()
    f = lambda vs: [video_out(db, v).model_dump(mode="json") for v in vs]  # noqa: E731
    return {"needs_review": f(needs), "approved": f(approved), "rejected": f(rejected)}


@router.get("/videos/{video_id}/review")
def review(video_id: str, privacy: str = "private", publish_at: datetime | None = Query(None), timezone: str | None = None, db: Session = Depends(get_db)) -> dict:
    """Everything the approval page shows, plus the fingerprint the reviewer must echo back to approve exactly this content."""
    v = video_service.get_video(db, video_id)
    snap = approval_service.review_snapshot(db, v, privacy, _when(db, publish_at, timezone))
    ap = approval_service.active_approval(db, v.id)
    return {"video": video_out(db, v).model_dump(mode="json"), **snap, "active_approval": ap.id if ap else None,
            "timezone": ss.get_setting(db, "timezone"), "classification_note": "YouTube decides the final Shorts classification; the YouTube API provides no Shorts flag."}


@router.post("/videos/{video_id}/approve", dependencies=[Depends(require_token), Depends(sensitive_limit)])
def approve(video_id: str, body: ApproveRequest, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    ap, job = approval_service.approve(db, v, metadata_version=body.metadata_version, expected_fingerprint=body.fingerprint, privacy=body.privacy,
                                       publish_at=_when(db, body.publish_at, body.timezone), notes=body.notes, confirmed=body.confirmed)
    return {"approval_id": ap.id, "job_id": job.id if job else None, "video": video_out(db, v).model_dump(mode="json")}


@router.post("/videos/{video_id}/reject", dependencies=[Depends(require_token)])
def reject(video_id: str, body: RejectRequest, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    approval_service.reject(db, v, body.notes)
    return {"video": video_out(db, v).model_dump(mode="json")}


@router.post("/videos/{video_id}/cancel-approval", dependencies=[Depends(require_token)])
def cancel_approval(video_id: str, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    approval_service.cancel_approval(db, v)
    return {"video": video_out(db, v).model_dump(mode="json")}
