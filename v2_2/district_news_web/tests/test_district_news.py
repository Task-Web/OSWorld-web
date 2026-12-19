"""Unit tests for District News HTTP application and standalone entrypoint."""

import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from district_news_web import make_server
from district_news_web.server import make_standalone_server


def _serve(server):
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return f"http://127.0.0.1:{server.server_port}", thread


def test_make_server_renders_escaped_feed_and_healthz():
    articles = [
        {
            "title": "Harbour Ferry <Notice>",
            "date": "2028-11-18",
            "body": "Service & pier schedule updated.",
        }
    ]
    server = make_server(lambda: articles, host="127.0.0.1", port=0)
    base, thread = _serve(server)
    try:
        with urlopen(base + "/_osworld/healthz") as resp:
            assert resp.status == 200
            assert json.load(resp) == {
                "ok": True,
                "site": "district-news",
                "ready": True,
                "status": "ok",
            }
        with urlopen(base + "/") as resp:
            assert resp.status == 200
            assert resp.headers["Cache-Control"] == "no-store"
            html = resp.read().decode("utf-8")
        assert "Harbour District Bulletin" in html
        assert "Harbour Ferry &lt;Notice&gt;" in html
        assert "Service &amp; pier schedule updated." in html
        with pytest.raises(HTTPError) as err:
            urlopen(base + "/missing")
        assert err.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_standalone_server_empty_and_feed_file(tmp_path):
    feed_path = tmp_path / "bulletins.json"
    server = make_standalone_server(host="127.0.0.1", port=0, feed_file=feed_path)
    base, thread = _serve(server)
    try:
        with urlopen(base + "/") as resp:
            assert "No current public notices." in resp.read().decode("utf-8")
        feed_path.write_text(
            json.dumps(
                [
                    {
                        "title": "Road Closure",
                        "date": "2028-11-18",
                        "body": "Waterfront promenade closed 14:00-17:00.",
                    }
                ]
            ),
            encoding="utf-8",
        )
        with urlopen(base + "/") as resp:
            html = resp.read().decode("utf-8")
        assert "Road Closure" in html
        assert "Waterfront promenade closed" in html
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
