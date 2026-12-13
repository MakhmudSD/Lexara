"""Tests for RAG retrieval via the chat endpoint."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from app.services.chunking import chunk_text
from app.services.pgvector_store import search_bm25_pgvector
from app.services.query_service import query_workspace


def _make_workspace(client, org_id: str) -> str:
    r = client.post("/workspaces", json={"name": "ret-ws", "organization_id": org_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_query_empty_workspace_returns_no_error(client, mock_user):
    ws_id = _make_workspace(client, str(mock_user._test_org_id))
    r = client.post("/chat/query", json={"question": "anything", "workspace_id": ws_id})
    assert r.status_code == 200, r.text


def test_query_requires_auth(client, db, mock_runtime):
    """Without auth override endpoint must return 401."""
    from unittest.mock import patch
    from app.main import create_app
    from app.core.dependencies import get_db, get_runtime

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_runtime] = lambda: mock_runtime
    from fastapi.testclient import TestClient
    with patch("app.main.run_migrations", return_value=None):
        with TestClient(app, raise_server_exceptions=False) as unauth_client:
            r = unauth_client.post("/chat/query", json={"question": "test", "workspace_id": "00000000-0000-0000-0000-000000000000"})
    assert r.status_code == 401, r.text


def test_query_with_top_k_param(client, mock_user):
    ws_id = _make_workspace(client, str(mock_user._test_org_id))
    r = client.post("/chat/query", json={"question": "Lexara", "workspace_id": ws_id, "top_k": 1})
    assert r.status_code == 200, r.text
    sources = r.json().get("sources", [])
    assert len(sources) <= 1


def test_query_workspace_signature_without_vector_store(client, db, mock_runtime, mock_user):
    ws_id = _make_workspace(client, str(mock_user._test_org_id))
    # Direct signature regression check: query_workspace no longer accepts vector_store.
    result = query_workspace(
        db=db,
        settings=mock_runtime.settings,
        workspace_id=ws_id,
        question="anything",
        top_k=3,
    )
    assert isinstance(result, list)


def test_long_unpunctuated_text_stays_within_chunk_limit():
    text = "한글" * 1000
    chunks = chunk_text(text, chunk_size=500, overlap=100)

    assert all(len(chunk) <= 500 for chunk in chunks)
    assert chunks[0] + "".join(chunk[100:] for chunk in chunks[1:]) == text


def test_hybrid_search_ignores_zero_score_keyword_matches():
    unrelated = {"chunk_id": "unrelated", "text": "Office hours."}
    semantic = {"chunk_id": "semantic", "text": "Expense records."}
    lexical = {"chunk_id": "lexical", "text": "Keep the receipt."}
    db = Mock()
    db.execute.side_effect = [
        Mock(fetchall=lambda: [SimpleNamespace(_mapping=row) for row in (unrelated, semantic, lexical)]),
        Mock(fetchall=lambda: [SimpleNamespace(_mapping={**semantic, "score": 0.8})]),
    ]

    results = search_bm25_pgvector(db, "workspace", "Receipt?", [1.0], top_k=3)

    assert {row["chunk_id"] for row in results} == {"semantic", "lexical"}
    assert next(row["score"] for row in results if row["chunk_id"] == "semantic") == 0.8
