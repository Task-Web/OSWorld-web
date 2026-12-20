import pytest
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from app import dynamic_events, main
from app.main import app as default_app, create_app, store as default_store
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

    cookie = {"cookie": "isolated-user"}
    async with (
        AsyncClient(transport=ASGITransport(app=app_a), base_url="http://testserver") as client_a,
        AsyncClient(transport=ASGITransport(app=app_b), base_url="http://testserver") as client_b,
        AsyncClient(transport=ASGITransport(app=default_app), base_url="http://testserver") as client_default,
    ):
        resp = await client_a.put(
            "/api/state",
            params=cookie,
            json={"data": {"marker": "only-in-a"}},
        )
        assert resp.status_code == 200
        assert (await client_a.get("/api/state", params=cookie)).json()["state"]["data"]["marker"] == "only-in-a"
        assert "marker" not in (await client_b.get("/api/state", params=cookie)).json()["state"]["data"]
        assert "marker" not in (await client_default.get("/api/state", params=cookie)).json()["state"]["data"]

        upload = await client_a.post(
            "/api/files",
            params=cookie,
            files={"files": ("note.txt", b"secret-a", "text/plain")},
        )
        assert upload.status_code == 200
        uploaded_file = upload.json()["files"][0]
        assert (await client_a.get(uploaded_file["url"], params=cookie)).content == b"secret-a"
        assert (await client_b.get(uploaded_file["url"], params=cookie)).status_code == 404
        assert (dir_a / "isolated-user" / uploaded_file["filename"]).is_file()
        assert not (dir_b / "isolated-user" / uploaded_file["filename"]).exists()


@pytest.mark.asyncio
async def test_create_app_supports_custom_store_routers_middlewares_and_disabled_events(tmp_path):
    custom_store = StateStore()
    extra = APIRouter()

    @extra.get("/api/workflow-records/{name}")
    async def read_record(name: str):
        return {"name": name, "ok": True}

    async def boundary(request, call_next):
        if request.url.path == "/api/state" and request.method != "GET":
            return JSONResponse({"detail": "blocked"}, status_code=403)
        return await call_next(request)

    custom_app = create_app(
        store=custom_store,
        files_dir=tmp_path / "uploads",
        enable_dynamic_events=False,
        extra_routers=[extra],
        extra_middlewares=[boundary],
    )
    assert custom_app.state.store is custom_store
    assert dynamic_events._store_ref is default_store

    async with AsyncClient(transport=ASGITransport(app=custom_app), base_url="http://testserver") as client:
        assert (await client.get("/_osworld/healthz")).json()["site"] == "mailhub"
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/redoc")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
        assert (await client.get("/api/workflow-records/brief.txt")).json() == {
            "name": "brief.txt",
            "ok": True,
        }
        assert (await client.put("/api/state", json={"data": {}})).status_code == 403

        sent = await client.post(
            "/api/mail/send",
            params={"cookie": "factory-user"},
            json={"to": "alex@example.test", "subject": "Hi", "body": "Body"},
        )
        assert sent.status_code == 200
        assert await custom_store.contains_state("factory-user")
        assert not await default_store.contains_state("factory-user")


def test_module_level_symbols_preserved():
    assert main.app.state.store is main.store
    assert main.files_dir == main.settings.files_dir
    assert main.mcp_server is main.app.state.mcp_server
    assert callable(main.mcp_reset_state)
    assert callable(main.get_user_id)
