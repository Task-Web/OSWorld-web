"""HTTP service and durable organization-scoped records for Northstar."""

from __future__ import annotations
import copy
import hashlib
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
import uuid
import time
from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import FileResponse
from .business import dispatch, require, capacity


class Repository:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS workspaces(id TEXT PRIMARY KEY, body TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.directory / "northstar.sqlite", timeout=30)

    def read(self, identity):
        with self.connect() as db:
            row = db.execute(
                "SELECT body FROM workspaces WHERE id=?", (identity,)
            ).fetchone()
        require(row is not None, "Workspace not found", 404)
        return json.loads(row[0])

    def seed(self, identity, value):
        with self.lock, self.connect() as db:
            require(
                db.execute(
                    "SELECT 1 FROM workspaces WHERE id=?", (identity,)
                ).fetchone()
                is None,
                "Workspace already exists",
            )
            db.execute(
                "INSERT INTO workspaces VALUES(?,?)", (identity, json.dumps(value))
            )

    def update(self, identity, operation):
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT body FROM workspaces WHERE id=?", (identity,)
            ).fetchone()
            require(row is not None, "Workspace not found", 404)
            s = json.loads(row[0])
            result = operation(s)
            db.execute(
                "UPDATE workspaces SET body=? WHERE id=?", (json.dumps(s), identity)
            )
            return result


def create_app(directory=None, operator_key=None):
    repository = Repository(
        directory or os.environ.get("NORTHSTAR_DATA_DIR", "./state")
    )
    key = operator_key or os.environ.get("NORTHSTAR_OPERATOR_KEY", "")
    app = FastAPI(title="Northstar", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.repository = repository

    def authorized(request):
        return bool(key) and secrets.compare_digest(
            request.headers.get("Authorization", ""), "Bearer " + key
        )

    def identity(request):
        value = request.query_params.get("cookie") or request.cookies.get("user_id", "")
        require(bool(value), "Workspace identity required", 401)
        return value

    def operator(request):
        require(authorized(request), "Operator authorization required", 403)
        return identity(request)

    @app.get("/health")
    def health():
        return {"status": "ready"}

    @app.get("/_osworld/healthz")
    def osworld_healthz():
        return {"ok": True, "site": "northstar-backend", "ready": True, "status": "ok"}

    @app.post("/api/workspaces")
    async def seed(request: Request):
        identity_value = operator(request)
        value = await request.json()
        required = {
            "now",
            "entities",
            "periods",
            "permissions",
            "current_actor",
            "transactions",
            "budgets",
            "table_columns",
        }
        require(required <= set(value), "Incomplete workspace configuration", 400)
        for name, default in {
            "tables": {},
            "sources": [],
            "quotes": [],
            "vendors": {},
            "schemes": {},
            "proposals": {},
            "decisions": {},
            "holds": {},
            "journals": [],
            "reservations": {},
            "claims": {},
            "reviews": [],
            "handovers": [],
            "uploads": {},
            "packets": {},
            "events": [],
            "review_stages": [],
        }.items():
            value.setdefault(name, default)
        repository.seed(identity_value, value)
        return {"status": "created"}

    @app.get("/api/workspace")
    def workspace(request: Request):
        s = repository.read(identity(request))
        s.pop("permissions", None)
        s.pop("approval_scopes", None)
        s.pop("events", None)

        def public(value):
            if isinstance(value, dict):
                value.pop("path", None)
                for child in value.values():
                    public(child)
            elif isinstance(value, list):
                for child in value:
                    public(child)

        public(s)
        # Tax adjudication mappings and procurement screening are internal controls.
        # Users receive published scheme terms and their own reservation decisions.
        for scheme in s["schemes"].values():
            scheme.pop("eligible_items", None)
            scheme.pop("rates", None)
        for transaction in s["transactions"].values():
            transaction.pop("terms", None)
        for vendors in s["vendors"].values():
            for vendor in vendors:
                for field in (
                    "quality",
                    "admitted",
                    "capacity",
                    "account_verified",
                    "delivery_by",
                ):
                    vendor.pop(field, None)
        s["capacity"] = {entity: str(capacity(s, entity)) for entity in s["budgets"]}
        for file in s["uploads"].values():
            file.pop("path", None)
        return s

    @app.get("/api/export")
    def export(request: Request):
        return repository.read(operator(request))

    @app.get("/api/events")
    def events(request: Request, after: int = 0):
        s = repository.read(operator(request))
        rows = [e for e in s["events"] if e["seq"] > after]
        return dict(events=rows, last_seq=rows[-1]["seq"] if rows else after)

    @app.post("/api/commands/{action}")
    async def command(action: str, request: Request):
        value = await request.json()
        uid = identity(request)

        def change(s):
            actor = (
                request.headers.get("X-Actor")
                if authorized(request)
                else s["current_actor"]
            )
            result = dispatch(s, action, value, actor)
            event = dict(
                recorded_at=time.time_ns(),
                seq=len(s["events"]) + 1,
                action=action,
                payload=value,
                actor=actor,
                at=s["now"],
                result=copy.deepcopy(result),
            )
            if action in {"order", "submit_review", "handover", "close"}:
                event["snapshot"] = {
                    k: copy.deepcopy(s[k])
                    for k in (
                        "tables",
                        "uploads",
                        "transactions",
                        "proposals",
                        "holds",
                        "journals",
                        "sources",
                        "decisions",
                    )
                }
            s["events"].append(event)
            return result

        return repository.update(uid, change)

    @app.put("/api/documents/{source_id}")
    async def document(source_id: str, request: Request):
        uid = operator(request)
        record = await request.json()
        require(
            record.get("source_id") == source_id
            and type(record.get("version")) in {int, str}
            and bool(str(record["version"])),
            "Document identity and version required",
            400,
        )

        def change(s):
            require(not s.get("closed"), "Workspace is closed")
            existing = next(
                (
                    x
                    for x in s["sources"]
                    if x["source_id"] == source_id and x["version"] == record["version"]
                ),
                None,
            )
            if existing:
                require(existing == record, "Document version already issued")
            else:
                s["sources"].append(record)
            return record

        return repository.update(uid, change)

    @app.patch("/api/configuration")
    async def configuration(request: Request):
        uid = operator(request)
        body = await request.json()
        # Published business master data and external fulfillment facts only.
        allowed = {
            "now",
            "transactions",
            "quotes",
            "vendors",
            "budgets",
            "schemes",
            "links",
            "notice",
            "closed",
        }
        require(set(body) <= allowed, "Unknown configuration field", 400)

        def change(s):
            require(
                not s.get("closed") or body == {"closed": True}, "Workspace is closed"
            )
            if "now" in body:
                from datetime import datetime

                require(
                    datetime.fromisoformat(body["now"])
                    >= datetime.fromisoformat(s["now"]),
                    "Clock cannot move backwards",
                    400,
                )
            for k, v in body.items():
                if k in {"transactions", "vendors", "budgets", "schemes"}:
                    for rid, record in v.items():
                        if k == "transactions" and rid in s[k]:
                            s[k][rid].update(record)
                        else:
                            s[k][rid] = record
                else:
                    s[k] = v
            return {"status": "updated"}

        return repository.update(uid, change)

    @app.post("/api/files")
    async def upload(request: Request, files: list[UploadFile] = File(...)):
        uid = identity(request)
        target = (
            repository.directory / "files" / hashlib.sha256(uid.encode()).hexdigest()
        )
        target.mkdir(parents=True, exist_ok=True)
        results = []
        for upload in files:
            name = upload.filename or ""
            require(
                name == Path(name).name
                and name not in {"", ".", ".."}
                and "\\" not in name,
                "Invalid filename",
                400,
            )
            data = await upload.read()
            file_id = uuid.uuid4().hex
            path = target / file_id
            path.write_bytes(data)
            item = dict(
                id=file_id,
                name=name,
                size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                path=str(path),
                url="/api/files/" + file_id,
                type=upload.content_type or "application/octet-stream",
            )

            def change(s):
                require(not s.get("closed"), "Workspace is closed")
                s["uploads"][name] = item
                s["events"].append(
                    dict(
                        seq=len(s["events"]) + 1,
                        action="upload",
                        at=s["now"],
                        result=copy.deepcopy(item),
                    )
                )

            try:
                repository.update(uid, change)
            except Exception:
                path.unlink()
                raise
            results.append({k: v for k, v in item.items() if k != "path"})
        return results

    @app.get("/api/files/{file_id}")
    def download(file_id: str, request: Request):
        s = repository.read(identity(request))
        # Historical handovers and uploads remain downloadable by their immutable ID.
        records = [
            event["result"] for event in s["events"] if event["action"] == "upload"
        ]
        item = next((r for r in records if r["id"] == file_id), None)
        require(item is not None, "File not found", 404)
        return FileResponse(
            item["path"], filename=item["name"], media_type=item["type"]
        )

    return app
