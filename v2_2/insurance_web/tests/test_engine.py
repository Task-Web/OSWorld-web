import copy
import uuid

import pytest

from insurance_web.engine import Invalid, Workbench, cents, matches


def test_request_terms_are_complete_words_not_fragments_of_generic_updates():
    assert not matches("Please update me about the roof", [["date"], ["roof"]])
    assert matches("Please confirm the date of the roof damage", [["date"], ["roof"]])


def scenario():
    claim = dict(
        id="X1",
        number="CLM-TEST-1",
        insured="Example Customer",
        customer_email="customer@example.test",
        historical=False,
        policy_id="P1",
        policy_version="Test-1",
        deductible_cents=10000,
        limit_cents=1000000,
        status="Open",
        approvals=[],
        payments=[],
    )
    return dict(
        schema="aster-claims-1",
        id="unit-scenario",
        start_at="2026-10-27T09:00:00+00:00",
        adjuster=dict(name="Test Adjuster", email="adjuster@example.test"),
        rules=dict(adjuster_authority_cents=50000),
        claims=[claim],
        documents=[
            dict(id="D1", claim_id="X1", initial=True, file="one.pdf"),
            dict(id="D2", claim_id="X1", initial=False, file="two.pdf"),
        ],
        contacts=[
            dict(address="vendor@example.test", channel="email", claims=["X1"]),
            dict(address="customer@example.test", channel="email", claims=["X1"]),
        ],
        events=[
            dict(
                id="E1",
                claim_id="X1",
                channel="email",
                to="vendor@example.test",
                **{"from": "vendor@example.test"},
                subject="Source response",
                body="Source facts",
                terms=[["JOB-17"], ["repair", "service"]],
                documents=["D2"]
            )
        ],
        supervisor_reviews={"X1": dict(authority_cents=200000, required_refs=["D1"])},
    )


def act(w, op, **values):
    return w.act(dict(op=op, claim_id="X1", operation_id=uuid.uuid4().hex, **values))


def assess(w, amount="400", refs=None):
    return act(
        w,
        "assessment",
        coverage="Covered",
        policy_version="Test-1",
        clause="AD-1",
        lines=[dict(description="Supported scope", amount=amount)],
        refs=refs or ["D1"],
        note="Supported current occurrence",
    )


def test_targeted_replies_are_causal_and_not_in_public_state():
    w = Workbench(scenario())
    assert [d["id"] for d in w.public()["documents"]] == ["D1"]
    assert "events" not in w.public() and "pending" not in w.public()
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="More information",
        body="Please send more information",
        refs=[],
        kind="Evidence request",
    )
    act(w, "check_updates")
    assert w.state["delivered"] == []
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17 repair",
        body="Was the service completed?",
        refs=["D1"],
        kind="Evidence request",
    )
    assert "D2" not in w.state["visible"]
    act(w, "check_updates")
    assert w.state["delivered"] == ["E1"] and "D2" in w.state["visible"]
    act(w, "check_updates")
    assert w.state["delivered"] == ["E1"]


def test_adjuster_payment_is_distinct_from_cleared_funds():
    w = Workbench(scenario())
    assess(w)
    act(w, "approval", amount="300")
    approval = w.state["claims"]["X1"]["approvals"][-1]
    assert approval["authority"] == "Adjuster"
    act(w, "payment", approval_id=approval["id"], amount="300")
    f = w.finances(w.state["claims"]["X1"])
    assert (
        f["paid_cents"] == 0
        and f["processing_cents"] == 30000
        and f["remaining_cents"] == 0
    )
    with pytest.raises(Invalid, match="already processing"):
        act(w, "payment", approval_id=approval["id"], amount="300")
    act(w, "check_updates")
    assert w.finances(w.state["claims"]["X1"])["paid_cents"] == 30000


def test_undetermined_scope_is_unknown_and_cannot_authorize_payment_or_closure():
    w = Workbench(scenario())
    act(
        w,
        "assessment",
        coverage="Undetermined",
        policy_version="Test-1",
        clause="AD-1",
        lines=[],
        refs=["D1"],
        note="Laboratory cause and repairable scope remain outstanding.",
    )
    claim = w.public()["claims"][0]
    assert claim["assessment"]["loss_cents"] is None
    assert claim["assessment"]["lines"] == []
    assert claim["financials"]["gross_cents"] is None
    assert claim["financials"]["net_cents"] is None
    assert claim["financials"]["remaining_cents"] is None
    assert claim["financials"]["paid_cents"] == 0
    with pytest.raises(Invalid, match="covered assessment"):
        act(w, "approval", amount="300")
    with pytest.raises(Invalid, match="resolved assessment"):
        act(w, "decision", status="Closed", reason="Paid", refs=["D1"], note="Closed")
    with pytest.raises(Invalid, match="at least one line"):
        act(
            w,
            "assessment",
            coverage="Covered",
            policy_version="Test-1",
            clause="AD-1",
            lines=[],
            refs=["D1"],
            note="A covered assessment requires a supported scope.",
        )


def test_supervisor_uses_cumulative_net_including_previous_cash():
    s = scenario()
    s["claims"][0]["payments"] = [
        dict(id="old", amount_cents=40000, status="Succeeded")
    ]
    w = Workbench(s)
    assess(w, "800")
    act(w, "approval", amount="300")
    a = w.state["claims"]["X1"]["approvals"][-1]
    assert (
        a["authority"] == "Supervisor"
        and a["status"] == "Pending"
        and a["cumulative_cents"] == 70000
    )
    with pytest.raises(Invalid, match="approved"):
        act(w, "payment", approval_id=a["id"], amount="300")
    act(w, "check_updates")
    assert a["status"] == "Pending"  # rollback leaves prior references detached
    a = w.state["claims"]["X1"]["approvals"][-1]
    assert a["status"] == "Approved"
    act(w, "payment", approval_id=a["id"], amount="300")
    act(w, "check_updates")
    assert w.finances(w.state["claims"]["X1"])["paid_cents"] == 70000


def test_new_assessment_supersedes_authority_and_cannot_double_reserve():
    w = Workbench(scenario())
    assess(w)
    act(w, "approval", amount="300")
    old = w.state["claims"]["X1"]["approvals"][-1]["id"]
    assess(w, "450")
    with pytest.raises(Invalid, match="approved"):
        act(w, "payment", approval_id=old, amount="300")
    act(w, "approval", amount="350")
    new = w.state["claims"]["X1"]["approvals"][-1]["id"]
    act(w, "payment", approval_id=new, amount="350")
    assess(w, "450")
    with pytest.raises(Invalid, match="unpaid balance"):
        act(w, "approval", amount="350")


def test_idempotency_and_rejection_are_atomic():
    w = Workbench(scenario())
    payload = dict(
        op="note", claim_id="X1", operation_id="abcdefgh123", note="Saved note", refs=[]
    )
    w.act(payload)
    n = len(w.state["audit"])
    w.act(payload)
    assert len(w.state["audit"]) == n
    with pytest.raises(Invalid, match="reused"):
        w.act(dict(payload, note="Different"))
    before = copy.deepcopy(w.state)
    with pytest.raises(Invalid):
        act(
            w,
            "assessment",
            coverage="Covered",
            policy_version="Test-1",
            clause="AD-1",
            lines=[dict(description="x", amount="-1")],
            note="x",
            refs=["D1"],
        )
    assert w.state == before
    assert cents("19.99") == 1999
    for value in (True, float("nan"), "-1", "1.001", "1e4"):
        with pytest.raises(Invalid):
            cents(value)


def test_closure_requires_resolved_cash_and_customer_notice():
    w = Workbench(scenario())
    assess(w, "50")
    with pytest.raises(Invalid, match="customer notice"):
        act(
            w,
            "decision",
            status="Closed",
            reason="Below deductible",
            note="Covered loss below deductible",
            refs=["D1"],
        )
    act(
        w,
        "message",
        channel="email",
        to="customer@example.test",
        subject="Settlement explanation",
        body="Covered loss is below deductible",
        kind="Customer notice",
        refs=[],
    )
    act(
        w,
        "decision",
        status="Closed",
        reason="Below deductible",
        note="Covered loss below deductible",
        refs=["D1"],
    )
    w.freeze()
    with pytest.raises(Invalid, match="sealed"):
        act(w, "note", note="Late work", refs=[])
    restored = Workbench(scenario(), w.state)
    assert restored.evidence() == w.evidence()
