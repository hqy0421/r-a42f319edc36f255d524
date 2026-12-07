"""Export inspection data from the original measured seat response."""

import csv
from io import StringIO

from toneproof.measurement.diagnostics import inspect_response


def response_csv(session, identity, output, style):
    inspection = inspect_response(session, identity, output)
    destination = StringIO(newline="")
    writer = csv.writer(destination)
    rate = session["rate"]
    if style == "transfer":
        writer.writerow(("seat", "physical_output", "sample_rate_hz", "probe_hz", "amplitude", "phase_deg", "real", "imag"))
        for row in inspection["transfer"]:
            writer.writerow((identity, output, rate, row["hz"], row["magnitude"], row["angle"], row["real"], row["imag"]))
    else:
        writer.writerow(("seat", "physical_output", "sample_rate_hz", "arrival_sample", "arrival_ms", "signed_gain"))
        for tap in inspection["taps"]:
            writer.writerow((identity, output, rate, tap["at"], 1000 * tap["at"] / rate, tap["gain"]))
    return destination.getvalue().encode("utf-8-sig")


def probe_manifest(session):
    rate = session["rate"]
    offset = 0
    output = []
    for probe in session["probes"]:
        length = probe["cycles"] * rate // probe["hz"]
        output.append({
            "probe_hz": probe["hz"], "cycles": probe["cycles"], "level": probe["level"],
            "start": offset, "end_excluded": offset + length, "starts_at_ms": 1000 * offset / rate,
        })
        offset += length
    return {
        "session": session["id"], "sample_rate_hz": rate, "total_frames": offset,
        "ordered_probe_schedule": output, "physical_output_order": session["outputs"],
    }
