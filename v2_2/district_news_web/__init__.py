"""Independent website serving a feed of published district bulletins."""

from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit


def make_server(feed=None, host="127.0.0.1", port=8785):
    """Serve the caller's already-published title/date/body records."""
    source_feed = feed if feed is not None else (lambda: [])

    class BulletinHandler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send_bytes(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in ("/_osworld/healthz", "/health"):
                payload = json.dumps(
                    {
                        "ok": True,
                        "site": "district-news",
                        "ready": True,
                        "status": "ok",
                    }
                ).encode("utf-8")
                self._send_bytes(200, payload, "application/json; charset=utf-8")
                return
            if path != "/":
                self.send_error(404)
                return
            articles = "".join(
                f"<article><h2>{escape(a['title'])}</h2>"
                f"<time>{escape(a['date'])}</time><p>{escape(a['body'])}</p></article>"
                for a in source_feed()
            )
            content = articles or "<p>No current public notices.</p>"
            page = (
                "<!doctype html><html lang='en'><meta charset='utf-8'>"
                "<title>Harbour District Bulletin</title><style>"
                "body{max-width:48rem;margin:3rem auto;padding:0 1rem;font:18px Georgia,serif;"
                "line-height:1.5}article{border-top:1px solid #bbb}p{white-space:pre-wrap}"
                "</style><main><h1>Harbour District Bulletin</h1>" + content + "</main></html>"
            ).encode("utf-8")
            self._send_bytes(200, page, "text/html; charset=utf-8")

    server = ThreadingHTTPServer((host, port), BulletinHandler)
    server.daemon_threads = True
    return server
