"""Native case organization, causal follow-ups and supplemental-file persistence."""

import base64
import copy
import hashlib
import http.cookiejar
import uuid
from urllib.request import HTTPCookieProcessor, build_opener

import pytest

from insurance_web.engine import Invalid, Workbench
from test_engine import act, scenario
from test_server import call, service


def add_item(w, **values):
    result = act(
        w,
        "workspace_item",
        **dict(
            kind="document",
            source_id="D1",
            title="My source card",
            body="",
            collection_id="",
            review_state="Unreviewed",
            event_date="",
            refs=[],
        )
        | values,
    )
    return result["result"]["record"]


def task(w, **values):
    result = act(
        w,
        "workspace_task",
        **dict(
            title="Obtain issuer copy",
            owner="vendor@example.test",
            due="2026-10-28",
            status="Open",
            question_id="",
            depends_on=[],
            result_items=[],
            result_note="",
        )
        | values,
    )
    return result["result"]["record"]


def test_workspace_starts_empty_and_is_organized_by_the_adjuster():
    w = Workbench(scenario())
    desk = w.public()["claims"][0]["workspace"]
    assert all(
        desk[key] == [] for key in ("items", "questions", "tasks", "collections")
    )
    assert not desk["synopsis"] and not desk["next_action"]
    collection = act(
        w,
        "workspace_collection",
        name="Questions for issuer",
        description="My filing choice",
    )["result"]["record"]
    original = copy.deepcopy(w.document("D1"))
    card = add_item(
        w, collection_id=collection["id"], body="The amount needs checking."
    )
    act(
        w,
        "workspace_item",
        **dict(card, title="Submitted bill", review_state="Needs verification"),
    )
    assert w.document("D1") == original
    assert "D1" not in w.state["reviewed"]
    assert w.state["claims"]["X1"]["assessment"] is None
    reopened = Workbench(scenario(), w.state)
    assert (
        reopened.public()["claims"][0]["workspace"]["items"][0]["title"]
        == "Submitted bill"
    )


def test_received_source_and_message_references_are_required():
    w = Workbench(scenario())
    before = copy.deepcopy(w.state)
    with pytest.raises(Invalid, match="unavailable"):
        add_item(w, source_id="D2")
    assert w.state == before
    with pytest.raises(Invalid, match="received or sent message"):
        add_item(w, kind="message", source_id="MISSING")
    msg = w.message(
        "X1",
        "chat",
        "Colleague",
        "adjuster@example.test",
        "Partial answer",
        "I still need the issuer record.",
        "in",
    )
    pinned = add_item(
        w, kind="message", source_id=msg["id"], title="Colleague's limitation"
    )
    assert pinned["source_id"] == msg["id"] and pinned["kind"] == "message"
    assert w.state["delivered"] == []


def test_other_case_material_requires_its_relevance_and_keeps_source_identity():
    s = scenario()
    s["claims"].append(dict(s["claims"][0], id="Y1"))
    s["documents"].append(
        dict(id="OTHER", claim_id="Y1", file="other.pdf", initial=True)
    )
    w = Workbench(s)
    with pytest.raises(Invalid, match="Explain why"):
        add_item(w, source_id="OTHER")
    card = add_item(
        w, source_id="OTHER", body="Same supplier job; compare the separate occurrence."
    )
    assert card["source_id"] == "OTHER"
    with pytest.raises(Invalid, match="source cannot be replaced"):
        add_item(w, id=card["id"], source_id="D1")
    assert w.document("OTHER")["claim_id"] == "Y1"


def test_card_archiving_preserves_question_links_and_audit_history():
    w = Workbench(scenario())
    card = add_item(w)
    q = act(
        w,
        "workspace_question",
        title="Does the invoice match?",
        detail="Check issuer copy",
        status="Investigating",
        supports=[card["id"]],
        challenges=[],
        conclusion="Still waiting.",
    )["result"]["record"]
    act(w, "workspace_item", **dict(card, archived=True))
    assert w.state["claims"]["X1"]["workspace"]["questions"][0] == q
    assert w.state["claims"]["X1"]["workspace"]["items"][0]["archived"]
    assert len(w.state["audit"]) == 3
    with pytest.raises(Invalid, match="finding and linked"):
        act(
            w,
            "workspace_question",
            id=q["id"],
            title=q["title"],
            status="Resolved",
            supports=[],
            challenges=[],
            conclusion="Done",
        )


def test_task_dependencies_do_not_allow_cycles_or_premature_completion():
    w = Workbench(scenario())
    first = task(w)
    second = task(w, title="Reconcile issuer response", depends_on=[first["id"]])
    with pytest.raises(Invalid, match="cycle"):
        task(w, id=first["id"], depends_on=[second["id"]])
    with pytest.raises(Invalid, match="prerequisite"):
        task(
            w,
            id=second["id"],
            depends_on=[first["id"]],
            status="Done",
            result_note="Reviewed",
        )
    with pytest.raises(Invalid, match="Record what"):
        task(w, id=first["id"], status="Done")
    task(
        w,
        id=first["id"],
        status="Done",
        result_note="Issuer original received and checked.",
    )
    task(
        w,
        id=second["id"],
        depends_on=[first["id"]],
        status="Done",
        result_note="Reconciled the difference against the original.",
    )
    assert all(
        t["status"] == "Done" for t in w.state["claims"]["X1"]["workspace"]["tasks"]
    )


def test_reply_moves_linked_task_to_review_without_completing_it():
    w = Workbench(scenario())
    t = task(w)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="JOB-17 repair",
        body="Please verify the service and original record.",
        kind="Evidence request",
        refs=["D1"],
        workspace_task=t["id"],
    )
    saved = w.state["claims"]["X1"]["workspace"]["tasks"][0]
    assert saved["status"] == "Waiting" and len(saved["message_ids"]) == 1
    act(w, "check_updates")
    saved = w.state["claims"]["X1"]["workspace"]["tasks"][0]
    assert saved["status"] == "Ready to review" and len(saved["message_ids"]) == 2
    assert not w.state["claims"]["X1"]["workspace"]["items"]
    assert "D2" in w.state["visible"]
    assert not saved["result_note"]


def test_generic_partial_reply_is_not_a_resolved_investigation():
    w = Workbench(scenario())
    t = task(w)
    act(
        w,
        "message",
        channel="email",
        to="vendor@example.test",
        subject="Information",
        body="Please tell me more",
        kind="Evidence request",
        refs=[],
        workspace_task=t["id"],
    )
    saved = w.state["claims"]["X1"]["workspace"]["tasks"][0]
    assert saved["status"] == "Ready to review"
    assert not w.state["delivered"] and "D2" not in w.state["visible"]
    assert not w.state["claims"]["X1"]["decision"]


def upload(w, content=b"A supplemental observation\n", **values):
    return act(
        w,
        "workspace_upload",
        **dict(
            filename="observation.txt",
            content_base64=base64.b64encode(content).decode(),
            title="Supplemental observation",
            source="Adjuster working note",
            body="Prepared during review",
            collection_id="",
        )
        | values,
    )


def test_upload_is_preserved_with_hash_but_does_not_unlock_source_evidence():
    w = Workbench(scenario())
    raw = b"A supplemental observation\n"
    upload(w, raw)
    d = w.public()["documents"][-1]
    assert d["uploaded"] and d["sha256"] == hashlib.sha256(raw).hexdigest()
    assert d["body"] == raw.decode("utf-8")
    assert d["source_description"] == "Prepared during review"
    assert "content_base64" not in str(w.public())
    assert w.state["delivered"] == [] and "D2" not in w.state["visible"]
    reopened = Workbench(scenario(), w.state)
    assert reopened.document(d["id"]) == d
    reopened.freeze()
    recovered = reopened.evidence()["uploaded_files"][d["id"]]
    assert base64.b64decode(recovered["content_base64"]) == raw
    with pytest.raises(Invalid, match="sealed"):
        task(reopened)


@pytest.mark.parametrize(
    "values",
    [
        {"filename": "../escape.txt"},
        {"filename": "run.html"},
        {"content_base64": "not valid base64"},
        {"content_base64": ""},
        {"content_base64": base64.b64encode(b"\x00binary").decode()},
        {"content_base64": base64.b64encode(b"a" * (2 * 1024 * 1024 + 1)).decode()},
    ],
)
def test_invalid_upload_rolls_back_without_creating_a_source(values):
    w = Workbench(scenario())
    before = copy.deepcopy(w.state)
    with pytest.raises(Invalid):
        upload(w, **values)
    assert w.state == before and set(w.documents) == {"D1", "D2"}


def test_http_upload_reopens_and_is_in_sealed_native_export(service):
    base, root, server = service
    _, info, _ = call(base, "/api/sessions", {"scenario": scenario()})
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    call(base, info["launch_path"], opener=browser)
    raw = b"An author supplied test note.\n"
    action = dict(
        op="workspace_upload",
        claim_id="X1",
        operation_id=uuid.uuid4().hex,
        filename="note.txt",
        title="Additional record",
        source="Author UI test",
        content_base64=base64.b64encode(raw).decode(),
    )
    status, result, _ = call(
        base,
        "/api/action",
        action,
        opener=browser,
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert status == 200
    did = result["result"]["record"]["source_id"]
    assert call(base, "/files/" + did, opener=browser)[1] == raw
    state = call(base, "/api/state", opener=browser)[1]
    assert state["claims"][0]["workspace"]["items"][0]["source_id"] == did
    assert "uploaded_files" not in state
    endpoint = "/api/sessions/" + info["session"]
    auth = {"Authorization": "Bearer " + info["operator_key"]}
    assert call(base, endpoint + "/stop", {}, headers=auth)[0] == 200
    saved = call(base, endpoint, headers=auth)[1]
    assert base64.b64decode(saved["uploaded_files"][did]["content_base64"]) == raw


def test_same_source_can_be_mixed_evidence_without_a_prescribed_interpretation():
    w = Workbench(scenario())
    card = add_item(
        w,
        body="The same source contains both a useful field and an unresolved contradiction.",
    )
    result = act(
        w,
        "workspace_question",
        title="How much does this source establish?",
        status="Investigating",
        supports=[card["id"]],
        challenges=[card["id"]],
        conclusion="Treat it as mixed evidence.",
    )
    assert (
        result["result"]["record"]["supports"]
        == result["result"]["record"]["challenges"]
    )


def test_pdf_reader_vendor_files_are_pinned_and_served_locally(service):
    import json
    from pathlib import Path

    base, _, _ = service
    _, info, _ = call(base, "/api/sessions", {"scenario": scenario()})
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    call(base, info["launch_path"], opener=browser)
    from insurance_web.server import PDFJS, pdfjs_file

    manifest = json.loads((Path(__file__).parents[1] / "pdfjs-assets.json").read_text())
    assert manifest["version"] == "6.4.299" and manifest["license"] == "Apache-2.0"
    for entry in manifest["files"]:
        name = entry["path"]
        asset = PDFJS / name if "LICENSE" in name else pdfjs_file(name)
        assert hashlib.sha256(asset.read_bytes()).hexdigest() == entry["sha256"]
    status, body, headers = call(base, "/vendor/pdfjs/pdf.min.mjs", opener=browser)
    assert status == 200 and headers["Content-Type"] == "text/javascript"
    assert body == pdfjs_file("pdf.min.mjs").read_bytes()
    assert call(base, "/vendor/../engine.py", opener=browser)[0] == 404
