"""Workspace mail projection uses native IDs without inventing CRM ownership."""

import copy
import importlib.util
import io
import json
from pathlib import Path
import sys

import pytest

SERVER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER))
import studio_thread_sync as sync
import studio_notifications as notifications
import studio_owner_notifications as owner

AT = "2026-10-27T12:03:45+00:00"


def mail(identifier="reply-1", thread="new-thread", **changes):
    return {
        "id": identifier,
        "threadId": thread,
        "folder": "inbox",
        "from": {"name": "Client", "email": "client@example.test"},
        "to": [{"email": "owner@example.test"}],
        "subject": "Reply",
        "body": "Public customer reply",
        "timestamp": AT,
        "read": False,
        "attachments": [{"id": "file-1", "filename": "proof.png"}],
        **changes,
    }


def mailbox(*emails):
    return {"user": {"email": "owner@example.test"}, "emails": list(emails)}


def project(state, native, **changes):
    return sync.sync_workspace_threads(
        state,
        native,
        workspace_identity="workspace-a",
        native_workspace_identity=changes.get(
            "native_workspace_identity", "workspace-a"
        ),
    )


def test_empty_inbox_projects_new_thread_once_without_business_assignment():
    state = {"messages": [], "invoices": [{"id": "invoice-1", "amount": 400}]}
    original = mail()
    result = project(state, mailbox(original))
    assert result["added"] == 1
    row = state["messages"][0]
    assert row["source_email_id"] == original["id"]
    assert row["thread_id"] == original["threadId"]
    assert row["created_at"] == original["timestamp"]
    assert row["body"] == original["body"]
    assert row["attachments"] == original["attachments"]
    assert row["project_id"] is None and row["client_id"] is None
    assert state["invoices"] == [{"id": "invoice-1", "amount": 400}]
    assert project(state, mailbox(original))["added"] == 0
    assert len(state["messages"]) == 1


def test_known_thread_keeps_its_existing_business_links():
    state = {
        "messages": [
            {
                "id": "existing",
                "thread_id": "bound-thread",
                "project_id": "project-1",
                "client_id": "client-1",
            }
        ]
    }
    assert project(state, mailbox(mail(thread="bound-thread")))["added"] == 1
    assert state["messages"][1]["project_id"] == "project-1"
    assert state["messages"][1]["client_id"] == "client-1"


@pytest.mark.parametrize(
    "changes",
    [
        {"folder": "drafts"},
        {"to": [{"email": "someone-else@example.test"}]},
        {"folder": "sent", "from": {"email": "someone-else@example.test"}},
        {"id": "bad\nidentifier"},
        {"threadId": ""},
    ],
)
def test_unowned_or_nonpublic_mail_is_not_projected(changes):
    state = {"messages": []}
    assert project(state, mailbox(mail(**changes)))["added"] == 0
    assert state["messages"] == []


def test_workspace_mismatch_rejects_before_state_changes():
    state = {"messages": []}
    before = copy.deepcopy(state)
    with pytest.raises(ValueError, match="workspace"):
        project(state, mailbox(mail()), native_workspace_identity="workspace-b")
    assert state == before


def test_duplicate_native_ids_are_not_projected_or_chosen_by_order():
    state = {"messages": []}
    assert project(state, mailbox(mail(), mail(body="Different body")))["added"] == 0
    assert state["messages"] == []


@pytest.mark.parametrize("known_thread", [False, True])
@pytest.mark.parametrize("status", ["sending", "sent", "uncertain"])
def test_own_notifications_do_not_become_client_activity(known_thread, status):
    state = {"messages": []}
    if known_thread:
        state["messages"].append({"id": "existing", "thread_id": "new-thread"})
    event = {
        "id": "payment-1",
        "category": "payments",
        "title": "Invoice paid",
        "target": {"page": "payments", "sub": "invoices", "id": "INV-1"},
    }
    owner.enqueue_new(
        state,
        [],
        [event],
        identity="workspace-a",
        at=AT,
        origin="https://studio.example.test",
    )
    notification = state[owner.KEY][0]
    notification["status"] = status
    delivered = mail(
        notification["idempotency_key"],
        subject=notification["message"]["subject"],
    )
    original = copy.deepcopy(state)
    native = mailbox(delivered)
    # Delivery can commit before its acknowledgement reaches Studio.
    assert sync.sync_known_threads(state, native) == 0
    assert project(state, native)["added"] == 0
    assert project(state, native)["added"] == 0
    assert state == original
    assert notifications.activity_events(state) == notifications.activity_events(
        original
    )
    assert native["emails"] == [delivered]


def test_customer_reply_in_notification_thread_still_generates_activity():
    notification_id = "studio-owner-notification"
    state = {
        "messages": [],
        owner.KEY: [{"idempotency_key": notification_id}],
    }
    notification = mail(notification_id, subject="Studio Manager: Invoice paid")
    reply = mail("customer-reply", subject=notification["subject"])
    result = project(state, mailbox(notification, reply))
    assert result["added"] == 1
    assert state["messages"][0]["source_email_id"] == "customer-reply"
    assert len(notifications.activity_events(state)) == 1


def test_notification_looking_mail_without_own_delivery_is_not_hidden():
    state = {"messages": []}
    original = mail(
        "studio-owner-external",
        subject="Studio Manager: Invoice paid",
        **{"from": {"email": "notifications@studio-manager.example.test"}},
    )
    assert project(state, mailbox(original))["added"] == 1
    assert len(notifications.activity_events(state)) == 1


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path / "studio"))
    monkeypatch.setenv("MAILHUB_ORIGIN", "http://mailhub.example.test:8123/")
    spec = importlib.util.spec_from_file_location(
        "studio_inbox_sync_test_app", SERVER / "app.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.app.testing = True
    module.app.config["STUDIO_NATIVE_THREAD_SYNC"] = True
    return module


def test_workspace_endpoint_fetches_a_new_thread_with_no_prior_binding(
    service, monkeypatch
):
    payload = {"user_id": "workspace-a", "mail": mailbox(mail())}
    calls = []

    def fetch(request, timeout):
        calls.append((request.full_url, request.get_header("Cookie")))
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(service.urllib.request, "urlopen", fetch)
    client = service.app.test_client()
    client.set_cookie("user_id", "workspace-a")
    first = client.get("/api/studio/workspace")
    assert first.status_code == 200
    assert calls == [("http://mailhub.example.test:8123/api/mail/state", "user_id=workspace-a")]
    assert [row["source_email_id"] for row in first.json["messages"]] == ["reply-1"]
    assert len(client.get("/api/studio/workspace").json["messages"]) == 1


def test_endpoint_does_not_import_a_mismatched_workspace(service, monkeypatch):
    payload = {"user_id": "workspace-b", "mail": mailbox(mail())}
    monkeypatch.setattr(
        service.urllib.request,
        "urlopen",
        lambda *a, **k: io.BytesIO(json.dumps(payload).encode()),
    )
    client = service.app.test_client()
    client.set_cookie("user_id", "workspace-a")
    assert client.get("/api/studio/workspace").json["messages"] == []


def test_workspace_refresh_does_not_send_notifications_about_notifications(
    service, monkeypatch
):
    service.app.config.update(
        OWNER_NOTIFICATION_AUTODELIVERY=True,
        PUBLIC_CLIENT_ORIGIN="https://studio.example.test",
    )
    native = mailbox(mail())
    deliveries = []

    def exchange(request, timeout):
        if request.get_method() == "POST":
            assert request.full_url.endswith("/api/mail/deliver")
            message = json.loads(request.data)["email"]
            deliveries.append(message)
            native["emails"].append(
                mail(
                    message["id"],
                    thread="notification-thread",
                    **{
                        key: message[key]
                        for key in ("from", "subject", "body", "bodyFormat")
                    },
                )
            )
            payload = {
                "email_id": message["id"],
                "thread_id": "notification-thread",
                "timestamp": AT,
            }
        else:
            assert request.full_url.endswith("/api/mail/state")
            payload = {"user_id": "workspace-a", "mail": native}
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(service.urllib.request, "urlopen", exchange)
    client = service.app.test_client()
    client.set_cookie("user_id", "workspace-a")
    for _ in range(3):
        response = client.get("/api/studio/workspace")
        assert response.status_code == 200
        assert [row["source_email_id"] for row in response.json["messages"]] == [
            "reply-1"
        ]
        assert len(deliveries) == 1
    # A real reply to that notification is still new client activity.
    native["emails"].append(mail("reply-2", thread="notification-thread"))
    for _ in range(3):
        response = client.get("/api/studio/workspace")
        assert response.status_code == 200
        assert [row["source_email_id"] for row in response.json["messages"]] == [
            "reply-1",
            "reply-2",
        ]
        assert len(deliveries) == 2
    assert len(native["emails"]) == 4  # Both owner emails remain in MailHub.


def test_feature_disabled_does_not_fetch_mail(service, monkeypatch):
    service.app.config["STUDIO_NATIVE_THREAD_SYNC"] = False

    def forbidden(*args, **kwargs):
        raise AssertionError("Feature-disabled route must not fetch mail")

    monkeypatch.setattr(service.urllib.request, "urlopen", forbidden)
    client = service.app.test_client()
    client.set_cookie("user_id", "workspace-a")
    assert client.get("/api/studio/workspace").status_code == 200


@pytest.mark.parametrize("origin", [None, "", "   "])
def test_standalone_workspace_and_send_without_mailhub(service, monkeypatch, origin):
    if origin is None:
        monkeypatch.delenv("MAILHUB_ORIGIN")
    else:
        monkeypatch.setenv("MAILHUB_ORIGIN", origin)

    def unexpected_network(*args, **kwargs):
        pytest.fail("Standalone Studio attempted to contact MailHub")

    monkeypatch.setattr(service.urllib.request, "urlopen", unexpected_network)
    client = service.app.test_client()
    client.set_cookie("user_id", "workspace-a")
    workspace = client.get("/api/studio/workspace")
    assert workspace.status_code == 200
    assert workspace.json["workspace_identity"] == "workspace-a"
    assert workspace.json["messages"] == []
    response = client.post(
        "/api/action",
        json={"type": "message.send", "to": "client@example.test",
              "subject": "Proof", "body": "Ready"},
    )
    assert response.status_code == 503
    assert "not configured" in response.json["error"]
    assert client.get("/api/studio/workspace").json["messages"] == []

    upload = client.post("/api/studio/attachments", data={"files": (io.BytesIO(b"hello"), "note.txt")})
    assert upload.status_code == 503


def test_standalone_worker_expires_gallery_and_leaves_mail_scheduled(service, monkeypatch):
    monkeypatch.delenv("MAILHUB_ORIGIN")
    state = {
        "galleries": [{"id": "gallery", "status": "published", "auto_expiry_date": "2025-03-01"}],
        "gallery_share_jobs": [{"id": "share", "status": "scheduled"}],
        "marketing": {"campaigns": [{"id": "campaign", "status": "scheduled"}]},
    }
    with service.connection() as db:
        db.execute("INSERT INTO workspaces VALUES (?, ?)", ("workspace-a", json.dumps(state)))

    def unexpected_claim(*args, **kwargs):
        pytest.fail("Standalone Studio tried to claim a scheduled mailing")

    worker = service.gallery_share_worker
    monkeypatch.setattr(worker.gallery_sharing, "claim_due", unexpected_claim)
    monkeypatch.setattr(worker.gallery_marketing, "claim_due_campaigns", unexpected_claim)
    worker.run_once(service, now="2025-03-02T12:00:00Z")
    with service.connection() as db:
        stored = json.loads(db.execute("SELECT state FROM workspaces WHERE identity='workspace-a'").fetchone()[0])
    assert stored["galleries"][0]["status"] == "hidden"
    assert stored["gallery_share_jobs"] == state["gallery_share_jobs"]
    assert stored["marketing"]["campaigns"] == state["marketing"]["campaigns"]
