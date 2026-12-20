"""Source handoffs and returned bank instructions have causal prerequisites."""

import copy
import pytest
from insurance_web.engine import Workbench, Invalid
from insurance_web.tests.test_engine import scenario, act, assess


def test_waiting_request_requires_received_and_actually_sent_source_attachment():
    s = scenario()
    s["documents"].append(dict(id="D3", claim_id="X1", initial=False, file="three.pdf"))
    first = copy.deepcopy(s["events"][0])
    first.update(
        id="E2",
        terms=[["scope"]],
        documents=["D3"],
        requires_documents=["D2"],
        requires_attachments=["D2"],
    )
    s["events"].append(first)
    w = Workbench(s)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Scope",
        body="Please verify scope",
        kind="Evidence request",
        refs=[],
    )
    act(w, "check_updates")
    assert "D3" not in w.state["visible"]
    assert (
        w.public()["source_requests"][0]["status"]
        == "Awaiting prerequisite records or attachments"
    )
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17",
        body="Please verify JOB-17 repair",
        kind="Evidence request",
        refs=[],
    )
    act(w, "check_updates")
    act(w, "check_updates")
    assert "D2" in w.state["visible"] and "D3" not in w.state["visible"]
    saved = Workbench(s, copy.deepcopy(w.state))
    act(
        saved,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Scope",
        body="Please verify scope with attached source",
        kind="Evidence request",
        refs=["D2"],
    )
    act(saved, "check_updates")
    assert "D3" in saved.state["visible"]
    assert saved.state["delivered"].count("E2") == 1


def test_return_releases_reservation_but_retry_waits_for_finance_source():
    s = scenario()
    s["payment_behaviors"] = {"X1": dict(return_first=True, retry_requires=["D2"])}
    w = Workbench(s)
    assess(w)
    act(w, "approval", amount="300")
    aid = w.state["claims"]["X1"]["approvals"][-1]["id"]
    act(w, "payment", approval_id=aid, amount="300")
    with pytest.raises(Invalid, match="already processing"):
        act(w, "payment", approval_id=aid, amount="300")
    act(w, "check_updates")
    assert w.state["claims"]["X1"]["payments"][0]["status"] == "Returned"
    assert w.finances(w.state["claims"]["X1"])["remaining_cents"] == 30000
    with pytest.raises(Invalid, match="verification"):
        act(w, "payment", approval_id=aid, amount="300")
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17",
        body="Please verify JOB-17 repair",
        kind="Evidence request",
        refs=[],
    )
    act(w, "check_updates")
    act(w, "payment", approval_id=aid, amount="300")
    act(w, "check_updates")
    assert [p["status"] for p in w.state["claims"]["X1"]["payments"]] == [
        "Returned",
        "Succeeded",
    ]
    assert w.finances(w.state["claims"]["X1"])["paid_cents"] == 30000


def test_source_verification_can_hold_first_payment():
    s = scenario()
    s["payment_requirements"] = {"X1": ["D2"]}
    w = Workbench(s)
    assess(w)
    act(w, "approval", amount="300")
    with pytest.raises(Invalid, match="verification"):
        act(
            w,
            "payment",
            approval_id=w.state["claims"]["X1"]["approvals"][-1]["id"],
            amount="300",
        )


def test_return_dependent_inquiry_does_not_invent_bank_return():
    s = scenario()
    s["events"][0]["requires_return"] = True
    w = Workbench(s)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17",
        body="Please verify JOB-17 repair",
        kind="Evidence request",
        refs=[],
    )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"] and w.state["pending"]


def test_prior_processing_instruction_reconciles_after_restart_without_reissue():
    s = scenario()
    w = Workbench(s)
    assess(w)
    act(w, "approval", amount="300")
    act(
        w,
        "payment",
        approval_id=w.state["claims"]["X1"]["approvals"][-1]["id"],
        amount="300",
    )
    s["claims"] = [copy.deepcopy(w.state["claims"]["X1"])]
    s["pending_operations"] = copy.deepcopy(w.state["pending"])
    s["payment_behaviors"] = {"X1": dict(return_first=True, retry_requires=["D2"])}
    handed = Workbench(s)
    assert handed.finances(handed.state["claims"]["X1"])["processing_cents"] == 30000
    act(handed, "check_updates")
    assert handed.state["claims"]["X1"]["payments"][0]["status"] == "Returned"
    assert len(handed.state["claims"]["X1"]["payments"]) == 1


def test_counterparty_question_requires_grounded_clarification_and_keeps_memory():
    s = scenario()
    s["events"][0]["conversation"] = dict(
        opening="I have a quote, not an invoice. Please clarify the original source.",
        required_documents=["D1"],
        answer_groups=[["quote"], ["original"]],
        clarification="The original quote question remains open.",
    )
    w = Workbench(s)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17",
        body="Please check JOB-17 repair",
        kind="Evidence request",
        refs=[],
    )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    restored = Workbench(s, copy.deepcopy(w.state))
    act(
        restored,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Re: your question",
        body="Here is the original quote and supporting source; please complete the comparison.",
        kind="Evidence request",
        refs=["D1"],
    )
    act(restored, "check_updates")
    assert "D2" in restored.state["visible"]
    dialogue = restored.state["dialogues"]["E1"]
    assert dialogue["turns"] == 2
    assert dialogue["status"] == "Clarification accepted"
    assert dialogue["submitted_refs"] == ["D1"]


def test_complete_first_inquiry_does_not_require_an_artificial_second_turn():
    s = scenario()
    s["events"][0]["conversation"] = dict(
        opening="Please attach the original quote and explain your question.",
        required_documents=["D1"],
        answer_groups=[["quote"], ["original"]],
    )
    w = Workbench(s)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17 repair",
        body="Please compare the attached original quote with the submitted repair record.",
        kind="Evidence request",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert w.state["delivered"] == ["E1"]
    assert w.state["dialogues"]["E1"]["turns"] == 1


def test_custodian_retains_actual_attachments_and_explanation_across_followups():
    s = scenario()
    s["documents"].append(
        dict(id="D3", claim_id="X1", initial=True, file="headers.txt")
    )
    s["events"][0].update(
        requires_attachments=["D1", "D3"],
        conversation=dict(
            opening="Please also send the actual headers.",
            required_documents=["D1", "D3"],
            answer_groups=[["quote"], ["original"]],
        ),
    )
    w = Workbench(s)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17 repair",
        body="Please compare the original quote with the submitted copy.",
        kind="Evidence request",
        refs=["D1"],
    )
    act(w, "check_updates")
    assert "D2" not in w.state["visible"]
    restored = Workbench(s, copy.deepcopy(w.state))
    act(
        restored,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Re: your question",
        body="Here is the missing header excerpt; please continue the comparison.",
        kind="Evidence request",
        refs=["D3"],
    )
    act(restored, "check_updates")
    assert restored.state["delivered"] == ["E1"]
    assert restored.state["dialogues"]["E1"]["submitted_refs"] == ["D1", "D3"]


def test_supervisor_returns_unexplained_amount_then_accepts_current_financial_brief():
    s = scenario()
    s["supervisor_reviews"]["X1"]["brief_numbers"] = [70000, 10000, 60000]
    s["contacts"].append(
        dict(address="mira.chen@aster.example.test", channel="chat", claims=["X1"])
    )
    w = Workbench(s)
    assess(w, "700")
    act(w, "approval", amount="600")
    act(w, "check_updates")
    assert w.state["claims"]["X1"]["approvals"][-1]["status"] == "Returned"
    act(
        w,
        "message",
        channel="chat",
        to="mira.chen@aster.example.test",
        subject="Current settlement brief",
        body="Gross 700, deductible 100, cumulative net and exact additional amount 600; source attached.",
        kind="Internal coordination",
        refs=["D1"],
    )
    act(w, "approval", amount="600")
    act(w, "check_updates")
    assert w.state["claims"]["X1"]["approvals"][-1]["status"] == "Approved"
