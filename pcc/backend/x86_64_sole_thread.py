"""Run a runtime module's locked operations without the lock in a process with one thread.

``pcc_sole_thread`` (pcc/runtime/py/freestanding_process_threads.py) is
positive while the process has had one thread only. Then ``lock add`` and
``add`` do the same, and the second needs one cycle for the first one's
twenty. The jump goes over the prefix byte, so both ways run one instruction:
a signal handler of the thread sees it done or not done, as before.

The comparison changes the flags, which the locked operation sets anyway.
These lines are added after all passes over the function's lines, so no pass
has to know a jump into an instruction.
"""

from __future__ import annotations

SOLE_THREAD_SYMBOL = "pcc_sole_thread"
_LOCK = "  lock "


def skip_locks_of_one_thread(lines: list[str], label: str) -> list[str]:
    """``lines`` with a test before each lock prefix. ``label`` names the function's jump targets."""
    result: list[str] = []
    count = 0
    for line in lines:
        if line.startswith(_LOCK):
            target = f"{label}_{count}"
            count += 1
            result.append(f"  cmp DWORD PTR {SOLE_THREAD_SYMBOL}[rip], 0")
            result.append(f"  jg {target}")
            result.append("  lock")
            result.append(target + ":")
            result.append("  " + line[len(_LOCK):])
        else:
            result.append(line)
    return result
