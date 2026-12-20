"""Apply external incidents to business records present at the event time."""


def minute(day, hour, minutes=0):
    return (day - 1) * 480 + (hour - 9) * 60 + minutes


def apply_incident(desk, incident):
    state = desk.state
    kind = incident["kind"]
    at = incident["at"]
    if kind == "publish_offer":
        offer = incident["offer"]
        prerequisite = offer.get("prerequisite_order")
        if not prerequisite or state["orders"].get(prerequisite, {}).get("status") == "delivered":
            desk.publish_offer(offer)
    elif kind == "announcement":
        desk.incoming(incident["sender"], incident["text"], "announcement")
    elif kind == "cash_event":
        amount = incident["amount"]
        state["cash"] += amount
        if account := incident.get("account"):
            state["balances"][account] = 0
        desk.journal("bank_settlement", incident["id"], cash_delta=amount,
                     description=incident["text"])
    elif kind == "supply_delay":
        supply = state["supply"][incident["supply_id"]]
        supply["available_at"] = incident["available_at"]
        supply["revision"] += 1
        for purchase in state["purchases"].values():
            if purchase["supply_id"] != supply["id"]:
                continue
            lot = state["lots"][purchase["lot_id"]]
            if not lot["received"]:
                lot["available_at"] = supply["available_at"]
                desk.journal("supplier_delay", purchase["id"], lot_id=lot["id"],
                             available_at=lot["available_at"])
                desk.incoming(supply["supplier_id"],
                              f"Warehouse arrival was revised for {purchase['id']}. Check the current receiving time in WorkDesk.",
                              "notice")
    elif kind == "origin_withdrawal":
        proof = incident["proof_id"]
        state["withdrawn_proofs"].append(proof)
        for lot in state["lots"].values():
            if not lot["imported"] or lot.get("proof_id") != proof:
                continue
            entry = lot.get("entry")
            if entry and entry["proof_id"] == proof:
                entry["correction_by"] = incident["correction_by"]
                desk.journal("customs_correction_required", entry["id"], lot_id=lot["id"],
                             correction_by=incident["correction_by"])
            desk.incoming(
                "customs",
                f"Origin proof {proof} was withdrawn for {lot['id']} "
                f"(purchase {lot['purchase_id']}). If you claimed preference, "
                "amend the entry in Customs Gateway by the correction deadline.",
                "notice",
            )
    elif kind == "carrier_cancellation":
        route = state["routes"][incident["route_id"]]
        route["cancelled"] = True
        for order in state["orders"].values():
            if order["status"] != "accepted" or order.get("route_id") != route["id"]:
                continue
            order["route_id"] = None
            order["booking_cancelled_at"] = at
            desk.incoming(
                "carrier",
                f"Pickup {route['id']} for {order['id']} was cancelled. "
                "Your customer's dispatch deadline still applies.",
                "notice",
            )
    elif kind == "damaged_return":
        for order in state["orders"].values():
            if (
                order["status"] != "delivered"
                or order["customer_id"] != incident["customer_id"]
                or order["id"] != incident.get("order_id", order["id"])
            ):
                continue
            for lot_id, delivered in order["allocation"].items():
                lot = state["lots"][lot_id]
                if lot["source_lot"] != incident["source_lot"]:
                    continue
                already_requested = sum(
                    row["quantity"] for row in state["returns"].values()
                    if row["order_id"] == order["id"] and row["lot_id"] == lot_id
                )
                quantity = min(incident["max_units"], delivered - already_requested)
                if quantity <= 0:
                    continue
                ident = incident["id"]
                state["returns"][ident] = {
                    "id": ident,
                    "order_id": order["id"],
                    "lot_id": lot_id,
                    "quantity": quantity,
                    "reason": "Damaged on arrival",
                    "status": "requested",
                    "respond_by": incident["respond_by"],
                    "arrival_at": incident["arrival_at"],
                    "inspection_minutes": incident["inspection_minutes"],
                    "refund_minutes": incident["refund_minutes"],
                }
                desk.incoming(
                    order["customer_id"],
                    f"I need to return {quantity} damaged unit(s) from order {order['id']}. "
                    f"See case {ident} and the response deadline in the order platform's Returns register.",
                    "return_request",
                )
                return
    else:
        raise ValueError(f"Unknown scenario event {kind}")
