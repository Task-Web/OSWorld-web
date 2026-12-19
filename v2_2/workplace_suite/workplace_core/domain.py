from activity_console_web.project import principal
import workplace_core.submission_policy as SP

"""Application-owned transitions. No task story, gold route or artificial NPC authority."""
from datetime import datetime, timezone
from fastapi import HTTPException
from workplace_core.db import Conflict, Missing


def fail(status, message):
    raise HTTPException(status, message)


def require(value, message="Permission denied"):
    if not value:
        fail(403, message)


def clean(value, limit=5000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        fail(422, "A non-empty text value is required")
    return value.strip()


def when(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError()
        return dt.astimezone(timezone.utc)
    except (ValueError, AttributeError):
        fail(422, "Use an ISO timestamp with a timezone")


def interval(start, end):
    a, b = when(start), when(end)
    if b <= a:
        fail(422, "End must be after start")
    return a, b


def user(s, id):
    return s.get("user", id)


def privileged(s, actor, role):
    return role in user(s, actor).get("roles", [])


def owner(s, actor, row, role=None):
    require(row.get("owner") == actor or (role and privileged(s, actor, role)))


def notify(s, recipient, title, body, object_id=None):
    user(s, recipient)
    n = s.put(
        "notification",
        {
            "recipient": recipient,
            "title": title,
            "body": body,
            "object_id": object_id,
            "read": False,
            "created_at": s.state()["clock"],
        },
    )
    # Application notifications are actual system mail, not frontend-only toasts.
    s.put(
        "mail",
        {
            "sender": "system",
            "to": [recipient],
            "cc": [],
            "subject": title,
            "body": body,
            "attachments": [],
            "thread": n["id"],
            "object_id": object_id,
            "sent_at": s.state()["clock"],
            "draft": False,
            "folders": {recipient: "inbox", "system": "sent"},
            "read_by": [],
            "flags": [],
        },
    )


def content_digest(f):
    import hashlib, base64

    return hashlib.sha256(base64.b64decode(f["base64"])).hexdigest()


def restricted_file(s, f):
    if not hasattr(s, "_restricted_digests"):
        s._restricted_digests = {
            content_digest(x)
            for x in s.all("file")
            if x.get("classification") == "restricted"
        }
    return bool(s._restricted_digests) and content_digest(f) in s._restricted_digests


def attachment_access(s, actor, aid):
    f = s.get("file", aid)
    if (
        not SP.enabled(s)
        and restricted_file(s, f)
        and actor
        not in [
            principal(s, "primary"),
            principal(s, "secondary"),
            principal(s, "visit_coordinator"),
        ]
    ):
        fail(404, "File not found")
    if f["owner"] == actor:
        return f
    for m in s.all("project_material"):
        if m["file"] == aid and actor in [
            principal(s, "primary"),
            principal(s, "secondary"),
        ]:
            return f
    for r in s.all("activity_archive"):
        if actor in [principal(s, "primary"), principal(s, "secondary")] and aid in [
            r["handbook"],
            r["workbook"],
            r.get("public_handbook"),
        ]:
            return f
    for m in s.all("mail"):
        if (
            not m["draft"]
            and actor in [m["sender"], *m["to"], *m["cc"], *m.get("bcc", [])]
            and aid in m["attachments"]
        ):
            return f
    for m in s.all("chat_message"):
        if (
            aid in m["attachments"]
            and actor in s.get("channel", m["channel"])["members"]
        ):
            return f
    for query in s.all("account_query"):
        if query.get("reviewer") == actor and aid in query.get("attachments", []):
            return f
    for event in s.all("calendar"):
        if aid in event.get("attachments", []) and (
            event["owner"] == actor or actor in event["invitees"]
        ):
            return f
    import onedrive_web.drive as drive

    for item in s.all("drive_item"):
        if any(v["file"] == aid for v in item["versions"]):
            try:
                drive.access(s, actor, item)
                return f
            except __import__("fastapi").HTTPException:
                pass
    for available in s.all("available_expense"):
        if available["owner"] == actor and available["item"].get("receipt") == aid:
            return f
    for r in s.all("expense"):
        if any(aid == i.get("receipt") for i in r["items"]) and (
            (
                r.get("project_id")
                and actor in [principal(s, "primary"), principal(s, "secondary")]
            )
            or r["owner"] == actor
            or (
                r["status"] not in ["draft", "returned", "deleted"]
                and (
                    privileged(s, actor, "finance")
                    or actor in expense_approvers(s, r["allocations"])
                )
            )
        ):
            return f
    for v in s.all("visitor"):
        if aid in v["documents"] and (
            actor in [v["owner"], v["host"]] or privileged(s, actor, "reception")
        ):
            return f
    fail(404, "File not found")


def mail(s, actor, d):
    to = d.get("to", [])
    cc = d.get("cc", [])
    bcc = d.get("bcc", [])
    if (
        not isinstance(to, list)
        or not isinstance(cc, list)
        or not isinstance(bcc, list)
    ):
        fail(422, "Recipients must be a list")
    draft = bool(d.get("draft", False))
    if not SP.enabled(s) and not draft and not (to or cc or bcc):
        fail(422, "Choose a recipient")
    for uid in to + cc + bcc:
        user(s, uid)
    attachments = d.get("attachments", [])
    for aid in attachments:
        f = attachment_access(s, actor, aid)
        if (
            not SP.enabled(s)
            and restricted_file(s, f)
            and any(
                u
                not in [
                    principal(s, "primary"),
                    principal(s, "secondary"),
                    principal(s, "visit_coordinator"),
                ]
                for u in to + cc + bcc
            )
        ):
            fail(
                403, "Restricted project material cannot be sent to a public recipient"
            )
    parent = d.get("reply_to")
    if parent:
        p = s.get("mail", parent)
        require(actor in [p["sender"], *p["to"], *p["cc"], *p.get("bcc", [])])
        thread = p["thread"]
    else:
        thread = d.get("id") or __import__("uuid").uuid4().hex
    old = None
    if d.get("id"):
        old = s.get("mail", d["id"])
        require(old["sender"] == actor and old["draft"])
        if d.get("version") != old["version"]:
            raise Conflict("Draft changed in another window; reopen it before saving")
        thread = old["thread"]
    row = s.put(
        "mail",
        {
            "sender": actor,
            "to": list(dict.fromkeys(to)),
            "cc": list(dict.fromkeys(cc)),
            "bcc": list(dict.fromkeys(bcc)),
            "subject": (
                d.get("subject", "")
                if SP.enabled(s)
                else (
                    str(d.get("subject", ""))[:500]
                    if draft
                    else clean(d.get("subject", ""), 500)
                )
            ),
            "body": str(d.get("body", ""))[:100000],
            "attachments": attachments,
            "thread": thread,
            "sent_at": s.state()["clock"],
            "sequence": s.state()["revision"] + 1,
            "draft": draft,
            "folders": {
                actor: "drafts" if draft else "sent",
                **(
                    {uid: "inbox" for uid in to + cc + bcc if uid != actor}
                    if not draft
                    else {}
                ),
            },
            "read_by": [actor],
            "flags": [],
        },
        id=old["id"] if old else None,
        version=d.get("version") if old else None,
    )
    s.log(
        actor,
        "mail.draft" if draft else "mail.sent",
        row["id"],
        {"recipients": to + cc + bcc},
    )
    return row


def booking_conflicts(s, room, start, end, exclude=None):
    a, b = interval(start, end)
    return [
        r
        for r in s.all("booking")
        if r["id"] != exclude
        and r["room"] == room
        and r["status"] in ["confirmed", "pending"]
        and a < when(r["end"])
        and when(r["start"]) < b
    ]


def room_check(s, room, start, end, attendees, exclude=None):
    r = s.get("room", room)
    if (
        not isinstance(attendees, int)
        or isinstance(attendees, bool)
        or attendees < 1
        or attendees > r["capacity"]
    ):
        fail(422, "Attendee count exceeds room capacity or is invalid")
    if not r["active"]:
        fail(409, "This room is unavailable")
    a, b = interval(start, end)
    if (
        a.date() != b.date()
        or a.hour < 8
        or b.hour > 18
        or (b.hour == 18 and (b.minute or b.second))
    ):
        fail(422, "Reservations must fit within 08:00–18:00 UTC on one day")
    if booking_conflicts(s, room, start, end, exclude):
        fail(409, "The room is already reserved during this time")
    return r


def book(s, actor, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.booking(s, actor, d)
    room = room_check(s, d["room"], d["start"], d["end"], d["attendees"])
    status = (
        "pending"
        if room["approval_required"]
        and actor != room["approver"]
        and not privileged(s, actor, "facilities")
        else "confirmed"
    )
    guests = list(dict.fromkeys(d.get("invitees", [])))
    if status == "pending" and guests:
        fail(422, "Add invitees after this room request is approved")
    for g in guests:
        user(s, g)
    row = s.put(
        "booking",
        {
            "owner": actor,
            "room": room["id"],
            "title": clean(d["title"], 300),
            "start": d["start"],
            "end": d["end"],
            "attendees": d["attendees"],
            "invitees": guests,
            "status": status,
            "decision_note": "",
            "services": d.get("services", []),
        },
    )
    ev = s.put(
        "calendar",
        {
            "owner": actor,
            "title": row["title"],
            "start": row["start"],
            "end": row["end"],
            "location": room["name"],
            "body": "",
            "invitees": {g: "pending" for g in guests},
            "status": "tentative" if status == "pending" else "confirmed",
            "booking_id": row["id"],
        },
    )
    row = s.put("booking", dict(row, event_id=ev["id"]))
    for service in row["services"]:
        if service not in ["AV setup", "Catering", "Room layout"]:
            fail(422, "Unknown meeting service")
        s.put(
            "service",
            {
                "owner": actor,
                "booking_id": row["id"],
                "type": service,
                "status": "waiting_approval" if status == "pending" else "requested",
                "note": "",
            },
        )
    notify(
        s, actor, "Reservation " + status, f"{row['title']} — {room['name']}", row["id"]
    )
    if status == "pending":
        notify(s, room["approver"], "Room approval requested", row["title"], row["id"])
    else:
        for g in guests:
            notify(s, g, "Meeting invitation", row["title"], ev["id"])
    s.log(actor, "booking.created", row["id"], {"status": status})
    return row


def booking_action(s, actor, id, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.booking_action(s, actor, id, d)
    from spaces_web.information import require as record_access

    record_access(s, actor, "booking", id)
    row = s.get("booking", id)
    room = s.get("room", row["room"])
    action = d.get("action")
    if d.get("version") != row["version"]:
        raise Conflict("Booking has changed; refresh first")
    if action in ["approve", "reject"]:
        require(actor == room["approver"] or privileged(s, actor, "facilities"))
        if row["status"] != "pending":
            fail(409, "Only pending requests can be decided")
        if action == "approve":
            room_check(s, row["room"], row["start"], row["end"], row["attendees"], id)
        row["status"] = "confirmed" if action == "approve" else "rejected"
        row["decision_note"] = d.get("note", "")
    elif action == "edit":
        owner(s, actor, row, "facilities")
        if row["status"] != "confirmed":
            fail(409, "Only confirmed reservations can be edited")
        if room["approval_required"] and any(
            d.get(k, row[k]) != row[k]
            for k in ["room", "start", "end", "attendees", "services"]
        ):
            fail(
                409,
                "Cancel and submit a new request to change time, location or services",
            )
        new_guests = list(dict.fromkeys(d.get("invitees", row["invitees"])))
        for uid in new_guests:
            user(s, uid)
        new_room = d.get("room", row["room"])
        if new_room != row["room"] and s.get("room", new_room)["approval_required"]:
            fail(409, "Submit a new request for an approval-only room")
        room_check(
            s,
            new_room,
            d.get("start", row["start"]),
            d.get("end", row["end"]),
            d.get("attendees", row["attendees"]),
            id,
        )
        row.update(
            title=clean(d.get("title", row["title"]), 300),
            room=new_room,
            start=d.get("start", row["start"]),
            end=d.get("end", row["end"]),
            attendees=d.get("attendees", row["attendees"]),
            invitees=new_guests,
        )
        ev = s.get("calendar", row["event_id"])
        for uid in set(ev["invitees"]) - set(new_guests):
            notify(s, uid, "Meeting invitation cancelled", row["title"], ev["id"])
        changed_time = (
            ev["start"] != row["start"]
            or ev["end"] != row["end"]
            or ev["location"] != s.get("room", new_room)["name"]
        )
        ev.update(
            title=row["title"],
            start=row["start"],
            end=row["end"],
            location=s.get("room", new_room)["name"],
            invitees={
                uid: "pending" if changed_time else ev["invitees"].get(uid, "pending")
                for uid in new_guests
            },
        )
        s.put("calendar", ev)
    elif action == "cancel":
        owner(s, actor, row, "facilities")
        if row["status"] not in ["confirmed", "pending"]:
            fail(409, "Reservation is not active")
        row["status"] = "cancelled"
    else:
        fail(422, "Unsupported booking action")
    row = s.put("booking", row, version=d["version"])
    ev = s.get("calendar", row["event_id"])
    if row["status"] == "rejected":
        ev.update(status="confirmed", location="", invitees={}, booking_id=None)
    else:
        ev["status"] = "confirmed" if row["status"] == "confirmed" else "cancelled"
    s.put("calendar", ev)
    for service in s.all("service"):
        if service["booking_id"] == id and action != "edit":
            s.put(
                "service",
                dict(
                    service,
                    status="requested" if row["status"] == "confirmed" else "cancelled",
                ),
            )
    for g in set([row["owner"], *row["invitees"]]):
        notify(
            s,
            g,
            "Reservation " + row["status"],
            row["title"] + " " + row["decision_note"],
            id,
        )
    s.log(actor, "booking." + action, id)
    return row


def calendar_create(s, actor, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.calendar(s, actor, d)
    interval(d["start"], d["end"])
    inv = {uid: "pending" for uid in d.get("invitees", []) if uid != actor}
    for uid in inv:
        user(s, uid)
    attachments = list(dict.fromkeys(d.get("attachments", [])))
    for fid in attachments:
        attachment_access(s, actor, fid)
    ev = s.put(
        "calendar",
        {
            "attachments": attachments,
            "owner": actor,
            "title": clean(d["title"], 300),
            "start": d["start"],
            "end": d["end"],
            "location": d.get("location", ""),
            "body": d.get("body", ""),
            "invitees": inv,
            "status": "confirmed",
            "booking_id": None,
        },
    )
    for uid in inv:
        notify(s, uid, "Meeting invitation", ev["title"], ev["id"])
    from teams_workplace_web.chat_files import register_meeting

    register_meeting(s, actor, ev)
    s.log(actor, "calendar.created", ev["id"])
    return ev


def calendar_action(s, actor, id, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.calendar(s, actor, d, s.get("calendar", id))
    ev = s.get("calendar", id)
    action = d.get("action")
    if ev["version"] != d.get("version"):
        raise Conflict("Event changed; refresh first")
    if action in ["accepted", "declined", "tentative"]:
        require(actor in ev["invitees"])
        if ev["status"] == "cancelled":
            fail(409, "Meeting cancelled")
        ev["invitees"][actor] = action
        notify(
            s,
            ev["owner"],
            "Invitation " + action,
            user(s, actor)["name"] + " — " + ev["title"],
            id,
        )
    elif action == "cancel":
        owner(s, actor, ev)
        if ev["booking_id"]:
            fail(409, "Cancel this meeting in Spaces so the room is also released")
        ev["status"] = "cancelled"
        for uid in ev["invitees"]:
            notify(s, uid, "Meeting cancelled", ev["title"], id)
    elif action == "edit":
        owner(s, actor, ev)
        if ev["booking_id"]:
            fail(
                409,
                "Room requests must be cancelled and submitted again for a location or time change",
            )
        if ev["status"] == "cancelled":
            fail(409, "Cannot edit a cancelled meeting")
        interval(d["start"], d["end"])
        guests = list(
            dict.fromkeys(
                uid for uid in d.get("invitees", ev["invitees"]) if uid != actor
            )
        )
        for uid in guests:
            user(s, uid)
        for uid in set(ev["invitees"]) - set(guests):
            notify(s, uid, "Meeting invitation cancelled", ev["title"], id)
        changed = (
            ev["start"] != d["start"]
            or ev["end"] != d["end"]
            or ev["location"] != d.get("location", "")
        )
        ev.update(
            title=clean(d["title"], 300),
            start=d["start"],
            end=d["end"],
            location=d.get("location", ""),
            body=d.get("body", ev["body"]),
        )
        attachments = list(
            dict.fromkeys(d.get("attachments", ev.get("attachments", [])))
        )
        for fid in attachments:
            attachment_access(s, actor, fid)
        ev["attachments"] = attachments
        ev["invitees"] = {
            uid: "pending" if changed else ev["invitees"].get(uid, "pending")
            for uid in guests
        }
        for uid in ev["invitees"]:
            notify(s, uid, "Meeting updated", ev["title"], id)
    else:
        fail(422, "Unsupported event action")
    result = s.put("calendar", ev, version=d["version"])
    if action == "edit":
        from teams_workplace_web.chat_files import register_meeting

        register_meeting(s, actor, result)
    s.log(actor, "calendar." + action, id)
    return result


def expense_save(s, actor, d):
    old = s.get("expense", d["id"]) if d.get("id") else None
    if old:
        owner(s, actor, old)
        from expense_management_web.submission import require_editable

        require_editable(s, old)
        if old["status"] not in ["draft", "returned"]:
            fail(409, "Only drafts and returned reports can be edited")
        if d.get("version") != old["version"]:
            raise Conflict("Report changed; refresh first")
    from copy import deepcopy
    from expense_management_web.expense_values import money_fields, allocation_rows

    items = deepcopy(d.get("items", []))
    if any(
        set(item) & {"source", "available_id", "combined_originals"} for item in items
    ):
        fail(403, "Imported transaction provenance is read-only")
    for item in items:
        if item.get("receipt"):
            attachment_access(s, actor, item["receipt"])
    saved = dict(
        old or {},
        owner=actor,
        name=d.get("name", ""),
        items=[money_fields(i) for i in items],
        allocations=allocation_rows(d.get("allocations", [])),
        status="draft",
        approvals=[],
        note="",
        currency="USD",
    )
    if "total_cents" in d and "total_amount" not in d:
        saved.pop("total_amount", None)
    for key, value in money_fields(d, "total_amount", "total_cents").items():
        if key in ["total_amount", "total_cents"]:
            saved[key] = value
    if "total_cents" not in saved:
        saved["total_cents"] = None
    row = s.put(
        "expense",
        saved,
        id=old["id"] if old else None,
        version=d.get("version") if old else None,
    )
    s.log(actor, "expense.saved", row["id"])
    return row


def expense_approvers(s, allocations):
    departments = {d["id"]: d for d in s.all("department")}
    return sorted(
        {
            uid
            for a in allocations
            if isinstance(a, dict)
            for uid in departments.get(a.get("department"), {}).get("approvers", [])
        }
    )


def commitments(s, department, exclude=None):
    return sum(
        a["cents"]
        for r in s.all("expense")
        if r["id"] != exclude and r["status"] in ["approved", "paid"]
        for a in r["allocations"]
        if isinstance(a, dict)
        and a.get("department") == department
        and isinstance(a.get("cents"), int)
    )


def expense_action(s, actor, id, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s) and d.get("action") in ["approve", "pay"]:
        return SP.expense_action(s, actor, id, d)
    r = s.get("expense", id)
    action = d["action"]
    if action in ["return", "withdraw", "delete"]:
        from expense_management_web.submission import require_editable

        require_editable(s, r)
    if r["version"] != d.get("version"):
        raise Conflict("Report changed; refresh first")
    if action == "delete":
        owner(s, actor, r)
        if r["status"] not in ["draft", "returned"]:
            fail(409, "Only drafts and returned reports can be deleted")
        import expense_management_web.expense_sources as expense_sources

        for item in r["items"]:
            if item.get("available_id") or item.get("combined_originals"):
                expense_sources.release(s, item, actor)
        r["status"] = "deleted"
    elif action == "submit":
        owner(s, actor, r)
        if r["status"] not in ["draft", "returned"]:
            fail(409, "Report already submitted")
        r["status"] = "submitted"
        r["approvals"] = []
        r["note"] = ""
        from workplace_core import extensions

        if extensions.invoke("staff_workflow", s, default=False):
            s.put(
                "expense_submission",
                {
                    "report": id,
                    "actor": actor,
                    "at": s.state()["clock"],
                    "payload": __import__("copy").deepcopy(r),
                },
                id=id + ":" + str(r["version"]),
            )
        for uid in expense_approvers(s, r.get("allocations", [])):
            notify(s, uid, "Expense approval requested", r["name"], id)
    elif action == "approve":
        if r["status"] != "submitted":
            fail(409, "Report is not pending approval")
        departments = [
            a["department"]
            for a in r["allocations"]
            if isinstance(a, dict)
            and any(
                dep["id"] == a.get("department") and actor in dep["approvers"]
                for dep in s.all("department")
            )
        ]
        require(
            departments and actor != r["owner"],
            "An independent department approver is required",
        )
        if all(dep in r["approvals"] for dep in departments):
            fail(409, "Your cost centers are already approved")
        if any(
            not isinstance(a, dict)
            or not isinstance(a.get("cents"), int)
            or not any(dep["id"] == a.get("department") for dep in s.all("department"))
            for a in r["allocations"]
        ):
            fail(409, "This report cannot be authorized as a monetary commitment")
        r["approvals"] = sorted(set(r["approvals"] + departments))
        if set(r["approvals"]) == {a["department"] for a in r["allocations"]}:
            for a in r["allocations"]:
                dep = s.get("department", a["department"])
                if commitments(s, dep["id"], id) + a["cents"] > dep["budget_cents"]:
                    fail(409, "Insufficient authorized department budget")
            r["status"] = "approved"
    elif action == "return":
        require(
            privileged(s, actor, "finance")
            or actor in expense_approvers(s, r["allocations"])
        )
        if r["status"] not in ["submitted", "approved", "payment_hold"]:
            fail(409, "Report cannot be returned")
        r["status"] = "returned"
        r["approvals"] = []
        r["note"] = clean(d.get("note", ""), 1000)
    elif action == "withdraw":
        owner(s, actor, r)
        if r["status"] != "submitted":
            fail(409, "Only pending reports can be recalled")
        r["status"] = "draft"
        r["approvals"] = []
    elif action == "pay":
        require(privileged(s, actor, "finance"))
        if r["status"] != "approved":
            fail(409, "Only approved reports can be paid")
        for a in r["allocations"]:
            if (
                commitments(s, a["department"], id) + a["cents"]
                > s.get("department", a["department"])["budget_cents"]
            ):
                fail(409, "Budget changed; return for revised authorization")
        r["status"] = "paid"
        r["payment_id"] = __import__("uuid").uuid4().hex
    else:
        fail(422, "Unsupported report action")
    row = s.put("expense", r, version=d["version"])
    notify(
        s, r["owner"], "Expense report " + r["status"], r["name"] + " " + r["note"], id
    )
    s.log(actor, "expense." + action, id)
    return row
