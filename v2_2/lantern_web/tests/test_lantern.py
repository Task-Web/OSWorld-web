"""Unit tests for Lantern web handler contract and standalone server."""

from http.server import ThreadingHTTPServer
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from lantern_web import PUBLIC, LanternHandler
from lantern_web.server import make_server


def _serve(server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return f"http://127.0.0.1:{server.server_port}", thread


def test_lantern_handler_subclass_contract(tmp_path):
    """Preserve the task_2_018 subclassing contract on LanternHandler."""
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "reception.jpg").write_bytes(b"\xff\xd8\xff\xe0custom-reception")

    class CustomHandler(LanternHandler):
        assets = tmp_path
        font_css = staticmethod(lambda embedded=False: "/* custom */")

        def do_GET(self):
            if self.serve_frontend(self.path):
                return
            self.send({"error": "Not found"}, status=404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), CustomHandler)
    base, thread = _serve(server)
    try:
        assert (PUBLIC / "index.html").is_file()
        with urlopen(base + "/_osworld/healthz") as resp:
            assert resp.status == 200
            assert json.load(resp)["site"] == "lantern"
        with urlopen(base + "/typography.css") as resp:
            assert resp.read() == b"/* custom */"
        with urlopen(base + "/typography.js") as resp:
            assert b"LANTERN_BODY_FONT_CSS" in resp.read()
        with urlopen(base + "/assets/reception.jpg") as resp:
            assert resp.read() == b"\xff\xd8\xff\xe0custom-reception"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_standalone_server_serves_ui_placeholders_state_and_mounted_assets(tmp_path):
    server = make_server(host="127.0.0.1", port=0, assets_dir=tmp_path)
    base, thread = _serve(server)
    try:
        for path in ("/_osworld/healthz", "/health"):
            with urlopen(base + path) as resp:
                assert resp.status == 200
                assert json.load(resp)["ok"] is True
        with urlopen(base + "/") as resp:
            assert resp.status == 200
            assert b"Lantern" in resp.read()
        for path in ("/app.js", "/style.css", "/typography.css", "/typography.js"):
            with urlopen(base + path) as resp:
                assert resp.status == 200
        for img in ("/assets/reception.jpg", "/assets/bouquet.jpg"):
            with urlopen(base + img) as resp:
                assert resp.status == 200
                assert resp.headers["Content-Type"].startswith("image/svg+xml")
                assert b"<svg" in resp.read()
        # Mounted real asset overrides SVG placeholder
        site_dir = tmp_path / "site"
        site_dir.mkdir()
        (site_dir / "bouquet.jpg").write_bytes(b"\xff\xd8\xff\xe0real-bouquet")
        with urlopen(base + "/assets/bouquet.jpg") as resp:
            assert resp.status == 200
            assert resp.headers["Content-Type"].startswith("image/jpeg")
            assert resp.read() == b"\xff\xd8\xff\xe0real-bouquet"
        with urlopen(base + "/api/state") as resp:
            state = json.load(resp)
        assert state["started"] is False and "plan" in state
        with pytest.raises(HTTPError) as err:
            urlopen(base + "/assets/nonexistent.jpg")
        assert err.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
