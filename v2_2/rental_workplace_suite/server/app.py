"""Compose the standalone rental web applications with Task 2-020 services."""

import os

from rental_web_core import extensions
from rental_web_core.app import make_app as create_core_app

from .web_extension import EXTENSION

RUN = os.getenv("RENTAL_RUN", "neutral")
extensions.bind(EXTENSION)


def make_app(operator: bool = False):
    return create_core_app(
        default_actor="alex",
        operator=operator,
        extension=EXTENSION,
        run_id=RUN,
    )


app = make_app()
operator_app = make_app(True)
