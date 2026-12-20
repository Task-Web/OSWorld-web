"""Positive paraphrases and contradiction controls for scripted people."""

import pytest

from insurance_web.engine import Workbench, Invalid, MAX_UPLOAD, MAX_UPLOAD_TOTAL
from insurance_web.language import (
    dialogue_grounded,
    finance_clarification,
    has_money_roles,
)
from test_engine import act, assess, scenario


@pytest.mark.parametrize(
    "body",
    [
        "The $3,600 was returned without clearing. I obtained registered callback authorization.",
        "The bank returned USD 3600; no funds cleared. Skyler confirmed permission for a registered callback.",
        "USD 3,600 was returned and did not clear. Registered callback consent was received.",
    ],
)
def test_finance_accepts_accurate_equivalent_clarifications(body):
    assert finance_clarification(body)


@pytest.mark.parametrize(
    "body",
    [
        "The $3,600 was not returned. It did not clear. No registered callback was authorized.",
        "The $3,600 returned without clearing. Registered callback consent was denied.",
        "The $3,600 returned and cleared. Registered callback authorization was obtained.",
        "3600 returned not paid callback registered verified",
    ],
)
def test_finance_rejects_contradictions_and_token_lists(body):
    assert not finance_clarification(body)


def test_financial_roles_accept_labels_in_either_order_and_reject_swaps():
    expected = dict(
        gross=820000, deductible=100000, prior=480000, net=720000, additional=240000
    )
    assert has_money_roles(
        "Gross $8,200; deductible $1,000; previously paid $4,800; cumulative net $7,200; additional request $2,400.",
        expected,
    )
    assert has_money_roles(
        "$8200 gross, $1000 deductible, $4800 previously paid, $7200 cumulative net, $2400 supplemental request.",
        expected,
    )
    assert not has_money_roles(
        "Gross $2,400, deductible $4,800, previously paid $8,200, cumulative net $7,200, additional request $1,000.",
        expected,
    )


def test_recheck_common_synonyms_and_unresolved_contradiction():
    assert has_money_roles(
        "Gross $8200; deductible $1000; prior cleared $4800; cumulative net $7200; remaining balance $2400.",
        dict(
            gross=820000, deductible=100000, prior=480000, net=720000, additional=240000
        ),
    )
    assert finance_clarification(
        "The bank returned $3,600 without clearing. Skyler consented to a callback via the registered contact."
    )
    assert not finance_clarification(
        "The bank returned $3,600 without clearing. Skyler authorized the registered callback. Skyler never authorized the registered callback."
    )
    assert dialogue_grounded(
        "C07-fleet-allocation",
        "One shared delivery of $600 covered both jobs; the drying machines were hired separately.",
        lambda: False,
    )
    assert not has_money_roles(
        "Gross $8200; deductible $1000; not previously paid $4800; cumulative net $7200; additional $2400.",
        dict(
            gross=820000, deductible=100000, prior=480000, net=720000, additional=240000
        ),
    )


def test_source_dialogues_bind_values_and_do_not_treat_keyword_lists_as_answers():
    assert dialogue_grounded(
        "C11-issuer",
        "The submitted invoice totals $5,200; the preliminary quotation is $1,800.",
        lambda: False,
    )
    assert not dialogue_grounded(
        "C11-issuer",
        "The submitted invoice totals $1,800; quotation $5,200.",
        lambda: True,
    )
    assert not dialogue_grounded(
        "C11-issuer", "1800 5200 quotation invoice altered difference", lambda: True
    )
    assert dialogue_grounded(
        "C07-fleet-allocation",
        "One shared transport charge of $600 is separate from machine hire.",
        lambda: False,
    )
    assert not dialogue_grounded(
        "C07-fleet-allocation",
        "Not one shared transport charge of $600; machine hire.",
        lambda: True,
    )
    assert dialogue_grounded(
        "C13-allocation",
        "Building scope $9,000; separate tenant contents interest.",
        lambda: False,
    )
    assert not dialogue_grounded(
        "C13-allocation",
        "Building scope $2,400; tenant contents $9,000; separate allocation.",
        lambda: True,
    )


def test_correction_can_replace_a_bad_clarification_without_losing_prior_attachment():
    s = scenario()
    e = s["events"][0]
    e["id"] = "C11-issuer"
    e["conversation"] = dict(
        required_documents=["D1"],
        opening="Explain invoice and quotation.",
        answer_groups=[],
    )
    w = Workbench(s)

    def send(body, refs):
        act(
            w,
            "message",
            channel="email",
            to="vendor@example.test",
            subject="JOB-17 repair",
            body=body,
            refs=refs,
            kind="Evidence request",
        )

    send("Invoice $1,800; quotation $5,200.", ["D1"])
    assert w.state["dialogues"]["C11-issuer"]["status"] == "Awaiting clarification"
    w = Workbench(s, w.state)
    send("Correction: submitted invoice $5,200; preliminary quotation $1,800.", [])
    act(w, "check_updates")
    assert "D2" in w.state["visible"]


def test_resolving_a_disposition_clears_only_the_active_followup():
    w = Workbench(scenario())
    act(
        w,
        "decision",
        status="Awaiting information",
        reason="Pending evidence",
        note="Check valuation",
        refs=["D1"],
        follow_up_owner="Avery",
        follow_up_date="2026-10-28",
        open_question="Confirm cabinet valuation",
    )
    assess(w, "50")
    act(
        w,
        "message",
        channel="email",
        to="customer@example.test",
        subject="CLM-TEST-1",
        body="The covered repair is $50 below the $100 deductible; no payment is due.",
        kind="Customer notice",
    )
    act(
        w,
        "decision",
        status="Closed",
        reason="Below deductible",
        note="Resolved valuation",
        refs=["D1"],
    )
    assert w.state["claims"]["X1"]["follow_up"] is None
    assert any(
        e.get("follow_up", {}).get("question") == "Confirm cabinet valuation"
        for e in w.state["audit"]
        if isinstance(e.get("follow_up"), dict)
    )


def test_upload_aggregate_preserves_a_small_sealed_ledger():
    import base64, json

    w = Workbench(scenario())
    encoded = base64.b64encode(b"A" * MAX_UPLOAD).decode()
    for n in range(MAX_UPLOAD_TOTAL // MAX_UPLOAD):
        act(
            w,
            "workspace_upload",
            filename=str(n) + ".txt",
            title="Supplement",
            source="Author test",
            content_base64=encoded,
        )
    w.freeze()
    assert len(json.dumps(w.evidence()).encode()) < 8 * 1024 * 1024
    w = Workbench(scenario(), dict(w.state, frozen=False))
    with pytest.raises(Invalid, match="4 MiB"):
        act(
            w,
            "workspace_upload",
            filename="extra.txt",
            title="Supplement",
            source="Author test",
            content_base64=base64.b64encode(b"A").decode(),
        )
