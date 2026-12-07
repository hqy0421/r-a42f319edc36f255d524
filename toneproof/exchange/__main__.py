"""Synthesize probes offline using a released table."""

import argparse
import json
from pathlib import Path
import sys

from toneproof.exchange import read_table, synthesize
from toneproof.measurement import read_probes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("table", type=Path)
    parser.add_argument("probes", type=Path, help="JSON array of sine probes")
    parser.add_argument("output", type=Path, help="destination PCM WAV")
    args = parser.parse_args()
    try:
        table = read_table(json.loads(args.table.read_text(encoding="utf-8")))
        probes = read_probes(json.loads(args.probes.read_text(encoding="utf-8")), table["rate"])
        args.output.write_bytes(synthesize(table, probes))
    except (OSError, ValueError) as exc:
        print(f"toneproof synth: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
