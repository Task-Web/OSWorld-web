"""Persistent sessions, accounts, publication versions and review records."""

from contextlib import contextmanager
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import time

from .assignments import init_assignments

from .config import ACCOUNTS, ACCOUNT_TITLES, ROLES


class SubmissionInProgress(RuntimeError):
    """A native submission capture must finish before final freezing."""


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions (
                  id TEXT PRIMARY KEY, title TEXT NOT NULL, created REAL NOT NULL,
                  frozen INTEGER NOT NULL DEFAULT 0, context TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS accounts (
                  id TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id),
                  username TEXT UNIQUE NOT NULL, password TEXT NOT NULL,
                  role TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS logins (
                  token TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES accounts(id));
                CREATE TABLE IF NOT EXISTS issued_accounts (
                  session TEXT NOT NULL REFERENCES sessions(id), role TEXT NOT NULL,
                  credentials TEXT NOT NULL, PRIMARY KEY(session,role));
                CREATE TABLE IF NOT EXISTS versions (
                  session TEXT NOT NULL REFERENCES sessions(id), number INTEGER NOT NULL,
                  title TEXT NOT NULL, abstract TEXT NOT NULL, repository TEXT NOT NULL,
                  commit_id TEXT NOT NULL, overleaf TEXT NOT NULL, state TEXT NOT NULL,
                  created REAL NOT NULL, submitted REAL, response TEXT NOT NULL DEFAULT '{}',
                  PRIMARY KEY(session, number));
                CREATE TABLE IF NOT EXISTS reviews (
                  session TEXT NOT NULL, version INTEGER NOT NULL, reviewer TEXT NOT NULL,
                  state TEXT NOT NULL, card TEXT, error TEXT, attempts INTEGER NOT NULL DEFAULT 0,
                  PRIMARY KEY(session, version, reviewer),
                  FOREIGN KEY(session,version) REFERENCES versions(session,number));
                CREATE TABLE IF NOT EXISTS messages (
                  id INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id),
                  author TEXT NOT NULL, body TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS events (
                  id INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id),
                  kind TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS final_archives (
                  session TEXT PRIMARY KEY REFERENCES sessions(id), created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS submission_errors (
                  session TEXT NOT NULL, version INTEGER NOT NULL, error TEXT NOT NULL,
                  PRIMARY KEY(session,version));
                CREATE TABLE IF NOT EXISTS business_events (
                  session TEXT NOT NULL REFERENCES sessions(id), trigger TEXT NOT NULL,
                  messages TEXT NOT NULL, fired INTEGER NOT NULL DEFAULT 0,
                  PRIMARY KEY(session,trigger));
                CREATE TABLE IF NOT EXISTS member_messages (
                  session TEXT NOT NULL REFERENCES sessions(id), key TEXT NOT NULL,
                  message INTEGER NOT NULL REFERENCES messages(id),
                  PRIMARY KEY(session,key));
                CREATE TABLE IF NOT EXISTS native_offsets (
                  session TEXT NOT NULL REFERENCES sessions(id), source TEXT NOT NULL,
                  seq INTEGER NOT NULL, PRIMARY KEY(session,source));
                CREATE TABLE IF NOT EXISTS native_inbox (
                  id TEXT PRIMARY KEY, recipient TEXT NOT NULL, subject TEXT NOT NULL,
                  body TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending');
            """)
            init_assignments(db)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.root / "reviewsphere.sqlite", timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, title, context, events=()):
        sid = secrets.token_hex(12)
        credentials = {}
        with self.connect() as db:
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?,0,?)",
                (sid, title, time.time(), json.dumps(context)),
            )
            for role, (name, email) in ACCOUNTS.items():
                password = secrets.token_urlsafe(18)
                username = sid + "." + role
                local, domain = email.rsplit("@", 1)
                email = local + "+" + sid[:12] + "@" + domain
                salt = secrets.token_hex(16)
                digest = hashlib.pbkdf2_hmac(
                    "sha256", password.encode(), salt.encode(), 120000
                ).hex()
                db.execute(
                    "INSERT INTO accounts VALUES(?,?,?,?,?,?,?)",
                    (
                        secrets.token_hex(12),
                        sid,
                        username,
                        salt + ":" + digest,
                        role,
                        name,
                        email,
                    ),
                )
                credentials[role] = {
                    "username": username,
                    "password": password,
                    "name": name,
                    "email": email,
                }
                db.execute(
                    "INSERT INTO issued_accounts VALUES(?,?,?)",
                    (sid, role, json.dumps(credentials[role])),
                )
            for event in events:
                db.execute(
                    "INSERT INTO business_events VALUES(?,?,?,0)",
                    (sid, event["trigger"], json.dumps(event["messages"])),
                )
        return {"id": sid, "accounts": credentials}

    def issued(self, sid):
        with self.connect() as db:
            return {
                r["role"]: json.loads(r["credentials"])
                for r in db.execute(
                    "SELECT role,credentials FROM issued_accounts WHERE session=?",
                    (sid,),
                )
            }

    def authors(self, sid):
        people = self.issued(sid)
        order = [
            "author",
            "collaborator",
            "collaborator_2",
            "collaborator_3",
            "advisor",
        ]
        return [
            {
                "role": role,
                "position": ACCOUNT_TITLES[role],
                "name": people[role]["name"],
                "email": people[role]["email"],
            }
            for role in order
            if role in people
        ]

    def fire(self, sid, trigger):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT messages FROM business_events WHERE session=? AND trigger=? AND fired=0 AND EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0)",
                (sid, trigger, sid),
            ).fetchone()
            if not row:
                return []
            messages = json.loads(row["messages"])
            db.execute(
                "UPDATE business_events SET fired=1 WHERE session=? AND trigger=?",
                (sid, trigger),
            )
            for message in messages:
                if message.get("role"):
                    message["author"] = self.issued(sid)[message["role"]]["name"]
                cursor = db.execute(
                    "INSERT INTO messages(session,author,body,created) VALUES(?,?,?,?)",
                    (sid, message["author"], message["body"], time.time()),
                )
                message["id"] = cursor.lastrowid
        self.event(sid, "business_event", {"trigger": trigger})
        return messages

    def member_message(self, sid, key, author, body):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT frozen FROM sessions WHERE id=?", (sid,)).fetchone()[
                0
            ]:
                raise ValueError("Session is sealed")
            old = db.execute(
                "SELECT m.* FROM member_messages k JOIN messages m ON k.message=m.id WHERE k.session=? AND k.key=?",
                (sid, key),
            ).fetchone()
            if old:
                if old["author"] != author or old["body"] != body:
                    raise ValueError("Message key is already in use")
                return dict(old)
            cursor = db.execute(
                "INSERT INTO messages(session,author,body,created) VALUES(?,?,?,?)",
                (sid, author, body, time.time()),
            )
            db.execute(
                "INSERT INTO member_messages VALUES(?,?,?)",
                (sid, key, cursor.lastrowid),
            )
            return {"id": cursor.lastrowid, "author": author, "body": body}

    def login(self, username, password):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM accounts WHERE username=?", (username,)
            ).fetchone()
            if row is None:
                return None
            salt, expected = row["password"].split(":")
            actual = hashlib.pbkdf2_hmac(
                "sha256", password.encode(), salt.encode(), 120000
            ).hex()
            if not hmac.compare_digest(actual, expected):
                return None
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO logins VALUES(?,?)",
                (hashlib.sha256(token.encode()).hexdigest(), row["id"]),
            )
        return token

    def identity(self, token):
        with self.connect() as db:
            row = db.execute(
                "SELECT a.id,a.session,a.role,a.name,a.email FROM accounts a JOIN logins l ON l.account=a.id WHERE l.token=?",
                (hashlib.sha256(token.encode()).hexdigest(),),
            ).fetchone()
            return dict(row) if row else None

    def session(self, sid):
        with self.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            if row is None:
                raise KeyError("Session does not exist")
            value = dict(row)
            value["context"] = json.loads(value["context"])
            return value

    def version(self, sid, number):
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM versions WHERE session=? AND number=?", (sid, number)
            ).fetchone()
            if row is None:
                raise KeyError("Publication version does not exist")
            result = dict(row)
            result["response"] = json.loads(result["response"])
            result["authors"] = self.authors(sid)
            result["corresponding_author"] = self.issued(sid)["author"]["email"]
            return result

    def folder(self, sid, number):
        self.version(sid, number)
        path = self.root / "publications" / sid / str(number)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def draft(self, sid, metadata):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.session(sid)["frozen"]:
                raise ValueError("Session is sealed")
            rows = db.execute(
                "SELECT number,state FROM versions WHERE session=? ORDER BY number",
                (sid,),
            ).fetchall()
            if rows and rows[-1]["state"] not in {"reviewed", "review_partial"}:
                raise ValueError(
                    "Wait for the previous review round before creating a revision"
                )
            number = len(rows) + 1
            if number > 2:
                raise ValueError(
                    "This venue allows one submission and one rebuttal revision"
                )
            db.execute(
                "INSERT INTO versions VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    sid,
                    number,
                    metadata["title"],
                    metadata["abstract"],
                    metadata["repository"],
                    metadata["commit_id"],
                    metadata["overleaf"],
                    "draft",
                    time.time(),
                    None,
                    json.dumps(metadata.get("response", {})),
                ),
            )
        return self.version(sid, number)

    def event(self, sid, kind, payload):
        with self.connect() as db:
            db.execute(
                "INSERT INTO events(session,kind,payload,created) SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0)",
                (sid, kind, json.dumps(payload), time.time(), sid),
            )

    def native_offset(self, sid, source):
        with self.connect() as db:
            row = db.execute(
                "SELECT seq FROM native_offsets WHERE session=? AND source=?",
                (sid, source),
            ).fetchone()
        return row[0] if row else 0

    def record_native_message(self, sid, source, seq, message_id, message):
        payload = {"source": source, "message_id": message_id, "message": message}
        with self.connect() as db:
            db.execute(
                "INSERT INTO events(session,kind,payload,created) "
                "SELECT ?, 'native_author_message', ?, ? WHERE NOT EXISTS ("
                "SELECT 1 FROM events WHERE session=? AND kind='native_author_message' "
                "AND json_extract(payload, '$.source')=? "
                "AND json_extract(payload, '$.message_id')=?)",
                (sid, json.dumps(payload), time.time(), sid, source, message_id),
            )
            db.execute(
                "INSERT INTO native_offsets VALUES(?,?,?) "
                "ON CONFLICT(session,source) DO UPDATE SET seq=excluded.seq",
                (sid, source, seq),
            )

    def submit(self, sid, number):
        with self.connect() as db:
            changed = db.execute(
                "UPDATE versions SET state='submitted',submitted=? WHERE session=? AND number=? AND state='validating' AND NOT EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=1)",
                (time.time(), sid, number, sid),
            ).rowcount
            if changed != 1:
                raise ValueError("Only an unsealed draft can be submitted")
            db.executemany(
                "INSERT INTO reviews VALUES(?,?,?,?,NULL,NULL,0)",
                [(sid, number, role, "held") for role in ROLES],
            )
            db.execute(
                "DELETE FROM submission_errors WHERE session=? AND version=?",
                (sid, number),
            )
        self.event(sid, "submitted", {"version": number})

    def save_companion_review(
        self, db, sid, number, role, state, *, card=None, error=None
    ):
        return (
            db.execute(
                "UPDATE reviews SET state=?,card=?,error=?,attempts=1 "
                "WHERE session=? AND version=? AND reviewer=? AND state='held' "
                "AND EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0) "
                "AND EXISTS(SELECT 1 FROM versions WHERE session=? AND number=? AND state='submitted')",
                (
                    state,
                    json.dumps(card) if card else None,
                    error,
                    sid,
                    number,
                    role,
                    sid,
                    sid,
                    number,
                ),
            ).rowcount
            == 1
        )

    def close_reviews(self, sid, number):
        if not self.version(sid, number)["submitted"]:
            raise ValueError("Only a submitted version can close review")
        with self.connect() as db:
            db.execute(
                "UPDATE reviews SET state='unavailable',error='Review service deadline reached' WHERE session=? AND version=? AND state IN ('held','pending','running')",
                (sid, number),
            )
        self.finish(sid, number)

    def progress(self, sid):
        session = self.session(sid)
        with self.connect() as db:
            versions = [
                dict(row)
                for row in db.execute(
                    "SELECT number,state,submitted FROM versions WHERE session=? ORDER BY number",
                    (sid,),
                )
            ]
            archived = (
                db.execute(
                    "SELECT 1 FROM final_archives WHERE session=?", (sid,)
                ).fetchone()
                is not None
            )
        for version in versions:
            version["reviews"] = [
                {"reviewer": r["reviewer"], "state": r["state"]}
                for r in self.reviews(sid, version["number"])
            ]
        return {
            "versions": versions,
            "final_archive": archived,
            "frozen": bool(session["frozen"]),
        }

    def reviews(self, sid, number):
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM reviews WHERE session=? AND version=? ORDER BY reviewer",
                (sid, number),
            ).fetchall()
            return [
                {**dict(row), "card": json.loads(row["card"]) if row["card"] else None}
                for row in rows
            ]

    def finish(self, sid, number):
        complete = all(r["state"] == "completed" for r in self.reviews(sid, number))
        with self.connect() as db:
            changed = db.execute(
                "UPDATE versions SET state=? WHERE session=? AND number=? AND state NOT IN ('reviewed','review_partial') AND EXISTS(SELECT 1 FROM sessions WHERE id=? AND frozen=0)",
                ("reviewed" if complete else "review_partial", sid, number, sid),
            ).rowcount
        if changed:
            self.event(
                sid, "reviews_released", {"version": number, "complete": complete}
            )

    def retry_reviews(self, sid, number):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.session(sid)["frozen"]:
                raise ValueError("Workspace is sealed")
            if db.execute(
                "SELECT 1 FROM versions WHERE session=? AND number>?", (sid, number)
            ).fetchone():
                raise ValueError(
                    "A subsequent revision has begun; prior concerns are fixed"
                )
            rows = db.execute(
                "SELECT reviewer,state FROM reviews WHERE session=? AND version=?",
                (sid, number),
            ).fetchall()
            if not rows:
                raise ValueError("Review round does not exist")
            if any(r["state"] in {"held", "pending", "running"} for r in rows):
                raise ValueError("Review round is already running")
            roles = [r["reviewer"] for r in rows if r["state"] == "unavailable"]
            if roles:
                db.execute(
                    "UPDATE versions SET state='submitted' WHERE session=? AND number=?",
                    (sid, number),
                )
            for role in roles:
                db.execute(
                    "UPDATE reviews SET state='held', error=NULL WHERE session=? AND version=? AND reviewer=?",
                    (sid, number, role),
                )
        return roles

    def recover_jobs(self):
        # An interrupted external request is not replayed on startup. Available
        # reviews survive, and an operator may explicitly retry missing reviews.
        with self.connect() as db:
            interrupted = db.execute(
                "SELECT session,number FROM versions WHERE state='validating'"
            ).fetchall()
            for item in interrupted:
                db.execute(
                    "INSERT INTO submission_errors VALUES(?,?,?) ON CONFLICT(session,version) DO UPDATE SET error=excluded.error",
                    (
                        item["session"],
                        item["number"],
                        "Web service restarted before submission validation completed; retry the saved draft",
                    ),
                )
            db.execute("UPDATE versions SET state='draft' WHERE state='validating'")
            rows = db.execute(
                "SELECT DISTINCT session,version FROM reviews WHERE state IN ('running','pending')"
            ).fetchall()
            db.execute(
                "UPDATE reviews SET state='unavailable',error='Web service restarted before review completed' WHERE state IN ('running','pending')"
            )
        for row in rows:
            self.finish(row["session"], row["version"])
        return [(row["session"], row["version"]) for row in rows]

    def seal(self, sid):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                db.execute(
                    "SELECT 1 FROM versions WHERE session=? AND state='validating'",
                    (sid,),
                ).fetchone()
                or db.execute(
                    "SELECT 1 FROM assignments WHERE session=? AND received IS NOT NULL AND submission IS NULL",
                    (sid,),
                ).fetchone()
            ):
                raise SubmissionInProgress("Submission validation is still in progress")
            db.execute("UPDATE sessions SET frozen=1 WHERE id=?", (sid,))
            db.execute(
                "UPDATE reviews SET state='unavailable',error='Review unfinished when the workspace was sealed' WHERE session=? AND state IN ('held','pending','running')",
                (sid,),
            )
            db.execute(
                "UPDATE versions SET state=CASE WHEN EXISTS(SELECT 1 FROM reviews WHERE session=versions.session AND version=versions.number AND state!='completed') THEN 'review_partial' ELSE 'reviewed' END WHERE session=? AND state='submitted'",
                (sid,),
            )
            db.execute(
                "UPDATE versions SET state='draft' WHERE session=? AND state='validating'",
                (sid,),
            )
        return self.export(sid)

    def export(self, sid, *, include_context=False):
        session = self.session(sid)
        if not include_context:
            session = {**session, "context": {}}
        with self.connect() as db:
            numbers = [
                r[0]
                for r in db.execute(
                    "SELECT number FROM versions WHERE session=? ORDER BY number",
                    (sid,),
                )
            ]
            messages = [
                dict(r)
                for r in db.execute(
                    "SELECT author,body,created FROM messages WHERE session=? ORDER BY id",
                    (sid,),
                )
            ]
            events = [
                {**dict(r), "payload": json.loads(r["payload"])}
                for r in db.execute(
                    "SELECT kind,payload,created FROM events WHERE session=? ORDER BY id",
                    (sid,),
                )
            ]
            archived = db.execute(
                "SELECT created FROM final_archives WHERE session=?", (sid,)
            ).fetchone()
            errors = [
                r[0]
                for r in db.execute(
                    "SELECT error FROM submission_errors WHERE session=?", (sid,)
                )
            ]
        native = {}
        for number in numbers:
            if not self.version(sid, number).get("submitted"):
                continue
            path = self.root / "publications" / sid / str(number) / "native/state.json"
            if path.is_file():
                native[str(number)] = json.loads(path.read_text())
        return {
            "session": session,
            "authors": self.authors(sid),
            "versions": [
                {**self.version(sid, n), "reviews": self.reviews(sid, n)}
                for n in numbers
            ],
            "messages": messages,
            "events": events,
            "final_archive": dict(archived) if archived else None,
            "final_materials": (
                self.root / "publications" / sid / "final/materials.zip"
            ).is_file(),
            "native": {
                "versions": native,
                "code_commit": bool(
                    native and all(v["gitlab"].get("commit") for v in native.values())
                ),
                "paper_project": bool(
                    native
                    and all(v["overleaf"].get("source_files") for v in native.values())
                ),
            },
            "service_errors": errors,
        }
