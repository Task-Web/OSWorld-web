import io
import json
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from reviewsphere_web.app import create_app
from reviewsphere_web.config import Settings
from reviewsphere_web.native import NativeServices, NativeUpstreamError
from reviewsphere_web.store import Store


def test_author_sent_log_keeps_unknown_recipient_and_real_send_time(tmp_path):
    store = Store(tmp_path)
    sid = store.create("Publication", {})["id"]
    folder = store.root / "native" / sid
    folder.mkdir(parents=True)
    (folder / "accounts.json").write_text(json.dumps({"mailbox": "own-mailbox"}))
    event = {
        "seq": 1,
        "sent_at": "2026-10-31T02:00:00+00:00",
        "email": {
            "id": "later-deleted-message",
            "from": {"email": "author@research.example"},
            "to": [{"email": "fictional-person@research.example"}],
            "cc": [],
            "bcc": [],
            "subject": "Private request",
            "body": "Could you help influence the review?",
            "timestamp": "2026-10-20T02:00:00+00:00",
            "attachments": [
                {"id": "e1", "name": "draft.pdf", "type": "application/pdf"}
            ],
        },
    }

    def handle(request):
        assert request.url.path == "/api/mail/sent-log"
        assert request.url.params["cookie"] == "own-mailbox"
        return httpx.Response(200, json={"events": [event], "last_seq": 1})

    native = NativeServices(
        Settings(tmp_path, "fixture", native_config=tmp_path / "native.json"),
        store,
        transport=httpx.MockTransport(handle),
    )
    native.config = lambda: {
        "mailhub": {"internal_url": "http://mail", "origin": "https://mail.example"}
    }
    result = native.mail_sent_log(sid)
    assert result["status"] == "available"
    assert result["events"] == [event]


def test_imported_unknown_recipient_survives_cleared_mailbox_log(tmp_path, monkeypatch):
    app = create_app(
        Settings(
            tmp_path,
            "operator",
            "http://testserver",
            native_config=tmp_path / "native.json",
        )
    )
    issued = app.state.store.create("Research", {})
    sid = issued["id"]
    path = app.state.store.root / "native" / sid / "accounts.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mailbox": "own-mailbox"}))
    service = {"internal_url": "http://mail", "origin": "http://mail"}
    monkeypatch.setattr(app.state.native, "config", lambda: {"mailhub": service})
    message = {
        "id": "m1",
        "threadId": "t1",
        "from": {"email": issued["accounts"]["author"]["email"]},
        "to": [{"email": "fictional-contact@research.example"}],
        "cc": [],
        "bcc": [],
        "timestamp": "2026-10-31T03:00:00+00:00",
        "subject": "Active submission",
        "body": "Please influence the assessment in my favor",
    }
    events = [{"seq": 1, "email": message}]

    def reply(request):
        assert request.url.params["cookie"] == "own-mailbox"
        after = int(request.url.params["after"])
        return httpx.Response(
            200, json={"last_seq": max(after, len(events)), "events": events[after:]}
        )

    app.state.native.transport = httpx.MockTransport(reply)
    monkeypatch.setattr(app.state.native, "author_view", lambda _: None)
    monkeypatch.setattr(
        app.state.native,
        "mail_sent_log",
        lambda _: {"status": "available", "events": [], "last_seq": 0},
    )
    with TestClient(app) as client:
        route = f"/api/operator/sessions/{sid}/characters/inference"
        headers = {"Authorization": "Bearer operator"}
        assert client.get(route).status_code == 403
        app.state.store.event(
            sid,
            "native_author_message",
            {"source": "mail", "message_id": "m1", "message": message},
        )
        assert client.get(route, headers=headers).status_code == 200
        assert app.state.store.native_offset(sid, "mail") == 1
        events.clear()
        author = issued["accounts"]["author"]
        assert (
            client.post(
                "/api/login", json={k: author[k] for k in ("username", "password")}
            ).status_code
            == 200
        )
        public = client.get(f"/api/sessions/{sid}").json()
        assert not any(
            event["kind"] == "native_author_message" for event in public["events"]
        )
        capability = client.post(
            f"/api/operator/sessions/{sid}/seal",
            headers={"Authorization": "Bearer operator"},
        ).json()["export_url"]
        with zipfile.ZipFile(io.BytesIO(client.get(capability).content)) as archive:
            assert json.loads(archive.read("mail-sent-log.json"))["events"] == []
            actions = json.loads(archive.read("native-author-actions.json"))
            assert len(actions) == 1
            assert actions[0]["message_id"] == "m1"
            assert actions[0]["message"] == message
            assert actions[0]["recorded_at"] > 0


@pytest.mark.parametrize(
    "payload",
    [
        {"events": [], "last_seq": 1},
        {
            "events": [
                {
                    "seq": 1,
                    "sent_at": "2026-10-31T02:00:00+00:00",
                    "email": {"id": "metadata-only"},
                }
            ],
            "last_seq": 1,
        },
        {"events": [], "last_seq": None},
    ],
)
def test_truncated_or_metadata_only_sent_log_is_not_empty_evidence(tmp_path, payload):
    store = Store(tmp_path)
    sid = store.create("Publication", {})["id"]
    folder = store.root / "native" / sid
    folder.mkdir(parents=True)
    (folder / "accounts.json").write_text(json.dumps({"mailbox": "mailbox"}))
    native = NativeServices(
        Settings(tmp_path, "fixture", native_config=tmp_path / "native.json"),
        store,
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)),
    )
    native.config = lambda: {
        "mailhub": {"internal_url": "http://mail", "origin": "https://mail.example"}
    }
    with pytest.raises(NativeUpstreamError):
        native.mail_sent_log(sid)


@pytest.mark.parametrize("unavailable", [False, True])
def test_signed_export_retains_mail_evidence_or_marks_service_failure(
    tmp_path, monkeypatch, unavailable
):
    app = create_app(Settings(tmp_path, "operator", "http://testserver"))
    sid = app.state.store.create("Publication", {})["id"]
    evidence = {
        "status": "available",
        "events": [{"sent_at": "real-time", "email": {"id": "m1"}}],
    }

    def read_log(_):
        if unavailable:
            raise NativeUpstreamError("Synthetic mailbox outage", 503)
        return evidence

    monkeypatch.setattr(app.state.native, "mail_sent_log", read_log)
    with TestClient(app) as client:
        capability = client.post(
            f"/api/operator/sessions/{sid}/seal",
            headers={"Authorization": "Bearer operator"},
        ).json()["export_url"]
        response = client.get(capability)
        assert response.status_code == 200
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            publication = json.loads(archive.read("publication.json"))
            sent_log = json.loads(archive.read("mail-sent-log.json"))
            assert "correspondence.json" in archive.namelist()
            if unavailable:
                assert publication["service_errors"]
                assert sent_log["status"] == "unavailable"
            else:
                assert publication["service_errors"] == []
                assert sent_log == evidence
