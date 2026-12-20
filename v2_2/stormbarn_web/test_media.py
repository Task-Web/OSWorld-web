"""Catalogue installation at the pinned image source boundary."""

import hashlib
from io import BytesIO
from urllib.error import HTTPError

import pytest

from stormbarn_web import media


def test_interrupted_download_retries_and_installs_the_verified_image(tmp_path, monkeypatch):
    image = b"pinned image bytes"
    replies = iter([TimeoutError(), HTTPError("https://example.test", 503, "", {}, None), image])
    delays = []

    def download(url, *, timeout):
        assert url == "https://example.test/image.jpg"
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return BytesIO(reply)

    monkeypatch.setattr(media, "PHOTOS", tmp_path)
    monkeypatch.setattr(media, "urlopen", download)
    monkeypatch.setattr(media.time, "sleep", delays.append)
    photo = ("image.jpg", "https://example.test/image.jpg", hashlib.sha256(image).hexdigest())
    media.install(photo)
    media.install(photo)
    assert delays == [1, 2]
    assert (tmp_path / photo[0]).read_bytes() == image


@pytest.mark.parametrize("status,attempts", [(404, 1), (503, 4)])
def test_failed_download_is_bounded_and_leaves_no_image(tmp_path, monkeypatch, status, attempts):
    calls = []

    def unavailable(url, *, timeout):
        calls.append(url)
        raise HTTPError(url, status, "", {}, None)

    monkeypatch.setattr(media, "PHOTOS", tmp_path)
    monkeypatch.setattr(media, "urlopen", unavailable)
    monkeypatch.setattr(media.time, "sleep", lambda _: None)
    with pytest.raises(HTTPError):
        media.install(("image.jpg", "https://example.test/image.jpg", "0" * 64))
    assert len(calls) == attempts
    assert not list(tmp_path.iterdir())


def test_a_digest_mismatch_is_rejected_without_retry(tmp_path, monkeypatch):
    calls = []

    def mismatched(url, *, timeout):
        calls.append(url)
        return BytesIO(b"unexpected bytes")

    monkeypatch.setattr(media, "PHOTOS", tmp_path)
    monkeypatch.setattr(media, "urlopen", mismatched)
    with pytest.raises(ValueError, match="pinned digest"):
        media.install(("image.jpg", "https://example.test/image.jpg", "0" * 64))
    assert len(calls) == 1
    assert not list(tmp_path.iterdir())


def test_photo_sources_requires_explicit_base_url_and_uses_relative_paths(monkeypatch):
    monkeypatch.delenv("STORMBARN_MEDIA_BASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="STORMBARN_MEDIA_BASE_URL"):
        list(media.photo_sources())
    items = list(media.photo_sources(base_url="https://mirror.example.test/abo"))
    assert len(items) == 426
    assert all(url.startswith("https://mirror.example.test/abo/") for _, url, _ in items)
    assert not any("amazon-berkeley-objects.s3" in url for _, url, _ in items)
