"""Teacher MailHub configuration over the shared application and durable store."""

import importlib
import os
import re
import secrets
import sqlite3
import sys
from types import SimpleNamespace

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from .campus_support import (
    Bindings,
    frontend_path,
    public_path,
    read_mail_config,
    required_path,
    site_root,
)


class MailboxDatabase:
    """Existing native seed schema, using the shared StateStore write path."""

    def __init__(self, root):
        self.path = (root / "state.sqlite3").resolve(strict=True)

    def read_all(self):
        with sqlite3.connect(self.path, timeout=30) as db:
            rows = db.execute("SELECT identity,state FROM states").fetchall()
        if any(
            not isinstance(identity, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", identity)
            for identity, _ in rows
        ):
            raise ValueError("Stored mailbox identity is invalid")
        return rows

    def write(self, identity, state):
        with sqlite3.connect(self.path, timeout=30) as db:
            db.execute(
                "INSERT INTO states(identity,state) VALUES(?,?) "
                "ON CONFLICT(identity) DO UPDATE SET state=excluded.state",
                (identity, state.model_dump_json()),
            )

    def delete(self, identity):
        with sqlite3.connect(self.path, timeout=30) as db:
            db.execute("DELETE FROM states WHERE identity=?", (identity,))


def create_app():
    bindings = Bindings.from_env()
    config = read_mail_config()
    state = bindings.state_root / "mailhub"
    files = state / "files"
    files.mkdir(parents=True, exist_ok=True)
    key = required_path("TEACHER_CONTROLLER_KEY_FILE")
    build = required_path("TEACHER_MAILHUB_FRONTEND", directory=True)
    os.environ.update(
        FILES_DIR=str(files), WEBSITE_COMPANION_MODE="1", API_PREFIX="/api"
    )
    sys.path.insert(0, str(site_root() / "backend"))
    vendor = importlib.import_module("app.main")
    from app.state_store import StateStore
    from .runtime import MailExtension

    settings = vendor.settings
    store = vendor.store = StateStore(
        ttl_seconds=settings.state_ttl_seconds,
        max_entries=settings.state_max_entries,
        max_total_bytes=settings.state_max_total_bytes,
        on_evict=vendor.dynamic_events.cancel_dynamic_events,
        database=MailboxDatabase(state),
    )
    vendor.dynamic_events.set_store(store)
    app = vendor.app
    app.state.mail_runtime = MailExtension(
        SimpleNamespace(app=app, vendor=vendor, store=store, files=files, admin_key=key)
    )
    identity = config["identity"]
    # Controller-only tools are absent from this public application instance.
    for name in ("replace_state", "patch_state", "reset_state"):
        if vendor.mcp_server._tool_manager.get_tool(name) is not None:
            vendor.mcp_server.remove_tool(name)

    @app.middleware("http")
    async def scenario_boundary(request: Request, call_next):
        expected = key.read_bytes().strip()
        administrative = bool(expected) and secrets.compare_digest(
            expected, request.headers.get("x-admin-token", "").encode()
        )
        if not public_path(request.url.path) and not administrative:
            return JSONResponse({"detail": "Not a mailbox user route"}, status_code=403)
        explicit = request.query_params.get("cookie")
        if explicit and explicit != identity:
            return JSONResponse({"detail": "Unknown local mailbox"}, status_code=403)
        # Host cookies span ports; select this mailbox before the shared API.
        headers = [
            (k, v) for k, v in request.scope["headers"] if k.lower() != b"cookie"
        ]
        cookies = {
            k: v
            for k, v in request.cookies.items()
            if k not in {"user_id", "phys201_mailbox"}
        }
        cookies["user_id"] = identity
        headers.append(
            (b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode())
        )
        request.scope["headers"] = headers
        if hasattr(request, "_cookies"):
            del request._cookies
        response = await call_next(request)
        response.raw_headers = [
            (k, v)
            for k, v in response.raw_headers
            if not (k.lower() == b"set-cookie" and v.startswith(b"user_id="))
        ]
        response.set_cookie(
            "phys201_mailbox", identity, max_age=2592000, samesite="lax"
        )
        return response

    @app.get("/{page:path}", include_in_schema=False)
    async def frontend(page: str):
        path = frontend_path(build, page)
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
        if path.suffix == ".html" or not path.name:
            headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
        return FileResponse(path, headers=headers)

    return app
