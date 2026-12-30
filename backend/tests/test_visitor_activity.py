import hashlib
import hmac
import json
import time
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.routes import visitor_activity as activity

SECRET = "synthetic-relay-secret-0000000000000000000"


def event(**fields):
    return dict(event_id=str(uuid4()), path="/", source="github.com",
                country="US", network="8.8.8.0/24") | fields


def send(client, payload=None, *, secret=SECRET, ts=None, extra_headers=None):
    content = json.dumps(payload or event()).encode()
    ts = str(int(time.time()) if ts is None else ts)
    signature = hmac.new(secret.encode(), ts.encode() + b"." + content, hashlib.sha256).hexdigest()
    return client.post("/visitor-activity/ingest", content=content, headers={
        "content-type": "application/json", "x-visitor-time": ts, "x-visitor-signature": signature,
        **(extra_headers or {}),
    })


@pytest.fixture(autouse=True)
def configured_relay(monkeypatch):
    monkeypatch.setenv("VISITOR_ACTIVITY_RELAY_SECRET", SECRET)
    monkeypatch.setenv("VISITOR_ACTIVITY_COLLECT", "1")
    monkeypatch.setattr(activity, "_minute", -1)
    monkeypatch.setattr(activity, "_count", 0)
    monkeypatch.setattr(activity, "_pending", 0)


def test_relay_auth_and_valid_event(client, monkeypatch):
    calls = []
    monkeypatch.setattr(activity, "_record", lambda db, row: calls.append(row.model_dump()))
    assert client.post("/visitor-activity/ingest", json=event(), headers={
        "x-vercel-ip-country": "US", "x-vercel-forwarded-for": "8.8.8.8",
    }).status_code == 403
    assert send(client, secret="incorrect").status_code == 403
    assert send(client, ts=int(time.time())-61).status_code == 403
    assert calls == []
    data = event()
    assert send(client, data).status_code == 204
    assert calls == [data]


@pytest.mark.parametrize("fields", [
    {"path": "/account"}, {"path": "/?token=secret"}, {"source": "https://person.example/?email=x"},
    {"country": "United States"}, {"network": "8.8.8.8/32"}, {"network": "8.8.8.8/24"},
    {"network": "2001:4860:abcd:1::/64"}, {"email": "synthetic@example.invalid"},
    {"event_id": "not-a-uuid"}, {"network": "8.8.8.8"},
])
def test_rejects_unsanitized_event_without_echo(client, monkeypatch, fields):
    monkeypatch.setattr(activity, "_record", lambda *_: pytest.fail("unexpected write"))
    result = send(client, event(**fields))
    assert result.status_code == 400
    assert result.json()["detail"] == "Invalid visitor activity"


def test_mask_network_and_unknown(client, monkeypatch):
    calls = []
    monkeypatch.setattr(activity, "_record", lambda db, row: calls.append(row.model_dump()))
    assert send(client, event(network="2001:4860:abcd::/48", country=None)).status_code == 204
    assert calls[-1]["network"] == "2001:4860:abcd::/48"
    assert send(client, event(network="192.168.1.0/24")).status_code == 204
    assert calls[-1]["network"] is None


def test_rejects_large_payload(client, monkeypatch):
    monkeypatch.setattr(activity, "_record", lambda *_: pytest.fail("unexpected write"))
    assert send(client, event(source="x"*500)).status_code == 413


def test_global_process_cap(client, monkeypatch):
    calls = []
    monkeypatch.setattr(activity, "MAX_PER_MINUTE", 2)
    monkeypatch.setattr(activity, "_record", lambda db, row: calls.append(row))
    assert all(send(client).status_code == 204 for _ in range(5))
    assert len(calls) == 2


def test_no_secret_no_ingest(client, monkeypatch):
    monkeypatch.delenv("VISITOR_ACTIVITY_RELAY_SECRET")
    monkeypatch.setattr(activity, "_record", lambda *_: pytest.fail("unexpected write"))
    assert send(client).status_code == 403


def test_admin_only_and_bounded_listing(auth_client, client, db, mock_user):
    assert auth_client.get("/admin/visitor-activity").status_code == 401
    assert client.get("/admin/visitor-activity").status_code == 403
    from datetime import datetime, timedelta, timezone
    db.execute(text("""CREATE TABLE visitor_activity (
        id VARCHAR(36) PRIMARY KEY, visited_at DATETIME, path VARCHAR(1),
        source VARCHAR(24), country VARCHAR(2), network VARCHAR(48))"""))
    recent = datetime.now(timezone.utc) - timedelta(hours=1)
    old = recent - timedelta(days=8)
    values = [{"id": str(uuid4()), "ts": old if i == 102 else recent}
              for i in range(103)]
    db.execute(text("""INSERT INTO visitor_activity (id, visited_at, path, source)
        VALUES (:id, :ts, '/', 'direct-or-unknown')"""), values)
    mock_user.role = "admin"
    response = client.get("/admin/visitor-activity")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    out = response.json()
    assert out["total_events"] == 102 and len(out["rows"]) == 100
    assert out["collection_configured"] is True
    assert out["latest_recorded_at"] == out["rows"][0]["visited_at"]
    assert db.execute(text("SELECT count(*) FROM visitor_activity")).scalar_one() == 102
    db.execute(text("DELETE FROM visitor_activity"))
    empty = client.get("/admin/visitor-activity").json()
    assert empty["collection_configured"] is True and empty["latest_recorded_at"] is None
    assert empty["total_events"] == 0 and empty["rows"] == []
    assert set(out["rows"][0]) == {"visited_at", "path", "source", "country", "network"}
    db.execute(text("DROP TABLE visitor_activity"))

def test_explicit_disabled_backend_rejects_even_valid_relay(client, monkeypatch):
    monkeypatch.setenv("VISITOR_ACTIVITY_COLLECT", "0")
    monkeypatch.setattr(activity, "_record", lambda *_: pytest.fail("unexpected write"))
    assert send(client).status_code == 403

@pytest.mark.parametrize("header", [{"authorization":"Bearer synthetic"}, {"cookie":"session=synthetic"},
                                  {"sec-gpc":"1"}, {"dnt":"1"}])
def test_skip_private_and_opted_out_headers_even_on_signed_payload(client, monkeypatch, header):
    monkeypatch.setattr(activity, "_record", lambda *_: pytest.fail("unexpected write"))
    assert send(client, extra_headers=header).status_code == 403


def test_unknown_country_and_pending_bound(client, monkeypatch):
    calls = []
    monkeypatch.setattr(activity, "_record", lambda db, row: calls.append(row.model_dump()))
    assert send(client, event(country="XX")).status_code == 204
    assert calls[-1]["country"] is None
    assert send(client, event(country="ZZ")).status_code == 204
    assert calls[-1]["country"] is None
    assert activity._allow_write()
    assert activity._allow_write()
    assert not activity._allow_write()
    activity._release_write()
    assert activity._allow_write()
    activity._release_write()
    activity._release_write()
