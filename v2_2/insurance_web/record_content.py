"""Bounded extraction of actual supplemental-file contents for correspondence."""

from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys

MAX_TEXT = 120000
MAX_PAGES = 60


def read_upload(content: bytes, mime: str) -> dict:
    if mime == "text/plain":
        body = content.decode("utf-8")
        if len(body) <= MAX_TEXT:
            return dict(body=body, content_status="complete_utf8_text")
        return dict(body="", content_status="unavailable_text_exceeds_read_limit")
    if mime != "application/pdf":
        return dict(body="", content_status="visual_only_no_text_extraction")
    try:
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--pdf"],
            input=content,
            capture_output=True,
            timeout=15,
            check=False,
        )
        if result.returncode or len(result.stdout) > MAX_TEXT * 6 + 2000:
            return dict(body="", content_status="unavailable_pdf_extraction")
        return json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return dict(body="", content_status="unavailable_pdf_extraction")


def _pdf(content: bytes) -> dict:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content), strict=False)
    if reader.is_encrypted:
        return dict(body="", content_status="unavailable_encrypted_pdf")
    if len(reader.pages) > MAX_PAGES:
        return dict(body="", content_status="unavailable_pdf_page_limit")
    pages, count = [], 0
    empty_pages = []
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        count += len(text)
        if count > MAX_TEXT:
            return dict(body="", content_status="unavailable_pdf_text_limit")
        if not text.strip():
            empty_pages.append(number)
        pages.append(f"[Page {number}]\n{text}")
    if len(empty_pages) == len(reader.pages):
        return dict(body="", content_status="visual_only_pdf_no_extractable_text")
    status = "extracted_pdf_text"
    if empty_pages:
        status += "; no text on pages " + ", ".join(map(str, empty_pages))
    return dict(body="\n\n".join(pages), content_status=status)


if __name__ == "__main__":
    try:
        import resource

        if sys.platform != "darwin":
            resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2, 384 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        value = _pdf(sys.stdin.buffer.read(2 * 1024**2 + 1))
    except Exception:
        value = dict(body="", content_status="unavailable_pdf_extraction")
    print(json.dumps(value))
