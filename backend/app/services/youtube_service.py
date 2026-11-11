"""YouTube Data API v3 gateway (official API only; no browser automation) and error classification.

The gateway is a small interface so the upload engine can be tested with a fake. RealGateway wraps google-api-python-client:
videos.insert (resumable), thumbnails.set, videos.list, videos.update, channels.list, playlistItems.list."""
from __future__ import annotations

import json
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import httplib2
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from ..errors import AppError


# ---------------------------------------------------------------------------------------------------- error taxonomy
class SessionExpired(Exception):
    """The resumable upload session no longer exists on YouTube's side (HTTP 404/410)."""


class AuthExpired(Exception):
    """OAuth credentials are invalid, expired or revoked."""


@dataclass
class Classified:
    category: str          # network | quota | auth | metadata | media | session | api | internal
    code: str
    retryable: bool
    message: str
    action: str
    permanent: bool = False


TRANSIENT_STATUS = {429, 500, 502, 503, 504}
QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded", "uploadLimitExceeded"}
METADATA_REASONS = {"invalidTitle", "invalidDescription", "invalidTags", "invalidCategoryId", "invalidVideoMetadata", "invalidPublishAt", "invalidFilename", "invalidRecordingDetails",
                    "defaultLanguageNotSupported", "invalidVideoMetadataCategory", "forbiddenPrivacySetting", "mediaBodyRequired", "invalidLanguage"}
AUTH_REASONS = {"authError", "invalidCredentials", "unauthorized", "insufficientPermissions", "forbidden"}


def http_reason(e: HttpError) -> str:
    try:
        data = json.loads(e.content.decode("utf-8"))
        errs = data.get("error", {}).get("errors") or []
        if errs: return errs[0].get("reason", "")
        return data.get("error", {}).get("status", "") or ""
    except Exception:  # noqa: BLE001
        return ""


def classify(exc: BaseException) -> Classified:
    from ..security.encryption import KeyMissingError
    if isinstance(exc, KeyMissingError):
        return Classified("auth", "key_missing", False, "The local encryption key is missing or changed, so stored YouTube credentials cannot be read.", "Restore the key file or reconnect your channel.", permanent=True)
    if isinstance(exc, AuthExpired):
        return Classified("auth", "auth_expired", False, "Your YouTube connection has expired. Reconnect your channel.", "Reconnect your YouTube channel in YouTube Channel settings.")
    if isinstance(exc, SessionExpired):
        return Classified("session", "session_expired", True, "The upload session expired; it will be reconciled and restarted if needed.", "No action needed.")
    if isinstance(exc, AppError) and exc.category in ("media", "metadata"):
        return Classified(exc.category, exc.code, False, exc.message, exc.suggested_action or "Review the video.", permanent=True)
    if isinstance(exc, FileNotFoundError):
        return Classified("media", "source_missing", False, "The source video could not be found.", "Restore the file in the library, then retry.", permanent=True)
    if isinstance(exc, HttpError):
        status, reason = exc.resp.status, http_reason(exc)
        if reason in QUOTA_REASONS or (status == 403 and "quota" in reason.lower()):
            code = "upload_limit" if reason == "uploadLimitExceeded" else "quota_exceeded"
            msg = "YouTube's daily upload limit for this channel was reached. Uploading will remain paused." if code == "upload_limit" else "YouTube API quota is exhausted. Uploading will remain paused."
            return Classified("quota", code, True, msg, "Uploads resume automatically after the quota resets (midnight Pacific Time).")
        if status in (401,) or reason in AUTH_REASONS and status in (401, 403):
            if reason == "forbidden" and status == 403:
                return Classified("auth", "forbidden", False, "YouTube refused this request (403). The channel may not be allowed to upload.", "Check channel verification/status in YouTube Studio.", permanent=True)
            return Classified("auth", "auth_expired", False, "Your YouTube connection has expired. Reconnect your channel.", "Reconnect your YouTube channel in YouTube Channel settings.")
        if status in TRANSIENT_STATUS:
            return Classified("network", f"http_{status}", True, "YouTube is temporarily unavailable. The upload will be retried.", "No action needed.")
        if status in (404, 410) and reason in ("", "notFound", "videoNotFound", "uploadSessionNotFound"):
            return Classified("session", "session_expired", True, "The upload session expired; it will be reconciled and restarted if needed.", "No action needed.")
        if status == 400 or reason in METADATA_REASONS:
            return Classified("metadata", reason or "invalid_request", False, "Your video metadata is invalid. Review the highlighted fields.", "Edit the metadata and approve again.", permanent=True)
        return Classified("api", reason or f"http_{status}", False, f"YouTube rejected the request ({status}{', ' + reason if reason else ''}).", "Review the error details and retry.", permanent=True)
    if isinstance(exc, (socket.timeout, TimeoutError, ConnectionError, ssl.SSLError, httplib2.HttpLib2Error, OSError)) and not isinstance(exc, FileNotFoundError):
        return Classified("network", "network_error", True, "Connection interrupted. The upload will resume when possible.", "No action needed.")
    return Classified("internal", "unexpected_error", False, "An unexpected error stopped this upload.", "Check the local log (storage/logs) and retry.", permanent=True)


def next_quota_reset(now: datetime | None = None) -> datetime:
    """YouTube quota resets at midnight Pacific Time."""
    now = now or datetime.now(timezone.utc)
    pt = ZoneInfo("America/Los_Angeles")
    local = now.astimezone(pt)
    reset = (local + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
    return reset.astimezone(timezone.utc)


# ---------------------------------------------------------------------------------------------------- gateway interface
@dataclass
class ChannelInfo:
    channel_id: str
    title: str
    thumbnail: str | None


class UploadHandle(Protocol):
    resumable_uri: str | None
    total_bytes: int
    def next_chunk(self) -> tuple[int, dict | None]:
        """Send the next chunk. Returns (bytes_received_so_far, response_resource_or_None). Raises on failure."""


class YouTubeGateway(Protocol):
    def channel_info(self) -> ChannelInfo: ...
    def begin_insert(self, path: Path, body: dict, chunk_size: int) -> UploadHandle: ...
    def resume_insert(self, path: Path, body: dict, chunk_size: int, session_uri: str) -> UploadHandle:
        """Query the session for the real offset. May raise SessionExpired. May return a handle whose first next_chunk() yields the finished resource."""
    def set_thumbnail(self, video_id: str, path: Path) -> None: ...
    def get_video(self, video_id: str) -> dict | None: ...
    def find_recent_upload(self, title: str, since: datetime) -> str | None: ...
    def set_publish_at(self, video_id: str, publish_at: datetime, made_for_kids: bool) -> None: ...


def build_insert_body(title: str, description: str, tags: list[str], category_id: str, language: str, privacy: str, publish_at: datetime | None,
                      made_for_kids: bool, synthetic: bool) -> dict:
    status: dict[str, Any] = {"privacyStatus": "private" if publish_at else privacy, "selfDeclaredMadeForKids": made_for_kids, "containsSyntheticMedia": synthetic}
    if publish_at: status["publishAt"] = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    snippet = {"title": title, "description": description, "tags": tags, "categoryId": category_id}
    if language: snippet["defaultLanguage"] = language; snippet["defaultAudioLanguage"] = language
    return {"snippet": snippet, "status": status}


class _RealHandle:
    def __init__(self, request, http, total: int) -> None:
        self.request, self.http, self.total_bytes = request, http, total
        self._done_response: dict | None = None

    @property
    def resumable_uri(self) -> str | None:
        return self.request.resumable_uri

    def restore(self, session_uri: str) -> None:
        """Ask YouTube how many bytes it already has (PUT Content-Range: bytes */total), then continue from there."""
        resp, content = self.http.request(session_uri, method="PUT", headers={"Content-Length": "0", "Content-Range": f"bytes */{self.total_bytes}"})
        status = int(resp.status)
        if status in (404, 410): raise SessionExpired()
        if status in (200, 201):
            try: self._done_response = json.loads(content.decode("utf-8"))
            except Exception:  # noqa: BLE001
                raise SessionExpired()
            return
        if status == 308:
            rng = resp.get("range")
            self.request.resumable_uri = session_uri
            self.request.resumable_progress = int(rng.split("-")[1]) + 1 if rng else 0
            return
        raise HttpError(resp, content)

    def next_chunk(self) -> tuple[int, dict | None]:
        if self._done_response is not None: return self.total_bytes, self._done_response
        status, response = self.request.next_chunk(num_retries=3)
        sent = int(status.resumable_progress) if status else self.total_bytes
        return sent, response


class RealGateway:
    def __init__(self, credentials) -> None:  # noqa: ANN001
        import google_auth_httplib2
        self._creds = credentials
        self._http = google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=60))
        self._yt = build("youtube", "v3", http=self._http, cache_discovery=False)

    def channel_info(self) -> ChannelInfo:
        r = self._yt.channels().list(part="snippet", mine=True).execute(num_retries=2)
        items = r.get("items") or []
        if not items: raise AppError("This Google account has no YouTube channel.", "auth", "no_channel", 409, suggested_action="Create a YouTube channel, then reconnect.")
        it = items[0]
        thumbs = it["snippet"].get("thumbnails", {})
        return ChannelInfo(it["id"], it["snippet"]["title"], (thumbs.get("default") or thumbs.get("medium") or {}).get("url"))

    def _request(self, path: Path, body: dict, chunk_size: int):
        media = MediaFileUpload(str(path), mimetype="application/octet-stream", chunksize=chunk_size, resumable=True)   # streamed in chunks, never loaded whole
        return self._yt.videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=False), path.stat().st_size

    def begin_insert(self, path: Path, body: dict, chunk_size: int) -> _RealHandle:
        req, total = self._request(path, body, chunk_size)
        return _RealHandle(req, self._http, total)

    def resume_insert(self, path: Path, body: dict, chunk_size: int, session_uri: str) -> _RealHandle:
        req, total = self._request(path, body, chunk_size)
        h = _RealHandle(req, self._http, total); h.restore(session_uri); return h

    def set_thumbnail(self, video_id: str, path: Path) -> None:
        mt = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        from googleapiclient.http import MediaFileUpload as MFU
        self._yt.thumbnails().set(videoId=video_id, media_body=MFU(str(path), mimetype=mt)).execute(num_retries=3)

    def get_video(self, video_id: str) -> dict | None:
        r = self._yt.videos().list(part="status,snippet", id=video_id).execute(num_retries=3)
        items = r.get("items") or []
        return items[0] if items else None

    def find_recent_upload(self, title: str, since: datetime) -> str | None:
        ch = self._yt.channels().list(part="contentDetails", mine=True).execute(num_retries=3)
        uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        r = self._yt.playlistItems().list(part="snippet", playlistId=uploads, maxResults=15).execute(num_retries=3)
        for it in r.get("items", []):
            sn = it["snippet"]
            try: published = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
            except (KeyError, ValueError): continue
            if sn.get("title") == title and published >= since - timedelta(minutes=5):
                return sn["resourceId"]["videoId"]
        return None

    def set_publish_at(self, video_id: str, publish_at: datetime, made_for_kids: bool) -> None:
        body = {"id": video_id, "status": {"privacyStatus": "private", "publishAt": publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "selfDeclaredMadeForKids": made_for_kids}}
        self._yt.videos().update(part="status", body=body).execute(num_retries=3)
