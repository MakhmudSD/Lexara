# Recorded retrieval for the public Lexara demo

The browser replays exact questions and ranked passages from
`frontend/src/data/reviewer-retrieval.json`, alongside clearly labeled,
prewritten example replies. Interruptions are simulated, and conflict and
no-evidence labels are human annotations for the fixture, not judgments
made by the production app. Changing scenarios or opening evidence sends
no API or model request.

## What was measured

- **Corpus:** 20 invented English passages, including nearby clauses in the
  same document and dated editions with inconsistent facts or explicit
  supersession. 24 questions were labeled before retrieval: 20 have one or
  more required passages and four have no supporting passage. The corpus,
  questions, and gold passage IDs are in `backend/scripts/reviewer_corpus.py`.
- **Retrieval:** Existing local `all-MiniLM-L6-v2` checkpoint
  `c9745ed1d9f207416be6d2e6f8de32d1f16199bf` encoded passages and questions
  on CPU in offline mode. Lexara's `search_bm25_pgvector` ran against a
  Unix-socket-only PostgreSQL 18 cluster with pgvector 0.8.2 and grouped
  passages into document chunks. It compares the recorded pgvector cosine
  order, the same production BM25 path with vector candidates disabled
  in the recorder, and Lexara's ordinary reciprocal rank fusion order.
- **Results:** Hit@k asks whether at least one required passage appears in
  the first k results; coverage asks whether *all* required passages are
  present when a question needs several. Each ranking uses the same corpus
  and predeclared exact clause IDs.

  | Method | Hit@1 | Hit@3 | All required@3 | MRR@3 |
  | --- | ---: | ---: | ---: | ---: |
  | BM25 only | 15/20 | 19/20 | 19/20 | 0.8333 |
  | Vector only | 17/20 | 20/20 | 20/20 | 0.9167 |
  | Fused | 16/20 | 20/20 | 20/20 | 0.9000 |

  | Question type | BM25 top 1 / coverage@3 | Vector top 1 / coverage@3 | Fused top 1 / coverage@3 |
  | --- | ---: | ---: | ---: |
  | Standard (5) | 5 / 5 | 5 / 5 | 5 / 5 |
  | Paraphrase (4) | 1 / 3 | 2 / 4 | 2 / 4 |
  | Adjacent clause (6) | 5 / 6 | 6 / 6 | 5 / 6 |
  | Dated version (2) | 1 / 2 | 1 / 2 | 1 / 2 |
  | Version conflict (2) | 2 / 2 | 2 / 2 | 2 / 2 |
  | Multi-passage (1) | 1 / 1 | 1 / 1 | 1 / 1 |

  Vector-only led this fixture on first-rank hits and overall MRR.
  Fusion improved paraphrase MRR (0.7500 vs 0.7083) but lost a first-rank
  hit on an adjacent-clause question. Do not change production weights
  based only on these 20 evidence-bearing fixtures.

- **Where ranking fell short:** First-rank hits were 2/4 for paraphrases,
  5/6 for adjacent clauses, and 1/2 for dated versions. On the April 2025
  backup question the superseded rule ranked first in the fused ranking,
  ahead of the correct replacement. The example is not shown as a correct
  answer in the replay. Both passages were returned on both conflict questions.
- **No evidence:** All three ranking variants returned nearby candidates
  for all four no-evidence questions. That is why these cases are excluded from rank metrics and
  why nearest-neighbor order must not be read as proof of answerability.
  The replay shows "no supporting evidence" from the label. It uses both
  actual retrieved passages for version conflict. One date appears in the
  passage; the other is supplied by an explicit recorded document header,
  which is not embedded or included in the quoted passage. Neither
  date alone establishes which version applies.
- **Generation:** None was run. These are retrieval metrics on a small,
  curated English document set, not an estimate of production model,
  evidence classification, or answer accuracy. This recorder uses a
  local embedding model, not the hosted production embedding provider.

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
recorded semantic order at the SQL seam, reruns BM25-only, checks passages/dates/metrics, and
verifies the browser renders the exact artifact and makes no fetches. It
does not install model weights or start PostgreSQL in CI.

For a separately frozen suite on effective-date boundaries and source provenance, see
[the effective-date holdout baseline](../evals/effective_dates/v1/REPORT.md). It measures retrieval coverage, not
selection or abstention.
