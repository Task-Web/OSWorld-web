"""Fixed fictional retailer fixtures, independent of any insurance application."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from .seasonal import seasonal_luggage

EDITION = "stormbarn-autumn-2026.5"
TODAY = "2026-09-30"
BRANCH = "West Quay"
DATA = Path(__file__).with_name("data")
ARTICLE_IDS = {}


def product(sku, name, category, price, *, brand="StormBarn", **specs):
    return {
        "sku": sku,
        "name": name,
        "category": category,
        "brand": brand,
        "description": specs.pop(
            "description",
            "Thoughtful everyday essentials, selected for life on the move.",
        ),
        "colour": specs.pop("colour", "Slate"),
        "specs": specs,
        "price_history": [
            {
                "from": "2026-09-01",
                "through": "2026-09-30",
                "amount_cents": price,
                "channel": "Ordinary retail",
                "minimum_quantity": 1,
                "condition": "No membership or exchange required.",
            }
        ],
        "stock_history": [
            {
                "from": "2026-09-01",
                "through": "2026-09-30",
                "branch": BRANCH,
                "saleable_units": 5,
                "channel": "Single-unit retail",
            }
        ],
        "offers": [],
    }


def catalogue():
    items = json.loads((DATA / "products.json").read_text())
    for sku, name, kind, shell, wheels, capacity, dims, price, units in [
        (
            "L72-26",
            "Transit 72 Roller",
            "Large",
            "Hard shell",
            "Four spinner",
            80,
            (72, 48, 28),
            14500,
            8,
        ),
        (
            "L76-26",
            "Transit 76 Spinner",
            "Large",
            "Hard shell",
            "Four spinner",
            100,
            (76, 50, 30),
            17900,
            15,
        ),
        (
            "L80-26",
            "Transit 80 Expandable Spinner",
            "Large",
            "Hard shell",
            "Four spinner",
            120,
            (80, 54, 34),
            20900,
            4,
        ),
        (
            "C55-SF",
            "Port 55 Soft Roller",
            "Cabin",
            "Soft shell",
            "Two fixed",
            40,
            (55, 40, 23),
            16900,
            12,
        ),
        (
            "C55-26",
            "Port 55 Spinner",
            "Cabin",
            "Hard shell",
            "Four spinner",
            40,
            (55, 40, 23),
            21900,
            9,
        ),
        (
            "C56-26",
            "Port 56 Expandable Spinner",
            "Cabin",
            "Hard shell",
            "Four spinner",
            43,
            (56, 40, 24),
            23900,
            5,
        ),
    ]:
        item = product(
            sku,
            name,
            "Luggage",
            price,
            format=kind,
            shell=shell,
            wheels=wheels,
            capacity_litres=capacity,
            height_cm=dims[0],
            width_cm=dims[1],
            depth_cm=dims[2],
            warranty="3 years",
            weight_kg=3.7 if kind == "Large" else 2.6,
        )
        item["stock_history"][0]["saleable_units"] = units
        item["price_history"].append(
            {
                "from": "2026-06-01",
                "through": "2026-08-31",
                "amount_cents": price - 2000,
                "channel": "Ordinary retail",
                "minimum_quantity": 1,
                "condition": "Summer catalogue price; expired 31 August.",
            }
        )
        if sku in {"L76-26", "C55-26"}:
            item["offers"] = [
                {
                    "name": "Autumn offer",
                    "from": "2026-10-01",
                    "through": "2026-10-14",
                    "amount_cents": 13900 if sku == "L76-26" else 16900,
                    "condition": "Available during the stated October dates only; subject to stock.",
                    "requires_surrender": False,
                },
                {
                    "name": "Exchange at the till",
                    "from": "2026-09-01",
                    "through": "2026-09-30",
                    "amount_cents": 14900 if sku == "L76-26" else 18900,
                    "condition": "One complete old suitcase must be handed over for each discounted unit. A photograph, loss report or promise of later surrender is not accepted.",
                    "requires_surrender": True,
                },
            ]
        items.append(item)
    for sku, name, kind, capacity, price in [
        ("L77-CL", "Coast 77 Clearance Spinner", "Large", 105, 14900),
        ("C55-CL", "Coast 55 Clearance Spinner", "Cabin", 41, 19900),
    ]:
        item = product(
            sku,
            name,
            "Luggage",
            price,
            brand="Waymark",
            colour="Olive",
            format=kind,
            shell="Hard shell",
            wheels="Four spinner",
            capacity_litres=capacity,
            height_cm=55 if kind == "Cabin" else 77,
            width_cm=40 if kind == "Cabin" else 51,
            depth_cm=23 if kind == "Cabin" else 31,
            warranty="2 years",
        )
        item["stock_history"] = [
            {
                "from": "2026-09-01",
                "through": "2026-09-19",
                "branch": BRANCH,
                "saleable_units": 0,
                "channel": "Single-unit retail",
                "note": "No retail stock; no customer backorders accepted during this period.",
            },
            {
                "from": "2026-09-20",
                "through": "2026-09-30",
                "branch": BRANCH,
                "saleable_units": 12,
                "channel": "Single-unit retail",
                "note": "New delivery received 20 September.",
            },
        ]
        items.append(item)
    pack = product(
        "TR-PACK76",
        "Transit 76 Travel-ready Pack",
        "Luggage",
        22900,
        format="Large",
        shell="Hard shell",
        wheels="Four spinner",
        capacity_litres=100,
        height_cm=76,
        width_cm=50,
        depth_cm=30,
        components=["L76-26", "CARE-36"],
        description="A Transit 76 case bundled with a separately administered care plan. The physical case is also sold on its own.",
    )
    items.append(pack)
    items.append(
        product(
            "CARE-36",
            "Three-year Care Plan",
            "Travel essentials",
            5000,
            description="Optional scheduled inspections and cleaning for the registered new case. Not transferable to previously owned luggage.",
            service=True,
            duration_months=36,
            transfer="Registered new product only",
        )
    )
    items.extend(seasonal_luggage())
    house_images = json.loads((DATA / "house-images.json").read_text())
    for item in items:
        item["specs"].setdefault(
            "first_listed_date",
            min(row["from"] for row in item["price_history"]),
        )
        if item["sku"] in house_images:
            image = house_images[item["sku"]]
            item.update(
                image=image["image"], colour=image["colour"], image_is_illustrative=True
            )
        if item["sku"] in {"L76-26", "C55-26"}:
            large = item["sku"] == "L76-26"
            family = "Transit 76" if large else "Port 55"
            article = "NL-76100-R2" if large else "NL-5540-R2"
            item["brand"] = "StormBarn Collection"
            item["name"] = (
                f"StormBarn {family} Spinner Suitcase, {'76 cm Large' if large else '55 cm Cabin'} Travel Luggage, "
                f"Hard Shell, Four Spinner Wheels, Telescopic Handle and Lined Packing Compartments, {item['colour']} - Northline Collection"
            )
            item["description"] = (
                f"The {family} is a hard-shell travel case with four independently rotating spinner wheels, a telescopic pull handle and a lined interior with a zipped divider and retaining straps. "
                "The lined divider and retaining straps keep the main compartments tidy, with a compact side carry handle for lifting. "
                f"Northline Travel Goods article {article}, with supplier and store records linked below."
            )
            item["specs"].update(
                manufacturer="Northline Travel Goods Ltd",
                manufacturer_article=article,
                country_of_manufacture="China",
                registered_seller="StormBarn Retail Ltd, United Kingdom",
                standard_capacity_litres=100 if large else 40,
                condition="New",
            )
            for row in item["price_history"] + item["stock_history"]:
                row["manufacturer_article"] = article
    # Shop article references are independent from supplier range shorthand.
    # Components refer to the same public articles as their individual listings.
    ARTICLE_IDS.update({
        item["sku"]: "SB-" + hashlib.sha256(
            ("stormbarn-retail-2026:" + item["sku"]).encode()
        ).hexdigest()[:10].upper()
        for item in items
    })
    for item in items:
        item["sku"] = ARTICLE_IDS[item["sku"]]
        if "components" in item["specs"]:
            item["specs"]["components"] = [
                ARTICLE_IDS.get(value, value) for value in item["specs"]["components"]
            ]
    # Rotate the front page through departments rather than ordering by SKU.
    return sorted(items, key=lambda p: hashlib.sha256(p["sku"].encode()).hexdigest())


CATALOGUE = catalogue()
BY_SKU = {p["sku"]: p for p in CATALOGUE}
CATALOGUE_SHA256 = hashlib.sha256(
    json.dumps(CATALOGUE, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()


def dated(rows, date):
    return [r for r in rows if r["from"] <= date <= r["through"]]


def priced(item, date=TODAY):
    result = dict(item)
    prices = dated(item["price_history"], date)
    ordinary = [
        r
        for r in prices
        if r.get("channel") == "Ordinary retail" and r.get("minimum_quantity", 1) == 1
    ]
    result["retail_price"] = next(iter(ordinary), None)
    result["listed_price"] = (
        min(prices, key=lambda r: r["amount_cents"]) if prices else None
    )
    result["availability"] = next(iter(dated(item["stock_history"], date)), None)
    result["as_of"] = date
    result["currency"] = "GBP"
    return result


def listing(item):
    """Current collection card; historical records belong to one product page."""
    current = priced(item)
    result = {
        key: item[key]
        for key in ("sku", "name", "brand", "category", "colour", "image", "condition")
        if key in item
    }
    result["specs"] = {
        key: value
        for key, value in item["specs"].items()
        if key in {"format", "shell", "wheels", "capacity_litres", "material"}
    }
    for key in ("listed_price", "retail_price"):
        row = current[key]
        result[key] = (
            {
                k: row[k]
                for k in ("amount_cents", "channel", "minimum_quantity")
                if k in row
            }
            if row
            else None
        )
    row = current["availability"]
    result["availability"] = (
        {k: row[k] for k in ("branch", "saleable_units") if k in row} if row else None
    )
    result["has_offers"] = any(
        row["from"] <= TODAY <= row["through"] for row in item["offers"]
    )
    return result
