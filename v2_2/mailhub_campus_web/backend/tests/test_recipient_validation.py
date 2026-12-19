"""Recipient validation through the normal HTTP and MCP send paths."""

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app import main
from app.mail_runtime import MailRuntime
from app.state_database import StateDatabase
from app.state_store import StateStore


@pytest.fixture(autouse=True)
def isolated_mailbox(monkeypatch, tmp_path):
    database = StateDatabase(tmp_path)
    monkeypatch.setattr(main, "store", StateStore(database=database))
    runtime = MailRuntime()
    runtime.after_send = AsyncMock()
    monkeypatch.setattr(main.app.state, "mail_runtime", runtime)
    return database


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["to", "cc", "bcc"])
@pytest.mark.parametrize(
    "address",
    [
        "it@example.teststudent@example.test",
        "missing-at",
        "student@",
        "a b@example.test",
        "a@example..test",
        "a@example.test\r\nBcc: victim@example.test",
    ],
)
async def test_bad_recipient_preserves_mailbox_and_draft(
    async_client, isolated_mailbox, field, address
):
    draft = await async_client.post(
        "/api/mail/draft", json={"to": address, "body": "Still editing"}
    )
    assert draft.status_code == 200
    user = draft.json()["user_id"]
    before = (await main.store.get_state(user)).model_dump_json()
    response = await async_client.post(
        "/api/mail/send",
        json={
            "to": "student@example.test",
            field: address,
            "draft_id": draft.json()["draft_id"],
        },
    )
    assert response.status_code == 400
    assert f"Invalid {field.title()} recipient address" in response.json()["detail"]
    assert (await main.store.get_state(user)).model_dump_json() == before
    assert (
        await StateStore(database=isolated_mailbox).get_state(user)
    ).model_dump_json() == before
    main.app.state.mail_runtime.after_send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "address,expected",
    [
        ("student@example.test", [("student@example.test", "student@example.test")]),
        ("Isaac Cooper <isaac@example.test>", [("Isaac Cooper", "isaac@example.test")]),
        (
            '"Cooper, Isaac" <isaac@example.test>, other@example.test',
            [
                ("Cooper, Isaac", "isaac@example.test"),
                ("other@example.test", "other@example.test"),
            ],
        ),
        ('"x@y"@example.test', [('"x@y"@example.test', '"x@y"@example.test')]),
        ('"x,y"@example.test', [('"x,y"@example.test', '"x,y"@example.test')]),
    ],
)
async def test_valid_recipients_commit_and_remove_draft(
    async_client, address, expected
):
    draft = await async_client.post("/api/mail/draft", json={"to": "unfinished"})
    response = await async_client.post(
        "/api/mail/send",
        json={
            "to": address,
            "cc": None,
            "bcc": "",
            "draft_id": draft.json()["draft_id"],
        },
    )
    assert response.status_code == 200, response.text
    state = (await main.store.get_state(response.json()["user_id"])).data
    sent = state["sent_log"][0]["email"]
    assert [(a["name"], a["email"]) for a in sent["to"]] == expected
    assert sent["cc"] == sent["bcc"] == []
    assert not any(m["id"] == draft.json()["draft_id"] for m in state["emails"])
    main.app.state.mail_runtime.after_send.assert_awaited_once()


@pytest.mark.asyncio
async def test_mcp_rejects_bad_optional_recipient_and_accepts_display_names():
    before = (await main.store.get_state("teacher")).model_dump_json()
    with pytest.raises(HTTPException) as rejected:
        await main.mcp_mail_send(
            "a@example.test", cc="a@example.testb@example.test", user_cookie="teacher"
        )
    assert rejected.value.status_code == 400
    assert (await main.store.get_state("teacher")).model_dump_json() == before
    response = await main.mcp_mail_send(
        "a@example.test",
        cc="Copy <copy@example.test>, c2@example.test",
        bcc="Private <private@example.test>",
        user_cookie="teacher",
    )
    sent = response["mail"]["sent_log"][0]["email"]
    assert [a["email"] for a in sent["cc"]] == ["copy@example.test", "c2@example.test"]
    assert sent["bcc"][0] == {"name": "Private", "email": "private@example.test"}


@pytest.mark.asyncio
async def test_send_requires_a_recipient(async_client):
    before = (await main.store.get_state("teacher")).model_dump_json()
    response = await async_client.post(
        "/api/mail/send", params={"cookie": "teacher"}, json={"to": "", "cc": None}
    )
    assert response.status_code == 400
    assert "at least one valid recipient" in response.json()["detail"]
    assert (await main.store.get_state("teacher")).model_dump_json() == before
    main.app.state.mail_runtime.after_send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("entry", ["http", "mcp"])
@pytest.mark.parametrize("reply_all", [False, True])
async def test_reply_to_own_sent_message_uses_its_recipients(
    async_client, entry, reply_all
):
    sent = await async_client.post(
        "/api/mail/send",
        json={
            "to": "student@example.test",
            "cc": "office@example.test",
            "bcc": "private@example.test",
        },
    )
    user = sent.json()["user_id"]
    source = sent.json()["mail"]["emails"][0]
    if entry == "http":
        response = await async_client.post(
            "/api/mail/reply",
            json={
                "thread_id": source["threadId"],
                "body": "Follow-up",
                "reply_all": reply_all,
            },
        )
        assert response.status_code == 200, response.text
    else:
        await main.mcp_mail_reply(
            source["threadId"], "Follow-up", reply_all=reply_all, user_cookie=user
        )
    reply = (await main.store.get_state(user)).data["sent_log"][-1]["email"]
    expected = ["student@example.test"]
    if reply_all:
        expected.append("office@example.test")
    assert [r["email"] for r in reply["to"]] == expected
    assert reply["bcc"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("entry", ["http", "mcp"])
@pytest.mark.parametrize("reply_all", [False, True])
async def test_invalid_reply_recipient_preserves_state(async_client, entry, reply_all):
    mailbox = (await async_client.get("/api/mail")).json()
    user = mailbox["user_id"]
    data = mailbox["mail"]
    source = data["emails"][0]
    bad = "first@example.testsecond@example.test"
    if reply_all:
        source["cc"] = [{"email": bad}]
    else:
        source["from"]["email"] = bad
    await main.store.replace_state(user, {"data": data})
    before = (await main.store.get_state(user)).model_dump_json()
    if entry == "http":
        response = await async_client.post(
            "/api/mail/reply",
            json={
                "thread_id": source["threadId"],
                "reply_to_id": source["id"],
                "body": "Reply",
                "reply_all": reply_all,
            },
        )
        assert response.status_code == 400
    else:
        with pytest.raises(HTTPException) as rejected:
            await main.mcp_mail_reply(
                source["threadId"],
                "Reply",
                reply_all=reply_all,
                reply_to_id=source["id"],
                user_cookie=user,
            )
        assert rejected.value.status_code == 400
    assert (await main.store.get_state(user)).model_dump_json() == before
    main.app.state.mail_runtime.after_send.assert_not_awaited()
