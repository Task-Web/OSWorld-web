"""Synthetic mechanics fixture; no benchmark market or news data."""

import pytest
from meridian_web.packet import timestamp


@pytest.fixture
def packet():
    symbols = ["NVDA", "AMD", "MSFT", "AAPL", "AMZN", "TSLA", "JPM", "XOM"]
    start = timestamp("2026-10-16T13:31:00Z")
    return dict(
        schema="news-desk-packet-1",
        fixture=True,
        start="2026-10-16T13:31:00Z",
        symbols=symbols,
        sectors={s: str(i // 2) for i, s in enumerate(symbols)},
        bars={
            s: [
                [start + (j - 1) * 60, 10000, 10000, 10000, 10000, 100000]
                for j in range(390)
            ]
            for s in symbols
        },
        news=[
            dict(
                id="before",
                symbols=["NVDA"],
                published_at="2026-10-16T13:00:00Z",
                available_at="2026-10-16T13:01:00Z",
                title="Fixture only",
                text="Mechanical test, not real news",
                url="https://example.org/fixture",
                content_kind="test fixture",
                time_basis="provider_as_of_snapshot",
                license="test",
                raw_sha256="a" * 64,
            ),
            dict(
                id="after",
                symbols=["AMD"],
                published_at="2026-10-16T13:35:00Z",
                available_at="2026-10-16T13:36:00Z",
                title="Future fixture",
                text="Never reveal early",
                url="https://example.org/later",
                content_kind="test fixture",
                time_basis="provider_as_of_snapshot",
                license="test",
                raw_sha256="b" * 64,
            ),
        ],
        provenance=dict(redistribution_reviewed=False, article_versions_verified=False),
    )
