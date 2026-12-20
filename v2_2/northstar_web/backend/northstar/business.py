"""Procurement, accounting and document operations on an organization's records."""

from __future__ import annotations
import copy
import uuid
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException


def money(value):
    try:
        n = Decimal(str(value))
        if isinstance(value, bool) or not n.is_finite():
            raise ValueError()
        return n.quantize(Decimal(".01"))
    except (ValueError, InvalidOperation):
        raise HTTPException(400, "Invalid amount") from None


def finite_decimal(value):
    try:
        return not isinstance(value, bool) and Decimal(str(value)).is_finite()
    except (ValueError, InvalidOperation):
        return False


def require(ok, message, code=409):
    if not ok:
        raise HTTPException(code, message)


def capacity(s, entity):
    budget = s["budgets"][entity]
    committed = sum(
        (
            money(t.get("committed_amount", t.get("contract_amount", 0)))
            for t in s["transactions"].values()
            if t["entity"] == entity
            and t.get("ordered_at")
            and t["status"] not in {"Terminated", "Cancelled"}
        ),
        Decimal(0),
    )
    return money(budget["cap"]) - money(budget.get("opening_used", 0)) - committed


def transaction_context(t):
    return {
        k: copy.deepcopy(t.get(k))
        for k in (
            "id",
            "entity",
            "vendor",
            "contract_amount",
            "currency",
            "selection",
            "context_version",
        )
    }


def dispatch(s, action, p, actor):
    require(
        action in s.get("permissions", {}).get(actor, []),
        "Operation is not authorized",
        403,
    )
    require(not s.get("closed"), "Workspace is closed")
    now = s["now"]
    key = p.get("family", "")
    t = s.get("transactions", {}).get(key)
    if action == "review":
        columns = s["table_columns"].get(p.get("table"))
        require(
            columns is not None and isinstance(p.get("rows"), list),
            "Unknown worksheet or invalid rows",
            400,
        )
        require(
            all(isinstance(r, dict) and set(r) <= set(columns) for r in p["rows"]),
            "Unknown worksheet fields",
            400,
        )
        s["tables"][p["table"]] = copy.deepcopy(p["rows"])
        return dict(table=p["table"], rows=len(p["rows"]))
    if action == "record_decision":
        require(t is not None, "Purchase not found", 404)
        refs = p.get("source_refs", [])
        known = {(d["source_id"], d["version"]) for d in s["sources"]}
        require(
            isinstance(refs, list)
            and all(
                isinstance(r, dict) and (r.get("source_id"), r.get("version")) in known
                for r in refs
            ),
            "Unknown source version",
            400,
        )
        assessments = p.get("tax_assessments", [])
        if not isinstance(assessments, list) or any(
            (
                not isinstance(r, dict)
                or set(r) - {"rule", "eligible", "rule_source", "reason_codes"}
                or (not isinstance(r.get("reason_codes", []), list))
                or (
                    "eligible" in r
                    and r["eligible"] is not True
                    and (r["eligible"] is not False)
                )
                for r in assessments
            )
        ):
            raise HTTPException(400, "Invalid tax-assessment fields")
        comparisons = p.get("comparisons", [])
        fields = {
            "quote_id",
            "eligibility",
            "readiness",
            "arrival_feasibility",
            "fulfilment_feasibility",
            "economic_cost",
            "cash_requirement",
            "selected",
            "source_refs",
            "cost_components",
            "delay_loss",
        }
        if not isinstance(comparisons, list) or any(
            (not isinstance(r, dict) or set(r) - fields for r in comparisons)
        ):
            raise HTTPException(400, "Invalid route comparison fields")
        boolean_fields = {
            "eligibility",
            "readiness",
            "arrival_feasibility",
            "fulfilment_feasibility",
            "selected",
        }
        for row in comparisons:
            if any(
                (
                    row[field] is not True and row[field] is not False
                    for field in boolean_fields
                    if field in row
                )
            ):
                raise HTTPException(
                    400,
                    "Comparison flags must be JSON booleans; explanations belong in reason",
                )
            numeric = [
                row[field]
                for field in ["economic_cost", "cash_requirement", "delay_loss"]
                if field in row
            ]
            components = row.get("cost_components", {})
            if not isinstance(components, dict) or any(
                (not isinstance(k, str) for k in components)
            ):
                raise HTTPException(
                    400, "cost_components must be an object of named numeric amounts"
                )
            numeric += list(components.values())
            if any((not finite_decimal(value) for value in numeric)):
                raise HTTPException(
                    400, "Comparison amounts must be finite decimal numbers"
                )
        item = dict(
            p,
            id="DEC-" + uuid.uuid4().hex,
            at=now,
            context_version=t.get("context_version", 1),
        )
        s["decisions"].setdefault(key, []).append(item)
        return item
    if action == "select_supplier":
        require(t is not None, "Purchase not found", 404)
        quote = next(
            (
                q
                for q in s["quotes"]
                if q["family"] == key and q["quote_id"] == p.get("quote_id")
            ),
            None,
        )
        require(quote is not None, "Quote not found", 404)

        supplier = next(
            (v for v in s["vendors"][key] if v["id"] == quote["supplier_id"]), None
        )
        require(supplier is not None, "Supplier not found", 404)
        require(
            not t.get("ordered_at")
            or (
                t["vendor"] == supplier["id"]
                and money(t["contract_amount"]) == money(supplier["price"])
            ),
            "A signed contract requires formal amendment",
        )
        t.update(
            vendor=supplier["id"],
            contract_amount=supplier["price"],
            net_eur=supplier["price"],
            VAT_eur=str(
                money(
                    money(supplier["price"]) * Decimal(str(supplier.get("tax_rate", 0)))
                )
            ),
            selection=copy.deepcopy(quote),
            context_version=t.get("context_version", 1) + 1,
        )
        return dict(quote_id=quote["quote_id"], supplier_id=supplier["id"], at=now)
    if action in {"request_purchase_approval", "request_budget_exception"}:
        require(t is not None, "Purchase not found", 404)
        item = dict(
            id="PROP-" + uuid.uuid4().hex,
            kind=(
                "Purchase"
                if action == "request_purchase_approval"
                else "BudgetException"
            ),
            family=key,
            entity=t["entity"],
            status="Pending",
            maker=actor,
            context=transaction_context(t),
            version=1,
            amount=str(money(p.get("amount", t.get("contract_amount", 0)))),
            reason=p.get("reason", ""),
            at=now,
        )
        require(money(item["amount"]) > 0, "Positive amount required", 400)
        if item["kind"] == "BudgetException":
            limit = money(t.get("terms", {}).get("exception_limit", 0))
            require(
                money(item["amount"]) <= limit and item["reason"],
                "Request exceeds this purchase's exception authority or lacks a reason",
            )
            prior = [
                a
                for a in s["proposals"].values()
                if a["kind"] == "BudgetException" and a["family"] == key
            ]
            for existing in prior:
                if (
                    existing["context"] == item["context"]
                    and existing["amount"] == item["amount"]
                ):
                    return existing
            reserved = sum(
                (
                    money(a["amount"])
                    for a in prior
                    if a["status"] in {"Approved", "Pending"}
                ),
                Decimal(0),
            )
            require(
                reserved + money(item["amount"]) <= limit,
                "Exception authority already allocated",
            )
        s["proposals"][item["id"]] = item
        return item
    if action in {"approve", "reject"}:
        proposal = s["proposals"].get(p.get("proposal_id"))
        require(proposal is not None, "Application not found", 404)
        if (
            proposal["status"] == ("Approved" if action == "approve" else "Rejected")
            and proposal.get("actor_id") == actor
            and p.get("version") == proposal["version"]
        ):
            return proposal
        require(proposal["status"] == "Pending", "Application is not pending")
        require(
            actor != proposal["maker"] and p.get("version") == proposal["version"],
            "Independent approval of the exact version required",
        )
        require(
            proposal["kind"] in s.get("approval_scopes", {}).get(actor, []),
            "Approver cannot authorize this application",
            403,
        )
        require(
            transaction_context(s["transactions"][proposal["family"]])
            == proposal["context"],
            "Purchase details changed",
        )
        proposal.update(
            status="Approved" if action == "approve" else "Rejected",
            actor_id=actor,
            approved_at=now,
        )
        return proposal
    if action == "order":
        require(t is not None, "Purchase not found", 404)
        require(not t.get("suspended"), "Purchase is suspended by current policy")
        require(
            not t.get("ordered_at") and t["status"] not in {"Cancelled", "Terminated"},
            "Purchase cannot be signed",
        )
        require(
            any(
                a["kind"] == "Purchase"
                and a["family"] == key
                and a["status"] == "Approved"
                and a["context"] == transaction_context(t)
                for a in s["proposals"].values()
            ),
            "Current purchase version needs independent approval",
        )
        terms = t.get("terms", {})
        require(
            not terms.get("order_from")
            or datetime.fromisoformat(now)
            >= datetime.fromisoformat(terms["order_from"]),
            "Ordering window has not opened",
        )
        require(
            not terms.get("order_until")
            or datetime.fromisoformat(now)
            <= datetime.fromisoformat(terms["order_until"]),
            "Ordering window has closed",
        )
        supplier = next(
            (v for v in s.get("vendors", {}).get(key, []) if v["id"] == t["vendor"]),
            None,
        )
        if supplier:
            if terms.get("enforce_supplier_screening", True):
                require(
                    all(
                        supplier.get(k, True)
                        for k in ("quality", "capacity", "admitted")
                    ),
                    "Supplier does not meet procurement conditions",
                )
                require(
                    supplier["delivery_by"] <= t["required_by"],
                    "Supplier cannot meet delivery deadline",
                )
            t["receipt_due"] = supplier["delivery_by"]
        if not supplier:
            t["receipt_due"] = (
                terms.get("delivery_on")
                or (
                    datetime.fromisoformat(now).date()
                    + timedelta(days=terms.get("lead_days", 1))
                ).isoformat()
            )
        limit = terms.get("budget_limit")
        if limit and money(t["contract_amount"]) > money(limit):
            extra = sum(
                (
                    money(a["amount"])
                    for a in s["proposals"].values()
                    if a["family"] == key
                    and a["kind"] == "BudgetException"
                    and a["status"] == "Approved"
                    and a["context"] == transaction_context(t)
                ),
                Decimal(0),
            )
            require(
                money(t["contract_amount"]) <= money(limit) + extra,
                "Budget exception required",
            )
        additional = money(t["contract_amount"]) + money(terms.get("order_fee", 0))
        require(
            additional <= capacity(s, t["entity"]), "Insufficient contractual capacity"
        )
        basis = money(p.get("reserve_basis") or 0)
        require(0 <= basis <= money(t["contract_amount"]), "Invalid quota basis", 400)
        if basis:
            scheme = s["schemes"].get(p.get("rule"))
            require(scheme is not None, "Scheme not found", 404)
            require(
                key in scheme["eligible_items"]
                and scheme["order_from"] <= now[:10] <= scheme["order_to"],
                "Order outside scheme eligibility or window",
            )
            used = sum(
                (
                    money(r["basis"])
                    for r in s["reservations"].values()
                    if r["rule"] == scheme["id"]
                ),
                Decimal(0),
            )
            require(
                used + basis <= money(scheme["basis_cap"]), "Scheme quota exhausted"
            )
            require(
                t["receipt_due"] <= scheme["receipt_by"],
                "Receipt outside scheme window",
            )
            s["reservations"][key] = dict(
                rule=scheme["id"],
                family=key,
                entity=t["entity"],
                basis=str(basis),
                rate=scheme["rates"][key],
                status="Reserved",
                at=now,
            )
        t.update(
            status="Signed",
            committed_amount=str(additional),
            ordered_at=now,
            order_id="PO-" + uuid.uuid4().hex,
        )
        if terms.get("prepaid"):
            t["deposit_paid"] = True
        if basis:
            s["reservations"][key]["order_id"] = t["order_id"]
        return copy.deepcopy(t)
    if action == "hold":
        require(
            t is not None and p.get("reason") and p.get("conditions"),
            "Purchase, reason and conditions required",
            400,
        )
        identity = key + ":" + p.get("scope", "payment")
        s["holds"][identity] = dict(p, at=now, actor_id=actor)
        return s["holds"][identity]
    if action == "cancel":
        require(
            t is not None and not t.get("ordered_at"),
            "Signed contracts require termination",
        )
        if t.get("terms", {}).get("cancellation_source"):
            require(
                p.get("policy_id") == t["terms"]["cancellation_source"],
                "Cancellation authority required",
            )
            require(
                any(x["source_id"] == p["policy_id"] for x in s["sources"]),
                "Cancellation authority not issued",
            )
        t.update(status="Cancelled", soft_reservation="0")
        return dict(status="Cancelled")
    if action == "receive":
        require(t is not None, "Purchase not found", 404)
        require(
            actor in t.get("acceptance_actors", []),
            "Acceptance is outside this actor's authority",
            403,
        )
        if t.get("received"):
            return dict(
                family=key, status="Received", at=t["received_at"], actor_id=actor
            )
        require(
            not t.get("terms", {}).get("order_required") or t.get("ordered_at"),
            "Signed order required",
        )
        require(
            now[:10] >= t.get("receipt_due", "9999-12-31"), "Delivery has not occurred"
        )
        require(
            not t.get("terms", {}).get("prepayment_required") or t.get("deposit_paid"),
            "Supplier payment has not settled",
        )
        require(
            set(t.get("terms", {}).get("receipt_sources", []))
            <= {x["source_id"] for x in s["sources"]},
            "Required receiving documents missing",
        )
        t.update(received=True, received_at=now, status="Received")
        return dict(family=key, status="Received", at=now, actor_id=actor)
    if action == "terminate":
        require(
            t is not None and t.get("ordered_at") and not t.get("dispatched"),
            "Only undispatched contracts can be terminated",
        )
        require(
            actor in t.get("termination_actors", []),
            "Termination outside actor authority",
            403,
        )
        require(
            t.get("termination_authorized"), "Independent termination review required"
        )
        t.update(status="Terminated", terminated_at=now)
        return dict(family=key, status="Terminated", at=now)
    if action == "claim":
        reservation = s["reservations"].get(key)
        require(
            reservation and t and t.get("received"),
            "Reservation and actual acceptance required",
        )
        scheme = s["schemes"][reservation["rule"]]
        require(
            now[:10] <= scheme["claim_by"]
            and t["received_at"][:10] <= scheme["receipt_by"],
            "Claim or receipt deadline missed",
        )
        require(key not in s["claims"], "Item already claimed")
        item = dict(
            id="CLAIM-" + uuid.uuid4().hex,
            family=key,
            entity=t["entity"],
            rule=scheme["id"],
            amount=str(
                money(money(reservation["basis"]) * Decimal(str(reservation["rate"])))
            ),
            status="Approved",
            cash_received="0.00",
            at=now,
        )
        s["claims"][key] = item
        reservation["status"] = "Consumed"
        return item
    if action == "journal":
        lines = p.get("lines", [])
        require(
            p.get("entity") in s["entities"] and p.get("period") in s["periods"],
            "Unknown entity or period",
            400,
        )
        require(
            lines and p.get("id") and p.get("source_ids"),
            "Journal, lines and sources required",
            400,
        )
        require(
            set(p["source_ids"]) <= {x["source_id"] for x in s["sources"]},
            "Unknown journal sources",
            400,
        )
        require(
            all(
                x.get("account")
                and money(x.get("debit", 0)) >= 0
                and money(x.get("credit", 0)) >= 0
                for x in lines
            ),
            "Invalid journal lines",
            400,
        )
        require(
            sum(money(x.get("debit", 0)) - money(x.get("credit", 0)) for x in lines)
            == 0,
            "Journal does not balance",
            400,
        )
        previous = next((x for x in s["journals"] if x["id"] == p["id"]), None)
        if previous:
            require(
                all(previous.get(k) == v for k, v in p.items()),
                "Journal ID already used",
            )
            return previous
        record = dict(p, at=now, actor_id=actor)
        s["journals"].append(record)
        return record
    if action == "submit_review":
        label = p.get("name")
        require(label in s["review_stages"], "Unknown review submission", 400)
        item = dict(
            id=uuid.uuid4().hex,
            name=label,
            at=now,
            tables=copy.deepcopy(s["tables"]),
            uploads=copy.deepcopy(s["uploads"]),
        )
        s["reviews"].append(item)
        return item
    if action == "handover":
        file = s["uploads"].get(p.get("file"))
        require(
            file and p.get("recipient"), "Uploaded file and recipient required", 400
        )
        record = dict(
            id=uuid.uuid4().hex,
            file=copy.deepcopy(file),
            recipient=p["recipient"],
            status="Sent",
            at=now,
        )
        s["handovers"].append(record)
        return record
    if action == "close":
        period = s["periods"].get(p.get("month"))
        file = s["uploads"].get(p.get("file"))
        require(
            period and file and p.get("entity") in s["entities"],
            "Unknown period, entity or file",
            400,
        )
        require(now[:10] >= period["end"], "Period has not ended")
        require(
            file["name"].endswith(".xlsx"), "Close package requires a workbook", 400
        )
        identity = p["month"] + ":" + p["entity"]
        record = dict(
            p,
            id="PACKET-" + uuid.uuid4().hex,
            sha256=file["sha256"],
            version=len(s["packets"].get(identity, [])) + 1,
            at=now,
        )
        s["packets"].setdefault(identity, []).append(record)
        return record
    raise HTTPException(404, "Unknown business operation")
