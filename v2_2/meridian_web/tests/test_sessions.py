"""Real HTTP session isolation; synthetic packets only."""

import threading
import time
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
import json
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPCookieProcessor

import pytest

from meridian_web.engine import POLICY_SHA256, evaluate
from meridian_web.server import make_server
from meridian_web import server as service

ORIGIN = "http://127.0.0.1:9880"


def request(url, method="GET", body=None, headers=None, browser=None):
    opener = browser or build_opener()
    req = Request(
        url,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers=headers or {},
    )
    try:
        response = opener.open(req, timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        return response.status, (
            json.loads(raw)
            if response.headers["Content-Type"] == "application/json"
            else raw
        )


@contextmanager
def site(**kwargs):
    server = make_server(ORIGIN, **kwargs)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def create(url, packet):
    calibration = {
        "policy_sha256": POLICY_SHA256,
        "reviewed": True,
        "status": "provisional",
        "development_dates": ["2026-10-14"],
        "zero_pnl_cents": -10000,
        "full_pnl_cents": 10000,
        "cash_baseline_score": 0.5,
    }
    status, session = request(
        url + "/api/sessions",
        "POST",
        {
            "packet": packet,
            "calibration": calibration,
            "policy_sha256": POLICY_SHA256,
        },
    )
    assert status == 201
    return session, calibration


def browser_session(url, session):
    browser = build_opener(HTTPCookieProcessor(CookieJar()))
    assert request(url + session["launch_path"], browser=browser)[0] == 200
    return browser


def test_isolation_one_use_entry_and_operator_separation(packet):
    with site() as url:
        a, calibration = create(url, packet)
        b, _ = create(url, packet)
        ba, bb = browser_session(url, a), browser_session(url, b)
        operator = url + "/api/sessions/" + a["session"]
        auth = {"Authorization": "Bearer " + a["operator_key"]}
        assert request(url + a["launch_path"])[0] == 403
        assert request(url + "/state")[0] == 401
        assert request(operator, browser=ba)[0] == 404
        assert (
            request(operator, headers={"Authorization": "Bearer " + b["operator_key"]})[
                0
            ]
            == 404
        )
        assert request(operator, headers=auth)[0] == 409
        state = request(url + "/state", browser=ba)[1]
        assert state["profit_target_cents"] == 10000
        assert "economic_rubric" not in state
        assert "weights" not in state["policy"]
        assert "account_targets" not in state["mandate"]
        assert [n["id"] for n in state["news"]] == ["before"]
        assert len(state["history"]["NVDA"]) == 1
        assert "raw_sha256" not in json.dumps(state)
        assert "operator_key" not in json.dumps(state)
        for path in ("/packet.json", "/calibration.json", "/engine.py"):
            assert request(url + path, browser=ba)[0] == 404
        assert request(url + "/start", "POST", {}, browser=ba)[0] == 403
        origin = {"Origin": ORIGIN}
        assert request(url + "/start", "POST", {}, origin, ba)[0] == 200
        assert request(url + "/start", "POST", {}, origin, ba)[0] == 400
        assert request(url + "/state", browser=bb)[1]["started"] is False
        assert request(operator + "/stop", "POST", {}, auth)[0] == 200
        assert (
            request(
                url + "/action",
                "POST",
                {"action": "note", "payload": {"text": "Not accepted after stop"}},
                origin,
                ba,
            )[0]
            == 423
        )
        status, evidence = request(operator, headers=auth)
        assert status == 200
        assert evaluate(evidence, packet, calibration)["score"] is not None
        assert request(operator + "/stop", "POST", {}, auth)[0] == 200
        assert request(operator, headers=auth)[1] == evidence
        assert request(operator, "DELETE", headers=auth)[0] == 200
        assert request(operator, headers=auth)[0] == 404
        assert request(url + "/state", browser=ba)[0] == 401
        assert request(url + "/state", browser=bb)[0] == 200


def test_capacity_and_browser_cannot_register(packet):
    with site(max_sessions=1) as url:
        session, _ = create(url, packet)
        assert request(url + "/api/sessions", "POST", {}, {"Origin": ORIGIN})[0] == 403
        assert request(url + "/api/sessions", "POST", {})[0] == 503
        assert (
            request(
                url + "/api/sessions/" + session["session"],
                "DELETE",
                headers={"Authorization": "Bearer " + session["operator_key"]},
            )[0]
            == 200
        )
        create(url, packet)


def test_expired_session_cannot_reopen_or_export(packet):
    with site(ttl=0.05) as url:
        session, _ = create(url, packet)
        time.sleep(0.06)
        assert request(url + session["launch_path"])[0] == 403
        assert (
            request(
                url + "/api/sessions/" + session["session"],
                headers={"Authorization": "Bearer " + session["operator_key"]},
            )[0]
            == 404
        )


def test_bad_create_does_not_consume_slot(packet):
    with site(max_sessions=1) as url:
        assert request(url + "/api/sessions", "POST", {})[0] == 400
        assert (
            request(url + "/api/sessions", "POST", {"policy_sha256": "wrong"})[0] == 400
        )
        create(url, packet)


def test_opening_thesis_can_be_retried_after_session_start(packet):
    with site() as url:
        session, _ = create(url, packet)
        browser = browser_session(url, session)
        origin = {"Origin": ORIGIN}
        thesis = {
            "action": "thesis",
            "payload": {
                "symbols": ["NVDA"],
                "news_ids": ["before"],
                "rationale": "Hold pending updated evidence.",
                "invalidation": "Revise after the next release.",
            },
        }
        assert request(url + "/action", "POST", thesis, origin, browser) == (
            400, {"error": "Start the session first"},
        )
        assert request(url + "/start", "POST", {}, origin, browser)[0] == 200
        assert request(url + "/action", "POST", thesis, origin, browser)[0] == 200
        state = request(url + "/state", browser=browser)[1]
        assert state["theses"] == [dict(thesis["payload"], t=0)]


def test_business_rejection_explains_rule_without_recording_command(packet):
    with site() as url:
        session, _ = create(url, packet)
        browser = browser_session(url, session)
        origin = {"Origin": ORIGIN}
        assert request(url + "/start", "POST", {}, origin, browser)[0] == 200
        status, body = request(
            url + "/action",
            "POST",
            {"action": "reconcile", "payload": {}},
            origin,
            browser,
        )
        assert status == 400
        assert body == {"error": "Reconcile all balances after session close"}
        auth = {"Authorization": "Bearer " + session["operator_key"]}
        operator = url + "/api/sessions/" + session["session"]
        assert request(operator + "/stop", "POST", {}, auth)[0] == 200
        assert request(operator, headers=auth)[1]["commands"] == []


def test_origin_is_explicit():
    for origin in (
        "http://example.com",
        "https://user@example.com",
        "https://example.com/path",
    ):
        with pytest.raises(ValueError):
            make_server(origin)


def test_service_reports_its_own_deployed_commit():
    with site(version="a" * 40) as url:
        status, body = request(url + "/__osworld_version")
        assert status == 200 and body == b"a" * 40
    with site() as url:
        assert request(url + "/__osworld_version")[0] == 503


def test_clock_and_news_cutoff_survive_freeze(packet, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    with site() as url:
        session, _ = create(url, packet)
        browser = browser_session(url, session)
        assert (
            request(url + "/start", "POST", {}, {"Origin": ORIGIN}, browser)[0] == 200
        )
        clock[0] += 16
        state = request(url + "/state", browser=browser)[1]
        assert state["t"] == 4 and len(state["news"]) == 1
        clock[0] += 4
        state = request(url + "/state", browser=browser)[1]
        assert state["t"] == 5 and len(state["news"]) == 2
        auth = {"Authorization": "Bearer " + session["operator_key"]}
        assert (
            request(
                url + "/api/sessions/" + session["session"] + "/stop", "POST", {}, auth
            )[0]
            == 200
        )
        clock[0] += 100
        assert request(url + "/state", browser=browser)[1]["t"] == 5


def test_parallel_registration_cannot_exceed_capacity(packet):
    with site(max_sessions=3) as url:
        first, calibration = create(url, packet)
        body = {
            "packet": packet,
            "calibration": calibration,
            "policy_sha256": POLICY_SHA256,
        }
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(
                pool.map(
                    lambda _: request(url + "/api/sessions", "POST", body)[0], range(6)
                )
            )
        assert results.count(201) == 2
        assert results.count(503) == 4


def test_downloaded_export_and_state_track_clock_freshness(packet, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    with site() as url:
        session, calibration = create(url, packet)
        browser = browser_session(url, session)
        headers = {"Origin": ORIGIN}
        assert request(url + "/start", "POST", {}, headers, browser)[0] == 200
        status, report = request(
            url + "/action",
            "POST",
            {"action": "export", "payload": {}},
            headers,
            browser,
        )
        assert status == 200
        assert report["export_current"] is True
        assert "weights" not in report["policy"]
        assert "targets" not in report["mandate"]
        clock[0] += 4
        state = request(url + "/state", browser=browser)[1]
        assert state["t"] == report["t"] + 1
        assert state["export_current"] is False
        clock[0] += 4 * 389
        assert request(url + "/state", browser=browser)[1]["t"] == 389
        status, report = request(
            url + "/action",
            "POST",
            {"action": "export", "payload": {}},
            headers,
            browser,
        )
        assert status == 200 and report["t"] == 389
        clock[0] += 60
        assert request(url + "/state", browser=browser)[1]["export_current"] is True
        operator = url + "/api/sessions/" + session["session"]
        auth = {"Authorization": "Bearer " + session["operator_key"]}
        assert request(operator + "/stop", "POST", {}, auth)[0] == 200
        evidence = request(operator, headers=auth)[1]
        result = evaluate(evidence, packet, calibration, reports=[report])
        assert result["report_saved"] is True


def test_private_companion_retains_closed_session_until_release(packet, monkeypatch):
    now = time.monotonic()
    with site(ttl=0) as url:
        session, _ = create(url, packet)
        endpoint = url + "/api/sessions/" + session["session"]
        headers = {"Authorization": "Bearer " + session["operator_key"]}
        monkeypatch.setattr(
            service, "time", SimpleNamespace(monotonic=lambda: now + 9 * 3600)
        )
        assert request(endpoint + "/stop", "POST", {}, headers)[0] == 200
        assert request(endpoint, headers=headers)[0] == 200
        assert request(endpoint, "DELETE", headers=headers)[0] == 200
        assert request(endpoint, headers=headers)[0] == 404
