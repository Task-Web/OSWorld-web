"""Private NodeBB boundary: pin native identities, rooms and verified receipts."""

import hashlib, json, time
from datetime import datetime, timezone
from .logic import clean, fail


def positive(value):
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        fail(422, "Positive native id required")
    return value


def register_actor(s, d):
    person = s.get("person", d["actor"])
    if person["id"] == "alex" or "chat" not in person.get("channels", []):
        fail(403, "Not a chat NPC")
    creator = positive(d["creator_uid"])
    npc = positive(d["npc_uid"])
    if creator == npc:
        fail(403, "Native sender and recipient must differ")
    identities = s.all("native_social_actor")
    old = next((r for r in identities if r["id"] == person["id"]), None)
    if any(
        r["creator_uid"] != creator or (r["id"] != person["id"] and r["npc_uid"] == npc)
        for r in identities
    ):
        fail(409, "Native identity collision")
    data = {"creator_uid": creator, "npc_uid": npc}
    if old and any(old[k] != v for k, v in data.items()):
        fail(409, "Native role cannot be reassigned")
    return old or s.put("native_social_actor", data, id=person["id"])


def import_message(s, d):
    role = s.get("native_social_actor", d["actor"])
    if (
        d.get("from_uid") != role["creator_uid"]
        or d.get("creator_uid") != role["creator_uid"]
        or d.get("npc_uid") != role["npc_uid"]
    ):
        fail(403, "Unexpected native sender or audience")
    room_id = positive(d["room_id"])
    mid = positive(d["message_id"])
    if not isinstance(d.get("body"), str):
        fail(422, "Text body required")
    body = clean(d["body"], 32000)
    if not body:
        fail(422, "Empty message")
    source_hash = hashlib.sha256(d["body"].encode()).hexdigest()
    if source_hash != d.get("source_hash"):
        fail(422, "Native source hash mismatch")
    room = next(
        (r for r in s.all("native_social_room") if r["id"] == str(room_id)), None
    )
    mapping = {
        "actor": role["id"],
        "creator_uid": role["creator_uid"],
        "npc_uid": role["npc_uid"],
    }
    if room and any(room[k] != v for k, v in mapping.items()):
        fail(409, "Native room audience changed")
    if not room:
        room = s.put("native_social_room", mapping, id=str(room_id))
    key = str(room_id) + ":" + str(mid)
    digest = hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
    old = next((r for r in s.all("native_social_import") if r["id"] == key), None)
    if old:
        if old["digest"] != digest:
            fail(409, "Native message changed after import")
        return {"job_id": old["job_id"], "duplicate": True}
    sent_at = s.state()["clock"]
    if d.get("timestamp") is not None:
        stamp = d["timestamp"]
        if not isinstance(stamp, (int, float)) or isinstance(stamp, bool):
            fail(422, "Invalid source timestamp")
        try:
            moment = datetime.fromtimestamp(stamp / 1000, tz=timezone.utc)
            state = s.state()
            business = datetime.fromisoformat(state["clock"]).timestamp()
            stage = state.get("business_clock_mode") == "stage"
            # Native product timers continue inside a fixed business stage.
            # Check the authenticated source against its actual native clock,
            # while recording task receipt/ordering on the business clock.
            ceiling = (
                max(business, time.time() + state["clock_offset_seconds"])
                if stage
                else datetime.fromisoformat(sent_at).timestamp()
            )
            if moment.year < 2000 or moment.timestamp() > ceiling + 60:
                fail(422, "Source clock outside allowed range")
            if not stage:
                sent_at = moment.isoformat()
        except (ValueError, OverflowError, OSError):
            fail(422, "Invalid source timestamp")
    row = s.put(
        "chat",
        {
            "sender": "alex",
            "recipients": [role["id"]],
            "body": body,
            "subject": "",
            "thread": "native-social:" + str(room_id),
            "attachments": [],
            "sent_at": sent_at,
            "sequence": s.state()["revision"],
            "native": {
                "provider": "nodebb",
                "direction": "inbound",
                "room_id": room_id,
                "message_id": mid,
                "source_hash": source_hash,
                **(
                    {"source_timestamp_ms": d["timestamp"]}
                    if d.get("timestamp") is not None
                    else {}
                ),
            },
        },
    )
    job = s.put(
        "npc_job",
        {
            "actor": role["id"],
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
        "native_social_import",
        {"digest": digest, "job_id": job["id"], "source": row["id"]},
        id=key,
    )
    s.log(
        "alex",
        "native_social.imported",
        row["id"],
        {"actor": role["id"], "provider_message_id": mid},
    )
    return {"job_id": job["id"], "duplicate": False}


def queue_reply(s, source, reply):
    native = source.get("native", {})
    if native.get("provider") != "nodebb" or native.get("direction") != "inbound":
        return
    room = s.get("native_social_room", str(native["room_id"]))
    if reply["sender"] != room["actor"] or reply["recipients"] != ["alex"]:
        fail(403, "Native reply audience mismatch")
    if reply.get("attachments"):
        fail(409, "Native social attachments are not enabled")
    ref = hashlib.sha256(
        (s.state()["id"] + ":social:" + reply["id"]).encode()
    ).hexdigest()
    s.put(
        "chat",
        dict(
            reply,
            native={
                "provider": "nodebb",
                "direction": "outbound",
                "status": "pending",
                "room_id": native["room_id"],
                "source_mid": native["message_id"],
                "source_hash": native["source_hash"],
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
            native.get("provider") != "nodebb"
            or native.get("direction") != "outbound"
            or native.get("status") != "pending"
        ):
            continue
        room = s.get("native_social_room", str(native["room_id"]))
        role = s.get("native_social_actor", room["actor"])
        if (
            row["sender"] != room["actor"]
            or row["recipients"] != ["alex"]
            or role["npc_uid"] != room["npc_uid"]
        ):
            fail(403, "Native audience mapping changed")
        rows.append(
            {
                "id": row["id"],
                "sequence": row.get("sequence", 0),
                "body": row["body"],
                "actor": room["actor"],
                "npc_uid": room["npc_uid"],
                "creator_uid": room["creator_uid"],
                **native,
            }
        )
    return sorted(rows, key=lambda r: (r["sequence"], r["id"]))


def ack(s, d):
    row = s.get("chat", d["id"])
    native = row.get("native", {})
    if (
        native.get("provider") != "nodebb"
        or native.get("direction") != "outbound"
        or native.get("reference_id") != d.get("reference_id")
    ):
        fail(409, "Native reply identity mismatch")
    mid = positive(d.get("provider_message_id"))
    if d.get("receipt_verified") is not True:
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
        row["sender"],
        "native_social.delivered",
        row["id"],
        {"provider_message_id": mid},
    )
    return {"status": "delivered", "duplicate": False}
