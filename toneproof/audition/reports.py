"""Report navigation helpers for a single revision."""

from dataclasses import dataclass
import math

from toneproof.measurement import Invalid, number


@dataclass(frozen=True)
class ComplexReading:
    magnitude: float
    angle_deg: float | None
    real: float
    imag: float

    @classmethod
    def from_pair(cls, pair):
        real, imag = pair
        magnitude = math.hypot(real, imag)
        angle = math.degrees(math.atan2(imag, real)) if magnitude > 1e-14 else None
        return cls(magnitude, angle, real, imag)


def report_summary(report):
    seats = []
    failures = []
    count = 0
    maximum = None
    for seat in report["seats"]:
        points = seat["points"]
        count += len(points)
        worst = max(points, key=lambda row: row["error"] - row["tolerance"])
        if maximum is None or worst["error"] - worst["tolerance"] > maximum["margin"]:
            maximum = {"seat": seat["id"], "hz": worst["hz"], "margin": worst["error"] - worst["tolerance"]}
        failed = [row["hz"] for row in points if not row["pass"]]
        if failed:
            failures.extend({"seat": seat["id"], "hz": hz} for hz in failed)
        seats.append({
            "seat": seat["id"], "probes": len(points), "fails": failed,
            "worst_hz": worst["hz"], "worst_margin": worst["error"] - worst["tolerance"],
        })
    return {
        "count": count, "seats": seats, "outliers": failures, "worst": maximum,
        "pass": report["pass"],
    }


def seat_point(report, identity, frequency):
    seat = next((row for row in report["seats"] if row["id"] == identity), None)
    if seat is None:
        raise Invalid("evaluation has no selected seat")
    point = next((row for row in seat["points"] if row["hz"] == frequency), None)
    if point is None:
        raise Invalid("evaluation has no selected probe")
    return point


def vector_rows(point, floor):
    threshold = number(floor, 0, 4, "visible contribution threshold")
    ordered = []
    position = complex(0, 0)
    for label, pair in point["contributions"].items():
        value = complex(*pair)
        ending = position + value
        ordered.append({
            "output": label, "from": [position.real, position.imag], "to": [ending.real, ending.imag],
            "shape": vars(ComplexReading.from_pair(pair)), "visible": abs(value) >= threshold,
        })
        position = ending
    return {
        "ordered": ordered, "actual": vars(ComplexReading.from_pair(point["actual"])),
        "reference": vars(ComplexReading.from_pair(point["reference"])),
        "distance": point["error"], "pass": point["pass"], "tolerance": point["tolerance"],
    }
