"""Public-only HTTP forwarding for the desktop's eight local website origins."""

import argparse
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def allowed(method, path, *, site=None):
    path = urlsplit(path).path
    if method in {"GET", "HEAD"}:
        return (
            path
            in {
                "/",
                "/health",
                "/_osworld/healthz",
                "/confirm",
                "/api/state",
                "/api/transport-health",
                "/api/mail/state",
                "/api/teamchat/state",
                "/search",
                "/threads",
                "/directories",
                "/mentions",
                "/profile",
                "/all-dms",
                "/api/info",
                "/api/sites",
                "/api/files",
            }
            or bool(re.fullmatch(r"/channel/[A-Za-z0-9_-]+", path))
            or (
                site == "vaultbank"
                and (
                    path
                    in {
                        "/bank/payees",
                        "/bank/payees/PAY-UNI",
                        "/bank/secure-messages",
                        "/bank/payments",
                        "/bank/activity",
                    }
                    or bool(re.fullmatch(r"/bank/secure-messages/[A-Z0-9-]+", path))
                )
            )
            or path.startswith(("/api/download/", "/api/files/", "/initial/"))
            or (
                not path.startswith("/api/")
                and Path(path).suffix
                in {
                    ".html",
                    ".js",
                    ".css",
                    ".png",
                    ".jpg",
                    ".svg",
                    ".ico",
                    ".woff2",
                    ".ttf",
                }
            )
        ) and ".." not in path.split("/")
    if method == "POST":
        return (
            path
            in {
                "/api/files",
                "/api/export",
                "/api/teamchat/message",
                "/api/teamchat/thread",
            }
            or bool(re.fullmatch(r"/api/(?:action|mail)/[a-z_-]+", path))
            or bool(re.fullmatch(r"/api/compare/[A-Za-z0-9_-]+", path))
            or (
                site == "vaultbank"
                and path in {"/bank/payments/review", "/bank/payments/submit"}
            )
        )
    if method == "PATCH":
        return path == "/api/state" or bool(
            re.fullmatch(r"/api/mail/email/[A-Za-z0-9_-]+", path)
        )
    return False


def handler(site, upstream):
    parsed = urlsplit(upstream)
    if (
        parsed.scheme != "http"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("Use one explicit companion HTTP origin")

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def dispatch(self):
            if not allowed(self.command, self.path, site=site) or self.headers.get(
                "Transfer-Encoding"
            ):
                self.send_error(404)
                return
            if urlsplit("http://" + self.headers.get("Host", "")).hostname not in {
                site + ".localhost",
                "localhost",
                "127.0.0.1",
            }:
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length", 0))
            except ValueError:
                self.send_error(400)
                return
            if not 0 <= size <= 9_000_000:
                self.send_error(413)
                return
            body = self.rfile.read(size) if self.command in {"POST", "PATCH"} else None
            if body is not None and len(body) != size:
                self.send_error(400)
                return
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower()
                in {
                    "host",
                    "origin",
                    "cookie",
                    "content-type",
                    "range",
                    "x-transport-health",
                }
            }
            req = Request(
                upstream.rstrip("/") + self.path,
                data=body,
                headers=headers,
                method=self.command,
            )
            try:
                try:
                    response = urlopen(req, timeout=30)
                except HTTPError as error:
                    response = error
                with response:
                    content = response.read()
                    self.send_response_only(response.status)
                    for key, value in response.headers.items():
                        if key.lower() not in {
                            "connection",
                            "transfer-encoding",
                            "content-length",
                            "server",
                            "date",
                        }:
                            self.send_header(key, value)
                    self.send_header("Content-Length", str(len(content)))
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(content)
            except (OSError, ValueError):
                self.send_error(502, "Companion service unavailable")

        do_GET = do_HEAD = do_POST = do_PATCH = do_PUT = do_DELETE = dispatch

    return Gateway


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routes", required=True, type=Path)
    args = parser.parse_args()
    routes = json.loads(args.routes.read_text())
    with ExitStack() as stack:
        for site, route in routes.items():
            server = ThreadingHTTPServer(
                ("127.0.0.1", int(route["port"])), handler(site, route["upstream"])
            )
            stack.callback(server.server_close)
            stack.callback(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Event().wait()


if __name__ == "__main__":
    main()
