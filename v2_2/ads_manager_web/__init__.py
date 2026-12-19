"""Independent ads manager web product application."""

from pathlib import Path
from web_common.product_runtime import product_app


def create_app(backend):
    return product_app(
        backend, site="business", frontend=Path(__file__).parent / "frontend"
    )
