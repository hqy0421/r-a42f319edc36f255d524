"""Read and write the v1 offline table and render its electrical outputs."""

from toneproof.acoustics import render_wav
from toneproof.calibration import drive, read_plan
from toneproof.measurement import Invalid, identifier, integer, read_outputs, record


FORMAT = "toneproof-table/v1"


def make_table(session, revision, plan):
    return {
        "format": FORMAT, "session": session["id"], "revision": revision,
        "rate": session["rate"], "outputs": session["outputs"], "channels": plan["channels"],
    }


def read_table(raw):
    record(raw, "format session revision rate outputs channels", "calibration table")
    if raw["format"] != FORMAT:
        raise Invalid("unsupported calibration table format")
    rate = integer(raw["rate"], 8000, 48000, "sample rate")
    outputs = read_outputs(raw["outputs"])
    plan = read_plan({"channels": raw["channels"]}, outputs, rate)
    return make_table({"id": identifier(raw["session"]), "rate": rate, "outputs": outputs},
                      integer(raw["revision"], 1, 2**63 - 1, "revision"), plan)


def synthesize(table, probes):
    rate = table["rate"]
    channels = table["channels"]
    coefficients = [[drive(channel, probe["hz"], rate) for channel in channels] for probe in probes]
    return render_wav(rate, probes, coefficients, len(channels))
