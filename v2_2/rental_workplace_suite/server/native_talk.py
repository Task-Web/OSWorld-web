"""Authenticated native Talk boundary. NPC models cannot choose room or identity."""

import hashlib, json
from .logic import clean, fail


def register_room(s, d):
    actor = s.get("person", d["actor"])
    if actor["id"] == "alex" or "chat" not in actor.get("channels", []):
        fail(403, "Not a chat NPC")
    token = clean(d["token"], 64)
    if not token.isalnum():
        fail(422, "Invalid native room")
    creator = clean(d["creator_user"], 100)
    npc = clean(d["npc_user"], 100)
    if creator != "reference-user" or creator == npc:
        fail(403, "Unexpected native participant mapping")
    old = next((r for r in s.all("native_talk_room") if r["id"] == token), None)
    data = {"actor": actor["id"], "creator_user": creator, "npc_user": npc}
    if old and any(old[k] != v for k, v in data.items()):
        fail(409, "Existing room identity cannot be changed")
    return old or s.put("native_talk_room", data, id=token)


def import_message(s, d):
    room = s.get("native_talk_room", d["token"])
    if d.get("from_user") != room["creator_user"]:
        fail(403, "Unexpected native chat sender")
    mid = d.get("message_id")
    if not isinstance(mid, int) or isinstance(mid, bool) or mid <= 0:
        fail(422, "Invalid native message id")
    body = clean(d["body"], 32000)
    if not body:
        fail(422, "Empty chat message")
    key = room["id"] + ":" + str(mid)
    digest = hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
    old = next((r for r in s.all("native_talk_import") if r["id"] == key), None)
    if old:
        if old["digest"] != digest:
            fail(409, "Native message changed after import")
        return {"job_id": old["job_id"], "duplicate": True}
    row = s.put(
        "chat",
        {
            "sender": "alex",
            "recipients": [room["actor"]],
            "body": body,
            "subject": "",
            "thread": "native-talk:" + room["id"],
            "attachments": [],
            "sent_at": s.state()["clock"],
            "sequence": s.state()["revision"],
            "native": {
                "provider": "nextcloud-talk",
                "direction": "inbound",
                "token": room["id"],
                "message_id": mid,
                "from_user": room["creator_user"],
            },
        },
    )
    job = s.put(
        "npc_job",
        {
            "actor": room["actor"],
            "peer": "alex",
            "channel": "chat",
            "source": row["id"],
            "thread": row["thread"],
            "status": "pending",
            "created": s.state()["clock"],
            "input_version": row["version"],
            "sequence": s.state()["revision"],
        },
    )
    from .rental_npc_state import observe

    observe(s, job)
    s.put(
        "native_talk_import",
        {"digest": digest, "job_id": job["id"], "source": row["id"]},
        id=key,
    )
    s.log("alex", "native_talk.imported", row["id"], {"actor": room["actor"]})
    return {"job_id": job["id"], "duplicate": False}


def queue_reply(s, source, reply):
    native = source.get("native", {})
    if native.get("provider") == "nodebb" or native.get("direction") != "inbound":
        return
    room = s.get("native_talk_room", native["token"])
    if reply["sender"] != room["actor"] or reply["recipients"] != ["alex"]:
        fail(403, "Native reply audience mismatch")
    if reply.get("attachments"):
        fail(409, "Native Talk attachment transport is not enabled")
    ref = hashlib.sha256(
        (s.state()["id"] + ":talk:" + reply["id"]).encode()
    ).hexdigest()
    s.put(
        "chat",
        dict(
            reply,
            native={
                "direction": "outbound",
                "status": "pending",
                "token": room["id"],
                "reply_to": native["message_id"],
                "reference_id": ref,
            },
        ),
        id=reply["id"],
        version=reply["version"],
    )


def pending(s):
    if s.state()["frozen"]:
        return []
    rows = []
    for row in s.all("chat"):
        native = row.get("native", {})
        if (
            native.get("provider") == "nodebb"
            or native.get("direction") != "outbound"
            or native.get("status") != "pending"
        ):
            continue
        room = s.get("native_talk_room", native["token"])
        if row["sender"] != room["actor"] or row["recipients"] != ["alex"]:
            fail(403, "Native audience mapping changed")
        rows.append(
            {
                "id": row["id"],
                "body": row["body"],
                "actor": row["sender"],
                "npc_user": room["npc_user"],
                **native,
            }
        )
    return rows


def ack(s, d):
    row = s.get("chat", d["id"])
    native = row.get("native", {})
    if (
        native.get("provider") == "nodebb"
        or native.get("direction") != "outbound"
        or native.get("reference_id") != d.get("reference_id")
    ):
        fail(409, "Native reply identity mismatch")
    mid = d.get("provider_message_id")
    if (
        d.get("receipt_verified") is not True
        or not isinstance(mid, int)
        or isinstance(mid, bool)
        or mid <= 0
    ):
        fail(422, "Verified native receipt required")
    if native.get("status") == "delivered":
        if native["provider_message_id"] != mid:
            fail(409, "Delivery receipt changed")
        return {"status": "delivered", "duplicate": True}
    s.put(
        "chat",
        dict(row, native=dict(native, status="delivered", provider_message_id=mid)),
        id=row["id"],
        version=row["version"],
    )
    s.log(
        row["sender"], "native_talk.delivered", row["id"], {"provider_message_id": mid}
    )
    return {"status": "delivered", "duplicate": False}
