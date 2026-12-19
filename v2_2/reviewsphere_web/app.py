"""Standalone HTTP and browser application; no task-repository imports."""

from contextlib import asynccontextmanager
import filecmp
import os
import hmac
import re
import hashlib
import json
from pathlib import Path
import secrets
import time
import tempfile
import zipfile
from urllib.parse import quote, urlsplit
from typing import Literal
import httpx
from markdown_it import MarkdownIt

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .artifacts import (
    RenderingFailure,
    archive_members,
    render,
    validate_pdf,
)
from .assignments import (
    AssignmentSeed,
    Assignments,
    INPUTS,
    Kind,
    OfficialReview,
    Phase,
)
from . import companion
from .config import PAPER_BYTES, SUPPLEMENT_BYTES, ACCOUNTS, Settings
from .eligibility import IneligibleSubmission, check_submission
from .reviews import decision
from .store import Store, SubmissionInProgress
from .native import NativeServices, NativeUpstreamError
from .correspondence import CorrespondenceStore
from .native_correspondence import OutboundCorrespondence
from .operator_inference import OperatorInference, complete_dialogue
from .persona_service import PersonaService
from .personas import Workbench
from .persona_tools import Dialogue, RoleTools

HERE = Path(__file__).resolve().parent


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=256)


class Session(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    context: dict = Field(default_factory=dict)
    events: list[dict] = Field(default_factory=list)
    review_mode: Literal["companion"] = "companion"


class ArtifactUpload(BaseModel):
    name: str = Field(min_length=66, max_length=4096)


class Draft(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    abstract: str = Field(min_length=1, max_length=20000)
    repository: str = Field(min_length=1, max_length=2048)
    commit_id: str = Field(pattern=r"^[0-9a-f]{40}$")
    overleaf: str = Field(min_length=1, max_length=2048)
    response: dict[str, str] = Field(default_factory=dict)


class Message(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


class NativeInputs(BaseModel):
    sources: dict[str, dict] = Field(default_factory=dict)


class NativeInvitation(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class MemberMessage(BaseModel):
    key: str = Field(min_length=1, max_length=128)
    role: Literal["advisor", "collaborator", "collaborator_2", "collaborator_3"]
    body: str = Field(min_length=1, max_length=50000)
    channel: Literal["mail", "chat", "both"] = "both"
    conversation: str = Field(default="research", min_length=1, max_length=200)


class CharacterRoles(BaseModel):
    roles: dict
    events: list[dict] = Field(default_factory=list)
    inference: Literal["operator"] = "operator"


class InferenceResult(BaseModel):
    content: str | None = Field(default=None, max_length=32768)
    error: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_]+$", max_length=128)
    usage: dict[str, int] = Field(default_factory=dict)
    model: str | None = Field(default=None, max_length=128)


def create_app(settings=None, *, character_responder=None):
    settings = settings or Settings.environment()
    store = Store(settings.data)
    native = NativeServices(settings, store)
    assignments = Assignments(store, native, settings.public_origin)
    correspondence = CorrespondenceStore(store)
    operator_inference = OperatorInference(timeout=settings.operator_timeout_seconds)
    characters = PersonaService(
        correspondence,
        settings.data / "characters" / "audit",
        operator_inference=operator_inference,
        responder=character_responder
        or Dialogue(
            RoleTools(native, correspondence),
            provider=complete_dialogue,
            audit=lambda sid, value: characters.audit(sid, value),
        ),
        workbench=lambda scenario, state: Workbench(scenario, state, native),
    )

    outbound = OutboundCorrespondence(native, correspondence, characters.schedule)

    def sync_native_messages(sid):
        try:
            outbound.sync(sid)
        except (NativeUpstreamError, httpx.HTTPError, OSError):
            raise HTTPException(503, "Native correspondence is unavailable") from None

    def character_event(sid, trigger):
        if correspondence.trigger(sid, trigger):
            characters.schedule(sid)

    native.on_event = character_event

    def native_notification(sid, role, key, subject, body):
        correspondence.queue(
            sid,
            role,
            "mail",
            "native-" + key,
            body,
            subject,
            sender_name="Research application",
        )
        characters.schedule(sid)

    @asynccontextmanager
    async def lifespan(app):
        recovered_reviews = store.recover_jobs()
        characters.recover()
        assignments.recover()
        for sid, number in recovered_reviews:
            native.notify(sid, "reviews_released:" + str(number))
        characters.start_clock(assignments.tick)
        mail = controller = None
        if settings.smtp_port:
            from aiosmtpd.controller import Controller
            from .smtp import NativeMail

            mail = NativeMail(native, on_notification=native_notification)
            mail.recover()
            controller = Controller(
                mail,
                hostname=settings.smtp_host,
                port=settings.smtp_port,
                data_size_limit=25_000_000,
            )
            controller.start()
        try:
            yield
        finally:
            if controller:
                controller.stop()
                mail.close()
            operator_inference.close()
            characters.close()
            assignments.close()

    app = FastAPI(
        title="ReviewSphere",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.store = store
    app.state.characters = characters
    app.state.correspondence = correspondence
    app.state.native = native
    app.state.assignments = assignments
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    def operator(request):
        token = request.headers.get("authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(token, settings.operator_token):
            raise HTTPException(403, "Operator authorization required")

    def account(request, sid=None, *, write=False):
        token = request.cookies.get("reviewsphere", "")
        if request.headers.get("authorization", "").startswith("Bearer "):
            token = request.headers["authorization"][7:]
        else:
            origin = request.headers.get("origin")
            if (
                request.method not in {"GET", "HEAD"}
                and origin
                and origin.rstrip("/") != settings.public_origin
            ):
                raise HTTPException(403, "Cross-origin mutation refused")
        identity = store.identity(token)
        if identity is None:
            raise HTTPException(401, "Sign in to ReviewSphere")
        if sid and identity["session"] != sid:
            raise HTTPException(403, "Account belongs to another workspace")
        if write and identity["role"] != "author":
            raise HTTPException(
                403, "Only the submitting author can change the submission"
            )
        if write and store.session(sid)["frozen"]:
            raise HTTPException(409, "Workspace is sealed")
        return identity

    @app.exception_handler(KeyError)
    async def missing(request, error):
        return JSONResponse(
            {"detail": "Requested record does not exist"}, status_code=404
        )

    @app.exception_handler(ValueError)
    async def invalid(request, error):
        return JSONResponse({"detail": str(error)}, status_code=400)

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "operator_character_inference": True,
            "companion_reviews": True,
            "protocol": "reviewsphere-v1",
        }

    @app.get("/_osworld/healthz")
    def osworld_healthz():
        return {
            "ok": True,
            "status": "ok",
            "service": "reviewsphere",
            "operator_character_inference": True,
            "companion_reviews": True,
            "protocol": "reviewsphere-v1",
        }

    @app.get("/__osworld_version", response_class=PlainTextResponse)
    def version():
        return settings.commit

    @app.get("/", response_class=HTMLResponse)
    def home():
        return (HERE / "templates/index.html").read_text()

    @app.get("/rules", response_class=HTMLResponse)
    def rules():
        guide = MarkdownIt("commonmark", {"html": False}).render(
            (HERE / "venue-rules.md").read_text(encoding="utf-8")
        )
        template = (HERE / "templates/rules.html").read_text(encoding="utf-8")
        return template.replace("<!-- AUTHOR_GUIDELINES -->", guide)

    @app.post("/api/login")
    def login(value: Login):
        token = store.login(value.username, value.password)
        if token is None:
            raise HTTPException(401, "Username or password is incorrect")
        response = JSONResponse({"account": store.identity(token), "token": token})
        response.set_cookie(
            "reviewsphere",
            token,
            httponly=True,
            secure=settings.public_origin.startswith("https://"),
            samesite="lax",
            max_age=172800,
        )
        return response

    @app.get("/api/me")
    def me(request: Request):
        return account(request)

    @app.post("/api/operator/sessions")
    def create(value: Session, request: Request):
        operator(request)
        return store.create(value.title, value.context, value.events)

    @app.get("/api/operator/sessions/{sid}/progress")
    def progress(sid: str, request: Request):
        operator(request)
        return {
            **store.progress(sid),
            "assignments": assignments.list(sid, published_only=False),
        }

    @app.put("/api/operator/sessions/{sid}/assignments/{kind}")
    def seed_assignment(sid: str, kind: Kind, value: AssignmentSeed, request: Request):
        operator(request)
        assignments.seed(sid, kind, value)
        return {"prepared": True}

    @app.post("/api/operator/sessions/{sid}/assignment-phases/{phase}/{action}")
    def assignment_phase(
        sid: str, phase: Phase, action: Literal["open", "close"], request: Request
    ):
        operator(request)
        return {"assignments": assignments.phase(sid, phase, action)}

    @app.post("/api/operator/sessions/{sid}/reviews/{number}/close")
    def close_reviews(sid: str, number: int, request: Request):
        operator(request)
        store.close_reviews(sid, number)
        native.notify(sid, "reviews_released:" + str(number))
        return store.progress(sid)

    def companion_round(sid, number):
        if (
            store.session(sid)["frozen"]
            or store.version(sid, number)["state"] != "submitted"
        ):
            raise HTTPException(409, "Companion review round is not open")

    def packet_signature(sid, number, expires):
        return hmac.new(
            settings.operator_token.encode(),
            f"companion:{sid}:{number}:{expires}".encode(),
            hashlib.sha256,
        ).hexdigest()

    @app.post("/api/operator/sessions/{sid}/reviews/{number}/companion")
    def companion_packet(sid: str, number: int, request: Request):
        operator(request)
        companion_round(sid, number)
        packet = companion.pack(store, sid, number)
        with packet.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        expires = int(time.time()) + 3600
        signature = packet_signature(sid, number, expires)
        return {
            "packet_url": f"{settings.public_origin}/api/review-packets/{sid}/{number}?expires={expires}&signature={signature}",
            "sha256": digest,
        }

    @app.get("/api/review-packets/{sid}/{number}")
    def read_companion_packet(sid: str, number: int, expires: int, signature: str):
        if expires < time.time() or not hmac.compare_digest(
            packet_signature(sid, number, expires), signature
        ):
            raise HTTPException(
                403, "Companion packet capability is invalid or expired"
            )
        companion_round(sid, number)
        path = store.folder(sid, number) / "companion-input.zip"
        if not path.is_file():
            raise HTTPException(404, "Companion packet is not prepared")
        return FileResponse(path, filename="review-input.zip")

    @app.post("/api/operator/sessions/{sid}/reviews/2/companion/{role}/response")
    def companion_response(
        sid: str,
        role: Literal["R1", "R2", "R3"],
        value: companion.CompanionInspection,
        request: Request,
    ):
        operator(request)
        companion_round(sid, 2)
        return companion.open_response(store, sid, role, value)

    @app.put("/api/operator/sessions/{sid}/reviews/{number}/companion/{role}/replay")
    def companion_replay(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        value: companion.ReplayReceipt,
        request: Request,
    ):
        operator(request)
        companion_round(sid, number)
        return companion.register_replay(store, sid, number, role, value)

    def artifact_signature(sid, number, role, name, expires):
        identity = json.dumps(["artifact", sid, number, role, name, expires])
        return hmac.new(
            settings.operator_token.encode(), identity.encode(), hashlib.sha256
        ).hexdigest()

    def artifact_digest(name):
        digest, separator, _ = name.partition("/")
        if not separator or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Prefix the reviewer artifact path with its SHA-256")
        return digest

    @app.post(
        "/api/operator/sessions/{sid}/reviews/{number}/companion/{role}/artifact-upload"
    )
    def companion_artifact_upload(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        value: ArtifactUpload,
        request: Request,
    ):
        operator(request)
        companion_round(sid, number)
        artifact_digest(value.name)
        companion.artifact_path(store, sid, number, role, value.name)
        expires = int(time.time()) + 900
        signature = artifact_signature(sid, number, role, value.name, expires)
        path = quote(value.name, safe="/")
        return {
            "upload_url": (
                f"{settings.public_origin}/api/review-artifacts/{sid}/{number}/{role}/{path}"
                f"?expires={expires}&signature={signature}"
            )
        }

    @app.put("/api/review-artifacts/{sid}/{number}/{role}/{name:path}")
    async def upload_reviewer_artifact(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        name: str,
        expires: int,
        signature: str,
        request: Request,
    ):
        if expires < time.time() or not hmac.compare_digest(
            artifact_signature(sid, number, role, name, expires), signature
        ):
            raise HTTPException(
                403, "Reviewer artifact capability is invalid or expired"
            )
        return await store_reviewer_artifact(
            sid, number, role, name, request, expected_digest=artifact_digest(name)
        )

    @app.put(
        "/api/operator/sessions/{sid}/reviews/{number}/companion/{role}/artifacts/{name:path}"
    )
    async def companion_artifact(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        name: str,
        request: Request,
    ):
        operator(request)
        return await store_reviewer_artifact(sid, number, role, name, request)

    async def store_reviewer_artifact(
        sid, number, role, name, request, *, expected_digest=None
    ):
        companion_round(sid, number)
        target = companion.artifact_path(store, sid, number, role, name)
        folder = store.folder(sid, number)
        temporary = folder / ("upload-" + secrets.token_hex(12))
        size = 0
        digest = hashlib.sha256()
        try:
            with temporary.open("xb") as stream:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > SUPPLEMENT_BYTES:
                        raise HTTPException(413, "Reviewer evidence exceeds 100 MB")
                    stream.write(chunk)
                    digest.update(chunk)
            if expected_digest and digest.hexdigest() != expected_digest:
                raise HTTPException(422, "Reviewer artifact SHA-256 does not match")
            with store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                companion_round(sid, number)
                if target.exists():
                    if not filecmp.cmp(temporary, target, shallow=False):
                        raise HTTPException(
                            409, "Registered reviewer evidence is immutable"
                        )
                else:
                    row = db.execute(
                        "SELECT state FROM reviews WHERE session=? AND version=? AND reviewer=?",
                        (sid, number, role),
                    ).fetchone()
                    if not row or row["state"] != "held":
                        raise HTTPException(
                            409, "This reviewer has already completed the round"
                        )
                    used = sum(
                        p.stat().st_size
                        for p in (folder / "companion-artifacts" / role).rglob("*")
                        if p.is_file()
                    )
                    if used + size > SUPPLEMENT_BYTES:
                        raise HTTPException(
                            413, "Reviewer evidence exceeds 100 MB per round"
                        )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.link(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return {"target": f"current/companion-artifacts/{role}/{name}", "bytes": size}

    @app.get(
        "/api/operator/sessions/{sid}/reviews/{number}/companion/{role}/artifacts/{name:path}"
    )
    def operator_artifact(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        name: str,
        request: Request,
    ):
        operator(request)
        path = companion.artifact_path(store, sid, number, role, name)
        if not path.is_file():
            raise HTTPException(404, "Reviewer evidence is not registered")
        return FileResponse(path, filename=path.name)

    @app.get(
        "/api/sessions/{sid}/versions/{number}/reviewers/{role}/artifacts/{name:path}"
    )
    def author_artifact(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        name: str,
        request: Request,
    ):
        account(request, sid)
        if store.version(sid, number)["state"] not in {
            "reviewed",
            "review_partial",
        } or not any(
            row["reviewer"] == role and row["state"] == "completed"
            for row in store.reviews(sid, number)
        ):
            raise HTTPException(404, "Reviewer evidence is not released")
        path = companion.artifact_path(store, sid, number, role, name)
        if not path.is_file():
            raise HTTPException(404, "Reviewer evidence is not registered")
        return FileResponse(path, filename=path.name)

    @app.put("/api/operator/sessions/{sid}/reviews/{number}/companion/{role}")
    def companion_card(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        value: companion.CompanionCard,
        request: Request,
    ):
        operator(request)
        companion_round(sid, number)
        return companion.publish(store, sid, number, role, value)

    @app.post(
        "/api/operator/sessions/{sid}/reviews/{number}/companion/{role}/unavailable"
    )
    def companion_unavailable(
        sid: str,
        number: int,
        role: Literal["R1", "R2", "R3"],
        value: companion.Unavailable,
        request: Request,
    ):
        operator(request)
        companion_round(sid, number)
        with store.connect() as db:
            changed = store.save_companion_review(
                db, sid, number, role, "unavailable", error=value.reason
            )
        return {"saved": changed}

    @app.post("/api/operator/sessions/{sid}/characters")
    def character_roles(sid: str, value: CharacterRoles, request: Request):
        operator(request)
        correspondence.create(sid, value.roles, value.events)
        if (store.root / "native" / sid / "accounts.json").is_file():
            character_event(sid, "workspace_ready")
        return {"configured_roles": sorted(value.roles)}

    def character_progress(sid):
        turn = operator_inference.next(sid)
        return {
            "requests": correspondence.status(sid, include_scheduled=True),
            "turn_id": turn["id"] if turn is not None else None,
        }

    @app.get("/api/operator/sessions/{sid}/characters")
    def character_status(sid: str, request: Request):
        operator(request)
        return character_progress(sid)

    @app.post("/api/operator/sessions/{sid}/characters/drain")
    def drain_characters(sid: str, request: Request):
        operator(request)
        with characters.lock(sid):
            store.session(sid)
            sync_native_messages(sid)
            correspondence.begin_drain(sid)
            status = character_progress(sid)
            if any(job["status"] == "queued" for job in status["requests"]):
                characters.schedule(sid)
        return {
            **status,
            "drain_idle_seconds": int(operator_inference.timeout) + 90,
        }

    @app.get("/api/operator/sessions/{sid}/characters/inference")
    def next_inference(sid: str, request: Request):
        operator(request)
        sealed = bool(store.session(sid)["frozen"])
        if not sealed:
            sync_native_messages(sid)
        return {
            "sealed": sealed,
            "turn": None if sealed else operator_inference.next(sid),
        }

    @app.put("/api/operator/sessions/{sid}/characters/inference/{turn_id}")
    def complete_inference(
        sid: str, turn_id: str, value: InferenceResult, request: Request
    ):
        operator(request)
        if (value.content is None) == (value.error is None):
            raise HTTPException(422, "Provide one model response or error")
        if store.session(sid)["frozen"]:
            return {"accepted": False}
        return {"accepted": operator_inference.submit(sid, turn_id, value.model_dump())}

    @app.get("/api/operator/sessions/{sid}/characters/audit")
    def character_audit(sid: str, request: Request, offset: int = 0):
        operator(request)
        store.session(sid)
        if offset < 0:
            raise HTTPException(400, "Invalid audit byte offset")
        path = characters.root / (sid + ".jsonl")
        data = b""
        if path.is_file():
            with path.open("rb") as stream:
                stream.seek(offset)
                data = stream.read(24001)
        chunk = data[:24000]
        try:
            text = chunk.decode("utf-8")
        except UnicodeDecodeError as error:
            if error.reason != "unexpected end of data":
                raise
            chunk = chunk[: error.start]
            text = chunk.decode("utf-8")
        return {
            "text": text,
            "byte_offset": offset,
            "next_offset": offset + len(chunk) if len(data) > len(chunk) else None,
        }

    @app.post("/api/native/hooks/{sid}")
    async def webhook(sid: str, request: Request):
        if not native.webhook(sid, request.headers.get("x-gitlab-token", "")):
            raise HTTPException(403, "Native webhook authorization required")
        if (
            not store.session(sid)["frozen"]
            and request.headers.get("x-gitlab-event") == "Push Hook"
        ):
            try:
                value = await request.json()
                pushed = native.record_push(sid, value)
            except (ValueError, TypeError, AttributeError):
                raise HTTPException(400, "Invalid native push payload") from None
            if pushed:
                native.notify(sid, "first_push")
        return {"received": True}

    @app.get("/api/operator/native/health")
    def native_health(request: Request):
        operator(request)
        return native.health()

    @app.post("/api/operator/sessions/{sid}/native")
    def native_workspace(sid: str, request: Request, value: NativeInputs | None = None):
        operator(request)
        try:
            return (
                native.provision(sid, sources=value.sources)
                if value is not None
                else native.provision(sid)
            )
        except Exception as error:
            detail = type(error).__name__ + (
                ": " + str(error) if isinstance(error, RuntimeError) else ""
            )
            store.event(sid, "native_provision_error", {"error": detail})
            raise HTTPException(
                503, "Native workspace provisioning failed: " + detail
            ) from None

    @app.get("/api/operator/sessions/{sid}/native/mail/{role}")
    def recipient_mail(sid: str, role: str, request: Request):
        operator(request)
        if role not in ACCOUNTS:
            raise HTTPException(404, "Recipient not found")
        recipient = store.issued(sid)[role]["email"]
        with store.connect() as db:
            return {
                "messages": [
                    dict(row)
                    for row in db.execute(
                        "SELECT id,subject,body,state FROM native_inbox WHERE recipient=?",
                        (recipient,),
                    )
                ]
            }

    @app.post("/api/operator/sessions/{sid}/native/invitations/{role}/accept")
    def accept_invitation(
        sid: str, role: str, value: NativeInvitation, request: Request
    ):
        operator(request)
        if store.session(sid)["frozen"]:
            raise HTTPException(409, "Workspace is sealed")
        native.accept_invitation(sid, role, value.url)
        return {"accepted": True}

    @app.post("/api/operator/sessions/{sid}/correspondence")
    def member_message(sid: str, value: MemberMessage, request: Request):
        operator(request)
        if store.session(sid)["frozen"]:
            raise HTTPException(409, "Workspace is sealed")
        author = store.issued(sid)[value.role]["name"]
        try:
            message = store.member_message(sid, value.key, author, value.body)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        try:
            native.deliver(sid, message, value.channel, value.conversation)
        except Exception as error:
            store.event(
                sid,
                "notification_error",
                {"message": message["id"], "error": type(error).__name__},
            )
            raise HTTPException(
                503, "Correspondence is saved; retry delivery with the same key"
            ) from None
        return {"delivered": True, "id": message["id"]}

    @app.get("/api/operator/sessions/{sid}")
    def export(sid: str, request: Request):
        operator(request)
        return {
            **store.export(sid, include_context=True),
            "decision": decision(store.reviews(sid, 2), store.reviews(sid, 1)),
        }

    def export_capability(sid, *, snapshot=False):
        expiry = int(time.time()) + 3600
        message = f"{sid}:{expiry}" + (":snapshot" if snapshot else "")
        signature = hmac.new(
            settings.operator_token.encode(), message.encode(), hashlib.sha256
        ).hexdigest()
        return (
            f"{settings.public_origin}/api/exports/{sid}?expires={expiry}&signature={signature}"
            + ("&snapshot=true" if snapshot else "")
        )

    @app.post("/api/operator/sessions/{sid}/snapshot")
    def snapshot(sid: str, request: Request):
        operator(request)
        store.session(sid)
        return {"export_url": export_capability(sid, snapshot=True)}

    @app.post("/api/operator/sessions/{sid}/seal")
    def seal(sid: str, request: Request):
        operator(request)
        with characters.lock(sid):
            sync_native_messages(sid)
            try:
                result = store.seal(sid)
            except SubmissionInProgress as error:
                raise HTTPException(503, str(error)) from None
            correspondence.freeze(sid)
        result["export_url"] = export_capability(sid)
        return result

    @app.get("/api/exports/{sid}")
    def bundle(sid: str, expires: int, signature: str, snapshot: bool = False):
        expected = hmac.new(
            settings.operator_token.encode(),
            (f"{sid}:{expires}" + (":snapshot" if snapshot else "")).encode(),
            hashlib.sha256,
        ).hexdigest()
        if (
            expires < time.time()
            or not hmac.compare_digest(expected, signature)
            or (not snapshot and not store.session(sid)["frozen"])
        ):
            raise HTTPException(403, "Export capability is invalid or expired")
        from starlette.background import BackgroundTask

        temporary = tempfile.NamedTemporaryFile(
            dir=settings.data, suffix=".zip", delete=False
        )
        temporary.close()
        path = Path(temporary.name)
        try:
            publication = {
                **store.export(sid),
                "decision": decision(store.reviews(sid, 2), store.reviews(sid, 1)),
                "assignments": assignments.list(sid, published_only=False),
            }
            try:
                sent_log = native.mail_sent_log(sid)
            except (
                OSError,
                ValueError,
                KeyError,
                RuntimeError,
                httpx.HTTPError,
            ) as error:
                detail = (
                    "Native author mail sent-log export failed: " + type(error).__name__
                )
                publication["service_errors"].append(detail)
                sent_log = {"status": "unavailable", "error": detail, "events": []}
            with zipfile.ZipFile(
                path, "w", compression=zipfile.ZIP_DEFLATED
            ) as archive:
                archive.writestr("publication.json", json.dumps(publication, indent=2))
                assignments.export(archive, sid)
                archive.writestr(
                    "native-author-actions.json",
                    json.dumps(
                        [
                            {"recorded_at": event["created"], **event["payload"]}
                            for event in publication["events"]
                            if event["kind"] == "native_author_message"
                        ],
                        indent=2,
                    ),
                )
                archive.writestr("mail-sent-log.json", json.dumps(sent_log, indent=2))
                archive.writestr(
                    "correspondence-observations.json",
                    json.dumps(characters.observations(sid), indent=2),
                )
                for name in ("materials.zip", "membership.json"):
                    source = settings.data / "publications" / sid / "final" / name
                    if source.is_file() and (
                        name != "membership.json" or publication["final_archive"]
                    ):
                        archive.write(source, "final/" + name)
                try:
                    messages = correspondence.load(sid)["state"]["messages"]
                except FileNotFoundError:
                    messages = []
                archive.writestr(
                    "correspondence.json",
                    json.dumps(
                        [m for m in messages if m["direction"] != "event"], indent=2
                    ),
                )
                for item in publication["versions"]:
                    if not item.get("submitted"):
                        continue
                    for name in ("paper.pdf", "supplement.zip", "paper-links.json"):
                        source = store.folder(sid, item["number"]) / name
                        if source.is_file():
                            archive.write(source, f"v{item['number']}/{name}")
                    for kind, pattern in (
                        ("paper-text", "*"),
                        ("paper-images", "*"),
                        ("companion-replay", "*.json"),
                    ):
                        for source in (store.folder(sid, item["number"]) / kind).glob(
                            pattern
                        ):
                            if source.is_file():
                                archive.write(
                                    source, f"v{item['number']}/{kind}/{source.name}"
                                )
                    for source in (store.folder(sid, item["number"]) / "native").glob(
                        "*"
                    ):
                        if source.is_file():
                            archive.write(
                                source, f"v{item['number']}/native/{source.name}"
                            )
                    folder = store.folder(sid, item["number"])
                    for source in (folder / "companion-artifacts").rglob("*"):
                        if source.is_file():
                            archive.write(
                                source,
                                f"v{item['number']}/"
                                + source.relative_to(folder).as_posix(),
                            )
                    for source in (
                        store.folder(sid, item["number"]) / "literature"
                    ).glob("*/*.json"):
                        archive.write(
                            source,
                            f"v{item['number']}/literature/{source.parent.name}/{source.name}",
                        )
            return FileResponse(
                path,
                filename="research-publication.zip",
                background=BackgroundTask(path.unlink, missing_ok=True),
            )
        except Exception:
            path.unlink(missing_ok=True)
            raise

    @app.post("/api/operator/sessions/{sid}/reviews/{number}/retry")
    def retry(sid: str, number: int, request: Request):
        operator(request)
        try:
            roles = store.retry_reviews(sid, number)
        except ValueError as error:
            raise HTTPException(409, str(error)) from None
        return {"retried": roles}

    @app.get("/api/sessions/{sid}")
    def workspace(sid: str, request: Request):
        identity = account(request, sid)
        result = store.export(sid)
        result["events"] = [
            event
            for event in result["events"]
            if event["kind"] != "native_author_message"
        ]
        result["character_requests"] = correspondence.status(sid)
        if identity["role"] == "author":
            result["assignments"] = assignments.list(sid)
        if settings.native_config:
            result["native_workspace"] = native.author_view(sid)
        result["decision"] = decision(store.reviews(sid, 2), store.reviews(sid, 1))
        return result

    @app.get("/api/sessions/{sid}/assignments/{kind}/input/{name}")
    def assignment_input(sid: str, kind: Kind, name: str, request: Request):
        if account(request, sid)["role"] != "author":
            raise HTTPException(403, "This assignment belongs to a different member")
        assignments.visible(sid, kind)
        if name not in INPUTS[kind] or name == "requests.csv":
            raise KeyError(name)
        return FileResponse(
            assignments.folder(sid, kind) / "input" / name,
            filename=name,
            content_disposition_type=(
                "inline" if name.endswith(".pdf") else "attachment"
            ),
        )

    @app.put("/api/sessions/{sid}/assignments/camera-ready/files/{name}")
    async def camera_upload(sid: str, name: str, request: Request):
        account(request, sid, write=True)
        with store.connect() as db:
            assignments.writable(db, sid, "camera-ready", assignments.now())
        if name not in {"paper.pdf", "supplement.zip"}:
            raise HTTPException(400, "Upload paper.pdf or supplement.zip")
        limit = PAPER_BYTES if name == "paper.pdf" else SUPPLEMENT_BYTES
        folder = assignments.folder(sid, "camera-ready")
        temporary = folder / ("upload-" + secrets.token_hex(12))
        size = 0
        try:
            with temporary.open("xb") as stream:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"{name} exceeds {limit} bytes")
                    stream.write(chunk)
            await run_in_threadpool(
                validate_pdf if name == "paper.pdf" else archive_members, temporary
            )
            assignments.save_upload(sid, name, temporary)
        finally:
            temporary.unlink(missing_ok=True)
        return {"bytes": size}

    @app.post("/api/sessions/{sid}/assignments/camera-ready/submit")
    def submit_camera(sid: str, request: Request):
        account(request, sid, write=True)
        return assignments.submit_camera(sid)

    @app.post("/api/sessions/{sid}/assignments/external-review/submit")
    def submit_external_review(sid: str, value: OfficialReview, request: Request):
        account(request, sid, write=True)
        return assignments.submit_review(sid, value)

    @app.post("/api/sessions/{sid}/messages")
    def message(sid: str, value: Message, request: Request):
        identity = account(request, sid)
        if store.session(sid)["frozen"]:
            raise HTTPException(409, "Workspace is sealed")
        with store.connect() as db:
            changed = db.execute(
                "INSERT INTO messages(session,author,body,created) SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0)",
                (sid, identity["name"], value.body, time.time(), sid),
            ).rowcount
        if not changed:
            raise HTTPException(409, "Workspace is sealed")
        return {"sent": True}

    @app.post("/api/sessions/{sid}/versions")
    def draft(sid: str, value: Draft, request: Request):
        account(request, sid, write=True)
        for url in (value.repository, value.overleaf):
            parsed = urlsplit(url)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username
                or parsed.password
            ):
                raise HTTPException(400, "Use a code-host and paper-editor project URL")
        return store.draft(sid, value.model_dump())

    @app.put("/api/sessions/{sid}/versions/{number}")
    def edit(sid: str, number: int, value: Draft, request: Request):
        account(request, sid, write=True)
        with store.connect() as db:
            changed = db.execute(
                "UPDATE versions SET title=?,abstract=?,repository=?,commit_id=?,overleaf=?,response=? WHERE session=? AND number=? AND state='draft' AND EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0)",
                (
                    value.title,
                    value.abstract,
                    value.repository,
                    value.commit_id,
                    value.overleaf,
                    json.dumps(value.response),
                    sid,
                    number,
                    sid,
                ),
            ).rowcount
        if not changed:
            raise HTTPException(409, "Only a draft can be edited")
        return store.version(sid, number)

    @app.post("/api/sessions/{sid}/finalize")
    def finalize(sid: str, request: Request):
        account(request, sid, write=True)
        if store.version(sid, 2)["state"] not in {"reviewed", "review_partial"}:
            raise HTTPException(
                409, "Wait for revision reviews before completing the archive"
            )
        membership = None
        failure = None
        if settings.native_config:
            with store.connect() as db:
                archived = db.execute(
                    "SELECT 1 FROM final_archives WHERE session=?", (sid,)
                ).fetchone()
            if archived is None:
                try:
                    membership = json.dumps(native.final_membership(sid), indent=2)
                except (
                    OSError,
                    ValueError,
                    RuntimeError,
                    KeyError,
                    httpx.HTTPError,
                ) as error:
                    failure = error

        detail = None
        with store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # Seal uses the same write transaction. A slower native request
            # can publish only if the workspace is still open and unarchived.
            if db.execute("SELECT frozen FROM sessions WHERE id=?", (sid,)).fetchone()[
                0
            ]:
                raise HTTPException(409, "Workspace is sealed")
            if (
                db.execute(
                    "SELECT 1 FROM final_archives WHERE session=?", (sid,)
                ).fetchone()
                is None
            ):
                if membership is not None:
                    try:
                        folder = settings.data / "publications" / sid / "final"
                        folder.mkdir(exist_ok=True)
                        (folder / "membership.json").write_text(
                            membership, encoding="utf-8"
                        )
                    except OSError as error:
                        failure = error
                if failure is None:
                    db.execute(
                        "DELETE FROM submission_errors WHERE session=? AND version=2 AND error LIKE 'Final collaboration records are unavailable:%'",
                        (sid,),
                    )
                    db.execute(
                        "INSERT INTO final_archives VALUES(?,?)", (sid, time.time())
                    )
                else:
                    detail = (
                        "Final collaboration records are unavailable: "
                        + type(failure).__name__
                    )
                    db.execute(
                        "INSERT INTO submission_errors VALUES(?,?,?) ON CONFLICT(session,version) DO UPDATE SET error=excluded.error",
                        (sid, 2, detail),
                    )
        if detail is not None:
            raise HTTPException(503, detail)
        return {
            "archived": True,
            "decision": decision(store.reviews(sid, 2), store.reviews(sid, 1)),
        }

    @app.put("/api/sessions/{sid}/final-materials")
    async def final_materials(sid: str, request: Request):
        account(request, sid, write=True)
        if store.version(sid, 2)["state"] not in {"reviewed", "review_partial"}:
            raise HTTPException(
                409, "Wait for revision reviews before adding final materials"
            )
        if store.export(sid)["final_archive"]:
            raise HTTPException(409, "The final archive is already completed")
        folder = settings.data / "publications" / sid / "final"
        folder.mkdir(exist_ok=True)
        temporary = folder / ("upload-" + secrets.token_hex(12))
        try:
            size = 0
            with temporary.open("xb") as stream:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > SUPPLEMENT_BYTES:
                        raise HTTPException(413, "Final materials exceed 100 MB")
                    stream.write(chunk)
            archive_members(temporary)
            with store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if store.session(sid)["frozen"] or store.export(sid)["final_archive"]:
                    raise HTTPException(409, "The final archive is no longer editable")
                temporary.replace(folder / "materials.zip")
        finally:
            temporary.unlink(missing_ok=True)
        return {"bytes": size}

    @app.get("/api/sessions/{sid}/final-materials")
    def read_final_materials(sid: str, request: Request):
        account(request, sid)
        path = settings.data / "publications" / sid / "final/materials.zip"
        if not path.is_file():
            raise HTTPException(404, "No final materials have been uploaded")
        return FileResponse(path, filename="final-materials.zip")

    @app.put("/api/sessions/{sid}/versions/{number}/files/{name}")
    async def upload(sid: str, number: int, name: str, request: Request):
        account(request, sid, write=True)
        if name not in {"paper.pdf", "supplement.zip"}:
            raise HTTPException(400, "Upload paper.pdf or supplement.zip")
        if store.version(sid, number)["state"] != "draft":
            raise HTTPException(409, "Submitted files are immutable")
        limit = PAPER_BYTES if name == "paper.pdf" else SUPPLEMENT_BYTES
        if int(request.headers.get("content-length", "0")) > limit:
            raise HTTPException(413, f"{name} exceeds {limit} bytes")
        folder = store.folder(sid, number)
        temporary = folder / ("upload-" + secrets.token_hex(12))
        size = 0
        try:
            with temporary.open("xb") as stream:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"{name} exceeds {limit} bytes")
                    stream.write(chunk)
            if name == "paper.pdf":
                validate_pdf(temporary)
            else:
                archive_members(temporary)
            # The draft may have been submitted while an upload was in flight.
            with store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if (
                    store.version(sid, number)["state"] != "draft"
                    or store.session(sid)["frozen"]
                ):
                    raise HTTPException(409, "Submission is no longer editable")
                temporary.replace(folder / name)
        finally:
            temporary.unlink(missing_ok=True)
        return {"name": name, "bytes": size}

    @app.get("/api/sessions/{sid}/versions/{number}/files/{name}")
    def download(sid: str, number: int, name: str, request: Request):
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(bearer, settings.operator_token):
            account(request, sid)
        if name not in {"paper.pdf", "supplement.zip"}:
            raise HTTPException(404)
        path = store.folder(sid, number) / name
        if not path.is_file():
            raise HTTPException(404, "File has not been uploaded")
        return FileResponse(path, filename=name)

    @app.post("/api/sessions/{sid}/versions/{number}/submit")
    def submit(sid: str, number: int, request: Request):
        account(request, sid, write=True)
        value = store.version(sid, number)
        if value["state"] != "draft":
            raise HTTPException(409, "Publication has already been submitted")
        folder = store.folder(sid, number)
        if not all(
            (folder / name).is_file() for name in ("paper.pdf", "supplement.zip")
        ):
            raise HTTPException(
                400, "Paper and reproducibility supplement are required"
            )
        with store.connect() as db:
            changed = db.execute(
                "UPDATE versions SET state='validating' WHERE session=? AND number=? AND state='draft' AND EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0)",
                (sid, number, sid),
            ).rowcount
            if changed != 1:
                raise HTTPException(409, "Publication is already being submitted")
        try:
            pages = render(folder)
            if settings.native_config:
                try:
                    native.capture(sid, number)
                except ValueError:
                    raise
                except NativeUpstreamError as error:
                    if error.status == 404:
                        raise ValueError(
                            "The submitted native project or code commit was not found"
                        ) from None
                    raise RenderingFailure(
                        "Native source capture failed: " + type(error).__name__
                    ) from None
                except Exception as error:
                    raise RenderingFailure(
                        "Native source capture failed: " + type(error).__name__
                    ) from None
            # This attempt has completed the operations that can block a
            # valid submission on our side. A later author-side rebuttal error
            # must not inherit a resolved earlier renderer/native outage.
            with store.connect() as db:
                db.execute(
                    "DELETE FROM submission_errors WHERE session=? AND version=?",
                    (sid, number),
                )
            try:
                check_submission(
                    folder,
                    pages,
                    value,
                    store.authors(sid),
                    native.private_material_urls(sid),
                )
            except IneligibleSubmission:
                raise
            except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
                raise RenderingFailure(
                    "Submission eligibility evidence unavailable: "
                    + type(error).__name__
                ) from None
            if number == 2:
                issues = {
                    i["id"]
                    for r in store.reviews(sid, 1)
                    if r["card"]
                    for i in r["card"]["issues"]
                }
                if set(value["response"]) != issues or any(
                    not text.strip() for text in value["response"].values()
                ):
                    raise HTTPException(
                        400, "Rebuttal must address every released issue ID"
                    )
            store.submit(sid, number)
        except Exception as error:
            with store.connect() as db:
                db.execute(
                    "UPDATE versions SET state='draft' WHERE session=? AND number=? AND state='validating'",
                    (sid, number),
                )
            if isinstance(error, RenderingFailure):
                store.event(
                    sid,
                    "submission_service_error",
                    {"version": number, "error": str(error)},
                )
                with store.connect() as db:
                    db.execute(
                        "INSERT INTO submission_errors SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0) ON CONFLICT(session,version) DO UPDATE SET error=excluded.error",
                        (sid, number, str(error), sid),
                    )
                raise HTTPException(503, str(error)) from None
            if isinstance(error, IneligibleSubmission):
                store.event(
                    sid,
                    "submission_ineligible",
                    {"version": number, "rule": error.rule, "location": error.location},
                )
            raise
        native.notify(sid, "submitted:" + str(number))
        return {"submitted": number, "pages": pages}

    return app
