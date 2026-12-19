#!/usr/bin/env python3
"""Linux-only host correctness launcher. No compiler/runtime build or benchmark.

Runs explicit host-only test paths with ``pytest -x`` under a 512 MiB address
space limit and a 60-second deadline. Requires an existing pytest/xdist
interpreter in ``PCC_RESEARCH_PYTHON`` and the absolute shared research lock in
``PCC_RESEARCH_LOCK``. The lock is taken without waiting: a held lock exits 1.
A deadline sends SIGTERM, then SIGKILL five seconds later, and exits 124.
Repository pytest/conftest defaults, including six xdist workers, are kept.
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.file_lock import try_exclusive_file_lock

DEADLINE_SECONDS = 60
KILL_AFTER_SECONDS = 5
TIMEOUT_STATUS = 124
LOCK_HELD_STATUS = 1

# Runs inside the selected interpreter. It only ever lowers an inherited
# address-space limit, never raises it.
BOUNDED_PYTEST = """
import runpy
import sys
if sys.platform != "linux":
    raise SystemExit("bounded host validation requires Linux resource limits")
import resource
soft, hard = resource.getrlimit(resource.RLIMIT_AS)
limits = [512 * 1024 * 1024]
limits.extend(value for value in (soft, hard) if value != resource.RLIM_INFINITY)
resource.setrlimit(resource.RLIMIT_AS, (min(limits), hard))
sys.argv = ["pytest", "-x", *sys.argv[1:]]
runpy.run_module("pytest", run_name="__main__")
"""


def command(python: str, tests: list[str]) -> list[str]:
    return ["uv", "run", "--offline", "--no-project", "--python", python,
            python, "-c", BOUNDED_PYTEST, *tests]


def environment(base: dict[str, str]) -> dict[str, str]:
    # Fewer glibc arenas per child lowers reservation, not the memory cap.
    return {**base, "MALLOC_ARENA_MAX": "2", "UV_PYTHON_DOWNLOADS": "never"}


def _settings(argv: list[str], env: dict[str, str]) -> tuple[str, str] | str:
    python = env.get("PCC_RESEARCH_PYTHON", "")
    lock = env.get("PCC_RESEARCH_LOCK", "")
    if not python:
        return "PCC_RESEARCH_PYTHON: set an existing pytest/xdist interpreter path"
    if not lock:
        return "PCC_RESEARCH_LOCK: set the shared absolute research lock path"
    if not (os.path.isabs(python) and os.path.isabs(lock)):
        return "interpreter and shared lock must be absolute paths"
    if not argv:
        return "supply explicit host-only test paths; no broad default selection"
    return python, lock


def _wait(process: subprocess.Popen) -> int:
    try:
        return process.wait(timeout=DEADLINE_SECONDS)
    except subprocess.TimeoutExpired:
        process.send_signal(signal.SIGTERM)
        try:
            process.wait(timeout=KILL_AFTER_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        return TIMEOUT_STATUS


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    settings = _settings(argv, dict(os.environ))
    if isinstance(settings, str):
        print(settings, file=sys.stderr)
        return 2
    python, lock = settings
    with try_exclusive_file_lock(lock) as acquired:
        if not acquired:
            print("the shared research lock is held", file=sys.stderr)
            return LOCK_HELD_STATUS
        process = subprocess.Popen(command(python, argv), env=environment(dict(os.environ)))
        return _wait(process)


if __name__ == "__main__":
    raise SystemExit(main())
