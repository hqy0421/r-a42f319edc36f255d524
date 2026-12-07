"""Seat and output summaries used by the measurement desk."""

from collections import Counter
import math

from toneproof.acoustics import transfer
from toneproof.measurement import Invalid


def seat_at(session, identity):
    seat = next((row for row in session["seats"] if row["id"] == identity), None)
    if seat is None:
        raise Invalid("selected seat is absent in this measurement")
    return seat


def response_at(seat, identity):
    result = next((row for row in seat["responses"] if row["output"] == identity), None)
    if result is None:
        raise Invalid("selected output is absent in this measurement")
    return result


def rms(values):
    if not values:
        return 0.0
    return math.sqrt(math.fsum(value * value for value in values) / len(values))


def impulse_summary(taps, rate):
    strengths = [tap["gain"] for tap in taps]
    energy = math.fsum(value * value for value in strengths)
    support = [tap["at"] for tap in taps if tap["gain"]]
    positive = sum(value > 0 for value in strengths)
    negative = sum(value < 0 for value in strengths)
    peak = max(taps, key=lambda row: abs(row["gain"]))
    weighted = math.fsum(row["at"] * row["gain"] ** 2 for row in taps)
    nonzero = len(support)
    return {
        "taps": len(taps), "nonzero": nonzero, "energy": energy,
        "positive": positive, "negative": negative,
        "peak": peak["gain"], "peak_at": peak["at"] if nonzero else None,
        "first": support[0] if nonzero else None, "last": support[-1] if nonzero else None,
        "span_ms": (support[-1] - support[0]) * 1000 / rate if nonzero else None,
        "centroid_samples": weighted / energy if energy else None,
    }


def round_phase(value):
    if abs(value) < 1e-14:
        return None
    angle = math.degrees(math.atan2(value.imag, value.real))
    return round(angle, 3)


def inspect_response(session, seat_id, output):
    rate = session["rate"]
    seat = seat_at(session, seat_id)
    response = response_at(seat, output)
    impulses = response["taps"]
    transfers = []
    for probe in session["probes"]:
        hz = probe["hz"]
        gain = transfer(impulses, hz, rate)
        transfers.append({"hz": hz, "magnitude": abs(gain), "angle": round_phase(gain),
                          "real": gain.real, "imag": gain.imag})
    return {
        "seat": seat_id, "output": output, "rate": rate, "taps": impulses,
        "metrics": impulse_summary(impulses, rate), "transfer": transfers,
        "reference": seat["reference"],
    }


def overview(session):
    rate = session["rate"]
    probes = []
    for row in session["probes"]:
        samples = row["cycles"] * rate // row["hz"]
        probes.append({**row, "frames": samples, "ms": 1000 * samples / rate})
    matrix = []
    summary = Counter()
    for seat in session["seats"]:
        for response in seat["responses"]:
            metrics = impulse_summary(response["taps"], rate)
            summary["cells"] += 1
            summary["taps"] += metrics["taps"]
            summary["silent"] += not metrics["nonzero"]
            matrix.append({"seat": seat["id"], "output": response["output"], **metrics})
    return {
        "session": session["id"], "outputs": session["outputs"], "rate": rate,
        "seats": [seat["id"] for seat in session["seats"]], "probes": probes,
        "length_ms": sum(row["ms"] for row in probes), "matrix": matrix,
        "counts": {name: summary[name] for name in ("cells", "taps", "silent")},
    }

def extrema_by_output(session):
    rows = []
    for output in session["outputs"]:
        detail = [inspect_response(session, seat["id"], output) for seat in session["seats"]]
        spatial = []
        for index, probe in enumerate(session["probes"]):
            read = [(item["seat"], item["transfer"][index]["magnitude"]) for item in detail]
            quiet = min(read, key=lambda point: (point[1], point[0]))
            loud = max(read, key=lambda point: (point[1], point[0]))
            spatial.append({"hz": probe["hz"], "min": quiet[1], "max": loud[1],
                            "min_seat": quiet[0], "max_seat": loud[0]})
        rows.append({"output": output, "probes": spatial})
    return rows
