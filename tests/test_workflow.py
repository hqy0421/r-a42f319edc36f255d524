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
        self.request("POST", "/sessions", 201, fixture("session"))
        plan = fixture("corrected")
        plan["channels"][0]["delay"] = 5
        self.request("POST", ROOT, 201, plan)
        point = self.request("GET", ROOT + "/1/report", 200)["seats"][0]["points"][0]
        self.assertAlmostEqual(point["error"], 2 * 0.65 * math.sin(math.pi * 250 / 8000))
        plan = fixture("corrected")
        plan["channels"][2]["bands"] = []
        self.request("POST", ROOT, 201, plan)
        points = self.request("GET", ROOT + "/2/report", 200)["seats"][0]["points"]
        self.assertTrue(points[0]["pass"])
        self.assertAlmostEqual(points[2]["error"], 0.45)

    def test_seat_pcm_and_offline_drive_use_fixed_sample_grid(self):
        self.request("POST", "/sessions", 201, fixture("session"))
        self.request("POST", ROOT, 201, fixture("corrected"))
        actual = self.request("GET", ROOT + "/1/seats/side/actual.wav", 200)
        reference = self.request("GET", ROOT + "/1/seats/side/reference.wav", 200)
        params, signal = samples(actual)
        _, target = samples(reference)
        self.assertEqual(params, (8000, 1, 4800, 2))
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(signal, target, strict=True)))
        self.assertAlmostEqual(signal[0], round(32767 * .35 * .8 * math.sin(-12 * math.tau / 32)), delta=1)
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
