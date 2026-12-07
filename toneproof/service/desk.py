"""Browser desk endpoints built on the same calibration service and archive."""

from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from toneproof.acoustics.meter import estimate_headroom, listen_meter
from toneproof.audition import evaluation, preview
from toneproof.audition.compare import prepare_comparison, timing_bins
from toneproof.audition.reports import report_summary, seat_point, vector_rows
from toneproof.calibration.workbench import defaults, electrical, ordinary_bands
from toneproof.exchange.paperwork import console_archive, evaluation_sheet, measurement_sheet, seat_csv
from toneproof.measurement import Invalid
from toneproof.measurement.diagnostics import extrema_by_output, inspect_response, overview, seat_at
from toneproof.measurement.sheets import probe_manifest, response_csv
from toneproof.measurement.survey import prepare_survey, survey_defaults
from toneproof.exchange.survey import seat_cards, survey_print
from toneproof.service.listening import note_summary
from toneproof.service.portable import handle_offline
from toneproof.service.sample import install_examples
from toneproof.service.store import Conflict, Missing


WEB = Path(__file__).resolve().parents[1] / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/console.css": ("console.css", "text/css"),
    **{f"/desk/{name}.mjs": (name + ".mjs", "text/javascript") for name in
       ("app", "ui", "measure", "calibrate", "reports", "listen", "handover", "graphics", "offline", "survey", "paired")},
}
SURVEY = re.compile(r"/desk/sessions/([a-z][a-z0-9-]{0,31})/(fieldwork|fieldwork-print|fieldwork-cards)")
CAPTURE = re.compile(r"/desk/sessions/([a-z][a-z0-9-]{0,31})/(overview|impulse|spread|base-plan|intake[.]html|sequence[.]json|taps[.]csv|transfer[.]csv)")
WORK = re.compile(r"/desk/sessions/([a-z][a-z0-9-]{0,31})/revisions/([1-9][0-9]{0,17})/(report|vector|meter|paired|log|close|handover[.]html|seats[.]csv|release[.]zip)")
DOC = re.compile(r"/desk/examples/(session|draft|corrected)[.]json")


def options(handler, accepted, required=()):
    try:
        result = parse_qs(urlsplit(handler.path).query, keep_blank_values=True, max_num_fields=16)
    except ValueError as error:
        raise Invalid("invalid desk query") from error
    if any(len(values) != 1 for values in result.values()) or set(result) - set(accepted):
        raise Invalid("unexpected or repeated desk query")
    if any(not result.get(key, [""])[0] for key in required):
        raise Invalid("a selected seat, output or probe is required")
    return {key: values[0] for key, values in result.items()}


def choose_number(raw, label, default=None):
    if raw is None:
        return default
    if not re.fullmatch(r"[0-9]{1,7}", raw):
        raise Invalid(label + " must be an integer")
    return int(raw)


def handle_capture(handler, sid, action):
    session = handler.server.store.session(sid)
    if action == "overview":
        handler.send_json(200, overview(session))
    elif action == "spread":
        handler.send_json(200, {"outputs": extrema_by_output(session)})
    elif action == "sequence.json":
        handler.send_json(200, probe_manifest(session))
    elif action in ("taps.csv", "transfer.csv"):
        value = options(handler, ("seat", "output"), required=("seat", "output"))
        csv = response_csv(session, value["seat"], value["output"], action.split(".")[0])
        handler.send_bytes(200, "text/csv; charset=utf-8", csv)
    elif action == "base-plan":
        handler.send_json(200, defaults(session))
    elif action == "intake.html":
        sheet = measurement_sheet(session, overview(session)).encode("utf-8")
        handler.send_bytes(200, "text/html; charset=utf-8", sheet)
    else:
        choice = options(handler, ("seat", "output"), required=("seat", "output"))
        handler.send_json(200, inspect_response(session, choice["seat"], choice["output"]))


def compare_view(session, plan, released):
    report = evaluation(session, plan)
    return {
        "report": report, "summary": report_summary(report), "released": released,
        "channels": electrical(session, plan), "bands": ordinary_bands(session, plan),
    }


def handle_meter(handler, session, plan):
    change = options(handler, ("seat", "mode", "hz", "bins"), required=("seat", "mode"))
    mode = change["mode"]
    if mode not in ("actual", "reference"):
        raise Invalid("listening mode must be actual or reference")
    seat = seat_at(session, change["seat"])
    seat_id = seat["id"]
    audio = preview(session, plan, seat_id, mode)
    reading = listen_meter(session, audio, choose_number(change.get("bins"), "bins", 180),
                           choose_number(change.get("hz"), "frequency"))
    points = evaluation(session, plan, seat_id)["seats"][0]["points"]
    reading["headroom"] = estimate_headroom(session, {
        signal: [complex(*point[signal]) for point in points] for signal in ("actual", "reference")
    })
    handler.send_json(200, reading)


def handle_revision(handler, method, sid, revision, action):
    server = handler.server
    notes = server.listening
    session = server.store.session(sid)
    plan, table = server.store.revision(sid, int(revision))
    number = int(revision)
    if action in ("log", "close"):
        if method == "POST":
            payload = handler.read_json()
            result = notes.append(session, number, payload) if action == "log" else notes.close(session, number, payload)
            return handler.send_json(201 if action == "log" else 200, result)
        if action == "log":
            result = notes.notes(sid, number)
            return handler.send_json(200, {"rows": result, "counts": note_summary(result)})
        raise Missing("route does not exist")
    if method != "GET":
        raise Missing("route does not exist")
    if action == "report":
        return handler.send_json(200, compare_view(session, plan, table is not None))
    if action == "vector":
        selection = options(handler, ("seat", "hz"), required=("seat", "hz"))
        point = seat_point(evaluation(session, plan), selection["seat"], choose_number(selection["hz"], "frequency"))
        return handler.send_json(200, vector_rows(point, 1e-10))
    if action == "meter":
        return handle_meter(handler, session, plan)
    if action == "paired":
        selection = options(handler, ("seat", "hz"), required=("seat",))
        identifier = selection["seat"]
        comparison = prepare_comparison(session, plan, identifier, choose_number(selection.get("hz"), "frequency"))
        comparison["timing"] = timing_bins(session, plan, identifier)
        return handler.send_json(200, comparison)
    if action == "seats.csv":
        return handler.send_bytes(200, "text/csv; charset=utf-8", seat_csv(evaluation(session, plan), session))
    if action == "handover.html":
        view = evaluation_sheet(session, plan, number, table is not None, evaluation(session, plan), notes.notes(sid, number))
        return handler.send_bytes(200, "text/html; charset=utf-8", view.encode("utf-8"))
    if table is None:
        raise Conflict("publish this revision before making its release archive")
    archive = console_archive(session, plan, number, table, notes.notes(sid, number))
    return handler.send_bytes(200, "application/zip", archive)


def route_desk(handler, method, path):
    if path == "/desk/examples/load" and method == "POST":
        handler.send_json(200, install_examples(handler.server.store))
        return True
    if handle_offline(handler, method, path):
        return True
    fieldwork = SURVEY.fullmatch(path)
    if fieldwork:
        sid, kind = fieldwork.groups()
        session = handler.server.store.session(sid)
        if method == "GET" and kind == "fieldwork":
            handler.send_json(200, survey_defaults(session))
        elif method == "POST":
            plan = prepare_survey(session, handler.read_json())
            if kind != "fieldwork":
                render = survey_print if kind == "fieldwork-print" else seat_cards
                handler.send_bytes(200, "text/html; charset=utf-8", render(plan).encode("utf-8"))
            else:
                handler.send_json(200, {"plan": plan})
        else:
            raise Missing("route does not exist")
        return True
    if method == "GET":
        if path in ASSETS:
            name, mime = ASSETS[path]
            handler.send_bytes(200, mime + "; charset=utf-8", (WEB / name).read_bytes())
            return True
        match = DOC.fullmatch(path)
        if match:
            item = WEB.parents[1] / "examples" / (match.group(1) + ".json")
            handler.send_bytes(200, "application/json; charset=utf-8", item.read_bytes())
            return True
        match = CAPTURE.fullmatch(path)
        if match:
            handle_capture(handler, *match.groups())
            return True
    match = WORK.fullmatch(path)
    if match:
        handle_revision(handler, method, *match.groups())
        return True
    return False
