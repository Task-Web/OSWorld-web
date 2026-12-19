"""ONLYOFFICE connector: shared session keys, signed callbacks and immutable saves."""

import base64
import hashlib
import hmac
import io
import json
import os
import time
import uuid
import zipfile
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from fastapi import Request as WebRequest
from fastapi.responses import FileResponse, Response
import workplace_core.domain as D
import onedrive_web.drive as drive
from workplace_core.db import transaction

MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LIMIT = 30_000_000


def secret():
    value = os.getenv("ONLYOFFICE_JWT_SECRET", "")
    if not value:
        D.fail(503, "Document editing is not configured")
    return value.encode()


def encode(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def sign(payload):
    message = (
        encode(b'{"alg":"HS256","typ":"JWT"}')
        + "."
        + encode(json.dumps(payload, separators=(",", ":")).encode())
    )
    return message + "." + encode(hmac.digest(secret(), message.encode(), "sha256"))


def verify(token):
    try:
        header, body, signature = token.split(".")
        decode = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        if json.loads(decode(header)).get("alg") != "HS256":
            raise ValueError()
        if not hmac.compare_digest(
            hmac.digest(secret(), (header + "." + body).encode(), "sha256"),
            decode(signature),
        ):
            raise ValueError()
        payload = json.loads(decode(body))
        if not isinstance(payload, dict):
            raise ValueError()
        if "exp" in payload and payload["exp"] < time.time():
            raise ValueError()
        return payload
    except (ValueError, TypeError, KeyError, AttributeError):
        D.fail(403, "Invalid document token")


def bases():
    return (
        os.getenv("ONLYOFFICE_PUBLIC_URL", "http://127.0.0.1:8820").rstrip("/"),
        os.getenv("ONLYOFFICE_INTERNAL_URL", "http://onlyoffice").rstrip("/"),
        os.getenv("ONLYOFFICE_STORAGE_URL", "http://workplace:8000").rstrip("/"),
    )


def check_docx(content):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > 150_000_000:
                raise ValueError()
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(z.namelist()):
                raise ValueError()
    except (ValueError, zipfile.BadZipFile):
        D.fail(422, "Expected a DOCX document")


def guard_mutation(s, item):
    """Avoid changing access or replacing bytes underneath a live editor."""
    rows = {r["id"]: r for r in s.all("drive_item")}
    for session in s.all("office_session"):
        if session["closed"]:
            continue
        node = rows.get(session["item"])
        while node:
            if node["id"] == item["id"]:
                D.fail(
                    409,
                    "Close the document editors and wait for saving before changing this file or folder",
                )
            node = rows.get(node.get("parent"))


def config(s, actor, item_id):
    public, internal, storage = bases()
    secret()
    item = s.get("drive_item", item_id)
    drive.access(s, actor, item)
    if item["type"] != "file" or not item["name"].lower().endswith(".docx"):
        D.fail(422, "Online editing currently supports DOCX files")
    writable = True
    try:
        drive.access(s, actor, item, True)
    except Exception as exc:
        from fastapi import HTTPException

        if not isinstance(exc, HTTPException):
            raise
        writable = False
    current = item["versions"][-1]["file"]
    check_docx(base64.b64decode(s.get("file", current)["base64"]))
    if writable:
        session = next(
            (
                r
                for r in s.all("office_session")
                if r["item"] == item_id and not r["closed"]
            ),
            None,
        )
        if session is None:
            session = s.put(
                "office_session",
                {
                    "item": item_id,
                    "initial_file": current,
                    "last_file": current,
                    "closed": False,
                    "created_at": time.time(),
                    "ever_connected": False,
                    "users": [],
                    "saves": [],
                    "opened_by": [actor],
                },
                id=uuid.uuid4().hex,
            )
        elif actor not in session["opened_by"]:
            session["opened_by"].append(actor)
            session = s.put("office_session", session)
        key = session["id"]
        ticket = sign(
            {
                "scope": "office-source",
                "run": s.run_id,
                "key": key,
                "file": session["initial_file"],
            }
        )
    else:
        key = "view-" + hashlib.sha256((s.run_id + current).encode()).hexdigest()
        ticket = sign(
            {
                "scope": "office-view",
                "run": s.run_id,
                "item": item_id,
                "actor": actor,
                "file": current,
                "exp": time.time() + 86400,
            }
        )
    result = {
        "documentType": "word",
        "type": "desktop",
        "width": "100%",
        "height": "100%",
        "document": {
            "fileType": "docx",
            "key": key,
            "title": item["name"],
            "url": storage + "/api/office/source?ticket=" + ticket,
            "permissions": {
                "edit": writable,
                "download": True,
                "print": True,
                "review": writable,
                "comment": writable,
            },
        },
        "editorConfig": {
            "mode": "edit" if writable else "view",
            "lang": "en",
            "user": {"id": actor, "name": D.user(s, actor)["name"]},
            "callbackUrl": storage + "/api/office/callback",
            "coEditing": {"mode": "fast", "change": True},
            "customization": {"forcesave": True, "autosave": True},
        },
    }
    result["token"] = sign(result)
    s.log(
        actor,
        "office.opened",
        item_id,
        {"key": key, "mode": result["editorConfig"]["mode"]},
    )
    return {"config": result, "apiUrl": public + "/web-apps/apps/api/documents/api.js"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_saved(url):
    # Signed callbacks still must not become an arbitrary internal-network fetcher.
    public, internal, _ = bases()
    parsed = urlsplit(url)
    if (parsed.scheme, parsed.netloc) not in {
        (urlsplit(b).scheme, urlsplit(b).netloc) for b in [public, internal]
    } or not parsed.path.startswith("/cache/files/"):
        D.fail(403, "Unexpected document storage URL")
    target = internal + parsed.path + ("?" + parsed.query if parsed.query else "")
    with build_opener(NoRedirect).open(Request(target), timeout=45) as response:
        content = response.read(LIMIT + 1)
    if len(content) > LIMIT:
        D.fail(413, "Document exceeds storage limit")
    return content


def callback(s, payload):
    key, status = payload["key"], payload["status"]
    session = s.get("office_session", key)
    if status not in [1, 2, 3, 4, 6, 7]:
        D.fail(422, "Unknown editor status")
    # Acknowledge retries after successful final commit without reapplying them.
    if session["closed"]:
        return {"error": 0}
    item = s.get("drive_item", session["item"])
    s.log(
        "system",
        "office.callback",
        item["id"],
        {
            k: payload[k]
            for k in ["key", "status", "users", "actions", "forcesavetype"]
            if k in payload
        },
    )
    if status in [2, 6]:
        if item["versions"][-1]["file"] != session["last_file"]:
            D.fail(409, "Document was replaced during editing")
        content = fetch_saved(payload["url"])
        check_docx(content)
        digest = hashlib.sha256(content).hexdigest()
        receipt = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()
        ).hexdigest()
        if receipt not in session["saves"]:
            changes = (
                fetch_saved(payload["changesurl"]) if payload.get("changesurl") else b""
            )
            f = s.put(
                "file",
                {
                    "owner": item["owner"],
                    "name": item["name"],
                    "mime": MIME,
                    "size": len(content),
                    "sha256": digest,
                    "base64": base64.b64encode(content).decode(),
                },
            )
            users = payload.get("users", [])
            by = (
                users[0]
                if users and users[0] in session["opened_by"]
                else item["owner"]
            )
            item["versions"].append(
                {"file": f["id"], "by": by, "at": s.state()["clock"], "office_key": key}
            )
            item["modified"] = s.state()["clock"]
            s.put("drive_item", item)
            session["last_file"] = f["id"]
            session["saves"].append(receipt)
            s.put(
                "office_save",
                {
                    "item": item["id"],
                    "key": key,
                    "file": f["id"],
                    "status": status,
                    "users": users,
                    "history": payload.get("history"),
                    "changes_base64": base64.b64encode(changes).decode(),
                },
            )
            s.log(
                "system",
                "office.saved",
                item["id"],
                {"key": key, "file": f["id"], "sha256": digest, "status": status},
            )
    if status == 1:
        session["ever_connected"] = True
        session["users"] = payload.get("users", [])
    if status in [2, 4]:
        session.update(closed=True, users=[])
    if status in [3, 7]:
        session["save_error"] = status
    s.put("office_session", session)
    return {"error": 0}


def register(app, run, actor, root):
    @app.get("/office/{item_id}")
    def editor(item_id: str, req: WebRequest):
        with transaction(run) as s:
            drive.access(s, actor(req), s.get("drive_item", item_id))
        return FileResponse(root / "web/office.html")

    @app.get("/api/office/config/{item_id}")
    def configuration(item_id: str, req: WebRequest):
        with transaction(run, True) as s:
            return config(s, actor(req), item_id)

    @app.get("/api/office/source")
    def source(ticket: str):
        payload = verify(ticket)
        if (
            payload.get("scope")
            not in ["office-source", "office-view", "office-evaluation"]
            or payload.get("run") != run
        ):
            D.fail(403, "Invalid source token")
        with transaction(run) as s:
            if payload["scope"] == "office-evaluation":
                pass  # Author-only, short-lived capability for this exact immutable file.
            elif payload["scope"] == "office-view":
                item = s.get("drive_item", payload["item"])
                drive.access(s, payload["actor"], item)
                if payload["file"] not in [v["file"] for v in item["versions"]]:
                    D.fail(403, "Invalid document version")
            else:
                session = s.get("office_session", payload["key"])
                if session["closed"] or session["initial_file"] != payload["file"]:
                    D.fail(403, "Document session has ended")
            f = s.get("file", payload["file"])
            return Response(base64.b64decode(f["base64"]), media_type=MIME)

    @app.post("/api/office/callback")
    async def saved(req: WebRequest):
        body = await req.json()
        if not isinstance(body, dict):
            D.fail(422, "Expected an object")
        token = req.headers.get("authorization", "").removeprefix(
            "Bearer "
        ) or body.get("token", "")
        signed = verify(token)
        payload = signed.get("payload", signed)
        # Work exclusively from the signed payload, never unsigned body fields.
        if not isinstance(payload, dict) or not {"key", "status"} <= payload.keys():
            D.fail(403, "Invalid callback token")
        with transaction(run, True) as s:
            return callback(s, payload)


def service_request(path, payload, timeout=45):
    body = dict(payload, token=sign(payload))
    request = Request(
        bases()[1] + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with build_opener(NoRedirect).open(request, timeout=timeout) as response:
        return json.load(response)


def conversion_request(s, file_id):
    file = s.get("file", file_id)
    content = base64.b64decode(file["base64"])
    filetype = "xlsx" if file["name"].lower().endswith(".xlsx") else "docx"
    if filetype == "xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        workbook.close()
    else:
        check_docx(content)
    ticket = sign(
        {
            "scope": "office-evaluation",
            "run": s.run_id,
            "file": file_id,
            "exp": time.time() + 600,
        }
    )
    return {
        "async": False,
        "filetype": filetype,
        "outputtype": "pdf",
        "key": "eval-"
        + ("xlsx-" if filetype == "xlsx" else "")
        + hashlib.sha256(content).hexdigest(),
        "url": bases()[2] + "/api/office/source?ticket=" + ticket,
    }


def recover_unconnected(run, key):
    # Never discard a session which might contain user edits. A connected or
    # errored session needs normal callback/recovery; absence alone is insufficient.
    with transaction(run, True) as s:
        row = s.get("office_session", key)
        if row["closed"]:
            return {"closed": True}
        eligible = lambda r: (
            r.get("created_at", time.time()) < time.time() - 600
            and not r.get("ever_connected", True)
            and not r["saves"]
            and not r["users"]
            and not r.get("save_error")
        )
        if not eligible(row):
            D.fail(409, "Session is not an expired, never-connected reservation")
    result = service_request("/command", {"c": "info", "key": key})
    if result.get("error") != 1:  # documented "Document key is missing" only
        D.fail(409, "Document service still knows this session; wait for its callback")
    with transaction(run, True) as s:
        row = s.get("office_session", key)
        if not eligible(row):
            D.fail(409, "Session changed during recovery")
        s.put(
            "office_session", dict(row, closed=True, recovery="expired_never_connected")
        )
        s.log("operator", "office.reservation_recovered", key)
    return {"closed": True}
