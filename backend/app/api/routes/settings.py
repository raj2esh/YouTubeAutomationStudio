from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...config import get_settings
from ...database import get_db
from ...dependencies import require_token
from ...providers.ai import get_provider
from ...schemas.settings import SettingsUpdate
from ...services import settings_service as ss
from ...utils.validators import get_zone
from ...providers.ai.base import CATEGORIES

router = APIRouter(tags=["settings"])


@router.get("/settings")
def get_all(db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    return {"settings": ss.all_public(db), "storage": {"library": str(s.library_dir), "inbox": str(s.inbox_dir), "thumbnails": str(s.thumbnails_dir), "logs": str(s.logs_dir), "database": str(s.database_path)},
            "categories": CATEGORIES, "external_ai_api_enabled": False}


@router.put("/settings", dependencies=[Depends(require_token)])
def put_settings(body: SettingsUpdate, db: Session = Depends(get_db)) -> dict:
    data = body.model_dump(exclude_unset=True, exclude_none=True)
    if "timezone" in data: get_zone(data["timezone"])
    for k, v in data.items(): ss.set_setting(db, k, v, commit=False)
    db.commit()
    return get_all(db)


@router.get("/ai/status")
def ai_status(db: Session = Depends(get_db)) -> dict:
    st = get_provider(db).health()
    return {"provider": st.provider, "available": st.available, "detail": st.detail, "models": st.models, "selected_model": ss.get_setting(db, "ai_model")}


@router.post("/ai/test", dependencies=[Depends(require_token)])
def ai_test(db: Session = Depends(get_db)) -> dict:
    return ai_status(db)
