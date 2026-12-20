from datetime import datetime
import uuid

import pytest


@pytest.mark.asyncio
async def test_edit_records_server_time_without_replacing_send_time(async_client):
    params = {"cookie": "timestamps-" + uuid.uuid4().hex}
    await async_client.get("/api/teamchat/workspace", params=params)
    payload = dict(
        conversation_id="general",
        conversation_type="channel",
        content="Original handoff",
    )
    first = (
        await async_client.post("/api/teamchat/message", params=params, json=payload)
    ).json()["message"]
    later = (
        await async_client.post(
            "/api/teamchat/message",
            params=params,
            json=dict(payload, content="Later clarification"),
        )
    ).json()["message"]
    response = await async_client.put(
        "/api/teamchat/messages/" + first["messageId"],
        params=params,
        json=dict(conversation_id="general", content="Updated handoff"),
    )
    assert response.status_code == 200
    edited = next(
        m
        for m in response.json()["teamchat"]["messages"]["general"]
        if m["messageId"] == first["messageId"]
    )
    assert edited["timestamp"] == first["timestamp"]
    assert edited["isEdited"] and edited["content"] == "Updated handoff"
    assert datetime.fromisoformat(edited["editedAt"]) >= datetime.fromisoformat(
        later["timestamp"]
    )


@pytest.mark.asyncio
async def test_client_cannot_backdate_send_or_edit(async_client):
    params = {"cookie": "timestamps-" + uuid.uuid4().hex}
    await async_client.get("/api/teamchat/workspace", params=params)
    payload = dict(
        conversation_id="general", conversation_type="channel", content="Handoff"
    )
    sent = (
        await async_client.post("/api/teamchat/message", params=params, json=payload)
    ).json()["message"]
    for field in ("timestamp", "editedAt"):
        response = await async_client.post(
            "/api/teamchat/message",
            params=params,
            json={**payload, field: "2000-01-01T00:00:00Z"},
        )
        assert response.status_code == 422
        response = await async_client.put(
            "/api/teamchat/messages/" + sent["messageId"],
            params=params,
            json=dict(
                conversation_id="general",
                content="Backdated edit",
                **{field: "2000-01-01T00:00:00Z"}
            ),
        )
        assert response.status_code == 422
