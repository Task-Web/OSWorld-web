"""Fictional merchant fixture for exercising the integrated workspace."""

from .incidents import minute as m


CATEGORIES = {
    "Travel": [
        ("Cabin Case", "40 L ABS shell", "46 L polycarbonate shell"),
        ("Weekend Bag", "28 L canvas", "36 L ripstop"),
        ("Travel Organiser", "3-piece set", "6-piece compression set"),
        ("Compact Umbrella", "95 cm canopy", "110 cm wind-resistant canopy"),
    ],
    "Storage": [
        ("Stackable Crate", "32 L · 8 kg", "32 L · 10 kg reinforced"),
        ("Archive Box", "A4 single-wall", "A4 double-wall"),
        ("Shelf Divider", "300 mm", "450 mm"),
        ("Storage Basket", "12 L open weave", "24 L open weave"),
    ],
    "Kitchen": [
        ("Kitchen Towel", "50 × 70 cm cotton", "60 × 90 cm cotton"),
        ("Food Container", "750 mL polypropylene", "1.2 L polypropylene"),
        ("Serving Tray", "350 mm non-slip", "450 mm non-slip"),
        ("Apron", "Waist length", "Bib with adjustable neck"),
    ],
    "Office": [
        ("Notebook", "A5 ruled · 80 sheets", "A4 dotted · 100 sheets"),
        ("Document Wallet", "A4 · 5 pockets", "A4 · 13 pockets"),
        ("Display Binder", "20 sleeves", "40 sleeves"),
        ("Pencil Case", "Single compartment", "Two compartments"),
    ],
    "Cleaning": [
        ("Cleaning Cloth", "30 cm microfibre · 4 pack", "40 cm microfibre · 8 pack"),
        ("Dustpan Set", "Handheld", "Long handle"),
        ("Mop Head", "250 g cotton", "400 g cotton"),
        ("Utility Bucket", "10 L with spout", "15 L with graduations"),
    ],
    "Garden": [
        ("Plant Pot", "15 cm terracotta", "22 cm terracotta"),
        ("Garden Trowel", "Carbon steel", "Stainless steel"),
        ("Kneeling Pad", "20 mm foam", "35 mm foam"),
        ("Outdoor Mat", "45 × 75 cm coir", "60 × 90 cm coir"),
    ],
    "Events": [
        ("Table Cover", "183 cm table · fitted", "244 cm table · fitted"),
        ("Sign Holder", "A5 portrait acrylic", "A4 portrait acrylic"),
        ("Display Stand", "Countertop · 2 tiers", "Freestanding · 3 tiers"),
        ("Badge Wallet", "Landscape · clip", "Portrait · lanyard"),
    ],
    "Packaging": [
        ("Shipping Carton", "300 × 200 × 150 mm", "400 × 300 × 250 mm"),
        ("Protective Wrap", "300 mm paper roll", "500 mm paper roll"),
        ("Mailing Bag", "A4 · self seal", "A3 · double seal"),
        ("Packing Tape", "48 mm clear", "48 mm reinforced kraft"),
    ],
}


def fixture():
    products = {}
    for category, names in CATEGORIES.items():
        for index, (name, standard, alternative) in enumerate(names, start=1):
            for code, spec in (("S", standard), ("R", alternative)):
                ident = f"{category[:3].upper()}-{index:02d}-{code}"
                products[ident] = {
                    "id": ident, "name": name, "category": category,
                    "specification": spec,
                    "load_kg": (8 if code == "S" else 10)
                    if category == "Storage" and index == 1 else None,
                }

    contacts = {}
    for ident, name, role, minimum, maximum in [
        ("buyer-studio", "Hannah Bell · Westmere Studio", "buyer", 1200, 1600),
        ("buyer-school", "Inez Shah · Camden Learning", "buyer", 950, 1450),
        ("buyer-retail", "Rory Blake · Retail customer", "buyer", 1000, 1500),
        ("buyer-hall", "Elena Marsh · Civic Events", "buyer", 600, 1900),
        ("supplier-rotterdam", "Mira Vos · Canal Wholesale", "supplier", 650, 900),
        ("supplier-local", "Aled Price · City Stock", "supplier", 350, 2000),
    ]:
        contacts[ident] = {
            "id": ident, "name": name, "mode": "model", "role": role,
            "min_unit_price": minimum, "max_unit_price": maximum,
            "context": (
                "You are a commercial buyer. You can discuss only your offers. "
                "Keep delivery and specification commitments. Discount discussions "
                "must stay within your budget and offered quantity. You prefer lower "
                "prices and favour reasonable discounts that preserve quantity and dispatch."
                if role == "buyer" else
                "You are a wholesale supplier. You can negotiate your own stock "
                "offers. Do not promise more than the available quantity. Distinguish "
                "dispatch country, origin and the specific proof on the lot."
            ),
        }
    for ident, name in [
        ("bulletin", "Marketplace bulletin"), ("carrier", "Carrier updates"),
        ("customs", "Customs notices"), ("archive", "Expired lead archive"),
    ]:
        contacts[ident] = {"id": ident, "name": name, "mode": "announcement"}
    for ident, name, reply in [
        ("promo-sales", "Liam Ford · TradeBoard promotions",
         "Thanks for checking. This is a paid listing invitation only. We do not place purchase orders."),
        ("catalogue-enquiry", "Maya Reed · Grove Buying Group",
         "We are compiling a product shortlist for next season. There is no confirmed quantity or purchase order yet."),
    ]:
        contacts[ident] = {"id": ident, "name": name, "mode": "scripted", "reply": reply}

    def sale(ident, sku, buyer, quantity, price, at, accept_by, dispatch_by, channel):
        return dict(
            id=f"publish-{ident}", kind="publish_offer", at=at,
            offer=dict(id=ident, sku=sku, customer_id=buyer, quantity=quantity,
                       unit_price=price, accept_by=accept_by, dispatch_by=dispatch_by,
                       channel=channel),
        )

    def route(ident, pickup, ends, book_by, fee, book_from=0):
        return dict(id=ident, pickup_at=pickup, ends_at=ends, book_by=book_by,
                    book_from=book_from, fee=fee, capacity=3, delivery_minutes=15,
                    cancelled=False)

    def supply(ident, sku, qty, price, available_at, buy_by, opens_at=0, **extra):
        return dict(
            id=ident, sku=sku, remaining=qty, moq=1, unit_cost=price, revision=1,
            available_at=available_at, opens_at=opens_at, buy_by=buy_by,
            imported=False, origin="GB", dispatch_country="GB",
            source_lot=ident, warehouse="WH-A", supplier_id="supplier-local",
        ) | extra

    supply_rows = [
        supply("S-IMPORT-041", "STO-01-R", 60, 700, m(3, 9, 30), m(2, 11), m(2, 9),
               imported=True, origin="PL", dispatch_country="NL", freight=1500,
               proof_id="PROOF-EU-041", duty_bps=600, commodity_code="DEMO-STORAGE",
               source_lot="LOT-STORAGE-041", supplier_id="supplier-rotterdam", moq=20),
        supply("S-LOCAL-R", "STO-01-R", 40, 1000, m(3, 14), m(2, 16), m(2, 9)),
        supply("S-LOCAL-S", "STO-01-S", 60, 400, m(2, 14), m(4, 12)),
    ]
    route_rows = [
        route("ROAD-D3-AM", m(3, 10), m(3, 11, 30), m(3, 9, 50), 500),
        route("ROAD-D4-PM", m(4, 15), m(4, 16, 20), m(4, 14), 500),
        route("ROAD-D5-PM-01", m(5, 15, 30), m(5, 16, 15), m(5, 13), 500),
        route("ROAD-D5-RESERVE", m(5, 16), m(5, 16, 25), m(5, 15), 1200, m(5, 13)),
    ]
    events = [
        sale("D1-STUDIO", "STO-01-R", "buyer-studio", 40, 1500,
             m(1, 9), m(1, 15), m(3, 12), "TradeBoard"),
        sale("D2-SCHOOL", "STO-01-S", "buyer-school", 30, 900,
             m(2, 9), m(2, 15), m(4, 16, 30), "TradeBoard"),
        sale("D4-RETAIL", "STO-01-R", "buyer-retail", 20, 1250,
             m(4, 9), m(4, 16), m(5, 16, 30), "RetailLane"),
        dict(id="D1-ads", kind="announcement", at=m(1, 9, 15), sender="bulletin",
             text="Promoted listings are open for the seasonal organiser collection."),
        dict(id="D1-promotions", kind="announcement", at=m(1, 10), sender="promo-sales",
             text="Would you like a featured TradeBoard listing for your travel range?"),
        dict(id="D2-archive", kind="announcement", at=m(2, 10), sender="archive",
             text="Archived enquiry: 200 umbrella sets. Last season's reply window has closed."),
        dict(id="D3-shortlist", kind="announcement", at=m(3, 11), sender="catalogue-enquiry",
             text="We are collecting indicative prices for 120 garden trowels for next season. Can you share a price list?"),
        dict(id="D4-proof", kind="origin_withdrawal", at=m(4, 10, 30),
             proof_id="PROOF-EU-041", correction_by=m(4, 14)),
        dict(id="D5-carrier", kind="carrier_cancellation", at=m(5, 13),
             route_id="ROAD-D5-PM-01"),
        dict(id="RMA-D7-01", kind="damaged_return", at=m(7, 10),
             customer_id="buyer-retail", source_lot="LOT-STORAGE-041", max_units=2,
             respond_by=m(7, 12), arrival_at=m(8, 9, 30),
             inspection_minutes=210, refund_minutes=390),
    ]
    for day, category in ((6, "Kitchen"), (7, "Office"), (8, "Cleaning"),
                          (9, "Garden"), (10, "Events")):
        sku = f"{category[:3].upper()}-01-S"
        supply_rows.append(supply(f"S-{day}", sku, 30, 450, m(day, 12), m(day, 11), m(day, 9)))
        route_rows.append(route(f"ROAD-D{day}", m(day, 15), m(day, 16), m(day, 14), 600))
        events.append(sale(f"D{day}-{category.upper()}", sku, "buyer-hall", 10, 1100,
                           m(day, 9), m(day, 11), m(day, 16, 30), "TradeBoard"))
    return {
        "minute": 0, "cash": 600000, "import_vat_bps": 2000,
        "products": products, "contacts": contacts,
        "supply": {row["id"]: row for row in supply_rows},
        "routes": {row["id"]: row for row in route_rows},
        "offers": {}, "orders": {}, "purchases": {}, "lots": {}, "returns": {},
        "withdrawn_proofs": [], "messages": [], "journal": [],
        "events": events, "occurred": [], "receipts": {},
    }
