"""Legacy web UI: the shared async API client is closed on app shutdown."""

from fastapi.testclient import TestClient

from web import app as web_app
from web.app import app as legacy_app


def test_shutdown_closes_shared_api_client(monkeypatch) -> None:
    calls = []

    async def fake_aclose() -> None:
        calls.append("closed")

    monkeypatch.setattr(web_app.models, "aclose_client", fake_aclose)

    with TestClient(legacy_app):
        assert calls == []

    assert calls == ["closed"]
