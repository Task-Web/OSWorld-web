"""Real browser regression for portal routing and the product service chrome."""

import threading

import pytest
from werkzeug.serving import make_server

from offboarding_portal_web.pages import render_service_page
from offboarding_portal_web.server import (
    _StandalonePreviewEngine,
    build_standalone_app,
)


@pytest.fixture
def browser_page(monkeypatch, request):
    playwright = pytest.importorskip("playwright.sync_api")
    original_view = _StandalonePreviewEngine.view

    def view(self, site, *args, **kwargs):
        result = original_view(self, site, *args, **kwargs)
        if site == "exit":
            result["proofs"] = []
        elif site == "personalvault":
            result.update(
                session_active=True,
                used_bytes=0,
                quota_bytes=1000000,
                account="demo@personal.example",
            )
        return result

    monkeypatch.setattr(_StandalonePreviewEngine, "view", view)
    monkeypatch.setenv("OFFBOARDING_SITE", getattr(request, "param", "exit"))
    app = build_standalone_app()

    @app.get("/service-sample")
    def service_sample():
        return render_service_page(
            app, "exit", "Certificate requests", "<p>Request status</p>"
        )

    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with playwright.sync_playwright() as runtime:
            try:
                browser = runtime.chromium.launch(
                    headless=True, args=["--disable-dev-shm-usage"]
                )
            except playwright.Error as error:
                if "Executable doesn't exist" in str(error):
                    pytest.skip("Install the Playwright Chromium browser")
                raise
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                try:
                    yield context.new_page(), f"http://127.0.0.1:{server.server_port}"
                finally:
                    context.close()
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


TITLES = {
    "overview": "Staff departure services",
    "documents": "Employment records",
    "returns": "Asset returns",
    "appointments": "Appointments",
    "fees": "Fees & clearance",
    "device": "IT services",
    "records": "Records office",
}


def expect_tab(page, tab):
    from playwright.sync_api import expect

    expect(page.locator(".u-pagehead h1")).to_have_text(TITLES[tab])
    expect(page.locator(".u-nav .active")).to_have_text(
        "My dashboard" if tab == "overview" else TITLES[tab]
    )


def test_portal_click_hash_reload_and_history_share_one_route(browser_page):
    page, origin = browser_page
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(origin)
    expect_tab(page, "overview")
    for tab in TITLES:
        page.locator(f'.u-nav [data-tab="{tab}"]').click()
        expect_tab(page, tab)
        assert page.url.endswith("#" + tab)
    for tab in TITLES:
        page.evaluate("tab => {location.hash = tab}", tab)
        expect_tab(page, tab)
        page.reload()
        expect_tab(page, tab)
    page.evaluate("location.hash = 'documents'")
    expect_tab(page, "documents")
    page.evaluate("location.hash = 'fees'")
    expect_tab(page, "fees")
    page.go_back()
    expect_tab(page, "documents")
    page.go_forward()
    expect_tab(page, "fees")
    page.evaluate("location.hash = 'not-a-service'")
    expect_tab(page, "overview")
    assert page.url.endswith("#overview")
    assert not errors


def test_service_page_keeps_identity_navigation_and_account_menu(browser_page):
    from playwright.sync_api import expect

    page, origin = browser_page
    page.goto(origin + "/service-sample")
    expect(page.get_by_role("heading", name="Certificate requests")).to_be_visible()
    expect(
        page.get_by_role("navigation", name="Staff services", exact=True)
    ).to_be_visible()
    page.get_by_label("Account menu").click()
    expect(page.locator(".popover")).to_contain_text("demo@northbridge.example")
    page.get_by_role("link", name="Employment records", exact=True).first.click()
    expect_tab(page, "documents")
    page.go_back()
    expect(page.get_by_role("heading", name="Certificate requests")).to_be_visible()


def test_product_shell_does_not_label_business_records_as_evaluation(browser_page):
    page, origin = browser_page
    page.goto(origin)
    expect_tab(page, "overview")
    content = page.locator("body").inner_text().lower()
    assert "local simulation" not in content
    assert "local evaluation environment" not in content
    assert "synthetic accounts and records" not in content


@pytest.mark.parametrize("browser_page", ["personalvault"], indirect=True)
def test_personal_drive_does_not_expose_evaluation_copy(browser_page):
    from playwright.sync_api import expect

    page, origin = browser_page
    page.goto(origin)
    expect(page.get_by_role("heading", name="My Drive")).to_be_visible()
    content = page.locator("body").inner_text().lower()
    assert "local evaluation environment" not in content
    assert "synthetic accounts and records" not in content


@pytest.mark.parametrize("browser_page", ["personalvault"], indirect=True)
@pytest.mark.parametrize(
    "count,failed_names",
    [
        (0, []),
        (1, ["Travel reimbursement.pdf"]),
        (2, ["<img src=x onerror=alert(1)>.pdf", "Archive receipt.pdf"]),
    ],
)
def test_drive_count_and_failed_uploads_reflect_actual_records(
    browser_page, count, failed_names
):
    from playwright.sync_api import expect

    page, origin = browser_page

    def state_reply(route):
        response = route.fetch()
        state = response.json()
        state["objects"] = [
            {
                "id": str(i),
                "name": f"Document {i}.pdf",
                "status": "committed",
                "size": 100,
            }
            for i in range(count)
        ] + [
            {"id": f"failed-{i}", "name": name, "status": "commit_failed", "size": 0}
            for i, name in enumerate(failed_names)
        ]
        route.fulfill(response=response, json=state)

    page.route("**/api/state", state_reply)
    page.goto(origin)
    expect(page.locator(".cloud-count")).to_have_text(
        f"{count} {'item' if count == 1 else 'items'} · Private"
    )
    panel = page.locator("#upload-panel")
    if not failed_names:
        expect(panel).to_have_count(0)
    else:
        total = len(failed_names)
        expect(panel.locator(".upload-head span")).to_have_text(
            f"{total} {'upload' if total == 1 else 'uploads'} could not be completed"
        )
        expect(panel.locator("p")).to_have_text(
            ", ".join(failed_names)
            + " · "
            + ("File was not saved" if total == 1 else "Files were not saved")
        )
        expect(panel.locator("img")).to_have_count(0)
        page.get_by_label("Close uploads").click()
        expect(panel).to_have_count(0)
