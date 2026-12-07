"""Bind a calibration edit to physical outputs and compute electrical drive."""

from toneproof.acoustics import phasor
from toneproof.measurement import Invalid, identifier, integer, items, keyed, record


def read_plan(raw, outputs, rate, budgets=None):
    record(raw, "channels", "calibration")
    limits = {row["output"]: row for row in budgets or []}
    channels = []
    for channel in items(raw["channels"], len(outputs), "calibration channels"):
        record(channel, "output delay polarity bands", "channel")
        polarity = integer(channel["polarity"], -1, 1, "polarity")
        if polarity == 0:
            raise Invalid("polarity must be +1 or -1")
        output = identifier(channel["output"])
        delay = integer(channel["delay"], 0, rate // 4, "added delay samples")
        budget = limits.get(output)
        if budget is not None and delay + budget["existing"] > budget["total_limit"]:
            raise Invalid(
                f"added delay {delay} plus existing delay {budget['existing']} exceeds the "
                f"total limit {budget['total_limit']} on output {output}"
            )
        channels.append({
            "output": output, "delay": delay,
            "polarity": polarity,
            "bands": read_bands(channel["bands"], rate),
        })
    rows = keyed(channels, "output", "calibrated output")
    if rows.keys() != set(outputs):
        raise Invalid("calibration must address each physical output exactly once")
    return {"channels": [rows[output] for output in outputs]}


def read_bands(raw, rate):
    if not isinstance(raw, list) or len(raw) > 12:
        raise Invalid("bands must be a list of at most twelve inclusive intervals")
    bands = []
    for band in raw:
        if not isinstance(band, list) or len(band) != 2:
            raise Invalid("each band needs a lower and upper frequency")
        lo = integer(band[0], 20, (rate - 1) // 2, "lower band edge")
        hi = integer(band[1], lo, (rate - 1) // 2, "upper band edge")
        bands.append([lo, hi])
    bands.sort()
    if any(first[1] >= second[0] for first, second in zip(bands, bands[1:])):
        raise Invalid("bands may not overlap or share an inclusive endpoint")
    return bands


def drive(channel, hz, rate):
    if any(lo <= hz <= hi for lo, hi in channel["bands"]):
        return channel["polarity"] * phasor(hz, channel["delay"], rate)
    return 0j
