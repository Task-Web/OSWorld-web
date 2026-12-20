"""Versioned persistent records, immutable audit trail, run isolation and serialization."""

import os, uuid, hashlib
from datetime import datetime, timezone
from contextlib import contextmanager
from sqlalchemy import (
    create_engine,
    MetaData,
    Table,
    Column,
    String,
    Integer,
    JSON,
    Text,
    select,
    text,
    insert,
    update,
    delete,
)

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://workplace:workplace@127.0.0.1:55431/workplace"
)
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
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


def new_id():
    return uuid.uuid4().hex


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def migrate():
    meta.create_all(engine)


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
        return dict(row)

    def all(self, kind):
        return [
            dict(r["data"], id=r["id"], version=r["version"])
            for r in self.c.execute(
                select(records).where(
                    records.c.run_id == self.run_id, records.c.kind == kind
                )
            ).mappings()
        ]

    def get(self, kind, id):
        row = (
            self.c.execute(
                select(records).where(
                    records.c.run_id == self.run_id,
                    records.c.kind == kind,
                    records.c.id == id,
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

    def delete(self, kind, id):
        self.c.execute(
            delete(records).where(
                records.c.run_id == self.run_id,
                records.c.kind == kind,
                records.c.id == id,
            )
        )

    def log(self, actor, action, id, data=None):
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
                object_id=id,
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


class ReadCache:
    """Request-local repeated reads, with detached values and write invalidation.

    Used only while constructing an actor's projection. Never shared across
    actors, transactions or requests; all permission decisions still run.
    """

    def __init__(self, store):
        self._store = store
        self._rows = {}

    def __getattr__(self, name):
        return getattr(self._store, name)

    def all(self, kind):
        from copy import deepcopy

        if kind not in self._rows:
            self._rows[kind] = {r["id"]: r for r in self._store.all(kind)}
        return deepcopy(list(self._rows[kind].values()))

    def get(self, kind, id):
        from copy import deepcopy

        if kind in self._rows:
            if id not in self._rows[kind]:
                raise Missing(f"{kind} not found")
            return deepcopy(self._rows[kind][id])
        return self._store.get(kind, id)

    def put(self, kind, *args, **kwargs):
        result = self._store.put(kind, *args, **kwargs)
        self._rows.pop(kind, None)
        if kind == "file" and "_restricted_digests" in self.__dict__:
            del self._restricted_digests
        return result

    def delete(self, kind, id):
        self._store.delete(kind, id)
        self._rows.pop(kind, None)


@contextmanager
def transaction(run_id="development", mutable=False):
    with engine.begin() as c:
        # Serialize mutations across processes; readers see committed, consistent states.
        if engine.dialect.name == "postgresql":
            key = int.from_bytes(
                hashlib.sha256(run_id.encode()).digest()[:8], "big", signed=True
            )
            c.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        st = Store(c, run_id)
        s = st.state()
        if mutable and s["frozen"]:
            raise Conflict("This run is sealed; changes are disabled.")
        yield st
