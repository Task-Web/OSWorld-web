import asyncio
import os
import platform
import urllib.request
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from mcp.server.fastmcp import FastMCP
from starlette.middleware import Middleware

from . import dynamic_events, exchange
from .config import Settings, get_settings
from .file_schemas import FileListResponse, FileMetadata, FileUploadResponse
from .file_store import (
    format_file_size,
    guess_mime_type,
    list_user_files,
    resolve_user_file,
    save_upload,
    split_file_id,
    split_stored_name,
)
from .mail import (
    apply_bulk_update,
    apply_delete,
    apply_empty_trash,
    apply_label_toggle,
    build_outgoing_email,
    build_reply_email,
    build_snippet,
    ensure_mail_state,
    find_email,
    generate_id,
    latest_email,
    normalize_attachments,
    normalize_recipients,
)
from .mail_schemas import (
    MailBulkUpdateRequest,
    MailDraftRequest,
    MailDraftResponse,
    MailEmailIdsRequest,
    MailLabelRequest,
    MailLabelResponse,
    MailLabelToggleRequest,
    MailReplyRequest,
    MailReplyResponse,
    MailSendRequest,
    MailStateResponse,
    MailUpdateRequest,
)
from .schemas import InfoResponse, StatePatchRequest, StateRequest, StateResponse
from .state_store import StateStore

settings = get_settings()
files_dir = settings.files_dir
store = StateStore(
    ttl_seconds=settings.state_ttl_seconds,
    max_entries=settings.state_max_entries,
    max_total_bytes=settings.state_max_total_bytes,
    on_evict=dynamic_events.cancel_dynamic_events,
)
dynamic_events.set_store(store)

tags_metadata = [
    {"name": "mail", "description": "Mail UI data and actions"},
    {"name": "files", "description": "User-scoped file uploads"},
    {"name": "system", "description": "Environment and health information"},
]


def build_file_url(filename: str, *, api_prefix: Optional[str] = None) -> str:
    prefix = settings.api_prefix if api_prefix is None else api_prefix
    return f"{prefix}/files/{filename}"


def build_file_metadata(
    *,
    file_id: str,
    filename: str,
    name: str,
    size_bytes: int,
    content_type: str,
    api_prefix: Optional[str] = None,
) -> FileMetadata:
    return FileMetadata(
        id=file_id,
        name=name,
        size=format_file_size(size_bytes),
        type=content_type,
        url=build_file_url(filename, api_prefix=api_prefix),
        filename=filename,
    )


MAIL_PRODUCT_KEYS = ("user", "emails", "labels", "drafts")


def _mail_projection(data: Dict[str, Any]) -> Dict[str, Any]:
    return {key: data.get(key) for key in MAIL_PRODUCT_KEYS}


def _validate_mail_attachments(
    user_id: str,
    attachments: List[Any],
    *,
    files_dir: Optional[Union[str, Path]] = None,
    api_prefix: Optional[str] = None,
) -> List[Dict[str, Any]]:
    validated: List[Dict[str, Any]] = []
    for attachment in attachments:
        submitted = attachment.model_dump()
        path = resolve_user_file(user_id, submitted["filename"], files_dir=files_dir)
        if path is None:
            raise HTTPException(status_code=404, detail="Attachment not found")
        expected = build_file_metadata(
            file_id=split_file_id(path.name),
            filename=path.name,
            name=split_stored_name(path.name),
            size_bytes=path.stat().st_size,
            content_type=guess_mime_type(path),
            api_prefix=api_prefix,
        ).model_dump()
        if submitted != expected:
            raise HTTPException(status_code=422, detail="Attachment metadata does not match upload")
        validated.append(expected)
    return validated


def _is_http_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"}


async def _fetch_remote_asset(url: str):
    def fetch():
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; MailHubWebProxy/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.headers, resp.read()

    return await asyncio.to_thread(fetch)


def _resolve_user_cookie(provided: Optional[str]) -> str:
    return provided if provided else str(uuid.uuid4())


def reply_source(
    mail_state: Dict[str, Any], thread_id: str, reply_to_id: Optional[str]
) -> Dict[str, Any]:
    thread = [email for email in mail_state["emails"] if email.get("threadId") == thread_id]
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    if reply_to_id is None:
        return latest_email(thread)
    source = find_email(thread, reply_to_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Reply target not found in thread")
    return source


def _install_extra_middlewares(
    target_app: FastAPI, extra_middlewares: Optional[Sequence[Any]]
) -> None:
    for mw in extra_middlewares or ():
        if isinstance(mw, Middleware):
            target_app.add_middleware(mw.cls, *mw.args, **mw.kwargs)
        elif isinstance(mw, tuple) and len(mw) == 2 and isinstance(mw[1], dict):
            target_app.add_middleware(mw[0], **mw[1])
        elif isinstance(mw, type):
            target_app.add_middleware(mw)
        elif callable(mw):
            target_app.middleware("http")(mw)
        else:
            raise TypeError(f"Unsupported middleware entry: {mw!r}")


def create_app(
    *,
    settings: Optional[Settings] = None,
    store: Optional[Any] = None,
    files_dir: Optional[Union[str, Path]] = None,
    enable_dynamic_events: bool = True,
    extra_routers: Optional[Sequence[APIRouter]] = None,
    extra_middlewares: Optional[Sequence[Any]] = None,
    include_exchange: bool = True,
    mount_mcp: bool = True,
) -> FastAPI:
    """Create a configured MailHub FastAPI application instance."""
    app_settings = settings if settings is not None else get_settings()
    resolved_files_dir: Optional[Path] = (
        Path(files_dir)
        if files_dir is not None
        else (Path(settings.files_dir) if settings is not None else None)
    )
    app_store = (
        store
        if store is not None
        else StateStore(
            ttl_seconds=app_settings.state_ttl_seconds,
            max_entries=app_settings.state_max_entries,
            max_total_bytes=app_settings.state_max_total_bytes,
            on_evict=dynamic_events.cancel_dynamic_events if enable_dynamic_events else None,
        )
    )
    if enable_dynamic_events and dynamic_events._store_ref is None:
        dynamic_events.set_store(app_store)

    def _resolve_settings() -> Settings:
        return settings if settings is not None else get_settings()

    # MCP server mirrors REST API operations via Streamable HTTP
    app_mcp_server = FastMCP(
        name=f"{app_settings.app_name} MCP",
        instructions=(
            "Streamable HTTP MCP interface mirroring the REST API. "
            "Supply user_cookie to reuse the same per-user state; "
            "omit to generate a new cookie-backed state."
        ),
        host="0.0.0.0",
        streamable_http_path="/",
    )
    app_mcp_http_app = app_mcp_server.streamable_http_app()

    @asynccontextmanager
    async def app_lifespan(_app: FastAPI):
        mcp_ctx = app_mcp_server.session_manager.run() if mount_mcp else None
        if mcp_ctx is not None:
            await mcp_ctx.__aenter__()
        try:
            yield
        finally:
            if enable_dynamic_events and dynamic_events._store_ref is app_store:
                dynamic_events.shutdown_dynamic_events()
            if mcp_ctx is not None:
                await mcp_ctx.__aexit__(None, None, None)

    app_instance = FastAPI(
        title=app_settings.app_name,
        version="0.1.0",
        openapi_tags=tags_metadata,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=app_lifespan,
    )

    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    async def app_get_user_id(
        request: Request,
        response: Response,
        current_settings: Settings = Depends(_resolve_settings),
    ) -> str:
        cookie_override = request.query_params.get("cookie")
        user_id = cookie_override or request.cookies.get(current_settings.cookie_name)
        if not user_id:
            user_id = str(uuid.uuid4())
        response.set_cookie(
            current_settings.cookie_name,
            user_id,
            max_age=current_settings.cookie_max_age,
            httponly=False,
            samesite="lax",
        )
        return user_id

    @app_instance.middleware("http")
    async def add_request_id(request: Request, call_next):
        # Minimal middleware that ensures each response carries a request id header.
        request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        response: JSONResponse = await call_next(request)
        response.headers["x-request-id"] = request_id
        return response

    _install_extra_middlewares(app_instance, extra_middlewares)

    api_prefix = app_settings.api_prefix

    @app_instance.get("/health", tags=["system"])
    async def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app_instance.get("/_osworld/healthz", tags=["system"])
    async def osworld_healthz() -> Dict[str, object]:
        return {"ok": True, "site": "mailhub", "ready": True, "status": "ok"}

    @app_instance.get(
        f"{api_prefix}/proxy",
        tags=["system"],
        summary="Proxy remote assets",
    )
    async def proxy_asset(url: str) -> Response:
        if not _is_http_url(url):
            raise HTTPException(status_code=400, detail="Only http(s) URLs are allowed")
        try:
            status, headers, content = await _fetch_remote_asset(url)
        except Exception as exc:
            raise HTTPException(status_code=502, detail="Proxy request failed") from exc

        response = Response(content=content, status_code=status)
        content_type = headers.get("Content-Type")
        if content_type:
            response.headers["Content-Type"] = content_type
        cache_control = headers.get("Cache-Control")
        if cache_control:
            response.headers["Cache-Control"] = cache_control
        content_disposition = headers.get("Content-Disposition")
        if content_disposition:
            response.headers["Content-Disposition"] = content_disposition
        return response

    # when build on the basesite, the below endpoints about state management should remain unchanged
    @app_instance.get(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        include_in_schema=False,
    )
    async def get_state(user_id: str = Depends(app_get_user_id)) -> StateResponse:
        state = await app_store.get_state(user_id)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.put(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        summary="Replace state",
        include_in_schema=False,
    )
    async def put_state(
        payload: StateRequest, user_id: str = Depends(app_get_user_id)
    ) -> StateResponse:
        try:
            exchange.prepare_clock(payload.data)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        time_data, action_data, enable_notif = dynamic_events.extract_dynamic_fields(payload.data)
        next_state = {"data": payload.data, "note": payload.note}
        if payload.meta is not None:
            next_state["meta"] = payload.meta
        state = await app_store.replace_state(user_id, next_state)
        if enable_dynamic_events and await app_store.contains_state(user_id):
            dynamic_events.start_dynamic_events(user_id, time_data, action_data, enable_notif)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.patch(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        summary="Merge into existing state",
        include_in_schema=False,
    )
    async def patch_state(
        payload: StatePatchRequest, user_id: str = Depends(app_get_user_id)
    ) -> StateResponse:
        try:
            exchange.prepare_clock(payload.data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        state = await app_store.patch_state(user_id, patch=payload.data, note=payload.note)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.delete(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        summary="Reset and clear state",
        include_in_schema=False,
    )
    async def delete_state(user_id: str = Depends(app_get_user_id)) -> StateResponse:
        if enable_dynamic_events:
            dynamic_events.cancel_dynamic_events(user_id)
        state = await app_store.reset_state(user_id)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.get(
        f"{api_prefix}/mail/state",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Fetch mailbox",
        include_in_schema=False,
    )
    @app_instance.get(
        f"{api_prefix}/mail",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Fetch mailbox",
    )
    async def get_mailbox(user_id: str = Depends(app_get_user_id)) -> MailStateResponse:
        def updater(existing_state):
            mail_state, changed = ensure_mail_state(existing_state.data, user_id)
            if changed:
                existing_state.data = mail_state
                existing_state.note = "Mail: initialized"
            return changed

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(
            user_id=user_id,
            mail=_mail_projection(state.data),
            enable_notifications=(
                dynamic_events.is_notifications_enabled(user_id) if enable_dynamic_events else False
            ),
        )

    @app_instance.post(
        f"{api_prefix}/mail/send",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Send a new message",
    )
    async def send_mail(
        payload: MailSendRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        outgoing_ref: Dict[str, Any] = {}
        request_data = payload.model_dump()
        request_data["attachments"] = _validate_mail_attachments(
            user_id,
            payload.attachments,
            files_dir=resolved_files_dir,
            api_prefix=api_prefix,
        )

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            try:
                outgoing = build_outgoing_email(mail_state["user"], request_data)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            exchange.stamp(mail_state, outgoing)
            exchange.record_sent(mail_state, outgoing, authored_body=request_data["body"])
            outgoing_ref.update(outgoing)
            mail_state["emails"].insert(0, outgoing)
            if payload.draft_id:
                mail_state["emails"] = [
                    email
                    for email in mail_state["emails"]
                    if email.get("id") != payload.draft_id or email.get("folder") != "drafts"
                ]
            existing_state.data = mail_state
            existing_state.note = "Mail: sent message"
            return True

        state = await app_store.update_state(user_id, updater)
        if enable_dynamic_events:
            await dynamic_events.check_action_triggers(user_id, outgoing_ref)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/mail/reply",
        response_model=MailReplyResponse,
        tags=["mail"],
        summary="Reply to an existing thread",
    )
    async def reply_mail(
        payload: MailReplyRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailReplyResponse:
        reply_ref: Dict[str, Any] = {}
        attachments = _validate_mail_attachments(
            user_id,
            payload.attachments,
            files_dir=resolved_files_dir,
            api_prefix=api_prefix,
        )

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            source_email = reply_source(mail_state, payload.thread_id, payload.reply_to_id)
            reply_email = build_reply_email(
                mail_state["user"],
                source_email,
                payload.body,
                payload.reply_all,
                attachments,
            )
            exchange.stamp(mail_state, reply_email)
            exchange.record_sent(mail_state, reply_email, authored_body=payload.body)
            reply_ref.update(reply_email)
            mail_state["emails"].append(reply_email)
            existing_state.data = mail_state
            existing_state.note = "Mail: reply sent"
            return True

        state = await app_store.update_state(user_id, updater)
        if enable_dynamic_events:
            await dynamic_events.check_action_triggers(user_id, reply_ref)
        return MailReplyResponse(
            user_id=user_id, mail=_mail_projection(state.data), email_id=reply_ref["id"]
        )

    @app_instance.post(
        f"{api_prefix}/mail/draft",
        response_model=MailDraftResponse,
        tags=["mail"],
        summary="Create or update a draft",
    )
    async def save_draft(
        payload: MailDraftRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailDraftResponse:
        draft_ref: Dict[str, Optional[str]] = {"id": payload.draft_id}
        attachments = _validate_mail_attachments(
            user_id,
            payload.attachments,
            files_dir=resolved_files_dir,
            api_prefix=api_prefix,
        )

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            has_content = any(
                [
                    payload.to,
                    payload.cc,
                    payload.bcc,
                    payload.subject,
                    payload.body,
                    attachments,
                ]
            )

            if payload.draft_id:
                existing = find_email(mail_state["emails"], payload.draft_id)
                if existing and existing.get("folder") == "drafts":
                    existing["to"] = normalize_recipients(payload.to)
                    existing["cc"] = normalize_recipients(payload.cc)
                    existing["bcc"] = normalize_recipients(payload.bcc)
                    existing["subject"] = payload.subject or "(no subject)"
                    existing["body"] = payload.body or ""
                    existing["snippet"] = build_snippet(existing["body"])
                    existing["attachments"] = normalize_attachments(attachments)
                    existing["timestamp"] = exchange.now(mail_state).isoformat()
                    existing_state.data = mail_state
                    existing_state.note = "Mail: draft updated"
                    draft_ref["id"] = existing["id"]
                    return True

            if not has_content:
                return False

            draft_payload = payload.model_dump()
            draft_payload["attachments"] = attachments
            draft_payload["folder"] = "drafts"
            new_draft = build_outgoing_email(mail_state["user"], draft_payload)
            new_draft["folder"] = "drafts"
            exchange.stamp(mail_state, new_draft)
            mail_state["emails"].insert(0, new_draft)
            existing_state.data = mail_state
            existing_state.note = "Mail: draft saved"
            draft_ref["id"] = new_draft["id"]
            return True

        state = await app_store.update_state(user_id, updater)
        return MailDraftResponse(
            user_id=user_id,
            mail=_mail_projection(state.data),
            draft_id=draft_ref["id"],
        )

    @app_instance.delete(
        f"{api_prefix}/mail/draft/{{draft_id}}",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Delete a draft",
    )
    async def delete_draft(
        draft_id: str, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            before = len(mail_state["emails"])
            mail_state["emails"] = [
                email
                for email in mail_state["emails"]
                if email.get("id") != draft_id or email.get("folder") != "drafts"
            ]
            if len(mail_state["emails"]) == before:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: draft deleted"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.patch(
        f"{api_prefix}/mail/email/{{email_id}}",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Update a single email",
    )
    async def update_email(
        email_id: str, payload: MailUpdateRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        updates = payload.updates.model_dump(exclude_none=True)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            if find_email(mail_state["emails"], email_id) is None:
                raise HTTPException(status_code=404, detail="Email not found")
            changed = apply_bulk_update(mail_state["emails"], [email_id], updates)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: email updated"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/mail/bulk",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Bulk update emails",
    )
    async def bulk_update_emails(
        payload: MailBulkUpdateRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        updates = payload.updates.model_dump(exclude_none=True)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            known_ids = {email.get("id") for email in mail_state["emails"]}
            if any(email_id not in known_ids for email_id in payload.email_ids):
                raise HTTPException(status_code=404, detail="Email not found")
            changed = apply_bulk_update(mail_state["emails"], payload.email_ids, updates)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: bulk update"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/mail/archive",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Archive emails",
    )
    async def archive_emails(
        payload: MailEmailIdsRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            changed = apply_bulk_update(mail_state["emails"], payload.email_ids, {"folder": "all-mail"})
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: archived"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/mail/delete",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Delete emails or move to trash",
    )
    async def delete_emails(
        payload: MailEmailIdsRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            mail_state["emails"], changed = apply_delete(mail_state["emails"], payload.email_ids)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: deleted"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/mail/empty-trash",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Empty the trash folder",
    )
    async def empty_trash(user_id: str = Depends(app_get_user_id)) -> MailStateResponse:
        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            mail_state["emails"], changed = apply_empty_trash(mail_state["emails"])
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: trash emptied"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/mail/labels",
        response_model=MailLabelResponse,
        tags=["mail"],
        summary="Create a label",
    )
    async def create_label(
        payload: MailLabelRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailLabelResponse:
        label_ref: Dict[str, Optional[Dict[str, Any]]] = {"label": None}

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            new_label = {
                "id": generate_id(),
                "name": payload.name,
                "color": payload.color or "#9ca3af",
            }
            mail_state["labels"].append(new_label)
            existing_state.data = mail_state
            existing_state.note = "Mail: label created"
            label_ref["label"] = new_label
            return True

        state = await app_store.update_state(user_id, updater)
        return MailLabelResponse(
            user_id=user_id,
            mail=_mail_projection(state.data),
            label=label_ref["label"],
        )

    @app_instance.post(
        f"{api_prefix}/mail/email/{{email_id}}/labels",
        response_model=MailStateResponse,
        tags=["mail"],
        summary="Toggle a label on an email",
    )
    async def toggle_label(
        email_id: str, payload: MailLabelToggleRequest, user_id: str = Depends(app_get_user_id)
    ) -> MailStateResponse:
        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            changed = apply_label_toggle(
                mail_state["emails"], email_id, payload.label_id, payload.action
            )
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: labels updated"
            return True

        state = await app_store.update_state(user_id, updater)
        return MailStateResponse(user_id=user_id, mail=_mail_projection(state.data))

    @app_instance.post(
        f"{api_prefix}/files",
        response_model=FileUploadResponse,
        tags=["files"],
        summary="Upload files for the current user",
    )
    async def upload_files(
        files: List[UploadFile] = File(...),
        user_id: str = Depends(app_get_user_id),
    ) -> FileUploadResponse:
        if not files:
            raise HTTPException(status_code=400, detail="No files uploaded")

        uploaded: List[FileMetadata] = []
        for upload in files:
            saved = save_upload(user_id, upload, files_dir=resolved_files_dir)
            uploaded.append(
                build_file_metadata(
                    file_id=saved["id"],
                    filename=saved["filename"],
                    name=saved["name"],
                    size_bytes=saved["size_bytes"],
                    content_type=saved["type"],
                    api_prefix=api_prefix,
                )
            )
            await upload.close()

        return FileUploadResponse(user_id=user_id, files=uploaded)

    @app_instance.get(
        f"{api_prefix}/files",
        response_model=FileListResponse,
        tags=["files"],
        summary="List files for the current user",
    )
    async def list_files(user_id: str = Depends(app_get_user_id)) -> FileListResponse:
        file_entries: List[FileMetadata] = []
        paths = sorted(
            list_user_files(user_id, files_dir=resolved_files_dir),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        for path in paths:
            filename = path.name
            file_entries.append(
                build_file_metadata(
                    file_id=split_file_id(filename),
                    filename=filename,
                    name=split_stored_name(filename),
                    size_bytes=path.stat().st_size,
                    content_type=guess_mime_type(path),
                    api_prefix=api_prefix,
                )
            )
        return FileListResponse(user_id=user_id, files=file_entries)

    @app_instance.get(
        f"{api_prefix}/files/{{filename}}",
        response_class=FileResponse,
        tags=["files"],
        summary="Fetch a file by name for the current user",
    )
    async def get_file(filename: str, user_id: str = Depends(app_get_user_id)) -> FileResponse:
        path = resolve_user_file(user_id, filename, files_dir=resolved_files_dir)
        if not path:
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(
            path,
            media_type=guess_mime_type(path),
            filename=split_stored_name(filename),
        )

    @app_instance.get(
        f"{api_prefix}/info",
        response_model=InfoResponse,
        tags=["system"],
        summary="System and request info",
    )
    async def info(request: Request, user_id: str = Depends(app_get_user_id)) -> InfoResponse:
        runtime_env = {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "env_mode": os.getenv("ENV", "dev"),
        }
        request_info: Dict[str, Any] = {
            "client": request.client.host if request.client else "unknown",
            "headers": dict(request.headers),
            "path": request.url.path,
            "method": request.method,
            "user_id": user_id,
        }
        return InfoResponse(
            app_name=app_settings.app_name,
            python_version=runtime_env["python_version"],
            env=runtime_env,
            request=request_info,
        )

    @app_instance.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "request_id": request.headers.get("x-request-id")},
        )

    # these are for demo only, in later stages user should not have direct access to these functions
    @app_mcp_server.tool(
        name="get_state",
        description="Fetch state for a user. Provide user_cookie to reuse identity; otherwise a new one is created.",
    )
    async def _mcp_get_state(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        state = await app_store.get_state(user_id)
        return {"user_id": user_id, "state": state.model_dump()}

    @app_mcp_server.tool(
        name="replace_state",
        description="Replace state for a user with provided data and optional note.",
    )
    async def _mcp_replace_state(
        data: Dict[str, Any],
        note: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        exchange.prepare_clock(data)
        time_data, action_data, enable_notif = dynamic_events.extract_dynamic_fields(data)
        state = await app_store.replace_state(user_id, {"data": data, "note": note})
        if enable_dynamic_events and await app_store.contains_state(user_id):
            dynamic_events.start_dynamic_events(user_id, time_data, action_data, enable_notif)
        return {"user_id": user_id, "state": state.model_dump()}

    @app_mcp_server.tool(
        name="patch_state",
        description="Deep-merge data into existing state for a user; include user_cookie to target an existing session.",
    )
    async def _mcp_patch_state(
        data: Dict[str, Any],
        note: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        exchange.prepare_clock(data)
        state = await app_store.patch_state(user_id, patch=data, note=note)
        return {"user_id": user_id, "state": state.model_dump()}

    @app_mcp_server.tool(
        name="reset_state",
        description="Reset the user's state to a new blank object.",
    )
    async def _mcp_reset_state(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        if enable_dynamic_events:
            dynamic_events.cancel_dynamic_events(user_id)
        state = await app_store.reset_state(user_id)
        return {"user_id": user_id, "state": state.model_dump()}

    @app_mcp_server.tool(
        name="mail_get_state",
        description="Fetch mail state for a user. Provide user_cookie to reuse identity.",
    )
    async def _mcp_mail_get_state(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, changed = ensure_mail_state(existing_state.data, user_id)
            if changed:
                existing_state.data = mail_state
                existing_state.note = "Mail: initialized"
            return changed

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_send",
        description="Send a new email. Provide to, cc, bcc, subject, body, attachments.",
    )
    async def _mcp_mail_send(
        to: str,
        cc: Optional[str] = "",
        bcc: Optional[str] = "",
        subject: Optional[str] = "",
        body: Optional[str] = "",
        attachments: Optional[list] = None,
        draft_id: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        outgoing_ref: Dict[str, Any] = {}

        payload = {
            "to": to,
            "cc": cc,
            "bcc": bcc,
            "subject": subject,
            "body": body,
            "attachments": attachments or [],
            "draft_id": draft_id,
        }

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            try:
                outgoing = build_outgoing_email(mail_state["user"], payload)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            exchange.stamp(mail_state, outgoing)
            exchange.record_sent(mail_state, outgoing, authored_body=body)
            outgoing_ref.update(outgoing)
            mail_state["emails"].insert(0, outgoing)
            if draft_id:
                mail_state["emails"] = [
                    email
                    for email in mail_state["emails"]
                    if email.get("id") != draft_id or email.get("folder") != "drafts"
                ]
            existing_state.data = mail_state
            existing_state.note = "Mail: sent message"
            return True

        state = await app_store.update_state(user_id, updater)
        if enable_dynamic_events:
            await dynamic_events.check_action_triggers(user_id, outgoing_ref)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_reply",
        description="Reply to a thread. Provide thread_id and body; optional reply_all/reply_to_id.",
    )
    async def _mcp_mail_reply(
        thread_id: str,
        body: str,
        reply_all: bool = False,
        reply_to_id: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        reply_ref: Dict[str, Any] = {}

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            source_email = reply_source(mail_state, thread_id, reply_to_id)
            reply_email = build_reply_email(mail_state["user"], source_email, body, reply_all)
            exchange.stamp(mail_state, reply_email)
            exchange.record_sent(mail_state, reply_email, authored_body=body)
            reply_ref.update(reply_email)
            mail_state["emails"].append(reply_email)
            existing_state.data = mail_state
            existing_state.note = "Mail: reply sent"
            return True

        state = await app_store.update_state(user_id, updater)
        if enable_dynamic_events:
            await dynamic_events.check_action_triggers(user_id, reply_ref)
        return {"user_id": user_id, "mail": state.model_dump()["data"], "email_id": reply_ref["id"]}

    @app_mcp_server.tool(
        name="mail_save_draft",
        description="Create or update a draft. Provide to/cc/bcc/subject/body/attachments.",
    )
    async def _mcp_mail_save_draft(
        to: Optional[str] = "",
        cc: Optional[str] = "",
        bcc: Optional[str] = "",
        subject: Optional[str] = "",
        body: Optional[str] = "",
        attachments: Optional[list] = None,
        draft_id: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        payload = {
            "to": to,
            "cc": cc,
            "bcc": bcc,
            "subject": subject,
            "body": body,
            "attachments": attachments or [],
        }
        draft_ref: Dict[str, Optional[str]] = {"id": draft_id}

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            has_content = any([to, cc, bcc, subject, body, attachments])

            if draft_id:
                existing = find_email(mail_state["emails"], draft_id)
                if existing and existing.get("folder") == "drafts":
                    existing["to"] = normalize_recipients(payload.get("to"))
                    existing["cc"] = normalize_recipients(payload.get("cc"))
                    existing["bcc"] = normalize_recipients(payload.get("bcc"))
                    existing["subject"] = subject or "(no subject)"
                    existing["body"] = body or ""
                    existing["snippet"] = build_snippet(existing["body"])
                    existing["attachments"] = normalize_attachments(payload.get("attachments"))
                    existing["timestamp"] = exchange.now(mail_state).isoformat()
                    existing_state.data = mail_state
                    existing_state.note = "Mail: draft updated"
                    draft_ref["id"] = existing["id"]
                    return True

            if not has_content:
                return False

            draft_payload = {**payload, "folder": "drafts"}
            new_draft = build_outgoing_email(mail_state["user"], draft_payload)
            new_draft["folder"] = "drafts"
            exchange.stamp(mail_state, new_draft)
            mail_state["emails"].insert(0, new_draft)
            existing_state.data = mail_state
            existing_state.note = "Mail: draft saved"
            draft_ref["id"] = new_draft["id"]
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"], "draft_id": draft_ref["id"]}

    @app_mcp_server.tool(
        name="mail_delete_draft",
        description="Delete a draft by id.",
    )
    async def _mcp_mail_delete_draft(
        draft_id: str, user_cookie: Optional[str] = None
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            before = len(mail_state["emails"])
            mail_state["emails"] = [
                email
                for email in mail_state["emails"]
                if email.get("id") != draft_id or email.get("folder") != "drafts"
            ]
            if len(mail_state["emails"]) == before:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: draft deleted"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_update_email",
        description="Update a single email with the provided updates dict.",
    )
    async def _mcp_mail_update_email(
        email_id: str,
        updates: Dict[str, Any],
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            changed = apply_bulk_update(mail_state["emails"], [email_id], updates)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: email updated"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_bulk_update",
        description="Bulk update multiple emails with the same updates dict.",
    )
    async def _mcp_mail_bulk_update(
        email_ids: list,
        updates: Dict[str, Any],
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            changed = apply_bulk_update(mail_state["emails"], email_ids, updates)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: bulk update"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_archive",
        description="Archive emails by id (moves to all-mail).",
    )
    async def _mcp_mail_archive(
        email_ids: list,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            changed = apply_bulk_update(mail_state["emails"], email_ids, {"folder": "all-mail"})
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: archived"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_delete",
        description="Delete emails or move to trash if not already there.",
    )
    async def _mcp_mail_delete(
        email_ids: list,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            mail_state["emails"], changed = apply_delete(mail_state["emails"], email_ids)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: deleted"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_empty_trash",
        description="Delete all emails currently in the trash folder.",
    )
    async def _mcp_mail_empty_trash(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            mail_state["emails"], changed = apply_empty_trash(mail_state["emails"])
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: trash emptied"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="mail_create_label",
        description="Create a new label with name and optional color.",
    )
    async def _mcp_mail_create_label(
        name: str,
        color: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        label_ref: Dict[str, Optional[Dict[str, Any]]] = {"label": None}

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            new_label = {
                "id": generate_id(),
                "name": name,
                "color": color or "#9ca3af",
            }
            mail_state["labels"].append(new_label)
            existing_state.data = mail_state
            existing_state.note = "Mail: label created"
            label_ref["label"] = new_label
            return True

        state = await app_store.update_state(user_id, updater)
        return {
            "user_id": user_id,
            "mail": state.model_dump()["data"],
            "label": label_ref["label"],
        }

    @app_mcp_server.tool(
        name="mail_toggle_label",
        description="Toggle a label on an email. action can be add/remove/toggle.",
    )
    async def _mcp_mail_toggle_label(
        email_id: str,
        label_id: str,
        action: str = "toggle",
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        if action not in {"add", "remove", "toggle"}:
            raise HTTPException(status_code=400, detail="Invalid label action")

        user_id = _resolve_user_cookie(user_cookie)

        def updater(existing_state):
            mail_state, _ = ensure_mail_state(existing_state.data, user_id)
            changed = apply_label_toggle(mail_state["emails"], email_id, label_id, action)
            if not changed:
                return False
            existing_state.data = mail_state
            existing_state.note = "Mail: labels updated"
            return True

        state = await app_store.update_state(user_id, updater)
        return {"user_id": user_id, "mail": state.model_dump()["data"]}

    @app_mcp_server.tool(
        name="info",
        description="Return backend environment info and the resolved user id.",
    )
    async def _mcp_info(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        runtime_env = {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "env_mode": os.getenv("ENV", "dev"),
        }
        return {
            "app_name": app_settings.app_name,
            "user_id": user_id,
            "env": runtime_env,
        }

    if include_exchange:
        app_instance.include_router(exchange.build_router(app_store, api_prefix, app_get_user_id))

    for router in extra_routers or ():
        app_instance.include_router(router)

    # Mount MCP Streamable HTTP app at /mcp for remote access
    if mount_mcp:
        app_instance.mount("/mcp", app_mcp_http_app)

    app_instance.state.settings = app_settings
    app_instance.state.store = app_store
    app_instance.state.files_dir = resolved_files_dir
    app_instance.state.mcp_server = app_mcp_server
    app_instance.state.mcp_http_app = app_mcp_http_app
    app_instance.state.lifespan = app_lifespan
    app_instance.state.get_user_id = app_get_user_id
    app_instance.state.mcp_tools = {
        "mcp_get_state": _mcp_get_state,
        "mcp_replace_state": _mcp_replace_state,
        "mcp_patch_state": _mcp_patch_state,
        "mcp_reset_state": _mcp_reset_state,
        "mcp_mail_get_state": _mcp_mail_get_state,
        "mcp_mail_send": _mcp_mail_send,
        "mcp_mail_reply": _mcp_mail_reply,
        "mcp_mail_save_draft": _mcp_mail_save_draft,
        "mcp_mail_delete_draft": _mcp_mail_delete_draft,
        "mcp_mail_update_email": _mcp_mail_update_email,
        "mcp_mail_bulk_update": _mcp_mail_bulk_update,
        "mcp_mail_archive": _mcp_mail_archive,
        "mcp_mail_delete": _mcp_mail_delete,
        "mcp_mail_empty_trash": _mcp_mail_empty_trash,
        "mcp_mail_create_label": _mcp_mail_create_label,
        "mcp_mail_toggle_label": _mcp_mail_toggle_label,
        "mcp_info": _mcp_info,
    }
    return app_instance


app = create_app(store=store)
mcp_server = app.state.mcp_server
mcp_http_app = app.state.mcp_http_app
lifespan = app.state.lifespan
get_user_id = app.state.get_user_id

mcp_get_state = app.state.mcp_tools["mcp_get_state"]
mcp_replace_state = app.state.mcp_tools["mcp_replace_state"]
mcp_patch_state = app.state.mcp_tools["mcp_patch_state"]
mcp_reset_state = app.state.mcp_tools["mcp_reset_state"]
mcp_mail_get_state = app.state.mcp_tools["mcp_mail_get_state"]
mcp_mail_send = app.state.mcp_tools["mcp_mail_send"]
mcp_mail_reply = app.state.mcp_tools["mcp_mail_reply"]
mcp_mail_save_draft = app.state.mcp_tools["mcp_mail_save_draft"]
mcp_mail_delete_draft = app.state.mcp_tools["mcp_mail_delete_draft"]
mcp_mail_update_email = app.state.mcp_tools["mcp_mail_update_email"]
mcp_mail_bulk_update = app.state.mcp_tools["mcp_mail_bulk_update"]
mcp_mail_archive = app.state.mcp_tools["mcp_mail_archive"]
mcp_mail_delete = app.state.mcp_tools["mcp_mail_delete"]
mcp_mail_empty_trash = app.state.mcp_tools["mcp_mail_empty_trash"]
mcp_mail_create_label = app.state.mcp_tools["mcp_mail_create_label"]
mcp_mail_toggle_label = app.state.mcp_tools["mcp_mail_toggle_label"]
mcp_info = app.state.mcp_tools["mcp_info"]
