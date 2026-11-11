from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ...config import get_settings
from ...database import get_db
from ...utils.video_utils import find_binary

router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    checks = {"database": True}
    for b in ("ffmpeg", "ffprobe"):
        try: find_binary(b); checks[b] = True
        except Exception: checks[b] = False  # noqa: BLE001
    return {"status": "ok" if all(checks.values()) else "degraded", "app": get_settings().app_name, "checks": checks}
