"""Offline UI, routing, upload-binding, and link hygiene tests for Resident Portal."""

from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import insert

import rental_web_core.db as db
from resident_portal_web.launch import create_app


WEB_DIR = Path(__file__).resolve().parents[1] / "web"


def _setup_db(tmp_path, monkeypatch, with_quote=False):
    url = "sqlite:///" + str(tmp_path / "resident_portal_ui.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RENTAL_RUN", "portal-ui-run")
    monkeypatch.setenv("RENTAL_ACTOR", "alex")
    db.configure_engine(url)
    db.migrate()
    with db.engine.begin() as conn:
        conn.execute(
            insert(db.runs).values(
                id="portal-ui-run",
                revision=0,
                clock="2026-11-23T07:30:00+11:00",
                frozen=0,
            )
        )
    with db.transaction("portal-ui-run", mutable=True) as s:
        s.put(
            "person",
            {
                "name": "Alex Morgan",
                "email": "alex@postbox.rental.test",
                "roles": ["Applicant"],
            },
            id="alex",
        )
        s.put(
            "person",
            {
                "name": "Harbor Letting",
                "email": "letting@harbor.rental.test",
                "roles": ["Letting agent"],
            },
            id="letting",
        )
        if with_quote:
            s.put(
                "quote",
                {
                    "owner": "alex",
                    "issuer": "letting",
                    "unit": "U-10",
                    "unit_label": "10 Station Street",
                    "rent_week": 340,
                    "term_weeks": 26,
                    "deposit_cents": 136000,
                    "advance_cents": 68000,
                    "status": "offered",
                    "start": "2026-11-28",
                    "valid_until": "2026-11-30T17:00:00+11:00",
                    "released": True,
                },
                id="Q-10",
            )


def test_resident_portal_static_assets_have_no_http_links_spoilers_or_csp_violations():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    for name, content in [("index.html", html), ("style.css", css), ("app.js", js)]:
        assert "http://" not in content, f"Plaintext http:// found in {name}"
        assert "https://" not in content, f"External https:// URL found in {name}"
        assert "harbor.rental.test" not in content, f"Cross-site harbor link in {name}"
        assert "mail.rental.test" not in content, f"Cross-site mail link in {name}"

    # Strict CSP forbids inline style attributes and inline event handlers
    assert "style=" not in html
    assert "onclick=" not in html
    assert "style=" not in js
    assert "onclick=" not in js

    # Tenant-oriented header strap (not landlord/letting agent copy)
    assert "RESIDENT APPLICATION PORTAL" in html
    assert "LANDLORDS, LETTING AGENTS" not in html

    # No premature checklist, 5-step walkthrough, or multi-quote bypass table on landing
    assert "/checklist" not in html and "/checklist" not in js
    assert "/how-it-works" not in html and "/how-it-works" not in js
    assert "renderChecklist" not in js
    assert "renderHowItWorks" not in js
    assert "quote-list" not in js
    assert "pipeline preview" not in js
    landing_start = js.index("function renderLanding(")
    landing_end = js.index("function renderProfile(")
    landing_src = js[landing_start:landing_end]
    for spoiler in ("Photo ID", "Payslip", "Bank Statement", "move-in date", "phone number", "quote-item"):
        assert spoiler.lower() not in landing_src.lower(), f"Landing leaks '{spoiler}'"

    # Required frontend contracts and forbidden features
    assert "Object.prototype.hasOwnProperty.call(allProgress,quote.id)" in js
    assert 'id="lookup-form"' in js
    assert 'id="application-ref"' in js
    assert 'id="move-form"' in js
    assert 'id="document-form"' in js
    assert 'id="phone-form"' in js
    assert "portal_message" not in js
    assert "portal_viewing_request" not in js
    assert 'id="communication"' not in js

    # Upload synchronously captures targetQuoteId to eliminate cross-application race
    doc_handler = js[js.index("$('document-form').onsubmit"):]
    assert "const targetQuoteId = quote?.id;" in doc_handler
    assert "}, 'Your document has been submitted for review.', targetQuoteId);" in doc_handler
    assert "async function submit(kind, data, success, targetQuoteId = quote?.id)" in js
    assert "{ quote_id: targetQuoteId, ...data }" in js

    # Success/info notices auto-dismiss after 4.5s; error notices persist until dismissed or next action
    assert 'id="notice" role="status" aria-live="polite"' in html
    assert "NOTICE_TTL_MS = 4500" in js
    assert "Dismiss notification" in js
    assert "notice-close" in js
    assert "if (!isError) {\n    noticeTimer = setTimeout(clearNotice, NOTICE_TTL_MS);\n  }" in js
    assert "notice(error.message, 'error')" in js
    assert "#notice.notice-error:not(:empty)" in css
    assert ".notice-close" in css


def test_resident_portal_routes_and_state_work_empty_and_with_quote(
    tmp_path, monkeypatch
):
    _setup_db(tmp_path, monkeypatch, with_quote=False)
    client = TestClient(create_app())

    for route in [
        "/",
        "/portal",
        "/portal?quote=Q-10",
        "/applications/Q-10",
        "/settings",
    ]:
        resp = client.get(route)
        assert resp.status_code == 200, route
        assert "Resident Portal" in resp.text
        assert "http://" not in resp.text
        assert "default-src 'self'" in resp.headers.get("content-security-policy", "")

    for asset in ["/static/tenant/style.css", "/static/tenant/app.js"]:
        resp = client.get(asset)
        assert resp.status_code == 200, asset

    empty_state = client.get("/api/state").json()
    assert empty_state["site"] == "tenancy"
    assert empty_state["quotes"] == []

    quoted_dir = tmp_path / "with_quote"
    quoted_dir.mkdir(exist_ok=True)
    _setup_db(quoted_dir, monkeypatch, with_quote=True)
    quoted_client = TestClient(create_app())
    quoted_state = quoted_client.get("/api/state").json()
    assert len(quoted_state["quotes"]) == 1
    assert quoted_state["quotes"][0]["id"] == "Q-10"
