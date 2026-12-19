"""Import a private, pinned presentation bundle without task dependencies."""

import hashlib
import io
import json
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import zipfile

MAX_ARCHIVE = 20_000_000
MAX_EXPANDED = 50_000_000


def source_pin(value, *, archive_directory=None):
    if (
        not isinstance(value, dict)
        or type(value.get("bytes")) is not int
        or not 0 < value["bytes"] <= MAX_ARCHIVE
        or not isinstance(value.get("sha256"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", value["sha256"])
    ):
        raise ValueError("A presentation needs a pinned archive")
    if archive_directory is not None:
        if set(value) != {"bytes", "sha256"}:
            raise ValueError("Mounted presentations require only a size and SHA-256")
        return value
    if not isinstance(value.get("url"), str):
        raise ValueError("A presentation needs a pinned download")
    parts = urlsplit(value.get("url", ""))
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or not (
            host == "huggingface.co" or host.endswith((".hf.co", ".huggingface.co"))
        )
        or parts.username
        or parts.password
        or parts.port not in {None, 443}
        or parts.fragment
    ):
        raise ValueError("Presentation downloads require a pinned HTTPS HF source")
    return value


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def download(value, *, archive_directory=None):
    source_pin(value, archive_directory=archive_directory)
    if archive_directory is None:
        opener = build_opener(ProxyHandler(), NoRedirect())
        with opener.open(Request(value["url"]), timeout=60) as response:
            if response.status != 200:
                raise ValueError("Presentation download is unavailable")
            data = response.read(value["bytes"] + 1)
    else:
        with (archive_directory / (value["sha256"] + ".zip")).open("rb") as stream:
            data = stream.read(value["bytes"] + 1)
    if (
        len(data) != value["bytes"]
        or hashlib.sha256(data).hexdigest() != value["sha256"]
    ):
        raise ValueError("Presentation archive differs from its pinned source")
    return bytes(data)


def document(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = set()
        total = 0
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if (
                entry.filename in names
                or path.is_absolute()
                or ".." in path.parts
                or "\\" in entry.filename
                or "\x00" in entry.filename
                or entry.flag_bits & 1
                or (entry.external_attr >> 16) & 0o170000 == 0o120000
                or entry.file_size > MAX_ARCHIVE
            ):
                raise ValueError("Unsafe presentation archive member")
            names.add(entry.filename)
            total += entry.file_size
            if total > MAX_EXPANDED or len(names) > 102:
                raise ValueError("Presentation archive is too large")
        value = json.loads(archive.read("document.json"))
        if not isinstance(value, dict):
            raise ValueError("Presentation document must be an object")
        slides = value.get("slides")
        if (
            not isinstance(value.get("title"), str)
            or not 1 <= len(value["title"]) <= 1000
            or not isinstance(slides, list)
            or not 1 <= len(slides) <= 100
        ):
            raise ValueError("Presentation needs a title and one to one hundred pages")
        images = set()
        for page, slide in enumerate(slides, 1):
            if not isinstance(slide, dict):
                raise ValueError("Presentation page must be an object")
            image = slide.get("image_file")
            if (
                slide.get("page") != page
                or not isinstance(image, str)
                or image not in names
                or image in images
                or not image.endswith(".png")
                or not all(
                    isinstance(slide.get(field), str)
                    for field in ("title", "semantic_text", "note")
                )
            ):
                raise ValueError("Presentation pages and image sources must match")
            if not archive.read(image).startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Presentation page is not a PNG")
            images.add(image)
        ordinary_files = {entry.filename for entry in entries if not entry.is_dir()}
        if ordinary_files != images | {"document.json"}:
            raise ValueError("Presentation archive contains unreferenced files")
        return value


def page_image(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name)
