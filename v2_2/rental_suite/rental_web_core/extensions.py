"""Optional trusted workflow callbacks; product modules never import a task."""

from contextvars import ContextVar

_current = ContextVar("rental_web_extension", default=None)


def bind(extension):
    """Bind the extension for a service/worker context before using business operations."""
    return _current.set(extension)


def reset(token):
    _current.reset(token)


def invoke(operation, *args, default=None, **kwargs):
    extension = _current.get()
    handler = getattr(extension, operation, None) if extension is not None else None
    return handler(*args, **kwargs) if handler else default
