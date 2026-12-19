"""Unit tests for Visitors frontend assets, layout guardrails, and guest registration flow."""

import base64
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from visitors_web import guest as guest_portal
from workplace_core import db, extensions
from workplace_core.app import make_app


@pytest.fixture
def visitors_workspace(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    monkeypatch.setattr(db, "engine", engine)
    db.meta.create_all(engine)
    token = extensions.bind(None)
    with engine.begin() as connection:
        connection.execute(
            insert(db.runs).values(
                id="development",
                revision=0,
                clock="2027-04-12T09:00:00+00:00",
                frozen=0,
            )
        )
        store = db.Store(connection, "development")
        for actor, roles, department in [
            ("lee", [], "design"),
            ("reception", ["reception"], "operations"),
        ]:
            store.put(
                "user",
                dict(
                    name=actor.title(),
                    email=actor + "@example.test",
                    department=department,
                    roles=roles,
                ),
                id=actor,
            )
        store.put(
            "workplace_branding",
            dict(organization="Northstar University", reception="North Reception"),
            id="default",
        )
    yield engine
    extensions.reset(token)
    engine.dispose()


def _action(client, kind, data):
    return client.post(
        "/api/action/" + kind,
        json=data,
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )


def test_visitors_static_assets_navigation_and_empty_states(visitors_workspace):
    browser = TestClient(make_app("lee"))

    assert browser.get("/visitors").status_code == 200
    js_res = browser.get("/static/visitors.js")
    css_res = browser.get("/static/visitors.css")
    assert js_res.status_code == 200
    assert css_res.status_code == 200

    js = js_res.text
    css = css_res.text

    # 100% offline: no external URLs or remote font imports
    for asset_text in (js, css):
        assert "http://" not in asset_text
        assert "https://" not in asset_text
        assert "@import" not in asset_text

    # Single primary navigation in sidebar with active state; no duplicate visitor-tabs in main pane
    assert "function visitorsSidebar()" in js
    assert 'aria-current="page"' in js
    assert "visitor-tabs" not in js

    # Distinct status filter sub-tabs, columns, and semantic empty states for Visitor log vs Invites
    assert "All visits" in js and "Signed in" in js and "Signed out" in js
    assert "All invites" in js and "Not registered" in js and "Ready to sign in" in js
    assert "Sign-in / Sign-out" in js and "Visit status" in js
    assert "Expected arrival" in js and "Registration status" in js
    assert "No signed-in visitors yet" in js
    assert "No invitations scheduled" in js
    assert js.count("btn('Invite visitor', 'visitor')") == 1
    assert 'data-action="visitor"' not in js
    assert "Create invitation" not in js
    assert "Go to Invites" in js

    # Date filter preserves scheduled arrival date semantics; upcoming invite count excludes canceled invites
    assert "function isUpcomingInvite(" in js
    assert "allVisitors.filter(isUpcomingInvite).length" in js
    assert "v.check_in || v.arrival" not in js

    # No forced horizontal table overflow
    assert ".visitors .v-table-card table" in css
    assert "min-width: 0;" in css
    assert "dialog.visitor-dialog table" in css


def test_visitors_invite_guest_registration_and_checkin_lifecycle(visitors_workspace):
    host = TestClient(make_app("lee"))
    desk = TestClient(make_app("reception"))
    guest = TestClient(guest_portal.app)

    # Create a standard business-meeting invitation
    res = _action(
        host,
        "visitor/invite",
        dict(
            visitor_type="Business meeting",
            name="Maya Patel",
            email="maya@rivergate.example",
            host="lee",
            company="Rivergate Systems",
            arrival="2027-04-12T10:00:00Z",
            private_note="Escort to North Reception desk",
            send_email=True,
        ),
    )
    assert res.status_code == 200
    visit = res.json()
    assert visit["status"] == "invited"
    token = visit["registration_token"]

    # Guest standalone portal serves offline assets and valid registration data
    page = guest.get(f"/register/{token}")
    assert page.status_code == 200
    assert "/static/guest.css" in page.text
    assert "/static/guest.js" in page.text
    assert guest.get("/static/guest.css").status_code == 200
    assert guest.get("/static/guest.js").status_code == 200

    # Invalid token fails gracefully with 404
    assert guest.get("/api/registration/invalid-token").status_code == 404

    reg_view = guest.get(f"/api/registration/{token}")
    assert reg_view.status_code == 200
    reg = reg_view.json()
    assert reg["organization"] == "Northstar University"
    assert reg["location"] == "North Reception"
    assert reg["registered"] is False

    # Guest completes registration -> status becomes preregistered
    done = guest.post(
        f"/api/registration/{token}",
        json=dict(
            version=reg["version"],
            name="Maya Patel",
            company="Rivergate Systems",
        ),
    )
    assert done.status_code == 200
    assert done.json()["registered"] is True

    # Reception signs visitor in and out
    state_v = next(
        v for v in desk.get("/api/state").json()["visitors"] if v["id"] == visit["id"]
    )
    assert state_v["status"] == "preregistered"

    checked_in = _action(
        desk,
        "visitor/action",
        dict(id=visit["id"], version=state_v["version"], action="check_in"),
    )
    assert checked_in.status_code == 200
    assert checked_in.json()["status"] == "checked_in"
    assert checked_in.json().get("check_in")

    checked_out = _action(
        desk,
        "visitor/action",
        dict(
            id=visit["id"],
            version=checked_in.json()["version"],
            action="check_out",
        ),
    )
    assert checked_out.status_code == 200
    assert checked_out.json()["status"] == "checked_out"
    assert checked_out.json().get("check_out")

    # Registration link is no longer available after check-in/check-out
    assert guest.get(f"/api/registration/{token}").status_code == 410


def test_contractor_document_upload_via_guest_portal(visitors_workspace):
    host = TestClient(make_app("lee"))
    guest = TestClient(guest_portal.app)

    res = _action(
        host,
        "visitor/invite",
        dict(
            visitor_type="Contractor",
            name="Devon Brooks",
            email="devon@northfield.example",
            host="lee",
            company="Northfield Electrical",
            arrival="2027-04-12T11:30:00Z",
            private_note="Needs contractor pass",
            send_email=True,
        ),
    )
    assert res.status_code == 200
    visit = res.json()
    token = visit["registration_token"]
    assert sorted(visit["required_documents"]) == [
        "Insurance certificate",
        "Safety induction",
    ]

    reg = guest.get(f"/api/registration/{token}").json()
    uploaded = guest.post(
        f"/api/registration/{token}/file",
        json=dict(
            version=reg["version"],
            document_type="Insurance certificate",
            name="insurance.pdf",
            mime="application/pdf",
            base64=base64.b64encode(b"%PDF-1.4 sample").decode(),
        ),
    )
    assert uploaded.status_code == 200
    assert uploaded.json()["documents"]["Insurance certificate"]["status"] == "pending"
