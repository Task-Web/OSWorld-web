from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from PIL import Image
from server import application


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        root = Path(self.scratch.name)
        self.state = root / "state"
        Image.new("RGB", (32, 32), "#809080").save(root / "starter.png")
        self.config = {
            "references": {"style.png": "starter.png"},
            "projects": [
                {
                    "id": "repair",
                    "title": "Repair",
                    "width": 32,
                    "height": 32,
                    "seed": "starter.png",
                },
                {"id": "study", "title": "Study", "width": 64, "height": 48},
            ],
        }
        self.start(root)

    def start(self, inputs):
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), application(self.config, inputs, self.state)
        )
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def post(self, operation, data, content_type="application/json"):
        data = json.dumps(data).encode() if content_type == "application/json" else data
        return urlopen(
            Request(
                self.url + "/api/projects/repair/" + operation,
                data,
                {"Content-Type": content_type},
            ),
            timeout=4,
        )

    def rejection(self, status, operation, data, content_type="application/json"):
        with self.assertRaises(HTTPError) as rejected:
            self.post(operation, data, content_type)
        self.assertEqual(rejected.exception.code, status)

    def test_file_upload_and_empty_submission_cannot_publish(self):
        self.rejection(404, "upload", b"fake png", "image/png")
        for operation in ("stroke", "submit"):
            self.rejection(400, operation, b"fake png", "image/png")
            self.rejection(400, operation, {"image": "fake png"})
        self.rejection(
            400, "stroke", {"color": "#123456", "width": 2, "points": [[32, 16]]}
        )
        self.rejection(409, "submit", {})
        self.assertFalse((self.state / "published/repair.png").exists())

    def test_submission_uses_server_canvas_and_is_separate_from_undoed_draft(self):
        with self.post(
            "stroke", {"color": "#d4aa40", "width": 3, "points": [[3, 8], [20, 8]]}
        ):
            pass
        with self.post("submit", {}):
            pass
        published = self.state / "published/repair.png"
        with Image.open(published) as image:
            self.assertEqual(image.getpixel((12, 8)), (212, 170, 64))
            self.assertEqual(image.getpixel((0, 0)), (128, 144, 128))
        self.assertFalse((self.state / "published/study.png").exists())
        with self.post("undo", {}):
            pass
        self.rejection(409, "submit", {})
        with Image.open(published) as image:
            self.assertEqual(image.getpixel((12, 8)), (212, 170, 64))

    def test_draft_persists_across_application_restart(self):
        with self.post("stroke", {"color": "#123456", "width": 1, "points": [[2, 3]]}):
            pass
        self.start(self.state.parent)
        with urlopen(self.url + "/api/projects", timeout=4) as response:
            self.assertTrue(json.load(response)[0]["has_strokes"])
        with self.post("submit", {}):
            pass
        with Image.open(self.state / "published/repair.png") as image:
            self.assertEqual(image.getpixel((2, 3)), (18, 52, 86))


    def test_healthz_endpoint(self):
        with urlopen(self.url + "/_osworld/healthz", timeout=4) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response), {"status": "ok", "ready": True})

    @unittest.skipUnless(find_spec("playwright"), "requires Playwright and Chrome")
    def test_rapid_native_strokes_are_saved_before_submit(self):
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as browser_api:
            browser = browser_api.chromium.launch(channel="chrome")
            page = browser.new_page()
            held = []
            writes = []

            def hold_first_write(route):
                writes.append(route.request.post_data_json)
                if len(writes) == 1:
                    held.append(route)
                else:
                    route.continue_()

            page.route("**/repair/stroke", hold_first_write)
            page.goto(self.url)
            canvas = page.locator("#canvas")
            expect(page.get_by_role("button", name="Repair")).to_have_attribute(
                "aria-pressed", "true"
            )
            expect(page.get_by_role("button", name="Repair")).to_be_enabled()
            page.get_by_role("textbox", name="Brush hex color").fill("#2468ac")
            page.locator("#width").press("Home")
            bounds = canvas.bounding_box()
            points = [(x, y) for y in (5, 12, 19, 26) for x in range(2, 30, 3)]
            for x, y in points:
                page.mouse.click(
                    bounds["x"] + (x + 0.5) * bounds["width"] / 32,
                    bounds["y"] + (y + 0.5) * bounds["height"] / 32,
                )
            page.get_by_role("button", name="Submit canvas").click()
            published = self.state / "published/repair.png"
            self.assertFalse(published.exists())
            self.assertEqual(len(writes), 1)
            held[0].continue_()
            expect(page.locator("#status")).to_have_text("Canvas submitted")
            self.assertEqual(
                [write["points"] for write in writes], [[list(p)] for p in points]
            )
            with Image.open(published) as image:
                self.assertTrue(all(image.getpixel(p) == (36, 104, 172) for p in points))
            browser.close()


if __name__ == "__main__":
    unittest.main()
