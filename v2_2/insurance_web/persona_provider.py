"""Private, bounded model access for application characters, never a judge."""

from __future__ import annotations

from dataclasses import dataclass, field
from http.client import HTTPException
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


# Covers the runner's three 120-second attempts and retry backoff.
NPC_REQUEST_SECONDS = 390


class PersonaUnavailable(RuntimeError):
    """A provider failure, not a business refusal or a task-agent mistake."""

    def __init__(self, message: str, *, final_error=None):
        super().__init__(message)
        self.final_error = final_error


@dataclass(frozen=True)
class Settings:
    base_url: str
    model: str
    token: str = field(repr=False)
    timeout: float = NPC_REQUEST_SECONDS

    @classmethod
    def from_env(cls) -> "Settings":
        endpoint = os.environ.get("OSWORLD_NPC_ENDPOINT", "").strip().rstrip("/")
        token = os.environ.get("OSWORLD_NPC_TOKEN", "").strip()
        parsed = urlsplit(endpoint)
        if (
            not token
            or parsed.scheme != "http"
            or parsed.hostname != "127.0.0.1"
            or parsed.username or parsed.password or parsed.path
            or parsed.query or parsed.fragment
        ):
            raise ValueError("The companion loopback NPC runtime is not configured")
        return cls(endpoint + "/v1", "runner-selected", token)

    def public(self) -> dict:
        return dict(base_url=self.base_url, model=self.model)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def complete(settings: Settings, messages: list[dict]) -> dict:
    """Let the runner own inference retries for a single loopback request."""
    payload = dict(
        messages=messages,
        response_format={"type": "json_object"},
        max_tokens=8192,
        stream=False,
    )
    request = Request(
        settings.base_url + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + settings.token,
        },
    )
    try:
        with build_opener(ProxyHandler({}), NoRedirect).open(
            request, timeout=settings.timeout
        ) as reply:
            raw = reply.read(128 * 1024 + 1)
        if len(raw) > 128 * 1024:
            raise PersonaUnavailable(
                "Character response exceeded its size limit",
                final_error="OversizedResponse",
            )
        body = json.loads(raw)
        choice = body["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise PersonaUnavailable(
                "Character response was truncated", final_error="TruncatedResponse"
            )
        parsed = json.loads(choice["message"]["content"])
        if not isinstance(parsed, dict):
            raise ValueError("Invalid character reply")
        return dict(
            reply=parsed,
            usage=body.get("usage", {}),
            response_model=body.get("model", settings.model),
        )
    except HTTPError as exc:
        error = "HTTP " + str(exc.code)
    except (URLError, OSError, HTTPException) as exc:
        reason = getattr(exc, "reason", None)
        error = type(exc).__name__ + (":" + type(reason).__name__ if reason else "")
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        error = type(exc).__name__
    raise PersonaUnavailable(
        "Character provider unavailable: " + error, final_error=error
    ) from None
