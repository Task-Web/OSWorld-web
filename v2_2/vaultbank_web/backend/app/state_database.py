"""Optional durable storage for a single application worker."""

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

    def write(self, user_id, state):
        with self.connect() as db:
            db.execute(
                "INSERT INTO states VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                (user_id, state.model_dump_json()),
            )

    def delete(self, user_id):
        with self.connect() as db:
            db.execute("DELETE FROM states WHERE id=?", (user_id,))
