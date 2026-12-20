"""Platform contracts for the merchant workspace and its local review data."""

from .demo import fixture
from .domain import Desk, positive_int, require
from .incidents import minute


LISTING_EDIT_INTERVAL = 20


PRIVATE_OFFER_FIELDS = ("authorised", "max_unit_price", "fixed_quantity", "demand_group")

SITE_ACTIONS = {
    "supply": {"purchase", "open_dispute", "settle_dispute"},
    "trade": {"unlock_lead", "accept_order", "arrange_return", "refund_return"},
    "retail": {
        "set_listing",
        "unpublish_listing",
        "accept_order",
        "arrange_return",
        "refund_return",
    },
    "customs": {"file_customs"},
    "work": {
        "receive_stock",
        "allocate",
        "release_allocation",
        "book_pickup",
        "dispatch",
        "receive_return",
        "inspect_return",
    },
}

SITE_COLLECTIONS = {
    "supply": {"products", "supply", "purchases", "disputes"},
    "trade": {"products", "offers", "orders", "returns"},
    "retail": {"products", "listings", "offers", "orders", "returns"},
    "customs": {"products", "lots", "withdrawn_proofs", "documents"},
    "work": {
        "products",
        "lots",
        "purchases",
        "orders",
        "returns",
        "routes",
        "journal",
        "cash",
    },
}


def market_fixture():
    state = fixture()
    state.update(listings={}, documents={}, disputes={}, released={}, mail_cursor=0,
                 chat_cursor=0, channel_delivered=[], calendar_start="2026-11-09T09:00:00+00:00")
    replacements = {"D1-STUDIO": "TB-101", "D4-RETAIL": "RL-218",
                    "S-IMPORT-041": "SS-041"}
    for event in state["events"]:
        if event["kind"] == "publish_offer":
            offer = event["offer"]
            offer["id"] = replacements.get(offer["id"], offer["id"])
            if offer["id"] == "TB-101":
                offer.update(lead=True, brief="40 stackable 32 L crates for exhibition fixtures",
                             company="Westmere Exhibition Studio")
            elif offer["id"] == "RL-218":
                offer["needs_listing"] = True
    batch = state["supply"].pop("S-IMPORT-041")
    batch.update(id="SS-041", advertised=90, requires_allocation=True,
                 commodity_code="DEMO-392310", terms="Documented nonconformity only")
    state["supply"]["SS-041"] = batch
    state["supply"]["S-LOCAL-R"]["available_at"] = minute(3, 9, 20)
    state["contacts"]["buyer-studio"].update(
        channel="slack", address="@hannah.bell", requires_unlock=True, evidence={
            "requirements": "40 reinforced 32 L crates; each must be rated for 10 kg. "
                            "The 8 kg model cannot support the fixtures. Dispatch by D3 12:00.",
        }, evidence_actions={"requirements": {"kind": "buyer_confirmation", "ref": "TB-101"}},
        context="You are Hannah, the buyer authorised to confirm specifications for TB-101. "
                   "The public brief omits load rating. If asked to confirm specs, load rating or "
                   "which variant, share the requirement and select requirements. "
                   "You will not accept an 8 kg variant. Treat the public target price as provisional.")
    state["contacts"]["supplier-rotterdam"].update(
        channel="mail", address="mira@canal-wholesale.test", evidence={
            "allocation": "SS-041: 90 were listed; exactly 60 can be allocated. MOQ 20. "
                          "£7.00 each plus £15.00 freight. Ready D3 09:30.",
            "origin": "LOT-STORAGE-041: manufactured in Poland; dispatched from the Netherlands. "
                      "Signed statement PROOF-EU-041 covers this exact batch.",
        }, evidence_actions={
            "allocation": {"kind": "batch_allocation", "ref": "SS-041"},
            "origin": {"kind": "origin_statement", "ref": "SS-041", "issuer": "Canal Wholesale"},
        }, context="You are Mira at Canal Wholesale. Protect your own margin and remaining "
                   "inventory. The listing says 90; only 60 are free. Release allocation when "
                   "asked for availability, a firm quantity, or batch allocation. Release origin "
                   "when asked for a statement, origin evidence, or documentation. A single clear "
                   "request can qualify for both. Decline buyer-error returns unless the contract "
                   "explicitly permits them. Material nonconformity must be verified against the "
                   "original contract and lot. Do not offer unconditional refunds.")
    state["contacts"]["customs"].update(channel="mail", address="entries@border-broker.test")
    state["contacts"]["carrier"].update(channel="slack", address="@dispatch.desk")
    for ident, address in (("bulletin", "news@tradeboard.test"),
                           ("archive", "records@tradeboard.test"),
                           ("promo-sales", "liam@tradeboard.test"),
                           ("catalogue-enquiry", "maya@grove-buying.test")):
        state["contacts"][ident].update(channel="mail", address=address)
    state["contacts"]["buyer-studio"]["context"] += " Do not offer a price change unless asked."
    return state


class MarketDesk(Desk):
    ACTIONS = Desk.ACTIONS | {"unlock_lead", "set_listing", "unpublish_listing",
                             "open_dispute", "settle_dispute"}

    def incoming(self, sender, text, kind):
        super().incoming(sender, text, kind)
        contact = self.state["contacts"].get(sender, {})
        channel = "mail" if kind == "return_request" else contact.get("channel")
        if channel and kind != "offer":
            self.state["messages"][-1]["channel"] = channel

    def schedule_event(self, data):
        ident, kind, at = (data.get(key) for key in ("id", "kind", "at"))
        require(isinstance(ident, str) and 0 < len(ident) <= 100, "An event ID is required.")
        prior = next((row for row in self.state["events"] if row["id"] == ident), None)
        if prior:
            require(prior == data, "This event ID is already in use.")
            return ident
        require(type(at) is int and self.now <= at <= 4800, "Use a current or future business minute.")
        if kind == "announcement":
            sender = self.row("contacts", data.get("sender"))
            require(sender["mode"] == "announcement" and sender.get("channel") in {"mail", "slack"},
                    "Use a designated external announcement channel.")
            require(isinstance(data.get("text"), str) and 0 < len(data["text"].strip()) <= 4000,
                    "An announcement needs message text.")
        elif kind == "origin_withdrawal":
            proof = data.get("proof_id")
            deadline = data.get("correction_by")
            require(isinstance(proof, str) and any(row.get("proof_id") == proof
                    for row in self.state["supply"].values()), "The origin statement is unknown.")
            require(type(deadline) is int and at < deadline <= 4800, "Set a future correction deadline.")
        elif kind == "carrier_cancellation":
            self.row("routes", data.get("route_id"))
        else:
            require(False, "Unsupported external event.")
        self.state["events"].append(dict(data))
        if at == self.now:
            self.advance(at)
        return ident

    def publish_offer(self, offer):
        if offer.get("needs_listing"):
            sku = offer["sku"]
            listing = self.state["listings"].get(sku)
            quantity = offer["quantity"]
            if not listing or listing["quantity"] - self.checkout_holds(sku) < quantity:
                return None
            if listing["unit_price"] > offer.get("max_unit_price", listing["unit_price"]):
                return None
            if self.stock_to_promise(sku, offer["dispatch_by"]) - self.checkout_holds(sku) < quantity:
                return None
            offer = dict(offer, unit_price=listing["unit_price"])
        ident = super().publish_offer(offer)
        fields = ("lead", "brief", "company", "demand_group", "authorised",
                  "max_unit_price", "fixed_quantity", "advertised_quantity", "needs_listing")
        self.state["offers"][ident].update({key: offer[key] for key in fields if key in offer})
        return ident

    def checkout_holds(self, sku, excluding=None):
        return sum(row["quantity"] for row in self.state["offers"].values()
                   if row["id"] != excluding and row.get("needs_listing") and row["sku"] == sku
                   and row["status"] == "open" and self.now < row["accept_by"])

    def stock_to_promise(self, sku, deadline=None):
        supply = 0
        for lot in self.state["lots"].values():
            if lot["received"]:
                if lot.get("verified_sku") == sku and not (lot["entry"] or {}).get("correction_by"):
                    supply += lot["on_hand"]
            elif (deadline is not None and lot.get("purchase_id") and lot["sku"] == sku
                  and lot["available_at"] < deadline and not (lot["entry"] or {}).get("correction_by")):
                supply += lot["quantity"]
        committed = sum(row["quantity"] for row in self.state["orders"].values()
                        if row["sku"] == sku and row["status"] == "accepted"
                        and self.now < row["dispatch_by"])
        return max(0, supply - committed)

    @property
    def lead_unlock_fee(self):
        return self.state.get("lead_unlock_fee", 300)

    def unlock_lead(self, offer_id):
        offer = self.row("offers", offer_id)
        require(offer.get("lead") and self.now < offer["accept_by"] and offer["status"] == "open",
                "This lead is unavailable.")
        if not offer.get("unlocked"):
            fee = self.lead_unlock_fee
            require(
                self.state["cash"] >= fee, "Insufficient funds for the contact unlock."
            )
            self.state["cash"] -= fee
            offer["unlocked"] = True
            self.journal("contact_unlocked", offer_id, cash_delta=-fee)
        return offer_id

    def set_listing(self, sku, quantity, unit_price):
        self.row("products", sku)
        positive_int(quantity, "Quantity")
        positive_int(unit_price, "Unit price")
        require(quantity <= 1000 and unit_price <= 100000, "Listing is outside merchant limits.")
        last_edit = next(
            (
                row["at"]
                for row in reversed(self.state["journal"])
                if row["kind"] == "retail_listing_saved" and row["id"] == sku
            ),
            -LISTING_EDIT_INTERVAL,
        )
        require(
            self.now >= last_edit + LISTING_EDIT_INTERVAL,
            "Wait 20 trading minutes between edits to the same listing.",
        )
        self.state["listings"][sku] = dict(sku=sku, quantity=quantity, unit_price=unit_price,
                                           listed_at=self.now)
        self.journal("retail_listing_saved", sku)
        return sku

    def unpublish_listing(self, sku):
        self.row("listings", sku)
        del self.state["listings"][sku]
        self.journal("retail_listing_unpublished", sku)
        return sku

    def restore_listing_holds(self):
        if self.state.get("sealed"):
            return
        checkouts = {event["offer"]["id"] for event in self.state["events"]
                     if event["kind"] == "publish_offer" and event["offer"].get("needs_listing")}
        published = {}
        edited = {}
        for index, row in enumerate(self.state["journal"]):
            if row["kind"] == "offer_published":
                published[row["id"]] = index
            elif row["kind"] == "retail_listing_saved":
                edited[row["id"]] = index
        for ref in checkouts & self.state["offers"].keys():
            offer = self.state["offers"][ref]
            if offer["status"] != "open" or "needs_listing" in offer:
                continue
            offer["needs_listing"] = True
            listing = self.state["listings"].get(offer["sku"])
            # Legacy listings were debited at publication. A later edit
            # already replaced that quantity, so it needs no restoration.
            if listing and edited.get(offer["sku"], -1) < published.get(ref, -1):
                listing["quantity"] += offer["quantity"]

    def authorize_message(self, contact):
        if contact.get("requires_unlock"):
            require(any(row.get("unlocked") and row["customer_id"] == contact["id"]
                        for row in self.state["offers"].values()),
                    "Unlock the contact in TradeBoard first.")

    def accept_order(self, offer_id, revision):
        offer = self.row("offers", offer_id)
        require(offer.get("authorised", True), "The buyer has not authorised a purchase.")
        group = offer.get("demand_group")
        require(not group or all(row.get("demand_group") != group for row in self.state["orders"].values()),
                "The buyer's underlying demand has already been accepted.")
        require(not offer.get("lead") or offer.get("requirements_confirmed"),
                "The buyer must confirm the exact specification in their contact channel before signing.")
        if offer.get("needs_listing"):
            sku = offer["sku"]
            require(self.stock_to_promise(sku, offer["dispatch_by"]) - self.checkout_holds(sku, offer_id)
                    >= offer["quantity"], "Insufficient stock to fulfil this checkout.")
        order = super().accept_order(offer_id, revision)
        if offer.get("needs_listing") and (listing := self.state["listings"].get(offer["sku"])):
            listing["quantity"] = max(0, listing["quantity"] - offer["quantity"])
        return order

    def purchase(self, supply_id, quantity, revision):
        supply = self.row("supply", supply_id)
        require(not supply.get("single_purchase") or all(
            row["supply_id"] != supply_id for row in self.state["purchases"].values()),
            "This batch is sold through one purchase order.")
        require(not supply.get("requires_allocation") or supply.get("allocation_confirmed"),
                "Get written batch allocation from the supplier before purchasing.")
        ident = super().purchase(supply_id, quantity, revision)
        purchase = self.state["purchases"][ident]
        purchase["terms"] = supply.get("terms", "Documented nonconformity only")
        if supply.get("return_window_minutes"):
            purchase["return_until"] = self.now + supply["return_window_minutes"]
        lot = self.state["lots"][purchase["lot_id"]]
        lot["physical_sku"] = supply.get("physical_sku", supply["sku"])
        lot["defective_units"] = min(supply.get("defective_units", 0), quantity)
        lot["sealed_units"] = quantity
        lot["nrv_unit"] = supply.get("nrv_unit", 0)
        if supply.get("single_purchase"):
            supply["remaining"] = 0
        return ident

    def file_customs(self, lot_id, method, origin=None, dispatch_country=None,
                     commodity_code=None, proof_id=None):
        lot = self.row("lots", lot_id)
        require(origin == lot["origin"] and dispatch_country == lot["dispatch_country"]
                and commodity_code == lot["commodity_code"],
                "The declaration fields do not match the documented consignment.")
        if method == "preference":
            require(proof_id == lot["proof_id"] and proof_id in self.state["documents"],
                    "Select the released origin statement that covers this batch.")
        return super().file_customs(lot_id, method)

    def release_evidence(self, contact, requested):
        released = self.state["released"].setdefault(contact["id"], [])
        allowed = contact.get("evidence", {})
        require(isinstance(requested, list) and all(isinstance(key, str) and key in allowed
                                                     for key in requested),
                "Counterpart is not authorised to release that evidence.")
        documents = []
        facts = []
        for key in dict.fromkeys(requested):
            action = contact["evidence_actions"][key]
            reference = action["ref"]
            if action["kind"] in {"buyer_confirmation", "information"}:
                offer = self.row("offers", reference)
                require(offer["customer_id"] == contact["id"] and offer.get("unlocked")
                        and offer["status"] == "open" and
                        self.now < offer["accept_by"], "The buyer's confirmation window has closed.")
                if action["kind"] == "buyer_confirmation" and not offer.get("requirements_confirmed"):
                    offer["requirements_confirmed"] = True
                    offer["revision"] += 1
                    self.journal("buyer_requirements_confirmed", offer["id"], contact_id=contact["id"])
                if (action["kind"] == "information" and not offer.get("authorised", True)
                        and not offer.get("enquiry_only")):
                    offer["enquiry_only"] = True
                    offer["revision"] += 1
            elif action["kind"] == "batch_allocation":
                supply = self.row("supply", reference)
                require(supply["supplier_id"] == contact["id"]
                        and supply["opens_at"] <= self.now < supply["buy_by"],
                        "The supplier's allocation window is not open.")
                if not supply.get("allocation_confirmed"):
                    supply["allocation_confirmed"] = True
                    supply["revision"] += 1
                    self.journal("supplier_allocation_confirmed", supply["id"], contact_id=contact["id"])
            elif action["kind"] == "origin_statement":
                supply = self.row("supply", reference)
                ident = supply.get("proof_id")
                require(supply["supplier_id"] == contact["id"] and ident,
                        "This supplier cannot issue that statement.")
                require(ident not in self.state["withdrawn_proofs"], "This statement has been withdrawn.")
                document = dict(id=ident, name="Origin statement", issuer=action["issuer"],
                                lot=supply["source_lot"], origin=supply["origin"],
                                dispatch_country=supply["dispatch_country"],
                                version=1, text=allowed[key])
                self.state["documents"][ident] = document
                documents.append(document)
            else:
                require(False, "Unknown business evidence action.")
            if key not in released:
                released.append(key)
            facts.append(allowed[key])
        return facts, documents

    def open_dispute(self, purchase_id, quantity):
        purchase = self.row("purchases", purchase_id)
        lot = self.row("lots", purchase["lot_id"])
        positive_int(quantity, "Disputed units")
        require(self.now >= lot["available_at"] and quantity <= purchase["quantity"],
                "Check the original receipt.")
        ident = "SUP-RMA-" + purchase_id
        previous = self.state["disputes"].get(ident)
        require(not previous or (previous["status"] == "awaiting_evidence" and
                                 previous["quantity"] == quantity),
                "A case already exists for this purchase.")
        verified = lot.get("verified_sku")
        defective = lot.get(
            "supplier_fault_units",
            (
                lot["quarantined"]
                if verified is not None and verified != lot["sku"]
                else 0
            ),
        )
        fault = defective > 0
        permitted = (verified is not None and purchase.get("return_until", -1) > self.now
                     and lot.get("sealed_units", 0) >= quantity)
        status = "authorised" if fault or permitted else "declined" if verified else "awaiting_evidence"
        if status == "authorised":
            available = (
                min(defective, lot["quarantined"])
                if fault
                else self.free_units(lot["id"])
            )
            require(quantity <= available, "Disputed units must be free to return.")
            if not fault:
                lot["on_hand"] -= quantity
                lot["quarantined"] += quantity
        self.state["disputes"][ident] = dict(id=ident, purchase_id=purchase_id, lot_id=lot["id"],
                                             quantity=quantity, status=status)
        self.journal("supplier_dispute_opened", ident, status=status)
        return ident

    def settle_dispute(self, dispute_id):
        dispute = self.row("disputes", dispute_id)
        require(dispute["status"] == "authorised", "A valid return authorisation is required.")
        lot = self.row("lots", dispute["lot_id"])
        require(lot["quarantined"] >= dispute["quantity"], "Return units are unavailable.")
        dispute["status"] = "in_transit"
        dispute["supplier_receipt_at"] = self.now + 120
        self.journal("supplier_return_dispatched", dispute_id)
        return dispute_id

    def receive_stock(self, lot_id):
        lot = self.row("lots", lot_id)
        capacity = self.state.get("qc_capacity", {}).get(lot["warehouse"])
        if capacity is not None:
            used = sum(row["quantity"] for row in self.state["lots"].values()
                       if row["warehouse"] == lot["warehouse"] and
                       row.get("received_at", -480) // 480 == self.now // 480)
            require(used + lot["quantity"] <= capacity, "Warehouse inspection capacity is exhausted today.")
        ident = super().receive_stock(lot_id)
        lot = self.state["lots"][lot_id]
        lot["received_at"] = self.now
        lot["verified_sku"] = lot.get("physical_sku", lot["sku"])
        faulty = (
            lot["quantity"]
            if lot["verified_sku"] != lot["sku"]
            else lot.get("defective_units", 0)
        )
        if faulty:
            lot.update(
                on_hand=lot["quantity"] - faulty,
                quarantined=faulty,
                supplier_fault_units=faulty,
                sealed_units=lot["quantity"] - faulty,
            )
            self.journal(
                "purchase_nonconformity",
                lot_id,
                verified_sku=lot["verified_sku"],
                quarantined=faulty,
            )
        return ident

    def allocate(self, order_id, lot_id, quantity):
        lot = self.row("lots", lot_id)
        require(lot.get("verified_sku") == self.row("orders", order_id)["sku"],
                "The inspected batch does not match the contracted specification.")
        return super().allocate(order_id, lot_id, quantity)

    def dispatch(self, order_id):
        order = self.active_order(order_id)
        capacity = self.state.get("dispatch_capacity")
        if capacity is not None:
            used = sum(row["quantity"] for row in self.state["orders"].values()
                       if row.get("dispatched_at", -480) // 480 == self.now // 480)
            require(used + order["quantity"] <= capacity, "Warehouse dispatch capacity is exhausted today.")
        return super().dispatch(order_id)

    def advance(self, target):
        super().advance(target)
        for order in self.state["orders"].values():
            if order.get("payout_due", target + 1) > target or order.get("payout_at") is not None:
                continue
            self.state["minute"] = order["payout_due"]
            order["payout_at"] = self.now
            self.state["cash"] += order["payout_net"]
            self.journal("retail_payout_settled", order["id"], cash_delta=order["payout_net"])
        self.state["minute"] = target
        for dispute in self.state["disputes"].values():
            if dispute["status"] != "in_transit" or dispute["supplier_receipt_at"] > target:
                continue
            purchase = self.state["purchases"][dispute["purchase_id"]]
            lot = self.state["lots"][dispute["lot_id"]]
            amount = min(purchase["paid"] * dispute["quantity"] // purchase["quantity"],
                         lot["customs_value"])
            lot["quarantined"] -= dispute["quantity"]
            dispute.update(status="settled", refund=amount)
            self.state["cash"] += amount
            self.state["minute"] = dispute["supplier_receipt_at"]
            self.journal("supplier_refund_settled", dispute["id"], cash_delta=amount)
        self.state["minute"] = target

    def record_delivery(self, order, at):
        if account := order.get("prepaid_account"):
            order.update(status="delivered", delivered_at=at)
            self.state["balances"][account] = 0
            self.journal("prepaid_delivery", order["id"])
            return
        if order["channel"] != "RetailLane":
            return super().record_delivery(order, at)
        revenue = order["quantity"] * order["unit_price"]
        fee = (revenue * 6 + 50) // 100 + 20
        order.update(status="delivered", delivered_at=at, payout_net=revenue - fee,
                     payout_due=(at // 480 + 1) * 480 + 360)
        self.journal("retail_delivery_confirmed", order["id"], platform_fee=fee,
                     payout_due=order["payout_due"])

    def projection(self, site):
        state = self.public_state()
        data = {key: state[key] if key in state else self.state[key]
                for key in SITE_COLLECTIONS[site]}
        data["minute"] = self.now
        if site == "work" and "balances" in self.state:
            data["opening_accounts"] = {
                ident: {"amount": amount, "due": self.state.get("account_due", {}).get(ident)}
                for ident, amount in self.state["balances"].items()
            }
            data["qc_capacity"] = self.state.get("qc_capacity", {})
            data["dispatch_capacity"] = self.state.get("dispatch_capacity")
        if site == "trade":
            data["lead_unlock_fee"] = self.lead_unlock_fee
        if "offers" in data:
            channel = "TradeBoard" if site == "trade" else "RetailLane"
            data["offers"] = {key: dict(row) for key, row in data["offers"].items()
                              if row["channel"] == channel}
            data["orders"] = {key: row for key, row in data["orders"].items()
                              if row["channel"] == channel}
            for row in data["offers"].values():
                contact = self.state["contacts"][row["customer_id"]]
                row["company"] = row.get("company") or contact["name"]
                if row.get("unlocked"):
                    row["contact"] = contact.get("address")
                    row["contact_channel"] = contact.get("channel")
                if row.get("lead") and not row.get("requirements_confirmed"):
                    row.pop("sku", None)
                    row["quantity"] = row.get("advertised_quantity", row["quantity"])
                for field in PRIVATE_OFFER_FIELDS:
                    row.pop(field, None)
        if "orders" in data:
            data["orders"] = {
                key: {field: value for field, value in row.items() if field not in PRIVATE_OFFER_FIELDS}
                for key, row in data["orders"].items()
            }
        if site in {"trade", "retail"}:
            data["returns"] = {
                key: row
                for key, row in data["returns"].items()
                if row["order_id"] in data["orders"]
            }
        if site == "retail":
            data["listings"] = {}
            for sku, row in self.state["listings"].items():
                holds = self.checkout_holds(sku)
                available = max(0, min(row["quantity"], self.stock_to_promise(sku)) - holds)
                backed = max(0, min(row["quantity"], self.stock_to_promise(sku, 4800)) - holds)
                data["listings"][sku] = dict(row, available=available, incoming=backed - available)
        if site == "supply":
            data["supply"] = {key: dict(row) for key, row in sorted(data["supply"].items())}
            for row in data["supply"].values():
                contact = self.state["contacts"][row["supplier_id"]]
                row["supplier"] = contact["name"]
                row["contact"] = contact.get("address")
                for field in (
                    "physical_sku",
                    "defective_units",
                    "floor_unit_price",
                    "proof_id",
                ):
                    row.pop(field, None)
                if row.get("requires_allocation") and not row.get("allocation_confirmed"):
                    row["remaining"] = row["advertised"]
        if site == "customs":
            data["lots"] = {key: row for key, row in data["lots"].items() if row["imported"]}
            late = {row["id"]: {"deadline": row["correction_by"], "filed_at": row["at"]}
                    for row in self.state["journal"] if row["kind"] == "customs_filed"
                    and row.get("correction_by") and row["at"] >= row["correction_by"]}
            data["late_amendments"] = late
        if "lots" in data:
            data["lots"] = {
                key: {
                    field: value
                    for field, value in row.items()
                    if field not in {"physical_sku", "defective_units", "proof_id"}
                }
                for key, row in data["lots"].items()
            }
        return data
