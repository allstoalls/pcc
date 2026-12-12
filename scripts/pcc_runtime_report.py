#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pcc.diagnostics.runtime_report import format_runtime_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="print pcc runtime capabilities")
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="output format",
    )
    parser.add_argument(
        "--archive-evidence", type=Path,
        help="verify an explicitly pinned ordinary runtime archive evidence JSON",
    )
    args = parser.parse_args(argv)
    try:
        output = format_runtime_report(args.format, evidence_path=args.archive_evidence)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    sys.stdout.write(output)
    if args.format == "json":
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
