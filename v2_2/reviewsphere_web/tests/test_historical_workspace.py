import json

import httpx
import pytest

from reviewsphere_web.config import Settings
from reviewsphere_web.correspondence import CorrespondenceStore
from reviewsphere_web.native import NativeServices
from reviewsphere_web.personas import Workbench, context
from reviewsphere_web.persona_tools import RoleTools
from reviewsphere_web.store import Store
from reviewsphere_web.tests.test_correspondence import ROLES


def test_history_images_use_native_file_api_reuse_uploads_and_remain_role_scoped(
    tmp_path,
):
    image = (
        '<svg xmlns="http://www.w3.org/2000/svg"><text>private worksheet</text></svg>'
    )
    store = Store(tmp_path)
    sid = store.create(
        "Lab",
        {
            "historical_media": {
                "board": {
                    "name": "board.svg",
                    "content_type": "image/svg+xml",
                    "text": image,
                }
            },
            "team_correspondence": [
                {
                    "role": "collaborator_3",
                    "body": "A private image",
                    "channel": "chat",
                    "conversation": "dm-collaborator_3",
                    "image_keys": ["board"],
                },
                {
                    "role": "collaborator",
                    "body": "A group image",
                    "channel": "chat",
                    "conversation": "research",
                    "image_keys": ["board"],
                },
                {
                    "role": "advisor",
                    "body": "A group follow-up",
                    "channel": "chat",
                    "conversation": "research",
                    "image_keys": ["board"],
                },
                {
                    "role": "advisor",
                    "body": "The old email",
                    "channel": "mail",
                    "conversation": "old-thread",
                    "image_keys": ["board"],
                    "read": True,
                },
            ],
        },
    )["id"]
    correspondence = CorrespondenceStore(store)
    correspondence.create(sid, ROLES)
    uploads, states = [], {}

    def handle(request):
        if request.method == "POST":
            assert (
                request.url.path == "/api/files"
                and b"private worksheet" in request.content
            )
            uploads.append(request.url.host)
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "image1",
                            "name": "board.svg",
                            "filename": "image1_board.svg",
                            "type": "image/svg+xml",
                            "size": "80 B",
                            "url": "/api/files/image1_board.svg",
                        }
                    ]
                },
            )
        if request.method == "GET":
            return httpx.Response(200, content=image.encode())
        states[request.url.host] = json.loads(request.content)
        return httpx.Response(200, json={})

    native = NativeServices(
        Settings(tmp_path, "fixture"), store, transport=httpx.MockTransport(handle)
    )
    services = {
        s: {"internal_url": "http://" + s, "origin": "https://" + s + ".example"}
        for s in ["teamchat", "mailhub"]
    }
    people = store.issued(sid)
    chat = native.teamchat(sid, people, services["teamchat"])
    mail = native.mailbox(sid, people["author"], services["mailhub"])
    assert uploads.count("teamchat") == 1 and uploads.count("mailhub") == 1
    payload = states["teamchat"]["data"]["teamchat"]
    assert payload["messages"]["research"][0]["attachments"][0]["type"] == "image"
    assert states["mailhub"]["data"]["emails"][0]["read"] is True
    path = store.root / "native" / sid / "accounts.json"
    path.write_text(json.dumps({"mailbox": mail, "teamchat": chat}))
    native.config = lambda: services
    tools = RoleTools(native, correspondence)
    result = tools(
        sid,
        "collaborator_3",
        "unused",
        {"type": "read_received_file", "id": "history:0:chat:board"},
    )
    assert "private worksheet" in result["text"]
    with pytest.raises(ValueError, match="not received"):
        tools(
            sid,
            "collaborator",
            "unused",
            {"type": "read_received_file", "id": "history:0:chat:board"},
        )
    assert (
        "private worksheet"
        in tools(
            sid,
            "collaborator",
            "unused",
            {"type": "read_received_file", "id": "history:1:chat:board"},
        )["text"]
    )


def test_large_history_has_bounded_inline_context_and_scoped_searchable_memory(
    tmp_path,
):
    store = Store(tmp_path)
    messages = [
        {
            "role": "advisor",
            "channel": "chat",
            "conversation": "research",
            "body": f"Historical discussion {i}: " + "A substantive old note. " * 20,
        }
        for i in range(450)
    ]
    messages.insert(
        0,
        {
            "role": "collaborator_3",
            "channel": "chat",
            "conversation": "dm-collaborator_3",
            "body": "NORA_PRIVATE_PAST",
        },
    )
    sid = store.create("Lab", {"team_correspondence": messages})["id"]
    correspondence = CorrespondenceStore(store)
    correspondence.create(sid, ROLES)
    request = correspondence.queue(
        sid,
        "collaborator",
        "chat",
        "new",
        "Can you find the old note?",
        "dm-collaborator",
    )
    record = correspondence.load(sid)
    job = next(
        j for j in record["state"]["persona_requests"] if j["request_id"] == request
    )
    value = context(Workbench(record["scenario"], record["state"]), job)
    assert len(value["conversation"]) <= 80
    assert value["conversation_archive"]["visible_messages"] == 451
    assert len(json.dumps(value)) < 180000
    assert "NORA_PRIVATE_PAST" not in json.dumps(value)
    native = NativeServices(Settings(tmp_path, "fixture"), store)
    tools = RoleTools(native, correspondence)
    old = tools(
        sid,
        "collaborator",
        request,
        {"type": "read_conversation", "query": "Historical discussion 0:"},
    )
    assert "Historical discussion 0:" in old["text"]
    hidden = tools(
        sid,
        "collaborator",
        request,
        {"type": "read_conversation", "query": "NORA_PRIVATE_PAST"},
    )
    assert json.loads(hidden["text"]) == []
    correspondence.queue(
        sid, "collaborator", "chat", "future", "FUTURE_MESSAGE", "dm-collaborator"
    )
    future = tools(
        sid,
        "collaborator",
        request,
        {"type": "read_conversation", "query": "FUTURE_MESSAGE"},
    )
    assert json.loads(future["text"]) == []
