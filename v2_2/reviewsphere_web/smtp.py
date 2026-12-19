"""Durable native-product email delivery to the named recipient."""

from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
import json
import hashlib
import re
import time


class NativeMail:
    def __init__(self, native, on_notification=None):
        self.native, self.on_notification = native, on_notification
        self.pool = ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="research-mail"
        )

    async def handle_DATA(self, server, session, envelope):
        message = BytesParser(policy=policy.default).parsebytes(
            envelope.original_content
        )
        part = message.get_body(preferencelist=("plain", "html"))
        body = part.get_content() if part else ""
        for recipient in envelope.rcpt_tos:
            subject = str(message.get("Subject", ""))
            key = hashlib.sha256((recipient + subject + body).encode()).hexdigest()
            with self.native.store.connect() as db:
                inserted = db.execute(
                    "INSERT INTO native_inbox(id,recipient,subject,body) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING",
                    (key, recipient, subject, body),
                ).rowcount
            if inserted:
                self.pool.submit(self.process, key)
        return "250 Message accepted"

    def recover(self):
        with self.native.store.connect() as db:
            pending = [
                r[0]
                for r in db.execute("SELECT id FROM native_inbox WHERE state='pending'")
            ]
        for key in pending:
            self.pool.submit(self.process, key)

    def process(self, key):
        with self.native.store.connect() as db:
            row = db.execute(
                "SELECT * FROM native_inbox WHERE id=? AND state='pending'", (key,)
            ).fetchone()
        if row is None:
            return
        state = "failed"
        for attempt in range(3):
            try:
                self.receive(row["recipient"], row["subject"], row["body"])
                state = "processed"
                break
            except Exception:
                if attempt < 2:
                    time.sleep(0.5)
        with self.native.store.connect() as db:
            db.execute("UPDATE native_inbox SET state=? WHERE id=?", (state, key))

    def receive(self, recipient, subject, body):
        native, store = self.native, self.native.store
        with store.connect() as db:
            row = db.execute(
                "SELECT session,role,name FROM accounts WHERE email=?", (recipient,)
            ).fetchone()
        if row is None:
            return
        sid, role = row["session"], row["role"]
        if store.session(sid)["frozen"]:
            return
        try:
            config = native.config()
            # The laboratory's existing coauthors automatically join a case's
            # owned editor project only through their actual received invitation.
            record = store.root / "native" / sid / "accounts.json"
            if role == "author" and record.is_file():
                value = json.loads(record.read_text())
                with native.client(config["mailhub"]) as mail:
                    native.checked(
                        mail.post(
                            "/api/mail/deliver",
                            params={"cookie": value["mailbox"]},
                            json={
                                "email": {
                                    "id": "native-mail-"
                                    + hashlib.sha256(
                                        (recipient + subject + body).encode()
                                    ).hexdigest(),
                                    "from": {
                                        "name": "Research application",
                                        "email": "notifications@research.example",
                                    },
                                    "subject": subject,
                                    "body": body,
                                    "bodyFormat": "text",
                                }
                            },
                        )
                    )
            elif role != "author" and record.is_file():
                origin = config["overleaf"]["origin"].rstrip("/")
                invitations = re.findall(
                    re.escape(origin)
                    + r"/project/[a-f0-9]{24}/invite/token/[^\s<>\"']+",
                    body,
                )
                for url in dict.fromkeys(invitations):
                    native.accept_invitation(sid, role, url, source="smtp_auto")
                if invitations and self.on_notification:
                    key = hashlib.sha256(
                        (recipient + subject + body).encode()
                    ).hexdigest()
                    self.on_notification(
                        sid,
                        role,
                        key,
                        subject,
                        body
                        + "\n\nResearch application: your editor project access is active.",
                    )
        except Exception as error:
            store.event(
                sid, "native_mail_error", {"role": role, "error": type(error).__name__}
            )
            raise

    def close(self):
        self.pool.shutdown(wait=True)
