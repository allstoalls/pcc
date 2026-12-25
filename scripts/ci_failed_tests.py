"""Name the failed tests of one pytest run in the job's log.

The full reports are in the run's artifact, and a reader of the log may not be
able to open it. The log gets the test, its phase and the last line of its
report, for a limited number of tests.
"""
from __future__ import annotations

import json
from pathlib import Path

LIMIT = 60


def failed_tests(live_report: Path) -> list[str]:
    """One line for each failed phase that ``pytest_live_report`` recorded."""
    failed = {}
    for line in live_report.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # The writer was stopped inside its last line.
        if row.get("event") not in ("report", "subtest", "collection") or row["outcome"] != "failed":
            continue
        reason = (row.get("longrepr") or "").strip().splitlines()[-1:]
        failed.setdefault((row["nodeid"], row.get("when", "collection")), reason[0] if reason else "")
    return [f"FAILED {nodeid[:300]} [{when}] {reason[:200]}" for (nodeid, when), reason in failed.items()]


def print_failed_tests(live_report: Path) -> None:
    """Never replaces the failure that the caller reports."""
    try:
        lines = failed_tests(live_report)
    except (OSError, KeyError, TypeError) as error:
        print(f"no list of failed tests: {type(error).__name__}", flush=True)
        return
    print(f"{len(lines)} failed test phases in {live_report.parent.name}", flush=True)
    for line in lines[:LIMIT]:
        print(line, flush=True)
