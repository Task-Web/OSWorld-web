"""Standalone Wayfinder trip-planner application entrypoint."""

import os
from rental_web_core.app import make_app


def create_app():
    actor = os.environ.get("RENTAL_ACTOR", "alex")
    return make_app(
        default_actor=actor,
        allowed_sites=("maps",),
        default_site="maps",
    )
