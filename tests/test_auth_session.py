"""Tests for browser sign-in: the cookie session that replaces a bundled token."""

import time
from unittest.mock import patch

import pytest

from api.auth_session import SESSION_COOKIE, SESSION_SECONDS, create_session, is_valid_session

TOKEN = "test-secret-token"


@pytest.fixture
def client(api_client):
    """API client with auth enabled and no cookies carried between tests."""
    api_client.cookies.clear()
    with patch("api.config.config.API_TOKEN", TOKEN):
        yield api_client
    api_client.cookies.clear()


def login(client, token=TOKEN, **kwargs):
    return client.post("/api/auth/login", json={"token": token}, **kwargs)


def test_session_is_signed_and_expires():
    now = time.time()
    session = create_session(TOKEN, now)
    assert TOKEN not in session
    assert is_valid_session(session, TOKEN, now + SESSION_SECONDS - 1)
    assert not is_valid_session(session, TOKEN, now + SESSION_SECONDS + 1)
    assert not is_valid_session(session, "rotated-token", now)


@pytest.mark.parametrize("change", [
    lambda s: "",
    lambda s: "9999999999",
    lambda s: "9999999999." + s.partition(".")[2],
    lambda s: s[:-1] + ("0" if s[-1] != "0" else "1"),
    lambda s: s.partition(".")[0] + ".é",
    lambda s: "²." + s.partition(".")[2],
])
def test_tampered_session_is_rejected(change):
    now = time.time()
    assert not is_valid_session(change(create_session(TOKEN, now)), TOKEN, now)


def test_login_cookie_grants_api_and_upload_access(client):
    assert client.get("/api/health").status_code == 401

    resp = login(client)
    assert resp.status_code == 200
    cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert "secure" not in cookie  # plain HTTP: a Secure cookie would never be sent back
    assert TOKEN not in resp.text and TOKEN not in cookie

    assert client.get("/api/health").status_code == 200
    # Past auth; the file itself does not exist.
    assert client.get("/uploads/1/none.png").status_code == 404


def test_https_login_sets_secure_cookie(client):
    from fastapi.testclient import TestClient

    https = TestClient(client.app, base_url="https://testserver")
    assert "secure" in login(https).headers["set-cookie"].lower()


@pytest.mark.parametrize("token", ["wrong", "é", ""])
def test_wrong_token_is_rejected(client, token):
    resp = login(client, token)
    assert resp.status_code == 401
    assert "set-cookie" not in resp.headers


def test_session_status_and_logout(client):
    assert client.get("/api/auth/session").json() == {"auth_required": True, "authenticated": False}
    login(client)
    status = client.get("/api/auth/session")
    assert status.json() == {"auth_required": True, "authenticated": True}
    assert status.headers["cache-control"] == "no-store"

    assert client.post("/api/auth/logout").status_code == 200
    assert SESSION_COOKIE not in client.cookies
    assert client.get("/api/health").status_code == 401


def test_cookie_does_not_bypass_cross_origin_check(client):
    login(client)
    with patch("api.db.update_last_worked", return_value=(True, "now")) as touch:
        resp = client.post("/api/projects/1/touch", headers={"Origin": "https://evil.example"})
    assert resp.status_code == 403
    touch.assert_not_called()


def test_no_login_needed_without_api_token(api_client):
    with patch("api.config.config.API_TOKEN", None):
        assert api_client.get("/api/auth/session").json() == {
            "auth_required": False, "authenticated": True,
        }
        resp = login(api_client, "anything")
    assert resp.status_code == 200
    assert "set-cookie" not in resp.headers
