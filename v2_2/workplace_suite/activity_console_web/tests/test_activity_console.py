"""Unit tests for Activity Console projection and frontend contracts."""

import re
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from workplace_core import db, extensions
from workplace_core.app import make_app


@pytest.fixture
def ac_workspace(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    monkeypatch.setattr(db, "engine", engine)
    db.meta.create_all(engine)
    token = extensions.bind(None)
    with engine.begin() as connection:
        connection.execute(
            insert(db.runs).values(
                id="development",
                revision=0,
                clock="2027-04-12T09:00:00+00:00",
                frozen=0,
            )
        )
        store = db.Store(connection, "development")
        for actor, role, department in [
            ("lee", [], "design"),
            ("noor", [], "studio"),
            ("facilities", ["facilities"], "operations"),
            ("manager-a", ["department_approver"], "design"),
            ("manager-b", ["department_approver"], "studio"),
        ]:
            store.put(
                "user",
                dict(
                    name=actor.title(),
                    email=actor + "@example.test",
                    department=department,
                    roles=role,
                ),
                id=actor,
            )
        for department, label, approvers in [
            ("design", "Design faculty", ["manager-a"]),
            ("studio", "Studio faculty", ["manager-b"]),
            ("operations", "Operations", ["facilities"]),
        ]:
            store.put(
                "department",
                dict(name=label, approvers=approvers, budget_cents=100000),
                id=department,
            )
        store.put(
            "project_case",
            dict(
                phase="initial",
                date="2027-04-12",
                editors=["lee", "noor"],
                principals={
                    "primary": "lee",
                    "secondary": "noor",
                    "primary_approver": "manager-a",
                    "secondary_approver": "manager-b",
                },
                acceptance_policy="final-check-v1",
                information_policy="scoped-v1",
                booking_change_forms=True,
                project_name="Studio open day",
                guest_start="2027-04-12T13:00:00Z",
                guest_end="2027-04-12T15:00:00Z",
                schedule_revision=1,
                requirement_revision=1,
                closures=[],
                programme_entry="room-time-v1",
            ),
            id="studio-day",
        )
    yield engine
    extensions.reset(token)
    engine.dispose()


def test_projection_keeps_decomposed_slots_isolated_without_leaking_metadata(
    ac_workspace,
):
    lee = TestClient(make_app("lee"))
    noor = TestClient(make_app("noor"))

    # Regular scoped mode projects only id, name, owner (never title/description).
    with db.transaction(mutable=True) as store:
        store.put(
            "activity_project",
            dict(
                name="Solar canopy prototype",
                title="Private solar title",
                description="Rooftop solar panel model",
                owner="lee",
            ),
            id="C1",
        )
        store.put(
            "activity_project",
            dict(
                name="Robotics bench",
                title="Private robotics title",
                description="Confidential actuator specs",
                owner="noor",
            ),
            id="E1",
        )
    state = lee.get("/api/state").json()
    c1 = next(p for p in state["activity_projects"] if p["id"] == "C1")
    assert c1 == {"id": "C1", "name": "Solar canopy prototype", "owner": "lee"}
    assert "title" not in c1 and "description" not in c1

    # Decomposed mode strictly returns synthetic {id, name: "Slot ...", owner} for all 16 slots
    # for every actor, never reading or leaking title/description/name from activity_project rows.
    with db.transaction(mutable=True) as store:
        case = store.all("project_case")[0]
        store.put(
            "project_case",
            dict(case, handbook_input_variant="decomposed-v2"),
            id=case["id"],
        )
        store.put(
            "activity_project",
            dict(name="Slot C2", owner="lee"),
            id="C2",
        )
    expected = {
        **{f"C{i}": {"id": f"C{i}", "name": f"Slot C{i}", "owner": "lee"} for i in range(1, 9)},
        **{f"E{i}": {"id": f"E{i}", "name": f"Slot E{i}", "owner": "noor"} for i in range(1, 9)},
    }
    for client in (lee, noor):
        decomposed = client.get("/api/state").json()["activity_projects"]
        by_id = {p["id"]: p for p in decomposed}
        assert by_id == expected
        for entry in decomposed:
            assert set(entry.keys()) == {"id", "name", "owner"}
            assert entry["name"] == f"Slot {entry['id']}"
            assert "title" not in entry
            assert "description" not in entry


def test_programme_js_action_hierarchy_labels_coeditor_search_and_offline(
    ac_workspace,
):
    browser = TestClient(make_app("lee"))
    js = browser.get("/static/programme.js").text

    # Uniformly readable, non-collapsed action groups without stage-based workflow coaching
    assert "ac-action-hub" in js
    assert "Review &amp; publish" in js
    assert "Archive &amp; settlement" in js
    assert "data-ac-later" not in js
    assert "ac-disclosure" not in js
    assert "isCloseout" not in js

    # Review status pill distinguishes unpublished drafts ahead of the last published revision
    assert "p.published_revision===rev" in js
    assert "Draft rev ${esc(rev)} (last published: rev ${esc(p.published_revision)})" in js

    # All 11 lifecycle actions remain present with original data attributes
    for attr in [
        "data-add-slot",
        "data-add-material",
        'data-programme="request_review"',
        'data-programme="confirm"',
        'data-programme="request_budget"',
        'data-programme="publish"',
        'data-programme="access"',
        'data-programme="link"',
        'data-programme="cost"',
        'data-programme="archive"',
        'data-programme="confirm_archive"',
    ]:
        assert attr in js

    # Project dropdown label enrichment and co-editor search enhancement
    assert "function projectDisplayLabel(" in js
    assert "data-coeditor-search" in js
    assert "function enhanceBookingChangeDialog(" in js

    # Strictly offline: no external HTTP/HTTPS references
    assert not re.search(r"https?://", js)


def test_confirm_joint_costs_modal_empty_state_and_populated_state(ac_workspace):
    browser = TestClient(make_app("lee"))
    js = browser.get("/static/programme.js").text

    # Locate the op==='cost' handler block and verify both empty-state and populated contracts.
    start = js.index("if(op==='cost'){")
    end = js.index("if(op==='link'){", start)
    cost_block = js[start:end]

    assert "(S.expenses||[]).filter(r=>r.project_id&&r.status!=='deleted')" in cost_block
    assert "No settlement reports are linked yet." in cost_block
    assert "Link a settlement report first" not in js
    assert "choose('Linked report','report',reports)" in cost_block
    assert "if(!r){" in cost_block
    assert "throw Error(emptyMsg)" in cost_block
    assert "act('project/confirm_cost',{report:r.id,version:r.version})" in cost_block
    assert (
        "if(!reports.length){const submit=$('dialog [type=submit]');if(submit)submit.disabled=true}"
        in cost_block
    )

    # Empty state: no linked settlement reports in /api/state.
    state_empty = browser.get("/api/state").json()
    linked_empty = [
        r for r in state_empty["expenses"] if r.get("project_id") and r.get("status") != "deleted"
    ]
    assert linked_empty == []

    # Unlinked draft and deleted linked reports must still yield 0 confirmable linked reports.
    with db.transaction(mutable=True) as store:
        store.put(
            "expense",
            dict(
                owner="lee",
                name="Unlinked draft",
                status="draft",
                items=[],
                allocations=[],
                approvals=[],
                total_cents=5000,
            ),
            id="exp-unlinked",
        )
        store.put(
            "expense",
            dict(
                owner="lee",
                name="Deleted linked report",
                status="deleted",
                project_id="studio-day",
                items=[],
                allocations=[],
                approvals=[],
                total_cents=8000,
            ),
            id="exp-deleted",
        )
    state_still_empty = browser.get("/api/state").json()
    linked_still_empty = [
        r
        for r in state_still_empty["expenses"]
        if r.get("project_id") and r.get("status") != "deleted"
    ]
    assert linked_still_empty == []

    # Populated state: active linked settlement report appears with required confirmation metadata.
    with db.transaction(mutable=True) as store:
        store.put(
            "expense",
            dict(
                owner="lee",
                name="Joint open day settlement",
                status="draft",
                project_id="studio-day",
                items=[
                    {
                        "id": "i1",
                        "description": "AV support",
                        "cents": 120000,
                        "date": "2027-04-12",
                    }
                ],
                allocations=[
                    {"department": "design", "cents": 80000},
                    {"department": "studio", "cents": 40000},
                ],
                approvals=[],
                total_cents=120000,
            ),
            id="exp-linked",
        )
    state_populated = browser.get("/api/state").json()
    linked_populated = [
        r
        for r in state_populated["expenses"]
        if r.get("project_id") and r.get("status") != "deleted"
    ]
    assert len(linked_populated) == 1
    rep = linked_populated[0]
    assert rep["id"] == "exp-linked"
    assert rep["name"] == "Joint open day settlement"
    assert rep["version"] == 1
    assert rep["total_cents"] == 120000
    assert len(rep["allocations"]) == 2


def test_sibling_modals_guard_empty_selects_and_missing_records(ac_workspace):
    browser = TestClient(make_app("lee"))
    js = browser.get("/static/programme.js").text

    # Project materials empty own-project guard
    assert "No project slots assigned to you are available yet." in js
    # Schedule stage empty own-project / room guard
    assert "No project slots assigned to you are available to schedule." in js
    assert "No rooms available to schedule." in js
    # Edit slot allows saving empty room/booking references (matching actions.py)
    slot_start = js.index("if(b.dataset.slotProject){")
    slot_end = js.index("if(b.dataset.checkinProject)", slot_start)
    slot_block = js[slot_start:slot_end]
    assert "submit.disabled=true" not in slot_block
    assert "throw Error(" not in slot_block
    assert "const target=f.get(key)??'';" in slot_block
    # Start / complete slot missing-record guard
    assert "if(!r)throw Error('Stage slot not found')" in js
    # File archive empty OneDrive fallback option + existing source pre-selection preserved
    assert "No source files in OneDrive yet" in js
    assert "$('dialog [name=source]').value=cur.source" in js
    # Confirm archive empty-archive guard + empty-files fallback
    assert "if(!r)throw Error('Upload the archive first')" in js
    assert "No archived files uploaded yet." in js
    # Link settlement report empty-state guard (PR #69 contract)
    assert "No draft or returned expense reports available to link." in js

    # Visitor access record keeps route fields visible and submit enabled even when S.visitors is empty,
    # and never coaches cross-app workflow order.
    access_start = js.index("if(op==='access'){")
    access_end = js.index("await act('programme/'+op", access_start)
    access_block = js[access_start:access_end]
    assert "Invite a visitor in the Visitors app first" not in js
    assert "submit.disabled=true" not in access_block
    assert "throw Error(" not in access_block
    assert 'name="group-${p.id}"' in access_block
    assert "visitor:f.get('visitor')||''" in access_block
    # Unassigned visitor prefill must scope to the current actor (r.owner===S.me.id)
    # so one role's unassigned route is never prefilled into another role's form.
    assert "(!r.visitor&&r.owner===S.me.id)" in access_block

    # Backend preserves empty-form no-op and unassigned route recording under final-check-v1.
    empty_res = browser.post(
        "/api/action/programme/access",
        json={
            "visitor": "",
            "projects": [],
            "group_assignments": {"C1": ""},
            "groups": [],
        },
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert empty_res.status_code == 200
    assert empty_res.json() == {"saved": False, "reason": "empty_form"}

    unassigned_res = browser.post(
        "/api/action/programme/access",
        json={
            "visitor": "",
            "projects": ["C1"],
            "group_assignments": {"C1": "1"},
            "groups": [["C1"]],
        },
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert unassigned_res.status_code == 200
    assert unassigned_res.json()["id"] == "visitor-access:unassigned:lee"
    assert unassigned_res.json()["visitor"] == ""
    assert unassigned_res.json()["groups"] == [["C1"]]

    # Verify with a second actor (noor) that:
    # 1) When only lee has an unassigned route, noor's form loads empty (no cross-actor prefill).
    # 2) When both lee and noor have unassigned routes, noor's form loads only noor's own route.
    noor = TestClient(make_app("noor"))
    noor_state = noor.get("/api/state").json()
    noor_rows = noor_state["access_requests"]
    assert any(r["id"] == "visitor-access:unassigned:lee" and r["owner"] == "lee" for r in noor_rows)
    # Mirror the exact JS lookup for vid="" under noor: must NOT match lee's row
    assert next(
        (r for r in noor_rows if r["scope"] == "visitor" and not r.get("visitor") and r["owner"] == "noor"),
        None,
    ) is None

    noor_res = noor.post(
        "/api/action/programme/access",
        json={
            "visitor": "",
            "projects": ["E1"],
            "group_assignments": {"E1": "2"},
            "groups": [["E1"]],
        },
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert noor_res.status_code == 200
    assert noor_res.json()["id"] == "visitor-access:unassigned:noor"
    noor_rows_both = noor.get("/api/state").json()["access_requests"]
    matched = next(
        (r for r in noor_rows_both if r["scope"] == "visitor" and not r.get("visitor") and r["owner"] == "noor"),
        None,
    )
    assert matched is not None
    assert matched["id"] == "visitor-access:unassigned:noor"
    assert matched["group_assignments"]["E1"] == "2"
