from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...database import get_db
from ...dependencies import require_token, video_out
from ...errors import conflict
from ...models import Approval, JobStatus, UploadJob, Video, VideoStatus
from ...schemas.upload import QueueState, ReorderRequest
from ...schemas.video import JobBrief
from ...services import approval_service, queue_service, settings_service as ss, video_service

router = APIRouter(tags=["uploads"])


def job_json(db: Session, j: UploadJob) -> dict:
    v = db.get(Video, j.video_id)
    from ...services import metadata_service
    m = metadata_service.latest(db, j.video_id)
    return {**JobBrief.model_validate(j).model_dump(mode="json"), "video_id": j.video_id, "title": (m.title if m else None) or (v.original_filename if v else ""), "filename": v.original_filename if v else "",
            "has_thumbnail": bool(v and v.thumbnail_path), "priority": j.priority, "error_category": j.error_category, "started_at": j.started_at.isoformat() if j.started_at else None,
            "youtube_url": f"https://www.youtube.com/watch?v={j.youtube_video_id}" if j.youtube_video_id else None, "created_at": j.created_at.isoformat()}


@router.get("/uploads/queue")
def queue(db: Session = Depends(get_db)) -> dict:
    from ...services import oauth_service
    return {"paused": bool(ss.get_setting(db, "queue_paused")), "connected": oauth_service.is_connected(db), "quota_blocked_until": ss.get_setting(db, "quota_blocked_until", default="") or None,
            "jobs": [job_json(db, j) for j in queue_service.list_queue(db)]}


@router.get("/uploads/history")
def history(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    from sqlalchemy import func
    total = db.scalar(select(func.count()).select_from(UploadJob)) or 0
    rows = db.scalars(select(UploadJob).order_by(UploadJob.created_at.desc()).limit(page_size).offset((page - 1) * page_size)).all()
    return {"items": [job_json(db, j) for j in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/uploads/queue/pause", dependencies=[Depends(require_token)])
def pause_queue(db: Session = Depends(get_db)) -> dict:
    queue_service.set_queue_paused(db, True); return {"paused": True}


@router.post("/uploads/queue/resume", dependencies=[Depends(require_token)])
def resume_queue(db: Session = Depends(get_db)) -> dict:
    queue_service.set_queue_paused(db, False); return {"paused": False}


@router.post("/uploads/reorder", dependencies=[Depends(require_token)])
def reorder(body: ReorderRequest, db: Session = Depends(get_db)) -> dict:
    queue_service.reorder(db, body.job_ids); return {"ok": True}


@router.get("/uploads/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)) -> dict:
    return job_json(db, queue_service.get_job(db, job_id))


@router.post("/uploads/{job_id}/retry", dependencies=[Depends(require_token)])
def retry(job_id: str, db: Session = Depends(get_db)) -> dict:
    return job_json(db, queue_service.retry(db, queue_service.get_job(db, job_id)))


@router.post("/uploads/{job_id}/cancel", dependencies=[Depends(require_token)])
def cancel(job_id: str, db: Session = Depends(get_db)) -> dict:
    return job_json(db, queue_service.cancel(db, queue_service.get_job(db, job_id)))


@router.post("/uploads/{job_id}/pause", dependencies=[Depends(require_token)])
def pause(job_id: str, db: Session = Depends(get_db)) -> dict:
    return job_json(db, queue_service.pause(db, queue_service.get_job(db, job_id)))


@router.post("/uploads/{job_id}/resume", dependencies=[Depends(require_token)])
def resume(job_id: str, db: Session = Depends(get_db)) -> dict:
    return job_json(db, queue_service.resume(db, queue_service.get_job(db, job_id)))


@router.post("/videos/{video_id}/queue", dependencies=[Depends(require_token)])
def queue_approved(video_id: str, db: Session = Depends(get_db)) -> dict:
    """Used when 'automatic upload after approval' is off: queues an APPROVED video."""
    v = video_service.get_video(db, video_id)
    ap = approval_service.active_approval(db, v.id)
    if ap is None or v.status != VideoStatus.APPROVED.value: raise conflict("Only a video with an active approval can be queued.", video_id=v.id)
    j = queue_service.enqueue(db, v, ap)
    return job_json(db, j)
