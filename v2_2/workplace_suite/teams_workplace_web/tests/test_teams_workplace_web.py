"""Unit tests for Teams Workplace UI assets, layout contracts, and chat/activity/calls APIs."""

import base64
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from workplace_core import db, extensions
from workplace_core.app import make_app


@pytest.fixture
def teams_workspace(monkeypatch):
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
                clock="2026-11-02T09:00:00+00:00",
                frozen=0,
            )
        )
        store = db.Store(connection, "development")
        for uid, name, dept, roles in [
            ("alex", "Alex Chen", "computing", []),
            ("sam", "Sam Walker", "operations", ["facilities"]),
            ("blair", "Blair Lin", "engineering", []),
        ]:
            store.put(
                "user",
                dict(
                    name=name,
                    email=f"{uid}@northstar.example",
                    department=dept,
                    roles=roles,
                ),
                id=uid,
            )
        store.put(
            "channel",
            dict(name="Facilities desk", members=["alex", "sam", "blair"], owner="sam"),
            id="facilities-desk",
        )
    yield engine
    extensions.reset(token)
    engine.dispose()


def client(actor):
    return TestClient(make_app(actor))


def action(browser, kind, data):
    return browser.post(
        "/api/action/" + kind,
        json=data,
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )


def test_teams_static_assets_and_layout_rules(teams_workspace):
    browser = client("alex")

    css_resp = browser.get("/static/teams.css")
    assert css_resp.status_code == 200
    css = css_resp.text
    assert ".chat:has(.teams-activity) > .workspace > .sidebar" in css
    assert ".chat:has(.teams-calls) > .workspace > .sidebar" in css
    assert ".chat:has(.org-apps) > .workspace > .sidebar" in css
    assert ".chat:has(.teams-shared) > .workspace > .sidebar" in css
    assert ".chat .teams-table-wrap table" in css
    assert "min-width: 0;" in css
    assert ".chat .teams-rail-date" in css
    # OneDrive (.drive-page) owns its own sidebar and must not be hidden.
    assert ".drive-page" not in css

    teams_js = browser.get("/static/teams.js").text
    assert "/static/teams.css" in teams_js
    assert "teams-rail-date" in teams_js
    assert "What appears in Activity" in teams_js
    assert "Go to Chat" in teams_js
    assert "data-activity-open-unread" in teams_js
    assert "data-chat-notification" in teams_js

    chat_js = browser.get("/static/chat.js").text
    assert "teams-shared-table" in chat_js
    assert "?download=1" in chat_js
    assert "No files have been shared in this conversation yet." in chat_js
    assert "No shared files match your search." in chat_js
    assert "data-chat-clear-search" in chat_js

    calls_js = browser.get("/static/calls.js").text
    assert "teams-calls-table" in calls_js
    assert 'data-call-dial="audio"' in calls_js
    assert 'data-call-dial="video"' in calls_js
    assert "data-call-add-speed" in calls_js


def test_chat_attachment_activity_mention_and_calls_contracts(teams_workspace):
    alex = client("alex")
    sam = client("sam")

    # Upload and share a file in chat, mentioning Alex so an Activity item is created.
    raw = b"Handover window: 11:30-12:15 UTC\n"
    uploaded = sam.post(
        "/api/files",
        json=dict(
            name="desk-handover-1105.txt",
            mime="text/plain",
            base64=base64.b64encode(raw).decode(),
        ),
    )
    assert uploaded.status_code == 200
    fid = uploaded.json()["id"]

    sent = action(
        sam,
        "chat/send",
        dict(
            channel="facilities-desk",
            body="@Alex Chen Please review the attached handover note.",
            mentions=["alex"],
            attachments=[fid],
        ),
    )
    assert sent.status_code == 200

    # Alex can download via both /api/files/{id} and /api/files/{id}?download=1.
    r_inline = alex.get(f"/api/files/{fid}")
    r_dl = alex.get(f"/api/files/{fid}?download=1")
    assert r_inline.status_code == 200 and r_inline.content == raw
    assert r_dl.status_code == 200 and r_dl.content == raw
    assert r_dl.headers["content-disposition"].startswith("attachment")

    # Activity notification is delivered and can be marked read.
    state = alex.get("/api/state").json()
    chat_notes = [n for n in state["notifications"] if n.get("source") == "chat"]
    assert len(chat_notes) == 1 and not chat_notes[0]["read"]
    assert (
        action(alex, "notifications/read", dict(id=chat_notes[0]["id"])).status_code
        == 200
    )
    state_after = alex.get("/api/state").json()
    assert all(
        n["read"] for n in state_after["notifications"] if n.get("source") == "chat"
    )

    # Calls speed dial add/remove and call history lifecycle remain intact.
    assert action(alex, "calls/favorite", dict(peer="sam", favorite=True)).status_code == 200
    assert any(
        f["peer"] == "sam" for f in alex.get("/api/state").json()["call_favorites"]
    )
    started = action(alex, "calls/start", dict(peer="sam", video=False))
    assert started.status_code == 200
    call_id = started.json()["id"]
    assert action(alex, "calls/end", dict(id=call_id)).status_code == 200
    assert action(alex, "calls/hide", dict(id=call_id)).status_code == 200
    assert alex.get("/api/state").json()["calls"] == []
