"""Isolated extension of the pinned OSWorld TeamChat/Slack application."""

import asyncio
import hashlib
import hmac
import json
import os
import re
import sys
import zipfile
import shutil
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from lxml import etree

from .campus_support import Bindings, frontend_path, required_path, site_root

BINDINGS = Bindings.from_env()
HERE = Path(__file__).resolve().parent
STATE_DIR = BINDINGS.state_root / "slack"
STATE_DIR.mkdir(parents=True, exist_ok=True)
COOKIE = "westbridge_slack_v9"
os.environ.update(FILES_DIR=str(STATE_DIR / "files"), COOKIE_NAME=COOKIE)
os.environ.pop("OSWORLD_MARKET_DB", None)
BACKEND = site_root() / "backend"
sys.path.insert(0, str(BACKEND))
from app import main as upstream, file_store
from app.teamchat_service import TeamChatService
from .seed_workspace import IDENTITY, TEACHER, seed
from .durable_store import DurableStore

TOKEN_FILE = required_path("TEACHER_CONTROLLER_KEY_FILE")
TOKEN = TOKEN_FILE.read_text().strip()
if not TOKEN:
    raise ValueError("Controller key file is empty")
ATTEMPT = os.environ["TEACHER_ATTEMPT_ID"]
CLOCK = Path(
    os.environ.get(
        "TEACHER_EFFECTIVE_CLOCK", str(BINDINGS.state_root / "effective-time.sqlite3")
    )
)
clock = None


def project(ns, boot, native_event=None):
    global clock
    if not CLOCK.exists():
        return {"status": "unstarted", "admitted": False, "effective_ns": 0}
    if clock is None:
        clock = BINDINGS.clock_class()(CLOCK)
    if native_event is not None:
        return clock.at_native_event(ATTEMPT, ns, boot, native_event=native_event)
    return clock.at_native_event(ATTEMPT, ns, boot)


(STATE_DIR / "files").mkdir(exist_ok=True)
store = DurableStore(STATE_DIR / "workspace.sqlite3", clock_project=project)


class TeacherService(TeamChatService):
    async def _save(self, user_id, teamchat_state, note=None):
        native = {k: v for k, v in teamchat_state.items() if k != "scenarioNow"}
        return await super()._save(user_id, native, note)

    async def get_state(self, user_id):
        state, tc = await super().get_state(user_id)
        from datetime import datetime, timedelta, timezone

        p = project(__import__("time").monotonic_ns(), store.boot_id)
        tc["scenarioNow"] = (
            datetime(2026, 10, 26, 8, tzinfo=timezone.utc)
            + timedelta(microseconds=p["effective_ns"] // 1000)
        ).isoformat()
        return state, tc

    async def send_message(
        self,
        user_id,
        conversation_id,
        conversation_type,
        content,
        attachments=None,
        mentions=None,
        thread_id=None,
    ):
        _, tc = await self.get_state(user_id)
        c = next((c for c in tc["channels"] if c["channelId"] == conversation_id), None)
        dm = next((d for d in tc["dms"] if d["dmId"] == conversation_id), None)
        members = (c or {}).get("members", (dm or {}).get("participants", []))
        if TEACHER not in members:
            raise HTTPException(403, "Join this conversation before sending a message")
        normalized = []
        for a in attachments or []:
            path = file_store.resolve_user_file(user_id, a["filename"])
            if not path or file_store.split_file_id(path.name) != a["id"]:
                raise HTTPException(404, "Uploaded attachment not found")
            if a["url"] != "/api/files/" + path.name:
                raise HTTPException(422, "Attachment must reference the uploaded file")
            normalized.append(
                {
                    **a,
                    "name": file_store.split_stored_name(path.name),
                    "size": file_store.format_file_size(path.stat().st_size),
                    "url": "/api/files/" + path.name,
                    "native_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
            )
        result = await super().send_message(
            user_id,
            conversation_id,
            conversation_type,
            content,
            normalized,
            mentions,
            thread_id,
        )
        _, tc = await self.get_state(user_id)
        result["teamchat"] = tc
        result["message"] = next(
            m
            for m in tc["messages"][conversation_id]
            if m["messageId"] == result["message"]["messageId"]
        )
        return result

    async def _own(self, user_id, cid, mid):
        _, tc = await self.get_state(user_id)
        m = next(
            (m for m in tc["messages"].get(cid, []) if m["messageId"] == mid), None
        )
        if not m:
            raise HTTPException(404, "Message not found")
        if m["senderId"] != TEACHER:
            raise HTTPException(403, "You can only edit or delete your own messages")

    async def edit_message(self, user_id, conversation_id, message_id, content):
        await self._own(user_id, conversation_id, message_id)
        return await super().edit_message(user_id, conversation_id, message_id, content)

    async def delete_message(self, user_id, conversation_id, message_id):
        await self._own(user_id, conversation_id, message_id)
        return await super().delete_message(user_id, conversation_id, message_id)


upstream.store = store
upstream.teamchat_service = TeacherService(store)
upstream.dynamic_events.set_store(store)
# The private workspace has no registered shared DM session or market service.
# Its external controller delivers through the authenticated native endpoints.

ARTIFACT_REGISTRY = Path(
    os.environ.get(
        "TEACHER_SLACK_ARTIFACT_REGISTRY",
        str(BINDINGS.material_root / "operator_private/slack_artifacts.json"),
    )
)


def registered_artifact(actor, artifact_id):
    if not ARTIFACT_REGISTRY.exists():
        raise HTTPException(409, "Registered artifact manifest is unavailable")
    registry = json.loads(ARTIFACT_REGISTRY.read_text())
    rows = registry.get("artifacts", registry.get("attachments", []))
    if isinstance(rows, dict):
        rows = [dict(v, id=k) for k, v in rows.items()]
    item = next((r for r in rows if r.get("id") == artifact_id), None)
    if not item or item.get("actor_id") != actor:
        raise HTTPException(403, "Artifact is not owned by this colleague")
    source = Path(item["source_path"]).resolve()
    if not source.is_relative_to(BINDINGS.material_root) or not source.is_file():
        raise HTTPException(
            403, "Artifact source is outside the public-materials batch"
        )
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != item["sha256"]:
        raise HTTPException(409, "Registered artifact source SHA changed")
    fid = "npc-artifact-" + digest[:24]
    filename = fid + "__" + file_store.sanitize_filename(item["filename"])
    dest = file_store.get_user_dir(IDENTITY, create=True) / filename
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
        raise HTTPException(409, "Native artifact bytes changed")
    if not dest.exists():
        temporary = dest.with_suffix(dest.suffix + ".stage")
        shutil.copyfile(source, temporary)
        os.replace(temporary, dest)
    mime = item.get("mime_type", "application/octet-stream")
    return dict(
        id=fid,
        name=item["filename"],
        size=file_store.format_file_size(dest.stat().st_size),
        url="/api/files/" + filename,
        type="image" if mime.startswith("image/") else "file",
        mimeType=mime,
        filename=filename,
        native_sha256=digest,
        source_artifact_id=artifact_id,
    )


store.attachment_resolver = registered_artifact

app = upstream.app
# Upstream SPA fallback is last. Insert controller routes before it.
spa = [r for r in app.router.routes if getattr(r, "path", None) == "/{full_path:path}"]
app.router.routes[:] = [r for r in app.router.routes if r not in spa]
mutation_lock = asyncio.Lock()


def controller(request):
    supplied = request.headers.get("authorization", "")
    if not hmac.compare_digest(supplied, "Bearer " + TOKEN):
        raise HTTPException(403, "Controller authorization required")


@app.middleware("http")
async def task_boundary(request, call_next):
    path = request.url.path
    if path.startswith("/api/controller"):
        try:
            controller(request)
        except HTTPException as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status_code)
    elif path.startswith(("/mcp", "/api/exchange")) or path in (
        "/api/state",
        "/api/dm-admin",
        "/api/info",
        "/api/docs",
        "/api/redoc",
        "/api/openapi.json",
    ):
        return JSONResponse(
            {
                "detail": "Experiment control plane is not available in this task workspace"
            },
            status_code=403,
        )
    elif path.startswith("/api/"):
        if request.query_params.get("cookie") not in (
            None,
            IDENTITY,
        ) or request.cookies.get(COOKIE) not in (None, IDENTITY):
            return JSONResponse(
                {"detail": "Workspace session does not match"}, status_code=403
            )
        # A local mock has one logged-in staff session. Files do not bootstrap it.
        if path.startswith("/api/files") and request.cookies.get(COOKIE) != IDENTITY:
            return JSONResponse(
                {"detail": "Sign in to the staff workspace first"}, status_code=403
            )
        if path.startswith("/api/files/npc-artifact-"):
            actual = file_store.resolve_user_file(IDENTITY, path.rsplit("/", 1)[-1])
            if not actual or not store.file_visible(actual):
                return JSONResponse(
                    {"detail": "Shared file not found"}, status_code=404
                )
        if (
            request.headers.get("content-length", "").isdigit()
            and int(request.headers["content-length"]) > 52 * 1024 * 1024
        ):
            return JSONResponse({"detail": "Upload exceeds 50 MB"}, status_code=413)
        cookies = request.headers.get("cookie", "")
        headers = [(k, v) for k, v in request.scope["headers"] if k != b"cookie"]
        headers.append((b"cookie", (cookies + "; " + COOKIE + "=" + IDENTITY).encode()))
        request.scope["headers"] = headers
    if (
        request.method in ("POST", "PUT", "PATCH", "DELETE")
        and path != "/api/controller/context"
    ):
        async with mutation_lock:
            response = await call_next(request)
    else:
        response = await call_next(request)
    if not path.startswith("/api/controller") and not path.startswith("/api/files"):
        response.set_cookie(
            COOKIE, IDENTITY, httponly=False, samesite="lax", max_age=30 * 86400
        )
    return response


@app.get("/api/controller/events", include_in_schema=False)
async def events(after: int = 0):
    if after < 0:
        raise HTTPException(422, "Cursor must be nonnegative")
    integrity = store.verify()
    rows = store.events(after)
    return {
        "schema": "westbridge.slack.events.v9",
        "events": rows,
        "cursor": rows[-1]["seq"] if rows else after,
        "integrity": integrity,
    }


@app.post("/api/controller/deliver", include_in_schema=False)
async def deliver(request: Request):
    if not project(__import__("time").monotonic_ns(), store.boot_id).get("admitted"):
        raise HTTPException(
            409, "Effective attempt is not admitted; delivery remains pending"
        )
    return {"receipt": await store.deliver(await request.json())}


@app.get("/api/controller/receipt", include_in_schema=False)
async def receipt(event_id: str):
    r = store.receipt(event_id)
    return {"receipt": r, "found": r is not None}


@app.get("/api/controller/snapshot", include_in_schema=False)
async def snapshot():
    state = await store.get_state(IDENTITY)
    return {
        "schema": "westbridge.slack.native-snapshot.v9",
        "state": state.model_dump(mode="json"),
        **store.verify(),
    }


def attachment_for_event(event, aid):
    a = next((a for a in event.get("attachments", []) if a.get("id") == aid), None)
    if not a:
        raise HTTPException(404, "No such committed attachment")
    path = file_store.resolve_user_file(IDENTITY, a["filename"])
    if not path or file_store.split_file_id(path.name) != aid:
        raise HTTPException(409, "Committed attachment bytes missing")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if not a.get("native_sha256") or digest != a["native_sha256"]:
        raise HTTPException(409, "Committed attachment bytes changed")
    return a, path, digest


def ppt_context(path):
    """Text from real OOXML; cached package thumbnail explicitly labelled as such.

    No invented screenshots and no claims about timing from text. A separate
    trusted renderer can augment this with native pages before detailed review.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    ns = {
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    }
    with zipfile.ZipFile(path) as z:
        infos = z.infolist()
        if len(infos) > 3000 or sum(i.file_size for i in infos) > 250 * 1024 * 1024:
            raise HTTPException(422, "PPT archive too large to inspect")
        slidefiles = sorted(
            (
                i.filename
                for i in infos
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", i.filename)
            ),
            key=lambda s: int(re.search(r"(\d+)\.xml", s)[1]),
        )
        slides = []
        for name in slidefiles:
            root = etree.fromstring(z.read(name), parser)
            slides.append(
                {
                    "slide": int(re.search(r"(\d+)\.xml", name)[1]),
                    "text": root.xpath("//a:t/text() | //m:t/text()", namespaces=ns),
                    "native_equation_count": len(
                        root.xpath("//m:oMath", namespaces=ns)
                    ),
                    "image_count": len(root.xpath('//*[local-name()="pic"]')),
                    "motion_behavior_count": len(
                        root.xpath('//*[local-name()="animMotion"]')
                    ),
                }
            )
        thumb = next(
            (
                i.filename
                for i in infos
                if i.filename
                in (
                    "docProps/thumbnail.jpeg",
                    "docProps/thumbnail.jpg",
                    "docProps/thumbnail.png",
                )
            ),
            None,
        )
        thumbnail = {
            "available": bool(thumb),
            "kind": "embedded-package-preview",
            "authoritative_for_current_slide_layout": False,
            "note": "The PPT package preview can be stale; do not infer exact current layout or animation from it.",
        }
        if thumb:
            thumbnail.update(
                member=thumb, sha256=hashlib.sha256(z.read(thumb)).hexdigest()
            )
        return {
            "slides": slides,
            "slide_count": len(slides),
            "thumbnail": thumbnail,
            "visual_claim_limit": "OOXML text is not playback evidence. No claims about constant speed, click order or masking from these counts.",
        }


@app.post("/api/controller/context", include_in_schema=False)
async def context(request: Request):
    req = await request.json()
    actor = req.get("actor_id")
    event, role = store.visible_event(
        req.get("event_uuid") or req.get("source_event_uuid"), actor
    )
    if req.get("role_id") not in (None, role):
        raise HTTPException(403, "Role does not match the native colleague identity")
    attachments = []
    for aid in event["attachment_ids"]:
        a, path, digest = attachment_for_event(event, aid)
        meta = dict(
            id=aid,
            path=str(path),
            filename=a["name"],
            mime=a.get("mimeType"),
            sha256=digest,
            version_sha=digest,
            upload_committed=True,
            native_message_id=event["message_id"],
            visible_to_role=True,
            released=True,
            bytes_url=f'/api/controller/attachment/{event["event_uuid"]}/{aid}',
        )
        if path.suffix.lower() == ".pptx":
            try:
                meta["presentation"] = ppt_context(path)
            except (
                zipfile.BadZipFile,
                etree.XMLSyntaxError,
                KeyError,
                ValueError,
            ) as e:
                meta["inspection_error"] = type(e).__name__
            if req.get("render_thumbnails") and "presentation" in meta:
                from .static_preview import render, PreviewInfrastructureError

                try:
                    preview = await asyncio.to_thread(
                        render,
                        path,
                        STATE_DIR / "rendered-drafts",
                        meta["presentation"]["slide_count"],
                    )
                except PreviewInfrastructureError as e:
                    raise HTTPException(503, str(e))
                meta["static_preview"] = preview
                for thumb in meta["static_preview"]["thumbnails"]:
                    thumb["bytes_url"] = (
                        f'/api/controller/thumbnail/{event["event_uuid"]}/{aid}/{thumb["slide"]}'
                    )
        attachments.append(meta)
    result = {
        "schema": "westbridge.slack.authorized-context.v9",
        "event_uuid": event["event_uuid"],
        "actor_id": actor,
        "attachments": attachments,
    }
    if role == "samira" and req.get("scope") in {"opening", "absence"}:
        runtime = json.loads(required_path("TEACHER_RUNTIME_CONFIG").read_text())
        code_root = Path(runtime["code_root"])
        if (
            runtime.get("schema") != "task2086.runtime.v2"
            or not code_root.is_absolute()
            or not (code_root / "runtime/__init__.py").is_file()
        ):
            raise HTTPException(503, "Current task runtime package is unavailable")
        sys.path.insert(0, str(code_root.resolve(strict=True)))
        from runtime.production.integration.moodle_adapter import native_cli

        key = (
            "course_snapshot" if req["scope"] == "opening" else "absence_study_snapshot"
        )
        query = {"op": key}
        if key == "absence_study_snapshot":
            query["role"] = role
        reply = await asyncio.to_thread(native_cli, query)
        if not isinstance(reply, dict) or key not in reply:
            raise HTTPException(503, "Native study snapshot is unavailable")
        snap = reply[key]
        if key == "course_snapshot" and snap is None:
            result[key] = None  # Native API: the new course has not been created yet.
        else:
            if not isinstance(snap, dict) or not snap:
                raise HTTPException(503, "Native study snapshot is unavailable")
            snap["snapshot_sha256"] = hashlib.sha256(
                json.dumps(
                    snap, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                ).encode()
            ).hexdigest()
            result[key] = snap
    return result


@app.get(
    "/api/controller/attachment/{event_uuid}/{attachment_id}", include_in_schema=False
)
async def controller_attachment(event_uuid: str, attachment_id: str):
    event = store.event(event_uuid)
    if not event:
        raise HTTPException(404, "Message not found")
    a, path, digest = attachment_for_event(event, attachment_id)
    return FileResponse(path, filename=a["name"], headers={"X-Content-SHA256": digest})


@app.get(
    "/api/controller/thumbnail/{event_uuid}/{attachment_id}/{slide}",
    include_in_schema=False,
)
async def controller_thumbnail(event_uuid: str, attachment_id: str, slide: int):
    event = store.event(event_uuid)
    if not event:
        raise HTTPException(404, "Message not found")
    a, path, digest = attachment_for_event(event, attachment_id)
    receipt = STATE_DIR / "rendered-drafts" / digest / "receipt.json"
    if not receipt.is_file():
        raise HTTPException(404, "No fresh static preview has been requested")
    facts = json.loads(receipt.read_text())
    thumb = next((t for t in facts["thumbnails"] if t["slide"] == slide), None)
    if not thumb:
        raise HTTPException(404, "Static page not rendered")
    png = Path(thumb["path"]).resolve()
    if (
        not png.is_relative_to(receipt.parent.resolve())
        or hashlib.sha256(png.read_bytes()).hexdigest() != thumb["sha256"]
    ):
        raise HTTPException(409, "Static preview bytes changed")
    return FileResponse(
        png, media_type="image/png", headers={"X-Content-SHA256": thumb["sha256"]}
    )


@app.get("/v9/avatars/{name}.svg", include_in_schema=False)
async def avatar(name: str):
    users = seed()["data"]["teamchat"]["users"]
    u = next((u for u in users if u["userId"] == name), None)
    if not u and name != "workspace":
        raise HTTPException(404, "Avatar not found")
    initials = (
        "W"
        if name == "workspace"
        else "".join(s[0] for s in u["displayName"].split())[:2]
    )
    if name in ("hannah", "owen", "eleanor"):
        initials = {"hannah": "HL", "owen": "OJ", "eleanor": "EH"}[name]
    colors = ["#39716c", "#67456f", "#7a5c33", "#3c6487", "#7d5350", "#586a3e"]
    color = colors[int(hashlib.sha256(name.encode()).hexdigest()[:4], 16) % len(colors)]
    return Response(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" rx="12" fill="{color}"/><text x="48" y="60" text-anchor="middle" font-family="Arial" font-size="38" fill="white">{initials}</text></svg>',
        media_type="image/svg+xml",
    )


# The public frontend is an explicit built input; never serve controller files.
FRONTEND = required_path("TEACHER_SLACK_FRONTEND", directory=True)


@app.get("/{page:path}", include_in_schema=False)
async def frontend(page: str):
    return FileResponse(
        frontend_path(FRONTEND, page), headers={"Cache-Control": "no-store"}
    )
