"""Start the local ToneProof HTTP service."""

import argparse
from pathlib import Path

from toneproof.service.http import Server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--database", type=Path, default=Path("toneproof.sqlite3"))
    args = parser.parse_args()
    with Server((args.host, args.port), args.database) as server:
        print(f"ToneProof listening on {server.server_address[0]}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
