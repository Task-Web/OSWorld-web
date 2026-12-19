import os
import platform
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Union

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.fastmcp import FastMCP
from starlette.middleware import Middleware

from . import dm_model, dynamic_events, exchange
from .config import Settings, get_settings
from .file_schemas import FileListResponse, FileMetadata, FileUploadResponse
from .file_store import (
    delete_user_files,
    format_file_size,
    guess_mime_type,
    list_user_files,
    resolve_user_file,
    save_upload,
    split_file_id,
    split_stored_name,
)
from .market_events import sync_revision
from .schemas import (
    InfoResponse,
    StatePatchRequest,
    StateRequest,
    StateResponse,
    TeamChatCallEndRequest,
    TeamChatCallStartRequest,
    TeamChatChannelCreateRequest,
    TeamChatChannelDescriptionRequest,
    TeamChatChannelMemberInviteRequest,
    TeamChatChannelMemberRemoveRequest,
    TeamChatDeleteRequest,
    TeamChatDmCreateRequest,
    TeamChatEditRequest,
    TeamChatInviteRequest,
    TeamChatMarkDmReadRequest,
    TeamChatMessageRequest,
    TeamChatNotificationRequest,
    TeamChatPinRequest,
    TeamChatProfileUpdateRequest,
    TeamChatReactionRequest,
    TeamChatSettingsRequest,
    TeamChatThreadRequest,
)
from .state_store import StateStore
from .teamchat_service import TeamChatService

settings = get_settings()
files_dir = settings.files_dir
store = StateStore(
    ttl_seconds=settings.state_ttl_seconds,
    max_entries=settings.state_max_entries,
    max_total_bytes=settings.state_max_total_bytes,
    on_evict=dynamic_events.cancel_dynamic_events,
)
teamchat_service = TeamChatService(store)
dynamic_events.set_store(store)

tags_metadata = [
    {"name": "system", "description": "Environment and health information"},
    {"name": "teamchat", "description": "TeamChat-like mock workspace operations"},
    {"name": "files", "description": "User-scoped file uploads"},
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


def _resolve_user_cookie(provided: Optional[str]) -> str:
    return provided if provided else str(uuid.uuid4())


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


_DIST_DIR = Path(__file__).resolve().parent.parent / "dist"


def create_app(
    *,
    settings: Optional[Settings] = None,
    store: Optional[Any] = None,
    teamchat_service: Optional[Any] = None,
    files_dir: Optional[Union[str, Path]] = None,
    enable_dynamic_events: bool = True,
    enable_dm_model: bool = True,
    extra_routers: Optional[Sequence[APIRouter]] = None,
    extra_middlewares: Optional[Sequence[Any]] = None,
    include_exchange: bool = True,
    mount_mcp: bool = True,
    dist_dir: Optional[Union[str, Path]] = None,
) -> FastAPI:
    """Create a configured TeamChat FastAPI application instance."""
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
    app_teamchat_service = (
        teamchat_service if teamchat_service is not None else TeamChatService(app_store)
    )
    if enable_dynamic_events and dynamic_events._store_ref is None:
        dynamic_events.set_store(app_store)

    def _resolve_settings() -> Settings:
        return settings if settings is not None else get_settings()

    def _authorize_state(user_id: str, authorization: Optional[str] = None) -> None:
        authorize = getattr(app_store, "authorize_state", None)
        if callable(authorize):
            authorize(user_id, authorization)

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
        return {"ok": True, "site": "teamchat", "ready": True, "status": "ok"}

    @app_instance.get(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        include_in_schema=False,
    )
    async def get_state(user_id: str = Depends(app_get_user_id)) -> StateResponse:
        await sync_revision(app_store, user_id)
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
        payload: StateRequest, request: Request, user_id: str = Depends(app_get_user_id)
    ) -> StateResponse:
        _authorize_state(user_id, request.headers.get("authorization"))
        exchange.validate_clock(payload.data)
        dm_session = (
            dm_model.prepare(user_id, payload.data.get("teamchat", {}))
            if enable_dm_model
            else None
        )
        time_data, action_data, enable_notif = dynamic_events.extract_dynamic_fields(payload.data)
        next_state = {"data": payload.data, "note": payload.note}
        if payload.meta is not None:
            next_state["meta"] = payload.meta
        state = await app_store.replace_state(user_id, next_state)
        if await app_store.contains_state(user_id):
            if enable_dynamic_events:
                dynamic_events.start_dynamic_events(user_id, time_data, action_data, enable_notif)
            if enable_dm_model:
                dm_model.activate(user_id, dm_session)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.post(f"{api_prefix}/dm-admin", include_in_schema=False)
    async def dm_admin(request: Request) -> Dict[str, Any]:
        """Operator-only DM persona registration and audit; never agent-facing."""
        if not dm_model.admin_authorized(request.headers.get("authorization")):
            raise HTTPException(status_code=403, detail="Forbidden")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid JSON")
        try:
            return dm_model.admin(body)
        except dm_model.AdminError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.detail)

    @app_instance.patch(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        summary="Merge into existing state",
        include_in_schema=False,
    )
    async def patch_state(
        payload: StatePatchRequest, request: Request, user_id: str = Depends(app_get_user_id)
    ) -> StateResponse:
        _authorize_state(user_id, request.headers.get("authorization"))
        exchange.validate_clock(payload.data)
        state = await app_store.patch_state(user_id, patch=payload.data, note=payload.note)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.delete(
        f"{api_prefix}/state",
        response_model=StateResponse,
        tags=["state"],
        summary="Reset and clear state",
        include_in_schema=False,
    )
    async def delete_state(
        request: Request, user_id: str = Depends(app_get_user_id)
    ) -> StateResponse:
        _authorize_state(user_id, request.headers.get("authorization"))
        delete_user_files(user_id, files_dir=resolved_files_dir)
        if enable_dynamic_events:
            dynamic_events.cancel_dynamic_events(user_id)
        elif enable_dm_model:
            dm_model.cancel(user_id)
        state = await app_store.reset_state(user_id)
        return StateResponse(user_id=user_id, state=state)

    @app_instance.post(
        f"{api_prefix}/files",
        response_model=FileUploadResponse,
        tags=["files"],
        summary="Upload files for the current user",
    )
    async def upload_files(
        files: list[UploadFile] = File(...),
        user_id: str = Depends(app_get_user_id),
    ) -> FileUploadResponse:
        if not files:
            raise HTTPException(status_code=400, detail="No files uploaded")

        uploaded: list[FileMetadata] = []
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
        file_entries: list[FileMetadata] = []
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

    # TeamChat-inspired mock API
    @app_instance.get(f"{api_prefix}/teamchat/workspace", tags=["teamchat"])
    async def teamchat_workspace(user_id: str = Depends(app_get_user_id)) -> Dict[str, Any]:
        await sync_revision(app_store, user_id)
        _, teamchat = await app_teamchat_service.get_state(user_id)
        return {"user_id": user_id, "teamchat": teamchat}

    @app_instance.post(f"{api_prefix}/teamchat/message", tags=["teamchat"])
    async def teamchat_send_message(
        payload: TeamChatMessageRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        await sync_revision(app_store, user_id)
        result = await app_teamchat_service.send_message(
            user_id,
            conversation_id=payload.conversation_id,
            conversation_type=payload.conversation_type,
            content=payload.content,
            attachments=[item.model_dump() for item in payload.attachments or []],
            mentions=payload.mentions,
            thread_id=payload.thread_id,
        )
        if enable_dm_model:
            await dm_model.respond(
                app_store,
                user_id,
                payload.conversation_id,
                payload.conversation_type,
                result["message"],
            )
        elif enable_dynamic_events:
            await dynamic_events.check_action_triggers(
                user_id,
                {
                    "content": result["message"]["content"],
                    "conversation_id": payload.conversation_id,
                    "conversation_type": payload.conversation_type,
                },
            )
        return result

    @app_instance.post(f"{api_prefix}/teamchat/thread", tags=["teamchat"])
    async def teamchat_create_thread(
        payload: TeamChatThreadRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.create_thread(
            user_id,
            parent_message_id=payload.parent_message_id,
            conversation_id=payload.conversation_id,
            conversation_type=payload.conversation_type,
        )

    @app_instance.post(f"{api_prefix}/teamchat/reaction", tags=["teamchat"])
    async def teamchat_reaction(
        payload: TeamChatReactionRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.toggle_reaction(
            user_id,
            conversation_id=payload.conversation_id,
            message_id=payload.message_id,
            emoji=payload.emoji,
        )

    @app_instance.put(f"{api_prefix}/teamchat/messages/{{message_id}}", tags=["teamchat"])
    async def teamchat_edit_message(
        message_id: str, payload: TeamChatEditRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.edit_message(
            user_id,
            conversation_id=payload.conversation_id,
            message_id=message_id,
            content=payload.content,
        )

    @app_instance.delete(f"{api_prefix}/teamchat/messages/{{message_id}}", tags=["teamchat"])
    async def teamchat_delete_message(
        message_id: str, payload: TeamChatDeleteRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.delete_message(
            user_id, conversation_id=payload.conversation_id, message_id=message_id
        )

    @app_instance.post(f"{api_prefix}/teamchat/pin", tags=["teamchat"])
    async def teamchat_pin(
        payload: TeamChatPinRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.toggle_pin(
            user_id, channel_id=payload.channel_id, message_id=payload.message_id
        )

    @app_instance.post(f"{api_prefix}/teamchat/channel/star", tags=["teamchat"])
    async def teamchat_star(
        channel_id: str, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.toggle_star(user_id, channel_id=channel_id)

    @app_instance.post(f"{api_prefix}/teamchat/channel/description", tags=["teamchat"])
    async def teamchat_description(
        payload: TeamChatChannelDescriptionRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.update_channel_description(
            user_id, channel_id=payload.channel_id, description=payload.description
        )

    @app_instance.post(f"{api_prefix}/teamchat/channel", tags=["teamchat"])
    async def teamchat_create_channel(
        payload: TeamChatChannelCreateRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.create_channel(
            user_id, name=payload.name, description=payload.description, is_private=payload.is_private
        )

    @app_instance.post(f"{api_prefix}/teamchat/channel/member", tags=["teamchat"])
    async def teamchat_invite_channel_member(
        payload: TeamChatChannelMemberInviteRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.invite_channel_member(
            user_id, channel_id=payload.channel_id, member_id=payload.user_id
        )

    @app_instance.delete(f"{api_prefix}/teamchat/channel/member", tags=["teamchat"])
    async def teamchat_remove_channel_member(
        payload: TeamChatChannelMemberRemoveRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.remove_channel_member(
            user_id, channel_id=payload.channel_id, member_id=payload.user_id
        )

    @app_instance.post(f"{api_prefix}/teamchat/dm", tags=["teamchat"])
    async def teamchat_create_dm(
        payload: TeamChatDmCreateRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.create_dm(user_id, participant_id=payload.participant_id)

    @app_instance.post(f"{api_prefix}/teamchat/channel/{{channel_id}}/join", tags=["teamchat"])
    async def teamchat_join_channel(
        channel_id: str, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.join_channel(user_id, channel_id=channel_id)

    @app_instance.post(f"{api_prefix}/teamchat/channel/{{channel_id}}/leave", tags=["teamchat"])
    async def teamchat_leave_channel(
        channel_id: str, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.leave_channel(user_id, channel_id=channel_id)

    @app_instance.post(f"{api_prefix}/teamchat/thread/{{thread_id}}/follow", tags=["teamchat"])
    async def teamchat_follow_thread(
        thread_id: str, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.toggle_thread_follow(user_id, thread_id=thread_id)

    @app_instance.post(f"{api_prefix}/teamchat/call/start", tags=["teamchat"])
    async def teamchat_start_call(
        payload: TeamChatCallStartRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.start_call(
            user_id, dm_id=payload.dm_id, call_type=payload.type
        )

    @app_instance.post(f"{api_prefix}/teamchat/call/end", tags=["teamchat"])
    async def teamchat_end_call(
        payload: TeamChatCallEndRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.end_call(
            user_id, call_id=payload.call_id, duration=payload.duration
        )

    @app_instance.post(f"{api_prefix}/teamchat/profile", tags=["teamchat"])
    async def teamchat_profile(
        payload: TeamChatProfileUpdateRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.update_profile(
            user_id, updates=payload.updates.model_dump(exclude_none=True)
        )

    @app_instance.post(f"{api_prefix}/teamchat/settings", tags=["teamchat"])
    async def teamchat_settings(
        payload: TeamChatSettingsRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.update_settings(
            user_id, settings=payload.settings.model_dump(exclude_none=True)
        )

    @app_instance.post(f"{api_prefix}/teamchat/invite", tags=["teamchat"])
    async def teamchat_invite(
        payload: TeamChatInviteRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.send_invitation(user_id, email=payload.email)

    @app_instance.post(f"{api_prefix}/teamchat/dm/read", tags=["teamchat"])
    async def teamchat_mark_dm_read(
        payload: TeamChatMarkDmReadRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.mark_dm_read(user_id, dm_id=payload.dm_id)

    @app_instance.post(f"{api_prefix}/teamchat/notification", tags=["teamchat"])
    async def teamchat_notification(
        payload: TeamChatNotificationRequest, user_id: str = Depends(app_get_user_id)
    ) -> Dict[str, Any]:
        return await app_teamchat_service.mark_notification_read(
            user_id, notification_id=payload.notification_id
        )

    @app_instance.delete(f"{api_prefix}/teamchat/notification", tags=["teamchat"])
    async def teamchat_clear_notifications(
        user_id: str = Depends(app_get_user_id),
    ) -> Dict[str, Any]:
        return await app_teamchat_service.clear_notifications(user_id)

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
        _authorize_state(user_id)
        exchange.validate_clock(data)
        dm_session = dm_model.prepare(user_id, data.get("teamchat", {})) if enable_dm_model else None
        time_data, action_data, enable_notif = dynamic_events.extract_dynamic_fields(data)
        state = await app_store.replace_state(user_id, {"data": data, "note": note})
        if await app_store.contains_state(user_id):
            if enable_dynamic_events:
                dynamic_events.start_dynamic_events(user_id, time_data, action_data, enable_notif)
            if enable_dm_model:
                dm_model.activate(user_id, dm_session)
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
        _authorize_state(user_id)
        exchange.validate_clock(data)
        state = await app_store.patch_state(user_id, patch=data, note=note)
        return {"user_id": user_id, "state": state.model_dump()}

    @app_mcp_server.tool(
        name="reset_state",
        description="Reset the user's state to a new blank object.",
    )
    async def _mcp_reset_state(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        _authorize_state(user_id)
        if enable_dynamic_events:
            dynamic_events.cancel_dynamic_events(user_id)
        elif enable_dm_model:
            dm_model.cancel(user_id)
        state = await app_store.reset_state(user_id)
        return {"user_id": user_id, "state": state.model_dump()}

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

    # TeamChat-inspired MCP tools for retrieving and sending messages
    @app_mcp_server.tool(
        name="list_channels",
        description="List available mock TeamChat channels and membership details.",
    )
    async def _mcp_list_channels(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        channels = await app_teamchat_service.list_channels(user_id)
        return {"user_id": user_id, "channels": channels}

    @app_mcp_server.tool(
        name="invite_channel_member",
        description="Add a user to a channel by id.",
    )
    async def _mcp_invite_channel_member(
        channel_id: str,
        member_id: str,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        result = await app_teamchat_service.invite_channel_member(
            user_id, channel_id=channel_id, member_id=member_id
        )
        return {"user_id": user_id, "channel": result["channel"], "teamchat": result["teamchat"]}

    @app_mcp_server.tool(
        name="remove_channel_member",
        description="Remove a user from a channel by id.",
    )
    async def _mcp_remove_channel_member(
        channel_id: str,
        member_id: str,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        result = await app_teamchat_service.remove_channel_member(
            user_id, channel_id=channel_id, member_id=member_id
        )
        return {"user_id": user_id, "channel": result["channel"], "teamchat": result["teamchat"]}

    @app_mcp_server.tool(
        name="list_dms",
        description="List available mock direct message conversations.",
    )
    async def _mcp_list_dms(user_cookie: Optional[str] = None) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        dms = await app_teamchat_service.list_dms(user_id)
        return {"user_id": user_id, "dms": dms}

    @app_mcp_server.tool(
        name="get_conversation_history",
        description="Fetch recent messages for a channel or DM conversation.",
    )
    async def _mcp_conversation_history(
        conversation_id: str,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        messages = await app_teamchat_service.conversation_history(
            user_id, conversation_id=conversation_id
        )
        return {"user_id": user_id, "conversation_id": conversation_id, "messages": messages}

    @app_mcp_server.tool(
        name="send_teamchat_message",
        description="Send a mock TeamChat message to a channel or DM. Provide conversation_type as channel or dm.",
    )
    async def _mcp_send_message(
        conversation_id: str,
        conversation_type: str,
        content: str,
        thread_id: Optional[str] = None,
        user_cookie: Optional[str] = None,
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        await sync_revision(app_store, user_id)
        result = await app_teamchat_service.send_message(
            user_id,
            conversation_id=conversation_id,
            conversation_type=conversation_type,
            content=content,
            attachments=None,
            mentions=None,
            thread_id=thread_id,
        )
        if enable_dm_model:
            await dm_model.respond(
                app_store, user_id, conversation_id, conversation_type, result["message"]
            )
        elif enable_dynamic_events:
            await dynamic_events.check_action_triggers(
                user_id,
                {
                    "content": result["message"]["content"],
                    "conversation_id": conversation_id,
                    "conversation_type": conversation_type,
                },
            )
        return {"user_id": user_id, "message": result["message"], "teamchat": result["teamchat"]}

    @app_mcp_server.tool(
        name="get_thread",
        description="Retrieve a mock TeamChat thread including parent and replies.",
    )
    async def _mcp_get_thread(
        thread_id: str, user_cookie: Optional[str] = None
    ) -> Dict[str, Any]:
        user_id = _resolve_user_cookie(user_cookie)
        thread = await app_teamchat_service.get_thread(user_id, thread_id=thread_id)
        return {"user_id": user_id, **thread}

    if include_exchange:
        app_instance.include_router(exchange.build_router(app_store, api_prefix, app_get_user_id))

    for router in extra_routers or ():
        app_instance.include_router(router)

    # Mount MCP Streamable HTTP app at /mcp for remote access
    if mount_mcp:
        app_instance.mount("/mcp", app_mcp_http_app)

    # ── Serve pre-built frontend (SPA) ────────────────────────────────
    resolved_dist = Path(dist_dir) if dist_dir is not None else _DIST_DIR
    if resolved_dist.is_dir():
        app_instance.mount(
            "/assets",
            StaticFiles(directory=resolved_dist / "assets"),
            name="frontend-assets",
        )

        @app_instance.get("/{full_path:path}")
        async def _spa_fallback(full_path: str):
            # Serve actual files first (e.g. teamchat.png, vite.svg)
            candidate = resolved_dist / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            # Otherwise return index.html for SPA routing
            return HTMLResponse((resolved_dist / "index.html").read_text())

    app_instance.state.settings = app_settings
    app_instance.state.store = app_store
    app_instance.state.teamchat_service = app_teamchat_service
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
        "mcp_info": _mcp_info,
        "mcp_list_channels": _mcp_list_channels,
        "mcp_invite_channel_member": _mcp_invite_channel_member,
        "mcp_remove_channel_member": _mcp_remove_channel_member,
        "mcp_list_dms": _mcp_list_dms,
        "mcp_conversation_history": _mcp_conversation_history,
        "mcp_send_message": _mcp_send_message,
        "mcp_get_thread": _mcp_get_thread,
    }
    return app_instance


app = create_app(store=store, teamchat_service=teamchat_service)
mcp_server = app.state.mcp_server
mcp_http_app = app.state.mcp_http_app
lifespan = app.state.lifespan
get_user_id = app.state.get_user_id

mcp_get_state = app.state.mcp_tools["mcp_get_state"]
mcp_replace_state = app.state.mcp_tools["mcp_replace_state"]
mcp_patch_state = app.state.mcp_tools["mcp_patch_state"]
mcp_reset_state = app.state.mcp_tools["mcp_reset_state"]
mcp_info = app.state.mcp_tools["mcp_info"]
mcp_list_channels = app.state.mcp_tools["mcp_list_channels"]
mcp_invite_channel_member = app.state.mcp_tools["mcp_invite_channel_member"]
mcp_remove_channel_member = app.state.mcp_tools["mcp_remove_channel_member"]
mcp_list_dms = app.state.mcp_tools["mcp_list_dms"]
mcp_conversation_history = app.state.mcp_tools["mcp_conversation_history"]
mcp_send_message = app.state.mcp_tools["mcp_send_message"]
mcp_get_thread = app.state.mcp_tools["mcp_get_thread"]
