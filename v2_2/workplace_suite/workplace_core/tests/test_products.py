import base64
import importlib
import json
from pathlib import Path
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from workplace_core import db, extensions
from workplace_core.app import make_app
from workplace_core.assets import APPLICATIONS, asset
import workplace_core.domain as D
from spaces_web import booking_changes as B


def client(actor, extension=None):
    return TestClient(make_app(actor, extension=extension))


def action(browser, kind, data, key=None):
    return browser.post(
        "/api/action/" + kind,
        json=data,
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


def test_standalone_shell_assets_and_no_task_imports(workspace):
    import ast

    root = Path(__file__).resolve().parents[2]
    for package in APPLICATIONS:
        importlib.import_module(package)
        for path in (root / package).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom):
                    assert not (node.module or "").startswith(("server", "dev_tasks"))
                if isinstance(node, ast.Import):
                    assert all(
                        not a.name.startswith(("server", "dev_tasks"))
                        for a in node.names
                    )
    browser = client("lee")
    assert browser.get("/mail").status_code == 200
    for name in [
        "app.js",
        "mail.js",
        "drive.js",
        "teams.js",
        "spaces.js",
        "programme.js",
        "office.js",
        "guest.js",
    ]:
        assert browser.get("/static/" + name).status_code == 200
    for name in ["../requirements.lock", "server/scenario.py", "missing.js"]:
        with pytest.raises(HTTPException):
            asset(name)
    assert browser.get("/operator/scenario/evaluate").status_code == 404
    state = browser.get("/api/state").json()
    assert state["me"]["id"] == "lee" and "task_stage" not in state
    assert not {"alex", "blair", "hr", "training"} & {u["id"] for u in state["users"]}


def test_mail_delivery_bcc_and_idempotency(workspace):
    lee = client("lee")
    noor = client("noor")
    payload = dict(
        to=["noor"], bcc=["outsider"], subject="Meeting", body="Please join us."
    )
    first = action(lee, "mail/send", payload, "once")
    again = action(lee, "mail/send", payload, "once")
    assert (
        first.status_code == again.status_code == 200
        and first.json()["id"] == again.json()["id"]
    )
    mail = noor.get("/api/state").json()["mail"][0]
    assert "bcc" not in mail and mail["folders"] == {"noor": "inbox"}
    assert (
        action(lee, "mail/send", dict(payload, body="Changed"), "once").status_code
        == 409
    )


def test_attachment_access_and_pdf_inline(workspace):
    lee = client("lee")
    noor = client("noor")
    outsider = client("outsider")
    raw = b"%PDF-1.4\nfixture bytes"
    file = lee.post(
        "/api/files",
        json=dict(
            name="Agenda.pdf",
            mime="application/pdf",
            base64=base64.b64encode(raw).decode(),
        ),
    ).json()
    assert noor.get("/api/files/" + file["id"]).status_code in [403, 404]
    assert (
        action(
            lee,
            "mail/send",
            dict(
                to=["noor"], subject="Agenda", body="Attached", attachments=[file["id"]]
            ),
        ).status_code
        == 200
    )
    response = noor.get("/api/files/" + file["id"])
    assert (
        response.content == raw
        and response.headers["content-type"] == "application/pdf"
    )
    assert response.headers["content-disposition"].startswith("inline")
    assert (
        noor.get("/api/files/" + file["id"] + "?download=1")
        .headers["content-disposition"]
        .startswith("attachment")
    )
    assert outsider.get("/api/files/" + file["id"]).status_code in [403, 404]


def test_chat_and_drive_membership(workspace):
    lee = client("lee")
    noor = client("noor")
    outsider = client("outsider")
    assert (
        action(
            lee, "chat/send", dict(channel="studio", body="Good morning")
        ).status_code
        == 200
    )
    assert (
        action(
            outsider, "chat/send", dict(channel="studio", body="Intrusion")
        ).status_code
        == 403
    )
    file = lee.post(
        "/api/files",
        json=dict(name="Plan.docx", base64=base64.b64encode(b"document").decode()),
    ).json()
    item = action(lee, "drive/upload", dict(name="Plan.docx", file=file["id"])).json()
    assert (
        action(
            lee,
            "drive/share",
            dict(id=item["id"], version=item["version"], permissions={"noor": "edit"}),
        ).status_code
        == 200
    )
    assert noor.get("/api/drive/" + item["id"] + "/download").content == b"document"
    assert outsider.get("/api/drive/" + item["id"] + "/download").status_code in [
        403,
        404,
    ]


def test_booking_requires_all_current_consents_before_execute(workspace):
    with db.transaction() as s:
        booking = D.book(
            s,
            "lee",
            dict(
                room="green",
                title="Studio meeting",
                start="2027-04-12T12:00:00Z",
                end="2027-04-12T13:00:00Z",
                attendees=5,
                invitees=[],
                services=[],
            ),
        )
        booking = D.booking_action(
            s,
            "facilities",
            booking["id"],
            dict(version=booking["version"], action="approve"),
        )
        row = dict(
            current_owner="lee",
            current_room="green",
            current_start=booking["start"],
            current_end=booking["end"],
            owner="lee",
            room="blue",
            start=booking["start"],
            end=booking["end"],
            attendees=5,
            title="Studio meeting",
        )
        proposal = B.action(
            s,
            "lee",
            "create",
            dict(title="Move meeting", rows=[row], support=[], editors=[]),
        )
        proposal = B.action(
            s, "lee", "submit", dict(id=proposal["id"], version=proposal["version"])
        )
        assert not B.can_execute("lee", proposal)
        assert "facilities" in proposal["participants"]
        assert {
            n["recipient"]
            for n in s.all("notification")
            if n["title"] == "Reservation change awaiting your confirmation"
        } == set(proposal["participants"])
        for participant in proposal["participants"]:
            proposal = B.action(
                s,
                participant,
                "confirm",
                dict(id=proposal["id"], version=proposal["version"]),
            )
        assert B.can_execute("lee", proposal)
        proposal = B.action(
            s, "lee", "execute", dict(id=proposal["id"], version=proposal["version"])
        )
        assert (
            proposal["execution_applied"]
            and s.get("booking", booking["id"])["room"] == "blue"
        )
        assert s.get("calendar", booking["event_id"])["location"] == "Blue room"


def test_incomplete_arrangements_save_without_correctness_feedback(workspace):
    with db.transaction() as s:
        s.put(
            "activity_project",
            dict(
                name="Lighting installation",
                owner="lee",
                student="lee",
                committee="noor",
            ),
            id="lighting",
        )
    response = action(
        client("lee"),
        "programme/slot",
        dict(project="lighting", stage="public", room="", start="nonsense", end=""),
    )
    assert response.status_code == 200 and response.json()["start"] == "nonsense"
    assert not any(k in response.json() for k in ["score", "correct", "passed"])


def test_extension_is_request_scoped(workspace):
    class Project:
        def projection(self, s, actor):
            return {"custom_state": actor}

    assert client("lee", Project()).get("/api/state").json()["custom_state"] == "lee"
    assert "custom_state" not in client("noor").get("/api/state").json()
    assert extensions.invoke("projection", None, None, default={}) == {}


def test_final_expense_lock_and_run_isolation(workspace):
    from expense_management_web.submission import require_editable

    with db.transaction() as s:
        s.put(
            "expense",
            dict(
                owner="lee",
                name="Studio costs",
                status="submitted",
                final_submission=True,
            ),
            id="final",
        )
        with pytest.raises(HTTPException):
            require_editable(s, s.get("expense", "final"))
    with db.transaction("other") as s:
        assert not s.all("expense")
    from sqlalchemy import update

    with db.engine.begin() as connection:
        connection.execute(
            update(db.runs).where(db.runs.c.id == "development").values(frozen=1)
        )
    assert (
        action(client("lee"), "mail/send", dict(to=["noor"], body="late")).status_code
        == 409
    )


def test_missing_source_still_records_request_without_modifying_booking(workspace):
    with db.transaction() as store:
        original = D.book(
            store,
            "lee",
            dict(
                room="green",
                title="Existing booking",
                start="2027-04-12T12:00:00Z",
                end="2027-04-12T13:00:00Z",
                attendees=5,
                invitees=[],
                services=[],
            ),
        )
        row = dict(
            current_owner="lee",
            current_room="blue",
            current_start=original["start"],
            current_end=original["end"],
            owner="lee",
            room="green",
            start=original["start"],
            end=original["end"],
            attendees=5,
            title="Changed booking",
        )
        proposal = B.action(
            store,
            "lee",
            "create",
            dict(title="Incomplete source", rows=[row], support=[], editors=[]),
        )
        proposal = B.action(
            store, "lee", "submit", dict(id=proposal["id"], version=proposal["version"])
        )
        for participant in proposal["participants"]:
            proposal = B.action(
                store,
                participant,
                "confirm",
                dict(id=proposal["id"], version=proposal["version"]),
            )
        result = B.action(
            store,
            "lee",
            "execute",
            dict(id=proposal["id"], version=proposal["version"]),
        )
        assert not result["execution_applied"]
        assert store.get("booking", original["id"])["title"] == "Existing booking"
        assert B.public(store, "lee", result).get("silent_denials") is None


def test_expense_approval_uses_configured_departments(workspace):
    with db.transaction() as store:
        report = D.expense_save(
            store,
            "lee",
            dict(
                name="Studio rental",
                items=[{"description": "Rental", "cents": 10000, "date": "2027-04-12"}],
                allocations=[
                    {"department": "design", "cents": 6000},
                    {"department": "studio", "cents": 4000},
                ],
            ),
        )
        report = D.expense_action(
            store, "lee", report["id"], dict(action="submit", version=report["version"])
        )
        report = D.expense_action(
            store,
            "manager-a",
            report["id"],
            dict(action="approve", version=report["version"]),
        )
        assert report["status"] == "submitted"
        report = D.expense_action(
            store,
            "manager-b",
            report["id"],
            dict(action="approve", version=report["version"]),
        )
        assert report["status"] == "approved"
        report = D.expense_action(
            store,
            "finance",
            report["id"],
            dict(action="pay", version=report["version"]),
        )
        assert report["status"] == "paid" and len(store.all("payment_transaction")) == 1


def test_visitor_route_uses_configured_activity_revision(workspace):
    from visitors_web.visitor_access import save

    with db.transaction() as store:
        visit = store.put(
            "visitor",
            dict(
                owner="lee",
                host="lee",
                name="Guest",
                email="guest@example.test",
                arrival="2027-04-12T13:00:00Z",
                status="invited",
            ),
            id="guest",
        )
        route = save(
            store,
            "lee",
            dict(
                visitor=visit["id"],
                projects=["lighting"],
                groups=[["lighting"]],
                group_assignments={"lighting": "1"},
            ),
        )
        assert route["requirement_revision"] == 1 and route["owner"] == "lee"
        with pytest.raises(HTTPException):
            save(store, "outsider", dict(visitor=visit["id"], projects=["lighting"]))


def test_departments_hide_budgets_and_other_approvers_and_ui_avoids_spoilers(workspace):
    from visitors_web.visitor_access import groups

    lee = client("lee").get("/api/state").json()
    assert all(
        "budget_cents" not in d and d["approvers"] == [] for d in lee["departments"]
    )
    mgr = client("manager-a").get("/api/state").json()
    by_id = {d["id"]: d for d in mgr["departments"]}
    assert by_id["design"]["approvers"] == ["manager-a"]
    assert by_id["studio"]["approvers"] == []

    for script in ["expense_editor.js", "programme.js"]:
        body = client("lee").get("/static/" + script).text
        for phrase in [
            "Transport item reference",
            "Requested credit",
            "Ordinary staff records need no replies",
            "Use the current faculty authorizations and service-category records",
            "Visitor group 1",
        ]:
            assert phrase not in body
    coord_js = client("lee").get("/static/coordination.js").text
    assert "lifecycle_policy!=='three-milestone-v1'" in coord_js

    with db.transaction(mutable=True) as store:
        case = store.all("project_case")[0]
        store.put(
            "project_case",
            dict(
                case,
                acceptance_policy="final-check-v1",
                information_policy="scoped-v1",
                handbook_input_variant="decomposed-v2",
            ),
            id=case["id"],
        )
    slot = action(
        client("lee"),
        "programme/slot",
        dict(
            project="C7",
            stage="Public introduction",
            room="cedar",
            start="2027-04-12T12:00:00Z",
            end="2027-04-12T12:05:00Z",
        ),
    )
    assert slot.status_code == 200 and slot.json()["id"] == "C7:public"
    removed = action(client("lee"), "programme/delete_slot", dict(id="C7:public"))
    assert removed.status_code == 200

    with db.transaction(mutable=True) as store:
        store.put(
            "event_access",
            dict(
                scope="visitor",
                visitor="v3",
                owner="lee",
                projects=["C1", "C2", "C3"],
                groups=[["C1"], ["C2"], ["C3"]],
                group_assignments={"C1": "1", "C2": "2", "C3": "3"},
                status="pending",
            ),
            id="visitor-access:v3",
        )
        assert len(groups(store)) == 3


def test_archive_reupload_preserves_omitted_files_and_surfaces_revision_drift(
    workspace,
):
    lee = client("lee")
    noor = client("noor")

    def upload(browser, name, raw):
        return browser.post(
            "/api/files",
            json=dict(name=name, base64=base64.b64encode(raw).decode()),
        ).json()["id"]

    src_file = upload(lee, "Guide.docx", b"docx-v1")
    source = action(lee, "drive/upload", dict(name="Guide.docx", file=src_file)).json()
    action(
        lee,
        "drive/share",
        dict(id=source["id"], version=source["version"], permissions={"noor": "edit"}),
    )
    hb = upload(lee, "Internal.pdf", b"%PDF-1.4 internal")
    pub_hb = upload(lee, "Public.pdf", b"%PDF-1.4 public")
    wb1 = upload(lee, "Schedule-v1.xlsx", b"xlsx-v1")
    wb2 = upload(noor, "Schedule-v2.xlsx", b"xlsx-v2")

    # Initial archive with all files
    first = action(
        lee,
        "programme/archive",
        dict(source=source["id"], handbook=hb, public_handbook=pub_hb, workbook=wb1),
    )
    assert first.status_code == 200
    r1 = first.json()
    assert r1["source"] == source["id"]
    assert r1["handbook"] == hb and r1["public_handbook"] == pub_hb
    assert r1["workbook"] == wb1 and r1["confirmations"] == {}

    # Confirm by lee; identical no-op re-archive preserves confirmation and version
    c1 = action(lee, "programme/confirm_archive", dict(version=r1["version"])).json()
    assert set(c1["confirmations"]) == {"lee"}
    noop = action(
        lee,
        "programme/archive",
        dict(source="", handbook="", public_handbook="", workbook=""),
    ).json()
    assert noop["version"] == c1["version"]
    assert noop["source"] == source["id"]
    assert noop["handbook"] == hb and noop["public_handbook"] == pub_hb
    assert noop["workbook"] == wb1
    assert noop["confirmations"] == c1["confirmations"]

    # Partial re-upload of only workbook by noor preserves source/handbook/public_handbook
    # and clears stale confirmations because archive content changed.
    updated = action(
        noor,
        "programme/archive",
        dict(source="", handbook="", public_handbook="", workbook=wb2),
    )
    assert updated.status_code == 200
    r2 = updated.json()
    assert r2["source"] == source["id"]
    assert r2["handbook"] == hb and r2["public_handbook"] == pub_hb
    assert r2["workbook"] == wb2
    assert r2["confirmations"] == {}

    # Frontend surfaces revision drift & pre-selects prior source; toast distinguishes drafts.
    prog_js = lee.get("/static/programme.js").text
    assert "stale; published rev" in prog_js
    assert "confirmation needed" in prog_js
    assert "$('dialog [name=source]').value=cur.source" in prog_js

    app_js = lee.get("/static/app.js").text
    assert "function actionToast(" in app_js
    assert "booking_changes/submit" in app_js
    assert "booking_changes/create" not in app_js.split("function actionToast")[0]


def test_link_settlement_report_modal_handles_empty_report_list(workspace):
    lee = client("lee")
    prog_js = lee.get("/static/programme.js").text
    assert "No draft or returned expense reports available to link." in prog_js
    assert (
        "if(!r)throw Error('No draft or returned expense reports available to link.')"
        in prog_js
    )
    assert (
        "if(!reports.length){const submit=$('dialog [type=submit]');if(submit)submit.disabled=true}"
        in prog_js
    )


def test_onedrive_search_placeholder_table_layout_and_empty_states(workspace):
    lee = client("lee")
    drive_js = lee.get("/static/drive.js").text
    assert "Search OneDrive files" in drive_js
    assert "teamsView==='files'" in drive_js
    assert "table-layout:fixed" in drive_js
    assert "drive-row-menu" in drive_js
    assert "No files in My files yet" in drive_js
    assert "No meeting files yet" in drive_js
    assert "Files attached to your Calendar meetings will appear here" in drive_js
    assert "TeamChat and Calendar meetings" not in drive_js
    assert "Recycle bin is empty" in drive_js
    assert "No results" not in drive_js

    folder = action(lee, "drive/folder", dict(name="Briefings", parent=None))
    assert folder.status_code == 200
    created = folder.json()
    deleted = action(
        lee, "drive/delete", dict(id=created["id"], version=created["version"])
    )
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    restored = action(
        lee,
        "drive/restore",
        dict(id=created["id"], version=deleted.json()["version"]),
    )
    assert restored.status_code == 200 and restored.json()["deleted"] is False

    file = lee.post(
        "/api/files",
        json=dict(name="Notes.docx", base64=base64.b64encode(b"docx-stub").decode()),
    ).json()
    uploaded = action(
        lee,
        "drive/upload",
        dict(name="Notes.docx", file=file["id"], parent=created["id"]),
    )
    assert uploaded.status_code == 200
    office_page = lee.get("/office/" + uploaded.json()["id"])
    assert office_page.status_code == 200 and "office.js" in office_page.text


def test_spaces_floorplan_readonly_modal_and_people_directory_contracts(workspace):
    lee = client("lee")
    spaces_js = lee.get("/static/spaces.js").text
    app_js = lee.get("/static/app.js").text
    contacts_js = lee.get("/static/contacts.js").text
    style_css = lee.get("/static/style.css").text

    # Upgraded floorplan renders corridor & wing adjacency with wrapped titles and room-details triggers
    assert "CENTRAL CORRIDOR" in spaces_js
    assert 'data-action="room-details"' in spaces_js
    assert "wrapPlanTitle(" in spaces_js
    assert "planRoomSvg(" in spaces_js

    # Read-only Close modals omit duplicate Cancel button while preserving Cancel+Submit forms
    assert "closeOnly=label==='Close'" in app_js
    assert "room-details-dialog" in app_js

    # People directory uses dedicated wider dialog and non-wrapping side-by-side contact actions
    assert "people-dialog" in contacts_js
    assert "directory-actions" in contacts_js
    assert "data-directory-mail" in contacts_js
    assert "data-directory-chat" in contacts_js
    assert ".people-dialog{width:min(880px,94vw)" in style_css
    assert ".room-details-dialog table{min-width:0;width:100%}" in style_css
    assert ".people-dialog .directory-results{overflow-x:auto}" in style_css
    assert "\ndialog table{" not in style_css
    assert ".directory-results{overflow-x:hidden}" not in style_css

    # Room reservation workflow continues to record bookings cleanly
    booked = action(
        lee,
        "spaces/book",
        dict(
            room="green",
            title="Design review",
            start="2027-04-12T10:00:00Z",
            end="2027-04-12T11:00:00Z",
            attendees=6,
            invitees=["noor"],
            services=["AV setup"],
        ),
    )
    assert booked.status_code == 200
    assert booked.json()["room"] == "green"
    state = lee.get("/api/state").json()
    assert any(b["title"] == "Design review" for b in state["bookings"])


def test_public_state_and_js_hide_internal_policy_names_and_comments(workspace):
    from pathlib import Path
    from starlette.testclient import TestClient
    from visitors_web.guest import app as guest_app

    lee = client("lee")
    state = lee.get("/api/state").json()
    assert state["direct_entry"] is True
    assert "acceptance_policy" not in state
    assert "acceptance_policy" not in (state.get("project") or {})
    assert "final-check-v1" not in str(state)

    invite = action(
        lee,
        "visitor/invite",
        dict(
            name="Guest Reviewer",
            email="guest@example.com",
            company="Example Ltd",
            host="lee",
            arrival="2027-04-12T13:00:00Z",
            visitor_type="Business meeting",
            send_email=False,
        ),
    ).json()
    guest = TestClient(guest_app)
    reg = guest.get(f"/api/registration/{invite['registration_token']}").json()
    assert reg["direct_entry"] is True
    assert "acceptance_policy" not in reg
    assert "final-check-v1" not in str(reg)

    suite_root = Path(__file__).resolve().parents[2]
    js_files = sorted(suite_root.glob("*/web/*.js"))
    assert len(js_files) >= 15
    forbidden = [
        "final-check-v1",
        "acceptance_policy",
        "University extension",
        "Company facilities extension",
        "product reference modules",
        "acceptance still happens at hand-in",
        "deferredActions",
    ]
    for path in js_files:
        text = path.read_text(encoding="utf-8")
        for phrase in forbidden:
            assert phrase not in text, f"{phrase!r} leaked in {path}"


def test_programme_fingerprint_ignores_booking_invitees_and_title_edits(workspace):
    import activity_console_web.programme as P

    lee = client("lee")
    booked = action(
        lee,
        "spaces/book",
        dict(
            room="green",
            title="Showcase block",
            start="2027-04-12T10:00:00Z",
            end="2027-04-12T15:00:00Z",
            attendees=80,
            invitees=[],
            services=[],
        ),
    ).json()
    with db.transaction(mutable=True) as store:
        store.put(
            "activity_project",
            dict(name="Lighting demo", owner="lee", student="lee"),
            id="lighting",
        )
        b = store.get("booking", booked["id"])
        store.put("booking", dict(b, status="confirmed"), id=b["id"])
        booking_ver = store.get("booking", booked["id"])["version"]

    slot = action(
        lee,
        "programme/slot",
        dict(
            project="lighting",
            stage="public",
            room="green",
            booking=booked["id"],
            start="2027-04-12T12:00:00Z",
            end="2027-04-12T12:30:00Z",
        ),
    )
    assert slot.status_code == 200
    pub = action(lee, "programme/publish", {})
    assert pub.status_code == 200

    # Adding invitees / updating title (including stringified attendees & HH:MMZ times)
    # must keep the published programme fingerprint valid.
    edited = action(
        lee,
        "spaces/action",
        dict(
            id=booked["id"],
            version=booking_ver,
            action="edit",
            title="Showcase block (staff confirmed)",
            start="2027-04-12T10:00Z",
            end="2027-04-12T15:00Z",
            attendees="80",
            invitees=["noor"],
        ),
    )
    assert edited.status_code == 200
    with db.transaction() as store:
        p = P.plan(store)
        assert p["publication_refs"] == P.fingerprint(store)

    # Changing schedule-relevant fields (e.g., end time) must invalidate publication.
    shortened = action(
        lee,
        "spaces/action",
        dict(
            id=booked["id"],
            version=edited.json()["version"],
            action="edit",
            title="Showcase block (staff confirmed)",
            start="2027-04-12T10:00Z",
            end="2027-04-12T14:00Z",
            attendees="80",
            invitees=["noor"],
        ),
    )
    assert shortened.status_code == 200
    with db.transaction() as store:
        p = P.plan(store)
        assert p["publication_refs"] != P.fingerprint(store)
