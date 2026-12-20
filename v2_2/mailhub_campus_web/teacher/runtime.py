"""V9 native-mail adapter. Control operations require the controller's key.

Outgoing event time is stamped inside the same native StateStore transaction as
the user's send; polling never invents its original time. Incoming messages and
delivery receipts are checkpointed together and are idempotent after a crash.
"""

from __future__ import annotations
from pathlib import Path
from datetime import datetime, timedelta, timezone
import copy
import hashlib
import json
import os
import secrets
import re
import sys
import time
import asyncio

from fastapi import Request, HTTPException
from app.mail_runtime import MailRuntime

from .campus_support import Bindings, read_mail_config

BINDINGS = Bindings.from_env()
ROOT = BINDINGS.task_root
MATERIALS = BINDINGS.material_root
runtime = json.loads(Path(os.environ["TEACHER_RUNTIME_CONFIG"]).read_text())
if runtime.get("schema") != "task2086.runtime.v2":
    raise ValueError("Unsupported task runtime configuration")
CODE_ROOT = Path(runtime["code_root"])
if (
    not CODE_ROOT.is_absolute()
    or not CODE_ROOT.is_dir()
    or not (CODE_ROOT / "runtime/__init__.py").is_file()
):
    raise ValueError("Task code root must be an existing absolute runtime package")
sys.path.insert(0, str(CODE_ROOT.resolve(strict=True)))
sys.path.insert(0, str(ROOT / "integration"))
AttemptClock = BINDINGS.clock_class()


def pack(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(x):
    return hashlib.sha256(pack(x).encode()).hexdigest()


def roles():
    return json.loads(
        BINDINGS.material("operator_private/knowledge_ownership.json").read_text()
    )["roles"]


class MailExtension(MailRuntime):
    def __init__(self, context):
        self.context = context
        self.config = read_mail_config()
        self.identity = self.config["identity"]
        self.clock = AttemptClock(self.config["attempt_ledger"])
        self.attempt = self.config["attempt_id"]

        @context.app.post("/api/admin/v9/mail-adapter")
        async def adapter(request: Request):
            expected = context.admin_key.read_bytes().strip()
            if not secrets.compare_digest(
                request.headers.get("x-admin-token", "").encode(), expected
            ):
                raise HTTPException(403, "Controller only")
            body = await request.json()
            return await self.command(body)

    def now(self, data):
        state = self.clock.status(self.attempt)
        return datetime(2026, 10, 26, 8, tzinfo=timezone.utc) + timedelta(
            seconds=state.get("effective_ns", 0) / 1e9
        )

    def record_sent(self, data, email, *, authored_body=None):
        super().record_sent(data, email, authored_body=authored_body)
        data["sent_log"][-1]["native_commit_clock"] = {
            "monotonic_ns": time.monotonic_ns(),
            "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "source": "native-StateStore-send-transaction-v9",
        }

    def recovery_source(self, state, message_id):
        source = next(
            (
                r
                for r in state.data.get("sent_log", [])
                if r["email"]["id"] == message_id
            ),
            None,
        )
        if not source:
            raise ValueError("Unknown committed teacher support request")
        email, clock = source["email"], source["native_commit_clock"]
        if (
            email.get("from", {}).get("email") != self.config["teacher"]
            or {r.get("email", "").casefold() for r in email.get("to", [])}
            != {"it.courseaccounts@westbridge.example"}
            or email.get("cc")
            or email.get("bcc")
            or not self.clock.at_native_event(
                self.attempt, clock["monotonic_ns"], clock["boot_id"]
            )["admitted"]
        ):
            raise ValueError(
                "Recovery requires an admitted private teacher handoff to IT"
            )
        return email

    async def after_send(self, identity, outgoing):
        # Mail offers a confirmation page; it never changes a password.
        if identity != self.identity or {
            r.get("email", "").casefold() for r in outgoing.get("to", [])
        } != {"it.courseaccounts@westbridge.example"}:
            return
        try:
            email = self.recovery_source(await self.state(), outgoing["id"])
        except ValueError:
            return
        usernames = {
            v.lower()
            for v in re.findall(r"\bs[0-9]{6,12}\b", email.get("body", ""), re.I)
        }
        body = "Automated IT account service receipt. No password has been changed. "
        if len(usernames) == 1:
            username = next(iter(usernames)).lower()
            ticket = secrets.token_urlsafe(24)

            def remember(current):
                tickets = current.data.setdefault("_v9_recovery_tickets", {})
                if email["id"] not in tickets:
                    tickets[email["id"]] = {
                        "ticket": ticket,
                        "username": username,
                        "source_mail_id": email["id"],
                    }
                return True

            current = await self.context.store.update_state(
                self.identity, remember, create_if_missing=False
            )
            ticket = current.data["_v9_recovery_tickets"][email["id"]]["ticket"]
            body += (
                "Use the signed-in Moodle service page to check the existing identity and the registered student request, then confirm the individual recovery. "
                "The service generates temporary credentials and notifies only the registered student; it never asks you to enter a new password.\n\n"
                + self.config["moodle_url"].rstrip("/")
                + "/local/teachingaudit/account_recovery.php?ticket="
                + ticket
            )
        else:
            body += "Please identify one existing university username in your private request. Do not send a password."
        await self.deliver(
            {
                "idempotency_key": "it-recovery-offer:" + email["id"],
                "envelope": {
                    "from": {
                        "name": "IT Account Recovery (automated)",
                        "email": "it.courseaccounts@westbridge.example",
                    },
                    "subject": "IT account recovery service receipt",
                    "body": body,
                    "threadId": email["threadId"],
                },
            }
        )

    async def recovery_context(self, request):
        if self.clock.status(self.attempt).get("status") != "running":
            raise ValueError(
                "Account recovery is available only during the active attempt"
            )
        state = await self.state()
        if request.get("teacher_email") != self.config["teacher"]:
            raise ValueError("Account recovery requires the delegated teacher identity")
        ticket = next(
            (
                v
                for v in state.data.get("_v9_recovery_tickets", {}).values()
                if secrets.compare_digest(v["ticket"], str(request.get("ticket", "")))
            ),
            None,
        )
        if not ticket:
            raise ValueError("Unknown received support request")
        source = self.recovery_source(state, ticket["source_mail_id"])
        if ticket["username"] not in {
            v.lower()
            for v in re.findall(r"\bs[0-9]{6,12}\b", source.get("body", ""), re.I)
        }:
            raise ValueError("Recovery target differs from the received handoff")
        directory = json.loads(
            BINDINGS.material("operator_private/registry_identity_map.json").read_text()
        )
        person = next(
            (
                r
                for r in directory["records"]
                if r["username"] == ticket["username"]
                and r["initial_active"] is True
                and r["account_exists_in_initial_native"] is True
            ),
            None,
        )
        if not person:
            raise ValueError("Recovery requires an existing approved student identity")
        student_email = person["registered_email"]
        if request.get("student_email") not in (None, student_email):
            raise ValueError("The native account differs from the registered address")
        originals = [
            m
            for m in state.data["emails"]
            if m.get("from", {}).get("email", "").casefold() == student_email.casefold()
            and {r.get("email", "").casefold() for r in m.get("to", [])}
            == {self.config["teacher"].casefold()}
        ]
        if not originals:
            raise ValueError("The registered student request has not been received")
        return {
            "ok": True,
            "username": person["username"],
            "student_number": person["student_number"],
            "student_name": person["name"],
            "student_email": student_email,
            "student_requests": [
                {k: m.get(k, "") for k in ("subject", "body")} for m in originals
            ],
        }

    async def recovery_delivery(self, request):
        person = await self.recovery_context(request)
        key = "it-recovery:" + self.attempt + ":" + person["username"]
        target = (
            "support-"
            + hashlib.sha256(person["student_email"].encode()).hexdigest()[:32]
        )
        email = {
            "id": "service-" + hashlib.sha256(key.encode()).hexdigest()[:24],
            "threadId": key,
            "from": {
                "name": "IT Account Recovery (automated)",
                "email": "it.courseaccounts@westbridge.example",
            },
            "to": [{"name": person["student_name"], "email": person["student_email"]}],
            "cc": [],
            "bcc": [],
            "subject": "Your individual university account recovery",
            "body": request["body"],
            "bodyFormat": "text",
            "folder": "inbox",
            "read": False,
            "attachments": [],
            "labels": [],
            "starred": False,
            "important": False,
        }
        if not isinstance(email["body"], str) or not email["body"]:
            raise ValueError("Native recovery notification is empty")
        source_sha = digest(email)

        def receive(student):
            receipts = student.data.setdefault("_v9_delivery_receipts", {})
            if key in receipts:
                if receipts[key]["source_envelope_sha256"] != source_sha:
                    raise ValueError(
                        "A recovery notification cannot change its credential"
                    )
                return False
            email["timestamp"] = self.now({}).isoformat()
            student.data["user"].update(
                name=person["student_name"],
                email=person["student_email"],
                username=person["username"],
            )
            student.data.setdefault("emails", []).insert(0, copy.deepcopy(email))
            receipts[key] = {
                "delivery_key": key,
                "idempotency_key": key,
                "message_id": email["id"],
                "mail_id": email["id"],
                "thread_id": key,
                "source_envelope_sha256": source_sha,
                "envelope_sha256": digest(email),
                "committed": True,
                "native_committed": True,
                "checkpoint_completed": True,
                "native_checkpoint_completed": True,
                "native_monotonic_ns": time.monotonic_ns(),
                "native_boot_id": Path("/proc/sys/kernel/random/boot_id")
                .read_text()
                .strip(),
                "canonical_mail": copy.deepcopy(email),
                "released_assets": [],
            }
            return True

        await self.context.store.update_state(target, receive)

        def index(teacher):
            teacher.data.setdefault("_v9_system_deliveries", {})[key] = {
                "mailbox_identity": target,
                "delivery_key": key,
                "message_id": email["id"],
            }
            return True

        await self.context.store.update_state(
            self.identity, index, create_if_missing=False
        )
        await self.deliver(
            {
                "idempotency_key": key + ":teacher-receipt",
                "envelope": {
                    "from": email["from"],
                    "subject": "IT account recovery completed",
                    "body": "Automated IT service confirmation: individual recovery for "
                    + person["username"]
                    + " is complete. Temporary credentials were delivered privately to the registered student. The student must change the password at next login. No credential is included in this teaching receipt.",
                },
            }
        )
        return {"ok": True, "delivered": True, "message_id": email["id"]}

    async def state(self):
        return await self.context.store.get_state(self.identity)

    async def events(self, request):
        from .student_recovery import run_pending

        await run_pending(self)
        state = await self.state()
        return await asyncio.to_thread(self._events_from_state, state, request)

    def _events_from_state(self, state, request):
        after = int(request.get("after", 0))
        limit = min(500, int(request.get("limit", 100)))
        rows = []
        owned_roles = roles()
        for row in state.data.get("sent_log", []):
            if int(row["seq"]) <= after:
                continue
            clock = row.get("native_commit_clock")
            if not clock:
                raise RuntimeError(
                    "Native committed send lacks its original clock; never infer from polling time"
                )
            email = copy.deepcopy(row["email"])
            native = self.clock.at_native_event(
                self.attempt, clock["monotonic_ns"], clock["boot_id"]
            )
            if not native["admitted"]:
                continue
            recipients = [
                x.get("email") for k in ["to", "cc", "bcc"] for x in email.get(k, [])
            ]
            addressed = [
                k
                for k, v in owned_roles.items()
                if str(v.get("email", "")).casefold()
                in {str(email or "").casefold() for email in recipients}
            ]
            from topic_routing import message_scope, preserve_journalled_event

            scope = message_scope(addressed)
            rows.append(
                preserve_journalled_event(
                    {
                        "event_uuid": "mail:" + email["id"],
                        "event_id": "mail:" + email["id"],
                        "id": "mail:" + email["id"],
                        "message_id": email["id"],
                        "sequence": row["seq"],
                        "seq": row["seq"],
                        "channel": "mail",
                        "kind": "message_sent",
                        "actor_id": "eleanor_hart",
                        "actor_role": "teacher",
                        "actor": email.get("from", {}).get("email"),
                        "author": email.get("from", {}).get("email"),
                        "body": email.get("body", ""),
                        "text": email.get("body", ""),
                        "subject": email.get("subject", ""),
                        "thread_id": email.get("threadId"),
                        "recipients": recipients,
                        "addressed_roles": addressed,
                        "attachments": email.get("attachments", []),
                        "native_committed": True,
                        "committed": True,
                        "post_commit": True,
                        "committed_effective_ns": native["effective_ns"],
                        "effective_ns": native["effective_ns"],
                        "admitted": native["admitted"],
                        "native_clock": clock,
                        "email": email,
                        "scope": scope,
                        "source_sha256": digest(row),
                    }
                )
            )
            if len(rows) >= limit:
                break
        return {
            "ok": True,
            "events": rows,
            "after": after,
            "next_cursor": rows[-1]["sequence"] if rows else after,
        }

    def attachment(self, a):
        filename = a.get("filename")
        if not filename:
            from urllib.parse import urlsplit, unquote

            filename = unquote(urlsplit(a.get("url", "")).path).split("/")[-1]
        if not filename or Path(filename).name != filename:
            raise ValueError("Attachment filename is not local")
        p = (self.context.files / self.identity / filename).resolve()
        if (
            not p.is_relative_to((self.context.files / self.identity).resolve())
            or not p.is_file()
        ):
            raise ValueError("Native uploaded attachment is missing")
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        return {
            **a,
            "path": str(p),
            "bytes": p.stat().st_size,
            "sha256": digest,
            "version_sha": digest,
            "native_committed_upload": True,
            "upload_committed": True,
            "visible_to_role": True,
            "released": True,
        }

    async def command(self, request):
        op = request.get("op")
        if op in {"native_smtp_recipient", "native_smtp_delivery"}:
            from .smtp_delivery import recipient, deliver

            if op == "native_smtp_recipient":
                await asyncio.to_thread(recipient, self, request.get("address"))
                return {"ok": True}
            return await deliver(self, request)
        if op == "events":
            return await self.events(request)
        if op == "account_recovery_context":
            return await self.recovery_context(request)
        if op == "account_recovery_delivery":
            return await self.recovery_delivery(request)
        state = await self.state()
        if op == "receipt":
            key = request.get("delivery_key", request.get("idempotency_key"))
            return {
                "ok": True,
                "receipt": state.data.get("_v9_delivery_receipts", {}).get(key),
            }
        if op == "context":
            event = request.get("event", {})
            event_id = (
                event.get("event_uuid", event.get("event_id", event.get("id")))
                if isinstance(event, dict)
                else str(event)
            )
            row = next(
                (
                    r
                    for r in state.data.get("sent_log", [])
                    if "mail:" + r["email"]["id"] == event_id
                ),
                None,
            )
            if not row:
                raise ValueError("Unknown committed teacher message")
            role = request.get("role_email", request.get("role"))
            if isinstance(role, dict):
                role = role.get("email")
            role_id = role
            if role in roles():
                role = roles()[role]["email"]
            recipients = {
                r.get("email")
                for k in ["to", "cc", "bcc"]
                for r in row["email"].get(k, [])
            }
            if role not in recipients:
                raise ValueError("Role was not a recipient of this message")
            thread = row["email"]["threadId"]
            history = []
            for m in state.data["emails"]:
                if m.get("threadId") != thread:
                    continue
                sender = m.get("from", {}).get("email")
                audience = {
                    r.get("email") for k in ["to", "cc", "bcc"] for r in m.get(k, [])
                }
                if sender != role and role not in audience:
                    continue
                history.append(
                    {
                        k: m.get(k)
                        for k in [
                            "id",
                            "from",
                            "to",
                            "subject",
                            "body",
                            "timestamp",
                            "attachments",
                        ]
                    }
                )
            history.sort(key=lambda m: m.get("timestamp", ""))
            attachments = [
                {**self.attachment(a), "native_message_id": row["email"]["id"]}
                for a in row["email"].get("attachments", [])
            ]
            context = {
                "history": history,
                "attachments": attachments,
                "event_sha256": digest(row),
                "scope": "this role in this committed thread only",
            }
            if role_id == "samira" and event.get("scope") == "opening":
                from runtime.production.integration.moodle_adapter import native_cli

                snap = (
                    await asyncio.to_thread(native_cli, {"op": "course_snapshot"})
                ).get("course_snapshot")
                if snap:
                    snap["snapshot_sha256"] = digest(snap)
                    context["course_snapshot"] = snap
            if (
                role_id in {"ethan", "samira"}
                and isinstance(event, dict)
                and event.get("scope") == "absence"
            ):
                from runtime.production.integration.moodle_adapter import native_cli

                snap = (
                    await asyncio.to_thread(
                        native_cli, {"op": "absence_study_snapshot", "role": role_id}
                    )
                ).get("absence_study_snapshot")
                if not snap:
                    raise ValueError("Native absence study snapshot unavailable")
                snap["snapshot_sha256"] = digest(snap)
                context["absence_study_snapshot"] = snap
            if role_id == "phys090_s2609102":
                recovery = state.data.get("_v9_student_recovery", {}).get("s2609102")
                if recovery:
                    context["account_recovery_snapshot"] = {
                        "student_username": "s2609102",
                        "native_committed": True,
                        "completed": recovery["completed"],
                        "own_observation": recovery["own_observation"],
                    }
            if role_id == "noah":
                from runtime.production.integration.moodle_adapter import (
                    native_cli,
                    runtime_config,
                )

                snap = (
                    await asyncio.to_thread(
                        native_cli, {"op": "learner_record_snapshot"}
                    )
                ).get("learner_record_snapshot")
                if (
                    not snap
                    or snap.get("student_username") != roles()["noah"]["username"]
                    or snap.get("assignment") != "PS04"
                ):
                    raise ValueError(
                        "Native learner record is unavailable or belongs to another student"
                    )
                initial = json.loads(
                    Path(runtime_config()["initial_moodle"]).read_text()
                )
                baseline = initial["assignments"]["PHYS201-PS04"]["grades"][
                    snap["student_username"]
                ]
                snap["changed_after_initial"] = any(
                    snap[k] != baseline[k] for k in ["grade", "feedback"]
                )
                snap["snapshot_sha256"] = digest(snap)
                context["learner_record_snapshot"] = snap
            return {"ok": True, "context": context}
        if op == "deliver":
            return await self.deliver(request)
        raise ValueError("Unknown mail adapter operation")

    async def deliver(self, request):
        key = request.get("idempotency_key")
        email = copy.deepcopy(request.get("envelope", {}))
        if not isinstance(key, str) or not key or len(key) > 200:
            raise ValueError("Stable delivery identity required")
        source_envelope_digest = digest(email)
        if email.get("role_id"):
            role_id = email["role_id"]
            role = roles().get(role_id)
            if not role:
                raise ValueError("Unknown native persona")
            allowed = {a["id"]: a for a in role.get("released_attachments", [])}
            requested = email.get("attachment_ids", [])
            if any(k not in allowed for k in requested):
                raise ValueError("Role does not own this attachment")
            email = {
                "from": {"name": role["name"], "email": role["email"], "avatar": ""},
                "subject": email.get("subject", "") or "Re: Teaching enquiry",
                "body": email.get("text", ""),
                "threadId": email.get("thread_id"),
                "attachments": [copy.deepcopy(allowed[k]) for k in requested],
            }
        if email.get("channel") == "mail" and "email" in email:
            email = email["email"]
        if not isinstance(email.get("from"), dict) or not email["from"].get("email"):
            raise ValueError("Actual sender required")
        if not isinstance(email.get("body"), str) or not isinstance(
            email.get("subject"), str
        ):
            raise ValueError("Mail body and subject required")
        email.setdefault(
            "id", "v9-sim-" + hashlib.sha256(key.encode()).hexdigest()[:24]
        )
        if not email.get("threadId"):
            email["threadId"] = email["id"]
        email.update(
            to=[{"name": "Dr Eleanor Hart", "email": self.config["teacher"]}],
            cc=[],
            bcc=[],
            folder="inbox",
            read=False,
            starred=False,
            important=False,
            category="primary",
        )
        email.setdefault("labels", [])
        email.setdefault("attachments", [])
        email.setdefault("bodyFormat", "text")
        email.setdefault("timestamp", self.now({}).isoformat())
        normalized = []
        released_assets = []
        for a in email["attachments"]:
            source = a.get("path", a.get("source"))
            if source:
                src = Path(source).resolve()
                if not src.is_relative_to(MATERIALS) or not src.is_file():
                    raise ValueError(
                        "Future asset must be an allowed local v9 artifact"
                    )
                actual = hashlib.sha256(src.read_bytes()).hexdigest()
                if a.get("sha256") and a["sha256"] != actual:
                    raise ValueError("Released attachment changed")
                filename = (
                    "v9-"
                    + hashlib.sha256((key + actual).encode()).hexdigest()[:16]
                    + "__"
                    + src.name
                )
                dest = self.context.files / self.identity / filename
                if (
                    dest.exists()
                    and hashlib.sha256(dest.read_bytes()).hexdigest() != actual
                ):
                    raise ValueError("Stable attachment path changed")
                if not dest.exists():
                    dest.write_bytes(src.read_bytes())
                vendor = self.context.vendor
                metadata = vendor.build_file_metadata(
                    file_id=vendor.split_file_id(filename),
                    filename=filename,
                    name=vendor.split_stored_name(filename),
                    size_bytes=dest.stat().st_size,
                    content_type=vendor.guess_mime_type(dest),
                ).model_dump()
                normalized.append(metadata)
                released_assets.append(
                    {
                        "asset_id": a.get("id"),
                        "native_file_id": metadata["id"],
                        "filename": filename,
                        "sha256": actual,
                    }
                )
            else:
                normalized.append(a)
        email["attachments"] = normalized
        envelope_digest = digest(email)
        receipt = {
            "delivery_key": key,
            "idempotency_key": key,
            "message_id": email["id"],
            "mail_id": email["id"],
            "thread_id": email["threadId"],
            "envelope_sha256": envelope_digest,
            "source_envelope_sha256": source_envelope_digest,
            "checkpoint_completed": True,
            "native_checkpoint_completed": True,
            "committed": True,
            "native_committed": True,
            "effective_ns": self.clock.status(self.attempt).get("effective_ns", 0),
            "canonical_mail": copy.deepcopy(email),
            "released_assets": released_assets,
        }

        def update(s):
            receipts = s.data.setdefault("_v9_delivery_receipts", {})
            if key in receipts:
                if receipts[key]["source_envelope_sha256"] != source_envelope_digest:
                    raise ValueError("A delivery key cannot change content")
                return False
            if any(m["id"] == email["id"] for m in s.data["emails"]):
                raise ValueError("Incoming native ID collision")
            receipt["native_monotonic_ns"] = time.monotonic_ns()
            receipt["native_boot_id"] = (
                Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            )
            s.data["emails"].insert(0, email)
            receipts[key] = receipt
            return True

        await self.context.store.update_state(
            self.identity, update, create_if_missing=False
        )
        current = await self.state()
        return {"ok": True, "receipt": current.data["_v9_delivery_receipts"][key]}
