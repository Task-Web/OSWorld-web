#!/usr/bin/env python3
"""Offline unit tests for scripts/offline_browser_probe.py (stdlib only, no Playwright required)."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offline_browser_probe as probe


class FakeRequest:
    def __init__(self, url: str, failure: str | None = None) -> None:
        self.url = url
        self.failure = failure


class FakeResponse:
    def __init__(self, url: str, status: int = 200) -> None:
        self.url = url
        self.status = status


class FakePage:
    def __init__(
        self,
        *,
        status: int = 200,
        dom_result: dict[str, Any] | None = None,
        realism_result: dict[str, Any] | None = None,
        events: list[tuple[str, Any]] | None = None,
    ) -> None:
        self.status = status
        self.dom_result = dom_result or {
            "title": "Demo Portal",
            "textLen": 120,
            "imgCount": 2,
            "brokenImgs": [],
        }
        self.realism_result = realism_result or {
            "raw_json_leaks": [],
            "iso_timestamps": [],
            "realism_leaks": [],
            "exposed_internal_urls": [],
            "horizontal_overflow": False,
            "scroll_width": 1440,
            "client_width": 1440,
            "scroll_height": 1200,
            "extreme_height": False,
            "same_origin_links": [],
        }
        self.events = events or []
        self.handlers: dict[str, list[Any]] = {}
        self.evaluated_scripts: list[str] = []
        self.screenshot_calls: list[dict[str, Any]] = []
        self.goto_calls: list[dict[str, Any]] = []
        self.closed = False

    def on(self, event: str, callback: Any) -> None:
        self.handlers.setdefault(event, []).append(callback)

    def goto(self, url: str, *, wait_until: str = "load", timeout: int = 30000) -> FakeResponse:
        self.goto_calls.append({"url": url, "wait_until": wait_until, "timeout": timeout})
        for name, payload in self.events:
            for cb in self.handlers.get(name, []):
                cb(payload)
        return FakeResponse(url, self.status)

    def wait_for_timeout(self, ms: int) -> None:
        self.waited_ms = ms

    def evaluate(self, script: str) -> dict[str, Any]:
        self.evaluated_scripts.append(script)
        if script == probe.BASE_DOM_AUDIT_JS:
            return dict(self.dom_result)
        if script == probe.REALISM_DOM_AUDIT_JS:
            return dict(self.realism_result)
        raise AssertionError(f"Unexpected evaluate script: {script[:80]!r}")

    def screenshot(self, *, path: str, full_page: bool = False) -> None:
        Path(path).write_bytes(b"\x89PNG\r\n\x1a\nfake")
        self.screenshot_calls.append({"path": path, "full_page": full_page})

    def close(self) -> None:
        self.closed = True


class FakeContext:
    def __init__(self, viewport: dict[str, int], pages: list[FakePage]) -> None:
        self.viewport = viewport
        self._pages = list(pages)
        self.created_pages: list[FakePage] = []

    def new_page(self) -> FakePage:
        page = self._pages.pop(0) if self._pages else FakePage()
        self.created_pages.append(page)
        return page


class FakeBrowser:
    def __init__(self, pages: list[FakePage]) -> None:
        self._pages = pages
        self.contexts: list[FakeContext] = []
        self.closed = False

    def new_context(self, *, viewport: dict[str, int]) -> FakeContext:
        ctx = FakeContext(viewport, self._pages)
        self.contexts.append(ctx)
        return ctx

    def close(self) -> None:
        self.closed = True


class FakePlaywright:
    def __init__(self, pages: list[FakePage]) -> None:
        self.browser = FakeBrowser(pages)
        self.launch_kwargs: dict[str, Any] = {}
        self.chromium = self

    def launch(self, **kwargs: Any) -> FakeBrowser:
        self.launch_kwargs = kwargs
        return self.browser

    def __enter__(self) -> FakePlaywright:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _clean_result(realism: dict[str, Any] | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "url": "http://127.0.0.1:8000/",
        "status": 200,
        "total_requests": 3,
        "external_requests": [],
        "failed_requests": [],
        "http_errors": [],
        "dom": {"title": "Portal", "textLen": 80, "imgCount": 1, "brokenImgs": []},
    }
    if realism is not None:
        entry["realism"] = realism
    return entry


class TestAllowedAndHelpers(unittest.TestCase):
    def test_is_allowed_local_and_inline_schemes(self) -> None:
        for url in (
            "http://127.0.0.1:8000/",
            "https://localhost:8443/orders",
            "data:image/svg+xml,<svg/>",
            "blob:http://127.0.0.1:8000/abc",
            "about:blank",
        ):
            self.assertTrue(probe.is_allowed(url), msg=url)

    def test_is_allowed_rejects_external_or_non_http(self) -> None:
        for url in (
            "https://example.com/script.js",
            "http://10.0.0.5:8000/",
            "https://localhost.example.com/",
            "ftp://localhost/file.txt",
            "ws://127.0.0.1:8000/ws",
        ):
            self.assertFalse(probe.is_allowed(url), msg=url)

    def test_parse_viewport_valid(self) -> None:
        self.assertEqual(probe.parse_viewport("1280x800"), {"width": 1280, "height": 800})
        self.assertEqual(probe.parse_viewport("1440X900"), {"width": 1440, "height": 900})
        self.assertEqual(probe.parse_viewport(" 1920 x 1080 "), {"width": 1920, "height": 1080})

    def test_parse_viewport_invalid(self) -> None:
        for bad in ("", "0x900", "1440x0", "-100x800", "1440", "1440x", "wide", "1440x900x2"):
            with self.assertRaises(ValueError, msg=bad):
                probe.parse_viewport(bad)

    def test_resolve_viewport_defaults_and_override(self) -> None:
        self.assertEqual(probe.resolve_viewport(None, realism=False), {"width": 1280, "height": 800})
        self.assertEqual(probe.resolve_viewport(None, realism=True), {"width": 1440, "height": 900})
        self.assertEqual(probe.resolve_viewport("1024x768", realism=True), {"width": 1024, "height": 768})
        self.assertEqual(probe.resolve_viewport("1440x900", realism=False), {"width": 1440, "height": 900})

    def test_screenshot_filename_sanitization_and_ordering(self) -> None:
        self.assertEqual(probe.screenshot_filename(1, "http://127.0.0.1:8000/"), "01_root.png")
        self.assertEqual(probe.screenshot_filename(2, "http://127.0.0.1:8000/orders"), "02_orders.png")
        self.assertEqual(
            probe.screenshot_filename(3, "http://127.0.0.1:8000/orders/42?tab=items&page=2"),
            "03_orders_42_tab_items_page_2.png",
        )
        unsafe = probe.screenshot_filename(4, "http://127.0.0.1:8000/../../etc/passwd?x=<script>")
        self.assertTrue(unsafe.startswith("04_"))
        self.assertTrue(unsafe.endswith(".png"))
        self.assertNotIn("/", unsafe)
        self.assertNotIn("..", unsafe)
        long_name = probe.screenshot_filename(12, "http://127.0.0.1:8000/" + "segment/" * 25)
        self.assertTrue(long_name.startswith("12_"))
        self.assertLessEqual(len(long_name), len("12_") + 60 + len(".png"))


class TestParserAndExitLogic(unittest.TestCase):
    def test_build_parser_backward_compatible_and_new_flags(self) -> None:
        parser = probe.build_parser()
        legacy = parser.parse_args(["http://127.0.0.1:8000/", "http://127.0.0.1:8000/orders"])
        self.assertEqual(legacy.urls, ["http://127.0.0.1:8000/", "http://127.0.0.1:8000/orders"])
        self.assertIsNone(legacy.viewport)
        self.assertIsNone(legacy.screenshots_dir)
        self.assertFalse(legacy.realism)
        self.assertFalse(legacy.fail_on_realism)
        self.assertFalse(legacy.full_page)

        full = parser.parse_args(
            [
                "--realism",
                "--fail-on-realism",
                "--viewport",
                "1600x900",
                "--screenshots-dir",
                "/tmp/shots",
                "--full-page",
                "http://127.0.0.1:8000/",
            ]
        )
        self.assertTrue(full.realism)
        self.assertTrue(full.fail_on_realism)
        self.assertEqual(full.viewport, "1600x900")
        self.assertEqual(full.screenshots_dir, Path("/tmp/shots"))
        self.assertTrue(full.full_page)

    def test_help_runs_without_playwright(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "offline_browser_probe.py"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("--realism", proc.stdout)
        self.assertIn("--screenshots-dir", proc.stdout)
        self.assertIn("--fail-on-realism", proc.stdout)

    def test_evaluate_results_ok_hard_failures(self) -> None:
        self.assertTrue(probe.evaluate_results_ok([_clean_result()]))

        hard_cases = [
            {**_clean_result(), "status": None},
            {**_clean_result(), "status": 500},
            {**_clean_result(), "external_requests": ["https://example.com/a.js"]},
            {**_clean_result(), "failed_requests": [{"url": "http://127.0.0.1:8000/x", "failure": "err"}]},
            {**_clean_result(), "http_errors": [{"url": "http://127.0.0.1:8000/x", "status": 404}]},
            {**_clean_result(), "dom": {"title": "P", "textLen": 10, "imgCount": 1, "brokenImgs": ["/a.png"]}},
            {**_clean_result(), "dom": {"title": "P", "textLen": 0, "imgCount": 0, "brokenImgs": []}},
        ]
        for case in hard_cases:
            self.assertFalse(probe.evaluate_results_ok([case], fail_on_realism=False))
            self.assertFalse(probe.evaluate_results_ok([case], fail_on_realism=True))

    def test_evaluate_results_ok_realism_advisory_vs_strict(self) -> None:
        base_realism = {
            "raw_json_leaks": [],
            "iso_timestamps": [],
            "realism_leaks": [],
            "exposed_internal_urls": [],
            "horizontal_overflow": False,
            "scroll_width": 1440,
            "client_width": 1440,
            "scroll_height": 1500,
            "extreme_height": False,
            "same_origin_links": ["http://127.0.0.1:8000/orders"],
        }
        # Informational same_origin_links alone never triggers failure
        self.assertTrue(probe.evaluate_results_ok([_clean_result(base_realism)], fail_on_realism=True))

        flag_mutations = [
            {"raw_json_leaks": ["[object Object]"]},
            {"iso_timestamps": ["2026-04-12T09:15:30Z"]},
            {"realism_leaks": ["Local preview"]},
            {"exposed_internal_urls": ["http://127.0.0.1:8000/api"]},
            {"horizontal_overflow": True},
            {"extreme_height": True},
        ]
        for mutation in flag_mutations:
            res = _clean_result({**base_realism, **mutation})
            self.assertTrue(probe.evaluate_results_ok([res], fail_on_realism=False), msg=mutation)
            self.assertFalse(probe.evaluate_results_ok([res], fail_on_realism=True), msg=mutation)


class TestRedFlagDetection(unittest.TestCase):
    POSITIVE_TEXT = "\n".join(
        [
            "Owner: [object Object] | Status: undefined | Total: NaN",
            'Payload: {"user_id": 42, "status": "open"}',
            'Tags: ["priority", "billing"]',
            "Created: 2026-04-12T09:15:30Z",
            "Updated: 2026-04-12T09:15:30.123456+00:00",
            "Synced: 2026-04-12 09:15:30.481920",
            "Logged: 2026-04-12 09:15:30+00:00",
            "Notice: fictional company using simulated payments and SIMULATED BOOKING.",
            "Banner: Local preview — LOCAL INTERACTIVE MOCK — Training environment.",
            "Footer: Local evaluation environment | Export for grading | Desktop/submission",
            "Debug ref: task_2_112 and task_3_056; Lorem ipsum dolor sit amet. TODO: replace banner",
            "Internal links: http://127.0.0.1:8000/api, https://localhost:3000/login,",
            "http://10.0.12.5:8080/status, http://192.168.1.42/admin, http://172.16.0.4:5000, localhost:8080/ws.",
        ]
    )

    NEGATIVE_TEXT = "\n".join(
        [
            "Order #4821 confirmed — $42.50",
            "Updated 2026-04-12 09:15 | Published 2026-04-12 09:15:30",
            "Local pickup available at downtown flagship store",
            "To do: finalize Q3 budget report before Friday",
            "Performance evaluation form and training schedule for new hires",
            "Export report as CSV | Desktop notifications enabled | Mockup review meeting",
            "Simulated annealing lecture notes — Banana finance governance in Nanjing",
            "Portal URL: https://portal.osworld.test/orders | Public IP: https://172.32.0.1/app",
            "Configure localhost in your settings if running a local agent.",
        ]
    )

    def test_scan_visible_text_positive_cases(self) -> None:
        found = probe.scan_visible_text_red_flags(self.POSITIVE_TEXT)
        self.assertIn("[object Object]", found["raw_json_leaks"])
        self.assertIn("undefined", found["raw_json_leaks"])
        self.assertIn("NaN", found["raw_json_leaks"])
        self.assertTrue(any('"user_id"' in item for item in found["raw_json_leaks"]))
        self.assertTrue(any('"priority"' in item for item in found["raw_json_leaks"]))

        self.assertEqual(
            found["iso_timestamps"],
            [
                "2026-04-12T09:15:30Z",
                "2026-04-12T09:15:30.123456+00:00",
                "2026-04-12 09:15:30.481920",
                "2026-04-12 09:15:30+00:00",
            ],
        )

        leaks_lower = {s.lower() for s in found["realism_leaks"]}
        for expected in (
            "fictional",
            "simulated payments",
            "simulated booking",
            "local preview",
            "local interactive mock",
            "training environment",
            "local evaluation environment",
            "export for grading",
            "desktop/submission",
            "task_2_112",
            "task_3_056",
            "lorem ipsum",
            "todo:",
        ):
            self.assertIn(expected, leaks_lower)

        self.assertEqual(
            found["exposed_internal_urls"],
            [
                "http://127.0.0.1:8000/api",
                "https://localhost:3000/login",
                "http://10.0.12.5:8080/status",
                "http://192.168.1.42/admin",
                "http://172.16.0.4:5000",
                "localhost:8080/ws",
            ],
        )

    def test_scan_visible_text_negative_cases_have_zero_false_positives(self) -> None:
        found = probe.scan_visible_text_red_flags(self.NEGATIVE_TEXT)
        self.assertEqual(
            found,
            {
                "raw_json_leaks": [],
                "iso_timestamps": [],
                "realism_leaks": [],
                "exposed_internal_urls": [],
            },
        )

    @unittest.skipUnless(shutil.which("node"), "node not available on PATH")
    def test_realism_dom_audit_js_syntax_and_python_parity_in_node(self) -> None:
        node_harness = """
const fs = require('fs');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const fn = eval('(' + payload.script + ')');

global.window = {
  innerWidth: payload.clientWidth,
  location: { origin: 'http://127.0.0.1:8000', href: 'http://127.0.0.1:8000/' },
};
global.document = {
  title: 'Test Page',
  documentElement: {
    clientWidth: payload.clientWidth,
    scrollWidth: payload.scrollWidth,
    scrollHeight: payload.scrollHeight,
  },
  body: {
    innerText: payload.text,
    scrollWidth: payload.scrollWidth,
    scrollHeight: payload.scrollHeight,
  },
  querySelectorAll(sel) {
    if (sel === 'a[href]') {
      return payload.links.map((href) => ({
        href,
        getAttribute(attr) { return attr === 'href' ? href : null; },
      }));
    }
    return [];
  },
};
process.stdout.write(JSON.stringify(fn()));
"""

        def run_js(text: str, *, scroll_w: int = 1440, client_w: int = 1440, scroll_h: int = 1200, links: list[str] | None = None) -> dict[str, Any]:
            req = {
                "script": probe.REALISM_DOM_AUDIT_JS,
                "text": text,
                "scrollWidth": scroll_w,
                "clientWidth": client_w,
                "scrollHeight": scroll_h,
                "links": links or [],
            }
            proc = subprocess.run(
                ["node", "-e", node_harness],
                input=json.dumps(req),
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(proc.stdout)

        # Verify BASE_DOM_AUDIT_JS parses and detects broken images in Node.
        base_js_check = subprocess.run(
            [
                "node",
                "-e",
                """
const fn = eval('(' + process.argv[1] + ')');
global.document = {
  title: 'Shop',
  body: { innerText: '  Hello Catalog  ' },
  querySelectorAll(sel) {
    if (sel !== 'img') return [];
    return [
      { complete: true, naturalWidth: 320, getAttribute: () => '/ok.png', src: '/ok.png' },
      { complete: true, naturalWidth: 0, getAttribute: () => '/broken.png', src: '/broken.png' },
      { complete: false, naturalWidth: 0, getAttribute: () => '', src: '' },
    ];
  },
};
process.stdout.write(JSON.stringify(fn()));
""",
                probe.BASE_DOM_AUDIT_JS,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            json.loads(base_js_check.stdout),
            {
                "title": "Shop",
                "textLen": 13,
                "imgCount": 3,
                "brokenImgs": ["/broken.png", "(no-src)"],
            },
        )

        js_pos = run_js(
            self.POSITIVE_TEXT,
            scroll_w=1520,
            client_w=1440,
            scroll_h=6500,
            links=[
                "/orders",
                "/orders#top",
                "#section",
                "javascript:void(0)",
                "mailto:hi@example.com",
                "/_osworld/healthz",
                "https://example.com/external",
                "http://127.0.0.1:8000/settings?tab=1",
            ],
        )
        py_pos = probe.scan_visible_text_red_flags(self.POSITIVE_TEXT)
        for key in ("raw_json_leaks", "iso_timestamps", "realism_leaks", "exposed_internal_urls"):
            self.assertEqual(js_pos[key], py_pos[key], msg=key)
        self.assertTrue(js_pos["horizontal_overflow"])
        self.assertEqual(js_pos["scroll_width"], 1520)
        self.assertEqual(js_pos["client_width"], 1440)
        self.assertEqual(js_pos["scroll_height"], 6500)
        self.assertTrue(js_pos["extreme_height"])
        self.assertEqual(
            js_pos["same_origin_links"],
            ["http://127.0.0.1:8000/orders", "http://127.0.0.1:8000/settings?tab=1"],
        )

        js_neg = run_js(self.NEGATIVE_TEXT, scroll_w=1442, client_w=1440, scroll_h=2400)
        for key in ("raw_json_leaks", "iso_timestamps", "realism_leaks", "exposed_internal_urls"):
            self.assertEqual(js_neg[key], [], msg=key)
        self.assertFalse(js_neg["horizontal_overflow"])
        self.assertFalse(js_neg["extreme_height"])


class TestRunProbeAndMainEndToEnd(unittest.TestCase):
    def test_run_probe_legacy_defaults_and_network_events(self) -> None:
        page = FakePage(
            events=[
                ("request", FakeRequest("http://127.0.0.1:8000/")),
                ("request", FakeRequest("http://127.0.0.1:8000/app.js")),
                ("requestfailed", FakeRequest("http://127.0.0.1:8000/prefetch", failure="net::ERR_ABORTED")),
                ("response", FakeResponse("http://127.0.0.1:8000/", 200)),
            ]
        )
        fake_pw = FakePlaywright([page])
        results = probe.run_probe(
            ["http://127.0.0.1:8000/"],
            sync_playwright_factory=lambda: fake_pw,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(fake_pw.browser.contexts[0].viewport, {"width": 1280, "height": 800})
        self.assertTrue(fake_pw.browser.closed)
        self.assertTrue(page.closed)
        self.assertEqual(page.evaluated_scripts, [probe.BASE_DOM_AUDIT_JS])
        self.assertNotIn("realism", results[0])
        self.assertNotIn("screenshot", results[0])
        self.assertEqual(results[0]["total_requests"], 2)
        self.assertEqual(results[0]["failed_requests"], [])
        self.assertTrue(probe.evaluate_results_ok(results))

    def test_run_probe_realism_and_screenshots_wiring(self) -> None:
        pages = [
            FakePage(
                realism_result={
                    "raw_json_leaks": [],
                    "iso_timestamps": ["2026-04-12T09:15:30Z"],
                    "realism_leaks": [],
                    "exposed_internal_urls": [],
                    "horizontal_overflow": False,
                    "scroll_width": 1440,
                    "client_width": 1440,
                    "scroll_height": 1100,
                    "extreme_height": False,
                    "same_origin_links": ["http://127.0.0.1:8000/orders"],
                }
            ),
            FakePage(),
        ]
        fake_pw = FakePlaywright(pages)
        with tempfile.TemporaryDirectory() as tmp:
            shots_dir = Path(tmp) / "nested" / "web-review"
            results = probe.run_probe(
                ["http://127.0.0.1:8000/", "http://127.0.0.1:8000/orders"],
                screenshots_dir=shots_dir,
                realism=True,
                full_page=True,
                sync_playwright_factory=lambda: fake_pw,
            )
            self.assertEqual(fake_pw.browser.contexts[0].viewport, {"width": 1440, "height": 900})
            self.assertEqual(len(results), 2)
            shot1 = shots_dir / "01_root.png"
            shot2 = shots_dir / "02_orders.png"
            self.assertTrue(shot1.is_file())
            self.assertTrue(shot2.is_file())
            self.assertEqual(results[0]["screenshot"], str(shot1))
            self.assertEqual(results[1]["screenshot"], str(shot2))
            self.assertEqual(pages[0].screenshot_calls[0]["full_page"], True)
            self.assertEqual(
                pages[0].evaluated_scripts,
                [probe.BASE_DOM_AUDIT_JS, probe.REALISM_DOM_AUDIT_JS],
            )
            self.assertEqual(results[0]["realism"]["iso_timestamps"], ["2026-04-12T09:15:30Z"])
            self.assertTrue(probe.evaluate_results_ok(results, fail_on_realism=False))
            self.assertFalse(probe.evaluate_results_ok(results, fail_on_realism=True))

    def test_main_advisory_vs_fail_on_realism_and_invalid_viewport(self) -> None:
        flagged = _clean_result(
            {
                "raw_json_leaks": [],
                "iso_timestamps": [],
                "realism_leaks": ["Local preview"],
                "exposed_internal_urls": [],
                "horizontal_overflow": False,
                "scroll_width": 1440,
                "client_width": 1440,
                "scroll_height": 1000,
                "extreme_height": False,
                "same_origin_links": [],
            }
        )
        with mock.patch.object(probe, "run_probe", return_value=[flagged]) as m_run:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = probe.main(["--realism", "http://127.0.0.1:8000/"])
            self.assertEqual(rc, 0)
            self.assertEqual(m_run.call_args.kwargs["viewport"], {"width": 1440, "height": 900})
            self.assertTrue(m_run.call_args.kwargs["realism"])
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed[0]["realism"]["realism_leaks"], ["Local preview"])

        with mock.patch.object(probe, "run_probe", return_value=[flagged]) as m_run:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = probe.main(["--fail-on-realism", "http://127.0.0.1:8000/"])
            self.assertEqual(rc, 1)
            self.assertTrue(m_run.call_args.kwargs["realism"])
            self.assertEqual(m_run.call_args.kwargs["viewport"], {"width": 1440, "height": 900})

        err_buf = io.StringIO()
        with redirect_stderr(err_buf), self.assertRaises(SystemExit) as ctx:
            probe.main(["--viewport", "not-a-size", "http://127.0.0.1:8000/"])
        self.assertEqual(ctx.exception.code, 2)

        err_buf = io.StringIO()
        with redirect_stderr(err_buf), self.assertRaises(SystemExit) as ctx:
            probe.main([])
        self.assertEqual(ctx.exception.code, 2)

    def test_run_probe_captures_external_abort_and_http_error(self) -> None:
        page = FakePage(
            events=[
                ("request", FakeRequest("http://127.0.0.1:8000/")),
                ("request", FakeRequest("https://example.com/tracker.js")),
                ("requestfailed", FakeRequest("https://example.com/tracker.js", failure="net::ERR_ABORTED")),
                ("response", FakeResponse("http://127.0.0.1:8000/missing.png", 404)),
            ]
        )
        fake_pw = FakePlaywright([page])
        results = probe.run_probe(["http://127.0.0.1:8000/"], sync_playwright_factory=lambda: fake_pw)
        self.assertEqual(results[0]["external_requests"], ["https://example.com/tracker.js"])
        self.assertEqual(
            results[0]["failed_requests"],
            [{"url": "https://example.com/tracker.js", "failure": "net::ERR_ABORTED"}],
        )
        self.assertEqual(
            results[0]["http_errors"],
            [{"url": "http://127.0.0.1:8000/missing.png", "status": 404}],
        )
        self.assertFalse(probe.evaluate_results_ok(results))


if __name__ == "__main__":
    unittest.main()
