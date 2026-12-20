"""External messaging integrations, independent of any scenario or model provider."""

import copy
import os
import secrets
from typing import Optional
from datetime import datetime, timezone

from . import dm_model

from fastapi import APIRouter, Depends, HTTPException, Request


def timestamp(data):
    value = data.get("clock", {}).get("now")
    return value or datetime.now(timezone.utc).isoformat()


def validate_clock(data):
    if "clock" not in data:
        return
    clock = data["clock"]
    try:
        if set(clock) != {"now"} or datetime.fromisoformat(clock["now"]).tzinfo is None:
            raise ValueError()
    except (TypeError, KeyError, ValueError):
        raise HTTPException(
            400, "clock must contain an ISO now with a UTC offset"
        ) from None


def record_sent(state, conversation_id, conversation_type, message):
    events = state.data.setdefault("message_events", [])
    events.append(
        dict(
            seq=len(events) + 1,
            conversation_id=conversation_id,
            conversation_type=conversation_type,
            message=copy.deepcopy(message),
        )
    )


def build_router(store, prefix, get_user_id):
    router = APIRouter(prefix=prefix + "/teamchat", tags=["integrations"])

    def authorize(request):
        key = os.environ.get("TEAMCHAT_INTEGRATION_KEY", "")
        if not key or not secrets.compare_digest(
            request.headers.get("Authorization", ""), "Bearer " + key
        ):
            raise HTTPException(403, "Integration authorization required")

    @router.get("/message-events")
    async def events(
        request: Request, after: int = 0, user_id: str = Depends(get_user_id)
    ):
        authorize(request)
        if not await store.contains_state(user_id):
            raise HTTPException(404, "Workspace not found")
        state = await store.get_state(user_id)
        rows = [
            row for row in state.data.get("message_events", []) if row["seq"] > after
        ]
        return dict(events=rows, last_seq=rows[-1]["seq"] if rows else after)

    @router.get("/message-history")
    async def history(
        request: Request,
        at: Optional[float] = None,
        user_id: str = Depends(get_user_id),
    ):
        authorize(request)
        return store.message_history(user_id, at)

    @router.post("/deliver")
    async def deliver(request: Request, user_id: str = Depends(get_user_id)):
        authorize(request)
        body = await request.json()
        allowed = {
            "id",
            "sender_id",
            "conversation_id",
            "conversation_type",
            "content",
            "thread_id",
            "attachments",
        }
        required = allowed - {"thread_id", "attachments"}
        if (
            not isinstance(body, dict)
            or set(body) - allowed
            or not required <= set(body)
        ):
            raise HTTPException(400, "Invalid message")
        if any(not isinstance(body[k], str) or not body[k] for k in required):
            raise HTTPException(400, "Message fields must be nonempty strings")
        if body["conversation_type"] not in {"dm", "channel"}:
            raise HTTPException(400, "Invalid conversation type")
        result = {}

        def update(state):
            tc = state.data.get("teamchat", {})
            previous = state.data.setdefault("deliveries", {}).get(body["id"])
            if previous:
                if previous["request"] != body:
                    raise HTTPException(409, "Message ID already used")
                result.update(previous["message"])
                return False
            cid, kind = body["conversation_id"], body["conversation_type"]
            objects, key = (
                (tc.get("dms", []), "dmId")
                if kind == "dm"
                else (tc.get("channels", []), "channelId")
            )
            conversation = next((item for item in objects if item[key] == cid), None)
            if not conversation or body["sender_id"] not in {
                u["userId"] for u in tc.get("users", [])
            }:
                raise HTTPException(404, "Conversation or sender not found")
            if dm_model.owns_sender(user_id, cid, body["sender_id"]):
                raise HTTPException(409, "This contact is managed by TeamChat")
            members = conversation.get(
                "participants" if kind == "dm" else "members", []
            )
            if body["sender_id"] not in members:
                raise HTTPException(403, "Sender is not a conversation member")
            thread_id = body.get("thread_id")
            thread = tc.get("threads", {}).get(thread_id) if thread_id else None
            if thread_id and (
                not thread or (thread.get("channelId") or thread.get("dmId")) != cid
            ):
                raise HTTPException(409, "Thread belongs to another conversation")
            attachments = body.get("attachments", [])
            if not isinstance(attachments, list) or any(
                not isinstance(a, dict)
                or not isinstance(a.get("name"), str)
                or not isinstance(a.get("url"), str)
                for a in attachments
            ):
                raise HTTPException(400, "Invalid attachments")
            message = dict(
                messageId=body["id"],
                senderId=body["sender_id"],
                content=body["content"],
                timestamp=timestamp(state.data),
                threadId=thread_id,
                attachments=attachments,
                reactions=[],
                mentions=[],
                isEdited=False,
            )
            tc.setdefault("messages", {}).setdefault(cid, []).append(message)
            if thread:
                thread.setdefault("replies", []).append(message["messageId"])
            if kind == "dm":
                conversation.update(
                    lastMessage=message["content"],
                    lastTime=message["timestamp"],
                    unreadCount=conversation.get("unreadCount", 0) + 1,
                )
            tc.setdefault("notifications", []).append(
                dict(
                    notificationId="delivery-" + body["id"],
                    type="message",
                    messageId=body["id"],
                    senderId=body["sender_id"],
                    channelId=cid if kind == "channel" else None,
                    dmId=cid if kind == "dm" else None,
                    timestamp=message["timestamp"],
                    read=False,
                )
            )
            state.data["deliveries"][body["id"]] = dict(
                request=copy.deepcopy(body), message=message
            )
            result.update(message)
            return True

        if await store.update_state(user_id, update, create_if_missing=False) is None:
            raise HTTPException(404, "Workspace not found")
        return dict(message=result)

    return router
