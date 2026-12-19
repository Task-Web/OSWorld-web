"""Internal facilities change requests: conditional consent and atomic execution.

This is an explicit company extension, not a claimed Robin native feature.
"""

import workplace_core.submission_policy as SP
import workplace_core.domain as D
from workplace_core.db import Conflict
import spaces_web.information as I

ACTIVE = ("pending", "confirmed")


def overlap(a, b):
    return D.when(a["start"]) < D.when(b["end"]) and D.when(b["start"]) < D.when(
        a["end"]
    )


def public_request(s, actor, p):
    import spaces_web.booking_changes as B

    if B.is_form(p):
        return B.public(s, actor, p)
    if not I.enabled(s):
        return p
    moves = [m for m in p["moves"] if I.permitted(s, actor, "booking", m["booking"])]
    assignments = [
        a
        for a in p["assignments"]
        if I.permitted(s, actor, "resource", a["resource"])
        and I.permitted(s, actor, "booking", a["booking"])
        and (
            not a.get("replace")
            or I.permitted(s, actor, "resource_assignment", a["replace"])
        )
    ]
    limited = len(moves) != len(p["moves"]) or len(assignments) != len(p["assignments"])
    result = {k: v for k, v in p.items() if k != "references"}
    result.update(moves=moves, assignments=assignments, access_limited=limited)
    if limited:
        # The request's author may have described other private arrangements.
        result["reason"] = "Review the changes shared with this account."
        result["participants"] = [
            u for u in p["participants"] if u in [actor, p["owner"], "facilities"]
        ]
        result["confirmations"] = {
            u: v for u, v in p["confirmations"].items() if u in result["participants"]
        }
    return result


def visible(s, actor):
    import spaces_web.booking_changes as B

    return [
        public_request(s, actor, p)
        for p in s.all("change_request")
        if actor == p["owner"]
        or actor in p["participants"]
        or (B.is_form(p) and actor in B.editors(p))
        or D.privileged(s, actor, "facilities")
    ]


def capture(s, moves, assignments):
    refs = {}
    import workplace_core.submission_policy as SP

    if not SP.enabled(s):
        for case in s.all("project_case"):
            refs["project_case:" + case["id"]] = case["version"]
    for m in moves:
        for kind, id in [("booking", m["booking"]), ("room", m["room"])]:
            r = SP.object_or_none(s, kind, id) if SP.enabled(s) else s.get(kind, id)
            if r:
                refs[kind + ":" + id] = r["version"]
        old = s.get("booking", m["booking"])
        room = SP.object_or_none(s, "room", old["room"])
        if room:
            refs["room:" + room["id"]] = room["version"]
    for a in assignments:
        booking = s.get("booking", a["booking"])
        refs["booking:" + booking["id"]] = booking["version"]
        room = s.get("room", booking["room"])
        refs["room:" + room["id"]] = room["version"]
        r = s.get("resource", a["resource"])
        refs["resource:" + r["id"]] = r["version"]
        if a.get("replace"):
            r = s.get("resource_assignment", a["replace"])
            refs["resource_assignment:" + r["id"]] = r["version"]
    moved = {m["booking"] for m in moves}
    for a in s.all("resource_assignment"):
        if a["status"] == "confirmed" and a["booking"] in moved:
            refs["resource_assignment:" + a["id"]] = a["version"]
            refs["resource:" + a["resource"]] = s.get("resource", a["resource"])[
                "version"
            ]
    return refs


def candidate(s, p):
    """Pure validation in legacy replays; proposal projection in final-check mode."""
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.candidate(s, p)
    if capture(s, p["moves"], p["assignments"]) != p["references"]:
        raise Conflict(
            "The arrangement changed. Revise the request and obtain new confirmations."
        )
    for key, v in p["references"].items():
        kind, id = key.split(":", 1)
        if s.get(kind, id)["version"] != v:
            raise Conflict(
                "A referenced reservation or resource changed. Revise the request and obtain new confirmations."
            )
    moves = p["moves"]
    assignments = p["assignments"]
    ids = [m["booking"] for m in moves]
    if len(ids) != len(set(ids)):
        D.fail(422, "A reservation can appear only once")
    final = [
        b for b in s.all("booking") if b["status"] in ACTIVE and b["id"] not in ids
    ]
    participants = {p["owner"], "facilities"}
    for m in moves:
        old = s.get("booking", m["booking"])
        room = s.get("room", m["room"])
        if old["status"] != "confirmed":
            D.fail(409, "Only confirmed reservations can be exchanged")
        count = m.get("attendees", old["attendees"])
        D.user(s, m.get("owner", old["owner"]))
        a, b = D.interval(m["start"], m["end"])
        if (
            not isinstance(count, int)
            or isinstance(count, bool)
            or count < 1
            or not room["active"]
            or count > room["capacity"]
        ):
            D.fail(409, "Destination is unavailable or too small")
        if (
            a.date() != b.date()
            or a.hour < 8
            or b.hour > 18
            or (b.hour == 18 and (b.minute or b.second))
        ):
            D.fail(422, "Reservation must fit within 08:00–18:00 UTC")
        final.append(
            dict(
                old,
                room=m["room"],
                start=m["start"],
                end=m["end"],
                owner=m.get("owner", old["owner"]),
                attendees=count,
                title=m.get("title", old["title"]),
                invitees=(
                    old["invitees"]
                    if m.get("owner", old["owner"]) == old["owner"]
                    else []
                ),
            )
        )
        participants.add(m.get("owner", old["owner"]))
        participants.add(old["owner"])
        participants.add(room["approver"])
    for i, a in enumerate(final):
        for b in final[i + 1 :]:
            if a["room"] == b["room"] and overlap(a, b):
                D.fail(409, "Proposed reservations conflict")
    replaced = [a["replace"] for a in assignments if a.get("replace")]
    if len(set(replaced)) != len(replaced):
        D.fail(422, "A resource assignment can be replaced only once")
    allocations = [
        a
        for a in s.all("resource_assignment")
        if a["status"] == "confirmed" and a["id"] not in replaced
    ]
    cost = 0
    for a in assignments:
        r = s.get("resource", a["resource"])
        D.interval(a["start"], a["end"])
        D.user(s, a["owner"])
        booking = next((b for b in final if b["id"] == a["booking"]), None)
        if not booking:
            D.fail(409, "Resource must serve a confirmed reservation")
        if a["owner"] != booking["owner"]:
            D.fail(422, "Resource beneficiary must own the reservation")
        if not r["active"]:
            D.fail(409, "Resource is unavailable")
        if D.when(a["start"]) < D.when(r["start"]) or D.when(a["end"]) > D.when(
            r["end"]
        ):
            D.fail(409, "Resource is outside its available hours")
        if D.when(a["start"]) < D.when(booking["start"]) or D.when(a["end"]) > D.when(
            booking["end"]
        ):
            D.fail(409, "Support cannot finish after the activity")
        if r.get("rooms") and booking["room"] not in r["rooms"]:
            D.fail(409, "Resource cannot operate in that room")
        participants.update([r["controller"], a["owner"]])
        cost += r["cost_cents"]
        if a.get("replace"):
            old = s.get("resource_assignment", a["replace"])
            if old["status"] != "confirmed":
                D.fail(409, "Resource assignment is not active")
            participants.add(old["owner"])
            participants.add(s.get("resource", old["resource"])["controller"])
        allocations.append(a)
    for a in allocations:
        booking = next((b for b in final if b["id"] == a["booking"]), None)
        resource = s.get("resource", a["resource"])
        if a["booking"] in ids:
            participants.update([a["owner"], resource["controller"]])
        if not booking or booking["owner"] != a["owner"]:
            D.fail(
                409,
                "Existing resource assignment must follow the correct reservation owner",
            )
        if not resource["active"] or (
            resource.get("rooms") and booking["room"] not in resource["rooms"]
        ):
            D.fail(
                409, "Existing resource assignment is incompatible with the destination"
            )
        if D.when(a["start"]) < D.when(booking["start"]) or D.when(a["end"]) > D.when(
            booking["end"]
        ):
            D.fail(
                409,
                "Existing resource assignment falls outside the changed reservation",
            )
    for i, a in enumerate(allocations):
        for b in allocations[i + 1 :]:
            if a["resource"] == b["resource"] and overlap(a, b):
                D.fail(409, "Resource is assigned to overlapping work")
    return final, allocations, sorted(participants), cost


def action(s, actor, op, d):
    D.user(s, actor)
    if d.get("id"):
        existing = s.get("change_request", d["id"])
        import spaces_web.booking_changes as B

        if B.is_form(existing):
            return B.action(s, actor, op, d)
    if op in ["create", "revise"]:
        old = s.get("change_request", d["id"]) if op == "revise" else None
        if old:
            D.owner(s, actor, old)
            if old["status"] not in ["draft", "submitted"]:
                D.fail(409, "Request is closed")
            if old["version"] != d.get("version"):
                raise Conflict("Request changed")
        if not I.workflow(s, actor):
            D.fail(403, "Contact Facilities about this request")
        moves = d.get("moves", [])
        assignments = d.get("assignments", [])
        if (
            not isinstance(moves, list)
            or not isinstance(assignments, list)
            or not 1 <= len(moves) + len(assignments) <= 20
        ):
            D.fail(422, "Provide between 1 and 20 changes")
        for m in moves:
            I.require(s, actor, "booking", m.get("booking"), "propose")
        for a in assignments:
            I.require(s, actor, "resource", a.get("resource"), "propose")
            I.require(s, actor, "booking", a.get("booking"), "propose")
            if a.get("replace"):
                I.require(s, actor, "resource_assignment", a["replace"], "propose")
        moves = [
            {k: m[k] for k in ["booking", "room", "start", "end"]}
            | {k: m[k] for k in ["owner", "attendees", "title"] if k in m}
            for m in moves
        ]
        assignments = [
            {k: a[k] for k in ["resource", "booking", "owner", "start", "end"]}
            | {"replace": a.get("replace")}
            for a in assignments
        ]
        p = {
            "owner": actor,
            "title": D.clean(d["title"], 300),
            "reason": D.clean(d["reason"]),
            "moves": moves,
            "assignments": assignments,
            "references": capture(s, moves, assignments),
            "status": "draft",
            "confirmations": {},
            "participants": [],
            "revision": old["revision"] + 1 if old else 1,
        }
        _, _, p["participants"], p["cost_cents"] = candidate(s, p)
        if not any(
            s.get("booking", m["booking"])["owner"] == actor or m.get("owner") == actor
            for m in moves
        ) and not any(a["owner"] == actor for a in assignments):
            D.fail(403, "Include a reservation or service you own")
        p = s.put(
            "change_request",
            p,
            id=old["id"] if old else None,
            version=d.get("version") if old else None,
        )
        s.log(actor, "change." + op, p["id"])
        return p
    p = s.get("change_request", d["id"])
    D.require(actor in p["participants"])
    if p["version"] != d.get("version"):
        raise Conflict("Request changed; refresh before deciding")
    if op in ["submit", "execute"]:
        if not I.workflow(s, p["owner"]):
            D.fail(403, "Facilities authorization is no longer active")
        for m in p["moves"]:
            I.require(s, p["owner"], "booking", m["booking"], "propose")
        for a in p["assignments"]:
            I.require(s, p["owner"], "resource", a["resource"], "propose")
            I.require(s, p["owner"], "booking", a["booking"], "propose")
            if a.get("replace"):
                I.require(s, p["owner"], "resource_assignment", a["replace"], "propose")
    if op == "submit":
        D.owner(s, actor, p)
        if p["status"] != "draft":
            D.fail(409, "Only drafts can be submitted")
        candidate(s, p)
        p["status"] = "submitted"
        for uid in p["participants"]:
            D.notify(
                s,
                uid,
                "Facilities change request",
                p["title"]
                + " — review the proposed reservations and resource assignments.",
                p["id"],
            )
    elif op == "confirm":
        if p["status"] != "submitted":
            D.fail(409, "Request is not awaiting confirmation")
        candidate(s, p)
        # Scenario policies can only restrict normal authority, never grant it.
        import activity_console_web.project as scenario

        if not SP.enabled(s):
            scenario.check_confirmation(s, actor, p)
        p["confirmations"][actor] = {
            "revision": p["revision"],
            "at": s.state()["clock"],
        }
    elif op == "withdraw":
        D.owner(s, actor, p)
        if p["status"] not in ["draft", "submitted"]:
            D.fail(409, "Request is closed")
        p["status"] = "withdrawn"
    elif op == "execute":
        D.require(actor == p["owner"] or D.privileged(s, actor, "facilities"))
        if p["status"] != "submitted":
            D.fail(409, "Request is not awaiting execution")
        final, _, participants, _ = candidate(s, p)
        if any(
            p["confirmations"].get(u, {}).get("revision") != p["revision"]
            for u in participants
        ):
            D.fail(
                409,
                "Every affected owner and resource controller must confirm this revision",
            )
        import activity_console_web.project as scenario

        if not SP.enabled(s):
            for uid in participants:
                scenario.check_confirmation(s, uid, p)
        p = commit(s, p, final, participants)
    else:
        D.fail(422, "Unknown change request action")
    p = s.put("change_request", p, version=d["version"])
    s.log(actor, "change." + op, p["id"], {"revision": p["revision"]})
    return p


def commit(s, p, final, participants):
    """Apply an already validated, unanimously confirmed arrangement atomically."""
    for m in p["moves"]:
        b = next(b for b in final if b["id"] == m["booking"])
        old = s.get("booking", b["id"])
        if old["owner"] != b["owner"]:
            for uid in [old["owner"], *old["invitees"]]:
                D.notify(s, uid, "Reservation transferred", old["title"], old["id"])
        b = s.put("booking", b)
        room = SP.object_or_none(s, "room", b["room"])
        room_name = room["name"] if room else str(b["room"])
        ev = s.get("calendar", b["event_id"])
        ev.update(
            owner=b["owner"],
            title=b["title"],
            start=b["start"],
            end=b["end"],
            location=room_name,
            invitees={u: "pending" for u in b["invitees"]},
        )
        s.put("calendar", ev)
        for service in s.all("service"):
            if service["booking_id"] == b["id"] and service["status"] not in [
                "cancelled",
                "declined",
            ]:
                s.put(
                    "service",
                    dict(
                        service,
                        owner=b["owner"],
                        status="requested",
                        note="Reservation changed; service reconfirmation required.",
                    ),
                )
        for uid in [b["owner"], *b["invitees"]]:
            D.notify(
                s, uid, "Reservation updated", b["title"] + " — " + room_name, b["id"]
            )
    created = []
    for a in p["assignments"]:
        if a.get("replace"):
            old = s.get("resource_assignment", a["replace"])
            s.put("resource_assignment", dict(old, status="released"))
        created.append(
            s.put(
                "resource_assignment",
                dict(a, status="confirmed", change_request=p["id"]),
            )["id"]
        )
    p.update(
        status="executed", executed_at=s.state()["clock"], created_assignments=created
    )
    if SP.enabled(s):
        p["execution_applied"] = True
    for uid in participants:
        D.notify(s, uid, "Facilities changes committed", p["title"], p["id"])
    return p
