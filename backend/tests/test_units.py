import random
from datetime import datetime, timedelta, timezone

import pytest

from app.errors import AppError
from app.models.video import Classification as C
from app.security.encryption import KeyMissingError, load_cipher
from app.services import classification_service as cs, scheduling_service as sch
from app.services.youtube_service import AuthExpired, SessionExpired, classify, next_quota_reset
from app.utils.file_utils import is_within, safe_filename, require_within
from app.utils.retry import backoff_ceiling, backoff_seconds


@pytest.mark.parametrize("dur,w,h,expected", [
    (30, 1080, 1920, C.SHORT), (59, 720, 1280, C.SHORT), (120, 1080, 1080, C.SHORT), (170, 1080, 1920, C.SHORT),
    (30, 1920, 1080, C.LONG_FORM), (600, 1920, 1080, C.LONG_FORM), (400, 1080, 1920, C.LONG_FORM), (182, 1080, 1920, C.REVIEW_REQUIRED),
    (None, 1080, 1920, C.REVIEW_REQUIRED), (30, None, None, C.REVIEW_REQUIRED)])
def test_classification(dur, w, h, expected):
    assert cs.classify(dur, w, h).classification == expected


def test_classification_has_reason():
    assert "Short" in cs.classify(30, 1080, 1920).reason and cs.classify(30, 1080, 1920).confidence > 0.5


def test_backoff_grows_and_is_capped_and_jittered():
    assert [backoff_ceiling(i, 5, 900) for i in (1, 2, 3, 10)] == [5, 10, 20, 900]
    rng = random.Random(1)
    vals = [backoff_seconds(4, 5, 900, rng) for _ in range(200)]
    assert all(20 <= v <= 40 for v in vals) and len(set(vals)) > 50


def test_timezone_conversion_and_dst():
    assert sch.to_utc(datetime(2030, 6, 1, 12, 0), "America/New_York") == datetime(2030, 6, 1, 16, 0, tzinfo=timezone.utc)        # EDT
    assert sch.to_utc(datetime(2030, 12, 1, 12, 0), "America/New_York") == datetime(2030, 12, 1, 17, 0, tzinfo=timezone.utc)       # EST
    assert sch.to_utc(datetime(2030, 6, 1, 12, 0), "Asia/Kolkata") == datetime(2030, 6, 1, 6, 30, tzinfo=timezone.utc)
    aware = datetime(2030, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=2)))
    assert sch.to_utc(aware, "UTC") == datetime(2030, 1, 1, 10, 0, tzinfo=timezone.utc)
    with pytest.raises(AppError): sch.to_utc(datetime(2030, 3, 10, 2, 30), "America/New_York")          # spring-forward gap does not exist
    with pytest.raises(AppError): sch.to_utc(datetime(2030, 1, 1, 12), "Not/AZone")


def test_require_future():
    now = datetime.now(timezone.utc)
    with pytest.raises(AppError): sch.require_future(now - timedelta(minutes=1))
    with pytest.raises(AppError): sch.require_future(now + timedelta(seconds=10))
    assert sch.require_future(now + timedelta(hours=1))


def test_token_encryption_roundtrip_and_key_safety(tmp_path):
    kp = tmp_path / "k" / "secret.key"
    c = load_cipher(None, kp, create_if_missing=True)
    tok = c.encrypt('{"refresh_token": "1//abc"}')
    assert "refresh_token" not in tok and kp.stat().st_mode & 0o077 == 0
    assert load_cipher(None, kp, create_if_missing=False).decrypt(tok) == '{"refresh_token": "1//abc"}'
    kp.unlink()
    with pytest.raises(KeyMissingError): load_cipher(None, kp, create_if_missing=False)          # never silently replaces a key
    other = load_cipher(None, tmp_path / "other.key", create_if_missing=True)
    with pytest.raises(KeyMissingError): other.decrypt(tok)


def test_path_safety(tmp_path):
    assert safe_filename("../../etc/passwd") == "passwd" and safe_filename("a b$c.mp4") == "a b_c.mp4" and safe_filename("...") == "file"
    (tmp_path / "root").mkdir()
    assert is_within(tmp_path / "root" / "a.mp4", tmp_path / "root") and not is_within(tmp_path / "root" / ".." / "x", tmp_path / "root")
    with pytest.raises(AppError): require_within(tmp_path / "elsewhere", [tmp_path / "root"])


def test_error_classification_table():
    from googleapiclient.errors import HttpError
    import httplib2, json
    def http(status, reason): return HttpError(httplib2.Response({"status": status}), json.dumps({"error": {"errors": [{"reason": reason}]}}).encode())
    assert classify(http(503, "backendError")).retryable and classify(http(429, "rateLimit")).retryable
    q = classify(http(403, "quotaExceeded")); assert q.category == "quota" and "paused" in q.message
    assert classify(http(401, "authError")).code == "auth_expired"
    m = classify(http(400, "invalidTitle")); assert m.permanent and m.category == "metadata"
    assert classify(http(404, "")).code == "session_expired"
    assert classify(ConnectionResetError()).retryable and classify(TimeoutError()).retryable
    assert classify(FileNotFoundError("x")).code == "source_missing" and classify(AuthExpired()).code == "auth_expired" and classify(SessionExpired()).retryable
    assert classify(RuntimeError("boom")).code == "unexpected_error"


def test_quota_resets_at_pacific_midnight():
    r = next_quota_reset(datetime(2030, 7, 1, 20, 0, tzinfo=timezone.utc))          # 13:00 PDT
    assert r == datetime(2030, 7, 2, 7, 0, 5, tzinfo=timezone.utc)
