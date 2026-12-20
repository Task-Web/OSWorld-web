"""Imported transactions and matching. Provider ingress is operator-only."""

from copy import deepcopy
import workplace_core.domain as D


def import_event(s, d):
    owner = d["owner"]
    D.user(s, owner)
    item = deepcopy(d["item"])
    if d.get("source") not in ["card", "ereceipt"]:
        D.fail(422, "Unknown expense source")
    if type(item.get("cents")) is not int or item["cents"] <= 0:
        D.fail(422, "Invalid imported amount")
    D.when(item["date"] + "T00:00:00Z")
    item["vendor"] = D.clean(item["vendor"], 200)
    item["description"] = D.clean(item.get("description") or item["vendor"], 500)
    if item.get("receipt"):
        D.attachment_access(s, owner, item["receipt"])
    provider_id = D.clean(d["provider_id"], 200)
    if any(
        a["owner"] == owner
        and a["source"] == d["source"]
        and a["provider_id"] == provider_id
        for a in s.all("available_expense")
    ):
        D.fail(409, "Transaction already imported")
    return s.put(
        "available_expense",
        {
            "owner": owner,
            "source": d["source"],
            "provider_id": provider_id,
            "item": item,
            "report": None,
        },
    )


def originals(item):
    return deepcopy(item.get("combined_originals") or [item])


def source_types(item):
    return {o.get("source", "manual") for o in originals(item)}


def release(s, item, actor):
    for original in originals(item):
        if original["id"] == item["id"]:
            for key in [
                "category",
                "description",
                "receipt",
                "allocations",
                "vendor",
                "date",
            ]:
                if key in item:
                    original[key] = deepcopy(item[key])
        aid = original.get("available_id")
        if aid:
            a = s.get("available_expense", aid)
            D.require(a["owner"] == actor)
            s.put("available_expense", dict(a, report=None, item=deepcopy(original)))
        else:
            # Separating a combined manual entry returns it to Available Expenses too.
            s.put(
                "available_expense",
                {
                    "owner": actor,
                    "source": "manual",
                    "provider_id": original["id"],
                    "item": original,
                    "report": None,
                },
            )


def combine(selected):
    if len(selected) < 2:
        D.fail(422, "Select at least two expenses")
    entries = [o for item in selected for o in originals(item)]
    types = [o.get("source", "manual") for o in entries]
    if len(set(types)) != len(types):
        D.fail(422, "Cannot combine expenses from the same source type")
    # Northstar matching policy uses exact date, vendor and USD amount, not an inferred fuzzy match.
    keys = {(o["cents"], o["date"], o["vendor"].strip().casefold()) for o in entries}
    if len(keys) != 1:
        D.fail(
            422, "Select matching transactions with the same date, vendor and amount"
        )
    base = next((o for o in entries if o.get("source") == "card"), entries[0])
    result = deepcopy(base)
    result["combined_originals"] = entries
    result["receipt"] = next(
        (o.get("receipt") for o in entries if o.get("receipt")), None
    )
    result["source"] = "combined"
    result["payment_type"] = (
        "Corporate Card" if "card" in types else "Cash / Personal Card"
    )
    return result
