from __future__ import annotations

import logging
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ...config import get_settings
from ...database import get_db
from ...dependencies import require_token, sensitive_limit, video_out
from ...errors import not_found, validation
from ...schemas.video import ImportRequestDir, VideoContextUpdate
from ...services import settings_service as ss, video_service
from ...utils.file_utils import ALLOWED_VIDEO_EXTENSIONS, is_within, safe_filename

router = APIRouter(prefix="/videos", tags=["videos"])


def _outcome_json(db: Session, o) -> dict:
    return {"filename": o.filename, "status": o.status, "error": o.error, "duplicate_of": o.duplicate_of, "video": video_out(db, o.video).model_dump(mode="json") if o.video else None}


@router.get("")
def list_videos(q: str | None = None, status: str | None = None, classification: str | None = None, sort: str = "created_desc",
                page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100), db: Session = Depends(get_db)) -> dict:
    items, total = video_service.list_videos(db, q=q, status=status, classification=classification, sort=sort, page=page, page_size=page_size)
    return {"items": [video_out(db, v).model_dump(mode="json") for v in items], "total": total, "page": page, "page_size": page_size}


@router.post("/import", dependencies=[Depends(require_token), Depends(sensitive_limit)])
async def import_upload(files: list[UploadFile] = File(...), allow_duplicate: bool = Form(False), db: Session = Depends(get_db)) -> dict:
    """Multi-file / drag-and-drop / folder import. Each upload is streamed to disk (never held in memory) and validated by content."""
    s = get_settings(); results = []
    for f in files:
        name = safe_filename(f.filename or "upload")
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED_VIDEO_EXTENSIONS:
            results.append({"filename": name, "status": "rejected", "error": f"'{ext or 'no extension'}' is not supported. Use MP4, MOV, MKV, WebM or AVI.", "duplicate_of": None, "video": None}); continue
        tmp = s.temp_dir / f"{uuid.uuid4().hex}{ext}"; size = 0
        try:
            with open(tmp, "wb") as out:
                while chunk := await f.read(4 * 1024 * 1024):
                    size += len(chunk)
                    if size > s.max_import_bytes: raise validation("File exceeds the import size limit.")
                    out.write(chunk)
            outcome = video_service.import_file(db, tmp, original_name=name, move=True, allow_duplicate=allow_duplicate)
            results.append(_outcome_json(db, outcome))
        except Exception as e:  # noqa: BLE001
            logging.getLogger("studio.import").exception("import failed for %s", name)
            results.append({"filename": name, "status": "rejected", "error": getattr(e, "message", "Import failed."), "duplicate_of": None, "video": None})
        finally:
            tmp.unlink(missing_ok=True)
    summary = {k: sum(1 for r in results if r["status"] == k) for k in ("imported", "duplicate", "rejected")}
    return {"results": results, "summary": summary}


@router.post("/import-directory", dependencies=[Depends(require_token), Depends(sensitive_limit)])
def import_directory(body: ImportRequestDir, db: Session = Depends(get_db)) -> dict:
    s = get_settings()
    roots = [s.inbox_dir] + [Path(p) for p in ss.get_setting(db, "import_roots")]
    outcomes = video_service.import_directory(db, Path(body.path).expanduser(), recursive=body.recursive, roots=roots)
    results = [_outcome_json(db, o) for o in outcomes]
    return {"results": results, "summary": {k: sum(1 for r in results if r["status"] == k) for k in ("imported", "duplicate", "rejected")}}


@router.get("/{video_id}")
def get_video(video_id: str, db: Session = Depends(get_db)) -> dict:
    return video_out(db, video_service.get_video(db, video_id)).model_dump(mode="json")


@router.put("/{video_id}/context", dependencies=[Depends(require_token)])
def update_context(video_id: str, body: VideoContextUpdate, db: Session = Depends(get_db)) -> dict:
    v = video_service.get_video(db, video_id)
    for k, val in body.model_dump(exclude_unset=True).items(): setattr(v, k, val)
    db.commit()
    return video_out(db, v).model_dump(mode="json")


@router.post("/{video_id}/inspect", dependencies=[Depends(require_token)])
def reinspect(video_id: str, db: Session = Depends(get_db)) -> dict:
    from ...services import classification_service, inspection_service
    v = video_service.get_video(db, video_id)
    info = inspection_service.inspect(Path(v.file_path))
    cls = classification_service.classify(info.duration_seconds, info.width, info.height, info.has_video)
    v.duration_seconds, v.width, v.height, v.aspect_ratio, v.frame_rate, v.resolution = info.duration_seconds, info.width, info.height, info.aspect_ratio, info.frame_rate, info.resolution
    v.classification, v.classification_confidence, v.classification_reason = cls.classification.value, cls.confidence, cls.reason
    db.commit()
    return video_out(db, v).model_dump(mode="json")


@router.delete("/{video_id}", dependencies=[Depends(require_token)])
def delete_video(video_id: str, delete_files: bool = False, db: Session = Depends(get_db)) -> dict:
    video_service.delete_video(db, video_id, delete_files=delete_files)
    return {"deleted": True}


@router.get("/{video_id}/file")
def stream_video(video_id: str, db: Session = Depends(get_db)) -> FileResponse:
    s = get_settings(); v = video_service.get_video(db, video_id); p = Path(v.file_path)
    if not p.is_file() or not is_within(p, s.library_dir): raise not_found("Video file")
    return FileResponse(p, media_type=v.mime_type or "video/mp4", filename=None)       # Starlette serves HTTP Range requests for seeking


@router.get("/{video_id}/thumbnail")
def thumbnail(video_id: str, db: Session = Depends(get_db)) -> FileResponse:
    s = get_settings(); v = video_service.get_video(db, video_id)
    from ...services import metadata_service
    m = metadata_service.latest(db, v.id)
    p = Path((m.thumbnail_path if m and m.thumbnail_path else v.thumbnail_path) or "")
    if not p.is_file() or not is_within(p, s.thumbnails_dir): raise not_found("Thumbnail")
    return FileResponse(p, headers={"Cache-Control": "no-cache"})
