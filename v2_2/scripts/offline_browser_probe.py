#!/usr/bin/env python3
"""Run inside Playwright Chromium (or locally) to verify offline rendering and realism."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
DEFAULT_VIEWPORT = {"width": 1280, "height": 800}
REALISM_DEFAULT_VIEWPORT = {"width": 1440, "height": 900}
HORIZONTAL_OVERFLOW_TOLERANCE_PX = 4
EXTREME_HEIGHT_PX = 6000
MAX_FLAG_SAMPLES = 20
MAX_SNIPPET_LEN = 120
MAX_SAME_ORIGIN_LINKS = 50

VIEWPORT_RE = re.compile(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$")
SLUG_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]+")

# Shared regex specifications valid in both Python `re` and JavaScript `RegExp`.
RED_FLAG_PATTERN_SPECS: dict[str, list[tuple[str, str]]] = {
    "raw_json_leaks": [
        (r"\[object\s+Object\]", ""),
        (r"\bundefined\b", ""),
        (r"\bNaN\b", ""),
        (
            r'\{\s*"[^"\n]{1,40}"\s*:\s*(?:"[^"\n]*"|-?\d+(?:\.\d+)?|true|false|null|\{|\[)[^\n]{0,80}',
            "",
        ),
        (r'\[\s*"[^"\n]{1,40}"\s*,\s*"[^"\n]{1,40}"[^\n]{0,60}', ""),
    ],
    "iso_timestamps": [
        (r"\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?\b", ""),
        (
            r"\b\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}"
            r"(?:\.\d{3,6}(?:[+-]\d{2}:?\d{2}|Z)?|[+-]\d{2}:?\d{2})\b",
            "",
        ),
    ],
    "realism_leaks": [
        (r"\bfictional\b", "i"),
        (
            r"\bsimulated\s+(?:payments?|bookings?|environment|data|transactions?|orders?|checkout|mode)\b",
            "i",
        ),
        (
            r"\blocal\s+(?:preview|prototype|interactive\s+mock|mock(?:\s+(?:site|app|portal|server|environment))?)\b",
            "i",
        ),
        (r"\b(?:local\s+)?(?:training|evaluation)\s+environment\b", "i"),
        (r"\bexport\s+for\s+grading\b", "i"),
        (r"\bdesktop/submission\b", "i"),
        (r"\btask_[123]_\d{3}\b", "i"),
        (r"\blorem\s+ipsum\b", "i"),
        (r"\b(?:TODO|FIXME)\s*:", ""),
        (r"\bfor\s+(?:evaluation|grading|benchmark)\s+only\b", "i"),
        (r"\bnot\s+a\s+real\s+(?:bank|site|website|store|payment|booking|transaction)\b", "i"),
        (r"\b(?:mock\s+(?:website|site|portal|environment)|placeholder\s+(?:data|text|image|photo))\b", "i"),
    ],
    "exposed_internal_urls": [
        (
            r"(?:https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0|"
            r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
            r"192\.168\.\d{1,3}\.\d{1,3}|"
            r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?::\d+)?|"
            r"\b(?:localhost|127\.0\.0\.1|0\.0\.0\.0):\d+)"
            r"(?:/[^\s\"'<>)]*)?",
            "i",
        ),
    ],
}

_COMPILED_RED_FLAG_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    category: [
        re.compile(pattern, re.IGNORECASE if "i" in flags else 0)
        for pattern, flags in specs
    ]
    for category, specs in RED_FLAG_PATTERN_SPECS.items()
}

BASE_DOM_AUDIT_JS = """() => {
  const imgs = Array.from(document.querySelectorAll('img'));
  const brokenImgs = imgs
    .filter(i => !i.complete || i.naturalWidth === 0)
    .map(i => i.getAttribute('src') || i.src || '(no-src)');
  return {
    title: document.title,
    textLen: (document.body && document.body.innerText || '').trim().length,
    imgCount: imgs.length,
    brokenImgs,
  };
}"""


def _build_realism_dom_audit_js() -> str:
    specs_json = json.dumps(RED_FLAG_PATTERN_SPECS)
    return f"""() => {{
  const PATTERN_SPECS = {specs_json};
  const MAX_SAMPLES = {MAX_FLAG_SAMPLES};
  const MAX_SNIPPET_LEN = {MAX_SNIPPET_LEN};
  const MAX_LINKS = {MAX_SAME_ORIGIN_LINKS};
  const OVERFLOW_TOL = {HORIZONTAL_OVERFLOW_TOLERANCE_PX};
  const EXTREME_HEIGHT_PX = {EXTREME_HEIGHT_PX};

  const text = (document.body && document.body.innerText) ? document.body.innerText : '';

  const scanCategory = (category) => {{
    const seen = new Set();
    const out = [];
    for (const [pattern, flags] of PATTERN_SPECS[category]) {{
      const re = new RegExp(pattern, flags.includes('g') ? flags : flags + 'g');
      let match;
      while ((match = re.exec(text)) !== null) {{
        let val = (match[0] || '').trim();
        if (category === 'exposed_internal_urls') {{
          val = val.replace(/[.,;:!?]+$/, '');
        }}
        if (val.length > MAX_SNIPPET_LEN) {{
          val = val.slice(0, MAX_SNIPPET_LEN);
        }}
        if (val && !seen.has(val)) {{
          seen.add(val);
          out.push(val);
          if (out.length >= MAX_SAMPLES) return out;
        }}
        if (match.index === re.lastIndex) re.lastIndex += 1;
      }}
    }}
    return out;
  }};

  const docEl = document.documentElement;
  const body = document.body;
  const clientWidth = Math.round((docEl && docEl.clientWidth) || window.innerWidth || 0);
  const scrollWidth = Math.round(Math.max(
    docEl ? (docEl.scrollWidth || 0) : 0,
    body ? (body.scrollWidth || 0) : 0,
  ));
  const scrollHeight = Math.round(Math.max(
    docEl ? (docEl.scrollHeight || 0) : 0,
    body ? (body.scrollHeight || 0) : 0,
  ));

  const origin = window.location.origin;
  const seenLinks = new Set();
  const sameOriginLinks = [];
  for (const anchor of Array.from(document.querySelectorAll('a[href]'))) {{
    const rawHref = (anchor.getAttribute('href') || '').trim();
    if (!rawHref || rawHref.startsWith('#') || /^(?:javascript|mailto|tel):/i.test(rawHref)) {{
      continue;
    }}
    try {{
      const resolved = new URL(rawHref, window.location.href);
      if (resolved.origin !== origin) continue;
      if (resolved.pathname.startsWith('/_osworld/')) continue;
      const normalized = resolved.origin + resolved.pathname + resolved.search;
      if (!seenLinks.has(normalized)) {{
        seenLinks.add(normalized);
        sameOriginLinks.push(normalized);
        if (sameOriginLinks.length >= MAX_LINKS) break;
      }}
    }} catch (_) {{
      // ignore malformed hrefs
    }}
  }}

  return {{
    raw_json_leaks: scanCategory('raw_json_leaks'),
    iso_timestamps: scanCategory('iso_timestamps'),
    realism_leaks: scanCategory('realism_leaks'),
    exposed_internal_urls: scanCategory('exposed_internal_urls'),
    horizontal_overflow: scrollWidth > clientWidth + OVERFLOW_TOL,
    scroll_width: scrollWidth,
    client_width: clientWidth,
    scroll_height: scrollHeight,
    extreme_height: scrollHeight > EXTREME_HEIGHT_PX,
    same_origin_links: sameOriginLinks,
  }};
}}"""


REALISM_DOM_AUDIT_JS = _build_realism_dom_audit_js()


def is_allowed(url: str) -> bool:
    if url.startswith(("data:", "blob:", "about:")):
        return True
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and parsed.hostname in ALLOWED_HOSTS


def parse_viewport(raw: str) -> dict[str, int]:
    match = VIEWPORT_RE.match(raw)
    if not match:
        raise ValueError(f"Invalid --viewport '{raw}': expected WxH (e.g. 1440x900)")
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid --viewport '{raw}': width and height must be positive")
    return {"width": width, "height": height}


def resolve_viewport(viewport_arg: str | None, *, realism: bool = False) -> dict[str, int]:
    if viewport_arg is not None:
        return parse_viewport(viewport_arg)
    return dict(REALISM_DEFAULT_VIEWPORT if realism else DEFAULT_VIEWPORT)


def screenshot_filename(index: int, url: str) -> str:
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    if parsed.query:
        parts.append(parsed.query)
    raw_slug = "_".join(parts)
    slug = SLUG_UNSAFE_RE.sub("_", raw_slug).strip("_")[:60]
    if not slug:
        slug = "root"
    return f"{index:02d}_{slug}.png"


def scan_visible_text_red_flags(text: str) -> dict[str, list[str]]:
    """Pure-Python mirror of REALISM_DOM_AUDIT_JS text red-flag scanning."""
    out: dict[str, list[str]] = {}
    for category, patterns in _COMPILED_RED_FLAG_PATTERNS.items():
        seen: set[str] = set()
        matches: list[str] = []
        for regex in patterns:
            for m in regex.finditer(text):
                val = m.group(0).strip()
                if category == "exposed_internal_urls":
                    val = val.rstrip(".,;:!?")
                if len(val) > MAX_SNIPPET_LEN:
                    val = val[:MAX_SNIPPET_LEN]
                if val and val not in seen:
                    seen.add(val)
                    matches.append(val)
                    if len(matches) >= MAX_FLAG_SAMPLES:
                        break
            if len(matches) >= MAX_FLAG_SAMPLES:
                break
        out[category] = matches
    return out


def has_realism_red_flags(result: dict[str, Any]) -> bool:
    realism = result.get("realism")
    if not isinstance(realism, dict):
        return False
    return bool(
        realism.get("raw_json_leaks")
        or realism.get("iso_timestamps")
        or realism.get("realism_leaks")
        or realism.get("exposed_internal_urls")
        or realism.get("horizontal_overflow")
        or realism.get("extreme_height")
    )


def evaluate_results_ok(results: list[dict[str, Any]], *, fail_on_realism: bool = False) -> bool:
    for r in results:
        if (
            r["status"] is None
            or r["status"] >= 400
            or r["external_requests"]
            or r["failed_requests"]
            or r["http_errors"]
            or r["dom"]["brokenImgs"]
            or r["dom"]["textLen"] == 0
        ):
            return False
        if fail_on_realism and has_realism_red_flags(r):
            return False
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="offline_browser_probe.py",
        description=(
            "Probe one or more local URLs in headless Chromium to check offline asset isolation, "
            "optional PNG screenshot capture, and advisory realism/leak DOM red flags."
        ),
    )
    parser.add_argument(
        "urls",
        nargs="+",
        metavar="URL",
        help="One or more local URLs to probe (e.g. http://127.0.0.1:8000/).",
    )
    parser.add_argument(
        "--viewport",
        default=None,
        metavar="WxH",
        help="Viewport dimensions (default: 1280x800, or 1440x900 when --realism is set).",
    )
    parser.add_argument(
        "--screenshots-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="Directory where deterministic per-URL PNG screenshots (01_root.png, ...) are saved.",
    )
    parser.add_argument(
        "--full-page",
        action="store_true",
        help="Capture full scrollable page screenshots instead of viewport-only PNGs.",
    )
    parser.add_argument(
        "--realism",
        action="store_true",
        help="Run the advisory DOM realism/leak/layout audit and default viewport to 1440x900.",
    )
    parser.add_argument(
        "--fail-on-realism",
        action="store_true",
        help="Enable --realism and exit with code 1 when any realism red flag is detected.",
    )
    return parser


def run_probe(
    urls: list[str],
    *,
    viewport: dict[str, int] | None = None,
    screenshots_dir: Path | str | None = None,
    realism: bool = False,
    full_page: bool = False,
    timeout_ms: int = 30000,
    settle_ms: int = 500,
    sync_playwright_factory: Callable[[], Any] | None = None,
) -> list[dict[str, Any]]:
    if sync_playwright_factory is None:
        from playwright.sync_api import sync_playwright

        sync_playwright_factory = sync_playwright

    effective_viewport = dict(
        viewport if viewport is not None else (REALISM_DEFAULT_VIEWPORT if realism else DEFAULT_VIEWPORT)
    )
    shot_dir: Path | None = None
    if screenshots_dir is not None:
        shot_dir = Path(screenshots_dir)
        shot_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    with sync_playwright_factory() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport=effective_viewport)
        for idx, url in enumerate(urls, 1):
            page = context.new_page()
            external_reqs: list[str] = []
            failed_reqs: list[dict[str, str]] = []
            http_errors: list[dict[str, Any]] = []
            all_reqs = 0

            def on_request(req: Any) -> None:
                nonlocal all_reqs
                all_reqs += 1
                if not is_allowed(req.url):
                    external_reqs.append(req.url)

            def on_request_failed(req: Any) -> None:
                failure = str(req.failure or "failed")
                # Ignore benign same-origin prefetch/reload aborts; still fail on external or network errors
                if is_allowed(req.url) and failure == "net::ERR_ABORTED":
                    return
                failed_reqs.append({"url": req.url, "failure": failure})

            def on_response(resp: Any) -> None:
                if resp.status >= 400:
                    http_errors.append({"url": resp.url, "status": resp.status})

            page.on("request", on_request)
            page.on("requestfailed", on_request_failed)
            page.on("response", on_response)

            resp = page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            page.wait_for_timeout(settle_ms)

            dom = page.evaluate(BASE_DOM_AUDIT_JS)
            entry: dict[str, Any] = {
                "url": url,
                "status": resp.status if resp else None,
                "total_requests": all_reqs,
                "external_requests": external_reqs,
                "failed_requests": failed_reqs,
                "http_errors": http_errors,
                "dom": dom,
            }
            if realism:
                entry["realism"] = page.evaluate(REALISM_DOM_AUDIT_JS)
            if shot_dir is not None:
                shot_path = shot_dir / screenshot_filename(idx, url)
                page.screenshot(path=str(shot_path), full_page=full_page)
                entry["screenshot"] = str(shot_path)

            results.append(entry)
            page.close()
        browser.close()

    return results


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    realism = args.realism or args.fail_on_realism
    try:
        viewport = resolve_viewport(args.viewport, realism=realism)
    except ValueError as exc:
        parser.error(str(exc))

    results = run_probe(
        args.urls,
        viewport=viewport,
        screenshots_dir=args.screenshots_dir,
        realism=realism,
        full_page=args.full_page,
    )
    print(json.dumps(results, indent=2))
    return 0 if evaluate_results_ok(results, fail_on_realism=args.fail_on_realism) else 1


if __name__ == "__main__":
    raise SystemExit(main())
