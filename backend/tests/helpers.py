from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.database import SessionLocal
from app.models import ChannelConnection


def connect_channel(status: str = "CONNECTED") -> None:
    with SessionLocal() as db:
        db.add(ChannelConnection(channel_id="UCtest", channel_title="Test Channel", encrypted_token_reference="youtube_token", connection_status=status)); db.commit()


def import_video(client, path: Path, name: str | None = None) -> dict:
    with open(path, "rb") as fh:
        r = client.post("/api/v1/videos/import", files=[("files", (name or path.name, fh, "video/mp4"))])
    assert r.status_code == 200, r.text
    res = r.json()["results"][0]
    assert res["status"] == "imported", res
    return res["video"]


def approve_video(client, vid: str, *, privacy="private", publish_at: datetime | None = None, tz: str | None = "UTC") -> dict:
    params = {"privacy": privacy}
    body = {"privacy": privacy, "confirmed": True}
    if publish_at is not None:
        params["publish_at"] = publish_at.isoformat(); body["publish_at"] = publish_at.isoformat()
    if tz: params["timezone"] = tz; body["timezone"] = tz
    snap = client.get(f"/api/v1/videos/{vid}/review", params=params).json()
    body.update(metadata_version=snap["metadata_version"], fingerprint=snap["fingerprint"])
    return client.post(f"/api/v1/videos/{vid}/approve", json=body)


def ready_video(client, path: Path) -> dict:
    v = import_video(client, path)
    r = client.post(f"/api/v1/videos/{v['id']}/generate-metadata"); assert r.status_code == 200, r.text
    return v
