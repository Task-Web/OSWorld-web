import asyncio

import pytest

from app import dm_model, dynamic_events
from app.teamchat_service import _initial_teamchat_state

TOKEN = "admin-test-token"
AUTH = {"Authorization": "Bearer " + TOKEN}


@pytest.fixture
def registered(monkeypatch):
    chat = _initial_teamchat_state()
    current = chat["currentUser"]["userId"]
    dm = next(
        d
        for d in chat["dms"]
        if current in d["participants"] and len(d["participants"]) == 2
    )
    conv = dm["dmId"]
    sender = next(u for u in dm["participants"] if u != current)
    chat["messages"][conv] = []
    personas = {conv: dict(sender_id=sender, background="PRIVATE_FACT: no sofa beds.")}
    # Admin mode needs neither a persona file nor an audit directory.
    monkeypatch.delenv("TEAMCHAT_DM_PERSONAS_FILE", raising=False)
    monkeypatch.delenv("TEAMCHAT_DM_AUDIT_DIR", raising=False)
    monkeypatch.setenv("TEAMCHAT_DM_ADMIN_TOKEN", TOKEN)
    monkeypatch.setattr(
        dm_model,
        "model_settings",
        lambda: dict(base="https://invalid.example/v1", model="fake", key="secret-key"),
    )
    yield chat, conv, personas
    for user in list(dm_model._registered):
        dm_model.cancel(user)
    dm_model._registered.clear()
    dm_model._records.clear()
    dm_model._models.clear()
    for user in ("admin-a", "admin-b"):
        dynamic_events.cancel_dynamic_events(user)


async def admin(client, headers=AUTH, **body):
    return await client.post("/api/dm-admin", headers=headers, json=body)


async def drain():
    for session in list(dm_model._sessions.values()):
        await asyncio.gather(*list(session["tasks"]))


@pytest.mark.asyncio
async def test_admin_requires_configured_token(async_client, registered, monkeypatch):
    _, _, personas = registered
    body = dict(action="register", user_id="admin-a", personas=personas)
    assert (await admin(async_client, headers={}, **body)).status_code == 403
    wrong = {"Authorization": "Bearer wrong"}
    assert (await admin(async_client, headers=wrong, **body)).status_code == 403
    monkeypatch.delenv("TEAMCHAT_DM_ADMIN_TOKEN")
    assert (await admin(async_client, **body)).status_code == 403
    assert dm_model._registered == {}


@pytest.mark.asyncio
async def test_registered_identities_share_one_backend(
    async_client, registered, monkeypatch
):
    chat, conv, personas = registered
    seen = []

    async def reply(settings, messages):
        seen.append(messages[0]["content"])
        return "Sure.", {"total_tokens": 2}

    monkeypatch.setattr(dm_model, "complete", reply)
    other = {conv: dict(personas[conv], background="OTHER_FACT: needs a cot.")}
    for user, value in (("admin-a", personas), ("admin-b", other)):
        response = await admin(async_client, action="register", user_id=user, personas=value)
        assert response.status_code == 200
        assert response.json()["personas_sha256"] == dm_model._personas_sha256(value)
        seeded = await async_client.put(
            "/api/state", params={"cookie": user}, json={"data": {"teamchat": chat}}
        )
        assert seeded.status_code == 200
        sent = await async_client.post(
            "/api/teamchat/message",
            params={"cookie": user},
            json=dict(conversation_id=conv, conversation_type="dm", content="Hi"),
        )
        assert sent.status_code == 200
        await drain()
    assert "PRIVATE_FACT" in seen[0] and "OTHER_FACT" in seen[1]

    audit = (await admin(async_client, action="audit", user_id="admin-a")).json()
    statuses = [r["status"] for r in audit["records"]]
    assert statuses == ["ready", "started", "replied"]
    assert {r["user_id"] for r in audit["records"]} == {"admin-a"}
    assert audit["records"][0]["personas_sha256"] == dm_model._personas_sha256(personas)
    assert "secret-key" not in str(audit)


@pytest.mark.asyncio
async def test_register_is_idempotent_but_never_swaps_personas(
    async_client, registered
):
    chat, conv, personas = registered
    first = await admin(async_client, action="register", user_id="admin-a", personas=personas)
    again = await admin(async_client, action="register", user_id="admin-a", personas=personas)
    assert first.json() == again.json()
    changed = {conv: dict(personas[conv], background="Different.")}
    conflict = await admin(
        async_client, action="register", user_id="admin-a", personas=changed
    )
    assert conflict.status_code == 409
    assert dm_model._registered["admin-a"] == personas


@pytest.mark.asyncio
async def test_invalid_requests_are_rejected(async_client, registered):
    _, conv, personas = registered
    bad = {conv: dict(personas[conv], background="")}
    cases = [
        dict(action="register", user_id="admin-a", personas=bad),
        dict(action="register", user_id="admin-a", personas={}),
        dict(action="register", user_id="", personas=personas),
        dict(action="nope", user_id="admin-a"),
    ]
    await admin(async_client, action="register", user_id="admin-b", personas=personas)
    for body in cases:
        assert (await admin(async_client, **body)).status_code == 400
    missing = await admin(async_client, action="audit", user_id="unknown")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_registration_limit(async_client, registered, monkeypatch):
    _, _, personas = registered
    monkeypatch.setattr(dm_model, "MAX_REGISTERED", 1)
    ok = await admin(async_client, action="register", user_id="admin-a", personas=personas)
    full = await admin(async_client, action="register", user_id="admin-b", personas=personas)
    assert ok.status_code == 200 and full.status_code == 503
    await admin(async_client, action="release", user_id="admin-a")
    retry = await admin(async_client, action="register", user_id="admin-b", personas=personas)
    assert retry.status_code == 200


@pytest.mark.asyncio
async def test_release_cancels_pending_reply(async_client, registered, monkeypatch):
    chat, conv, personas = registered
    entered = asyncio.Event()

    async def hold(*args):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(dm_model, "complete", hold)
    await admin(async_client, action="register", user_id="admin-a", personas=personas)
    await async_client.put(
        "/api/state", params={"cookie": "admin-a"}, json={"data": {"teamchat": chat}}
    )
    await async_client.post(
        "/api/teamchat/message",
        params={"cookie": "admin-a"},
        json=dict(conversation_id=conv, conversation_type="dm", content="Hi"),
    )
    await entered.wait()
    task = next(iter(dm_model._sessions["admin-a"]["tasks"]))
    released = await admin(async_client, action="release", user_id="admin-a")
    assert released.json()["status"] == "released"
    await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled()
    assert "admin-a" not in dm_model._sessions and "admin-a" not in dm_model._records


MODEL = dict(base_url="https://model.example/v1/", model="dm-model", api_key="per-run-key")


@pytest.mark.asyncio
async def test_registered_model_is_used_without_server_settings(
    async_client, registered, monkeypatch
):
    chat, conv, personas = registered
    used = []

    def no_server_settings():
        raise ValueError("DM simulator endpoint, model or API key missing")

    async def reply(settings, messages):
        used.append(settings)
        return "Sure.", {}

    monkeypatch.setattr(dm_model, "model_settings", no_server_settings)
    monkeypatch.setattr(dm_model, "complete", reply)
    response = await admin(
        async_client, action="register", user_id="admin-a", personas=personas, model=MODEL
    )
    assert response.status_code == 200
    assert response.json()["model"] == "dm-model"
    assert "per-run-key" not in response.text
    await async_client.put(
        "/api/state", params={"cookie": "admin-a"}, json={"data": {"teamchat": chat}}
    )
    await async_client.post(
        "/api/teamchat/message",
        params={"cookie": "admin-a"},
        json=dict(conversation_id=conv, conversation_type="dm", content="Hi"),
    )
    await drain()
    assert used == [dict(base="https://model.example/v1", model="dm-model", key="per-run-key")]
    audit = await admin(async_client, action="audit", user_id="admin-a")
    assert [r["status"] for r in audit.json()["records"]] == ["ready", "started", "replied"]
    assert "per-run-key" not in audit.text
    await admin(async_client, action="release", user_id="admin-a")
    assert "admin-a" not in dm_model._models


@pytest.mark.asyncio
async def test_registered_model_is_validated_and_never_swapped(async_client, registered):
    _, _, personas = registered
    for model in (
        dict(MODEL, base_url="http://model.example/v1"),
        dict(MODEL, api_key=""),
        dict(base_url=MODEL["base_url"], model="dm-model"),
        "per-run-key",
    ):
        bad = await admin(
            async_client, action="register", user_id="admin-a", personas=personas, model=model
        )
        assert bad.status_code == 400 and "per-run-key" not in bad.text
    assert "admin-a" not in dm_model._registered
    first = await admin(
        async_client, action="register", user_id="admin-a", personas=personas, model=MODEL
    )
    again = await admin(
        async_client, action="register", user_id="admin-a", personas=personas, model=MODEL
    )
    assert first.json() == again.json()
    for model in (dict(MODEL, api_key="other-key"), None):
        swapped = await admin(
            async_client, action="register", user_id="admin-a", personas=personas, model=model
        )
        assert swapped.status_code == 409
    assert dm_model._models["admin-a"]["key"] == "per-run-key"


@pytest.mark.asyncio
async def test_audit_reports_pending_including_queued_tasks(
    async_client, registered, monkeypatch
):
    chat, conv, personas = registered
    entered = asyncio.Event()
    release = asyncio.Event()

    async def hold(settings, messages):
        entered.set()
        await release.wait()
        return "Reply.", {}

    monkeypatch.setattr(dm_model, "complete", hold)
    await admin(async_client, action="register", user_id="admin-a", personas=personas)
    await async_client.put(
        "/api/state", params={"cookie": "admin-a"}, json={"data": {"teamchat": chat}}
    )
    await async_client.post(
        "/api/teamchat/message",
        params={"cookie": "admin-a"},
        json=dict(conversation_id=conv, conversation_type="dm", content="First"),
    )
    await entered.wait()
    # Second message in the same DM queues behind the conversation lock before logging started.
    await async_client.post(
        "/api/teamchat/message",
        params={"cookie": "admin-a"},
        json=dict(conversation_id=conv, conversation_type="dm", content="Second"),
    )
    mid = (await admin(async_client, action="audit", user_id="admin-a")).json()
    assert mid["pending"] == 2
    assert [r["status"] for r in mid["records"]] == ["ready", "started"]

    release.set()
    await drain()
    done = (await admin(async_client, action="audit", user_id="admin-a")).json()
    assert done["pending"] == 0
    assert [r["status"] for r in done["records"]].count("replied") == 2
