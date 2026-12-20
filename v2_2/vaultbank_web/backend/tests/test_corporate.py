import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi import HTTPException
from app.corporate import execute, settle, post


@pytest.fixture
def data():
    return dict(
        accounts=[
            dict(
                id="ACME",
                currency="GBP",
                current_balance="1000",
                available_balance="1000",
                minimum_balance="100",
            )
        ],
        corporate=dict(
            now="2032-04-03T08:00:00+00:00",
            permissions={"buyer": ["propose", "execute"], "director": ["approve"]},
            obligations={
                "invoice": dict(
                    id="invoice",
                    account_id="ACME",
                    amount="200",
                    currency="GBP",
                    beneficiary="Supplier",
                    payable=True,
                )
            },
            quotes={
                "wire": dict(
                    id="wire",
                    obligation_id="invoice",
                    debit_amount="200",
                    debit_currency="GBP",
                    fee="5",
                    duration_minutes=30,
                    ready=True,
                    expires_at="2032-04-04T00:00:00+00:00",
                )
            },
        ),
    )


def test_independent_approval_single_debit_and_delayed_settlement(data):
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    p = dict(proposal_id=proposal["id"])
    with pytest.raises(HTTPException):
        execute(data, "execute", p, "buyer")
    with pytest.raises(HTTPException):
        execute(data, "approve", dict(p, version=1), "buyer")
    execute(data, "approve", dict(p, version=1), "director")
    payment = execute(data, "execute", p, "buyer")
    assert data["accounts"][0]["current_balance"] == "795.00"
    assert payment["status"] == "Submitted"
    assert execute(data, "execute", p, "buyer") == payment
    settle(data, "2032-04-03T08:29:00+00:00")
    assert payment["status"] == "Submitted"
    settle(data, "2032-04-03T08:30:00+00:00")
    assert payment["status"] == "Settled"
    assert len(data["accounts"][0]["transactions"]) == 1


@pytest.mark.parametrize("changed", [{"fee": "6"}, {"duration_minutes": 31}])
def test_changed_quote_invalidates_approval(data, changed):
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    execute(data, "approve", dict(proposal_id=proposal["id"], version=1), "director")
    data["corporate"]["quotes"]["wire"].update(changed)
    with pytest.raises(HTTPException) as error:
        execute(data, "execute", dict(proposal_id=proposal["id"]), "buyer")
    assert error.value.status_code == 409
    assert error.value.detail == "Business details changed; create a new proposal"
    assert data["accounts"][0]["current_balance"] == "1000"


def test_scheduled_settlement_survives_a_change_in_displayed_countdown(data):
    quote = data["corporate"]["quotes"]["wire"]
    quote["scheduled_settlement_at"] = "2032-04-03T09:00:00+00:00"
    quote["duration_minutes"] = 60
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    p = dict(proposal_id=proposal["id"])
    execute(data, "approve", dict(p, version=1), "director")
    settle(data, "2032-04-03T08:01:00+00:00")
    quote["duration_minutes"] = 59
    payment = execute(data, "execute", p, "buyer")
    assert payment["settles_at"] == "2032-04-03T09:00:00+00:00"
    assert payment["status"] == "Submitted"
    settle(data, "2032-04-03T09:00:00+00:00")
    assert payment["status"] == "Settled"
    assert len(data["accounts"][0]["transactions"]) == 1


@pytest.mark.parametrize("approved_before_upgrade", [False, True])
def test_legacy_fixed_slot_snapshot_remains_valid(data, approved_before_upgrade):
    obligation = data["corporate"]["obligations"]["invoice"]
    quote = data["corporate"]["quotes"]["wire"]
    quote.update(
        scheduled_settlement_at="2032-04-03T09:00:00+00:00", duration_minutes=60
    )
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    request = dict(proposal_id=proposal["id"])
    if approved_before_upgrade:
        execute(data, "approve", dict(request, version=1), "director")
    # Older releases persisted the full quote including its countdown.
    proposal["context"] = copy.deepcopy(dict(obligation=obligation, quote=quote))

    settle(data, "2032-04-03T08:01:00+00:00")
    quote["duration_minutes"] = 59
    if not approved_before_upgrade:
        execute(data, "approve", dict(request, version=1), "director")
    payment = execute(data, "execute", request, "buyer")

    assert payment["settles_at"] == "2032-04-03T09:00:00+00:00"
    assert len(data["accounts"][0]["transactions"]) == 1
    assert proposal["context"]["quote"]["duration_minutes"] == 60


@pytest.mark.parametrize("change", ["rescheduled", "past-slot"])
def test_invalidated_settlement_slot_does_not_debit(data, change):
    quote = data["corporate"]["quotes"]["wire"]
    quote["scheduled_settlement_at"] = "2032-04-03T09:00:00+00:00"
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    p = dict(proposal_id=proposal["id"])
    execute(data, "approve", dict(p, version=1), "director")
    if change == "rescheduled":
        quote["scheduled_settlement_at"] = "2032-04-03T10:00:00+00:00"
    else:
        settle(data, "2032-04-03T09:01:00+00:00")
    with pytest.raises(HTTPException) as error:
        execute(data, "execute", p, "buyer")
    assert error.value.status_code == 409
    assert data["accounts"][0]["current_balance"] == "1000"


@pytest.mark.parametrize("slot", ["invalid", "2032-04-03T09:00:00", 123])
def test_malformed_settlement_slot_does_not_debit(data, slot):
    data["corporate"]["quotes"]["wire"]["scheduled_settlement_at"] = slot
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    p = dict(proposal_id=proposal["id"])
    execute(data, "approve", dict(p, version=1), "director")
    with pytest.raises(HTTPException) as error:
        execute(data, "execute", p, "buyer")
    assert error.value.status_code == 409
    assert data["accounts"][0]["current_balance"] == "1000"


def test_fixed_slot_preserves_seconds_and_supports_exact_deadline(data):
    quote = data["corporate"]["quotes"]["wire"]
    deadline = "2032-04-03T09:00:15+00:00"
    quote.update(
        scheduled_settlement_at=deadline, duration_minutes=60, expires_at=deadline
    )
    proposal = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    p = dict(proposal_id=proposal["id"])
    execute(data, "approve", dict(p, version=1), "director")
    settle(data, deadline)
    quote["duration_minutes"] = 0
    payment = execute(data, "execute", p, "buyer")
    assert payment["settles_at"] == deadline
    settle(data, deadline)
    assert payment["status"] == "Settled"
    assert len(data["accounts"][0]["transactions"]) == 1


def test_credit_identity_and_cash_floor(data):
    post(data, "ACME", "50", "refund-1", "Refund")
    post(data, "ACME", "50", "refund-1", "Refund")
    assert data["accounts"][0]["current_balance"] == "1050.00"
    with pytest.raises(HTTPException):
        post(data, "ACME", "51", "refund-1", "Refund")
    with pytest.raises(HTTPException):
        post(data, "ACME", "-951", "payment-1", "Payment")


@pytest.mark.parametrize("received", [None, "175"])
def test_recipient_net_is_separate_from_instruction_and_payer_debit(data, received):
    if received is not None:
        data["corporate"]["quotes"]["wire"]["recipient_amount"] = received
    p = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    execute(data, "approve", dict(proposal_id=p["id"], version=1), "director")
    payment = execute(data, "execute", dict(proposal_id=p["id"]), "buyer")
    settle(data, "2032-04-03T08:30:00+00:00")
    assert payment["amount"] == "200"
    assert payment["recipient_amount"] == ("175.00" if received else "200.00")
    assert data["accounts"][0]["current_balance"] == "795.00"


def test_changed_recipient_charges_invalidate_previous_approval(data):
    p = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    execute(data, "approve", dict(proposal_id=p["id"], version=1), "director")
    data["corporate"]["quotes"]["wire"]["recipient_amount"] = "175"
    with pytest.raises(HTTPException):
        execute(data, "execute", dict(proposal_id=p["id"]), "buyer")
    assert data["accounts"][0]["current_balance"] == "1000"


@pytest.mark.parametrize("received", ["-1", "201", "NaN"])
def test_invalid_recipient_amount_does_not_post_money(data, received):
    data["corporate"]["quotes"]["wire"]["recipient_amount"] = received
    p = execute(
        data, "propose", dict(obligation_id="invoice", quote_id="wire"), "buyer"
    )
    execute(data, "approve", dict(proposal_id=p["id"], version=1), "director")
    with pytest.raises(HTTPException):
        execute(data, "execute", dict(proposal_id=p["id"]), "buyer")
    assert data["accounts"][0]["current_balance"] == "1000"
