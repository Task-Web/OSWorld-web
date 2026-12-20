"""Verify file_store.py can be imported standalone via importlib without package context."""

import importlib.util
import io
import sys
from pathlib import Path

from fastapi import UploadFile


def test_file_store_standalone_import_and_save_upload(tmp_path, monkeypatch):
    file_store_path = Path(__file__).resolve().parents[1] / "app" / "file_store.py"
    spec = importlib.util.spec_from_file_location("mailhub_upload_fixture", file_store_path)
    assert spec is not None and spec.loader is not None
    uploads = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, uploads)
    spec.loader.exec_module(uploads)

    monkeypatch.setattr(uploads, "_files_root", lambda: tmp_path)

    payload = b"standalone upload bytes"
    stored = uploads.save_upload(
        "owner",
        UploadFile(filename="report.pdf", file=io.BytesIO(payload)),
    )
    resolved = uploads.resolve_user_file("owner", stored["filename"])
    assert resolved is not None
    assert resolved.read_bytes() == payload
    assert stored["name"] == "report.pdf"
    assert stored["size_bytes"] == len(payload)
    assert len(stored["id"]) == 8
