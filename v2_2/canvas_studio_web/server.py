"""Canvas Studio's stroke editor and native canvas publication service."""

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
from threading import RLock
from urllib.parse import urlsplit

from PIL import Image, ImageColor, ImageDraw

STATIC = Path(__file__).parent
PROJECT_ROUTE = re.compile(r"/api/projects/([a-z][a-z0-9-]*)/([a-z.]+)")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MAX_REQUEST = 64 * 1024


class Canvas:
    def __init__(self, spec, inputs, workspace):
        self.spec = spec
        self.size = spec["width"], spec["height"]
        self.seed = Image.new("RGB", self.size, "white")
        if file := spec.get("seed"):
            with Image.open(inputs / file) as seed:
                if seed.size != self.size:
                    raise ValueError(f"Seed dimensions differ for {spec['id']}")
                self.seed = seed.convert("RGB")
        self.lock = RLock()
        self.db = sqlite3.connect(
            workspace / f"{spec['id']}.sqlite", check_same_thread=False
        )
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS strokes (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)"
        )
        self.published = workspace / "published" / f"{spec['id']}.png"
        self.render()

    def render(self):
        self.image = self.seed.copy()
        self.stroke_count = 0
        for (stroke,) in self.db.execute("SELECT payload FROM strokes ORDER BY id"):
            self.apply(json.loads(stroke))

    def apply(self, stroke):
        draw = ImageDraw.Draw(self.image)
        color = ImageColor.getrgb(stroke["color"])
        points = [tuple(point) for point in stroke["points"]]
        width = stroke["width"]
        draw.line(points, fill=color, width=width, joint="curve")
        for x, y in (points[0], points[-1]):
            if width == 1:
                draw.point((x, y), fill=color)
            else:
                r = width // 2
                draw.ellipse(
                    (x - r, y - r, x - r + width - 1, y - r + width - 1), fill=color
                )
        self.stroke_count += 1

    def add(self, stroke):
        if not self.valid(stroke):
            raise ValueError("Expected a brush stroke with in-bounds points")
        with self.lock:
            with self.db:
                self.db.execute(
                    "INSERT INTO strokes(payload) VALUES (?)", (json.dumps(stroke),)
                )
            self.apply(stroke)

    def valid(self, stroke):
        if not isinstance(stroke, dict) or set(stroke) != {"color", "width", "points"}:
            return False
        color, width, points = stroke["color"], stroke["width"], stroke["points"]
        return (
            isinstance(color, str)
            and COLOR.fullmatch(color)
            and type(width) is int
            and 1 <= width <= 64
            and isinstance(points, list)
            and 1 <= len(points) <= 2048
            and all(
                isinstance(point, list)
                and len(point) == 2
                and all(
                    type(value) is int and 0 <= value < limit
                    for value, limit in zip(point, self.size)
                )
                for point in points
            )
        )

    def undo(self):
        with self.lock:
            with self.db:
                self.db.execute(
                    "DELETE FROM strokes WHERE id = (SELECT MAX(id) FROM strokes)"
                )
            self.render()

    def png(self):
        buffer = BytesIO()
        with self.lock:
            draft = self.image.copy()
        draft.save(buffer, format="PNG", compress_level=1)
        return buffer.getvalue()

    def submit(self):
        with self.lock:
            if not self.stroke_count:
                return False
            temporary = self.published.with_suffix(".tmp")
            self.image.save(temporary, format="PNG")
            temporary.replace(self.published)
            return True

    def describe(self):
        with self.lock:
            return {
                "id": self.spec["id"],
                "title": self.spec["title"],
                "width": self.size[0],
                "height": self.size[1],
                "references": self.spec.get("references", []),
                "has_strokes": bool(self.stroke_count),
                "submitted": self.published.is_file(),
            }


def application(config, inputs, workspace):
    (workspace / "published").mkdir(parents=True, exist_ok=True)
    references = config["references"]
    for relative in references.values():
        with Image.open(inputs / relative) as image:
            image.verify()
    projects = {
        spec["id"]: Canvas(spec, inputs, workspace) for spec in config["projects"]
    }

    class Handler(BaseHTTPRequestHandler):
        def send(self, body, kind, status=HTTPStatus.OK):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self'; img-src 'self' blob:; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def json(self, payload, status=HTTPStatus.OK):
            self.send(json.dumps(payload).encode(), "application/json", status)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/_osworld/healthz":
                return self.json({"status": "ok", "ready": True})
            static = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript"),
                "/app.css": ("app.css", "text/css"),
            }
            if path in static:
                file, kind = static[path]
                return self.send((STATIC / file).read_bytes(), kind)
            if path == "/api/projects":
                return self.json([project.describe() for project in projects.values()])
            if (
                path.startswith("/references/")
                and (name := path.removeprefix("/references/")) in references
            ):
                return self.send((inputs / references[name]).read_bytes(), "image/png")
            match = PROJECT_ROUTE.fullmatch(path)
            if match and match[1] in projects and match[2] == "draft.png":
                return self.send(projects[match[1]].png(), "image/png")
            self.send_error(HTTPStatus.NOT_FOUND)

        def read_json(self):
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Expected a JSON operation")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST:
                raise ValueError("Invalid operation length")
            return json.loads(self.rfile.read(length))

        def do_POST(self):
            match = PROJECT_ROUTE.fullmatch(urlsplit(self.path).path)
            if (
                not match
                or match[1] not in projects
                or match[2] not in {"stroke", "undo", "submit"}
            ):
                return self.send_error(HTTPStatus.NOT_FOUND)
            project, action = projects[match[1]], match[2]
            try:
                body = self.read_json()
                if action == "stroke":
                    project.add(body)
                elif body != {}:
                    raise ValueError("Unexpected operation fields")
                elif action == "undo":
                    project.undo()
                elif not project.submit():
                    return self.json(
                        {"error": "Draw on the canvas before submitting"},
                        HTTPStatus.CONFLICT,
                    )
            except (ValueError, TypeError) as error:
                return self.json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            self.json(project.describe())

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "18888")))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    handler = application(
        json.loads(args.config.read_text()), args.inputs, args.workspace
    )
    with ThreadingHTTPServer((args.listen, args.port), handler) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
