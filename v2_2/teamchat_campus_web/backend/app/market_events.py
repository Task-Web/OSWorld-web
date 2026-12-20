"""Read the shared market phase and idempotently deliver a private revision."""
import json
import os
import sqlite3
from datetime import datetime, timezone


async def sync_revision(store, user_id):
    path = os.environ.get("OSWORLD_MARKET_DB")
    if not path or not os.path.exists(path):
        return
    # Read-only connection: missing/failed market storage is never reset here.
    with sqlite3.connect("file:" + path + "?mode=ro", uri=True, timeout=5) as db:
        row = db.execute(
            "SELECT m.config,m.state FROM markets m JOIN bindings b ON b.market=m.id "
            "WHERE b.site='teamchat' AND b.identity=?",
            (user_id,),
        ).fetchone()
    if not row:
        return
    config, state = map(json.loads, row)
    if state["phase"] not in ("replanning", "submitted"):
        return
    stamp = datetime.fromtimestamp(
        state["checkpoint"]["at"] / 1000, timezone.utc
    ).isoformat()
    deliveries = [{"conversation": "dm_chen", "message": config["revisionMessage"]}]
    deliveries += config.get("revisionMessages", [])

    def update(existing):
        chat = existing.data.get("teamchat")
        if not chat:
            raise ValueError("Dynamic attempt lost its TeamChat seed")
        changed = False
        for entry in deliveries:
            conv = entry["conversation"]
            if not conv.startswith("dm_") or conv not in chat["messages"]:
                raise ValueError("Private revision destination missing")
            message = dict(
                entry["message"],
                timestamp=stamp,
                reactions=[],
                attachments=[],
                isEdited=False,
                threadId=None,
            )
            rows = chat["messages"][conv]
            if any(m["messageId"] == message["messageId"] for m in rows):
                continue
            rows.append(message)
            for dm in chat["dms"]:
                if dm["dmId"] == conv:
                    dm.update(
                        lastMessage=message["content"][:100],
                        lastTime=stamp,
                        unreadCount=dm.get("unreadCount", 0) + 1,
                    )
            name = next(
                (
                    u["fullName"]
                    for u in chat.get("users", [])
                    if u["userId"] == message["senderId"]
                ),
                message["senderId"],
            )
            chat.setdefault("notifications", []).append(
                dict(
                    notificationId="notif_" + message["messageId"],
                    type="message",
                    messageId=message["messageId"],
                    channelId=None,
                    dmId=conv,
                    senderId=message["senderId"],
                    senderName=name,
                    preview=message["content"][:120],
                    timestamp=stamp,
                    read=False,
                )
            )
            changed = True
        return changed

    await store.update_state(user_id, update, create_if_missing=False)
