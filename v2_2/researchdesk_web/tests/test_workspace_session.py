"""Browser regression checks for session expiry with synthetic workspace data."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import unittest

from playwright.sync_api import expect, sync_playwright


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class WorkspaceSessionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        public = Path(__file__).resolve().parents[1] / "public"
        handler = partial(QuietHandler, directory=str(public))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(server.server_close)
        cls.origin = f"http://127.0.0.1:{server.server_port}"
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join)
        cls.addClassCleanup(server.shutdown)
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.workspace_status = 200
        self.page.route("**/desk/api/workspace", self.respond_workspace)
        self.page.goto(self.origin + "/#review")

    def respond_workspace(self, route):
        route.fulfill(
            status=self.workspace_status,
            json={
                "workspace_name": "Synthetic research workspace",
                "next_checkpoint": "C0",
                "required_files": {"C0": ["submission.xlsx"]},
                "files": [
                    {
                        "id": "test-evidence",
                        "name": "evidence.pdf",
                        "role": "reviewer",
                    }
                ],
            },
        )

    def select_file(self):
        self.page.locator("#submission-files").set_input_files(
            {
                "name": "submission.xlsx",
                "mimeType": "application/octet-stream",
                "buffer": b"test submission",
            }
        )
        expect(self.page.get_by_role("button", name="Seal submission")).to_be_enabled()

    def refresh(self, status):
        self.workspace_status = status
        with self.page.expect_response(
            lambda response: response.url.endswith("/desk/api/workspace")
            and response.status == status
        ):
            self.page.get_by_role("button", name="Refresh").click()

    def expect_expired(self):
        expect(self.page.locator("#notice")).to_contain_text("session has expired")
        expect(self.page.locator("#workspace-name")).to_have_text("Workspace")
        expect(self.page.get_by_text("Workspace unavailable.")).to_be_visible()

    def test_refresh_expiry_replaces_old_workspace_and_clears_selection(self):
        self.select_file()
        self.page.get_by_role("link", name="Evidence", exact=True).click()
        document = self.page.get_by_role("button", name="evidence.pdf")
        expect(document).to_be_visible()

        self.refresh(401)
        self.expect_expired()
        expect(document).to_have_count(0)
        expect(
            self.page.get_by_role("link", name="Download evidence.pdf")
        ).to_have_count(0)

        self.refresh(200)
        self.page.get_by_role("link", name="Reviews", exact=True).click()
        expect(self.page.get_by_role("button", name="Seal submission")).to_be_disabled()
        expect(self.page.locator("#file-summary")).to_have_text(
            "0 of 1 required files selected"
        )

    def test_upload_expiry_clears_workspace_without_sealing(self):
        self.select_file()
        seal_requests = []
        self.page.on(
            "request",
            lambda request: seal_requests.append(request.url)
            if request.url.endswith("/desk/api/checkpoints")
            else None,
        )

        def expire_upload(route):
            self.workspace_status = 401
            route.fulfill(status=401, json={"detail": "Workspace session required"})

        self.page.route("**/desk/api/uploads", expire_upload)
        self.page.get_by_role("button", name="Seal submission").click()
        self.expect_expired()
        self.assertEqual(seal_requests, [])

    def test_temporary_service_failure_preserves_selection(self):
        self.select_file()
        self.refresh(503)
        expect(self.page.locator("#notice")).to_contain_text("last loaded workspace")
        expect(self.page.locator("#workspace-name")).to_have_text(
            "Synthetic research workspace"
        )
        expect(self.page.get_by_role("button", name="Seal submission")).to_be_enabled()


if __name__ == "__main__":
    unittest.main()
