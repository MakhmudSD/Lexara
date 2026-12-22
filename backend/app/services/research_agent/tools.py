"""Research agent tools: workspace document search and web search via Tavily."""

from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


def search_workspace_documents(
    db: Session,
    workspace_id: UUID,
    query: str,
    settings: Settings,
    top_k: int = 5,
) -> list[dict]:
    """Return the top-k chunks from the workspace that match the query."""
    from app.services.query_service import query_workspace

    results = query_workspace(
        db=db,
        settings=settings,
        workspace_id=workspace_id,
        question=query,
        top_k=top_k,
    )
    return [
        {
            "filename": r.filename or "",
            "text": r.text,
            "score": r.score,
        }
        for r in results
    ]


def search_workspace_documents_fresh(
    workspace_id: UUID,
    query: str,
    top_k: int = 5,
    *,
    user_id: str,
) -> list[dict]:
    """Search workspace documents using a fresh DB session (safe inside async generators)."""
    from app.db import SessionLocal
    from app.core.config import get_settings
    from app.services.query_service import query_workspace
    from app.db.models import User
    from app.routes.workspaces import _assert_workspace_access

    settings = get_settings()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
        if user is None:
            raise AppError(401, "invalid_token", "Invalid or expired token.")
        _assert_workspace_access(workspace_id, user, db)
        results = query_workspace(
            db=db,
            settings=settings,
            workspace_id=workspace_id,
            question=query,
            top_k=top_k,
        )
        return [
            {
                "filename": r.filename or "",
                "text": r.text,
                "score": r.score,
            }
            for r in results
        ]
    except AppError:
        # Authorization and provider failures are terminal, not empty evidence.
        raise
    except Exception as exc:
        logger.warning("workspace_search_fresh_failed error_type=%s", type(exc).__name__)
        raise AppError(503, "retrieval_unavailable", "Document search is temporarily unavailable.") from None
    finally:
        db.close()


def search_web(query: str, tavily_api_key: str, max_results: int = 5) -> list[dict]:
    """Search the web via Tavily API. Returns empty list if key is not set."""
    if not tavily_api_key:
        logger.debug("Tavily API key not set; skipping web search")
        return []
    try:
        import httpx

        resp = httpx.post(
            "https://api.tavily.com/search",
            json={
                "api_key": tavily_api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            },
            timeout=15.0,
        )
        if resp.status_code in (401, 403):
            raise AppError(503, "web_search_unavailable",
                           "Web search is temporarily unavailable. Please try again later or contact support.")
        resp.raise_for_status()
        data = resp.json()
        return [
            {
                "url": r.get("url", ""),
                "title": r.get("title", ""),
                "content": r.get("content", ""),
                "score": r.get("score", 0.0),
            }
            for r in data.get("results", [])
        ]
    except AppError:
        raise
    except Exception as exc:
        logger.warning("Tavily web search failed error_type=%s", type(exc).__name__)
        return []
