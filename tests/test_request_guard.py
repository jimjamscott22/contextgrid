"""Tests for the network boundary: Host/Origin checks and loopback defaults."""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from src.utils.request_guard import is_allowed_host, is_allowed_origin
from web.app import app as legacy_app

ROOT = Path(__file__).resolve().parent.parent
EVIL = "https://evil.example"


@pytest.mark.parametrize(
    "host",
    ["localhost", "LOCALHOST:8003", "127.0.0.1:8003", "[::1]:8003", "192.168.1.20:8003", "box.lan:8003"],
)
def test_allowed_hosts(host):
    assert is_allowed_host(host, ["Box.lan"])


@pytest.mark.parametrize(
    "host",
    ["", "evil.example", "evil.example:8003", "localhost.evil.example", "127.0.0.1.evil.example",
     "localhost@evil.example", "evil.example/localhost", "localhost:bad", "[::1"],
)
def test_rejected_hosts(host):
    assert not is_allowed_host(host, ["box.lan"])


@pytest.mark.parametrize(
    "origin, allowed",
    [
        (None, True),
        ("http://localhost:8003", True),
        ("http://127.0.0.1:5173", True),
        ("null", False),
        ("", False),
        (EVIL, False),
        ("http://localhost:9999", False),
        ("http://localhost:8003.evil.example", False),
    ],
)
def test_origin_rules(origin, allowed):
    assert is_allowed_origin(origin, "localhost:8003", ["http://127.0.0.1:5173"]) is allowed


def test_api_rejects_rebound_host_on_reads(api_client):
    with patch("api.db.list_all_tags") as query:
        resp = api_client.get("/api/tags", headers={"Host": "evil.example:8003"})
    assert resp.status_code == 400
    query.assert_not_called()


def test_api_blocks_cross_origin_write(api_client):
    with patch("api.db.update_last_worked", return_value=(True, "now")) as touch:
        resp = api_client.post("/api/projects/1/touch", headers={"Origin": EVIL})
    assert resp.status_code == 403
    touch.assert_not_called()


def test_api_blocks_cross_origin_upload(api_client, tmp_path):
    from api.config import config

    with patch.object(config, "UPLOADS_DIR", tmp_path):
        resp = api_client.post(
            "/api/projects/1/screenshots",
            files={"file": ("a.png", b"x", "image/png")},
            headers={"Origin": EVIL},
        )
    assert resp.status_code == 403
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "headers",
    [
        {},  # CLI / curl
        {"Origin": "http://testserver"},  # SPA served by the API itself
        # Vite proxy rewrites Host but forwards the browser's Origin.
        {"Host": "localhost:8003", "Origin": "http://localhost:5173"},
        {"Host": "localhost:8003", "Origin": "http://127.0.0.1:5173"},  # URL start.sh opens
    ],
)
def test_api_allows_own_clients_to_write(api_client, headers):
    with patch("api.db.update_last_worked", return_value=(True, "now")) as touch:
        resp = api_client.post("/api/projects/1/touch", headers=headers)
    assert resp.status_code == 200
    touch.assert_called_once()


def test_jinja_blocks_cross_origin_delete():
    with patch("web.app.models.delete_project", new_callable=AsyncMock) as delete:
        with TestClient(legacy_app, follow_redirects=False) as client:
            blocked = client.post("/projects/1/delete", headers={"Origin": EVIL})
            delete.assert_not_called()
            allowed = client.post("/projects/1/delete", headers={"Origin": "http://testserver"})
    assert blocked.status_code == 403
    assert allowed.status_code == 303
    delete.assert_called_once()


def test_jinja_blocks_cross_origin_kanban_move():
    with patch("web.app.models.update_project", new_callable=AsyncMock) as update:
        with TestClient(legacy_app) as client:
            resp = client.post(
                "/api/kanban/move",
                content='{"project_id": 1, "status": "archived"}',
                headers={"Origin": EVIL, "Content-Type": "text/plain"},
            )
    assert resp.status_code == 403
    update.assert_not_called()


def test_jinja_rejects_rebound_host():
    with TestClient(legacy_app) as client:
        resp = client.get("/health", headers={"Host": "evil.example:8081"})
    assert resp.status_code == 400


@pytest.mark.parametrize(
    "path", ["frontend/vite.config.ts", "web/app.py", "README.md", "CLAUDE.md"]
)
def test_run_configuration_does_not_bind_all_interfaces(path):
    """A 0.0.0.0 bind would expose the unauthenticated loopback API to the network."""
    text = (ROOT / path).read_text(encoding="utf-8")
    for risky in ('host: "0.0.0.0"', 'host="0.0.0.0"', "--host 0.0.0.0"):
        assert risky not in text
