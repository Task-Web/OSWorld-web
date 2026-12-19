"""Private WebRTC signaling. Media travels browser-to-browser, not through these records."""

from datetime import datetime, timezone, timedelta
from teams_workplace_web.chat import member
import workplace_core.domain as D


def now():
    return datetime.now(timezone.utc).isoformat()


def live(s, r):
    if r["status"] != "active":
        D.fail(409, "Screen sharing has ended")


def action(s, actor, kind, d):
    if kind == "start":
        expire(s)
        ch = member(s, actor, d["channel"])
        if any(
            r["channel"] == ch["id"]
            and r["status"] == "active"
            and D.when(r["last_seen"])
            > datetime.now(timezone.utc) - timedelta(seconds=30)
            for r in s.all("screen_share")
        ):
            D.fail(409, "Someone is already presenting in this chat")
        r = s.put(
            "screen_share",
            {
                "channel": ch["id"],
                "presenter": actor,
                "status": "active",
                "started_at": s.state()["clock"],
                "last_seen": now(),
            },
        )
        s.log(actor, "share.started", r["id"])
        return r
    r = s.get("screen_share", d["id"])
    ch = member(s, actor, r["channel"])
    live(s, r)
    if kind == "heartbeat":
        D.require(actor == r["presenter"])
        return s.put("screen_share", dict(r, last_seen=now()))
    if kind == "stop":
        D.require(actor == r["presenter"])
        r = s.put("screen_share", dict(r, status="ended"))
        s.log(actor, "share.stopped", r["id"])
        return r
    if kind == "join":
        D.require(actor != r["presenter"])
        key = r["id"] + "-" + actor
        prior = next((p for p in s.all("share_peer") if p["id"] == key), None)
        p = s.put(
            "share_peer",
            {
                "session": r["id"],
                "viewer": actor,
                "presenter": r["presenter"],
                "status": "joined",
                "generation": __import__("uuid").uuid4().hex,
            },
            id=key,
        )
        s.log(actor, "share.joined", r["id"])
        return p
    if kind == "signal":
        target = d["to"]
        member(s, target, ch["id"])
        peer = actor if actor != r["presenter"] else target
        p = s.get("share_peer", r["id"] + "-" + peer)
        D.require(
            p["status"] == "joined"
            and (
                (actor == r["presenter"] and target == peer)
                or (actor == peer and target == r["presenter"])
            )
        )
        if d.get("generation") != p["generation"]:
            D.fail(409, "Viewer connection was restarted")
        message = d["message"]
        if not isinstance(message, dict) or message.get("type") not in [
            "offer",
            "answer",
            "candidate",
        ]:
            D.fail(422, "Invalid signal")
        import json

        if len(json.dumps(message)) > 100000:
            D.fail(413, "Signal too large")
        if message["type"] == "offer":
            D.require(actor == r["presenter"])
        if message["type"] == "answer":
            D.require(actor != r["presenter"])
        return s.put(
            "share_signal",
            {
                "session": r["id"],
                "sender": actor,
                "recipient": target,
                "generation": p["generation"],
                "message": message,
                "created_at": now(),
            },
        )
    D.fail(404, "Unknown screen sharing operation")


def expire(s):
    limit = datetime.now(timezone.utc) - timedelta(seconds=30)
    for r in s.all("screen_share"):
        if r["status"] == "active" and D.when(r["last_seen"]) < limit:
            s.put("screen_share", dict(r, status="ended"))
            s.log("worker", "share.expired", r["id"])
