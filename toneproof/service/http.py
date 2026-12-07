"""HTTP entry points for measurement intake, audition, publication, and export."""

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import sqlite3

from toneproof.audition import evaluation, preview
from toneproof.calibration import read_plan
from toneproof.exchange import make_table
from toneproof.measurement import Invalid, read_session
from toneproof.service.desk import route_desk
from toneproof.service.listening import ListeningLog
from toneproof.service.store import Conflict, Missing, Store, encode


SESSION_PATH = re.compile(r"/sessions/([a-z][a-z0-9-]{0,31})(?:/revisions(?:/([1-9][0-9]{0,18})(/.*)?)?)?")
AUDIO_PATH = re.compile(r"/seats/([a-z][a-z0-9-]{0,31})/(actual|reference)[.]wav")


class Handler(BaseHTTPRequestHandler):
    server_version = "ToneProof/1"

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def handle_request(self, method):
        try:
            self.route(method, self.path.partition("?")[0])
        except Missing as exc:
            self.send_json(404, {"error": str(exc)})
        except Conflict as exc:
            self.send_json(409, {"error": str(exc)})
        except (Invalid, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
            self.send_json(400, {"error": str(exc)})
        except sqlite3.OperationalError as exc:
            self.log_error("database request failed: %s", exc)
            self.send_json(503, {"error": "calibration storage unavailable"})

    def route(self, method, path):
        if route_desk(self, method, path):
            return
        store = self.server.store
        if path == "/health" and method == "GET":
            return self.send_json(200, {"status": "ready"})
        if path == "/sessions":
            if method == "GET":
                return self.send_json(200, {"sessions": store.sessions()})
            session = read_session(self.read_json())
            store.add_session(session)
            return self.send_json(201, {"id": session["id"]})
        match = SESSION_PATH.fullmatch(path)
        if match is None:
            raise Missing("route does not exist")
        sid, raw_number, action = match.groups()
        session = store.session(sid)
        if raw_number is None:
            return self.session_route(method, path, sid, session)
        number = int(raw_number)
        if number > 2**63 - 1:
            raise Missing("calibration revision does not exist")
        plan, table = store.revision(sid, number)
        return self.revision_route(method, action, session, number, plan, table)

    def session_route(self, method, path, sid, session):
        if path.endswith("/revisions"):
            if method == "GET":
                return self.send_json(200, {"revisions": self.server.store.revisions(sid)})
            plan = read_plan(self.read_json(), session["outputs"], session["rate"],
                            session["delay_budget"])
            number = self.server.store.add_revision(sid, plan)
            return self.send_json(201, {"revision": number})
        if method == "GET":
            return self.send_json(200, session)
        raise Missing("route does not exist")

    def revision_route(self, method, action, session, number, plan, table):
        if method == "POST" and action == "/release":
            if table is None:
                report = evaluation(session, plan)
                if not report["pass"]:
                    return self.send_json(409, {"error": "reference mismatch", "report": report})
                self.server.store.release(session["id"], number, make_table(session, number, plan))
            return self.send_json(200, {"revision": number, "released": True})
        if method != "GET":
            raise Missing("route does not exist")
        if action is None:
            return self.send_json(200, {"revision": number, "released": table is not None, "plan": plan})
        if action == "/report":
            return self.send_json(200, evaluation(session, plan))
        if action == "/table":
            if table is None:
                raise Conflict("publish this revision before downloading its table")
            return self.send_bytes(200, "application/json", table.encode("utf-8"))
        audio = AUDIO_PATH.fullmatch(action)
        if audio is None:
            raise Missing("route does not exist")
        seat_id, signal = audio.groups()
        if not any(seat["id"] == seat_id for seat in session["seats"]):
            raise Missing("seat does not exist")
        return self.send_bytes(200, "audio/wav", preview(session, plan, seat_id, signal))

    def read_json(self):
        raw_length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]{1,7}", raw_length) or not 1 <= int(raw_length) <= 1048576:
            raise Invalid("JSON body requires Content-Length between 1 and 1048576")
        data = self.rfile.read(int(raw_length))
        if len(data) != int(raw_length):
            raise Invalid("incomplete body")
        return json.loads(data.decode("utf-8"), object_pairs_hook=without_duplicates,
                          parse_int=parse_integer)

    def send_json(self, status, body):
        self.send_bytes(status, "application/json", encode(body).encode("utf-8"))

    def send_bytes(self, status, content_type, payload):
        self.send_response(HTTPStatus(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def without_duplicates(entries):
    result = dict(entries)
    if len(result) != len(entries):
        raise Invalid("duplicate JSON key")
    return result


def parse_integer(value):
    if len(value) > 24:
        raise Invalid("JSON integer is out of range")
    return int(value)


class Server(ThreadingHTTPServer):
    def __init__(self, address, database):
        self.store = Store(database)
        self.listening = ListeningLog(self.store)
        super().__init__(address, Handler)
