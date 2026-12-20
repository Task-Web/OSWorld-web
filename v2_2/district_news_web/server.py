"""Standalone HTTP entrypoint for District News."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import make_server


def load_feed(feed_file: Path | None) -> list[dict[str, str]]:
    if not feed_file or not feed_file.is_file():
        return []
    data = json.loads(feed_file.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    return [
        {
            "title": str(item.get("title", "")),
            "date": str(item.get("date", "")),
            "body": str(item.get("body", "")),
        }
        for item in data
        if isinstance(item, dict)
    ]


def make_standalone_server(
    host: str = "0.0.0.0",
    port: int = 8000,
    feed_file: Path | str | None = None,
):
    resolved = Path(feed_file) if feed_file else None
    return make_server(lambda: load_feed(resolved), host=host, port=port)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--host",
        "--bind",
        dest="host",
        default=os.getenv("HOST", os.getenv("BIND", "0.0.0.0")),
    )
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--feed-file", default=os.getenv("DISTRICT_NEWS_FEED_FILE"))
    args = parser.parse_args()
    make_standalone_server(
        host=args.host, port=args.port, feed_file=args.feed_file
    ).serve_forever()


if __name__ == "__main__":
    main()
