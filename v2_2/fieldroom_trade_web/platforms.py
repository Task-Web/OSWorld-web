"""Run five independent business origins with the native Slack and mail sites."""

import argparse
import hmac
import json
import mimetypes
import os
import posixpath
import secrets
import signal
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .channels import Channels
from .domain import Rejected, require
from .market import MarketDesk, SITE_ACTIONS, market_fixture
from .product_art import illustration
from .store import Store


HERE = Path(__file__).parent
STATIC = HERE / "platform_ui"
ASSETS = {"/" + name: name for name in ("market.js", "market.css", "b2b.css", "retail.css",
                                        "ops.css", "workspace.css", "media/catalogue-studio.webp",
                                        "media/retail-collection.webp")}
SITES = dict(supply="SupplySquare", trade="TradeBoard", retail="RetailLane",
             customs="Customs Gateway", work="WorkDesk", slack="Slack", mail="Email")


class HTTP(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def write(self, status, payload, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, status, body):
        self.write(status, json.dumps(body).encode(), "application/json; charset=utf-8")

    def payload(self):
        size = int(self.headers.get("Content-Length", 0))
        require(0 < size <= 65536, "Expected a small JSON object.")
        data = json.loads(self.rfile.read(size))
        require(isinstance(data, dict), "Expected a JSON object.")
        return data


def platform_handler(store, site, origins, token):
    class Platform(HTTP):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/state":
                data = store.public(site)
                data.update(site=site, name=SITES[site], origins=origins)
                self.json(200, data)
            elif path == "/health":
                self.json(200, {"ready": True, "site": site})
            elif path == "/_osworld/healthz":
                self.json(200, {"status": "ok", "ready": True, "site": site})
            elif path == "/__osworld_version":
                self.json(200, {"commit": os.environ.get("OSWORLD_DEV_WEB_COMMIT", "development")})
            elif path in ASSETS:
                name = ASSETS[path]
                content_type = (
                    "image/webp" if name.endswith(".webp")
                    else mimetypes.guess_type(name)[0] or "application/octet-stream"
                )
                self.write(200, (STATIC / name).read_bytes(), content_type)
            elif path.startswith("/product/") and path.endswith(".svg"):
                product = store.state["products"].get(path[len("/product/"):-4])
                if product:
                    self.write(200, illustration(product).encode(), "image/svg+xml")
                else:
                    self.json(404, {"error": "Unknown product."})
            elif (path == "/" or path.startswith("/record/")
                  or (site == "retail" and (path == "/store" or path.startswith("/store/product/")))):
                self.write(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            else:
                self.json(404, {"error": "Unknown platform route."})

        def do_POST(self):
            path = urlsplit(self.path).path
            try:
                data = self.payload()
                if path == "/api/actions":
                    action = data.get("action")
                    require(isinstance(action, str) and action in SITE_ACTIONS[site],
                            "This action belongs to another business platform.")
                    if action == "accept_order":
                        channel = "TradeBoard" if site == "trade" else "RetailLane"
                        with store.lock:
                            offer = store.state["offers"].get(data.get("data", {}).get("offer_id"))
                            require(offer and offer["channel"] == channel,
                                    "This sale belongs to another platform.")
                            result = store.command(data)
                    elif action in {"arrange_return", "refund_return"}:
                        channel = "TradeBoard" if site == "trade" else "RetailLane"
                        with store.lock:
                            store._tick()
                            case = store.state["returns"].get(
                                data.get("data", {}).get("return_id")
                            )
                            require(
                                case
                                and store.state["orders"][case["order_id"]]["channel"]
                                == channel,
                                "This return belongs to another platform.",
                            )
                            result = store.command(data)
                    else:
                        result = store.command(data)
                elif path == "/api/preview/time" and site == "work" and store.preview:
                    result = store.advance_preview(data.get("minute"))
                elif path in {"/operator/offer", "/operator/event", "/operator/export",
                              "/operator/start", "/operator/seal"} and site == "work":
                    if not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + token):
                        self.json(403, {"error": "Operator authentication is required."})
                        return
                    result = store.operator(path.rsplit("/", 1)[-1], data)
                else:
                    self.json(404, {"error": "Unknown platform route."})
                    return
                self.json(200, {"result": result})
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                self.json(400, {"error": str(exc) if isinstance(exc, Rejected)
                                else "Invalid action or request body."})

    return Platform


def native_handler(origin, dist, identity, channel):
    opener = build_opener(ProxyHandler({}))
    private = {"state", "mcp", "dm-admin", "teamchat/deliver", "teamchat/message-events",
               "teamchat/message-history", "mail/deliver", "mail/sent-log"}

    class Native(HTTP):
        def dispatch(self):
            target = urlsplit(self.path)
            path = posixpath.normpath("/" + unquote(target.path).lstrip("/"))
            if self.command == "GET" and path == "/_osworld/healthz":
                self.json(200, {"status": "ok", "ready": True, "site": channel})
                return
            if path.startswith("/api/"):
                name = path[len("/api/"):]
                if name in private or not (name.startswith(("teamchat/", "mail/", "files/"))
                                           or name in {"mail", "files", "info"}):
                    self.json(404, {"error": "Unknown public route."})
                    return
                params = [(key, value) for key, value in parse_qsl(target.query, keep_blank_values=True)
                          if key != "cookie"]
                query = urlencode([*params, ("cookie", identity)])
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 20_000_000:
                    self.json(413, {"error": "File too large."})
                    return
                headers = {"Content-Type": self.headers.get("Content-Type", "application/json")}
                request = Request(origin + quote(path, safe="/") + "?" + query, method=self.command,
                                  data=self.rfile.read(size) if size else None, headers=headers)
                try:
                    with opener.open(request, timeout=15) as response:
                        payload = response.read()
                        mime = response.headers["Content-Type"]
                        if channel == "mail" and name.startswith("mail") and mime.startswith("application/json"):
                            data = json.loads(payload)
                            if isinstance(data, dict) and "mail" in data:
                                # Native mutations omit the per-workspace notification flag.
                                # Preserve polling on this preview's dedicated mailbox.
                                data["enable_notifications"] = True
                                payload = json.dumps(data).encode()
                        self.write(response.status, payload, mime)
                except HTTPError as error:
                    self.write(error.code, error.read(), error.headers["Content-Type"])
                except URLError:
                    self.json(503, {"error": "Messaging service is unavailable."})
            elif self.command == "GET":
                if isinstance(dist, str) and dist.startswith(("http://", "https://")):
                    upstream = dist.rstrip("/") + quote(path, safe="/")
                    try:
                        with opener.open(Request(upstream, method="GET"), timeout=15) as response:
                            self.write(response.status, response.read(),
                                       response.headers.get("Content-Type", "application/octet-stream"))
                    except HTTPError as error:
                        self.write(error.code, error.read(),
                                   error.headers.get("Content-Type", "application/octet-stream"))
                    except URLError:
                        self.json(503, {"error": "Messaging frontend is unavailable."})
                    return
                candidate = (dist / path.lstrip("/")).resolve()
                if not candidate.is_relative_to(dist):
                    self.json(404, {"error": "Unknown asset."})
                    return
                if not candidate.is_file():
                    candidate = dist / "index.html"
                self.write(200, candidate.read_bytes(),
                           mimetypes.guess_type(candidate.name)[0] or "application/octet-stream")
            else:
                self.json(404, {"error": "Unknown messaging route."})

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = dispatch

    return Native


def serve(port, handler, host="127.0.0.1"):
    server = ThreadingHTTPServer((host, port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, help="Fresh JSON state path (defaults to a temporary file)")
    parser.add_argument("--scenario", type=Path)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--wait-to-start", action="store_true")
    parser.add_argument("--seconds-per-minute", type=float, default=6)
    parser.add_argument("--public-bind", default="127.0.0.1")
    parser.add_argument("--public-origins", type=Path)
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8870")),
                        help="First browser port (5 core sites, or 7 with messaging)")
    parser.add_argument("--native-python", help="Python with both native app backends installed for local dev")
    parser.add_argument("--slack-backend", default=os.environ.get("FIELDROOM_SLACK_BACKEND"))
    parser.add_argument("--mail-backend", default=os.environ.get("FIELDROOM_MAIL_BACKEND"))
    parser.add_argument("--slack-frontend", default=os.environ.get("FIELDROOM_SLACK_FRONTEND"))
    parser.add_argument("--mail-frontend", default=os.environ.get("FIELDROOM_MAIL_FRONTEND"))
    args = parser.parse_args()
    temp_state_dir = None
    if args.state is None:
        temp_state_dir = tempfile.TemporaryDirectory(prefix="fieldroom-standalone-")
        state_path = Path(temp_state_dir.name) / "desk.json"
    else:
        state_path = args.state
        if state_path.exists():
            parser.error("Use a fresh state path for a new local workspace.")
    if bool(args.slack_backend) != bool(args.mail_backend):
        parser.error("Both --slack-backend and --mail-backend are required for external messaging.")
    initial = json.loads(args.scenario.read_text()) if args.scenario else market_fixture()
    if args.preview and args.wait_to_start:
        parser.error("The manual preview already controls the operating clock.")
    store = Store(state_path, initial, preview=args.preview, desk_type=MarketDesk,
                  wait_to_start=args.wait_to_start, seconds_per_minute=args.seconds_per_minute)
    key = secrets.token_urlsafe(32)
    token = secrets.token_urlsafe(32)
    identity = "fieldroom-" + secrets.token_hex(12)
    origins = {site: f"http://127.0.0.1:{args.port + offset}"
               for offset, site in enumerate(SITES)}
    if args.public_origins:
        origins = json.loads(args.public_origins.read_text())
        if set(origins) != set(SITES):
            parser.error("A public origin is required for each Fieldroom site.")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    children = []
    servers = []
    control = state_path.with_suffix(".operator.json")
    try:
        channels = None
        opener = build_opener(ProxyHandler({}))
        if args.slack_backend and args.mail_backend:
            key = os.environ.get("TEAMCHAT_INTEGRATION_KEY") or key
            backend = {
                "slack": args.slack_backend.rstrip("/"),
                "mail": args.mail_backend.rstrip("/"),
            }
            frontends = {
                "slack": args.slack_frontend.rstrip("/") if args.slack_frontend else None,
                "mail": args.mail_frontend.rstrip("/") if args.mail_frontend else None,
            }
            for channel, origin in backend.items():
                for _ in range(80):
                    try:
                        with opener.open(origin + "/api/info", timeout=1):
                            break
                    except URLError:
                        time.sleep(.1)
                else:
                    raise RuntimeError(f"External {channel} backend did not become ready.")
                if frontends[channel]:
                    servers.append(serve(args.port + list(SITES).index(channel),
                                         native_handler(origin, frontends[channel], identity, channel),
                                         args.public_bind))
            channels = Channels(store, identity, backend["slack"], backend["mail"], key)
            channels.seed()
        elif args.native_python:
            root = HERE.parent
            natives = {"slack": "teamchat_web", "mail": "mailhub_web"}
            backend = {}
            for offset, (channel, package) in enumerate(natives.items()):
                dist = (root / package / "frontend" / "dist").resolve()
                if not (dist / "index.html").is_file():
                    raise SystemExit(f"Build {package}/frontend with VITE_API_BASE=/api first.")
                port = args.port + len(SITES) + offset
                origin = backend[channel] = f"http://127.0.0.1:{port}"
                env = dict(os.environ, TEAMCHAT_INTEGRATION_KEY=key)
                env.pop("OSWORLD_NPC_TOKEN", None)
                env.pop("OSWORLD_NPC_ENDPOINT", None)
                process = subprocess.Popen(
                    [args.native_python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                     "--port", str(port), "--log-level", "error"],
                    cwd=root / package / "backend", env=env,
                )
                children.append(process)
                for _ in range(80):
                    if process.poll() is not None:
                        raise RuntimeError(f"{package} could not start.")
                    try:
                        with opener.open(origin + "/api/info", timeout=1):
                            break
                    except URLError:
                        time.sleep(.1)
                else:
                    raise RuntimeError(f"{package} did not become ready.")
                servers.append(serve(args.port + list(SITES).index(channel),
                                     native_handler(origin, dist, identity, channel), args.public_bind))
            channels = Channels(store, identity, backend["slack"], backend["mail"], key)
            channels.seed()
        for offset, site in enumerate(SITE_ACTIONS):
            servers.append(serve(args.port + offset, platform_handler(store, site, origins, token),
                                 args.public_bind))
        descriptor = os.open(control, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as output:
            json.dump({"origin": f"http://127.0.0.1:{args.port + 4}", "token": token}, output)
        active_sites = SITES if channels is not None else {k: SITES[k] for k in SITE_ACTIONS}
        for site, label in active_sites.items():
            print(f"{label}: {origins[site]}/", flush=True)
        while not stop.wait(.65):
            if channels is None:
                continue
            try:
                channels.sync()
            except (URLError, TimeoutError, ConnectionError) as error:
                print("Messaging delivery will retry: " + type(error).__name__, flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        store.workers.shutdown()
        control.unlink(missing_ok=True)
        if temp_state_dir is not None:
            temp_state_dir.cleanup()


if __name__ == "__main__":
    main()
