"""Optional durable storage for a single application worker."""

import json
import sqlite3
from pathlib import Path


class StateDatabase:
    def __init__(self, directory):
        self.path = Path(directory) / "states.sqlite"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS states (id TEXT PRIMARY KEY, body TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=30)

    def read_all(self):
        with self.connect() as db:
            return db.execute("SELECT id, body FROM states").fetchall()

    def enable_history(self):
        with self.connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS message_history "
                "(identity TEXT NOT NULL, at REAL NOT NULL, data TEXT NOT NULL)"
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS history_time ON message_history(identity, at)"
            )

    def history(self, identity, at=None):
        query = "SELECT data FROM message_history WHERE identity=?"
        args = [identity]
        if at is not None:
            query += " AND at<=?"
            args.append(at)
        with self.connect() as db:
            rows = [
                json.loads(r[0])
                for r in db.execute(query + " ORDER BY at, rowid", args)
            ]
        if at is None:
            return {"events": rows}
        visible = {}
        for row in rows:
            key = row["conversation"], row["message_id"]
            if row["action"] == "delete":
                visible.pop(key, None)
            else:
                visible[key] = row
        return {"messages": list(visible.values())}

    def write(self, user_id, state, events=(), reset_history=False):
        with self.connect() as db:
            db.execute(
                "INSERT INTO states VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                (user_id, state.model_dump_json()),
            )
            if reset_history:
                db.execute("DELETE FROM message_history WHERE identity=?", (user_id,))
            for event in events:
                db.execute(
                    "INSERT INTO message_history VALUES (?, ?, ?)",
                    (user_id, event["at"], json.dumps(event)),
                )

    def delete(self, user_id, history=False):
        with self.connect() as db:
            db.execute("DELETE FROM states WHERE id=?", (user_id,))
            if history:
                db.execute("DELETE FROM message_history WHERE identity=?", (user_id,))
