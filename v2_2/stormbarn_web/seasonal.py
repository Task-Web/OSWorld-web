"""Seasonal supplier editions and historical article specifications."""

from __future__ import annotations

from copy import deepcopy


def seasonal_luggage():
    """Return single-unit and contract-supply editions in two common sizes."""
    products = []
    makers = (
        ("Northline Travel Goods Ltd", "China", "NL"),
        ("Harbour Shellworks Ltd", "Vietnam", "HS"),
        ("Mariner Mobility Goods", "Indonesia", "MM"),
        ("Vela Caseworks", "China", "VC"),
    )
    for size, capacity, dimensions, target, photo in (
        ("Large", 100, (76, 50, 30), 17900, "B07C3S61ZZ-original.jpg"),
        ("Cabin", 40, (55, 40, 23), 21900, "B07NGS1HTJ-original.jpg"),
    ):
        for index in range(48):
            height, width, depth = dimensions
            maker, country, prefix = makers[index % len(makers)]
            article = f"{prefix}-{height}{capacity}-{410 + index}-B"
            family = "Transit" if size == "Large" else "Port"
            sku = f"WQ-{height}-{731 + index}"
            variant = index % 6
            price = target + ((index % 7) - 3) * 1000
            specs = dict(
                format=size,
                shell="Hard shell",
                wheels="Four spinner",
                capacity_litres=capacity,
                standard_capacity_litres=capacity,
                height_cm=height,
                width_cm=width,
                depth_cm=depth,
                manufacturer=maker,
                manufacturer_article=article,
                country_of_manufacture=country,
                registered_seller="StormBarn Retail Ltd, United Kingdom",
                first_listed_date="2026-08-11",
                condition="New",
                weight_kg=3.8 if size == "Large" else 2.7,
            )
            base = dict(
                sku=sku,
                name=(
                    f"StormBarn {family} {height} Four Wheel Spinner Travel Case, "
                    f"{height} cm {size} Hard Shell Luggage with Lined Divider, "
                    f"Telescopic Trolley Handle and Packing Straps, Slate - "
                    f"{maker.removesuffix(' Ltd')} Supply Edition {index + 1}"
                ),
                category="Luggage",
                brand="StormBarn Collection",
                colour="Slate",
                image="/media/" + photo,
                image_is_illustrative=True,
                description=(
                    "A divided hard-shell case in the seasonal travel collection, "
                    "with independently rotating wheels and a telescopic handle. "
                    "The supplier article and its release schedule identify this "
                    "edition; collection names are shared across several factories "
                    "and supply arrangements. Catalogue photography illustrates the "
                    "collection. External measurements include wheels and handles."
                ),
                specs=specs,
                price_history=[dict(
                    **{"from": "2026-09-01", "through": "2026-09-30"},
                    amount_cents=price, channel="Ordinary retail",
                    minimum_quantity=1, manufacturer_article=article,
                    condition="Single new case. VAT included.",
                )],
                stock_history=[dict(
                    **{"from": "2026-09-01", "through": "2026-09-30"},
                    branch="West Quay", saleable_units=7 + index % 9,
                    channel="Single-unit retail", manufacturer_article=article,
                )],
                offers=[],
            )
            if variant == 0:
                specs["first_listed_date"] = "2026-09-18"
                base["price_history"][0]["from"] = "2026-09-18"
                base["stock_history"][0]["from"] = "2026-09-18"
                base["description"] += " This supplier edition joined the range with the 18 September delivery."
            elif variant == 1:
                base["stock_history"] = [
                    dict(base["stock_history"][0], **{"through": "2026-09-19", "saleable_units": 0,
                         "note": "Store sales allocation exhausted; no backorders or reserve units accepted."}),
                    dict(base["stock_history"][0], **{"from": "2026-09-20", "saleable_units": 8}),
                ]
            elif variant == 2:
                base["price_history"] = [
                    dict(base["price_history"][0], **{"through": "2026-09-23", "amount_cents": target + 2100 + index * 10}),
                    dict(base["price_history"][0], **{"from": "2026-09-24", "amount_cents": price}),
                ]
                base["description"] += " The autumn ticket changed after the September range review; dated tickets remain in the price record."
            elif variant == 3:
                base["price_history"] = [
                    dict(base["price_history"][0], **{"through": "2026-09-20", "channel": "Contract supply",
                         "minimum_quantity": 6, "condition": "Sealed carton of six; price per unit including VAT. No split-carton sales."}),
                    dict(base["price_history"][0], **{"from": "2026-09-21", "channel": "Ordinary retail"}),
                ]
                base["stock_history"] = [
                    dict(base["stock_history"][0], **{"through": "2026-09-20", "channel": "Contract carton allocation",
                         "saleable_units": 48, "note": "Warehouse carton allocation; retail singles introduced 21 September."}),
                    dict(base["stock_history"][0], **{"from": "2026-09-21", "channel": "Single-unit retail"}),
                ]
            elif variant == 4:
                specs["standard_capacity_litres"] = capacity - (12 if size == "Large" else 7)
                specs["expanded_capacity_litres"] = capacity
                specs["capacity_measurement"] = "Advertised capacity uses the expansion gusset; the standard compartment figure is separate."
                base["description"] += " Capacity on the collection card is the expanded packing volume."
            else:
                old_article = article.removesuffix("-B") + "-A"
                old_spec = dict(specs, manufacturer_article=old_article,
                                standard_capacity_litres=capacity - (10 if size == "Large" else 5),
                                capacity_litres=capacity - (10 if size == "Large" else 5))
                base["specification_history"] = [
                    dict(**{"from": "2026-08-11", "through": "2026-09-18"}, **old_spec),
                    dict(**{"from": "2026-09-19", "through": "2026-12-31"}, **deepcopy(specs)),
                ]
                base["price_history"] = [
                    dict(base["price_history"][0], **{"through": "2026-09-18", "manufacturer_article": old_article}),
                    dict(base["price_history"][0], **{"from": "2026-09-19", "manufacturer_article": article}),
                ]
                base["stock_history"] = [
                    dict(base["stock_history"][0], **{"through": "2026-09-18", "manufacturer_article": old_article}),
                    dict(base["stock_history"][0], **{"from": "2026-09-19", "manufacturer_article": article}),
                ]
                base["description"] += " Supplier revision B replaces revision A under this collection reference; specification dates follow the article revision."
            products.append(base)
    kits = []
    for index, case in enumerate([p for p in products if p["specs"]["format"] == "Large"][:12]):
        kit = deepcopy(case)
        kit["sku"] = f"WQ-KIT-{531 + index}"
        kit["name"] = (f"StormBarn Travel-ready Luggage and Care Service Kit, "
                       f"Large {case['specs']['height_cm']} cm Four Wheel Case, Slate - "
                       f"{case['specs']['manufacturer'].removesuffix(' Ltd')} Edition {index + 1}")
        kit["specs"]["components"] = [case["sku"], "CARE-36"]
        kit["description"] = ("A single retail bundle containing the stated supplier case and a "
                              "separately administered care-service entitlement. The sales unit is "
                              "priced as a bundle; component retail prices are not an allocation "
                              "of the bundle consideration. The case article's specification and "
                              "availability revisions remain relevant to its supply.")
        for price in kit["price_history"]:
            price["amount_cents"] = 22900
            price["condition"] = "Price for the stated bundle sales unit, including VAT; sales quantity and channel as recorded."
        kits.append(kit)
    return products + kits
