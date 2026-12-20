"""SQLite native state + immutable post-write outbox, committed in one transaction.

The native instant is recorded inside the state transaction (like Moodle's event
instant), never back-filled from a poll. Consumers see it only after COMMIT.
"""

import asyncio
import copy
import hashlib
import json
import sqlite3
import time
import uuid
from pathlib import Path

from fastapi import HTTPException
from app.models import UserState
from .seed_workspace import (
    IDENTITY,
    TEACHER,
    seed,
    colleague_roles,
    conversation_members,
)


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()


def text_sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def merged(dest, src):
    for k, v in src.items():
        if k in dest and isinstance(dest[k], dict) and isinstance(v, dict):
            merged(dest[k], v)
        else:
            dest[k] = copy.deepcopy(v)
    return dest


class DurableStore:
    def __init__(
        self,
        path,
        identity=IDENTITY,
        initial=None,
        clock_project=None,
        attachment_resolver=None,
    ):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.identity = identity
        self.lock = asyncio.Lock()
        self.clock_project = clock_project
        self.attachment_resolver = attachment_resolver
        self.boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        with self.db() as db:
            db.executescript(
                """
              CREATE TABLE IF NOT EXISTS state (identity TEXT PRIMARY KEY,body TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT,event_uuid TEXT UNIQUE NOT NULL,body TEXT NOT NULL,previous_hash TEXT NOT NULL,event_hash TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS deliveries (event_id TEXT PRIMARY KEY,request_hash TEXT NOT NULL,receipt TEXT NOT NULL);
            """
            )
            if not db.execute(
                "SELECT 1 FROM state WHERE identity=?", (identity,)
            ).fetchone():
                db.execute(
                    "INSERT INTO state VALUES(?,?)",
                    (identity, UserState(**(initial or seed())).model_dump_json()),
                )

    def db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def check(self, identity):
        if identity != self.identity:
            raise HTTPException(403, "Workspace session does not match")

    def file_visible(self, path):
        if not path.name.startswith("npc-artifact-"):
            return True
        with self.db() as db:
            tc = self._read(db).data["teamchat"]
        return any(
            a.get("filename") == path.name
            for ms in tc["messages"].values()
            for m in ms
            for a in m.get("attachments", [])
        )

    @property
    def entry_count(self):
        return 1

    @property
    def total_bytes(self):
        return self.path.stat().st_size

    def _read(self, db):
        return UserState.model_validate_json(
            db.execute(
                "SELECT body FROM state WHERE identity=?", (self.identity,)
            ).fetchone()[0]
        )

    async def get_state(self, identity):
        self.check(identity)
        with self.db() as db:
            return self._read(db)

    async def contains_state(self, identity):
        return identity == self.identity

    def _index(self, state):
        return {
            m["messageId"]: (cid, m)
            for cid, ms in state.data.get("teamchat", {}).get("messages", {}).items()
            for m in ms
        }

    @staticmethod
    def _message_fingerprint(m):
        return sha(
            {k: m.get(k) for k in ("senderId", "content", "attachments", "threadId")}
        )

    def _save(self, db, before, after, source=None):
        previous = self._index(before)
        current = self._index(after)
        tc = after.data["teamchat"]
        colleagues = colleague_roles(tc)
        channels = {c["channelId"]: c for c in tc["channels"]}
        dms = {d["dmId"]: d for d in tc["dms"]}
        new_events = []
        for mid in sorted(previous.keys() | current.keys()):
            old = previous.get(mid)
            new = current.get(mid)
            if (
                old
                and new
                and self._message_fingerprint(old[1])
                == self._message_fingerprint(new[1])
            ):
                continue
            cid, m = new or old
            ns = time.monotonic_ns()
            projection = (
                self.clock_project(ns, self.boot_id)
                if self.clock_project
                else {"status": "unstarted", "admitted": False, "effective_ns": 0}
            )
            if not old and new:
                from datetime import datetime, timedelta, timezone

                scenario = datetime(2026, 10, 26, 8, tzinfo=timezone.utc) + timedelta(
                    microseconds=projection["effective_ns"] // 1000
                )
                m["timestamp"] = scenario.isoformat()
            event = dict(
                event_uuid=str(uuid.uuid4()),
                channel="slack",
                message_id=mid,
                channel_id=cid,
                conversation_type="channel" if cid in channels else "dm",
                participants=channels.get(cid, {}).get(
                    "members", dms.get(cid, {}).get("participants", [])
                ),
                thread_id=m.get("threadId"),
                thread_ts=m.get("threadId"),
                actor_id=m["senderId"],
                actor_role=(
                    "teacher"
                    if m["senderId"] == TEACHER
                    else "npc" if m["senderId"] in colleagues else "background"
                ),
                text=m["content"],
                attachment_ids=[a.get("id") for a in m.get("attachments", [])],
                attachments=copy.deepcopy(m.get("attachments", [])),
                mentions=copy.deepcopy(m.get("mentions", [])),
                content_sha256=text_sha(m["content"]),
                version_sha=self._message_fingerprint(m),
                event_type="deleted" if new is None else "edited" if old else "created",
                edited_from=self._message_fingerprint(old[1]) if old else None,
                event_monotonic_ns=ns,
                event_boot_id=self.boot_id,
                committed_effective_ns=projection["effective_ns"],
                clock_projection=projection,
                post_commit=True,
                source_event_uuid=source,
                native_semantics="native instant inside durable state transaction; outbox visible only after successful COMMIT",
            )
            row = db.execute(
                "SELECT seq,event_hash FROM events ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            event["seq"] = (row["seq"] + 1) if row else 1
            prev = row["event_hash"] if row else "0" * 64
            eh = sha({"previous_hash": prev, "event": event})
            db.execute(
                "INSERT INTO events(seq,event_uuid,body,previous_hash,event_hash) VALUES(?,?,?,?,?)",
                (event["seq"], event["event_uuid"], pack(event), prev, eh),
            )
            new_events.append({**event, "event_hash": eh, "previous_hash": prev})
        db.execute(
            "UPDATE state SET body=? WHERE identity=?",
            (after.model_dump_json(), self.identity),
        )
        return new_events

    async def patch_state(self, identity, patch, note=None):
        self.check(identity)
        async with self.lock:
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                before = self._read(db)
                after = before.model_copy(deep=True)
                merged(after.data, patch)
                after.note = note or after.note
                after.touch()
                self._save(db, before, after)
                return after

    async def replace_state(self, identity, new_state):
        self.check(identity)
        async with self.lock:
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                before = self._read(db)
                after = UserState(**new_state)
                self._save(db, before, after)
                return after

    async def update_state(self, identity, updater, create_if_missing=True):
        self.check(identity)
        async with self.lock:
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                before = self._read(db)
                after = before.model_copy(deep=True)
                if updater(after):
                    after.touch()
                self._save(db, before, after)
                return after

    async def reset_state(self, identity):
        raise HTTPException(403, "Task workspace cannot be reset")

    async def delete_state(self, identity):
        raise HTTPException(403, "Task workspace cannot be deleted")

    def events(self, after=0):
        with self.db() as db:
            result = []
            for r in db.execute(
                "SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT 500", (after,)
            ):
                event = json.loads(r["body"])
                result.append(
                    {
                        **event,
                        "previous_hash": r["previous_hash"],
                        "event_hash": r["event_hash"],
                        "canonical_event_sha256": sha(event),
                    }
                )
            return result

    def verify(self):
        prev = "0" * 64
        seq = 0
        with self.db() as db:
            for r in db.execute("SELECT * FROM events ORDER BY seq"):
                event = json.loads(r["body"])
                seq += 1
                if (
                    r["seq"] != seq
                    or event["seq"] != seq
                    or event["event_uuid"] != r["event_uuid"]
                    or r["previous_hash"] != prev
                    or sha({"previous_hash": prev, "event": event}) != r["event_hash"]
                ):
                    raise RuntimeError("Native Slack event hash chain is invalid")
                prev = r["event_hash"]
        return {"verified": True, "event_cursor": seq, "head_sha256": prev}

    def event(self, event_uuid):
        with self.db() as db:
            r = db.execute(
                "SELECT body FROM events WHERE event_uuid=?", (event_uuid,)
            ).fetchone()
            return json.loads(r[0]) if r else None

    def receipt(self, event_id):
        with self.db() as db:
            r = db.execute(
                "SELECT receipt FROM deliveries WHERE event_id=?", (event_id,)
            ).fetchone()
            return json.loads(r[0]) if r else None

    def visible_event(self, event_uuid, actor, state=None):
        if state is None:
            with self.db() as db:
                state = self._read(db)
        tc = state.data["teamchat"]
        role = colleague_roles(tc).get(actor)
        if role is None:
            raise HTTPException(403, "Unknown colleague identity")
        event = self.event(event_uuid)
        if (
            not event
            or event["event_type"] == "deleted"
            or actor not in event["participants"]
            or TEACHER not in event["participants"]
            or not {actor, TEACHER}
            <= set(conversation_members(tc, event["channel_id"]))
        ):
            raise HTTPException(403, "Message is not visible to this colleague")
        return event, role

    async def deliver(self, payload):
        allowed = {
            "event_id",
            "idempotency_key",
            "actor_id",
            "channel_id",
            "thread_id",
            "thread_ts",
            "text",
            "attachment_ids",
            "source_event_uuid",
            "content_sha256",
            "envelope_sha256",
        }
        if set(payload) - allowed:
            raise HTTPException(422, "Unsupported delivery fields")
        eid = payload.get("event_id") or payload.get("idempotency_key")
        if not isinstance(eid, str) or not 1 <= len(eid) <= 240:
            raise HTTPException(422, "event_id required")
        actor = payload.get("actor_id")
        cid = payload.get("channel_id")
        text = payload.get("text")
        if not isinstance(text, str) or not 1 <= len(text) <= 15000:
            raise HTTPException(422, "Nonempty bounded text required")
        if (
            payload.get("content_sha256")
            and text_sha(text) != payload["content_sha256"]
        ):
            raise HTTPException(409, "Content SHA mismatch")
        if payload.get("attachment_ids") and not self.attachment_resolver:
            raise HTTPException(422, "NPC attachments require registered artifacts")
        request_hash = sha(payload)
        async with self.lock:
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                before = self._read(db)
                source, role = self.visible_event(
                    payload.get("source_event_uuid"), actor, before
                )
                old = db.execute(
                    "SELECT * FROM deliveries WHERE event_id=?", (eid,)
                ).fetchone()
                if old:
                    if old["request_hash"] != request_hash:
                        raise HTTPException(409, "Idempotency key content changed")
                    return {**json.loads(old["receipt"]), "duplicate": True}
                if (
                    not source
                    or source["actor_id"] != TEACHER
                    or source["channel_id"] != cid
                    or source["event_type"] == "deleted"
                ):
                    raise HTTPException(
                        409,
                        "Delivery must reference a committed teacher message in this conversation",
                    )
                if (
                    not source.get("clock_projection", {}).get("admitted")
                    and self.clock_project
                ):
                    projection = self.clock_project(
                        source["event_monotonic_ns"], source["event_boot_id"], source
                    )
                    if (
                        projection.get("admitted") is True
                        and projection.get("infra_recovery_id")
                        and projection.get("original_clock_projection")
                        == source["clock_projection"]
                        and projection.get("effective_ns")
                        == source["committed_effective_ns"]
                    ):
                        source = {**source, "clock_projection": projection}
                if not source.get("clock_projection", {}).get("admitted"):
                    raise HTTPException(
                        409,
                        "Source teacher message was outside admitted effective time",
                    )
                if actor not in source["participants"]:
                    raise HTTPException(403, "Colleague cannot see this conversation")
                attachments = [
                    self.attachment_resolver(actor, aid)
                    for aid in payload.get("attachment_ids", [])
                ]
                after = before.model_copy(deep=True)
                tc = after.data["teamchat"]
                tid = payload.get("thread_id") or payload.get("thread_ts")
                if source.get("thread_id") and tid != source["thread_id"]:
                    raise HTTPException(409, "Reply must stay in the source thread")
                if tid:
                    t = tc["threads"].get(tid)
                    if not t or (t.get("channelId") or t.get("dmId")) != cid:
                        raise HTTPException(
                            409, "Reply thread does not belong to conversation"
                        )
                    if (
                        not source.get("thread_id")
                        and t.get("parentMessageId") != source["message_id"]
                    ):
                        raise HTTPException(
                            409, "Reply thread is unrelated to the source message"
                        )
                mid = "npc-" + hashlib.sha256(eid.encode()).hexdigest()[:24]
                effective = source["clock_projection"]["effective_ns"]
                # UI uses the scenario date; this is not evidence of effective time.
                from datetime import datetime, timedelta, timezone

                when = datetime(2026, 10, 26, 8, tzinfo=timezone.utc) + timedelta(
                    microseconds=effective // 1000
                )
                m = dict(
                    messageId=mid,
                    senderId=actor,
                    content=text,
                    timestamp=when.isoformat(),
                    threadId=tid,
                    reactions=[],
                    attachments=attachments,
                    mentions=[],
                    isEdited=False,
                )
                tc["messages"][cid].append(m)
                if tid:
                    tc["threads"][tid]["replies"].append(mid)
                tc["notifications"].append(
                    dict(
                        notificationId="notification-" + mid,
                        type="thread_reply" if tid else "message",
                        messageId=mid,
                        channelId=(
                            cid if source["conversation_type"] == "channel" else None
                        ),
                        dmId=cid if source["conversation_type"] == "dm" else None,
                        userId=TEACHER,
                        timestamp=when.isoformat(),
                        read=False,
                    )
                )
                if source["conversation_type"] == "dm":
                    for dm in tc["dms"]:
                        if dm["dmId"] == cid:
                            dm.update(
                                lastMessage=text,
                                lastTime=when.isoformat(),
                                unreadCount=dm.get("unreadCount", 0) + 1,
                            )
                after.touch()
                after.note = "New colleague reply"
                events = self._save(db, before, after, source=source["event_uuid"])
                native = next(e for e in events if e["message_id"] == mid)
                receipt = dict(
                    committed=True,
                    native_checkpoint_completed=True,
                    idempotency_key=eid,
                    event_id=eid,
                    message_id=mid,
                    event_uuid=native["event_uuid"],
                    seq=native["seq"],
                    content_sha256=text_sha(text),
                    native_monotonic_ns=native["event_monotonic_ns"],
                    native_boot_id=self.boot_id,
                    duplicate=False,
                )
                db.execute(
                    "INSERT INTO deliveries VALUES(?,?,?)",
                    (eid, request_hash, pack(receipt)),
                )
                return receipt
