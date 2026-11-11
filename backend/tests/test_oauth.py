"""OAuth tests with mocked Google endpoints (no real Google account involved)."""
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials

from app.config import get_settings
from app.database import SessionLocal
from app.errors import AppError
from app.models import AppSetting, ChannelConnection
from app.services import oauth_service as oa, settings_service as ss
from app.services.youtube_service import AuthExpired, ChannelInfo

CLIENT = {"installed": {"client_id": "cid.apps.googleusercontent.com", "client_secret": "csecret", "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://127.0.0.1:8000/api/v1/oauth/callback"]}}


@pytest.fixture
def secrets_file():
    p = get_settings().secrets_path; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(CLIENT))
    yield p
    p.unlink(missing_ok=True)


class FakeFlow:
    def __init__(self, scopes, refresh="1//refresh-secret", token="ya29.access-secret"):
        self.code_verifier = None; self._scopes, self._refresh, self._token = scopes, refresh, token; self.credentials = None; self.exchanged = None

    def fetch_token(self, code):
        self.exchanged = (code, self.code_verifier)
        self.credentials = Credentials(token=self._token, refresh_token=self._refresh, token_uri="https://oauth2.googleapis.com/token", client_id="cid", client_secret="csecret", scopes=self._scopes)


def factory(scopes=oa.SCOPES, **kw):
    holder = {}
    def f(state):
        holder["flow"] = FakeFlow(scopes, **kw); return holder["flow"]
    return f, holder


def test_not_configured_is_explained(client):
    s = client.get("/api/v1/youtube/status").json()
    assert s["client_configured"] is False and s["status"] == "NOT_CONNECTED"
    r = client.post("/api/v1/youtube/connect")
    assert r.status_code == 409 and "GOOGLE_OAUTH_SETUP" in r.json()["error"]["suggested_action"]


def test_authorization_url_has_pkce_state_offline_and_minimal_scopes(client, secrets_file):
    url = client.post("/api/v1/youtube/connect").json()["authorization_url"]
    q = parse_qs(urlparse(url).query)
    assert urlparse(url).netloc == "accounts.google.com"
    assert q["access_type"] == ["offline"] and q["code_challenge_method"] == ["S256"] and q["code_challenge"] and q["state"]
    assert q["redirect_uri"] == [get_settings().oauth_redirect_uri] and q["response_type"] == ["code"]
    scopes = set(q["scope"][0].split())
    assert scopes == {oa.SCOPE_UPLOAD, oa.SCOPE_READONLY}                              # nothing broader than the two documented scopes
    assert q["state"][0] in oa._pending and oa._pending[q["state"][0]]["verifier"]


def test_callback_validates_state_and_exchanges_with_pkce_verifier(db, secrets_file):
    url = oa.begin(db); state = parse_qs(urlparse(url).query)["state"][0]; verifier = oa._pending[state]["verifier"]
    f, holder = factory()
    conn = oa.complete(db, state, "auth-code", flow_factory=f, channel_fetcher=lambda c: ChannelInfo("UC123", "My Channel", "https://img/x.jpg"))
    assert holder["flow"].exchanged == ("auth-code", verifier)
    assert conn.channel_title == "My Channel" and conn.connection_status == "CONNECTED"
    assert state not in oa._pending                                                      # single use
    with pytest.raises(AppError) as e: oa.complete(db, state, "again", flow_factory=f)   # replay rejected
    assert e.value.code == "oauth_state_invalid"
    with pytest.raises(AppError): oa.complete(db, "forged-state", "x", flow_factory=f)


def test_expired_state_is_rejected(db, secrets_file):
    oa._pending["old"] = {"verifier": "v", "created": time.time() - 3600}
    with pytest.raises(AppError) as e: oa.complete(db, "old", "x", flow_factory=factory()[0])
    assert e.value.code == "oauth_state_invalid"


def test_tokens_are_encrypted_at_rest_and_never_in_api_responses(client, db, secrets_file):
    state = parse_qs(urlparse(oa.begin(db)).query)["state"][0]
    oa.complete(db, state, "c", flow_factory=factory()[0], channel_fetcher=lambda c: ChannelInfo("UC1", "Chan", None))
    row = db.get(AppSetting, oa.TOKEN_KEY)
    assert row.encrypted and "1//refresh-secret" not in row.value and "ya29.access-secret" not in row.value
    assert ss.get_setting(db, oa.TOKEN_KEY)["refresh_token"] == "1//refresh-secret"           # decrypts correctly
    blob = client.get("/api/v1/youtube/status").text + client.get("/api/v1/settings").text + client.get("/api/v1/activity").text
    assert "1//refresh-secret" not in blob and "ya29" not in blob and "csecret" not in blob
    assert client.get("/api/v1/youtube/status").json()["channel"]["title"] == "Chan"


def test_missing_upload_scope_or_refresh_token_is_refused(db, secrets_file):
    for kw, scopes, code in (({}, [oa.SCOPE_READONLY], "scope_missing"), ({"refresh": None}, oa.SCOPES, "no_refresh_token")):
        state = parse_qs(urlparse(oa.begin(db)).query)["state"][0]
        f, _ = factory(scopes, **kw)
        with pytest.raises(AppError) as e: oa.complete(db, state, "c", flow_factory=f, channel_fetcher=lambda c: ChannelInfo("U", "t", None))
        assert e.value.code == code
    assert db.query(ChannelConnection).count() == 0 and db.get(AppSetting, oa.TOKEN_KEY) is None   # nothing stored on failure


def test_callback_route_redirects_with_result(client, secrets_file, monkeypatch):
    r = client.get("/api/v1/oauth/callback", params={"state": "nope", "code": "x"}, follow_redirects=False)
    assert r.status_code == 303 and "oauth=error" in r.headers["location"]
    r = client.get("/api/v1/oauth/callback", params={"state": "s", "error": "access_denied"}, follow_redirects=False)
    assert "oauth=denied" in r.headers["location"]


def connect(db):
    state = parse_qs(urlparse(oa.begin(db)).query)["state"][0]
    oa.complete(db, state, "c", flow_factory=factory()[0], channel_fetcher=lambda c: ChannelInfo("UC1", "Chan", None))


def test_token_refresh_persists_new_access_token(db, secrets_file, monkeypatch):
    connect(db)
    data = ss.get_setting(db, oa.TOKEN_KEY); data["expiry"] = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S"); ss.set_setting(db, oa.TOKEN_KEY, data, encrypted=True)
    def fake_refresh(self, request): self.token = "ya29.NEW"; self.expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)
    monkeypatch.setattr(Credentials, "refresh", fake_refresh)
    creds = oa.get_credentials(db)
    assert creds.token == "ya29.NEW" and ss.get_setting(db, oa.TOKEN_KEY)["token"] == "ya29.NEW"
    assert db.get(AppSetting, oa.TOKEN_KEY).value.count("ya29") == 0


def test_revoked_authorization_is_detected(db, secrets_file, monkeypatch):
    connect(db)
    data = ss.get_setting(db, oa.TOKEN_KEY); data["expiry"] = "2000-01-01T00:00:00"; ss.set_setting(db, oa.TOKEN_KEY, data, encrypted=True)
    def boom(self, request): raise RefreshError("invalid_grant: Token has been expired or revoked.")
    monkeypatch.setattr(Credentials, "refresh", boom)
    with pytest.raises(AuthExpired): oa.get_credentials(db)
    assert oa.status(db)["status"] == "REVOKED" and not oa.is_connected(db)


def test_disconnect_removes_token_revokes_and_stops_uploads(client, db, secrets_file, sample_dir):
    from helpers import approve_video, ready_video
    from app.services import queue_service
    connect(db)
    v = ready_video(client, sample_dir / "landscape.mp4"); approve_video(client, v["id"])
    with SessionLocal() as s2: assert queue_service.claim_next(s2, 1) is not None; s2.rollback()
    revoked = []
    oa.disconnect(db, revoke=revoked.append)
    assert revoked == ["1//refresh-secret"] and db.get(AppSetting, oa.TOKEN_KEY) is None
    assert oa.status(db)["status"] in ("NOT_CONNECTED", "DISCONNECTED") and not oa.is_connected(db)
    v2 = ready_video(client, sample_dir / "square.mp4"); approve_video(client, v2["id"])
    with SessionLocal() as s3: assert queue_service.claim_next(s3, 5) is None            # future upload jobs are not started


def test_disconnect_succeeds_even_if_revoke_endpoint_is_unreachable(db, secrets_file):
    connect(db)
    def down(tok): raise ConnectionError("offline")
    oa.disconnect(db, revoke=down)
    assert db.get(AppSetting, oa.TOKEN_KEY) is None


def test_only_one_active_channel_connection(db, secrets_file):
    connect(db); connect(db)
    assert db.query(ChannelConnection).filter(ChannelConnection.connection_status != "DISCONNECTED").count() == 1


def test_encryption_key_never_silently_replaced(db, secrets_file, tmp_path):
    connect(db)
    key = get_settings().key_path; key.rename(tmp_path / "moved.key"); ss.reset_cipher()
    try:
        with pytest.raises(ss.KeyMissingError): ss.ensure_key(db)             # encrypted data exists -> refuse to create a new key
        assert not key.exists()
    finally:
        (tmp_path / "moved.key").rename(key); ss.reset_cipher()
