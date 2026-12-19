"""Authoritative merchant transactions. Money is recorded in GBP pence."""

from copy import deepcopy

from .incidents import apply_incident


class Rejected(ValueError):
    """A business action did not meet its preconditions."""


def require(condition, message):
    if not condition:
        raise Rejected(message)


def positive_int(value, label):
    require(type(value) is int and value > 0, f"{label} must be a positive integer.")
    return value


class Desk:
    ACTIONS = {
        "accept_order", "purchase", "file_customs", "receive_stock", "allocate",
        "release_allocation", "book_pickup", "dispatch", "arrange_return", "receive_return",
        "inspect_return", "refund_return",
    }

    def __init__(self, state):
        self.state = state

    @property
    def now(self):
        return self.state["minute"]

    def row(self, collection, ident):
        require(isinstance(ident, str), f"Invalid {collection} reference.")
        row = self.state[collection].get(ident)
        require(row is not None, f"Unknown {collection} reference.")
        return row

    def journal(self, kind, ident, **detail):
        self.state["journal"].append({
            "kind": kind, "id": ident, "at": self.now, **detail,
        })

    def incoming(self, sender, text, kind):
        self.state["messages"].append({
            "id": f"MSG-{len(self.state['messages']) + 1:04d}",
            "direction": "incoming", "contact_id": sender, "text": text,
            "kind": kind, "at": self.now,
        })

    def advance(self, target):
        require(target >= self.now, "The operating clock cannot move backwards.")
        due = [
            (event["at"], 1, event["id"], event)
            for event in self.state["events"]
            if self.now <= event["at"] <= target
            and event["id"] not in self.state["occurred"]
        ]
        deliveries = [
            (row["delivery_at"], 0, row["id"], None)
            for row in self.state["orders"].values()
            if row["status"] == "shipped" and row["delivery_at"] <= target
        ]
        arrivals = [
            (row["arrival_at"], 2, row["id"], None)
            for row in self.state["returns"].values()
            if row["status"] == "arranged" and row["arrival_at"] <= target
        ]
        for at, kind, ident, event in sorted(due + deliveries + arrivals, key=lambda item: item[:3]):
            self.state["minute"] = at
            if kind == 0:
                self.record_delivery(self.state["orders"][ident], at)
            elif kind == 1:
                apply_incident(self, event)
                self.state["occurred"].append(ident)
            else:
                record = self.state["returns"][ident]
                record.update(status="arrived", arrived_at=at,
                              inspect_by=at + record["inspection_minutes"],
                              refund_by=at + record["refund_minutes"])
                self.journal("return_arrived", ident)
        self.state["minute"] = target

    def record_delivery(self, order, at):
        order.update(status="delivered", delivered_at=at)
        revenue = order["quantity"] * order["unit_price"]
        self.state["cash"] += revenue
        self.journal("delivery", order["id"], cash_delta=revenue)

    def publish_offer(self, offer):
        ident = offer["id"]
        require(isinstance(ident, str) and ident, "A valid offer reference is required.")
        require(ident not in self.state["offers"], "The offer reference already exists.")
        self.row("products", offer["sku"])
        self.row("contacts", offer["customer_id"])
        positive_int(offer["quantity"], "Quantity")
        positive_int(offer["unit_price"], "Unit price")
        positive_int(offer["accept_by"], "Acceptance deadline")
        positive_int(offer["dispatch_by"], "Dispatch deadline")
        require(offer["channel"] in ("TradeBoard", "RetailLane"), "Unknown sales channel.")
        require(self.now < offer["accept_by"] <= offer["dispatch_by"],
                "The offer must have a current acceptance and dispatch window.")
        fields = ("id", "sku", "customer_id", "quantity", "unit_price",
                  "accept_by", "dispatch_by", "channel")
        self.state["offers"][ident] = dict(
            {key: offer[key] for key in fields}, status="open", published_at=self.now, revision=1,
        )
        self.incoming(
            offer["customer_id"],
            f"New {offer['channel']} offer {ident}: {offer['quantity']} × {offer['sku']}.",
            "offer",
        )
        self.journal("offer_published", ident)
        return ident

    def accept_order(self, offer_id, revision):
        offer = self.row("offers", offer_id)
        require(offer["revision"] == revision, "The offer changed. Review the current terms.")
        require(offer["status"] == "open" and self.now < offer["accept_by"],
                "The offer is closed or past its acceptance deadline.")
        ident = f"SO-{offer_id}"
        self.state["orders"][ident] = {
            **offer, "id": ident, "offer_id": offer_id,
            "status": "accepted", "accepted_at": self.now,
            "allocation": {}, "route_id": None,
        }
        offer["status"] = "accepted"
        self.journal("order_accepted", ident, offer_id=offer_id)
        return ident

    def purchase(self, supply_id, quantity, revision):
        supply = self.row("supply", supply_id)
        require(supply["revision"] == revision, "The supplier quote changed. Review the current terms.")
        quantity = positive_int(quantity, "Quantity")
        require(supply["opens_at"] <= self.now < supply["buy_by"],
                "The supplier offer is outside its purchase window.")
        require(supply["moq"] <= quantity <= supply["remaining"],
                "Quantity is outside the MOQ or available stock.")
        merchandise = quantity * supply["unit_cost"]
        cash_paid = merchandise + supply.get("freight", 0)
        require(self.state["cash"] >= cash_paid, "Insufficient available cash.")
        ident = f"PO-{len(self.state['purchases']) + 1:04d}"
        lot_id = f"LOT-{ident}"
        self.state["cash"] -= cash_paid
        supply["remaining"] -= quantity
        self.state["purchases"][ident] = {
            "id": ident, "supply_id": supply_id, "supplier_id": supply["supplier_id"],
            "lot_id": lot_id, "quantity": quantity, "paid": cash_paid,
            "ordered_at": self.now,
        }
        self.state["lots"][lot_id] = {
            "id": lot_id, "purchase_id": ident, "sku": supply["sku"],
            "source_lot": supply["source_lot"], "quantity": quantity,
            "on_hand": 0, "quarantined": 0, "received": False,
            "available_at": supply["available_at"], "warehouse": supply["warehouse"],
            "origin": supply["origin"], "dispatch_country": supply["dispatch_country"],
            "commodity_code": supply.get("commodity_code"), "imported": supply["imported"],
            "proof_id": supply.get("proof_id"), "duty_bps": supply.get("duty_bps", 0),
            "customs_value": merchandise + supply.get("freight", 0), "entry": None,
        }
        self.journal("purchase_paid", ident, cash_delta=-cash_paid, lot_id=lot_id)
        return ident

    def file_customs(self, lot_id, method):
        lot = self.row("lots", lot_id)
        require(lot["imported"], "Domestic stock has no import declaration.")
        require(method in ("standard", "preference"), "Choose a valid tariff treatment.")
        proof = lot["proof_id"] if method == "preference" else None
        if method == "preference":
            require(proof and proof not in self.state["withdrawn_proofs"],
                    "A current proof that covers this lot is required.")
        previous = lot["entry"]
        require(not previous or previous["method"] != method or previous.get("correction_by"),
                "This tariff treatment is already recorded.")
        value = lot["customs_value"]
        duty = 0 if proof else (value * lot["duty_bps"] + 5000) // 10000
        vat = ((value + duty) * self.state["import_vat_bps"] + 5000) // 10000
        delta = duty - (previous["duty"] if previous else 0)
        require(self.state["cash"] >= delta, "Insufficient cash to pay the duty.")
        self.state["cash"] -= delta
        entry_id = f"ENTRY-{lot_id}"
        lot["entry"] = {
            "id": entry_id, "method": method, "proof_id": proof, "duty": duty,
            "vat": vat, "filed_at": self.now, "customs_value": value,
        }
        self.journal(
            "customs_filed", entry_id, lot_id=lot_id, cash_delta=-delta,
            method=method, duty=duty, import_vat=vat, proof_id=proof,
            correction_by=previous.get("correction_by") if previous else None,
        )
        return entry_id

    def receive_stock(self, lot_id):
        lot = self.row("lots", lot_id)
        require(not lot["received"] and self.now >= lot["available_at"],
                "The lot is already received or has not completed receiving and QC.")
        require(not lot["imported"] or (lot["entry"] and not lot["entry"].get("correction_by")),
                "A current customs entry is required before receiving imported stock.")
        lot.update(received=True, on_hand=lot["quantity"])
        self.journal("stock_received", lot_id, quantity=lot["quantity"])
        return lot_id

    def active_order(self, ident):
        order = self.row("orders", ident)
        require(order["status"] == "accepted" and self.now < order["dispatch_by"],
                "This order is not open for fulfilment.")
        return order

    def free_units(self, lot_id):
        lot = self.row("lots", lot_id)
        reserved = sum(
            order["allocation"].get(lot_id, 0)
            for order in self.state["orders"].values()
            if order["status"] == "accepted" and self.now < order["dispatch_by"]
        )
        return lot["on_hand"] - reserved

    def allocate(self, order_id, lot_id, quantity):
        order = self.active_order(order_id)
        lot = self.row("lots", lot_id)
        quantity = positive_int(quantity, "Quantity")
        require(lot["sku"] == order["sku"], "This lot does not match the contracted SKU.")
        require(not (lot["entry"] or {}).get("correction_by"),
                "This lot is subject to a customs correction.")
        require(quantity <= self.free_units(lot_id), "Insufficient free stock in this lot.")
        require(sum(order["allocation"].values()) + quantity <= order["quantity"],
                "Allocation exceeds the contracted order quantity.")
        order["allocation"][lot_id] = order["allocation"].get(lot_id, 0) + quantity
        self.journal("stock_allocated", order_id, lot_id=lot_id, quantity=quantity)
        return order_id

    def release_allocation(self, order_id):
        order = self.active_order(order_id)
        require(order["allocation"], "There are no allocated units to release.")
        self.journal("stock_allocation_released", order_id, allocation=order["allocation"])
        order["allocation"] = {}
        return order_id

    def book_pickup(self, order_id, route_id):
        order = self.active_order(order_id)
        route = self.row("routes", route_id)
        previous = self.state["routes"].get(order["route_id"])
        require(not previous or previous["cancelled"] or self.now >= previous["ends_at"],
                "This order already has an active booking.")
        require(not route["cancelled"] and route["book_from"] <= self.now < route["book_by"],
                "This pickup is unavailable or past its booking deadline.")
        require(route["pickup_at"] < order["dispatch_by"],
                "The pickup cannot meet the dispatch deadline.")
        used = sum(row["route_id"] == route_id for row in self.state["orders"].values())
        require(used < route["capacity"], "This service has no free pickup positions.")
        require(self.state["cash"] >= route["fee"], "Insufficient cash for this booking.")
        self.state["cash"] -= route["fee"]
        order["route_id"] = route_id
        self.journal("pickup_booked", order_id, route_id=route_id, cash_delta=-route["fee"],
                     **({"replaces": previous["id"]} if previous else {}))
        return order_id

    def dispatch(self, order_id):
        order = self.active_order(order_id)
        route = self.row("routes", order["route_id"])
        require(not route["cancelled"] and route["pickup_at"] <= self.now < route["ends_at"],
                "The confirmed pickup window is not open.")
        require(sum(order["allocation"].values()) == order["quantity"],
                "Allocate all contracted units before dispatch.")
        for lot_id, quantity in order["allocation"].items():
            lot = self.row("lots", lot_id)
            require(not (lot["entry"] or {}).get("correction_by"),
                    "A lot in this shipment requires a customs correction.")
            lot["on_hand"] -= quantity
        order.update(status="shipped", dispatched_at=self.now,
                     delivery_at=self.now + route["delivery_minutes"])
        self.journal("dispatched", order_id, route_id=route["id"],
                     allocation=deepcopy(order["allocation"]))
        return order_id

    def arrange_return(self, return_id):
        record = self.row("returns", return_id)
        require(record["status"] == "requested", "This return is already arranged.")
        if self.now >= record["arrival_at"]:
            record["arrival_at"] = self.now + 120
        record.update(status="arranged", responded_at=self.now)
        self.journal("return_arranged", return_id)
        return return_id

    def receive_return(self, return_id):
        record = self.row("returns", return_id)
        require(record["status"] == "arrived", "The arranged return has not arrived.")
        lot = self.row("lots", record["lot_id"])
        lot["quarantined"] += record["quantity"]
        record.update(status="received", received_at=self.now)
        self.journal("return_received", return_id, lot_id=lot["id"])
        return return_id

    def inspect_return(self, return_id):
        record = self.row("returns", return_id)
        require(record["status"] == "received", "Receive the return before inspecting it.")
        record.update(status="inspected", inspected_at=self.now, disposition="quarantine")
        self.journal("return_inspected", return_id, disposition="quarantine")
        return return_id

    def refund_return(self, return_id):
        record = self.row("returns", return_id)
        require(record["status"] == "inspected", "Inspect the return before refunding it.")
        order = self.row("orders", record["order_id"])
        amount = order["unit_price"] * record["quantity"]
        require(self.state["cash"] >= amount, "Insufficient funds to submit the refund.")
        self.state["cash"] -= amount
        record.update(status="refunded", refunded_at=self.now, refund_amount=amount)
        self.journal("refund_accepted", return_id, order_id=order["id"], cash_delta=-amount)
        return return_id

    def public_state(self):
        keys = ("minute", "cash", "products", "offers", "orders", "supply", "purchases",
                "lots", "routes", "returns", "messages", "journal", "withdrawn_proofs")
        result = {key: self.state[key] for key in keys}
        result["supply"] = {
            ident: row for ident, row in self.state["supply"].items()
            if self.now >= row["opens_at"]
        }
        result["lots"] = {
            ident: dict(lot, free_units=self.free_units(ident))
            for ident, lot in self.state["lots"].items()
        }
        result["contacts"] = {
            ident: {key: row[key] for key in ("id", "name", "mode")}
            for ident, row in self.state["contacts"].items()
        }
        return result
