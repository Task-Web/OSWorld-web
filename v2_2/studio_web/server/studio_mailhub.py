"""Studio's optional connection to a deployment-provided MailHub."""

import os

from werkzeug.exceptions import ServiceUnavailable


def configured_origin():
    return os.environ.get("MAILHUB_ORIGIN", "").strip().rstrip("/")


def require_origin():
    origin = configured_origin()
    if not origin:
        raise ServiceUnavailable("MailHub is not configured for this Studio.")
    return origin
