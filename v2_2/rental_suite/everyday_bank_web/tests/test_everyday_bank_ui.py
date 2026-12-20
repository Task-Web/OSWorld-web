"""Contract and UI regression tests for Everyday Bank."""

from fastapi.testclient import TestClient
from sqlalchemy import insert
import pytest
import rental_web_core.db as db
from everyday_bank_web.launch import create_app


@pytest.fixture()
def bank_env(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "everyday_bank.db")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("RENTAL_RUN", "bank-unit-run")
    monkeypatch.setenv("RENTAL_ACTOR", "alex")
    db.configure_engine(url)
    db.migrate()
    with db.engine.begin() as conn:
        conn.execute(
            insert(db.runs).values(
                id="bank-unit-run",
                revision=0,
                clock="2026-11-20T09:30:00+11:00",
                frozen=0,
            )
        )
    with db.transaction("bank-unit-run", mutable=True) as s:
        s.put(
            "person",
            {
                "name": "Alex Morgan",
                "email": "alex@rental.test",
                "roles": ["Account holder"],
            },
            id="alex",
        )
        s.put("account", {"owner": "alex", "balance_cents": 648500}, id="everyday")
        s.put(
            "payment",
            {
                "owner": "alex",
                "payee": "daily-expenses",
                "payee_name": "Everyday living expenses",
                "amount_cents": 1500,
                "direction": "outgoing",
                "purpose": "living",
                "status": "posted",
                "posted_at": "2026-11-20T09:00:00+11:00",
            },
            id="tx-1",
        )
    return TestClient(create_app())


def test_everyday_bank_assets_offline_csp_safe_and_single_account_card(bank_env):
    html = bank_env.get("/banking/accounts")
    assert html.status_code == 200
    assert "Everyday Bank" in html.text
    assert "http://" not in html.text and "https://" not in html.text
    assert "style=" not in html.text

    css = bank_env.get("/static/bank/style.css")
    assert css.status_code == 200
    assert "http://" not in css.text and "https://" not in css.text

    js = bank_env.get("/static/bank/app.js")
    assert js.status_code == 200
    assert "http://" not in js.text and "https://" not in js.text
    assert "style=" not in js.text
    assert "balance-card" not in js.text
    assert "account-card" in js.text
    assert 'id="pay-anyone"' in js.text
    assert 'id="activity"' in js.text
    assert 'id="refresh-payees"' in js.text
    assert 'id="check-payees"' in js.text
    assert 'class="search"' in js.text
    assert "No saved payees on file" in js.text
    assert "No matching payees" in js.text
    assert (
        "No saved payees are currently listed on this account. "
        "Payments in this session can only be sent to saved payees."
        in js.text
    )
    # No role spoilers or inaccurate automatic-refresh claims
    assert "primary account holder" not in js.text.lower()
    assert "account holder" not in js.text.lower()
    assert "appear automatically" not in js.text.lower()
    # Async refresh guards detached #contacts element if user navigates away,
    # and tracks lastRenderedStateJson separately so stale callbacks cannot suppress Activity redraws
    assert "const contactsEl = $('contacts');\n    if (!contactsEl) return;" in js.text
    assert "if (!location.pathname.includes('/move_money') || !$('contacts')) return;" in js.text
    assert "let lastRenderedStateJson = '';" in js.text
    assert "if (raw === lastRenderedStateJson) return;" in js.text


def test_everyday_bank_state_handles_empty_and_saved_payees(bank_env):
    initial = bank_env.get("/api/state")
    assert initial.status_code == 200
    body = initial.json()
    assert body["site"] == "bank"
    assert body["payees"] == []
    assert body["accounts"][0]["balance_cents"] == 648500
    assert len(body["transactions"]) == 1

    with db.transaction("bank-unit-run", mutable=True) as s:
        s.put(
            "payee",
            {
                "owner": "alex",
                "name": "Harbor Letting Trust",
                "bsb": "062-000",
                "account": "12345678",
            },
            id="letting",
        )

    updated = bank_env.get("/api/state").json()
    assert len(updated["payees"]) == 1
    assert updated["payees"][0]["id"] == "letting"
