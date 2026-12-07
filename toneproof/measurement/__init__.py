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
    record(raw, "id rate outputs probes seats", "measurement")
    sid = identifier(raw["id"])
    rate = integer(raw["rate"], 8000, 48000, "sample rate")
    outputs = read_outputs(raw["outputs"])
    probes = read_probes(raw["probes"], rate)
    seats = []
    for seat in items(raw["seats"], 16, "seats"):
        record(seat, "id responses reference", "seat")
        seats.append({
            "id": identifier(seat["id"]),
            "responses": read_responses(seat["responses"], outputs, rate),
            "reference": read_reference(seat["reference"], [p["hz"] for p in probes], rate),
        })
    keyed(seats, "id", "seat ID")
    return {"id": sid, "rate": rate, "outputs": outputs, "probes": probes, "seats": seats}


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
