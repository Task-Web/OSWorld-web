"""Multi-session trading workstation; private inputs never enter browser state."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .engine import DURATION, POLICY, POLICY_SHA256, Exchange, evaluate
from .packet import digest

COOKIE = "meridian_session"
MAX_BODY = 2 * 1024 * 1024


class Session:
    def __init__(self, body):
        if body["policy_sha256"] != POLICY_SHA256:
            raise ValueError("Trading policy does not match this service")
        self.exchange = Exchange(body["packet"])
        calibration = body["calibration"]
        evaluate(self.exchange.evidence(), body["packet"], calibration)
        self.calibration_digest = digest(calibration)
        self.profit_target_cents = calibration["full_pnl_cents"]
        self.key = secrets.token_hex(32)
        self.launch_token = secrets.token_urlsafe(32)
        self.browser_token = None
        self.created = time.monotonic()
        self.started = None
        self.frozen = False
        self.lock = threading.Lock()

    def tick(self):
        if self.started is not None and not self.frozen:
            self.exchange.advance(
                min(
                    DURATION,
                    int(
                        (time.monotonic() - self.started) / POLICY["seconds_per_minute"]
                    ),
                )
            )


def make_server(
    public_origin, *, bind="127.0.0.1", port=0, ttl=7200, max_sessions=50, version=""
):
    parsed = urlsplit(public_origin)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme == "http"
            and parsed.hostname not in ("127.0.0.1", "localhost")
        )
    ):
        raise ValueError("An explicit HTTPS origin is required")
    if ttl < 0 or max_sessions <= 0:
        raise ValueError("Nonnegative TTL and positive capacity required")
    public_origin = public_origin.rstrip("/")
    sessions = {}
    registry_lock = threading.Lock()
    page = Path(__file__).with_name("index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Launch URLs contain single-use credentials.

        def send(self, status, payload, mime="application/json", headers=None):
            raw = (
                payload
                if isinstance(payload, bytes)
                else json.dumps(payload, allow_nan=False).encode()
            )
            self.send_response(status)
            for key, value in {
                "Content-Type": mime,
                "Content-Length": str(len(raw)),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                **(headers or {}),
            }.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(raw)

        def body(self, limit):
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= limit:
                raise ValueError("Request too large")
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("JSON object required")
            return body

        def dispatch(self):
            try:
                self.connection.settimeout(15)
                path = urlsplit(self.path).path
                # Consume bounded POST bodies before responding or acquiring a
                # session lock. Closing mid-upload can hide a 403/503 behind a
                # broken pipe, and slow uploads must not block other sessions.
                body = (
                    self.body(MAX_BODY if path == "/api/sessions" else 16000)
                    if self.command == "POST"
                    else {}
                )
                if path == "/_osworld/healthz" and self.command == "GET":
                    return self.send(
                        200,
                        {"ok": True, "site": "meridian", "ready": True, "status": "ok"},
                    )
                if path == "/__osworld_version" and self.command == "GET":
                    return self.send(
                        200 if version else 503, version.encode(), "text/plain"
                    )
                # Bound memory, including abandoned attempts. No desktop can
                # reset an assigned session by creating a different one.
                with registry_lock:
                    now = time.monotonic()
                    for sid in list(sessions):
                        if ttl and now - sessions[sid].created >= ttl:
                            del sessions[sid]
                    if path == "/api/sessions" and self.command == "POST":
                        if self.headers.get("Origin"):
                            return self.send(403, {"error": "Controller endpoint"})
                        if len(sessions) >= max_sessions:
                            return self.send(503, {"error": "Session capacity reached"})
                        session = Session(body)
                        sid = secrets.token_hex(16)
                        sessions[sid] = session
                        return self.send(
                            201,
                            {
                                "session": sid,
                                "operator_key": session.key,
                                "launch_path": "/launch?token=" + session.launch_token,
                                "policy_sha256": POLICY_SHA256,
                                "packet_sha256": session.exchange.digest,
                                "calibration_sha256": session.calibration_digest,
                            },
                        )
                    if path == "/launch" and self.command == "GET":
                        token = parse_qs(urlsplit(self.path).query).get("token", [""])[
                            0
                        ]
                        found = next(
                            (
                                (sid, s)
                                for sid, s in sessions.items()
                                if s.launch_token
                                and now - s.created < 600
                                and secrets.compare_digest(token, s.launch_token)
                            ),
                            None,
                        )
                        if found is None:
                            return self.send(
                                403, {"error": "Entry expired or already used"}
                            )
                        sid, session = found
                        session.launch_token = None
                        session.browser_token = secrets.token_hex(32)
                        secure = "; Secure" if parsed.scheme == "https" else ""
                        return self.send(
                            303,
                            {},
                            headers={
                                "Location": "/",
                                "Set-Cookie": (
                                    f"{COOKIE}={sid}.{session.browser_token}; "
                                    f"HttpOnly; SameSite=Strict; Path=/{secure}"
                                ),
                            },
                        )
                    if path.startswith("/api/sessions/"):
                        parts = path.split("/")
                        session = sessions.get(parts[3])
                        if session is None or not secrets.compare_digest(
                            self.headers.get("Authorization", ""),
                            "Bearer " + session.key,
                        ):
                            return self.send(404, {"error": "Session not found"})
                        if len(parts) == 4 and self.command == "DELETE":
                            del sessions[parts[3]]
                            return self.send(200, {"released": True})
                        operator = True
                    else:
                        try:
                            value = SimpleCookie(self.headers.get("Cookie", ""))[
                                COOKIE
                            ].value
                            sid, token = value.split(".", 1)
                            session = sessions.get(sid)
                            authorized = (
                                session is not None
                                and session.browser_token is not None
                                and secrets.compare_digest(token, session.browser_token)
                            )
                        except (CookieError, KeyError, ValueError):
                            authorized = False
                        if not authorized:
                            return self.send(
                                401, {"error": "Open your assigned browser session"}
                            )
                        operator = False
                with session.lock:
                    session.tick()
                    if operator:
                        if (
                            len(parts) == 5
                            and parts[4] == "stop"
                            and self.command == "POST"
                        ):
                            session.frozen = True
                            return self.send(200, {"stopped": True})
                        if len(parts) == 4 and self.command == "GET":
                            if not session.frozen:
                                return self.send(
                                    409, {"error": "Stop the session before export"}
                                )
                            return self.send(200, session.exchange.evidence())
                    elif self.command == "GET":
                        if path == "/":
                            return self.send(200, page, "text/html; charset=utf-8")
                        if path == "/state":
                            return self.send(
                                200,
                                dict(
                                    session.exchange.public(),
                                    started=session.started is not None,
                                    frozen=session.frozen,
                                    profit_target_cents=session.profit_target_cents,
                                ),
                            )
                    elif self.command == "POST":
                        if self.headers.get("Origin") != public_origin:
                            return self.send(
                                403, {"error": "Same-origin browser request required"}
                            )
                        if session.frozen:
                            return self.send(423, {"error": "Session stopped"})
                        if path == "/start":
                            if session.started is not None:
                                raise ValueError("Session already started")
                            session.started = time.monotonic()
                            return self.send(200, {"started": True})
                        if path == "/action":
                            if session.started is None:
                                return self.send(400, {"error": "Start the session first"})
                            if set(body) != {"action", "payload"}:
                                raise ValueError("Action and payload required")
                            try:
                                result = session.exchange.command(
                                    body["action"], body["payload"]
                                )
                            except ValueError as exc:
                                # Domain validation explains rejected tickets.
                                # Keep malformed protocol/internal errors generic.
                                return self.send(400, {"error": str(exc)[:300]})
                            return self.send(200, result)
                    return self.send(404, {"error": "Not found"})
            except (ValueError, TypeError, KeyError, IndexError, OverflowError):
                return self.send(400, {"error": "Invalid request"})

        do_GET = do_POST = do_DELETE = dispatch

    # Accept a burst of registrations before enforcing the session limit in dispatch.
    class MeridianHTTPServer(ThreadingHTTPServer):
        request_queue_size = 64

    server = MeridianHTTPServer((bind, port), Handler)
    server.daemon_threads = True
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    args = parser.parse_args()
    server = make_server(
        os.environ["MERIDIAN_PUBLIC_ORIGIN"],
        bind="0.0.0.0",
        port=args.port,
        ttl=int(os.getenv("MERIDIAN_SESSION_TTL_SECONDS", "7200")),
        max_sessions=int(os.getenv("MERIDIAN_MAX_SESSIONS", "50")),
        version=os.environ["OSWORLD_DEV_WEB_COMMIT"],
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
