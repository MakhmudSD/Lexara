# Effective-date holdout v1: retrieval baseline

The 22 invented clauses and 20 as-of questions were frozen in commit
`a2ec4d3a311182ed2b8b6395129052ebe1086070` **before** any baseline
measurement. The runner refuses to evaluate changed fixture bytes. This is a
separate synthetic corpus from the public replay, not a production traffic
sample, a legal reference, or a tuning set. Gold labels: **9 select,
1 conflict, 10 abstain**. No selector, classifier, or answer generation
was run.

## Evidence retrieval only

| Ranking | Required-clause hit@1 | Any required @3 | All required @3 | MRR@3 | Candidates in gold-abstain cases |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 only | 6/10 | 10/10 | 10/10 | 0.80 | 10/10 |
| Vector only | 8/10 | 10/10 | 10/10 | 0.90 | 10/10 |
| Fused | 6/10 | 10/10 | 10/10 | 0.80 | 10/10 |

The positive denominator includes nine selection cases and the one
two-clause conflict, not cases expected to abstain. Hit@1 means that a
required exact clause ranked first, not that a policy was chosen or a
question answered correctly; coverage@3 requires *every* specified clause.
For example, the agreeing-overlap control requires both clauses for full
coverage, although either is allowed as support. All three rankers also
retrieved at least one labeled diagnostic clause in each abstention case.
A diagnostic hit is **not** positive evidence and is **not** an abstention
decision. Full per-category metrics and exact candidate IDs are in
[`baseline.json`](baseline.json).

Vector-only led on top-one retrieval in this set; both advantages over
fusion occurred among boundary/overlap cases (boundary **2/3 vs 1/3**,
overlap **3/3 vs 2/3**). This tiny holdout does not justify changing
production ranking weights.

## Before testing a selector

These synthetic headers have known provenance because the fixture author
supplied it. This does not establish that real header extraction, scope
assignment, or source verification is correct.

Metadata alone can identify an active set, not whether the active clauses
agree or contradict each other. A later selector must compare their
substantive provisions (or independently verified structured values), or
abstain if it cannot determine agreement. It must not receive the fixture's
gold policy/scope labels as normal query inputs. A run supplied with those
labels would be an **oracle benchmark**, not evidence that the app can
infer policy or scope from a user's question. Report that run separately
from any end-to-end evaluation.

## Independent hand-check

- **Inclusive start / exclusive end:** `new-rule-first-day` asks for the
  policy on 2025-04-01. The explicit headers place `backup-2024#7` in
  **[2024-10-01, 2025-04-01)** and `backup-2025#7` in
  **[2025-04-01, open end)**. The acceptable clause is therefore
  `backup-2025#7` (30 days). Fused returned the old seven-day clause first,
  the applicable 30-day clause second, and the application *logs* clause
  third. This passes complete evidence@3 but fails hit@1. The baseline
  did not choose the obsolete rule or the replacement.
- **Conflicting active versions:** On 2025-07-14 both payment-outage
  clauses are active, for the same scope, and say 10 versus 20 minutes.
  No supersession is stated. Fused positions 1 and 2 contain both
  conflicting clauses; an eventual selector should expose both, not
  assume the latest start date overrides an earlier version.
- **No applicable evidence:** `published-but-future` asks as of
  2025-11-30. `audit-vnext#2` was published on 2025-10-12 but explicitly
  takes effect on 2025-12-01. Fused ranked it first. That is a useful
  diagnostic candidate and not support for answering the as-of question.
- **Publication is not effectiveness:** `training-published#4` states a
  fee cap and a publication date, but no effective date. An exact lexical
  hit is insufficient to say it applied on 2025-03-20.

See [the frozen labeling protocol](PROTOCOL.md) for scope, provenance,
boundaries, and the difference between conflicting provisions and
missing scope.

## Reproduce

From `backend/`, use a local PostgreSQL 18 installation with pgvector
0.8.2 and an existing local `all-MiniLM-L6-v2` snapshot
`c9745ed1d9f207416be6d2e6f8de32d1f16199bf`. The fixture freeze commit
must be present in the local clone.

```sh
python scripts/record_effective_date_baseline.py --pg-bin /path/to/pg/bin \
  --model-dir /path/to/local/MiniLM-snapshot --check
```

The recorder starts and removes a disposable Unix-socket-only PostgreSQL
cluster, uses temporary tables, groups clause rows by their fixture
document, and forces the local model offline. It embeds only synthetic
passage text and questions, not the oracle labels or explicit headers.
The unchanged production ranker has the fixture metadata in its SQL rows,
but does not interpret it. BM25-only removes the semantic input inside
the recorder; vector-only records pgvector order. A fresh repeat matched
the artifact byte for byte. Existing CI validates label/record consistency
and metrics without installing model weights or starting an extra
database. No production database, hosted model, or paid API was used.
