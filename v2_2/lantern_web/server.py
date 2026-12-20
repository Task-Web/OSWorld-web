"""Standalone HTTP entrypoint for Lantern web workspace."""

from __future__ import annotations

import argparse
from http.server import ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit

from . import LanternHandler

PREVIEW_STATE = {
    "started": False,
    "frozen": False,
    "elapsed": 0,
    "planner_url": "#",
    "native_available": False,
    "native_synced": False,
    "apps": {},
    "news_url": "#",
    "enquiries": [],
    "production": None,
    "venues": [],
    "sources": [],
    "plan": {
        "venue_id": None,
        "floral_style": "",
        "guest_ids": [],
        "table_count": 0,
        "accessible_count": 0,
        "timeline": {},
        "course_times": {},
        "meals": {"standard": 0, "vegetarian": 0, "nut_free": 0},
        "tables": {},
        "evidence": [],
        "handoff": {},
    },
}


def placeholder_svg(name: str) -> bytes:
    if name == "bouquet.jpg":
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 700 467">'
            '<rect width="700" height="467" fill="#efe9df"/>'
            '<circle cx="350" cy="210" r="112" fill="#e5d7c6"/>'
            '<circle cx="315" cy="195" r="46" fill="#f9f5ee"/>'
            '<circle cx="385" cy="195" r="44" fill="#f6efe5"/>'
            '<circle cx="350" cy="158" r="42" fill="#fbf8f2"/>'
            '<circle cx="350" cy="235" r="40" fill="#d9c0b2"/>'
            '<path d="M350 275v120M330 285l18 95M370 285l-18 95" stroke="#6d7b64" stroke-width="6" fill="none"/>'
            '<text x="350" y="432" text-anchor="middle" fill="#653b46" font-family="Georgia,serif" font-size="22" letter-spacing="3">IVORY FLORAL STUDY</text>'
            "</svg>"
        ).encode("utf-8")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 933">'
        '<rect width="1400" height="933" fill="#f3ede3"/>'
        '<rect x="90" y="90" width="1220" height="753" fill="none" stroke="#c8b79f" stroke-width="3"/>'
        '<ellipse cx="700" cy="610" rx="440" ry="120" fill="#e4d8c8"/>'
        '<rect x="520" y="340" width="24" height="220" rx="6" fill="#fbf7ef" stroke="#c8b79f" stroke-width="2"/>'
        '<rect x="688" y="290" width="24" height="270" rx="6" fill="#fbf7ef" stroke="#c8b79f" stroke-width="2"/>'
        '<rect x="856" y="340" width="24" height="220" rx="6" fill="#fbf7ef" stroke="#c8b79f" stroke-width="2"/>'
        '<ellipse cx="532" cy="318" rx="12" ry="22" fill="#d8a35d"/>'
        '<ellipse cx="700" cy="268" rx="12" ry="22" fill="#d8a35d"/>'
        '<ellipse cx="868" cy="318" rx="12" ry="22" fill="#d8a35d"/>'
        '<circle cx="615" cy="545" r="48" fill="#dfb9b2"/>'
        '<circle cx="785" cy="545" r="48" fill="#dfb9b2"/>'
        '<circle cx="700" cy="560" r="56" fill="#653b46" opacity="0.72"/>'
        '<text x="700" y="775" text-anchor="middle" fill="#653b46" font-family="Georgia,serif" font-size="38" letter-spacing="6">CANDLELIT RECEPTION</text>'
        "</svg>"
    ).encode("utf-8")


def _load_state(state_file: Path | None) -> dict:
    if state_file and state_file.is_file():
        return json.loads(state_file.read_text(encoding="utf-8"))
    return PREVIEW_STATE


def make_server(
    host: str = "0.0.0.0",
    port: int = 8000,
    assets_dir: Path | str | None = None,
    state_file: Path | str | None = None,
) -> ThreadingHTTPServer:
    resolved_assets = Path(assets_dir) if assets_dir else None
    resolved_state = Path(state_file) if state_file else None

    class StandaloneLanternHandler(LanternHandler):
        assets = resolved_assets

        @staticmethod
        def font_css(embedded: bool = False) -> str:
            return ""

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/health":
                return self.send(
                    {"ok": True, "site": "lantern", "ready": True, "status": "ok"}
                )
            if path.startswith("/assets/"):
                name = path.removeprefix("/assets/")
                if "/" not in name and self.assets is not None:
                    candidate = self.assets / "site" / name
                    if candidate.is_file():
                        mime = (
                            mimetypes.guess_type(str(candidate))[0]
                            or "application/octet-stream"
                        )
                        return self.send(candidate.read_bytes(), mime=mime)
                if name in ("reception.jpg", "bouquet.jpg"):
                    return self.send(
                        placeholder_svg(name),
                        mime="image/svg+xml; charset=utf-8",
                    )
                return self.send({"error": "Not found"}, status=404)
            if self.serve_frontend(path):
                return
            if path == "/api/state":
                return self.send(_load_state(resolved_state))
            return self.send({"error": "Not found"}, status=404)

        def do_POST(self):
            path = urlsplit(self.path).path
            if path == "/api/action":
                return self.send(
                    {
                        "error": "Standalone preview mode; attach a session backend to execute actions."
                    },
                    status=503,
                )
            return self.send({"error": "Not found"}, status=404)

    server = ThreadingHTTPServer((host, port), StandaloneLanternHandler)
    server.daemon_threads = True
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--host",
        "--bind",
        dest="host",
        default=os.getenv("HOST", os.getenv("BIND", "0.0.0.0")),
    )
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--assets-dir", default=os.getenv("LANTERN_ASSETS_DIR"))
    parser.add_argument("--state-file", default=os.getenv("LANTERN_STATE_FILE"))
    args = parser.parse_args()
    make_server(
        host=args.host,
        port=args.port,
        assets_dir=args.assets_dir,
        state_file=args.state_file,
    ).serve_forever()


if __name__ == "__main__":
    main()
