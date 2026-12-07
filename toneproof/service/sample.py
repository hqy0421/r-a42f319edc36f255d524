"""Install the existing synthetic examples as a complete desk exercise."""

from pathlib import Path

from toneproof.calibration import read_plan
from toneproof.exchange.portable import load_json
from toneproof.measurement import read_session
from toneproof.service.store import encode

SOURCE = Path(__file__).resolve().parents[2] / "examples"


def seed_data():
    def named(name):
        return load_json((SOURCE / (name + ".json")).read_bytes(), name)

    session = read_session(named("session"))
    drafts = [read_plan(named(name), session["outputs"], session["rate"], session["delay_budget"])
              for name in ("draft", "corrected")]
    return session, drafts


def install_examples(store):
    session, plans = seed_data()
    identity = session["id"]
    with store.connection() as database:
        database.execute("BEGIN IMMEDIATE")
        row = database.execute("SELECT body FROM sessions WHERE id=?", (identity,)).fetchone()
        if row is not None:
            if row[0] != encode(session):
                return {"id": identity, "created": False, "existing": True}
            return {"id": identity, "created": False, "existing": False}
        database.execute("INSERT INTO sessions (id, body) VALUES (?, ?)", (identity, encode(session)))
        database.executemany("INSERT INTO revisions (session, number, plan) VALUES (?, ?, ?)",
                             [(identity, number, encode(plan)) for number, plan in enumerate(plans, start=1)])
    return {"id": identity, "created": True, "existing": False}
