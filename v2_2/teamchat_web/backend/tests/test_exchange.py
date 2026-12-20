import asyncio
import pytest


@pytest.mark.asyncio
async def test_external_delivery_and_concurrent_user_messages(
    async_client, monkeypatch
):
    monkeypatch.setenv("TEAMCHAT_INTEGRATION_KEY", "integration-secret")
    query = {"cookie": "external-exchange-test"}
    clock = "2031-03-04T09:00:00+00:00"
    await async_client.put(
        "/api/state", params=query, json={"data": {"clock": {"now": clock}}}
    )
    workspace = (
        await async_client.get("/api/teamchat/workspace", params=query)
    ).json()["teamchat"]
    sender = workspace["currentUser"]["userId"]
    body = dict(
        id="delivery-1",
        sender_id=sender,
        conversation_id="general",
        conversation_type="channel",
        content="External response",
    )
    response = await async_client.post("/api/teamchat/deliver", params=query, json=body)
    assert response.status_code == 403
    headers = {"Authorization": "Bearer integration-secret"}
    results = await asyncio.gather(
        async_client.post(
            "/api/teamchat/deliver", params=query, headers=headers, json=body
        ),
        *[
            async_client.post(
                "/api/teamchat/message",
                params=query,
                json=dict(
                    conversation_id="general",
                    conversation_type="channel",
                    content=f"Request {i}",
                ),
            )
            for i in range(8)
        ],
    )
    assert all(r.status_code == 200 for r in results)
    assert results[0].json()["message"]["timestamp"] == clock
    repeat = await async_client.post(
        "/api/teamchat/deliver", params=query, headers=headers, json=body
    )
    assert repeat.json() == results[0].json()
    conflict = await async_client.post(
        "/api/teamchat/deliver",
        params=query,
        headers=headers,
        json=dict(body, content="Different"),
    )
    assert conflict.status_code == 409
    unknown = await async_client.post(
        "/api/teamchat/deliver",
        params=query,
        headers=headers,
        json=dict(body, id="other", sender_id="missing"),
    )
    assert unknown.status_code == 404
    events = (
        await async_client.get(
            "/api/teamchat/message-events", params=query, headers=headers
        )
    ).json()
    assert events["last_seq"] == 8 and len(events["events"]) == 8
    messages = (await async_client.get("/api/teamchat/workspace", params=query)).json()[
        "teamchat"
    ]["messages"]["general"]
    assert sum(m["messageId"] == body["id"] for m in messages) == 1
    assert {f"Request {i}" for i in range(8)} <= {m["content"] for m in messages}
    user_id = next(m["messageId"] for m in messages if m["content"] == "Request 0")
    collision = await async_client.post(
        "/api/teamchat/deliver",
        params=query,
        headers=headers,
        json=dict(body, id=user_id),
    )
    assert collision.status_code == 409
    tail = (
        await async_client.get(
            "/api/teamchat/message-events",
            params={**query, "after": 5},
            headers=headers,
        )
    ).json()
    assert [e["seq"] for e in tail["events"]] == [6, 7, 8]


@pytest.mark.asyncio
async def test_contacts_and_scripted_members_can_share_a_channel(
    async_client, monkeypatch
):
    from app import dm_model, dynamic_events
    from app.teamchat_service import _initial_teamchat_state

    world = "mixed-contacts"
    q = {"cookie": world}
    monkeypatch.setenv("TEAMCHAT_DM_ADMIN_TOKEN", "operator")
    chat = _initial_teamchat_state()
    actor, other = chat["channels"][0]["members"][1:3]
    cid = chat["channels"][0]["channelId"]
    rules = [
        dict(
            trigger={"conversation_id": cid, "require_content": True},
            message={
                "messageId": "script-" + who,
                "senderId": who,
                "content": "Scripted reply",
            },
        )
        for who in (actor, other)
    ]

    async def complete(settings, messages):
        return '{"reply":"Model reply"}', {}

    monkeypatch.setattr(dm_model, "complete", complete)
    admin = {"Authorization": "Bearer operator"}
    registration = dict(
        action="register",
        user_id=world,
        contacts={actor: "You are a colleague."},
        model=dict(base_url="https://unused.example", model="test", api_key="key"),
    )
    (
        await async_client.post("/api/dm-admin", headers=admin, json=registration)
    ).raise_for_status()
    try:
        (
            await async_client.put(
                "/api/state",
                params=q,
                json={"data": {"teamchat": chat, "action_data": rules}},
            )
        ).raise_for_status()
        result = await async_client.post(
            "/api/teamchat/message",
            params=q,
            json=dict(
                conversation_id=cid, conversation_type="channel", content="Any news?"
            ),
        )
        result.raise_for_status()
        await asyncio.gather(
            *list(dm_model._sessions[world]["tasks"]),
            *list(dynamic_events._timers.get(world, ())),
        )
        rows = (await async_client.get("/api/teamchat/workspace", params=q)).json()[
            "teamchat"
        ]["messages"][cid]
        assert [
            (r["senderId"], r["content"]) for r in rows if r["content"] == "Model reply"
        ] == [(actor, "Model reply")]
        assert [
            (r["senderId"], r["content"])
            for r in rows
            if r["content"] == "Scripted reply"
        ] == [(other, "Scripted reply")]
    finally:
        dm_model.admin(dict(action="release", user_id=world))
        dynamic_events.cancel_dynamic_events(world)


@pytest.mark.asyncio
async def test_osworld_business_colleague_can_deliver(async_client, monkeypatch):
    from app.teamchat_service import _initial_teamchat_state

    chat = _initial_teamchat_state()
    dm = chat["dms"][0]
    chat["messages"][dm["dmId"]] = []
    state = {"teamchat": chat}
    q = {"cookie": "company-workspace"}
    headers = {"Authorization": "Bearer bridge"}
    monkeypatch.setenv("TEAMCHAT_INTEGRATION_KEY", "bridge")
    (
        await async_client.put("/api/state", params=q, json={"data": state})
    ).raise_for_status()
    send = dict(
        conversation_id=dm["dmId"], conversation_type="dm", content="Please confirm."
    )
    (
        await async_client.post("/api/teamchat/message", params=q, json=send)
    ).raise_for_status()
    events = (
        await async_client.get(
            "/api/teamchat/message-events", params=q, headers=headers
        )
    ).json()["events"]
    assert events[0]["message"]["senderId"] == chat["currentUser"]["userId"]
    delivery = dict(
        send,
        sender_id=dm["participants"][1],
        content="Confirmed.",
        id="business-confirmation",
    )
    for _ in range(2):
        (
            await async_client.post(
                "/api/teamchat/deliver", params=q, headers=headers, json=delivery
            )
        ).raise_for_status()
    rows = (await async_client.get("/api/teamchat/workspace", params=q)).json()[
        "teamchat"
    ]["messages"][dm["dmId"]]
    assert [r["senderId"] for r in rows] == dm["participants"]
