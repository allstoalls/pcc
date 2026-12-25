"""Name the failed tests of one pytest run in the job's log.

The full reports are in the run's artifact, and a reader of the log may not be
able to open it. The log gets the test, its phase and the last line of its
report, for a limited number of tests.
"""
from __future__ import annotations

import json
from pathlib import Path
import stat

LIMIT = 60
MAX_BYTES = 16 * 1024 * 1024
MAX_LINE_BYTES = 1024 * 1024


def failed_tests(live_report: Path) -> list[str]:
    """Observe the first LIMIT+1 distinct failed phases; never read unbounded logs."""
    failed = {}
    if not stat.S_ISREG(live_report.lstat().st_mode):
        raise ValueError("not a regular report")
    remaining = MAX_BYTES
    with live_report.open("rb") as stream:
        while len(failed) <= LIMIT:
            line = stream.readline(min(MAX_LINE_BYTES, remaining) + 1)
            if not line:
                break
            if len(line) > min(MAX_LINE_BYTES, remaining) or not line.endswith(b"\n"):
                raise ValueError("incomplete or oversized report")
            remaining -= len(line)
            row = json.loads(line.decode("utf-8"))
            if not isinstance(row, dict):
                raise ValueError("invalid report row")
            if row.get("event") not in ("report", "subtest", "collection") or row["outcome"] != "failed":
                continue
            nodeid, when, reason = row["nodeid"], row.get("when", "collection"), row.get("longrepr")
            if not isinstance(nodeid, str) or not isinstance(when, str) or when not in (
                    "setup", "call", "teardown", "collection") or reason is not None and not isinstance(reason, str):
                raise ValueError("invalid failed phase")
            last = (reason or "").strip().splitlines()[-1:]
            failed.setdefault((nodeid, when), last[0] if last else "")
    return [f"FAILED {nodeid[:300]} [{when}] {reason[:200]}" for (nodeid, when), reason in failed.items()]


def print_failed_tests(live_report: Path) -> None:
    """Never replaces the failure that the caller reports with a diagnostic fault."""
    try:
        lines = failed_tests(live_report)
        count = f"more than {LIMIT}" if len(lines) > LIMIT else str(len(lines))
        print(f"{count} failed test phases in {live_report.parent.name}", flush=True)
        for line in lines[:LIMIT]:
            print(line, flush=True)
    except Exception as error:
        try:
            print(f"no list of failed tests: {type(error).__name__}", flush=True)
        except Exception:
            pass
