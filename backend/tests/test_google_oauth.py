import os
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-signing-secret")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-google-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-google-client-secret")
os.environ.setdefault("GOOGLE_REDIRECT_URI", "https://example.test/auth/google/callback")
os.environ.setdefault("GOOGLE_FRONTEND_URL", "https://example.test")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "backend")))

import main
import database


class FakeConnection:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.statements = []
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=()):
        self.statements.append((sql, params))
        row = self.rows.pop(0) if self.rows else None
        return SimpleNamespace(fetchone=lambda: row)

    def commit(self):
        self.committed = True


def oauth_request(cookie="signed-state-cookie"):
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "https",
        "path": "/auth/google/callback",
        "raw_path": b"/auth/google/callback",
        "query_string": b"",
        "headers": [(b"cookie", f"google_oauth_state={cookie}".encode())],
        "server": ("testserver", 443),
        "client": ("127.0.0.1", 1234),
    })


def mock_google_exchange(monkeypatch, state_data):
    # Print both callback exception branches: ExpiredSignatureError is handled separately.
    monkeypatch.setattr(
        main.logger, "exception",
        lambda *args, **kwargs: print("CALLBACK EXCEPTION:", traceback.format_exc(), flush=True),
    )
    monkeypatch.setattr(
        main.logger, "warning",
        lambda *args, **kwargs: print("CALLBACK WARNING:", traceback.format_exc(), flush=True),
    )
    claims = {
        "sub": "google-sub-123",
        "email": "new-user@example.com",
        "name": "New User",
        "email_verified": True,
        "nonce": "nonce-from-state",
        "aud": "test-google-client-id",
    }

    def decode(token, *args, **kwargs):
        print("OAUTH STEP: jwt.decode", repr(token), flush=True)
        if token == "signed-state-cookie":
            return state_data
        if token == "fake-id-token":
            return claims
        raise AssertionError(f"jwt.decode recebeu token inesperado: {token!r}")

    monkeypatch.setattr(main.jwt, "decode", decode)

    class FakeJWKClient:
        def __init__(self, _url):
            pass

        def get_signing_key_from_jwt(self, _token):
            return SimpleNamespace(key="fake-signing-key")

    monkeypatch.setattr(main.jwt, "PyJWKClient", FakeJWKClient)
    monkeypatch.setattr(
        main.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(ok=True, json=lambda: {"id_token": "fake-id-token"}),
    )
    return decode


def valid_state(terms_accepted=True):
    return {
        "purpose": "google_oauth_state",
        "state": "matching-state",
        "nonce": "nonce-from-state",
        "next": "studio-generator",
        "ref": None,
        "terms_accepted": terms_accepted,
        "terms_version": main.TERMS_VERSION,
        "privacy_version": main.PRIVACY_VERSION,
    }


def test_email_registration_requires_legal_consent():
    payload = main.RegisterRequest(
        name="Test User",
        email="test@example.com",
        password="password123",
        terms_accepted=False,
    )
    with pytest.raises(HTTPException) as exc:
        main.register(payload)
    assert exc.value.status_code == 400
    assert "aceitar" in exc.value.detail.lower()


def test_google_signup_without_consent_is_rejected(monkeypatch):
    mock_google_exchange(monkeypatch, valid_state(terms_accepted=False))
    monkeypatch.setattr(main, "get_user_by_google_sub", lambda _sub: None)
    monkeypatch.setattr(main, "get_user_by_email", lambda _email: None)
    create_user = Mock(side_effect=AssertionError("A conta não pode ser criada sem consentimento"))
    monkeypatch.setattr(main, "create_google_user", create_user)

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    assert "google=terms_required" in response.headers["location"]
    create_user.assert_not_called()
    assert any(name.lower() == b"set-cookie" and b"google_oauth_state" in value
               for name, value in response.raw_headers)


def test_google_signup_records_accepted_document_versions(monkeypatch):
    mock_google_exchange(monkeypatch, valid_state(terms_accepted=True))
    monkeypatch.setattr(main, "get_user_by_google_sub", lambda _sub: None)
    monkeypatch.setattr(main, "get_user_by_email", lambda _email: None)
    created = {}

    def create_google_user(**kwargs):
        created.update(kwargs)
        return 42

    monkeypatch.setattr(main, "create_google_user", create_google_user)
    monkeypatch.setattr(
        main, "get_user_by_id",
        lambda user_id: {"id": user_id, "name": "New User", "email": "new-user@example.com", "is_active": 1},
    )
    ticket_connection = FakeConnection()
    monkeypatch.setattr(main, "get_connection", lambda: ticket_connection)

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    assert created["terms_version"] == main.TERMS_VERSION
    assert created["privacy_version"] == main.PRIVACY_VERSION
    assert created["google_sub"] == "google-sub-123"
    assert "google=success" in response.headers["location"]
    assert "google_login_tickets" in ticket_connection.statements[1][0]


def test_existing_google_identity_can_login_without_new_consent(monkeypatch):
    mock_google_exchange(monkeypatch, valid_state(terms_accepted=False))
    monkeypatch.setattr(
        main, "get_user_by_google_sub",
        lambda _sub: {"id": 7, "name": "Existing", "email": "existing@example.com", "is_active": 1},
    )
    monkeypatch.setattr(main, "get_user_by_email", lambda _email: None)
    create_user = Mock(side_effect=AssertionError("Não deve criar outra conta"))
    monkeypatch.setattr(main, "create_google_user", create_user)
    ticket_connection = FakeConnection()
    monkeypatch.setattr(main, "get_connection", lambda: ticket_connection)

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    assert "google=success" in response.headers["location"]
    create_user.assert_not_called()



def test_google_signin_links_existing_matching_email_and_logs_in(monkeypatch):
    # Sign-in from login.html has no signup-consent flag. The verified Google
    # email must match the existing StudioMusic account before linking.
    mock_google_exchange(monkeypatch, valid_state(terms_accepted=False))
    account = {
        "id": 42,
        "name": "Existing User",
        "email": "new-user@example.com",
        "is_active": 1,
    }
    monkeypatch.setattr(main, "get_user_by_google_sub", lambda _sub: None)
    monkeypatch.setattr(main, "get_user_by_email", lambda _email: account)
    monkeypatch.setattr(main, "get_user_by_id", lambda _user_id: account)
    link_identity = Mock(return_value=True)
    monkeypatch.setattr(main, "link_google_identity", link_identity)
    monkeypatch.setattr(main, "get_connection", lambda: FakeConnection())

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    link_identity.assert_called_once_with(42, "google-sub-123")
    assert "google=success" in response.headers["location"]
    assert "google_ticket=" in response.headers["location"]


def test_google_signup_does_not_auto_link_existing_email(monkeypatch):
    mock_google_exchange(monkeypatch, valid_state(terms_accepted=True))
    account = {"id": 42, "email": "new-user@example.com", "is_active": 1}
    monkeypatch.setattr(main, "get_user_by_google_sub", lambda _sub: None)
    monkeypatch.setattr(main, "get_user_by_email", lambda _email: account)
    link_identity = Mock(side_effect=AssertionError("O registo não deve associar contas existentes"))
    monkeypatch.setattr(main, "link_google_identity", link_identity)

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    assert "google=account_exists" in response.headers["location"]
    link_identity.assert_not_called()


def test_google_session_ticket_is_single_use(monkeypatch):
    connection = FakeConnection(rows=[{"user_id": 42}, None])
    monkeypatch.setattr(main, "get_connection", lambda: connection)
    monkeypatch.setattr(
        main, "get_user_by_id",
        lambda user_id: {"id": user_id, "name": "Test", "email": "test@example.com", "is_active": 1},
    )
    monkeypatch.setattr(main, "create_access_token", lambda _user: "test-access-token")
    payload = main.GoogleSessionRequest(ticket="t" * 48)

    result = main.exchange_google_login_ticket(payload)
    assert result["success"] is True
    assert result["access_token"] == "test-access-token"

    with pytest.raises(HTTPException) as exc:
        main.exchange_google_login_ticket(payload)
    assert exc.value.status_code == 401


def test_google_legal_consent_helper_persists_google_method():
    connection = FakeConnection()
    database._record_user_legal_consent(
        connection,
        user_id=42,
        terms_version="2026-12-29",
        privacy_version="2026-12-29",
        accepted_at="2026-12-29T12:00:00",
        method="google",
    )

    sql, params = connection.statements[0]
    assert "INSERT INTO user_legal_consents" in sql
    assert params == (42, "2026-12-29", "2026-12-29", "2026-12-29T12:00:00", "google")


def valid_link_state(user_id=42):
    return {
        "purpose": "google_link_state",
        "state": "matching-state",
        "nonce": "nonce-from-state",
        "user_id": user_id,
    }


def test_google_link_start_requires_existing_password_and_sets_state_cookie(monkeypatch):
    user = {
        "id": 42,
        "email": "new-user@example.com",
        "password_hash": "stored-hash",
        "is_active": 1,
    }
    monkeypatch.setattr(main, "get_user_by_email", lambda _email: user)
    monkeypatch.setattr(main, "verify_password", lambda password, stored: password == "correct-password")
    monkeypatch.setattr(main.jwt, "encode", lambda payload, *_args, **_kwargs: "signed-link-state")

    payload = main.GoogleLinkStartRequest(
        email="NEW-USER@example.com",
        password="correct-password",
    )
    response = main.start_google_account_link(payload, oauth_request())

    assert response.status_code == 200
    assert "accounts.google.com" in response.body.decode()
    assert any(name.lower() == b"set-cookie" and b"google_oauth_state" in value
               for name, value in response.raw_headers)

    monkeypatch.setattr(main, "verify_password", lambda *_args: False)
    with pytest.raises(HTTPException) as exc:
        main.start_google_account_link(payload, oauth_request())
    assert exc.value.status_code == 401


def test_google_link_callback_associates_matching_verified_identity(monkeypatch):
    mock_google_exchange(monkeypatch, valid_link_state())
    account = {
        "id": 42,
        "name": "Existing User",
        "email": "new-user@example.com",
        "is_active": 1,
    }
    monkeypatch.setattr(main, "get_user_by_id", lambda _user_id: account)
    monkeypatch.setattr(main, "get_user_by_google_sub", lambda _sub: None)
    link_identity = Mock(return_value=True)
    monkeypatch.setattr(main, "link_google_identity", link_identity)
    ticket_connection = FakeConnection()
    monkeypatch.setattr(main, "get_connection", lambda: ticket_connection)

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    link_identity.assert_called_once_with(42, "google-sub-123")
    assert "google=linked" in response.headers["location"]
    assert "google_ticket=" in response.headers["location"]


def test_google_link_callback_rejects_different_google_email(monkeypatch):
    mock_google_exchange(monkeypatch, valid_link_state())
    account = {
        "id": 42,
        "name": "Existing User",
        "email": "another-address@example.com",
        "is_active": 1,
    }
    monkeypatch.setattr(main, "get_user_by_id", lambda _user_id: account)
    link_identity = Mock(side_effect=AssertionError("Não deve associar emails diferentes"))
    monkeypatch.setattr(main, "link_google_identity", link_identity)

    response = main.google_oauth_callback(
        request=oauth_request(), code="authorization-code", state="matching-state", error=None
    )

    assert "google=link_email_mismatch" in response.headers["location"]
    link_identity.assert_not_called()


def test_database_google_link_helper_only_reports_matching_insert():
    successful = FakeConnection(rows=[None, {"linked": 1}])
    monkeypatch_connection = database.get_connection
    try:
        database.get_connection = lambda: successful
        assert database.link_google_identity(42, "google-sub-123") is True
        assert successful.committed is True
        assert "ON CONFLICT DO NOTHING" in successful.statements[0][0]
    finally:
        database.get_connection = monkeypatch_connection

    conflict = FakeConnection(rows=[None, None])
    try:
        database.get_connection = lambda: conflict
        assert database.link_google_identity(42, "google-sub-used-elsewhere") is False
    finally:
        database.get_connection = monkeypatch_connection
