"""Read the local Event Hub's aggregate verified Bronze arrival evidence."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from event_hub import DEFAULT_CONFIG, DEFAULT_RUNTIME, Rejected, freshness_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=DEFAULT_RUNTIME)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        report = freshness_report(args.runtime, args.config)
    except (OSError, Rejected, sqlite3.Error):
        print("Event Hub freshness evidence could not be read", file=sys.stderr)
        return 1
    print(json.dumps(report, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
