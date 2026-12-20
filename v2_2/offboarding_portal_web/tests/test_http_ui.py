from threading import RLock
from types import SimpleNamespace

import pytest

from offboarding_portal_web.http_ui import create_app
from offboarding_portal_web.server import build_standalone_app


class Error(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@pytest.fixture
def client(tmp_path):
    engine = SimpleNamespace(
        frozen=False,
        lock=RLock(),
        sessions={},
        require_browser_session=lambda site: None,
        view=lambda *a, **k: {"account": "injected@example.test"},
        elapsed=lambda: 0,
        realtime_records_notice={"enabled": False},
    )
    app = create_app(
        engine,
        "exit",
        tmp_path,
        error_class=Error,
        asset_root=tmp_path,
        scenario_epoch=1857084900,
        profile={"name": "Injected <account>"},
    )
    return app.test_client(), engine


def test_wrong_host_and_cross_origin_are_rejected(client):
    c, _ = client
    assert c.get("/api/info", headers={"Host": "other.test"}).status_code == 403
    assert (
        c.get("/api/info", headers={"Origin": "http://outside.test"}).status_code == 403
    )
    assert c.get("/api/info").json == {"site": "exit", "synthetic": True}


def test_frozen_and_malformed_mutations_are_rejected(client):
    c, e = client
    assert c.post("/api/action/anything", json=[]).status_code == 400
    assert c.post("/api/action/anything", json={"answers": []}).status_code == 400
    e.frozen = True
    assert c.post("/api/action/anything", json={}).status_code == 409


def test_profile_and_clock_are_injected_without_html_execution(client):
    c, _ = client
    reply = c.get("/scenario-clock.js")
    assert reply.status_code == 200
    assert "\\u003caccount>" in reply.text
    assert "1857084900000" in reply.text
    assert "Alex Morgan" not in reply.text
    assert c.get("/api/info").headers["Cache-Control"] == "no-store"


def test_static_styles_are_available_without_hf_binary_fonts(client):
    c, _ = client
    assert c.get("/typography.css").status_code == 200
    assert c.get("/vendor/fonts/fonts.css").status_code == 200
    assert c.get("/vendor/fonts/missing.woff2").status_code == 404
    assert c.get("/vendor/fonts/../../../http_ui.py").status_code == 404


def test_health_and_osworld_healthz(client):
    c, _ = client
    assert c.get("/health").status_code == 200
    r = c.get("/_osworld/healthz")
    assert r.status_code == 200
    assert r.json == {
        "ok": True,
        "site": "offboarding-portal",
        "ready": True,
        "status": "ok",
    }


def test_standalone_preview_app_renders_offline():
    app = build_standalone_app()
    c = app.test_client()
    assert c.get("/_osworld/healthz").status_code == 200
    assert c.get("/health").status_code == 200
    assert c.get("/").status_code == 200
    assert c.get("/branding/university-crest.png").status_code == 200
    assert c.get("/branding/university-favicon.png").status_code == 200
    assert c.get("/vendor/campus.jpg").status_code == 200
    assert c.get("/api/state").status_code == 200
    assert c.get("/api/sites").status_code == 200
