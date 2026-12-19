"""Product routes that are unavailable to ordinary website users."""

import posixpath
from urllib.parse import unquote

PROTECTED = (
    "/mcp",
    "/api/controller",
    "/api/admin",
    "/api/state",
    "/api/info",
    "/api/docs",
    "/api/redoc",
    "/api/openapi.json",
    "/api/dm-admin",
    "/api/exchange",
    "/api/mail/incoming",
    "/api/mail/deliver",
    "/api/mail/sent-log",
    "/api/proxy",
    "/state-manage",
    "/state-doc",
)


def public_path(path):
    path = posixpath.normpath("/" + unquote(path).lstrip("/"))
    return not any(path == p or path.startswith(p + "/") for p in PROTECTED)
