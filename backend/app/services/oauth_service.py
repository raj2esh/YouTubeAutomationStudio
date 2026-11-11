"""Google OAuth 2.0 (authorization-code flow with PKCE + state, loopback redirect). Tokens are encrypted at rest and never returned to the UI."""
from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Callable

import httpx
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import utcnow
from ..errors import AppError, validation
from ..models import ChannelConnection
from . import activity_service, settings_service as ss
from .youtube_service import AuthExpired, ChannelInfo, RealGateway

SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPES = [SCOPE_UPLOAD, SCOPE_READONLY]       # readonly is only for channels.list(mine=true) identity check + upload reconciliation
TOKEN_KEY = "youtube_token"
_STATE_TTL = 600
_pending: dict[str, dict] = {}                # state -> {verifier, created}; single local process


def client_configured() -> bool:
    return get_settings().secrets_path.is_file()


def _flow(state: str | None = None) -> Flow:
    s = get_settings()
    if not s.secrets_path.is_file():
        raise AppError("Google OAuth credentials are not configured.", "auth", "oauth_not_configured", 409, suggested_action=f"Place your OAuth client JSON at {s.secrets_path} (see docs/GOOGLE_OAUTH_SETUP.md).")
    return Flow.from_client_secrets_file(str(s.secrets_path), scopes=SCOPES, redirect_uri=s.oauth_redirect_uri, state=state, autogenerate_code_verifier=True)


def begin(db: Session, flow_factory: Callable[[str | None], Flow] = _flow) -> str:
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["created"] > _STATE_TTL]: _pending.pop(k, None)
    state = secrets.token_urlsafe(32)
    flow = flow_factory(state)
    url, _ = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true", state=state)
    _pending[state] = {"verifier": flow.code_verifier, "created": now}
    activity_service.record(db, "oauth.begin", "Started YouTube connection")
    return url


def _current(db: Session) -> ChannelConnection | None:
    return db.scalars(select(ChannelConnection).where(ChannelConnection.connection_status != "DISCONNECTED").order_by(ChannelConnection.connected_at.desc())).first()


def complete(db: Session, state: str, code: str, flow_factory: Callable[[str | None], Flow] = _flow, channel_fetcher: Callable[[Credentials], ChannelInfo] | None = None) -> ChannelConnection:
    entry = _pending.pop(state, None)
    if entry is None or time.time() - entry["created"] > _STATE_TTL:
        raise AppError("The sign-in request expired or was not recognised. Start the connection again.", "auth", "oauth_state_invalid", 400, suggested_action="Click Connect YouTube again.")
    flow = flow_factory(state)
    flow.code_verifier = entry["verifier"]
    try:
        flow.fetch_token(code=code)
    except Exception as e:  # noqa: BLE001
        raise AppError("Google did not accept the authorization. Try connecting again.", "auth", "oauth_exchange_failed", 400) from e
    creds = flow.credentials
    granted = set(creds.scopes or [])
    if SCOPE_UPLOAD not in granted:
        raise AppError("The upload permission was not granted, so uploading is not possible.", "auth", "scope_missing", 400, suggested_action="Connect again and allow uploading videos.")
    if not creds.refresh_token:
        raise AppError("Google did not return a refresh token. Remove the app from your Google account permissions and connect again.", "auth", "no_refresh_token", 400)
    info = (channel_fetcher or (lambda c: RealGateway(c).channel_info()))(creds)
    ss.set_setting(db, TOKEN_KEY, json.loads(creds.to_json()), encrypted=True, commit=False)
    for old in db.scalars(select(ChannelConnection).where(ChannelConnection.connection_status != "DISCONNECTED")): old.connection_status = "DISCONNECTED"
    conn = ChannelConnection(channel_id=info.channel_id, channel_title=info.title, channel_thumbnail=info.thumbnail, encrypted_token_reference=TOKEN_KEY, scopes=" ".join(sorted(granted)),
                             connection_status="CONNECTED", last_verified_at=utcnow())
    db.add(conn)
    activity_service.record(db, "oauth.connected", f"Connected YouTube channel '{info.title}'", details={"channel_id": info.channel_id}, commit=False)
    db.commit()
    return conn


def status(db: Session) -> dict:
    c = _current(db); s = get_settings()
    base = {"client_configured": client_configured(), "client_secrets_path": str(s.secrets_path), "connected": False, "status": "NOT_CONNECTED", "scopes": SCOPES}
    if c is None: return base
    return {**base, "connected": c.connection_status == "CONNECTED", "status": c.connection_status, "channel": {"id": c.channel_id, "title": c.channel_title, "thumbnail": c.channel_thumbnail},
            "connected_at": c.connected_at.isoformat(), "last_verified_at": c.last_verified_at.isoformat() if c.last_verified_at else None}


def is_connected(db: Session) -> bool:
    c = _current(db)
    return c is not None and c.connection_status == "CONNECTED"


def get_credentials(db: Session) -> Credentials:
    """Load + refresh stored credentials. Raises AuthExpired (and marks the connection) when authorisation is gone."""
    c = _current(db)
    if c is None or c.connection_status == "DISCONNECTED": raise AuthExpired()
    try: data = ss.get_setting(db, TOKEN_KEY, default={})
    except Exception as e: raise AppError("Stored YouTube credentials cannot be decrypted (encryption key changed?).", "auth", "token_undecryptable", 500, suggested_action="Reconnect your channel.") from e
    if not data: raise AuthExpired()
    creds = Credentials.from_authorized_user_info(data, SCOPES)
    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError as e:
            mark_status(db, "REVOKED" if "invalid_grant" in str(e) else "EXPIRED")
            raise AuthExpired() from e
        ss.set_setting(db, TOKEN_KEY, json.loads(creds.to_json()), encrypted=True)
    c.last_verified_at = utcnow(); db.commit()
    return creds


def mark_status(db: Session, new_status: str) -> None:
    c = _current(db)
    if c and c.connection_status != new_status:
        c.connection_status = new_status
        activity_service.record(db, "oauth.status", f"YouTube connection is now {new_status}", commit=False)
        db.commit()


def disconnect(db: Session, revoke: Callable[[str], None] | None = None) -> None:
    """Remove the stored token (after a best-effort revoke at Google) and stop future uploads."""
    c = _current(db)
    data = None
    try: data = ss.get_setting(db, TOKEN_KEY, default={})
    except Exception: pass  # noqa: BLE001
    tok = (data or {}).get("refresh_token") or (data or {}).get("token")
    if tok:
        try: (revoke or _revoke)(tok)
        except Exception: pass  # noqa: BLE001  (local removal must succeed even offline)
    ss.delete_setting(db, TOKEN_KEY)
    if c: c.connection_status = "DISCONNECTED"
    activity_service.record(db, "oauth.disconnected", "Disconnected YouTube channel; future uploads are paused until you reconnect.", commit=False)
    db.commit()


def _revoke(token: str) -> None:
    httpx.post("https://oauth2.googleapis.com/revoke", params={"token": token}, headers={"content-type": "application/x-www-form-urlencoded"}, timeout=10)
