"""Exercise a running ToneProof HTTP service with the included measurements."""

import argparse
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path


FIXTURES = Path(__file__).resolve().parent
REVISIONS = "/sessions/blackbox/revisions"


def request(http, method, path, expected, fixture=None):
    body = (FIXTURES / fixture).read_bytes() if fixture else None
    http.request(method, path, body, {"Content-Type": "application/json"})
    response = http.getresponse()
    data = response.read()
    if response.status != expected:
        raise RuntimeError(f"{method} {path}: expected {expected}, got {response.status} {data[:250]!r}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    with closing(HTTPConnection("127.0.0.1", args.port, timeout=15)) as http:
        request(http, "POST", "/sessions", 201, "session.json")
        request(http, "POST", REVISIONS, 201, "draft.json")
        bad = json.loads(request(http, "POST", REVISIONS + "/1/release", 409))
        request(http, "GET", REVISIONS + "/1/table", 409)
        print(f"Draft blocked. Front seat, 250 Hz error: {bad['report']['seats'][0]['points'][0]['error']:.3f}")
        request(http, "POST", REVISIONS, 201, "corrected.json")
        good = json.loads(request(http, "GET", REVISIONS + "/2/report", 200))
        request(http, "POST", REVISIONS + "/2/release", 200)
        assert good["pass"] and len(good["seats"]) == 2
        print("Published revision 2 after both seats passed all three probes.")
        paths = {
            "draft-front.wav": REVISIONS + "/1/seats/front/actual.wav",
            "corrected-front.wav": REVISIONS + "/2/seats/front/actual.wav",
            "reference-front.wav": REVISIONS + "/2/seats/front/reference.wav",
            "table.json": REVISIONS + "/2/table",
        }
        for filename, route in paths.items():
            (args.out / filename).write_bytes(request(http, "GET", route, 200))


if __name__ == "__main__":
    main()
