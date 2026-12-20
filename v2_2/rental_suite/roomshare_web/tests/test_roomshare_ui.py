"""Offline static asset, accessibility and authentic-photo contract tests for Roomshare."""

from pathlib import Path
import re
from fastapi.testclient import TestClient
from sqlalchemy import insert

import rental_web_core.db as db
from roomshare_web.launch import create_app


WEB_DIR = Path(__file__).resolve().parents[1] / "web"


def test_roomshare_neutral_fallback_and_authentic_ad_photos_api(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "roomshare_photos.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RENTAL_RUN", "photo-test")
    db.configure_engine(url)
    db.migrate()
    with db.engine.begin() as conn:
        conn.execute(
            insert(db.runs).values(
                id="photo-test",
                revision=0,
                clock="2026-11-23T08:00:00+11:00",
                frozen=0,
            )
        )
    with db.transaction("photo-test", mutable=True) as s:
        s.put(
            "person",
            {"name": "Harbor Letting", "email": "letting@example.test", "roles": ["Agent"]},
            id="letting",
        )
        for idx in (1, 2):
            s.put(
                "ad",
                {
                    "site": "rooms",
                    "unit": f"U-{idx}",
                    "title": "Modern studio near Burwood Station",
                    "address_text": f"{idx} Burwood Road, Burwood NSW",
                    "body": "Typical apartment layout shown in photos.",
                    "rent_week": 420,
                    "posted_at": "2026-11-20T09:00:00+11:00",
                    "contact": "letting",
                    "photos": [
                        "/static/photos/building-typical.jpg",
                        "/static/photos/courtyard.jpg",
                    ],
                },
                id=f"AD-{idx}",
            )

    client = TestClient(create_app())
    fallback = client.get("/static/neutral-plan.svg")
    assert fallback.status_code == 200
    assert b"<svg" in fallback.content

    state = client.get("/api/state").json()
    assert len(state["ads"]) == 2
    for ad in state["ads"]:
        assert ad["photos"] == [
            "/static/photos/building-typical.jpg",
            "/static/photos/courtyard.jpg",
        ]


def test_roomshare_preserves_authentic_photos_order_and_gallery_contract():
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    # Zero external http(s) URLs in frontend assets (100% offline compliance)
    for label, content in [("index.html", html), ("style.css", css), ("app.js", js)]:
        assert not re.search(r"https?://", content), f"External URL found in {label}"

    # Filter button accessibility: exact 'Filters' accessible name without hidden h2 collision
    assert 'id="filter-button" aria-label="Filters"' in html
    assert "<h2>Filters</h2>" not in html
    assert 'aria-label="Min rent range"' in html
    assert 'aria-label="Max rent range"' in html

    # Preserve existing rental_web_core availability contract
    assert (
        "(!filters.available||!a.available_from||a.available_from<=filters.available)"
        in js
    )

    # Authentic ad.photos must NEVER be replaced or prepended with generic cover images
    assert not (WEB_DIR / "covers").exists()
    assert "pickUniqueCover" not in js
    assert "LOCAL_COVERS" not in js
    assert "canonicalCovers" not in js
    assert "activeCovers" not in js
    assert "/static/roomshare/covers/" not in js
    assert "const FALLBACK_PHOTO='/static/neutral-plan.svg';" in js
    assert "function primaryPhoto(a){\n const raw=adPhotos(a);\n return raw.length?raw[0]:FALLBACK_PHOTO;\n}" in js
    assert "function galleryPhotos(a){\n const raw=adPhotos(a);\n return raw.length?raw:[FALLBACK_PHOTO];\n}" in js

    # Original list sort order preserved without equal-key title staggering
    assert "sorted.splice(" not in js

    # Gallery buttons retain exact accessible names 'Previous' and 'Next', plus keyboard & contain
    assert 'aria-label="Previous"' in js
    assert 'aria-label="Next"' in js
    assert 'aria-label="Previous photo"' not in js
    assert 'aria-label="Next photo"' not in js
    assert "ArrowRight" in js and "ArrowLeft" in js
    assert ".gallery img{width:100%;height:100%;object-fit:contain;display:block}" in css


def test_roomshare_header_search_uses_flexible_width_without_overflow():
    css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
    # Ensure #search shrinks cleanly on intermediate viewports (e.g. 801px-960px)
    # so top-right a.login-icon never overflows horizontally off-screen.
    assert "#search{flex:1 1 auto;min-width:0;max-width:520px;width:auto;" in css
    assert "#search{width:450px}" not in css
    assert "#search{width:520px;" not in css
    assert ".tools{display:flex;gap:14px;align-items:center;flex:1 1 auto;min-width:0;" in css


def test_roomshare_web_total_asset_size_stays_compact():
    total = sum(p.stat().st_size for p in WEB_DIR.rglob("*") if p.is_file())
    # Must stay well below task_2_020 website_source.py 10 MB suite transfer limit
    assert total < 2_500_000, f"roomshare_web/web too large: {total} bytes"
