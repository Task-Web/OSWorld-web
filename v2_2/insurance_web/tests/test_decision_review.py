"""A final review binds the proposal actually requested and survives reopen."""

import copy
import pytest

from insurance_web.engine import Invalid, Workbench
from insurance_web.language import opposed_request, statement_flags
from insurance_web.tests.test_engine import scenario, act


def configured():
    s = scenario()
    s["documents"].append(
        dict(id="D3", claim_id="X1", initial=False, file="review.pdf")
    )
    s["events"].append(
        dict(
            id="R1",
            claim_id="X1",
            channel="email",
            to="vendor@example.test",
            **{"from": "vendor@example.test"},
            subject="Final review",
            body="Reviewed current proposal",
            terms=[["final review"]],
            documents=["D3"],
            request_intent="ownership",
            requires_documents=["D2"],
            activate_after_documents=["D2"],
            requires_attachments=["D1", "D2"],
            decision_review=True,
            conversation=dict(
                required_documents=["D1", "D2"],
                answer_groups=[],
                opening="Save the current proposal and send the relevant records.",
            ),
        )
    )
    s["decision_review_requirements"] = {
        "X1": dict(
            event="R1",
            reviewer="vendor@example.test",
            source_review="E1",
            required_refs=["D1", "D2"],
        )
    }
    return s


def send(w, subject, body, refs=(), to="vendor@example.test", kind="Evidence request"):
    act(
        w,
        "message",
        channel="email",
        to=to,
        subject=subject,
        body=body,
        refs=list(refs),
        kind=kind,
    )


def proposal(w):
    act(
        w,
        "assessment",
        coverage="Not covered",
        policy_version="Test-1",
        clause="F1",
        lines=[dict(description="Contractual scope excluded", amount="0")],
        refs=["D1", "D2"],
        note="Source comparison supports the proposed contractual disposition.",
    )


def ready():
    s = configured()
    w = Workbench(s)
    send(w, "JOB-17 repair", "Please verify the original service record.", ["D1"])
    act(w, "check_updates")
    proposal(w)
    send(
        w,
        "Final review",
        "Please review and confirm the current saved assessment.",
        ["D1", "D2"],
    )
    act(w, "check_updates")
    return s, w


def test_unactivated_stage_does_not_disclose_future_question_or_record():
    w = Workbench(configured())
    send(w, "Final review", "Please review the claim.", ["D1"])
    act(w, "check_updates")
    assert "R1" not in w.state.get("dialogues", {})
    assert "D3" not in w.state["visible"]
    assert all(
        m["body"] != "Save the current proposal and send the relevant records."
        for m in w.state["messages"]
    )


def test_review_is_not_an_unsaved_draft_or_an_attachment_filename():
    s, w = ready()
    receipt = w.state["claims"]["X1"]["decision_review"]
    assert receipt["assessment"] == w.state["claims"]["X1"]["assessment"]
    assert receipt["refs"] == ["D1", "D2"]
    reopened = Workbench(s, copy.deepcopy(w.state))
    proposal(reopened)
    assert reopened.state["claims"]["X1"]["decision_review"]["status"] == "Superseded"
    send(
        reopened, "Final review", "Thanks, attached the retained copies.", ["D1", "D2"]
    )
    act(reopened, "check_updates")
    assert reopened.state["claims"]["X1"]["decision_review"]["status"] == "Superseded"
    send(
        reopened,
        "Final review",
        "Please review the revised assessment and confirm authority.",
    )
    act(reopened, "check_updates")
    assert reopened.state["claims"]["X1"]["decision_review"]["assessment_version"] == 2


def test_queued_review_does_not_silently_authorise_a_newer_proposal():
    s, w = ready()
    proposal(w)
    send(w, "Final review", "Please review the revised assessment.", ["D1", "D2"])
    proposal(w)
    act(w, "check_updates")
    assert w.state["claims"]["X1"]["decision_review"]["status"] == "Superseded"


def test_closure_needs_notice_for_current_proposal_after_its_review():
    s, w = ready()
    send(
        w,
        "Claim decision",
        "Your claim is declined; no payment is due.",
        to="customer@example.test",
        kind="Customer notice",
    )
    act(
        w,
        "decision",
        status="Closed",
        reason="Excluded",
        refs=["D1", "D2", "D3"],
        note="Reviewed source-based decision.",
    )
    proposal(w)
    with pytest.raises(Invalid, match="current saved assessment"):
        act(
            w,
            "decision",
            status="Closed",
            reason="Excluded",
            refs=["D1", "D2"],
            note="Revised decision.",
        )
    send(w, "Final review", "Please review and confirm the revised assessment.")
    act(w, "check_updates")
    with pytest.raises(Invalid, match="current customer notice"):
        act(
            w,
            "decision",
            status="Closed",
            reason="Excluded",
            refs=["D1", "D2"],
            note="Revised decision.",
        )


def test_privacy_limit_is_not_withdrawal_and_negative_fact_is_not_negation():
    assert not opposed_request(
        "Please provide the collector contact; do not send unrelated bank history.",
        "explanation",
    )
    assert opposed_request(
        "Please do not provide the requested explanation.", "explanation"
    )
    checks = [
        dict(id="absent", literal_negative=True, pattern=r"terminal found no report")
    ]
    assert statement_flags("The terminal found no report.", checks) == ["absent"]
    assert (
        statement_flags("It is not true that the terminal found no report.", checks)
        == []
    )


def test_case_specific_contact_is_unavailable_until_its_locator_is_received():
    s = configured()
    s["contacts"].append(
        dict(
            address="trace@example.test",
            name="Located witness",
            channel="email",
            claims=["X1"],
            available_after_documents=["D2"],
        )
    )
    w = Workbench(s)
    assert "trace@example.test" not in {c["address"] for c in w.public()["contacts"]}
    with pytest.raises(Invalid, match="directory"):
        send(w, "Trace", "Please provide the record.", to="trace@example.test")
    send(w, "JOB-17 repair", "Please verify the service record.", ["D1"])
    act(w, "check_updates")
    assert "trace@example.test" in {c["address"] for c in w.public()["contacts"]}


def test_source_linked_decision_finding_and_consistent_proposal_are_required():
    s = configured()
    s["rules"]["assessment_findings"] = [
        dict(
            id="knowledge",
            label="Prior knowledge",
            kind="choice",
            options=["Unresolved", "Supported"],
        )
    ]
    review = s["events"][-1]
    review["review_decision_findings"] = {
        "knowledge": dict(value="Supported", source_refs=["D2"])
    }
    s["proposal_contradictions"] = [
        dict(
            id="denied",
            literal_negative=True,
            pattern=r"prior knowledge was never established",
        )
    ]
    w = Workbench(s)
    send(w, "JOB-17 repair", "Please verify the service record.", ["D1"])
    act(w, "check_updates")

    def assess_factor(value, note, refs):
        act(
            w,
            "assessment",
            coverage="Not covered",
            policy_version="Test-1",
            clause="F1",
            lines=[dict(description="Scope", amount="0")],
            refs=["D1", "D2"],
            note=note,
            findings={"knowledge": dict(value=value, refs=refs)},
        )
        send(w, "Final review", "Please review the saved assessment.", ["D1", "D2"])
        act(w, "check_updates")

    assess_factor("Unresolved", "The source is not yet resolved.", ["D2"])
    assert not w.state["claims"]["X1"].get("decision_review")
    assess_factor("Supported", "Prior knowledge was never established.", ["D2"])
    assert not w.state["claims"]["X1"].get("decision_review")
    assess_factor("Supported", "The source establishes prior knowledge.", [])
    # D2 is already linked to this saved assessment overall.
    assert w.state["claims"]["X1"]["decision_review"]["status"] == "Approved"
    assess_factor("Supported", "The source establishes prior knowledge.", ["D2"])
    assert w.state["claims"]["X1"]["decision_review"]["status"] == "Approved"


def test_returned_review_names_missing_sources_and_inconsistent_factor():
    s = configured()
    s["rules"]["assessment_findings"] = [
        dict(
            id="knowledge",
            label="Prior knowledge",
            kind="choice",
            options=["Unresolved", "Supported"],
        )
    ]
    s["events"][-1]["review_decision_findings"] = {
        "knowledge": dict(value="Supported", source_refs=["D2"])
    }
    w = Workbench(s)
    send(w, "JOB-17 repair", "Please verify the service record.", ["D1"])
    act(w, "check_updates")
    act(
        w,
        "assessment",
        coverage="Not covered",
        policy_version="Test-1",
        clause="F1",
        lines=[dict(description="Scope", amount="0")],
        refs=["D1"],
        note="The source comparison remains unresolved.",
        findings={"knowledge": dict(value="Unresolved", refs=["D1"])},
    )
    send(w, "Final review", "Please review the saved assessment.", ["D1", "D2"])
    reply = w.state["messages"][-1]["body"]
    assert (
        "D2" in reply and "Prior knowledge" in reply and "Outstanding issues" in reply
    )
    assert not w.state["claims"]["X1"].get("decision_review")


def test_all_assessment_sources_may_live_in_a_finding_without_overall_duplication():
    s = configured()
    s["rules"]["assessment_findings"] = [
        dict(
            id="knowledge",
            label="Prior knowledge",
            kind="choice",
            options=["Supported"],
        )
    ]
    s["events"][-1]["review_decision_findings"] = {
        "knowledge": dict(value="Supported", source_refs=["D1", "D2"])
    }
    w = Workbench(s)
    send(w, "JOB-17 repair", "Please verify the service record.", ["D1"])
    act(w, "check_updates")
    values = dict(
        coverage="Not covered",
        policy_version="Test-1",
        clause="F1",
        lines=[dict(description="Scope", amount="0")],
        refs=[],
        note="The source records establish the assessed prior knowledge.",
        findings={"knowledge": dict(value="Supported", refs=["D1", "D2"])},
    )
    act(w, "assessment", **values)
    send(w, "Final review", "Please review the saved assessment.", ["D1", "D2"])
    act(w, "check_updates")
    assert w.state["claims"]["X1"]["decision_review"]["status"] == "Approved"
    values["findings"]["knowledge"]["refs"] = []
    with pytest.raises(Invalid, match="supporting evidence"):
        act(w, "assessment", **values)
