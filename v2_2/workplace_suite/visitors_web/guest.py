"""Invitation-capability guest portal, separate from every employee listener."""

import os, secrets, base64, hashlib
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from workplace_core.db import transaction, Conflict
import workplace_core.domain as D
import workplace_core.submission_policy as SP

RUN = os.getenv("WORKPLACE_RUN", "development")
ROOT = Path(__file__).resolve().parent
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def invitation(s, token):
    for r in s.all("visitor"):
        if r.get("registration_token") and secrets.compare_digest(
            r["registration_token"], token
        ):
            if r["status"] in ["cancelled", "checked_in", "checked_out"]:
                D.fail(410, "This invitation is no longer available for registration")
            return r
    D.fail(404, "Invitation not found")


def projection(s, r):
    branding = next(iter(s.all("workplace_branding")), {})
    return {
        "name": r["name"],
        "email": r["email"],
        "company": r["company"],
        "arrival": r["arrival"],
        "host": D.user(s, r["host"])["name"],
        "visitor_type": r.get("visitor_type", "Business meeting"),
        "organization": branding.get("organization", "Northstar"),
        "location": branding.get("reception", "Headquarters"),
        "required_documents": r["required_documents"],
        "documents": {
            k: {
                "status": v["status"],
                "filename": s.get("file", v["file"])["name"],
                "note": v.get("note", ""),
            }
            for k, v in r.get("document_reviews", {}).items()
        },
        "direct_entry": SP.enabled(s),
        "registered": r.get("registration_complete", False),
        "version": r["version"],
    }


@app.exception_handler(Conflict)
async def conflict(req, e):
    return JSONResponse({"detail": str(e)}, 409)


@app.exception_handler(KeyError)
async def missing(req, e):
    return JSONResponse({"detail": "Required field missing"}, 422)


@app.middleware("http")
async def headers(req, call_next):
    from urllib.parse import urlparse

    if req.method == "POST":
        if "application/json" not in req.headers.get("content-type", ""):
            return JSONResponse({"detail": "JSON required"}, 415)
        if req.headers.get("origin") and urlparse(
            req.headers["origin"]
        ).netloc != req.headers.get("host"):
            return JSONResponse({"detail": "Cross-origin request denied"}, 403)
    response = await call_next(req)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'"
    )
    return response


@app.get("/healthz")
def health():
    with transaction(RUN) as s:
        return {"status": "ok", "portal": "guest"}


@app.get("/api/registration/{token}")
def read(token: str):
    with transaction(RUN) as s:
        return projection(s, invitation(s, token))


@app.post("/api/registration/{token}/file")
async def upload(token: str, req: Request):
    raw = await req.body()
    if len(raw) > 15_000_000:
        D.fail(413, "File exceeds 10 MB")
    d = await req.json()
    try:
        content = base64.b64decode(d["base64"], validate=True)
    except Exception:
        D.fail(422, "Invalid file")
    if len(content) > 10_000_000:
        D.fail(413, "File exceeds 10 MB")
    with transaction(RUN, True) as s:
        r = invitation(s, token)
        if r["version"] != d.get("version"):
            D.fail(409, "Registration changed; reload and try again")
        typ = d["document_type"]
        if not SP.enabled(s) and typ not in r["required_documents"]:
            D.fail(422, "Unknown document requirement")
        f = s.put(
            "file",
            {
                "owner": "visitor:" + r["id"],
                "name": Path(D.clean(d["name"], 200)).name,
                "mime": d.get("mime", "application/octet-stream"),
                "size": len(content),
                "base64": base64.b64encode(content).decode(),
                "sha256": hashlib.sha256(content).hexdigest(),
            },
        )
        r.setdefault("document_reviews", {})[typ] = {
            "file": f["id"],
            "status": "pending",
            "uploaded_by": "visitor",
            "uploaded_at": s.state()["clock"],
        }
        r["documents"] = list(set(r["documents"] + [f["id"]]))
        r.update(status="invited", registration_complete=False)
        r = s.put("visitor", r, version=d["version"])
        s.log(
            "visitor:" + r["id"],
            "visitor.document_uploaded",
            r["id"],
            {"document_type": typ},
        )
        return projection(s, r)


@app.post("/api/registration/{token}")
async def register(token: str, req: Request):
    d = await req.json()
    with transaction(RUN, True) as s:
        r = invitation(s, token)
        if r["version"] != d.get("version"):
            D.fail(409, "Registration changed; reload and try again")
        if not SP.enabled(s) and any(
            t not in r.get("document_reviews", {})
            or r["document_reviews"][t]["status"] == "rejected"
            for t in r["required_documents"]
        ):
            D.fail(422, "Upload all required documents and replace rejected files")
        r.update(
            name=d.get("name", "") if SP.enabled(s) else D.clean(d["name"], 200),
            company=(
                d.get("company", "") if SP.enabled(s) else D.clean(d["company"], 200)
            ),
            registration_complete=True,
            registered_at=s.state()["clock"],
        )
        if not r["required_documents"] or all(
            r["document_reviews"].get(t, {}).get("status") == "approved"
            for t in r["required_documents"]
        ):
            r["status"] = "preregistered"
        r = s.put("visitor", r, version=d["version"])
        D.notify(s, r["host"], "Visitor registration completed", r["name"], r["id"])
        s.log("visitor:" + r["id"], "visitor.registered", r["id"])
        return projection(s, r)


@app.get("/static/{path:path}")
def static(path: str):
    from workplace_core.assets import asset

    return FileResponse(asset(path))


@app.get("/register/{token}")
def shell(token: str):
    return FileResponse(ROOT / "web/guest.html")
