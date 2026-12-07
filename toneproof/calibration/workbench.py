"""Prepare calibration editors from the session and summarize current electrical settings."""

from toneproof.calibration import drive


def defaults(session):
    frequencies = [probe["hz"] for probe in session["probes"]]
    return {"channels": [
        {"output": output, "delay": 0, "polarity": 1, "bands": [[min(frequencies), max(frequencies)]]}
        for output in session["outputs"]
    ]}


def electrical(session, plan):
    rate = session["rate"]
    frequencies = [probe["hz"] for probe in session["probes"]]
    result = []
    for channel in plan["channels"]:
        enabled = [hz for hz in frequencies if abs(drive(channel, hz, rate)) > 0]
        result.append({
            **channel, "delay_ms": 1000 * channel["delay"] / rate,
            "enabled": enabled, "off": [hz for hz in frequencies if hz not in enabled],
        })
    return result


def ordinary_bands(session, plan):
    """Report unused portions of declared hard bands on the original discrete probe grid."""
    probes = [row["hz"] for row in session["probes"]]
    return {
        channel["output"]: [
            {"range": [lo, hi], "probes": [hz for hz in probes if lo <= hz <= hi]}
            for lo, hi in channel["bands"]
        ]
        for channel in plan["channels"]
    }
