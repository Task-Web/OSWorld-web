"""Tests for Outmail (/mail and /calendar) static assets and UI contracts."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool
import pytest

from workplace_core import db, extensions
from workplace_core.app import make_app


@pytest.fixture
def outmail_client(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    monkeypatch.setattr(db, "engine", engine)
    db.meta.create_all(engine)
    token = extensions.bind(None)
    with engine.begin() as connection:
        connection.execute(
            insert(db.runs).values(
                id="development", revision=0, clock="2027-04-12T09:00:00+00:00", frozen=0
            )
        )
        store = db.Store(connection, "development")
        for actor, department in [("lee", "design"), ("noor", "studio")]:
            store.put(
                "user",
                dict(
                    name=actor.title(),
                    email=actor + "@example.test",
                    department=department,
                    roles=[],
                ),
                id=actor,
            )
        for department in ["design", "studio"]:
            store.put(
                "department",
                dict(name=department.title(), approvers=[], budget_cents=100000),
                id=department,
            )
    yield TestClient(make_app("lee"))
    extensions.reset(token)
    engine.dispose()


def test_outmail_static_assets_and_layout_contracts(outmail_client):
    css_resp = outmail_client.get("/static/outmail.css")
    assert css_resp.status_code == 200
    css = css_resp.text
    assert "#app.mail .mail-card-time" in css
    assert "white-space: nowrap" in css
    assert "repeat(7, minmax(0, 1fr))" in css
    assert "dialog.outmail-event-dialog" in css
    assert ".people-picker-list" in css

    mail_js = outmail_client.get("/static/mail.js").text
    assert "/static/outmail.css" in mail_js
    assert "mailitem-head" in mail_js
    assert "mail-card-time" in mail_js

    cal_js = outmail_client.get("/static/calendar.js").text
    assert "/static/outmail.css" in cal_js
    assert "function calendarGrid(" in cal_js
    assert "function calendarPeoplePicker(" in cal_js
    assert "Search by name, email, or department" in cal_js
    assert 'name="${esc(fieldName)}"' in cal_js
    assert "outmail-event-dialog" in cal_js
    # Pressing Enter in the People search input prevents form submit without auto-toggling a contact.
    kd_start = cal_js.index("searchEl.onkeydown=")
    kd_end = cal_js.index("clearEl.onclick=", kd_start)
    kd_block = cal_js[kd_start:kd_end]
    assert "e.preventDefault()" in kd_block
    assert "togglePerson" not in kd_block
