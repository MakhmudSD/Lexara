from unittest.mock import Mock

from fastapi import Response

from app.routes.health import health_check

REVISION = "0123456789abcdef0123456789abcdef01234567"


def test_health_returns_verified_revision_with_ordinary_db_status(auth_client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", REVISION)
    response = auth_client.get("/health")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"status": "ok", "db": "ok", "revision": REVISION}


def test_unavailable_db_and_unknown_revision_are_separate(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "not-a-valid-sha")
    db = Mock()
    db.execute.side_effect = RuntimeError("synthetic db unavailable")
    response = Response()
    assert health_check(response, db).model_dump() == {
        "status": "degraded", "db": "error", "revision": None,
    }
