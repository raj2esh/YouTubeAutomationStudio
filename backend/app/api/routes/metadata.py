from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from ...config import get_settings
from ...database import get_db
from ...dependencies import require_token, video_out
from ...errors import validation
from ...schemas.metadata import FrameRequest, MetadataUpdate
from ...schemas.video import MetadataOut
from ...services import metadata_service, video_service
from ...utils.file_utils import safe_filename

router = APIRouter(prefix="/videos/{video_id}", tags=["metadata"])


@router.post("/generate-metadata", dependencies=[Depends(require_token)])
def generate(video_id: str, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    m, note = metadata_service.generate(db, v)
    return {"metadata": MetadataOut.model_validate(m).model_dump(mode="json", by_alias=False), "note": note, "problems": metadata_service.validate_metadata(m)}


@router.get("/metadata")
def get_metadata(video_id: str, db: Session = Depends(get_db)) -> dict:
    video_service.get_video(db, video_id)
    m = metadata_service.latest(db, video_id)
    return {"metadata": MetadataOut.model_validate(m).model_dump(mode="json") if m else None, "problems": metadata_service.validate_metadata(m) if m else []}


@router.put("/metadata", dependencies=[Depends(require_token)])
def put_metadata(video_id: str, body: MetadataUpdate, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    before = metadata_service.latest(db, v.id)
    m = metadata_service.save_edit(db, v, body.model_dump(exclude_unset=True))
    return {"metadata": MetadataOut.model_validate(m).model_dump(mode="json"), "problems": metadata_service.validate_metadata(m), "new_version": before is None or m.version != before.version,
            "video": video_out(db, v).model_dump(mode="json")}


@router.get("/metadata/versions")
def versions(video_id: str, db: Session = Depends(get_db)) -> list[dict]:
    video_service.get_video(db, video_id)
    return [MetadataOut.model_validate(m).model_dump(mode="json") for m in metadata_service.versions(db, video_id)]


@router.post("/thumbnail/upload", dependencies=[Depends(require_token)])
async def upload_thumbnail(video_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id); s = get_settings()
    name = safe_filename(file.filename or "thumb.jpg"); tmp = s.temp_dir / f"{uuid.uuid4().hex}{Path(name).suffix.lower()}"
    try:
        size = 0
        with open(tmp, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 3 * 1024 * 1024: raise validation("The thumbnail is larger than 2 MB, the YouTube limit.")
                out.write(chunk)
        m = metadata_service.set_custom_thumbnail(db, v, tmp)
    finally:
        tmp.unlink(missing_ok=True)
    return {"metadata": MetadataOut.model_validate(m).model_dump(mode="json")}


@router.post("/thumbnail/frame", dependencies=[Depends(require_token)])
def pick_frame(video_id: str, body: FrameRequest, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    m = metadata_service.select_frame_thumbnail(db, v, body.at_seconds)
    return {"metadata": MetadataOut.model_validate(m).model_dump(mode="json")}
