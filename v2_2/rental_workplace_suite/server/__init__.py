"""Task 2-020 server package composing rental_web_core with workflow extensions."""

try:
    from rental_web_core import extensions as _extensions
    from .web_extension import EXTENSION as _EXTENSION

    _extensions.bind(_EXTENSION)
except ImportError:
    pass
