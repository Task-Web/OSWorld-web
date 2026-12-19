import io
import time

import httpx
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
import pytest

from reviewsphere_web.artifacts import Evidence
from reviewsphere_web.literature import Publications, public_url
from reviewsphere_web.review_methodology import RevisionEvidence

URL = "https://proceedings.mlr.press/v202/leviathan23a/leviathan23a.pdf"


def source_pdf(text="A previously published method and its actual assumptions."):
    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            )
        }
    )
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 12 Tf 20 700 Td (" + text.encode() + b") Tj ET")
    page[NameObject("/Contents")] = writer._add_object(contents)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def publications(tmp_path, data=None):
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "GET"
        assert (
            "authorization" not in request.headers and "cookie" not in request.headers
        )
        return httpx.Response(
            200,
            content=data or source_pdf(),
            headers={"content-type": "application/pdf"},
        )

    return (
        Publications(tmp_path / "public", transport=httpx.MockTransport(handler)),
        requests,
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://arxiv.org/pdf/1234.5678",
        "https://127.0.0.1/x",
        "https://arxiv.org.evil.test/x",
        "https://token@arxiv.org/x",
        "https://arxiv.org:8443/x",
        "https://docs.google.com/presentation/private",
    ],
)
def test_public_reader_cannot_reach_private_or_credentialed_origins(url):
    with pytest.raises(ValueError, match="approved public"):
        public_url(url)


def test_full_public_pdf_is_paginated_persisted_and_shared_with_revision_inspection(
    tmp_path,
):
    library, requests = publications(tmp_path, source_pdf("Known result. " * 3000))
    material = Evidence(tmp_path, publications=library)
    first = material.tool("fetch_publication", {"url": URL})
    target = first["target"]
    assert len(first["text"]) == 24000 and first["next_offset"] == 24000
    assert first["source"]["pages"] == 1
    later = material.tool("read_evidence", {"target": target, "offset": 24000})
    assert later["text"] and later["next_offset"] is None
    material.tool("fetch_publication", {"url": URL})
    assert len(requests) == 1
    revision = RevisionEvidence(material, [])
    assert target in revision.listing()
    assert revision.tool("search_evidence", {"query": "Known result"})["matches"]
    loaded = Publications(library.folder)
    assert loaded.documents[target]["text"] == library.documents[target]["text"]


def test_public_redirect_is_checked_before_following_and_deadline_prevents_requests(
    tmp_path,
):
    requests = []

    def redirect(request):
        requests.append(request)
        return httpx.Response(
            302, headers={"location": "http://169.254.169.254/latest/meta-data/"}
        )

    library = Publications(transport=httpx.MockTransport(redirect))
    with pytest.raises(ValueError, match="approved public"):
        library.fetch(URL)
    assert len(requests) == 1
    library.deadline = time.monotonic() - 1
    with pytest.raises(ValueError, match="deadline"):
        library.fetch(URL)
    assert len(requests) == 1


def test_sealed_review_cannot_publish_a_late_public_source(tmp_path):
    library, _ = publications(tmp_path)
    library.cancelled = lambda: True
    with pytest.raises(ValueError, match="sealed"):
        library.fetch(URL)
    assert not library.documents and not library.folder.exists()


def test_search_metadata_is_not_full_source_evidence_and_identical_lookup_is_cached(
    tmp_path,
):
    raw = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Published result</title><id>http://arxiv.org/abs/2302.01318</id><summary>Abstract only.</summary></entry></feed>'
    calls = []

    def search(request):
        calls.append(request)
        return httpx.Response(200, content=raw)

    library = Publications(transport=httpx.MockTransport(search))
    a = library.search("speculative decoding")
    assert library.search("speculative decoding") == a and len(calls) == 1
    assert a["works"][0]["abstract"] == "Abstract only."
    assert a["works"][0]["url"].startswith("https://arxiv.org/")
    assert not library.documents
    with pytest.raises(ValueError, match="public topic"):
        library.search("https://private.example/slide")


@pytest.mark.parametrize("identifier", ["2402.01528v4", "cs/9901001"])
def test_arxiv_discovery_link_reads_primary_pdf_and_preserves_provenance(
    tmp_path, identifier
):
    requests = []
    requested = "https://arxiv.org/abs/" + identifier
    primary = "https://arxiv.org/pdf/" + identifier

    def handler(request):
        requests.append(request)
        assert str(request.url) == primary
        return httpx.Response(200, content=source_pdf("Full primary argument."))

    library = Publications(transport=httpx.MockTransport(handler))
    material = Evidence(tmp_path, publications=library)
    result = material.tool("fetch_publication", {"url": requested})
    assert "Full primary argument." in result["text"]
    assert result["source"]["requested_url"] == requested
    assert result["source"]["url"] == primary
    assert result["source"]["content_scope"] == "document_text"
    assert result["source"]["pages"] == 1
    assert material.tool("fetch_publication", {"url": primary}) == result
    assert len(requests) == 1


def test_doi_resolves_only_through_approved_public_origins():
    requests = []

    def handler(request):
        requests.append(request)
        assert "authorization" not in request.headers
        assert "cookie" not in request.headers
        if request.url.host == "doi.org":
            return httpx.Response(302, headers={"location": URL})
        return httpx.Response(200, content=source_pdf())

    library = Publications(transport=httpx.MockTransport(handler))
    record = library.fetch("https://doi.org/10.5555/example")
    assert record["url"] == URL and record["pages"] == 1
    assert len(requests) == 2
    blocked = Publications(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                302, headers={"location": "https://private.example/unpublished"}
            )
        )
    )
    with pytest.raises(ValueError, match="approved public"):
        blocked.fetch("https://doi.org/10.5555/blocked")


def test_landing_page_is_explicitly_unclassified_and_pdf_outage_is_not_hidden(tmp_path):
    library = Publications(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                text='<html>Abstract only<a href="paper.pdf">PDF</a></html>',
                headers={"content-type": "text/html"},
            )
        )
    )
    result = Evidence(tmp_path, publications=library).tool(
        "fetch_publication", {"url": "https://proceedings.mlr.press/v202/paper.html"}
    )
    assert result["source"]["content_scope"] == "unclassified_web_text"
    assert result["source"]["pages"] is None
    assert "only metadata/abstract" in result["notice"]
    unavailable = Publications(
        transport=httpx.MockTransport(lambda request: httpx.Response(503))
    )
    with pytest.raises(ValueError, match="HTTP 503"):
        unavailable.fetch("https://arxiv.org/abs/2402.01528")
    assert not unavailable.documents


def test_offline_mode_skips_outbound_http_and_preserves_local_cache(
    tmp_path, monkeypatch
):
    calls = []

    def fail_if_called(request):
        calls.append(request)
        raise AssertionError("Outbound HTTP must not be called in OFFLINE_MODE=1")

    # Seed one cached document while online, then enable OFFLINE_MODE=1.
    seeded, _ = publications(tmp_path)
    cached = seeded.fetch(URL)
    assert cached["url"] == URL

    monkeypatch.setenv("OFFLINE_MODE", "1")
    offline = Publications(
        seeded.folder, transport=httpx.MockTransport(fail_if_called)
    )
    for source in ("arxiv", "crossref"):
        res = offline.search("speculative decoding", source=source)
        assert res["works"] == []
        assert res["offline_mode"] is True
        assert res["source"] == source
        assert res["query"] == "speculative decoding"

    # Cached document still resolves locally with zero outbound calls.
    assert offline.fetch(URL) == cached

    # Uncached fetch fails deterministically without calling transport.
    with pytest.raises(ValueError, match="OFFLINE_MODE=1"):
        offline.fetch("https://arxiv.org/abs/2402.01528")
    assert calls == []


def test_osworld_healthz_endpoint(tmp_path):
    from fastapi.testclient import TestClient
    from reviewsphere_web.app import create_app
    from reviewsphere_web.config import Settings

    settings = Settings(tmp_path, "fixture-operator", "http://127.0.0.1:8000")
    with TestClient(create_app(settings)) as client:
        res = client.get("/_osworld/healthz")
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["status"] == "ok"
        assert body["service"] == "reviewsphere"
