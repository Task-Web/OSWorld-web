"""Serve the composed applications without duplicating built frontend files."""

from pathlib import Path
from fastapi import HTTPException
import importlib

APPLICATIONS = (
    "workplace_core",
    "outmail_web",
    "teams_workplace_web",
    "onedrive_web",
    "spaces_web",
    "visitors_web",
    "expense_management_web",
    "activity_console_web",
)


def asset(name):
    requested = Path(name)
    if requested.is_absolute() or ".." in requested.parts:
        raise HTTPException(404, "Not found")
    for module in APPLICATIONS:
        path = Path(importlib.import_module(module).__file__).parent / "web" / requested
        if path.is_file():
            return path
    raise HTTPException(404, "Not found")
