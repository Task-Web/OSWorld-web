"""Personal e-banking projection and standalone Pay Anyone transfers."""

import decimal
from datetime import datetime, timedelta
from fastapi import HTTPException
from rental_web_core import extensions


def fail(code: int, msg: str):
    raise HTTPException(code, msg)


def cents(x):
    try:
        v = decimal.Decimal(str(x))
        if not v.is_finite() or v < 0 or v.quantize(decimal.Decimal(".01")) != v:
            raise ValueError()
        return int(v * 100)
    except Exception:
        fail(422, "Enter a nonnegative amount with at most two decimal places")


def projection(s, actor="alex"):
    payees = extensions.invoke("bank_payees", s, actor, default=None)
    if payees is None:
        payees = [r for r in s.all("payee") if r.get("owner", actor) == actor]
    accounts = [r for r in s.all("account") if r["owner"] == actor]
    transactions = [r for r in s.all("payment") if r["owner"] == actor] + [
        r for r in s.all("bank_statement_entry") if r["owner"] == actor
    ]
    return {
        "payees": payees,
        "accounts": accounts,
        "transactions": transactions,
    }


def pay_anyone(s, data, actor="alex"):
    delegated = extensions.invoke(
        "action", s, "bank", actor, "pilot_transfer", data, default=NotImplemented
    )
    if delegated is not NotImplemented:
        return delegated
    payee = s.get("payee", data["payee"])
    if payee.get("owner", actor) != actor:
        fail(403, "Not your saved payee")
    amount = cents(data["amount"])
    if amount <= 0:
        fail(422, "Transfer amount must be positive")
    reference = str(data.get("reference", "")).strip()
    if not reference or len(reference) > 200:
        fail(422, "Enter a payment description")
    if data.get("bsb") != payee["bsb"] or data.get("account") != payee["account"]:
        fail(409, "Payee BSB or account number does not match")
    account = s.get("account", "everyday")
    if account["owner"] != actor:
        fail(403, "Not your account")
    if amount > account["balance_cents"]:
        fail(409, "Insufficient available funds")
    now = datetime.fromisoformat(s.state()["clock"])
    s.put(
        "account",
        dict(account, balance_cents=account["balance_cents"] - amount),
        id=account["id"],
        version=account["version"],
    )
    row = s.put(
        "payment",
        {
            "owner": actor,
            "payee": payee["id"],
            "payee_name": payee["name"],
            "amount_cents": amount,
            "bsb": payee["bsb"],
            "account": payee["account"],
            "direction": "outgoing",
            "purpose": reference,
            "status": "pending",
            "submitted_at": s.state()["clock"],
            "settle_at": (now + timedelta(minutes=2)).isoformat(),
        },
    )
    s.log(actor, "payment.submitted", row["id"])
    return {"payment": row, "uncertain": True}
