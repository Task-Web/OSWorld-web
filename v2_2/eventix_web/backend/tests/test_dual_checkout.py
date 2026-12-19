"""HTTP checkout scope cannot mix artists even within one shared user session."""

import copy
import json
from pathlib import Path

import pytest

from app.main import timed_sales

CONFIG = json.loads((Path(__file__).parent / "fixtures/timed_sale.json").read_text())
TOKEN = "dual-checkout-controller-token-for-tests"
TAYLOR = "taylor-swift-vegas"


async def dual(client):
    cfg = copy.deepcopy(CONFIG)
    bruno = cfg["concert"]["id"]
    cfg["events"] = {
        bruno: {
            **cfg["concert"],
            "opensAt": 300,
            "windowSeconds": 180,
            "checkoutSite": "Eventix",
            "budget": 920,
        },
        TAYLOR: {
            "id": TAYLOR,
            "eventName": "Taylor Swift",
            "date": "2028-11-28",
            "time": "19:30",
            "venueName": "Allegiant Stadium",
            "opensAt": 375,
            "windowSeconds": 180,
            "checkoutSite": "Ticketmaster",
            "budget": 300,
        },
    }
    for seat in cfg["seats"]:
        seat["eventId"] = bruno
    for group in cfg["groups"].values():
        group["eventId"] = bruno
    cfg["groups"]["taylor"] = {
        "name": "Taylor pair",
        "eventId": TAYLOR,
        "regions": ["Stadium"],
        "rows": None,
        "cap": 300,
        "aisle": True,
    }
    cfg["seats"] += [
        {
            "id": f"TM_114_A{n}",
            "eventId": TAYLOR,
            "region": "Stadium",
            "section": "114",
            "row": "A",
            "number": n,
            "position": n - 1,
            "aisle": n == 1,
            "price": 100,
            "fee": 10,
        }
        for n in [1, 2]
    ]
    cfg["availableSeats"] += ["TM_114_A1", "TM_114_A2"]
    cfg["totalBudget"] = 1220
    response = await client.put(
        "/api/state",
        json={
            "data": {
                "catalog": {},
                "cart": {},
                "timedSale": {**cfg, "operatorToken": TOKEN},
            }
        },
    )
    assert response.status_code == 200, response.text
    sale = timed_sales.get(response.json()["user_id"])
    now = [0.0]
    sale.clock = lambda: now[0]
    response = await client.post(
        "/api/timed-sale/start", headers={"x-timed-sale-operator": TOKEN}
    )
    assert response.status_code == 200
    return sale, now


@pytest.mark.asyncio
async def test_two_show_projection_timing_and_wrong_site_hold(async_client):
    sale, now = await dual(async_client)
    now[0] = 300
    bruno = (await async_client.get("/api/timed-sale")).json()
    taylor = (await async_client.get("/api/timed-sale?event=" + TAYLOR)).json()
    assert bruno["phase"] == "sale" and taylor["phase"] == "preparation"
    assert not taylor["quotes"] and all(
        "status" not in seat for seat in taylor["seats"]
    )
    payload = {"group": "taylor", "seatIds": ["TM_114_A1", "TM_114_A2"]}
    assert (
        await async_client.post("/api/timed-sale/hold", json=payload)
    ).status_code == 400
    assert (
        await async_client.post("/api/timed-sale/hold?event=" + TAYLOR, json=payload)
    ).status_code == 409
    now[0] = 375
    response = await async_client.post(
        "/api/timed-sale/hold?event=" + TAYLOR, json=payload
    )
    assert response.status_code == 200, response.text
    assert response.json()["quote"]["eventName"] == "Taylor Swift"
    projected = (await async_client.get("/api/state")).json()["state"]["data"][
        "timedSale"
    ]
    assert not projected["holds"] and projected["totalCommitted"] == 220
    assert all(not sid.startswith("TM_") for sid in projected["quotes"])


@pytest.mark.asyncio
async def test_wrong_site_payment_release_and_504_recovery(async_client):
    sale, now = await dual(async_client)
    now[0] = 375
    held = (
        await async_client.post(
            "/api/timed-sale/hold?event=" + TAYLOR,
            json={"group": "taylor", "seatIds": ["TM_114_A1", "TM_114_A2"]},
        )
    ).json()
    payload = {
        "holdId": held["id"],
        "requestId": "taylor-pay",
        "formData": CONFIG["payment"],
        "termsAgreed": True,
        "insurance": False,
    }
    assert (
        await async_client.post("/api/timed-sale/release", json={"holdId": held["id"]})
    ).status_code == 400
    assert (
        await async_client.post("/api/timed-sale/pay", json=payload)
    ).status_code == 400
    assert not sale.orders
    assert (
        await async_client.post("/api/timed-sale/pay?event=" + TAYLOR, json=payload)
    ).status_code == 504
    assert (
        len(
            (await async_client.get("/api/timed-sale?event=" + TAYLOR)).json()["orders"]
        )
        == 1
    )
    assert not (await async_client.get("/api/timed-sale")).json()["orders"]
    replay = await async_client.post(
        "/api/timed-sale/pay?event=" + TAYLOR, json=payload
    )
    assert replay.status_code == 200 and replay.json()["concertId"] == TAYLOR
    assert len(sale.orders) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("obsolete_group", [None, "website-does-not-know-recipient"])
async def test_teamchat_allocation_checkout_has_no_recipient_field(
    async_client, obsolete_group
):
    sale, now = await dual(async_client)
    sale.config["allocationMode"] = "teamchat"
    now[0] = 375
    payload = {"seatIds": ["TM_114_A1", "TM_114_A2"]}
    if obsolete_group is not None:
        payload["group"] = obsolete_group
    wrong_site = await async_client.post("/api/timed-sale/hold", json=payload)
    assert wrong_site.status_code == 400
    assert not sale.holds
    response = await async_client.post(
        "/api/timed-sale/hold?event=" + TAYLOR, json=payload
    )
    assert response.status_code == 200, response.text
    assert "group" not in response.json()
    assert response.json()["quote"]["concertId"] == TAYLOR
    public = (await async_client.get("/api/timed-sale?event=" + TAYLOR)).json()
    assert public["groups"] == []
    assert "group" not in public["holds"][0]
