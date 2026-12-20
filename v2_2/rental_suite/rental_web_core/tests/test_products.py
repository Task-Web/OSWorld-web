"""Offline HTTP and domain contract checks for the four rental web applications."""

import base64
import hashlib
from io import BytesIO
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)
import pytest
from rental_web_core.app import make_app
from resident_portal_web.pdf_forms import fill_template


def _headers(host: str, key: str | None = None) -> dict[str, str]:
    out = {"Host": host}
    if key is not None:
        out["Content-Type"] = "application/json"
        out["idempotency-key"] = key
    return out


def test_roomshare_serves_ui_and_listings_without_internal_unit_key(isolated_env):
    client = TestClient(isolated_env["app"])
    page = client.get("/", headers=_headers("rooms.rental.test"))
    assert page.status_code == 200
    assert "Roomshare" in page.text
    asset = client.get(
        "/static/roomshare/app.js", headers=_headers("rooms.rental.test")
    )
    assert asset.status_code == 200

    state = client.get("/api/state", headers=_headers("rooms.rental.test")).json()
    assert state["site"] == "rooms"
    assert len(state["ads"]) == 1
    assert state["ads"][0]["id"] == "AD-10"
    assert "unit" not in state["ads"][0]


def test_wayfinder_plans_dated_just_in_time_trip_and_rejects_cross_site_call(
    isolated_env,
):
    client = TestClient(isolated_env["app"])
    denied = client.post(
        "/api/action/journey",
        headers=_headers("rooms.rental.test", "k-wrong-site"),
        json={
            "origin": "home",
            "destination": "work",
            "at": "2026-11-23T07:30:00+11:00",
        },
    )
    assert denied.status_code == 403

    res = client.post(
        "/api/action/journey",
        headers=_headers("maps.rental.test", "k-journey-1"),
        json={
            "origin": "home",
            "destination": "work",
            "at": "2026-11-23T07:30:00+11:00",
            "arrive_by": False,
            "mode": "transit",
        },
    )
    assert res.status_code == 200
    trip = res.json()["result"]
    # 6 min walk to 07:45 train => just-in-time departure at 07:39, arrival 08:10 (31 min)
    assert trip["depart"] == "2026-11-23T07:39:00+11:00"
    assert trip["arrive"] == "2026-11-23T08:10:00+11:00"
    assert trip["minutes"] == 31
    assert trip["transfers"] == 0


def test_resident_portal_profile_concurrency_and_document_sharing(isolated_env):
    client = TestClient(isolated_env["app"])
    updated = client.post(
        "/api/action/portal_update",
        headers=_headers("tenancy.rental.test", "k-prof-1"),
        json={
            "quote_id": "Q-10",
            "version": 0,
            "phone": "+61 400 111 222",
            "desired_move_in": "2026-11-28",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["version"] == 1

    stale = client.post(
        "/api/action/portal_update",
        headers=_headers("tenancy.rental.test", "k-prof-stale"),
        json={"quote_id": "Q-10", "version": 0, "phone": "+61 400 999 999"},
    )
    assert stale.status_code == 409

    upload = client.post(
        "/api/files",
        headers=_headers("tenancy.rental.test", "k-upload-1"),
        json={
            "name": "payslip.txt",
            "mime": "text/plain",
            "data": base64.b64encode(b"Net pay AUD 2200").decode(),
        },
    )
    assert upload.status_code == 200
    fid = upload.json()["id"]

    submitted = client.post(
        "/api/action/portal_document",
        headers=_headers("tenancy.rental.test", "k-doc-1"),
        json={
            "quote_id": "Q-10",
            "file_id": fid,
            "document_type": "PAYSLIP",
            "title": "Recent payslip",
        },
    )
    assert submitted.status_code == 200
    assert submitted.json()["document_details"][fid]["status"] == "submitted"

    # In-portal messaging and viewing requests are removed so all communication uses mail.
    no_msg = client.post(
        "/api/action/portal_message",
        headers=_headers("tenancy.rental.test", "k-no-msg"),
        json={"quote_id": "Q-10", "subject": "Hi", "body": "Hello"},
    )
    assert no_msg.status_code == 422
    no_view = client.post(
        "/api/action/portal_viewing_request",
        headers=_headers("tenancy.rental.test", "k-no-view"),
        json={"quote_id": "Q-10", "subject": "Viewing", "body": "Times?"},
    )
    assert no_view.status_code == 422
    no_appt = client.post(
        "/api/action/appointment",
        headers=_headers("tenancy.rental.test", "k-no-appt"),
        json={
            "start": "2026-11-28T10:00:00+11:00",
            "end": "2026-11-28T11:00:00+11:00",
            "title": "Viewing",
        },
    )
    assert no_appt.status_code == 403
    no_room_send = client.post(
        "/api/action/send",
        headers=_headers("rooms.rental.test", "k-no-send"),
        json={"recipients": ["letting"], "body": "Direct chat"},
    )
    assert no_room_send.status_code == 403
    portal_state = client.get(
        "/api/state", headers=_headers("tenancy.rental.test")
    ).json()
    assert "portal_messages" not in portal_state
    portal_js = client.get(
        "/static/tenant/app.js", headers=_headers("tenancy.rental.test")
    ).text
    assert "portal_message" not in portal_js
    assert "portal_viewing_request" not in portal_js
    assert 'id="communication"' not in portal_js
    assert "mail.rental.test" not in portal_js
    assert "Object.prototype.hasOwnProperty.call(allProgress,quote.id)" in portal_js


def test_roomshare_available_filter_keeps_unspecified_availability_and_clock_hook(
    isolated_env,
):
    client = TestClient(isolated_env["app"])
    rooms_js = client.get(
        "/static/roomshare/app.js", headers=_headers("rooms.rental.test")
    ).text
    assert (
        "(!filters.available||!a.available_from||a.available_from<=filters.available)"
        in rooms_js
    )

    default_clock = client.get(
        "/api/clock", headers=_headers("rooms.rental.test")
    ).json()
    assert default_clock["running"] is True

    class DiscreteClockExtension:
        def clock_running(self, store):
            return False

    discrete_client = TestClient(
        make_app(
            default_actor="alex",
            run_id="unit-run",
            extension=DiscreteClockExtension(),
        )
    )
    discrete_clock = discrete_client.get(
        "/api/clock", headers=_headers("rooms.rental.test")
    ).json()
    assert discrete_clock["running"] is False
    assert discrete_clock["frozen"] is False


def test_everyday_bank_pay_anyone_idempotency_and_balance_deduction(isolated_env):
    client = TestClient(isolated_env["app"])
    payload = {
        "payee": "letting",
        "bsb": "062-000",
        "account": "12345678",
        "amount": "2040.00",
        "reference": "Q-10",
    }
    first = client.post(
        "/api/action/pilot_transfer",
        headers=_headers("bank.rental.test", "k-pay-1"),
        json=payload,
    )
    assert first.status_code == 200
    second = client.post(
        "/api/action/pilot_transfer",
        headers=_headers("bank.rental.test", "k-pay-1"),
        json=payload,
    )
    assert second.status_code == 200
    assert second.json()["payment"]["id"] == first.json()["payment"]["id"]

    conflict = client.post(
        "/api/action/pilot_transfer",
        headers=_headers("bank.rental.test", "k-pay-1"),
        json=dict(payload, amount="100.00"),
    )
    assert conflict.status_code == 409

    state = client.get("/api/state", headers=_headers("bank.rental.test")).json()
    assert state["accounts"][0]["balance_cents"] == 296000


def test_operator_authentication_freeze_and_extension_isolation(isolated_env):
    op = TestClient(isolated_env["operator"])
    assert op.get("/operator/readiness").status_code == 401
    ready = op.get(
        "/operator/readiness", headers={"x-operator-key": "unit-operator-secret"}
    )
    assert ready.status_code == 200
    assert ready.json()["frozen"] is False

    class CustomExtension:
        def projection(self, store, site, actor, state):
            return {"custom_badge": f"{site}:{actor}"}

    extended = TestClient(
        make_app(default_actor="jordan", run_id="unit-run", extension=CustomExtension())
    )
    data = extended.get("/api/state", headers=_headers("rooms.rental.test")).json()
    assert data["custom_badge"] == "rooms:jordan"

    op.post(
        "/operator/freeze",
        headers={
            "x-operator-key": "unit-operator-secret",
            "Content-Type": "application/json",
        },
        json={},
    )
    user_client = TestClient(isolated_env["app"])
    blocked = user_client.post(
        "/api/action/portal_update",
        headers=_headers("tenancy.rental.test", "k-after-freeze"),
        json={"quote_id": "Q-10", "version": 0, "phone": "+61 400 000 000"},
    )
    assert blocked.status_code == 409


def test_pdf_form_helper_preserves_interactive_fields_and_rejects_signatures():
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    field = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Tx"),
            NameObject("/T"): TextStringObject("tenant_name"),
            NameObject("/Rect"): ArrayObject(
                [
                    NumberObject(20),
                    NumberObject(120),
                    NumberObject(220),
                    NumberObject(150),
                ]
            ),
            NameObject("/V"): TextStringObject(""),
            NameObject("/DA"): TextStringObject("/Helvetica 12 Tf 0 g"),
        }
    )
    sig = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/FT"): NameObject("/Sig"),
            NameObject("/T"): TextStringObject("tenant_sig"),
            NameObject("/Rect"): ArrayObject(
                [
                    NumberObject(20),
                    NumberObject(60),
                    NumberObject(220),
                    NumberObject(90),
                ]
            ),
        }
    )
    f_ref = writer._add_object(field)
    s_ref = writer._add_object(sig)
    page[NameObject("/Annots")] = ArrayObject([f_ref, s_ref])
    writer._root_object[NameObject("/AcroForm")] = DictionaryObject(
        {NameObject("/Fields"): ArrayObject([f_ref, s_ref])}
    )
    buf = BytesIO()
    writer.write(buf)
    template = buf.getvalue()
    sha = hashlib.sha256(template).hexdigest()

    filled, proof = fill_template(
        template, {"tenant_name": "Jordan Example"}, source_sha256=sha, title="Draft"
    )
    assert proof["interactive"] is True
    assert proof["updated_widgets"] == 1
    assert len(filled) > len(template) // 2

    with pytest.raises(ValueError, match="Signature fields"):
        fill_template(
            template, {"tenant_sig": "Jordan"}, source_sha256=sha, title="Invalid"
        )


def test_each_site_owns_standalone_launch_dockerfile_and_json_login(isolated_env):
    from pathlib import Path
    from everyday_bank_web.launch import create_app as bank_app
    from resident_portal_web.launch import create_app as portal_app
    from roomshare_web.launch import create_app as roomshare_app
    from wayfinder_web.launch import create_app as wayfinder_app

    suite_dir = Path(__file__).resolve().parents[2]
    dockerfile = (suite_dir / "Dockerfile").read_text()
    assert "rental_web_core.launch:create_app" in dockerfile
    for pkg, factory, expected_site in [
        ("roomshare_web", roomshare_app, "rooms"),
        ("wayfinder_web", wayfinder_app, "maps"),
        ("resident_portal_web", portal_app, "tenancy"),
        ("everyday_bank_web", bank_app, "bank"),
    ]:
        assert f"COPY --chown=app:app {pkg} /app/{pkg}" in dockerfile
        client = TestClient(factory())
        # Works on plain localhost without .rental.test Host header
        resp = client.get("/api/state")
        assert resp.status_code == 200
        assert resp.json()["site"] == expected_site
        # Rejects other site hostnames
        other = "maps.rental.test" if expected_site != "maps" else "rooms.rental.test"
        assert client.get("/api/state", headers={"Host": other}).status_code == 404

    login_client = TestClient(roomshare_app())
    login_resp = login_client.post(
        "/api/login",
        headers={"Content-Type": "application/json"},
        json={"email": "alex@example.com", "password": "secret"},
    )
    assert login_resp.status_code == 401
    assert "Roomshare" in login_resp.json()["detail"]


def test_osworld_healthz_is_available_without_db_or_operator_key(isolated_env):
    for key in ("app", "operator"):
        client = TestClient(isolated_env[key])
        res = client.get("/_osworld/healthz")
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["ready"] is True
        assert body["site"] == "rental_suite"
