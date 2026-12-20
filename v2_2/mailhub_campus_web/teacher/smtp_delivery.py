"""Self-contained native SMTP delivery handlers for Campus MailHub."""

from __future__ import annotations
import asyncio
import base64
import copy
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses, parseaddr
import hashlib
import json
from pathlib import Path
import re
import time

MAX_MESSAGE = 5 * 1024 * 1024


def native_accounts():
    from runtime.production.integration.config import moodle_state

    return moodle_state("guard")["accounts"]


def recipient(extension, address):
    if extension.clock.status(extension.attempt).get("status") != "running":
        raise ValueError("Native mail is paused outside the active attempt")
    address = str(address).strip().casefold()
    people = [
        dict(user, username=username)
        for username, user in native_accounts().items()
        if str(user.get("email", "")).casefold() == address
    ]
    if (
        len(people) != 1
        or people[0].get("suspended") is not False
        or people[0].get("confirmed") is not True
    ):
        raise ValueError("Native mail requires one active registered Moodle recipient")
    user = people[0]
    return {
        "name": (user["firstname"] + " " + user["lastname"]).strip(),
        "username": user["username"],
        "registered_email": user["email"],
    }


async def deliver(extension, request):
    """Commit the actual SMTP message privately; never synthesize a teacher send."""
    recipients = request.get("recipients", [])
    if not isinstance(recipients, list) or len(recipients) != 1:
        raise ValueError("Native notification requires one envelope recipient")
    person = await asyncio.to_thread(recipient, extension, recipients[0])
    raw = base64.b64decode(request["message_base64"], validate=True)
    if not raw or len(raw) > MAX_MESSAGE:
        raise ValueError("Native SMTP message size is invalid")
    message = BytesParser(policy=policy.default).parsebytes(raw)
    if message.defects:
        raise ValueError("Native SMTP message is malformed")
    sender_name, sender = parseaddr(str(message.get("From", "")))
    envelope_from = str(request.get("sender", "")).strip()
    if (
        not sender
        or not envelope_from
        or "\n" in envelope_from
        or "\r" in envelope_from
    ):
        raise ValueError("Actual native SMTP sender required")
    addresses = [v.casefold() for _, v in getaddresses(message.get_all("To", [])) if v]
    if (
        addresses != [person["registered_email"].casefold()]
        or message.get("Cc")
        or message.get("Bcc")
    ):
        raise ValueError(
            "Native notification must be private to its registered recipient"
        )
    part = (
        message.get_body(preferencelist=("plain", "html"))
        if message.is_multipart()
        else message
    )
    if part is None or part.get_content_type() not in {"text/plain", "text/html"}:
        raise ValueError("Native SMTP notification has no readable body")
    if any(p.get_content_disposition() == "attachment" for p in message.walk()):
        raise ValueError(
            "Native SMTP student notification attachments are not supported"
        )
    body = part.get_content()
    if not isinstance(body, str) or not body.strip():
        raise ValueError("Native SMTP notification is empty")
    raw_sha = hashlib.sha256(raw).hexdigest()
    key = "moodle-smtp:" + extension.attempt + ":" + raw_sha
    identifier = "moodle-smtp-" + raw_sha[:24]
    target = (
        extension.identity
        if person["registered_email"].casefold()
        == extension.config["teacher"].casefold()
        else "support-"
        + hashlib.sha256(person["registered_email"].encode()).hexdigest()[:32]
    )
    email = {
        "id": identifier,
        "threadId": key,
        "from": {"name": sender_name, "email": sender},
        "to": [{"name": person["name"], "email": person["registered_email"]}],
        "cc": [],
        "bcc": [],
        "subject": str(message.get("Subject", "")),
        "body": body,
        "bodyFormat": "html" if part.get_content_type() == "text/html" else "text",
        "folder": "inbox",
        "read": False,
        "attachments": [],
        "labels": [],
        "starred": False,
        "important": False,
    }
    native = {
        "transport": "moodle-native-smtp",
        "envelope_from": envelope_from,
        "envelope_to": recipients,
        "message_id": str(message.get("Message-ID", "")),
        "message_sha256": raw_sha,
        "message_base64": request["message_base64"],
    }
    if extension.clock.status(extension.attempt).get("status") != "running":
        raise ValueError("Native mail is paused outside the active attempt")

    def receive(student):
        receipts = student.data.setdefault("_v9_delivery_receipts", {})
        if key in receipts:
            if receipts[key].get("smtp", {}).get("message_sha256") != raw_sha:
                raise ValueError("Stable native SMTP notification changed")
            return False
        email["timestamp"] = extension.now({}).isoformat()
        student.data["user"].update(
            name=person["name"],
            email=person["registered_email"],
            username=person["username"],
        )
        student.data.setdefault("emails", []).insert(0, copy.deepcopy(email))
        canonical_sha = hashlib.sha256(
            json.dumps(
                email, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode()
        ).hexdigest()
        receipts[key] = {
            "delivery_key": key,
            "idempotency_key": key,
            "message_id": identifier,
            "mail_id": identifier,
            "thread_id": key,
            "source_envelope_sha256": raw_sha,
            "envelope_sha256": canonical_sha,
            "committed": True,
            "native_committed": True,
            "checkpoint_completed": True,
            "native_checkpoint_completed": True,
            "native_monotonic_ns": time.monotonic_ns(),
            "native_boot_id": Path("/proc/sys/kernel/random/boot_id")
            .read_text()
            .strip(),
            "canonical_mail": copy.deepcopy(email),
            "released_assets": [],
            "smtp": native,
        }
        return True

    await extension.context.store.update_state(target, receive)
    if target != extension.identity:

        def index(teacher):
            teacher.data.setdefault("_v9_system_deliveries", {})[key] = {
                "mailbox_identity": target,
                "delivery_key": key,
                "message_id": identifier,
            }
            return True

        indexed = await extension.context.store.update_state(
            extension.identity, index, create_if_missing=False
        )
        if indexed is None:
            raise ValueError("Native teacher delivery index is unavailable")
    return {"ok": True, "delivered": True, "message_id": identifier}
