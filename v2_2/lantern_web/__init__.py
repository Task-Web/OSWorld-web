"""Lantern web application response handling and public assets."""

from http.server import BaseHTTPRequestHandler
import json
import mimetypes
from pathlib import Path

PUBLIC = Path(__file__).resolve().parent / "public"


class LanternHandler(BaseHTTPRequestHandler):
    """Serve the UI. Consumers supply brand media, font CSS and business routes."""

    def log_message(self, *args):
        pass

    def send(
        self,
        value,
        status=200,
        mime="application/json; charset=utf-8",
        filename=None,
    ):
        data = (
            value
            if isinstance(value, bytes)
            else json.dumps(value, allow_nan=False).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        self.end_headers()
        self.wfile.write(data)


    def serve_frontend(self, path):
        if path == "/_osworld/healthz":
            self.send(
                {"ok": True, "site": "lantern", "ready": True, "status": "ok"}
            )
            return True
        if path == "/typography.js":
            self.send(
                (
                    "window.LANTERN_BODY_FONT_CSS = "
                    + json.dumps(self.font_css(embedded=True))
                    + ";"
                ).encode(),
                mime="application/javascript; charset=utf-8",
            )
            return True
        if path == "/typography.css":
            self.send(
                self.font_css().encode(), mime="text/css; charset=utf-8"
            )
            return True
        routes = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
        for asset in (
            "reception.jpg",
            "bouquet.jpg",
            "cormorant.ttf",
            "cormorant-italic.ttf",
            "Tinos-Regular.ttf",
            "Tinos-Bold.ttf",
            "Tinos-Italic.ttf",
            "Tinos-BoldItalic.ttf",
            "Tinos-OFL.txt",
        ):
            routes["/assets/" + asset] = "assets/" + asset
        if path in routes:
            file = (
                (self.assets / "site" / Path(routes[path]).name)
                if path.startswith("/assets/")
                else PUBLIC / routes[path]
            )
            self.send(
                file.read_bytes(),
                mime=(mimetypes.guess_type(str(file))[0] or "text/plain")
                + "; charset=utf-8",
            )
            return True
        return False
