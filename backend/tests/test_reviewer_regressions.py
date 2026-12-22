"""Read-only and fault-state checks with SQLite, fixture users, and fake provider output."""
from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest

from app.db.models import Document, DocumentStatus, TokenUsage, User, UserRole
from app.schemas.chat import RetrievedChunk
from app.services.auth_service import create_access_token


def auth(mock_user, mock_runtime):
    # Check actual DB role; serialized role is for UI and does not authorize admin routes.
    token = create_access_token(str(mock_user.id), "member", mock_user.email, mock_runtime.settings)
    return {"Authorization": f"Bearer {token}"}


def workspace(client, mock_user, headers):
    response = client.post("/workspaces", headers=headers, json={
        "name": "reviewer-fixture",
        "organization_id": str(mock_user._test_org_id),
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def sse(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/admin/token-summary"),
    ("GET", "/admin/demo-engagement"),
    ("POST", "/admin/demo-engagement"),
])
def test_admin_routes_require_sign_in_and_db_role(auth_client, mock_user, mock_runtime, method, path):
    payload = {"json": {"label": "fixture"}} if method == "POST" else {}
    assert auth_client.request(method, path, **payload).status_code == 401
    denied = auth_client.request(method, path, headers=auth(mock_user, mock_runtime), **payload)
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


def test_admin_token_summary_empty_fixture(auth_client, db, mock_user, mock_runtime):
    headers = auth(mock_user, mock_runtime)
    mock_user.role = UserRole.ADMIN.value
    db.flush()
    result = auth_client.get("/admin/token-summary", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["total_requests"] == 0
    assert result.json()["total_tokens"] == 0
    assert result.json()["total_cost_usd"] == 0


def test_document_status_reports_ready_then_failed(auth_client, db, mock_user, mock_runtime):
    headers = auth(mock_user, mock_runtime)
    ws = workspace(auth_client, mock_user, headers)
    doc = Document(organization_id=mock_user._test_org_id, workspace_id=UUID(ws), filename="travel-policy.txt",
                   content_type="text/plain", file_size_bytes=25, storage_path="fixture", chunk_count=1,
                   is_processed=True, status=DocumentStatus.READY)
    db.add(doc)
    db.flush()
    path = f"/documents/{doc.id}/status"
    assert auth_client.get(path).status_code == 401
    ready = auth_client.get(path, headers=headers).json()
    assert (ready["filename"], ready["status"], ready["chunk_count"]) == ("travel-policy.txt", "ready", 1)
    doc.status = DocumentStatus.FAILED
    doc.error_message = "Synthetic parsing failure with fixture-internal-detail"
    db.flush()
    failed = auth_client.get(path, headers=headers).json()
    assert failed["status"] == "failed"
    from app.routes.documents import DOCUMENT_PROCESSING_ERROR
    assert failed["error_message"] == DOCUMENT_PROCESSING_ERROR
    assert "fixture-internal-detail" not in str(failed)
    assert doc.error_message == "Synthetic parsing failure with fixture-internal-detail"


@pytest.mark.parametrize("has_evidence", [True, False])
def test_stream_sources_are_exact_and_no_model_is_needed(
    auth_client, db, mock_user, mock_runtime, monkeypatch, has_evidence,
):
    headers = auth(mock_user, mock_runtime)
    ws = workspace(auth_client, mock_user, headers)
    chunk = RetrievedChunk(chunk_id=uuid4(), document_id=uuid4(), filename="travel-policy.txt", chunk_index=0,
                           score=0.82, text="Submit within 30 calendar days of returning.")
    monkeypatch.setattr("app.routes.chat.query_workspace", lambda *args, **kwargs: [chunk] if has_evidence else [])

    async def unexpected_generation(*args, **kwargs):
        pytest.fail("The retrieval-only path must not generate.")

    monkeypatch.setattr("app.routes.chat.generate_answer_stream", unexpected_generation)
    before = db.query(TokenUsage).count()
    response = auth_client.post("/chat/stream", headers=headers, json={"workspace_id": ws, "question": "When is it due?"})
    events = sse(response)
    assert db.query(TokenUsage).count() == before
    assert [event["type"] for event in events] == ["sources", "done"]
    assert events[0]["data"] == ([chunk.model_dump(mode="json")] if has_evidence else [])
    assert events[-1]["data"]["mode"] == "retrieval"


@pytest.mark.parametrize(("provider_key", "expected"), [(None, "search_not_configured"), ("fixture-only", "no_candidates")])
def test_stream_distinguishes_unconfigured_search_from_empty_search(
    auth_client, mock_user, mock_runtime, monkeypatch, provider_key, expected,
):
    headers = auth(mock_user, mock_runtime)
    ws = workspace(auth_client, mock_user, headers)
    monkeypatch.setattr(mock_runtime.settings, "openai_api_key", provider_key)
    monkeypatch.setattr("app.routes.chat.query_workspace", lambda *args, **kwargs: [])
    response = auth_client.post("/chat/stream", headers=headers, json={"workspace_id": ws, "question": "When is it due?"})
    events = sse(response)
    assert [event["type"] for event in events] == ["sources", "done"]
    assert events[0]["data"] == []
    assert events[-1]["data"]["reason"] == expected


def test_stream_masks_unexpected_provider_failure(auth_client, mock_user, mock_runtime, monkeypatch):
    headers = auth(mock_user, mock_runtime)
    ws = workspace(auth_client, mock_user, headers)
    chunk = RetrievedChunk(chunk_id=uuid4(), document_id=uuid4(), filename="travel-policy.txt", chunk_index=0,
                           score=0.82, text="Submit within 30 calendar days of returning.")
    monkeypatch.setattr("app.routes.chat.query_workspace", lambda *args, **kwargs: [chunk])
    monkeypatch.setattr(mock_runtime.settings, "openai_api_key", "fixture-only-not-a-provider-key")

    async def failed_provider(*args, **kwargs):
        yield "Synthetic prefix"
        raise RuntimeError("fixture-internal-provider-detail")

    monkeypatch.setattr("app.routes.chat.generate_answer_stream", failed_provider)
    response = auth_client.post("/chat/stream", headers=headers, json={"workspace_id": ws, "question": "When is it due?"})
    events = sse(response)
    assert [event["type"] for event in events] == ["sources", "delta", "error"]
    assert events[-1]["data"]["code"] == "internal_error"
    assert "try again" in events[-1]["data"]["message"].lower()
    assert "fixture-internal-provider-detail" not in response.text



def test_unrelated_member_cannot_read_document_or_stream_workspace(auth_client, db, mock_user, mock_runtime, monkeypatch):
    owner_headers = auth(mock_user, mock_runtime)
    ws = workspace(auth_client, mock_user, owner_headers)
    doc = Document(organization_id=mock_user._test_org_id, workspace_id=UUID(ws), filename="travel-policy.txt",
                   content_type="text/plain", file_size_bytes=25, storage_path="fixture", chunk_count=1,
                   is_processed=True, status=DocumentStatus.READY)
    other = User(email="reviewer-unrelated@example.test", hashed_password="fixture-unused", full_name="Fixture Member",
                 is_active=True, role=UserRole.MEMBER.value)
    db.add_all([doc, other])
    db.flush()

    def unexpected_retrieval(*args, **kwargs):
        pytest.fail("Workspace access must be checked before retrieval.")

    monkeypatch.setattr("app.routes.chat.query_workspace", unexpected_retrieval)
    other_headers = auth(other, mock_runtime)
    blocked = auth_client.get(f"/documents/{doc.id}/status", headers=other_headers)
    assert blocked.status_code == 403
    response = auth_client.post("/chat/stream", headers=other_headers, json={"workspace_id": ws, "question": "When is it due?"})
    assert response.status_code == 403
