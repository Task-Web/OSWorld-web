"""HTTP gateway composing Roomshare, Wayfinder, Resident Portal and Everyday Bank."""

import base64
import hashlib
import json
import os
import secrets
from pathlib import Path
from urllib.parse import quote
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from . import extensions
from . import logic as L
from .catalog import SITES
from .db import Conflict, Missing, records, runs, transaction

ROOT = Path(__file__).resolve().parents[1]


def make_app(
    default_actor: str = "alex",
    operator: bool = False,
    extension=None,
    run_id: str | None = None,
    host_suffix: str = ".rental.test",
    disabled_sites: tuple[str, ...] = (),
    allowed_sites: tuple[str, ...] | None = None,
    default_site: str | None = None,
):
    current_run = run_id or os.getenv("RENTAL_RUN", "development")
    permitted_sites = set(allowed_sites) if allowed_sites is not None else set(SITES)
    disabled = set(disabled_sites)
    if os.getenv("RENTAL_DISABLED_SITES"):
        disabled.update(
            s.strip()
            for s in os.environ["RENTAL_DISABLED_SITES"].split(",")
            if s.strip()
        )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(Conflict)
    async def conflict(req, e):
        return JSONResponse({"detail": str(e)}, 409)

    @app.exception_handler(Missing)
    async def missing(req, e):
        return JSONResponse({"detail": "Record not found"}, 404)

    @app.exception_handler(KeyError)
    async def field(req, e):
        return JSONResponse({"detail": "Required field missing: " + str(e)}, 422)

    @app.middleware("http")
    async def security(req, call_next):
        token = extensions.bind(extension) if extension is not None else None
        try:
            if operator and not (
                req.method in {"GET", "HEAD"} and req.url.path == "/_osworld/healthz"
            ):
                auth_override = extensions.invoke(
                    "authenticate_operator", req, default=None
                )
                if auth_override is None:
                    key = os.getenv("OPERATOR_KEY", "")
                    supplied = req.headers.get("x-operator-key", "")
                    auth_ok = bool(key) and secrets.compare_digest(supplied, key)
                else:
                    auth_ok = bool(auth_override)
                if not auth_ok:
                    return JSONResponse(
                        {"detail": "Private operator authentication required"}, 401
                    )
            hostname = req.url.hostname or ""
            ext_disabled = extensions.invoke("disabled_sites", current_run, default=())
            blocked = disabled | set(ext_disabled or ())
            if not operator and hostname in {name + host_suffix for name in blocked}:
                return JSONResponse({"detail": "Not found"}, 404)
            if req.method not in ["GET", "HEAD", "OPTIONS"]:
                origin = req.headers.get("origin")
                if origin and origin.rstrip("/") != str(req.base_url).rstrip("/"):
                    return JSONResponse({"detail": "Cross-origin write denied"}, 403)
                if "application/json" not in req.headers.get("content-type", ""):
                    return JSONResponse({"detail": "JSON required"}, 415)
            response = await call_next(req)
            response.headers.update(
                {
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                    "Referrer-Policy": "same-origin",
                    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                }
            )
            return response
        finally:
            if token is not None:
                extensions.reset(token)

    def site(req):
        host = req.url.hostname or ""
        if host.endswith(host_suffix):
            candidate = host.removesuffix(host_suffix)
            if candidate in SITES and candidate in permitted_sites:
                return candidate
            L.fail(404, "Unknown application")
        if default_site and default_site in SITES and default_site in permitted_sites:
            return default_site
        L.fail(404, "Unknown application")

    @app.get("/healthz")
    def health():
        with transaction(current_run) as s:
            return {
                "status": "ok",
                "run": current_run,
                "revision": s.state()["revision"],
                "frozen": bool(s.state()["frozen"]),
            }

    @app.get("/_osworld/healthz")
    def osworld_healthz():
        return {
            "ok": True,
            "site": "rental_suite",
            "ready": True,
            "status": "ok",
            "run": current_run,
        }

    if operator:

        @app.get("/operator/snapshot")
        def snapshot():
            with transaction(current_run) as s:
                return {
                    "schema": 1,
                    "run": s.state(),
                    "records": [
                        dict(x)
                        for x in s.c.execute(
                            select(records).where(records.c.run_id == current_run)
                        ).mappings()
                    ],
                    "audit": s.history(),
                }

        @app.post("/operator/freeze")
        def freeze():
            with transaction(current_run, True) as s:
                s.set_clock(s.state()["clock"])
                s.c.execute(
                    update(runs).where(runs.c.id == current_run).values(frozen=1)
                )
                s.log("operator", "run.frozen", current_run)
                return {"frozen": True}

        @app.get("/operator/readiness")
        def ready():
            with transaction(current_run) as s:
                p = [x for x in s.all("npc_job") if x["status"] == "pending"]
                h = s.all("worker_heartbeat")
                return {
                    "run": current_run,
                    "frozen": bool(s.state()["frozen"]),
                    "pending_npc": len(p),
                    "workers": h,
                    "sites": list(SITES),
                }

        if extension is not None and hasattr(extension, "register"):
            extension.register(app, current_run, default_actor, operator=True)
    else:

        @app.get("/api/clock")
        def clock():
            with transaction(current_run) as s:
                frozen = bool(s.state()["frozen"])
                running = extensions.invoke("clock_running", s, default=not frozen)
                return {
                    "clock": s.state()["clock"],
                    "frozen": frozen,
                    "timezone": "Australia/Sydney",
                    "running": False if frozen else bool(running),
                }

        @app.get("/rental-clock.js")
        def clock_script():
            return FileResponse(
                ROOT / "rental_web_core/web/rental-clock.js",
                media_type="application/javascript",
            )

        @app.get("/api/state")
        def state(req: Request):
            with transaction(current_run) as s:
                return L.public(s, site(req), actor=default_actor)

        @app.post("/api/action/{kind}")
        async def action(kind: str, req: Request):
            current = site(req)
            d = await req.json()
            if not isinstance(d, dict):
                L.fail(422, "Object required")
            key = req.headers.get("idempotency-key", "")
            if not key or len(key) > 128:
                L.fail(422, "A request id is required")
            digest = hashlib.sha256(
                json.dumps([current, kind, d], sort_keys=True).encode()
            ).hexdigest()
            rid = default_actor + ":" + key
            with transaction(current_run, True) as s:
                old = next((x for x in s.all("request") if x["id"] == rid), None)
                if old:
                    if old["digest"] != digest:
                        L.fail(409, "Request id reused with different content")
                    return old["result"]
                result = L.action(s, current, kind, d, actor=default_actor)
                s.put("request", {"digest": digest, "result": result}, id=rid)
                return result

        @app.post("/api/files")
        async def upload(req: Request):
            site(req)
            raw = await req.body()
            if len(raw) > 14_000_000:
                L.fail(413, "File too large")
            d = json.loads(raw)
            try:
                content = base64.b64decode(d["data"], validate=True)
            except Exception:
                L.fail(422, "Invalid file")
            if len(content) > 10_000_000:
                L.fail(413, "File too large")
            key = req.headers.get("idempotency-key", "")
            if len(key) > 128:
                L.fail(422, "Upload request id is too long")
            filename = Path(L.clean(d["name"], 200)).name
            mime = L.clean(d.get("mime", "application/octet-stream"), 200)
            digest = hashlib.sha256(
                json.dumps(
                    [filename, mime, hashlib.sha256(content).hexdigest()]
                ).encode()
            ).hexdigest()
            with transaction(current_run, True) as s:
                old = (
                    next(
                        (
                            r
                            for r in s.all("file_upload_request")
                            if r["id"] == default_actor + ":" + key
                        ),
                        None,
                    )
                    if key
                    else None
                )
                if old:
                    if old["digest"] != digest:
                        L.fail(409, "Upload request id reused with another document")
                    return {
                        k: v
                        for k, v in s.get("file", old["file_id"]).items()
                        if k != "data"
                    }
                f = s.put(
                    "file",
                    {
                        "owner": default_actor,
                        "name": filename,
                        "mime": mime,
                        "size": len(content),
                        "data": base64.b64encode(content).decode(),
                        "sha256": hashlib.sha256(content).hexdigest(),
                        "shared_with": [],
                        "public": False,
                    },
                )
                s.log(default_actor, "file.upload", f["id"])
                if key:
                    s.put(
                        "file_upload_request",
                        {"digest": digest, "file_id": f["id"]},
                        id=default_actor + ":" + key,
                    )
                return {k: v for k, v in f.items() if k != "data"}

        @app.get("/api/files/{id}")
        def download(id: str, req: Request):
            site(req)
            with transaction(current_run) as s:
                f = L.allowed_file(s, default_actor, id)
                return Response(
                    base64.b64decode(f["data"]),
                    media_type=f["mime"],
                    headers={
                        "Content-Disposition": "attachment; filename*=UTF-8''"
                        + quote(f["name"])
                    },
                )

        if extension is not None and hasattr(extension, "register"):
            extension.register(app, current_run, default_actor, operator=False)

        @app.post("/api/login")
        async def login_attempt(req: Request):
            current = site(req)
            body = await req.json()
            if not isinstance(body, dict) or not str(body.get("email", "")).strip():
                L.fail(422, "Enter an email address and password")
            return JSONResponse(
                {
                    "detail": (
                        f"No {SITES[current][0]} member account matches those credentials. "
                        "Use the contact details shown on the listing."
                    )
                },
                401,
            )

        static_mounts = [
            ("/static/roomshare", ROOT / "roomshare_web/web", "static_roomshare"),
            ("/static/journey", ROOT / "wayfinder_web/web", "static_journey"),
            ("/static/tenant", ROOT / "resident_portal_web/web", "static_tenant"),
            ("/static/bank", ROOT / "everyday_bank_web/web", "static_bank"),
            ("/static", ROOT / "rental_web_core/web", "static"),
        ]
        for route_prefix, directory, mount_name in static_mounts:
            if directory.is_dir():
                app.mount(
                    route_prefix, StaticFiles(directory=directory), name=mount_name
                )

        @app.get("/{path:path}")
        def page(path: str, req: Request):
            if path.startswith(("api/", "operator/")):
                L.fail(404, "Not found")
            current = site(req)
            if current == "rooms":
                return FileResponse(ROOT / "roomshare_web/web/index.html")
            if current == "tenancy":
                return FileResponse(ROOT / "resident_portal_web/web/index.html")
            if current == "bank":
                return FileResponse(ROOT / "everyday_bank_web/web/index.html")
            if current == "maps":
                return FileResponse(ROOT / "wayfinder_web/web/index.html")
            return FileResponse(ROOT / "rental_web_core/web/index.html")

    return app
