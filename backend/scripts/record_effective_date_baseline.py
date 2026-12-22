"""Record the unchanged Lexara rankers against a separately frozen holdout."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter
from datetime import date
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from unittest.mock import patch
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.pgvector_store import search_bm25_pgvector, search_pgvector

DATASET = "evals/effective_dates/v1/fixtures.json"
FROZEN_LABELS = "a2ec4d3a311182ed2b8b6395129052ebe1086070"
OUTPUT = ROOT / "evals/effective_dates/v1/baseline.json"
TOP_K = 3
WORKSPACE = UUID(int=271)
METHODS = ("bm25", "vector", "fused")


def validate_fixture(fixture):
    clauses = {row["id"]: row for row in fixture["clauses"]}
    assert len(clauses) == len(fixture["clauses"])
    assert len({row["id"] for row in fixture["cases"]}) == len(fixture["cases"])
    for row in clauses.values():
        start, end = row["effective_from"], row["effective_until_exclusive"]
        if start and end:
            assert date.fromisoformat(start) < date.fromisoformat(end)
        for value in (start, end, row["document_date"]):
            if value:
                date.fromisoformat(value)
                assert value in (row["explicit_header"] or row["text"])
        assert set(row["supersedes"]) <= set(clauses)
        for target in row["supersedes"]:
            prior = clauses[target]
            assert (
                row["policy_id"] and row["scope"]
                and (row["policy_id"], row["scope"]) == (prior["policy_id"], prior["scope"])
            ), f"Supersession must stay within the same policy and scope: {row['id']} -> {target}"
    for row in fixture["cases"]:
        date.fromisoformat(row["as_of"])
        gold = row["expected"]
        required = set(gold["required_evidence_ids"])
        allowed = set(gold["allowed_selection_ids"])
        diagnostic = set(gold["diagnostic_clause_ids"])
        assert required | diagnostic <= set(clauses)
        assert not required & diagnostic
        if gold["state"] == "select":
            assert required and allowed and allowed <= required
        elif gold["state"] == "conflict":
            assert len(required) > 1 and not allowed
        else:
            assert gold["state"] == "abstain" and not required and not allowed and diagnostic


def scores(cases, method):
    with_evidence = [case for case in cases if case["expected"]["required_evidence_ids"]]
    abstain = [case for case in cases if case["expected"]["state"] == "abstain"]
    targets = [set(case["expected"]["required_evidence_ids"]) for case in with_evidence]
    ranks = [[index for index, id_ in enumerate(case["rankings"][method], 1) if id_ in gold]
             for case, gold in zip(with_evidence, targets, strict=True)]
    return {
        "evidence_cases": len(with_evidence),
        "hit_at_1": sum(1 in group for group in ranks),
        "hit_at_3": sum(bool(group) for group in ranks),
        "all_required_at_3": sum(len(group) == len(gold) for group, gold in zip(ranks, targets, strict=True)),
        "mrr_at_3": round(sum(1 / min(group) for group in ranks if group) / len(ranks), 4) if ranks else None,
        "abstain_cases": len(abstain),
        "abstain_with_any_candidates": sum(bool(case["rankings"][method]) for case in abstain),
        "abstain_with_diagnostic_hit_at_3": sum(
            bool(set(case["rankings"][method]) & set(case["expected"]["diagnostic_clause_ids"]))
            for case in abstain
        ),
    }


def summarize(cases):
    categories = sorted({case["category"] for case in cases})
    return {
        method: {
            "overall": scores(cases, method),
            "by_category": {
                category: scores([case for case in cases if case["category"] == category], method)
                for category in categories
            },
        }
        for method in METHODS
    }


def capture(db, fixture, document_vectors, query_vectors):
    db.execute(text("CREATE EXTENSION vector"))
    pgvector = db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar_one()
    postgres = int(db.execute(text("SHOW server_version_num")).scalar_one()) // 10000
    db.execute(text("""
        CREATE TEMP TABLE documents (id uuid PRIMARY KEY, workspace_id uuid NOT NULL, filename text NOT NULL,
                                     is_active boolean NOT NULL, is_processed boolean NOT NULL)
    """))
    db.execute(text("""
        CREATE TEMP TABLE document_chunks (id uuid PRIMARY KEY, document_id uuid NOT NULL, text text NOT NULL,
                                          chunk_index int NOT NULL, metadata jsonb NOT NULL,
                                          pgvector_embedding vector(384) NOT NULL)
    """))
    documents, counts, lookup = {}, Counter(), {}
    for index, (row, embedding) in enumerate(zip(fixture["clauses"], document_vectors, strict=True), 1):
        name = row["document"]
        if name not in documents:
            documents[name] = str(UUID(int=2000 + index))
            db.execute(text("INSERT INTO documents VALUES (:id, :workspace, :filename, true, true)"),
                       {"id": documents[name], "workspace": str(WORKSPACE), "filename": name})
        chunk_id = UUID(int=1000 + index)
        db.execute(text("""
            INSERT INTO document_chunks VALUES
            (:chunk, :document, :body, :index, CAST(:meta AS jsonb), CAST(:vector AS vector))
        """), {"chunk": str(chunk_id), "document": documents[name], "body": row["text"], "index": counts[name],
               "meta": json.dumps({key: value for key, value in row.items() if key not in {"id", "text", "document"}}),
               "vector": json.dumps(embedding)})
        lookup[chunk_id] = row["id"]
        counts[name] += 1

    measured = []
    for case, vector in zip(fixture["cases"], query_vectors, strict=True):
        question = case["question"]
        fused = search_bm25_pgvector(db, WORKSPACE, question, vector, TOP_K)
        vector_candidates = search_pgvector(db, WORKSPACE, vector, TOP_K)
        with patch("app.services.pgvector_store.search_pgvector", return_value=[]):
            lexical = search_bm25_pgvector(db, WORKSPACE, question, vector, TOP_K)
        measured.append({
            "id": case["id"], "category": case["category"], "rankings": {
                "bm25": [lookup[row["chunk_id"]] for row in lexical],
                "vector": [lookup[row["chunk_id"]] for row in vector_candidates[:TOP_K]],
                "fused": [lookup[row["chunk_id"]] for row in fused],
            },
            "vector_candidates": [lookup[row["chunk_id"]] for row in vector_candidates],
            "expected": case["expected"],
        })
    return postgres, pgvector, measured


def local_embeddings(fixture, model_dir):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(str(model_dir.resolve(strict=True)), device="cpu", local_files_only=True)
    passages = [row["text"] for row in fixture["clauses"]]  # No header, gold label, or metadata in embeddings.
    questions = [row["question"] for row in fixture["cases"]]
    vectors = model.encode(passages + questions, show_progress_bar=False, normalize_embeddings=True).round(6).tolist()
    return vectors[:len(passages)], vectors[len(passages):]


def run(fixture, pg_bin, documents, queries):
    with tempfile.TemporaryDirectory(prefix="lexara-heldout-", dir="/tmp") as directory:
        root = Path(directory)
        pgdata, socket = root / "data", root / "socket"
        socket.mkdir(mode=0o700)
        env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C"}
        subprocess.run([str(pg_bin / "initdb"), "-D", pgdata, "-A", "trust", "-U", "lexara_fixture",
                        "--no-locale", "-E", "UTF8"], env=env, check=True, stdout=subprocess.DEVNULL)
        port = 55441
        pgctl = [str(pg_bin / "pg_ctl"), "-D", pgdata]
        try:
            subprocess.run([*pgctl, "-l", root / "postgres.log",
                            "-o", f"-c listen_addresses='' -k {shlex.quote(str(socket))} -p {port}",
                            "-w", "start"], env=env, check=True, stdout=subprocess.DEVNULL)
            engine = create_engine(URL.create("postgresql+psycopg2", username="lexara_fixture", database="postgres",
                                              query={"host": str(socket), "port": str(port)}))
            try:
                with Session(engine) as db:
                    return capture(db, fixture, documents, queries)
            finally:
                engine.dispose()
        finally:
            subprocess.run([*pgctl, "-m", "fast", "-w", "stop"], env=env, check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    raw = (ROOT / DATASET).read_bytes()
    frozen = subprocess.check_output(["git", "show", f"{FROZEN_LABELS}:{DATASET}"], cwd=ROOT)
    if raw != frozen:
        raise SystemExit("Fixture changed after labels were frozen. Record future revisions under a new version.")
    fixture = json.loads(raw)
    validate_fixture(fixture)
    documents, queries = local_embeddings(fixture, args.model_dir)
    postgres, pgvector, measured = run(fixture, args.pg_bin, documents, queries)
    result = {
        "dataset": fixture["dataset"], "frozen_labels_commit": FROZEN_LABELS,
        "fixture_sha256": hashlib.sha256(raw).hexdigest(),
        "postgres_major": postgres, "pgvector_version": pgvector, "top_k": TOP_K,
        "local_embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "local_model_checkpoint": args.model_dir.name, "passages": len(fixture["clauses"]),
        "questions": len(fixture["cases"]), "expected_outcomes": dict(Counter(case["expected"]["state"] for case in measured)),
        "selection_measured": False, "abstention_measured": False, "generation_measured": False,
        "results": summarize(measured), "cases": measured,
    }
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if OUTPUT.read_text() != encoded:
            raise SystemExit("Recorded baseline differs from this run.")
    else:
        OUTPUT.write_text(encoded)
    print(json.dumps({method: result["results"][method]["overall"] for method in METHODS}))


if __name__ == "__main__":
    main()
