"""Key/value application settings. Non-secret values are JSON; secrets are stored Fernet-encrypted."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AppSetting
from ..security.encryption import Cipher, KeyMissingError, load_cipher

DEFAULTS: dict[str, Any] = {
    "storage_dir": None,
    "default_language": "en", "default_privacy": "private", "timezone": "UTC",
    "upload_concurrency": 1, "chunk_size_mb": 8, "max_attempts": 5, "queue_paused": False, "auto_upload_after_approval": True,
    "ai_provider": "fallback", "ai_endpoint": "http://127.0.0.1:11434", "ai_model": "", "ai_temperature": 0.6, "ai_max_tokens": 1200,
    "ai_timeout_seconds": 120, "creator_tone": "clear, friendly and informative", "title_style": "curiosity-driven but honest",
    "creator_name": "", "onboarding_complete": False, "import_roots": [],
}
PUBLIC_KEYS = set(DEFAULTS)

_cipher: Cipher | None = None


def get_cipher(create_if_missing: bool = True) -> Cipher:
    global _cipher
    if _cipher is None:
        s = get_settings()
        _cipher = load_cipher(s.encryption_key, s.key_path, create_if_missing=create_if_missing)
    return _cipher


def ensure_key(db: Session) -> None:
    """Startup: create the encryption key ONLY on a first run with no encrypted data. If a key is missing while encrypted data exists,
    raise instead of silently generating a new one (which would make stored tokens unreadable)."""
    from sqlalchemy import select
    from ..models import ChannelConnection, UploadJob
    s = get_settings()
    if s.encryption_key or s.key_path.exists():
        get_cipher(False); return
    has_data = bool(db.scalar(select(AppSetting.key).where(AppSetting.encrypted.is_(True)).limit(1))
                    or db.scalar(select(UploadJob.id).where(UploadJob.resumable_session_reference.is_not(None)).limit(1))
                    or db.scalar(select(ChannelConnection.id).limit(1)))
    get_cipher(create_if_missing=not has_data)


def reset_cipher() -> None:
    global _cipher
    _cipher = None


def get_setting(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(AppSetting, key)
    if row is None:
        return DEFAULTS.get(key, default) if default is None else default
    raw = get_cipher(False).decrypt(row.value) if row.encrypted else row.value
    return json.loads(raw)


def set_setting(db: Session, key: str, value: Any, *, encrypted: bool = False, commit: bool = True) -> None:
    raw = json.dumps(value)
    if encrypted: raw = get_cipher(True).encrypt(raw)
    row = db.get(AppSetting, key)
    if row is None: db.add(AppSetting(key=key, value=raw, encrypted=encrypted))
    else: row.value, row.encrypted = raw, encrypted
    if commit: db.commit()


def delete_setting(db: Session, key: str) -> None:
    row = db.get(AppSetting, key)
    if row is not None:
        db.delete(row); db.commit()


def all_public(db: Session) -> dict[str, Any]:
    return {k: get_setting(db, k) for k in DEFAULTS}


__all__ = ["get_setting", "set_setting", "delete_setting", "all_public", "get_cipher", "reset_cipher", "KeyMissingError", "PUBLIC_KEYS", "DEFAULTS"]
