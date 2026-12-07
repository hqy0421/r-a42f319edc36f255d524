"""Inspect a portable table or release bundle without importing into active records."""

from hashlib import sha256
from io import BytesIO
import json
from zipfile import BadZipFile, ZipFile

from toneproof.acoustics import render_wav
from toneproof.calibration import drive
from toneproof.exchange import read_table, synthesize
from toneproof.measurement import Invalid, integer, read_probes, record, identifier

RELEASE_FILES = frozenset(("manifest.json", "table.json", "report.json", "observations.json", "seats.csv", "handover.html"))
MAX_ZIP = 2_400_000
MAX_ENTRIES_SIZE = 10_000_000


def load_json(raw, label):
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError) as error:
        raise Invalid(label + " is not UTF-8 JSON") from error


def release_assets(blob):
    if not blob or len(blob) > MAX_ZIP:
        raise Invalid("release ZIP is limited to 2.4 MB")
    try:
        with ZipFile(BytesIO(blob)) as archive:
            rows = archive.infolist()
            names = {row.filename for row in rows}
            exact = names == RELEASE_FILES and len(rows) == len(RELEASE_FILES)
            if not exact or any(row.is_dir() for row in rows):
                raise Invalid("release ZIP does not have the exact release file set")
            if sum(row.file_size for row in rows) > MAX_ENTRIES_SIZE:
                raise Invalid("release decompression exceeds the supported size")
            if any(row.flag_bits & 1 for row in rows):
                raise Invalid("encrypted release items are not supported")
            return {row.filename: archive.read(row) for row in rows}
    except (BadZipFile, NotImplementedError, RuntimeError) as error:
        raise Invalid("invalid or unsupported release ZIP") from error


def checked_release(blob):
    files = release_assets(blob)
    manifest = load_json(files["manifest.json"], "manifest")
    table = read_table(load_json(files["table.json"], "calibration table"))
    record(manifest, "session revision rate outputs table_sha256 records files", "release manifest")
    phase = [manifest.get(key) == table[key] for key in ("session", "revision", "rate", "outputs")]
    if not all(phase):
        raise Invalid("calibration identity does not match its manifest")
    if sha256(files["table.json"]).hexdigest() != manifest["table_sha256"]:
        raise Invalid("calibration table does not match the published digest")
    parts = manifest["files"]
    if not isinstance(parts, dict) or set(parts) != RELEASE_FILES - {"manifest.json"}:
        raise Invalid("manifest has an unexpected file inventory")
    attachments = []
    for name, spec in parts.items():
        record(spec, "sha256 bytes", "file digest")
        content = files[name]
        digest = sha256(content).hexdigest()
        if type(spec["bytes"]) is not int or spec["bytes"] != len(content) or spec["sha256"] != digest:
            raise Invalid(name + " does not match the recorded digest or length")
        attachments.append({"name": name, "bytes": len(content), "sha256": digest})
    notes = load_json(files["observations.json"], "listening observations")
    if not isinstance(notes, list) or type(manifest["records"]) is not int or manifest["records"] != len(notes):
        raise Invalid("the number of listening observations differs from the manifest")
    raw_report = load_json(files["report.json"], "report")
    record(raw_report, "seats pass", "release report")
    if raw_report["pass"] is not True or not isinstance(raw_report["seats"], list) or not raw_report["seats"]:
        raise Invalid("the release report does not declare a passing result")
    for seat in raw_report["seats"]:
        record(seat, "id points pass", "report seat")
        identifier(seat["id"])
        if seat["pass"] is not True or not isinstance(seat["points"], list) or not seat["points"]:
            raise Invalid("the release contains a seat that did not pass")
        for point in seat["points"]:
            if not isinstance(point, dict) or point.get("pass") is not True:
                raise Invalid("the release contains an unsuccessful probe")
            integer(point.get("hz"), 20, (table["rate"] - 1) // 2, "report frequency")
    frequencies = sorted({point["hz"] for seat in raw_report["seats"] for point in seat["points"]})
    return {
        "table": table, "attachments": sorted(attachments, key=lambda row: row["name"]),
        "table_sha256": manifest["table_sha256"], "notes": len(notes), "report": {
            "seats": len(raw_report["seats"]), "frequencies": frequencies,
            "probe_checks": sum(len(seat["points"]) for seat in raw_report["seats"]),
        },
    }


def tabletop(raw):
    table = read_table(raw)
    return {"table": table, "attachments": [], "table_sha256": None, "notes": None, "report": None}


def offline_signal(raw):
    record(raw, "table probes output", "offline playback request")
    table = read_table(raw["table"])
    sequences = read_probes(raw["probes"], table["rate"])
    if raw["output"] is None:
        return synthesize(table, sequences)
    chosen = identifier(raw["output"])
    channels = {row["output"]: row for row in table["channels"]}
    if chosen not in channels:
        raise Invalid("offline playback output is not in the table")
    channel = channels[chosen]
    coefficients = [[drive(channel, probe["hz"], table["rate"])] for probe in sequences]
    return render_wav(table["rate"], sequences, coefficients, 1)


def probe_workbook(raw, table):
    source = read_probes(raw, table["rate"])
    rows = []
    frame = 0
    for probe in source:
        span = probe["cycles"] * table["rate"] // probe["hz"]
        values = {row["output"]: abs(drive(row, probe["hz"], table["rate"])) for row in table["channels"]}
        rows.append({**probe, "from": frame, "to": frame + span, "enabled": [key for key, gain in values.items() if gain]})
        frame += span
    return {"rows": rows, "duration": frame / table["rate"], "rate": table["rate"]}
