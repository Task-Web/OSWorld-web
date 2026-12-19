import pytest
from offboarding_portal_web.gateway import allowed, handler


def test_public_routes_exclude_control_and_ground_truth():
    assert allowed("GET", "/health")
    assert allowed("GET", "/_osworld/healthz")
    assert allowed("GET", "/api/state")
    assert allowed("POST", "/api/action/pay")
    assert allowed("GET", "/assets/app.js")
    assert not allowed("POST", "/admin/freeze")
    assert not allowed("GET", "/control/snapshot")
    assert not allowed("GET", "/private/ground-truth.json")
    assert not allowed("GET", "/../secret.txt")
    assert not allowed("DELETE", "/api/state")


@pytest.mark.parametrize(
    "path",
    [
        "/bank/payees",
        "/bank/payees/PAY-UNI",
        "/bank/secure-messages",
        "/bank/secure-messages/VB-EXAMPLE",
        "/bank/payments",
        "/bank/activity",
    ],
)
def test_vaultbank_read_routes_only_forward_to_vaultbank(path):
    assert allowed("GET", path, site="vaultbank")
    assert allowed("HEAD", path, site="vaultbank")
    assert not allowed("GET", path, site="mailhub")
    assert not allowed("POST", path, site="vaultbank")


@pytest.mark.parametrize("path", ["/bank/payments/review", "/bank/payments/submit"])
def test_vaultbank_payment_actions_only_forward_posts_to_vaultbank(path):
    assert allowed("POST", path, site="vaultbank")
    assert not allowed("POST", path, site="mailhub")
    assert not allowed("GET", path, site="vaultbank")


def test_vaultbank_does_not_forward_unlisted_bank_routes():
    assert not allowed("GET", "/bank/admin", site="vaultbank")
    assert not allowed("GET", "/bank/secure-messages/../admin", site="vaultbank")
    assert not allowed("POST", "/bank/payments/cancel", site="vaultbank")


@pytest.mark.parametrize(
    "origin",
    [
        "file:///etc",
        "http://a@host",
        "http://host/path",
        "http://host/?token=x",
        "https://host",
    ],
)
def test_gateway_requires_a_fixed_companion_http_origin(origin):
    with pytest.raises(ValueError):
        handler("mailhub", origin)
