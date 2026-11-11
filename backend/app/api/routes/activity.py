from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...database import get_db
from ...services import activity_service

router = APIRouter(tags=["activity"])


@router.get("/activity")
def activity(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), video_id: str | None = None, event_type: str | None = None, db: Session = Depends(get_db)) -> dict:
    rows = activity_service.list_activity(db, limit, offset, video_id, event_type)
    return {"items": [{"id": r.id, "event_type": r.event_type, "message": r.message, "video_id": r.video_id, "upload_job_id": r.upload_job_id, "details": r.details_json, "created_at": r.created_at.isoformat()} for r in rows]}
