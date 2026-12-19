"""Standalone HTTP server for moodle_web with /_osworld/healthz and optional PHP proxy."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import subprocess

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
import httpx

from .moodle import MOODLE_VERSION

HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}

CREST_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64' viewBox='0 0 64 64'>"
    "<rect width='64' height='64' rx='14' fill='#f98012'/>"
    "<path d='M14 44V22l18-8 18 8v22h-7V27l-11-5-11 5v17z' fill='#ffffff'/>"
    "<circle cx='32' cy='36' r='5' fill='#ffffff'/>"
    "</svg>"
)

CREST_DATA_URI = (
    "data:image/svg+xml;utf8,"
    + CREST_SVG.replace("#", "%23").replace("<", "%3C").replace(">", "%3E").replace(" ", "%20")
)

STANDBY_HTML = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Westbridge Moodle LMS</title>
  <link rel="icon" type="image/svg+xml" href="/favicon.ico" />
  <style>
    body {{
      margin: 0;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: #f5f7fa;
      color: #1f2937;
      display: flex;
      min-height: 100vh;
      align-items: center;
      justify-content: center;
    }}
    main {{
      background: #ffffff;
      border: 1px solid #e5e7eb;
      border-radius: 12px;
      padding: 32px;
      max-width: 560px;
      width: 90%;
      box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
    }}
    header {{
      display: flex;
      align-items: center;
      gap: 16px;
      margin-bottom: 20px;
    }}
    h1 {{
      font-size: 1.35rem;
      margin: 0;
    }}
    p {{
      line-height: 1.55;
      color: #4b5563;
      margin: 0 0 12px;
    }}
    .badge {{
      display: inline-block;
      background: #ecfdf5;
      color: #065f46;
      border: 1px solid #a7f3d0;
      border-radius: 999px;
      font-size: 0.8rem;
      font-weight: 600;
      padding: 4px 12px;
    }}
    ul {{
      margin: 16px 0 0;
      padding-left: 20px;
      color: #374151;
      font-size: 0.92rem;
      line-height: 1.6;
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <img src="{CREST_DATA_URI}" alt="Moodle LMS" width="48" height="48" />
      <div>
        <h1>Westbridge Moodle LMS</h1>
        <span class="badge">Offline Runtime Ready</span>
      </div>
    </header>
    <p>
      Native Moodle {MOODLE_VERSION} runtime container is healthy in standby mode.
      Mount a configured Moodle program directory via <code>MOODLE_PROGRAM_DIR</code>
      or invoke the CLI subcommands (<code>moodle-source</code>, <code>moodle-config</code>)
      to provision an active course database.
    </p>
    <ul>
      <li>Plugins bundled: <code>local_courseaudit</code>, <code>local_teachingaudit</code></li>
      <li>Theme bundled: <code>theme_teachingboost</code></li>
      <li>Health endpoint: <code>/_osworld/healthz</code></li>
    </ul>
  </main>
</body>
</html>
"""


def _configured_program(program_dir: str | None) -> Path | None:
    if not program_dir:
        return None
    candidate = Path(program_dir).resolve()
    if candidate.is_dir() and (candidate / "config.php").is_file():
        return candidate
    return None


def create_app(*, program_dir: str | None = None, php_port: int | None = None) -> FastAPI:
    resolved_program = _configured_program(
        program_dir if program_dir is not None else os.environ.get("MOODLE_PROGRAM_DIR")
    )
    resolved_php_port = int(
        php_port if php_port is not None else os.environ.get("MOODLE_PHP_PORT", "18610")
    )
    php_bin = os.environ.get("MOODLE_PHP_BIN", "/usr/bin/php")

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        proc = None
        client = None
        if resolved_program is not None:
            proc = subprocess.Popen(
                [
                    php_bin,
                    "-d",
                    "post_max_size=52M",
                    "-d",
                    "upload_max_filesize=50M",
                    "-S",
                    f"127.0.0.1:{resolved_php_port}",
                    "-t",
                    str(resolved_program),
                ],
                stdin=subprocess.DEVNULL,
            )
            client = httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{resolved_php_port}",
                follow_redirects=False,
                timeout=httpx.Timeout(120.0, connect=5.0),
            )
            for _ in range(50):
                if proc.poll() is not None:
                    break
                try:
                    await client.get("/login/index.php", timeout=1.0)
                    break
                except httpx.HTTPError:
                    await asyncio.sleep(0.1)
        application.state.php_proc = proc
        application.state.proxy_client = client
        try:
            yield
        finally:
            if client is not None:
                await client.aclose()
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

    app = FastAPI(
        title="Westbridge Moodle LMS",
        version=MOODLE_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.get("/_osworld/healthz", include_in_schema=False)
    async def osworld_healthz() -> dict[str, object]:
        mode = "active" if resolved_program is not None else "standby"
        proc = getattr(app.state, "php_proc", None)
        ready = True if mode == "standby" else (proc is not None and proc.poll() is None)
        return {
            "ok": ready,
            "site": "moodle",
            "ready": ready,
            "status": "ok" if ready else "degraded",
            "mode": mode,
            "moodle_version": MOODLE_VERSION,
        }

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        return Response(
            content=CREST_SVG,
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.api_route(
        "/{path:path}",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    async def handle_request(request: Request, path: str) -> Response:
        client = getattr(app.state, "proxy_client", None)
        if client is None:
            if request.method in {"GET", "HEAD"} and path in {"", "index.html"}:
                return HTMLResponse(
                    STANDBY_HTML,
                    headers={"Cache-Control": "no-store"},
                )
            return JSONResponse(
                {"detail": "Moodle program directory is not mounted"},
                status_code=404,
            )
        headers = {
            k: v
            for k, v in request.headers.items()
            if k.lower() not in HOP_HEADERS | {"host"}
        }
        headers["x-forwarded-host"] = request.headers.get("host", "")
        try:
            forwarded = httpx.Request(
                request.method,
                client.base_url.copy_with(
                    path=request.url.path, query=request.scope["query_string"]
                ),
                headers=headers,
                content=await request.body(),
            )
            result = await client.send(forwarded)
        except httpx.HTTPError:
            return JSONResponse(
                {"detail": "Moodle upstream temporarily unavailable"},
                status_code=503,
            )
        response = Response(result.content, status_code=result.status_code)
        response.raw_headers = [
            (k, v)
            for k, v in result.headers.raw
            if k.decode().lower() not in HOP_HEADERS | {"content-encoding"}
        ]
        return response

    return app


def run_server(host: str = "0.0.0.0", port: int | None = None) -> None:
    import uvicorn

    bind_port = int(port if port is not None else os.environ.get("PORT", "18428"))
    uvicorn.run(
        create_app(),
        host=host,
        port=bind_port,
        workers=1,
        access_log=False,
        proxy_headers=False,
    )
