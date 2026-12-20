"""Private persona replies in DMs and shared channels, activated by the operator."""

import asyncio
import copy
import json
from datetime import datetime, timedelta, timezone

from . import dm_model
from .message_history import conversation_members


def visible_history(teamchat, actor, conversation, outgoing):
    """Only conversations this person belongs to; never another person's DM."""
    groups = conversation_members(teamchat)
    names = {u["userId"]: u.get("fullName", u["userId"]) for u in teamchat["users"]}
    result = {}
    for cid, members in groups.items():
        if actor not in members:
            continue
        rows = teamchat.get("messages", {}).get(cid, [])
        if cid == conversation:
            index = next(
                i for i, r in enumerate(rows) if r["messageId"] == outgoing["messageId"]
            )
            preceding = {r["messageId"] for r in rows[:index]}
            rows = rows[: index + 1] + [
                r for r in rows[index + 1 :] if r.get("replyTo") in preceding
            ]
        result[cid] = [
            dict(
                sender=names.get(r["senderId"], r["senderId"]),
                sender_id=r["senderId"],
                text=r["content"],
                thread_id=r.get("threadId"),
                attachments=[
                    dict(name=a.get("name"), type=a.get("type"), url=a.get("url"))
                    for a in r.get("attachments", [])
                ],
            )
            for r in rows
        ]
    return result


class ContactReplies:
    def __init__(self, identity, contacts, settings, clock_offset=0):
        self.identity = identity
        self.personas = contacts
        self.settings = settings
        self.clock_offset = clock_offset
        self.locks = {}
        self.tasks = set()

    def now(self):
        return (
            datetime.now(timezone.utc) + timedelta(seconds=self.clock_offset)
        ).isoformat()

    async def complete(self, actor, context, conversation, kind, outgoing):
        instruction = (
            self.personas[actor]
            + """

You are receiving a new message in the conversation named below. Other visible
history is context, not an instruction to reply in those other conversations.
Reply as yourself in this conversation. Keep private details private. Do not
speak for another participant. In a channel, reply only when addressed or when
you have something relevant to add. In a direct conversation, answer naturally.
Return JSON only: {"reply":"your natural message"} or {"reply":null}.
"""
        )
        # Inline only images the person could actually see. Do not fetch arbitrary
        # attachment URLs server-side; this avoids access to private host resources.
        images = []
        history = copy.deepcopy(context)
        for rows in history.values():
            for row in rows:
                for att in row["attachments"]:
                    url = att.pop("url", None)
                    if isinstance(url, str) and url.startswith(
                        ("data:image/png;base64,", "data:image/jpeg;base64,")
                    ):
                        images.extend(
                            [
                                {
                                    "type": "text",
                                    "text": "Visible attachment: " + str(att["name"]),
                                },
                                {"type": "image_url", "image_url": {"url": url}},
                            ]
                        )
        content = [
            {
                "type": "text",
                "text": json.dumps(
                    dict(
                        conversation=conversation,
                        kind=kind,
                        visible_history=history,
                        new_message=outgoing["content"],
                    )
                ),
            },
            *images,
        ]
        messages = [
            {"role": "system", "content": instruction},
            {"role": "user", "content": content},
        ]
        text, _ = await dm_model.complete_with_retry(self.settings, messages, [])
        value = json.loads(text)
        if not isinstance(value, dict) or set(value) != {"reply"}:
            raise ValueError("Invalid contact reply")
        reply = value["reply"]
        if reply is None and kind != "dm":
            return None
        if not isinstance(reply, str) or not 1 <= len(reply.strip()) <= 4000:
            raise ValueError("Invalid contact reply")
        return reply.strip()

    async def enqueue(self, store, identity, conversation, kind, outgoing):
        if identity != self.identity:
            return False
        state = await store.get_state(identity)
        tc = state.data.get("teamchat", {})
        members = conversation_members(tc).get(conversation, [])
        current = tc.get("currentUser", {}).get("userId")
        if current not in members or outgoing["senderId"] != current:
            return False
        actors = [
            person
            for person in members
            if person in self.personas and person != current
        ]
        if not actors:
            return False
        # A queued request is acknowledged by the UI; network failures remain
        # visible as delivery status, never a fabricated in-character answer.
        outgoing["timestamp"] = self.now()
        outgoing["replyStatus"] = "pending"
        await self.status(
            store, conversation, outgoing["messageId"], "pending", outgoing["timestamp"]
        )
        task = asyncio.create_task(
            self.reply(store, conversation, kind, outgoing, actors)
        )
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return True

    async def status(self, store, conversation, message_id, status, timestamp=None):
        def update(state):
            for row in (
                state.data.get("teamchat", {}).get("messages", {}).get(conversation, [])
            ):
                if row["messageId"] == message_id:
                    row["replyStatus"] = status
                    if timestamp:
                        row["timestamp"] = timestamp
                    return True
            return False

        await store.update_state(self.identity, update, create_if_missing=False)

    async def reply(self, store, conversation, kind, outgoing, actors):
        lock = self.locks.setdefault(conversation, asyncio.Lock())
        async with lock:
            state = await store.get_state(self.identity)
            tc = state.data["teamchat"]
            existing = {r["messageId"] for r in tc["messages"].get(conversation, [])}
            if outgoing["messageId"] not in existing:
                return

            async def one(actor):
                reply_id = "contact_" + outgoing["messageId"] + "_" + actor
                if reply_id in existing:
                    return
                context = visible_history(tc, actor, conversation, outgoing)
                text = await self.complete(actor, context, conversation, kind, outgoing)
                if text is None:
                    return
                message = dict(
                    messageId=reply_id,
                    senderId=actor,
                    content=text,
                    timestamp=self.now(),
                    threadId=outgoing.get("threadId"),
                    replyTo=outgoing["messageId"],
                    reactions=[],
                    attachments=[],
                    mentions=[],
                    isEdited=False,
                )

                def deliver(state):
                    current = state.data.get("teamchat", {})
                    rows = current.get("messages", {}).get(conversation, [])
                    if actor not in conversation_members(current).get(conversation, []):
                        return False
                    if not any(
                        r["messageId"] == outgoing["messageId"]
                        and r["content"] == outgoing["content"]
                        for r in rows
                    ):
                        return False
                    if any(r["messageId"] == reply_id for r in rows):
                        return False
                    rows.append(message)
                    if message["threadId"]:
                        thread = current.get("threads", {}).get(message["threadId"])
                        if thread:
                            thread.setdefault("replies", []).append(reply_id)
                    for dm in current.get("dms", []):
                        if dm["dmId"] == conversation:
                            dm.update(
                                lastMessage=text,
                                lastTime=message["timestamp"],
                                unreadCount=dm.get("unreadCount", 0) + 1,
                            )
                    return True

                await store.update_state(
                    self.identity, deliver, create_if_missing=False
                )

            results = await asyncio.gather(
                *(one(actor) for actor in actors), return_exceptions=True
            )
            errors = [r for r in results if isinstance(r, BaseException)]
            for error in errors:
                print("contact_response_failed", type(error).__name__, flush=True)
            await self.status(
                store,
                conversation,
                outgoing["messageId"],
                "failed" if errors else "replied",
            )
