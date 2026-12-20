"""Tests for Expense Management UI static assets, empty states, field hints, and library search."""

from fastapi.testclient import TestClient
from workplace_core.app import make_app


def _client(actor="lee"):
    return TestClient(make_app(actor))


def test_expense_assets_served_and_tailored_empty_states_present():
    browser = _client()
    expenses_js = browser.get("/static/expenses.js")
    sources_js = browser.get("/static/expense_sources.js")
    editor_js = browser.get("/static/expense_editor.js")

    assert expenses_js.status_code == 200
    assert sources_js.status_code == 200
    assert editor_js.status_code == 200

    # All three tables render tailored business-context empty states via expenseTable
    assert "No expense reports yet" in expenses_js.text
    assert "No matching expense reports" in expenses_js.text
    assert "No expense items on this report yet" in expenses_js.text
    assert "No unassigned expenses waiting to be claimed" in sources_js.text
    assert "Imported corporate card charges, synced e-receipts" in sources_js.text
    assert "No billing adjustment notes submitted" in editor_js.text

    # Empty modal guards disable submit when no items or reports exist
    assert "if (!list.length)" in sources_js.text
    assert "if (!reports.length)" in sources_js.text


def test_adjustment_note_reference_placeholders_and_library_search_without_spoilers():
    browser = _client()
    editor_js = browser.get("/static/expense_editor.js").text
    expenses_js = browser.get("/static/expenses.js").text

    # Concise, neutral placeholders without coaching steps or false verification promises
    assert "placeholder: 'Reference number'" in editor_js
    assert "placeholder: 'Line or item reference'" in editor_js
    assert "placeholder: 'Voucher or ledger reference'" in editor_js
    assert "placeholder: '0.00'" in editor_js
    assert "placeholder: 'Optional note'" in editor_js

    # Placeholder CSS is scoped strictly under .expenses so it cannot bleed into sibling apps
    assert ".expenses .field input::placeholder" in expenses_js
    assert "\n.field input::placeholder" not in expenses_js

    # Inline library file search filter preserving existing_files form field contract
    assert "data-library-search" in editor_js
    assert "Filter by file name or folder" in editor_js
    assert 'name="existing_files"' in editor_js
    assert "libraryFolderMap" in editor_js

    # Zero leakage of task-specific codes, workflow walkthroughs, or forbidden spoiler phrases
    for forbidden in [
        "JOINT-1200",
        "TR-1105-17",
        "PV-1022-07",
        "Transport item reference",
        "Requested credit",
        "Ordinary staff records need no replies",
        "Use the current faculty authorizations and service-category records",
        "Visitor group 1",
        "so billing staff can verify",
        "Include the invoice code",
        "line-item reconciliation",
        "Reconcile billing variance",
        "shown on the statement header",
    ]:
        assert forbidden not in editor_js
