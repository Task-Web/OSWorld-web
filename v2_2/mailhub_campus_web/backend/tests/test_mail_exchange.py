from datetime import datetime, timezone

import pytest
import pytest_asyncio

from app import main

MAILBOX = "exchange-0001"
COOKIE = {"cookie": MAILBOX}
POLICY_URL = "data:application/pdf;base64,JVBERi0xLjQ="
SEED = {
    "data": {
        "user": {
            "userId": "jordan",
            "username": "Jordan Reyes",
            "email": "jordan@uni.example",
            "avatar": "",
        },
        "emails": [
            {
                "id": "policy",
                "threadId": "t-policy",
                "from": {"name": "Health Office", "email": "health@uni.example", "avatar": ""},
                "to": [{"name": "Jordan Reyes", "email": "jordan@uni.example"}],
                "subject": "Vaccination policy",
                "body": "See the attached policy.",
                "timestamp": "2028-10-20T10:00:00+08:00",
                "folder": "inbox",
                "attachments": [{"id": "a1", "name": "Policy.pdf", "url": POLICY_URL}],
            }
        ],
        "labels": [],
        "enable_notifications": "on",
        "clock": {"start": "2028-10-27T09:00:00+08:00", "rate": 6},
    }
}
CLINIC = {"name": "Cedar Clinic", "email": "availability@cedar.example"}


@pytest_asyncio.fixture(autouse=True)
async def forget_mailboxes():
    yield
    for mailbox in (MAILBOX, "exchange-0002", "never-seeded"):
        await main.store.delete_state(mailbox)


async def seed(client, body=SEED, mailbox=MAILBOX):
    return await client.put("/api/state", params={"cookie": mailbox}, json=body)


async def mailbox(client):
    return (await client.get("/api/mail", params=COOKIE)).json()


async def send(client, **body):
    payload = dict(to="availability@cedar.example", subject="Inquiry", body="Hello")
    payload.update(body)
    return await client.post("/api/mail/send", params=COOKIE, json=payload)


async def deliver(client, body, mailbox=MAILBOX):
    return await client.post("/api/mail/deliver", params={"cookie": mailbox}, json=body)


@pytest.mark.asyncio
async def test_seed_clock_stamps_sent_mail_and_the_ui_polls(async_client):
    seeded = await seed(async_client)
    assert seeded.status_code == 200
    clock = seeded.json()["state"]["data"]["clock"]
    assert clock["rate"] == 6.0 and datetime.fromisoformat(clock["origin"]).tzinfo
    box = await mailbox(async_client)
    assert box["enable_notifications"] is True
    assert set(box["mail"]) == {"user", "emails", "labels", "drafts"}

    message = (await send(async_client)).json()["mail"]["emails"][0]
    assert datetime.fromisoformat(message["timestamp"]).astimezone(timezone.utc).year == 2028
    draft = await async_client.post(
        "/api/mail/draft", params=COOKIE, json={"to": "a@b.example", "body": "x"}
    )
    drafted = next(e for e in draft.json()["mail"]["emails"] if e["folder"] == "drafts")
    assert drafted["timestamp"].startswith("2028-")


@pytest.mark.asyncio
async def test_invalid_clock_is_refused(async_client):
    for clock in (
        {"start": "2028-10-27T09:00:00"},  # no UTC offset
        {"start": "2028-10-27T09:00:00+08:00", "rate": 0},
        {"start": "2028-10-27T09:00:00+08:00", "speed": 2},
        "tomorrow",
    ):
        body = {"data": {**SEED["data"], "clock": clock}}
        assert (await seed(async_client, body, "exchange-0002")).status_code == 400


@pytest.mark.asyncio
async def test_mailbox_without_clock_keeps_server_time(async_client):
    data = {k: v for k, v in SEED["data"].items() if k != "clock"}
    await seed(async_client, {"data": data})
    message = (await send(async_client)).json()["mail"]["emails"][0]
    stamp = datetime.fromisoformat(message["timestamp"])
    assert abs((stamp - datetime.now(timezone.utc)).total_seconds()) < 60


@pytest.mark.asyncio
async def test_sent_log_outlives_deletion_and_reads_by_cursor(async_client):
    await seed(async_client)
    message = (await send(async_client)).json()["mail"]["emails"][0]
    reply = await async_client.post(
        "/api/mail/reply",
        params=COOKIE,
        json={"thread_id": "t-policy", "reply_to_id": "policy", "body": "Thanks"},
    )
    assert reply.status_code == 200
    for _ in range(2):  # trash, then delete permanently
        await async_client.post(
            "/api/mail/delete", params=COOKIE, json={"email_ids": [message["id"]]}
        )
    assert all(e["id"] != message["id"] for e in (await mailbox(async_client))["mail"]["emails"])

    log = (await async_client.get("/api/mail/sent-log", params=COOKIE)).json()
    assert [e["seq"] for e in log["events"]] == [1, 2] and log["last_seq"] == 2
    assert log["events"][0]["email"]["id"] == message["id"]
    assert log["events"][0]["email"]["to"][0]["email"] == "availability@cedar.example"
    assert log["events"][1]["email"]["threadId"] == "t-policy"
    assert log["now"].startswith("2028-")
    later = await async_client.get("/api/mail/sent-log", params={**COOKIE, "after": 2})
    assert later.json()["events"] == [] and later.json()["last_seq"] == 2


@pytest.mark.asyncio
async def test_delivery_threads_replies_and_is_idempotent(async_client):
    await seed(async_client)
    message = (await send(async_client)).json()["mail"]["emails"][0]
    body = {
        "email": {
            "id": "offer-1",
            "from": CLINIC,
            "subject": "Re: Inquiry",
            "body": "Slots",
            "attachments": [{"name": "Slots.pdf", "url": POLICY_URL}],
        },
        "in_reply_to": message["id"],
    }
    first = await deliver(async_client, body)
    assert first.status_code == 200 and first.json()["thread_id"] == message["threadId"]
    assert datetime.fromisoformat(first.json()["timestamp"]).year == 2028
    again = await deliver(async_client, body)
    assert again.json() == first.json()
    changed = {**body, "email": {**body["email"], "body": "Other slots"}}
    assert (await deliver(async_client, changed)).status_code == 409
    missing = {**body, "email": {**body["email"], "id": "offer-2"}, "in_reply_to": "nope"}
    assert (await deliver(async_client, missing)).status_code == 404
    assert (await deliver(async_client, {"email": {"id": "x"}})).status_code == 400

    emails = (await mailbox(async_client))["mail"]["emails"]
    assert [e["id"] for e in emails].count("offer-1") == 1
    delivered = next(e for e in emails if e["id"] == "offer-1")
    assert delivered["folder"] == "inbox" and delivered["read"] is False
    assert delivered["to"][0]["email"] == "jordan@uni.example"
    assert delivered["attachments"][0]["url"] == POLICY_URL
    # Deliveries are incoming mail, not part of the sent log.
    log = (await async_client.get("/api/mail/sent-log", params=COOKIE)).json()
    assert [e["email"]["id"] for e in log["events"]] == [message["id"]]


@pytest.mark.asyncio
async def test_delivery_and_log_need_an_existing_mailbox(async_client):
    body = {"email": {"id": "x", "from": CLINIC, "subject": "s", "body": "b"}}
    assert (await deliver(async_client, body, "never-seeded")).status_code == 404
    log = await async_client.get("/api/mail/sent-log", params={"cookie": "never-seeded"})
    assert log.status_code == 404
    assert not await main.store.contains_state("never-seeded")


@pytest.mark.asyncio
async def test_delivery_does_not_overwrite_concurrent_user_changes(async_client):
    await seed(async_client)
    await async_client.patch(
        "/api/mail/email/policy", params=COOKIE, json={"updates": {"starred": True}}
    )
    body = {"email": {"id": "notice", "from": CLINIC, "subject": "Notice", "body": "b"}}
    await deliver(async_client, body)
    emails = {e["id"]: e for e in (await mailbox(async_client))["mail"]["emails"]}
    assert emails["policy"]["starred"] is True and "notice" in emails

@pytest.mark.asyncio
async def test_fixed_clock_patch_controls_send_and_delivery_timestamps(async_client):
    import copy
    body=copy.deepcopy(SEED)
    body["data"]["clock"]={"now":"2033-05-06T12:30:00+01:00"}
    assert (await seed(async_client,body)).status_code==200
    first=(await send(async_client)).json()["mail"]["emails"][0]
    assert datetime.fromisoformat(first["timestamp"])==datetime.fromisoformat(body["data"]["clock"]["now"])
    updated="2033-05-07T09:00:00+01:00"
    response=await async_client.patch("/api/state",params=COOKIE,json={"data":{"clock":{"now":updated}}})
    assert response.status_code==200
    delivered=await deliver(async_client,{"email":{"id":"fixed-time","from":CLINIC,"subject":"Reply","body":"Available"}})
    assert delivered.status_code==200
    messages=(await mailbox(async_client))["mail"]["emails"]
    message=next(m for m in messages if m["id"]=="fixed-time")
    assert datetime.fromisoformat(message["timestamp"])==datetime.fromisoformat(updated)
    assert (await async_client.patch("/api/state",params=COOKIE,json={"data":{"clock":{"now":"tomorrow"}}})).status_code==400


@pytest.mark.asyncio
async def test_delivery_threads_reply_after_sent_message_is_deleted(async_client):
    await seed(async_client)
    sent = (await send(async_client)).json()["mail"]["emails"][0]
    for _ in range(2):
        await async_client.post(
            "/api/mail/delete", params=COOKIE, json={"email_ids": [sent["id"]]}
        )
    assert all(e["id"] != sent["id"] for e in (await mailbox(async_client))["mail"]["emails"])
    reply = await deliver(
        async_client,
        {
            "email": {
                "id": "reply-after-delete",
                "from": CLINIC,
                "subject": "Re: Inquiry",
                "body": "Available slots",
            },
            "in_reply_to": sent["id"],
        },
    )
    assert reply.status_code == 200
    assert reply.json()["thread_id"] == sent["threadId"]


def test_sent_log_preserves_authored_text_separately_from_displayed_quote():
    from app.exchange import record_sent

    state = {}
    displayed = {
        "id": "reply",
        "body": '<div>Actual reply</div><div class="gmail_quote">Earlier mail</div>',
    }
    record_sent(state, displayed, authored_body="Actual reply")
    assert state["sent_log"][0]["authored_body"] == "Actual reply"
    assert state["sent_log"][0]["email"]["body"] == displayed["body"]
