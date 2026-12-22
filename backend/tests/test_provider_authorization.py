"""Synthetic authorization and real SDK transport regression, no network access."""
import asyncio
import json
from unittest.mock import Mock
from uuid import uuid4

import httpx
import openai
import pytest

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.models import Document, DocumentStatus, Organization, TokenUsage, User, UserPlan, Workspace
from app.schemas.chat import RetrievedChunk
from app.services.auth_service import create_access_token
from app.services.embedding_service import _embed_via_openai
from app.services.llm_service import generate_answer, generate_answer_stream
from app.core.provider_errors import provider_auth_error, PROVIDER_AUTH_MESSAGE
from app.core.provider_clients import provider_client, async_provider_client


def _headers(user, runtime, role="member"):
    token = create_access_token(str(user.id), role, user.email, runtime.settings)
    return {"Authorization": f"Bearer {token}"}


def _workspace(db, user, name="Private Korean Law"):
    org = Organization(name=name, slug=f"fixture-{uuid4().hex}", owner_id=user.id)
    db.add(org)
    db.flush()
    ws = Workspace(organization_id=org.id, name=name)
    db.add(ws)
    db.flush()
    return ws


def _own_workspace(client, headers):
    response = client.post("/workspaces/quick", headers=headers, json={"name": "Fixture workspace"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _document(db, ws):
    doc = Document(workspace_id=ws.id, organization_id=ws.organization_id,
                   filename="synthetic-private.txt", storage_path="fixture",
                   content_type="text/plain", file_size_bytes=10,
                   status=DocumentStatus.READY, is_processed=True)
    db.add(doc)
    db.flush()
    return doc


def test_all_scoped_endpoints_require_real_auth_and_workspace_membership(
    auth_client, db, mock_user, mock_runtime, monkeypatch,
):
    alien = User(email=f"{uuid4()}@example.test", hashed_password="synthetic", full_name="Fixture")
    db.add(alien)
    db.flush()
    ws = _workspace(db, alien)
    doc = _document(db, ws)
    headers = _headers(mock_user, mock_runtime, role="admin")  # JWT role cannot override DB role
    mock_runtime.settings.openai_api_key = "synthetic-key"

    forbidden = Mock(side_effect=AssertionError("denial must not call retrieval, providers or storage"))
    for path in (
        "app.routes.chat.query_workspace", "app.routes.chat.generate_answer",
        "app.routes.chat.generate_answer_stream", "app.routes.documents.embed_texts",
        "app.routes.documents._ingest_document_background",
        "app.routes.documents.r2_service.upload_to_r2",
        "app.services.research_agent.loop.run_research_loop",
        "app.services.research_agent.tools.search_workspace_documents_fresh",
    ):
        monkeypatch.setattr(path, forbidden)

    calls = [
        ("POST", path, {"json": {"workspace_id": str(ws.id), "question": "Fixture question"}})
        for path in ("/chat", "/chat/query", "/chat/stream")
    ] + [
        ("POST", path, {"json": {"workspace_id": str(ws.id), "topic": "Fixture question"}})
        for path in ("/research", "/research/stream")
    ] + [
        ("GET", f"/documents?workspace_id={ws.id}", {}),
        ("POST", "/documents/upload", {"data": {"workspace_id": str(ws.id)},
          "files": {"file": ("fixture.txt", b"synthetic", "text/plain")}}),
        ("GET", f"/documents/{doc.id}/status", {}),
        ("GET", f"/documents/{doc.id}/download", {}),
        ("DELETE", f"/documents/{doc.id}", {}),
        ("PATCH", f"/workspaces/{ws.id}/name", {"json": {"name": "forbidden fixture"}}),
        ("DELETE", f"/workspaces/{ws.id}", {}),
        ("POST", "/admin/embeddings/rebuild", {}),
    ]
    for method, path, kwargs in calls:
        assert auth_client.request(method, path, **kwargs).status_code == 401, path
        result = auth_client.request(method, path, headers=headers, **kwargs)
        assert result.status_code in (403, 404), (path, result.text)
    forbidden.assert_not_called()
    assert db.query(Document).filter(Document.id == doc.id).count() == 1
    assert db.query(TokenUsage).count() == 0

    # A law-related *name* is not a visibility policy.
    response = auth_client.get("/legal/workspaces", headers=headers)
    assert response.status_code == 200
    assert str(ws.id) not in response.text
    assert doc.filename not in response.text


def test_inactive_workspace_is_not_accessible(auth_client, db, mock_user, mock_runtime, monkeypatch):
    headers = _headers(mock_user, mock_runtime)
    ws_id = _own_workspace(auth_client, headers)
    assert auth_client.delete(f"/workspaces/{ws_id}", headers=headers).status_code == 204
    spy = Mock(side_effect=AssertionError("inactive workspace must not reach retrieval"))
    monkeypatch.setattr("app.routes.chat.query_workspace", spy)
    response = auth_client.post("/chat/query", headers=headers,
                                json={"workspace_id": ws_id, "question": "Fixture"})
    assert response.status_code == 404
    assert auth_client.get(f"/documents?workspace_id={ws_id}", headers=headers).status_code == 404
    spy.assert_not_called()


def test_legal_quota_blocks_embedding_before_retrieval(auth_client, db, mock_user, mock_runtime, monkeypatch):
    headers = _headers(mock_user, mock_runtime)
    ws_id = _own_workspace(auth_client, headers)
    monkeypatch.setattr("app.routes.chat._is_legal_workspace", lambda *_: True)
    def blocked(*args):
        raise AppError(429, "legal_quota_exceeded", "Fixture quota")
    monkeypatch.setattr("app.routes.chat._check_legal_quota", blocked)
    spy = Mock(side_effect=AssertionError("quota denial must precede embedding"))
    monkeypatch.setattr("app.routes.chat.query_workspace", spy)
    for path in ("/chat/query", "/chat/stream"):
        response = auth_client.post(path, headers=headers,
                                    json={"workspace_id": ws_id, "question": "Fixture"})
        assert response.status_code == 429
    spy.assert_not_called()


@pytest.mark.parametrize("status", [401, 403])
def test_actual_sync_sdk_auth_response_is_one_call_and_sanitized(status, monkeypatch):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(status, headers={"x-should-retry": "true"},
                              json={"error": {"message": "synthetic-sensitive-detail"}})
    with provider_client("synthetic-key", transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr("app.services.embedding_service.provider_client", lambda *_: client)
        with pytest.raises(AppError) as exc:
            _embed_via_openai(["synthetic"], Settings(openai_api_key="synthetic-key"))
    assert len(calls) == 1
    assert (exc.value.status_code, exc.value.code) == (503, "provider_unavailable")
    assert "synthetic-sensitive-detail" not in str(exc.value)


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("stream", [False, True])
def test_actual_async_sdk_auth_response_is_one_call_and_sanitized(status, stream, monkeypatch):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(status, headers={"x-should-retry": "true"},
                              json={"error": {"message": "synthetic-sensitive-detail"}})
    async def run():
        async with async_provider_client("synthetic-key", transport=httpx.MockTransport(respond)) as client:
            monkeypatch.setattr("app.services.llm_service._get_client", lambda _: client)
            settings = Settings(openai_api_key="synthetic-key")
            with pytest.raises(AppError) as exc:
                if stream:
                    async for _ in generate_answer_stream("Fixture?", ["Fixture"], settings):
                        pytest.fail("No answer on authorization failure")
                else:
                    await generate_answer("Fixture?", ["Fixture"], settings)
            assert (exc.value.status_code, exc.value.code) == (503, "provider_unavailable")
            assert "synthetic-sensitive-detail" not in str(exc.value)
    asyncio.run(run())
    assert len(calls) == 1


def test_stream_and_json_distinguish_provider_from_user_auth(auth_client, mock_user, mock_runtime, monkeypatch):
    headers = _headers(mock_user, mock_runtime)
    ws_id = _own_workspace(auth_client, headers)
    monkeypatch.setattr(mock_runtime.settings, "openai_api_key", "synthetic-key")
    chunk = RetrievedChunk(chunk_id=uuid4(), document_id=uuid4(), filename="fixture.txt",
                           chunk_index=0, score=.8, text="Fixture evidence")
    monkeypatch.setattr("app.routes.chat.query_workspace", lambda *a, **k: [chunk])
    async def failure(*a, **k):
        raise provider_auth_error()
    async def failed_stream(*a, **k):
        raise provider_auth_error()
        yield ""
    monkeypatch.setattr("app.routes.chat.generate_answer", failure)
    monkeypatch.setattr("app.routes.chat.generate_answer_stream", failed_stream)
    body = {"workspace_id": ws_id, "question": "Fixture"}
    result = auth_client.post("/chat/query", headers=headers, json=body)
    assert result.status_code == 503
    assert result.json()["error"]["code"] == "provider_unavailable"
    response = auth_client.post("/chat/stream", headers=headers, json=body)
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert [event["type"] for event in events] == ["sources", "error"]
    assert events[-1]["data"] == {"code": "provider_unavailable", "message": PROVIDER_AUTH_MESSAGE}
    assert auth_client.post("/chat/query", json=body).status_code == 401


@pytest.mark.parametrize("path", ["/research", "/research/stream"])
def test_research_provider_auth_stops_after_first_call(
    path, auth_client, db, mock_user, mock_runtime, monkeypatch,
):
    mock_user.plan = UserPlan.PRO
    db.flush()
    headers = _headers(mock_user, mock_runtime)
    ws = _own_workspace(auth_client, headers)
    monkeypatch.setattr(mock_runtime.settings, "openai_api_key", "synthetic-key")
    calls = []
    def respond(request):
        calls.append(request.url.path)
        return httpx.Response(403, headers={"x-should-retry": "true"},
                              json={"error": {"message": "synthetic-sensitive-detail"}})
    real_client = async_provider_client("synthetic-key", transport=httpx.MockTransport(respond))
    monkeypatch.setattr("app.core.provider_clients.async_provider_client", lambda *_: real_client)
    fallback = Mock(side_effect=AssertionError("must not attempt tools or more models after auth failure"))
    monkeypatch.setattr("app.services.research_agent.tools.search_workspace_documents", fallback)
    monkeypatch.setattr("app.services.research_agent.tools.search_workspace_documents_fresh", fallback)
    monkeypatch.setattr("app.services.research_agent.tools.search_web", fallback)
    try:
        response = auth_client.post(path, headers=headers, json={"workspace_id": ws, "topic": "Fixture topic"})
    finally:
        asyncio.run(real_client.close())
    assert len(calls) == 1
    assert "synthetic-sensitive-detail" not in response.text
    assert "provider_unavailable" in response.text
    if path.endswith("stream"):
        assert response.status_code == 200
        assert '"type": "complete"' not in response.text
    else:
        assert response.status_code == 503
    fallback.assert_not_called()


def test_research_fresh_search_does_not_turn_auth_failure_into_empty_evidence(
    db, mock_user, mock_runtime, auth_client, monkeypatch,
):
    from app.services.research_agent.tools import search_workspace_documents_fresh
    headers = _headers(mock_user, mock_runtime)
    ws = _own_workspace(auth_client, headers)
    monkeypatch.setattr("app.db.SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    spy = Mock(side_effect=provider_auth_error())
    monkeypatch.setattr("app.services.query_service.query_workspace", spy)
    from uuid import UUID
    with pytest.raises(AppError, match="temporarily unavailable") as exc:
        search_workspace_documents_fresh(UUID(ws), "Fixture", user_id=str(mock_user.id))
    assert exc.value.code == "provider_unavailable"
    assert spy.call_count == 1


def test_ingestion_provider_auth_is_terminal_and_safe(db, mock_user, mock_runtime, monkeypatch, tmp_path):
    from app.routes.documents import _ingest_document_background
    ws = _workspace(db, mock_user)
    doc = _document(db, ws)
    doc_id = doc.id
    # The in-memory session is isolated to this test; no production DB is used.
    monkeypatch.setattr("app.routes.documents.SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    spy = Mock(side_effect=provider_auth_error())
    monkeypatch.setattr("app.routes.documents.embed_texts", spy)
    sleep = Mock(side_effect=AssertionError("provider authorization failure is terminal"))
    monkeypatch.setattr("time.sleep", sleep)
    data = tmp_path / "fixture.txt"
    data.write_text("synthetic text")
    # Persisted message is checked without committing or retaining test data.
    fail = Mock()
    monkeypatch.setattr("app.routes.documents.document_crud.mark_document_failed", fail)
    # avoid rollback of outer fixture transaction, since failure happens before writes
    monkeypatch.setattr(db, "rollback", lambda: None)
    _ingest_document_background(document_id=doc_id, temp_path=str(data), workspace_id=str(ws.id),
                                raw_text="synthetic text", settings=mock_runtime.settings)
    assert spy.call_count == 1
    sleep.assert_not_called()
    assert fail.call_count == 1
    assert fail.call_args.args[2] == PROVIDER_AUTH_MESSAGE


def test_authorized_legal_workspace_still_lists_active_documents(auth_client, db, mock_user, mock_runtime):
    headers = _headers(mock_user, mock_runtime)
    response = auth_client.post("/workspaces", headers=headers,
        json={"name": "Fixture Korean Law", "organization_id": str(mock_user._test_org_id)})
    assert response.status_code == 201
    ws = db.query(Workspace).filter(Workspace.id == response.json()["id"]).one()
    document = _document(db, ws)
    result = auth_client.get("/legal/workspaces", headers=headers)
    assert result.status_code == 200
    found = next(item for item in result.json() if item["id"] == str(ws.id))
    assert found["documents"] == [{"id": str(document.id), "filename": document.filename}]


def test_transient_sdk_rate_limit_can_retry_and_succeed(monkeypatch):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0.001"},
                                  json={"error": {"message": "synthetic transient rate limit"}})
        return httpx.Response(200, json={
            "id": "fixture", "object": "chat.completion", "created": 0, "model": "gpt-4o-mini",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "Fixture answer"},
                         "finish_reason": "stop"}],
        })
    async def run():
        async with async_provider_client("synthetic-key", transport=httpx.MockTransport(respond)) as client:
            monkeypatch.setattr("app.services.llm_service._get_client", lambda _: client)
            answer, _ = await generate_answer("Fixture?", ["Fixture"], Settings(openai_api_key="synthetic-key"))
            assert answer == "Fixture answer"
    asyncio.run(run())
    assert len(calls) == 2


def test_document_status_preserves_only_safe_new_failure_message(auth_client, db, mock_user, mock_runtime):
    headers = _headers(mock_user, mock_runtime)
    response = auth_client.post("/workspaces", headers=headers,
        json={"name": "Fixture provider error", "organization_id": str(mock_user._test_org_id)})
    assert response.status_code == 201
    ws = db.query(Workspace).filter(Workspace.id == response.json()["id"]).one()
    doc = _document(db, ws)
    doc.status = DocumentStatus.FAILED
    doc.error_message = PROVIDER_AUTH_MESSAGE
    db.flush()
    result = auth_client.get(f"/documents/{doc.id}/status", headers=headers)
    assert result.status_code == 200
    assert result.json()["error_message"] == PROVIDER_AUTH_MESSAGE


@pytest.mark.parametrize("path", ["/research", "/research/stream"])
@pytest.mark.parametrize("status", [401, 403])
def test_research_web_auth_failure_is_distinct_and_terminal(
    path, status, auth_client, db, mock_user, mock_runtime, monkeypatch,
):
    mock_user.plan = UserPlan.PRO
    db.flush()
    headers = _headers(mock_user, mock_runtime)
    ws = _own_workspace(auth_client, headers)
    monkeypatch.setattr(mock_runtime.settings, "openai_api_key", "synthetic-key")
    monkeypatch.setattr(mock_runtime.settings, "tavily_api_key", "synthetic-web-key")

    model_calls = []
    def model_respond(request):
        model_calls.append(request.url.path)
        assert len(model_calls) == 1, "No subsequent model call after denied web access"
        return httpx.Response(200, json={
            "id": "fixture", "object": "chat.completion", "created": 0, "model": "gpt-4o-mini",
            "choices": [{"index": 0, "message": {"role": "assistant",
                "content": '{"plan":"Fixture","queries":["Synthetic query"]}'}, "finish_reason": "stop"}],
        })
    real_client = async_provider_client("synthetic-key", transport=httpx.MockTransport(model_respond))
    monkeypatch.setattr("app.core.provider_clients.async_provider_client", lambda *_: real_client)
    monkeypatch.setattr("app.services.research_agent.tools.search_workspace_documents", lambda *a, **k: [])
    monkeypatch.setattr("app.services.research_agent.tools.search_workspace_documents_fresh", lambda *a, **k: [])
    web_calls = []
    def mock_web(url, **kwargs):
        web_calls.append(url)
        return httpx.Response(status, json={"error": "synthetic-sensitive-web-detail"})
    monkeypatch.setattr("httpx.post", mock_web)
    try:
        response = auth_client.post(path, headers=headers,
            json={"workspace_id": ws, "topic": "Fixture topic", "include_web": True})
    finally:
        asyncio.run(real_client.close())
    assert len(model_calls) == len(web_calls) == 1
    assert "web_search_unavailable" in response.text
    assert "Web search is temporarily unavailable." in response.text
    assert "synthetic-sensitive-web-detail" not in response.text
    assert "provider_unavailable" not in response.text
    assert response.status_code == (200 if path.endswith("stream") else 503)
