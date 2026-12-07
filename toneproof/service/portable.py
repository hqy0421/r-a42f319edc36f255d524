"""HTTP endpoints for checking an imported offline table and auditioning its electrical outputs."""

import re

from toneproof.exchange import read_table
from toneproof.exchange.portable import MAX_ZIP, checked_release, offline_signal, probe_workbook, tabletop
from toneproof.measurement import Invalid, record


def read_zip(handler):
    if handler.headers.get_content_type() not in ("application/zip", "application/octet-stream"):
        raise Invalid("offline bundles must be uploaded as application/zip")
    length = handler.headers.get("Content-Length", "")
    if not re.fullmatch(r"[0-9]{1,7}", length) or not 1 <= int(length) <= MAX_ZIP:
        raise Invalid("offline bundle size is missing or outside the supported range")
    data = handler.rfile.read(int(length))
    if len(data) != int(length):
        raise Invalid("incomplete release ZIP")
    return data


def handle_offline(handler, method, path):
    if method != "POST" or not path.startswith("/desk/offline/"):
        return False
    command = path.removeprefix("/desk/offline/")
    if command == "package":
        handler.send_json(200, checked_release(read_zip(handler)))
    elif command == "table":
        handler.send_json(200, tabletop(handler.read_json()))
    elif command == "workbook":
        raw = handler.read_json()
        record(raw, "table probes", "offline probe worksheet")
        handler.send_json(200, probe_workbook(raw["probes"], read_table(raw["table"])))
    elif command == "render":
        handler.send_bytes(200, "audio/wav", offline_signal(handler.read_json()))
    else:
        return False
    return True
