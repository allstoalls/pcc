#!/usr/bin/env python3
"""Release each compiler process's heap before the next native phase.

usage: run_pcc_native_deferred.py COMPILER CODEGEN_PLAN LINK_PLAN -- COMMAND...

The bootstrap runs the frontend coordinator as ``COMMAND`` and then resumes its
codegen or link plan in a fresh process of the same compiler, so the
coordinator's heap is gone before the deferred phase starts.  The compiler
must advertise ``--pcc-native-deferred-worker``; a compiler that cannot run
the continuation fails here instead of silently falling back to host Python.

Python port of ``scripts/run_pcc_native_deferred.sh``: no shell, and the
continuation is the same executable on every platform (Windows included).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_USAGE = (
    "usage: run_pcc_native_deferred.py COMPILER CODEGEN_PLAN LINK_PLAN -- COMMAND..."
)


def _plan_to_resume(codegen_plan: str, link_plan: str) -> str:
    if codegen_plan and Path(codegen_plan).is_file():
        return codegen_plan
    if link_plan and Path(link_plan).is_file():
        return link_plan
    return ""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 5 or argv[3] != "--":
        print(_USAGE, file=sys.stderr)
        return 2
    compiler, codegen_plan, link_plan = argv[0], argv[1], argv[2]
    command = argv[4:]

    check = subprocess.run(
        [compiler, "--pcc-native-deferred-worker", "--check"], check=False
    )
    if check.returncode != 0:
        # No nonzero status uniquely identifies an unsupported capability.
        # Preserve the check outcome without copying argv or child output.
        detail = f"returncode={check.returncode}"
        if check.returncode < 0:
            detail += f" signal={-check.returncode}"
        print(
            f"native deferred capability check failed ({detail}); "
            "host Python fallback is forbidden",
            file=sys.stderr,
        )
        return 2

    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        return completed.returncode

    plan = _plan_to_resume(codegen_plan, link_plan)
    if not plan:
        return 0
    continuation = [compiler, "--pcc-native-deferred-worker", plan]
    if sys.platform in ("darwin", "win32"):
        # Windows has no exec: the C library starts another process and ends
        # this one at once, before the plan has run.
        # Darwin resets RUSAGE_CHILDREN across exec. Let this small launcher
        # reap the continuation too, so the guard sees both phases when it
        # waits for us. The frontend has already exited and freed its heap.
        return subprocess.run(continuation, check=False).returncode
    os.execv(compiler, continuation)
    return 0  # pragma: no cover - os.execv never returns


if __name__ == "__main__":
    status = main()
    if os.name == "posix" and status < 0:
        # SystemExit(-SIGTERM) would turn a killed compiler into exit 241.
        import signal

        signum = -status
        if signum != signal.SIGKILL:
            signal.signal(signum, signal.SIG_DFL)
        signal.raise_signal(signum)
    raise SystemExit(status)
