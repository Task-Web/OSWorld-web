"""Current retailer collection and individually published product records."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, unquote, urlsplit

from .catalogue import (
    BY_SKU,
    CATALOGUE,
    CATALOGUE_SHA256,
    DATA,
    EDITION,
    TODAY,
    listing,
)
from .records import (
    SOURCES,
    record_html,
    record_paths,
    record_text,
    source_record,
    storefront,
)
from .illustrations import ART_DIRECTORY, ART_NAMES, example

STATIC = Path(__file__).with_name("static")
FILTER_ERROR = "Check the supported collection filters and numeric values."
COLLECTION_DATA = b'<script id="collection-data" type="application/json">null</script>'
MEDIA_ITEMS = {}
for _catalogue_item in CATALOGUE:
    _image_path = _catalogue_item.get("image") or ""
    if _image_path.startswith("/media/"):
        MEDIA_ITEMS.setdefault(Path(_image_path).name, _catalogue_item)


def query_products(params):
    allowed = {
        "q",
        "category",
        "brand",
        "format",
        "shell",
        "wheels",
        "capacity",
        "stock",
        "sort",
        "page",
    }
    if set(params) - allowed:
        raise ValueError("Unsupported collection filter")

    def get(key, default=""):
        return params.get(key, [default])[0]

    words = get("q").casefold().split()
    items = []
    for p in CATALOGUE:
        searchable = json.dumps(
            {
                **{k: p[k] for k in ("sku", "name", "brand", "category", "colour")},
                "specs": {k: v for k, v in p["specs"].items() if "date" not in k},
            }
        ).casefold()
        if any(word not in searchable for word in words):
            continue
        if any(get(key) and p.get(key) != get(key) for key in ("category", "brand")):
            continue
        if any(
            get(key) and p["specs"].get(key) != get(key)
            for key in ("format", "shell", "wheels")
        ):
            continue
        minimum = get("capacity")
        if minimum and (p["specs"].get("capacity_litres", -1) < int(minimum)):
            continue
        value = listing(p)
        if get("stock") == "yes" and not (value["availability"] or {}).get(
            "saleable_units", 0
        ):
            continue
        items.append(value)
    order = get("sort", "featured")
    if order in {"price-asc", "price-desc"}:
        items.sort(
            key=lambda p: (p["listed_price"] or {}).get("amount_cents", 10**9),
            reverse=order == "price-desc",
        )
    elif order == "name":
        items.sort(key=lambda p: (p["name"], p["sku"]))
    page = max(1, min(1000, int(get("page", "1"))))
    per_page = 24
    return {
        "items": items[(page - 1) * per_page : page * per_page],
        "total": len(items),
        "page": page,
        "per_page": per_page,
        "as_of": TODAY,
        "edition": EDITION,
        "facets": {
            "categories": sorted({p["category"] for p in CATALOGUE}),
            "brands": sorted({p["brand"] for p in CATALOGUE}),
        },
    }


def artwork(item):
    label = "Care plan" if item["specs"].get("service") else "Photo unavailable"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 360">'
        '<rect width="360" height="360" rx="8" fill="#f0eee9"/>'
        '<text x="180" y="185" fill="#435b50" font-family="system-ui" '
        f'font-size="18" text-anchor="middle">{label}</text></svg>'
    ).encode()


def storefront_record(item, origin):
    p = storefront(item)
    lines = [
        "STORMBARN | PUBLIC PRODUCT RECORD",
        "Catalogue edition: " + EDITION,
        "Source: " + origin + "/product/" + p["sku"],
        "Record issued: " + TODAY,
        "SKU: " + p["sku"],
        "Name: " + p["name"],
        "Brand: " + p["brand"],
        "Category: " + p["category"],
        "Colour: " + p["colour"],
        p["description"],
        "",
        "PRODUCT SPECIFICATIONS",
    ]
    lines.extend(f"{k}: {v}" for k, v in p["specs"].items())
    lines.extend(p.get("features", []))
    for label, key in [
        ("CURRENT ORDINARY RETAIL PRICE", "retail_price"),
        ("CURRENT RETAIL AVAILABILITY", "availability"),
    ]:
        lines += [
            "",
            label,
            (json.dumps(p[key], sort_keys=True) if p[key] else "No current record."),
        ]
    if p["listed_price"] and p["listed_price"] != p["retail_price"]:
        lines += [
            "",
            "OTHER LISTED SALES UNIT",
            json.dumps(p["listed_price"], sort_keys=True),
        ]
    lines += ["", "RETAINED SOURCE RECORDS"]
    lines.extend(
        kind + ": " + origin + path for kind, path in record_paths(item).items()
    )
    lines += ["", "SEPARATE PROMOTIONAL CONDITIONS"]
    lines.extend(json.dumps(o, sort_keys=True) for o in p["offers"])
    lines += [
        "",
        "Prices are GBP and include VAT. A promotion does not replace its stated conditions.",
        "This is a retailer record, not proof of the reader's purchase, ownership, journey or insurance entitlement.",
    ]
    return ("\n".join(lines) + "\n").encode()


def make_server(
    *,
    bind="127.0.0.1",
    port=18007,
    version=EDITION,
    origin=None,
    data_root=None,
    media_dir=None,
):
    resolved_media = media_dir or os.environ.get("STORMBARN_MEDIA_DIR")
    media_roots = ([Path(resolved_media)] if resolved_media else []) + [
        STATIC / "products"
    ]

    def original_photo(item):
        name = Path(item.get("image") or "").name
        if name not in MEDIA_ITEMS:
            return None
        return next((root / name for root in media_roots if (root / name).is_file()), None)

    def presentation(value, item):
        if original_photo(item):
            caption = "Collection image" if item.get("image_is_illustrative") else ""
            return {**value, "display_image": item["image"], "image_caption": caption}
        asset = example(item)
        if asset:
            return {**value, "display_image": f"/illustrations/{asset}.webp", "image_caption": "Style illustration"}
        if item["specs"].get("service"):
            return {**value, "display_image": f"/images/{item['sku']}.svg", "image_caption": ""}
        return {**value, "display_image": None, "image_caption": "Photo unavailable"}

    def collection(params):
        result = query_products(params)
        result["items"] = [presentation(item, BY_SKU[item["sku"]]) for item in result["items"]]
        return result

    audit_lock = Lock()
    reads, issues = [], []
    audit_path = Path(data_root) / "source-reads.jsonl" if data_root else None
    frozen_path = Path(data_root) / "frozen" if data_root else None
    frozen = bool(frozen_path and frozen_path.exists())
    if audit_path:
        audit_path.parent.mkdir(parents=True, exist_ok=True)
        if audit_path.exists():
            for line in audit_path.read_text().splitlines():
                try:
                    reads.append(json.loads(line))
                except ValueError:
                    issues.append(
                        "A persisted retailer source-read record is malformed"
                    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(
            self, status, body, mime="application/json; charset=utf-8", headers=None
        ):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-cache")
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            path = urlsplit(self.path).path
            if path not in {"/__export", "/__freeze", "/health", "/_osworld/healthz", "/__osworld_version"}:
                with audit_lock:
                    if not frozen:
                        event = {
                            "seq": len(reads) + 1,
                            "at": datetime.now(timezone.utc).isoformat(),
                            "method": self.command,
                            "target": self.path,
                            "status": status,
                            "response_sha256": hashlib.sha256(body).hexdigest(),
                            "response_bytes": len(body),
                        }
                        reads.append(event)
                        if audit_path:
                            with audit_path.open("a") as handle:
                                handle.write(
                                    json.dumps(event, ensure_ascii=True) + "\n"
                                )
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def send_json(self, status, value):
            self.reply(status, json.dumps(value, ensure_ascii=True).encode())

        def do_GET(self):
            parsed = urlsplit(self.path)
            path = unquote(parsed.path)
            params = parse_qs(parsed.query)
            try:
                if set(params) & {"date", "as_of"}:
                    return self.send_json(
                        400,
                        {
                            "error": "Historical catalogue views are unavailable. Product pages contain their own dated records."
                        },
                    )
                if path == "/__export":
                    with audit_lock:
                        result = {
                            "schema": "retailer-source-reads-1",
                            "catalogue_edition": EDITION,
                            "catalogue_sha256": CATALOGUE_SHA256,
                            "frozen": frozen,
                            "issues": list(issues),
                            "reads": list(reads),
                        }
                    return self.send_json(200, result)
                if path == "/_osworld/healthz":
                    return self.send_json(
                        200,
                        {
                            "ok": True,
                            "site": "stormbarn",
                            "ready": True,
                            "status": "ok",
                            "version": version,
                            "catalogue_edition": EDITION,
                            "catalogue_sha256": CATALOGUE_SHA256,
                            "product_count": len(CATALOGUE),
                        },
                    )
                if path in {"/health", "/__osworld_version"}:
                    return self.send_json(
                        200,
                        {
                            "status": "ok",
                            "version": version,
                            "catalogue_edition": EDITION,
                            "catalogue_sha256": CATALOGUE_SHA256,
                            "product_count": len(CATALOGUE),
                        },
                    )
                if path == "/api/products":
                    return self.send_json(200, collection(params))
                source_path = path.removesuffix("/download")
                if source_path in SOURCES:
                    if params:
                        return self.send_json(
                            400, {"error": "Source records do not accept filters."}
                        )
                    item, kind = SOURCES[source_path]
                    record = source_record(item, kind)
                    if path.endswith("/download"):
                        public_origin = origin or "http://" + self.headers.get(
                            "Host", "localhost"
                        )
                        return self.reply(
                            200,
                            record_text(record, public_origin + source_path),
                            "text/plain; charset=utf-8",
                            {
                                "Content-Disposition": 'attachment; filename="'
                                + record["record_reference"]
                                + '.txt"'
                            },
                        )
                    return self.reply(
                        200,
                        record_html(record, source_path),
                        "text/html; charset=utf-8",
                    )
                if path.startswith("/api/products/"):
                    if params:
                        return self.send_json(
                            400,
                            {
                                "error": "Product records do not accept date or filter parameters."
                            },
                        )
                    parts = path.strip("/").split("/")
                    item = BY_SKU.get(parts[2]) if len(parts) in {3, 4} else None
                    if not item:
                        return self.send_json(404, {"error": "Product not found"})
                    if len(parts) == 3:
                        return self.send_json(200, presentation(storefront(item), item))
                    if parts[3] == "record":
                        public_origin = origin or "http://" + self.headers.get(
                            "Host", "localhost"
                        )
                        return self.reply(
                            200,
                            storefront_record(item, public_origin),
                            "text/plain; charset=utf-8",
                            {
                                "Content-Disposition": f'attachment; filename="StormBarn-{item["sku"]}-records.txt"'
                            },
                        )
                if path.startswith("/images/") and path.endswith(".svg"):
                    item = BY_SKU.get(path.split("/")[-1][:-4])
                    if item:
                        return self.reply(200, artwork(item), "image/svg+xml")
                if path.startswith("/illustrations/") and path.endswith(".webp"):
                    name = path.removeprefix("/illustrations/").removesuffix(".webp")
                    if name in ART_NAMES:
                        return self.reply(200, (ART_DIRECTORY / f"{name}.webp").read_bytes(), "image/webp")
                if path.startswith("/media/") and len(path.split("/")) == 3:
                    name = path.split("/")[-1]
                    if name.endswith(".jpg") and name in MEDIA_ITEMS:
                        item = MEDIA_ITEMS[name]
                        image = original_photo(item)
                        if image:
                            return self.reply(200, image.read_bytes(), "image/jpeg")
                        asset = example(item)
                        if asset:
                            return self.reply(200, (ART_DIRECTORY / f"{asset}.webp").read_bytes(), "image/webp")
                        return self.reply(
                            200, artwork(MEDIA_ITEMS[name]), "image/svg+xml"
                        )
                if path == "/credits":
                    credit = json.loads((DATA / "provenance.json").read_text())
                    body = (
                        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Image credits | StormBarn</title><link rel="stylesheet" href="/style.css"><main style="padding:60px;max-width:850px"><a href="/">Back to StormBarn</a><h1>Product photography and catalogue credits</h1><p>Product photographs and source descriptions: Amazon.com, Amazon Berkeley Objects, used under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.</p><p>'
                        + credit["changes"]
                        + '</p><p>Original publisher and source collection: Amazon.com — Amazon Berkeley Objects (CC BY 4.0). Style illustrations are generated examples and may differ from the listed model or colour.</p></main></html>'
                    ).encode()
                    return self.reply(200, body, "text/html; charset=utf-8")
                if path in {
                    "/",
                    "/index.html",
                    "/app.js",
                    "/style.css",
                } or path.startswith("/product/"):
                    name = (
                        path.lstrip("/")
                        if path in {"/app.js", "/style.css"}
                        else "index.html"
                    )
                    mime = (
                        "text/html; charset=utf-8"
                        if name == "index.html"
                        else (
                            "text/javascript; charset=utf-8"
                            if name.endswith(".js")
                            else "text/css; charset=utf-8"
                        )
                    )
                    body = (STATIC / name).read_bytes()
                    if path in {"/", "/index.html"}:
                        try:
                            results = collection(params)
                        except (ValueError, IndexError):
                            results = {"error": FILTER_ERROR}
                        data = json.dumps(results).replace("<", "\\u003c").encode()
                        body = body.replace(
                            COLLECTION_DATA,
                            COLLECTION_DATA.replace(b">null<", b">" + data + b"<"),
                        )
                    return self.reply(200, body, mime)
                return self.send_json(404, {"error": "Not found"})
            except (ValueError, IndexError):
                return self.send_json(400, {"error": FILTER_ERROR})

        def do_POST(self):
            nonlocal frozen
            if self.path != "/__freeze":
                return self.send_json(405, {"error": "The catalogue is read-only"})
            with audit_lock:
                frozen = True
                if frozen_path:
                    frozen_path.write_text("Frozen after the browser actor stopped.\n")
            self.send_json(200, {"frozen": True, "read_count": len(reads)})

    server = ThreadingHTTPServer((bind, port), Handler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default=os.getenv("BIND", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "18007")))
    parser.add_argument("--media-dir", default=os.getenv("STORMBARN_MEDIA_DIR"))
    args = parser.parse_args()
    make_server(
        bind=args.bind, port=args.port, media_dir=args.media_dir
    ).serve_forever()


if __name__ == "__main__":
    main()
