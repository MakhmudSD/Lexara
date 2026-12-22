"""Verify the checked-in evidence with current BM25/RRF on recorded SQL rows."""
from collections import defaultdict
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from app.services.pgvector_store import search_bm25_pgvector
from scripts.record_reviewer_retrieval import OUTPUT, TOP_K, WORKSPACE, summarize_ranking
from scripts.reviewer_corpus import CASES, CORPUS


def test_public_recording_matches_current_ranking_with_recorded_pgvector_candidates():
    record = json.loads(OUTPUT.read_text())
    assert record["k"] == TOP_K
    assert record["passageCount"] == len(CORPUS)
    assert record["generationUsed"] is False
    docs = {}
    chunk_indices = defaultdict(int)
    rows = {}
    source_info = {passage.id: passage for passage in CORPUS}
    for index, passage in enumerate(CORPUS, 1):
        meta = {}
        if passage.document_date:
            meta["documentDate"] = passage.document_date
            meta["documentDateSource"] = "header" if passage.document_header else "passage"
        if passage.document_header:
            meta["documentHeader"] = passage.document_header
        rows[passage.id] = {
            "chunk_id": UUID(int=index + 1000), "document_id": docs.setdefault(passage.file, UUID(int=index + 2000)),
            "filename": passage.file, "chunk_index": chunk_indices[passage.file], "text": passage.text,
            "metadata": meta,
        }
        chunk_indices[passage.file] += 1
    ids = {row["chunk_id"]: slug for slug, row in rows.items()}
    first_ranks = []
    full_coverage = 0
    no_evidence = []
    for fixture, case in zip(CASES, record["cases"], strict=True):
        assert (case["id"], case["question"], case["kind"], case["evidenceStatus"]) == (
            fixture.id, fixture.question, fixture.kind, fixture.evidence_status,
        )
        gold = fixture.required
        assert case["requiredPassageIds"] == list(gold)
        vector_order = case["semanticCandidates"]
        assert set(vector_order).issubset(rows)
        assert len(vector_order) == len(set(vector_order)) == min(len(rows), TOP_K * 4)
        db = Mock()
        db.execute.side_effect = [
            Mock(fetchall=lambda: [SimpleNamespace(_mapping=entry) for entry in rows.values()]),
            Mock(fetchall=lambda: [SimpleNamespace(_mapping={**rows[slug], "score": 0.0}) for slug in vector_order]),
        ]
        hits = search_bm25_pgvector(db, WORKSPACE, fixture.question, [0.0], TOP_K)
        assert [ids[hit["chunk_id"]] for hit in hits] == [item["id"] for item in case["ranked"]]
        lexical_db = Mock()
        lexical_db.execute.return_value.fetchall.return_value = [
            SimpleNamespace(_mapping=entry) for entry in rows.values()
        ]
        with patch("app.services.pgvector_store.search_pgvector", return_value=[]):
            lexical_hits = search_bm25_pgvector(lexical_db, WORKSPACE, fixture.question, [0.0], TOP_K)
        assert [ids[hit["chunk_id"]] for hit in lexical_hits] == case["bm25TopK"]
        for rank, item in enumerate(case["ranked"], 1):
            passage = source_info[item["id"]]
            assert (item["rank"], item["passage"], item["file"], item["section"]) == (
                rank, passage.text, passage.file, passage.section,
            )
            assert item.get("documentDate") == passage.document_date
            if passage.document_header:
                assert item["documentHeader"] == passage.document_header
                assert item["documentDateSource"] == "header"
                assert item["documentDate"] in item["documentHeader"]
                assert item["documentDate"] not in item["passage"]
            elif item.get("documentDate"):
                assert item["documentDateSource"] == "passage"
                assert item["documentDate"] in item["passage"]
                assert "documentHeader" not in item
        if gold:
            ranks = [item["rank"] for item in case["ranked"] if item["id"] in gold]
            first_ranks.append(ranks[0] if ranks else None)
            full_coverage += len(ranks) == len(gold)
        else:
            no_evidence.append(case)

    assert record["metrics"]["fused"]["withEvidence"] == {
        "cases": len(first_ranks),
        "hitAt1": first_ranks.count(1),
        "hitAtK": sum(rank is not None for rank in first_ranks),
        "fullCoverageAtK": full_coverage,
        "mrrAtK": round(sum(1 / rank for rank in first_ranks if rank) / len(first_ranks), 4),
    }
    assert record["metrics"]["fused"]["noEvidenceCases"] == len(no_evidence)
    assert record["metrics"]["fused"]["noEvidenceCasesWithCandidates"] == sum(bool(item["ranked"]) for item in no_evidence)
    for method in ("fused", "bm25", "vector"):
        assert record["metrics"][method] == summarize_ranking(record["cases"], method)
    # The UI must show both sources from the actual top three, not a hard-coded date assumption.
    conflict = next(case for case in record["cases"] if case["id"] == "reviewer-conflict")
    ranked = {item["id"]: item["documentDate"] for item in conflict["ranked"] if item.get("documentDate")}
    assert set(conflict["requiredPassageIds"]) == set(ranked)
    assert len(set(ranked.values())) == 2

    header_only = next(item for item in conflict["ranked"] if item["id"] == "remote-b")
    assert header_only["documentDateSource"] == "header"
    assert header_only["documentDate"] == "2025-06-18"
