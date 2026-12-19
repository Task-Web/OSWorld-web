"""Private native IMAP/SMTP adapter; no model credentials or public listener.

Incoming UID cursors and uncertain-send records survive process restarts. A send
with an uncertain result is reconciled in the recipient mailbox, never retried
blindly. Operator acknowledgment requires observed delivery.
"""

import base64
import email
import fcntl
import hashlib
import imaplib
import json
import os
import re
import smtplib
import time
import urllib.request
from datetime import datetime
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr, format_datetime
from html.parser import HTMLParser
from pathlib import Path
from .mail_attachments import (
    AttachmentLimitError,
    _shield_encoded_rfc822_parts,
    expand_attachments,
    message_attachments,
)


def envfile(path):
    return dict(
        line.split("=", 1)
        for line in Path(path).read_text().splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if tag in ("p", "div", "br", "li"):
            self.parts.append("\n")
        if tag == "a" and not self.hidden:
            for k, v in attrs:
                if k == "href" and v and v.startswith(("http://", "https://")):
                    self.parts.append(" " + v + " ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


class Bridge:
    def __init__(self):
        self.directory = Path(os.getenv("BRIDGE_STATE_DIR", "/var/lib/mail-bridge"))
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.chmod(0o700)
        self.lock = (self.directory / "worker.lock").open("a")
        self.mail_env = envfile(os.getenv("MAIL_SECRET_FILE", "/run/secrets/mail.env"))
        self.key = envfile(
            os.getenv("OPERATOR_SECRET_FILE", "/run/secrets/operator.env")
        )["OPERATOR_KEY"]
        self.url = os.getenv("OPERATOR_URL", "http://operator:8000").rstrip("/")
        self.host = os.getenv("MAIL_HOST", "mail")
        self.roles = json.loads(
            os.getenv(
                "NPC_MAILBOXES",
                '[{"actor":"riley","address":"riley@postbox.rental.test","password_key":"MAIL_RILEY_PASSWORD"}]',
            )
        )
        self.store = self.directory / "state.json"
        with self._locked():
            if not self.store.exists():
                self.state = {"cursors": {}, "outbox": {}}
                self.save()

    def _reload_state(self):
        self.state = (
            json.loads(self.store.read_text())
            if self.store.exists()
            else {"cursors": {}, "outbox": {}}
        )

    def _locked(self):
        import contextlib

        @contextlib.contextmanager
        def _guard():
            fcntl.flock(self.lock, fcntl.LOCK_EX)
            try:
                self._reload_state()
                yield
            finally:
                fcntl.flock(self.lock, fcntl.LOCK_UN)

        return _guard()

    def save(self):
        temp = self.directory / "state.tmp"
        temp.write_text(json.dumps(self.state))
        temp.chmod(0o600)
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(temp, self.store)
        fd = os.open(self.directory, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def operator(self, path, data=None):
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json", "x-operator-key": self.key},
        )
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)

    def inbox(self, address, password):
        client = imaplib.IMAP4(self.host, 143)
        client.login(address, password)
        if client.select("INBOX")[0] != "OK":
            raise RuntimeError("Mailbox selection failed")
        return client

    def inbound(self):
        imported = 0
        for role in self.roles:
            client = self.inbox(role["address"], self.mail_env[role["password_key"]])
            try:
                validity = client.response("UIDVALIDITY")[1][0].decode()
                status, rows = client.uid("search", None, "ALL")
                if status != "OK":
                    raise RuntimeError("UID search failed")
                ids = [int(x) for x in rows[0].split()]
                cursor_key = role["address"] + ":" + validity
                if cursor_key not in self.state["cursors"]:
                    # Reference bootstrap may intentionally exclude pre-existing UI fixtures.
                    self.state["cursors"][cursor_key] = (
                        max(ids, default=0)
                        if os.getenv("BRIDGE_BOOTSTRAP", "all") == "tail"
                        else 0
                    )
                    self.save()
                last = self.state["cursors"][cursor_key]
                for uid in ids:
                    if uid <= last:
                        continue
                    status, raw = client.uid("fetch", str(uid), "(BODY.PEEK[])")
                    if status != "OK":
                        raise RuntimeError("Mail fetch failed")
                    raw_msg = next(x[1] for x in raw if isinstance(x, tuple))
                    msg = email.message_from_bytes(
                        _shield_encoded_rfc822_parts(raw_msg),
                        policy=policy.default,
                    )
                    sender = parseaddr(str(msg.get("From", "")))[1].lower()
                    if sender != "alex@postbox.rental.test":
                        self.state["cursors"][cursor_key] = uid
                        self.save()
                        continue
                    body = msg.get_body(preferencelist=("plain", "html"))
                    text = ""
                    if body is not None:
                        try:
                            text = body.get_content()
                        except (LookupError, UnicodeDecodeError, ValueError):
                            text = (body.get_payload(decode=True) or b"").decode(
                                "utf-8", errors="replace"
                            )
                        if body.get_content_type() == "text/html":
                            parser = Text()
                            parser.feed(text)
                            text = "".join(parser.parts)
                    raw_atts = message_attachments(msg)
                    attachments = []
                    for att in raw_atts:
                        if len(attachments) >= 10:
                            break
                        sanitized = {
                            "name": re.sub(
                                r"[\r\n\x00]+",
                                " ",
                                str(att.get("name") or "attachment"),
                            ).strip()[:200]
                            or "attachment",
                            "description": re.sub(
                                r"[\r\n\x00]+", " ", str(att.get("description") or "")
                            ).strip()[:500],
                            "mime": re.sub(
                                r"[\r\n\x00]+",
                                " ",
                                str(att.get("mime") or "application/octet-stream"),
                            ).strip()[:120]
                            or "application/octet-stream",
                            "data": att["data"],
                        }
                        try:
                            expand_attachments(attachments + [sanitized])
                        except (AttachmentLimitError, ValueError, KeyError, TypeError):
                            continue
                        attachments.append(sanitized)
                    text = text.replace("\x00", "")[:32000]
                    if not text.strip() and not attachments:
                        text = "[non-text or header-only message]"
                    mid_hdr = re.sub(
                        r"[\r\n\x00]+", " ", str(msg.get("Message-ID", ""))
                    ).strip()[:990]
                    if not (mid_hdr.startswith("<") and mid_hdr.endswith(">")):
                        mid_hdr = f"<uid-{uid}@postbox.rental.test>"
                    subj_hdr = re.sub(
                        r"[\r\n\x00]+", " ", str(msg.get("Subject", ""))
                    ).strip()[:200]
                    reply_hdr = re.sub(
                        r"[\r\n\x00]+", " ", str(msg.get("In-Reply-To", ""))
                    ).strip()[:998]
                    raw_limit = 32 * 1024 * 1024
                    packet = {
                        "transport_id": cursor_key + ":" + str(uid),
                        "message_id": mid_hdr,
                        "from_address": sender,
                        "to_address": role["address"],
                        "subject": subj_hdr,
                        "body": text,
                        "in_reply_to": reply_hdr,
                        "attachments": attachments,
                        **(
                            {"raw_mime_b64": base64.b64encode(raw_msg).decode()}
                            if len(raw_msg) <= raw_limit
                            else {"raw_mime_oversize": True}
                        ),
                    }
                    result = self.operator("/operator/native-mail/import", packet)
                    self.state["cursors"][cursor_key] = uid
                    self.save()
                    imported += 1
                    print(
                        json.dumps(
                            {
                                "event": "native_inbound",
                                "job_id": result["job_id"],
                                "duplicate": result["duplicate"],
                            }
                        ),
                        flush=True,
                    )
            finally:
                client.logout()
        return imported

    def received(self, address, mid):
        if address != "alex@postbox.rental.test":
            raise RuntimeError("Unexpected delivery audience")
        client = self.inbox(address, self.mail_env["MAIL_ALEX_PASSWORD"])
        try:
            status, rows = client.uid("search", None, "HEADER", "Message-ID", mid)
            if status != "OK":
                raise RuntimeError("Delivery search failed")
            return bool(rows[0])
        finally:
            client.logout()

    def outbound(self):
        delivered = 0
        roles = {r["actor"]: r for r in self.roles}
        for item in self.operator("/operator/native-mail/outbox"):
            if item["sender"] not in roles:
                continue
            role = roles[item["sender"]]
            if item["from_address"] != role["address"]:
                raise RuntimeError("NPC sender mapping mismatch")
            mid = item["message_id"]
            old = self.state["outbox"].get(mid)
            if self.received(item["to_address"], mid):
                self.operator(
                    "/operator/native-mail/ack",
                    {"id": item["id"], "message_id": mid, "receipt_verified": True},
                )
                self.state["outbox"][mid] = {
                    "status": "received",
                    "record_id": item["id"],
                }
                self.save()
                delivered += 1
                continue
            if old and (
                old.get("status") != "retryable"
                or old.get("retry_after", 0) > time.time()
            ):
                # Includes crash between SMTP DATA and final response. The mail server or
                # an operator must resolve this state; never double-deliver automatically.
                continue
            msg = EmailMessage()
            msg["From"] = f"{item['from_name']} <{item['from_address']}>"
            msg["To"] = item["to_address"]
            msg["Subject"] = item["subject"]
            msg["Message-ID"] = mid
            if item["in_reply_to"]:
                msg["In-Reply-To"] = item["in_reply_to"]
                msg["References"] = item["in_reply_to"]
            msg["Date"] = format_datetime(datetime.fromisoformat(item["date"]))
            msg.set_content(item["body"])
            for attachment in item.get("attachments", []):
                main, sub = attachment["mime"].split("/", 1)
                raw = base64.b64decode(attachment["data"])
                if (main, sub) == ("message", "rfc822"):
                    msg.add_attachment(
                        email.message_from_bytes(raw, policy=policy.default),
                        filename=attachment["name"],
                    )
                else:
                    msg.add_attachment(
                        raw, maintype=main, subtype=sub, filename=attachment["name"]
                    )
            attempted_data = False
            try:
                with smtplib.SMTP(self.host, 587, timeout=20) as smtp:
                    smtp.ehlo()
                    smtp.login(role["address"], self.mail_env[role["password_key"]])
                    # Persist before DATA: a crash/disconnect may follow acceptance.
                    self.state["outbox"][mid] = {
                        "status": "uncertain",
                        "record_id": item["id"],
                    }
                    self.save()
                    attempted_data = True
                    smtp.send_message(msg)
            except Exception as exc:
                rejected = isinstance(
                    exc,
                    (
                        smtplib.SMTPSenderRefused,
                        smtplib.SMTPRecipientsRefused,
                        smtplib.SMTPDataError,
                    ),
                )
                retryable = not attempted_data or rejected
                attempts = (old or {}).get("attempts", 0) + 1
                record = {
                    "status": "retryable" if retryable else "uncertain",
                    "record_id": item["id"],
                    "attempts": attempts,
                    "error_type": type(exc).__name__,
                    "explicit_rejection": rejected,
                }
                if retryable:
                    record["retry_after"] = time.time() + min(
                        300, 2 ** min(attempts, 8)
                    )
                if hasattr(exc, "smtp_code"):
                    record["smtp_code"] = exc.smtp_code
                self.state["outbox"][mid] = record
                self.save()
                # No message bodies, credentials or server error text in logs.
                print(
                    json.dumps({"event": "native_outbound_failed", **record}),
                    flush=True,
                )
                continue
            for _ in range(20):
                if self.received(item["to_address"], mid):
                    break
                time.sleep(0.2)
            else:
                continue
            self.operator(
                "/operator/native-mail/ack",
                {"id": item["id"], "message_id": mid, "receipt_verified": True},
            )
            self.state["outbox"][mid] = {"status": "received", "record_id": item["id"]}
            self.save()
            delivered += 1
            print(
                json.dumps(
                    {"event": "native_outbound_delivered", "record_id": item["id"]}
                ),
                flush=True,
            )
        return delivered

    def once(self):
        with self._locked():
            if self.operator("/operator/readiness")["frozen"]:
                return {"status": "prototype_frozen"}
            return {"imported": self.inbound(), "delivered": self.outbound()}


if __name__ == "__main__":
    import signal
    import sys

    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    bridge = Bridge()
    while True:
        try:
            print(json.dumps({"event": "bridge_cycle", **bridge.once()}), flush=True)
        except Exception as exc:
            print(
                json.dumps(
                    {"event": "bridge_cycle_failed", "error_type": type(exc).__name__}
                ),
                flush=True,
            )
            if os.getenv("BRIDGE_ONCE") == "1":
                sys.exit(1)
        if os.getenv("BRIDGE_ONCE") == "1":
            break
        time.sleep(2)
