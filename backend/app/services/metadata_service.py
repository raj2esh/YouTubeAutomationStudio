"""Metadata generation + versioned storage. Every edit inserts a NEW version row (audit trail); an edit that changes what would be
published invalidates any approval (see approval_service)."""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import AppError, not_found, validation
from ..models import Video, VideoMetadata, VideoStatus
from ..providers.ai import ProviderError, get_provider
from ..providers.ai.base import CATEGORIES, GeneratedMetadata, MetadataContext, Preferences
from ..providers.ai.fallback import FallbackProvider
from ..utils.validators import clean_hashtag, clean_tag, clean_text
from ..utils.file_utils import sha256_file
from . import activity_service, approval_service, settings_service as ss, thumbnail_service
from ..database import utcnow

log = logging.getLogger("studio.metadata")
PUBLISHED_FIELDS = ("title", "description", "tags_json", "hashtags_json", "category_id", "language", "thumbnail_path", "made_for_kids", "contains_synthetic_media")


def latest(db: Session, video_id: str) -> VideoMetadata | None:
    return db.scalars(select(VideoMetadata).where(VideoMetadata.video_id == video_id).order_by(VideoMetadata.version.desc()).limit(1)).first()


def versions(db: Session, video_id: str) -> list[VideoMetadata]:
    return list(db.scalars(select(VideoMetadata).where(VideoMetadata.video_id == video_id).order_by(VideoMetadata.version.desc())))


def validate_metadata(m: VideoMetadata) -> list[dict]:
    """Field-level problems, mirroring YouTube's documented limits, so the UI can highlight them before upload."""
    errs: list[dict] = []
    if not m.title.strip(): errs.append({"field": "title", "message": "A title is required."})
    if len(m.title) > 100: errs.append({"field": "title", "message": "Titles can be at most 100 characters."})
    if "<" in m.title or ">" in m.title: errs.append({"field": "title", "message": "Titles cannot contain < or >."})
    if len(m.description.encode("utf-8")) > 5000: errs.append({"field": "description", "message": "Descriptions can be at most 5000 bytes."})
    if "<" in m.description or ">" in m.description: errs.append({"field": "description", "message": "Descriptions cannot contain < or >."})
    if sum(len(t) + (2 if " " in t else 0) for t in m.tags_json) + max(0, len(m.tags_json) - 1) > 500: errs.append({"field": "tags", "message": "Tags exceed YouTube's 500 character limit."})
    if m.category_id not in CATEGORIES: errs.append({"field": "category_id", "message": "Choose a valid category."})
    return errs


def build_context(video: Video) -> MetadataContext:
    return MetadataContext(video.original_filename, video.classification, video.duration_seconds, video.topic or "", video.transcript or "", video.summary or "")


def preferences(db: Session) -> Preferences:
    g = lambda k: ss.get_setting(db, k)  # noqa: E731
    return Preferences(language=g("default_language"), tone=g("creator_tone"), title_style=g("title_style"), creator_name=g("creator_name"),
                       temperature=float(g("ai_temperature")), max_tokens=int(g("ai_max_tokens")))


def _suggestions(g: GeneratedMetadata) -> dict:
    return {"titles": g.titles, "pinned_comment": g.pinned_comment, "thumbnail_concept": g.thumbnail_concept, "thumbnail_texts": g.thumbnail_texts,
            "ai_generated": g.ai_generated, "provider": g.provider}


def generate(db: Session, video: Video, provider=None) -> tuple[VideoMetadata, str | None]:
    """Returns (new metadata version, note). The note explains a fallback (e.g. local model unavailable). Never raises for provider problems."""
    prov = provider or get_provider(db); prefs = preferences(db); ctx = build_context(video); note = None
    try:
        gen = prov.generate_metadata(ctx, prefs)
    except ProviderError as e:
        note = f"The local AI model was unavailable ({e}); a rule-based draft was created instead."
        gen = FallbackProvider().generate_metadata(ctx, prefs)
    except Exception as e:  # noqa: BLE001
        log.exception("AI provider crashed")
        note = "The local AI model failed unexpectedly; a rule-based draft was created instead."
        gen = FallbackProvider().generate_metadata(ctx, prefs)
    fields = dict(title=gen.recommended_title, description=gen.description, tags_json=gen.tags, hashtags_json=gen.hashtags, category_id=gen.category_id)
    cur = latest(db, video.id)
    if cur is not None:        # keep creator-controlled settings across regenerations
        fields.update(language=cur.language, made_for_kids=cur.made_for_kids, contains_synthetic_media=cur.contains_synthetic_media, thumbnail_path=cur.thumbnail_path)
    else:
        fields.update(language=ss.get_setting(db, "default_language"))
    m = _new_version(db, video, fields, manually_edited=False, gen=gen)
    activity_service.record(db, "metadata.generated", f"Generated metadata for {video.original_filename} ({gen.provider})", video_id=video.id,
                            details={"provider": gen.provider, "ai_generated": gen.ai_generated, "fallback_note": note})
    return m, note


def save_edit(db: Session, video: Video, data: dict) -> VideoMetadata:
    cur = latest(db, video.id)
    base = {k: getattr(cur, k) for k in PUBLISHED_FIELDS} if cur else dict(title="", description="", tags_json=[], hashtags_json=[], category_id="22", language=ss.get_setting(db, "default_language"),
                                                                           thumbnail_path=None, made_for_kids=False, contains_synthetic_media=False)
    if "title" in data: base["title"] = clean_text(data["title"])[:200]
    if "description" in data: base["description"] = clean_text(data["description"])
    if "tags" in data: base["tags_json"] = [t for t in dict.fromkeys(clean_tag(t) for t in data["tags"]) if t]
    if "hashtags" in data: base["hashtags_json"] = [h for h in dict.fromkeys(clean_hashtag(h) for h in data["hashtags"]) if h]
    for k in ("category_id", "language", "made_for_kids", "contains_synthetic_media"):
        if k in data and data[k] is not None: base[k] = data[k]
    if "thumbnail_path" in data: base["thumbnail_path"] = data["thumbnail_path"]
    if cur and all(getattr(cur, k) == base[k] for k in PUBLISHED_FIELDS):
        return cur                                       # no-op edit: no new version, approval untouched
    return _new_version(db, video, base, manually_edited=True, gen=None, previous=cur)


def _new_version(db: Session, video: Video, fields: dict, *, manually_edited: bool, gen: GeneratedMetadata | None, previous: VideoMetadata | None = None) -> VideoMetadata:
    previous = previous or latest(db, video.id)
    version = (previous.version if previous else 0) + 1
    m = VideoMetadata(video_id=video.id, version=version, manually_edited=manually_edited, **fields)
    if gen is not None:
        m.ai_provider, m.ai_model, m.generation_prompt, m.generation_timestamp, m.ai_generated = gen.provider, gen.model, gen.prompt, utcnow(), gen.ai_generated
        m.suggestions_json = _suggestions(gen)
    elif previous is not None:      # keep provenance of the generated text this edit is based on
        m.ai_provider, m.ai_model, m.generation_prompt, m.generation_timestamp, m.ai_generated = previous.ai_provider, previous.ai_model, previous.generation_prompt, previous.generation_timestamp, previous.ai_generated
        m.suggestions_json = previous.suggestions_json
    db.add(m)
    invalidated = approval_service.on_metadata_changed(db, video, reason=f"Metadata changed (v{version}); approval must be given again.")
    if video.status in (VideoStatus.IMPORTED.value, VideoStatus.READY_FOR_METADATA.value, VideoStatus.REJECTED.value, VideoStatus.CANCELLED.value, VideoStatus.FAILED.value):
        video.status = VideoStatus.METADATA_READY.value
    activity_service.record(db, "metadata.saved", f"Metadata v{version} saved for {video.original_filename}" + (" (approval invalidated)" if invalidated else ""), video_id=video.id,
                            details={"version": version, "invalidated_approval": invalidated}, commit=False)
    db.commit()
    return m


def set_custom_thumbnail(db: Session, video: Video, src: Path) -> VideoMetadata:
    stored = thumbnail_service.store_custom(src, video.id)
    return save_edit(db, video, {"thumbnail_path": str(stored)})


def select_frame_thumbnail(db: Session, video: Video, at_seconds: float) -> VideoMetadata:
    from ..config import get_settings
    if video.duration_seconds and at_seconds > video.duration_seconds: raise validation("That time is past the end of the video.")
    out = thumbnail_service.extract_frame(Path(video.file_path), get_settings().thumbnails_dir / f"{video.id}-frame-{int(at_seconds * 1000)}.jpg", at_seconds)
    video.thumbnail_path = str(out)
    return save_edit(db, video, {"thumbnail_path": str(out)})


def thumbnail_hash(m: VideoMetadata) -> str | None:
    p = Path(m.thumbnail_path) if m.thumbnail_path else None
    return sha256_file(p) if p and p.exists() else None
