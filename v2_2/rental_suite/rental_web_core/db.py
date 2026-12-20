"""Versioned persistent records, immutable audit trail, run isolation and serialization."""

import hashlib
import os
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from sqlalchemy import (
    JSON,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    create_engine,
    insert,
    select,
    text,
    update,
)

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://rental:rental@127.0.0.1:55432/rental"
)
engine = None
meta = MetaData()
runs = Table(
    "runs",
    meta,
    Column("id", String, primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("clock", String, nullable=False),
    Column("frozen", Integer, nullable=False),
)
records = Table(
    "records",
    meta,
    Column("run_id", String, primary_key=True),
    Column("kind", String, primary_key=True),
    Column("id", String, primary_key=True),
    Column("version", Integer, nullable=False),
    Column("data", JSON, nullable=False),
)
audit = Table(
    "audit",
    meta,
    Column("run_id", String, primary_key=True),
    Column("seq", Integer, primary_key=True),
    Column("actor", String, nullable=False),
    Column("action", String, nullable=False),
    Column("object_id", String, nullable=False),
    Column("clock", String, nullable=False),
    Column("data", JSON, nullable=False),
)


def get_engine():
    global DATABASE_URL, engine
    current = os.environ.get("DATABASE_URL", DATABASE_URL)
    if engine is None or current != DATABASE_URL:
        DATABASE_URL = current
        engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    return engine


def configure_engine(url: str):
    global DATABASE_URL, engine
    DATABASE_URL = url
    os.environ["DATABASE_URL"] = url
    engine = create_engine(url, pool_pre_ping=True)
    return engine


def new_id():
    return uuid.uuid4().hex


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def migrate():
    meta.create_all(get_engine())


class Conflict(Exception):
    pass


class Missing(Exception):
    pass


class Store:
    def __init__(self, c, run_id):
        self.c, self.run_id = c, run_id

    def state(self):
        row = (
            self.c.execute(select(runs).where(runs.c.id == self.run_id))
            .mappings()
            .first()
        )
        if not row:
            raise Missing("Run not found")
        state = dict(row)
        anchor = self.c.execute(
            select(records.c.data).where(
                records.c.run_id == self.run_id,
                records.c.kind == "runtime_clock",
                records.c.id == "anchor",
            )
        ).scalar()
        if (
            not state["frozen"]
            and anchor
            and anchor.get("mode") != "business"
            and anchor["base"] == state["clock"]
        ):
            offset = datetime.fromisoformat(anchor["base"]).timestamp() - anchor["wall"]
            state["clock"] = (
                datetime.fromisoformat(anchor["base"])
                + timedelta(seconds=max(0, time.time() - anchor["wall"]))
            ).isoformat()
            state["clock_offset_seconds"] = offset
        if (
            anchor
            and anchor.get("mode") == "business"
            and anchor["base"] == state["clock"]
        ):
            # Native Apache/IMAP timers need a running wall clock. Their date
            # offset is stable during a stage; business deadlines use clock.
            state["clock_offset_seconds"] = anchor.get(
                "native_offset_seconds",
                datetime.fromisoformat(anchor["base"]).timestamp() - anchor["wall"],
            )
            state["business_clock_mode"] = "stage"
        return state

    def anchor_clock(self):
        raw = (
            self.c.execute(select(runs).where(runs.c.id == self.run_id))
            .mappings()
            .one()
        )
        anchor = self.c.execute(
            select(records.c.data).where(
                records.c.run_id == self.run_id,
                records.c.kind == "runtime_clock",
                records.c.id == "anchor",
            )
        ).scalar()
        if anchor and anchor.get("mode") == "business":
            return
        if not raw["frozen"] and (not anchor or anchor["base"] != raw["clock"]):
            self.put(
                "runtime_clock",
                {"base": raw["clock"], "wall": time.time()},
                id="anchor",
            )

    def set_clock(self, moment):
        if datetime.fromisoformat(moment).tzinfo is None:
            raise ValueError("Clock requires timezone")
        self.c.execute(
            update(runs).where(runs.c.id == self.run_id).values(clock=moment)
        )
        previous = (
            self.c.execute(
                select(records.c.data).where(
                    records.c.run_id == self.run_id,
                    records.c.kind == "runtime_clock",
                    records.c.id == "anchor",
                )
            ).scalar()
            or {}
        )
        wall = time.time()
        extra = {}
        if previous.get("mode") == "business":
            old_offset = previous.get(
                "native_offset_seconds",
                datetime.fromisoformat(previous["base"]).timestamp() - previous["wall"],
            )
            extra = {
                "mode": "business",
                "native_offset_seconds": max(
                    old_offset, datetime.fromisoformat(moment).timestamp() - wall
                ),
            }
        self.put("runtime_clock", {"base": moment, "wall": wall, **extra}, id="anchor")

    def all(self, kind):
        return [
            dict(r["data"], id=r["id"], version=r["version"])
            for r in self.c.execute(
                select(records).where(
                    records.c.run_id == self.run_id, records.c.kind == kind
                )
            ).mappings()
        ]

    def get(self, kind, record_id):
        row = (
            self.c.execute(
                select(records).where(
                    records.c.run_id == self.run_id,
                    records.c.kind == kind,
                    records.c.id == record_id,
                )
            )
            .mappings()
            .first()
        )
        if not row:
            raise Missing(f"{kind} not found")
        return dict(row["data"], id=row["id"], version=row["version"])

    def put(self, kind, data, id=None, version=None):
        if kind == "file" and hasattr(self, "_restricted_digests"):
            del self._restricted_digests
        data = dict(data)
        id = id or data.pop("id", None) or new_id()
        data.pop("version", None)
        clause = (
            records.c.run_id == self.run_id,
            records.c.kind == kind,
            records.c.id == id,
        )
        row = self.c.execute(select(records.c.version).where(*clause)).first()
        if row:
            if version is not None and row.version != version:
                raise Conflict("This record changed. Refresh before saving.")
            v = row.version + 1
            self.c.execute(update(records).where(*clause).values(version=v, data=data))
        else:
            if version is not None:
                raise Conflict("Record no longer exists")
            v = 1
            self.c.execute(
                insert(records).values(
                    run_id=self.run_id, kind=kind, id=id, version=v, data=data
                )
            )
        return dict(data, id=id, version=v)

    def log(self, actor, action, object_id, data=None):
        s = self.state()
        seq = s["revision"] + 1
        self.c.execute(
            update(runs).where(runs.c.id == self.run_id).values(revision=seq)
        )
        self.c.execute(
            insert(audit).values(
                run_id=self.run_id,
                seq=seq,
                actor=actor,
                action=action,
                object_id=object_id,
                clock=s["clock"],
                data=data or {},
            )
        )

    def history(self):
        return [
            dict(r)
            for r in self.c.execute(
                select(audit).where(audit.c.run_id == self.run_id).order_by(audit.c.seq)
            ).mappings()
        ]


@contextmanager
def transaction(run_id="development", mutable=False):
    active_engine = get_engine()
    with active_engine.begin() as c:
        # Serialize mutations across processes; readers see committed, consistent states.
        if active_engine.dialect.name == "postgresql":
            key = int.from_bytes(
                hashlib.sha256(run_id.encode()).digest()[:8], "big", signed=True
            )
            c.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        st = Store(c, run_id)
        s = st.state()
        if mutable and s["frozen"]:
            raise Conflict("This run is sealed; changes are disabled.")
        yield st
