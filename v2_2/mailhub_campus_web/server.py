"""Standalone and teacher-mode server entrypoint for Campus MailHub."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "mailhub_campus_web"

from fastapi.responses import FileResponse

from .teacher.campus_support import frontend_path, site_root


def create_app():
    if os.environ.get("TEACHER_MAILHUB_CONFIG"):
        from .teacher.app import create_app as create_teacher_app

        return create_teacher_app()

    backend_dir = site_root() / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    os.environ.setdefault("WEBSITE_COMPANION_MODE", "1")
    os.environ.setdefault("API_PREFIX", "/api")

    vendor = importlib.import_module("app.main")
    app = vendor.app

    build = Path(os.environ.get("TEACHER_MAILHUB_FRONTEND", "/opt/frontends/mailhub"))
    if build.is_dir() and not getattr(app.state, "_campus_spa_mounted", False):
        app.router.routes[:] = [
            r
            for r in app.router.routes
            if getattr(r, "path", None) not in {"/{full_path:path}", "/{page:path}"}
        ]

        @app.get("/favicon.ico", include_in_schema=False)
        async def favicon():
            icon = build / "favicon.ico"
            if icon.is_file():
                return FileResponse(icon)
            png = build / "mailhub.png"
            if png.is_file():
                return FileResponse(png, media_type="image/png")
            return FileResponse(build / "index.html")

        @app.get("/{page:path}", include_in_schema=False)
        async def frontend(page: str):
            path = frontend_path(build, page)
            headers = {"Cache-Control": "public, max-age=31536000, immutable"}
            if path.suffix == ".html" or not path.name:
                headers = {"Cache-Control": "no-store", "Pragma": "no-cache"}
            return FileResponse(path, headers=headers)

        app.state._campus_spa_mounted = True

    return app


def main() -> None:
    import uvicorn

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "18429"))
    uvicorn.run(
        create_app(),
        host=host,
        port=port,
        workers=1,
        access_log=False,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
