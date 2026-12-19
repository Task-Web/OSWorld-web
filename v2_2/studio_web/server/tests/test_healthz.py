"""Offline contract check for Studio /_osworld/healthz and /health."""

import importlib.util
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]


def test_studio_healthz(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_DATA", str(tmp_path / "studio"))
    spec = importlib.util.spec_from_file_location("studio_health_test_app", SERVER / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.app.testing = True
    client = mod.app.test_client()

    r1 = client.get("/health")
    assert r1.status_code == 200
    assert r1.get_json()["status"] == "ok"

    r2 = client.get("/_osworld/healthz")
    assert r2.status_code == 200
    body = r2.get_json()
    assert body["ok"] is True
    assert body["service"] == "studio"
