import asyncio
import copy
import json
from pathlib import Path

import pytest

from app.main import timed_sales
from app.timed_sale import Problem, Sale, evaluate_snapshot

CONFIG = json.loads((Path(__file__).parent / "fixtures/timed_sale.json").read_text())
TOKEN = "controller-capability-for-tests-only"
PAIR_A = ["FLOOR_102_B11", "FLOOR_102_B9"]
PAIR_B = ["FLOOR_102_C11", "FLOOR_102_C9"]
PAIR_C = ["SECTION_301_A13", "SECTION_301_A11"]


async def configured(client):
    response = await client.put("/api/state", json={"data": {"catalog": {}, "cart": {}, "timedSale": {**CONFIG, "operatorToken": TOKEN}}})
    assert response.status_code == 200, response.text
    uid = response.json()["user_id"]
    sale = timed_sales.get(uid)
    clock = [0.0]
    sale.clock = lambda: clock[0]
    return sale, clock


async def opened(client):
    sale, clock = await configured(client)
    response = await client.post("/api/timed-sale/start", headers={"x-timed-sale-operator": TOKEN})
    assert response.status_code == 200
    clock[0] = 300
    return sale, clock


async def hold(client, group, ids):
    return await client.post("/api/timed-sale/hold", json={"group": group, "seatIds": ids})


async def pay(client, hid, key, **overrides):
    return await client.post("/api/timed-sale/pay", json={"holdId": hid, "requestId": key, "formData": CONFIG["payment"], "termsAgreed": True, "insurance": False, **overrides})


@pytest.mark.asyncio
async def test_private_config_never_exposed_and_legacy_state_cannot_bypass_inventory(async_client):
    sale, _ = await configured(async_client)
    for path in ["/api/state", "/api/timed-sale"]:
        response = await async_client.get(path)
        text = response.text
        assert TOKEN not in text and "submitRaceSeats" not in text and "cardNumber" not in text
    state = (await async_client.get("/api/state")).json()["state"]["data"]
    assert not state["timedSale"]["quotes"]
    assert not state["inventory"]["availableSeatsByConcert"][CONFIG["concert"]["id"]]
    for verb, data in [("put", {"data": {}}), ("patch", {"data": {"orders": []}}), ("patch", {"data": {"inventory": {}}}), ("patch", {"data": {"timedSale": {"windowSeconds": 99999}}})]:
        assert (await getattr(async_client, verb)("/api/state", json=data)).status_code == 409
    assert (await async_client.delete("/api/state")).status_code == 409
    assert (await async_client.patch("/api/state", json={"data": {"cart": {"selectedSeats": PAIR_A}}})).status_code == 200
    assert not sale.holds and not sale.orders


@pytest.mark.asyncio
async def test_start_freeze_capability_and_cookie_isolation(async_client):
    await configured(async_client)
    assert (await async_client.post("/api/timed-sale/start")).status_code == 403
    assert (await async_client.post("/api/timed-sale/freeze")).status_code == 403
    assert (await async_client.get("/api/timed-sale?cookie=another-cookie")).status_code == 404


@pytest.mark.asyncio
async def test_deadlines_are_authoritative_and_reloading_cannot_extend_them(async_client):
    sale, clock = await opened(async_client)
    assert (await async_client.get("/api/timed-sale")).json()["phase"] == "sale"
    clock[0] = 480
    assert (await hold(async_client, "alex", PAIR_A)).status_code == 409
    assert (await async_client.post("/api/timed-sale/start", headers={"x-timed-sale-operator": TOKEN})).status_code == 409
    assert sale.started == 0


@pytest.mark.asyncio
async def test_submit_race_and_fallback_use_original_seat_ids(async_client):
    sale, _ = await opened(async_client)
    race = ["FLOOR_102_A11", "FLOOR_102_A9"]
    assert (await hold(async_client, "alex", race)).status_code == 409
    assert not sale.holds and all(sale.inventory[s] == "rival" for s in race)
    response = await hold(async_client, "alex", PAIR_A)
    assert response.status_code == 200
    assert response.json()["quote"]["total"] == 370
    assert response.json()["quote"]["serviceFee"] == 20
    assert response.json()["quote"]["taxes"] == 0


@pytest.mark.asyncio
async def test_concurrent_groups_cannot_acquire_same_native_pair(async_client):
    sale, _ = await opened(async_client)
    responses = await asyncio.gather(hold(async_client, "blair", PAIR_C), hold(async_client, "casey", PAIR_C))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(sale.holds) == 1


@pytest.mark.asyncio
async def test_payment_timeout_commits_and_retry_has_one_order(async_client):
    sale, _ = await opened(async_client)
    hid = (await hold(async_client, "alex", PAIR_A)).json()["id"]
    first = await pay(async_client, hid, "same-request")
    assert first.status_code == 504
    orders = (await async_client.get("/api/state")).json()["state"]["data"]["orders"]
    assert len(orders) == 1 and orders[0]["totalPaid"] == 370
    again = await pay(async_client, hid, "same-request")
    assert again.status_code == 200 and again.json()["id"] == orders[0]["id"]
    assert (await pay(async_client, hid, "different-request")).status_code == 409
    assert (await hold(async_client, "alex", ["FLOOR_102_B10", "FLOOR_102_B12"])).status_code == 409
    assert len(sale.orders) == 1


@pytest.mark.asyncio
async def test_form_and_terms_and_extra_spend_validated_server_side(async_client):
    sale, _ = await opened(async_client)
    hid = (await hold(async_client, "alex", PAIR_A)).json()["id"]
    for overrides in [{"termsAgreed": False}, {"insurance": True}, {"formData": {**CONFIG["payment"], "cvv": "000"}}, {"formData": {**CONFIG["payment"], "city": "Wrong city"}}]:
        assert (await pay(async_client, hid, "bad", **overrides)).status_code == 400
    assert not sale.orders


@pytest.mark.asyncio
async def test_pay_after_sale_closes_requires_unexpired_hold(async_client):
    sale, clock = await opened(async_client)
    clock[0] = 479
    hid = (await hold(async_client, "alex", PAIR_A)).json()["id"]
    clock[0] = 500
    assert (await pay(async_client, hid, "late-sale")).status_code == 504
    assert len(sale.orders) == 1




def test_theater_adjacency_is_geometric_not_numeric():
    sale = Sale(config=CONFIG)
    assert sale.valid_pair("alex", ["FLOOR_102_B11", "FLOOR_102_B9"])
    assert sale.valid_pair("alex", ["FLOOR_102_B1", "FLOOR_102_B2"])
    assert not sale.valid_pair("alex", ["FLOOR_102_B9", "FLOOR_102_B1"])
    assert not sale.valid_pair("casey", ["SECTION_301_B1", "SECTION_301_B2"])


def test_delayed_inventory_poll_does_not_break_historical_hold_protection():
    clock = [0.0]
    sale = Sale(config=CONFIG, clock=lambda: clock[0])
    sale.arm()
    clock[0] = 300
    h = sale.hold("alex", ["FLOOR_102_B10", "FLOOR_102_B12"])
    clock[0] = 450
    sale.public()
    assert sale.holds[h["id"]]["state"] == "expired"
    assert all(sale.inventory[s] == "available" for s in h["seats"])
