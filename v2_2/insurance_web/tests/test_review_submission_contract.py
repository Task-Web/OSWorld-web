"""Formal submission, unissued authority and actionable review feedback."""
import json
import pytest

from insurance_web.personas import context
from insurance_web.persona_generation import _validate_reply
from test_personas import (
    answer,
    configured,
    deliver,
    enquiry,
    provider_messages,
    reviewer,
    save_proposal,
)
from insurance_web.engine import Workbench


def test_review_words_do_not_submit_saved_assessment_or_expose_unissued_letter():
    workbench = reviewer()
    save_proposal(workbench)
    job = enquiry(workbench, "Please review saved v1 and record your approval.")
    value = context(workbench, job)
    assert not value["review_submission"]["received"]
    assert not value["review_submission"]["authority_issued"]
    assert "saved_assessment" not in value
    assert "D2" in value["_blocked_private_ids"]
    message = deliver(workbench, job, answer("Please submit the saved assessment.", [], "needs_information"))
    assert "formal assessment submission" in message["body"]
    assert not message["attachments"]
    assert not workbench.state["claims"]["X1"].get("decision_review")


def test_explicit_submission_can_be_approved_by_character_without_external_user():
    workbench = reviewer()
    save_proposal(workbench)
    job = enquiry(workbench, "Please review this saved assessment.", submit_assessment=True)
    value = context(workbench, job)
    assert value["review_submission"]["received"]
    assert value["review_submission"]["requirements"] == []
    assert "D2" not in value["_blocked_private_ids"]
    message = deliver(workbench, job, answer("The submitted proposal is approved.", [], "approve"))
    assert message["attachments"] == ["D2"]
    assert workbench.state["claims"]["X1"]["decision_review"]["assessment_version"] == 1


def test_unissued_approval_attachment_must_use_an_approval_action():
    workbench = reviewer()
    save_proposal(workbench)
    value = context(workbench, enquiry(workbench, submit_assessment=True))
    value["allowed_attachment_ids"] = ["D2"]
    with pytest.raises(ValueError, match="unissued authority template"):
        _validate_reply(value, answer("The authority is attached.", ["D2"], "reply"))


def test_review_controls_are_not_sent_to_other_characters():
    workbench = Workbench(configured("claimant"))
    value = context(workbench, enquiry(workbench))
    assert "review_submission" not in value
    value["review_submission"] = {"status": "This must remain out of claimant context."}
    assert "This must remain" not in json.dumps(provider_messages(value))


def test_generation_reserves_an_attachment_slot_for_automatic_review_letter():
    w = reviewer()
    save_proposal(w)
    value = context(w, enquiry(w, submit_assessment=True))
    for did in ("D3", "D4", "D5"):
        value["available_private_records"].append(dict(id=did, claim_id="X1", body="Source detail."))
    value["allowed_attachment_ids"] = ["D2", "D3", "D4", "D5"]
    response = answer("The proposal is approved.", ["D3", "D4", "D5"], "approve")
    with pytest.raises(ValueError, match="including the application's review letter"):
        _validate_reply(value, response)
    response["reply"]["attachment_ids"] = ["D3", "D4"]
    _validate_reply(value, response)
