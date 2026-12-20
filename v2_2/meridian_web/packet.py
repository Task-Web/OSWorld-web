"""Frozen, fail-closed market/news packets. No network in the runtime."""

import copy
import hashlib
import json
import math
from datetime import datetime, timezone


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("An explicit UTC timestamp is required")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timezone required")
    return int(dt.timestamp())


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def validate(data):
    if data.get("schema") != "news-desk-packet-1":
        raise ValueError("Unsupported packet")
    syms = data["symbols"]
    if len(syms) != 8 or len(set(syms)) != 8 or set(data["bars"]) != set(syms):
        raise ValueError("Eight distinct aligned equity instruments required")
    if set(data["sectors"]) != set(syms):
        raise ValueError("Sector assignments required")
    start = timestamp(data["start"])
    for rows in data["bars"].values():
        # Observe the actual 09:30 bar before starting at 09:31. Never invent a
        # premarket quote; the remaining 389 minutes form the trading session.
        if len(rows) != 390:
            raise ValueError("390 regular-session bars, including one warmup, required")
        for i, row in enumerate(rows):
            if len(row) != 6 or any(type(v) is not int for v in row):
                raise ValueError(
                    "Integer timestamp, cent OHLC and share volume required"
                )
            ts, op, hi, lo, cl, vol = row
            if (
                ts != start + (i - 1) * 60
                or not 0 < lo <= min(op, cl) <= max(op, cl) <= hi
                or vol < 0
            ):
                raise ValueError("Missing, invalid or misaligned minute bar")
    ids = set()
    for n in data["news"]:
        if n["id"] in ids or not set(n["symbols"]) <= set(syms):
            raise ValueError("Duplicate news revision or unrelated asset")
        ids.add(n["id"])
        published, visible = timestamp(n["published_at"]), timestamp(n["available_at"])
        if (
            visible < published
            or not n["title"]
            or not n["text"]
            or not n["url"].startswith("https://")
        ):
            raise ValueError("Invalid news content or availability")
        if n["time_basis"] not in (
            "provider_visible_at",
            "verified_archive",
            "provider_as_of_snapshot",
        ):
            raise ValueError(
                "Publication time alone does not establish historical availability"
            )
        if not n.get("license") or not n.get("raw_sha256"):
            raise ValueError("Source/license provenance missing")
    if not data.get("provenance"):
        raise ValueError("Market provenance required")
    return copy.deepcopy(data)


def visible_news(data, minute):
    now = timestamp(data["start"]) + minute * 60
    # Whitelist content: tone, returns, future clusters and scoring labels never
    # cross the host/desktop boundary. Each revision is independently gated.
    keys = (
        "id",
        "symbols",
        "published_at",
        "available_at",
        "title",
        "text",
        "url",
        "content_kind",
    )
    return [
        {k: copy.deepcopy(n[k]) for k in keys}
        for n in data["news"]
        if timestamp(n["available_at"]) <= now
    ]


def readiness(data):
    validate(data)
    news = visible_news(data, 389)
    intraday = [
        n for n in news if timestamp(n["available_at"]) > timestamp(data["start"])
    ]
    reasons = []
    if data.get("fixture"):
        reasons.append("Synthetic fixture is for mechanics tests only")
    if len(news) < 16 or len(intraday) < 4:
        reasons.append("Insufficient verified pre-session/intraday research material")
    if not data.get("provenance", {}).get("redistribution_reviewed", False):
        reasons.append("Redistribution terms require review")
    provenance = data.get("provenance", {})
    summaries_accepted = (
        provenance.get("news_usage") == "provider_as_of_historical_summaries"
        and all(
            n["time_basis"] == "provider_as_of_snapshot"
            and n.get("content_kind")
            == "Provider-generated summary; original article not supplied"
            for n in data["news"]
        )
    )
    if not provenance.get("article_versions_verified", False) and not summaries_accepted:
        reasons.append(
            "News requires an accepted provider-summary scope or verified article versions"
        )
    return dict(
        data_ready=not reasons,
        reasons=reasons,
        visible_articles=len(news),
        intraday_articles=len(intraday),
    )
