"""Standalone product entrypoint. An authenticated gateway fixes the actor."""

import os
from .app import make_app


def create_app():
    operator = os.environ.get("RENTAL_OPERATOR") == "1"
    actor = os.environ.get("RENTAL_ACTOR", "alex")
    default_site = os.environ.get("RENTAL_DEFAULT_SITE") or None
    raw_allowed = os.environ.get("RENTAL_ALLOWED_SITES")
    allowed_sites = (
        tuple(s.strip() for s in raw_allowed.split(",") if s.strip())
        if raw_allowed
        else None
    )
    return make_app(
        default_actor=actor,
        operator=operator,
        allowed_sites=allowed_sites,
        default_site=default_site,
    )
