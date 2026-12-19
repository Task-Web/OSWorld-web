import json
import time

from fastapi.testclient import TestClient
import httpx

from reviewsphere_web.app import create_app
from reviewsphere_web.config import Settings
from reviewsphere_web.tests.test_correspondence import ROLES


def test_reads_native_messages_from_existing_apis_without_duplicate_or_cross_workspace_replies(
    tmp_path, monkeypatch
):
    native_config = tmp_path / "native.json"
    services = {
        name: {"origin": f"http://{host}.test", "internal_url": f"http://{host}.test"}
        for name, host in (
            ("teamchat", "chat"),
            ("mailhub", "mail"),
            ("gitlab", "gitlab"),
            ("overleaf", "overleaf"),
        )
    }
    services["teamchat"]["delivery_token"] = "integration"
    native_config.write_text(json.dumps(services))
    app = create_app(
        Settings(tmp_path / "data", "operator", native_config=native_config),
        character_responder=lambda *_: {
            "reply": {"message": "I will take a look.", "actions": []}
        },
    )
    messages = {}
    delivered = []
    monkeypatch.setattr(
        app.state.native, "deliver", lambda *args: delivered.append(args)
    )

    def response(request):
        identity = request.url.params["cookie"]
        after = int(request.url.params["after"])
        if request.url.host == "chat.test":
            assert request.url.path == "/api/teamchat/message-events"
            assert request.headers["Authorization"] == "Bearer integration"
        else:
            assert request.url.path == "/api/mail/sent-log"
        rows = messages[identity]
        return httpx.Response(200, json={"events": rows[after:], "last_seq": len(rows)})

    monkeypatch.setattr(
        app.state.native,
        "client",
        lambda service: httpx.Client(
            base_url=service["origin"], transport=httpx.MockTransport(response)
        ),
    )
    operator = {"Authorization": "Bearer operator"}
    with TestClient(app) as client:
        first, second = (
            client.post(
                "/api/operator/sessions", headers=operator, json={"title": title}
            ).json()
            for title in ("First study", "Second study")
        )
        for item in (first, second):
            sid = item["id"]
            root = f"/api/operator/sessions/{sid}/characters"
            assert (
                client.post(root, headers=operator, json={"roles": ROLES}).status_code
                == 200
            )
            path = app.state.store.root / "native" / sid / "accounts.json"
            path.parent.mkdir(parents=True)
            path.write_text(
                json.dumps({"teamchat": sid + "-chat", "mailbox": sid + "-mail"})
            )
            messages[sid + "-chat"] = []
            messages[sid + "-mail"] = []

        sid = first["id"]
        messages[sid + "-chat"].append(
            {
                "seq": 1,
                "conversation_id": "dm-advisor",
                "conversation_type": "dm",
                "message": {
                    "messageId": "m1",
                    "content": "Is this experiment informative?",
                },
            }
        )
        messages[sid + "-mail"].append(
            {
                "seq": 1,
                "email": {
                    "id": "e1",
                    "subject": "Reproduction",
                    "body": "Please check the baseline.",
                    "threadId": "thread",
                    "to": [],
                    "cc": [{"email": first["accounts"]["collaborator"]["email"]}],
                },
            }
        )
        path = f"/api/operator/sessions/{sid}/characters"
        poll = path + "/inference"
        assert client.get(poll).status_code == 403
        for _ in range(2):
            assert client.get(poll, headers=operator).status_code == 200
        assert (
            client.get(poll.replace(sid, second["id"]), headers=operator).status_code
            == 200
        )
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            jobs = client.get(path, headers=operator).json()["requests"]
            if all(job["status"] == "replied" for job in jobs):
                break
            time.sleep(0.01)
        assert {job["request_id"] for job in jobs} == {
            "chat:m1:advisor",
            "mail:e1:collaborator",
        }
        assert len(delivered) == 2
        assert (
            client.get(path.replace(sid, second["id"]), headers=operator).json()[
                "requests"
            ]
            == []
        )
        assert (
            app.state.store.native_offset(sid, "chat")
            == app.state.store.native_offset(sid, "mail")
            == 1
        )
        assert (
            sum(
                event["kind"] == "native_author_message"
                for event in app.state.store.export(sid)["events"]
            )
            == 2
        )

        messages[sid + "-chat"].append({"seq": 3})
        assert client.get(poll, headers=operator).status_code == 503
        assert app.state.store.native_offset(sid, "chat") == 1
