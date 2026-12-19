"""Standalone product entrypoint. An authenticated gateway fixes the actor."""

import os
from .app import make_app


def create_app():
    operator = os.environ.get("WORKPLACE_OPERATOR") == "1"
    actor = os.environ.get("WORKPLACE_ACTOR")
    if not operator and not actor:
        raise ValueError("Set WORKPLACE_ACTOR for an employee listener")
    return make_app(actor, operator=operator)
