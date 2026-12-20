"""Verify Fieldroom's transaction and counterpart behavior with its own fixture."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from . import personas
from .domain import Rejected
from .incidents import minute
from .market import MarketDesk, market_fixture
from .store import Store


class MarketWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.desk = MarketDesk(market_fixture())
        self.desk.advance(0)

    def store(self, **options):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = Store(Path(folder.name) / "desk.json", self.desk.state,
                      desk_type=MarketDesk, preview=True, **options)
        self.addCleanup(store.workers.shutdown)
        return store

    def test_counterpart_uses_the_companion_runtime_and_rejects_remote_endpoints(self):
        contact = self.desk.state["contacts"]["buyer-studio"]
        wire = BytesIO(json.dumps({
            "choices": [{"finish_reason": "stop", "message": {"content": '{"text":"Reply"}'}}]
        }).encode())
        with patch.dict("os.environ", {
            "OSWORLD_NPC_ENDPOINT": "http://127.0.0.1:18999",
            "OSWORLD_NPC_TOKEN": "scoped-test-token",
        }), patch.object(personas.urllib.request, "build_opener") as opener:
            send = opener.return_value.open
            send.return_value = wire
            self.assertEqual(personas.reply(contact, [], []), {"text": "Reply"})
            send.assert_called_once()
            self.assertGreater(send.call_args.kwargs["timeout"], 3 * 120 + 6)
            request = send.call_args.args[0]
            self.assertEqual(request.full_url, "http://127.0.0.1:18999/v1/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer scoped-test-token")
            body = json.loads(request.data)
            self.assertEqual(body["actor_id"], contact["id"])
            self.assertNotIn("model", body)
        with patch.dict("os.environ", {
            "OSWORLD_NPC_ENDPOINT": "https://provider.example",
            "OSWORLD_NPC_TOKEN": "scoped-test-token",
        }), self.assertRaisesRegex(RuntimeError, "loopback"):
            personas.reply(contact, [], [])

    def test_timeout_does_not_start_a_second_runtime_turn(self):
        contact = self.desk.state["contacts"]["buyer-studio"]
        with patch.dict("os.environ", {
            "OSWORLD_NPC_ENDPOINT": "http://127.0.0.1:18999",
            "OSWORLD_NPC_TOKEN": "scoped-test-token",
        }), patch.object(personas.urllib.request, "build_opener") as opener:
            send = opener.return_value.open
            send.side_effect = TimeoutError("Runtime exceeded its budget")
            with self.assertRaises(TimeoutError):
                personas.reply(contact, [], [])
            send.assert_called_once()

    def buy_crates(self, quantity):
        desk = self.desk
        desk.advance(minute(2, 9))
        purchase = desk.purchase("S-LOCAL-R", quantity, 1)
        return desk.state["purchases"][purchase]["lot_id"]

    def test_expired_pickup_can_be_replaced_without_releasing_stock_or_refunding_fee(self):
        desk = self.desk
        buyer = desk.state["contacts"]["buyer-studio"]
        desk.unlock_lead("TB-101")
        desk.release_evidence(buyer, ["requirements"])
        order = desk.accept_order("TB-101", 2)
        lot = self.buy_crates(40)
        route = desk.state["routes"]["ROAD-D3-AM"]
        late = "ROAD-D3-MID"
        desk.state["routes"][late] = dict(route, id=late, pickup_at=1115,
                                         book_by=1114, ends_at=1130)
        cash = desk.state["cash"]
        desk.book_pickup(order, route["id"])
        with self.assertRaisesRegex(Rejected, "active booking"):
            desk.book_pickup(order, late)
        desk.advance(minute(3, 9, 20))
        desk.receive_stock(lot)
        desk.allocate(order, lot, 40)
        desk.advance(route["ends_at"])
        desk.book_pickup(order, late)
        self.assertEqual(desk.state["journal"][-1]["replaces"], route["id"])
        self.assertEqual(desk.state["cash"], cash - 2 * route["fee"])
        self.assertEqual(desk.state["orders"][order]["allocation"], {lot: 40})
        desk.advance(1115)
        desk.dispatch(order)

    def test_retail_requires_stock_or_a_placed_purchase(self):
        desk = self.desk
        empty = MarketDesk(deepcopy(desk.state))
        empty.set_listing("STO-01-R", 1000, 1100)
        empty.advance(minute(4, 9))
        self.assertNotIn("RL-218", empty.projection("retail")["offers"])
        self.buy_crates(20)
        desk.set_listing("STO-01-R", 20, 1100)
        self.assertEqual(desk.projection("retail")["listings"]["STO-01-R"]["incoming"], 20)
        desk.advance(minute(4, 9))
        self.assertNotIn(
            "stock_available", desk.projection("retail")["offers"]["RL-218"]
        )
        self.assertEqual(desk.accept_order("RL-218", 1), "SO-RL-218")

    def test_listing_cooldown_survives_unpublish_and_keeps_other_skus_editable(self):
        desk = self.desk
        desk.set_listing("STO-01-R", 20, 1100)
        desk.unpublish_listing("STO-01-R")
        with self.assertRaisesRegex(Rejected, "Wait 20 trading minutes"):
            desk.set_listing("STO-01-R", 20, 1050)
        desk.set_listing("STO-01-S", 20, 950)
        desk.advance(19)
        with self.assertRaisesRegex(Rejected, "Wait 20 trading minutes"):
            desk.set_listing("STO-01-R", 20, 1050)
        desk.advance(20)
        desk.set_listing("STO-01-R", 20, 1050)

    def test_configured_lead_fee_is_visible_and_charged_once(self):
        desk = self.desk
        desk.state.update(lead_unlock_fee=1350, cash=1349)
        self.assertEqual(desk.projection("trade")["lead_unlock_fee"], 1350)
        with self.assertRaisesRegex(Rejected, "Insufficient funds"):
            desk.unlock_lead("TB-101")
        self.assertEqual(desk.state["cash"], 1349)

        desk.state["cash"] = 1350
        desk.unlock_lead("TB-101")
        desk.unlock_lead("TB-101")
        self.assertEqual(desk.state["cash"], 0)
        charges = [
            row["cash_delta"]
            for row in desk.state["journal"]
            if row["kind"] == "contact_unlocked"
        ]
        self.assertEqual(charges, [-1350])

    def test_partial_defects_are_hidden_until_receiving_then_only_faulty_units_can_be_returned(
        self,
    ):
        desk = self.desk
        quote = desk.state["supply"]["S-LOCAL-R"]
        quote.update(defective_units=4, floor_unit_price=quote["unit_cost"] - 100)
        desk.advance(minute(2, 9))
        contact = desk.state["contacts"][quote["supplier_id"]]
        self.assertNotIn(
            "defective_units", desk.projection("supply")["supply"][quote["id"]]
        )
        self.assertNotIn("defective_units", personas.open_records_for(desk, contact)[0])
        personas.apply_proposal(
            desk,
            contact,
            dict(
                reference=quote["id"],
                quantity=20,
                unit_price=quote["floor_unit_price"],
            ),
        )
        lot_id = self.buy_crates_at_current_revision(quote, 20)
        self.assertNotIn("defective_units", desk.projection("work")["lots"][lot_id])
        desk.advance(desk.state["lots"][lot_id]["available_at"])
        desk.receive_stock(lot_id)
        lot = desk.projection("work")["lots"][lot_id]
        self.assertEqual(lot["verified_sku"], lot["sku"])
        self.assertEqual((lot["on_hand"], lot["quarantined"]), (16, 4))
        with self.assertRaisesRegex(Rejected, "must be free"):
            desk.open_dispute(lot["purchase_id"], 5)
        case_id = desk.open_dispute(lot["purchase_id"], 4)
        desk.settle_dispute(case_id)
        desk.advance(desk.now + 120)
        case = desk.state["disputes"][case_id]
        self.assertEqual(case["refund"], 4 * quote["unit_cost"])
        self.assertEqual(desk.projection("work")["lots"][lot_id]["on_hand"], 16)

    def buy_crates_at_current_revision(self, quote, quantity):
        purchase = self.desk.purchase(quote["id"], quantity, quote["revision"])
        return self.desk.state["purchases"][purchase]["lot_id"]

    def test_expiry_restores_availability_and_unpublish_keeps_open_checkout(self):
        lot = self.buy_crates(20)
        desk = self.desk
        desk.advance(minute(3, 9, 20))
        desk.receive_stock(lot)
        event = next(row for row in desk.state["events"] if row.get("offer", {}).get("id") == "RL-218")
        event["offer"]["max_unit_price"] = 1250
        desk.set_listing("STO-01-R", 20, 1100)
        desk.advance(minute(4, 9))
        self.assertEqual(desk.projection("retail")["listings"]["STO-01-R"]["available"], 0)
        expired = MarketDesk(deepcopy(desk.state))
        expired.advance(event["offer"]["accept_by"])
        self.assertEqual(expired.projection("retail")["listings"]["STO-01-R"]["available"], 20)
        desk.unpublish_listing("STO-01-R")
        self.assertNotIn("STO-01-R", desk.projection("retail")["listings"])
        order = desk.accept_order("RL-218", 1)
        for site in ("work", "retail"):
            self.assertNotIn("max_unit_price", desk.projection(site)["orders"][order])

    def test_reopening_legacy_listing_restores_held_quantity_once(self):
        lot = self.buy_crates(20)
        desk = self.desk
        desk.advance(minute(3, 9, 20))
        desk.receive_stock(lot)
        desk.set_listing("STO-01-R", 20, 1100)
        desk.advance(minute(4, 16))
        desk.state["offers"]["RL-218"].pop("needs_listing")
        desk.state["listings"]["STO-01-R"]["quantity"] = 0
        store = self.store()
        for _ in range(2):
            reopened = Store(store.path, {}, desk_type=MarketDesk, preview=True)
            try:
                self.assertEqual(reopened.public("retail")["listings"]["STO-01-R"]["available"], 20)
            finally:
                reopened.workers.shutdown()

    def test_counterpart_evidence_excludes_unreleased_and_locked_records(self):
        desk = self.desk
        buyer = desk.state["contacts"]["buyer-studio"]
        buyer["evidence"]["future"] = "A future order."
        buyer["evidence_actions"]["future"] = dict(kind="buyer_confirmation", ref="FUTURE")
        self.assertFalse(personas.records_for(desk, buyer))
        desk.unlock_lead("TB-101")
        records = personas.records_for(desk, buyer)
        scoped = personas.scoped_contact(desk, buyer, records)
        self.assertEqual(list(scoped["evidence"]), ["requirements"])
        with self.assertRaisesRegex(Rejected, "not authorised"):
            desk.release_evidence(scoped, ["future"])

    def accepted_buyer_order(self):
        desk = self.desk
        buyer = desk.state["contacts"]["buyer-studio"]
        desk.unlock_lead("TB-101")
        desk.release_evidence(buyer, ["requirements"])
        return buyer, desk.accept_order("TB-101", 2)

    def test_buyer_remembers_committed_terms_after_the_offer_expires(self):
        buyer, order_id = self.accepted_buyer_order()
        desk = self.desk
        desk.advance(desk.state["offers"]["TB-101"]["accept_by"])
        records = personas.records_for(desk, buyer)
        contract = next(row for row in records if row["id"] == order_id)
        self.assertEqual(contract["record_type"], "sales_order")
        self.assertEqual(contract["quantity"], 40)
        self.assertEqual(contract["sku"], "STO-01-R")
        self.assertEqual(contract["product"]["load_kg"], 10)
        self.assertEqual(contract["dispatch_deadline"], "D3 12:00")
        self.assertTrue(contract["authorised"])
        self.assertEqual(contract["status"], "accepted")
        self.assertNotIn("allocation", contract)
        self.assertFalse(personas.open_records_for(desk, buyer))
        self.assertFalse(personas.scoped_contact(desk, buyer, records)["evidence"])

    def test_remembering_a_contract_does_not_authorise_renegotiation(self):
        buyer, order_id = self.accepted_buyer_order()
        before = deepcopy(self.desk.state)
        for reference in (order_id, "TB-101"):
            with self.assertRaisesRegex(Rejected, "cannot change"):
                personas.apply_proposal(self.desk, buyer,
                                        dict(reference=reference, quantity=20, unit_price=1000))
        self.assertEqual(self.desk.state, before)

    def test_current_open_offer_remains_negotiable(self):
        desk = self.desk
        buyer = desk.state["contacts"]["buyer-studio"]
        desk.unlock_lead("TB-101")
        quote = desk.state["offers"]["TB-101"]
        revision = quote["revision"]
        personas.apply_proposal(desk, buyer, dict(reference=quote["id"],
                                                 quantity=quote["quantity"],
                                                 unit_price=quote["unit_price"]))
        self.assertEqual(quote["revision"], revision + 1)
        self.assertEqual(quote["status"], "open")

    def test_buyer_contract_context_excludes_other_buyers_and_future_orders(self):
        buyer, order_id = self.accepted_buyer_order()
        orders = self.desk.state["orders"]
        orders["SO-OTHER"] = dict(orders[order_id], id="SO-OTHER", customer_id="buyer-school")
        orders["SO-FUTURE"] = dict(orders[order_id], id="SO-FUTURE",
                                   accepted_at=self.desk.now + 1)
        records = personas.records_for(self.desk, buyer)
        self.assertEqual([row["id"] for row in records], [order_id])
        self.assertFalse(personas.scoped_contact(self.desk, buyer, records)["evidence"])

    def test_first_post_contract_message_receives_the_actual_committed_terms(self):
        buyer, order_id = self.accepted_buyer_order()
        seen = []
        captured = Event()

        def model(contact, history, records):
            seen.append((contact, history, records))
            captured.set()
            return {"text": "Your accepted contract remains on our order book."}

        store = self.store(model=model)
        store.command(dict(action="message", request_id="post-contract-follow-up",
                           data=dict(contact_id=buyer["id"], channel="slack",
                                     text="Please confirm our accepted order and its quantity.")))
        self.assertTrue(captured.wait(2))
        contact, history, records = seen[0]
        self.assertEqual(contact["id"], buyer["id"])
        self.assertFalse(contact["evidence"])
        self.assertIn("accepted order", history[-1]["text"])
        self.assertEqual(records[0]["id"], order_id)
        self.assertEqual(records[0]["quantity"], 40)
        self.assertTrue(records[0]["authorised"])

    def test_pending_counterpart_does_not_block_a_different_contact(self):
        desk = self.desk
        desk.unlock_lead("TB-101")
        desk.state["contacts"]["buyer-school"]["channel"] = "slack"
        finish = Event()
        second_started = Event()

        def model(contact, *_):
            if contact["id"] == "buyer-school":
                second_started.set()
            finish.wait(5)
            return {"text": "Acknowledged."}

        store = self.store(model=model)
        try:
            for index, buyer in enumerate(("buyer-studio", "buyer-studio", "buyer-school")):
                store.command(dict(action="message", request_id=f"message-{index}",
                                   data=dict(contact_id=buyer, channel="slack", text="Please check.")))
            self.assertTrue(second_started.wait(2))
            self.assertEqual([row["status"] for row in store.state["messages"]
                              if row["direction"] == "outgoing"], ["pending", "queued", "pending"])
            finish.set()
            deadline = monotonic() + 3
            while any(row.get("status") in {"pending", "queued"} for row in store.state["messages"]):
                self.assertLess(monotonic(), deadline)
                sleep(.01)
        finally:
            finish.set()

    def test_seal_drains_pending_and_queued_turns_without_changing_the_offer(self):
        self.desk.unlock_lead("TB-101")
        offer = self.desk.state["offers"]["TB-101"]
        finishing = Event()
        closing = Event()
        seen = []

        def model(_, history, __):
            seen.append(history[-1]["text"])
            if not finishing.wait(5):
                raise TimeoutError
            return {"text": "Agreed.", "proposal": {
                "reference": offer["id"], "quantity": offer["quantity"],
                "unit_price": offer["unit_price"],
            }}

        store = self.store(model=model)
        original_wait = store.npc_changed.wait_for

        def wait_for_turns(predicate, timeout):
            closing.set()
            return original_wait(predicate, timeout)

        def send(text):
            store.command(dict(action="message", request_id=text,
                               data=dict(contact_id="buyer-studio", channel="slack", text=text)))

        send("Initial question")
        send("Follow-up question")
        with patch.object(store.npc_changed, "wait_for", side_effect=wait_for_turns):
            with ThreadPoolExecutor(max_workers=1) as controller:
                seal = controller.submit(store.operator, "seal", {"settle_to_close": True})
                try:
                    self.assertTrue(closing.wait(2))
                    self.assertEqual(store.public("work")["operating_status"], "closed")
                    with self.assertRaisesRegex(Rejected, "operating window is closed"):
                        send("New question after close")
                    self.assertFalse(seal.done())
                finally:
                    finishing.set()
                ledger = seal.result(timeout=3)
        self.assertEqual(seen, ["Initial question", "Follow-up question"])
        self.assertEqual(
            [(row["status"], row.get("provider_error")) for row in ledger["messages"]
             if row["direction"] == "outgoing"],
            [("closed", None), ("closed", None)],
        )
        self.assertEqual(ledger["offers"][offer["id"]]["revision"], offer["revision"])
        self.assertEqual(ledger["operating_minute_at_seal"], 0)
        self.assertEqual(ledger["minute"], 4800)
        self.assertEqual(store.operator("seal", {"settle_to_close": True}), ledger)

    def test_seal_reports_drain_timeout_and_rejects_late_writes(self):
        self.desk.unlock_lead("TB-101")
        finishing = Event()

        def model(*_):
            finishing.wait(5)
            return {"text": "Arrived after the drain deadline."}

        store = self.store(model=model)
        for index in range(2):
            store.command(dict(action="message", request_id=str(index),
                               data=dict(contact_id="buyer-studio", channel="slack",
                                         text="Please check.")))
        try:
            with patch("fieldroom_trade_web.store.NPC_DRAIN_SECONDS", 0):
                ledger = store.operator("seal", {"settle_to_close": True})
        finally:
            finishing.set()
        store.workers.shutdown()
        self.assertEqual(
            [(row["status"], row.get("provider_error")) for row in ledger["messages"]
             if row["direction"] == "outgoing"],
            [("unavailable", "DrainTimeout"), ("unavailable", "DrainTimeout")],
        )
        store.channel_checkpoint("mail_cursor", 100)
        self.assertEqual(store.operator("export", {}), ledger)
