"""Standalone Resident Portal application entrypoint."""

import os
from rental_web_core.app import make_app


def create_app():
    actor = os.environ.get("RENTAL_ACTOR", "alex")
    return make_app(
        default_actor=actor,
        allowed_sites=("tenancy",),
        default_site="tenancy",
    )
