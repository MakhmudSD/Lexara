# Effective-date held-out fixture v1 (before measurement)

This separate, entirely synthetic benchmark is not the public reviewer-demo
corpus. Neither the clauses nor the expected outcomes should be changed after
the first baseline run to rescue a result. Later revisions belong in a new
version directory. This fixture does not alter retrieval, generation, or
production configuration.

- `as_of` is supplied by the question/test harness, not the wall clock.
  Effective intervals are inclusive at `effective_from` and exclusive at
  `effective_until_exclusive`. A missing end is open-ended only when the
  applicable effective start and authoritative provenance are stated.
- `document_date` is a publication or document date. It does not establish
  effectiveness. Effective dates and supersession must be backed by the
  fixture's explicit header or text. Unverified provenance or missing policy
  identity cannot be repaired by similarities or file names.
- `expected.state` is a **human gold annotation**, not a classifier or a
  selection implementation. Outcomes are `select`, `conflict`, and
  `abstain`. Allowed selection is an exact clause ID. A conflict is only
  between incompatible applicable provisions for the same policy and scope.
  Separate scopes with missing context require clarification, not arbitrary
  selection. Agreeing overlaps are not conflicts.
- `required_evidence` lists the exact clauses a later method must have for a
  supported selection or conflict. An abstention has no positive supporting
  clauses here. `diagnostic_evidence` lists useful context for an abstention
  or counterexample and is reported separately, never as a retrieval hit for
  an answer. Lack of supporting evidence is not a proof about other policies
  outside this corpus.

The unchanged BM25, vector, and fused ranking baselines can be evaluated for
clause hit@1, hit@3, complete required evidence@3, reciprocal rank, and whether
candidate passages also appear for abstention cases. They do not apply
effective intervals or policy identity/provenance, select an answer, detect
conflicts, or abstain. Do not treat rank 1 as a product decision or use these
labels as a selector. Do not use a hosted model or read production data.
