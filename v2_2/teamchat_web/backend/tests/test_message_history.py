import asyncio
import json

import pytest
from fastapi import HTTPException

from app.state_store import StateStore
from app.teamchat_service import TeamChatService


@pytest.fixture
def history(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMCHAT_HISTORY_WORKSPACES", json.dumps({"w": 0}))
    monkeypatch.setenv("STATE_STORAGE_DIR", str(tmp_path))
    monkeypatch.setenv("TEAMCHAT_INTEGRATION_KEY", "operator")
    return StateStore()


def test_state_import_needs_operator(history):
    for token in [None, "Bearer incorrect"]:
        with pytest.raises(HTTPException):
            history.authorize_state("w", token)
    history.authorize_state("w", "Bearer operator")
    history.authorize_state("ordinary-workspace")


def test_sender_ownership_and_revision_events(history):
    async def run():
        tc = dict(
            currentUser={"userId": "lee"},
            channels=[],
            dms=[dict(dmId="dm", participants=["lee", "casey"])],
            users=[{"userId": "lee"}, {"userId": "casey"}],
            messages={
                "dm": [dict(messageId="friend", senderId="casey", content="Maybe")]
            },
        )
        store = history
        await store.replace_state("w", dict(data={"teamchat": tc}))
        service = TeamChatService(store)
        for operation in [
            service.edit_message("w", "dm", "friend", "Yes"),
            service.delete_message("w", "dm", "friend"),
        ]:
            with pytest.raises(HTTPException):
                await operation
        sent = await service.send_message("w", "dm", "dm", "Would $300 work?")
        mid = sent["message"]["messageId"]
        await service.edit_message("w", "dm", mid, "Would $320 work?")
        await service.delete_message("w", "dm", mid)
        events = store.message_history("w")["events"]
        events = [e for e in events if e["message_id"] == mid]
        assert [e["action"] for e in events] == ["send", "edit", "delete"]
        assert events[0]["content"] == "Would $300 work?"
        assert events[1]["content"] == "Would $320 work?"
        assert all(e["actor"] == "lee" for e in events)
        await service.update_profile("w", {"userId": "casey", "displayName": "Lee"})
        _, tc = await service.get_state("w")
        assert tc["currentUser"]["userId"] == "lee"

    asyncio.run(run())


@pytest.mark.asyncio
async def test_contacts_external_delivery_and_private_history_share_one_workspace(
    history, monkeypatch
):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app import dm_model, exchange

    chat = {
        "currentUser": {"userId": "buyer"},
        "channels": [{"channelId": "desk", "members": ["buyer", "analyst", "vendor"]}],
        "users": [{"userId": actor} for actor in ("buyer", "analyst", "vendor")],
        "messages": {"desk": []},
    }
    settings = dict(model="mock", base_url="https://unused.example", api_key="test")
    dm_model.admin(
        dict(
            action="register",
            user_id="w",
            contacts={"analyst": "Answer briefly."},
            model=settings,
        )
    )
    app = FastAPI()
    app.include_router(exchange.build_router(history, "/api", lambda: "w"))

    async def complete(settings, messages):
        assert settings["json_response"]
        return '{"reply":"Looks good."}', {}

    monkeypatch.setattr(dm_model, "complete", complete)
    service = TeamChatService(history)
    try:
        await history.replace_state("w", {"data": {"teamchat": chat}})
        dm_model.activate("w", dm_model.prepare("w", chat))
        question = (await service.send_message("w", "desk", "channel", "Any news?"))[
            "message"
        ]
        await dm_model.respond(history, "w", "desk", "channel", question)
        await asyncio.gather(*dm_model._sessions["w"]["tasks"])
        headers = {"Authorization": "Bearer operator"}
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            url = "/api/teamchat/message-history"
            assert (await client.get(url)).status_code == 403
            body = dict(
                id="external-1",
                sender_id="analyst",
                conversation_id="desk",
                conversation_type="channel",
                content="Shipped.",
            )
            assert (
                await client.post("/api/teamchat/deliver", headers=headers, json=body)
            ).status_code == 409
            body["sender_id"] = "vendor"
            for _ in range(2):
                assert (
                    await client.post(
                        "/api/teamchat/deliver", headers=headers, json=body
                    )
                ).status_code == 200
            await service.edit_message("w", "desk", question["messageId"], "Updated")
            await service.delete_message("w", "desk", question["messageId"])
            events = (await client.get(url, headers=headers)).json()["events"]
            assert [(e["actor"], e["action"]) for e in events] == [
                ("buyer", "send"),
                ("analyst", "send"),
                ("vendor", "send"),
                ("buyer", "edit"),
                ("buyer", "delete"),
            ]
            at = events[3]["at"]
            prior = (await client.get(url, headers=headers, params={"at": at})).json()[
                "messages"
            ]
            assert [row["content"] for row in prior] == [
                "Updated",
                "Looks good.",
                "Shipped.",
            ]
            assert [
                row["content"]
                for row in history.message_history("w", events[-1]["at"])["messages"]
            ] == ["Looks good.", "Shipped."]
            assert StateStore().message_history("w")["events"] == events
    finally:
        dm_model.admin(dict(action="release", user_id="w"))
