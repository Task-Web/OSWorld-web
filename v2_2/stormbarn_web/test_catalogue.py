"""Temporal retail decisions and public-source boundaries."""

import json
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from . import server as stormbarn_server
from .catalogue import ARTICLE_IDS, BY_SKU, CATALOGUE, TODAY, priced
from .server import make_server, query_products, storefront_record
from .records import record_paths, source_record


def test_collection_has_current_cards_without_bulk_historical_records():
    result = query_products({"category": ["Luggage"], "stock": ["yes"]})
    assert result["as_of"] == TODAY
    assert result["items"]
    for item in result["items"]:
        assert not {"price_history", "stock_history", "offers"}.intersection(item)
        assert not any("date" in key for key in item["specs"])
        for key in ("listed_price", "retail_price", "availability"):
            assert not {"from", "through"}.intersection(item[key] or {})
    with pytest.raises(ValueError):
        query_products({"date": ["2026-09-17"]})


def test_storefront_links_separate_technical_price_and_inventory_sources():
    item = BY_SKU[ARTICLE_IDS["L76-26"]]
    text = storefront_record(item, "http://retail.example.test").decode()
    assert "Selected date:" not in text
    assert "first_listed_date: 2026-06-01" in text
    assert "http://retail.example.test/product/" + ARTICLE_IDS["L76-26"] in text
    assert '"amount_cents": 17900' in text
    assert '"saleable_units": 15' in text
    assert "One complete old suitcase must be handed over" in text
    assert '"from": "2026-10-01"' in text
    assert '"from": "2026-06-01"' not in text
    assert all(path in text for path in record_paths(item).values())
    technical = source_record(item, "supplier")
    prices = source_record(item, "prices")
    stock = source_record(BY_SKU[ARTICLE_IDS["L77-CL"]], "availability")
    assert "current_specification" in technical
    assert "price_entries" not in technical and "inventory_entries" not in technical
    assert any(row["from"] == "2026-06-01" for row in prices["price_entries"])
    assert "current_specification" not in prices and "inventory_entries" not in prices
    assert any(row["saleable_units"] == 0 for row in stock["inventory_entries"])
    assert any(row["from"] == "2026-09-20" for row in stock["inventory_entries"])
    assert "current_specification" not in stock and "price_entries" not in stock
    assert "SKU: " + ARTICLE_IDS["C55-26"] not in text


@pytest.mark.parametrize("name", ["Transit 76", "Port 55"])
def test_a_collection_name_does_not_identify_one_article(name):
    result = query_products({"q": [name]})
    assert result["total"] >= 25
    articles = {
        BY_SKU[p["sku"]]["specs"].get("manufacturer_article") for p in result["items"]
    }
    assert len(articles - {None}) > 10


def test_a_trade_unit_price_is_not_a_single_unit_retail_price():
    p = next(p for p in CATALOGUE if p["specs"].get("minimum_order_quantity") == 6)
    value = priced(p, "2026-09-17")
    assert value["listed_price"]["minimum_quantity"] == 6
    assert value["retail_price"] is None
    record = storefront_record(p, "http://retail.example.test").decode()
    assert '"minimum_quantity": 6' in record and "OTHER LISTED SALES UNIT" in record


def test_http_catalogue_has_no_source_file_or_mutation_route():
    server = make_server(port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    try:
        for target in [
            "/api/products?date=2026-09-17",
            "/api/products?as_of=2026-09-17",
            "/api/products/" + ARTICLE_IDS["L76-26"] + "?date=2026-09-17",
            "/api/products/" + ARTICLE_IDS["L76-26"] + "/record?date=2026-09-17",
        ]:
            with pytest.raises(HTTPError) as error:
                urlopen(base + target)
            assert error.value.code == 400
        with urlopen(base + "/api/products/" + ARTICLE_IDS["L76-26"]) as result:
            import json

            product = json.load(result)
        assert product["specs"]["first_listed_date"] == "2026-06-01"
        assert "price_history" not in product and "stock_history" not in product
        assert set(product["record_links"]) == {"supplier", "prices", "availability"}
        for target in product["record_links"].values():
            with urlopen(base + target) as response:
                assert response.headers["Content-Type"].startswith("text/html")
            with urlopen(base + target + "/download") as response:
                assert response.headers["Content-Type"].startswith("text/plain")
        for target in [
            "/catalogue.py",
            "/../server.py",
            "/%2e%2e/server.py",
            "/media/../server.py",
        ]:
            with pytest.raises(HTTPError) as error:
                urlopen(base + target)
            assert error.value.code == 404
        with pytest.raises(HTTPError) as error:
            urlopen(Request(base + "/api/products/" + ARTICLE_IDS["L76-26"], data=b"{}", method="POST"))
        assert error.value.code == 405
        with urlopen(base + "/__export") as result:
            import json

            audit = json.load(result)
        assert audit["reads"]
        assert all("response_sha256" in entry for entry in audit["reads"])
        with urlopen(Request(base + "/__freeze", data=b"{}", method="POST")) as result:
            assert json.load(result)["frozen"]
        with urlopen(base + "/__export") as result:
            assert json.load(result)["frozen"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_collection_page_embeds_its_own_api_equivalent_results():
    server = make_server(port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    query = "?q=Transit+76&category=Luggage&page=2"
    try:
        expected = query_products(
            {"q": ["Transit 76"], "category": ["Luggage"], "page": ["2"]}
        )
        embedded = []
        for path in ["/", "/index.html"]:
            with urlopen(base + path + query) as response:
                page = response.read().decode()
            data = page.split(
                '<script id="collection-data" type="application/json">', 1
            )[1].split("</script>", 1)[0]
            result = json.loads(data)
            embedded.append(result)
            products = [dict(item) for item in result["items"]]
            for item in products:
                item.pop("display_image")
                item.pop("image_caption")
            assert {**result, "items": products} == expected
        with urlopen(base + "/api/products" + query) as response:
            api = json.load(response)
        assert embedded == [api, api]
        with urlopen(base + "/?page=invalid") as response:
            assert b"Check the supported collection filters" in response.read()
        with urlopen(Request(base + "/__freeze", data=b"{}", method="POST")):
            pass
        with urlopen(base + "/__export") as response:
            requests = json.load(response)["reads"]
        assert [entry["target"] for entry in requests] == [
            "/" + query,
            "/index.html" + query,
            "/api/products" + query,
            "/?page=invalid",
        ]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_healthz_is_ok_and_excluded_from_audit_reads():
    server = make_server(port=0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    try:
        with urlopen(base + "/_osworld/healthz") as resp:
            assert resp.status == 200
            payload = json.load(resp)
        assert payload["ok"] is True and payload["site"] == "stormbarn"
        assert payload["status"] == "ok" and payload["ready"] is True
        with urlopen(base + "/health") as resp:
            assert json.load(resp)["status"] == "ok"
        with urlopen(base + "/__export") as resp:
            assert json.load(resp)["reads"] == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_media_falls_back_to_webp_and_serves_mounted_media_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(stormbarn_server, "STATIC", tmp_path / "static")
    server = make_server(port=0, media_dir=tmp_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    try:
        with urlopen(base + "/media/B07C3S61ZZ-original.jpg") as resp:
            assert resp.status == 200
            assert resp.headers["Content-Type"] == "image/webp"
            body = resp.read()
            assert body[:4] == b"RIFF" and body[8:12] == b"WEBP"
        # When mounted in media_dir, the local JPEG bytes are served directly.
        fake_jpg = b"\xff\xd8\xff\xe0local-jpeg-bytes"
        (tmp_path / "B07C3S61ZZ-original.jpg").write_bytes(fake_jpg)
        with urlopen(base + "/media/B07C3S61ZZ-original.jpg") as resp:
            assert resp.status == 200
            assert resp.headers["Content-Type"].startswith("image/jpeg")
            assert resp.read() == fake_jpg
        # Unknown media file still returns 404.
        with pytest.raises(HTTPError) as err:
            urlopen(base + "/media/does-not-exist.jpg")
        assert err.value.code == 404
        # Credits page renders offline without banned S3 URLs.
        with urlopen(base + "/credits") as resp:
            credits_html = resp.read().decode()
        assert "Amazon Berkeley Objects" in credits_html
        assert "amazon-berkeley-objects.s3" not in credits_html.lower()
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
