"""Exercise the adapter against the existing MailHub HTTP implementation."""

import copy
from http.cookiejar import CookieJar
import json
from pathlib import Path
import socket
import threading
import time
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

import pytest

pytest.importorskip("mcp")
import uvicorn

from insurance_web.engine import Workbench
from insurance_web.mail_exchange import MailExchange
from mailhub_web.backend.app.main import app
from test_customer_notices import with_incoming_notices
from test_engine import act, scenario
from test_structured_settlement import proposal


@pytest.fixture(scope="module")
def mailhub():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="on"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not server.started and time.monotonic() < deadline:
        thread.join(0.01)
    assert server.started
    yield "http://127.0.0.1:" + str(sock.getsockname()[1])
    server.should_exit = True
    thread.join(5)
    sock.close()


def test_native_mailhub_send_releases_only_requested_evidence(mailhub, tmp_path):
    s = scenario()
    s["documents"][0].update(filename="one.pdf", mime="application/pdf")
    s["documents"][1].update(filename="two.pdf", mime="application/pdf")
    w = Workbench(s)
    (tmp_path / "one.pdf").write_bytes(b"%PDF-one")
    (tmp_path / "two.pdf").write_bytes(b"%PDF-two")
    record = dict(
        mailbox="insurance-exchange-test",
        assets=str(tmp_path),
        mail_cursor=0,
        mail_mirrored=[],
    )
    bridge = MailExchange(mailhub, mailhub, "http://127.0.0.1:8765")
    bridge.seed(record, w)
    try:
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            dict(
                to="vendor@example.test",
                subject="CLM-TEST-1 / JOB-17 repair",
                body="Please confirm the completed service and current diagnostic.",
                attachments=[],
            ),
        )
        bridge.ingest(record, w)
        assert "D2" not in w.state["visible"]
        assert len([m for m in w.state["messages"] if m["direction"] == "out"]) == 1
        act(w, "check_updates")
        assert "D2" in w.state["visible"]
        bridge.mirror(record, w)
        mailbox = bridge.request(record, "GET", "/api/mail/state")
        incoming = [m for m in mailbox["mail"]["emails"] if m["folder"] == "inbox"]
        assert len(incoming) == 1
        assert incoming[0]["attachments"][0]["name"] == "two.pdf"
        assert incoming[0]["attachments"][0]["url"].startswith(
            "data:application/pdf;base64,"
        )
        before = copy.deepcopy(w.state)
        bridge.ingest(record, w)
        bridge.mirror(record, w)
        assert w.state == before
        assert (
            len(bridge.request(record, "GET", "/api/mail/state")["mail"]["emails"]) == 2
        )
        assert (
            bridge.request(record, "GET", "/api/mail/state")["enable_notifications"]
            is True
        )
    finally:
        bridge.release(record)


def test_mailhub_client_sends_a_canonical_claim_notice(mailhub, tmp_path):
    workbench = Workbench(scenario())
    record = dict(
        mailbox="insurance-notice-alias",
        assets=str(tmp_path),
        mail_cursor=0,
        mail_mirrored=[],
    )
    bridge = MailExchange(mailhub, mailhub, "http://127.0.0.1:8765")
    bridge.seed(record, workbench)
    try:
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            {
                "to": "Customer <CUSTOMER@EXAMPLE.TEST>",
                "subject": "CLM‑TEST‑1 statement",
                "body": "<I dispute that assessment>",
            },
        )
        bridge.ingest(record, workbench)
        [sent] = [m for m in workbench.state["messages"] if m["direction"] == "out"]
        assert sent["kind"] == "Customer notice"
        assert sent["claim_id"] == "X1"
        assert sent["to"] == "customer@example.test"
        assert sent["body"] == "<I dispute that assessment>"
        [row] = record["mail_egress"]["events"]
        [receipt] = row["imports"]
        assert receipt["status"] == "imported"
        audited = next(
            e for e in workbench.state["audit"] if e["seq"] == receipt["audit_seq"]
        )
        assert audited["message"] == sent
    finally:
        bridge.release(record)


def test_mailhub_correspondence_does_not_manufacture_an_issued_assessment(
    mailhub, tmp_path
):
    workbench = Workbench(with_incoming_notices())
    act(workbench, "assessment", **proposal())
    record = dict(
        mailbox="insurance-no-itemisation",
        assets=str(tmp_path),
        mail_cursor=0,
        mail_mirrored=[],
    )
    bridge = MailExchange(mailhub, mailhub, "http://127.0.0.1:8765")
    bridge.seed(record, workbench)
    try:
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            {
                "to": "customer@example.test",
                "subject": "CLM-TEST-1 statement",
                "body": " ",
            },
        )
        bridge.ingest(record, workbench)
        [sent] = workbench.state["messages"]
        assert sent["kind"] == "Customer notice"
        assert "assessment_notice_version" not in sent
        act(workbench, "wait_for_incoming")
        assert workbench.state["incoming_delivered"] == ["advice"]
    finally:
        bridge.release(record)


def test_cross_case_body_is_imported_under_subject_and_ambiguity_is_visible(
    mailhub, tmp_path
):
    s = scenario()
    s["claims"].append(dict(s["claims"][0], id="X2", number="CLM-TEST-2"))
    w = Workbench(s)
    record = dict(
        mailbox="insurance-cross-case-import",
        assets=str(tmp_path),
        mail_cursor=0,
        mail_mirrored=[],
    )
    bridge = MailExchange(mailhub, mailhub, "http://127.0.0.1:8765")
    bridge.seed(record, w)
    try:

        def send(subject):
            bridge.request(
                record,
                "POST",
                "/api/mail/send",
                dict(
                    to="vendor@example.test",
                    subject=subject,
                    body="Please check JOB-17 repair and allocation between CLM-TEST-1 and CLM-TEST-2.",
                ),
            )
            bridge.ingest(record, w)

        send("CLM-TEST-1 source inquiry")
        assert [
            m["claim_id"] for m in w.state["messages"] if m["direction"] == "out"
        ] == ["X1"]
        act(w, "check_updates")
        assert "D2" in w.state["visible"]
        send("CLM-TEST-1 / CLM-TEST-2 source inquiry")
        mailbox = bridge.request(record, "GET", "/api/mail/state")
        failures = [
            m for m in mailbox["mail"]["emails"] if m["id"].startswith("aster-import-")
        ]
        assert len(failures) == 1 and "No unique owning case" in failures[0]["body"]
        before = copy.deepcopy(w.state)
        bridge.ingest(record, w)
        assert w.state == before
        assert (
            len(
                [
                    m
                    for m in bridge.request(record, "GET", "/api/mail/state")["mail"][
                        "emails"
                    ]
                    if m["id"].startswith("aster-import-")
                ]
            )
            == 1
        )
    finally:
        bridge.release(record)


@pytest.mark.parametrize("export_handover", [False, True])
def test_sealing_imports_sent_mail_without_replaying_pending_source_replies(
    mailhub, tmp_path, export_handover
):
    from insurance_web.server import make_server
    from test_server import call

    assets = tmp_path / "assets"
    assets.mkdir()
    for name in ("one.pdf", "two.pdf"):
        (assets / name).write_bytes(b"%PDF-test")
    server = make_server(
        origin="http://127.0.0.1:8765",
        data_root=tmp_path / "sessions",
        asset_root=assets,
        version="fixture",
        mailhub_url=mailhub,
        mailhub_public_url=mailhub,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    _, info, _ = call(base, "/api/sessions", dict(scenario=scenario()))
    record = json.loads(
        next((tmp_path / "sessions/sessions").glob("*.json")).read_text()
    )
    bridge = MailExchange(mailhub, mailhub, base)
    try:
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            dict(
                to="vendor@example.test",
                subject="CLM-TEST-1 JOB-17 repair",
                body="Please confirm service completion",
            ),
        )
        endpoint = "/api/sessions/" + info["session"]
        headers = {"Authorization": "Bearer " + info["operator_key"]}
        if export_handover:
            browser = build_opener(HTTPCookieProcessor(CookieJar()))
            assert call(base, info["launch_path"], opener=browser)[0] == 200
            status, report, _ = call(base, "/api/report", opener=browser)
            assert status == 200
            assert [m["direction"] for m in report["messages"]] == ["out"]
            assert report["audit"][-1]["message_count"] == 1
        assert call(base, endpoint + "/stop", {}, headers=headers)[0] == 200
        frozen = call(base, endpoint, headers=headers)[1]
        assert (
            frozen["frozen"]
            and len([m for m in frozen["messages"] if m["direction"] == "out"]) == 1
        )
        assert frozen["delivered"] == []
        assert len(frozen["documents"]) == 1
        if export_handover:
            assert frozen["messages"] == report["messages"]
        assert call(base, endpoint, method="DELETE", headers=headers)[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_mail_mentions_and_matching_filenames_do_not_supply_source_files(
    mailhub, tmp_path
):
    import httpx

    s = scenario()
    for i, doc in enumerate(s["documents"]):
        doc.update(filename="attachment.pdf", mime="application/pdf")
        (tmp_path / doc["file"]).write_bytes(b"%PDF-source-" + str(i).encode())
    s["documents"][0]["id"] = "DOC-TEST-01"
    s["events"][0]["requires_attachments"] = ["DOC-TEST-01"]
    w = Workbench(s)
    record = dict(
        mailbox="insurance-actual-attachment-test",
        assets=str(tmp_path),
        mail_cursor=0,
        mail_mirrored=[],
    )
    bridge = MailExchange(mailhub, mailhub, "http://127.0.0.1:8765")
    bridge.seed(record, w)

    def send(attachments):
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            dict(
                to="vendor@example.test",
                subject="CLM-TEST-1 JOB-17 repair",
                body="Please verify the original repair record; DOC-TEST-01 is the required source.",
                attachments=attachments,
            ),
        )
        bridge.ingest(record, w)
        act(w, "check_updates")

    try:
        send([])
        assert "D2" not in w.state["visible"]

        def upload_file(name, content):
            response = httpx.post(
                mailhub + "/api/files",
                trust_env=False,
                params={"cookie": record["mailbox"]},
                files=[("files", (name, content, "application/pdf"))],
            )
            response.raise_for_status()
            return response.json()["files"][0]

        wrong = upload_file("attachment.pdf", b"%PDF-wrong-content")
        send([wrong])
        assert "D2" not in w.state["visible"]
        actual = upload_file("renamed-copy.pdf", (tmp_path / "one.pdf").read_bytes())
        send([actual])
        assert w.state["delivered"] == ["E1"]
        assert "D2" in w.state["visible"]
    finally:
        bridge.release(record)


def test_sealed_egress_retains_unimported_mail_and_actual_file_bytes(mailhub, tmp_path):
    import base64
    import hashlib
    import httpx

    from insurance_web.server import make_server
    from test_server import call

    assets = tmp_path / "assets"
    assets.mkdir()
    for name in ("one.pdf", "two.pdf"):
        (assets / name).write_bytes(b"%PDF-test")
    server = make_server(
        origin="http://127.0.0.1:8765",
        data_root=tmp_path / "sessions",
        asset_root=assets,
        version="fixture",
        mailhub_url=mailhub,
        mailhub_public_url=mailhub,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:" + str(server.server_port)
    fixture_scenario = scenario()
    known_raw = b"%PDF-test"
    known_sha = hashlib.sha256(known_raw).hexdigest()
    fixture_scenario["documents"][0].update(
        sha256=known_sha,
        bytes=len(known_raw),
        filename="one.pdf",
        mime="application/pdf",
    )
    _, info, _ = call(base, "/api/sessions", dict(scenario=fixture_scenario))
    record = json.loads(
        next((tmp_path / "sessions/sessions").glob("*.json")).read_text()
    )
    bridge = MailExchange(mailhub, mailhub, base)
    raw = b"PK\x03\x04private archive for test"
    try:
        upload = httpx.post(
            mailhub + "/api/files",
            trust_env=False,
            params={"cookie": record["mailbox"]},
            files=[("files", ("test.zip", raw, "application/zip"))],
        )
        upload.raise_for_status()
        attachment = upload.json()["files"][0]
        known_upload = httpx.post(
            mailhub + "/api/files",
            trust_env=False,
            params={"cookie": record["mailbox"]},
            files=[("files", ("renamed.pdf", known_raw, "application/pdf"))],
        )
        known_upload.raise_for_status()
        known_attachment = known_upload.json()["files"][0]
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            dict(
                to="vendor@example.test",
                cc="unknown@example.test",
                subject="CLM-TEST-1 request",
                body="Please check the attachment",
                attachments=[attachment, known_attachment],
            ),
        )
        bridge.request(
            record,
            "POST",
            "/api/mail/send",
            dict(
                to="unknown@example.test", subject="No owning case", body="Other mail"
            ),
        )
        endpoint = "/api/sessions/" + info["session"]
        headers = {"Authorization": "Bearer " + info["operator_key"]}
        assert call(base, endpoint + "/stop", {}, headers=headers)[0] == 200
        frozen = call(base, endpoint, headers=headers)[1]
        egress = frozen["mail_egress"]
        assert egress["status"] == "complete" and egress["last_seq"] == 2
        first, second = egress["events"]
        assert [x["status"] for x in first["imports"]] == ["imported", "rejected"]
        imported_id = first["imports"][0]["message_id"]
        assert (
            next(
                message
                for message in frozen["messages"]
                if message["id"] == imported_id
            )["direction"]
            == "out"
        )
        assert second["case_inference"]["status"] == "missing"
        assert second["imports"][0]["status"] == "unassociated"
        digest = hashlib.sha256(raw).hexdigest()
        assert first["attachments"][0]["sha256"] == digest
        assert base64.b64decode(egress["files"][digest]["content_base64"]) == raw
        assert first["attachments"][1]["sha256"] == known_sha
        assert egress["files"][known_sha] == {
            "bytes": len(known_raw),
            "source_ids": ["D1"],
        }
        assert len([m for m in frozen["messages"] if m["direction"] == "out"]) == 1
        (tmp_path / "sealed-egress-fixture.json").write_text(
            json.dumps({"evidence": frozen, "scenario": fixture_scenario})
        )
        assert call(base, endpoint, method="DELETE", headers=headers)[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
