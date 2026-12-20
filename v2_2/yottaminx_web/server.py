"""A remote puzzle desktop. The creator receives rendered pixels and sends input."""

import asyncio
import json
import tempfile
import threading
from pathlib import Path

from aiohttp import WSMsgType, web
from playwright.async_api import async_playwright

WIDTH, HEIGHT = 1920, 1080
ROOT = Path(__file__).resolve().parent
KEYS = set("abcdefghijklmnopqrstuvwxyz0123456789+-=?_[]") | {
    "Shift",
    "Alt",
    "Control",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "Tab",
    "Enter",
    "Escape",
    "Space",
    "Backspace",
    "Home",
    "PageUp",
    "PageDown",
}


class Desktop:
    def __init__(self, runtime, browser, storage):
        self.runtime = runtime
        self.browser = browser
        self.root = storage / "episode"
        self.game = self.context = self.page = self.touch = self.operator = None
        self.release_input = None
        self.evidence = None
        self.lock = asyncio.Lock()

    async def start(self, payload):
        from runtime.server import PuzzleService, atomic_write

        async with self.lock:
            if self.root.exists():
                if (
                    not self.game
                    and self.evidence is None
                    and (
                        json.loads((self.root / "episode.json").read_text())
                        == payload["episode"]
                        and json.loads((self.root / "initial.json").read_text())
                        == payload["initial"]
                        and json.loads(
                            (self.root / "state/disturbances.json").read_text()
                        )
                        == payload["disturbances"]
                    )
                ):
                    await self.restore()
                    return
                raise web.HTTPConflict(text="Episode already initialized")
            # Publish the descriptor and its verified turn-zero state together.
            # A process killed during staging has no acknowledged episode yet.
            with tempfile.TemporaryDirectory(dir=self.root.parent) as staging:
                root = Path(staging) / "episode"
                data = root / "state"
                data.mkdir(parents=True)
                (root / "public").symlink_to(
                    self.runtime / "public", target_is_directory=True
                )
                atomic_write(root / "initial.json", payload["initial"])
                atomic_write(root / "episode.json", payload["episode"])
                atomic_write(data / "disturbances.json", payload["disturbances"])
                PuzzleService(root, data, root / "submission", payload["episode"])
                root.rename(self.root)
            await self.restore()

    async def restore(self):
        if not self.root.exists():
            return
        sealed = self.root / "sealed.json"
        if sealed.exists():
            self.evidence = sealed.read_bytes()
            return
        from runtime.server import make_server
        episode = json.loads((self.root / "episode.json").read_text())
        data = self.root / "state"
        if not (data / "session.json").is_file():
            raise RuntimeError("Committed puzzle journal is missing")
        try:
            self.game = make_server(
                self.root, data, self.root / "submission", episode, 0
            )
            threading.Thread(target=self.game.serve_forever, daemon=True).start()
            self.context = await self.browser.new_context(
                viewport={"width": WIDTH, "height": HEIGHT}, has_touch=True
            )
            self.page = await self.context.new_page()
            self.touch = await self.context.new_cdp_session(self.page)
            await self.page.goto(f"http://127.0.0.1:{self.game.server_port}/")
            await self.page.locator("#initOverlay[hidden]").wait_for(state="attached")
        except Exception:
            await self.close()
            raise

    async def close(self):
        if self.game is not None:
            await asyncio.to_thread(self.game.shutdown)
            self.game.server_close()
            self.game = None
        if self.context is not None:
            await self.context.close()
            self.context = self.page = self.touch = None

    async def stop(self):
        async with self.lock:
            if self.evidence is None:
                if self.game is None:
                    raise web.HTTPConflict(text="Episode has not started")
                with self.game.service.lock:
                    self.game.service.advance_clock()
                    from runtime.server import atomic_write

                    sealed = self.root / "sealed.json"
                    atomic_write(sealed, self.game.service.document())
                    self.evidence = sealed.read_bytes()
                    self.game.service.origin = None
                await self.close()


async def player_input(page, touch, data):
    kind = data["kind"]
    if kind in ("down", "up", "move", "wheel"):
        x, y = data["x"], data["y"]
        if (
            type(x) is not int
            or type(y) is not int
            or not (0 <= x < WIDTH and 0 <= y < HEIGHT)
        ):
            raise ValueError("Invalid pointer coordinates")
        await page.mouse.move(x, y)
        if kind in ("down", "up"):
            button = data["button"]
            if button not in ("left", "middle", "right"):
                raise ValueError("Invalid button")
            count = data.get("clicks", 1)
            if type(count) is not int or count not in (1, 2):
                raise ValueError("Invalid click count")
            await getattr(page.mouse, kind)(button=button, click_count=count)
        elif kind == "wheel":
            dx, dy = data["dx"], data["dy"]
            if any(type(v) is not int or abs(v) > 1000 for v in (dx, dy)):
                raise ValueError("Invalid wheel input")
            await page.mouse.wheel(dx, dy)
    elif kind in ("touchStart", "touchMove", "touchEnd", "touchCancel"):
        points = data["points"]
        if (
            not isinstance(points, list)
            or len(points) > 2
            or bool(points) != (kind in ("touchStart", "touchMove"))
        ):
            raise ValueError("Invalid touch contacts")
        contacts = []
        for p in points:
            x, y, identifier = p["x"], p["y"], p["id"]
            if not all(type(v) is int for v in (x, y, identifier)) or not (
                0 <= x < WIDTH and 0 <= y < HEIGHT and identifier >= 0
            ):
                raise ValueError("Invalid touch contact")
            contacts.append({"x": x, "y": y, "id": identifier})
        if len({p["id"] for p in contacts}) != len(contacts):
            raise ValueError("Duplicate touch contact")
        await touch.send(
            "Input.dispatchTouchEvent", {"type": kind, "touchPoints": contacts}
        )
    elif kind in ("keydown", "keyup") and data["key"] in KEYS:
        await getattr(page.keyboard, "down" if kind == "keydown" else "up")(data["key"])
    else:
        raise ValueError("Unsupported input")


def applications(desktop):
    player = web.Application()
    admin = web.Application(client_max_size=4 * 1024**2)

    async def index(request):
        return web.FileResponse(ROOT / "index.html")

    async def ready(request):
        async with desktop.lock:
            if (
                not desktop.page
                or desktop.page.is_closed()
                or not desktop.browser.is_connected()
            ):
                raise web.HTTPServiceUnavailable(text="Desktop inactive")
            if not await desktop.page.locator("#initOverlay[hidden]").count():
                raise web.HTTPServiceUnavailable(text="Desktop not ready")
        return web.json_response({"ready": True})

    async def frame(request):
        async with desktop.lock:
            if not desktop.page:
                raise web.HTTPServiceUnavailable(text="Desktop inactive")
            data = await desktop.page.screenshot(type="png", timeout=8000)
        return web.Response(
            body=data, content_type="image/png", headers={"Cache-Control": "no-store"}
        )

    async def controls(request):
        ws = web.WebSocketResponse(max_msg_size=512, heartbeat=20)
        keys, buttons = set(), set()
        touching = False
        async def release_input():
            # Called under desktop.lock, before another socket can send input.
            desktop.operator = desktop.release_input = None
            if desktop.page:
                if touching:
                    await desktop.touch.send("Input.dispatchTouchEvent",
                                             {"type": "touchCancel", "touchPoints": []})
                for key in keys:
                    await desktop.page.keyboard.up(key)
                for button in buttons:
                    await desktop.page.mouse.up(button=button)

        async with desktop.lock:
            if desktop.operator is not None:
                if not desktop.operator.closed:
                    raise web.HTTPConflict(text="Desktop in use")
                await desktop.release_input()
            await ws.prepare(request)
            desktop.operator = ws
            desktop.release_input = release_input
        try:
            await ws.send_str("ready")
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    break
                async with desktop.lock:
                    if not desktop.page or desktop.operator is not ws:
                        break
                    try:
                        event = json.loads(msg.data)
                        await player_input(desktop.page, desktop.touch, event)
                    except (ValueError, TypeError, KeyError):
                        await ws.close(code=1007, message=b"Invalid input")
                        break
                    if event["kind"].startswith("touch"):
                        touching = bool(event["points"])
                    if event["kind"] in ("keydown", "keyup"):
                        (keys.add if event["kind"] == "keydown" else keys.discard)(
                            event["key"]
                        )
                    if event["kind"] in ("down", "up"):
                        (buttons.add if event["kind"] == "down" else buttons.discard)(
                            event["button"]
                        )
        finally:
            async with desktop.lock:
                if desktop.operator is ws:
                    await release_input()
        return ws

    async def start(request):
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        payload = await request.json()
        if (
            not isinstance(payload, dict)
            or not {"episode", "initial", "disturbances"} <= payload.keys()
        ):
            raise web.HTTPBadRequest(text="Missing episode configuration")
        await desktop.start(payload)
        return web.json_response({"started": True})

    async def stop(request):
        await desktop.stop()
        return web.json_response({"stopped": True})

    async def evidence(request):
        if desktop.evidence is None:
            raise web.HTTPConflict(text="Stop the episode before export")
        return web.Response(body=desktop.evidence, content_type="application/json")

    async def health(request):
        if desktop.evidence is None and desktop.root.exists():
            return await ready(request)
        return web.json_response({"ready": True})

    async def healthz(request):
        if desktop.evidence is None and desktop.root.exists():
            await ready(request)
        return web.json_response({"status": "ok", "ready": True})

    async def player_healthz(request):
        return web.json_response({"status": "ok", "ready": True})

    player.add_routes(
        [
            web.get("/", index),
            web.get("/ready", ready),
            web.get("/frame", frame),
            web.get("/input", controls),
            web.get("/_osworld/healthz", player_healthz),
        ]
    )
    admin.add_routes(
        [
            web.post("/start", start),
            web.post("/stop", stop),
            web.get("/evidence", evidence),
            web.get("/health", health),
            web.get("/_osworld/healthz", healthz),
        ]
    )
    return player, admin


async def main():
    import signal

    async with async_playwright() as p:
        storage = Path("/var/lib/yottaminx")
        browser = (
            None
            if (storage / "episode/sealed.json").exists()
            else await p.chromium.launch(args=["--enable-unsafe-swiftshader"])
        )
        desktop = Desktop(ROOT / "runtime", browser, storage)
        await desktop.restore()
        runners = []
        stopping = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig, stopping.set)
        try:
            for app, port in zip(applications(desktop), (8000, 8001)):
                runner = web.AppRunner(app)
                await runner.setup()
                await web.TCPSite(runner, "0.0.0.0", port).start()
                runners.append(runner)
            await stopping.wait()
        finally:
            if desktop.operator:
                await desktop.operator.close()
            for runner in runners:
                await runner.cleanup()
            await desktop.close()
            if browser:
                await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
