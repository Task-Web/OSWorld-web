from activity_console_web.project import principal
import workplace_core.submission_policy as SP
import os, json, base64, hashlib, secrets
from pathlib import Path
from urllib.parse import urlparse, quote
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from workplace_core.db import transaction, Conflict, Missing, runs
import workplace_core.domain as D

ROOT = Path(__file__).resolve().parents[1]
RUN = os.getenv("WORKPLACE_RUN", "development")
KEY = os.getenv("OPERATOR_KEY", "")


def attachment_response(file, name, force_download=False):
    """Open PDFs in the browser viewer; explicit downloads retain original bytes."""
    pdf = name.lower().endswith(".pdf") or file.get("mime") == "application/pdf"
    inline = pdf and not force_download
    return Response(
        base64.b64decode(file["base64"]),
        media_type="application/pdf" if inline else "application/octet-stream",
        headers={
            "Content-Disposition": ("inline" if inline else "attachment")
            + "; filename*=UTF-8''"
            + quote(name),
            "X-Content-Type-Options": "nosniff",
        },
    )


def view(s, actor):
    from workplace_core.db import ReadCache

    s = ReadCache(s)
    import spaces_web.information as I
    import onedrive_web.drive as drive
    import teams_workplace_web.chat_settings as chat_settings
    import workplace_core.apps as apps
    import spaces_web.coordination as coordination
    import activity_console_web.project as scenario
    import activity_console_web.programme as programme

    me = D.user(s, actor)
    roles = me["roles"]
    mails = [r for r in s.all("mail") if actor in r["folders"]]
    for m in mails:
        if m["sender"] != actor:
            m.pop("bcc", None)
            m["folders"] = {actor: m["folders"][actor]}
            m["read_by"] = [u for u in m["read_by"] if u == actor]
            m["flags"] = [u for u in m["flags"] if u == actor]
    calendars = [
        r
        for r in s.all("calendar")
        if r["owner"] == actor
        or (actor in r["invitees"] and r["status"] != "tentative")
    ]
    channels = [r for r in s.all("channel") if actor in r["members"]]
    ids = {r["id"] for r in channels}
    active_share_ids = {
        r["id"]
        for r in s.all("screen_share")
        if r["channel"] in ids and r["status"] == "active"
    }
    expenses = [
        r
        for r in s.all("expense")
        if (
            r.get("project_id")
            and actor in [principal(s, "primary"), principal(s, "secondary")]
        )
        or r["owner"] == actor
        or (
            r["status"] not in ["draft", "returned", "deleted"]
            and (
                "finance" in roles or actor in D.expense_approvers(s, r["allocations"])
            )
        )
    ]
    for report in expenses:
        from expense_management_web.submission import final_stage, locked

        report["final_submission"] = final_stage(s, report)
        report["submission_locked"] = locked(s, report)
        for index, item in enumerate(report["items"]):
            item.setdefault("id", report["id"] + "-entry-" + str(index))
    bookings = s.all("booking")
    # Occupancy/contact are public inside the company; attendee lists are private.
    for r in bookings:
        if r["owner"] != actor and "facilities" not in roles:
            r["invitees"] = []
    visible_files = []
    for f in s.all("file"):
        try:
            D.attachment_access(s, actor, f["id"])
        except HTTPException:
            continue
        visible_files.append(
            {k: f[k] for k in ["id", "name", "size", "mime"] if k in f}
        )
    result = {
        **programme.projection(s, actor),
        "project": scenario.project_view(s, actor),
        "project_ledger": (
            s.all("project_ledger")
            if actor in [principal(s, "primary"), principal(s, "secondary"), "finance"]
            else []
        ),
        "change_requests": coordination.visible(s, actor),
        "resources": s.all("resource"),
        "resource_assignments": s.all("resource_assignment"),
        "app_catalog": apps.CATALOG,
        "app_installs": [
            r for r in s.all("app_install") if r["owner"] == actor and r["installed"]
        ],
        "drive_preferences": [
            r for r in s.all("drive_preference") if r["owner"] == actor
        ],
        "chat_settings": chat_settings.settings(s, actor),
        "chat_sections": [
            r
            for r in s.all("chat_section")
            if r["owner"] == actor and not r.get("deleted")
        ],
        "drive": drive.visible(s, actor),
        "call_favorites": [
            r for r in s.all("call_favorite") if r["owner"] == actor and r["favorite"]
        ],
        "calls": [
            r
            for r in s.all("call")
            if actor in [r["caller"], r["callee"]]
            and not any(
                h["owner"] == actor and h["call"] == r["id"]
                for h in s.all("call_hidden")
            )
        ],
        "call_signals": [
            r
            for r in s.all("call_signal")
            if r["recipient"] == actor
            and s.get("call", r["call"])["status"] == "accepted"
        ],
        "available_expenses": [
            r
            for r in s.all("available_expense")
            if r["owner"] == actor and not r["report"]
        ],
        "teams": [t for t in s.all("team") if actor in t["members"]],
        "chat_preferences": [
            r for r in s.all("chat_preference") if r["owner"] == actor
        ],
        "chat_drafts": [r for r in s.all("chat_draft") if r["owner"] == actor],
        "screen_shares": [r for r in s.all("screen_share") if r["channel"] in ids],
        "share_peers": [
            r
            for r in s.all("share_peer")
            if r["session"] in active_share_ids
            and r["status"] == "joined"
            and (r["presenter"] == actor or r["viewer"] == actor)
        ],
        "share_signals": [
            r
            for r in s.all("share_signal")
            if r["recipient"] == actor and r["session"] in active_share_ids
        ],
        "files": visible_files,
        "me": me,
        "clock": s.state()["clock"],
        "revision": s.state()["revision"],
        "frozen": bool(s.state()["frozen"]),
        "users": [
            {
                "id": u["id"],
                "name": u["name"],
                "email": u["email"],
                "department": u["department"],
            }
            for u in s.all("user")
            if u["id"] != "system"
        ],
        "departments": [
            {
                "id": d["id"],
                "name": d["name"],
                "approvers": ([actor] if actor in d.get("approvers", []) else []),
            }
            for d in s.all("department")
        ],
        "mail": mails,
        "calendar": calendars,
        "channels": channels,
        "messages": [r for r in s.all("chat_message") if r["channel"] in ids],
        "channel_reads": [
            r
            for r in s.all("channel_read")
            if r["channel"] in ids
            and (
                r["user"] == actor
                or (
                    chat_settings.settings(s, actor)["read_receipts"]
                    and chat_settings.settings(s, r["user"])["read_receipts"]
                )
            )
        ],
        "rooms": s.all("room"),
        "bookings": bookings,
        "services": [
            r for r in s.all("service") if r["owner"] == actor or "facilities" in roles
        ],
        "guest_origin": os.getenv("GUEST_ORIGIN", "http://127.0.0.1:8818"),
        "visitors": [
            r
            for r in s.all("visitor")
            if r["owner"] == actor or r["host"] == actor or "reception" in roles
        ],
        "expenses": expenses,
        "notifications": [
            r
            for r in s.all("notification")
            if r["recipient"] == actor
            and (r.get("source") != "chat" or r.get("channel") in ids)
        ],
    }

    from workplace_core import extensions
    import workplace_core.submission_policy as SP

    result.update(extensions.invoke("projection", s, actor, default={}))
    result["workplace_principals"] = (scenario.current(s) or {}).get("principals", {})
    result["office_enabled"] = bool(os.getenv("ONLYOFFICE_JWT_SECRET"))
    result["direct_entry"] = SP.enabled(s)
    result["users"].sort(key=lambda u: (u["name"].casefold(), u["email"]))
    result.update(I.projection(s, actor))
    return extensions.invoke("public_state", s, actor, result, default=result)


def mutate(s, actor, kind, d):
    from copy import deepcopy
    from workplace_core import extensions

    d = deepcopy(d)
    extensions.invoke("before_action", s, actor, kind, d)
    result = extensions.invoke("action", s, actor, kind, d, default=NotImplemented)
    if result is not NotImplemented:
        return result

    if kind.startswith("booking_changes/"):
        import spaces_web.booking_changes as B

        return B.action(s, actor, kind.split("/", 1)[1], d)
    if kind.startswith("facilities/"):
        import spaces_web.information as information

        return information.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("coordination/"):
        import spaces_web.coordination as coordination

        return coordination.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("programme/"):
        import activity_console_web.programme as programme

        return programme.action(s, actor, kind.split("/")[1], d)
    if kind == "mail/send":
        return D.mail(s, actor, d)
    if kind == "mail/update":
        r = s.get("mail", d["id"])
        D.require(actor in r["folders"])
        action = d["action"]
        if action in ["inbox", "archive", "trash"]:
            if r["draft"] and action != "trash":
                D.fail(409, "Send the draft before moving it to another folder")
            r["folders"][actor] = action
        elif action == "read":
            r["read_by"] = list(set(r["read_by"] + [actor]))
        elif action == "unread":
            r["read_by"] = [u for u in r["read_by"] if u != actor]
        elif action == "flag":
            r["flags"] = list(set(r["flags"] + [actor]))
        elif action == "unflag":
            r["flags"] = [u for u in r["flags"] if u != actor]
        else:
            D.fail(422, "Unsupported mail action")
        r = s.put("mail", r, version=d.get("version"))
        s.log(actor, "mail." + action, r["id"])
        return r
    if kind == "calendar/create":
        return D.calendar_create(s, actor, d)
    if kind == "calendar/action":
        return D.calendar_action(s, actor, d["id"], d)
    if kind == "spaces/book":
        return D.book(s, actor, d)
    if kind == "spaces/action":
        return D.booking_action(s, actor, d["id"], d)
    if kind == "spaces/service":
        r = s.get("service", d["id"])
        D.require(D.privileged(s, actor, "facilities"))
        if d.get("status") not in ["accepted", "completed", "declined"]:
            D.fail(422, "Invalid service status")
        if r["status"] not in ["requested", "accepted"]:
            D.fail(409, "Service is not active")
        b = s.get("booking", r["booking_id"])
        if b["status"] != "confirmed":
            D.fail(409, "Reservation is not confirmed")
        r.update(status=d["status"], note=d.get("note", ""))
        r = s.put("service", r, version=d.get("version"))
        D.notify(s, r["owner"], "Meeting service " + r["status"], r["type"], r["id"])
        s.log(actor, "service.updated", r["id"])
        return r
    if kind.startswith("apps/"):
        import workplace_core.apps as apps

        return apps.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("drive"):
        import onedrive_web.drive as drive

        return drive.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("calls/"):
        import teams_workplace_web.calls as calls

        return calls.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("teams/"):
        import teams_workplace_web.teams as teams

        return teams.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("chat/"):
        import teams_workplace_web.chat as chat

        return chat.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("share/"):
        import teams_workplace_web.sharing as sharing

        return sharing.action(s, actor, kind.split("/")[1], d)
    if kind.startswith("visitor/"):
        import visitors_web.visitors as visitors

        if kind == "visitor/invite":
            return visitors.invite(s, actor, d)
        if kind == "visitor/action":
            return visitors.action(s, actor, d["id"], d)
    if kind == "expenses/save":
        return D.expense_save(s, actor, d)
    if kind == "expenses/action":
        return D.expense_action(s, actor, d["id"], d)
    if kind.startswith("expenses/"):
        import expense_management_web.expenses as expenses

        return expenses.action(s, actor, kind.split("/")[1], d)
    if kind == "notifications/read":
        r = s.get("notification", d["id"])
        D.require(r["recipient"] == actor)
        return s.put("notification", dict(r, read=True))
    D.fail(404, "Unknown application operation")


def outward(s, actor, kind, result):
    from workplace_core import extensions
    import spaces_web.information as information

    if not information.enabled(s) or not isinstance(result, dict):
        return extensions.invoke(
            "public_result", s, actor, kind, result, default=result
        )
    import spaces_web.booking_changes as B

    if B.is_form(result):
        out = B.public(s, actor, result)
        return extensions.invoke("public_result", s, actor, kind, out, default=out)
    if kind.startswith("coordination/") and result.get("id"):
        from spaces_web.coordination import public_request

        result = public_request(s, actor, result)
    result = dict(result)
    for key in ["references", "publication_refs", "review_refs"]:
        result.pop(key, None)
    return extensions.invoke("public_result", s, actor, kind, result, default=result)


def make_app(default_actor=None, operator=False, extension=None):
    app = FastAPI(
        title="Northstar workplace", docs_url=None, redoc_url=None, openapi_url=None
    )

    @app.exception_handler(Conflict)
    async def conflict(req, e):
        return JSONResponse({"detail": str(e)}, 409)

    @app.exception_handler(Missing)
    async def missing(req, e):
        return JSONResponse({"detail": str(e)}, 404)

    @app.exception_handler(KeyError)
    async def bad_input(req, e):
        return JSONResponse({"detail": "Required field missing: " + str(e)}, 422)

    @app.middleware("http")
    async def workflow_context(req, call_next):
        from workplace_core import extensions

        token = extensions.bind(extension)
        try:
            return await call_next(req)
        finally:
            extensions.reset(token)

    @app.middleware("http")
    async def security(req, call_next):
        # The deployment binds each pre-authenticated identity to a separate private gateway.
        # No public actor-selection endpoint or client-controlled identity header exists.
        if operator and (
            not KEY
            or not secrets.compare_digest(req.headers.get("x-operator-key", ""), KEY)
        ):
            return JSONResponse(
                {"detail": "Private operator authentication required"}, 401
            )
        if req.method not in ["GET", "HEAD", "OPTIONS"]:
            origin = req.headers.get("origin")
            if origin and urlparse(origin).netloc != req.headers.get("host"):
                return JSONResponse({"detail": "Cross-origin mutation denied"}, 403)
            if "application/json" not in req.headers.get("content-type", ""):
                return JSONResponse({"detail": "JSON content type required"}, 415)
        response = await call_next(req)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'"
        )
        if req.url.path.startswith("/office/"):
            from onedrive_web.office import bases

            public = bases()[0]
            response.headers["Content-Security-Policy"] = (
                f"default-src 'self'; script-src 'self' {public}; style-src 'self' 'unsafe-inline'; "
                f"frame-src {public}; connect-src 'self'; frame-ancestors 'self'; base-uri 'self'"
            )
        response.headers["Cache-Control"] = "no-store"
        return response

    def actor(req):
        # Operator testing can act as environment roles only on the private authenticated listener.
        return req.headers.get("x-actor", "facilities") if operator else default_actor

    if not operator:
        import onedrive_web.office as office

        office.register(
            app, RUN, actor, Path(__import__("onedrive_web").__file__).parent
        )

    @app.get("/healthz")
    def health():
        with transaction(RUN) as s:
            return {"status": "ok", "database": "postgresql", "run": RUN}

    @app.get("/_osworld/healthz")
    def osworld_healthz():
        return {"ok": True, "site": "workplace", "ready": True, "status": "ok", "run": RUN}

    @app.get("/api/state")
    def state(req: Request):
        with transaction(RUN) as s:
            return view(s, actor(req))

    @app.post("/api/action/{kind:path}")
    async def action(kind: str, req: Request):
        data = await req.json()
        if not isinstance(data, dict):
            D.fail(422, "Expected an object")
        who = actor(req)
        key = req.headers.get("idempotency-key")
        if not key or len(key) > 128:
            D.fail(422, "An idempotency key is required")
        digest = hashlib.sha256(
            json.dumps([kind, data], sort_keys=True).encode()
        ).hexdigest()
        rid = who + "-" + key
        with transaction(RUN, True) as s:
            prior = next((r for r in s.all("request") if r["id"] == rid), None)
            if prior:
                if prior["digest"] != digest:
                    D.fail(409, "Idempotency key reused with different content")
                return outward(s, who, kind, prior["result"])
            result = mutate(s, who, kind, data)
            from workplace_core import extensions

            extensions.invoke("after_action", s)
            s.put("request", {"digest": digest, "result": result}, id=rid)
            return outward(s, who, kind, result)

    @app.get("/api/spaces/availability")
    def availability(req: Request, room: str, start: str, end: str):
        import spaces_web.information as information

        with transaction(RUN) as s:
            return information.availability(s, actor(req), room, start, end)

    @app.get("/api/freebusy")
    def freebusy(req: Request, user_id: str, start: str, end: str):
        a, b = D.interval(start, end)
        with transaction(RUN) as s:
            from workplace_core import extensions

            user_id = extensions.invoke("resolve_user", s, user_id, default=user_id)
            D.user(s, user_id)
            rows = []
            import spaces_web.information as information

            if information.enabled(s) and user_id != actor(req):
                D.fail(403, "Ask this person about their availability")
            for r in s.all("calendar"):
                if (
                    (
                        r["owner"] == user_id
                        or r["invitees"].get(user_id)
                        in ["pending", "accepted", "tentative"]
                    )
                    and r["status"] != "cancelled"
                    and a < D.when(r["end"])
                    and D.when(r["start"]) < b
                ):
                    rows.append(
                        {
                            "start": r["start"],
                            "end": r["end"],
                            "status": (
                                "tentative"
                                if r["status"] == "tentative"
                                or r["invitees"].get(user_id)
                                in ["pending", "tentative"]
                                else "busy"
                            ),
                        }
                    )
            return rows

    @app.post("/api/files")
    async def upload(req: Request):
        raw = await req.body()
        if len(raw) > 15_000_000:
            D.fail(413, "Attachment exceeds 10 MB")
        try:
            d = json.loads(raw)
            content = base64.b64decode(d["base64"], validate=True)
        except Exception:
            D.fail(422, "Invalid attachment")
        if len(content) > 10_000_000:
            D.fail(413, "Attachment exceeds 10 MB")
        filename = Path(D.clean(d["name"], 200)).name
        with transaction(RUN, True) as s:
            r = s.put(
                "file",
                {
                    "owner": actor(req),
                    "name": filename,
                    "mime": d.get("mime", "application/octet-stream"),
                    "size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "base64": base64.b64encode(content).decode(),
                },
            )
            s.log(actor(req), "file.uploaded", r["id"])
            from workplace_core import extensions

            res = {k: v for k, v in r.items() if k != "base64"}
            return extensions.invoke(
                "public_result", s, actor(req), "files/upload", res, default=res
            )

    @app.get("/api/files/{id}")
    def download(id: str, req: Request):
        with transaction(RUN) as s:
            f = D.attachment_access(s, actor(req), id)
            return attachment_response(
                f, f["name"], req.query_params.get("download") == "1"
            )

    @app.get("/api/drive/{id}/download")
    def drive_download(id: str, req: Request):
        import onedrive_web.drive as drive

        with transaction(RUN) as s:
            item = s.get("drive_item", id)
            drive.access(s, actor(req), item)
            if item["type"] != "file":
                D.fail(422, "Select a file")
            f = D.attachment_access(s, actor(req), item["versions"][-1]["file"])
            return attachment_response(
                f, item["name"], req.query_params.get("download") == "1"
            )

    @app.get("/api/programme.csv")
    def export_programme(req: Request):
        import csv, io

        with transaction(RUN) as s:
            D.require(
                actor(req)
                in [principal(s, "primary"), principal(s, "secondary"), "facilities"]
            )
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["Project", "Stage", "Start", "End", "Room", "Status"])
            for r in s.all("programme_slot"):
                from activity_console_web.programme import slot_room

                w.writerow(
                    [
                        r["project"],
                        r["stage"],
                        r["start"],
                        r["end"],
                        (
                            (
                                SP.object_or_none(s, "room", r.get("room"))
                                or {"name": r.get("room", "")}
                            )["name"]
                            if SP.enabled(s)
                            else slot_room(s, r)["name"]
                        ),
                        r["status"],
                    ]
                )
            return Response(
                out.getvalue(),
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=programme.csv"},
            )

    @app.get("/api/calendar.ics")
    def export_calendar(req: Request):
        def esc(v):
            return (
                str(v)
                .replace("\\", "\\\\")
                .replace("\n", "\\n")
                .replace(";", "\\;")
                .replace(",", "\\,")
                .replace("\r", "")
            )

        with transaction(RUN) as s:
            lines = [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//Northstar//Outmail//EN",
            ]
            for ev in view(s, actor(req))["calendar"]:
                lines += [
                    "BEGIN:VEVENT",
                    "UID:" + ev["id"] + "@northstar.example",
                    "DTSTAMP:" + D.when(s.state()["clock"]).strftime("%Y%m%dT%H%M%SZ"),
                    "DTSTART:"
                    + (
                        esc(ev["start"])
                        if SP.enabled(s) and SP.time_value(ev["start"]) is None
                        else D.when(ev["start"]).strftime("%Y%m%dT%H%M%SZ")
                    ),
                    "DTEND:"
                    + (
                        esc(ev["end"])
                        if SP.enabled(s) and SP.time_value(ev["end"]) is None
                        else D.when(ev["end"]).strftime("%Y%m%dT%H%M%SZ")
                    ),
                    "SUMMARY:" + esc(ev["title"]),
                    "LOCATION:" + esc(ev["location"]),
                    "STATUS:"
                    + ("CANCELLED" if ev["status"] == "cancelled" else "CONFIRMED"),
                    "END:VEVENT",
                ]
            return Response(
                "\r\n".join(lines + ["END:VCALENDAR"]) + "\r\n",
                media_type="text/calendar",
                headers={"Content-Disposition": 'attachment; filename="calendar.ics"'},
            )

    if operator:
        from workplace_core.operator import register

        register(app, RUN, actor)
    register_extension = getattr(extension, "register", None)
    if register_extension is not None:
        register_extension(app, RUN, actor, operator)
    if not operator:

        @app.get("/static/{path:path}")
        def static(path: str):
            from workplace_core.assets import asset

            return FileResponse(asset(path))

        @app.get("/{path:path}")
        def shell(path: str):
            if path.startswith(("api/", "operator/")):
                D.fail(404, "Not found")
            from workplace_core.assets import asset

            return FileResponse(asset("index.html"))

    return app
