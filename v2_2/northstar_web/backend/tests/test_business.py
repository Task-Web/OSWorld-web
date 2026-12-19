import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient
from northstar.app import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path, operator_key="operator")
    with TestClient(app) as c:
        c.cookies.set("user_id", "organization")
        seed = dict(
            now="2032-04-03T08:00:00+00:00",
            entities={"ACME": {}},
            periods={"March": {"end": "2032-03-31"}},
            current_actor="buyer",
            permissions={
                "buyer": ["request_purchase_approval", "order", "journal", "close"],
                "director": ["approve"],
            },
            approval_scopes={"director": ["Purchase"]},
            transactions={
                "ORDER-17": {
                    "id": "ORDER-17",
                    "entity": "ACME",
                    "vendor": "Supplier",
                    "contract_amount": "50",
                    "currency": "GBP",
                    "status": "Requested",
                    "context_version": 1,
                }
            },
            budgets={"ACME": {"cap": "100"}},
            table_columns={},
        )
        assert (
            c.post(
                "/api/workspaces",
                json=seed,
                headers={"Authorization": "Bearer operator"},
            ).status_code
            == 200
        )
        yield c


def test_independent_versioned_approval_and_order(client):
    assert (
        client.post("/api/commands/order", json={"family": "ORDER-17"}).status_code
        == 409
    )
    p = client.post(
        "/api/commands/request_purchase_approval", json={"family": "ORDER-17"}
    ).json()
    body = dict(proposal_id=p["id"], version=1)
    assert (
        client.post(
            "/api/commands/approve", json=body, headers={"X-Actor": "director"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/commands/approve",
            json=body,
            headers={"Authorization": "Bearer operator", "X-Actor": "director"},
        ).status_code
        == 200
    )
    result = client.post("/api/commands/order", json={"family": "ORDER-17"})
    assert result.status_code == 200 and result.json()["status"] == "Signed"
    assert (
        client.post("/api/commands/order", json={"family": "ORDER-17"}).status_code
        == 409
    )
    assert client.get("/api/workspace").json()["capacity"]["ACME"] == "50.00"


def test_stale_approval_and_private_operator_routes(client):
    p = client.post(
        "/api/commands/request_purchase_approval", json={"family": "ORDER-17"}
    ).json()
    update = {
        "transactions": {"ORDER-17": {"contract_amount": "60", "context_version": 2}}
    }
    assert client.patch("/api/configuration", json=update).status_code == 403
    assert (
        client.patch(
            "/api/configuration",
            json=update,
            headers={"Authorization": "Bearer operator"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/commands/approve",
            json=dict(proposal_id=p["id"], version=1),
            headers={"Authorization": "Bearer operator", "X-Actor": "director"},
        ).status_code
        == 409
    )
    assert "permissions" not in client.get("/api/workspace").json()
    assert client.get("/api/export").status_code == 403


def test_unbalanced_journal_and_immutable_file_handover(client):
    doc = dict(source_id="invoice", version=1, kind="invoice", payload={})
    assert (
        client.put(
            "/api/documents/invoice",
            json=doc,
            headers={"Authorization": "Bearer operator"},
        ).status_code
        == 200
    )
    journal = dict(
        id="J1",
        entity="ACME",
        period="March",
        source_ids=["invoice"],
        lines=[dict(account="Expense", debit="5", credit="0")],
    )
    assert client.post("/api/commands/journal", json=journal).status_code == 400
    first = client.post(
        "/api/files", files=[("files", ("close.xlsx", b"first"))]
    ).json()[0]
    second = client.post(
        "/api/files", files=[("files", ("close.xlsx", b"second"))]
    ).json()[0]
    assert first["id"] != second["id"]
    assert client.get(first["url"]).content == b"first"
    assert client.get(second["url"]).content == b"second"


def test_exception_authority_cannot_be_multiplied_by_duplicate_requests(client):
    repository = client.app.state.repository

    def configure(s):
        s["permissions"]["buyer"].append("request_budget_exception")
        s["approval_scopes"]["director"].append("BudgetException")
        s["transactions"]["ORDER-17"]["terms"] = {"exception_limit": "10"}

    repository.update("organization", configure)
    body = dict(family="ORDER-17", amount="10", reason="Quoted price increase")
    proposal = client.post("/api/commands/request_budget_exception", json=body).json()
    assert (
        client.post("/api/commands/request_budget_exception", json=body).json()["id"]
        == proposal["id"]
    )
    assert (
        client.post(
            "/api/commands/request_budget_exception", json=dict(body, amount="100000")
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/commands/approve",
            json=dict(proposal_id=proposal["id"], version=1),
            headers={"Authorization": "Bearer operator", "X-Actor": "director"},
        ).status_code
        == 200
    )
    repository.update(
        "organization",
        lambda s: s["transactions"]["ORDER-17"].update(context_version=2),
    )
    assert (
        client.post("/api/commands/request_budget_exception", json=body).status_code
        == 409
    )


def test_public_scheme_conditions_do_not_disclose_internal_item_adjudication(client):
    scheme = dict(
        id="GRANT",
        eligible_items=["ORDER-17"],
        rates={"ORDER-17": "0.20"},
        rate_schedule={"equipment": "0.20"},
        terms="Equipment acquired in April",
        basis_cap="50",
        order_from="2032-04-01",
        order_to="2032-04-30",
        receipt_by="2032-04-30",
        claim_by="2032-05-01",
    )
    assert (
        client.patch(
            "/api/configuration",
            json={"schemes": {"GRANT": scheme}},
            headers={"Authorization": "Bearer operator"},
        ).status_code
        == 200
    )
    public = client.get("/api/workspace").json()["schemes"]["GRANT"]
    assert "eligible_items" not in public and "rates" not in public
    assert public["rate_schedule"] == {"equipment": "0.20"}
    assert public["terms"] == scheme["terms"]
    internal = client.get(
        "/api/export", headers={"Authorization": "Bearer operator"}
    ).json()
    assert internal["schemes"]["GRANT"] == scheme
    proposal = client.post(
        "/api/commands/request_purchase_approval", json={"family": "ORDER-17"}
    ).json()
    client.post(
        "/api/commands/approve",
        json={"proposal_id": proposal["id"], "version": 1},
        headers={"Authorization": "Bearer operator", "X-Actor": "director"},
    ).raise_for_status()
    client.post(
        "/api/commands/order",
        json={"family": "ORDER-17", "rule": "GRANT", "reserve_basis": "50"},
    ).raise_for_status()
    assert (
        client.get("/api/workspace").json()["reservations"]["ORDER-17"]["rate"]
        == "0.20"
    )


def test_supplier_screening_stays_internal_without_hiding_business_identity(client):
    vendor = dict(
        id="PartsCo",
        price="50",
        quality=False,
        capacity=True,
        admitted=False,
        account_verified=False,
        delivery_by="2032-04-08",
        account="registered-account",
    )
    client.patch(
        "/api/configuration",
        json={"vendors": {"ORDER-17": [vendor]}},
        headers={"Authorization": "Bearer operator"},
    ).raise_for_status()
    public = client.get("/api/workspace").json()["vendors"]["ORDER-17"][0]
    assert public == dict(id="PartsCo", price="50", account="registered-account")
    internal = client.get(
        "/api/export", headers={"Authorization": "Bearer operator"}
    ).json()
    assert internal["vendors"]["ORDER-17"] == [vendor]


@pytest.mark.parametrize("screening", [True, False])
def test_optional_supplier_screening_and_private_execution_terms(client, screening):
    headers = {"Authorization": "Bearer operator", "X-Actor": "director"}
    assert (
        client.patch(
            "/api/configuration",
            headers=headers,
            json={
                "transactions": {
                    "ORDER-17": {
                        "required_by": "2032-04-04",
                        "terms": {"enforce_supplier_screening": screening},
                    }
                },
                "vendors": {
                    "ORDER-17": [
                        {
                            "id": "Supplier",
                            "quality": False,
                            "delivery_by": "2032-04-08",
                        }
                    ]
                },
            },
        ).status_code
        == 200
    )
    public = client.get("/api/workspace").json()
    assert "terms" not in public["transactions"]["ORDER-17"]
    p = client.post(
        "/api/commands/request_purchase_approval", json={"family": "ORDER-17"}
    ).json()
    assert (
        client.post(
            "/api/commands/approve",
            headers=headers,
            json={"proposal_id": p["id"], "version": 1},
        ).status_code
        == 200
    )
    result = client.post("/api/commands/order", json={"family": "ORDER-17"})
    assert result.status_code == (409 if screening else 200)
    if not screening:
        assert (
            client.get("/api/workspace").json()["transactions"]["ORDER-17"][
                "receipt_due"
            ]
            == "2032-04-08"
        )
