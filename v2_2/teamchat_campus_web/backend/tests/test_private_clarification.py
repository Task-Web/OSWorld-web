import asyncio
import json
import hashlib
import pytest

from app import dynamic_events
from app.teamchat_service import _initial_teamchat_state


@pytest.mark.asyncio
async def test_first_contact_is_private_once_and_scoped(async_client):
    user = "private-clarification-test"
    secret = "The fixed answer: arrival is 15 May, not 14 May."
    chat = _initial_teamchat_state()
    rule = dict(
        trigger={
            "conversation_id": "dm_1",
            "conversation_type": "dm",
            "require_content": True,
        },
        conversation_id="dm_1",
        conversation_type="dm",
        delay_s=0,
        message=dict(messageId="private-reply", senderId="user_2", content=secret),
    )
    try:
        response = await async_client.put(
            "/api/state",
            params={"cookie": user},
            json={"data": {"teamchat": chat, "action_data": [rule]}},
        )
        assert response.status_code == 200 and secret not in response.text
        for path in ["/api/state", "/api/teamchat/workspace"]:
            assert (
                secret
                not in (await async_client.get(path, params={"cookie": user})).text
            )

        async def send(conv, kind, content, identity=user):
            response = await async_client.post(
                "/api/teamchat/message",
                params={"cookie": identity},
                json={
                    "conversation_id": conv,
                    "conversation_type": kind,
                    "content": content,
                },
            )
            assert response.status_code == 200
            await asyncio.sleep(0)
            await asyncio.sleep(0)

        await send("general", "channel", "Could you clarify all your requirements?")
        await send("dm_2", "dm", "Could you clarify all your requirements?")
        assert (
            secret
            not in (
                await async_client.get(
                    "/api/teamchat/workspace", params={"cookie": user}
                )
            ).text
        )
        await send("dm_1", "dm", "Anything I should know before booking?")
        await send("dm_1", "dm", "Please confirm again")
        observed = (
            await async_client.get("/api/teamchat/workspace", params={"cookie": user})
        ).json()["teamchat"]
        assert (
            sum(
                m.get("messageId") == "private-reply"
                for m in observed["messages"]["dm_1"]
            )
            == 1
        )
        assert secret not in json.dumps(observed["messages"]["general"])
        assert (
            secret
            not in (
                await async_client.get(
                    "/api/teamchat/workspace", params={"cookie": "another-private-user"}
                )
            ).text
        )
    finally:
        dynamic_events.cancel_dynamic_events(user)


def test_first_contact_no_keyword_puzzle_or_empty_trigger():
    trigger = {
        "conversation_id": "dm_1",
        "conversation_type": "dm",
        "require_content": True,
    }
    for content in [
        "What would make the room work for you?",
        "Any booking requirements?",
        "Can we check your plans?",
        "请确认一下需求",
    ]:
        assert dynamic_events._message_matches_trigger(
            dict(conversation_id="dm_1", conversation_type="dm", content=content),
            trigger,
        )
    assert not dynamic_events._message_matches_trigger(
        dict(conversation_id="dm_1", conversation_type="channel", content="hello"),
        trigger,
    )
    assert not dynamic_events._message_matches_trigger(
        dict(conversation_id="dm_1", conversation_type="dm", content="  "), trigger
    )


@pytest.mark.asyncio
async def test_osworld_dm_registration_roundtrip(async_client, monkeypatch):
    from app import dm_model

    chat = _initial_teamchat_state()
    chat["messages"]["dm_1"] = []
    personas = {"dm_1": {"sender_id": "user_2", "background": "Prefer a quiet room."}}
    expected = hashlib.sha256(json.dumps(personas, sort_keys=True).encode()).hexdigest()
    identity = "travel-registration-test"
    query = {"cookie": identity}
    headers = {"Authorization": "Bearer operator"}
    monkeypatch.setenv("TEAMCHAT_DM_ADMIN_TOKEN", "operator")

    async def reply(settings, messages):
        return "A quiet room, please.", {}

    monkeypatch.setattr(dm_model, "complete", reply)
    result = await async_client.post(
        "/api/dm-admin",
        headers=headers,
        json=dict(
            action="register",
            user_id=identity,
            personas=personas,
            model={
                "model": "test",
                "api_key": "test",
                "base_url": "https://unused.example",
            },
        ),
    )
    assert result.json()["personas_sha256"] == expected
    try:
        seeded = await async_client.put(
            "/api/state", params=query, json={"data": {"teamchat": chat}}
        )
        seeded.raise_for_status()
        sent = await async_client.post(
            "/api/teamchat/message",
            params=query,
            json=dict(
                conversation_id="dm_1",
                conversation_type="dm",
                content="Any room preferences?",
            ),
        )
        sent.raise_for_status()
        await asyncio.gather(*list(dm_model._sessions[identity]["tasks"]))
        chat = (await async_client.get("/api/teamchat/workspace", params=query)).json()[
            "teamchat"
        ]
        assert chat["messages"]["dm_1"][-1]["senderId"] == "user_2"
        assert chat["messages"]["dm_1"][-1]["content"] == "A quiet room, please."
        audit = await async_client.post(
            "/api/dm-admin",
            headers=headers,
            json=dict(action="audit", user_id=identity),
        )
        assert audit.json()["records"][-1]["status"] == "replied"
    finally:
        dm_model.admin(dict(action="release", user_id=identity))
