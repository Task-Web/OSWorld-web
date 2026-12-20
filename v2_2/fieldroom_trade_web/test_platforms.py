"""Test platform ownership and transaction-dependent outcomes."""

import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .domain import Rejected
from .incidents import minute
from .market import MarketDesk, market_fixture
from .platforms import native_handler, platform_handler, serve
from .sessions import Manager, handler
from .store import Store


class PlatformTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(Path(directory.name) / "desk.json", market_fixture(), preview=True,
                           desk_type=MarketDesk)
        self.addCleanup(self.store.workers.shutdown)
        self.store.tick()

    def http(self, site, path, data=None, authorised=False):
        server = serve(0, platform_handler(self.store, site, {}, "operator"))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        headers = {"Content-Type": "application/json"}
        if authorised:
            headers["Authorization"] = "Bearer operator"
        request = Request(f"http://127.0.0.1:{server.server_port}" + path,
                          data=json.dumps(data).encode() if data is not None else None,
                          headers=headers)
        with urlopen(request, timeout=3) as response:
            return json.load(response)

    def test_catalogue_art_is_served_as_webp_without_a_system_mime_database(self):
        server = serve(0, platform_handler(self.store, "retail", {}, "operator"))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with patch("fieldroom_trade_web.platforms.mimetypes.guess_type", return_value=(None, None)):
            for image in ("catalogue-studio", "retail-collection"):
                url = f"http://127.0.0.1:{server.server_port}/media/{image}.webp"
                with self.subTest(image=image), urlopen(url, timeout=3) as response:
                    self.assertEqual(response.headers["Content-Type"], "image/webp")
                    self.assertEqual(response.read(4), b"RIFF")

    def test_each_site_only_writes_its_own_records(self):
        lead = self.http("trade", "/api/state")["offers"]["TB-101"]
        self.assertNotIn("sku", lead)
        self.assertNotIn("contact", lead)
        action = dict(action="unlock_lead", request_id="unlock", data={"offer_id": "TB-101"})
        with self.assertRaises(HTTPError) as rejected:
            self.http("work", "/api/actions", action)
        self.assertEqual(rejected.exception.code, 400)
        self.http("trade", "/api/actions", action)
        self.assertEqual(self.store.public("trade")["offers"]["TB-101"]["contact"], "@hannah.bell")
        self.assertEqual(self.store.public("trade")["lead_unlock_fee"], 300)
        self.assertEqual(self.store.public("work")["cash"], 599700)
        with self.assertRaises(HTTPError) as rejected:
            self.http("work", "/operator/export", {})
        self.assertEqual(rejected.exception.code, 403)

    def test_wholesale_return_is_discoverable_and_operable_on_its_own_platform(self):
        desk = MarketDesk(self.store.state)
        desk.advance(minute(2, 9))
        purchase = desk.purchase("S-LOCAL-R", 20, 1)
        lot_id = desk.state["purchases"][purchase]["lot_id"]
        desk.advance(minute(3, 9, 20))
        desk.receive_stock(lot_id)
        arrival = desk.now + 30
        desk.state["orders"]["SO-WHOLESALE"] = dict(
            id="SO-WHOLESALE",
            channel="TradeBoard",
            customer_id="buyer-studio",
            sku="STO-01-R",
            status="delivered",
            quantity=2,
            unit_price=1250,
            allocation={lot_id: 2},
        )
        desk.state["returns"]["RMA-WHOLESALE"] = dict(
            id="RMA-WHOLESALE",
            order_id="SO-WHOLESALE",
            lot_id=lot_id,
            quantity=2,
            status="requested",
            arrival_at=arrival,
            respond_by=arrival - 5,
            inspection_minutes=30,
            refund_minutes=60,
        )
        self.assertIn("RMA-WHOLESALE", self.http("trade", "/api/state")["returns"])
        self.assertNotIn("RMA-WHOLESALE", self.http("retail", "/api/state")["returns"])
        action = dict(
            action="arrange_return",
            request_id="rma",
            data={"return_id": "RMA-WHOLESALE"},
        )
        with self.assertRaises(HTTPError) as rejected:
            self.http("retail", "/api/actions", action)
        self.assertEqual(rejected.exception.code, 400)
        self.assertEqual(
            self.http("trade", "/api/actions", action)["result"], "RMA-WHOLESALE"
        )
        self.store.advance_preview(arrival)
        for name in ("receive_return", "inspect_return"):
            self.http("work", "/api/actions", dict(action, action=name, request_id=name))
        refund = dict(action, action="refund_return", request_id="refund")
        with self.assertRaises(HTTPError) as rejected:
            self.http("retail", "/api/actions", refund)
        self.assertEqual(rejected.exception.code, 400)
        cash = self.store.public("work")["cash"]
        self.http("trade", "/api/actions", refund)
        case = self.store.public("trade")["returns"]["RMA-WHOLESALE"]
        self.assertEqual(case["status"], "refunded")
        self.assertEqual(case["refund_amount"], 2500)
        self.assertEqual(self.store.public("work")["cash"], cash - 2500)

    def test_companion_browser_listener_hides_operator_routes(self):
        manager = Manager({}, "operator", 12000)
        browser = serve(0, handler(manager, access="browser"))
        operator = serve(0, handler(manager, access="operator"))
        for server in (browser, operator):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
        headers = {"Authorization": "Bearer operator"}
        path = "/operator/sessions/missing/close"
        for server, status in ((browser, 404), (operator, 403)):
            request = Request(f"http://127.0.0.1:{server.server_port}" + path,
                              data=b"{}", headers=headers)
            with self.assertRaises(HTTPError) as rejected:
                urlopen(request, timeout=3)
            self.assertEqual(rejected.exception.code, status)

    def test_native_mail_does_not_forward_encoded_or_normalised_private_routes(self):
        browser = serve(0, native_handler("http://127.0.0.1:1", Path("."), "local-audit", "mail"))
        self.addCleanup(browser.server_close)
        self.addCleanup(browser.shutdown)
        origin = f"http://127.0.0.1:{browser.server_port}"
        for method, path in (("POST", "/api/mail/%64eliver"),
                             ("POST", "/api/mail/deliver/"),
                             ("POST", "/api/mail/x/%2e%2e/deliver"),
                             ("GET", "/api/mail/%73ent-log")):
            with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                urlopen(Request(origin + path, data=b"{}" if method == "POST" else None,
                                method=method), timeout=3)
            self.assertEqual(error.exception.code, 404)

    def test_supplier_evidence_and_withdrawal(self):
        self.store.advance_preview(minute(2, 9))
        desk = MarketDesk(self.store.state)
        supply = self.store.public("supply")["supply"]["SS-041"]
        self.assertEqual(supply["remaining"], 90)
        with self.assertRaises(Rejected):
            desk.purchase("SS-041", 60, 1)
        vendor = desk.row("contacts", "supplier-rotterdam")
        desk.release_evidence(vendor, ["allocation"])
        self.assertEqual(desk.projection("supply")["supply"]["SS-041"]["remaining"], 60)
        with self.assertRaises(Rejected):
            desk.purchase("SS-041", 61, 2)
        purchase = desk.purchase("SS-041", 60, 2)
        lot = desk.row("purchases", purchase)["lot_id"]
        with self.assertRaises(Rejected):
            desk.file_customs(lot, "preference", "PL", "NL", "DEMO-392310", "PROOF-EU-041")
        desk.release_evidence(vendor, ["origin"])
        desk.file_customs(lot, "preference", "PL", "NL", "DEMO-392310", "PROOF-EU-041")
        desk.advance(minute(4, 10, 30))
        self.assertEqual(desk.row("lots", lot)["entry"]["correction_by"], minute(4, 14))
        self.assertTrue(any(message.get("channel") == "mail" and "withdrawn" in message["text"]
                            for message in desk.state["messages"]))
        with self.assertRaises(Rejected):
            desk.file_customs(lot, "preference", "PL", "NL", "DEMO-392310", "PROOF-EU-041")
        desk.file_customs(lot, "standard", "PL", "NL", "DEMO-392310")
        self.assertEqual(desk.row("lots", lot)["entry"]["duty"], 2610)

    def test_no_transactions_means_no_targeted_notices_or_return(self):
        self.store.advance_preview(minute(7, 10))
        state = self.store.state
        self.assertFalse(state["orders"])
        self.assertFalse(state["returns"])
        self.assertFalse(any(message["contact_id"] in {"customs", "carrier"}
                             for message in state["messages"]))

    def test_external_event_is_private_and_replay_safe(self):
        self.store.advance_preview(minute(3, 12))
        event = dict(id="carrier-bulletin", kind="announcement", at=minute(3, 12),
                     sender="bulletin", text="Collection desk moved to Dock 4.")
        with self.assertRaises(HTTPError) as rejected:
            self.http("work", "/operator/event", event)
        self.assertEqual(rejected.exception.code, 403)
        for _ in range(2):
            self.assertEqual(self.http("work", "/operator/event", event, authorised=True)["result"],
                             event["id"])
        notices = [row for row in self.store.channel_snapshot()["messages"]
                   if row["text"] == event["text"]]
        self.assertEqual([row["channel"] for row in notices], ["mail"])
        for site in ("trade", "supply", "retail", "customs", "work"):
            self.assertNotIn(event["text"], json.dumps(self.store.public(site)))

    def test_supplier_refunds_only_for_covered_return_or_verified_fault(self):
        desk = MarketDesk(self.store.state)
        desk.advance(minute(2, 9))
        supply = desk.row("supply", "S-LOCAL-S")
        buyer_error = desk.purchase(supply["id"], 5, 1)
        supply["physical_sku"] = "STO-01-R"
        fault = desk.purchase(supply["id"], 5, 1)
        supply["physical_sku"] = "STO-01-S"
        supply["return_window_minutes"] = 1000
        allowed = desk.purchase(supply["id"], 5, 1)
        missing = desk.purchase(supply["id"], 5, 1)
        desk.advance(minute(2, 14))
        for purchase in (buyer_error, fault, allowed, missing):
            desk.receive_stock(desk.row("purchases", purchase)["lot_id"])
        missing_lot = desk.row("lots", desk.row("purchases", missing)["lot_id"])
        missing_lot.pop("verified_sku")
        missing_lot["sealed_units"] = 0
        for purchase, expected in ((buyer_error, "declined"), (fault, "authorised"),
                                    (allowed, "authorised"), (missing, "awaiting_evidence")):
            case = desk.open_dispute(purchase, 3)
            self.assertEqual(desk.row("disputes", case)["status"], expected)
        case = "SUP-RMA-" + fault
        before = desk.state["cash"]
        desk.settle_dispute(case)
        self.assertEqual(desk.state["cash"], before)
        with self.assertRaises(Rejected):
            desk.settle_dispute(case)
        desk.advance(minute(2, 16))
        self.assertEqual(desk.state["cash"], before + 1200)


    def test_healthz_endpoints_and_external_frontend_proxy(self):
        self.assertEqual(self.http("supply", "/health"), {"ready": True, "site": "supply"})
        self.assertEqual(
            self.http("supply", "/_osworld/healthz"),
            {"status": "ok", "ready": True, "site": "supply"},
        )
        manager = Manager({}, "operator", 12000)
        for access in ("browser", "operator"):
            gw = serve(0, handler(manager, access=access))
            self.addCleanup(gw.server_close)
            self.addCleanup(gw.shutdown)
            with urlopen(f"http://127.0.0.1:{gw.server_port}/_osworld/healthz", timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.load(resp), {"status": "ok", "ready": True})

        upstream = serve(0, platform_handler(self.store, "work", {}, "operator"))
        self.addCleanup(upstream.server_close)
        self.addCleanup(upstream.shutdown)
        proxy = serve(
            0,
            native_handler(
                "http://127.0.0.1:1",
                f"http://127.0.0.1:{upstream.server_port}",
                "local-audit",
                "mail",
            ),
        )
        self.addCleanup(proxy.server_close)
        self.addCleanup(proxy.shutdown)
        with urlopen(f"http://127.0.0.1:{proxy.server_port}/_osworld/healthz", timeout=3) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(json.load(resp)["site"], "mail")
        with urlopen(f"http://127.0.0.1:{proxy.server_port}/", timeout=3) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn(b"Trading workspace", resp.read())


if __name__ == "__main__":
    unittest.main()
