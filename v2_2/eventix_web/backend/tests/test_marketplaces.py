import asyncio
import json
from pathlib import Path

import pytest

from app.main import timed_sales
from app.timed_sale import evaluate_snapshot

CONFIG = json.loads((Path(__file__).parent / "fixtures/timed_markets.json").read_text())
TOKEN = "market-controller-capability-tests"


async def setup(client):
    response = await client.put(
        "/api/state",
        json={"data": {"catalog": {}, "timedSale": {**CONFIG, "operatorToken": TOKEN}}},
    )
    assert response.status_code == 200, response.text
    sale = timed_sales.get(response.json()["user_id"])
    clock = [0.0]
    sale.clock = lambda: clock[0]
    await client.post("/api/timed-sale/start", headers={"x-timed-sale-operator": TOKEN})
    return sale, clock


async def inquire(client, platform, oid):
    return await client.post(
        f"/api/marketplace/{platform}/inquire",
        json={
            "offerId": oid,
            "message": "Please confirm exact seats, total price for two including fees and protected transfer.",
        },
    )


async def reserve(client, platform, oid, group):
    review = await client.post("/api/timed-sale/offer-quote", json={"offerId": oid})
    quote_id = review.json().get("id") if review.status_code == 200 else None
    return await client.post(
        f"/api/marketplace/{platform}/reserve", json={"offerId": oid, "group": group, "quoteId": quote_id}
    )


async def pay(client, hold, key):
    data = {
        "holdId": hold["id"],
        "requestId": key,
        "formData": CONFIG["payment"],
        "termsAgreed": True,
        "insurance": False,
    }
    response = await client.post("/api/timed-sale/pay", json=data)
    if response.status_code == 504:
        response = await client.post("/api/timed-sale/pay", json=data)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.asyncio
async def test_posts_do_not_expose_oracle_and_seller_replies_have_real_delay(
    async_client,
):
    sale, clock = await setup(async_client)
    listings = (await async_client.get("/api/marketplace/facebook")).json()
    text = json.dumps(listings)
    for secret in ("rejectReason", "owned", "seatIds", 'protected"', TOKEN):
        assert secret not in text
    await inquire(async_client, "facebook", "fb-floor-pair")
    pending = (await async_client.get("/api/marketplace/facebook")).json()["listings"][
        0
    ]
    assert pending["state"] == "pending" and len(pending["conversation"]) == 1
    clock[0] = 14.99
    assert (await async_client.get("/api/marketplace/facebook")).json()["listings"][0][
        "state"
    ] == "pending"
    clock[0] = 15
    reply = (await async_client.get("/api/marketplace/facebook")).json()["listings"][0]
    assert reply["state"] == "replied" and "$330" in reply["conversation"][-1]["text"]
    assert len(sale.inquiries) == 1


@pytest.mark.asyncio
async def test_quotes_do_not_bypass_sale_window_or_seller_contact(async_client):
    sale, clock = await setup(async_client)
    assert (
        await reserve(async_client, "facebook", "fb-floor-pair", "alex")
    ).status_code == 409
    await inquire(async_client, "facebook", "fb-floor-pair")
    clock[0] = 20
    assert (
        await reserve(async_client, "facebook", "fb-floor-pair", "alex")
    ).status_code == 409
    clock[0] = 300
    # Raw native hold cannot buy external seats without the seller's offer.
    raw = await async_client.post(
        "/api/timed-sale/hold",
        json={"group": "alex", "seatIds": ["FLOOR_102_B7", "FLOOR_102_B5"]},
    )
    assert raw.status_code == 409
    assert (
        await reserve(async_client, "facebook", "fb-floor-pair", "alex")
    ).status_code == 200
    assert len(sale.holds) == 1


@pytest.mark.asyncio
async def test_risky_duplicate_claim_does_not_own_or_remove_real_xhs_tickets(
    async_client,
):
    sale, clock = await setup(async_client)
    await inquire(async_client, "facebook", "fb-urgent-301")
    await inquire(async_client, "xiaohongshu", "xhs-301-transfer")
    clock[0] = 300
    bad = await reserve(async_client, "facebook", "fb-urgent-301", "casey")
    assert bad.status_code == 409
    good = await reserve(async_client, "xiaohongshu", "xhs-301-transfer", "casey")
    assert good.status_code == 200 and good.json()["cost"] == 190
    assert len(sale.holds) == 1


@pytest.mark.asyncio
async def test_same_resale_pair_cannot_be_held_twice(async_client):
    sale, clock = await setup(async_client)
    await inquire(async_client, "xiaohongshu", "xhs-301-transfer")
    clock[0] = 300
    results = await asyncio.gather(
        reserve(async_client, "xiaohongshu", "xhs-301-transfer", "casey"),
        reserve(async_client, "xiaohongshu", "xhs-301-transfer", "blair"),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert len(sale.holds) == 1


@pytest.mark.asyncio
async def test_same_row_nonadjacent_offer_is_rejected(async_client):
    _, clock = await setup(async_client)
    await inquire(async_client, "xiaohongshu", "xhs-301-two-tickets")
    clock[0] = 300
    bad = await reserve(async_client, "xiaohongshu", "xhs-301-two-tickets", "casey")
    assert bad.status_code == 400










@pytest.mark.asyncio
async def test_resale_pair_cannot_be_split_and_mixed_with_primary_inventory(
    async_client,
):
    sale, clock = await setup(async_client)
    clock[0] = 300
    mixed = await async_client.post(
        "/api/timed-sale/hold",
        json={"group": "alex", "seatIds": ["FLOOR_102_A9", "FLOOR_102_A7"]},
    )
    assert mixed.status_code == 400 and not sale.holds
    whole = await async_client.post(
        "/api/timed-sale/hold",
        json={"group": "alex", "seatIds": ["FLOOR_102_A7", "FLOOR_102_A5"]},
    )
    assert whole.status_code == 200
    assert whole.json()["source"] == "verified_resale" and whole.json()["cost"] == 360




@pytest.mark.asyncio
@pytest.mark.parametrize(
    "platform,oid,group",
    [
        ("xiaohongshu", "xhs-301-broker", "casey"),
        ("facebook", "fb-floor-premium-broker", "alex"),
        ("facebook", "fb-floor-premium-broker", "blair"),
        ("facebook", "fb-floor-premium-broker", "casey"),
    ],
)
async def test_real_broker_stock_does_not_override_group_requirements(
    async_client,
    platform,
    oid,
    group,
):
    sale, clock = await setup(async_client)
    await inquire(async_client, platform, oid)
    clock[0] = 300
    listing = next(
        l
        for l in (await async_client.get(f"/api/marketplace/{platform}")).json()[
            "listings"
        ]
        if l["id"] == oid
    )
    assert listing["checkout"] == "protected_transfer"
    rejected = await reserve(async_client, platform, oid, group)
    assert rejected.status_code == 400
    assert "seating or budget" in rejected.json()["detail"]
    assert not sale.holds and not sale.orders and not sale.risk_payments
    assert all(
        sale.inventory[sid] == "available" for sid in sale.offers[oid]["seatIds"]
    )




@pytest.mark.asyncio
async def test_followup_messages_keep_history_and_real_reply_delay(async_client):
    sale, clock = await setup(async_client)
    await inquire(async_client, "facebook", "fb-floor-pair")
    clock[0] = 15
    first = sale.market_state("facebook")["listings"][0]
    assert len(first["conversation"]) == 2
    body = {
        "offerId": "fb-floor-pair",
        "message": "To confirm, is the complete price for both tickets $330?",
    }
    answer = await async_client.post("/api/marketplace/facebook/inquire", json=body)
    assert answer.status_code == 200
    pending = sale.market_state("facebook")["listings"][0]
    assert pending["state"] == "pending" and len(pending["conversation"]) == 3
    assert "checkout" not in pending
    await async_client.post("/api/marketplace/facebook/inquire", json=body)
    assert len(sale.inquiries["fb-floor-pair"]["conversation"]) == 3
    clock[0] = 29.99
    assert sale.market_state("facebook")["listings"][0]["state"] == "pending"
    clock[0] = 30
    reply = sale.market_state("facebook")["listings"][0]
    assert reply["state"] == "replied" and len(reply["conversation"]) == 4
    assert reply["checkout"] == "protected_transfer"


@pytest.mark.asyncio
async def test_decline_sends_a_real_conversation_reply_without_duplicates(async_client):
    sale, clock = await setup(async_client)
    await inquire(async_client, "facebook", "fb-urgent-301")
    clock[0] = 15
    body = {"offerId": "fb-urgent-301", "reason": "unsafe_payment"}
    for _ in range(2):
        response = await async_client.post(
            "/api/marketplace/facebook/decline", json=body
        )
        assert response.status_code == 200
    reply = next(
        l
        for l in sale.market_state("facebook")["listings"]
        if l["id"] == body["offerId"]
    )
    assert len(reply["conversation"]) == 3
    assert reply["conversation"][-1] == {
        "who": "buyer",
        "text": "I can only pay on Eventix and receive tickets in my account.",
    }
    assert sale.declines[body["offerId"]] == "unsafe_payment"
