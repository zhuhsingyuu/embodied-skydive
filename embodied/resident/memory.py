"""A bounded SQLite history. Failed or incomplete actions never become references."""

import json
import sqlite3
from pathlib import Path


class Memory:
    def __init__(self, folder: Path, keep=128):
        self.keep = keep
        self.db = sqlite3.connect(folder / "episodes.sqlite3")
        self.db.row_factory = sqlite3.Row
        with self.db as db:
            db.execute("""CREATE TABLE IF NOT EXISTS episodes(
                id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT DEFAULT CURRENT_TIMESTAMP,
                action TEXT, goal TEXT, tag TEXT, source INTEGER, status TEXT, details TEXT, jpeg BLOB)""")
            # A process may have exited after a command but before a verdict.
            db.execute(
                "UPDATE episodes SET status='interrupted' WHERE status='running'"
            )
            self.trim()

    def trim(self):
        self.db.execute(
            "DELETE FROM episodes WHERE id NOT IN (SELECT id FROM episodes ORDER BY id DESC LIMIT ?)",
            (self.keep,),
        )

    def begin(self, action, goal, tag, source):
        with self.db as db:
            key = db.execute(
                "INSERT INTO episodes(action,goal,tag,source,status) VALUES(?,?,?,?,'running')",
                (action, goal, tag, source),
            ).lastrowid
            self.trim()
        return key

    def finish(self, key, result, photo=None):
        ok = result["status"] == "verified"
        if ok and (not photo or len(photo) > 512000):
            raise ValueError("invalid evidence")
        with self.db as db:
            row = db.execute(
                "UPDATE episodes SET status=?,details=?,jpeg=? WHERE id=? AND status='running'",
                (result["status"], json.dumps(result), photo if ok else None, key),
            )
            if row.rowcount != 1:
                raise RuntimeError("unknown or closed episode")

    def recall(self, tag):
        row = self.db.execute(
            """SELECT id,goal,jpeg FROM episodes
             WHERE status='verified' AND jpeg IS NOT NULL AND (? IS NULL OR tag=?)
             ORDER BY id DESC LIMIT 1""",
            (tag, tag),
        ).fetchone()
        return dict(row) if row else None

    def history(self, limit=10):
        rows = self.db.execute(
            "SELECT id,created,action,goal,tag,source,status FROM episodes ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [dict(r) for r in rows]

    def forget(self, tag):
        with self.db as db:
            return db.execute("DELETE FROM episodes WHERE tag=?", (tag,)).rowcount

    def size(self):
        return self.db.execute("SELECT count(*) FROM episodes").fetchone()[0]

    def close(self):
        self.db.close()

    def candidates(self):
        return self.db.execute("""SELECT id,goal,created,source,details FROM episodes
        WHERE status='verified' AND jpeg IS NOT NULL ORDER BY id DESC LIMIT 128""").fetchall()

    def by_id(self, key):
        row = self.db.execute(
            """SELECT id,goal,jpeg FROM episodes
        WHERE status='verified' AND jpeg IS NOT NULL AND id=?""",
            (key,),
        ).fetchone()
        return dict(row) if row else None

    def forget_id(self, key):
        with self.db as db:
            return db.execute("DELETE FROM episodes WHERE id=?", (key,)).rowcount
