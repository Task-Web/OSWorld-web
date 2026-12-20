"""Host invitations and reception transitions; no visitor can approve their own documents."""

import workplace_core.domain as D
from workplace_core.db import Conflict
import secrets, os

TYPES = {
    "Business meeting": [],
    "Contractor": ["Insurance certificate", "Safety induction"],
}


def delivery(s, r, kind):
    link = (
        os.getenv("GUEST_ORIGIN", "http://127.0.0.1:8818")
        + "/register/"
        + r.get("registration_token", "")
    )
    s.put(
        "delivery",
        {
            "type": kind,
            "to": r["email"],
            "visitor_id": r["id"],
            "status": "delivered_to_simulated_mailbox",
            "body": f"{r['name']}, your visit to Headquarters is {r['status']}. Arrival: {r['arrival']}. Host: {D.user(s,r['host'])['name']}. Register: {link}",
        },
    )


def invite(s, actor, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.visitor(s, actor, d)
    D.when(d["arrival"])
    D.user(s, d.get("host", actor))
    email = D.clean(d["email"], 254)
    if "@" not in email or "." not in email.split("@")[-1]:
        D.fail(422, "Enter a valid email address")
    visitor_type = d.get("visitor_type", "Business meeting")
    if visitor_type not in TYPES:
        D.fail(422, "Select a visitor type")
    docs = d.get("documents", [])
    for aid in docs:
        D.attachment_access(s, actor, aid)
    required = d.get("required_documents", TYPES[visitor_type])
    if not isinstance(required, list) or any(not isinstance(t, str) for t in required):
        D.fail(422, "Invalid document requirements")
    r = s.put(
        "visitor",
        {
            "registration_token": secrets.token_urlsafe(32),
            "owner": actor,
            "host": d.get("host", actor),
            "name": D.clean(d["name"], 200),
            "email": email,
            "company": d.get("company", ""),
            "arrival": d["arrival"],
            "purpose": d.get("purpose", "Business meeting"),
            "visitor_type": visitor_type,
            "private_note": str(d.get("private_note", ""))[:2000],
            "documents": docs,
            "required_documents": sorted(set([*TYPES[visitor_type], *required])),
            "document_reviews": {},
            "status": "invited",
            "send_email": bool(d.get("send_email", True)),
        },
    )
    if r["send_email"]:
        delivery(s, r, "visitor_invitation")
    D.notify(s, r["host"], "Visitor invited", r["name"], r["id"])
    s.log(actor, "visitor.invited", r["id"])
    return r


def action(s, actor, id, d):
    import workplace_core.submission_policy as SP

    if SP.enabled(s):
        return SP.visitor(s, actor, d, s.get("visitor", id))
    r = s.get("visitor", id)
    kind = d["action"]
    if d.get("version") != r["version"]:
        raise Conflict("Visitor record changed; refresh before saving")
    if kind == "edit":
        D.require(
            actor in [r["owner"], r["host"]] or D.privileged(s, actor, "reception")
        )
        if r["status"] not in ["invited", "preregistered"]:
            D.fail(409, "Only upcoming visits can be changed")
        D.when(d.get("arrival", r["arrival"]))
        D.user(s, d.get("host", r["host"]))
        r.update(
            arrival=d.get("arrival", r["arrival"]),
            host=d.get("host", r["host"]),
            company=d.get("company", r["company"]),
            private_note=str(d.get("private_note", r.get("private_note", "")))[:2000],
        )
    elif kind == "cancel":
        D.require(
            actor in [r["owner"], r["host"]] or D.privileged(s, actor, "reception")
        )
        if r["status"] not in ["invited", "preregistered"]:
            D.fail(409, "Only upcoming visits can be cancelled")
        r["status"] = "cancelled"
    elif kind == "attach_document":
        D.require(
            actor in [r["owner"], r["host"]] or D.privileged(s, actor, "reception")
        )
        if r["status"] not in ["invited", "preregistered"]:
            D.fail(409, "Document upload is closed for this visit")
        aid = d["file"]
        D.attachment_access(s, actor, aid)
        doctype = D.clean(d["document_type"], 200)
        if doctype not in r["required_documents"]:
            D.fail(422, "Unknown required document type")
        r.setdefault("document_reviews", {})[doctype] = {
            "file": aid,
            "status": "pending",
            "uploaded_by": actor,
            "uploaded_at": s.state()["clock"],
        }
        r["documents"] = list(set(r["documents"] + [aid]))
        r["status"] = "invited"
        r["registration_complete"] = False
    elif kind == "review_document":
        D.require(D.privileged(s, actor, "reception"))
        if r["status"] not in ["invited", "preregistered"]:
            D.fail(409, "Only upcoming visits can be reviewed")
        doctype = d["document_type"]
        review = r.get("document_reviews", {}).get(doctype)
        if not review:
            D.fail(422, "Upload this document first")
        decision = d.get("decision")
        if decision not in ["approved", "rejected"]:
            D.fail(422, "Invalid document decision")
        note = (
            D.clean(d.get("note", ""), 1000)
            if decision == "rejected"
            else str(d.get("note", ""))[:1000]
        )
        review.update(
            status=decision, reviewer=actor, reviewed_at=s.state()["clock"], note=note
        )
        if decision == "rejected":
            r["registration_complete"] = False
        r["status"] = (
            "preregistered"
            if all(
                r["document_reviews"].get(t, {}).get("status") == "approved"
                for t in r["required_documents"]
            )
            else "invited"
        )
    elif kind == "verify_documents":
        D.fail(422, "Review each required document separately")
    elif kind == "check_in":
        D.require(D.privileged(s, actor, "reception"))
        if r["status"] not in ["invited", "preregistered"]:
            D.fail(409, "Visitor cannot check in from this state")
        if any(
            r.get("document_reviews", {}).get(t, {}).get("status") != "approved"
            for t in r["required_documents"]
        ):
            D.fail(409, "Required visitor documents have not been approved")
        if D.when(r["arrival"]).date() != D.when(s.state()["clock"]).date():
            D.fail(409, "Expected arrival date does not match current date")
        r.update(status="checked_in", check_in=s.state()["clock"])
    elif kind == "check_out":
        D.require(D.privileged(s, actor, "reception"))
        if r["status"] != "checked_in":
            D.fail(409, "Visitor is not checked in")
        r.update(status="checked_out", check_out=s.state()["clock"])
    else:
        D.fail(422, "Invalid visitor action")
    r = s.put("visitor", r, version=d["version"])
    if kind in ["edit", "cancel"] and r.get("send_email", True):
        delivery(s, r, "visitor_" + kind)
    D.notify(s, r["host"], "Visitor " + kind.replace("_", " "), r["name"], id)
    s.log(actor, "visitor." + kind, id)
    return r
