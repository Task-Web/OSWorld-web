"""Loopback request bounds, output validation and secret-safe errors."""

from io import BytesIO
import json
from urllib.error import HTTPError

import pytest

from insurance_web import persona_provider as provider


def result(content=None, finish="stop"):
    return json.dumps(
        dict(
            choices=[
                dict(
                    finish_reason=finish,
                    message=dict(
                        content=json.dumps(
                            content
                            or dict(
                                message="Reply",
                                attachment_ids=[],
                                review_decision="reply",
                            )
                        )
                    ),
                )
            ]
        )
    ).encode()


def transport(monkeypatch, replies):
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append((request, timeout))
            value = replies.pop(0)
            if isinstance(value, Exception):
                raise value
            return BytesIO(value)

    monkeypatch.setattr(provider, "build_opener", lambda *_: Opener())
    return calls


def settings():
    return provider.Settings(
        "https://provider.example", "fixed-character-model", "fictional-private-key"
    )


def test_a_turn_uses_one_request_with_the_full_runtime_budget(monkeypatch):
    calls = transport(monkeypatch, [result()])
    response = provider.complete(
        settings(), [dict(role="user", content="A fictional question")]
    )
    [(request, timeout)] = calls
    assert timeout > 3 * 120 + 2 + 4
    assert response["reply"]["message"] == "Reply"
    assert "fictional-private-key" not in request.data.decode()
    assert "fictional-private-key" not in repr(settings())


def test_authentication_error_is_not_retried_or_echoed(monkeypatch):
    calls = transport(
        monkeypatch,
        [
            HTTPError(
                "https://provider.example",
                401,
                "fictional-private-key",
                {},
                BytesIO(b"credential-echo"),
            )
        ],
    )
    with pytest.raises(provider.PersonaUnavailable) as error:
        provider.complete(settings(), [])
    assert len(calls) == 1
    assert "fictional-private-key" not in str(
        error.value
    ) and "credential-echo" not in str(error.value)


@pytest.mark.parametrize("reply", [result(finish="length")])
def test_malformed_or_truncated_reply_never_becomes_fixed_business_answer(
    monkeypatch, reply
):
    calls = transport(monkeypatch, [reply])
    with pytest.raises(provider.PersonaUnavailable):
        provider.complete(settings(), [])
    assert len(calls) == 1


@pytest.mark.parametrize(
    "reply,error_type",
    [
        (b"bad output", "JSONDecodeError"),
        (TimeoutError("secret-body"), "TimeoutError"),
        (HTTPError("http://127.0.0.1", 503, "secret-body", {}, None), "HTTP 503"),
    ],
)
def test_web_does_not_retry_a_failed_runtime_request(monkeypatch, reply, error_type):
    calls = transport(monkeypatch, [reply])
    with pytest.raises(provider.PersonaUnavailable) as error:
        provider.complete(settings(), [])
    assert len(calls) == 1
    assert error.value.final_error == error_type
    assert "secret-body" not in str(error.value)


def test_configuration_uses_runner_loopback_and_rejects_remote_endpoints(monkeypatch):
    monkeypatch.setenv("OSWORLD_NPC_TOKEN", "companion-token")
    monkeypatch.setenv("OSWORLD_NPC_ENDPOINT", "http://127.0.0.1:18999")
    calls = transport(monkeypatch, [result()])
    provider.complete(provider.Settings.from_env(), [{"role": "user", "content": "Question"}])
    [(request, _)] = calls
    assert request.full_url == "http://127.0.0.1:18999/v1/chat/completions"
    assert request.get_header("Authorization") == "Bearer companion-token"
    assert "model" not in json.loads(request.data)
    monkeypatch.setenv("OSWORLD_NPC_ENDPOINT", "https://provider.example")
    with pytest.raises(ValueError, match="loopback"):
        provider.Settings.from_env()
