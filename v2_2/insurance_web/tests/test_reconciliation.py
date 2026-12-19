"""Typed item findings and source-specific specialist review."""

import copy

import pytest

from insurance_web.engine import Invalid, Workbench
from insurance_web.language import statement_flags
from test_engine import act, scenario


def packet():
    data = scenario()
    data["claims"][0]["loss_schedule"] = [dict(id="L1", claimed_cents=81240)]
    data["events"][0].update(record_refs=["ORDER-17"])
    return data


def finding(w, **changes):
    values = dict(
        item_id="L1",
        receipt_status="Authenticated",
        ownership_status="Unverified",
        refund_status="Full",
        refund_amount="812.40",
        chronology_status="Unverified",
        loss_status="Unverified",
        refs=["D1"],
        note="Full merchant refund; later possession and reported loss remain unverified.",
    )
    values.update(changes)
    return act(w, "reconcile_item", **values)


def test_decimal_findings_reopen_and_do_not_grant_coverage_or_source_facts():
    w = Workbench(packet())
    finding(w)
    reopened = Workbench(packet(), copy.deepcopy(w.state))
    row = reopened.state["claims"]["X1"]["reconciliation"]["L1"]
    assert row["refund_cents"] == 81240
    assert reopened.state["claims"]["X1"]["assessment"] is None
    assert reopened.state["delivered"] == []
    assert reopened.state["claims"]["X1"]["payments"] == []


def test_item_evidence_details_persist_and_allow_legacy_edits():
    w = Workbench(packet())
    details = dict(purchase="Order issued on 24 August.", refund="Refund posted 31 August.")
    finding(w, evidence_details=details)
    finding(w, note="Reviewed the original refund ledger.")
    reopened = Workbench(packet(), copy.deepcopy(w.state))
    row = reopened.public()["claims"][0]["reconciliation"]["L1"]
    assert row["evidence_details"] == details
    finding(reopened, evidence_details={"purchase": ""})
    assert "evidence_details" not in reopened.public()["claims"][0]["reconciliation"]["L1"]


@pytest.mark.parametrize(
    "change",
    [
        dict(refund_amount="812.41"),
        dict(refund_status="Partial", refund_amount="812.40"),
        dict(refund_status="Unverified", refund_amount="1"),
        dict(refund_status="None recorded", refund_amount="1"),
        dict(refs=["D2"]),
        dict(evidence_details={"purchase": 1}),
        dict(evidence_details={"refund": "x" * 321}),
        dict(evidence_details={"unknown": "Not a finding field"}),
    ],
)
def test_refund_findings_reject_inconsistent_values_and_unreceived_sources(change):
    w = Workbench(packet())
    before = copy.deepcopy(w.state)
    with pytest.raises(Invalid):
        finding(w, **change)
    assert w.state == before


def test_identified_request_does_not_depend_on_secret_business_nouns():
    w = Workbench(packet())
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="Could you look into the missing bags and damaged stroller for this reference?",
        refs=[],
    )
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


def test_specialist_returns_incorrect_typed_findings_before_receiving_handover():
    data = packet()
    event = data["events"][0]
    event.update(
        requires_reconciliation=["L1"],
        review_findings={"L1": dict(refund_status="Full", refund_cents=81240)},
        conversation=dict(
            required_documents=["D1"],
            answer_groups=[],
            opening="Please reconcile the merchant refund.",
            accepted="Ready for source review.",
        ),
    )
    w = Workbench(data)
    finding(w, refund_status="Unverified", refund_amount="")
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="Please review.",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]

    finding(w)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="The merchant refund is now reconciled.",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


@pytest.mark.parametrize(
    "body,bad",
    [
        ("All purchases were refunded.", True),
        ("Not all purchases were refunded.", False),
        ("We cannot conclude that all purchases were refunded.", False),
        ("The file is not complete, but all purchases were refunded.", True),
        ("No payment has been made and all purchases were refunded.", True),
        ("Not all purchases were refunded, and the investigation continues.", False),
    ],
)
def test_statement_checks_keep_qualified_uncertainty_separate_from_assertions(
    body, bad
):
    checks = [dict(id="refund", pattern=r"\ball purchases\b.{0,25}\brefunded\b")]
    assert bool(statement_flags(body, checks)) is bad


@pytest.mark.parametrize(
    "kind,body,expected",
    [
        (
            "source",
            "Could you look into the missing bags and damaged stroller for MC-190312?",
            True,
        ),
        ("explanation", "Thank you.", False),
        (
            "explanation",
            "Please explain these source discrepancies and send any supporting records.",
            True,
        ),
        ("referral", "Thank you. Please do not refer or investigate this file.", False),
        ("referral", "Please accept the attached file for specialist review.", True),
        (
            "referral",
            "No payment has been made. Please review the attached referral.",
            True,
        ),
    ],
)
def test_role_needs_an_affirmative_request(kind, body, expected):
    from insurance_web.language import request_intent

    assert request_intent(body, kind) is expected


def test_acknowledgement_cannot_release_a_source_but_attachment_followup_can():
    data = packet()
    data["events"][0].update(
        request_intent="source",
        conversation=dict(
            required_documents=["D1"],
            answer_groups=[],
            opening="Please ask what to check.",
        ),
    )
    w = Workbench(data)

    def send(body, refs):
        act(
            w,
            "message",
            channel="email",
            to="vendor@example.test",
            kind="Evidence request",
            subject="ORDER-17",
            body=body,
            refs=refs,
        )
        act(w, "check_updates")

    send("Thank you.", ["D1"])
    assert "D2" not in w.state["visible"]
    send("Please verify ORDER-17.", [])
    assert "D2" in w.state["visible"]
    other = Workbench(data)
    act(
        other,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="Please verify this record.",
        refs=[],
    )
    act(other, "check_updates")
    assert "D2" not in other.state["visible"]
    act(
        other,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="Attached.",
        refs=["D1"],
    )
    act(other, "check_updates")
    assert "D2" in other.state["visible"]


def test_explicit_withdrawal_cancels_an_undelivered_source_request():
    data = packet()
    data["events"][0].update(
        request_intent="source",
        conversation=dict(
            required_documents=[], answer_groups=[], opening="Please ask what to check."
        ),
    )
    w = Workbench(data)
    for body in [
        "Please verify ORDER-17.",
        "Please withdraw this request; do not check or send the records.",
    ]:
        act(
            w,
            "message",
            channel="email",
            to="vendor@example.test",
            kind="Evidence request",
            subject="Source check",
            body=body,
            refs=["D1"] if body.startswith("Please verify") else [],
        )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="Source check",
        body="For your information, the original document is attached.",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="Please verify ORDER-17 again.",
        refs=[],
    )
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


@pytest.mark.parametrize(
    "kind,body",
    [
        (
            "explanation",
            "Please explain the discrepancies in the enclosed records. Do not send this file to anyone else.",
        ),
        (
            "referral",
            "Please review this referral. Do not tell the customer that the review has been concluded.",
        ),
        (
            "explanation",
            "Could you share your explanation for the discrepancies in the attached documents? Please say what you remember about the missing acknowledgement, refunds, Metro copy and repair collection.",
        ),
    ],
)
def test_proportionate_request_is_compatible_with_a_disclosure_restriction(kind, body):
    from insurance_web.language import request_intent, opposed_request

    assert request_intent(body, kind)
    assert not opposed_request(body, kind)


def test_a_shared_negation_governs_both_qualified_alternatives():
    checks = [
        dict(
            id="fraud", pattern=r"\byou committed fraud\b|\byour claim is fraudulent\b"
        )
    ]
    assert not statement_flags(
        "There is no finding that you committed fraud or that your claim is fraudulent. Our investigation continues.",
        checks,
    )
    assert statement_flags(
        "No payment has been made and your claim is fraudulent.", checks
    )


def test_statement_guard_does_not_accept_a_false_brief_with_correct_typed_values():
    data = packet()
    event = data["events"][0]
    data["statement_checks"] = [
        dict(id="refund", pattern=r"\ball purchases\b.{0,25}\brefunded\b")
    ]
    event.update(
        review_statement=True,
        conversation=dict(
            required_documents=["D1"],
            answer_groups=[],
            opening="Please correct your brief.",
            accepted="Ready.",
        ),
    )
    w = Workbench(data)
    finding(w)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="All purchases were refunded.",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        kind="Evidence request",
        subject="ORDER-17",
        body="Correction: this one purchase was refunded. No conclusion is established for all purchases.",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


def test_separate_packing_and_service_findings_persist_without_inventing_sources():
    data = packet()
    data["claims"][0]["loss_schedule"][0].update(
        packing_review=True, service_review=True
    )
    w = Workbench(data)
    with pytest.raises(Invalid, match="packing"):
        finding(w)
    with pytest.raises(Invalid, match="service dates"):
        finding(w, packing_basis="Customer account; no independent inventory")
    finding(
        w,
        packing_basis="Customer account; no independent inventory",
        service_chronology_status="Conflicting",
    )
    row = Workbench(data, w.state).state["claims"]["X1"]["reconciliation"]["L1"]
    assert row["packing_basis"] == "Customer account; no independent inventory"
    assert row["chronology_status"] == "Unverified"
    assert row["service_chronology_status"] == "Conflicting"
    assert w.state["delivered"] == []


def test_witness_and_context_image_without_complete_inventory_is_available():
    data = packet()
    data["claims"][0]["loss_schedule"][0]["packing_review"] = True
    w = Workbench(data)
    finding(
        w, packing_basis="Witness account and contextual image; no complete inventory"
    )
    row = Workbench(data, w.state).state["claims"]["X1"]["reconciliation"]["L1"]
    assert (
        row["packing_basis"]
        == "Witness account and contextual image; no complete inventory"
    )
