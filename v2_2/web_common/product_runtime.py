"""Public ASGI boundary shared by independent creator product frontends.

The injected service owns account state and business authority. This module has
no knowledge of a benchmark, scenario, actor, NPC, or evaluator.
"""

from pathlib import Path
import re
from typing import Protocol

from starlette.responses import FileResponse, JSONResponse
from starlette.types import ASGIApp, Scope, Receive, Send


class ProductBackend(Protocol):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None: ...


_READ_API = re.compile(
    r"^/api/(?:config|state|suite|library|business-media|analytics|youtube/analytics|subtitles/[^/]+(?:/[^/]+)?|documents/[^/]+/export|source-shares/[^/]+|review-shares/[^/]+|reviews/[^/]+/[^/]+/comments\.csv|review-deliveries(?:/[^/]+(?:/download)?)?)$"
)
_WRITE_API = {
    "/api/actions",
    "/api/uploads",
    "/api/review-deliveries",
    "/api/review-deliveries/recipient-session",
}
_RECEIPT_API = re.compile(r"^/api/review-deliveries/[^/]+/download-receipt$")
_RESOURCES = ("/uploads/", "/assets/", "/materials/", "/resources/", "/r/")
_COMMON = Path(__file__).parent / "assets"


class ProductApplication:
    def __init__(self, backend: ASGIApp, *, site: str, frontend: Path):
        if site not in {"studio", "instagram", "frame", "business"}:
            raise ValueError("Unknown product")
        self.backend, self.site, self.frontend = backend, site, frontend.resolve()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.backend(scope, receive, send)
            return
        if scope["type"] != "http":
            return
        path, method = scope["path"], scope["method"]
        if method not in {"GET", "HEAD", "OPTIONS"}:
            headers = dict(scope.get("headers", []))
            origin = headers.get(b"origin")
            host = headers.get(b"host", b"")
            if (
                origin
                and origin != scope.get("scheme", "http").encode() + b"://" + host
            ):
                await JSONResponse(
                    {"detail": "Cross-origin writes are not permitted"}, 403
                )(scope, receive, send)
                return
        public_api = (
            method in {"GET", "HEAD"}
            and (_READ_API.fullmatch(path) or path == "/health")
        ) or (method == "POST" and (path in _WRITE_API or _RECEIPT_API.fullmatch(path)))
        ads_api = (
            self.site == "business"
            and path.startswith("/api/ads/")
            and method in {"GET", "HEAD", "POST"}
        )
        resource = method in {"GET", "HEAD"} and path.startswith(_RESOURCES)
        if public_api or ads_api or resource:
            await self.backend(scope, receive, send)
            return
        static = None
        if path.startswith("/product-common/"):
            static = (_COMMON, path.removeprefix("/product-common/"))
        elif self.site == "studio" and path.startswith("/platforms/streamview/"):
            static = (
                self.frontend / "dist",
                path.removeprefix("/platforms/streamview/"),
            )
        elif self.site == "instagram" and path.startswith("/platforms/instagram/"):
            static = (self.frontend, path.removeprefix("/platforms/instagram/"))
        elif self.site == "frame" and path.startswith("/review-static/"):
            static = (self.frontend, path.removeprefix("/review-static/"))
        elif self.site == "business" and path.startswith("/ads-static/"):
            static = (self.frontend, path.removeprefix("/ads-static/"))
        if static:
            directory, relative = static
            target = (directory / relative).resolve()
            if target.is_relative_to(directory.resolve()) and target.is_file():
                await FileResponse(target)(scope, receive, send)
                return
        elif not path.startswith(
            (
                "/api",
                "/private",
                "/host",
                "/scenario",
                "/runtime",
                "/rebuild",
                "/grading",
                "/state-",
                "/mcp",
                "/product-common",
                "/platforms",
                "/review-static",
                "/ads-static",
                "/assets",
                "/uploads",
                "/materials",
            )
        ) and method in {"GET", "HEAD"}:
            index = self.frontend / (
                "dist/index.html" if self.site == "studio" else "index.html"
            )
            if index.is_file():
                await FileResponse(index)(scope, receive, send)
                return
            await JSONResponse(
                {"detail": "Build the product frontend before starting"}, 503
            )(scope, receive, send)
            return
        await JSONResponse({"detail": "Not found"}, 404)(scope, receive, send)


def product_app(backend: ASGIApp, *, site: str, frontend: Path) -> ProductApplication:
    return ProductApplication(backend, site=site, frontend=frontend)
