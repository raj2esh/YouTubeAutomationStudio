from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ...config import get_settings
from ...database import get_db
from ...dependencies import require_token, sensitive_limit
from ...errors import AppError
from ...services import oauth_service

router = APIRouter(prefix="/oauth", tags=["oauth"])
yt_router = APIRouter(prefix="/youtube", tags=["youtube"])


@yt_router.get("/status")
def yt_status(db: Session = Depends(get_db)) -> dict:
    return oauth_service.status(db)


@yt_router.post("/connect", dependencies=[Depends(require_token), Depends(sensitive_limit)])
def connect(db: Session = Depends(get_db)) -> dict:
    return {"authorization_url": oauth_service.begin(db)}


@yt_router.post("/disconnect", dependencies=[Depends(require_token), Depends(sensitive_limit)])
def disconnect(db: Session = Depends(get_db)) -> dict:
    oauth_service.disconnect(db); return oauth_service.status(db)


@router.get("/callback")
def callback(state: str = Query(""), code: str | None = Query(None), error: str | None = Query(None), db: Session = Depends(get_db)) -> RedirectResponse:
    base = get_settings().oauth_success_redirect
    if error:
        return RedirectResponse(f"{base}?oauth=denied", status_code=303)
    try:
        oauth_service.complete(db, state, code or "")
    except AppError as e:
        return RedirectResponse(f"{base}?oauth=error&code={e.code}", status_code=303)
    return RedirectResponse(f"{base}?oauth=connected", status_code=303)
