"""Upload engine tests with a FAKE YouTube gateway. These prove the state machine, not real YouTube behaviour."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from googleapiclient.errors import HttpError
import httplib2

from app.database import SessionLocal
from app.models import ActivityLog, ChannelConnection, JobStatus, UploadJob, Video
from app.services import approval_service, queue_service, recovery_service, settings_service as ss, upload_service
from fakes import FakeYouTube
from helpers import approve_video, connect_channel, ready_video


def http(status, reason):
    return HttpError(httplib2.Response({"status": status}), json.dumps({"error": {"errors": [{"reason": reason}]}}).encode())


@pytest.fixture
def yt():
    return FakeYouTube()


def runner(yt):
    return lambda job_id: upload_service.run_job(job_id, lambda db: yt, sleep=lambda s: None)


def setup_job(client, sample_dir, name="landscape.mp4", **kw):
    v = ready_video(client, sample_dir / name)
    r = approve_video(client, v["id"], **kw); assert r.status_code == 200, r.text
    return v["id"], r.json()["job_id"]


def claim(concurrency=1):
    with SessionLocal() as db:
        j = queue_service.claim_next(db, concurrency)
        return j.id if j else None


def job(jid):
    with SessionLocal() as db:
        db.expire_all(); j = db.get(UploadJob, jid); db.refresh(j); db.expunge(j); return j


def vstatus(vid):
    with SessionLocal() as db: return db.get(Video, vid).status


def test_happy_path_private(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    assert claim() == jid
    assert runner(yt)(jid) == "COMPLETED"
    j = job(jid)
    assert j.youtube_video_id == "yt0001" and j.progress_percent == 100 and j.bytes_uploaded == j.total_bytes and j.resumable_session_reference is None and j.upload_finished
    assert vstatus(vid) == "UPLOADED" and len(yt.videos) == 1
    body = yt.videos["yt0001"]["body"]
    assert body["status"]["privacyStatus"] == "private" and "publishAt" not in body["status"] and body["status"]["selfDeclaredMadeForKids"] is False
    assert client.get(f"/api/v1/videos/{vid}").json()["youtube_url"].endswith("yt0001")


def test_public_is_published_only_after_verification_and_scheduled_is_scheduled(client, sample_dir, yt):
    connect_channel()
    vid, jid = setup_job(client, sample_dir, privacy="public"); claim(); runner(yt)(jid)
    assert vstatus(vid) == "PUBLISHED"
    vid2, jid2 = setup_job(client, sample_dir, "vertical.mp4", privacy="public", publish_at=datetime.now(timezone.utc) + timedelta(days=1)); claim(); runner(yt)(jid2)
    assert vstatus(vid2) == "SCHEDULED"
    b = yt.videos["yt0002"]["body"]["status"]; assert b["privacyStatus"] == "private" and b["publishAt"].endswith(".000Z")
    # verification unavailable -> never claims PUBLISHED
    yt2 = FakeYouTube(); yt2.get_video_error = http(503, "backendError")
    vid3, jid3 = setup_job(client, sample_dir, "square.mp4", privacy="public"); claim(); runner(yt2)(jid3)
    assert vstatus(vid3) == "UPLOADED" and job(jid3).status == "COMPLETED"


def test_unapproved_or_tampered_job_never_uploads(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    with SessionLocal() as db:                                   # tamper: approval fingerprint no longer matches
        from app.models import Approval
        ap = db.query(Approval).filter(Approval.video_id == vid).one(); ap.approval_fingerprint = "f" * 64; db.commit()
    claim(); assert runner(yt)(jid) == "FAILED"
    assert yt.begin_calls == 0 and job(jid).error_code == "approval_invalid" and vstatus(vid) == "FAILED"
    with SessionLocal() as db:
        from app.models import Approval
        db.query(Approval).filter(Approval.video_id == vid).delete(); db.commit()        # approval removed entirely
    with SessionLocal() as db:
        j = db.get(UploadJob, jid); j.status = "QUEUED"; j.approval_id = None; db.commit()
    claim(); assert runner(yt)(jid) == "FAILED" and yt.begin_calls == 0


def test_job_without_connection_is_not_claimed(client, sample_dir):
    vid, jid = setup_job(client, sample_dir)
    assert claim() is None                                        # not connected: uploading stays locked
    connect_channel(); assert claim() == jid


def test_paused_queue_and_concurrency_and_same_file_exclusion(client, sample_dir):
    connect_channel(); vid1, j1 = setup_job(client, sample_dir); vid2, j2 = setup_job(client, sample_dir, "vertical.mp4")
    with SessionLocal() as db: queue_service.set_queue_paused(db, True)
    assert claim() is None
    with SessionLocal() as db: queue_service.set_queue_paused(db, False)
    assert claim() == j1 and claim() is None                      # concurrency 1: second job waits
    assert claim(concurrency=2) == j2


def test_claim_is_atomic(client, sample_dir):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as ex: got = list(ex.map(lambda _: claim(concurrency=6), range(6)))
    assert [g for g in got if g] == [jid]                          # exactly one claimer wins


def test_transient_failure_resumes_same_session_without_duplicate(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (3, ConnectionResetError("reset")); claim()
    assert runner(yt)(jid) == "RETRY_WAIT"
    j = job(jid)
    assert j.error_code == "network_error" and j.retryable and j.next_retry_at is not None and 0 < j.bytes_uploaded < j.total_bytes
    assert j.resumable_session_reference and "upload.fake" not in j.resumable_session_reference     # stored encrypted, not in plaintext
    assert vstatus(vid) == "QUEUED"
    import time; time.sleep(0.05)
    assert claim() == jid                                          # eligible again after backoff
    assert runner(yt)(jid) == "COMPLETED"
    assert yt.begin_calls == 1 and len(yt.videos) == 1             # resumed, not restarted


def test_restart_recovery_resumes_interrupted_upload(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    claim()
    def crash(call):
        if call == 3: raise KeyboardInterrupt        # simulates the process dying mid-upload (BaseException escapes handlers)
    yt.hook = crash
    with pytest.raises(KeyboardInterrupt): runner(yt)(jid)
    assert job(jid).status == "UPLOADING" and job(jid).resumable_session_reference     # left mid-flight
    yt.hook = None
    with SessionLocal() as db: assert recovery_service.recover(db) == 1
    assert job(jid).status == "QUEUED" and vstatus(vid) == "QUEUED"
    assert claim() == jid and runner(yt)(jid) == "COMPLETED"
    assert yt.begin_calls == 1 and len(yt.videos) == 1
    with SessionLocal() as db: assert db.query(ActivityLog).filter(ActivityLog.event_type == "upload.recovered").count() == 1


def test_expired_session_with_video_already_on_youtube_does_not_upload_twice(client, sample_dir, yt):
    """Uncertain outcome: the last chunk was accepted but we never saw the response. Reconcile before re-uploading."""
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (4, TimeoutError("timed out waiting for final response")); claim()
    assert runner(yt)(jid) == "RETRY_WAIT"
    # YouTube actually finished the upload and created the video; the session is gone afterwards
    from app.services.youtube_service import build_insert_body
    with SessionLocal() as db:
        j = db.get(UploadJob, jid); uri = ss.get_cipher().decrypt(j.resumable_session_reference)
    yt.videos["yt0001"] = {"id": "yt0001", "snippet": {"title": job_title(vid)}, "status": {"uploadStatus": "uploaded", "privacyStatus": "private"}, "body": {}}
    yt.expired.add(uri)
    import time; time.sleep(0.05)
    assert claim() == jid and runner(yt)(jid) == "COMPLETED"
    assert yt.begin_calls == 1 and len(yt.videos) == 1 and job(jid).youtube_video_id == "yt0001"


def job_title(vid):
    from app.services import metadata_service
    with SessionLocal() as db: return metadata_service.latest(db, vid).title


def test_expired_session_with_nothing_on_youtube_restarts_once(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (2, ConnectionResetError()); claim(); runner(yt)(jid)
    with SessionLocal() as db: uri = ss.get_cipher().decrypt(db.get(UploadJob, jid).resumable_session_reference)
    yt.expired.add(uri)
    import time; time.sleep(0.05); claim()
    assert runner(yt)(jid) == "COMPLETED" and yt.begin_calls == 2 and len(yt.videos) == 1


def test_uncertain_outcome_with_failed_reconciliation_does_not_start_second_upload(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (2, ConnectionResetError()); claim(); runner(yt)(jid)
    with SessionLocal() as db:
        j = db.get(UploadJob, jid); j.resumable_session_reference = None; db.commit()      # session reference lost (crash before persisting)
    class Down(FakeYouTube):
        def find_recent_upload(self, *a): raise http(503, "backendError")
    yt.__class__ = Down
    import time; time.sleep(0.05); claim()
    assert runner(yt)(jid) == "RETRY_WAIT" and yt.begin_calls == 1                # refused to guess; will retry reconciliation


def test_bounded_retries_then_explicit_retry(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    with SessionLocal() as db: j = db.get(UploadJob, jid); j.max_attempts = 2; db.commit()
    import time
    for i in range(2):
        yt.fail_at = (1, http(503, "backendError")); yt.calls = 0
        time.sleep(0.05); assert claim() == jid; status = runner(yt)(jid)
    assert status == "FAILED" and "Retries exhausted" in job(jid).last_error and vstatus(vid) == "FAILED"
    assert claim() is None                                                         # failed jobs are never auto-retried
    r = client.post(f"/api/v1/uploads/{jid}/retry"); assert r.status_code == 200 and r.json()["status"] == "QUEUED"
    assert claim() == jid and runner(yt)(jid) == "COMPLETED"


def test_retry_refused_when_approval_no_longer_valid(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (1, http(400, "invalidTitle")); claim(); assert runner(yt)(jid) == "FAILED"
    j = job(jid); assert j.error_category == "metadata" and j.retryable is False          # permanent: no endless retries
    client.put(f"/api/v1/videos/{vid}/metadata", json={"title": "Fixed title"})
    assert client.post(f"/api/v1/uploads/{jid}/retry").status_code in (409, 422)


def test_quota_exhaustion_pauses_queue_without_burning_attempts(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (1, http(403, "quotaExceeded")); claim(); assert runner(yt)(jid) == "QUEUED"
    j = job(jid); assert j.error_code == "quota_exceeded" and j.attempt_count == 0 and "quota" in j.last_error.lower()
    assert claim() is None                                                         # blocked until the quota resets
    q = client.get("/api/v1/uploads/queue").json(); assert q["quota_blocked_until"]


def test_auth_expired_marks_connection_and_waits_for_reconnect(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    yt.fail_at = (1, http(401, "authError")); claim(); assert runner(yt)(jid) == "QUEUED"
    assert job(jid).error_code == "auth_expired" and "Reconnect" in job(jid).last_error
    with SessionLocal() as db: assert db.query(ChannelConnection).one().connection_status == "EXPIRED"
    assert claim() is None


def test_thumbnail_failure_is_separate_and_keeps_the_upload(client, sample_dir, yt, tmp_path):
    from PIL import Image
    connect_channel(); v = ready_video(client, sample_dir / "landscape.mp4"); vid = v["id"]
    im = tmp_path / "t.jpg"; Image.new("RGB", (1280, 720), "green").save(im)
    client.post(f"/api/v1/videos/{vid}/thumbnail/upload", files={"file": ("t.jpg", open(im, "rb"), "image/jpeg")})
    assert approve_video(client, vid).status_code == 200
    yt.thumbnail_error = http(403, "forbidden"); jid = claim()
    assert runner(yt)(jid) == "COMPLETED"
    j = job(jid); assert j.thumbnail_status == "FAILED" and j.thumbnail_error and j.youtube_video_id and vstatus(vid) == "UPLOADED"
    # and the happy variant
    vid2 = ready_video(client, sample_dir / "square.mp4")["id"]
    client.post(f"/api/v1/videos/{vid2}/thumbnail/upload", files={"file": ("t.jpg", open(im, "rb"), "image/jpeg")}); approve_video(client, vid2)
    yt.thumbnail_error = None; jid2 = claim(); runner(yt)(jid2); assert job(jid2).thumbnail_status == "OK" and yt.thumbnails


def test_cancel_during_upload_stops_at_chunk_boundary(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir); claim()
    def cancel_at_2(call):
        if call == 2:
            with SessionLocal() as db: queue_service.cancel(db, db.get(UploadJob, jid))
    yt.hook = cancel_at_2
    assert runner(yt)(jid) == "CANCELLED" and len(yt.videos) == 0 and vstatus(vid) == "CANCELLED" and job(jid).resumable_session_reference is None


def test_pause_keeps_progress_and_resume_continues(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir); claim()
    def pause_at_2(call):
        if call == 2:
            with SessionLocal() as db: queue_service.pause(db, db.get(UploadJob, jid))
    yt.hook = pause_at_2
    assert runner(yt)(jid) == "PAUSED" and job(jid).bytes_uploaded > 0
    yt.hook = None
    assert claim() is None
    r = client.post(f"/api/v1/uploads/{jid}/resume"); assert r.status_code == 200
    assert claim() == jid and runner(yt)(jid) == "COMPLETED" and yt.begin_calls == 1


def test_source_file_checks(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir)
    with SessionLocal() as db: path = db.get(Video, vid).file_path
    from pathlib import Path
    data = Path(path).read_bytes(); Path(path).write_bytes(data[:-1] + bytes([data[-1] ^ 1]))       # flip one bit
    claim(); assert runner(yt)(jid) == "FAILED" and job(jid).error_code == "source_changed"
    Path(path).unlink()
    with SessionLocal() as db: j = db.get(UploadJob, jid); j.status = "QUEUED"; db.commit()
    claim(); runner(yt)(jid); assert job(jid).error_code == "source_missing" and yt.begin_calls == 0


def test_scheduled_time_passing_never_publishes_silently(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir, privacy="public", publish_at=datetime.now(timezone.utc) + timedelta(days=1))
    with SessionLocal() as db: j = db.get(UploadJob, jid); j.publish_at = datetime.now(timezone.utc) - timedelta(hours=1); db.commit()
    claim(); assert runner(yt)(jid) == "FAILED" and job(jid).error_code == "schedule_in_past" and yt.begin_calls == 0


def test_reschedule_requires_reapproval_before_upload_and_updates_youtube_after(client, sample_dir, yt, monkeypatch):
    connect_channel()
    t1 = datetime.now(timezone.utc) + timedelta(days=1); t2 = t1 + timedelta(days=2)
    vid, jid = setup_job(client, sample_dir, privacy="public", publish_at=t1)
    r = client.post("/api/v1/schedules", json={"video_id": vid, "scheduled_at": t2.isoformat(), "confirmed": True}).json()
    assert r["requires_reapproval"] and vstatus(vid) == "METADATA_READY" and job(jid).status == "CANCELLED"
    assert approve_video(client, vid, privacy="public", publish_at=t2).status_code == 200
    jid2 = claim(); runner(yt)(jid2); assert vstatus(vid) == "SCHEDULED"
    monkeypatch.setattr("app.api.routes.schedule.default_gateway_factory", lambda db: yt)
    t3 = t2 + timedelta(days=1)
    assert client.post("/api/v1/schedules", json={"video_id": vid, "scheduled_at": t3.isoformat()}).status_code == 422          # confirmation required
    assert client.post("/api/v1/schedules", json={"video_id": vid, "scheduled_at": t3.isoformat(), "confirmed": True}).status_code == 200
    assert yt.videos["yt0001"]["status"]["publishAt"].startswith(t3.isoformat()[:16])
    assert client.post("/api/v1/schedules", json={"video_id": vid, "scheduled_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), "confirmed": True}).status_code == 422


def test_secrets_never_reach_logs_or_api(client, sample_dir, yt):
    connect_channel(); vid, jid = setup_job(client, sample_dir); yt.fail_at = (2, ConnectionResetError()); claim(); runner(yt)(jid)
    with SessionLocal() as db:
        text = json.dumps([r.details_json | {"m": r.message} for r in db.query(ActivityLog)])
    assert "upload.fake" not in text and "upload_id" not in text
    api = client.get("/api/v1/uploads/queue").text + client.get("/api/v1/activity").text + client.get(f"/api/v1/videos/{vid}").text
    assert "upload.fake" not in api and "resumable_session_reference" not in api and "SECRET" not in api


def test_scheduler_marks_published_when_youtube_confirms(client, sample_dir, yt):
    from app.workers import scheduler_worker
    connect_channel(); vid, jid = setup_job(client, sample_dir, privacy="public", publish_at=datetime.now(timezone.utc) + timedelta(days=1)); claim(); runner(yt)(jid)
    with SessionLocal() as db:
        from app.models import Schedule
        s = db.query(Schedule).one(); assert s.status == "UPLOADED"; s.scheduled_at_utc = datetime.now(timezone.utc) - timedelta(minutes=1); db.commit()
    assert scheduler_worker.tick(lambda db: yt) == 0 and vstatus(vid) == "SCHEDULED"          # still private on YouTube -> not claimed as published
    yt.videos["yt0001"]["status"]["privacyStatus"] = "public"
    assert scheduler_worker.tick(lambda db: yt) == 1 and vstatus(vid) == "PUBLISHED"
