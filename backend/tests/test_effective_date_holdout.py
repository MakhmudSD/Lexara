"""Keep frozen effective-date fixtures separate from retrieval claims."""
from collections import Counter
import hashlib
import json

import pytest

from scripts.record_effective_date_baseline import DATASET, FROZEN_LABELS, METHODS, OUTPUT, ROOT, summarize, validate_fixture


# CI may check out only the current commit. Pin v1 independently of the
# report so regenerating both JSON files cannot silently redefine the holdout.
V1_FROZEN_FIXTURE_SHA256 = "38ad0ff5fc16825f574d2b05cfefc3f95a6280fa36dec3a4637977cd865d3bd6"


def test_recorded_rankings_reference_the_frozen_exact_clause_labels():
    raw = (ROOT / DATASET).read_bytes()
    fixture = json.loads(raw)
    validate_fixture(fixture)
    result = json.loads(OUTPUT.read_text())
    assert result["frozen_labels_commit"] == FROZEN_LABELS
    assert hashlib.sha256(raw).hexdigest() == V1_FROZEN_FIXTURE_SHA256, "Freeze a new fixture version instead of editing v1."
    assert result["fixture_sha256"] == V1_FROZEN_FIXTURE_SHA256
    assert result["dataset"] == fixture["dataset"]
    assert result["selection_measured"] is result["abstention_measured"] is result["generation_measured"] is False
    assert result["passages"] == len(fixture["clauses"])
    assert result["questions"] == len(fixture["cases"])
    assert result["expected_outcomes"] == dict(Counter(case["expected"]["state"] for case in fixture["cases"]))
    ids = {clause["id"] for clause in fixture["clauses"]}
    for case, measured in zip(fixture["cases"], result["cases"], strict=True):
        assert (measured["id"], measured["category"], measured["expected"]) == (
            case["id"], case["category"], case["expected"],
        )
        assert set(measured["rankings"]) == set(METHODS)
        for exact_ids in measured["rankings"].values():
            assert len(exact_ids) == len(set(exact_ids)) <= result["top_k"]
            assert set(exact_ids).issubset(ids)
        assert measured["rankings"]["vector"] == measured["vector_candidates"][:result["top_k"]]
    assert result["results"] == summarize(result["cases"])


def test_labels_distinguish_effective_boundary_and_authority_from_document_date():
    fixture = json.loads((ROOT / DATASET).read_text())
    cases = {case["id"]: case for case in fixture["cases"]}
    clauses = {clause["id"]: clause for clause in fixture["clauses"]}
    # These are the fixture author's assertions, not a production selector.
    old = clauses["backup-2024#7"]
    new = clauses["backup-2025#7"]
    assert old["effective_until_exclusive"] == new["effective_from"] == cases["new-rule-first-day"]["as_of"]
    assert cases["new-rule-first-day"]["expected"]["allowed_selection_ids"] == [new["id"]]
    assert cases["last-day-before-change"]["expected"]["allowed_selection_ids"] == [old["id"]]
    assert cases["published-but-future"]["expected"]["state"] == "abstain"
    dated = clauses["training-published#4"]
    assert dated["document_date"] and not dated["effective_from"]
    assert cases["publication-is-not-effective"]["expected"]["state"] == "abstain"
    assert cases["ambiguous-scope"]["expected"]["state"] == "abstain"
    assert cases["conflict-overlap"]["expected"]["state"] == "conflict"
    assert len(cases["conflict-overlap"]["expected"]["required_evidence_ids"]) == 2
    assert not cases["conflict-overlap"]["expected"]["allowed_selection_ids"]


@pytest.mark.parametrize(("field", "value"), [("policy_id", "other-policy"), ("scope", "other-scope")])
def test_fixture_rejects_supersession_across_policy_or_scope(field, value):
    fixture = json.loads((ROOT / DATASET).read_text())
    prior = next(clause for clause in fixture["clauses"] if clause["id"] == "purchase-old#5")
    prior[field] = value
    with pytest.raises(AssertionError, match="Supersession must stay within the same policy and scope"):
        validate_fixture(fixture)
