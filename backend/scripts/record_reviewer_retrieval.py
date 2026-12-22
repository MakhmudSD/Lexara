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
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.pgvector_store import search_bm25_pgvector, search_pgvector

OUTPUT = Path(__file__).resolve().parents[2] / "frontend/src/data/reviewer-retrieval.json"
WORKSPACE = UUID(int=100)
TOP_K = 3
PORT = 55439

# Expected passage IDs are assigned before retrieval runs. Documents are
# synthetic and embedded by a local model, never by a hosted provider.
CORPUS = (
    ("travel-claims", "travel-policy.txt", "§ 2",
     "Submit a travel-expense claim within 30 calendar days of returning. Attach a receipt for any individual expense over $25."),
    ("travel-booking", "travel-policy.txt", "§ 3",
     "Book flights in economy class through the company's travel desk before the trip."),
    ("equipment", "equipment-policy.txt", "§ 1",
     "Return your laptop and keycard to IT on your last working day."),
    ("on-call", "engineering-handbook.txt", "§ 1",
     "The on-call engineer acknowledges a critical incident within 15 minutes."),
    ("time-off", "leave-policy.txt", "§ 4",
     "Request planned annual leave at least 10 calendar days before the first day off."),
    ("reimbursements", "equipment-policy.txt", "§ 5",
     "Reimbursement for personal equipment requires a manager's written approval."),
)
CASES = (
    ("reviewer-answer", "When are travel-expense claims due, and when do I need a receipt?", "travel-claims"),
    ("reviewer-missing", "What is the daily hotel allowance?", None),
    ("transport", "Can I book flights through the travel desk?", "travel-booking"),
    ("offboarding", "When must I return my laptop and keycard?", "equipment"),
    ("incidents", "How soon does the on-call engineer acknowledge a critical incident?", "on-call"),
    ("annual-leave", "How far in advance should I request planned annual leave?", "time-off"),
)


def local_embeddings(path: Path) -> tuple[list[list[float]], list[list[float]]]:
    # Force offline mode before importing the model stack.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(str(path.resolve(strict=True)), device="cpu", local_files_only=True)
    vectors = model.encode([row[3] for row in CORPUS] + [row[1] for row in CASES],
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
    lookup = {}
    for index, ((slug, filename, section, passage), vector) in enumerate(zip(CORPUS, document_vectors, strict=True), 1):
        chunk_id = UUID(int=index + 1000)
        document_id = UUID(int=index + 2000)
        db.execute(text("""
            INSERT INTO documents VALUES (:id, :workspace, :filename, true, true)
        """), {"id": str(document_id), "workspace": str(WORKSPACE), "filename": filename})
        db.execute(text("""
            INSERT INTO document_chunks VALUES
            (:id, :document, :passage, 0, '{}'::jsonb, CAST(:embedding AS vector))
        """), {"id": str(chunk_id), "document": str(document_id), "passage": passage,
               "embedding": json.dumps(vector)})
        lookup[chunk_id] = {"id": slug, "section": section}
    records, gold_ranks = [], []
    for (case_id, question, expected), vector in zip(CASES, query_vectors, strict=True):
        rows = search_bm25_pgvector(db, WORKSPACE, question, vector, TOP_K)
        ranked = [
            {"rank": rank, **lookup[row["chunk_id"]], "file": row["filename"], "passage": row["text"]}
            for rank, row in enumerate(rows, 1)
        ]
        matching_rank = next((hit["rank"] for hit in ranked if hit["id"] == expected), None)
        if expected is not None:
            gold_ranks.append(matching_rank)
        semantic = search_pgvector(db, WORKSPACE, vector, TOP_K)
        records.append({"id": case_id, "question": question, "expectedPassageId": expected,
                        "semanticCandidates": [lookup[row["chunk_id"]]["id"] for row in semantic],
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
        "metrics": {
            "answerableCases": len(gold_ranks),
            "hitAt1": gold_ranks.count(1),
            "hitAtK": sum(rank is not None for rank in gold_ranks),
            "mrrAtK": round(sum(1 / rank for rank in gold_ranks if rank) / len(gold_ranks), 4),
        },
        "cases": records,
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
