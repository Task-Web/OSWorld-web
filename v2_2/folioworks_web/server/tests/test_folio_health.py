"""Offline contract smoke tests for FolioWorks health and workspace endpoints."""

import importlib.util
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1]


def test_folio_health_and_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLIO_DATA", str(tmp_path / "folio"))
    spec = importlib.util.spec_from_file_location("folio_health_test_app", SERVER / "folio_app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.app.testing = True
    client = mod.app.test_client()

    r1 = client.get("/health")
    assert r1.status_code == 200
    assert r1.get_json()["ok"] is True

    r2 = client.get("/_osworld/healthz")
    assert r2.status_code == 200
    body = r2.get_json()
    assert body["ok"] is True
    assert body["service"] == "folioworks"

    r3 = client.get("/api/folio/workspace")
    assert r3.status_code == 200
    ws = r3.get_json()
    assert ws["workspace"]["name"] == "FolioWorks"
    assert isinstance(ws["cover_templates"], list)
