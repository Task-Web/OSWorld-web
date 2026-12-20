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


@pytest.mark.asyncio
async def test_business_time_matches_across_dm_preview_mention_and_edit(async_client):
    params = {"cookie": "dated-dm-" + uuid.uuid4().hex}
    clock = "2028-12-01T00:05:00+08:00"
    response = await async_client.put(
        "/api/state", params=params, json={"data": {"clock": {"now": clock}}}
    )
    assert response.is_success
    response = await async_client.post(
        "/api/teamchat/message",
        params=params,
        json=dict(
            conversation_id="dm_1",
            conversation_type="dm",
            content="Check the latest project update.",
            mentions=["user_2"],
        ),
    )
    assert response.is_success
    body = response.json()
    message, state = body["message"], body["teamchat"]
    dm = next(row for row in state["dms"] if row["dmId"] == "dm_1")
    mention = next(
        row for row in state["notifications"] if row["messageId"] == message["messageId"]
    )
    assert dm["lastTime"] == mention["timestamp"] == message["timestamp"] == clock
    response = await async_client.put(
        "/api/teamchat/messages/" + message["messageId"],
        params=params,
        json=dict(conversation_id="dm_1", content="Updated project update."),
    )
    assert response.is_success
    updated = next(
        row
        for row in response.json()["teamchat"]["messages"]["dm_1"]
        if row["messageId"] == message["messageId"]
    )
    assert updated["editedAt"] == clock


@pytest.mark.asyncio
async def test_simulated_clock_start_origin_rate_and_mode_switching(async_client, monkeypatch):
    from datetime import timedelta, timezone
    from app import exchange

    monkeypatch.setenv("TEAMCHAT_INTEGRATION_KEY", "clock-secret")
    params = {"cookie": "sim-clock-" + uuid.uuid4().hex}
    base_real = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    fake_now = [base_real]
    monkeypatch.setattr(exchange, "_utc_now", lambda: fake_now[0])

    # Seed with MailHub-style {start, rate} (omitting origin -> auto-pinned to _utc_now)
    put_res = await async_client.put(
        "/api/state",
        params=params,
        json={"data": {"clock": {"start": "2028-09-10T09:00:00+00:00", "rate": 60}}},
    )
    assert put_res.status_code == 200
    stored_clock = put_res.json()["state"]["data"]["clock"]
    assert stored_clock == {
        "start": "2028-09-10T09:00:00+00:00",
        "origin": base_real.isoformat(),
        "rate": 60.0,
    }

    # Advance real time by 5 seconds -> 300 scenario seconds (5 minutes)
    fake_now[0] = base_real + timedelta(seconds=5)
    sent = await async_client.post(
        "/api/teamchat/message",
        params=params,
        json=dict(
            conversation_id="dm_1",
            conversation_type="dm",
            content="Simulated clock message",
            mentions=["user_2"],
        ),
    )
    assert sent.status_code == 200
    msg = sent.json()["message"]
    expected_t1 = "2028-09-10T09:05:00+00:00"
    assert datetime.fromisoformat(msg["timestamp"]) == datetime.fromisoformat(expected_t1)
    dm = next(row for row in sent.json()["teamchat"]["dms"] if row["dmId"] == "dm_1")
    assert dm["lastTime"] == msg["timestamp"]

    # Advance another 10 real seconds -> +10 scenario minutes on external delivery
    fake_now[0] = base_real + timedelta(seconds=15)
    delivered = await async_client.post(
        "/api/teamchat/deliver",
        params=params,
        headers={"Authorization": "Bearer clock-secret"},
        json=dict(
            id="sim-delivery-1",
            sender_id="user_2",
            conversation_id="dm_1",
            conversation_type="dm",
            content="External simulated reply",
        ),
    )
    assert delivered.status_code == 200
    assert datetime.fromisoformat(delivered.json()["message"]["timestamp"]) == datetime.fromisoformat(
        "2028-09-10T09:15:00+00:00"
    )

    # PATCH switching from {start, origin, rate} -> fixed {now} replaces clock cleanly
    fixed_ts = "2030-01-15T14:30:00+02:00"
    switched = await async_client.patch(
        "/api/state", params=params, json={"data": {"clock": {"now": fixed_ts}}}
    )
    assert switched.status_code == 200
    assert switched.json()["state"]["data"]["clock"] == {"now": fixed_ts}

    edited = await async_client.put(
        "/api/teamchat/messages/" + msg["messageId"],
        params=params,
        json=dict(conversation_id="dm_1", content="Edited under fixed clock"),
    )
    assert edited.status_code == 200
    updated_msg = next(
        row
        for row in edited.json()["teamchat"]["messages"]["dm_1"]
        if row["messageId"] == msg["messageId"]
    )
    assert updated_msg["editedAt"] == fixed_ts

    # PATCH switching back from {now} -> explicit {start, origin, rate}
    back = await async_client.patch(
        "/api/state",
        params=params,
        json={
            "data": {
                "clock": {
                    "start": "2031-04-01T08:00:00+00:00",
                    "origin": fake_now[0].isoformat(),
                    "rate": 2,
                }
            }
        },
    )
    assert back.status_code == 200
    assert set(back.json()["state"]["data"]["clock"]) == {"start", "origin", "rate"}
    fake_now[0] = fake_now[0] + timedelta(seconds=30)
    sent_again = await async_client.post(
        "/api/teamchat/message",
        params=params,
        json=dict(conversation_id="general", conversation_type="channel", content="Back to sim"),
    )
    assert sent_again.status_code == 200
    assert datetime.fromisoformat(sent_again.json()["message"]["timestamp"]) == datetime.fromisoformat(
        "2031-04-01T08:01:00+00:00"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_clock",
    [
        "not-a-dict",
        {},
        {"now": "2028-01-01T00:00:00"},
        {"start": "2028-01-01T00:00:00", "rate": 1},
        {"start": "2028-01-01T00:00:00+00:00", "origin": "2028-01-01T00:00:00", "rate": 1},
        {"start": "2028-01-01T00:00:00+00:00", "rate": 0},
        {"start": "2028-01-01T00:00:00+00:00", "rate": -5},
        {"start": "2028-01-01T00:00:00+00:00", "rate": 3601},
        {"start": "2028-01-01T00:00:00+00:00", "rate": True},
        {"now": "2028-01-01T00:00:00+00:00", "start": "2028-01-01T00:00:00+00:00"},
        {"start": "2028-01-01T00:00:00+00:00", "extra": 1},
    ],
)
async def test_invalid_clock_formats_are_rejected(async_client, bad_clock):
    params = {"cookie": "bad-clock-" + uuid.uuid4().hex}
    resp = await async_client.put("/api/state", params=params, json={"data": {"clock": bad_clock}})
    assert resp.status_code == 400
