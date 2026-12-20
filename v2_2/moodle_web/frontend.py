"""Confine shared frontend files to the current build directory."""

from fastapi import HTTPException


def frontend_path(build, page):
    if page.split("/", 1)[0] in {"api", "mcp", "state-manage", "state-doc"}:
        raise HTTPException(404, "Unknown API route")
    candidate = (build / page).resolve()
    if not candidate.is_relative_to(build.resolve()):
        raise HTTPException(404)
    if candidate.is_file():
        return candidate
    if page.startswith("assets/"):
        raise HTTPException(404)
    return build / "index.html"
