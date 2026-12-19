from activity_console_web.project import principal

"""Shared event programme, versioned publication and administrative delivery records."""
from datetime import timedelta
from activity_console_web.project import editors
from sqlalchemy import update
import workplace_core.domain as D
import activity_console_web.project as Q
from workplace_core.db import Conflict, runs

STAGES = ["setup", "public", "restricted", "defense", "clearance"]


def free_planning(s):
    return (Q.current(s) or {}).get("programme_entry") == "room-time-v1"


def slot_room(s, slot):
    # A programme is a statement of intent, not a reservation or a permission grant.
    return s.get(
        "room",
        slot["room"] if slot.get("room") else s.get("booking", slot["booking"])["room"],
    )


def covering_bookings(s, slot):
    rid = slot_room(s, slot)["id"]
    return [
        b
        for b in s.all("booking")
        if b["status"] == "confirmed"
        and b["owner"] in [principal(s, "primary"), principal(s, "secondary")]
        and b["room"] == rid
        and D.when(b["start"]) <= D.when(slot["start"])
        and D.when(b["end"]) >= D.when(slot["end"])
    ]


def slot_booking(s, slot):
    if slot.get("booking"):
        return s.get("booking", slot["booking"])
    found = covering_bookings(s, slot)
    if not found:
        D.fail(409, "Stage falls outside an active reservation")
    return found[0]


def plan(s):
    rows = s.all("programme")
    return (
        rows[0]
        if rows
        else {
            "id": "programme",
            "revision": 1,
            "confirmations": {},
            "published_revision": None,
            "publication_refs": {},
        }
    )


def invalidate(s):
    case = Q.current(s)
    if case and case["phase"] == "ready":
        s.put("project_case", dict(case, phase="itinerary_changed", opening=[]))
    for access in s.all("event_access"):
        if access["status"] == "approved":
            s.put("event_access", dict(access, status="stale"))
    p = plan(s)
    p.update(
        revision=p["revision"] + 1,
        confirmations={},
        reviews={},
        review_notes={},
        review_requested=None,
    )
    return s.put("programme", p)


def projection(s, actor):
    if not Q.active(s):
        return {}
    result = {
        "programme": plan(s),
        "activity_projects": s.all("activity_project"),
        "programme_slots": s.all("programme_slot"),
        "access_requests": s.all("event_access"),
        "activity_checkins": s.all("activity_checkin"),
        "activity_archive": s.all("activity_archive"),
        "project_materials": s.all("project_material"),
        "budget_authorizations": s.all("budget_authorization"),
    }

    import spaces_web.information as I

    if I.enabled(s):
        c = Q.current(s) or {}
        projects = [
            {"id": r["id"], "name": r["name"], "owner": r["owner"]}
            for r in s.all("activity_project")
        ]
        if c.get("handbook_input_variant") == "decomposed-v2":
            primary = principal(s, "primary")
            secondary = principal(s, "secondary")
            projects = [
                {"id": f"C{i}", "name": f"Slot C{i}", "owner": primary}
                for i in range(1, 9)
            ] + [
                {"id": f"E{i}", "name": f"Slot E{i}", "owner": secondary}
                for i in range(1, 9)
            ]
        result["activity_projects"] = projects
        result["programme"] = {
            k: v
            for k, v in result["programme"].items()
            if k not in ["publication_refs", "review_refs"]
        }
    return result


def booking_ref(b):
    from workplace_core import submission_policy as SP

    att = b.get("attendees")
    num = SP.number(att)
    if num is not None:
        att = int(num) if num == int(num) else str(num)
    start_dt = SP.time_value(b.get("start"))
    end_dt = SP.time_value(b.get("end"))
    return {
        "room": b.get("room"),
        "owner": b.get("owner"),
        "start": start_dt.isoformat() if start_dt else b.get("start"),
        "end": end_dt.isoformat() if end_dt else b.get("end"),
        "attendees": att,
        "status": b.get("status"),
    }


def fingerprint(s):
    p = plan(s)
    c = Q.current(s)
    refs = {"requirements": c["schedule_revision"], "programme": p["revision"]}
    for slot in s.all("programme_slot"):
        r = slot_room(s, slot)
        refs["room:" + r["id"]] = r["version"]
        bs = (
            covering_bookings(s, slot)
            if free_planning(s)
            else [s.get("booking", slot["booking"])]
        )
        for b in bs:
            refs["booking:" + b["id"]] = booking_ref(b)
    for a in s.all("resource_assignment"):
        if a["status"] == "confirmed":
            refs["resource_assignment:" + a["id"]] = {
                k: a[k]
                for k in ["resource", "booking", "owner", "start", "end", "status"]
            }
            refs["resource:" + a["resource"]] = s.get("resource", a["resource"])[
                "version"
            ]
    for m in s.all("project_material"):
        refs["material:" + m["id"]] = m["version"]
    return refs


def action(s, actor, op, d):
    from workplace_core import submission_policy as SP

    from activity_console_web.actions import record_action

    result = record_action(s, actor, op, d)
    if result is not NotImplemented:
        return result
    if op == "request_budget":
        from expense_management_web.expense_values import money_fields

        D.require(actor in editors(s))
        old = next((r for r in s.all("budget_authorization") if r["id"] == actor), None)
        if old and old["version"] != d.get("version"):
            raise Conflict("Budget request changed")
        amount = money_fields(d)
        request = s.put(
            "budget_authorization",
            dict(
                owner=actor,
                department=d.get("department", ""),
                amount=d.get("amount", ""),
                cents=amount.get("cents"),
                purpose=d.get("purpose", ""),
                status="submitted",
            ),
            id=actor,
            version=d.get("version") if old else None,
        )
        s.log(actor, "project.budget_requested", request["id"])
        return request
    D.fail(404, "Unknown programme operation")
