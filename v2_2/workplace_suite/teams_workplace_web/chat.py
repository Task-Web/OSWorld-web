"""Chat transitions and per-person preferences; all views remain membership-scoped."""

import workplace_core.domain as D
from workplace_core.db import Conflict


def member(s, actor, id):
    ch = s.get("channel", id)
    D.require(actor in ch["members"])
    return ch


def action(s, actor, kind, d):
    if kind in ["settings", "section", "delete_section"]:
        import teams_workplace_web.chat_settings as chat_settings

        return chat_settings.action(s, actor, kind, d)
    if kind == "channel":
        members = sorted(set([actor, *d.get("members", [])]))
        if len(members) < 2:
            D.fail(422, "Select at least one colleague")
        for uid in members:
            D.user(s, uid)
        r = s.put(
            "channel",
            {
                "name": D.clean(
                    d.get("name")
                    or ", ".join(D.user(s, u)["name"] for u in members if u != actor),
                    200,
                ),
                "members": members,
                "owner": actor,
                "type": "chat",
            },
        )
        s.log(actor, "chat.channel_created", r["id"])
        return r
    if kind == "send":
        ch = member(s, actor, d["channel"])
        attachments = d.get("attachments", [])
        for aid in attachments:
            D.attachment_access(s, actor, aid)
        body = str(d.get("body", "")).strip()
        if not body and not attachments:
            D.fail(422, "Type a message or attach a file")
        if len(body) > 30000:
            D.fail(422, "Message is too long")
        reply = d.get("reply_to")
        if reply:
            original = s.get("chat_message", reply)
            if original["channel"] != ch["id"] or original["deleted"]:
                D.fail(422, "Reply target is unavailable")
        mentions = list(set(d.get("mentions", [])))
        if any(u not in ch["members"] for u in mentions):
            D.fail(422, "Mention someone in this chat")
        r = s.put(
            "chat_message",
            {
                "sender": actor,
                "channel": ch["id"],
                "body": body,
                "attachments": attachments,
                "created_at": s.state()["clock"],
                "sequence": s.state()["revision"] + 1,
                "deleted": False,
                "edited": False,
                "reply_to": reply,
                "mentions": mentions,
                "reactions": {},
            },
        )
        from teams_workplace_web.chat_files import register

        register(s, actor, ch, attachments)
        s.log(actor, "chat.sent", r["id"])
        s.put(
            "chat_draft",
            {"channel": ch["id"], "owner": actor, "body": ""},
            id=ch["id"] + "-" + actor,
        )
        recipients = set(mentions)
        if reply:
            recipients.add(original["sender"])
        for uid in (recipients & set(ch["members"])) - {actor}:
            pref = next(
                (
                    p
                    for p in s.all("chat_preference")
                    if p["owner"] == uid and p["channel"] == ch["id"]
                ),
                {},
            )
            if uid not in mentions and pref.get("muted"):
                continue
            s.put(
                "notification",
                {
                    "recipient": uid,
                    "title": (
                        "You were mentioned in " if uid in mentions else "Reply in "
                    )
                    + ch["name"],
                    "body": D.user(s, actor)["name"] + ": " + body,
                    "object_id": r["id"],
                    "channel": ch["id"],
                    "source": "chat",
                    "read": False,
                    "created_at": s.state()["clock"],
                },
            )
        return r
    if kind in ["edit", "react"]:
        r = s.get("chat_message", d["id"])
        member(s, actor, r["channel"])
        if r["deleted"]:
            D.fail(409, "Message was deleted")
        if kind == "edit":
            D.require(actor == r["sender"])
            if d.get("version") != r["version"]:
                raise Conflict("Message changed; refresh before editing")
            if d.get("delete"):
                r.update(body="", attachments=[], deleted=True, reactions={})
            else:
                r.update(body=D.clean(d["body"], 30000), edited=True)
        else:
            emoji = d["emoji"]
            if emoji not in ["👍", "❤️", "😆", "😮", "😢", "👏"]:
                D.fail(422, "Unsupported reaction")
            reactions = r.setdefault("reactions", {})
            people = reactions.get(emoji, [])
            reactions[emoji] = (
                [u for u in people if u != actor]
                if actor in people
                else people + [actor]
            )
        r = s.put("chat_message", r)
        s.log(actor, "chat." + kind, r["id"])
        return r
    if kind == "read":
        ch = member(s, actor, d["channel"])
        maximum = max(
            [
                m.get("sequence", 0)
                for m in s.all("chat_message")
                if m["channel"] == ch["id"]
            ]
            + [0]
        )
        seen = d.get("sequence", maximum)
        if not isinstance(seen, int) or seen < 0 or seen > maximum:
            D.fail(422, "Invalid read position")
        old = next(
            (r for r in s.all("channel_read") if r["id"] == ch["id"] + "-" + actor),
            None,
        )
        return s.put(
            "channel_read",
            {
                "channel": ch["id"],
                "user": actor,
                "revision": max(seen, old.get("revision", 0) if old else 0),
            },
            id=ch["id"] + "-" + actor,
        )
    if kind == "draft":
        ch = member(s, actor, d["channel"])
        body = str(d.get("body", ""))
        if len(body) > 30000:
            D.fail(422, "Draft is too long")
        mentions = d.get("mentions", [])
        if not isinstance(mentions, list) or any(
            u not in ch["members"] for u in mentions
        ):
            D.fail(422, "Invalid draft mentions")
        return s.put(
            "chat_draft",
            {"channel": ch["id"], "owner": actor, "body": body, "mentions": mentions},
            id=ch["id"] + "-" + actor,
        )
    if kind == "preference":
        ch = member(s, actor, d["channel"])
        key = ch["id"] + "-" + actor
        old = next((r for r in s.all("chat_preference") if r["id"] == key), {})
        section = d.get("section", old.get("section"))
        if section:
            row = s.get("chat_section", section)
            D.require(row["owner"] == actor and not row.get("deleted"))
            if (
                sum(
                    p.get("section") == section and p["channel"] != ch["id"]
                    for p in s.all("chat_preference")
                )
                >= 50
            ):
                D.fail(422, "A section can contain up to 50 items")
        row = {
            "owner": actor,
            "channel": ch["id"],
            "section": section,
            "favorite": bool(d.get("favorite", old.get("favorite", False))),
            "muted": bool(d.get("muted", old.get("muted", False))),
        }
        return s.put("chat_preference", row, id=key)
    D.fail(404, "Unknown chat operation")
