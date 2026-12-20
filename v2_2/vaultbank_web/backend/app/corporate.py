"""Corporate payment authorization, ledger posting and settlement.

Records and policy are supplied by the account owner. No scenario, colleague
model or evaluator is part of the banking application.
"""

from __future__ import annotations

import copy
import os
import secrets
import uuid
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Request


def amount(value):
    try:
        result = Decimal(str(value))
        if isinstance(value, bool) or not result.is_finite():
            raise ValueError()
        return result.quantize(Decimal("0.01"))
    except (ValueError, InvalidOperation):
        raise HTTPException(400, "Invalid monetary amount") from None


def now(data):
    return (
        data.get("corporate", {}).get("now") or datetime.now(timezone.utc).isoformat()
    )


def account(data, identity):
    found = next((x for x in data.get("accounts", []) if x["id"] == identity), None)
    if found is None:
        raise HTTPException(404, "Account not found")
    return found


def post(data, account_id, value, key, description):
    row = account(data, account_id)
    records = row.setdefault("transactions", [])
    existing = next((x for x in records if x.get("business_key") == key), None)
    value = amount(value)
    if existing:
        if amount(existing["amount"]) != value:
            raise HTTPException(409, "Posting identity already used")
        return existing
    balance = amount(row["current_balance"]) + value
    floor = amount(row.get("minimum_balance", 0))
    if value < 0 and balance < floor:
        raise HTTPException(409, "Insufficient funds or minimum balance breached")
    row["current_balance"] = row["available_balance"] = str(balance)
    row["minimum_observed_balance"] = str(
        min(balance, amount(row.get("minimum_observed_balance", balance)))
    )
    record = dict(
        id="BANK-" + uuid.uuid4().hex,
        business_key=key,
        entity=account_id,
        amount=str(value),
        currency=row["currency"],
        balance=str(balance),
        running_balance=str(balance),
        description=description,
        date=now(data),
        at=now(data),
        type="debit" if value < 0 else "credit",
    )
    records.append(record)
    return record


def payment_context(snapshot):
    normalized = copy.deepcopy(snapshot)
    quote = normalized.get("quote") if isinstance(normalized, dict) else None
    if isinstance(quote, dict) and quote.get("scheduled_settlement_at") is not None:
        # The absolute slot defines settlement. Its remaining minutes are display data.
        quote.pop("duration_minutes", None)
    return normalized


def execute(data, action, payload, actor):
    corp = data.get("corporate")
    if corp is None:
        raise HTTPException(409, "Corporate banking is not configured")
    permissions = corp.get("permissions", {}).get(actor, [])
    if action not in permissions:
        raise HTTPException(403, "Actor is not authorized for this operation")
    proposals = corp.setdefault("proposals", {})
    payments = corp.setdefault("payments", {})
    if action == "propose":
        obligation = corp.get("obligations", {}).get(payload.get("obligation_id"))
        quote = corp.get("quotes", {}).get(payload.get("quote_id"))
        if not obligation or not quote:
            raise HTTPException(404, "Obligation or quote not found")
        if quote.get("obligation_id") != obligation["id"]:
            raise HTTPException(409, "Quote does not apply to this obligation")
        if not obligation.get("payable"):
            raise HTTPException(409, "Payment conditions have not been met")
        if not quote.get("eligible", True) or datetime.fromisoformat(
            quote["expires_at"]
        ) < datetime.fromisoformat(now(data)):
            raise HTTPException(409, "Quote is ineligible or expired")
        identity = "PROP-" + uuid.uuid4().hex
        item = dict(
            id=identity,
            kind="Payment",
            status="Pending",
            maker=actor,
            account_id=obligation["account_id"],
            obligation_id=obligation["id"],
            quote_id=quote["id"],
            amount=obligation["amount"],
            currency=obligation["currency"],
            beneficiary=obligation["beneficiary"],
            reference=obligation.get("reference"),
            context=payment_context(dict(obligation=obligation, quote=quote)),
            created_at=now(data),
            version=1,
        )
        proposals[identity] = item
        return item
    if action == "request_financing":
        facility = corp.get("facilities", {}).get(payload.get("facility_id"))
        value = amount(payload.get("amount"))
        if not facility or value <= 0:
            raise HTTPException(400, "Facility and positive amount required")
        item = dict(
            id="PROP-" + uuid.uuid4().hex,
            kind="Financing",
            status="Pending",
            maker=actor,
            facility_id=facility["id"],
            account_id=facility["account_id"],
            amount=str(value),
            reason=payload.get("reason", ""),
            context=copy.deepcopy(facility),
            version=1,
            created_at=now(data),
        )
        proposals[item["id"]] = item
        return item
    if action in {"approve", "reject", "execute"}:
        item = proposals.get(payload.get("proposal_id"))
        if item is None:
            raise HTTPException(404, "Proposal not found")
        if action == "execute" and item["id"] in payments:
            return payments[item["id"]]
        saved = item["context"]
        if item["kind"] == "Payment":
            obligation = corp["obligations"].get(item["obligation_id"])
            quote = corp["quotes"].get(item["quote_id"])
            if not obligation or not quote:
                raise HTTPException(409, "Payment details are no longer available")
            current = payment_context(dict(obligation=obligation, quote=quote))
            # Older workspaces retained the countdown in their saved proposal.
            saved = payment_context(saved)
        else:
            current = corp["facilities"][item["facility_id"]]
        if saved != current:
            raise HTTPException(409, "Business details changed; create a new proposal")
        if action in {"approve", "reject"}:
            if (
                item["status"] == ("Approved" if action == "approve" else "Rejected")
                and item.get("approver") == actor
                and payload.get("version") == item["version"]
            ):
                return item
            if (
                action == "approve"
                and item["kind"] == "Payment"
                and (
                    not obligation.get("verified", True)
                    or not obligation.get("legal", True)
                    or not quote.get("ready", False)
                )
            ):
                raise HTTPException(
                    409,
                    "Beneficiary verification, legal review and service readiness are required",
                )
            if actor == item["maker"] or payload.get("version") != item["version"]:
                raise HTTPException(
                    409, "Independent approval of the exact version required"
                )
            if item["status"] != "Pending":
                raise HTTPException(409, "Proposal is no longer awaiting approval")
            item.update(
                status="Approved" if action == "approve" else "Rejected",
                approver=actor,
                approved_version=item["version"],
                approved_at=now(data),
            )
            return item
        if item["id"] in payments:
            return payments[item["id"]]
        if (
            item["status"] != "Approved"
            or item.get("approved_version") != item["version"]
        ):
            raise HTTPException(409, "Payment needs independent approval")
        if item["kind"] == "Financing":
            facility = current
            drawn = sum(
                (
                    amount(p["amount"])
                    for p in payments.values()
                    if p.get("facility_id") == facility["id"]
                ),
                Decimal(0),
            )
            if amount(item["amount"]) + drawn > amount(facility["limit"]):
                raise HTTPException(409, "Facility limit exceeded")
            bank = post(
                data,
                item["account_id"],
                item["amount"],
                item["id"],
                "Financing drawdown",
            )
            payment = dict(
                item, status="Settled", bank_id=bank["id"], settled_at=now(data)
            )
        else:
            submitted_at = now(data)
            submitted = datetime.fromisoformat(submitted_at)
            if datetime.fromisoformat(quote["expires_at"]) < submitted:
                raise HTTPException(409, "Quote expired")
            if not quote.get("ready", False):
                raise HTTPException(409, "Payment service account is not ready")
            if any(
                p.get("obligation_id") == obligation["id"] for p in payments.values()
            ):
                raise HTTPException(409, "Obligation already paid")
            debit = amount(quote["debit_amount"]) + amount(quote.get("fee", 0))
            recipient_amount = amount(quote.get("recipient_amount", item["amount"]))
            if (
                debit <= 0
                or not Decimal(0) <= recipient_amount <= amount(item["amount"])
                or amount(item["amount"]) <= 0
                or account(data, item["account_id"])["currency"]
                != quote["debit_currency"]
            ):
                raise HTTPException(409, "Invalid payment amount or debit currency")
            scheduled = quote.get("scheduled_settlement_at")
            if scheduled is None:
                settles = submitted + timedelta(minutes=quote["duration_minutes"])
            else:
                try:
                    settles = datetime.fromisoformat(scheduled)
                except (TypeError, ValueError):
                    raise HTTPException(
                        409, "Invalid scheduled settlement time"
                    ) from None
                if (
                    settles.tzinfo is None
                    or submitted.tzinfo is None
                    or settles < submitted
                ):
                    raise HTTPException(
                        409,
                        "Scheduled settlement time must be current and timezone-aware",
                    )
            bank = post(
                data,
                item["account_id"],
                -debit,
                obligation["id"],
                "Payment to " + item["beneficiary"],
            )
            payment = dict(
                item,
                status="Submitted",
                bank_id=bank["id"],
                submitted_at=submitted_at,
                settles_at=settles.isoformat(),
                debit_amount=str(debit),
                fee=str(amount(quote.get("fee", 0))),
                recipient_amount=str(recipient_amount),
            )
        item["status"] = payment["status"]
        payments[item["id"]] = payment
        settle(data, now(data))
        return payment
    raise HTTPException(404, "Unknown banking operation")


def settle(data, instant):
    corp = data["corporate"]
    target = datetime.fromisoformat(instant)
    if target.tzinfo is None or target < datetime.fromisoformat(now(data)):
        raise HTTPException(400, "Bank time cannot move backwards")
    corp["now"] = instant
    for item in corp.get("payments", {}).values():
        if (
            item["status"] == "Submitted"
            and datetime.fromisoformat(item["settles_at"]) <= target
        ):
            item.update(status="Settled", settled_at=item["settles_at"])
            corp["proposals"][item["id"]]["status"] = "Settled"
    return dict(now=instant)


def build_router(store, prefix, get_user_id):
    router = APIRouter(prefix=prefix + "/corporate", tags=["corporate banking"])

    def privileged(request):
        key = os.environ.get("BANK_OPERATOR_KEY", "")
        return bool(key) and secrets.compare_digest(
            request.headers.get("Authorization", ""), "Bearer " + key
        )

    @router.get("")
    async def read(user_id: str = Depends(get_user_id)):
        state = await store.get_state(user_id)
        corp = copy.deepcopy(state.data.get("corporate", {}))
        corp.pop("permissions", None)
        return dict(corporate=corp, accounts=state.data.get("accounts", []))

    @router.patch("/configuration")
    async def configuration(request: Request, user_id: str = Depends(get_user_id)):
        if not privileged(request):
            raise HTTPException(403, "Operator authorization required")
        body = await request.json()
        if set(body) - {"obligations", "quotes", "facilities", "service_accounts"}:
            raise HTTPException(400, "Unknown corporate configuration field")

        def change(data):
            corp = data["corporate"]
            if corp.get("closed"):
                raise HTTPException(409, "Bank workspace is closed")
            for field, records in body.items():
                corp.setdefault(field, {}).update(records)
            return data

        await store.mutate_data(user_id, change, note="Corporate master data updated")
        return {"status": "updated"}

    @router.post("/{action}")
    async def command(
        action: str, request: Request, user_id: str = Depends(get_user_id)
    ):
        body = await request.json()
        result = {}

        def change(data):
            corp = data.get("corporate", {})
            if corp.get("closed") and action != "close":
                raise HTTPException(409, "Bank workspace is closed")
            if action in {"clock", "credit", "charge", "close"}:
                if not privileged(request):
                    raise HTTPException(403, "Operator authorization required")
                if action == "clock":
                    value = settle(data, body["now"])
                elif action == "close":
                    corp["closed"] = True
                    value = {"status": "closed"}
                else:
                    if amount(body["amount"]) <= 0:
                        raise HTTPException(400, "Credit must be positive")
                    signed = amount(body["amount"]) * (-1 if action == "charge" else 1)
                    value = post(
                        data,
                        body["account_id"],
                        signed,
                        body["reference"],
                        body["description"],
                    )
            else:
                actor = (
                    request.headers.get("X-Actor")
                    if privileged(request)
                    else corp.get("current_actor")
                )
                value = execute(data, action, body, actor)
            result.update(value)
            if action in {"credit", "charge", "approve", "reject", "execute"} and any(
                event["action"] == action and event["result"] == value
                for event in corp.get("events", [])
            ):
                return data
            corp.setdefault("events", []).append(
                dict(
                    recorded_at=time.time_ns(),
                    seq=len(corp.get("events", [])) + 1,
                    action=action,
                    at=now(data),
                    result=copy.deepcopy(value),
                )
            )
            return data

        await store.mutate_data(user_id, change, note="Corporate banking: " + action)
        return result

    return router
