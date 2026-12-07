from hashlib import sha256
from http.client import HTTPConnection
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from test_workflow import fixture, samples
import test_workflow


class DeskTest(unittest.TestCase):
    setUp = test_workflow.WorkflowTest.setUp
    start_server = test_workflow.WorkflowTest.start_server
    request = test_workflow.WorkflowTest.request

    def seed(self):
        self.request("POST", "/desk/examples/load", 200, {})
        return "/desk/sessions/blackbox/revisions/2"

    def test_desk_loads_original_sample_in_one_operation(self):
        self.assertIn("剧场校音台".encode(), self.request("GET", "/", 200))
        self.seed()
        self.seed()
        data = self.request("GET", "/sessions/blackbox/revisions", 200)
        self.assertEqual([entry["revision"] for entry in data["revisions"]], [1,2])
        overview = self.request("GET", "/desk/sessions/blackbox/overview", 200)
        self.assertEqual(overview["counts"]["cells"], 6)
        sheet = self.request("GET", "/desk/sessions/blackbox/taps.csv?seat=side&output=right", 200)
        self.assertIn(b"side,right,8000", sheet)
        self.assertEqual(self.request("GET", "/desk/sessions/blackbox/spread", 200)["outputs"][0]["output"], "left")

    def test_waveforms_and_pair_keep_the_probe_sample_scale(self):
        path = self.seed()
        comparison = self.request("GET", path + "/paired?seat=front&hz=250", 200)
        self.assertEqual(comparison["from"], 0)
        self.assertEqual(len(comparison["layers"]["actual"]), len(comparison["layers"]["reference"]))
        # The full-chain actual folds in right's unmeasured existing delay, so
        # it stays strongly aligned with the reference without matching it.
        self.assertGreater(comparison["probes"][0]["correlation"], .9)
        meter = self.request("GET", path + "/meter?seat=front&mode=actual&hz=500&bins=60", 200)
        self.assertEqual(len(meter["columns"]), 60)
        self.assertEqual(meter["probes"][0]["hz"], 250)
        report = self.request("GET", path + "/vector?seat=front&hz=250", 200)
        self.assertEqual([row["output"] for row in report["ordered"]], ["left", "right", "fill"])
        self.assertTrue(report["pass"])

    def test_log_and_release_archive_are_revision_scoped(self):
        path = self.seed()
        self.request("GET", path + "/release.zip", 409)
        log = {"author":"场务", "seat":"front", "hz":250, "kind":"布线", "text":"检查右端子 <ref>"}
        observed = self.request("POST", path + "/log", 201, log)
        self.request("POST", path + "/close", 200, {"id":observed["id"], "by":"复核人"})
        self.assertEqual(self.request("GET", path + "/log", 200)["counts"]["open"], 0)
        self.assertEqual(self.request("GET", path.replace("/2", "/1") + "/log", 200)["rows"], [])
        self.request("POST", "/sessions/blackbox/revisions/2/release", 200, {})
        release = self.request("GET", path + "/release.zip", 200)
        with ZipFile(BytesIO(release)) as archive:
            stored = archive.read("table.json")
            payload = json.loads(stored)
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(sha256(stored).hexdigest(), manifest["table_sha256"])
            self.assertIn(b"&lt;ref&gt;", archive.read("handover.html"))
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request("POST", "/desk/offline/package", release, {"Content-Type":"application/zip"})
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())["table"], payload)
        finally:
            connection.close()
        raw = self.request("POST", "/desk/offline/render", 200, {
            "table": payload, "output":"right", "probes": fixture("probes"),
        })
        self.assertEqual(samples(raw)[0][:2], (8000,1))

    def test_fieldwork_does_not_alter_the_measurement_or_output_order(self):
        self.seed()
        path = "/desk/sessions/blackbox/fieldwork"
        raw = self.request("GET", path, 200)
        raw["outputs"][1]["rack"] = "备用机架"
        edited = self.request("POST", path, 200, raw)["plan"]
        self.assertEqual(edited["total"]["recordings"], 6)
        self.assertEqual([row["id"] for row in edited["outputs"]], fixture("session")["outputs"])
        cards = self.request("POST", path + "-cards", 200, raw)
        self.assertIn("备用机架".encode(), cards)
        self.assertEqual(self.request("GET", "/sessions/blackbox", 200), fixture("session"))
