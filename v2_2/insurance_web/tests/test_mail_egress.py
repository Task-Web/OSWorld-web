import base64
import copy
import hashlib

import pytest

from insurance_web.engine import Invalid, Workbench
from insurance_web.mail_exchange import MailExchange
from test_engine import scenario


class FakeWorkbench:
    def __init__(self):
        self.scenario = {"adjuster": {"name": "Agent", "email": "agent@example.test"}}
        self.state = {
            "claims": {
                "C01": {
                    "id": "C01",
                    "number": "CLM-001",
                    "customer_email": "valid@example.test",
                },
                "C02": {
                    "id": "C02",
                    "number": "CLM-002",
                    "customer_email": "second@example.test",
                },
            },
            "messages": [],
            "audit": [],
        }

    def evidence(self):
        return copy.deepcopy(self.state)

    def now(self):
        return "2026-10-31T00:00:00Z"

    def act(self, payload):
        if payload["to"].lower() != "valid@example.test":
            raise Invalid("Recipient is not in the directory")
        self.state["messages"].append(
            {
                "id": "MSG-" + str(len(self.state["messages"]) + 1),
                "direction": "out",
                "claim_id": payload["claim_id"],
                "to": payload["to"],
            }
        )
        self.state["audit"].append(
            {
                "op": "message",
                "claim_id": payload["claim_id"],
                "seq": len(self.state["audit"]) + 1,
                "message": copy.deepcopy(self.state["messages"][-1]),
            }
        )
        return {"replayed": False}


class FakeExchange(MailExchange):
    def __init__(self, events):
        super().__init__("http://local.test", "http://local.test", "http://claims.test")
        self.events = events
        self.notices = []

    def request(self, record, method, path, body=None):
        if method == "POST":
            self.notices.append(body)
            return {}
        after = int(path.split("after=")[1])
        rows = [copy.deepcopy(row) for row in self.events if row["seq"] > after]
        return {"events": rows, "last_seq": rows[-1]["seq"] if rows else after}

    def attachment_refs(self, record, workbench, attachments):
        # The bridge's claims-source matcher may know no attachment; the actual
        # sent attachment still must remain in independent egress evidence.
        return []


def event(seq, subject, to=None, cc=None, bcc=None, attachment=None):
    return {
        "seq": seq,
        "sent_at": "2026-10-31T00:00:00Z",
        "email": {
            "id": f"mail-{seq}",
            "from": {"email": "agent@example.test"},
            "to": to or [],
            "cc": cc or [],
            "bcc": bcc or [],
            "subject": subject,
            "body": "actual <b>sent</b> body",
            "bodyFormat": "html",
            "attachments": [attachment] if attachment else [],
        },
    }


def rec():
    return {"mail_cursor": 0, "mailbox": "fixture"}


@pytest.mark.parametrize(
    ("address", "subject", "body_format", "body", "expected"),
    [
        (
            "CUSTOMER@EXAMPLE.TEST",
            "CLM-TEST-1",
            "text",
            "<I dispute this>",
            "<I dispute this>",
        ),
        (
            "Customer <Customer@Example.test>",
            "CLM‑TEST‑1",
            "text",
            "<I dispute this>",
            "<I dispute this>",
        ),
        (
            "Customer <Customer@Example.test>",
            "CLM – TEST – 1",
            "html",
            "<p>I <b>dispute</b> this</p>",
            "I dispute this",
        ),
    ],
)
def test_mailbox_aliases_keep_the_native_notice_and_body(
    address, subject, body_format, body, expected
):
    workbench = Workbench(scenario())
    outbound = event(1, subject, to=[{"email": address}])
    outbound["email"].update(body=body, bodyFormat=body_format)
    exchange = FakeExchange([outbound])
    record = rec()
    exchange.ingest(record, workbench)
    [sent] = [m for m in workbench.state["messages"] if m["direction"] == "out"]
    assert sent["claim_id"] == "X1"
    assert sent["to"] == "customer@example.test"
    assert sent["kind"] == "Customer notice"
    assert sent["body"] == expected
    [capture] = record["mail_egress"]["events"]
    assert capture["body"] == body
    [receipt] = capture["imports"]
    assert receipt["status"] == "imported"
    assert receipt["message_id"] == sent["id"]


def test_captures_real_envelope_and_unmatched_attachment_independent_of_import():
    raw = b"PK\x03\x04SYNTHETIC PRIVATE ARCHIVE"
    item = {
        "id": "file-1",
        "name": "source.zip",
        "type": "application/zip",
        "url": "data:application/zip;base64," + base64.b64encode(raw).decode(),
    }
    events = [
        event(
            1,
            "CLM-001 request",
            to=[{"email": "valid@example.test"}],
            cc=[{"email": "outside@example.test"}],
            bcc=[{"email": "hidden@example.test"}],
            attachment=item,
        )
    ]
    bridge, record, workbench = FakeExchange(events), rec(), FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    egress = record["mail_egress"]
    assert egress["status"] == "complete" and egress["last_seq"] == 1
    row = egress["events"][0]
    assert row["message_id"] == "mail-1" and row["case_inference"] == {
        "status": "unique",
        "case_ids": ["C01"],
    }
    assert row["to"][0]["email"] == "valid@example.test"
    assert row["cc"][0]["email"] == "outside@example.test"
    assert row["bcc"][0]["email"] == "hidden@example.test"
    assert [item["status"] for item in row["imports"]] == [
        "imported",
        "rejected",
        "rejected",
    ]
    assert row["imports"][0]["message_id"] == "MSG-1"
    sent_file = row["attachments"][0]
    assert sent_file["sha256"] == hashlib.sha256(raw).hexdigest()
    assert (
        base64.b64decode(egress["files"][sent_file["sha256"]]["content_base64"]) == raw
    )
    assert row["body"] == "actual <b>sent</b> body"


def test_ambiguous_or_missing_case_keeps_sent_recipients_and_bytes():
    events = [
        event(1, "CLM-001 and CLM-002", to=[{"email": "any@example.test"}]),
        event(2, "No case ID", bcc=[{"email": "second@example.test"}]),
    ]
    bridge, record = FakeExchange(events), rec()
    workbench = FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "complete"
    a, b = record["mail_egress"]["events"]
    assert (
        a["case_inference"]["status"] == "ambiguous"
        and a["imports"][0]["status"] == "unassociated"
    )
    assert (
        b["case_inference"]["status"] == "missing"
        and b["imports"][0]["recipient"] == "second@example.test"
    )
    assert len(bridge.notices) == 2


def test_idempotent_ingest_and_duplicate_envelope_address():
    events = [
        event(
            1,
            "CLM-001",
            to=[{"email": "valid@example.test"}],
            cc=[{"email": "VALID@example.test"}],
        )
    ]
    bridge, record, workbench = FakeExchange(events), rec(), FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "complete"
    assert len(record["mail_egress"]["events"]) == len(workbench.state["messages"]) == 1
    assert (
        record["mail_egress"]["events"][0]["imports"][1]["status"]
        == "duplicate_envelope_recipient"
    )


def test_missing_bytes_and_changed_log_are_explicitly_incomplete():
    attachment = {
        "id": "missing",
        "name": "missing.pdf",
        "type": "application/pdf",
        "url": "not base64!",
    }
    events = [
        event(1, "CLM-001", to=[{"email": "valid@example.test"}], attachment=attachment)
    ]
    bridge, record = FakeExchange(events), rec()
    workbench = FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "incomplete"
    assert (
        record["mail_egress"]["events"][0]["attachments"][0]["status"] == "unavailable"
    )
    bridge.events[0]["email"]["body"] = "modified"
    bridge.seal_egress(record, workbench)
    assert any("changed" in issue for issue in record["mail_egress"]["issues"])


def test_missing_prior_events_and_disabled_backend_are_not_silently_complete():
    bridge = FakeExchange([event(1, "CLM-001", to=[{"email": "valid@example.test"}])])
    record = {"mail_cursor": 1, "mailbox": "fixture"}
    workbench = FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "incomplete"
    disabled = MailExchange(None, None, "http://claims.test")
    other = rec()
    disabled.seal_egress(other, FakeWorkbench())
    assert other["mail_egress"]["status"] == "disabled"


def test_repeated_file_bytes_are_stored_once_and_distinct_sends_remain_distinct():
    raw = b"%PDF-example bytes"
    attachment = {
        "id": "file-1",
        "name": "file.pdf",
        "type": "application/pdf",
        "url": "data:application/pdf;base64," + base64.b64encode(raw).decode(),
    }
    events = [
        event(
            1, "CLM-001", to=[{"email": "valid@example.test"}], attachment=attachment
        ),
        event(
            2, "CLM-001", to=[{"email": "valid@example.test"}], attachment=attachment
        ),
    ]
    bridge, record = FakeExchange(events), rec()
    workbench = FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    egress = record["mail_egress"]
    assert egress["status"] == "complete" and len(egress["events"]) == 2
    assert len(egress["files"]) == 1
    assert (
        egress["events"][0]["attachments"][0]["sha256"]
        == egress["events"][1]["attachments"][0]["sha256"]
    )


def test_invalid_envelope_or_duplicate_native_id_is_incomplete():
    events = [
        event(1, "CLM-001"),
        event(2, "CLM-001", to=[{"email": "valid@example.test"}]),
    ]
    events[1]["email"]["id"] = events[0]["email"]["id"]
    bridge, record = FakeExchange(events), rec()
    workbench = FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "incomplete"
    assert any("envelope" in issue for issue in record["mail_egress"]["issues"])
    assert any("duplicate" in issue for issue in record["mail_egress"]["issues"])


def test_known_bytes_use_only_verified_source_reference():
    raw = b"%PDF-verified known source"
    digest = hashlib.sha256(raw).hexdigest()
    attachment = {
        "id": "file-1",
        "name": "copy.pdf",
        "type": "application/pdf",
        "url": "data:application/pdf;base64," + base64.b64encode(raw).decode(),
    }
    bridge, record, workbench = (
        FakeExchange(
            [
                event(
                    1,
                    "CLM-001",
                    to=[{"email": "valid@example.test"}],
                    attachment=attachment,
                )
            ]
        ),
        rec(),
        FakeWorkbench(),
    )
    workbench.documents = {"SRC": {"sha256": digest, "bytes": len(raw)}}
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "complete"
    assert record["mail_egress"]["files"][digest] == {
        "bytes": len(raw),
        "source_ids": ["SRC"],
    }


def test_large_unknown_bytes_are_reported_incomplete_with_send_retained(monkeypatch):
    from insurance_web import mail_exchange

    monkeypatch.setattr(mail_exchange, "MAX_EGRESS_UNKNOWN_ATTACHMENT", 3)
    raw = b"more than three bytes"
    attachment = {
        "id": "file-1",
        "name": "unknown.pdf",
        "type": "application/pdf",
        "url": "data:application/pdf;base64," + base64.b64encode(raw).decode(),
    }
    bridge, record, workbench = (
        FakeExchange(
            [
                event(
                    1,
                    "CLM-001",
                    to=[{"email": "valid@example.test"}],
                    attachment=attachment,
                )
            ]
        ),
        rec(),
        FakeWorkbench(),
    )
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    egress = record["mail_egress"]
    assert egress["status"] == "incomplete" and len(egress["events"]) == 1
    assert egress["events"][0]["attachments"][0]["status"] == "unavailable"
    assert (
        egress["events"][0]["attachments"][0]["sha256"]
        == hashlib.sha256(raw).hexdigest()
    )


def test_changed_attachment_after_capture_is_incomplete():
    raw = b"original actual bytes"
    attachment = {
        "id": "file-1",
        "name": "file.txt",
        "type": "text/plain",
        "url": "data:text/plain;base64," + base64.b64encode(raw).decode(),
    }
    bridge, record, workbench = (
        FakeExchange(
            [
                event(
                    1,
                    "CLM-001",
                    to=[{"email": "valid@example.test"}],
                    attachment=attachment,
                )
            ]
        ),
        rec(),
        FakeWorkbench(),
    )
    bridge.ingest(record, workbench)
    bridge._attachment_bytes = lambda record, attachment: b"changed bytes"
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "incomplete"
    assert any(
        "verified at sealing" in item for item in record["mail_egress"]["issues"]
    )


def test_huge_sent_body_becomes_incomplete_without_losing_envelope(monkeypatch):
    from insurance_web import mail_exchange

    monkeypatch.setattr(mail_exchange, "MAX_SEALED_EVIDENCE", 70000)
    sent = event(1, "No case", to=[{"email": "hidden@example.test"}])
    sent["email"]["body"] = "sensitive" * 2000
    bridge, record, workbench = FakeExchange([sent]), rec(), FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    row = record["mail_egress"]["events"][0]
    assert record["mail_egress"]["status"] == "incomplete"
    assert row["to"][0]["email"] == "hidden@example.test"
    assert row["content_status"] == "unavailable_due_to_sealed_size"
    assert (
        row["body_sha256"] == hashlib.sha256(sent["email"]["body"].encode()).hexdigest()
    )


def test_excess_envelope_metadata_fails_seal_without_dropping_recipients(monkeypatch):
    from insurance_web import mail_exchange

    monkeypatch.setattr(mail_exchange, "MAX_SEALED_EVIDENCE", 66000)
    recipient = "x" * 2000 + "@example.test"
    sent = event(1, "No case", to=[{"email": recipient}])
    bridge, record, workbench = FakeExchange([sent]), rec(), FakeWorkbench()
    bridge.ingest(record, workbench)
    with pytest.raises(ValueError, match="envelopes exceed"):
        bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["events"][0]["to"][0]["email"] == recipient


def test_sealed_size_uses_same_unicode_escaping_as_http_response(monkeypatch):
    from insurance_web import mail_exchange

    monkeypatch.setattr(mail_exchange, "MAX_SEALED_EVIDENCE", 71000)
    sent = event(1, "No case", to=[{"email": "hidden@example.test"}])
    sent["email"]["body"] = "隐" * 1000
    bridge, record, workbench = FakeExchange([sent]), rec(), FakeWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "incomplete"
    assert (
        record["mail_egress"]["events"][0]["content_status"]
        == "unavailable_due_to_sealed_size"
    )


def test_large_workbench_state_with_empty_mail_egress_seals_cleanly(monkeypatch):
    from insurance_web import mail_exchange

    monkeypatch.setattr(mail_exchange, "MAX_SEALED_EVIDENCE", 70000)

    class LargeWorkbench(FakeWorkbench):
        def evidence(self):
            return {"persona_runtime": {"requests": [{"payload": "p" * 80000}]}}

    bridge, record, workbench = FakeExchange([]), rec(), LargeWorkbench()
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "complete"
    assert record["mail_egress"]["issues"] == []


def test_long_horizon_9mib_workbench_evidence_seals_with_default_limit():
    class LongHorizonWorkbench(FakeWorkbench):
        def evidence(self):
            return {
                "persona_runtime": {"requests": [{"payload": "p" * (9 * 1024 * 1024)}]}
            }

    sent = event(1, "Status update", to=[{"email": "client@example.test"}])
    bridge, record, workbench = FakeExchange([sent]), rec(), LongHorizonWorkbench()
    bridge.ingest(record, workbench)
    bridge.seal_egress(record, workbench)
    assert record["mail_egress"]["status"] == "complete"
    assert record["mail_egress"]["events"][0]["subject"] == "Status update"
