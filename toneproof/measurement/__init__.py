"""Validate complete synthetic impulse-response measurements."""

import re


class Invalid(ValueError):
    """An input violates the domain contract."""


def record(value, fields, label):
    if not isinstance(value, dict) or set(value) != set(fields.split()):
        raise Invalid(f"{label} requires exactly these fields: {fields}")


def items(value, limit, label):
    if not isinstance(value, list) or not 1 <= len(value) <= limit:
        raise Invalid(f"{label} requires 1 to {limit} entries")
    return value


def integer(value, lo, hi, label):
    if type(value) is not int or not lo <= value <= hi:
        raise Invalid(f"{label} must be an integer in [{lo}, {hi}]")
    return value


def number(value, lo, hi, label):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise Invalid(f"{label} must be a finite number in [{lo}, {hi}]")
    return float(value)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", value):
        raise Invalid("IDs require 1–32 lowercase letters, digits or hyphens, starting with a letter")
    return value


def keyed(values, key, label):
    result = {value[key]: value for value in values}
    if len(result) != len(values):
        raise Invalid(f"duplicate {label}")
    return result


def read_outputs(raw):
    outputs = [identifier(o) for o in items(raw, 12, "outputs")]
    if len(set(outputs)) != len(outputs):
        raise Invalid("duplicate physical output")
    return outputs


def read_probes(raw, rate):
    probes = []
    frames = 0
    for probe in items(raw, 16, "probes"):
        record(probe, "hz cycles level", "probe")
        hz = integer(probe["hz"], 20, (rate - 1) // 2, "probe frequency")
        cycles = integer(probe["cycles"], 1, 300, "probe cycles")
        if cycles * rate % hz:
            raise Invalid("probe cycles must span an integral number of samples")
        frames += cycles * rate // hz
        probes.append({"hz": hz, "cycles": cycles, "level": number(probe["level"], 0.001, 0.5, "probe level")})
    keyed(probes, "hz", "probe frequency")
    if frames > 10 * rate:
        raise Invalid("probe sequence may last at most ten seconds")
    return probes


def read_session(raw):
    record(raw, "id rate outputs probes seats delay_budget", "measurement")
    sid = identifier(raw["id"])
    rate = integer(raw["rate"], 8000, 48000, "sample rate")
    outputs = read_outputs(raw["outputs"])
    probes = read_probes(raw["probes"], rate)
    budgets = read_delay_budgets(raw["delay_budget"], outputs, rate)
    seats = []
    for seat in items(raw["seats"], 16, "seats"):
        record(seat, "id responses reference", "seat")
        seats.append({
            "id": identifier(seat["id"]),
            "responses": read_responses(seat["responses"], outputs, rate),
            "reference": read_reference(seat["reference"], [p["hz"] for p in probes], rate),
        })
    keyed(seats, "id", "seat ID")
    return {"id": sid, "rate": rate, "outputs": outputs, "probes": probes,
            "seats": seats, "delay_budget": budgets}


def read_delay_budgets(raw, outputs, rate):
    """Per-output existing device delay and total delay ceiling.

    ``existing`` is the delay already present on the rack output before this
    calibration. ``in_measurement`` says whether that existing delay is already
    part of the measured impulse responses; when it is not, full-chain
    audition adds it once, while the formal table still carries only the newly
    added samples.
    """
    if not isinstance(raw, list) or len(raw) > len(outputs):
        raise Invalid("delay budget needs at most one entry per physical output")
    budgets = []
    for row in raw:
        record(row, "output existing total_limit in_measurement", "delay budget")
        output = identifier(row["output"])
        if output not in outputs:
            raise Invalid("delay budget references an unknown physical output")
        if not isinstance(row["in_measurement"], bool):
            raise Invalid("in_measurement must be true or false")
        existing = integer(row["existing"], 0, rate // 2, "existing device delay samples")
        total_limit = integer(row["total_limit"], 0, rate // 2, "total delay limit samples")
        if existing > total_limit:
            raise Invalid("existing device delay cannot exceed the total delay limit")
        budgets.append({"output": output, "existing": existing,
                        "total_limit": total_limit, "in_measurement": row["in_measurement"]})
    rows = keyed(budgets, "output", "delay budget output")
    return [rows[output] for output in outputs if output in rows]


def read_responses(raw, outputs, rate):
    responses = []
    for row in items(raw, len(outputs), "seat responses"):
        record(row, "output taps", "response")
        taps = []
        for tap in items(row["taps"], 24, "impulse response"):
            record(tap, "at gain", "tap")
            taps.append({
                "at": integer(tap["at"], 0, rate // 2, "arrival sample"),
                "gain": number(tap["gain"], -4, 4, "arrival gain"),
            })
        keyed(taps, "at", "arrival sample")
        responses.append({"output": identifier(row["output"]), "taps": sorted(taps, key=lambda t: t["at"])})
    rows = keyed(responses, "output", "response output")
    if rows.keys() != set(outputs):
        raise Invalid("a seat needs one response per declared output")
    return [rows[output] for output in outputs]


def read_reference(raw, frequencies, rate):
    references = []
    for row in items(raw, len(frequencies), "seat reference"):
        record(row, "hz at gain tolerance", "reference point")
        references.append({
            "hz": integer(row["hz"], 20, (rate - 1) // 2, "reference frequency"),
            "at": integer(row["at"], 0, rate, "reference arrival sample"),
            "gain": number(row["gain"], 0, 4, "reference gain"),
            "tolerance": number(row["tolerance"], 0, 4, "complex error tolerance"),
        })
    rows = keyed(references, "hz", "reference frequency")
    if rows.keys() != set(frequencies):
        raise Invalid("a seat needs one reference per probe frequency")
    return [rows[hz] for hz in frequencies]
