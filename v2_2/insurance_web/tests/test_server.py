import http.cookiejar
import json
from pathlib import Path
import threading
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

import pytest

from insurance_web.server import make_server
from test_engine import scenario


@pytest.fixture
def service(tmp_path):
    assets = tmp_path / "assets"
    assets.mkdir()
    for name in ("one.pdf", "two.pdf"):
        (assets / name).write_bytes(b"%PDF-test")
    server = make_server(
        origin="http://127.0.0.1:8765",
        data_root=tmp_path / "data",
        asset_root=assets,
        version="test-web-commit",
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield "http://127.0.0.1:" + str(server.server_port), tmp_path, server
    server.shutdown()
    server.server_close()
    thread.join()


def call(base, path, body=None, method=None, headers=None, opener=None):
    req = Request(
        base + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **(headers or {})},
        method=method,
    )
    client = opener or build_opener()
    try:
        with client.open(req, timeout=5) as r:
            raw = r.read()
            return (
                r.status,
                (
                    json.loads(raw)
                    if raw and r.headers.get("Content-Type") == "application/json"
                    else raw
                ),
                r.headers,
            )
    except HTTPError as e:
        return e.code, json.loads(e.read()), e.headers


def test_separate_capabilities_visibility_and_freeze(service):
    base, root, server = service
    status, info, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    assert status == 201 and "operator_key" in info
    assert call(base, "/api/state")[0] == 401
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    assert call(base, info["launch_path"], opener=browser)[0] == 200
    assert call(base, info["launch_path"])[0] == 403
    status, state, _ = call(base, "/api/state", opener=browser)
    assert status == 200 and len(state["documents"]) == 1
    assert not set(state).intersection(
        {"operator_key", "events", "pending", "delivered"}
    )
    assert call(base, "/files/D2", opener=browser)[0] == 400
    endpoint = "/api/sessions/" + info["session"]
    assert call(base, endpoint, opener=browser)[0] == 404
    headers = {"Authorization": "Bearer " + info["operator_key"]}
    assert call(base, endpoint, headers=headers)[0] == 409
    action = dict(
        op="note",
        claim_id="X1",
        operation_id="abcd123456",
        note="A saved note",
        refs=[],
    )
    assert call(base, "/api/action", action, opener=browser)[0] == 403
    assert (
        call(
            base,
            "/api/action",
            action,
            headers={"Origin": "http://127.0.0.1:8765"},
            opener=browser,
        )[0]
        == 200
    )
    assert call(base, endpoint + "/stop", {}, headers=headers)[0] == 200
    assert (
        call(base, endpoint, headers=headers)[1]["claims"][0]["notes"][0]["body"]
        == "A saved note"
    )
    assert (
        call(
            base,
            "/api/action",
            dict(action, operation_id="afterseal1"),
            headers={"Origin": "http://127.0.0.1:8765"},
            opener=browser,
        )[0]
        == 400
    )
    assert call(base, endpoint, method="DELETE", headers=headers)[0] == 200
    assert call(base, "/api/state", opener=browser)[0] == 401


def test_other_session_cannot_read_first_session(service):
    base, _, _ = service
    _, first, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    _, second, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    assert first["session"] != second["session"]
    wrong = {"Authorization": "Bearer " + second["operator_key"]}
    assert call(base, "/api/sessions/" + first["session"], headers=wrong)[0] == 404
    assert (
        call(
            base, "/api/sessions", dict(scenario=scenario()), headers={"Origin": base}
        )[0]
        == 403
    )


def test_browser_restart_retains_assignment_without_redeeming_entry_again(service):
    base, root, _ = service
    _, info, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    cookies = http.cookiejar.MozillaCookieJar(str(root / "cookies.txt"))
    browser = build_opener(HTTPCookieProcessor(cookies))
    assert call(base, info["launch_path"], opener=browser)[0] == 200
    assert all(not cookie.discard and cookie.expires for cookie in cookies)
    cookies.save()
    restored = http.cookiejar.MozillaCookieJar(str(root / "cookies.txt"))
    restored.load()
    reopened = build_opener(HTTPCookieProcessor(restored))
    assert call(base, "/api/state", opener=reopened)[1]["scenario_id"] == "unit-scenario"
    assert call(base, info["launch_path"], opener=reopened)[0] == 403


def test_state_survives_server_restart(service):
    base, root, _ = service
    _, info, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    # A second process can read the durable session using the same operator capability.
    other = make_server(
        origin="http://127.0.0.1:8765",
        data_root=root / "data",
        asset_root=root / "assets",
        version="test-web-commit",
    )
    thread = threading.Thread(target=other.serve_forever, daemon=True)
    thread.start()
    try:
        url = "http://127.0.0.1:" + str(other.server_port)
        headers = {"Authorization": "Bearer " + info["operator_key"]}
        assert (
            call(
                url, "/api/sessions/" + info["session"] + "/stop", {}, headers=headers
            )[0]
            == 200
        )
        assert (
            call(url, "/api/sessions/" + info["session"], headers=headers)[1][
                "scenario_id"
            ]
            == "unit-scenario"
        )
    finally:
        other.shutdown()
        other.server_close()
        thread.join()


def test_mail_outage_preserves_accepted_ledger_action(service, monkeypatch):
    from urllib.error import URLError
    from insurance_web.mail_exchange import MailExchange

    base, _, _ = service
    _, info, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    call(base, info["launch_path"], opener=browser)

    def unavailable(*args):
        raise URLError("temporary mailbox outage")

    monkeypatch.setattr(MailExchange, "mirror", unavailable)
    action = dict(
        op="note",
        claim_id="X1",
        operation_id="outage-note1",
        note="Durable note",
        refs=[],
    )
    status, result, _ = call(
        base,
        "/api/action",
        action,
        opener=browser,
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert status == 200 and "MailHub delivery is delayed" in result["warning"]
    state = call(base, "/api/state", opener=browser)[1]
    assert state["claims"][0]["notes"][0]["body"] == "Durable note"
    assert (
        call(
            base,
            "/api/action",
            action,
            opener=browser,
            headers={"Origin": "http://127.0.0.1:8765"},
        )[1]["replayed"]
        is True
    )


def test_osworld_healthz_and_health_endpoints(service):
    base, _, _ = service
    status, body, _ = call(base, "/_osworld/healthz")
    assert status == 200
    assert body == {"ok": True, "site": "insurance", "ready": True, "status": "ok"}
    h_status, h_body, _ = call(base, "/health")
    assert h_status == 200
    assert h_body == {"service": "aster-claims", "schema": "aster-claims-1"}
