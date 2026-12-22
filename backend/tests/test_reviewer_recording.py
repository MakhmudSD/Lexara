"""Verify the checked-in evidence with current BM25/RRF on recorded SQL rows."""
import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

from app.services.pgvector_store import search_bm25_pgvector
from scripts.record_reviewer_retrieval import CASES, CORPUS, OUTPUT, TOP_K, WORKSPACE


def test_public_recording_matches_current_ranking_with_recorded_pgvector_candidates():
    record = json.loads(OUTPUT.read_text())
    assert record["k"] == TOP_K
    assert record["passageCount"] == len(CORPUS)
    assert record["generationUsed"] is False
    rows = {
        slug: {"chunk_id": UUID(int=index + 1000), "document_id": UUID(int=index + 2000),
               "filename": filename, "chunk_index": 0, "text": passage, "metadata": {}}
        for index, (slug, filename, _section, passage) in enumerate(CORPUS, 1)
    }
    ids = {row["chunk_id"]: slug for slug, row in rows.items()}
    ranks = []
    for (case_id, question, gold), case in zip(CASES, record["cases"], strict=True):
        assert (case["id"], case["question"], case["expectedPassageId"]) == (case_id, question, gold)
        vector_order = case["semanticCandidates"]
        assert set(vector_order) == set(rows)
        assert len(vector_order) == len(rows)
        db = Mock()
        db.execute.side_effect = [
            Mock(fetchall=lambda: [SimpleNamespace(_mapping=entry) for entry in rows.values()]),
            Mock(fetchall=lambda: [SimpleNamespace(_mapping={**rows[slug], "score": 0.0}) for slug in vector_order]),
        ]
        hits = search_bm25_pgvector(db, WORKSPACE, question, [0.0], TOP_K)
        assert [ids[hit["chunk_id"]] for hit in hits] == [item["id"] for item in case["ranked"]]
        for rank, item in enumerate(case["ranked"], 1):
            assert item["rank"] == rank
            assert item["passage"] == rows[item["id"]]["text"]
            assert item["file"] == rows[item["id"]]["filename"]
        if gold is not None:
            ranks.append(next((item["rank"] for item in case["ranked"] if item["id"] == gold), None))
    assert record["metrics"] == {
        "answerableCases": len(ranks),
        "hitAt1": ranks.count(1),
        "hitAtK": sum(rank is not None for rank in ranks),
        "mrrAtK": round(sum(1 / rank for rank in ranks if rank) / len(ranks), 4),
    }
    # This real lack-of-evidence recording still has candidate rankings. It
    # intentionally does not assert that production retrieval auto-abstains.
    out_of_scope = next(case for case in record["cases"] if case["id"] == "reviewer-missing")
    assert out_of_scope["expectedPassageId"] is None
    assert out_of_scope["semanticCandidates"][0] != out_of_scope["ranked"][0]["id"]
