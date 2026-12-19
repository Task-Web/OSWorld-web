import pytest
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from app import dynamic_events, main
from app.main import (
    app as default_app,
    create_app,
    store as default_store,
    teamchat_service as default_service,
)
from app.state_store import StateStore
from app.teamchat_service import TeamChatService


@pytest.mark.asyncio
async def test_create_app_instances_are_isolated_from_default_and_each_other(tmp_path):
    dir_a = tmp_path / "files_a"
    dir_b = tmp_path / "files_b"
    app_a = create_app(files_dir=dir_a)
    app_b = create_app(files_dir=dir_b)

    assert app_a is not default_app
    assert app_a.state.store is not default_store
    assert app_a.state.store is not app_b.state.store
    assert app_a.state.teamchat_service is not default_service

    cookie = {"cookie": "tc-isolated"}
    async with (
        AsyncClient(transport=ASGITransport(app=app_a), base_url="http://testserver") as client_a,
        AsyncClient(transport=ASGITransport(app=app_b), base_url="http://testserver") as client_b,
        AsyncClient(transport=ASGITransport(app=default_app), base_url="http://testserver") as client_default,
    ):
        sent = await client_a.post(
            "/api/teamchat/message",
            params=cookie,
            json=dict(conversation_id="general", conversation_type="channel", content="Only in A"),
        )
        assert sent.status_code == 200
        msgs_a = (await client_a.get("/api/teamchat/workspace", params=cookie)).json()["teamchat"]["messages"]["general"]
        msgs_b = (await client_b.get("/api/teamchat/workspace", params=cookie)).json()["teamchat"]["messages"]["general"]
        msgs_def = (await client_default.get("/api/teamchat/workspace", params=cookie)).json()["teamchat"]["messages"]["general"]
        assert any(m["content"] == "Only in A" for m in msgs_a)
        assert not any(m["content"] == "Only in A" for m in msgs_b)
        assert not any(m["content"] == "Only in A" for m in msgs_def)

        up = await client_a.post(
            "/api/files",
            params=cookie,
            files={"files": ("spec.txt", b"teamchat-a", "text/plain")},
        )
        assert up.status_code == 200
        uploaded = up.json()["files"][0]
        assert (await client_a.get(uploaded["url"], params=cookie)).content == b"teamchat-a"
        assert (await client_b.get(uploaded["url"], params=cookie)).status_code == 404
        assert (dir_a / "tc-isolated" / uploaded["filename"]).is_file()
        assert not (dir_b / "tc-isolated" / uploaded["filename"]).exists()


@pytest.mark.asyncio
async def test_create_app_supports_custom_store_service_routers_and_middlewares(tmp_path):
    custom_store = StateStore()
    custom_service = TeamChatService(custom_store)
    extra = APIRouter()

    @extra.get("/api/workflow-records/{name}")
    async def read_record(name: str):
        return {"record": name}

    async def boundary(request, call_next):
        if request.url.path == "/api/state" and request.method != "GET":
            return JSONResponse({"detail": "state editing disabled"}, status_code=403)
        return await call_next(request)

    custom_app = create_app(
        store=custom_store,
        teamchat_service=custom_service,
        files_dir=tmp_path / "uploads",
        enable_dynamic_events=False,
        enable_dm_model=False,
        extra_routers=[extra],
        extra_middlewares=[boundary],
    )
    assert custom_app.state.store is custom_store
    assert custom_app.state.teamchat_service is custom_service
    assert dynamic_events._store_ref is default_store

    async with AsyncClient(transport=ASGITransport(app=custom_app), base_url="http://testserver") as client:
        assert (await client.get("/_osworld/healthz")).json()["site"] == "teamchat"
        assert (await client.get("/docs")).status_code == 404
        assert (await client.get("/redoc")).status_code == 404
        assert (await client.get("/openapi.json")).status_code == 404
        assert (await client.get("/api/workflow-records/policy.md")).json() == {"record": "policy.md"}
        assert (await client.put("/api/state", json={"data": {}})).status_code == 403

        res = await client.post(
            "/api/teamchat/message",
            params={"cookie": "custom-tc-user"},
            json=dict(conversation_id="general", conversation_type="channel", content="Hello custom"),
        )
        assert res.status_code == 200
        assert await custom_store.contains_state("custom-tc-user")
        assert not await default_store.contains_state("custom-tc-user")


def test_module_level_symbols_preserved():
    assert main.app.state.store is main.store
    assert main.app.state.teamchat_service is main.teamchat_service
    assert main.files_dir == main.settings.files_dir
    assert main.mcp_server is main.app.state.mcp_server
    assert callable(main.mcp_reset_state)
    assert callable(main.get_user_id)
