"""Bounded public literature discovery and immutable text evidence for reviewers."""

from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

import httpx
from pypdf import PdfReader


PUBLIC_HOSTS = {
    "arxiv.org",
    "export.arxiv.org",
    "api.crossref.org",
    "doi.org",
    "proceedings.mlr.press",
    "aclanthology.org",
    "openreview.net",
    "api.openreview.net",
    "papers.nips.cc",
    "proceedings.neurips.cc",
    "raw.githubusercontent.com",
    "huggingface.co",
    "docs.pytorch.org",
    "pytorch.org",
    "docs.nvidia.com",
}
MAX_BYTES = 20_000_000
MAX_TEXT_BYTES = 4_000_000
_ARXIV_LOCK = threading.Lock()
_ARXIV_LAST = 0.0


def offline_mode() -> bool:
    return os.environ.get("OFFLINE_MODE", "0").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def public_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or parsed.hostname not in PUBLIC_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
    ):
        raise ValueError("Use an HTTPS URL on an approved public scholarly source")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, parsed.query, ""))


def primary_url(value: str) -> str:
    """Resolve an arXiv discovery link to its version-matched paper, not its abstract."""
    value = public_url(value)
    parsed = urlsplit(value)
    if parsed.hostname in {"arxiv.org", "export.arxiv.org"}:
        match = re.fullmatch(
            r"/abs/((?:\d{4}\.\d{4,5}|[A-Za-z][A-Za-z.-]*/\d{7})(?:v[1-9]\d*)?)",
            parsed.path,
        )
        if match:
            return "https://arxiv.org/pdf/" + match[1]
    return value


class PageText(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url, self.parts, self.links, self.hidden = url, [], set(), 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                try:
                    self.links.add(public_url(urljoin(self.url, href)))
                except ValueError:
                    pass

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


class Publications:
    """Per-role public sources; never attaches provider credentials to requests."""

    def __init__(self, folder=None, *, previous=(), transport=None):
        self.folder = Path(folder) if folder else None
        self.transport = transport
        self.deadline = None
        self.audit = None
        self.cancelled = None
        self.documents = {}
        self.searches = {}
        paths = list(previous)
        if self.folder and self.folder.exists():
            paths.extend(self.folder.glob("*.json"))
        for path in paths:
            record = json.loads(Path(path).read_text())
            self.documents[record["target"]] = record

    def request(self, url, maximum=MAX_BYTES):
        url = public_url(url)
        if offline_mode():
            raise ValueError(
                "Offline mode enabled (OFFLINE_MODE=1): outbound public literature requests are disabled"
            )
        deadline = min(self.deadline or float("inf"), time.monotonic() + 20)
        with httpx.Client(
            transport=self.transport,
            follow_redirects=False,
            headers={
                "User-Agent": "ReviewSphere/1 (https://github.com/Task-Web/OSWorld-web)"
            },
        ) as client:
            for _ in range(4):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("Public-source request deadline expired")
                try:
                    with client.stream("GET", url, timeout=remaining) as response:
                        if response.is_redirect:
                            url = public_url(
                                urljoin(url, response.headers.get("location", ""))
                            )
                            continue
                        if response.status_code != 200:
                            raise ValueError(
                                "Public source returned HTTP "
                                + str(response.status_code)
                            )
                        chunks, count = [], 0
                        for chunk in response.iter_bytes():
                            count += len(chunk)
                            if count > maximum or time.monotonic() > deadline:
                                raise ValueError(
                                    "Public source exceeds the read size or time limit"
                                )
                            chunks.append(chunk)
                        return (
                            url,
                            b"".join(chunks),
                            response.headers.get("content-type", ""),
                        )
                except httpx.HTTPError as error:
                    raise ValueError(
                        "Public source unavailable: " + type(error).__name__
                    ) from None
        raise ValueError("Public source has too many redirects")

    def search(self, query: str, source: str = "arxiv") -> dict:
        if (
            not isinstance(query, str)
            or not 1 <= len(query.encode()) <= 300
            or "://" in query
            or "@" in query
        ):
            raise ValueError(
                "Literature query must contain 1-300 bytes of public topic terms or a published title"
            )
        if source not in {"arxiv", "crossref"}:
            raise ValueError("Literature search source must be arxiv or crossref")
        key = (source, query)
        if key in self.searches:
            return self.searches[key]
        if offline_mode():
            result = {
                "source": source,
                "query": query,
                "works": [],
                "offline_mode": True,
                "notice": "Offline mode enabled (OFFLINE_MODE=1): outbound literature discovery is disabled; returning deterministic empty results.",
            }
            self.searches[key] = result
            return result
        if source == "arxiv":
            global _ARXIV_LAST
            with _ARXIV_LOCK:
                delay = max(0.0, _ARXIV_LAST + 3 - time.monotonic())
                if self.deadline and time.monotonic() + delay >= self.deadline:
                    raise ValueError(
                        "No review time remains for a public literature lookup"
                    )
                if delay:
                    time.sleep(delay)
                _ARXIV_LAST = time.monotonic()
                _, raw, _ = self.request(
                    "https://export.arxiv.org/api/query?"
                    + urlencode(
                        {"search_query": "all:" + query, "start": 0, "max_results": 5}
                    ),
                    maximum=1_000_000,
                )
            try:
                feed = ET.fromstring(raw)
            except ET.ParseError:
                raise ValueError(
                    "Public literature index returned unreadable XML"
                ) from None
            ns = {"a": "http://www.w3.org/2005/Atom"}
            works = [
                {
                    "title": " ".join(e.findtext("a:title", "", ns).split()),
                    "url": e.findtext("a:id", "", ns).replace("http://", "https://", 1),
                    "abstract": " ".join(e.findtext("a:summary", "", ns).split()),
                }
                for e in feed.findall("a:entry", ns)
            ]
        else:
            _, raw, _ = self.request(
                "https://api.crossref.org/works?"
                + urlencode({"query.bibliographic": query, "rows": 5}),
                maximum=1_000_000,
            )
            works = [
                {
                    "title": " ".join(item.get("title", [])),
                    "doi": item.get("DOI"),
                    "url": item.get("URL"),
                    "links": [link.get("URL") for link in item.get("link", [])],
                }
                for item in json.loads(raw)["message"]["items"]
            ]
        result = {
            "source": source,
            "query": query,
            "works": works,
            "notice": "Discovery metadata/abstracts only. Fetch the relevant primary text before claiming it establishes or anticipates a scientific result. Do not submit unpublished text or private links as search queries.",
        }
        self.searches[key] = result
        return result

    def fetch(self, url: str) -> dict:
        requested_url, url = public_url(url), primary_url(url)
        existing = next((r for r in self.documents.values() if r["url"] == url), None)
        if existing:
            return existing
        final_url, raw, kind = self.request(url)
        links, pages = [], None
        if raw.startswith(b"%PDF-"):
            try:
                reader = PdfReader(io.BytesIO(raw))
                if reader.is_encrypted or not 1 <= len(reader.pages) <= 200:
                    raise ValueError(
                        "Public paper must be unencrypted and at most 200 pages"
                    )
                parts, size = [], 0
                for number, page in enumerate(reader.pages, 1):
                    text = f"\n[Page {number}]\n" + (page.extract_text() or "")
                    size += len(text.encode())
                    if size > MAX_TEXT_BYTES:
                        raise ValueError("Public paper text exceeds the read limit")
                    parts.append(text)
                text, pages, kind = "".join(parts), len(reader.pages), "pdf_text"
            except Exception as error:
                raise ValueError(
                    "Public PDF could not be read: " + type(error).__name__
                ) from None
        elif "html" in kind or raw.lstrip().startswith((b"<!DOCTYPE", b"<html")):
            parser = PageText(final_url)
            parser.feed(raw.decode("utf-8", errors="replace"))
            text, links, kind = (
                "\n".join(parser.parts),
                sorted(parser.links)[:100],
                "web_page_text",
            )
        elif kind.startswith("text/plain"):
            text, kind = raw.decode("utf-8", errors="replace"), "plain_text"
        else:
            raise ValueError(
                "Public source must be a readable PDF, HTML or text document"
            )
        encoded = text.encode("utf-8")
        if not text.strip() or len(encoded) > MAX_TEXT_BYTES:
            raise ValueError("Public-source text is empty or exceeds the read limit")
        text_digest = sha256(encoded).hexdigest()
        if self.cancelled and self.cancelled():
            raise ValueError("Workspace was sealed during public-source inspection")
        record = {
            "target": "public/" + text_digest,
            "url": final_url,
            "requested_url": requested_url,
            "retrieved_utc": datetime.now(timezone.utc).isoformat(),
            "sha256": sha256(raw).hexdigest(),
            "text_sha256": text_digest,
            "format": kind,
            "content_scope": (
                "document_text" if kind == "pdf_text" else "unclassified_web_text"
            ),
            "pages": pages,
            "links": links,
            "text": text,
        }
        self.documents[record["target"]] = record
        if self.folder:
            self.folder.mkdir(parents=True, exist_ok=True)
            destination = self.folder / (text_digest + ".json")
            temporary = destination.with_suffix(".tmp")
            temporary.write_text(json.dumps(record, ensure_ascii=False))
            temporary.replace(destination)
        if self.audit:
            self.audit(
                {
                    "status": "public_source_fetched",
                    **{k: v for k, v in record.items() if k != "text"},
                }
            )
        return record
