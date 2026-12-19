"""Model-backed counterpart replies and bounded commercial proposals."""

import json
import os
import urllib.request
from urllib.parse import urlsplit

from .domain import require


# The runner can make three 120-second attempts with 2s and 4s backoff.
# Give the loopback response time to arrive after those attempts.
REQUEST_TIMEOUT_SECONDS = 390


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def reply(contact, history, records):
    token = os.environ.get("OSWORLD_NPC_TOKEN")
    endpoint = os.environ.get("OSWORLD_NPC_ENDPOINT", "").rstrip("/")
    parsed = urlsplit(endpoint)
    if (
        not token or parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username or parsed.password or parsed.path
        or parsed.query or parsed.fragment
    ):
        raise RuntimeError("The companion loopback NPC runtime is not configured")
    system = (
        f"You are {contact['name']}, the {contact['role']} on the other side of a negotiation. "
        f"{contact['context']} The user is the Fieldroom merchant. Respond to the merchant's "
        "last message directly in your role. Use only your supplied records. "
        "Reply naturally, with a clarifying question when needed. Do not reveal private bounds. "
        "Return JSON with text and optional proposal. A proposal revises one open offer you own "
        "and contains reference, quantity and unit_price (integer GBP pence). "
        "Only propose a revision when you actually agree and the record has purchase authority. "
        "Records with record_type sales_order are existing contracts, including their recorded "
        "authority and current fulfilment status. They remain valid after the offer closes. "
        "Do not deny those terms because the evidence catalog or open-offer list is empty. "
        "Knowing an existing contract does not grant authority to amend it. "
        "You cannot claim that a payment, shipment or customs filing was made."
    )
    if contact.get("evidence"):
        system += (
            " For requested verified business facts, include an evidence array of keys from "
            "your evidence catalog. A merchant may ask in their own words and may request more "
            "than one item. Include keys only for what the merchant actually asked you to "
            "confirm or provide. The business system appends the authorised facts and documents."
        )
    payload = {
        "max_tokens": 1600,
        "actor_id": contact["id"],
        "channel": "fieldroom",
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "system", "content": json.dumps({
                "your_current_records": records,
                "private_price_bounds_pence": [contact["min_unit_price"], contact["max_unit_price"]],
                "evidence_catalog": contact.get("evidence", {}),
            })},
            *[
                {"role": "user" if row["direction"] == "outgoing" else "assistant",
                 "content": row["text"]}
                for row in history[-16:]
            ],
        ],
    }
    request = urllib.request.Request(
        endpoint + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        choice = json.load(response)["choices"][0]
    if choice.get("finish_reason") != "stop":
        raise ValueError("Counterpart reply did not finish")
    result = json.loads(choice["message"]["content"])
    if not isinstance(result, dict):
        raise ValueError("Counterpart reply must be an object")
    return result


def open_records_for(desk, contact):
    """Return offers this counterparty may currently negotiate."""
    ident = contact["id"]
    if contact["role"] == "buyer":
        return [
            row for row in desk.state["offers"].values()
            if row["customer_id"] == ident and row["status"] == "open"
            and desk.now < row["accept_by"]
            and (not row.get("lead") or row.get("unlocked"))
        ]
    return [
        {
            key: value
            for key, value in row.items()
            if key not in {"physical_sku", "defective_units"}
        }
        for row in desk.state["supply"].values()
        if row["supplier_id"] == ident and row["opens_at"] <= desk.now < row["buy_by"]
    ]


def records_for(desk, contact):
    """Keep a buyer's committed terms available without reopening the offer."""
    records = open_records_for(desk, contact)
    if contact["role"] == "buyer":
        fields = (
            "id", "offer_id", "sku", "customer_id", "quantity", "unit_price", "status",
            "accepted_at", "dispatch_by", "dispatched_at", "delivery_at", "delivered_at",
            "authorised", "fixed_quantity",
        )
        for order in desk.state["orders"].values():
            if (order["customer_id"] != contact["id"]
                    or order.get("accepted_at", 0) > desk.now):
                continue
            record = {key: order[key] for key in fields if key in order}
            record.update(record_type="sales_order", authorised=order.get("authorised", True))
            product = desk.state["products"].get(order["sku"], {})
            record["product"] = {key: product[key] for key in
                                 ("name", "specification", "load_kg") if key in product}
            day, offset = divmod(order["dispatch_by"], 480)
            if order["dispatch_by"] == 4800:
                day, offset = 9, 480
            record["dispatch_deadline"] = (
                f"D{day + 1} {9 + offset // 60:02d}:{offset % 60:02d}"
            )
            records.append(record)
    return records


def scoped_contact(desk, contact, records):
    current = {row["id"] for row in records if row.get("record_type") != "sales_order"}
    purchased = {row["supply_id"] for row in desk.state["purchases"].values()
                 if row["supplier_id"] == contact["id"]}
    actions = {}
    for key, action in contact.get("evidence_actions", {}).items():
        ref = action["ref"]
        if action["kind"] == "origin_statement":
            quote = desk.state["supply"][ref]
            if quote.get("proof_id") in desk.state["withdrawn_proofs"]:
                continue
            if ref in purchased:
                actions[key] = action
        if ref in current:
            actions[key] = action
    return dict(contact, evidence_actions=actions,
                evidence={key: contact["evidence"][key] for key in actions})


def apply_proposal(desk, contact, proposal):
    if proposal is None:
        return
    require(isinstance(proposal, dict), "Invalid counterpart proposal.")
    reference = proposal.get("reference")
    price = proposal.get("unit_price")
    quantity = proposal.get("quantity")
    records = {row["id"]: row for row in open_records_for(desk, contact)}
    require(isinstance(reference, str) and reference in records,
            "Counterpart cannot change this record.")
    require(type(price) is int and contact["min_unit_price"] <= price <= contact["max_unit_price"],
            "Counterpart price is outside authorised bounds.")
    record = records[reference]
    require(record.get("authorised", True), "This enquiry has no purchase authority.")
    is_buyer = contact["role"] == "buyer"
    require(price <= record.get("max_unit_price", price) and
            price >= record.get("floor_unit_price", price),
            "The price is outside this contract's limits.")
    maximum = record["quantity"] if is_buyer else record["remaining"]
    minimum = (maximum if record.get("fixed_quantity") else 1) if is_buyer else record["moq"]
    require(type(quantity) is int and minimum <= quantity <= maximum,
            "Counterpart quantity is outside available authority.")
    target = desk.row("offers" if is_buyer else "supply", reference)
    target["unit_price" if is_buyer else "unit_cost"] = price
    target["quantity" if is_buyer else "remaining"] = quantity
    target["revision"] += 1
    desk.journal("counterpart_offer_revised", reference, contact_id=contact["id"],
                 quantity=quantity, unit_price=price)
