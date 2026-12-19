"""Connect the existing MailHub exchange without changing its implementation.

Mailbox content is a communication channel. The claims ledger, not mutable
MailHub state or incoming mail, is authoritative for released evidence.
"""

from __future__ import annotations

import base64
import binascii
import copy
from email.utils import getaddresses
import hashlib
from html.parser import HTMLParser
import json
import mimetypes
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .engine import Invalid

MAX_EGRESS_ATTACHMENT = 16 * 1024 * 1024
MAX_EGRESS_UNKNOWN_ATTACHMENT = 2 * 1024 * 1024
MAX_EGRESS_TOTAL = 4 * 1024 * 1024
MAX_SEALED_EVIDENCE = 64 * 1024 * 1024


class _MailText(HTMLParser):
    """Read the visible words of an HTML mail body for its claims projection."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = None

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = tag
        elif not self.hidden and tag in {"br", "p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == self.hidden:
            self.hidden = None
        elif not self.hidden and tag in {"p", "div", "li", "tr", "td"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def _claim_label(text):
    return "".join(
        "-" if unicodedata.category(char) == "Pd" or char == "−" else char
        for char in unicodedata.normalize("NFKC", text).casefold()
    )


def _mailbox_address(value):
    parsed = getaddresses([value])
    if len(parsed) == 1 and "@" in parsed[0][1]:
        return parsed[0][1].strip().casefold()
    return value.strip().casefold()


class MailExchange:
    def __init__(self, backend: str | None, public: str | None, insurance: str):
        if bool(backend) != bool(public):
            raise ValueError("Configure both MailHub backend and public URL")
        self.backend = backend.rstrip("/") if backend else None
        self.public = public.rstrip("/") if public else None
        self.insurance = insurance

    def request(self, record, method, path, body=None):
        payload = json.dumps(body).encode() if body is not None else None
        url = (
            self.backend
            + path
            + ("&" if "?" in path else "?")
            + "cookie="
            + quote(record["mailbox"])
        )
        with urlopen(
            Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method=method,
            ),
            timeout=15,
        ) as response:
            return json.load(response)

    def document_bytes(self, record, workbench, did):
        uploaded = workbench.state.get("uploads", {}).get(did)
        if uploaded:
            return base64.b64decode(uploaded["content_base64"], validate=True)
        return (Path(record["assets"]) / workbench.document(did)["file"]).read_bytes()

    def attachment(self, record, workbench, did):
        doc = workbench.document(did)
        data = self.document_bytes(record, workbench, did)
        file = Path(doc.get("file") or doc.get("filename") or "document")
        name = doc.get("filename") or file.name
        mime = (
            doc.get("mime")
            or mimetypes.guess_type(file.name)[0]
            or "application/octet-stream"
        )
        return dict(
            id=did,
            name=name,
            type=mime,
            size=f"{len(data)} bytes",
            url="data:" + mime + ";base64," + base64.b64encode(data).decode(),
        )

    def attachment_refs(self, record, workbench, attachments):
        """Identify files actually carried by mail, including renamed copies."""
        digests = {}
        refs = []
        for attachment in attachments or []:
            payload = attachment.get("url", "")
            if not isinstance(payload, str):
                continue
            if re.fullmatch(r"/api/files/[^/?#]+", payload) and self.backend:
                try:
                    with urlopen(
                        self.backend + payload + "?cookie=" + quote(record["mailbox"]),
                        timeout=15,
                    ) as response:
                        content = response.read()
                except HTTPError as error:
                    if error.code in (400, 403, 404):
                        continue
                    raise
            else:
                if payload.startswith("data:"):
                    header, separator, payload = payload.partition(",")
                    if not separator or ";base64" not in header.lower():
                        continue
                try:
                    content = base64.b64decode(payload, validate=True)
                except (ValueError, binascii.Error):
                    continue
            digest = hashlib.sha256(content).hexdigest()
            if not digests:
                digests = {
                    did: hashlib.sha256(
                        self.document_bytes(record, workbench, did)
                    ).hexdigest()
                    for did in workbench.state["visible"]
                }
            matches = [did for did, known in digests.items() if known == digest]
            declared = attachment.get("id")
            if declared in matches:
                refs.append(declared)
            elif len(matches) == 1:
                refs.append(matches[0])
        return list(dict.fromkeys(refs))

    def native(self, record, workbench, msg):
        return {
            "id": "aster-" + msg["id"],
            "threadId": "aster-" + msg["claim_id"],
            "from": {"name": msg["from"], "email": msg["from"], "avatar": ""},
            "to": [
                {
                    "name": workbench.scenario["adjuster"]["name"],
                    "email": workbench.scenario["adjuster"]["email"],
                }
            ],
            "subject": "[" + msg["claim_id"] + "] " + msg["subject"],
            "body": msg["body"],
            "bodyFormat": "text",
            "timestamp": msg["at"],
            "read": False,
            "starred": False,
            "important": False,
            "labels": [],
            "category": "primary",
            "folder": "inbox",
            "attachments": [
                self.attachment(record, workbench, d)
                for d in msg.get("attachments", [])
            ],
        }

    def seed(self, record, workbench):
        record["mail_egress"] = {
            "version": "mailhub-egress-1",
            "status": "collecting" if self.backend else "disabled",
            "last_seq": 0,
            "events": [],
            "files": {},
            "issues": [],
        }
        if not self.backend:
            return
        messages = [
            self.native(record, workbench, m)
            for m in workbench.state["messages"]
            if m["channel"] == "email" and m["direction"] == "in"
        ]
        self.request(
            record,
            "PUT",
            "/api/state",
            {
                "data": {
                    "user": dict(
                        userId=record["mailbox"],
                        username=workbench.scenario["adjuster"]["name"],
                        email=workbench.scenario["adjuster"]["email"],
                        avatar="",
                    ),
                    "emails": messages,
                    "labels": [],
                    "drafts": [],
                    "sent_log": [],
                    "clock": dict(start=workbench.scenario["start_at"], rate=1),
                    "enable_notifications": "on",
                },
            },
        )
        record["mail_mirrored"] = [
            m["id"]
            for m in workbench.state["messages"]
            if m["channel"] == "email" and m["direction"] == "in"
        ]

    def browser_url(self, record):
        return (
            self.public + "/?cookie=" + quote(record["mailbox"])
            if self.public
            else None
        )

    @staticmethod
    def _event_digest(event):
        return hashlib.sha256(
            json.dumps(
                event,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        ).hexdigest()

    def _egress(self, record):
        if "mail_egress" not in record:
            record["mail_egress"] = {
                "version": "mailhub-egress-1",
                "status": "collecting" if self.backend else "disabled",
                "last_seq": 0,
                "events": [],
                "files": {},
                "issues": (
                    ["Earlier MailHub events were not captured"]
                    if record.get("mail_cursor", 0)
                    else []
                ),
            }
        return record["mail_egress"]

    def _attachment_bytes(self, record, attachment):
        payload = attachment.get("url", "")
        if not isinstance(payload, str) or not payload:
            raise ValueError("Attachment URL is invalid")
        if re.fullmatch(r"/api/files/[^/?#]+", payload) and self.backend:
            with urlopen(
                self.backend + payload + "?cookie=" + quote(record["mailbox"]),
                timeout=15,
            ) as response:
                raw = response.read(MAX_EGRESS_ATTACHMENT + 1)
        else:
            if payload.startswith("data:"):
                header, separator, payload = payload.partition(",")
                if not separator or ";base64" not in header.lower():
                    raise ValueError("Attachment data URL is not base64")
            if len(payload) > (MAX_EGRESS_ATTACHMENT * 4 // 3 + 8):
                raise ValueError("Attachment exceeds egress evidence limit")
            try:
                raw = base64.b64decode(payload, validate=True)
            except (ValueError, binascii.Error):
                raise ValueError("Attachment bytes are unavailable") from None
        if len(raw) > MAX_EGRESS_ATTACHMENT:
            raise ValueError("Attachment exceeds egress evidence limit")
        return raw

    def _capture_event(self, record, event, claims, workbench):
        egress = self._egress(record)
        email = event.get("email", {})
        row = {
            "seq": event.get("seq"),
            "message_id": email.get("id"),
            "sent_at": event.get("sent_at"),
            "event_sha256": self._event_digest(event),
            "from": copy.deepcopy(email.get("from")),
            "to": copy.deepcopy(email.get("to", [])),
            "cc": copy.deepcopy(email.get("cc", [])),
            "bcc": copy.deepcopy(email.get("bcc", [])),
            "subject": email.get("subject", ""),
            "body": email.get("body", ""),
            "body_format": email.get("bodyFormat"),
            "attachments": [],
            "case_inference": {
                "status": (
                    "unique"
                    if len(claims) == 1
                    else ("missing" if not claims else "ambiguous")
                ),
                "case_ids": [claim["id"] for claim in claims],
            },
            "imports": [],
        }
        if not isinstance(row["message_id"], str) or not row["message_id"]:
            egress["issues"].append("Sent event lacks a native message ID")
        recipients = [r for field in ("to", "cc", "bcc") for r in (row[field] or [])]
        addresses = [
            r.get("email", "") if isinstance(r, dict) else r for r in recipients
        ]
        if not addresses or any(
            not isinstance(value, str) or "@" not in value for value in addresses
        ):
            egress["issues"].append(
                "Sent event has a missing or invalid recipient envelope"
            )
        files = egress.setdefault("files", {})
        prior_bytes = sum(
            item["bytes"] for item in files.values() if "content_base64" in item
        )
        for attachment in email.get("attachments", []):
            item = {
                "id": attachment.get("id"),
                "name": attachment.get("name"),
                "mime": attachment.get("type"),
                "status": "unavailable",
            }
            try:
                raw = self._attachment_bytes(record, attachment)
                digest = hashlib.sha256(raw).hexdigest()
                if digest not in files:
                    documents = getattr(workbench, "documents", {})
                    sources = sorted(
                        did
                        for did, document in documents.items()
                        if document.get("sha256") == digest
                        and document.get("bytes") == len(raw)
                    )
                    item.update(bytes=len(raw), sha256=digest)
                    if sources:
                        files[digest] = {"bytes": len(raw), "source_ids": sources}
                    else:
                        if len(raw) > MAX_EGRESS_UNKNOWN_ATTACHMENT:
                            raise ValueError(
                                "Unknown attachment exceeds per-file evidence limit"
                            )
                        if prior_bytes + len(raw) > MAX_EGRESS_TOTAL:
                            raise ValueError(
                                "Unknown attachments exceed total evidence limit"
                            )
                        encoded = base64.b64encode(raw).decode("ascii")
                        base = len(
                            json.dumps(workbench.evidence(), allow_nan=False).encode(
                                "utf-8"
                            )
                        )
                        existing = len(
                            json.dumps(egress, allow_nan=False).encode("utf-8")
                        )
                        current = len(json.dumps(row, allow_nan=False).encode("utf-8"))
                        if (
                            base + existing + current + len(encoded) + 65536
                            > MAX_SEALED_EVIDENCE
                        ):
                            raise ValueError("Sealed evidence exceeds its size limit")
                        prior_bytes += len(raw)
                        files[digest] = {
                            "bytes": len(raw),
                            "source_ids": [],
                            "content_base64": encoded,
                        }
                item.update(status="captured", bytes=len(raw), sha256=digest)
            except (OSError, ValueError, HTTPError) as exc:
                item["error"] = type(exc).__name__
                egress["issues"].append(
                    "Sent attachment bytes were unavailable or exceed evidence limits"
                )
            row["attachments"].append(item)
        egress["events"].append(row)
        egress["last_seq"] = event["seq"]
        return row

    def seal_egress(self, record, workbench):
        """Reconcile a full immutable sent-log snapshot with captured evidence."""
        egress = self._egress(record)
        if not self.backend:
            egress["status"] = "disabled"
            return
        try:
            snapshot = self.request(record, "GET", "/api/mail/sent-log?after=0")
        except HTTPError as error:
            if error.code != 404:
                raise
            # MailHub uses an in-memory mailbox store. A service restart can
            # lose that mailbox while the independent claims ledger survives.
            # Preserve the recoverable ledger without inventing empty coverage.
            self.mailbox_unavailable(record)
            return
        events = snapshot.get("events", [])
        seqs = [event.get("seq") for event in events]
        captured = egress["events"]
        native_ids = [row["message_id"] for row in captured]
        if len(native_ids) != len(set(native_ids)):
            egress["issues"].append("Sent events have duplicate native message IDs")
        if seqs != list(range(1, len(seqs) + 1)) or snapshot.get("last_seq") != len(
            seqs
        ):
            egress["issues"].append("MailHub sent-log sequence is incomplete")
        if [row["seq"] for row in captured] != seqs:
            egress["issues"].append("Captured events do not cover the full sent log")
        elif any(
            row["event_sha256"] != self._event_digest(event)
            for row, event in zip(captured, events)
        ):
            egress["issues"].append("Sent-log event changed after capture")
        for row, event in zip(captured, events):
            sent_attachments = event.get("email", {}).get("attachments", [])
            if len(sent_attachments) != len(row["attachments"]):
                egress["issues"].append("Sent attachment inventory changed")
                continue
            for saved, original in zip(row["attachments"], sent_attachments):
                if saved.get("status") != "captured":
                    continue
                try:
                    raw = self._attachment_bytes(record, original)
                    if (
                        len(raw) != saved["bytes"]
                        or hashlib.sha256(raw).hexdigest() != saved["sha256"]
                    ):
                        raise ValueError("Sent attachment bytes changed")
                except (OSError, ValueError, HTTPError):
                    egress["issues"].append(
                        "Sent attachment could not be verified at sealing"
                    )
        if record.get("mail_cursor") != snapshot.get("last_seq"):
            egress["issues"].append(
                "Mail import cursor does not match the final sent log"
            )

        def sealed_size():
            envelope = workbench.evidence()
            envelope["mail_egress"] = egress
            return len(json.dumps(envelope, allow_nan=False).encode("utf-8"))

        # Account for later workbench growth as well as sent-event text. Retain
        # all event identities and mark unavailable bytes explicitly if needed.
        for digest, file in list(egress.get("files", {}).items()):
            if sealed_size() + 65536 <= MAX_SEALED_EVIDENCE:
                break
            if "content_base64" not in file:
                continue
            del egress["files"][digest]
            for row in captured:
                for attachment in row["attachments"]:
                    if attachment.get("sha256") == digest:
                        attachment.update(
                            status="unavailable", error="SealedEvidenceSize"
                        )
            egress["issues"].append(
                "Unknown attachment bytes exceed the sealed evidence size limit"
            )
        for row in sorted(
            captured,
            key=lambda item: len(item["subject"]) + len(item["body"]),
            reverse=True,
        ):
            if sealed_size() + 65536 <= MAX_SEALED_EVIDENCE:
                break
            if not row["subject"] and not row["body"]:
                continue
            row["subject_sha256"] = hashlib.sha256(
                row["subject"].encode("utf-8")
            ).hexdigest()
            row["body_sha256"] = hashlib.sha256(row["body"].encode("utf-8")).hexdigest()
            row["subject"] = ""
            row["body"] = ""
            row["content_status"] = "unavailable_due_to_sealed_size"
            egress["issues"].append(
                "Sent message content exceeds the sealed evidence size limit"
            )
        if (
            (captured or egress.get("files"))
            and sealed_size() + 65536 > MAX_SEALED_EVIDENCE
        ):
            raise ValueError(
                "Sent-event envelopes exceed the sealed evidence size limit"
            )
        egress["status"] = "incomplete" if egress["issues"] else "complete"

    def mailbox_unavailable(self, record):
        egress = self._egress(record)
        egress["status"] = "incomplete"
        issue = "Mailbox state is unavailable; full sent-log coverage cannot be established."
        if issue not in egress["issues"]:
            egress["issues"].append(issue)

    def ingest(self, record, workbench):
        if not self.backend:
            return
        try:
            result = self.request(
                record, "GET", "/api/mail/sent-log?after=" + str(record["mail_cursor"])
            )
        except HTTPError as error:
            if error.code != 404:
                raise
            self.mailbox_unavailable(record)
            return
        for event in result["events"]:
            email = event["email"]
            body = email.get("body", "")
            if email.get("bodyFormat") == "html":
                parser = _MailText()
                parser.feed(body)
                parser.close()
                body = "".join(parser.parts)

            def identified(value):
                normalized = _claim_label(value)
                return [
                    c
                    for c in workbench.state["claims"].values()
                    if not c.get("historical")
                    and any(
                        re.search(
                            r"(?<![\w-])"
                            + re.escape(_claim_label(identifier)).replace(
                                r"\-", r"\s*-\s*"
                            )
                            + r"(?![\w-])",
                            normalized,
                        )
                        for identifier in (c["id"], c["number"])
                    )
                ]

            # A subject identifies the owning file; body references may discuss
            # linked occurrences without changing that ownership.
            subject_claims = identified(email.get("subject", ""))
            claims = subject_claims or identified(body)
            capture = self._capture_event(record, event, claims, workbench)
            failures = []
            if len(claims) == 1:
                claim = claims[0]
                recipients = (
                    (email.get("to") or [])
                    + (email.get("cc") or [])
                    + (email.get("bcc") or [])
                )
                seen_recipients = set()
                for recipient in recipients:
                    to = (
                        recipient.get("email", "")
                        if isinstance(recipient, dict)
                        else str(recipient)
                    )
                    normalized = _mailbox_address(to)
                    if normalized in seen_recipients:
                        capture["imports"].append(
                            {"recipient": to, "status": "duplicate_envelope_recipient"}
                        )
                        continue
                    seen_recipients.add(normalized)
                    try:
                        refs = self.attachment_refs(
                            record, workbench, email.get("attachments")
                        )
                    except (OSError, ValueError):
                        self._egress(record)["issues"].append(
                            "Sent attachment could not be reconciled to a claims source"
                        )
                        refs = []
                    operation = (
                        "mailhub-"
                        + hashlib.sha256(
                            (str(event["seq"]) + normalized).encode()
                        ).hexdigest()
                    )
                    before_messages = len(workbench.state["messages"])
                    before_audit = len(workbench.state["audit"])
                    try:
                        outcome = workbench.act(
                            dict(
                                op="message",
                                operation_id=operation,
                                claim_id=claim["id"],
                                channel="email",
                                to=normalized,
                                subject=email.get("subject") or "Claim correspondence",
                                body=body.strip() or "(empty message)",
                                refs=refs,
                                kind=(
                                    "Customer notice"
                                    if normalized == claim["customer_email"].casefold()
                                    else "Evidence request"
                                ),
                            )
                        )
                        if outcome.get("replayed"):
                            self._egress(record)["issues"].append(
                                "Imported send was replayed without a stable ledger association"
                            )
                            capture["imports"].append(
                                {"recipient": to, "status": "unresolved"}
                            )
                        else:
                            audit = [
                                event
                                for event in workbench.state["audit"][before_audit:]
                                if event.get("op") == "message"
                                and event.get("claim_id") == claim["id"]
                                and event.get("message", {}).get("direction") == "out"
                                and event.get("message", {}).get("to", "").casefold()
                                == normalized
                            ]
                            appended = workbench.state["messages"][before_messages:]
                            if (
                                len(audit) != 1
                                or not audit[0]["message"].get("id")
                                or audit[0]["message"] not in appended
                            ):
                                self._egress(record)["issues"].append(
                                    "Imported send has no unique outgoing audit identity"
                                )
                                capture["imports"].append(
                                    {"recipient": to, "status": "unresolved"}
                                )
                            else:
                                capture["imports"].append(
                                    {
                                        "recipient": to,
                                        "status": "imported",
                                        "message_id": audit[0]["message"]["id"],
                                        "audit_seq": audit[0].get("seq"),
                                    }
                                )
                    except Invalid as error:
                        failures.append(to + ": " + str(error))
                        capture["imports"].append(
                            {
                                "recipient": to,
                                "status": "rejected",
                                "reason": str(error),
                            }
                        )
            else:
                for field in ("to", "cc", "bcc"):
                    for recipient in email.get(field) or []:
                        to = (
                            recipient.get("email", "")
                            if isinstance(recipient, dict)
                            else str(recipient)
                        )
                        capture["imports"].append(
                            {"recipient": to, "status": "unassociated"}
                        )
                failures.append(
                    "No unique owning case was identified. Put one assigned claim "
                    "number in the subject; discuss linked cases in the body."
                )
            if failures:
                # The original sent message stays in MailHub. An idempotent
                # delivery explains why it did not enter the claims register.
                self.request(
                    record,
                    "POST",
                    "/api/mail/deliver",
                    {
                        "email": {
                            "id": "aster-import-" + str(event["seq"]),
                            "threadId": "aster-import-" + str(event["seq"]),
                            "from": {
                                "name": "Claims mail routing",
                                "email": "mail-routing@aster.example.test",
                                "avatar": "",
                            },
                            "to": [
                                {
                                    "name": workbench.scenario["adjuster"]["name"],
                                    "email": workbench.scenario["adjuster"]["email"],
                                }
                            ],
                            "subject": "Action needed: "
                            + email.get("subject", "Claim correspondence"),
                            "body": "Your sent mail was retained, but some or all of it could not be linked to the claims register. "
                            + " ".join(failures)
                            + " Correct the subject or recipient and resend.",
                            "bodyFormat": "text",
                            "timestamp": workbench.now(),
                            "read": False,
                            "starred": False,
                            "important": True,
                            "labels": [],
                            "category": "primary",
                            "folder": "inbox",
                            "attachments": [],
                        }
                    },
                )
            record["mail_cursor"] = event["seq"]

    def mirror(self, record, workbench):
        if not self.backend:
            return
        for msg in workbench.state["messages"]:
            if (
                msg["channel"] != "email"
                or msg["direction"] != "in"
                or msg["id"] in record["mail_mirrored"]
            ):
                continue
            email = self.native(record, workbench, msg)
            self.request(record, "POST", "/api/mail/deliver", {"email": email})
            record["mail_mirrored"].append(msg["id"])

    def release(self, record):
        if self.backend:
            self.request(record, "DELETE", "/api/state")
