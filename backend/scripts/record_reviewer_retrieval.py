"""Record real BM25+pgvector retrieval from synthetic data, with no external API."""
from __future__ import annotations

import argparse
import json
import os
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.pgvector_store import search_bm25_pgvector, search_pgvector
from scripts.reviewer_corpus import CASES, CORPUS

OUTPUT = Path(__file__).resolve().parents[2] / "frontend/src/data/reviewer-retrieval.json"
WORKSPACE = UUID(int=100)
TOP_K = 3
PORT = 55439

def local_embeddings(path: Path) -> tuple[list[list[float]], list[list[float]]]:
    # Force offline mode before importing the model stack.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(str(path.resolve(strict=True)), device="cpu", local_files_only=True)
    vectors = model.encode([passage.text for passage in CORPUS] + [case.question for case in CASES],
                           normalize_embeddings=True, show_progress_bar=False).round(6).tolist()
    return vectors[:len(CORPUS)], vectors[len(CORPUS):]


def capture(db: Session, document_vectors: list, query_vectors: list, checkpoint: str) -> dict:
    db.execute(text("CREATE EXTENSION vector"))
    version = db.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar_one()
    postgres_major = int(db.execute(text("SHOW server_version_num")).scalar_one()) // 10000
    db.execute(text("""
        CREATE TEMP TABLE documents (
          id uuid PRIMARY KEY, workspace_id uuid NOT NULL, filename text NOT NULL,
          is_active boolean NOT NULL, is_processed boolean NOT NULL
        )
    """))
    db.execute(text("""
        CREATE TEMP TABLE document_chunks (
          id uuid PRIMARY KEY, document_id uuid NOT NULL, text text NOT NULL,
          chunk_index int NOT NULL, metadata jsonb NOT NULL, pgvector_embedding vector(384) NOT NULL
        )
    """))
    lookup, document_ids, chunk_counts = {}, {}, {}
    for index, (passage, vector) in enumerate(zip(CORPUS, document_vectors, strict=True), 1):
        chunk_id = UUID(int=index + 1000)
        if passage.file not in document_ids:
            document_ids[passage.file] = UUID(int=index + 2000)
            chunk_counts[passage.file] = 0
            db.execute(text("""
                INSERT INTO documents VALUES (:id, :workspace, :filename, true, true)
            """), {"id": str(document_ids[passage.file]), "workspace": str(WORKSPACE), "filename": passage.file})
        chunk_index = chunk_counts[passage.file]
        chunk_counts[passage.file] += 1
        metadata = {}
        if passage.document_date is not None:
            date_evidence = passage.document_header or passage.text
            if passage.document_date not in date_evidence:
                raise ValueError(f"Unstated document date in fixture {passage.id}")
            metadata["documentDate"] = passage.document_date
            metadata["documentDateSource"] = "header" if passage.document_header else "passage"
        if passage.document_header:
            metadata["documentHeader"] = passage.document_header
        db.execute(text("""
            INSERT INTO document_chunks VALUES
            (:id, :document, :passage, :index, CAST(:metadata AS jsonb), CAST(:embedding AS vector))
        """), {"id": str(chunk_id), "document": str(document_ids[passage.file]), "passage": passage.text,
               "index": chunk_index, "metadata": json.dumps(metadata), "embedding": json.dumps(vector)})
        lookup[chunk_id] = {"id": passage.id, "section": passage.section}

    records = []
    for case, vector in zip(CASES, query_vectors, strict=True):
        rows = search_bm25_pgvector(db, WORKSPACE, case.question, vector, TOP_K)
        ranked = [
            {"rank": rank, **lookup[row["chunk_id"]], **row["metadata"], "file": row["filename"], "passage": row["text"]}
            for rank, row in enumerate(rows, 1)
        ]
        semantic = search_pgvector(db, WORKSPACE, vector, TOP_K)
        # Execute the exact production BM25 path, removing only its vector
        # input in this local measurement. No production setting changes.
        with patch("app.services.pgvector_store.search_pgvector", return_value=[]):
            lexical = search_bm25_pgvector(db, WORKSPACE, case.question, vector, TOP_K)
        records.append({"id": case.id, "question": case.question, "kind": case.kind,
                        "evidenceStatus": case.evidence_status, "requiredPassageIds": list(case.required),
                        "semanticCandidates": [lookup[row["chunk_id"]]["id"] for row in semantic],
                        "bm25TopK": [lookup[row["chunk_id"]]["id"] for row in lexical],
                        "ranked": ranked})
    return {
        "method": "Lexara BM25Plus + pgvector cosine + reciprocal rank fusion",
        "postgresMajor": postgres_major,
        "pgvectorVersion": version,
        "passageCount": len(CORPUS),
        "k": TOP_K,
        "embeddingModel": "sentence-transformers/all-MiniLM-L6-v2",
        "embeddingCheckpoint": checkpoint,
        "localEmbeddings": True,
        "generationUsed": False,
        "evidenceLabels": "human-labeled synthetic fixtures; not classifier output",
        "metrics": {
            "fused": summarize_ranking(records, "fused"),
            "bm25": summarize_ranking(records, "bm25"),
            "vector": summarize_ranking(records, "vector"),
        },
        "cases": records,
    }


def summarize_ranking(records: list[dict], method: str) -> dict:
    def order(case: dict) -> list[str]:
        if method == "bm25":
            return case["bm25TopK"]
        if method == "vector":
            return case["semanticCandidates"][:TOP_K]
        if method == "fused":
            return [item["id"] for item in case["ranked"]]
        raise ValueError(f"Unknown ranking method: {method}")

    def rates(cases: list[dict]) -> dict:
        all_required = [(set(case["requiredPassageIds"]), order(case)) for case in cases]
        matches = [
            [rank for rank, slug in enumerate(ranked, 1) if slug in required]
            for required, ranked in all_required
        ]
        return {
            "cases": len(cases),
            "hitAt1": sum(1 in ranks for ranks in matches),
            "hitAtK": sum(bool(ranks) for ranks in matches),
            "fullCoverageAtK": sum(len(ranks) == len(required) for ranks, (required, _) in zip(matches, all_required)),
            "mrrAtK": round(sum(1 / min(ranks) for ranks in matches if ranks) / len(cases), 4) if cases else None,
        }

    eligible = [case for case in records if case["requiredPassageIds"]]
    kinds = sorted({case["kind"] for case in eligible})
    return {
        "withEvidence": rates(eligible),
        "byKind": {kind: rates([case for case in eligible if case["kind"] == kind]) for kind in kinds},
        "noEvidenceCases": len(records) - len(eligible),
        "noEvidenceCasesWithCandidates": sum(bool(order(case)) for case in records if not case["requiredPassageIds"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", required=True, type=Path, help="Folder with initdb and pg_ctl")
    parser.add_argument("--model-dir", required=True, type=Path, help="Existing local MiniLM snapshot directory")
    parser.add_argument("--check", action="store_true", help="Verify the checked-in recording")
    args = parser.parse_args()
    document_vectors, query_vectors = local_embeddings(args.model_dir)
    with tempfile.TemporaryDirectory(prefix="lexara-fixture-", dir="/tmp") as directory:
        root = Path(directory)
        pgdata, socket = root / "data", root / "socket"
        socket.mkdir(mode=0o700)
        env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C"}
        subprocess.run([str(args.pg_bin / "initdb"), "-D", pgdata, "-A", "trust", "-U", "lexara_fixture",
                        "--no-locale", "-E", "UTF8"], env=env, check=True, stdout=subprocess.DEVNULL)
        pgctl = [str(args.pg_bin / "pg_ctl"), "-D", pgdata]
        try:
            subprocess.run([*pgctl, "-l", root / "postgres.log", "-o",
                            f"-c listen_addresses='' -k {shlex.quote(str(socket))} -p {PORT}", "-w", "start"],
                           env=env, check=True, stdout=subprocess.DEVNULL)
            engine = create_engine(URL.create("postgresql+psycopg2", username="lexara_fixture", database="postgres",
                                              query={"host": str(socket), "port": str(PORT)}))
            try:
                with Session(engine) as db:
                    recording = capture(db, document_vectors, query_vectors, args.model_dir.name)
            finally:
                engine.dispose()
        finally:
            subprocess.run([*pgctl, "-m", "fast", "-w", "stop"], env=env, check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    content = json.dumps(recording, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if OUTPUT.read_text() != content:
            raise SystemExit("Reviewer retrieval recording does not match this run.")
    else:
        OUTPUT.write_text(content)
    print(json.dumps(recording["metrics"]))


if __name__ == "__main__":
    main()
