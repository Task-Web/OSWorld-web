"""Independent private Slides simulation; no task or ReviewSphere imports."""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import zipfile

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import assets

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    data: Path
    operator_token: str
    public_origin: str
    commit: str = "development"
    archive_directory: Path | None = None


class Member(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=256)
    name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    role: str = Field(min_length=1, max_length=64)


class Workspace(BaseModel):
    id: str = Field(pattern=r"^[a-f0-9]{24}$")
    members: list[Member] = Field(min_length=1, max_length=100)


class Presentation(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    source: dict


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


def password_digest(value, salt):
    return hashlib.pbkdf2_hmac("sha256", value.encode(), salt.encode(), 200000).hex()


def create_app(settings=None):
    archive_directory = os.environ.get("SLIDES_ARCHIVE_DIRECTORY")
    settings = settings or Settings(
        Path(os.environ.get("SLIDES_DATA", "/data/slides")),
        os.environ["SLIDES_OPERATOR_TOKEN"],
        os.environ["SLIDES_PUBLIC_ORIGIN"].rstrip("/"),
        os.environ.get("OSWORLD_DEV_WEB_COMMIT", "development"),
        archive_directory=Path(archive_directory) if archive_directory else None,
    )
    if not settings.operator_token:
        raise ValueError("Configure the Slides operator token")
    settings.data.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def database():
        with sqlite3.connect(settings.data / "slides.sqlite", timeout=30) as db:
            db.row_factory = sqlite3.Row
            yield db

    with database() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS workspaces(id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS members(
                workspace TEXT, username TEXT UNIQUE, salt TEXT, digest TEXT,
                profile TEXT, PRIMARY KEY(workspace, username));
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,
                username TEXT, expires REAL);
            CREATE TABLE IF NOT EXISTS presentations(
                workspace TEXT, key TEXT, document TEXT, archive BLOB,
                sha256 TEXT, PRIMARY KEY(workspace, key));
        """
        )
    app = FastAPI(title="Slides", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    def operator(request):
        if not hmac.compare_digest(
            request.headers.get("Authorization", ""),
            "Bearer " + settings.operator_token,
        ):
            raise HTTPException(403, "Operator authentication required")

    def identity(document_id):
        match = re.fullmatch(r"([a-f0-9]{24})\.([a-z][a-z0-9-]{0,63})", document_id)
        if not match:
            raise HTTPException(404, "Presentation does not exist")
        return match[1], match[2]

    def viewer(request, workspace):
        token = request.cookies.get("slides", "")
        with database() as db:
            row = db.execute(
                "SELECT members.* FROM sessions JOIN members USING(username) WHERE token=? AND expires>?",
                (token, time.time()),
            ).fetchone()
        if not row:
            raise HTTPException(401, "Sign in to Slides")
        if row["workspace"] != workspace:
            raise HTTPException(403, "This account does not have access")
        return json.loads(row["profile"])

    def document(workspace, key):
        with database() as db:
            row = db.execute(
                "SELECT document,sha256 FROM presentations WHERE workspace=? AND key=?",
                (workspace, key),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Presentation does not exist")
        return {
            **json.loads(row["document"]),
            "id": key,
            "archive_sha256": row["sha256"],
            "url": settings.public_origin
            + "/presentation/d/"
            + workspace
            + "."
            + key
            + "/edit",
        }

    def workspace_documents(workspace):
        with database() as db:
            keys = [
                row[0]
                for row in db.execute(
                    "SELECT key FROM presentations WHERE workspace=? ORDER BY key",
                    (workspace,),
                )
            ]
        return {
            "id": workspace,
            "presentations": [document(workspace, key) for key in keys],
        }

    @app.get("/health")
    def health():
        return {"ready": True}

    @app.get("/_osworld/healthz")
    def osworld_healthz():
        return {"ok": True, "ready": True, "service": "slides"}

    @app.get("/__osworld_version")
    def version():
        from fastapi.responses import PlainTextResponse

        return PlainTextResponse(settings.commit)

    @app.post("/api/operator/workspaces")
    def provision(value: Workspace, request: Request):
        operator(request)
        names = [member.username for member in value.members]
        if len(set(names)) != len(names):
            raise HTTPException(400, "Workspace usernames must be distinct")
        with database() as db:
            if not db.execute(
                "SELECT 1 FROM workspaces WHERE id=?", (value.id,)
            ).fetchone():
                if any(
                    db.execute(
                        "SELECT 1 FROM members WHERE username=?", (name,)
                    ).fetchone()
                    for name in names
                ):
                    raise HTTPException(409, "A username belongs to another workspace")
                db.execute("INSERT INTO workspaces VALUES(?)", (value.id,))
                for member in value.members:
                    salt = secrets.token_hex(16)
                    profile = member.model_dump(exclude={"password"})
                    db.execute(
                        "INSERT INTO members VALUES(?,?,?,?,?)",
                        (
                            value.id,
                            member.username,
                            salt,
                            password_digest(member.password, salt),
                            json.dumps(profile),
                        ),
                    )
        return workspace_documents(value.id)

    @app.get("/api/operator/workspaces/{workspace}")
    def inspect(workspace: str, request: Request):
        operator(request)
        with database() as db:
            if not db.execute(
                "SELECT 1 FROM workspaces WHERE id=?", (workspace,)
            ).fetchone():
                raise HTTPException(404, "Workspace does not exist")
        return workspace_documents(workspace)

    @app.post("/api/operator/workspaces/{workspace}/presentations")
    def import_presentation(workspace: str, value: Presentation, request: Request):
        operator(request)
        try:
            assets.source_pin(
                value.source, archive_directory=settings.archive_directory
            )
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        with database() as db:
            if not db.execute(
                "SELECT 1 FROM workspaces WHERE id=?", (workspace,)
            ).fetchone():
                raise HTTPException(404, "Workspace does not exist")
            old = db.execute(
                "SELECT sha256 FROM presentations WHERE workspace=? AND key=?",
                (workspace, value.key),
            ).fetchone()
        if old:
            if old["sha256"] != value.source["sha256"]:
                raise HTTPException(
                    409, "A different presentation already uses this key"
                )
            return document(workspace, value.key)
        try:
            data = assets.download(
                value.source, archive_directory=settings.archive_directory
            )
            content = assets.document(data)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            raise HTTPException(
                502, "Pinned presentation could not be imported"
            ) from None
        with database() as db:
            db.execute(
                "INSERT OR IGNORE INTO presentations VALUES(?,?,?,?,?)",
                (
                    workspace,
                    value.key,
                    json.dumps(content),
                    data,
                    value.source["sha256"],
                ),
            )
            stored = db.execute(
                "SELECT sha256 FROM presentations WHERE workspace=? AND key=?",
                (workspace, value.key),
            ).fetchone()
            if stored["sha256"] != value.source["sha256"]:
                raise HTTPException(
                    409, "A different presentation already uses this key"
                )
        return document(workspace, value.key)

    @app.post("/api/login")
    def login(value: Login):
        with database() as db:
            row = db.execute(
                "SELECT * FROM members WHERE username=?", (value.username,)
            ).fetchone()
            if not row or not hmac.compare_digest(
                row["digest"], password_digest(value.password, row["salt"])
            ):
                raise HTTPException(401, "Check your laboratory username and password")
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?)",
                (token, value.username, time.time() + 172800),
            )
        response = JSONResponse(json.loads(row["profile"]))
        response.set_cookie(
            "slides",
            token,
            httponly=True,
            samesite="lax",
            secure=settings.public_origin.startswith("https://"),
            max_age=172800,
        )
        return response

    @app.get("/presentation/d/{document_id}/edit", response_class=HTMLResponse)
    def shell(document_id: str):
        identity(document_id)
        return (HERE / "templates/slides.html").read_text()

    @app.get("/api/presentations/{document_id}")
    def presentation(document_id: str, request: Request):
        workspace, key = identity(document_id)
        account = viewer(request, workspace)
        deck = document(workspace, key)
        with database() as db:
            members = [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT profile FROM members WHERE workspace=? ORDER BY username",
                    (workspace,),
                )
            ]
        return {
            **deck,
            "viewer": account,
            "members": members,
            "general_access": "restricted",
            "slides": [
                {
                    **slide,
                    "image_url": f"/api/presentations/{document_id}/pages/{slide['page']}",
                }
                for slide in deck["slides"]
            ],
        }

    @app.get("/api/presentations/{document_id}/pages/{page}")
    def image(document_id: str, page: int, request: Request):
        workspace, key = identity(document_id)
        viewer(request, workspace)
        deck = document(workspace, key)
        if not 1 <= page <= len(deck["slides"]):
            raise HTTPException(404, "Slide does not exist")
        with database() as db:
            row = db.execute(
                "SELECT archive FROM presentations WHERE workspace=? AND key=?",
                (workspace, key),
            ).fetchone()
        return Response(
            assets.page_image(row["archive"], deck["slides"][page - 1]["image_file"]),
            media_type="image/png",
            headers={"Cache-Control": "private, no-store"},
        )

    return app
