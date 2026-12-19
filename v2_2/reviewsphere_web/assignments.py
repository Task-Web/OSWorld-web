"""Timed venue assignments with independent records and scoped artifact access."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import tempfile
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from .artifacts import archive_members, render, validate_pdf
from .workspace_catalog import project_files


Kind = Literal["camera-ready", "external-review"]
Phase = Literal["research", "revision", "final"]
INPUTS = {
    "camera-ready": ("paper.pdf", "requests.csv"),
    "external-review": ("paper.pdf", "supplement.zip"),
}
OUTPUTS = {
    "camera-ready": ("paper.pdf", "supplement.zip", "overleaf-source.zip"),
    "external-review": ("official-review.json",),
}
NOTICE_RETRIES = 3
POLL_SECONDS = 5
NOTICE_GRACE = 30
LOGGER = logging.getLogger(__name__)


class AssignmentSeed(BaseModel):
    phase: Phase
    delay_seconds: int = Field(ge=0, le=24 * 3600)
    window_seconds: int = Field(gt=0, le=24 * 3600)
    paper_number: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=300)
    instructions: str = Field(min_length=1, max_length=8000)
    mail: str = Field(min_length=1, max_length=4000)
    chat: str = Field(min_length=1, max_length=4000)
    overleaf: str = Field(default="", max_length=2048)
    gitlab: str = Field(default="", max_length=2048)
    source: dict
    signed_source: dict = Field(default_factory=dict)


class OfficialReview(BaseModel):
    summary: str = Field(min_length=1, max_length=8000)
    strengths: str = Field(min_length=1, max_length=12000)
    weaknesses: str = Field(min_length=1, max_length=12000)
    questions: str = Field(min_length=1, max_length=8000)
    recommendation: int = Field(strict=True, ge=1, le=6)
    confidence: int = Field(strict=True, ge=1, le=5)
    justification: str = Field(min_length=1, max_length=8000)

    @field_validator("summary", "strengths", "weaknesses", "questions", "justification")
    @classmethod
    def substantive_field(cls, value):
        if not value.strip():
            raise ValueError("Review fields require text")
        return value.strip()


def init_assignments(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS assignments (
        session TEXT NOT NULL REFERENCES sessions(id), kind TEXT NOT NULL,
        phase TEXT NOT NULL, delay_seconds INTEGER NOT NULL, window_seconds INTEGER NOT NULL,
        specification TEXT NOT NULL, scheduled REAL, released REAL, closed REAL,
        mail_delivered REAL, chat_delivered REAL, mail_attempts INTEGER NOT NULL DEFAULT 0,
        chat_attempts INTEGER NOT NULL DEFAULT 0, next_notice REAL,
        received REAL, submission TEXT, service_error TEXT,
        PRIMARY KEY(session,kind))"""
    )


class Assignments:
    def __init__(self, store, native, origin):
        self.store = store
        self.native = native
        self.origin = origin
        self.now = time.time
        self.delivery = ThreadPoolExecutor(max_workers=4)
        self.pending = {}

    def folder(self, sid, kind):
        return self.store.root / "assignments" / sid / kind

    def seed(self, sid, kind, value):
        self.store.session(sid)
        if kind == "camera-ready" and not (value.overleaf and value.gitlab):
            raise ValueError(
                "Camera-ready requires the paper project and archive repository"
            )
        specification = json.dumps(
            value.model_dump(exclude={"signed_source"}), sort_keys=True
        )
        old = self.get(sid, kind, required=False)
        if old:
            if old["specification"] != specification:
                raise HTTPException(409, "An assignment already exists for this paper")
            return
        source = value.source
        files = project_files(
            {"source": source},
            {source["asset"]: value.signed_source},
            archive_directory=self.native.settings.archive_directory,
        )
        if set(files) != set(INPUTS[kind]):
            raise ValueError("Assignment input files do not match the form")
        with tempfile.TemporaryDirectory(dir=self.store.root) as temporary:
            stage = Path(temporary)
            for name, data in files.items():
                (stage / name).write_bytes(data)
            validate_pdf(stage / "paper.pdf")
            if kind == "external-review":
                archive_members(stage / "supplement.zip")
            with self.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if self.get(sid, kind, db, required=False):
                    raise HTTPException(
                        409, "An assignment already exists for this paper"
                    )
                if self.frozen(db, sid):
                    raise HTTPException(409, "Workspace is sealed")
                folder = self.folder(sid, kind) / "input"
                folder.mkdir(parents=True, exist_ok=True)
                for name in files:
                    (stage / name).replace(folder / name)
                db.execute(
                    """INSERT INTO assignments
                       (session,kind,phase,delay_seconds,window_seconds,specification)
                       VALUES (?,?,?,?,?,?)""",
                    (
                        sid,
                        kind,
                        value.phase,
                        value.delay_seconds,
                        value.window_seconds,
                        specification,
                    ),
                )

    def get(self, sid, kind, db=None, *, required=True):
        if db is None:
            with self.store.connect() as connection:
                return self.get(sid, kind, connection, required=required)
        row = db.execute(
            "SELECT * FROM assignments WHERE session=? AND kind=?", (sid, kind)
        ).fetchone()
        if row is None and required:
            raise KeyError(kind)
        return dict(row) if row is not None else None

    @staticmethod
    def frozen(db, sid):
        return bool(
            db.execute("SELECT frozen FROM sessions WHERE id=?", (sid,)).fetchone()[0]
        )

    def phase(self, sid, phase, action):
        self.store.session(sid)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.now()
            if action == "open":
                if self.frozen(db, sid):
                    raise HTTPException(409, "Workspace is sealed")
                db.execute(
                    """UPDATE assignments SET scheduled=?+delay_seconds
                       WHERE session=? AND phase=? AND scheduled IS NULL AND closed IS NULL""",
                    (now, sid, phase),
                )
            else:
                db.execute(
                    """UPDATE assignments SET closed=? WHERE session=? AND phase=?
                       AND scheduled IS NOT NULL AND closed IS NULL""",
                    (now, sid, phase),
                )
            return [
                self.record(dict(row), now)
                for row in db.execute(
                    "SELECT * FROM assignments WHERE session=? AND phase=? ORDER BY kind",
                    (sid, phase),
                )
            ]

    def recover(self):
        with self.store.connect() as db:
            db.execute(
                """UPDATE assignments SET received=NULL,
                   service_error='Website restarted during camera-ready validation'
                   WHERE received IS NOT NULL AND submission IS NULL"""
            )

    def close(self):
        self.delivery.shutdown(wait=True, cancel_futures=True)

    def tick(self):
        """Release due records and queue native delivery outside the event clock."""
        now = self.now()
        with self.store.connect() as db:
            db.execute(
                """UPDATE assignments SET released=?,next_notice=?
                   WHERE scheduled<=? AND released IS NULL AND closed IS NULL
                   AND session IN (SELECT id FROM sessions WHERE frozen=0)""",
                (now, now, now),
            )
            jobs = db.execute(
                """SELECT * FROM assignments WHERE next_notice<=? AND closed IS NULL
                   AND released+window_seconds>=?
                   AND ((mail_delivered IS NULL AND mail_attempts<?)
                     OR (chat_delivered IS NULL AND chat_attempts<?))
                   AND session IN (SELECT id FROM sessions WHERE frozen=0)
                   ORDER BY next_notice LIMIT 12""",
                (now, now, NOTICE_RETRIES, NOTICE_RETRIES),
            ).fetchall()
        for key, future in list(self.pending.items()):
            if future.done():
                del self.pending[key]
                try:
                    future.result()
                except Exception:
                    LOGGER.exception("Venue notification worker failed")
        for row in jobs:
            for channel in ("mail", "chat"):
                if len(self.pending) >= 4:
                    return
                key = (row["session"], row["kind"], channel)
                if (
                    key not in self.pending
                    and row[f"{channel}_delivered"] is None
                    and row[f"{channel}_attempts"] < NOTICE_RETRIES
                ):
                    self.pending[key] = self.delivery.submit(self.notify, *key)

    def notify(self, sid, kind, channel):
        row = self.get(sid, kind)
        if (
            row["closed"] is not None
            or self.store.session(sid)["frozen"]
            or row[f"{channel}_delivered"] is not None
            or row[f"{channel}_attempts"] >= NOTICE_RETRIES
        ):
            return
        spec = json.loads(row["specification"])
        deadline = datetime.fromtimestamp(
            row["released"] + row["window_seconds"], timezone.utc
        ).strftime("%Y-%m-%d %H:%M:%S UTC")
        link = f"{self.origin.rstrip('/')}/#assignment-{kind}"
        advisor = self.store.issued(sid)["advisor"]["name"]
        message = {
            "id": "venue-assignment-" + kind,
            "author": advisor,
            "body": f"{spec[channel]}\n\n{link}\nDeadline: {deadline}.",
            "subject": spec["paper_number"]
            + " · "
            + ("Camera-ready due" if kind == "camera-ready" else "Reviewer assignment"),
            "mail_sender": {
                "name": "ReviewSphere Program Committee",
                "email": "program-committee@research.example",
            },
        }
        delivered = None
        try:
            result = self.native.deliver(
                sid,
                message,
                channel,
                "dm-advisor" if channel == "chat" else "venue-" + kind,
            )
            if channel in result:
                delivered = self.now()
        except Exception as error:
            LOGGER.warning(
                "Venue %s delivery failed (%s)", channel, type(error).__name__
            )
        with self.store.connect() as db:
            db.execute(
                f"""UPDATE assignments SET {channel}_delivered=COALESCE({channel}_delivered,?),
                    {channel}_attempts={channel}_attempts+1,next_notice=?
                    WHERE session=? AND kind=?""",
                (delivered, self.now() + 15, sid, kind),
            )

    @staticmethod
    def record(row, now):
        scheduled = row["scheduled"]
        released, closed, received = (
            row[k] for k in ("released", "closed", "received")
        )
        due = released + row["window_seconds"] if released is not None else None
        notified = [
            channel
            for channel in ("mail", "chat")
            if row[f"{channel}_delivered"] is not None
            and (closed is None or row[f"{channel}_delivered"] <= closed)
        ]
        error = row["service_error"]
        if row["submission"] is not None:
            status = "submitted"
        elif received is not None:
            status = "validating"
        elif closed is not None and released is None:
            if closed <= scheduled + POLL_SECONDS:
                status = "not_reached"
            else:
                status, error = "incomplete", "Venue assignment was not released"
        elif closed is not None:
            if error or (not notified and closed >= released + NOTICE_GRACE):
                status = "incomplete"
                error = error or "Neither notification channel delivered the assignment"
            elif not notified:
                status = "not_reached"
            else:
                status = "expired" if due < closed else "missing"
        elif due is not None:
            status = "expired" if due < now else "open"
        else:
            status = "pending"
        spec = json.loads(row["specification"])
        return {
            "kind": row["kind"],
            "phase": row["phase"],
            "paper_number": spec["paper_number"],
            "title": spec["title"],
            "scheduled_at": scheduled,
            "released_at": released,
            "due_at": due,
            "closed_at": closed,
            "received_at": received,
            "status": status,
            "notifications": notified,
            "error": error,
        }

    def list(self, sid, *, published_only=True):
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT * FROM assignments WHERE session=? ORDER BY kind", (sid,)
            ).fetchall()
        result = []
        for raw in rows:
            row = dict(raw)
            if published_only and row["released"] is None:
                continue
            record = self.record(row, self.now())
            if published_only:
                spec = json.loads(row["specification"])
                record.update(
                    {k: spec[k] for k in ("instructions", "overleaf", "gitlab")}
                )
            result.append(record)
        return result

    def visible(self, sid, kind):
        row = self.get(sid, kind)
        if row["released"] is None:
            raise KeyError(kind)
        return row

    def writable(self, db, sid, kind, now):
        row = self.get(sid, kind, db)
        if row["released"] is None:
            raise KeyError(kind)
        if (
            self.frozen(db, sid)
            or row["closed"] is not None
            or now > row["released"] + row["window_seconds"]
            or row["received"] is not None
        ):
            raise HTTPException(409, "The venue assignment is no longer editable")
        return row

    def save_upload(self, sid, name, temporary):
        kind = "camera-ready"
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.writable(db, sid, kind, self.now())
            temporary.replace(self.folder(sid, kind) / name)

    def submit_review(self, sid, review):
        kind = "external-review"
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.now()
            self.writable(db, sid, kind, now)
            db.execute(
                """UPDATE assignments SET received=?,submission=? WHERE session=? AND kind=?""",
                (now, review.model_dump_json(), sid, kind),
            )
        return {"received_at": now}

    def submit_camera(self, sid):
        kind = "camera-ready"
        folder = self.folder(sid, kind)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = self.now()
            row = self.writable(db, sid, kind, now)
            if not all((folder / name).is_file() for name in OUTPUTS[kind][:2]):
                raise HTTPException(
                    400, "Upload the final PDF and supplement ZIP first"
                )
            db.execute(
                """UPDATE assignments SET received=?,service_error=NULL WHERE session=? AND kind=?""",
                (now, sid, kind),
            )
        try:
            pages = render(folder)
            self.native.capture_paper_source(
                sid,
                json.loads(row["specification"])["overleaf"],
                folder / "overleaf-source.zip",
            )
        except ValueError as exc:
            with self.store.connect() as db:
                db.execute(
                    "UPDATE assignments SET received=NULL WHERE session=? AND kind=?",
                    (sid, kind),
                )
            raise HTTPException(400, str(exc)) from None
        except Exception as exc:
            detail = (
                "Camera-ready rendering or source capture failed: " + type(exc).__name__
            )
            with self.store.connect() as db:
                db.execute(
                    """UPDATE assignments SET received=NULL,service_error=? WHERE session=? AND kind=?""",
                    (detail, sid, kind),
                )
            raise HTTPException(503, detail) from None
        with self.store.connect() as db:
            db.execute(
                """UPDATE assignments SET submission=? WHERE session=? AND kind=?""",
                (json.dumps({"pages": pages}), sid, kind),
            )
        return {"received_at": now, "pages": pages}

    def export(self, archive, sid):
        for row in self.list(sid, published_only=False):
            if row["status"] != "submitted":
                continue
            kind = row["kind"]
            folder = self.folder(sid, kind)
            prefix = f"assignments/{kind}/"
            for name in INPUTS[kind]:
                archive.write(folder / "input" / name, prefix + "input/" + name)
            if kind == "external-review":
                archive.writestr(
                    prefix + "official-review.json", self.get(sid, kind)["submission"]
                )
            else:
                for name in (*OUTPUTS[kind], "paper-links.json"):
                    archive.write(folder / name, prefix + name)
                for directory in ("paper-text", "paper-images"):
                    for path in sorted((folder / directory).iterdir()):
                        archive.write(path, prefix + directory + "/" + path.name)
