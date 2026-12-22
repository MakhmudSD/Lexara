# Recorded retrieval for the public Lexara demo

The browser replays the questions, ranked passages, and text from
`frontend/src/data/reviewer-retrieval.json`. It combines that recording with
human-written example answers. The interrupted answer is a UI simulation.
Clicking scenarios or opening evidence does not make an API or model request.

## What was measured

- Six invented English policy passages and six hand-labeled questions (five
  answerable, one out of scope). Gold passage IDs are in the recorder.
- Existing local `all-MiniLM-L6-v2` checkpoint `c9745ed1d9f207416be6d2e6f8de32d1f16199bf`
  encoded questions and passages on CPU in offline mode. This is **not**
  the hosted production embedding provider, and no answer model was run.
- The recorder starts an isolated PostgreSQL 18 cluster with pgvector 0.8.2
  on a private Unix socket, inserts synthetic rows into temporary tables,
  and calls Lexara's production `search_bm25_pgvector` function. It outputs
  pgvector cosine order and final BM25Plus + reciprocal rank fusion order.
- On five answerable fixture questions, hit@1 was **5/5**, hit@3 was **5/5**
  and mean reciprocal rank@3 was **1.0**. Hit@k means the labeled passage
  ranks within the first k results. This tiny curated corpus is not a
  production accuracy or answer-quality benchmark.
- For the out-of-scope question about a hotel allowance, pgvector-only
  ranked annual leave first, and hybrid retrieval ranked travel booking
  first. Neither answers the question. The replay uses the human label
  to withhold an answer; it does not claim that production automatically
  rejects unrelated candidates. That case is excluded from the rank metric.

## Reproduce without a hosted service

From `backend/`, with dependencies installed, an existing local model
snapshot, and a local PostgreSQL install whose extension folder already
contains pgvector:

```sh
python scripts/record_reviewer_retrieval.py --pg-bin /path/to/pg/bin \
  --model-dir /path/to/local/all-MiniLM-snapshot --check
```

The recorder does not use your regular database. It starts and removes a
temporary cluster with no TCP listener, forces model downloads off, and
compares the output to the checked-in file. Omit `--check` to regenerate
the recording intentionally. CI reruns the current BM25/RRF code using the
recorded semantic order at the SQL seam, checks metrics and passage text,
and verifies the browser renders the exact artifact and makes no fetches.
It does not install model weights or start PostgreSQL in CI.
