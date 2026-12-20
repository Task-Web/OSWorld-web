import pytest
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from app import main
from app.file_store import FileStore
from app.init_banking_data import generate_banking_state
from app.main import (
    app as default_app,
    create_app,
    file_store as default_file_store,
    store as default_store,
)
from app.state_store import StateStore


@pytest.mark.asyncio
async def test_create_app_instances_have_isolated_stores_and_files(tmp_path):
    dir_a = tmp_path / "files_a"
    dir_b = tmp_path / "files_b"
    app_a = create_app(files_dir=dir_a)
    app_b = create_app(files_dir=dir_b)

    assert app_a is not default_app
    assert app_a.state.store is not default_store
    assert app_a.state.store is not app_b.state.store
    assert app_a.state.file_store is not default_file_store

    cookie = {"cookie": "vb-isolated"}
    async with (
        AsyncClient(transport=ASGITransport(app=app_a), base_url="http://testserver") as client_a,
        AsyncClient(transport=ASGITransport(app=app_b), base_url="http://testserver") as client_b,
        AsyncClient(transport=ASGITransport(app=default_app), base_url="http://testserver") as client_default,
    ):
        state_a = generate_banking_state()
        state_a["user_profile"] = {**state_a.get("user_profile", {}), "first_name": "IsolatedAlice"}
        seed = await client_a.put("/api/state", params=cookie, json={"data": state_a})
        assert seed.status_code == 200
        dash_a = (await client_a.get("/api/vaultbank/dashboard", params=cookie)).json()["data"]
        dash_b = (await client_b.get("/api/vaultbank/dashboard", params=cookie)).json()["data"]
        dash_def = (await client_default.get("/api/vaultbank/dashboard", params=cookie)).json()["data"]
        assert dash_a["user_profile"]["first_name"] == "IsolatedAlice"
        assert (dash_b["user_profile"] or {}).get("first_name") != "IsolatedAlice"
        assert (dash_def["user_profile"] or {}).get("first_name") != "IsolatedAlice"

        up = await client_a.post(
            "/api/files",
            params=cookie,
            files={"files": ("statement.txt", b"bank-a", "text/plain")},
        )
        assert up.status_code == 200
        uploaded = up.json()[0]
        assert (await client_a.get(uploaded["url"], params=cookie)).content == b"bank-a"
        assert (await client_b.get(uploaded["url"], params=cookie)).status_code == 404
        assert (dir_a / "vb-isolated" / uploaded["filename"]).is_file()
        assert not (dir_b / "vb-isolated" / uploaded["filename"]).exists()


@pytest.mark.asyncio
async def test_create_app_supports_custom_store_file_store_routers_and_middlewares(tmp_path):
    custom_store = StateStore()
    custom_files = FileStore(str(tmp_path / "custom_files"), "/api")
    extra = APIRouter()

    @extra.get("/api/workflow-records/{name}")
    async def read_record(name: str):
        return {"ledger": name}

    async def read_only_boundary(request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not request.url.path.startswith("/mcp"):
            return JSONResponse({"detail": "read-only banking workspace"}, status_code=403)
        return await call_next(request)

    custom_app = create_app(
        store=custom_store,
        file_store=custom_files,
        extra_routers=[extra],
        extra_middlewares=[read_only_boundary],
    )
    assert custom_app.state.store is custom_store
    assert custom_app.state.file_store is custom_files

    custom_state = generate_banking_state()
    custom_state["marker"] = "custom-only"
    await custom_store.replace_state("vb-custom", {"data": custom_state})
    async with AsyncClient(transport=ASGITransport(app=custom_app), base_url="http://testserver") as client:
        assert (await client.get("/_osworld/healthz")).json()["site"] == "vaultbank"
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/redoc")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
        assert (await client.get("/api/workflow-records/q4.txt")).json() == {"ledger": "q4.txt"}

        accounts = await client.get("/api/accounts", params={"cookie": "vb-custom"})
        assert accounts.status_code == 200
        assert len(accounts.json()) > 0
        assert (await client.post("/api/transfer", params={"cookie": "vb-custom"}, json={})).status_code == 403
        assert "marker" not in (await default_store.get_state("vb-custom")).data


def test_module_level_symbols_preserved():
    assert main.app.state.store is main.store
    assert main.app.state.file_store is main.file_store
    assert main.files_dir == main.settings.files_dir
    assert main.mcp_server is main.app.state.mcp_server
    assert callable(main.mcp_get_accounts)
    assert callable(main.get_user_id)
