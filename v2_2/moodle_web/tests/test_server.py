"""Unit tests for standalone moodle_web HTTP server and health endpoint."""

from fastapi.testclient import TestClient

from moodle_web.server import create_app


def test_standby_health_and_offline_landing():
    with TestClient(create_app(program_dir="")) as client:
        health = client.get("/_osworld/healthz")
        assert health.status_code == 200
        payload = health.json()
        assert payload["ok"] is True
        assert payload["site"] == "moodle"
        assert payload["ready"] is True
        assert payload["mode"] == "standby"

        home = client.get("/")
        assert home.status_code == 200
        assert "Westbridge Moodle LMS" in home.text
        assert "data:image/svg+xml" in home.text

        icon = client.get("/favicon.ico")
        assert icon.status_code == 200
        assert "image/svg+xml" in icon.headers["content-type"]

        # FastAPI docs/schema routes are disabled for offline security.
        for disabled in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(disabled).status_code == 404
