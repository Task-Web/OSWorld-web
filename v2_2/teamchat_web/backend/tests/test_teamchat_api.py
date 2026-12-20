import pytest


@pytest.mark.asyncio
async def test_workspace_projection_and_message_preserve_control_state(async_client):
    cookie = "teamchat-api-success"
    seeded = {
        "evaluator_marker": {"keep": True},
        "unrelated_top_level": {"hidden": True},
        "developer_tools_open": False,
    }
    response = await async_client.put(
        "/api/state", params={"cookie": cookie}, json={"data": seeded}
    )
    assert response.status_code == 200

    response = await async_client.get(
        "/api/teamchat/workspace", params={"cookie": cookie}
    )
    assert response.status_code == 200
    assert set(response.json()) == {"user_id", "teamchat"}
    assert "evaluator_marker" not in response.json()["teamchat"]
    assert "unrelated_top_level" not in response.json()["teamchat"]

    response = await async_client.post(
        "/api/teamchat/message",
        params={"cookie": cookie},
        json={
            "conversation_id": "general",
            "conversation_type": "channel",
            "content": "A product-scoped message",
        },
    )
    assert response.status_code == 200
    assert "state" not in response.json()
    message_id = response.json()["message"]["messageId"]

    state = (
        await async_client.get("/api/state", params={"cookie": cookie})
    ).json()["state"]["data"]
    assert state["evaluator_marker"] == {"keep": True}
    assert state["unrelated_top_level"] == {"hidden": True}
    assert state["developer_tools_open"] is False
    assert any(
        message["messageId"] == message_id
        and message["content"] == "A product-scoped message"
        for message in state["teamchat"]["messages"]["general"]
    )


@pytest.mark.asyncio
async def test_message_rejects_unknown_internal_and_invalid_fields(async_client):
    cookie = "teamchat-api-validation"
    await async_client.get("/api/teamchat/workspace", params={"cookie": cookie})
    valid = {
        "conversation_id": "general",
        "conversation_type": "channel",
        "content": "hello",
    }

    for field in (
        "arbitrary_state",
        "developer_tools_open",
        "evaluator_marker",
        "data",
        "state",
    ):
        response = await async_client.post(
            "/api/teamchat/message",
            params={"cookie": cookie},
            json={**valid, field: True},
        )
        assert response.status_code == 422

    response = await async_client.post(
        "/api/teamchat/message",
        params={"cookie": cookie},
        json={**valid, "conversation_id": "missing-channel"},
    )
    assert response.status_code == 404

    response = await async_client.post(
        "/api/teamchat/message",
        params={"cookie": cookie},
        json={**valid, "conversation_type": "arbitrary"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_call_transition_and_cookie_isolation(async_client):
    first_cookie = "teamchat-api-first"
    second_cookie = "teamchat-api-second"
    await async_client.get("/api/teamchat/workspace", params={"cookie": first_cookie})

    started = await async_client.post(
        "/api/teamchat/call/start",
        params={"cookie": first_cookie},
        json={"dm_id": "dm_1", "type": "video"},
    )
    assert started.status_code == 200
    call_id = started.json()["callId"]

    missing_other_user = await async_client.post(
        "/api/teamchat/call/end",
        params={"cookie": second_cookie},
        json={"call_id": call_id, "duration": 12},
    )
    assert missing_other_user.status_code == 404

    ended = await async_client.post(
        "/api/teamchat/call/end",
        params={"cookie": first_cookie},
        json={"call_id": call_id, "duration": 12},
    )
    assert ended.status_code == 200

    ended_again = await async_client.post(
        "/api/teamchat/call/end",
        params={"cookie": first_cookie},
        json={"call_id": call_id, "duration": 15},
    )
    assert ended_again.status_code == 409

    state = (
        await async_client.get("/api/state", params={"cookie": first_cookie})
    ).json()["state"]["data"]
    call = next(item for item in state["teamchat"]["callHistory"] if item["callId"] == call_id)
    assert call["status"] == "completed"
    assert call["duration"] == 12


@pytest.mark.asyncio
async def test_control_plane_is_hidden_from_public_openapi(async_client):
    from app.main import app

    assert (await async_client.get("/api/openapi.json")).status_code == 404
    assert (await async_client.get("/api/docs")).status_code == 404
    schema = app.openapi()
    assert "/api/state" not in schema["paths"]
    assert all(tag.get("name") != "state" for tag in schema.get("tags", []))


@pytest.mark.asyncio
async def test_join_and_leave_use_chat_actor_not_workspace_cookie(async_client):
    cookie = {"cookie": "separate-workspace-identity"}
    chat = (await async_client.get("/api/teamchat/workspace", params=cookie)).json()[
        "teamchat"
    ]
    actor = chat["currentUser"]["userId"]
    message = dict(
        conversation_id="general", conversation_type="channel", content="Hello"
    )
    for action, expected in (("leave", 403), ("join", 200), ("leave", 403)):
        response = await async_client.post(
            "/api/teamchat/channel/general/" + action, params=cookie
        )
        assert response.status_code == 200
        group = next(
            c
            for c in response.json()["teamchat"]["channels"]
            if c["channelId"] == "general"
        )
        assert (actor in group["members"]) == (action == "join")
        assert cookie["cookie"] not in group["members"]
        assert (
            await async_client.post(
                "/api/teamchat/message", params=cookie, json=message
            )
        ).status_code == expected
