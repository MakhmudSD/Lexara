"""pgvector-backed hybrid retrieval helpers."""

from __future__ import annotations

import json
import re
from uuid import UUID

from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session


def _vector_literal(values: list[float]) -> str:
    """Format a Python embedding as pgvector text input."""
    return "[" + ",".join(str(float(value)) for value in values) + "]"


def store_chunk_embedding(
    db: Session,
    chunk_id: UUID,
    embedding: list[float],
    metadata: dict,
) -> None:
    """Store an existing embedding in the caller's transaction."""
    db.execute(
        sql_text(
            """
            UPDATE document_chunks
            SET pgvector_embedding = CAST(:embedding AS vector),
                metadata = CAST(:metadata AS jsonb)
            WHERE id = :chunk_id
            """
        ),
        {
            "embedding": _vector_literal(embedding),
            "metadata": json.dumps(metadata or {}),
            "chunk_id": str(chunk_id),
        },
    )


def search_pgvector(
    db: Session,
    workspace_id: UUID,
    query_embedding: list[float],
    top_k: int,
) -> list[dict]:
    """Semantic similarity search scoped to one workspace."""
    rows = db.execute(
        sql_text(
            """
            SELECT
                dc.id AS chunk_id,
                dc.document_id,
                dc.text,
                dc.chunk_index,
                dc.metadata,
                d.filename,
                1 - (dc.pgvector_embedding <=> CAST(:embedding AS vector)) AS score
            FROM document_chunks dc
            JOIN documents d ON dc.document_id = d.id
            WHERE d.workspace_id = :workspace_id
              AND d.is_active IS TRUE
              AND d.is_processed IS TRUE
              AND dc.pgvector_embedding IS NOT NULL
            ORDER BY dc.pgvector_embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
            """
        ),
        {
            "embedding": _vector_literal(query_embedding),
            "workspace_id": str(workspace_id),
            "limit": top_k * 4,
        },
    ).fetchall()
    return [dict(row._mapping) for row in rows]


def search_bm25_pgvector(
    db: Session,
    workspace_id: UUID,
    query: str,
    query_embedding: list[float],
    top_k: int,
) -> list[dict]:
    """Hybrid BM25 + semantic retrieval with Reciprocal Rank Fusion."""
    from rank_bm25 import BM25Plus

    all_rows = db.execute(
        sql_text(
            """
            SELECT
                dc.id AS chunk_id,
                dc.document_id,
                dc.text,
                dc.chunk_index,
                dc.metadata,
                d.filename
            FROM document_chunks dc
            JOIN documents d ON dc.document_id = d.id
            WHERE d.workspace_id = :workspace_id
              AND d.is_active IS TRUE
              AND d.is_processed IS TRUE
              AND dc.pgvector_embedding IS NOT NULL
            """
        ),
        {"workspace_id": str(workspace_id)},
    ).fetchall()

    if not all_rows:
        return []

    all_dicts = [dict(row._mapping) for row in all_rows]

    tokenized = [re.findall(r"\w+", row["text"].casefold()) for row in all_dicts]
    bm25_ranked = []
    if any(tokenized):
        bm25_scores = BM25Plus(tokenized, delta=0).get_scores(re.findall(r"\w+", query.casefold()))
        bm25_ranked = sorted(
            (i for i, score in enumerate(bm25_scores) if score > 0),
            key=lambda i: (-bm25_scores[i], str(all_dicts[i]["chunk_id"])),
        )[:top_k * 4]
    bm25_rank = {all_dicts[i]["chunk_id"]: rank for rank, i in enumerate(bm25_ranked)}

    semantic_rows = search_pgvector(db, workspace_id, query_embedding, top_k)
    semantic_rank = {row["chunk_id"]: rank for rank, row in enumerate(semantic_rows)}

    k = 60
    all_ids = set(bm25_rank) | set(semantic_rank)
    rrf_scores: dict[UUID, float] = {}
    for cid in all_ids:
        score = 0.0
        if cid in bm25_rank:
            score += 1 / (k + bm25_rank[cid])
        if cid in semantic_rank:
            score += 1 / (k + semantic_rank[cid])
        rrf_scores[cid] = score

    lookup = {row["chunk_id"]: row for row in all_dicts}
    for row in semantic_rows:
        lookup[row["chunk_id"]] = row

    top_ids = sorted(rrf_scores, key=lambda cid: (-rrf_scores[cid], str(cid)))[:top_k]
    results: list[dict] = []
    for cid in top_ids:
        row = lookup.get(cid)
        if row is not None:
            results.append(row)
    return results
