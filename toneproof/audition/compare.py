"""Fixed-scale actual and reference samples with aligned probe timing."""

import math

from toneproof.acoustics import phasor
from toneproof.acoustics.meter import frames_by_frequency, levels, listen_meter, read_mono
from toneproof.audition import evaluation, preview
from toneproof.measurement import Invalid, integer
from toneproof.measurement.diagnostics import seat_at


def prepare_comparison(session, plan, seat_id, frequency=None, bins=180):
    seat_at(session, seat_id)
    count = integer(bins, 24, 420, "number of envelope columns")
    packed = {}
    for kind in ("actual", "reference"):
        stream = preview(session, plan, seat_id, kind)
        packed[kind] = {"wave": listen_meter(session, stream, count, frequency),
                        "frames": read_mono(stream, session["rate"])}
    lengths = {len(row["frames"]) for row in packed.values()}
    if len(lengths) != 1:
        raise Invalid("related actual and target samples differ in playback length")
    source = packed["actual"]["wave"]
    entries = []
    for hz, base, end in frames_by_frequency(session):
        if frequency is not None and hz != frequency:
            continue
        actual = packed["actual"]["frames"][base:end]
        reference = packed["reference"]["frames"][base:end]
        correlation = math.fsum(a*b for a,b in zip(actual,reference,strict=True))
        support = math.sqrt(math.fsum(a*a for a in actual) * math.fsum(b*b for b in reference))
        entries.append({
            "hz": hz, "start": base, "finish": end,
            "actual": levels(actual), "reference": levels(reference),
            "correlation": min(1, max(-1, correlation / support)) if support else None,
        })
    return {"seat": seat_id, "rate": source["rate"], "from": source["from"], "to": source["to"],
            "duration": source["frames"] / source["rate"], "probes": entries,
            "layers": {signal: row["wave"]["columns"] for signal,row in packed.items()}}


def timing_bins(session, plan, seat_id):
    seat = seat_at(session, seat_id)
    score, = evaluation(session, plan, seat_id)["seats"]
    results = []
    for index, (hz, start, end) in enumerate(frames_by_frequency(session)):
        timing = seat["reference"][index]["at"]
        both = score["points"][index]
        def degree(pair):
            value = complex(*pair)
            if not abs(value) > 1e-10:
                return None
            offset = value * phasor(hz, -timing, session["rate"])
            return round(math.degrees(math.atan2(offset.imag, offset.real)), 3)

        results.append({"hz": hz, "from": start, "to": end, "reference_delay": timing,
                        "actual_angle_at_reference": degree(both["actual"]), "target_angle_at_reference": degree(both["reference"])})
    return results
