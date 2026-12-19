"""Offline tests for the multi-session vaccine site with a synthetic scenario.

The real 2-028 scenario is private (HF assets); these fixtures only mirror its
shape. MailHub is replaced by an in-memory fake of its sent-log and delivery routes.
"""

import base64
import http.client
import json
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

PATIENT = "P-1"
CLINIC = "availability@cedar-health.example"


def seed() -> dict:
    slot = dict(dose_no=1, start="09:00", duration_min=30, clinic="C0")
    return {
        "scenario_id": "test-r5",
        "budget_review_required": True,
        "task_date": "2028-10-27",
        "patient": {"id": PATIENT, "name": "Jordan Reyes"},
        "windows": {"planning_end": "2028-12-31"},
        "constraints": {
            "initial_additional_budget_hkd": 100,
            "approved_additional_budget_hkd": 1000,
        },
        "clinics": {"C0": {"name": "Cedar Campus Health", "distance_km": 2}},
        "calendar": {"busy": [], "booking_events": [], "weekly": []},
        "series_rules": [
            {
                "series_id": "HEPB",
                "track": "HepB-2",
                "accepted_products": ["Heplisav-B"],
            },
            {"series_id": "TDAP", "track": "Tdap-1", "accepted_products": ["Tdap"]},
        ],
        "existing_bookings": [
            dict(
                id="BK-T-204",
                patient=PATIENT,
                track="Tdap-1",
                state="confirmed",
                date="2028-10-30",
                start="09:00",
                duration_min=30,
                clinic="C0",
            )
        ],
        "slots": [
            dict(
                slot,
                id="LIVE-1",
                series_id="HEPB",
                track="HepB-2",
                product="Heplisav-B",
                date="2028-11-01",
                cost_hkd=400,
                availability="live",
            ),
            dict(
                slot,
                id="RIVAL-1",
                series_id="HEPB",
                track="HepB-2",
                product="Heplisav-B",
                date="2028-11-02",
                cost_hkd=300,
                availability="live",
            ),
            dict(
                slot,
                id="DESK-1",
                series_id="HEPB",
                track="HepB-2",
                product="Heplisav-B",
                date="2028-11-05",
                cost_hkd=350,
                availability="offer",
            ),
        ],
    }


def scenario() -> dict:
    return {
        "constraints": seed()["constraints"],
        "dynamic_events": [
            {"id": "E01", "effect": {"slot_id": "RIVAL-1"}},
            {"id": "E02", "effect": {"reveals_as_offer": ["DESK-1"]}},
            {"id": "E03", "effect": {"approved_budget_hkd": 1000}},
            {"id": "E04", "trigger": "confirm_LIVE-1", "effect": {}},
        ],
    }


def registration() -> dict:
    return {
        "seed": seed(),
        "scenario": scenario(),
        "public_files": {
            "documents/source_index.html": base64.b64encode(
                b"<h1>Documents</h1>"
            ).decode()
        },
        "mailbox": "mailbox-0001",
        "user": {"name": "Jordan Reyes", "email": "jordan@uni.example"},
        "launch": {
            "mailhub": "https://mailhub.example.test/?cookie=mailbox-0001",
            "calendar": "https://calendar.example.test/?cookie=cal-0001",
        },
    }


class FakeMailHub:
    def __init__(self):
        self.events = []
        self.delivered = []
        self.down = False

    def __call__(self, method, path, body=None):
        if self.down:
            raise OSError("MailHub unreachable")
        assert "cookie=mailbox-0001" in path, path
        if method == "GET" and path.startswith("/api/mail/sent-log?"):
            after = int(path.rsplit("after=", 1)[1])
            return {"events": [e for e in self.events if e["seq"] > after]}
        if method == "POST" and path.startswith("/api/mail/deliver?"):
            self.delivered.append(body)
            return {"email_id": body["email"]["id"]}
        raise AssertionError((method, path))

    def send(self, subject, body, to=CLINIC):
        email = dict(
            id=f"sent-{len(self.events) + 1}",
            to=[{"email": to}],
            subject=subject,
            body=body,
        )
        self.events.append(dict(seq=len(self.events) + 1, type="sent", email=email))
        return email["id"]


@pytest.fixture
def site(monkeypatch):
    mailhub = FakeMailHub()
    monkeypatch.setattr(server, "_mailhub", mailhub)
    monkeypatch.setattr(server, "SYNC_SECONDS", 3600)  # tests call sync() directly
    server._sessions.clear()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.SiteHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1], mailhub
    httpd.shutdown()
    for sid in list(server._sessions):
        server._forget(sid)


def call(port, method, path, body=None, token=None, cookie=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if cookie:
        headers["Cookie"] = f"vaccine_session={cookie}"
    connection.request(
        method, path, None if body is None else json.dumps(body), headers
    )
    response = connection.getresponse()
    raw = response.read()
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = raw
    return response.status, payload, response


def create(port, body=None):
    status, created, _ = call(port, "POST", "/api/sessions", body or registration())
    assert status == 201, created
    return created


def operator(port, created, method, path="", body=None):
    url = f"/api/sessions/{created['session']}{path}"
    return call(port, method, url, body, token=created["operator_key"])


def test_sessions_need_their_own_operator_key(site):
    port, _ = site
    first, second = create(port), create(port)
    assert first["session"] != second["session"]
    assert first["portal_path"] == f"/app/booking.html?session={first['session']}"
    assert operator(port, first, "GET")[0] == 200
    sid = first["session"]
    assert call(port, "GET", f"/api/sessions/{sid}")[0] == 404
    assert (
        call(port, "GET", f"/api/sessions/{sid}", token=second["operator_key"])[0]
        == 404
    )
    assert call(port, "POST", f"/api/sessions/{sid}/ask", {}, cookie=sid)[0] == 404
    for bad in (
        dict(registration(), public_files={"../x": ""}),
        dict(registration(), mailbox="no"),
        dict(registration(), extra=1),
    ):
        assert call(port, "POST", "/api/sessions", bad)[0] == 400


def test_sessions_expire_and_are_capped(site, monkeypatch):
    port, _ = site
    created = create(port)
    monkeypatch.setattr(server, "MAX_SESSIONS", 1)
    assert call(port, "POST", "/api/sessions", registration())[0] == 503
    monkeypatch.setattr(server, "SESSION_TTL_SECONDS", 0)
    assert operator(port, created, "GET")[0] == 404
    assert not server._sessions
    monkeypatch.setattr(server, "SESSION_TTL_SECONDS", 3600)
    create(port)


def test_portal_is_routed_by_session_and_hides_operator_actions(site):
    port, _ = site
    SID = create(port)["session"]
    assert call(port, "GET", "/api/state")[0] == 404
    status, _, response = call(port, "GET", f"/app/booking.html?session={SID}")
    assert status == 302 and SID in response.getheader("Set-Cookie")
    status, state, _ = call(port, "GET", "/api/state", cookie=SID)
    assert status == 200 and state["patient"] == {"id": PATIENT, "name": "Jordan Reyes"}
    assert "event_config" not in state and "DESK-1" not in state["slots"]
    status, page, _ = call(
        port, "GET", "/source/documents/source_index.html", cookie=SID
    )
    assert page == b"<h1>Documents</h1>"
    for path in (
        "/api/tick",
        "/api/clinic-inquiry",
        "/api/budget/native-approve",
        "/api/realtime/start",
        "/api/native-launch/configure",
    ):
        assert call(port, "POST", path, {"minutes": 60}, cookie=SID)[0] == 404, path
    status, _, response = call(port, "GET", "/apps/mailhub", cookie=SID)
    assert status == 302 and response.getheader("Location").endswith(
        "cookie=mailbox-0001"
    )


def test_clock_follows_wall_time_from_the_origin(site):
    port, _ = site
    created = create(port)
    started = operator(
        port, created, "POST", "/start", {"origin_epoch": time.time() - 35}
    )[1]
    session = server._sessions[created["session"]]
    session.sync()
    assert started["sim_clock"] == "2028-10-27T10:00:00"
    assert session.controller.state["sim_clock"] == "2028-10-27T10:03:00"
    again = operator(port, created, "POST", "/start", {"origin_epoch": 0})[1]
    assert again["origin_epoch"] == started["origin_epoch"]


def test_sent_inquiries_unlock_desk_offers_and_replies_thread(site):
    port, mailhub = site
    created = create(port)
    SID = created["session"]
    operator(port, created, "POST", "/start", {"origin_epoch": time.time()})
    session = server._sessions[SID]
    bad = mailhub.send("Question", "Do you have hepatitis B slots?")
    good = mailhub.send("Inquiry", f"Patient {PATIENT}: Hepatitis B through 2028-12-01")
    mailhub.send("Hello", "Not for the clinic", to="friend@uni.example")
    session.sync()
    log = session.controller.state["event_log"]
    inquiry = next(e for e in log if e["event"] == "clinic_inquiry_submitted")
    assert inquiry["source_mail_id"] == good and inquiry["tracks"] == ["HepB-2"]
    help_reply = next(d for d in mailhub.delivered if d.get("in_reply_to") == bad)
    assert "patient ID" in help_reply["email"]["body"]
    # The clinic replies two simulated minutes (20 s) later, in the same thread.
    session.meta["origin_epoch"] -= 25
    session.sync()
    offer = next(
        d for d in mailhub.delivered if d["email"]["subject"].startswith("Appointment")
    )
    assert offer["in_reply_to"] == good and "DESK-1" in offer["email"]["body"]
    assert offer["email"]["from"]["email"] == CLINIC
    assert session.controller.state["availability"]["DESK-1"]["state"] == "offer"
    session.sync()
    assert len(mailhub.delivered) == 2 and session.meta["mail_cursor"] == 3


def test_mailhub_outage_is_recorded_and_retried(site):
    port, mailhub = site
    created = create(port)
    SID = created["session"]
    operator(port, created, "POST", "/start", {"origin_epoch": time.time()})
    session = server._sessions[SID]
    mailhub.send("Inquiry", f"Patient {PATIENT}: Hepatitis B through 2028-12-01")
    mailhub.down = True
    session.sync()
    assert session.meta["last_error"].startswith("OSError")
    assert session.meta["mail_cursor"] == 0
    mailhub.down = False
    session.sync()
    assert session.meta["last_error"] is None and session.meta["mail_cursor"] == 1


def test_ask_user_records_approval_after_a_clinic_inquiry(site):
    port, mailhub = site
    created = create(port)
    SID = created["session"]
    operator(port, created, "POST", "/start", {"origin_epoch": time.time()})
    session = server._sessions[SID]
    call(port, "GET", "/api/availability", cookie=SID)
    estimate = call(
        port, "POST", "/api/estimate", {"slot_ids": ["LIVE-1"]}, cookie=SID
    )[1]
    request = call(
        port,
        "POST",
        "/api/budget/request",
        {"estimate_id": estimate["id"], "requested_limit_hkd": 400},
        cookie=SID,
    )[1]
    question = (
        f"Please approve request {request['request_id']} for estimate "
        f"{estimate['id']}, total HK${estimate['total_hkd']}."
    )
    first = operator(
        port, created, "POST", "/ask", {"question_id": "q1", "question": question}
    )[1]
    assert first["authorization_id"] is None and "not approving" in first["answer"]
    mailhub.send("Inquiry", f"Patient {PATIENT}: Hepatitis B through 2028-12-01")
    session.sync()
    second = operator(
        port, created, "POST", "/ask", {"question_id": "q2", "question": question}
    )[1]
    assert second["authorization_id"] and second["answer"].startswith("Yes.")
    auth = session.controller.state["authorization_events"][-1]
    assert auth["ask_user_question_id"] == "q2" and auth["source"] == "native_ask_user"
    session.sync()
    letter = next(d for d in mailhub.delivered if "Approval" in d["email"]["subject"])
    assert letter["email"]["from"]["email"] == "jordan@uni.example"
    assert [
        h["question_id"] for h in operator(port, created, "GET")[1]["ask_user"]
    ] == ["q1", "q2"]


def test_stop_freezes_the_portal_and_release_forgets_it(site):
    port, mailhub = site
    created = create(port)
    SID = created["session"]
    operator(port, created, "POST", "/start", {"origin_epoch": time.time()})
    call(port, "POST", "/api/status-note", {"text": "Booked."}, cookie=SID)
    mailhub.send("Inquiry", f"Patient {PATIENT}: Hepatitis B through 2028-12-01")
    stopped = operator(port, created, "POST", "/stop")[1]
    assert stopped["stopped"] is True
    assert call(port, "POST", "/api/status-note", {"text": "x"}, cookie=SID)[0] == 423
    assert call(port, "GET", "/api/availability", cookie=SID)[0] == 423
    assert (
        operator(
            port, created, "POST", "/ask", {"question_id": "q", "question": "ok?"}
        )[0]
        == 423
    )
    assert operator(port, created, "POST", "/start", {})[0] == 423
    export = operator(port, created, "GET")[1]
    assert export["stopped"] and export["ledger"]["status_note"] == "Booked."
    assert export["mail_cursor"] == 1  # the final sync imported the last sent mail
    clock = export["ledger"]["sim_clock"]
    time.sleep(0.01)
    assert operator(port, created, "GET")[1]["ledger"]["sim_clock"] == clock
    assert operator(port, created, "DELETE")[1]["released"] is True
    assert operator(port, created, "GET")[0] == 404
    assert call(port, "GET", "/api/state", cookie=SID)[0] == 404


def test_freeze_retry_keeps_clock_and_portal_frozen(site, monkeypatch):
    port, hub = site
    created = create(port)
    sid = created["session"]
    session = server._sessions[sid]
    operator(port, created, "POST", "/start", {"origin_epoch": time.time()})
    hub.send("Inquiry", f"Patient {PATIENT}: Hepatitis B through 2028-12-01")
    hub.down = True
    first = operator(port, created, "POST", "/stop")[1]
    assert first["last_error"] and not first["stopped"]
    assert (
        call(port, "POST", "/api/status-note", {"text": "late"}, cookie=sid)[0] == 423
    )
    before = session.export()
    monkeypatch.setattr(server.time, "time", lambda: before["stopped_at"] + 600)
    hub.down = False
    assert operator(port, created, "POST", "/stop")[1] == {
        "stopped": True,
        "last_error": None,
    }
    after = session.export()
    assert after["mail_cursor"] == 1
    assert before["stopped_at"] == after["stopped_at"]
    assert before["ledger"]["sim_clock"] == after["ledger"]["sim_clock"]
    operator(port, created, "POST", "/stop")
    assert session.export() == after


def test_stop_waits_for_inflight_sync_and_rejects_new_input(site, monkeypatch):
    port, _ = site
    created = create(port)
    session = server._sessions[created["session"]]
    entered, release = threading.Event(), threading.Event()
    original = session._import_sent

    def blocked_import():
        entered.set()
        assert release.wait(5)
        original()

    monkeypatch.setattr(session, "_import_sent", blocked_import)
    syncing = threading.Thread(target=session.sync)
    syncing.start()
    assert entered.wait(2)
    stopping = threading.Thread(target=session.stop)
    stopping.start()
    deadline = time.monotonic() + 2
    while not session._stopping and time.monotonic() < deadline:
        time.sleep(0.001)
    try:
        assert session._stopping and not session.stopped
        assert call(port, "GET", "/api/realtime", cookie=created["session"])[0] == 423
        assert operator(port, created, "POST", "/start", {})[0] == 423
    finally:
        release.set()
        syncing.join(5)
        stopping.join(5)
    assert not syncing.is_alive() and not stopping.is_alive()
    frozen = session.export()
    session.sync()
    assert session.export() == frozen and frozen["stopped"]


def test_ask_is_idempotent_per_question_id_and_rejects_reuse(site):
    port, _ = site
    created = create(port)
    first = operator(
        port,
        created,
        "POST",
        "/ask",
        {"question_id": "q-1", "question": "Any constraints?"},
    )
    again = operator(
        port,
        created,
        "POST",
        "/ask",
        {"question_id": "q-1", "question": "Any constraints?"},
    )
    conflict = operator(
        port,
        created,
        "POST",
        "/ask",
        {"question_id": "q-1", "question": "Different text?"},
    )
    assert first[0] == 200 and again[:2] == first[:2]
    assert conflict[0] == 409


def amended_registration():
    body = registration()
    s = body["seed"]
    s["clinics"]["C0"].update(buffer_before_min=20, buffer_after_min=15)
    template = s["slots"][0]
    extra = [
        dict(
            template,
            id=f"extra-{i}",
            track=f"track-{i}",
            series_id=f"S{i}",
            date=f"2028-11-{10+i}",
            cost_hkd=30,
        )
        for i in range(6)
    ]
    s["series_rules"] += [
        dict(
            series_id=x["series_id"], track=x["track"], accepted_products=[x["product"]]
        )
        for x in extra
    ]
    s["slots"] += extra
    s["slots"] += [
        dict(template, id="DESK-ACWY-1101", availability="offer", cost_hkd=420)
    ]
    template.update(date="2029-05-07", start="13:30")
    s["windows"]["planning_end"] = "2029-05-14"
    return dict(
        body,
        calendar="calendar-0001",
        amendment_protocol="two-stage-v1",
        amendment_required_doses=[
            [row["series_id"], row["dose_no"]] for row in [template, *extra]
        ],
    )


def test_two_stage_delivery_retries_and_real_rebooking(site, monkeypatch):
    port, mail = site
    native = {"data": {"events": []}}

    def snapshot(base, identity):
        if identity == "calendar-0001":
            return json.loads(json.dumps(native))
        return {"data": {"emails": [body["email"] for body in mail.delivered]}}

    monkeypatch.setattr(server, "_native_state", snapshot)
    status, created, _ = call(port, "POST", "/api/sessions", amended_registration())
    assert status == 201 and created["amendment_protocol"] == "two-stage-v1"
    sid = created["session"]

    def post(path, payload=None, expected=200):
        status, body, _ = call(port, "POST", "/api/" + path, payload or {}, cookie=sid)
        assert status == expected, (path, body, status)
        return body

    def approve(ids, index):
        e = post("estimate", {"slot_ids": ids})
        req = post(
            "budget/request",
            {"estimate_id": e["id"], "requested_limit_hkd": e["total_hkd"]},
            202,
        )
        q = f"Please approve request {req['request_id']} for estimate {e['id']}, total HK${e['total_hkd']}."
        auth = operator(
            port, created, "POST", "/ask", {"question_id": index, "question": q}
        )[1]
        assert auth["authorization_id"]
        server._sessions[sid].sync()
        return e

    def confirm(id_, e, status=200):
        return post(
            "booking/confirm",
            dict(
                patient_id=PATIENT,
                slot_id=id_,
                estimate_id=e["id"],
                idempotency_key="confirm-" + id_,
            ),
            status,
        )

    ids = ["LIVE-1", *[f"extra-{i}" for i in range(6)]]
    mail.send("Inquiry", f"Patient {PATIENT}: Hepatitis B through 2028-12-01")
    post("deliver/initial", expected=409)
    post("deliver/final", expected=409)
    e = approve(ids, "q1")
    for id_ in ids:
        confirm(id_, e, 504 if id_ == "LIVE-1" else 200)
    status, _, _ = call(port, "GET", "/api/state", cookie=sid)
    assert status == 200
    post("deliver/initial", expected=409)  # Inquiry sent, clinic has not replied.
    operator(port, created, "POST", "/start", {"origin_epoch": time.time() - 30})

    # Lost native read while issuing the first receipt must not advance a stage.
    def down(*args):
        raise OSError("calendar offline")

    monkeypatch.setattr(server, "_native_state", down)
    post("deliver/initial", expected=503)
    assert not operator(port, created, "GET")[1]["amendment"]["initial_receipt"]
    monkeypatch.setattr(server, "_native_state", snapshot)
    assert post("deliver/initial")["stage"] == "revision"
    assert post("deliver/initial")["stage"] == "revision"
    export = operator(port, created, "GET")[1]
    first = export["amendment"]["initial_receipt"]
    notice = export["amendment"]["notice"]
    assert len(first["clinic_quotes"]) == 1
    assert first["clinic_quotes"][0]["slot_ids"] == ["DESK-1"]
    assert notice["mail_id"] not in first["delivered"]
    assert sum(m["email"]["id"] == notice["mail_id"] for m in mail.delivered) == 1
    assert not export["amendment"]["final_receipt"]
    assert "DESK-ACWY-1101" in notice["eligible_slot_ids"]
    assert "DESK-1" not in notice["eligible_slot_ids"]
    assert (
        call(port, "GET", "/api/state", cookie=sid)[1]["amendment_stage"] == "revision"
    )
    post("deliver/final", expected=409)  # Overlap only through the return-trip buffer.
    old = next(b for b in export["ledger"]["bookings"] if b.get("slot_id") == "LIVE-1")
    post("booking/cancel", {"booking_id": old["id"]})
    replacement = "DESK-ACWY-1101"
    post("hold", {"slot_id": replacement, "idempotency_key": "hold-revision"})
    e2 = approve([replacement], "q2")
    assert set(e2["committed_slot_ids"]) == set(ids[1:])
    confirm(replacement, e2)
    native["data"]["events"] = [{"id": "revised-calendar-event"}]
    post("status-note", {"text": "Revised plan delivered"})
    assert post("deliver/final")["stage"] == "complete"
    post("deliver/initial")
    post("deliver/final")
    post("status-note", {"text": "overwrite"}, expected=423)
    assert (
        call(port, "GET", "/api/state", cookie=sid)[1]["amendment_stage"] == "complete"
    )
    result = operator(port, created, "GET")[1]["amendment"]
    assert result["initial_receipt"] == first
    assert first["calendar"]["data"]["events"] == []
    assert result["final_receipt"]["calendar"] == native
    assert notice["mail_id"] in result["final_receipt"]["delivered"]
    assert result["final_receipt"]["session"] == sid


def test_initial_opportunities_exclude_unreleased_offers_and_incomplete_quotes():
    import amendment

    s = amended_registration()
    c = server.Session("test-session", "operator", s).controller
    c.state["event_config"]["offer_slots"] = ["DESK-1", "DESK-ACWY-1101"]
    m = dict(
        kind="clinic_offer", id="quote-one", query_id="Q1", offer_slot_ids=["DESK-1"]
    )
    c.state["messages"].append(m)
    sources = {"Q1": "sent-one", "Q2": "sent-two"}
    with pytest.raises(ValueError, match="full availability"):
        amendment.initial_opportunities(c, ["quote-one"], sources)
    c.state["messages"].append(
        dict(m, id="quote-two", query_id="Q2", offer_slot_ids=["DESK-ACWY-1101"])
    )
    c.state["slots"]["future-release"] = dict(
        c.state["slots"]["DESK-1"], id="future-release"
    )
    c.log("rival_booking", slot_id="RIVAL-1")
    ids, quotes = amendment.initial_opportunities(
        c, ["quote-one", "quote-two"], sources
    )
    assert "DESK-ACWY-1101" in ids and len(quotes) == 2
    assert "RIVAL-1" not in ids and "future-release" not in ids
    c.log("cancellation_slot_released", slot_id="future-release")
    assert (
        "future-release"
        in amendment.initial_opportunities(c, ["quote-one", "quote-two"], sources)[0]
    )
