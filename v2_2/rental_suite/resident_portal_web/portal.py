"""Applicant-owned updates; the portal never grants lessor approval."""

from datetime import date, datetime
from fastapi import HTTPException
from rental_web_core.db import Conflict
from rental_web_core import extensions


def fail(code: int, msg: str):
    raise HTTPException(code, msg)


def clean(x, limit=5000):
    if not isinstance(x, str) or len(x) > limit:
        fail(422, "Invalid text")
    return x.strip()


def when(x):
    try:
        t = datetime.fromisoformat(x)
        if not t.tzinfo:
            raise ValueError()
        return t
    except (ValueError, TypeError):
        fail(422, "Date/time must include a timezone")


def allowed_file(s, actor, file_id):
    r = s.get("file", file_id)
    if (
        actor != r.get("owner")
        and actor not in r.get("shared_with", [])
        and not r.get("public")
    ):
        fail(403, "This file is not shared with you")
    return r


def quotation(s, actor, identifier):
    row = s.get("quote", identifier)
    if row["owner"] != actor or not row.get("released", True):
        fail(403, "This offer is not available to you")
    return row


def visible(s, actor="alex"):
    quotes = [
        r for r in s.all("quote") if r["owner"] == actor and r.get("released", True)
    ]
    identifiers = {r["id"] for r in quotes}
    profiles = [
        r
        for r in s.all("applicant_profile")
        if r["owner"] == actor and r["quote_id"] in identifiers
    ]
    contacts = {q["issuer"] for q in quotes}
    progress = extensions.invoke("application_progress", s, actor, default={}) or {}
    return dict(
        application_progress=progress,
        profiles=profiles,
        portal_contacts=[
            {"id": p["id"], "name": p["name"]}
            for p in s.all("person")
            if p["id"] in contacts
        ],
    )


def action(s, kind, data, actor="alex"):
    extensions.invoke("before_portal_action", s, actor, kind, data)
    quote = quotation(s, actor, data["quote_id"])
    issuer = s.get("person", quote["issuer"])
    key = actor + ":" + quote["id"]
    old = next((r for r in s.all("applicant_profile") if r["id"] == key), None)
    if kind == "portal_update":
        if set(data) - {"quote_id", "version", "phone", "desired_move_in"}:
            fail(
                422,
                "Only your contact number and desired move-in date can be updated here",
            )
        if data.get("version", 0) != (old["version"] if old else 0):
            raise Conflict("Your details changed. Reload before saving.")
        phone = clean(data.get("phone", (old or {}).get("phone", "")), 30)
        desired = clean(
            data.get("desired_move_in", (old or {}).get("desired_move_in", "")), 10
        )
        if desired:
            try:
                target = date.fromisoformat(desired)
            except ValueError:
                fail(422, "Enter a valid move-in date")
            if target < when(s.state()["clock"]).date():
                fail(422, "Choose a future move-in date")
        row = dict(
            old or {},
            owner=actor,
            quote_id=quote["id"],
            phone=phone,
            desired_move_in=desired,
        )
        result = s.put(
            "applicant_profile", row, id=key, version=old["version"] if old else None
        )
        s.log(actor, "portal.details_updated", key)
        return result
    if kind == "portal_document":
        document_type = data.get("document_type", "OTHER")
        if document_type not in [
            "ID",
            "PAYSLIP",
            "BANK_STATEMENT",
            "REFERENCE",
            "OTHER",
        ]:
            fail(422, "Choose an available document type")
        title = clean(data.get("title", ""), 200)
        file = allowed_file(s, actor, data["file_id"])
        if file["owner"] != actor:
            fail(403, "Upload a document you own")
        shared = set(file.get("shared_with", [])) | {issuer["id"]}
        s.put(
            "file",
            dict(file, shared_with=sorted(shared)),
            id=file["id"],
            version=file["version"],
        )
        row = dict(old or {}, owner=actor, quote_id=quote["id"])
        row["documents"] = sorted(set(row.get("documents", [])) | {file["id"]})
        row["document_details"] = dict(
            row.get("document_details", {}),
            **{
                file["id"]: {
                    "type": document_type,
                    "title": title,
                    "status": "submitted",
                }
            },
        )
        result = s.put(
            "applicant_profile", row, id=key, version=old["version"] if old else None
        )
        s.log(
            actor,
            "portal.document_submitted",
            file["id"],
            {"quote_id": quote["id"], "recipient": issuer["id"]},
        )
        return result
    fail(422, "Unknown applicant operation")
