"""Store immutable sessions, draft revisions, and published table bytes."""

from contextlib import closing, contextmanager
import json
import sqlite3


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS revisions (
    session TEXT NOT NULL REFERENCES sessions(id),
    number INTEGER NOT NULL,
    plan TEXT NOT NULL,
    released_table TEXT,
    PRIMARY KEY (session, number)
);
"""


class Missing(LookupError):
    pass


class Conflict(ValueError):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, database):
        self.database = database
        with self.connection() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.database, timeout=10)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                yield db

    def add_session(self, session):
        with self.connection() as db:
            cursor = db.execute("INSERT OR IGNORE INTO sessions VALUES (?, ?)",
                                (session["id"], encode(session)))
            if cursor.rowcount == 0:
                raise Conflict("measurement ID already exists")

    def sessions(self):
        with self.connection() as db:
            return [row[0] for row in db.execute("SELECT id FROM sessions ORDER BY id")]

    def session(self, sid):
        with self.connection() as db:
            row = db.execute("SELECT body FROM sessions WHERE id = ?", (sid,)).fetchone()
        if row is None:
            raise Missing("measurement does not exist")
        return json.loads(row[0])

    def add_revision(self, sid, plan):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM revisions WHERE session = ?",
                             (sid,)).fetchone()
            number, = row
            db.execute("INSERT INTO revisions (session, number, plan) VALUES (?, ?, ?)",
                       (sid, number, encode(plan)))
        return number

    def revisions(self, sid):
        with self.connection() as db:
            rows = db.execute(
                "SELECT number, released_table IS NOT NULL FROM revisions WHERE session = ? ORDER BY number",
                (sid,),
            ).fetchall()
        return [{"revision": number, "released": bool(released)} for number, released in rows]

    def revision(self, sid, number):
        with self.connection() as db:
            row = db.execute("SELECT plan, released_table FROM revisions WHERE session = ? AND number = ?",
                             (sid, number)).fetchone()
        if row is None:
            raise Missing("calibration revision does not exist")
        plan, table = row
        return json.loads(plan), table

    def release(self, sid, number, table):
        with self.connection() as db:
            db.execute(
                "UPDATE revisions SET released_table = ? WHERE session = ? AND number = ? AND released_table IS NULL",
                (encode(table), sid, number),
            )
