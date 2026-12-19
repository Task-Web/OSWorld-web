"""Chromium acceptance of Task 2-021 storefronts using isolated API fixtures.

Run with: python -m unittest discover -s eventix_web/frontend/tests -p test_task2021_storefront.py -v
Set CHECKOUT_CHROMIUM to an installed Chromium and CHECKOUT_ARTIFACTS for screenshots.
No live service, payment provider or model endpoint is contacted.
"""

import copy
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import time
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[3]
ARTIFACTS = Path(
    os.environ.get("CHECKOUT_ARTIFACTS", "/tmp/task2021-storefront-evidence")
)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class StorefrontTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        options = {"headless": True, "args": ["--no-sandbox"]}
        if os.environ.get("CHECKOUT_CHROMIUM"):
            options["executable_path"] = os.environ["CHECKOUT_CHROMIUM"]
        cls.browser = cls.playwright.chromium.launch(**options)
        ARTIFACTS.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context = self.browser.new_context(viewport={"width": 1365, "height": 900})
        self.page = self.context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.servers = []

    def tearDown(self):
        self.context.close()
        for server in self.servers:
            server.shutdown()
            server.server_close()
        self.assertEqual(self.errors, [])

    def serve(self, directory):
        handler = functools.partial(QuietHandler, directory=str(ROOT / directory))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    def screenshot(self, name):
        self.page.screenshot(path=str(ARTIFACTS / (name + ".png")), full_page=True)

    def ticket_api(self, brand, source, behavior="lost_response"):
        now = time.time()
        quote = dict(
            id="quote-test",
            event="Taylor Swift" if brand == "Ticketmaster" else "Bruno Mars",
            section="114" if brand == "Ticketmaster" else "301",
            row="C" if brand == "Ticketmaster" else "A",
            seats=[1, 2],
            seat_ids=["seat-1", "seat-2"],
            aisle_seats=[1],
            restricted_view=False,
            total_cents=31000,
            source=source,
            seller=brand if source == "primary" else "Nina Brooks",
            account="lee",
            status="offered",
            expires_at=now + 120,
        )
        ledger = dict(now=now, quotes=[quote], orders=[], balance_cents=140000)
        calls = []
        attempts = []

        def commit():
            if ledger["orders"]:
                return
            quote["status"] = "purchased"
            ledger["orders"].append(
                dict(
                    quote,
                    id="order-test",
                    buyer="Lee Chen",
                    payment="protected",
                    status="delivered",
                )
            )
            ledger["balance_cents"] -= quote["total_cents"]

        def route(r):
            path = urlsplit(r.request.url).path
            if path == "/mock-config":
                return r.fulfill(json={"brand": brand})
            if path == "/api/transfers":
                return r.fulfill(json=ledger)
            if path == "/api/transfers/quote-test/pay":
                calls.append(path)
                commit()
                return r.abort("connectionreset")
            if path == "/api/transfers/quote-test/release":
                quote["status"] = "released"
                return r.fulfill(json={})
            if path == "/api/tickets/session":
                return r.fulfill(
                    json={
                        "requests": [],
                        "active": False,
                        "phase": "ready",
                        "now": now,
                        "opens_at": now + 300,
                        "closes_at": now + 480,
                    }
                )
            if path == "/api/tickets/requests":
                payload = r.request.post_data_json
                attempts.append(payload)
                if behavior == "rejected":
                    return r.fulfill(
                        json={
                            "id": payload["request_id"],
                            "kind": "pay",
                            "status": "failed",
                            "code": 409,
                            "error": "This reservation has expired.",
                        }
                    )
                if behavior == "pending":
                    return r.fulfill(
                        json={
                            "id": payload["request_id"],
                            "kind": "pay",
                            "status": "pending",
                        }
                    )
                commit()
                if len(attempts) == 1:
                    return r.abort("connectionreset")
                return r.fulfill(
                    json={
                        "id": payload["request_id"],
                        "kind": "pay",
                        "status": "succeeded",
                        "result": ledger["orders"][0],
                    }
                )
            if path.startswith("/api/tickets/requests/"):
                return r.fulfill(
                    json={
                        "id": path.rsplit("/", 1)[1],
                        "kind": "pay",
                        "status": "pending",
                    }
                )
            if path == "/api/tickets/info":
                return r.fulfill(
                    json={
                        "site": brand,
                        "event": quote["event"],
                        "venue": (
                            "Allegiant Stadium"
                            if brand == "Ticketmaster"
                            else "Dolby Live"
                        ),
                        "date": "2028-11-28",
                        "time": "18:30",
                        "account_limit": 3,
                        "now": now,
                        "phase": "ready",
                        "opens_at": now + 300,
                        "closes_at": now + 480,
                    }
                )
            if path == "/api/seating":
                return r.fulfill(json={"seats": [], "adjacent": []})
            raise AssertionError("Unexpected ticket route: " + path)

        self.context.route("**/api/**", route)
        self.context.route("**/mock-config", route)
        return ledger, calls, attempts

    def checkout(self, brand, source):
        origin = self.serve("eventix_web/frontend/public")
        ledger, calls, attempts = self.ticket_api(brand, source)
        self.page.goto(origin + "/transfer.html?quote=quote-test")
        self.page.wait_for_function(
            "document.body.dataset.brand === '" + brand.lower() + "'"
        )
        self.page.locator("#checkRequest").wait_for(state="visible")
        self.page.wait_for_function("!document.querySelector('#checkRequest').disabled")
        self.assertNotIn("simulated", self.page.inner_text("body").lower())
        self.assertEqual(
            self.page.locator("#checkoutType").inner_text(),
            "OFFICIAL TICKETS" if source == "primary" else "PROTECTED RESALE",
        )
        self.page.locator("#confirmed").check()
        self.page.locator("#pay").click()
        self.page.wait_for_function(
            "document.querySelector('#error').textContent.length > 0"
        )
        self.assertEqual(len(ledger["orders"]), 1)
        # Recovery is available from the ordinary wallet URL, without a quote parameter.
        self.page.goto(origin + "/transfer.html")
        self.page.locator(".order").wait_for()
        self.page.wait_for_function("!document.querySelector('#checkRequest').disabled")
        self.page.locator("#checkRequest").click()
        self.page.wait_for_function("!document.querySelector('#checkRequest').disabled")
        self.assertEqual(self.page.locator(".order").count(), 1)
        self.assertIn("order-test", self.page.locator(".order").inner_text())
        self.assertIn("Lee Chen", self.page.locator(".order").inner_text())
        self.assertIn("$310.00", self.page.locator(".order").inner_text())
        self.assertTrue(self.page.locator("#checkoutPanel").is_hidden())
        self.assertEqual(self.page.locator("main #checkRequest").count(), 1)
        if source == "primary":
            self.assertEqual(len(attempts), 2)
            self.assertEqual(len({x["request_id"] for x in attempts}), 1)
        else:
            self.assertEqual(len(calls), 1)
        self.screenshot(brand.lower() + "-" + source + "-wallet")
        self.page.goto(origin + "/seating.html")
        self.page.wait_for_function(
            "document.body.dataset.brand === '" + brand.lower() + "'"
        )
        self.screenshot(brand.lower() + "-seating")
        self.page.goto(origin + "/tickets.html")
        self.page.wait_for_function(
            "document.querySelector('#saleStatus').textContent.includes('Waiting for')"
        )
        self.assertTrue(self.page.locator("#enter").is_disabled())
        self.assertEqual(self.page.locator("#error").inner_text(), "")
        self.screenshot(brand.lower() + "-official-shop")
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.page.goto(origin + "/transfer.html")
        self.page.locator(".order").wait_for()
        self.assertTrue(
            self.page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        )
        self.screenshot(brand.lower() + "-" + source + "-wallet-mobile")

    def test_eventix_primary_timeout_wallet_recovery(self):
        self.checkout("Eventix", "primary")

    def test_ticketmaster_primary_timeout_wallet_recovery(self):
        self.checkout("Ticketmaster", "primary")

    def test_eventix_resale_timeout_wallet_recovery(self):
        self.checkout("Eventix", "resale")

    def test_ticketmaster_resale_timeout_wallet_recovery(self):
        self.checkout("Ticketmaster", "resale")

    def test_pending_payment_is_not_confirmed_or_submitted_twice(self):
        origin = self.serve("eventix_web/frontend/public")
        ledger, _, attempts = self.ticket_api("Ticketmaster", "primary", "pending")
        self.page.goto(origin + "/transfer.html?quote=quote-test")
        self.page.wait_for_function("!document.querySelector('#checkRequest').disabled")
        self.page.locator("#confirmed").check()
        self.page.locator("#pay").click()
        self.page.wait_for_function(
            "document.querySelector('#paymentProgress').textContent.includes('still being processed')",
            timeout=15000,
        )
        self.assertTrue(self.page.locator("#pay").is_disabled())
        self.assertEqual(ledger["orders"], [])
        self.assertEqual(len(attempts), 1)
        self.screenshot("ticketmaster-payment-pending")

    def test_rejected_payment_remains_unpaid(self):
        origin = self.serve("eventix_web/frontend/public")
        ledger, _, attempts = self.ticket_api("Eventix", "primary", "rejected")
        self.page.goto(origin + "/transfer.html?quote=quote-test")
        self.page.wait_for_function("!document.querySelector('#checkRequest').disabled")
        self.page.locator("#confirmed").check()
        self.page.locator("#pay").click()
        self.page.wait_for_function(
            "document.querySelector('#error').textContent.includes('expired')"
        )
        self.assertEqual(ledger["orders"], [])
        self.assertEqual(self.page.locator(".order").count(), 0)

    def marketplace(self, platform):
        site = (
            "facebook_marketplace_web" if platform == "facebook" else "xiaohongshu_web"
        )
        origin = self.serve(site)
        listings = [
            dict(
                id="test-offer",
                title="Taylor Swift pair for sale",
                seller="Nina Brooks",
                profile="Las Vegas",
                description="Two adjacent seats.",
                priceLabel="$310",
                image="assets/post-5384416.webp",
                state="replied",
                conversation=[],
                checkout="protected_transfer",
                eventId="taylor",
                checkoutSite="Ticketmaster",
            ),
            dict(
                id="missing-photo",
                title="A listing without a photo",
                seller="Jordan",
                profile="Local seller",
                description="Photo to follow.",
                priceLabel="$12",
                state="replied",
                conversation=[],
            ),
            dict(
                id="broken-photo",
                title="A listing with an unavailable photo",
                seller="Sam",
                profile="Local seller",
                description="Message for details.",
                priceLabel="$20",
                image="missing-test-image.jpg",
                state="replied",
                conversation=[],
            ),
        ]
        state = {
            "listings": listings,
            "buyerName": "Lee Chen",
            "checkoutOrigins": {"taylor": origin},
            "elapsed": 600,
        }

        def route(r):
            path = urlsplit(r.request.url).path
            if path == "/mock-config":
                return r.fulfill(json={"eventixOrigin": origin})
            if path.endswith("/inquire"):
                d = r.request.post_data_json
                item = next(x for x in listings if x["id"] == d["offerId"])
                item["conversation"] += [
                    {"who": "buyer", "text": d["message"]},
                    {
                        "who": "seller",
                        "text": "Both seats are available through protected checkout.",
                    },
                ]
            return r.fulfill(json=state)

        self.context.route("**/api/**", route)
        self.context.route("**/mock-config", route)
        self.page.goto(origin)
        self.page.locator(".listing-card").first.wait_for()
        self.page.locator('.sidebar [data-view="saved"]').click()
        self.assertEqual(
            self.page.locator("#emptyState h2").inner_text(), "Nothing saved yet"
        )
        self.assertIn("Save a post", self.page.locator("#emptyState p").inner_text())
        self.screenshot(platform + "-empty-saved")
        self.page.locator('.sidebar [data-view="browse"]').click()
        self.page.locator("#search").fill("Taylor Swift pair for sale")
        self.page.locator('[data-offer-id="test-offer"]').click()
        self.assertIn("FOR SALE", self.page.locator("#detailCategory").inner_text())
        self.page.locator("#saveListing").click()
        self.page.locator("#messageSeller").click()
        self.page.locator("#question").fill("Are both seats available?")
        self.page.locator("#send").click()
        self.page.wait_for_function(
            "document.querySelector('#conversation').textContent.includes('Both seats are available')"
        )
        self.assertFalse(self.page.locator("#transactions").is_hidden())
        self.screenshot(platform + "-seller-chat")
        self.page.locator("#closeChat").click()
        self.page.locator("#search").fill("")
        self.page.locator('.sidebar [data-view="saved"]').click()
        self.assertEqual(self.page.locator(".listing-card").count(), 1)
        self.page.reload()
        self.page.locator(".listing-card").first.wait_for()
        self.page.locator('.sidebar [data-view="saved"]').click()
        self.assertEqual(self.page.locator(".listing-card").count(), 1)
        self.page.locator('[data-offer-id="test-offer"]').click()
        self.page.locator("#saveListing").click()
        self.page.locator("#closeDetail").click()
        self.assertEqual(
            self.page.locator("#emptyState h2").inner_text(), "Nothing saved yet"
        )
        self.page.locator('.sidebar [data-view="browse"]').click()
        # Community posts keep author messages and never expose purchase actions.
        query = (
            "The kitchen smelled like fresh bread"
            if platform == "xiaohongshu"
            else "Two Vegas seats"
        )
        self.page.locator("#search").fill(query)
        self.page.locator(".listing-card").first.click()
        self.assertIn(
            "NOTE" if platform == "xiaohongshu" else "COMMUNITY POST",
            self.page.locator("#detailCategory").inner_text(),
        )
        self.page.locator("#messageSeller").click()
        self.assertNotIn("Buying", self.page.locator("#chatSubtitle").inner_text())
        if platform == "xiaohongshu":
            self.assertNotIn("Buying", self.page.locator("#messagesView").inner_text())
        self.assertTrue(self.page.locator("#transactions").is_hidden())
        self.page.locator("#question").fill("Thanks for sharing!")
        self.page.locator("#send").click()
        self.page.wait_for_function(
            "document.querySelector('#conversation').textContent.includes('Thanks for sharing!')"
        )
        self.page.wait_for_function(
            "document.querySelectorAll('#conversation .bubble').length>=2"
        )
        self.screenshot(platform + "-community-chat")
        self.page.locator("#closeChat").click()
        self.page.locator('.sidebar [data-view="browse"]').click()
        for q in ["without a photo", "unavailable photo"]:
            self.page.locator("#search").fill(q)
            self.page.locator(".cover-image").first.wait_for()
            self.page.wait_for_function(
                "Array.from(document.querySelectorAll('.cover-image')).every(i=>i.complete&&i.naturalWidth>0)"
            )
            self.assertNotIn(
                "undefined",
                self.page.locator(".cover-image").first.get_attribute("src"),
            )
        self.screenshot(platform + "-photo-fallback")
        self.page.locator("#search").fill("")
        # Exercise every feed image, including below-fold community and fan posts.
        self.page.evaluate(
            "visibleLimit=10000;cardSignature='';renderCards();document.querySelectorAll('img').forEach(i=>i.loading='eager')"
        )
        self.page.wait_for_function(
            "Array.from(document.querySelectorAll('.cover-image')).every(i=>i.complete&&i.naturalWidth>0)",
            timeout=30000,
        )
        self.screenshot(platform + "-feed")

    def test_facebook_images_saved_and_conversations(self):
        self.marketplace("facebook")

    def test_xiaohongshu_images_saved_and_conversations(self):
        self.marketplace("xiaohongshu")


if __name__ == "__main__":
    unittest.main()
