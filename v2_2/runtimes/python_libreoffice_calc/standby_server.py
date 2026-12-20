"""Minimal standby HTTP server for the python-libreoffice-calc runtime image.

Consumers normally override ``CMD`` (for example with ``uvicorn ...``) to run a
mounted ASGI application. When launched standalone, this server binds to
``${HOST:-0.0.0.0}:${PORT:-8000}`` and answers ``GET /_osworld/healthz`` so
container health checks succeed offline.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
import uvicorn

app = FastAPI(
    title="python-libreoffice-calc standby",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.get("/_osworld/healthz")
def healthz() -> dict[str, object]:
    return {"ok": True, "runtime": "python-libreoffice-calc"}


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(app, host=host, port=port, access_log=False)


if __name__ == "__main__":
    main()
