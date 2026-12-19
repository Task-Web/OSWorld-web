"""Separately issued supplier, price-book and branch-stock source records."""

from __future__ import annotations

import hashlib
from html import escape
import json

from .catalogue import BY_SKU, TODAY, priced


TITLES = {
    "supplier": "Supplier technical archive",
    "prices": "Retail price book",
    "availability": "Branch inventory archive",
}


def record_paths(item):
    return {
        kind: "/records/"
        + kind
        + "/"
        + hashlib.sha256((kind + ":" + item["sku"]).encode()).hexdigest()[:16]
        for kind in TITLES
    }


def storefront(item):
    """A shop listing contains current information and source locators."""
    result = priced(item)
    for key in ("specification_history", "price_history", "stock_history"):
        result.pop(key, None)
    result["record_links"] = record_paths(item)
    return result


def source_record(item, kind):
    specs = item["specs"]
    common = {
        "record_reference": record_paths(item)[kind].rsplit("/", 1)[1],
        "title": TITLES[kind],
        "issued_at": TODAY,
        "listing_reference": item["sku"],
        "description": item["name"],
    }
    if kind == "supplier":
        return {
            **common,
            "issuer": specs.get("manufacturer", item["brand"] + " supplier records"),
            "current_specification": specs,
            "effective_revisions": item.get("specification_history", []),
            "features": item.get("features", []),
            "scope": "Technical article records. Periods are inclusive; a listed revision applies only during its stated period. Where no revisions are listed, the retained specification applies from the first-listed date. No retail tender or branch inventory is certified by this office.",
        }
    if kind == "prices":
        return {
            **common,
            "issuer": "StormBarn Retail Ltd / pricing administration",
            "currency": "GBP",
            "price_entries": item["price_history"],
            "promotional_terms": item["offers"],
            "scope": "VAT-inclusive price-book entries and offer terms. Inclusive effective dates, sales units and conditions apply. A price-book entry does not reserve goods or certify branch inventory.",
        }
    return {
        **common,
        "issuer": "StormBarn Retail Ltd / branch inventory control",
        "inventory_entries": item["stock_history"],
        "scope": "Stock by branch, period, article and sales channel. A stock balance is not a price quotation, reservation or supplier technical certification.",
    }


SOURCES = {
    path: (item, kind)
    for item in BY_SKU.values()
    for kind, path in record_paths(item).items()
}


def record_text(record, url):
    return (
        record["title"].upper()
        + "\nSource: "
        + url
        + "\n"
        + json.dumps(record, indent=2, ensure_ascii=True)
        + "\n"
    ).encode()


def record_html(record, path):
    def value_html(value):
        if isinstance(value, dict):
            return (
                "<dl>"
                + "".join(
                    "<dt>"
                    + escape(key.replace("_", " ").capitalize())
                    + "</dt><dd>"
                    + value_html(entry)
                    + "</dd>"
                    for key, entry in value.items()
                )
                + "</dl>"
            )
        if isinstance(value, list):
            return (
                "".join(
                    "<section class='entry'>" + value_html(entry) + "</section>"
                    for entry in value
                )
                or "<p>No separate entries.</p>"
            )
        return escape(str(value))

    return (
        "<!doctype html><html lang='en'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>" + escape(record["title"]) + " | StormBarn records</title>"
        "<style>body{font:16px/1.6 system-ui;color:#253f36;background:#f5f4ef;margin:0}"
        "main{max-width:900px;margin:32px auto;padding:32px;background:white}"
        "a{color:#275a4a}h1{line-height:1.2}.entry{border:1px solid #dce1d9;padding:20px;margin:18px 0}"
        "dl{display:grid;grid-template-columns:minmax(130px,1fr) 3fr;gap:8px 20px}dt{font-weight:600}dd{margin:0;overflow-wrap:anywhere}"
        "header{border-bottom:1px solid #ddd;padding-bottom:20px}.quiet{color:#66746c}</style>"
        "<main><header><a href='/product/"
        + escape(record["listing_reference"])
        + "'>Back to shop listing</a>"
        "<p class='quiet'>"
        + escape(record["issuer"])
        + "</p><h1>"
        + escape(record["title"])
        + "</h1>"
        "<p>Reference "
        + escape(record["record_reference"])
        + " · Issued "
        + escape(record["issued_at"])
        + "</p>"
        "<a download href='"
        + escape(path)
        + "/download'>Download this source record</a></header>"
        + value_html(
            {
                key: value
                for key, value in record.items()
                if key not in {"title", "issuer", "record_reference", "issued_at"}
            }
        )
        + "<p class='quiet'>Authored retail simulation. Product photographs retain their separate credits.</p></main></html>"
    ).encode()
