"""Draft a physical measurement route from known session identities."""

from dataclasses import dataclass
import math

from toneproof.measurement import Invalid, identifier, integer, items, keyed, number, record
from toneproof.service.listening import caption


@dataclass(frozen=True)
class Location:
    key: str
    section: str
    x: float
    y: float
    note: str


def locations(raw, known):
    found = []
    for row in items(raw, len(known), "seat layout"):
        record(row, "seat section x y note", "seat location")
        key = identifier(row["seat"])
        if key not in known:
            raise Invalid("unrecognized seat on the floor plan")
        found.append({
            "id": key, "section": caption(row["section"], "room section", 36),
            "x": number(row["x"], 0, 80, "distance from left wall"),
            "y": number(row["y"], 0, 100, "distance from rear wall"),
            "note": caption(row["note"], "seat access notes", 85, optional=True),
        })
    found = keyed(found, "id", "seat location")
    if set(found) != set(known):
        raise Invalid("a location is required for every seat")
    return [Location(row["id"], row["section"], row["x"], row["y"], row["note"]) for row in found.values()]


def label_outputs(raw, trusted):
    labels = []
    for row in items(raw, len(trusted), "physical output rows"):
        record(row, "id cable rack check", "physical output row")
        identity = identifier(row["id"])
        if identity not in trusted:
            raise Invalid("an output label references an unknown measured output")
        labels.append({"id": identity,
                       "cable": caption(row["cable"], "cable ID", 42),
                       "rack": caption(row["rack"], "rack position", 42),
                       "check": caption(row["check"], "wiring check", 95, optional=True)})
    labels = keyed(labels, "id", "output label")
    if set(labels) != set(trusted):
        raise Invalid("every measured output needs a physical label")
    if len({row["cable"].casefold() for row in labels.values()}) != len(labels):
        raise Invalid("each physical output needs a distinct cable label")
    return [labels[key] for key in trusted]


def survey_path(start, seating, strategy):
    remaining = list(seating)
    ordered = []
    last = start
    distance = 0.0
    last_section = None
    while remaining:
        def priority(item):
            span = math.hypot(last[0] - item.x, last[1] - item.y)
            discontinuity = strategy == "sections" and last_section is not None and last_section != item.section
            return discontinuity, span, item.section, item.key

        winner = min(remaining, key=priority)
        remaining.remove(winner)
        segment = math.hypot(last[0] - winner.x, last[1] - winner.y)
        distance += segment
        ordered.append({
            "seat": winner.key, "section": winner.section, "x": winner.x, "y": winner.y, "note": winner.note,
            "leg_m": round(segment, 3), "total_m": round(distance, 3),
        })
        last = (winner.x, winner.y)
        last_section = winner.section
    return ordered


def survey_defaults(session):
    seats = session["seats"]
    label = {}
    for index, entry in enumerate(seats):
        zone = index // 4
        label[entry["id"]] = {
            "seat": entry["id"], "section": "区 " + str(1 + zone),
            "x": 2.5 + (index % 4) * 3, "y": 4.0 + zone * 4, "note": "",
        }
    outputs = [
        {"id": output, "rack": "机架 " + str(index + 1), "cable": output.upper(), "check": ""}
        for index, output in enumerate(session["outputs"])
    ]
    return {"caption": session["id"] + " 现场走位", "seats": list(label.values()), "outputs": outputs,
            "start": [1.0, 1.0], "strategy": "sections", "seconds": 25}


def prepare_survey(session, raw):
    record(raw, "caption seats outputs start strategy seconds", "stage survey")
    title = caption(raw["caption"], "work order title", 72)
    seats = locations(raw["seats"], [row["id"] for row in session["seats"]])
    outputs = label_outputs(raw["outputs"], session["outputs"])
    if not isinstance(raw["start"], list) or len(raw["start"]) != 2:
        raise Invalid("start location needs x and y")
    x, y = raw["start"]
    start = [number(x, 0, 80, "start x"), number(y, 0, 100, "start y")]
    strategy = raw["strategy"]
    if strategy not in ("sections", "nearest"):
        raise Invalid("choose section or nearest-seat routing")
    seconds = integer(raw["seconds"], 5, 400, "preparation seconds per measured position")
    route = survey_path(start, seats, strategy)
    wave_time = sum(p["cycles"] / p["hz"] for p in session["probes"])
    cable_turns = len(outputs)
    for index, row in enumerate(route, start=1):
        row["position"] = index
        row["recordings"] = cable_turns
        row["before_ms"] = 1000 * (index - 1) * (seconds + wave_time * cable_turns)
    return {
        "title": title, "session": session["id"], "rate": session["rate"],
        "start": start, "strategy": strategy, "path": route, "outputs": outputs,
        "total": {
            "places": len(route), "meters": route[-1]["total_m"],
            "recordings": len(seats) * cable_turns,
            "protocol_ms": 1000 * len(route) * (wave_time * cable_turns + seconds),
        },
        "frequency_hz": [row["hz"] for row in session["probes"]],
    }
