"""Object-scoped facilities disclosure, delegation and service-desk routing.

An access grant is not business consent. Existing runs without this policy retain
old semantics; fresh scenarios use scoped permissions. No conversational turn count
or guessed object ID grants access.
"""

from datetime import timedelta
import workplace_core.domain as D
from workplace_core.db import Conflict

KINDS = {"booking", "resource", "resource_assignment"}


def enabled(s):
    return any(
        c.get("information_policy") == "scoped-v1" for c in s.all("project_case")
    )


def facilities(s, actor):
    return D.privileged(s, actor, "facilities")


def principal(s, kind, obj):
    return obj["controller"] if kind == "resource" else obj["owner"]


def permitted(s, actor, kind, id, permission="read"):
    if not enabled(s):
        return True
    obj = next((x for x in s.all(kind) if x["id"] == id), None)
    if not obj:
        return False
    if facilities(s, actor) or principal(s, kind, obj) == actor:
        return True
    return any(
        g["grantee"] == actor
        and g["kind"] == kind
        and g["object"] == id
        and g["status"] == "active"
        and permission in g["permissions"]
        and g["grantor"] == principal(s, kind, obj)
        and g["object_version"] == obj["version"]
        for g in s.all("information_grant")
    )


def require(s, actor, kind, id, permission="read"):
    # Same response for unknown and undisclosed objects, before inspecting versions.
    if not permitted(s, actor, kind, id, permission):
        D.fail(404, "Record not available to this account")


def workflow(s, actor):
    return (
        not enabled(s)
        or facilities(s, actor)
        or any(
            g["grantee"] == actor
            and g["kind"] == "workflow"
            and g["status"] == "active"
            for g in s.all("information_grant")
        )
    )


def projection(s, actor):
    if not enabled(s):
        return {}
    bookings = []
    for b in s.all("booking"):
        if not permitted(s, actor, "booking", b["id"]):
            continue
        if b["owner"] == actor or facilities(s, actor):
            bookings.append(b)
        else:
            bookings.append(
                {
                    k: b[k]
                    for k in [
                        "id",
                        "version",
                        "owner",
                        "title",
                        "room",
                        "start",
                        "end",
                        "attendees",
                        "status",
                    ]
                }
            )
    resources = [
        r for r in s.all("resource") if permitted(s, actor, "resource", r["id"])
    ]
    assignments = [
        r
        for r in s.all("resource_assignment")
        if permitted(s, actor, "resource_assignment", r["id"])
    ]
    tickets = [
        t
        for t in s.all("facilities_ticket")
        if actor in [t["owner"], t["assignee"]] or facilities(s, actor)
    ]
    grants = [
        g
        for g in s.all("information_grant")
        if actor in [g["grantor"], g["grantee"]] or facilities(s, actor)
    ]
    # Do not project other objects/people from the references held in a grant.
    grants = [
        g
        for g in grants
        if g["kind"] == "workflow"
        or g["grantor"] == actor
        or permitted(s, actor, g["kind"], g["object"])
    ]
    enquiries = next(iter(s.all("project_case")), {}).get(
        "facilities_enquiries_enabled", True
    )
    forms = next(iter(s.all("project_case")), {}).get("booking_change_forms", False)
    return {
        "information_policy": "scoped-v1",
        "booking_change_forms": forms,
        "facilities_enquiries_enabled": enquiries,
        "bookings": bookings,
        "resources": resources,
        "resource_assignments": assignments,
        "facilities_tickets": tickets,
        "information_grants": grants,
        "can_coordinate": workflow(s, actor),
        "booking_proposals": [
            b["id"]
            for b in bookings
            if permitted(s, actor, "booking", b["id"], "propose")
        ],
    }


def availability(s, actor, room, start, end):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return {"room": room, "available": None}
    D.interval(start, end)
    s.get("room", room)
    available = s.get("room", room)["active"] and not D.booking_conflicts(
        s, room, start, end
    )
    # Never return the conflicting object's identity, schedule or audience.
    return {"room": room, "available": bool(available)}


def action(s, actor, op, d):
    D.user(s, actor)
    if not enabled(s):
        D.fail(404, "Service not available")
    if op == "request":
        # Room/time/purpose are the caller's request, not another person's booking.
        room = d.get("room") or None
        if room:
            s.get("room", room)
        D.interval(d["start"], d["end"])
        t = s.put(
            "facilities_ticket",
            {
                "owner": actor,
                "assignee": "facilities",
                "room": room,
                "start": d["start"],
                "end": d["end"],
                "purpose": D.clean(d["purpose"], 3000),
                "status": "open",
                "replies": [],
            },
        )
        D.notify(s, "facilities", "Facilities enquiry", t["purpose"], t["id"])
        s.log(actor, "facilities.requested", t["id"])
        return t
    if op in ["reply", "route", "close"]:
        t = s.get("facilities_ticket", d["id"])
        D.require(actor in [t["owner"], t["assignee"]] or facilities(s, actor))
        if t["version"] != d.get("version"):
            raise Conflict("Enquiry changed")
        if t["status"] != "open":
            D.fail(409, "Enquiry is closed")
        body = D.clean(d.get("body", ""), 3000)
        if op == "route":
            D.require(actor == t["assignee"] or facilities(s, actor))
            D.user(s, d["assignee"])
            t["assignee"] = d["assignee"]
        if body:
            t["replies"].append(
                {"sender": actor, "body": body, "at": s.state()["clock"]}
            )
        if op == "close":
            D.require(actor == t["owner"] or facilities(s, actor))
            t["status"] = "closed"
        t = s.put("facilities_ticket", t, version=d["version"])
        for uid in {t["owner"], t["assignee"]} - {actor}:
            D.notify(
                s, uid, "Facilities enquiry updated", body or "Enquiry updated", t["id"]
            )
        s.log(actor, "facilities." + op, t["id"])
        return t
    if op == "grant":
        grantee = d["grantee"]
        D.user(s, grantee)
        kind = d["kind"]
        id = d.get("object")
        permissions = d.get("permissions", ["read"])
        if kind == "workflow":
            D.require(facilities(s, actor))
            id = "facilities-coordination"
            permissions = ["use"]
            version = 1
        else:
            if kind not in KINDS:
                D.fail(422, "Unsupported record type")
            require(s, actor, kind, id)
            obj = s.get(kind, id)
            # Facilities may route a request; only the actual owner delegates it.
            D.require(
                principal(s, kind, obj) == actor,
                "Only the record owner can grant access",
            )
            if (
                not permissions
                or set(permissions) - {"read", "propose"}
                or "read" not in permissions
            ):
                D.fail(422, "Choose read or read and propose")
            version = obj["version"]
        # A requester cannot submit an access grant on someone else's behalf.
        g = s.put(
            "information_grant",
            {
                "grantor": actor,
                "grantee": grantee,
                "kind": kind,
                "object": id,
                "object_version": version,
                "permissions": permissions,
                "status": "active",
            },
        )
        D.notify(
            s,
            grantee,
            "Access granted",
            "A record has been shared with your account.",
            g["id"],
        )
        s.log(actor, "information.granted", g["id"])
        return g
    if op == "revoke":
        g = s.get("information_grant", d["id"])
        D.require(g["grantor"] == actor)
        g = s.put(
            "information_grant", dict(g, status="revoked"), version=d.get("version")
        )
        s.log(actor, "information.revoked", g["id"])
        return g
    D.fail(404, "Unknown facilities operation")
