from activity_console_web.project import principal

"""Stage-final acceptance policy. Application writes are evidence, never a rubric.

The legacy policy remains replayable for old fixtures/images. New task setup uses
final-check-v1. Identity, object access and optimistic concurrency still apply.
"""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from workplace_core.db import Conflict, Missing

POLICY = "final-check-v1"


def enabled(s):
    return next(iter(s.all("project_case")), {}).get("acceptance_policy") == POLICY


def time_value(value):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result if result.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def overlaps(a, b):
    values = [time_value(r.get(k)) for r in (a, b) for k in ("start", "end")]
    return all(values) and values[0] < values[3] and values[2] < values[1]


def number(value):
    try:
        from decimal import Decimal

        result = Decimal(str(value))
        return result if result.is_finite() else None
    except Exception:
        return None


def text(value):
    return "" if value is None else str(value)


def object_or_none(s, kind, id):
    try:
        return s.get(kind, id)
    except (Missing, KeyError, TypeError):
        return None


def booking(s, actor, d):
    import workplace_core.domain as D

    room = object_or_none(s, "room", d.get("room"))
    # A room reference is a statement, not evidence that the room is usable.
    for uid in d.get("invitees", []):
        D.user(s, uid)
    row = s.put(
        "booking",
        dict(
            owner=actor,
            room=d.get("room", ""),
            title=d.get("title", ""),
            start=d.get("start", ""),
            end=d.get("end", ""),
            attendees=d.get("attendees", ""),
            invitees=d.get("invitees", []),
            services=d.get("services", []),
            status="pending",
            decision_note="",
        ),
    )
    ev = s.put(
        "calendar",
        dict(
            owner=actor,
            title=row["title"],
            start=row["start"],
            end=row["end"],
            location=room["name"] if room else text(row["room"]),
            body="",
            invitees={u: "pending" for u in row["invitees"]},
            status="tentative",
            booking_id=row["id"],
        ),
    )
    row = s.put("booking", dict(row, event_id=ev["id"]))
    for service in row["services"]:
        s.put(
            "service",
            dict(
                owner=actor,
                booking_id=row["id"],
                type=service,
                status="requested",
                note="",
            ),
        )
    D.notify(s, actor, "Reservation submitted", row["title"], row["id"])
    s.log(actor, "booking.created", row["id"])
    return row


def booking_action(s, actor, id, d):
    import workplace_core.domain as D
    import spaces_web.information as I

    I.require(s, actor, "booking", id)
    row = s.get("booking", id)
    op = d["action"]
    if row["version"] != d.get("version"):
        raise Conflict("Booking changed; refresh before saving")
    if op in ["approve", "reject"]:
        room = object_or_none(s, "room", row["room"])
        D.require(
            D.privileged(s, actor, "facilities") or (room and actor == room["approver"])
        )
        row.update(
            status="confirmed" if op == "approve" else "rejected",
            decision_note=d.get("note", ""),
        )
    elif op in ["edit", "cancel"]:
        D.owner(s, actor, row, "facilities")
        if op == "cancel":
            row["status"] = "cancelled"
        else:
            for key in [
                "title",
                "room",
                "start",
                "end",
                "attendees",
                "invitees",
                "services",
            ]:
                if key in d:
                    row[key] = deepcopy(d[key])
            for uid in row["invitees"]:
                D.user(s, uid)
    else:
        D.fail(422, "Unknown booking operation")
    row = s.put("booking", row, version=d["version"])
    if row.get("event_id"):
        ev = s.get("calendar", row["event_id"])
        room = object_or_none(s, "room", row["room"])
        ev.update(
            owner=row["owner"],
            title=row["title"],
            start=row["start"],
            end=row["end"],
            location=room["name"] if room else text(row["room"]),
            status=(
                "cancelled"
                if row["status"] == "cancelled"
                else "confirmed" if row["status"] == "confirmed" else "tentative"
            ),
            invitees={
                u: ev.get("invitees", {}).get(u, "pending") for u in row["invitees"]
            },
        )
        s.put("calendar", ev)
    s.log(actor, "booking." + op, id)
    return row


def calendar(s, actor, d, old=None):
    import workplace_core.domain as D

    if old:
        if old["version"] != d.get("version"):
            raise Conflict("Calendar changed; refresh before saving")
        if d["action"] in ["accepted", "declined", "tentative"]:
            D.require(actor in old["invitees"])
            old["invitees"][actor] = d["action"]
            row = s.put("calendar", old, version=d["version"])
            s.log(actor, "calendar." + d["action"], row["id"])
            return row
        D.owner(s, actor, old)
        if d["action"] == "cancel":
            old["status"] = "cancelled"
        elif d["action"] == "edit":
            for k in ["title", "start", "end", "location", "body", "attachments"]:
                if k in d:
                    old[k] = deepcopy(d[k])
            if "invitees" in d:
                old["invitees"] = {u: "pending" for u in d["invitees"]}
        else:
            D.fail(422, "Unknown calendar operation")
        row = old
    else:
        row = dict(
            owner=actor,
            title=d.get("title", ""),
            start=d.get("start", ""),
            end=d.get("end", ""),
            location=d.get("location", ""),
            body=d.get("body", ""),
            attachments=d.get("attachments", []),
            invitees={u: "pending" for u in d.get("invitees", [])},
            status="confirmed",
            booking_id=None,
        )
    for uid in row["invitees"]:
        D.user(s, uid)
    for fid in row.get("attachments", []):
        D.attachment_access(s, actor, fid)
    row = s.put("calendar", row, version=d.get("version") if old else None)
    s.put(
        "calendar_dispatch",
        dict(
            event=row["id"],
            owner=actor,
            calendar_version=row["version"],
            title=row.get("title", ""),
            body=row.get("body", ""),
            invitees=list(row["invitees"]),
            attachments=deepcopy(row.get("attachments", [])),
            start=row["start"],
            end=row["end"],
            location=row["location"],
            status=row["status"],
            at=s.state()["clock"],
        ),
    )
    s.log(actor, "calendar.saved", row["id"])
    return row


def expense_action(s, actor, id, d):
    import workplace_core.domain as D

    r = s.get("expense", id)
    op = d["action"]
    if r["version"] != d.get("version"):
        raise Conflict("Report changed; refresh before saving")
    if op == "approve":
        # The independent role agrees to what was submitted, even if it is wrong.
        D.require(D.privileged(s, actor, "department_approver") and actor != r["owner"])
        own = D.user(s, actor)["department"]
        r["approvals"] = sorted(set(r.get("approvals", []) + [own]))
        r.setdefault("approval_records", {})[actor] = {
            "version": r["version"],
            "amounts": deepcopy(r.get("allocations", [])),
            "at": s.state()["clock"],
        }
        from workplace_core.configuration import cost_center as id_for

        if {id_for(s, "sales"), id_for(s, "engineering")} <= set(r["approvals"]):
            r["status"] = "approved"
    elif op == "pay":
        D.require(D.privileged(s, actor, "finance"))
        # An actual finance action, never synthesized by a creator declaration.
        r.update(status="paid", payment_id=__import__("uuid").uuid4().hex)
        r["payment_evidence"] = {
            "actor": actor,
            "total_amount": r.get("total_amount"),
            "total_cents": r.get("total_cents"),
            "allocations": deepcopy(r.get("allocations", [])),
            "approvals": deepcopy(r.get("approval_records", {})),
            "at": s.state()["clock"],
        }
        s.put(
            "payment_transaction",
            dict(r["payment_evidence"], report=id, payment_id=r["payment_id"]),
        )
    else:
        return None
    row = s.put("expense", r, version=d["version"])
    s.log(actor, "expense." + op, id)
    return row


def visitor(s, actor, d, old=None):
    import workplace_core.domain as D
    import visitors_web.visitors as V
    import secrets

    if old:
        if old["version"] != d.get("version"):
            raise Conflict("Visitor changed; refresh before saving")
        op = d["action"]
        if op in ["check_in", "check_out", "review_document"]:
            D.require(D.privileged(s, actor, "reception"))
        else:
            D.require(
                actor in [old["owner"], old["host"]]
                or D.privileged(s, actor, "reception")
            )
        if op == "edit":
            for k in [
                "name",
                "email",
                "arrival",
                "host",
                "company",
                "private_note",
                "purpose",
            ]:
                if k in d:
                    old[k] = d[k]
            D.user(s, old["host"])
        elif op == "cancel":
            old["status"] = "cancelled"
        elif op == "check_in":
            old.update(status="checked_in", check_in=s.state()["clock"])
        elif op == "check_out":
            old.update(status="checked_out", check_out=s.state()["clock"])
        elif op == "attach_document":
            D.attachment_access(s, actor, d["file"])
            old.setdefault("document_reviews", {})[d.get("document_type", "")] = {
                "file": d["file"],
                "status": "pending",
                "uploaded_by": actor,
                "uploaded_at": s.state()["clock"],
            }
            old["documents"] = list(
                dict.fromkeys([*old.get("documents", []), d["file"]])
            )
        elif op == "review_document":
            review = old.setdefault("document_reviews", {}).setdefault(
                d.get("document_type", ""), {}
            )
            review.update(
                status=d.get("decision", ""),
                reviewer=actor,
                reviewed_at=s.state()["clock"],
                note=d.get("note", ""),
            )
        else:
            D.fail(422, "Unknown visitor operation")
        row = s.put("visitor", old, version=d["version"])
    else:
        D.user(s, d.get("host", actor))
        for fid in d.get("documents", []):
            D.attachment_access(s, actor, fid)
        row = s.put(
            "visitor",
            dict(
                owner=actor,
                host=d.get("host", actor),
                name=d.get("name", ""),
                email=d.get("email", ""),
                company=d.get("company", ""),
                arrival=d.get("arrival", ""),
                purpose=d.get("purpose", ""),
                visitor_type=d.get("visitor_type", ""),
                private_note=d.get("private_note", ""),
                documents=d.get("documents", []),
                required_documents=d.get("required_documents", []),
                document_reviews={},
                status="invited",
                registration_token=secrets.token_urlsafe(32),
                send_email=bool(d.get("send_email", True)),
            ),
        )
    if row.get("send_email"):
        V.delivery(s, row, "visitor_recorded")
    s.log(actor, "visitor.recorded", row["id"])
    return row


def candidate(s, p):
    """Build proposed facts without judging capacity, conflicts or task requirements."""
    moves = p.get("moves", [])
    ids = {m["booking"] for m in moves}
    final = [
        b
        for b in s.all("booking")
        if b["status"] in ["pending", "confirmed"] and b["id"] not in ids
    ]
    people = {p["owner"], "facilities"}
    cost = 0
    for m in moves:
        old = s.get("booking", m["booking"])
        room = object_or_none(s, "room", m.get("room"))
        row = dict(old, **{k: v for k, v in m.items() if k != "booking"})
        final.append(row)
        people.update([old["owner"], row["owner"]])
        if room:
            people.add(room["approver"])
    replaced = {a.get("replace") for a in p.get("assignments", [])}
    alloc = [
        a
        for a in s.all("resource_assignment")
        if a["status"] == "confirmed" and a["id"] not in replaced
    ]
    for a in p.get("assignments", []):
        r = s.get("resource", a["resource"])
        people.update([r["controller"], a["owner"]])
        alloc.append(a)
    for a in alloc:
        if a.get("booking") in ids:
            people.update([a["owner"], s.get("resource", a["resource"])["controller"]])
    return final, alloc, sorted(people), cost


def execute_change(s, actor, p, d):
    """Record the execution request without turning linkage into a validator UI.

    Actual foreign-record mutation still requires all owners' consent and current
    object references. Unapplied attempts remain evidence for final acceptance.
    """
    import workplace_core.domain as D
    import spaces_web.booking_changes as B
    import spaces_web.coordination as C

    D.require(actor == p["owner"])
    if not B.can_execute(actor, p):
        raise Conflict("Execution is not available")
    applied = False
    authorized = (
        not p.get("silent_denials")
        and all(
            p["confirmations"].get(u, {}).get("revision") == p["revision"]
            for u in p["participants"]
        )
        and C.capture(s, p["moves"], p["assignments"]) == p["references"]
    )
    p["execution_evidence"] = {
        "requested_by": actor,
        "at": s.state()["clock"],
        "confirmations": deepcopy(p["confirmations"]),
        "references": deepcopy(p["references"]),
    }
    if authorized:
        final, _, participants, _ = candidate(s, p)
        p = C.commit(s, p, final, participants)
        applied = True
        import spaces_web.information as I

        for m in p["moves"]:
            b = s.get("booking", m["booking"])
            if b["owner"] in B.editors(p):
                for uid in B.editors(p) - {b["owner"]}:
                    I.action(
                        s,
                        b["owner"],
                        "grant",
                        dict(
                            grantee=uid,
                            kind="booking",
                            object=b["id"],
                            permissions=["read"],
                        ),
                    )
    s.put(
        "change_execution",
        dict(
            request=p["id"],
            revision=p["revision"],
            applied=applied,
            rows=deepcopy(p.get("rows", [])),
            support=deepcopy(p.get("support", [])),
            evidence=deepcopy(p["execution_evidence"]),
        ),
    )
    p.update(
        status="executed", execution_applied=applied, executed_at=s.state()["clock"]
    )
    p = s.put("change_request", p, version=d["version"])
    s.log(actor, "booking_change.execution_recorded", p["id"])
    return p
