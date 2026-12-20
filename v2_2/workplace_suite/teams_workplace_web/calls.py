"""One-to-one internal calls with real browser media; no public phone network."""

from datetime import datetime, timezone, timedelta
import workplace_core.domain as D


def now():
    return datetime.now(timezone.utc).isoformat()


def participants(r):
    return {r["caller"], r["callee"]}


def active(r):
    return r["status"] in ["ringing", "accepted"]


def expire(s):
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=45)
    for r in s.all("call"):
        if active(r) and (
            (
                r["status"] == "ringing"
                and D.when(r["created_at"])
                < datetime.now(timezone.utc) - timedelta(seconds=60)
            )
            or D.when(r["caller_seen"]) < cutoff
            or (r["status"] == "accepted" and D.when(r["callee_seen"]) < cutoff)
        ):
            s.put(
                "call",
                dict(
                    r,
                    status="missed" if r["status"] == "ringing" else "ended",
                    ended_at=now(),
                    reason="Connection expired",
                ),
            )
            s.log("worker", "call.expired", r["id"])


def action(s, actor, kind, d):
    expire(s)
    if kind == "favorite":
        target = d["peer"]
        D.user(s, target)
        if target in [actor, "system"]:
            D.fail(422, "Choose another person")
        return s.put(
            "call_favorite",
            {"owner": actor, "peer": target, "favorite": bool(d.get("favorite"))},
            id=actor + "-" + target,
        )
    if kind == "start":
        target = d["peer"]
        D.user(s, target)
        if target in [actor, "system"]:
            D.fail(422, "Choose another person")
        if any(active(r) and participants(r) & {actor, target} for r in s.all("call")):
            D.fail(409, "One of the participants is already in a call")
        row = s.put(
            "call",
            {
                "caller": actor,
                "callee": target,
                "video": bool(d.get("video")),
                "status": "ringing",
                "created_at": now(),
                "caller_seen": now(),
                "callee_seen": None,
            },
        )
        s.log(actor, "call.started", row["id"])
        return row
    r = s.get("call", d["id"])
    D.require(actor in participants(r))
    if kind == "hide" and active(r):
        D.fail(409, "End the call before removing it from history")
    if kind == "hide":
        return s.put(
            "call_hidden", {"owner": actor, "call": r["id"]}, id=actor + "-" + r["id"]
        )
    if not active(r):
        D.fail(409, "Call has ended")
    if kind == "accept":
        D.require(actor == r["callee"])
        if r["status"] != "ringing":
            D.fail(409, "Call already accepted")
        row = s.put(
            "call", dict(r, status="accepted", callee_seen=now(), accepted_at=now())
        )
        s.log(actor, "call.accepted", r["id"])
        return row
    if kind == "heartbeat":
        if actor == r["callee"] and r["status"] != "accepted":
            D.fail(409, "Accept the call first")
        return s.put(
            "call",
            dict(
                r, **{"caller_seen" if actor == r["caller"] else "callee_seen": now()}
            ),
        )
    if kind == "end":
        status = (
            ("declined" if actor == r["callee"] else "cancelled")
            if r["status"] == "ringing"
            else "ended"
        )
        row = s.put("call", dict(r, status=status, ended_at=now()))
        s.log(actor, "call." + status, r["id"])
        return row
    if kind == "signal":
        if r["status"] != "accepted":
            D.fail(409, "Call is not connected")
        m = d["message"]
        import json

        if (
            not isinstance(m, dict)
            or m.get("type") not in ["offer", "answer", "candidate"]
            or len(json.dumps(m)) > 100000
        ):
            D.fail(422, "Invalid call signal")
        if m["type"] == "offer":
            D.require(actor == r["caller"])
        if m["type"] == "answer":
            D.require(actor == r["callee"])
        return s.put(
            "call_signal",
            {
                "call": r["id"],
                "sender": actor,
                "recipient": r["callee"] if actor == r["caller"] else r["caller"],
                "message": m,
                "created_at": now(),
            },
        )
    D.fail(404, "Unknown call operation")
