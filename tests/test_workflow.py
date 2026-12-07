import copy
from http.client import HTTPConnection
from io import BytesIO
import json
import math
from pathlib import Path
import struct
import tempfile
from threading import Thread
import unittest
import wave

from toneproof.exchange import read_table, synthesize
from toneproof.measurement import Invalid, read_probes
from toneproof.service.http import Server


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ROOT = "/sessions/blackbox/revisions"


def fixture(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def samples(raw):
    with wave.open(BytesIO(raw), "rb") as wav:
        params = (wav.getframerate(), wav.getnchannels(), wav.getnframes(), wav.getsampwidth())
        return params, [v for v, in struct.iter_unpack("<h", wav.readframes(wav.getnframes()))]


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "theater.sqlite3"
        self.server = self.start_server(self.database)

    def start_server(self, database):
        server = Server(("127.0.0.1", 0), database)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()

        def stop():
            server.shutdown()
            thread.join()
            server.server_close()

        self.addCleanup(stop)
        return server

    def request(self, method, path, status, body=None):
        http = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            headers = {"Content-Type": "application/json"}
            http.request(method, path, None if body is None else json.dumps(body), headers)
            response = http.getresponse()
            content = response.read()
            self.assertEqual(response.status, status, content[:400])
            if response.getheader("Content-Type") == "application/json":
                return json.loads(content)
            return content
        finally:
            http.close()

    def test_bad_import_and_bad_partial_edit_are_atomic(self):
        measurement = fixture("session")
        broken = copy.deepcopy(measurement)
        broken["seats"][1]["responses"].pop()
        self.request("POST", "/sessions", 400, broken)
        self.assertEqual(self.request("GET", "/sessions", 200), {"sessions": []})
        self.request("POST", "/sessions", 201, measurement)
        self.request("POST", "/sessions", 409, measurement)
        self.request("POST", ROOT, 400, {"channels": fixture("corrected")["channels"][:1]})
        self.assertEqual(self.request("GET", ROOT, 200), {"revisions": []})

    def test_polarity_error_rejects_release_then_corrected_plan_publishes(self):
        session = fixture("session")
        self.request("POST", "/sessions", 201, session)
        self.request("POST", ROOT, 201, fixture("draft"))
        blocked = self.request("POST", ROOT + "/1/release", 409)
        front = blocked["report"]["seats"][0]["points"]
        self.assertAlmostEqual(front[0]["error"], 1.2)
        self.assertTrue(front[2]["pass"])
        self.request("GET", ROOT + "/1/table", 409)

        plan = fixture("corrected")
        plan["channels"].reverse()
        self.assertEqual(self.request("POST", ROOT, 201, plan), {"revision": 2})
        report = self.request("GET", ROOT + "/2/report", 200)
        self.assertTrue(report["pass"])
        self.assertEqual([seat["id"] for seat in report["seats"]], ["front", "side"])
        self.request("POST", ROOT + "/2/release", 200)
        self.request("POST", ROOT + "/2/release", 200)
        table = self.request("GET", ROOT + "/2/table", 200)
        self.assertEqual(table["channels"], fixture("corrected")["channels"])
        self.assertEqual(table["outputs"], session["outputs"])
        self.server = self.start_server(self.database)
        self.assertEqual(self.request("GET", ROOT + "/2/table", 200), table)
        self.request("GET", ROOT + "/1/table", 409)

    def test_delay_and_band_selection_have_distinct_effects(self):
        measurement = copy.deepcopy(fixture("session"))
        measurement["id"] = "open-budget"
        measurement["delay_budget"] = []
        self.request("POST", "/sessions", 201, measurement)
        root = "/sessions/open-budget/revisions"
        plan = fixture("corrected")
        plan["channels"][0]["delay"] = 5
        self.request("POST", root, 201, plan)
        point = self.request("GET", root + "/1/report", 200)["seats"][0]["points"][0]
        self.assertAlmostEqual(point["error"], 2 * 0.65 * math.sin(math.pi * 250 / 8000))
        plan = fixture("corrected")
        plan["channels"][2]["bands"] = []
        self.request("POST", root, 201, plan)
        points = self.request("GET", root + "/2/report", 200)["seats"][0]["points"]
        self.assertTrue(points[0]["pass"])
        self.assertAlmostEqual(points[2]["error"], 0.45)

    def test_existing_delay_budget_rejects_overrun_but_allows_the_limit(self):
        self.request("POST", "/sessions", 201, fixture("session"))
        plan = fixture("corrected")
        # left has existing delay 6 and total limit 10: added 5 would total 11.
        plan["channels"][0]["delay"] = 5
        blocked = self.request("POST", ROOT, 400, plan)
        self.assertIn("total limit 10", blocked["error"])
        # Added 4 plus existing 6 lands exactly on the limit and passes.
        plan["channels"][0]["delay"] = 4
        self.request("POST", ROOT, 201, plan)
        # fill has existing delay 0 and limit 8: the boundary is accepted too.
        at_limit = fixture("corrected")
        at_limit["channels"][2]["delay"] = 8
        self.request("POST", ROOT, 201, at_limit)
        over = fixture("corrected")
        over["channels"][2]["delay"] = 9
        self.request("POST", ROOT, 400, over)

    def test_chain_audition_counts_unmeasured_old_delay_once(self):
        from toneproof.acoustics import phasor, transfer
        self.request("POST", "/sessions", 201, fixture("session"))
        self.request("POST", ROOT, 201, fixture("corrected"))
        session = fixture("session")
        plan = fixture("corrected")
        rate = session["rate"]
        hz = 250
        front = next(seat for seat in session["seats"] if seat["id"] == "front")
        right_response = next(row for row in front["responses"] if row["output"] == "right")
        room_right = transfer(right_response["taps"], hz, rate)
        # Formal report contribution: polarity -1 and only the added 8 samples.
        report = self.request("GET", ROOT + "/1/report", 200)
        formal_right = complex(*report["seats"][0]["points"][0]["contributions"]["right"])
        self.assertAlmostEqual(formal_right, -phasor(hz, 8, rate) * room_right, places=12)
        # Full-chain coefficient for right rotates by 8 added + 4 existing,
        # because right's existing delay is not part of the measurement.
        actual = samples(self.request("GET", ROOT + "/1/seats/front/actual.wav", 200))[1]
        reference = samples(self.request("GET", ROOT + "/1/seats/front/reference.wav", 200))[1]
        # The difference between the two previews is exactly right's
        # contribution rotated by the extra 4 unmeasured samples.
        from toneproof.audition import chain_coefficients
        chain_value = chain_coefficients(session, plan, "front")[0][0]
        formal_actual = complex(*report["seats"][0]["points"][0]["actual"])
        extra = -phasor(hz, 8 + 4, rate) * room_right - formal_right
        self.assertAlmostEqual(chain_value, formal_actual + extra, places=12)
        # The left output's existing delay is in the measurement, so it must
        # not be rotated again: its chain contribution equals the formal one.
        left_response = next(row for row in front["responses"] if row["output"] == "left")
        left_channel = next(row for row in plan["channels"] if row["output"] == "left")
        chain_left = phasor(hz, left_channel["delay"], rate) * transfer(left_response["taps"], hz, rate)
        formal_left = complex(*report["seats"][0]["points"][0]["contributions"]["left"])
        self.assertAlmostEqual(chain_left, formal_left, places=12)
        # Rendered WAV matches the chain coefficients and differs from reference.
        expected_first = round(32767 * .35 * chain_value.imag)
        self.assertAlmostEqual(actual[0], expected_first, delta=1)
        self.assertTrue(any(abs(a - b) > 1 for a, b in zip(actual, reference, strict=True)))
        # The reference preview is independent of the delay budget and still
        # follows the seat reference target (gain 1.25, arrival 12).
        target = next(row for row in front["reference"] if row["hz"] == hz)
        reference_coefficient = target["gain"] * phasor(hz, target["at"], rate)
        self.assertAlmostEqual(reference[0], round(32767 * .35 * reference_coefficient.imag), delta=1)

    def test_published_table_keeps_only_added_delay(self):
        self.request("POST", "/sessions", 201, fixture("session"))
        self.request("POST", ROOT, 201, fixture("corrected"))
        self.request("POST", ROOT + "/1/release", 200)
        table = self.request("GET", ROOT + "/1/table", 200)
        self.assertEqual(table["channels"], fixture("corrected")["channels"])
        self.assertNotIn("delay_budget", table)

    def test_seat_pcm_and_offline_drive_use_fixed_sample_grid(self):
        from toneproof.acoustics import render_wav
        from toneproof.audition import chain_coefficients
        self.request("POST", "/sessions", 201, fixture("session"))
        session = fixture("session")
        self.request("POST", ROOT, 201, fixture("corrected"))
        actual = self.request("GET", ROOT + "/1/seats/side/actual.wav", 200)
        reference = self.request("GET", ROOT + "/1/seats/side/reference.wav", 200)
        params, signal = samples(actual)
        _, target = samples(reference)
        self.assertEqual(params, (8000, 1, 4800, 2))
        # Reference preview keeps the fixed grid and reference formula.
        self.assertAlmostEqual(target[0], round(32767 * .35 * .8 * math.sin(-12 * math.tau / 32)), delta=1)
        # Actual preview is the full-chain render: it includes right's
        # unmeasured existing delay and therefore differs from the reference.
        expected_wav = render_wav(session["rate"], session["probes"],
                                  chain_coefficients(session, fixture("corrected"), "side"), 1)
        self.assertEqual(signal, samples(expected_wav)[1])
        self.assertTrue(any(abs(a - b) > 1 for a, b in zip(signal, target, strict=True)))
        self.request("GET", ROOT + "/1/seats/unknown/actual.wav", 404)

        self.request("POST", ROOT + "/1/release", 200)
        table = self.request("GET", ROOT + "/1/table", 200)
        probes = read_probes(fixture("probes"), table["rate"])
        params, stereo_plus_fill = samples(synthesize(read_table(table), probes))
        self.assertEqual(params, (8000, 3, 4800, 2))
        self.assertEqual(stereo_plus_fill[0:3], [-8109, 11468, 0])
        self.assertEqual(stereo_plus_fill[3200 * 3 + 1], 0)
        self.assertEqual(stereo_plus_fill[3201 * 3 + 2], 8109)
        with self.assertRaises(Invalid):
            read_table(dict(table, format="unknown"))


if __name__ == "__main__":
    unittest.main()
