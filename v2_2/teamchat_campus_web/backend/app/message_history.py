"""Visible message revisions, keyed by workspace, conversation and message ID."""

from datetime import datetime
import time
import uuid


def conversation_members(chat):
    groups = {c["channelId"]: c.get("members", []) for c in chat.get("channels", [])}
    groups.update({d["dmId"]: d.get("participants", []) for d in chat.get("dms", [])})
    return groups


def revisions(before, after, seed_offset=None):
    now = time.time()
    old = before.get("messages", {})
    new = after.get("messages", {})
    members = conversation_members(after)
    previous_members = conversation_members(before)
    for cid in dict.fromkeys((*old, *new)):
        prior, current = old.get(cid, []), new.get(cid, [])
        if prior == current:
            continue
        left = {r["messageId"]: r for r in prior}
        right = {r["messageId"]: r for r in current}
        for mid in dict.fromkeys((*left, *right)):
            prior_row, current_row = left.get(mid), right.get(mid)
            if prior_row == current_row:
                continue
            row = current_row or prior_row
            if current_row is None:
                action = "delete"
            elif prior_row is None:
                action = "send"
            else:
                action = "edit"
            if action == "edit" and all(
                prior_row.get(k) == row.get(k)
                for k in ("content", "attachments", "senderId", "threadId", "replyTo")
            ):
                continue  # Reactions and delivery status do not revise a message.
            at = now
            if seed_offset is not None and row.get("timestamp"):
                at = (
                    datetime.fromisoformat(
                        row["timestamp"].replace("Z", "+00:00")
                    ).timestamp()
                    - seed_offset
                )
            yield dict(
                id=uuid.uuid4().hex,
                at=at,
                action=action,
                conversation=cid,
                members=members.get(cid, previous_members.get(cid, [])),
                message_id=mid,
                actor=row["senderId"],
                content=row["content"],
                thread_id=row.get("threadId"),
                reply_to=row.get("replyTo"),
                attachments=row.get("attachments", []),
            )
