import importlib
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from web_common.product_runtime import product_app


@pytest.fixture
def backend():
    async def echo(request):
        return JSONResponse(
            {
                "path": request.url.path,
                "query": request.url.query,
                "body": (await request.body()).decode(),
            }
        )

    return Starlette(
        routes=[Route("/{path:path}", echo, methods=["GET", "POST", "PUT"])]
    )


@pytest.mark.parametrize("site", ["studio", "instagram", "frame", "business"])
def test_products_forward_public_actions_and_reject_management(tmp_path, backend, site):
    index = tmp_path / ("dist/index.html" if site == "studio" else "index.html")
    index.parent.mkdir(exist_ok=True)
    index.write_text("<title>Synthetic product</title>")
    with TestClient(product_app(backend, site=site, frontend=tmp_path)) as client:
        assert "Synthetic product" in client.get("/").text
        assert client.get("/api/state?cursor=2").json()["query"] == "cursor=2"
        assert (
            client.post("/api/actions", content='{"action":"save"}').json()["body"]
            == '{"action":"save"}'
        )
        for path in [
            "/scenario/host/people.json",
            "/grading/answer",
            "/state-manage",
            "/api/state-manage",
            "/mcp",
        ]:
            assert client.get(path).status_code == 404
        assert client.put("/api/state", json={"data": {}}).status_code == 404
        assert (
            client.post(
                "/api/actions", headers={"Origin": "http://other.test"}
            ).status_code
            == 403
        )
        assert client.get("/product-common/Roboto.ttf").status_code == 200


@pytest.mark.parametrize(
    "name", ["streamview_web", "instagram_web", "frame_review_web", "ads_manager_web"]
)
def test_independent_application_factories(name, backend):
    app = importlib.import_module(name).create_app(backend)
    with TestClient(app) as client:
        assert client.get("/api/config").json()["path"] == "/api/config"


def test_ads_and_static_assets_are_scoped_to_their_product(tmp_path, backend):
    (tmp_path / "app.js").write_text("product()")
    with TestClient(
        product_app(backend, site="instagram", frontend=tmp_path)
    ) as client:
        assert client.get("/platforms/instagram/app.js").text == "product()"
        assert client.get("/ads-static/app.js").status_code == 404
        assert client.get("/api/ads/state").status_code == 404
    with TestClient(product_app(backend, site="business", frontend=tmp_path)) as client:
        assert client.get("/api/ads/state").status_code == 200
        assert client.get("/ads-static/%2e%2e/README.md").status_code == 404


def test_review_delivery_session_and_receipt_preserve_public_http_contract(
    tmp_path, backend
):
    with TestClient(product_app(backend, site="frame", frontend=tmp_path)) as client:
        for path in [
            "/api/review-deliveries",
            "/api/review-deliveries/share/download",
        ]:
            assert client.get(path).status_code == 200
        for path in [
            "/api/review-deliveries/recipient-session",
            "/api/review-deliveries/share/download-receipt",
        ]:
            result = client.post(path, content='{"challenge":"actual-client-receipt"}')
            assert result.status_code == 200
            assert result.json()["body"] == '{"challenge":"actual-client-receipt"}'


@pytest.mark.parametrize("site", ["studio", "instagram", "frame", "business"])
def test_subtitle_export_and_shortlink_routes_reach_backend(tmp_path, backend, site):
    index = tmp_path / ("dist/index.html" if site == "studio" else "index.html")
    index.parent.mkdir(exist_ok=True)
    index.write_text("<title>Synthetic product</title>")
    with TestClient(product_app(backend, site=site, frontend=tmp_path)) as client:
        assert (
            client.get("/api/subtitles/post_1/en.srt").json()["path"]
            == "/api/subtitles/post_1/en.srt"
        )
        assert (
            client.get("/api/documents/doc_1/export?format=csv").json()["path"]
            == "/api/documents/doc_1/export"
        )
        assert client.get("/r/weekend-notes").json()["path"] == "/r/weekend-notes"
