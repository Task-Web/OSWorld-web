"""Exercise both origins using the runtime staged by the task in the build context."""

import asyncio
import hashlib
import os
import sys
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer
from playwright.async_api import async_playwright, expect

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from server import Desktop, applications


def test_play_reconnect_and_seal(tmp_path):
    asyncio.run(play_reconnect_and_seal(tmp_path))


async def play_reconnect_and_seal(storage):
    runtime = Path(os.environ.get("YOTTAMINX_RUNTIME", APP / "runtime")).resolve()
    sys.path.insert(0, str(runtime.parent))
    from runtime.core import apply_move, load_model

    model = load_model(runtime / "public/model.js")
    initial = {
        "colors": apply_move(
            model["target"], {"face": 1, "from": 1, "to": 1, "steps": 1}, model
        )
    }
    async with async_playwright() as pw:
        engine = await pw.chromium.launch(
            executable_path=os.environ.get("CHROME_EXECUTABLE"),
            args=["--enable-unsafe-swiftshader"],
        )
        desktop = Desktop(runtime, engine, storage)
        user_app, admin_app = applications(desktop)
        async with TestClient(TestServer(user_app)) as player, TestClient(
            TestServer(admin_app)
        ) as admin:
            try:
                assert (await admin.get("/health")).status == 200
                assert (await player.get("/ready")).status == 503
                assert (await admin.get("/evidence")).status == 409
                for path in (
                    "/api/session",
                    "/api/action",
                    "/api/revision",
                    "/public/model.js",
                    "/runtime/server.py",
                    "/initial.json",
                    "/start",
                    "/stop",
                    "/evidence",
                ):
                    assert (await player.get(path)).status == 404
                assert (
                    await admin.post(
                        "/start",
                        json={
                            "initial": initial,
                            "disturbances": [],
                            "episode": "test",
                        },
                    )
                ).status == 200
                assert (
                    await admin.post(
                        "/start",
                        json={
                            "initial": initial,
                            "disturbances": [],
                            "episode": "test",
                        },
                    )
                ).status == 409
                assert (await player.get("/ready")).status == 200
                guest = await engine.new_page(
                    viewport={"width": 1920, "height": 1080}, has_touch=True
                )
                await guest.goto(str(player.make_url("/")))
                await guest.wait_for_function(
                    "document.querySelector('output').textContent === ''"
                )
                if await desktop.page.locator("#helpDialog").is_visible():
                    await tap(guest, desktop.page, "#helpDialog .modal-close")

                face = desktop.page.locator("#selectedFaceText")
                layer = desktop.page.locator("#selectedLayerText")
                await guest.keyboard.press("PageDown")
                await expect(face).to_have_text("FACE B")
                await guest.keyboard.press("PageUp")
                await expect(face).to_have_text("FACE A")
                await guest.keyboard.press("Shift+Digit1")
                await expect(layer).to_have_text("Layer 10")
                await guest.keyboard.press("Shift+Digit8")
                await expect(layer).to_have_text("Layer 17")
                await guest.keyboard.press("Digit1")
                await expect(layer).to_have_text("Layer 01")

                async def frame():
                    response = await player.get("/frame")
                    assert response.content_type == "image/png"
                    return hashlib.sha256(await response.read()).digest()

                before = await frame()
                await tap(guest, desktop.page, "#targetBtn")
                await desktop.page.locator("#targetDialog").wait_for()
                assert before != await frame()
                await tap(guest, desktop.page, "#targetDialog .modal-close")
                canvas = await desktop.page.locator("#puzzle").bounding_box()
                x = round(canvas["x"] + canvas["width"] / 2)
                y = round(canvas["y"] + canvas["height"] / 2)
                view_expr = (
                    "JSON.parse(localStorage.getItem('yottaminx-preferences')).view"
                )

                async def view():
                    return await desktop.page.evaluate(view_expr)

                async def changed(key, old):
                    for _ in range(70):
                        if abs((await view())[key] - old[key]) > 0.001:
                            return
                        await asyncio.sleep(0.05)
                    raise AssertionError(f"Remote camera {key} did not move")

                old = await view()
                await guest.mouse.move(x, y)
                await guest.mouse.down()
                await guest.mouse.move(x + 100, y, steps=8)
                await guest.mouse.up()
                await changed("yaw", old)
                old = await view()
                await guest.mouse.wheel(0, 120)
                await changed("distance", old)
                old = await view()
                gestures = await guest.context.new_cdp_session(guest)
                for kind, offsets in (
                    ("touchStart", [-40, 40]),
                    ("touchMove", [-90, 90]),
                    ("touchEnd", []),
                ):
                    await gestures.send(
                        "Input.dispatchTouchEvent",
                        {
                            "type": kind,
                            "touchPoints": [
                                {"id": idx + 1, "x": x + offset, "y": y}
                                for idx, offset in enumerate(offsets)
                            ],
                        },
                    )
                await changed("distance", old)
                await guest.keyboard.press("Home")
                await tap(guest, desktop.page, "#cwBtn")
                for _ in range(100):
                    if desktop.game.service.session.cursor == 1:
                        break
                    await asyncio.sleep(0.05)
                assert desktop.game.service.session.cursor == 1
                # A second connection cannot take over a live player's desktop.
                from aiohttp import WSServerHandshakeError
                try:
                    await player.ws_connect("/input")
                except WSServerHandshakeError as error:
                    assert error.status == 409
                else:
                    raise AssertionError("A second operator acquired the input connection")
                await guest.reload()
                await guest.wait_for_function(
                    "document.querySelector('output').textContent === ''"
                )
                await tap(guest, desktop.page, "#submitBtn")
                await tap(guest, desktop.page, "#confirmSubmit button[value=cancel]")
                await desktop.page.locator("#confirmSubmit").wait_for(state="hidden")
                assert not desktop.game.service.submitted
                await tap(guest, desktop.page, "#submitBtn")
                await tap(guest, desktop.page, "#confirmSubmit button[value=submit]")
                await desktop.page.get_by_role(
                    "button", name="Submitted", exact=True
                ).wait_for()
                await guest.close()
                await desktop.close()
                await desktop.restore()
                assert desktop.game.service.submitted
                assert desktop.game.service.session.cursor == 1
                assert (await admin.post("/stop")).status == 200
                first = await (await admin.get("/evidence")).json()
                assert (
                    first["submitted"]
                    and first["episode"] == "test"
                    and first["actions"]
                    and len(first["colors"]) == len(initial["colors"])
                )
                assert (await player.get("/ready")).status == 503
                assert (await player.get("/frame")).status == 503
                assert (await admin.post("/stop")).status == 200
                assert await (await admin.get("/evidence")).json() == first
                recovered = Desktop(runtime, None, storage)
                await recovered.restore()
                assert recovered.page is None
                async with TestClient(
                    TestServer(applications(recovered)[1])
                ) as after_restart:
                    assert await (await after_restart.get("/evidence")).json() == first
                    assert (await after_restart.post("/stop")).status == 200
                    assert (
                        await after_restart.post(
                            "/start",
                            json={
                                "episode": "other",
                                "initial": initial,
                                "disturbances": [],
                            },
                        )
                    ).status == 409
            finally:
                await desktop.close()
                await engine.close()


async def tap(guest, remote, selector):
    # Only this test knows the remote DOM. Player actions go through the visible canvas.
    control = remote.locator(selector)
    await expect(control).to_be_visible()
    await expect(control).to_be_enabled()
    box = await control.bounding_box()
    assert box
    await guest.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def test_disconnected_operator_is_reclaimed_before_input(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    async def reconnect():
        desktop = Desktop(tmp_path, None, tmp_path / "storage")
        desktop.operator = SimpleNamespace(closed=True)
        release = desktop.release_input = AsyncMock()
        async with TestClient(TestServer(applications(desktop)[0])) as player:
            async with player.ws_connect("/input") as socket:
                assert await socket.receive_str(timeout=2) == "ready"
                release.assert_awaited_once()

    asyncio.run(reconnect())


def test_healthz_endpoint(tmp_path):
    async def check():
        desktop = Desktop(tmp_path, None, tmp_path / "storage")
        user_app, admin_app = applications(desktop)
        async with TestClient(TestServer(user_app)) as player, TestClient(
            TestServer(admin_app)
        ) as admin:
            resp = await admin.get("/health")
            assert resp.status == 200
            assert await resp.json() == {"ready": True}
            resp = await admin.get("/_osworld/healthz")
            assert resp.status == 200
            assert await resp.json() == {"status": "ok", "ready": True}
            resp = await player.get("/_osworld/healthz")
            assert resp.status == 200
            assert await resp.json() == {"status": "ok", "ready": True}

    asyncio.run(check())
