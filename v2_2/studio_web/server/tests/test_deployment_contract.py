"""A delivered revision is an authorized, idempotent Studio business operation."""

import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def service(tmp_path, monkeypatch):
    key = tmp_path / "studio.key"
    key.write_text("fixture-only")
    monkeypatch.setenv("STUDIO_ADMIN_KEY", str(key))
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path / "data"))
    spec = importlib.util.spec_from_file_location(
        "studio_revision_test_service", Path(__file__).resolve().parents[1] / "app.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    proof = {"id": "previous-proof", "status": "approved", "version": 1}
    state = {
        "projects": [
            {
                "id": "project",
                "client_email": "client@example.test",
                "current_revision": proof,
            }
        ],
        "assets": [{"id": "approved-image", "version": 1}],
        "messages": [],
    }
    with module.connection() as db:
        db.execute(
            "INSERT INTO workspaces VALUES (?, ?)", ("workspace", json.dumps(state))
        )
    return module, key, state


def test_delivered_request_registers_one_job_and_preserves_previous_proof(service):
    module, key, original = service
    client = module.app.test_client()
    path = "/api/admin/portrait-revision-requests"
    admin = {"X-Admin-Token": key.read_text()}
    body = {
        "event_id": "request-one",
        "project_id": "project",
        "revision_id": "rev-two",
        "source_message_id": "original-mail",
        "request_message_id": "new-mail",
        "thread_id": "thread",
        "actual_delivered_at": "2026-11-07T12:00:00+00:00",
        "sender": "Client",
        "sender_email": "client@example.test",
        "subject": "Revision",
        "body": "Please provide a black-and-white version.",
    }
    assert client.post(path, json=body, headers=admin).status_code == 400
    client.set_cookie("user_id", "another-workspace")
    assert client.post(path, json=body, headers=admin).status_code == 404
    client.set_cookie("user_id", "workspace")
    assert client.post(path, json=body).status_code == 403
    assert (
        client.post(
            path, json={**body, "sender_email": "wrong@example.test"}, headers=admin
        ).status_code
        == 403
    )
    assert client.post(path, json=body, headers=admin).status_code == 201
    state = client.get("/api/state", headers=admin).json["state"]
    assert client.post(path, json=body, headers=admin).json == {
        "ok": True,
        "created": False,
    }
    assert (
        client.post(
            path, json={**body, "body": "Different content"}, headers=admin
        ).status_code
        == 409
    )
    snapshot = client.get("/api/state", headers=admin).json
    assert snapshot["state"] == state
    assert [r["action"] for r in snapshot["audit"]] == ["portrait.revision.requested"]
    assert (
        len(state["work_items"])
        == len(state["revision_requests"])
        == len(state["messages"])
        == 1
    )
    assert state["projects"][0]["current_revision"]["id"] == "rev-two"
    assert state["projects"][0]["revision_history"] == [
        original["projects"][0]["current_revision"]
    ]
    assert state["assets"] == original["assets"]
