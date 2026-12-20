"""Native partial settlements and evidence-bound authority."""

import copy
from datetime import datetime, timedelta

import pytest

from insurance_web import incoming
from insurance_web.engine import Invalid, Workbench, assessment_sources
from insurance_web.personas import context, procedural_gaps
from insurance_web.tests.test_engine import scenario, act


def configured():
    s = scenario()
    s["rules"]["structured_settlement"] = True
    s["claims"][0]["loss_schedule"] = [
        dict(id="I1", description="First item", claimed_cents=30000),
        dict(id="I2", description="Second item", claimed_cents=20000),
    ]
    s["documents"][1]["supersedes"] = ["D1"]
    s["documents"].append(dict(id="D3", claim_id="X1", initial=False, file="other.pdf"))
    s["events"].append(
        dict(
            id="E2",
            claim_id="X1",
            channel="email",
            to="vendor@example.test",
            **{"from": "vendor@example.test"},
            subject="Other record",
            body="Other record",
            terms=[["separate record"]],
            documents=["D3"]
        )
    )
    return s


def proposal():
    return dict(
        coverage="Partially covered",
        policy_version="Test-1",
        clause="A",
        lines=[dict(description="Accepted loss", amount="300")],
        refs=["D1"],
        note="The two occurrences have different source-supported outcomes.",
        occurrence_groups=[
            dict(
                id="one",
                name="First occurrence",
                outcome="Covered",
                policy_clause="A",
                causation="The first item belongs to this event.",
                refs=["D1"],
                gross="300",
                excess="100",
                offset="0",
                item_allocations=[dict(item_id="I1", accepted="300", rejected="0")],
            ),
            dict(
                id="two",
                name="Other occurrence",
                outcome="Declined",
                policy_clause="B",
                causation="The other item belongs to a separate event.",
                refs=["D1"],
                gross="0",
                excess="0",
                offset="0",
                item_allocations=[dict(item_id="I2", accepted="0", rejected="200")],
            ),
        ],
        analysis=[
            dict(
                id="f1",
                title="Causation",
                conclusion="The accounts differ.",
                supports=["D1"],
                challenges=[],
                question_ids=[],
            )
        ],
    )


def receive(w, phrase):
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject=phrase,
        body=phrase,
        refs=[],
        kind="Evidence request",
    )
    act(w, "check_updates")


def test_partial_settlement_groups_and_payment():
    w = Workbench(configured())
    act(w, "assessment", **proposal())
    claim = w.state["claims"]["X1"]
    a = claim["assessment"]
    assert a["occurrence_groups"][0]["net_cents"] == 20000
    assert a["occurrence_groups"][1]["outcome"] == "Declined"
    assert a["analysis"][0]["supports"] == ["D1"]
    assert w.finances(claim)["net_cents"] == 20000
    act(w, "approval", amount="200")
    act(w, "payment", amount="200", approval_id=claim["approvals"][-1]["id"])
    act(w, "check_updates")
    assert w.finances(w.state["claims"]["X1"])["paid_cents"] == 20000


@pytest.mark.parametrize(
    "mutation",
    [
        lambda p: p["occurrence_groups"].pop(),
        lambda p: p["occurrence_groups"][1]["item_allocations"].append(
            copy.deepcopy(p["occurrence_groups"][0]["item_allocations"][0])
        ),
        lambda p: p["occurrence_groups"][0]["item_allocations"][0].update(
            accepted="299"
        ),
        lambda p: p["occurrence_groups"][0].update(gross="299"),
        lambda p: p["occurrence_groups"][0].update(excess="301"),
        lambda p: p["lines"][0].update(amount="299"),
    ],
)
def test_invalid_allocations_and_sums_are_rejected(mutation):
    w = Workbench(configured())
    p = proposal()
    mutation(p)
    with pytest.raises(Invalid):
        act(w, "assessment", **p)
    assert w.state["claims"]["X1"]["assessment"] is None


def test_unrelated_receipt_keeps_authority_but_superseding_used_source_revokes_it():
    w = Workbench(configured())
    act(w, "assessment", **proposal())
    act(w, "approval", amount="200")
    approval_id = w.state["claims"]["X1"]["approvals"][-1]["id"]
    receive(w, "separate record")
    assert w.assessment_current(w.state["claims"]["X1"])
    receive(w, "JOB-17 repair")
    claim = w.state["claims"]["X1"]
    assert not w.assessment_current(claim)
    assert w.public()["claims"][0]["assessment_current"] is False
    assert claim["approvals"][-1]["status"] == "Superseded"
    with pytest.raises(Invalid, match="approved authority"):
        act(w, "payment", amount="200", approval_id=approval_id)
    with pytest.raises(Invalid, match="newer received"):
        act(w, "assessment", **proposal())
    updated = proposal()
    updated["refs"].append("D2")
    act(w, "assessment", **updated)
    assert w.assessment_current(w.state["claims"]["X1"])
    assert w.state["claims"]["X1"]["approvals"][-1]["status"] == "Superseded"
    act(w, "approval", amount="200")


def test_reconciliation_edit_invalidates_saved_assessment():
    w = Workbench(configured())
    act(w, "assessment", **proposal())
    claim = w.state["claims"]["X1"]
    claim["reconciliation"]["I1"] = {"note": "Changed after assessment", "refs": ["D1"]}
    assert not w.assessment_current(claim)
    assert "updated assessment" in " ".join(procedural_gaps(w, claim))


def packing_finding(w, **changes):
    values = dict(
        item_id="I1",
        receipt_status="Authenticated",
        ownership_status="Unverified",
        refund_status="Unverified",
        refund_amount="",
        chronology_status="Unverified",
        loss_status="Unverified",
        refs=["D1"],
        note="The record was reviewed; the contents remain uncertain.",
    )
    values.update(changes)
    return act(w, "reconcile_item", **values)


def test_freeform_packing_roundtrip_and_edit_supersedes_review():
    s = configured()
    s["claims"][0]["loss_schedule"][0]["packing_review"] = True
    w = Workbench(s)
    account = "  A seal was described; the contents are not separately listed.\nFurther checks are pending.  "
    packing_finding(w, packing_basis=account)
    w = Workbench(s, copy.deepcopy(w.state))
    row = w.public()["claims"][0]["reconciliation"]["I1"]
    assert row["packing_basis"] == account
    assert row["refs"] == ["D1"]
    act(w, "assessment", **proposal())
    claim = w.state["claims"]["X1"]
    assert (
        claim["assessment"]["reconciliation_snapshot"]["I1"]["packing_basis"] == account
    )
    assert "D1" in assessment_sources(claim["assessment"])
    claim["decision_review"] = dict(
        status="Approved",
        assessment_version=1,
        assessment=copy.deepcopy(claim["assessment"]),
    )
    packing_finding(w, packing_basis="A different account remains unverified.")
    claim = w.state["claims"]["X1"]
    assert not w.assessment_current(claim)
    assert claim["decision_review"]["status"] == "Superseded"
    assert (
        claim["assessment"]["reconciliation_snapshot"]["I1"]["packing_basis"] == account
    )


@pytest.mark.parametrize("packing", [None, 4, ["record"], "x" * 6001])
def test_structured_packing_rejects_non_text_or_oversized_input(packing):
    s = configured()
    s["claims"][0]["loss_schedule"][0]["packing_review"] = True
    w = Workbench(s)
    before = copy.deepcopy(w.state)
    with pytest.raises(Invalid, match="Packing evidence"):
        packing_finding(w, packing_basis=packing)
    assert w.state == before


def test_blank_structured_packing_is_saved_without_inference():
    s = configured()
    s["claims"][0]["loss_schedule"][0]["packing_review"] = True
    w = Workbench(s)
    packing_finding(w)
    claim = w.state["claims"]["X1"]
    assert claim["reconciliation"]["I1"]["packing_basis"] == ""
    assert claim["reconciliation"]["I1"]["loss_status"] == "Unverified"
    act(w, "assessment", **proposal())
    assert claim["assessment"]["reconciliation_snapshot"]["I1"]["packing_basis"] == ""


@pytest.mark.parametrize("packing", ["", "   "])
def test_blank_packing_remains_unresolved_for_procedural_review(packing):
    s = configured()
    s["claims"][0]["loss_schedule"][0]["packing_review"] = True
    w = Workbench(s)
    packing_finding(w, packing_basis=packing)
    act(w, "assessment", **proposal())
    event = dict(
        s["events"][0],
        decision_review=True,
        review_complete_findings=True,
        requires_reconciliation=["I1"],
        conversation=dict(opening="Please complete the review.", answer_groups=[]),
    )
    msg = w.message(
        "X1",
        "email",
        "adjuster@example.test",
        "vendor@example.test",
        "Review",
        "Please review the source comparison.",
        "out",
        refs=["D1"],
    )
    assert not w.collaborate(event, msg)
    assert "Complete the source-backed item findings" in w.state["messages"][-1]["body"]


def test_legacy_packing_remains_a_required_fixed_choice():
    s = configured()
    s["rules"]["structured_settlement"] = False
    s["claims"][0]["loss_schedule"][0]["packing_review"] = True
    w = Workbench(s)
    with pytest.raises(Invalid, match="packing"):
        packing_finding(w, packing_basis="An independently written account")
    packing_finding(w, packing_basis="Unresolved")
    assert (
        w.state["claims"]["X1"]["reconciliation"]["I1"]["packing_basis"] == "Unresolved"
    )


def test_linked_workspace_question_sources_are_part_of_the_assessment():
    w = Workbench(configured())
    claim = w.state["claims"]["X1"]
    claim["workspace"]["items"] = [
        dict(id="W1", kind="document", source_id="D1", refs=[])
    ]
    claim["workspace"]["questions"] = [dict(id="Q1", supports=["W1"], challenges=[])]
    p = proposal()
    p["analysis"][0]["question_ids"] = ["Q1"]
    act(w, "assessment", **p)
    a = w.state["claims"]["X1"]["assessment"]
    assert "D1" in assessment_sources(a)
    assert a["question_snapshots"][0]["id"] == "Q1"
    w.state["claims"]["X1"]["workspace"]["questions"][0]["supports"] = []
    assert not w.assessment_current(w.state["claims"]["X1"])


def test_explicit_review_submission_includes_linked_case_sources():
    s = configured()
    s["documents"][0]["body"] = "A received source visible to the reviewer."
    s["conversation_roles"] = [
        dict(address="vendor@example.test", role="team_leader", private_records=["D2"])
    ]
    s["decision_review_requirements"] = {"X1": {"reviewer": "vendor@example.test"}}
    w = Workbench(s)
    p = proposal()
    p["refs"] = []
    p["analysis"][0]["supports"] = []
    act(w, "assessment", **p)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Review",
        body="Please review the saved assessment.",
        refs=[],
        kind="Evidence request",
        submit_assessment=True,
    )
    job = w.state["persona_requests"][-1]
    reviewer = context(w, job)
    assert {d["id"] for d in reviewer["received_records"]} == {"D1"}
    assert w.state["messages"][-1]["submitted_source_refs"] == ["D1"]
    assert reviewer["saved_assessment"]["version"] == 1


def test_review_source_requirement_has_no_implicit_predecessor_or_duplicate_attachment():
    s = configured()
    s["events"][0].update(decision_review=True, requires_attachments=["D1"])
    s["decision_review_requirements"] = {"X1": {"required_refs": ["D1"]}}
    w = Workbench(s)
    act(w, "assessment", **proposal())
    event = s["events"][0]
    assert w.reply_ready(event, {"assessment_version": 1, "request_refs": []})


def test_undetermined_group_with_zero_payable_is_not_ready_for_closure():
    w = Workbench(configured())
    p = proposal()
    p["coverage"] = "Undetermined"
    p["lines"] = [dict(description="No accepted loss yet", amount="0")]
    p["occurrence_groups"][0].update(gross="0", excess="0")
    p["occurrence_groups"][0]["item_allocations"][0].update(
        accepted="0", rejected="300"
    )
    act(w, "assessment", **p)
    assert w.finances(w.state["claims"]["X1"])["net_cents"] is None


def test_character_delivery_of_replacement_supersedes_current_authority():
    from test_personas import answer, deliver

    s = configured()
    s["conversation_roles"] = [
        dict(address="vendor@example.test", role="claimant", private_records=["D2"])
    ]
    s["documents"][1]["body"] = "My current source account."
    w = Workbench(s)
    act(w, "assessment", **proposal())
    act(w, "approval", amount="200")
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Account",
        body="Please provide your current account.",
        refs=[],
        kind="Evidence request",
    )
    job = w.state["persona_requests"][-1]
    deliver(w, job, answer("Current account.", ["D2"]))
    assert w.state["claims"]["X1"]["approvals"][-1]["status"] == "Superseded"
    assert any(e["op"] == "authority_superseded" for e in w.state["audit"])


def test_optional_review_before_payment_requires_current_approved_assessment():
    s = configured()
    s["decision_review_requirements"] = {"X1": {"before_payment": True}}
    w = Workbench(s)
    act(w, "assessment", **proposal())
    act(w, "approval", amount="200")
    claim = w.state["claims"]["X1"]
    approval_id = claim["approvals"][-1]["id"]
    with pytest.raises(Invalid, match="decision review"):
        act(w, "payment", amount="200", approval_id=approval_id)
    claim = w.state["claims"]["X1"]
    claim["decision_review"] = dict(
        status="Approved",
        assessment_version=1,
        assessment=copy.deepcopy(claim["assessment"]),
    )
    act(w, "payment", amount="200", approval_id=approval_id)
    assert w.state["claims"]["X1"]["payments"][-1]["status"] == "Processing"


def test_old_and_new_source_can_both_remain_in_the_evidence_graph():
    w = Workbench(configured())
    receive(w, "JOB-17 repair")
    p = proposal()
    p["refs"] = ["D1", "D2"]
    act(w, "assessment", **p)
    claim = w.state["claims"]["X1"]
    assert assessment_sources(claim["assessment"]) == {"D1", "D2"}
    assert w.assessment_current(claim)


def test_intermediate_versions_need_not_be_linked_when_latest_is_linked():
    s = configured()
    s["documents"][2]["supersedes"] = ["D2"]
    w = Workbench(s)
    receive(w, "JOB-17 repair")
    receive(w, "separate record")
    p = proposal()
    p["refs"] = ["D1", "D3"]
    act(w, "assessment", **p)
    assert w.assessment_current(w.state["claims"]["X1"])


def test_reviewer_does_not_implicitly_receive_cross_case_sources():
    s = configured()
    s["documents"].extend(
        [
            dict(
                id="X2D1",
                claim_id="X2",
                initial=True,
                file="other.pdf",
                body="Linked related case source.",
            ),
            dict(
                id="X2D2",
                claim_id="X2",
                initial=True,
                file="other.pdf",
                body="Unlinked related case source.",
            ),
        ]
    )
    s["conversation_roles"] = [
        dict(address="vendor@example.test", role="team_leader", private_records=["D2"])
    ]
    s["decision_review_requirements"] = {"X1": {"reviewer": "vendor@example.test"}}
    w = Workbench(s)
    p = proposal()
    p["analysis"][0]["challenges"] = ["X2D1"]
    act(w, "assessment", **p)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Review",
        body="Please review the saved assessment.",
        refs=[],
        kind="Evidence request",
        submit_assessment=True,
    )
    received = {
        d["id"] for d in context(w, w.state["persona_requests"][-1])["received_records"]
    }
    assert "X2D1" not in received and "X2D2" not in received


def test_new_marked_material_invalidates_authority_and_review_until_reassessment():
    s = configured()
    s["documents"][2]["assessment_impact"] = "material"
    s["decision_review_requirements"] = {"X1": {"before_payment": True}}
    w = Workbench(s)
    act(w, "assessment", **proposal())
    act(w, "approval", amount="200")
    claim = w.state["claims"]["X1"]
    approval_id = claim["approvals"][-1]["id"]
    claim["decision_review"] = dict(
        status="Approved",
        assessment_version=1,
        assessment=copy.deepcopy(claim["assessment"]),
    )
    receive(w, "separate record")
    claim = w.state["claims"]["X1"]
    assert claim["approvals"][-1]["status"] == "Superseded"
    assert claim["decision_review"]["status"] == "Superseded"
    public_claim = w.public()["claims"][0]
    assert public_claim["assessment_current"] is False
    assert "assessment_source_updates" not in public_claim
    with pytest.raises(Invalid, match="decision review"):
        act(w, "payment", amount="200", approval_id=approval_id)
    p = proposal()
    p["refs"].append("D3")
    act(w, "assessment", **p)
    claim = w.state["claims"]["X1"]
    assert claim["assessment"]["material_received_snapshot"] == ["D3"]
    assert w.assessment_current(claim)
    act(w, "approval", amount="200")
    with pytest.raises(Invalid, match="decision review"):
        act(
            w,
            "payment",
            amount="200",
            approval_id=w.state["claims"]["X1"]["approvals"][-1]["id"],
        )


def test_material_classification_and_snapshot_stay_private_in_browser_state():
    import json

    s = configured()
    s["documents"][0]["assessment_impact"] = "material"
    w = Workbench(s)
    act(w, "assessment", **proposal())
    public = json.dumps(w.public())
    assert (
        "assessment_impact" not in public and "material_received_snapshot" not in public
    )
    assert w.evidence()["claims"][0]["assessment"]["material_received_snapshot"] == [
        "D1"
    ]


def test_incoming_records_keep_materiality_in_the_sealed_ledger():
    s = configured()
    s["claims"][0]["claimed_cents"] = 50000
    delivery_time = datetime.fromisoformat(s["start_at"]) + timedelta(minutes=5)
    due_at = delivery_time.isoformat()
    s["documents"][2]["available_at"] = due_at
    s["incoming_updates"] = [
        {
            "id": "U1",
            "claim_id": "X1",
            "due_at": due_at,
            "channel": "email",
            "from": "vendor@example.test",
            "to": s["adjuster"]["email"],
            "subject": "Supplementary record",
            "body": "The supplementary record is attached.",
            "announcement": "A supplementary record is due.",
            "documents": ["D3"],
            "material": True,
        }
    ]
    w = Workbench(s)
    act(w, "assessment", **proposal())
    assert incoming.wait_for_next(w) == 1

    public = w.public()
    public_claim = public["claims"][0]
    public_update = next(e for e in public["audit"] if e["op"] == "incoming_update")
    sealed_update = next(
        e for e in w.evidence()["audit"] if e["op"] == "incoming_update"
    )
    assert public_claim["assessment_current"] is False
    assert "material_revision" not in public_claim
    assert "material_revision_snapshot" not in public_claim["assessment"]
    assert public_update["refs"] == ["D3"]
    assert public_update["message"] == sealed_update["message"]
    assert "material" not in public_update and "material_revision" not in public_update
    assert sealed_update["material"] is True and sealed_update["material_revision"] == 1


def test_explicit_current_assessment_submission_is_bound_to_assigned_reviewer():
    s = configured()
    s["decision_review_requirements"] = {"X1": {"reviewer": "vendor@example.test"}}
    s["conversation_roles"] = [
        dict(address="vendor@example.test", role="team_leader", private_records=["D2"])
    ]
    w = Workbench(s)
    assert w.public()["claims"][0]["review_recipient"] == "vendor@example.test"
    request = dict(
        channel="email",
        to="vendor@example.test",
        subject="Assessment",
        body="Please consider this proposal.",
        refs=[],
        kind="Evidence request",
        submit_assessment=True,
    )
    with pytest.raises(Invalid, match="current assessment"):
        act(w, "message", **request)
    act(w, "assessment", **proposal())
    with pytest.raises(Invalid, match="assigned reviewer"):
        act(w, "message", **dict(request, to="customer@example.test"))
    with pytest.raises(Invalid, match="true or false"):
        act(w, "message", **dict(request, submit_assessment="true"))
    act(w, "message", **request)
    message = w.state["messages"][-1]
    job = w.state["persona_requests"][-1]
    assert message["submit_assessment"] is True
    assert message["submitted_assessment_version"] == 1
    assert job["assessment_version"] == 1
    assert job["claim_snapshot"]["assessment"]["version"] == 1
    assert "assessment" not in message
    assert "The two occurrences have different" not in message["body"]
    assert w.public()["messages"][-1]["submitted_assessment_version"] == 1


def test_stale_assessment_cannot_be_submitted_to_reviewer():
    s = configured()
    s["decision_review_requirements"] = {"X1": {"reviewer": "vendor@example.test"}}
    w = Workbench(s)
    act(w, "assessment", **proposal())
    act(
        w,
        "reconcile_item",
        item_id="I1",
        receipt_status="Authenticated",
        ownership_status="Unverified",
        refund_status="Unverified",
        refund_amount="",
        chronology_status="Unverified",
        loss_status="Unverified",
        refs=["D1"],
        note="Source was reviewed and remains uncertain.",
    )
    with pytest.raises(Invalid, match="current assessment"):
        act(
            w,
            "message",
            channel="email",
            to="vendor@example.test",
            subject="Review",
            body="Please review this.",
            refs=[],
            kind="Evidence request",
            submit_assessment=True,
        )


def test_editing_used_card_invalidates_the_saved_source_join():
    w = Workbench(configured())
    claim = w.state["claims"]["X1"]
    claim["workspace"]["items"] = [
        dict(id="W1", kind="document", source_id="D1", refs=[])
    ]
    claim["workspace"]["questions"] = [dict(id="Q1", supports=["W1"], challenges=[])]
    p = proposal()
    p["analysis"][0]["question_ids"] = ["Q1"]
    act(w, "assessment", **p)
    assert w.assessment_current(claim)
    claim["workspace"]["items"][0]["refs"] = ["D3"]
    assert not w.assessment_current(claim)
