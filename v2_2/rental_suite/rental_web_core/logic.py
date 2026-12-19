"""Authoritative product transitions. Public request bodies cannot become world facts."""

from datetime import datetime
import decimal
from fastapi import HTTPException
from . import extensions
from .catalog import FORM_FIELDS, SITES


def fail(code, msg):
    raise HTTPException(code, msg)


def clean(x, limit=5000):
    if not isinstance(x, str) or len(x) > limit:
        fail(422, "Invalid text")
    return x.strip()


def cents(x):
    try:
        v = decimal.Decimal(str(x))
        if not v.is_finite() or v < 0 or v.quantize(decimal.Decimal(".01")) != v:
            raise ValueError()
        return int(v * 100)
    except Exception:
        fail(422, "Enter a nonnegative amount with at most two decimal places")


def when(x):
    try:
        t = datetime.fromisoformat(x)
        if not t.tzinfo:
            raise ValueError()
        return t
    except (ValueError, TypeError):
        fail(422, "Date/time must include a timezone")


def notify(s, subject, body, source="system", object_id=None, actor="alex"):
    row = s.put(
        "mail",
        {
            "sender": source,
            "recipients": [actor],
            "subject": subject,
            "body": body,
            "attachments": [],
            "thread": object_id or subject,
            "read": False,
            "sent_at": s.state()["clock"],
            "sequence": s.state()["revision"],
        },
    )
    s.log(source, "mail.received", row["id"])
    return row


def allowed_file(s, actor, file_id):
    r = s.get("file", file_id)
    if (
        actor != r.get("owner")
        and actor not in r.get("shared_with", [])
        and not r.get("public")
    ):
        fail(403, "This file is not shared with you")
    return r


def public(s, site, actor="alex"):
    family = SITES[site][1]
    files = [
        {k: v for k, v in f.items() if k not in ["data", "sha256"]}
        for f in s.all("file")
        if f.get("public")
        or f.get("owner") == actor
        or actor in f.get("shared_with", [])
    ]
    visible_contacts = {a["contact"] for a in s.all("ad") if a["site"] == site}
    for channel in ["mail", "chat"]:
        for m in s.all(channel):
            if m["sender"] == actor or actor in m["recipients"]:
                visible_contacts.update([m["sender"], *m["recipients"]])
    persons = [
        {
            "id": r["id"],
            "name": r["name"],
            "email": r["email"],
            "roles": (
                ["Property contact"] if r.get("formal_role") else r.get("roles", [])
            ),
        }
        for r in s.all("person")
        if r["id"] == actor
        or r["id"] in visible_contacts
        or r["id"] in {x["sender"] for x in s.all("mail") if actor in x["recipients"]}
        or r.get("discoverable", False)
    ]
    out = {
        "site": site,
        "title": SITES[site][0],
        "family": family,
        "description": SITES[site][2],
        "clock": s.state()["clock"],
        "revision": s.state()["revision"],
        "frozen": bool(s.state()["frozen"]),
        "people": persons,
        "files": files,
        "forms": FORM_FIELDS,
        "identity": actor,
    }
    if family == "housing":
        from roomshare_web.listings import visible_ads

        out["ads"] = visible_ads(s, site)
    if family in ["mail", "chat"]:
        out["messages"] = [
            r
            for r in s.all("mail" if family == "mail" else "chat")
            if actor == r["sender"] or actor in r["recipients"]
        ]
        out["pending_replies"] = len(
            [
                r
                for r in s.all("npc_job")
                if r["peer"] == actor and r["status"] not in ["delivered", "cancelled"]
            ]
        )
        out["calendar"] = [r for r in s.all("appointment") if r["owner"] == actor]
    if family == "maps":
        from wayfinder_web.store import locations

        out["journey_locations"] = locations(s)
        out["stops"] = [
            {k: r[k] for k in ["address", "destination", "depart_at", "source"]}
            for r in s.all("route_data")
        ]
        out["routes"] = [
            {k: v for k, v in r.items() if k != "id"}
            for r in s.all("route_result")
            if r["owner"] == actor
        ]
    if family in ["tenancy", "bond", "services", "broadband", "mobile", "energy"]:
        out["quotes"] = [
            r for r in s.all("quote") if r["owner"] == actor and r.get("released", True)
        ]
        out["records"] = [
            r for r in s.all("record") if r["owner"] == actor and r["family"] == family
        ]
        out["appointments"] = [
            r
            for r in s.all("appointment")
            if r["owner"] == actor and r.get("family") == family
        ]
        out["availability"] = [
            r
            for r in s.all("availability_result")
            if r["owner"] == actor and r["site"] == site
        ]
        out["products"] = [
            r
            for r in s.all("product")
            if r["kind"]
            in {
                "services": ["moving", "cleaning"],
                "broadband": ["broadband"],
                "mobile": ["mobile"],
                "energy": ["energy"],
            }.get(family, [])
        ]
    if family == "bank":
        from everyday_bank_web.banking import projection as bank_projection

        out.update(bank_projection(s, actor))
    if family == "tenancy":
        from resident_portal_web.portal import visible

        out.update(visible(s, actor))
    out["approvals"] = [
        r
        for r in s.all("approval")
        if r["owner"] == actor and r.get("status") == "approved"
    ]
    extra = extensions.invoke("projection", s, site, actor, out, default=None)
    if isinstance(extra, dict):
        out.update(extra)
    return out


def action(s, site, kind, d, actor="alex"):
    family = SITES[site][1]
    extensions.invoke("before_action", s, site, actor, kind, d)
    delegated = extensions.invoke(
        "action", s, site, actor, kind, d, default=NotImplemented
    )
    if delegated is not NotImplemented:
        return delegated
    if kind == "pilot_transfer":
        if family != "bank":
            fail(403, "Payment is only available in the bank")
        from everyday_bank_web.banking import pay_anyone

        return pay_anyone(s, d, actor)
    if kind == "journey":
        if family != "maps":
            fail(403, "Journey search is only available in the trip planner")
        from wayfinder_web.store import search

        return search(s, d, actor)
    if kind.startswith("portal_"):
        if family != "tenancy":
            fail(403, "Applicant operation is only available in the tenant portal")
        from resident_portal_web.portal import action as portal_action

        return portal_action(s, kind, d, actor)
    permitted = {
        "send": ["mail", "chat"],
        "calendar": ["mail"],
        "appointment": ["housing", "services", "broadband"],
        "application": ["tenancy"],
        "accept": ["tenancy", "bond", "services", "broadband", "mobile", "energy"],
        "record": ["bond", "services", "broadband", "mobile", "energy"],
        "reschedule": ["mail", "tenancy", "services", "broadband"],
        "cancel": ["mail", "tenancy", "services", "broadband", "energy"],
        "lookup": ["broadband", "energy"],
        "route": ["maps"],
        "transfer": ["bank"],
        "request_approval": ["mail", "chat", "tenancy", "bank"],
        "mark_read": ["mail"],
        "share_file": ["mail", "chat"],
    }
    if family not in permitted.get(kind, []):
        fail(403, "This operation is not available in this application")
    if kind == "send":
        recipients = d.get("recipients", [])
        if not isinstance(recipients, list) or not recipients:
            fail(422, "Select recipients")
        for p in recipients:
            s.get("person", p)
        attachments = d.get("attachments", [])
        for f in attachments:
            allowed_file(s, actor, f)
        body = clean(d.get("body", ""))
        subject = clean(d.get("subject", ""), 200)
        if not body:
            fail(422, "Message is empty")
        channel = "mail" if family == "mail" else "chat"
        row = s.put(
            channel,
            {
                "sender": actor,
                "recipients": recipients,
                "body": body,
                "subject": subject,
                "thread": d.get("thread", ""),
                "context_ad": d.get("context_ad"),
                "attachments": attachments,
                "sent_at": s.state()["clock"],
                "sequence": s.state()["revision"],
            },
        )
        if not row["thread"]:
            row = s.put(channel, dict(row, thread=row["id"]), id=row["id"])
        for who in recipients:
            if who != actor:
                s.put(
                    "npc_job",
                    {
                        "actor": who,
                        "peer": actor,
                        "channel": channel,
                        "source": row["id"],
                        "thread": row["thread"],
                        "context_ad": row.get("context_ad"),
                        "status": "pending",
                        "created": s.state()["clock"],
                        "input_version": row["version"],
                        "sequence": s.state()["revision"],
                    },
                )
        s.log(actor, "message.sent", row["id"])
        return row
    if kind == "mark_read":
        r = s.get("mail", d["id"])
        if actor not in r["recipients"]:
            fail(403, "Not your message")
        return s.put("mail", dict(r, read=True), id=r["id"], version=d["version"])
    if kind == "share_file":
        f = allowed_file(s, actor, d["id"])
        if f["owner"] != actor:
            fail(403, "Only the file owner can change sharing")
        for pid in d["recipients"]:
            s.get("person", pid)
        return s.put(
            "file",
            dict(f, shared_with=list(set(f.get("shared_with", []) + d["recipients"]))),
            id=f["id"],
            version=d["version"],
        )
    if kind in ["appointment", "calendar"]:
        start, end = when(d.get("start")), when(d.get("end"))
        if start >= end or start < when(s.state()["clock"]):
            fail(422, "Choose a future interval")
        resource = d.get("resource") or d.get("address") or d.get("unit") or "personal"
        for r in s.all("appointment"):
            if (
                r["status"] in ["requested", "confirmed"]
                and r["resource"] == resource
                and start < when(r["end"])
                and when(r["start"]) < end
            ):
                fail(409, "This resource is already reserved")
        row = s.put(
            "appointment",
            {
                "owner": actor,
                "family": family,
                "site": site,
                "resource": resource,
                "kind": d.get(
                    "kind", "calendar" if kind == "calendar" else "inspection"
                ),
                "title": clean(d.get("title", d.get("kind", "Appointment")), 200),
                "start": d["start"],
                "end": d["end"],
                "location": clean(d.get("location", d.get("address", "")), 300),
                "status": "confirmed" if kind == "calendar" else "requested",
                "note": clean(d.get("note", "")),
            },
        )
        s.log(actor, "appointment.created", row["id"])
        notify(
            s,
            "Appointment " + row["status"],
            row["title"] + " " + row["start"],
            object_id=row["id"],
            actor=actor,
        )
        return row
    if kind == "application":
        q = s.get("quote", d["quote_id"])
        if q["owner"] != actor or q["unit"] != d["unit"] or q["status"] != "offered":
            fail(409, "Select a valid quotation for this unit")
        if when(q["valid_until"]) < when(s.state()["clock"]):
            fail(409, "Quotation expired")
        if int(d["term_weeks"]) != q["term_weeks"]:
            fail(409, "Quotation does not apply to this lease term")
        row = s.put(
            "record",
            {
                "owner": actor,
                "family": "tenancy",
                "kind": "application",
                "unit": q["unit"],
                "quote_id": q["id"],
                "quote_version": q["version"],
                "start": d["start"],
                "term_weeks": q["term_weeks"],
                "status": "submitted",
            },
        )
        s.log(actor, "application.submitted", row["id"])
        notify(
            s,
            "Application submitted",
            "Your application is awaiting the authorized lessor.",
            object_id=row["id"],
            actor=actor,
        )
        return row
    if kind == "request_approval":
        amount = cents(d.get("amount", 0))
        row = s.put(
            "approval",
            {
                "owner": actor,
                "purpose": clean(d["purpose"], 200),
                "amount_cents": amount,
                "object_id": d.get("object_id"),
                "payee": clean(d.get("payee", ""), 200),
                "note": clean(d.get("note", "")),
                "status": "requested",
            },
        )
        s.log(actor, "approval.requested", row["id"])
        return row
    if kind == "record":
        permitted_kind = {
            "bond": ["lodge", "change_share"],
            "services": ["moving", "cleaning"],
            "broadband": ["open", "takeover", "close"],
            "mobile": ["add_on", "activate"],
            "energy": ["open", "takeover", "close"],
        }
        k = d.get("action") or d.get("kind")
        if k not in permitted_kind.get(family, []):
            fail(422, "Choose a valid service action")
        extra = {}
        if family == "bond":
            agreement = s.get("record", d["agreement_id"])
            if (
                agreement["owner"] != actor
                or agreement["family"] != "tenancy"
                or agreement["status"] not in ["accepted", "completed"]
            ):
                fail(409, "A valid tenancy agreement is required")
            extra = {
                "agreement_id": agreement["id"],
                "requested_amount_cents": cents(d.get("amount", 0)),
            }
        if family == "services":
            extra = {
                "address_from": clean(d.get("address_from", ""), 300),
                "address_to": clean(d.get("address_to", ""), 300),
                "end": d.get("end"),
                "quote_id": d.get("quote_id"),
            }
        row = s.put(
            "record",
            {
                "owner": actor,
                "family": family,
                "site": site,
                "kind": k,
                "address": clean(d.get("address", ""), 300),
                "start": d.get("start"),
                "plan": d.get("plan"),
                "note": clean(d.get("note", "")),
                "status": "requested",
                **extra,
            },
        )
        s.log(actor, "service.requested", row["id"])
        notify(
            s,
            "Request received",
            k + " is awaiting processing.",
            object_id=row["id"],
            actor=actor,
        )
        return row
    if kind == "accept":
        r = s.get("record", d["id"])
        if r["owner"] != actor or r["family"] != family:
            fail(403, "Not your record")
        if r["status"] not in ["offered", "approved"]:
            fail(409, "An authorized offer is required")
        a = s.get("approval", d["approval_id"])
        if (
            a["status"] != "approved"
            or a["object_id"] != r["id"]
            or a["owner"] != actor
        ):
            fail(403, "User approval for this version is required")
        if a.get("object_version") != r["version"]:
            fail(409, "The approved proposal changed")
        row = s.put(
            "record", dict(r, status="accepted"), id=r["id"], version=d["version"]
        )
        s.log(actor, "offer.accepted", row["id"])
        return row
    if kind == "reschedule":
        old = s.get("appointment", d["id"])
        if old["owner"] != actor or old["status"] not in ["requested", "confirmed"]:
            fail(409, "Appointment cannot be changed")
        if old["version"] != d["version"]:
            from .db import Conflict

            raise Conflict("Appointment changed. Refresh before editing.")
        start, end = when(d["start"]), when(d["end"])
        if start >= end or start < when(s.state()["clock"]):
            fail(422, "Choose a future interval")
        for r in s.all("appointment"):
            if (
                r["id"] != old["id"]
                and r["status"] in ["requested", "confirmed"]
                and r["resource"] == old["resource"]
                and start < when(r["end"])
                and when(r["start"]) < end
            ):
                fail(409, "This resource is already reserved")
        row = s.put(
            "appointment",
            dict(
                old,
                start=d["start"],
                end=d["end"],
                status="confirmed" if old["kind"] == "calendar" else "requested",
            ),
            id=old["id"],
            version=old["version"],
        )
        s.log(actor, "appointment.rescheduled", row["id"])
        notify(
            s,
            "Appointment changed",
            row["title"] + " " + row["start"],
            object_id=row["id"],
            actor=actor,
        )
        return row
    if kind == "cancel":
        k = d.get("object_kind", "appointment")
        if k not in ["appointment", "record"]:
            fail(422, "Unsupported cancellation")
        r = s.get(k, d["id"])
        if r["owner"] != actor:
            fail(403, "Not your record")
        if r["status"] in ["completed", "cancelled"]:
            fail(409, "Cannot cancel this record")
        row = s.put(k, dict(r, status="cancelled"), id=r["id"], version=d["version"])
        s.log(actor, k + ".cancelled", r["id"])
        notify(
            s,
            "Cancelled",
            r.get("title", r["id"]),
            object_id=r["id"],
            actor=actor,
        )
        return row
    if kind == "transfer":
        value = cents(d["amount"])
        if value <= 0:
            fail(422, "Transfer amount must be positive")
        a = s.get("approval", d["approval_id"])
        if (
            a["owner"] != actor
            or a["status"] != "approved"
            or a["purpose"] != d["purpose"]
            or a.get("payee") != d["payee"]
            or a["amount_cents"] != value
            or a.get("consumed")
        ):
            fail(403, "An unused user approval for this purpose and amount is required")
        account = s.get("account", "everyday")
        if value > account["balance_cents"]:
            fail(409, "Insufficient available funds")
        row = s.put(
            "payment",
            {
                "owner": actor,
                "payee": clean(d["payee"], 200),
                "amount_cents": value,
                "purpose": clean(d["purpose"], 200),
                "approval_id": a["id"],
                "status": "pending",
                "submitted_at": s.state()["clock"],
            },
        )
        s.put(
            "account",
            dict(account, balance_cents=account["balance_cents"] - value),
            id=account["id"],
            version=account["version"],
        )
        s.put(
            "approval",
            dict(a, consumed=True),
            id=a["id"],
            version=a["version"],
        )
        s.log(actor, "payment.submitted", row["id"])
        return row
    if kind == "lookup":
        address = clean(d.get("address", ""), 300)
        if not address:
            fail(422, "Enter a service address")
        matches = [
            r
            for r in s.all("availability_data")
            if r["site"] == site and r["address"] == address
        ]
        if not matches:
            fail(
                404,
                "Address is not in this provider coverage; contact the provider to verify",
            )
        row = s.put("availability_result", dict(matches[0], owner=actor), id=None)
        s.log(actor, "address.checked", row["id"])
        return row
    if kind == "route":
        matches = [
            r
            for r in s.all("route_data")
            if r["address"] == d.get("address")
            and r["destination"] == d.get("destination")
            and r["depart_at"] == d.get("depart_at")
        ]
        if not matches:
            fail(
                404,
                "No timetable result for this address and departure; check the available date and time",
            )
        row = s.put("route_result", dict(matches[0], owner=actor), id=None)
        s.log(actor, "route.queried", row["id"])
        return row
    fail(404, "Unknown operation")
