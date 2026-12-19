"""Deliver model inputs to an authorized, session-scoped operator worker."""

from concurrent.futures import Future
from dataclasses import dataclass, field
import json
import secrets
from threading import Lock

from .config import DEFAULT_OPERATOR_TIMEOUT_SECONDS

class PersonaUnavailable(RuntimeError):
    """A required character turn did not complete."""

    def __init__(self, message, *, response_text=None, usage=None, response_model=None):
        super().__init__(message)
        self.response_text = response_text
        self.usage = usage
        self.response_model = response_model


class PersonaFormatError(PersonaUnavailable):
    """The operator's response could not be parsed as a structured reply."""


@dataclass
class Turn:
    messages: list[dict]
    id: str = field(default_factory=lambda: secrets.token_hex(16))
    result: Future = field(default_factory=Future)


@dataclass(frozen=True)
class OperatorSession:
    inference: "OperatorInference"
    sid: str
    model: str = "operator"

    def public(self) -> dict:
        return {"model": self.model, "provider": "operator"}


class OperatorInference:
    """The correspondence worker keeps ownership of request state and actions."""

    def __init__(self, timeout: float = DEFAULT_OPERATOR_TIMEOUT_SECONDS) -> None:
        if timeout <= 0:
            raise ValueError("The operator inference timeout must be positive")
        self.timeout = timeout
        self.lock = Lock()
        self.pending: dict[str, Turn] = {}
        self.closed = False

    def turn(self, sid: str, messages: list[dict]) -> dict:
        pending = Turn(list(messages))
        with self.lock:
            if self.closed or sid in self.pending:
                raise PersonaUnavailable("Operator inference is unavailable")
            self.pending[sid] = pending
        try:
            value = pending.result.result(timeout=self.timeout)
        except TimeoutError:
            raise PersonaUnavailable("Operator inference reply timed out") from None
        finally:
            with self.lock:
                del self.pending[sid]
        return value

    def next(self, sid: str) -> dict | None:
        with self.lock:
            pending = self.pending.get(sid)
            if pending is not None and not pending.result.done():
                return {"id": pending.id, "messages": pending.messages}
        return None

    def submit(self, sid: str, turn_id: str, value: dict) -> bool:
        with self.lock:
            pending = self.pending.get(sid)
            if pending is None or pending.id != turn_id:
                return False
            if not pending.result.done():
                pending.result.set_result(value)
            return True

    def close(self) -> None:
        with self.lock:
            self.closed = True
            for pending in self.pending.values():
                if not pending.result.done():
                    pending.result.set_exception(
                        PersonaUnavailable("Operator inference stopped")
                    )


def complete_dialogue(settings, messages: list[dict]) -> dict:
    value = settings.inference.turn(settings.sid, messages)
    if value.get("error"):
        raise PersonaUnavailable("Operator model turn failed: " + value["error"])
    content = value["content"]
    usage = value.get("usage", {})
    model = value.get("model") or settings.model
    try:
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("Response must be a JSON object")
    except (ValueError, TypeError) as error:
        raise PersonaFormatError(
            "Invalid operator character response: " + type(error).__name__,
            response_text=content[:8192],
            usage=usage,
            response_model=model,
        ) from None
    return dict(reply=parsed, usage=usage, response_model=model)
