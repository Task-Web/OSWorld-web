"""User-entered expense records; business content is persisted without repair."""

from copy import deepcopy
from uuid import uuid4
import workplace_core.domain as D
from workplace_core.db import Conflict
import expense_management_web.expense_sources as sources
from expense_management_web.expense_values import money_fields, allocation_rows


def editable(s, actor, d):
    r = s.get("expense", d["id"])
    D.owner(s, actor, r)
    from .submission import require_editable

    require_editable(s, r)
    if r["status"] not in ["draft", "returned"]:
        D.fail(409, "Report is not editable in its current status")
    if r["version"] != d.get("version"):
        raise Conflict("Report changed; refresh first")
    # Old reports receive stable IDs when first edited.
    for index, item in enumerate(r["items"]):
        item.setdefault("id", r["id"] + "-entry-" + str(index))
    return r


def action(s, actor, kind, d):
    if kind == "create":
        record = {
            "owner": actor,
            "name": d.get("name", ""),
            "purpose": d.get("purpose", ""),
            "items": [],
            "allocations": [],
            "total_cents": money_fields(d, "total_amount", "total_cents").get(
                "total_cents"
            ),
            "status": "draft",
            "approvals": [],
            "note": "",
            "currency": "USD",
            "entry_allocations": True,
        }
        if "total_amount" in d:
            record["total_amount"] = deepcopy(d["total_amount"])
        r = s.put("expense", record)
        s.log(actor, "expense.created", r["id"])
        return r
    r = editable(s, actor, d)
    if kind == "header":
        r["name"] = d.get("name", "")
        r["purpose"] = d.get("purpose", "")
        if "total_cents" in d and "total_amount" not in d:
            r.pop("total_amount", None)
        for key, value in money_fields(d, "total_amount", "total_cents").items():
            if key in ["total_amount", "total_cents"]:
                r[key] = value
    elif kind == "add_available":
        ids = d.get("items", [])
        if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)):
            D.fail(422, "Select available expenses")
        for aid in ids:
            available = s.get("available_expense", aid)
            D.require(available["owner"] == actor)
            if any(
                o.get("available_id") == aid
                for report in s.all("expense")
                if report["status"] != "deleted"
                for entry in report["items"]
                for o in sources.originals(entry)
            ):
                D.fail(409, "Source transaction is already used in a report")
            if available["report"]:
                D.fail(409, "Expense is already assigned to a report")
            item = deepcopy(available["item"])
            item.update(
                id=item.get("id") or uuid4().hex,
                available_id=aid,
                source=available["source"],
                payment_type=(
                    "Corporate Card"
                    if available["source"] == "card"
                    else "Cash / Personal Card"
                ),
            )
            r["items"].append(item)
            s.put("available_expense", dict(available, report=r["id"]))
    elif kind == "entry":
        item = money_fields(d.get("item", {}))
        if item.get("receipt"):
            D.attachment_access(s, actor, item["receipt"])
        old = next((i for i in r["items"] if i["id"] == item.get("id")), None)
        if item.get("id") and not old:
            D.fail(404, "Expense item not found")
        saved = deepcopy(old or {})
        saved.update(item)
        if "cents" in item and "amount" not in item:
            saved.pop("amount", None)
        saved["id"] = old["id"] if old else uuid4().hex
        # Provenance belongs to the imported source, not editable business fields.
        for key in ["available_id", "source", "combined_originals", "payment_type"]:
            if old and key in old:
                saved[key] = deepcopy(old[key])
            elif not old:
                saved.pop(key, None)
        r["items"] = [saved if old and i["id"] == old["id"] else i for i in r["items"]]
        if not old:
            r["items"].append(saved)
    elif kind == "report_allocations":
        r["allocations"] = allocation_rows(d.get("allocations", []))
        r["allocation_mode"] = d.get("mode", "amount")
    elif kind in ["remove", "copy", "allocate", "move", "combine", "available"]:
        ids = d.get("items", [])
        if not isinstance(ids, list) or not ids or len(set(ids)) != len(ids):
            D.fail(422, "Select expense items")
        selected = [i for i in r["items"] if i["id"] in ids]
        if len(selected) != len(ids):
            D.fail(404, "Expense item not found")
        if kind == "combine":
            merged = sources.combine(selected)
            r["items"] = [i for i in r["items"] if i["id"] not in ids] + [merged]
        elif kind == "available":
            for item in selected:
                sources.release(s, item, actor)
            r["items"] = [i for i in r["items"] if i["id"] not in ids]
        elif kind == "move":
            if d.get("target") == r["id"]:
                D.fail(422, "Choose another report")
            if d.get("target"):
                target = editable(
                    s, actor, {"id": d["target"], "version": d.get("target_version")}
                )
            else:
                target = action(
                    s,
                    actor,
                    "create",
                    {"name": d.get("new_name", ""), "purpose": r.get("purpose", "")},
                )
            for item in selected:
                for original in sources.originals(item):
                    if original.get("available_id"):
                        a = s.get("available_expense", original["available_id"])
                        s.put("available_expense", dict(a, report=target["id"]))
            target["items"].extend(deepcopy(selected))
            target["entry_allocations"] = True
            target["approvals"] = []
            s.put("expense", target, version=target["version"])
            s.log(
                actor,
                "expense.received_entries",
                target["id"],
                {"source": r["id"], "items": ids},
            )
            r["items"] = [i for i in r["items"] if i["id"] not in ids]
        elif kind == "remove":
            for item in selected:
                if item.get("available_id") or item.get("combined_originals"):
                    sources.release(s, item, actor)
            r["items"] = [i for i in r["items"] if i["id"] not in ids]
        elif kind == "copy":
            for item in selected:
                if sources.source_types(item) != {"manual"}:
                    D.fail(422, "Imported transactions cannot be copied")
                copy = deepcopy(item)
                copy["id"] = uuid4().hex
                copy.pop("available_id", None)
                copy.pop("combined_originals", None)
                r["items"].append(copy)
        else:
            for item in selected:
                item["allocations"] = allocation_rows(d.get("allocations", []))
                item["allocation_mode"] = d.get("mode", "amount")
    else:
        D.fail(404, "Unknown report operation")
    r["approvals"] = []
    row = s.put("expense", r, version=d["version"])
    s.log(actor, "expense." + kind, r["id"])
    return row
