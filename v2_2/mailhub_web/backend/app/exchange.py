"""Mail exchange with other services: a scenario clock, a sent log and delivery.

Everything lives in the mailbox's ordinary state, so it follows the same cookie,
TTL and size limits as the rest of the mailbox (see EXCHANGE.md):

- ``data.clock`` (optional, set when seeding through ``PUT /api/state``):
  ``{"start", "rate", "origin"?}``. Sent, replied, drafted and delivered
  messages are stamped in scenario time instead of server time.
- ``data.sent_log``: every message the user sends or replies with, appended in
  the same update. Later deletes do not remove it. Read with a cursor.
- ``POST /api/mail/deliver``: insert one incoming message into an existing
  mailbox, optionally threaded under another message, idempotent by ID.
"""

from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, HTTPException

from .mail import build_email, delivery_receipt, ensure_mail_state, find_email, generate_id

MAX_RATE = 3600


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def prepare_clock(data: Any) -> None:
    """Validate ``data.clock`` in a seed and pin its origin to now if absent."""
    if not isinstance(data, dict) or data.get("clock") is None:
        return
    clock = data["clock"]
    if isinstance(clock, dict) and set(clock) == {"now"}:
        try:
            if datetime.fromisoformat(clock["now"]).tzinfo is None:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError("Fixed clock needs an ISO now with UTC offset") from None
        return
    if not isinstance(clock, dict) or not set(clock) <= {"start", "rate", "origin"}:
        raise ValueError("clock must be {start, rate, origin?}")
    try:
        start = datetime.fromisoformat(clock["start"])
        origin = datetime.fromisoformat(clock.get("origin") or _utc_now().isoformat())
        rate = float(clock.get("rate", 1))
    except (KeyError, TypeError, ValueError):
        raise ValueError("clock start and origin must be ISO times, rate a number")
    if start.tzinfo is None or origin.tzinfo is None or not 0 < rate <= MAX_RATE:
        raise ValueError("clock times need a UTC offset and 0 < rate <= 3600")
    data["clock"] = dict(start=start.isoformat(), origin=origin.isoformat(), rate=rate)


def now(data: Dict[str, Any]) -> datetime:
    """Scenario time of a mailbox; server time when it has no clock."""
    real = _utc_now()
    clock = data.get("clock") if isinstance(data, dict) else None
    if not clock:
        return real
    if set(clock) == {"now"}:
        return datetime.fromisoformat(clock["now"])
    try:
        elapsed = (real - datetime.fromisoformat(clock["origin"])).total_seconds()
        start = datetime.fromisoformat(clock["start"])
        return start + timedelta(seconds=elapsed * float(clock["rate"]))
    except (KeyError, TypeError, ValueError, OverflowError):
        return real


def stamp(data: Dict[str, Any], email: Dict[str, Any]) -> None:
    """Stamp a message the user just wrote in scenario time, if there is a clock."""
    if isinstance(data, dict) and data.get("clock"):
        email["timestamp"] = now(data).isoformat()


def record_sent(
    data: Dict[str, Any], email: Dict[str, Any], *, authored_body: Optional[str] = None
) -> None:
    """Append a sent message to the mailbox's sent log (same update as the send)."""
    log = data.get("sent_log")
    if not isinstance(log, list):
        log = data["sent_log"] = []
    log.append(
        dict(
            seq=len(log) + 1,
            email=copy.deepcopy(email),
            sent_at=_utc_now().isoformat(),
            authored_body=(
                authored_body if authored_body is not None else email.get("body", "")
            ),
        )
    )


def _sha256(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _attachments(value: Any) -> list:
    """Attachments are passed through; the UI opens data: and https: URLs."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(
        isinstance(a, dict) and isinstance(a.get("name"), str) and isinstance(a.get("url"), str)
        for a in value
    ):
        raise HTTPException(status_code=400, detail="Attachments need a name and a url")
    return [{"id": generate_id(), **a} for a in value]


def _message_record(data: Dict[str, Any], email_id: str) -> Dict[str, Any] | None:
    current = find_email(data["emails"], email_id)
    if current:
        return current
    receipt = data["delivery_receipts"].get(email_id)
    if receipt:
        return receipt
    for row in reversed(data.get("sent_log") or []):
        sent = row.get("email")
        if sent and sent.get("id") == email_id:
            return sent
    return None


def build_router(store, prefix: str, get_user_id) -> APIRouter:
    router = APIRouter(prefix=f"{prefix}/mail", tags=["mail"])

    @router.post("/deliver", summary="Deliver one incoming message")
    async def deliver(
        body: Dict[str, Any] = Body(...), user_id: str = Depends(get_user_id)
    ) -> Dict[str, Any]:
        email = body.get("email")
        reply_to = body.get("in_reply_to")
        sender = email.get("from") if isinstance(email, dict) else None
        if (
            not set(body) <= {"email", "in_reply_to"}
            or not isinstance(email, dict)
            or not isinstance(email.get("id"), str)
            or not 1 <= len(email["id"]) <= 200
            or not isinstance(sender, dict)
            or not isinstance(sender.get("email"), str)
            or not isinstance(email.get("subject"), str)
            or not isinstance(email.get("body"), str)
            or (reply_to is not None and not isinstance(reply_to, str))
        ):
            raise HTTPException(status_code=400, detail="Invalid email")
        attachments = _attachments(email.get("attachments"))
        digest = _sha256(dict(email=email, in_reply_to=reply_to))
        result: Dict[str, Any] = {}

        def updater(state) -> bool:
            mail_state, _ = ensure_mail_state(state.data, user_id)
            existing = _message_record(mail_state, email["id"])
            if existing is not None:
                if existing.get("deliverySha256") != digest:
                    raise HTTPException(status_code=409, detail="Email id already used")
                result.update(existing)
                return False
            thread = generate_id()
            if reply_to is not None:
                source = _message_record(mail_state, reply_to)
                if source is None:
                    source = next(
                        (
                            row["email"]
                            for row in mail_state.get("sent_log", [])
                            if isinstance(row, dict)
                            and isinstance(row.get("email"), dict)
                            and row["email"].get("id") == reply_to
                        ),
                        None,
                    )
                if source is None:
                    raise HTTPException(status_code=404, detail="Reply target not found")
                thread = source.get("threadId") or thread
            delivered = build_email(
                email_id=email["id"],
                thread_id=thread,
                from_contact={
                    "avatar": "",
                    **sender,
                    "name": sender.get("name") or sender["email"],
                },
                to=[
                    dict(
                        name=mail_state["user"].get("username") or "",
                        email=mail_state["user"].get("email") or "",
                    )
                ],
                subject=email["subject"],
                body=email["body"],
                body_format=email.get("bodyFormat"),
                timestamp=now(mail_state),
                attachments=attachments,
            )
            delivered["deliverySha256"] = digest
            mail_state["delivery_receipts"][email["id"]] = delivery_receipt(delivered)
            mail_state["emails"].insert(0, delivered)
            state.data = mail_state
            state.note = "Mail: delivered"
            result.update(delivered)
            return True

        state = await store.update_state(user_id, updater, create_if_missing=False)
        if state is None:
            raise HTTPException(status_code=404, detail="Mailbox not found")
        return dict(
            email_id=result["id"], thread_id=result["threadId"], timestamp=result["timestamp"]
        )

    @router.get("/sent-log", summary="Messages the user sent, after a cursor")
    async def sent_log(after: int = 0, user_id: str = Depends(get_user_id)) -> Dict[str, Any]:
        if not await store.contains_state(user_id):
            raise HTTPException(status_code=404, detail="Mailbox not found")
        state = await store.get_state(user_id)
        log = state.data.get("sent_log") if isinstance(state.data, dict) else None
        rows = [row for row in log or [] if row.get("seq", 0) > after]
        return dict(
            events=rows,
            last_seq=rows[-1]["seq"] if rows else after,
            now=now(state.data).isoformat(),
        )

    return router
