"""Compare and render the actual response and reference for each seat."""

from toneproof.acoustics import phasor, render_wav, transfer
from toneproof.calibration import drive


def evaluation(session, plan, seat_id=None):
    rate = session["rate"]
    channels = plan["channels"]
    drives = {p["hz"]: [drive(c, p["hz"], rate) for c in channels] for p in session["probes"]}
    seats = []
    for seat in session["seats"]:
        if seat_id is not None and seat["id"] != seat_id:
            continue
        points = score_seat(seat, drives, rate)
        seats.append({"id": seat["id"], "points": points, "pass": all(p["pass"] for p in points)})
    return {"seats": seats, "pass": all(s["pass"] for s in seats)}


def score_seat(seat, drives, rate):
    points = []
    for target in seat["reference"]:
        hz = target["hz"]
        contributions = {
            response["output"]: coefficient * transfer(response["taps"], hz, rate)
            for response, coefficient in zip(seat["responses"], drives[hz], strict=True)
        }
        actual = sum(contributions.values(), 0j)
        reference = target["gain"] * phasor(hz, target["at"], rate)
        error = abs(actual - reference)
        points.append({
            "hz": hz, "actual": pair(actual), "reference": pair(reference),
            "contributions": {output: pair(c) for output, c in contributions.items()},
            "error": error, "tolerance": target["tolerance"],
            "pass": error <= target["tolerance"] + 1e-12,
        })
    return points


def pair(value):
    return [value.real, value.imag]


def preview(session, plan, seat_id, signal):
    seat, = evaluation(session, plan, seat_id)["seats"]
    coefficients = [[complex(*row[signal])] for row in seat["points"]]
    return render_wav(session["rate"], session["probes"], coefficients, 1)
