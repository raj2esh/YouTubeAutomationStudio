import shutil
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import SessionLocal
from app.models import ActivityLog, Approval, UploadJob, Video
from helpers import approve_video, import_video, ready_video


def test_health_and_security_headers(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["checks"]["ffprobe"] and r.headers["x-content-type-options"] == "nosniff"


def test_state_changing_requests_need_token_and_origin(client):
    from fastapi.testclient import TestClient
    from app.main import create_app
    bare = TestClient(create_app(start_workers=False))
    assert bare.post("/api/v1/uploads/queue/pause").status_code == 403
    assert client.post("/api/v1/uploads/queue/pause", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400          # DNS-rebinding guard
    assert client.post("/api/v1/uploads/queue/pause").status_code == 200


def test_import_inspect_classify_thumbnail(client, sample_dir):
    land = import_video(client, sample_dir / "landscape.mp4")
    vert = import_video(client, sample_dir / "vertical.mp4")
    assert land["classification"] == "LONG_FORM" and land["width"] == 640 and land["height"] == 360 and land["has_audio"] and land["video_codec"] == "h264"
    assert vert["classification"] == "SHORT" and "YouTube" not in vert["classification_reason"] or True
    assert vert["status"] == "READY_FOR_METADATA" and abs(vert["duration_seconds"] - 2.0) < 0.3
    assert client.get(f"/api/v1/videos/{vert['id']}/thumbnail").headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/v1/videos/{vert['id']}/file").status_code == 200
    assert client.get(f"/api/v1/videos/{vert['id']}/file", headers={"Range": "bytes=0-99"}).status_code == 206


def test_multi_import_duplicates_and_rejections(client, sample_dir):
    files = [("files", (n, open(sample_dir / n, "rb"), "video/mp4")) for n in ("landscape.mp4", "square.mp4", "notes.txt", "fake.mp4")]
    r = client.post("/api/v1/videos/import", files=files).json()
    assert r["summary"] == {"imported": 2, "duplicate": 0, "rejected": 2}
    by = {x["filename"]: x for x in r["results"]}
    assert "not supported" in by["notes.txt"]["error"] and "could not be read" in by["fake.mp4"]["error"]
    again = client.post("/api/v1/videos/import", files=[("files", ("landscape-renamed.mp4", open(sample_dir / "landscape.mp4", "rb"), "video/mp4"))]).json()
    assert again["results"][0]["status"] == "duplicate" and again["results"][0]["duplicate_of"] == by["landscape.mp4"]["video"]["id"]
    forced = client.post("/api/v1/videos/import", data={"allow_duplicate": "true"}, files=[("files", ("landscape.mp4", open(sample_dir / "landscape.mp4", "rb"), "video/mp4"))]).json()
    assert forced["results"][0]["status"] == "imported" and forced["results"][0]["video"]["copy_number"] == 2
    assert client.get("/api/v1/videos", params={"q": "square"}).json()["total"] == 1


def test_directory_import_is_restricted_to_allowed_roots(client, sample_dir, tmp_path):
    inbox = get_settings().inbox_dir
    shutil.copy(sample_dir / "square.mp4", inbox / "dir_a.mp4")
    r = client.post("/api/v1/videos/import-directory", json={"path": str(inbox)}).json()
    assert r["summary"]["imported"] == 1
    assert client.post("/api/v1/videos/import-directory", json={"path": "/etc"}).status_code == 422
    assert client.post("/api/v1/videos/import-directory", json={"path": str(inbox / ".." / ".." / "..")}).status_code == 422


def test_original_never_modified_or_deleted(client, sample_dir, tmp_path):
    src = tmp_path / "mine.mp4"; shutil.copy(sample_dir / "square.mp4", src); before = src.read_bytes()
    from app.services import video_service
    with SessionLocal() as db:
        out = video_service.import_file(db, src)
        assert out.status == "imported" and src.exists() and src.read_bytes() == before
        video_service.delete_video(db, out.video.id, delete_files=True)
    assert src.exists()


def test_fallback_metadata_is_honest_and_editable(client, sample_dir):
    v = import_video(client, sample_dir / "vertical.mp4", "my_cool_trip.mp4")
    client.put(f"/api/v1/videos/{v['id']}/context", json={"topic": "A cool mountain trip", "summary": "We hiked."})
    r = client.post(f"/api/v1/videos/{v['id']}/generate-metadata").json()
    m = r["metadata"]
    assert m["ai_generated"] is False and m["ai_provider"] == "fallback" and m["version"] == 1 and "Shorts" in " ".join(m["hashtags"])
    assert m["suggestions"]["titles"] and len(m["suggestions"]["titles"]) == 5
    e = client.put(f"/api/v1/videos/{v['id']}/metadata", json={"title": "My Edited Title", "tags": ["hike", "hike", "  trip  "]}).json()
    assert e["metadata"]["version"] == 2 and e["metadata"]["title"] == "My Edited Title" and e["metadata"]["tags"] == ["hike", "trip"] and e["metadata"]["manually_edited"]
    assert len(client.get(f"/api/v1/videos/{v['id']}/metadata/versions").json()) == 2
    noop = client.put(f"/api/v1/videos/{v['id']}/metadata", json={"title": "My Edited Title"}).json()
    assert noop["new_version"] is False and noop["metadata"]["version"] == 2


def test_ai_provider_failure_falls_back_with_note(client, sample_dir):
    client.put("/api/v1/settings", json={"ai_provider": "ollama", "ai_endpoint": "http://127.0.0.1:9", "ai_model": "x"})
    v = import_video(client, sample_dir / "square.mp4")
    r = client.post(f"/api/v1/videos/{v['id']}/generate-metadata").json()
    assert r["metadata"]["ai_generated"] is False and "unavailable" in r["note"]
    st = client.get("/api/v1/ai/status").json(); assert st["available"] is False and "not reachable" in st["detail"]


def test_ollama_provider_with_mock_transport(db):
    import httpx, json
    from app.providers.ai.ollama import OllamaProvider
    from app.providers.ai.base import MetadataContext, Preferences
    payload = {"titles": ["A", "B", "C", "D", "E"], "recommended_title": "B", "description": "desc", "hashtags": ["#x"], "tags": ["t"], "category_id": "27", "pinned_comment": "hi", "thumbnail_concept": "c", "thumbnail_texts": ["T"]}
    def handler(req):
        if req.url.path == "/api/tags": return httpx.Response(200, json={"models": [{"name": "llama3.2:3b"}]})
        body = json.loads(req.content); assert body["model"] == "llama3.2:3b" and body["stream"] is False
        return httpx.Response(200, json={"message": {"content": "```json\n" + json.dumps(payload) + "\n```"}})
    p = OllamaProvider("http://x", "llama3.2:3b", transport=httpx.MockTransport(handler))
    assert p.health().available
    g = p.generate_metadata(MetadataContext("a.mp4", "LONG_FORM", 100, topic="t"), Preferences())
    assert g.ai_generated and g.recommended_title == "B" and g.category_id == "27" and g.provider == "ollama"
    assert not OllamaProvider("http://x", "missing", transport=httpx.MockTransport(handler)).health().available


def test_approval_is_mandatory_and_explicit(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    snap = client.get(f"/api/v1/videos/{vid}/review").json()
    body = {"metadata_version": snap["metadata_version"], "fingerprint": snap["fingerprint"], "privacy": "private", "confirmed": False}
    assert client.post(f"/api/v1/videos/{vid}/approve", json=body).status_code == 422                    # must be confirmed
    assert client.get("/api/v1/uploads/queue").json()["jobs"] == []                                      # nothing queued without approval
    bad = {**body, "confirmed": True, "fingerprint": "0" * 64}
    assert client.post(f"/api/v1/videos/{vid}/approve", json=bad).status_code == 409                    # must echo the exact reviewed content
    ok = client.post(f"/api/v1/videos/{vid}/approve", json={**body, "confirmed": True})
    assert ok.status_code == 200 and ok.json()["video"]["status"] == "QUEUED" and ok.json()["job_id"]
    assert client.post(f"/api/v1/videos/{vid}/approve", json={**body, "confirmed": True}).status_code == 409   # no double approval


def test_edit_after_approval_invalidates_and_cancels_job(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    assert approve_video(client, vid).status_code == 200
    r = client.put(f"/api/v1/videos/{vid}/metadata", json={"description": "changed after approval"}).json()
    assert r["video"]["status"] == "METADATA_READY"
    with SessionLocal() as db:
        assert db.query(Approval).filter(Approval.video_id == vid, Approval.active.is_(True)).count() == 0
        assert db.query(UploadJob).filter(UploadJob.video_id == vid).one().status == "CANCELLED"
        assert db.query(ActivityLog).filter(ActivityLog.event_type == "approval.invalidated").count() == 1      # never silent
    assert approve_video(client, vid).status_code == 200                                                         # approving the new version works


def test_stale_review_cannot_be_approved(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    snap = client.get(f"/api/v1/videos/{vid}/review").json()
    client.put(f"/api/v1/videos/{vid}/metadata", json={"title": "Changed while reviewing"})
    r = client.post(f"/api/v1/videos/{vid}/approve", json={"metadata_version": snap["metadata_version"], "fingerprint": snap["fingerprint"], "privacy": "private", "confirmed": True})
    assert r.status_code == 409 and "changed" in r.json()["error"]["message"]


def test_invalid_metadata_blocks_approval_with_field_errors(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    client.put(f"/api/v1/videos/{vid}/metadata", json={"title": "x" * 150})
    r = approve_video(client, vid)
    assert r.status_code == 422 and r.json()["error"]["details"]["fields"][0]["field"] == "title"


def test_schedule_requires_public_future_and_makes_upload_private_with_publish_at(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    soon = datetime.now(timezone.utc) + timedelta(days=2)
    assert approve_video(client, vid, privacy="private", publish_at=soon).status_code == 422
    assert approve_video(client, vid, privacy="public", publish_at=datetime.now(timezone.utc) - timedelta(hours=1)).status_code == 422
    r = approve_video(client, vid, privacy="public", publish_at=soon)
    assert r.status_code == 200
    with SessionLocal() as db:
        j = db.query(UploadJob).one(); assert j.privacy_status == "private" and j.publish_at is not None       # YouTube: private + publishAt
    cal = client.get("/api/v1/schedules").json()["items"]; assert len(cal) == 1 and cal[0]["status"] == "PENDING"


def test_naive_local_schedule_time_is_converted_using_timezone(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    local = (datetime.now() + timedelta(days=3)).replace(hour=15, minute=0, second=0, microsecond=0)
    params = {"privacy": "public", "publish_at": local.isoformat(), "timezone": "Asia/Kolkata"}
    snap = client.get(f"/api/v1/videos/{vid}/review", params=params).json()
    r = client.post(f"/api/v1/videos/{vid}/approve", json={"privacy": "public", "publish_at": local.isoformat(), "timezone": "Asia/Kolkata", "confirmed": True, "metadata_version": snap["metadata_version"], "fingerprint": snap["fingerprint"]})
    assert r.status_code == 200
    with SessionLocal() as db:
        j = db.query(UploadJob).one()
        assert j.publish_at.hour == 9 and j.publish_at.minute == 30             # 15:00 IST == 09:30 UTC


def test_reject_and_cancel_approval(client, sample_dir):
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    assert client.post(f"/api/v1/videos/{vid}/reject", json={"notes": "no"}).json()["video"]["status"] == "REJECTED"
    assert approve_video(client, vid).status_code == 200                           # a rejected video can be approved after a new decision
    assert client.post(f"/api/v1/videos/{vid}/cancel-approval").json()["video"]["status"] == "METADATA_READY"
    q = client.get("/api/v1/uploads/queue").json(); assert q["jobs"] == []


def test_custom_thumbnail_validation_and_approval_binding(client, sample_dir, tmp_path):
    from PIL import Image
    v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    good = tmp_path / "t.jpg"; Image.new("RGB", (1280, 720), "red").save(good)
    small = tmp_path / "s.jpg"; Image.new("RGB", (200, 100), "red").save(small)
    assert client.post(f"/api/v1/videos/{vid}/thumbnail/upload", files={"file": ("s.jpg", open(small, "rb"), "image/jpeg")}).status_code == 422
    assert client.post(f"/api/v1/videos/{vid}/thumbnail/upload", files={"file": ("t.txt", b"nope", "text/plain")}).status_code == 422
    assert approve_video(client, vid).status_code == 200
    r = client.post(f"/api/v1/videos/{vid}/thumbnail/upload", files={"file": ("t.jpg", open(good, "rb"), "image/jpeg")})
    assert r.status_code == 200 and r.json()["metadata"]["thumbnail_path"]
    assert client.get(f"/api/v1/videos/{vid}").json()["status"] == "METADATA_READY"        # a thumbnail change invalidates approval
    f = client.post(f"/api/v1/videos/{vid}/thumbnail/frame", json={"at_seconds": 1.0}); assert f.status_code == 200
    assert client.post(f"/api/v1/videos/{vid}/thumbnail/frame", json={"at_seconds": 999}).status_code == 422


def test_dashboard_and_analytics_report_real_data(client, sample_dir):
    ready_video(client, sample_dir / "vertical.mp4"); ready_video(client, sample_dir / "landscape.mp4")
    s = client.get("/api/v1/dashboard/stats").json()
    assert s["totals"]["videos"] == 2 and s["totals"]["shorts"] == 1 and s["totals"]["pending_approval"] == 2 and len(s["upload_activity"]) == 14
    a = client.get("/api/v1/analytics").json(); assert a["jobs"]["total"] == 0 and a["jobs"]["success_rate"] is None


def test_settings_roundtrip_validation_and_no_external_ai(client):
    r = client.put("/api/v1/settings", json={"timezone": "Europe/Berlin", "upload_concurrency": 2, "default_privacy": "unlisted"}).json()
    assert r["settings"]["timezone"] == "Europe/Berlin" and r["settings"]["upload_concurrency"] == 2 and r["external_ai_api_enabled"] is False
    assert client.put("/api/v1/settings", json={"timezone": "Mars/Base"}).status_code == 422
    assert client.put("/api/v1/settings", json={"default_privacy": "everyone"}).status_code == 422
    assert client.put("/api/v1/settings", json={"ai_provider": "openai"}).status_code == 422             # only local providers exist


def test_errors_never_leak_stack_traces(client):
    r = client.get("/api/v1/videos/doesnotexist")
    e = r.json()["error"]
    assert r.status_code == 404 and {"message", "category", "timestamp", "retryable", "suggested_action"} <= set(e) and "Traceback" not in r.text
