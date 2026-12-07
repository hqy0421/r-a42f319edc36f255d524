"""Operator listening log stored alongside immutable revision results."""

from datetime import datetime, timezone

from toneproof.measurement import Invalid, identifier, integer, record
from toneproof.service.store import Conflict, Missing, encode
import json

CLASSES = ("监听", "布线", "复核", "交付")
LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS listening_log (
    session TEXT NOT NULL,
    revision INTEGER NOT NULL,
    sequence INTEGER NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (session, revision, sequence),
    FOREIGN KEY (session, revision) REFERENCES revisions(session, number)
);
"""


def caption(value, label, maximum, optional=False):
    if not isinstance(value, str) or len(value) > maximum or any(ord(char) < 32 for char in value):
        raise Invalid(f"{label} must be a single line of at most {maximum} characters")
    result = value.strip()
    if not result and not optional:
        raise Invalid(f"{label} is required")
    return result


def note_for(raw, session):
    record(raw, "author seat hz kind text", "listening observation")
    seat = raw["seat"]
    if seat is not None and identifier(seat) not in [row["id"] for row in session["seats"]]:
        raise Invalid("observation references unknown seat")
    frequency = raw["hz"]
    if frequency is not None:
        integer(frequency, 20, session["rate"] // 2, "observation frequency")
        if not any(row["hz"] == frequency for row in session["probes"]):
            raise Invalid("observation references unknown probe")
    if raw["kind"] not in CLASSES:
        raise Invalid("invalid observation category")
    return {
        "author": caption(raw["author"], "observer", 45), "seat": seat, "hz": frequency,
        "kind": raw["kind"], "text": caption(raw["text"], "observation", 180),
    }


def stamped():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ListeningLog:
    def __init__(self, store):
        self.store = store
        with self.store.connection() as database:
            database.executescript(LOG_SCHEMA)

    def notes(self, sid, revision):
        with self.store.connection() as database:
            records = database.execute(
                "SELECT sequence,body FROM listening_log WHERE session=? AND revision=? ORDER BY sequence",
                (sid, revision),
            ).fetchall()
        return [{"id": number, **json.loads(body)} for number, body in records]

    def append(self, session, revision, raw):
        data = note_for(raw, session)
        sid = session["id"]
        with self.store.connection() as database:
            database.execute("BEGIN IMMEDIATE")
            row = database.execute(
                "SELECT MAX(sequence),COUNT(*) FROM listening_log WHERE session=? AND revision=?",
                (sid, revision),
            ).fetchone()
            if row[1] >= 80:
                raise Conflict("this revision already has 80 observations")
            sequence = (row[0] or 0) + 1
            data.update(created=stamped(), closed=None)
            database.execute("INSERT INTO listening_log VALUES (?,?,?,?)", (sid, revision, sequence, encode(data)))
        return {"id": sequence, **data}

    def close(self, session, revision, raw):
        record(raw, "id by", "close listening observation")
        identity = integer(raw["id"], 1, 2**31 - 1, "observation ID")
        reviewer = caption(raw["by"], "reviewer", 45)
        keys = (session["id"], revision, identity)
        with self.store.connection() as database:
            database.execute("BEGIN IMMEDIATE")
            found = database.execute(
                "SELECT body FROM listening_log WHERE session=? AND revision=? AND sequence=?", keys,
            ).fetchone()
            if found is None:
                raise Missing("observation does not exist in this revision")
            data = json.loads(found[0])
            if data["closed"] is None:
                data["closed"] = {"by": reviewer, "time": stamped()}
                database.execute(
                    "UPDATE listening_log SET body=? WHERE session=? AND revision=? AND sequence=?",
                    (encode(data), *keys),
                )
        return {"id": identity, **data}


def note_summary(rows):
    return {
        "total": len(rows), "open": sum(row["closed"] is None for row in rows),
        "categories": {kind: sum(row["kind"] == kind for row in rows) for kind in CLASSES},
    }
