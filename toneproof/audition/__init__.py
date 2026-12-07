"""Compare and render the actual response and reference for each seat."""

from toneproof.acoustics import phasor, render_wav, transfer
from toneproof.calibration import drive


def chain_delay(channel, budgets):
    """Total delay applied when simulating the full physical chain.

    Existing device delay is added only when the measured room responses do not
    already contain it. Delay that is already part of the measurement must not
    be compensated a second time. The formal plan keeps only ``channel.delay``.
    """
    budget = next((row for row in budgets if row["output"] == channel["output"]), None)
    extra = budget["existing"] if budget is not None and not budget["in_measurement"] else 0
    return channel["delay"] + extra


def chain_drive(channel, hz, rate, budgets):
    if any(lo <= hz <= hi for lo, hi in channel["bands"]):
        return channel["polarity"] * phasor(hz, chain_delay(channel, budgets), rate)
    return 0j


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


def chain_coefficients(session, plan, seat_id):
    """Steady-state coefficients for the actual sound at one seat, including
    pre-existing device delay that was excluded from the room measurement."""
    rate = session["rate"]
    budgets = session["delay_budget"]
    seat = next(row for row in session["seats"] if row["id"] == seat_id)
    coefficients = []
    for target in seat["reference"]:
        hz = target["hz"]
        actual = 0j
        for response, channel in zip(seat["responses"], plan["channels"], strict=True):
            actual += chain_drive(channel, hz, rate, budgets) * transfer(response["taps"], hz, rate)
        coefficients.append([actual])
    return coefficients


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
    if signal == "actual":
        coefficients = chain_coefficients(session, plan, seat_id)
    else:
        seat, = evaluation(session, plan, seat_id)["seats"]
        coefficients = [[complex(*row[signal])] for row in seat["points"]]
    return render_wav(session["rate"], session["probes"], coefficients, 1)
