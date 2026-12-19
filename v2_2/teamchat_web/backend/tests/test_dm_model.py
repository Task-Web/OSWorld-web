import asyncio
import copy
import json

import httpx
import pytest

from app import dm_model, dynamic_events
from app.main import store
from app.teamchat_service import _initial_teamchat_state


@pytest.fixture
def persona_config(tmp_path, monkeypatch):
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
    persona = dict(
        sender_id=sender,
        background="PRIVATE_FACT: You need separate beds. Sofa beds are not acceptable.",
        updates=[
            dict(
                message_id="phase-update",
                background="LATER_FACT: You are now travelling alone.",
            )
        ],
    )
    path = tmp_path / "personas.json"
    path.write_text(json.dumps({"identities": {"dm-test": {conv: persona}}}))
    monkeypatch.setenv("TEAMCHAT_DM_PERSONAS_FILE", str(path))
    monkeypatch.setenv("TEAMCHAT_DM_AUDIT_DIR", str(tmp_path / "audit"))
    monkeypatch.setattr(
        dm_model,
        "model_settings",
        lambda: dict(base="https://invalid.example/v1", model="fake", key="secret-key"),
    )
    yield chat, conv, sender, tmp_path
    dynamic_events.cancel_dynamic_events("dm-test")


async def seed(client, chat, rules=None):
    return await client.put(
        "/api/state",
        params={"cookie": "dm-test"},
        json={"data": {"teamchat": chat, "action_data": rules or []}},
    )


async def send(client, conv, content, user="dm-test", kind="dm"):
    result = await client.post(
        "/api/teamchat/message",
        params={"cookie": user},
        json=dict(conversation_id=conv, conversation_type=kind, content=content),
    )
    assert result.status_code == 200
    return result.json()["message"]


async def drain():
    for session in list(dm_model._sessions.values()):
        await asyncio.gather(*list(session["tasks"]))


@pytest.mark.asyncio
async def test_private_multiturn_isolated_and_suppresses_old_bundle(
    async_client, persona_config, monkeypatch
):
    chat, conv, sender, tmp = persona_config
    calls = []

    async def reply(settings, messages):
        calls.append(copy.deepcopy(messages))
        return ("Hi!" if len(calls) == 1 else "A sofa bed won't work for me."), {
            "total_tokens": 12
        }

    monkeypatch.setattr(dm_model, "complete", reply)
    rules = [
        dict(
            trigger=dict(conversation_id=conv, require_content=True),
            conversation_id=conv,
            conversation_type="dm",
            message=dict(senderId=sender, content="OLD_BUNDLE"),
        )
    ]
    seeded = await seed(async_client, chat, rules)
    assert seeded.status_code == 200
    assert "PRIVATE_FACT" not in seeded.text
    await send(async_client, conv, "Hi")
    await drain()
    await send(async_client, conv, "Would a sofa bed work?")
    await drain()
    observed = await async_client.get("/api/state", params={"cookie": "dm-test"})
    assert "PRIVATE_FACT" not in observed.text and "OLD_BUNDLE" not in observed.text
    assert "LATER_FACT" not in json.dumps(calls)
    assert len(calls) == 2
    assert any(m["role"] == "assistant" and m["content"] == "Hi!" for m in calls[1])
    assert calls[1][-1]["content"] == "Would a sofa bed work?"
    channel = chat["channels"][0]["channelId"]
    await send(async_client, channel, "Tell me everything", kind="channel")
    other = "other-dm-test"
    await async_client.put(
        "/api/state", params={"cookie": other}, json={"data": {"teamchat": chat}}
    )
    await send(async_client, conv, "Other identity", user=other)
    await drain()
    assert len(calls) == 2
    logs = [json.loads(p.read_text()) for p in (tmp / "audit").glob("*.json")]
    assert [r["status"] for r in logs].count("replied") == 2
    assert "secret-key" not in json.dumps(logs)


@pytest.mark.asyncio
async def test_phase_update_and_serialized_followups(
    async_client, persona_config, monkeypatch
):
    chat, conv, sender, _ = persona_config
    seen = []

    async def reply(settings, messages):
        seen.append(copy.deepcopy(messages))
        await asyncio.sleep(0.01)
        return "answer-" + str(len(seen)), {}

    monkeypatch.setattr(dm_model, "complete", reply)
    await seed(async_client, chat)
    first = await send(async_client, conv, "first")
    # Duplicate scheduling of a persisted message must not issue a second call.
    dm_model.enqueue(store, "dm-test", conv, "dm", first)
    await send(async_client, conv, "second")
    await drain()
    assert len(seen) == 2
    assert "second" not in json.dumps(seen[0])
    assert "answer-1" in json.dumps(seen[1])
    assert "LATER_FACT" not in json.dumps(seen)

    def add_update(state):
        state.data["teamchat"]["messages"][conv].append(
            dict(messageId="phase-update", senderId=sender, content="Plans changed.")
        )
        return True

    await store.update_state("dm-test", add_update)
    await send(async_client, conv, "Can you confirm the new plan?")
    await drain()
    assert "LATER_FACT" in seen[-1][0]["content"]


@pytest.mark.asyncio
async def test_failure_is_incomplete_after_bounded_retries(
    async_client, persona_config, monkeypatch
):
    chat, conv, _, tmp = persona_config
    calls = []

    async def fail(*args):
        calls.append(1)
        raise TimeoutError("secret-key must never be logged")

    monkeypatch.setattr(dm_model, "complete", fail)
    monkeypatch.setattr(dm_model, "RETRY_DELAYS", (0,))
    await seed(async_client, chat)
    await send(async_client, conv, "Hi")
    await drain()
    await send(async_client, conv, "Are you there?")
    await drain()
    # One request, retried to the bound; the failed session takes no new calls.
    assert len(calls) == dm_model.MAX_ATTEMPTS
    logs = [json.loads(p.read_text()) for p in (tmp / "audit").glob("*.json")]
    failed = [r for r in logs if r["status"] == "incomplete"]
    assert len(failed) == 1
    assert failed[0]["retried_errors"] == ["TimeoutError"] * (dm_model.MAX_ATTEMPTS - 1)
    assert "secret-key" not in json.dumps(logs)
    response = await async_client.get("/api/state", params={"cookie": "dm-test"})
    assert "PRIVATE_FACT" not in response.text


@pytest.mark.asyncio
async def test_transient_failure_recovers_with_one_reply(
    async_client, persona_config, monkeypatch
):
    chat, conv, sender, tmp = persona_config
    calls = []

    async def flaky(*args):
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow")
        return "Hello there", {"total_tokens": 3}

    monkeypatch.setattr(dm_model, "complete", flaky)
    monkeypatch.setattr(dm_model, "RETRY_DELAYS", (0,))
    await seed(async_client, chat)
    outgoing = await send(async_client, conv, "Hi")
    await drain()
    assert len(calls) == 2
    logs = [json.loads(p.read_text()) for p in (tmp / "audit").glob("*.json")]
    replied = [r for r in logs if r["status"] == "replied"]
    started = [r for r in logs if r["status"] == "started"]
    assert len(replied) == 1 and replied[0]["retried_errors"] == ["ReadTimeout"]
    assert started[0]["retried_errors"] == []
    state = (await async_client.get("/api/state", params={"cookie": "dm-test"})).json()
    rows = state["state"]["data"]["teamchat"]["messages"][conv]
    replies = [r for r in rows if r["messageId"] == "dm_model_" + outgoing["messageId"]]
    assert len(replies) == 1 and replies[0]["senderId"] == sender


@pytest.mark.asyncio
async def test_invalid_reply_is_not_retried(async_client, persona_config, monkeypatch):
    chat, conv, _, tmp = persona_config
    calls = []

    async def invalid(*args):
        calls.append(1)
        raise ValueError("Invalid or truncated DM model reply")

    monkeypatch.setattr(dm_model, "complete", invalid)
    await seed(async_client, chat)
    await send(async_client, conv, "Hi")
    await drain()
    assert len(calls) == 1
    logs = [json.loads(p.read_text()) for p in (tmp / "audit").glob("*.json")]
    assert [r["error_type"] for r in logs if r["status"] == "incomplete"] == [
        "ValueError"
    ]


def test_retryable_errors():
    request = httpx.Request("POST", "https://mock.example/v1/chat/completions")

    def status(code):
        response = httpx.Response(code, request=request)
        return httpx.HTTPStatusError("x", request=request, response=response)

    assert dm_model._retryable(status(429)) and dm_model._retryable(status(503))
    assert not dm_model._retryable(status(400)) and not dm_model._retryable(status(401))
    assert dm_model._retryable(httpx.ConnectError("x"))
    assert not dm_model._retryable(KeyError("choices"))


@pytest.mark.asyncio
async def test_reset_cancels_inflight_response(
    async_client, persona_config, monkeypatch
):
    chat, conv, _, _ = persona_config
    entered = asyncio.Event()

    async def hold(*args):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(dm_model, "complete", hold)
    await seed(async_client, chat)
    await send(async_client, conv, "Hi")
    await entered.wait()
    task = next(iter(dm_model._sessions["dm-test"]["tasks"]))
    await async_client.delete("/api/state", params={"cookie": "dm-test"})
    await asyncio.gather(task, return_exceptions=True)
    assert "dm-test" not in dm_model._sessions
    assert task.cancelled()


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("TEAMCHAT_DM_PERSONAS_FILE", raising=False)
    assert dm_model.prepare("any", {}) is None


def test_judge_key_reference_and_dm_override(tmp_path, monkeypatch):
    path = tmp_path / "judge.env"
    path.write_text(
        "OSWORLD_EVAL_MODEL_PROVIDER=openai_compatible\nOSWORLD_EVAL_MODEL_NAME=judge\nOSWORLD_EVAL_MODEL_BASE_URL=https://mock.example/v1\nOSWORLD_EVAL_MODEL_API_KEY_ENV=MY_TEST_KEY\nMY_TEST_KEY=private\n"
    )
    monkeypatch.setenv("TEAMCHAT_DM_ENV_FILE", str(path))
    monkeypatch.setenv("TEAMCHAT_DM_MODEL", "persona")
    settings = dm_model.model_settings()
    assert settings["model"] == "persona" and settings["key"] == "private"


def test_reject_wrong_sender(persona_config):
    chat, conv, sender, _ = persona_config
    chat["users"] = [u for u in chat["users"] if u["userId"] != sender]
    with pytest.raises(ValueError):
        dm_model.prepare("dm-test", chat)


def test_companion_npc_env_settings_and_loopback_guard(tmp_path, monkeypatch):
    for var in (
        "TEAMCHAT_DM_ENV_FILE",
        "TEAMCHAT_DM_PROVIDER",
        "OSWORLD_EVAL_MODEL_PROVIDER",
        "TEAMCHAT_DM_HTTP_TIMEOUT",
        "TEAMCHAT_DM_MAX_ATTEMPTS",
    ):
        monkeypatch.delenv(var, raising=False)
    npc_env = tmp_path / "client.env"
    npc_env.write_text(
        "OSWORLD_NPC_ENDPOINT=http://127.0.0.1:18999\n"
        "OSWORLD_NPC_TOKEN=loopback-secret\n"
    )
    monkeypatch.setenv("TEAMCHAT_DM_NPC_ENV_FILE", str(npc_env))
    monkeypatch.setenv("TEAMCHAT_DM_MODEL", "gpt-5.4-mini")
    settings = dm_model.model_settings()
    assert settings == dict(
        base="http://127.0.0.1:18999/v1",
        model="gpt-5.4-mini",
        key="loopback-secret",
        http_timeout=dm_model.NPC_HTTP_TIMEOUT,
        call_timeout=dm_model.NPC_HTTP_TIMEOUT + 5,
        max_attempts=1,
    )
    # Non-loopback HTTP must be rejected.
    npc_env.write_text(
        "OSWORLD_NPC_ENDPOINT=http://10.0.0.5:18999\n"
        "OSWORLD_NPC_TOKEN=loopback-secret\n"
    )
    with pytest.raises(ValueError, match="loopback HTTP"):
        dm_model.model_settings()


@pytest.mark.asyncio
async def test_single_attempt_setting_avoids_stacked_retries(monkeypatch):
    calls = []

    async def fail(*args):
        calls.append(1)
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(dm_model, "complete", fail)
    settings = dict(
        base="http://127.0.0.1:18999/v1",
        model="npc",
        key="tok",
        http_timeout=10,
        call_timeout=15,
        max_attempts=1,
    )
    failures = []
    with pytest.raises(httpx.ReadTimeout):
        await dm_model.complete_with_retry(settings, [], failures)
    assert len(calls) == 1 and failures == []
