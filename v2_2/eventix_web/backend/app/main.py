import json
import mimetypes
import os
import platform
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from mcp.server.fastmcp import FastMCP

from .config import Settings, get_settings
from .file_store import FileStore
from .schemas import (
    FileMetadata,
    InfoResponse,
    StatePatchRequest,
    StateRequest,
    StateResponse,
)
from .state_store import StateStore
from .timed_sale import Problem, TimedSaleService


def _load_seed_catalog(data_dir: str) -> Dict[str, Any]:
    base_dir = Path(data_dir).resolve()

    def read_json(name: str) -> Optional[Dict[str, Any]]:
        path = base_dir / name
        if not path.exists():
            return None
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    concerts = read_json("concerts.json")
    venues = read_json("venues.json")
    cities = read_json("cities.json")

    seat_maps: Dict[str, Any] = {}
    if isinstance(venues, dict):
        for venue in venues.get("venues", []):
            seat_file = venue.get("seatMapFile")
            if not seat_file or seat_file in seat_maps:
                continue
            seat_data = read_json(seat_file)
            if seat_data is not None:
                seat_maps[seat_file] = seat_data

    return {
        "concerts": concerts or {},
        "venues": venues or {},
        "cities": cities or {},
        "seatMaps": seat_maps,
    }


def _build_initial_state(settings: Settings) -> Dict[str, Any]:
    return {
        "catalog": _load_seed_catalog(settings.data_dir),
        "cart": {"items": [], "selectedSeats": []},
        "orders": [],
        "preferences": {"currency": "USD"},
        "uploads": [],
        "inventory": {"availableSeatsByConcert": {}},
    }


settings = get_settings()
store = StateStore(initial_state_factory=lambda: _build_initial_state(settings))
file_store = FileStore("files", settings.api_prefix)
timed_sales = TimedSaleService()

tags_metadata = [
    {"name": "state", "description": "Manage per-user experiment state"},
    {"name": "files", "description": "Upload and fetch files scoped to a user cookie"},
    {"name": "system", "description": "Environment and health information"},
]


def _resolve_user_cookie(provided: Optional[str]) -> str:
    return provided if provided else str(uuid.uuid4())


def _set_user_cookie(response: Response, user_id: str, settings: Settings) -> None:
    response.set_cookie(
        settings.cookie_name,
        user_id,
        max_age=settings.cookie_max_age,
        httponly=False,
        samesite="lax",
    )


mcp_server = FastMCP(
    name=f"{settings.app_name} MCP",
    instructions=(
        "Streamable HTTP MCP interface mirroring the REST API. "
        "Supply user_cookie to reuse the same per-user state; "
        "omit to generate a new cookie-backed state."
    ),
    host="0.0.0.0",
    streamable_http_path="/",
)

mcp_http_app = mcp_server.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    mcp_ctx = mcp_server.session_manager.run()
    await mcp_ctx.__aenter__()
    try:
        yield
    finally:
        await mcp_ctx.__aexit__(None, None, None)


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    openapi_tags=tags_metadata,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def get_user_id(
    request: Request, response: Response, settings: Settings = Depends(get_settings)
) -> str:
    cookie_override = request.query_params.get("cookie")
    user_id = cookie_override or request.cookies.get(settings.cookie_name)
    if not user_id:
        user_id = str(uuid.uuid4())
    _set_user_cookie(response, user_id, settings)
    return user_id


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("x-request-id", str(uuid.uuid4()))
    response: JSONResponse = await call_next(request)
    response.headers["x-request-id"] = request_id
    return response


@app.get("/health", tags=["system"])
async def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/_osworld/healthz", tags=["system"])
async def osworld_healthz() -> Dict[str, Any]:
    return {
        "ok": True,
        "site": "eventix-backend",
        "ready": True,
        "status": "ok",
    }


@app.get("/state-doc", tags=["system"])
async def state_doc():
    from pathlib import Path

    content = Path("/app/STATE.md").read_text(encoding="utf-8")
    return Response(content=content, media_type="text/plain; charset=utf-8")


@app.get(f"{settings.api_prefix}/state", response_model=StateResponse, tags=["state"])
async def get_state(
    event: Optional[str] = None, user_id: str = Depends(get_user_id)
) -> StateResponse:
    state = await store.get_state(user_id)
    return StateResponse(
        user_id=user_id, state=timed_sales.project(user_id, state, event)
    )


@app.put(
    f"{settings.api_prefix}/state",
    response_model=StateResponse,
    tags=["state"],
    summary="Replace state",
)
async def put_state(
    payload: StateRequest, user_id: str = Depends(get_user_id)
) -> StateResponse:
    if user_id in timed_sales.sessions:
        raise HTTPException(409, "Timed-sale sessions cannot be replaced")
    if "timedSale" in payload.data:
        try:
            timed_sales.configure(user_id, payload.data["timedSale"])
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(400, "Invalid timed-sale configuration") from exc
        payload.data = {k: v for k, v in payload.data.items() if k != "timedSale"}
    next_state = {"data": payload.data, "note": payload.note}
    if payload.meta is not None:
        next_state["meta"] = payload.meta
    state = await store.replace_state(user_id, next_state)
    # Independent browser state; one shared authoritative sale world.
    for session, owner in timed_sales.owners.items():
        if owner == user_id and session != user_id:
            await store.replace_state(session, next_state)
    return StateResponse(user_id=user_id, state=timed_sales.project(user_id, state))


@app.patch(
    f"{settings.api_prefix}/state",
    response_model=StateResponse,
    tags=["state"],
    summary="Merge into existing state",
)
async def patch_state(
    payload: StatePatchRequest,
    event: Optional[str] = None,
    user_id: str = Depends(get_user_id),
) -> StateResponse:
    if user_id in timed_sales.sessions and set(payload.data) - {"cart", "preferences"}:
        raise HTTPException(
            409, "Timed-sale inventory, orders and rules are backend-owned"
        )
    if "timedSale" in payload.data:
        raise HTTPException(400, "Configure timed sales with a fresh state replacement")
    state = await store.patch_state(user_id, patch=payload.data, note=payload.note)
    return StateResponse(
        user_id=user_id, state=timed_sales.project(user_id, state, event)
    )


@app.delete(
    f"{settings.api_prefix}/state",
    response_model=StateResponse,
    tags=["state"],
    summary="Reset and clear state",
)
async def delete_state(user_id: str = Depends(get_user_id)) -> StateResponse:
    if user_id in timed_sales.sessions:
        raise HTTPException(409, "Timed-sale sessions cannot be reset")
    file_store.delete_user_files(user_id)
    state = await store.reset_state(user_id)
    return StateResponse(user_id=user_id, state=state)


@app.exception_handler(Problem)
async def timed_sale_error(request: Request, exc: Problem):
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@app.get(f"{settings.api_prefix}/timed-sale")
async def timed_sale_state(
    event: Optional[str] = None, user_id: str = Depends(get_user_id)
):
    return timed_sales.public(user_id, event)


@app.post(f"{settings.api_prefix}/timed-sale/start")
async def timed_sale_start(request: Request, user_id: str = Depends(get_user_id)):
    timed_sales.authorize(user_id, request.headers.get("x-timed-sale-operator"))
    timed_sales.get(user_id).arm()
    return timed_sales.public(user_id)


@app.post(f"{settings.api_prefix}/timed-sale/freeze")
async def timed_sale_freeze(request: Request, user_id: str = Depends(get_user_id)):
    timed_sales.authorize(user_id, request.headers.get("x-timed-sale-operator"))
    return timed_sales.get(user_id).freeze()


@app.post(f"{settings.api_prefix}/timed-sale/hold")
async def timed_sale_hold(
    payload: Dict[str, Any],
    event: Optional[str] = None,
    user_id: str = Depends(get_user_id),
):
    sale = timed_sales.get(user_id)
    hold = timed_sales.reserve(
        user_id, payload.get("seatIds"), event_id=event, group=payload.get("group")
    )
    return {**hold, "quote": timed_sales.quote(sale, hold)}


@app.post(f"{settings.api_prefix}/timed-sale/release")
async def timed_sale_release(
    payload: Dict[str, Any],
    event: Optional[str] = None,
    user_id: str = Depends(get_user_id),
):
    hold_id = payload.get("holdId")
    if not isinstance(hold_id, str):
        raise HTTPException(400, "A hold ID is required")
    if timed_sales.get(user_id).config.get("events"):
        timed_sales.require_hold_scope(user_id, hold_id, event)
    timed_sales.get(user_id).release(
        hold_id, account_id=timed_sales.account_for(user_id)
    )
    return {"released": True}


@app.post(f"{settings.api_prefix}/timed-sale/pay")
async def timed_sale_pay(
    payload: Dict[str, Any],
    event: Optional[str] = None,
    user_id: str = Depends(get_user_id),
):
    if payload.get("insurance") or payload.get("termsAgreed") is not True:
        raise HTTPException(
            400,
            "Agree to the purchase terms; extra insurance is outside this booking plan",
        )
    hold_id = payload.get("holdId")
    if not isinstance(hold_id, str):
        raise HTTPException(400, "A hold ID is required")
    sale = timed_sales.get(user_id)
    if sale.config.get("events"):
        timed_sales.require_hold_scope(user_id, hold_id, event)
    order = sale.pay(
        hold_id,
        payload.get("requestId"),
        payload.get("formData"),
        account_id=timed_sales.account_for(user_id),
    )
    return {
        **order,
        **timed_sales.quote(sale, sale.holds[hold_id]),
        "orderNumber": order["id"],
        "totalPaid": order["cost"],
    }


@app.get(f"{settings.api_prefix}/marketplace/{{platform}}")
async def market_state(platform: str, user_id: str = Depends(get_user_id)):
    if platform not in {"facebook", "xiaohongshu"}:
        raise HTTPException(404, "Marketplace not found")
    return timed_sales.get(user_id).market_state(platform)


@app.post(f"{settings.api_prefix}/marketplace/{{platform}}/inquire")
async def market_inquire(
    platform: str, payload: Dict[str, Any], user_id: str = Depends(get_user_id)
):
    sale = timed_sales.get(user_id)
    sale.inquire(
        platform,
        payload.get("offerId"),
        payload.get("message"),
        payload.get("messageId"),
    )
    return sale.market_state(platform)


@app.post(f"{settings.api_prefix}/marketplace/{{platform}}/decline")
async def market_decline(
    platform: str, payload: Dict[str, Any], user_id: str = Depends(get_user_id)
):
    sale = timed_sales.get(user_id)
    sale.decline(platform, payload.get("offerId"), payload.get("reason"))
    return sale.market_state(platform)


@app.post(f"{settings.api_prefix}/marketplace/{{platform}}/reserve")
async def market_reserve(
    platform: str,
    payload: Dict[str, Any],
    event: Optional[str] = None,
    user_id: str = Depends(get_user_id),
):
    sale = timed_sales.get(user_id)
    offer_id = payload.get("offerId")
    offer = sale.offers.get(offer_id) if isinstance(offer_id, str) else None
    if not offer or offer["platform"] != platform:
        raise HTTPException(404, "Listing not found")
    hold = timed_sales.reserve(
        user_id, offer["seatIds"], event_id=event, group=payload.get("group"),
        offer_id=offer_id, quote_id=payload.get("quoteId"),
    )
    return {**hold, "quote": timed_sales.quote(sale, hold)}


@app.post(f"{settings.api_prefix}/timed-sale/offer-quote")
async def review_offer(
    payload: Dict[str, Any],
    event: Optional[str] = None,
    user_id: str = Depends(get_user_id),
):
    if timed_sales.get(user_id).config.get("events"):
        timed_sales.require_offer_scope(user_id, payload.get("offerId"), event)
    return timed_sales.get(user_id).review_offer(payload.get("offerId"))


@app.post(f"{settings.api_prefix}/marketplace/{{platform}}/deposit")
async def market_deposit(
    platform: str, payload: Dict[str, Any], user_id: str = Depends(get_user_id)
):
    return timed_sales.get(user_id).pay_seller_deposit(
        platform, payload.get("offerId"), payload.get("requestId")
    )


@app.post(
    f"{settings.api_prefix}/files",
    response_model=List[FileMetadata],
    tags=["files"],
    summary="Upload files for the current user",
)
async def upload_files(
    files: List[UploadFile] = File(...), user_id: str = Depends(get_user_id)
) -> List[FileMetadata]:
    return [file_store.save_upload(upload, user_id) for upload in files]


@app.get(
    f"{settings.api_prefix}/files",
    response_model=List[FileMetadata],
    tags=["files"],
    summary="List files for the current user",
)
async def list_files(user_id: str = Depends(get_user_id)) -> List[FileMetadata]:
    return file_store.list_files(user_id)


@app.get(
    f"{settings.api_prefix}/files/{{filename}}",
    tags=["files"],
    summary="Fetch a stored file for the current user",
)
async def get_file(filename: str, user_id: str = Depends(get_user_id)) -> FileResponse:
    target_path = file_store.get_file_path(user_id, filename)
    if not target_path:
        raise HTTPException(status_code=404, detail="File not found")
    display_name = filename.split("__", 1)[1] if "__" in filename else filename
    media_type = mimetypes.guess_type(display_name)[0] or "application/octet-stream"
    response = FileResponse(target_path, media_type=media_type, filename=display_name)
    _set_user_cookie(response, user_id, settings)
    return response


@app.get(
    f"{settings.api_prefix}/info",
    response_model=InfoResponse,
    tags=["system"],
    summary="System and request info",
)
async def info(request: Request, user_id: str = Depends(get_user_id)) -> InfoResponse:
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
        app_name=settings.app_name,
        python_version=runtime_env["python_version"],
        env=runtime_env,
        request=request_info,
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
            "request_id": request.headers.get("x-request-id"),
        },
    )


@mcp_server.tool(
    name="info",
    description="Return backend environment info and the resolved user id.",
)
async def mcp_info(user_cookie: Optional[str] = None) -> Dict[str, Any]:
    user_id = _resolve_user_cookie(user_cookie)
    runtime_env = {
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "env_mode": os.getenv("ENV", "dev"),
    }
    return {
        "app_name": settings.app_name,
        "user_id": user_id,
        "env": runtime_env,
    }


app.mount("/mcp", mcp_http_app)
