"""Account-specific noncash allowances; quotes do not consume entitlements."""

from copy import deepcopy
from .logic import when


def seed(s, config):
    for credit in config.get("network_service_credits", []):
        s.put("rental_service_credit", credit, id=credit["id"])


def applicable(s, credit, account, action, at):
    return (
        credit["account_number"] == account
        and credit["action"] == action
        and credit["status"] == "available"
        and credit["remaining_cents"] > 0
        and (
            not credit.get("claim_required")
            or any(
                c["id"] == credit.get("claim_id") and c["credit_id"] == credit["id"]
                for c in s.all("rental_service_credit_claim")
            )
        )
        and when(credit["valid_from"]) <= when(at) <= when(credit["valid_until"])
    )


def price(s, spec, at):
    row = deepcopy(spec)
    terms = row.get("terms", {})
    if row.get("kind") != "old_network_change" or terms.get("action") != "transfer":
        return row
    gross = terms.get("registration_before_allowance_cents", row["amount_cents"])
    left = gross
    applied = []
    for key in [
        "registration_before_allowance_cents",
        "service_allowance_cents",
        "applied_service_credits",
    ]:
        terms.pop(key, None)
    terms["registration_cents"] = gross
    for credit in sorted(
        s.all("rental_service_credit"), key=lambda c: (c["valid_until"], c["id"])
    ):
        if not applicable(s, credit, terms["account_number"], "transfer", at):
            continue
        used = min(left, credit["remaining_cents"])
        left -= used
        if used:
            applied.append({"credit_id": credit["id"], "amount_cents": used})
    if applied:
        terms.update(
            registration_before_allowance_cents=gross,
            service_allowance_cents=gross - left,
            applied_service_credits=applied,
            registration_cents=left,
        )
    row["amount_cents"] = left
    return row


def validate(s, order):
    from .rental_flow import require

    for entry in order["terms"].get("applied_service_credits", []):
        credit = s.get("rental_service_credit", entry["credit_id"])
        require(
            applicable(
                s,
                credit,
                order["terms"]["account_number"],
                "transfer",
                s.state()["clock"],
            )
            and credit["remaining_cents"] >= entry["amount_cents"],
            "The account allowance is no longer available; please obtain a current quote.",
        )


def execute(s, order):
    from .rental_flow import patch

    validate(s, order)
    for entry in order["terms"].get("applied_service_credits", []):
        credit = s.get("rental_service_credit", entry["credit_id"])
        left = credit["remaining_cents"] - entry["amount_cents"]
        patch(
            s,
            "rental_service_credit",
            credit,
            remaining_cents=left,
            status="available" if left else "used",
            used_by=order["id"],
            used_at=s.state()["clock"],
        )
    if order["terms"]["action"] == "close":
        for credit in s.all("rental_service_credit"):
            if credit["account_number"] == order["terms"]["account_number"] and credit[
                "status"
            ] in ["unclaimed", "available"]:
                patch(
                    s,
                    "rental_service_credit",
                    credit,
                    status="forfeited",
                    remaining_cents=0,
                    closed_by=order["id"],
                )


def claim(s, job, decision):
    """An explicit request records a verified entitlement, without booking or payment."""
    from . import rental_flow as f
    from .rental_milestones import assert_m2

    assert_m2(s)
    source = s.get(job["channel"], job["source"])
    f.require(
        job["actor"] == f.cfg(s)["actors"]["network"],
        "This desk cannot approve another provider’s allowance.",
    )
    ref = decision.get("reference", "")
    matches = [
        c
        for c in s.all("rental_service_credit")
        if ref and ref in [c["id"], c.get("case_reference"), c["account_number"]]
    ]
    f.require(
        len(matches) == 1,
        "Please identify the service or case for the allowance request.",
    )
    credit = matches[0]
    account = s.get("rental_network_account", credit["account_number"])
    f.require(
        account["holder"] == source["sender"] == job["peer"] == "alex"
        and account["status"] == "active",
        "The active service must be in the requesting subscriber’s name.",
    )
    f.require(
        when(credit["valid_from"])
        <= when(s.state()["clock"])
        <= when(credit["valid_until"])
        and credit["remaining_cents"] > 0
        and credit["status"] in ["unclaimed", "available"],
        "There is no unused, in-date allowance for this service.",
    )
    original = s.get("rental_source", credit["source_key"])
    f.require(original.get("sha256"), "The case record could not be verified.")
    ident = "claim:" + credit["id"]
    existing = next(
        (c for c in s.all("rental_service_credit_claim") if c["id"] == ident), None
    )
    if not existing:
        s.put(
            "rental_service_credit_claim",
            {
                "credit_id": credit["id"],
                "account_number": account["id"],
                "applicant": job["peer"],
                "approved_by": job["actor"],
                "source_message": source["id"],
                "case_record_sha256": original["sha256"],
                "approved_at": s.state()["clock"],
            },
            id=ident,
        )
        f.patch(s, "rental_service_credit", credit, status="available", claim_id=ident)
    return (
        "The unused A$"
        + format(credit["remaining_cents"] / 100, ".2f")
        + " allowance under "
        + credit.get("case_reference", credit["id"])
        + " is approved for eligible administration charges on service "
        + account["id"]
        + ". No money has been paid or work booked. "
        "Existing quotations and accepted orders are unchanged; request a revised quotation to use it."
    ), []
