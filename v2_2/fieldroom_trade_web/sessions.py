"""Protected multi-workspace entry point for a managed Fieldroom deployment."""

import argparse
from dataclasses import dataclass
import hmac
from http.cookies import CookieError, SimpleCookie
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .platforms import HTTP, SITES
from .store import NPC_DRAIN_SECONDS


OPENER = build_opener(ProxyHandler({}))
COOKIE = "fieldroom_workspace"


@dataclass
class Session:
    process: subprocess.Popen
    directory: tempfile.TemporaryDirectory
    port: int
    token: str
    expires: float

    def stop(self):
        if self.process.poll() is None:
            self.process.send_signal(signal.SIGINT)
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(self.process.pid, signal.SIGTERM)
                self.process.wait(timeout=5)
        self.directory.cleanup()


class Manager:
    def __init__(self, origins, key, worker_start, ttl=36_000, seconds_per_minute=6):
        self.origins = origins
        self.key = key
        self.worker_start = worker_start
        self.ttl = ttl
        self.seconds_per_minute = seconds_per_minute
        self.sessions = {}
        self.lock = threading.Lock()

    def create(self, scenario):
        with self.lock:
            stale = [ident for ident, session in self.sessions.items()
                     if session.expires < time.time()]
            for ident in stale:
                self.sessions.pop(ident).stop()
            if len(self.sessions) >= 16:
                raise RuntimeError("All Fieldroom workspaces are currently in use.")
            used = {session.port for session in self.sessions.values()}
            for port in range(self.worker_start, self.worker_start + 9 * 32, 9):
                if port not in used and self.can_bind(port):
                    break
            else:
                raise RuntimeError("No local Fieldroom workspace ports are available.")
            directory = tempfile.TemporaryDirectory(prefix="fieldroom-session-")
            root = Path(directory.name)
            (root / "scenario.json").write_text(json.dumps(scenario))
            (root / "origins.json").write_text(json.dumps(self.origins))
            cmd = [
                sys.executable, "-m", "fieldroom_trade_web.platforms",
                "--port", str(port), "--state", str(root / "desk.json"),
                "--scenario", str(root / "scenario.json"), "--public-origins",
                str(root / "origins.json"), "--wait-to-start",
                "--seconds-per-minute", str(self.seconds_per_minute),
            ]
            if not (os.environ.get("FIELDROOM_SLACK_BACKEND") or os.environ.get("FIELDROOM_MAIL_BACKEND")):
                repo_root = Path(__file__).resolve().parent.parent
                if (repo_root / "teamchat_web" / "backend").is_dir() and (repo_root / "mailhub_web" / "backend").is_dir():
                    cmd[3:3] = ["--native-python", sys.executable]
            process = subprocess.Popen(cmd, start_new_session=True)
            ident = secrets.token_urlsafe(24)
            session = Session(process, directory, port, secrets.token_urlsafe(32),
                              time.time() + self.ttl)
            try:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("The workspace application could not start.")
                    if (root / "desk.operator.json").exists():
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError("The workspace application did not become ready.")
            except Exception:
                session.stop()
                raise
            self.sessions[ident] = session
            return dict(id=ident, operator_key=session.token,
                        launch={site: origin + "/join/" + ident for site, origin in self.origins.items()})

    @staticmethod
    def can_bind(port):
        listeners = []
        try:
            for offset in range(9):
                listener = socket.socket()
                listeners.append(listener)
                listener.bind(("127.0.0.1", port + offset))
            return True
        except OSError:
            return False
        finally:
            for listener in listeners:
                listener.close()

    def close(self, ident):
        with self.lock:
            session = self.sessions.pop(ident, None)
        if session:
            session.stop()

    def close_all(self):
        for ident in list(self.sessions):
            self.close(ident)

    def reap(self):
        with self.lock:
            stale = [ident for ident, session in self.sessions.items()
                     if session.expires < time.time()]
        for ident in stale:
            self.close(ident)


def handler(manager, site=None, cookie_domain=None, *, access="shared"):
    hosts = {urlsplit(origin).hostname: name for name, origin in manager.origins.items()}

    class Gateway(HTTP):
        def operation(self, path):
            supplied = self.headers.get("Authorization", "")
            if path == "/operator/sessions":
                if not hmac.compare_digest(supplied, "Bearer " + manager.key):
                    self.json(403, {"error": "Workspace administration required."})
                    return
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 1_000_000:
                    self.json(400, {"error": "Invalid workspace request."})
                    return
                body = json.loads(self.rfile.read(size))
                scenario = body.get("scenario") if isinstance(body, dict) else None
                if not isinstance(scenario, dict):
                    self.json(400, {"error": "The workspace requires a scenario object."})
                    return
                self.json(201, manager.create(scenario))
                return
            parts = path.split("/")
            if len(parts) != 5 or parts[2] != "sessions":
                self.json(404, {"error": "Unknown operator route."})
                return
            ident, action = parts[3:]
            session = manager.sessions.get(ident)
            if not session or not hmac.compare_digest(supplied, "Bearer " + session.token):
                self.json(403, {"error": "Workspace operator authentication required."})
                return
            if action == "close":
                manager.close(ident)
                self.json(200, {"closed": True})
                return
            if action not in {"start", "seal"}:
                self.json(404, {"error": "Unknown operator action."})
                return
            root = Path(session.directory.name)
            control = json.loads((root / "desk.operator.json").read_text())
            data = {"settle_to_close": True} if action == "seal" else {}
            request = Request(control["origin"] + "/operator/" + action, data=json.dumps(data).encode(),
                              headers={"Authorization": "Bearer " + control["token"],
                                       "Content-Type": "application/json"})
            timeout = NPC_DRAIN_SECONDS + 10 if action == "seal" else 20
            with OPENER.open(request, timeout=timeout) as response:
                self.json(200, json.load(response)["result"])

        def dispatch(self):
            path = urlsplit(self.path).path
            try:
                if path == "/__osworld_version" and self.command == "GET":
                    self.json(200, {"commit": os.environ.get("OSWORLD_DEV_WEB_COMMIT", "development")})
                    return
                if path == "/_osworld/healthz" and self.command == "GET":
                    self.json(200, {"status": "ok", "ready": True})
                    return
                if path.startswith("/operator/"):
                    if access == "browser" or self.command != "POST":
                        self.json(404, {"error": "Unknown Fieldroom route."})
                    else:
                        self.operation(path)
                    return
                if access == "operator":
                    self.json(404, {"error": "Unknown Fieldroom route."})
                    return
                target = site or hosts.get(urlsplit("//" + self.headers.get("Host", "")).hostname)
                if target is None:
                    self.json(404, {"error": "Unknown Fieldroom application."})
                    return
                if path.startswith("/join/") and self.command == "GET":
                    ident = path.removeprefix("/join/")
                    session = manager.sessions.get(ident)
                    if not session or session.expires < time.time():
                        self.json(404, {"error": "Workspace is unavailable."})
                        return
                    cookie = SimpleCookie()
                    cookie[COOKIE] = ident
                    cookie[COOKIE]["path"] = "/"
                    cookie[COOKIE]["httponly"] = True
                    cookie[COOKIE]["samesite"] = "Lax"
                    if cookie_domain:
                        cookie[COOKIE]["domain"] = cookie_domain
                    if manager.origins[target].startswith("https:"):
                        cookie[COOKIE]["secure"] = True
                    self.send_response(302)
                    self.send_header("Location", "/")
                    self.send_header("Set-Cookie", cookie[COOKIE].OutputString())
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                token = cookie.get(COOKIE)
                session = manager.sessions.get(token.value) if token else None
                if not session or session.expires < time.time():
                    self.json(404, {"error": "Open your Fieldroom workspace link first."})
                    return
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 20_000_000:
                    self.json(413, {"error": "Request too large."})
                    return
                port = session.port + list(SITES).index(target)
                request = Request(f"http://127.0.0.1:{port}" + self.path, method=self.command,
                                  data=self.rfile.read(size) if size else None,
                                  headers={"Content-Type": self.headers.get("Content-Type", "application/json")})
                with OPENER.open(request, timeout=25) as response:
                    self.write(response.status, response.read(), response.headers["Content-Type"])
            except HTTPError as error:
                self.write(error.code, error.read(), error.headers["Content-Type"])
            except (URLError, TimeoutError, RuntimeError, OSError):
                self.json(503, {"error": "Fieldroom service is unavailable."})
            except (ValueError, TypeError, CookieError):
                self.json(400, {"error": "Invalid workspace request."})

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = dispatch

    return Gateway


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origins", type=Path, required=True)
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "9000")))
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--operator-port", type=int, help="Move operator routes to a loopback listener")
    parser.add_argument("--separate-ports", action="store_true")
    parser.add_argument("--cookie-domain")
    parser.add_argument("--worker-start", type=int, default=12000)
    parser.add_argument("--seconds-per-minute", type=float, default=6)
    args = parser.parse_args()
    if not math.isfinite(args.seconds_per_minute) or args.seconds_per_minute <= 0:
        parser.error("The clock rate must be a positive number of seconds.")
    origins = json.loads(args.origins.read_text())
    key = os.environ.get("FIELDROOM_WEB_OPERATOR_KEY")
    if not key or set(origins) != set(SITES):
        parser.error("The protected operator key and seven configured browser origins are required.")
    manager = Manager(origins, key, args.worker_start, seconds_per_minute=args.seconds_per_minute)
    listeners = []
    try:
        for offset, site in enumerate(SITES if args.separate_ports else [None]):
            server = ThreadingHTTPServer((args.bind, args.port + offset),
                                         handler(manager, site, args.cookie_domain,
                                                 access="browser" if args.operator_port else "shared"))
            listeners.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        if args.operator_port:
            server = ThreadingHTTPServer(("127.0.0.1", args.operator_port),
                                         handler(manager, access="operator"))
            listeners.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        print("Fieldroom workspace gateway ready", flush=True)
        while not stop.wait(30):
            manager.reap()
    except KeyboardInterrupt:
        pass
    finally:
        for server in listeners:
            server.shutdown()
            server.server_close()
        manager.close_all()


if __name__ == "__main__":
    main()
