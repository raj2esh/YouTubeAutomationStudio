"""In-memory YouTube gateway for deterministic tests (NOT a real YouTube upload)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.services.youtube_service import ChannelInfo, SessionExpired


class FakeHandle:
    def __init__(self, yt: "FakeYouTube", total: int, chunk: int, start: int = 0, uri: str | None = None, body: dict | None = None) -> None:
        self.yt, self.total_bytes, self.chunk, self.pos, self.resumable_uri, self.body = yt, total, chunk, start, uri, body or {}
        self.finished_resource = None

    def next_chunk(self):
        if self.finished_resource is not None: return self.total_bytes, self.finished_resource
        if self.resumable_uri is None:
            self.resumable_uri = f"https://upload.fake/session/{len(self.yt.sessions) + 1}?upload_id=SECRET"; self.yt.sessions[self.resumable_uri] = 0
        self.yt.calls += 1
        if self.yt.hook: self.yt.hook(self.yt.calls)
        if self.yt.fail_at and self.yt.calls == self.yt.fail_at[0]:
            exc = self.yt.fail_at[1]; self.yt.fail_at = None
            raise exc
        self.pos = min(self.total_bytes, self.pos + self.chunk); self.yt.sessions[self.resumable_uri] = self.pos
        if self.pos >= self.total_bytes:
            vid = f"yt{len(self.yt.videos) + 1:04d}"
            self.yt.videos[vid] = {"id": vid, "snippet": {"title": self.body["snippet"]["title"]}, "status": {"uploadStatus": "uploaded", "privacyStatus": self.body["status"]["privacyStatus"],
                                                                                                               **({"publishAt": self.body["status"]["publishAt"]} if "publishAt" in self.body["status"] else {})}, "body": self.body}
            return self.pos, self.yt.videos[vid]
        return self.pos, None


class FakeYouTube:
    def __init__(self) -> None:
        self.videos: dict[str, dict] = {}; self.sessions: dict[str, int] = {}; self.calls = 0; self.fail_at: tuple[int, Exception] | None = None
        self.thumbnail_error: Exception | None = None; self.thumbnails: list[str] = []; self.begin_calls = 0; self.expired: set[str] = set(); self.get_video_error: Exception | None = None
        self.hide_from_search = False; self.chunks = 4; self.hook = None

    def channel_info(self): return ChannelInfo("UCtest", "Test Channel", None)

    def begin_insert(self, path: Path, body: dict, chunk_size: int):
        self.begin_calls += 1
        size = path.stat().st_size; return FakeHandle(self, size, max(1, size // self.chunks), body=body)

    def resume_insert(self, path: Path, body: dict, chunk_size: int, session_uri: str):
        if session_uri in self.expired or session_uri not in self.sessions: raise SessionExpired()
        size = path.stat().st_size; return FakeHandle(self, size, max(1, size // self.chunks), start=self.sessions[session_uri], uri=session_uri, body=body)

    def set_thumbnail(self, video_id: str, path: Path):
        if self.thumbnail_error: raise self.thumbnail_error
        self.thumbnails.append(video_id)

    def get_video(self, video_id: str):
        if self.get_video_error: raise self.get_video_error
        return self.videos.get(video_id)

    def find_recent_upload(self, title: str, since: datetime):
        if self.hide_from_search: return None
        return next((v["id"] for v in self.videos.values() if v["snippet"]["title"] == title), None)

    def set_publish_at(self, video_id: str, publish_at: datetime, made_for_kids: bool):
        self.videos[video_id]["status"]["publishAt"] = publish_at.isoformat()
