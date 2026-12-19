"""Private transport boundary for authentic mail; models cannot select identities."""

import base64
import hashlib
import json
from pathlib import Path
import re
from .logic import clean, fail


def header(value, limit=998):
    value = clean(value, limit)
    if "\r" in value or "\n" in value:
        fail(422, "Invalid mail header")
    return value


def import_mail(s, data):
    actor = s.get("person", "alex")
    if data.get("from_address", "").lower() != actor["email"].lower():
        fail(403, "Only verified creator-origin mail may enter the NPC inbox")
    target = next(
        (
            p
            for p in s.all("person")
            if p["email"].lower() == data.get("to_address", "").lower()
        ),
        None,
    )
    if not target or target["id"] == "alex" or "mail" not in target.get("channels", []):
        fail(403, "Unknown or unavailable NPC mailbox")
    key = header(data["transport_id"], 200)
    source_id = header(data["message_id"])
    if not source_id.startswith("<") or not source_id.endswith(">"):
        fail(422, "A valid source Message-ID is required")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    prior = next((r for r in s.all("native_import") if r["id"] == key), None)
    if prior:
        if prior["digest"] != digest:
            fail(409, "Native transport identity reused with different content")
        return {
            "mail_id": prior["mail_id"],
            "job_id": prior["job_id"],
            "duplicate": True,
        }
    files = []
    items = data.get("attachments", [])
    if not isinstance(items, list) or len(items) > 10:
        fail(422, "Invalid attachment collection")
    from .mail_attachments import expand_attachments, AttachmentLimitError

    try:
        expanded = expand_attachments(items)
    except AttachmentLimitError as exc:
        fail(413, str(exc))
    except (ValueError, KeyError, TypeError) as exc:
        fail(422, str(exc))
    for item in expanded:
        raw = base64.b64decode(item["data"], validate=True)
        safe_name = (
            Path(
                re.sub(r"[\r\n\x00]+", " ", str(item.get("name") or "attachment"))
            ).name.strip()[:200]
            or "attachment"
        )
        safe_desc = re.sub(
            r"[\r\n\x00]+", " ", str(item.get("description") or "")
        ).strip()[:500]
        safe_mime = (
            re.sub(
                r"[\r\n\x00]+",
                " ",
                str(item.get("mime") or "application/octet-stream"),
            ).strip()[:120]
            or "application/octet-stream"
        )
        record = {
            "owner": "alex",
            "name": clean(safe_name, 200),
            "description": clean(safe_desc, 500),
            "mime": header(safe_mime, 120),
            "size": len(raw),
            "data": item["data"],
            "sha256": hashlib.sha256(raw).hexdigest(),
            "shared_with": [target["id"]],
            "public": False,
        }
        if item["parent"] is not None:
            record["forwarded_from"] = files[item["parent"]]
        f = s.put("file", record)
        files.append(f["id"])
    thread = ""
    for previous in s.all("mail"):
        if (
            previous.get("native", {}).get("message_id") == data.get("in_reply_to")
            and previous["sender"] == target["id"]
            and "alex" in previous["recipients"]
        ):
            thread = previous["thread"]
    body = clean(data["body"], 32000)
    if not body and not files:
        fail(422, "Message has no readable body or attachment")
    context_ad = None
    if target.get("formal_role"):
        from .formal_market import referenced_ad

        context_ad = referenced_ad(s, body, target["id"])
    row = s.put(
        "mail",
        {
            "sender": "alex",
            "recipients": [target["id"]],
            "subject": header(data.get("subject", ""), 200),
            "body": body,
            "thread": thread or key,
            "context_ad": context_ad,
            "attachments": files,
            "sent_at": s.state()["clock"],
            "sequence": s.state()["revision"],
            "native": {
                "direction": "inbound",
                "transport_id": key,
                "message_id": source_id,
                **(
                    {"raw_mime_b64": data["raw_mime_b64"]}
                    if isinstance(data.get("raw_mime_b64"), str)
                    else {}
                ),
                **(
                    {"raw_mime_oversize": True} if data.get("raw_mime_oversize") else {}
                ),
            },
        },
    )
    job = s.put(
        "npc_job",
        {
            "actor": target["id"],
            "peer": "alex",
            "channel": "mail",
            "source": row["id"],
            "thread": row["thread"],
            "context_ad": context_ad,
            "status": "pending",
            "created": s.state()["clock"],
            "input_version": row["version"],
            "sequence": s.state()["revision"],
        },
    )
    from .rental_npc_state import observe

    observe(s, job)
    s.put(
        "native_import",
        {"digest": digest, "mail_id": row["id"], "job_id": job["id"]},
        id=key,
    )
    s.log(
        "alex",
        "native_mail.imported",
        row["id"],
        {"target": target["id"], "transport_id": key},
    )
    return {"mail_id": row["id"], "job_id": job["id"], "duplicate": False}


def queue_reply(s, source, reply):
    native = source.get("native", {})
    if native.get("direction") != "inbound":
        return
    mid = (
        "<"
        + hashlib.sha256((s.state()["id"] + ":" + reply["id"]).encode()).hexdigest()
        + "@postbox.rental.test>"
    )
    s.put(
        "mail",
        dict(
            reply,
            native={
                "direction": "outbound",
                "status": "pending",
                "message_id": mid,
                "in_reply_to": native["message_id"],
                "source_transport_id": native["transport_id"],
            },
        ),
        id=reply["id"],
        version=reply["version"],
    )


def pending_mail(s):
    if s.state()["frozen"]:
        return []
    rows = []
    for r in s.all("mail"):
        n = r.get("native", {})
        if n.get("direction") != "outbound" or n.get("status") != "pending":
            continue
        if len(r["recipients"]) != 1 or r["recipients"][0] != "alex":
            fail(409, "Unsupported native NPC reply audience")
        sender = s.get("person", r["sender"])
        recipient = s.get("person", "alex")
        files = [s.get("file", id) for id in r.get("attachments", [])]
        if any(
            "alex" not in f.get("shared_with", []) and f.get("owner") != "alex"
            for f in files
        ):
            fail(403, "Reply attachment not authorized for recipient")
        rows.append(
            {
                "id": r["id"],
                "sender": sender["id"],
                "from_address": sender["email"],
                "from_name": r.get("from_name") or sender["name"],
                "to_address": recipient["email"],
                "body": r["body"],
                "subject": r["subject"],
                "date": r["sent_at"],
                **n,
                "attachments": [
                    {k: f[k] for k in ["name", "mime", "data"]} for f in files
                ],
            }
        )
    return rows


def ack_mail(s, data):
    r = s.get("mail", data["id"])
    n = r.get("native", {})
    if n.get("direction") != "outbound" or n.get("message_id") != data.get(
        "message_id"
    ):
        fail(409, "Mail receipt does not match queued reply")
    if not data.get("receipt_verified"):
        fail(422, "Recipient receipt required before acknowledgment")
    if n.get("status") == "sent":
        return {"id": r["id"], "status": "sent", "duplicate": True}
    s.put(
        "mail",
        dict(r, native={**n, "status": "sent", "delivered_at": s.state()["clock"]}),
        id=r["id"],
        version=r["version"],
    )
    s.log(
        r["sender"], "native_mail.delivered", r["id"], {"message_id": n["message_id"]}
    )
    return {"id": r["id"], "status": "sent", "duplicate": False}
