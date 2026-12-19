import json

import pytest

from reviewsphere_web.artifacts import Evidence
from reviewsphere_web.review_methodology import (
    RevisionEvidence,
)
from reviewsphere_web.tests.test_publication import card, supplement


def revision(tmp_path):
    (tmp_path / "paper-text").mkdir()
    (tmp_path / "paper-text/page-1.txt").write_text(
        "A controlled study with no new baseline."
    )
    (tmp_path / "supplement.zip").write_bytes(supplement())
    prior = card("R2")["issues"]
    evidence = Evidence(
        tmp_path,
        context={
            "submission": {
                "session": "sid",
                "number": 2,
                "response": {"R2-1": "PERSUASION_SENTINEL: we promise a baseline."},
            }
        },
    )
    finding = {
        "contribution": "A fixture study; the baseline remains absent.",
        "findings": [
            {
                "issue_id": "R2-1",
                "verdict": "unresolved",
                "rationale": "No baseline is present.",
                "evidence": prior[0]["evidence"],
            }
        ],
    }
    return evidence, prior, finding


def test_response_is_withheld_from_context_and_search_until_actual_issue_inspection(
    tmp_path,
):
    original, prior, finding = revision(tmp_path)
    audit = []
    evidence = RevisionEvidence(original, prior, audit=audit.append)
    assert "PERSUASION_SENTINEL" not in json.dumps(evidence.context)
    assert (
        "PERSUASION_SENTINEL"
        not in evidence.tool("read_evidence", {"target": "context"})["text"]
    )
    assert (
        evidence.tool("search_evidence", {"query": "PERSUASION_SENTINEL"})["matches"]
        == []
    )
    with pytest.raises(ValueError, match="unread evidence"):
        evidence.tool("open_author_response", finding)
    evidence.tool("read_evidence", {"target": "current/paper/page-1"})
    result = evidence.tool("open_author_response", finding)
    assert "PERSUASION_SENTINEL" in result["response"]["R2-1"]
    assert audit[0]["inspection"]["findings"][0]["verdict"] == "unresolved"
    assert "PERSUASION_SENTINEL" not in json.dumps(audit)
    assert original.context["submission"]["response"] == result["response"]
    finding["findings"][0]["verdict"] = "resolved"
    assert evidence.assessment["findings"][0]["verdict"] == "unresolved"
    evidence.validate_completion()


def test_no_silent_omission_or_duplicate_of_other_reviewers_original_issues(tmp_path):
    original, prior, finding = revision(tmp_path)
    prior.append({**prior[0], "id": "R3-2"})
    evidence = RevisionEvidence(original, prior)
    evidence.tool("read_evidence", {"target": "current/paper/page-1"})
    with pytest.raises(ValueError, match="every original issue"):
        evidence.tool("open_author_response", finding)
    finding["findings"] *= 2
    with pytest.raises(ValueError, match="every original issue"):
        evidence.tool("open_author_response", finding)
    with pytest.raises(ValueError, match="open_author_response"):
        evidence.validate_completion()
